"""Ensaio de Beat único e worker de Publicações em Redis temporário."""

import os
import signal
import subprocess
import sys
import time
from contextlib import contextmanager
from datetime import timedelta
from urllib.parse import urlsplit
from uuid import uuid4

import pytest
import redis
from django.db import connection
from django.db.models import Q
from django.utils import timezone

from apps.accounts.tests.test_isolamento_proxy_tls import _porta_livre
from apps.carga_org_lot.models import (
    EnvioOrganogramaProdest, EventoIntegracaoProdest, ImportacaoPlanilha,
    Patriarca, ProcessoCargaInicial, StatusProgresso, TipoCarga,
    StatusEnvioOrganograma,
)
from apps.pub_institucional.models import (
    EventoAuditoriaColetaMensalEdocs, FonteBrutaColetaMensalEdocs,
    PatriarcaEdocs, SituacaoColetaMensalEdocs,
)
from apps.pub_institucional.services.edocs_mensal import solicitar_coleta_mensal_edocs


@pytest.fixture
def envio_carga_pendente_ensaio(gestor_carga):
    """Envio mínimo isolado no banco de testes; não contata a PRODEST."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    status, criado_status = StatusProgresso.objects.get_or_create(
        pk=32000, defaults={"strdescricao": "Ensaio de recuperação"},
    )
    tipo, criado_tipo = TipoCarga.objects.get_or_create(
        pk=32000, defaults={"strdescricao": "Ensaio de recuperação"},
    )
    patriarca = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="ENSAIO-CELERY",
        strnome="Patriarca de ensaio Celery", datcriacao=timezone.now(),
        idstatusprogresso=status,
    )
    processo = ProcessoCargaInicial.objects.create(idpatriarca=patriarca)
    importacao = ImportacaoPlanilha.objects.create(
        idpatriarca=patriarca, idtipocarga=tipo,
        idprocessocargainicial=processo, idstatusprogresso=status,
        strnomearquivo="ensaio.xlsx", strtipomime="application/octet-stream",
        inttamanhoarquivo=0, strhasharquivo="0" * 64, binconteudo=b"",
    )
    envio = EnvioOrganogramaProdest.objects.create(
        idimportacaoplanilha=importacao, idprocessocargainicial=processo,
        strambiente="HML", strhashpayload="0" * 64,
        jsonpayloadenviado={"orgaos": []},
        created_by_id=gestor_carga.pk, created_by_name=gestor_carga.username,
    )
    try:
        yield envio
    finally:
        EventoIntegracaoProdest.objects.filter(idenvioorganograma=envio).delete()
        envio.delete()
        importacao.delete()
        processo.delete()
        # O delete de domínio é lógico. A fixture remove somente sua linha,
        # após os dependentes, no banco exclusivo; não muda a regra do produto.
        assert connection.settings_dict["NAME"] == "test_gpp_plataform"
        Patriarca.objects.filter(pk=patriarca.pk)._raw_delete(using=connection.alias)
        if criado_tipo:
            tipo.delete()
        if criado_status:
            status.delete()


@pytest.mark.django_db(transaction=True)
def test_beat_recupera_envio_carga_sem_duplicar_post_apos_queda_prefork(
    tmp_path, envio_carga_pendente_ensaio,
):
    """A marca durável bloqueia segundo POST após morte do filho e novo agendamento."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    assert not EnvioOrganogramaProdest.objects.filter(
        strstatus__in=[
            StatusEnvioOrganograma.SOLICITANDO,
            StatusEnvioOrganograma.PROCESSANDO,
        ],
    ).filter(
        Q(datproximaconsulta__isnull=True)
        | Q(datproximaconsulta__lte=timezone.now())
    ).exclude(pk=envio_carga_pendente_ensaio.pk).exists(), (
        "O Beat de ensaio não pode processar envios alheios"
    )
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_PRODEST_SEM_REDE": "1",
        "GPP_ENSAIO_INTERROMPER_FILHO_PRODEST": "1",
        "GPP_ENSAIO_WORKER_POOL": "prefork",
        "GPP_ENSAIO_USUARIO_ID": str(envio_carga_pendente_ensaio.created_by_id),
        "GPP_ENSAIO_ENVIO_ID": str(envio_carga_pendente_ensaio.pk),
        "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-carga"),
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    executor = [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner"]
    log_redis = tmp_path / "redis-carga.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        publicacao = subprocess.run(
            [*executor, "publicar-processamento-carga"], env=ambiente,
            capture_output=True, text=True, timeout=10, check=False,
        )
        assert publicacao.returncode == 0, publicacao.stderr[-500:]
        log_worker = tmp_path / "worker-carga.log"
        with _executar_processo([*executor, "worker-carga"], ambiente, log_worker) as worker:
            _aguardar(
                lambda: int(cliente.get("ensaio:carga:prodest:chamadas") or 0) == 1,
                worker, log_worker, prazo=20,
            )
            assert worker.poll() is None
            assert EventoIntegracaoProdest.objects.filter(
                idenvioorganograma=envio_carga_pendente_ensaio,
                strcodigo="ENVIO_EXTERNO_INICIADO",
            ).count() == 1
            # A task reserva cinco minutos. Adianta-se somente esse relógio
            # no banco descartável para testar o próximo ciclo do Beat.
            EnvioOrganogramaProdest.objects.filter(
                pk=envio_carga_pendente_ensaio.pk,
            ).update(datproximaconsulta=timezone.now() - timedelta(seconds=1))
            log_beat = tmp_path / "beat-carga.log"
            with _executar_processo(
                [*executor, "beat-recuperacao-carga"], ambiente, log_beat,
            ) as beat:
                _aguardar(
                    lambda: EventoIntegracaoProdest.objects.filter(
                        idenvioorganograma=envio_carga_pendente_ensaio,
                        strcodigo="REENVIO_AUTOMATICO_BLOQUEADO",
                    ).exists(),
                    beat, log_beat, prazo=25,
                )
            assert int(cliente.get("ensaio:carga:prodest:chamadas")) == 1
            # A proteção remota permanece ativa. O substituto valida o ator
            # persistido em cada execução, sem consultar IAM operacional.
            assert int(cliente.get("ensaio:carga:iam:decisoes") or 0) >= 2
            envio_carga_pendente_ensaio.refresh_from_db()
            assert envio_carga_pendente_ensaio.idexternocarga is None


@pytest.fixture
def coleta_edocs_pendente_ensaio():
    """Revisão própria do ensaio, removida do banco permanente de testes."""
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla="ENSAIO-BEAT", nome="Patriarca de ensaio Beat",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
        coletar_detalhes=True,
    )
    coleta = None
    try:
        coleta = solicitar_coleta_mensal_edocs(
            ano=2098, mes=12, agendar=False,
        )
        type(coleta).objects.filter(pk=coleta.pk).update(
            atualizado_em=timezone.now() - timedelta(minutes=10),
        )
        yield coleta
    finally:
        if coleta is not None:
            FonteBrutaColetaMensalEdocs.objects.filter(coleta=coleta).delete()
            EventoAuditoriaColetaMensalEdocs.objects.filter(coleta=coleta).delete()
            competencia = coleta.competencia
            coleta.delete()
            competencia.delete()
        patriarca.delete()


@pytest.mark.django_db(transaction=True)
def test_beat_recupera_coleta_edocs_solicitada_sem_acessar_fonte(
    tmp_path, coleta_edocs_pendente_ensaio,
):
    """Beat real reencaminha estado persistido; processamento é interceptado."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    revisao_original = coleta_edocs_pendente_ensaio.revisao
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_INTERCEPTAR_PROCESSAMENTO_EDOCS": "1",
        "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-recuperacao"),
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    log_redis = tmp_path / "redis-recuperacao.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        comando_worker = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "worker",
        ]
        comando_beat = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "beat-recuperacao-edocs",
        ]
        log_worker = tmp_path / "worker-recuperacao.log"
        log_beat = tmp_path / "beat-recuperacao.log"
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            _aguardar(
                lambda: "ENSAIO_REGISTRO_PUBLICACOES_EXCLUSIVO"
                in log_worker.read_text(encoding="utf-8"),
                worker, log_worker,
            )
            with _executar_processo(comando_beat, ambiente, log_beat) as beat:
                _aguardar(
                    lambda: int(cliente.get("ensaio:edocs:processar:recebidas") or 0) >= 1,
                    beat, log_beat, prazo=20,
                )
        coleta_edocs_pendente_ensaio.refresh_from_db()
        assert coleta_edocs_pendente_ensaio.revisao == revisao_original
        assert coleta_edocs_pendente_ensaio.competencia.coletas.count() == 1
        assert coleta_edocs_pendente_ensaio.situacao == (
            SituacaoColetaMensalEdocs.SOLICITADA
        )
        assert coleta_edocs_pendente_ensaio.eventos_auditoria.filter(
            tipo_evento="REENCAMINHADA"
        ).count() == 1


@pytest.mark.django_db(transaction=True)
def test_beat_encerra_orfa_edocs_somente_com_flag_ativa(
    tmp_path, coleta_edocs_pendente_ensaio,
):
    """Flag de órfãs fica opt-in mesmo após o Beat retomar o job perdido."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    coleta = coleta_edocs_pendente_ensaio
    type(coleta).objects.filter(pk=coleta.pk).update(
        situacao=SituacaoColetaMensalEdocs.EXECUTANDO,
        iniciada_em=timezone.now() - timedelta(minutes=10),
        atualizado_em=timezone.now() - timedelta(minutes=10),
    )
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_OBSERVAR_RECUPERACAO_EDOCS": "1",
        "GPP_EDOCS_EXECUTION_STALE_SECONDS": "1",
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    comando_worker = [
        sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
        "worker",
    ]
    comando_beat = [
        sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
        "beat-recuperacao-edocs",
    ]
    log_redis = tmp_path / "redis-orfa.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        ambiente_desligado = {
            **ambiente,
            "GPP_EDOCS_ORPHAN_RECOVERY_ENABLED": "false",
            "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-orfa-off"),
        }
        log_beat_off = tmp_path / "beat-orfa-off.log"
        with _executar_processo(
            comando_worker, ambiente_desligado, tmp_path / "worker-orfa-off.log",
        ) as worker:
            with _executar_processo(
                comando_beat, ambiente_desligado, log_beat_off,
            ) as beat:
                _aguardar(
                    lambda: int(cliente.get("ensaio:edocs:recuperacoes") or 0) >= 2,
                    beat, log_beat_off, prazo=20,
                )
                assert worker.poll() is None
        coleta.refresh_from_db()
        assert coleta.situacao == SituacaoColetaMensalEdocs.EXECUTANDO

        ambiente_ativo = {
            **ambiente,
            "GPP_EDOCS_ORPHAN_RECOVERY_ENABLED": "true",
            "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-orfa-on"),
        }
        log_beat_on = tmp_path / "beat-orfa-on.log"
        with _executar_processo(
            comando_worker, ambiente_ativo, tmp_path / "worker-orfa-on.log",
        ):
            with _executar_processo(
                comando_beat, ambiente_ativo, log_beat_on,
            ) as beat:
                _aguardar(
                    lambda: type(coleta).objects.filter(
                        pk=coleta.pk, situacao=SituacaoColetaMensalEdocs.ERRO,
                    ).exists(),
                    beat, log_beat_on, prazo=20,
                )
        coleta.refresh_from_db()
        assert coleta.codigo_erro == "ExecucaoInterrompida"
        assert coleta.eventos_auditoria.filter(tipo_evento="ERRO").count() == 1


@pytest.mark.django_db
@pytest.mark.parametrize("dominio,modo_worker", [
    ("carga", "worker-carga"),
    ("publicacoes", "worker"),
])
def test_queda_filho_prefork_na_tarefa_real_nao_reenvia_automaticamente(
    tmp_path, dominio, modo_worker,
):
    """Mata só o filho do worker antes de qualquer efeito de domínio."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    fila = "carga_org_lot" if dominio == "carga" else "pub_institucional"
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_INTERCEPTAR_TAREFA_REAL": "1",
        "GPP_ENSAIO_WORKER_POOL": "prefork",
        "GPP_ENSAIO_VISIBILITY_TIMEOUT": "2",
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    log_redis = tmp_path / "redis-prefork.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        publicacao = subprocess.run(
            [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
             f"publicar-real-{dominio}"],
            env=ambiente, capture_output=True, text=True, timeout=10,
            check=False,
        )
        assert publicacao.returncode == 0, publicacao.stderr[-500:]
        assert cliente.llen(fila) == 1
        log_worker = tmp_path / "worker-prefork.log"
        comando_worker = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            modo_worker,
        ]
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            _aguardar(
                lambda: int(cliente.get(f"ensaio:{fila}:real:iniciadas") or 0) == 1,
                worker, log_worker,
            )
            filho = int(cliente.get(f"ensaio:{fila}:real:pid"))
            assert filho != worker.pid
            assert int(cliente.get(f"ensaio:{fila}:real:ppid")) == worker.pid
            os.kill(filho, signal.SIGKILL)
            time.sleep(4)
            assert worker.poll() is None, log_worker.read_text(encoding="utf-8")[-1000:]
            assert int(cliente.get(f"ensaio:{fila}:real:iniciadas")) == 1
            assert cliente.llen(fila) == 0
            assert cliente.hlen("unacked") == 0


@pytest.mark.django_db
@pytest.mark.parametrize("dominio,modo_worker", [
    ("carga", "worker-carga"),
    ("publicacoes", "worker"),
])
def test_queda_worker_na_tarefa_real_reentrega_mensagem(
    tmp_path, dominio, modo_worker,
):
    """Observa entrega da tarefa registrada sem executar lógica de domínio."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    fila = "carga_org_lot" if dominio == "carga" else "pub_institucional"
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_INTERCEPTAR_TAREFA_REAL": "1",
        "GPP_ENSAIO_VISIBILITY_TIMEOUT": "2",
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    log_redis = tmp_path / "redis-tarefa-real.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        publicacao = subprocess.run(
            [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
             f"publicar-real-{dominio}"],
            env=ambiente, capture_output=True, text=True, timeout=10,
            check=False,
        )
        assert publicacao.returncode == 0, publicacao.stderr[-500:]
        assert cliente.llen(fila) == 1
        log_worker = tmp_path / "worker-tarefa-real.log"
        comando_worker = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            modo_worker,
        ]
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            _aguardar(
                lambda: int(cliente.get(f"ensaio:{fila}:real:iniciadas") or 0) == 1,
                worker, log_worker,
            )
            worker.kill()
            worker.wait(timeout=5)
        assert cliente.llen(fila) == 0
        assert cliente.hlen("unacked") >= 1
        time.sleep(3)
        log_reinicio = tmp_path / "worker-tarefa-real-reinicio.log"
        with _executar_processo(comando_worker, ambiente, log_reinicio) as reinicio:
            _aguardar(
                lambda: int(cliente.get(f"ensaio:{fila}:real:iniciadas") or 0) == 2,
                reinicio, log_reinicio, prazo=20,
            )
            reinicio.kill()
            reinicio.wait(timeout=5)


@pytest.mark.django_db
def test_tarefa_em_execucao_retorna_automaticamente_apos_visibility_timeout(tmp_path):
    """Worker reiniciado após visibility timeout restaura unacked sozinho."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_VISIBILITY_TIMEOUT": "2",
        "GPP_ENSAIO_LONGA_SEGUNDOS": "30",
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    comando_worker = [
        sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner", "worker",
    ]
    log_redis = tmp_path / "redis-redelivery.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        log_primeiro = tmp_path / "worker-longo.log"
        publicacao = subprocess.run(
            [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
             "publicar-longa"],
            env=ambiente, capture_output=True, text=True, timeout=10,
            check=False,
        )
        assert publicacao.returncode == 0, publicacao.stderr[-500:]
        assert cliente.llen("pub_institucional") == 1, cliente.keys("*")
        with _executar_processo(comando_worker, ambiente, log_primeiro) as primeiro:
            _aguardar(
                lambda: int(cliente.get("ensaio:publicacoes:longa:iniciadas") or 0) == 1,
                primeiro, log_primeiro,
            )
            primeiro.kill()
            primeiro.wait(timeout=5)
        assert int(cliente.get("ensaio:publicacoes:longa:concluidas") or 0) == 0
        assert cliente.hlen("unacked") >= 1, cliente.keys("*")
        time.sleep(3)
        assert cliente.hlen("unacked") >= 1
        ambiente_retomada = dict(ambiente)
        ambiente_retomada["GPP_ENSAIO_LONGA_SEGUNDOS"] = "0"
        log_segundo = tmp_path / "worker-retomada.log"
        with _executar_processo(comando_worker, ambiente_retomada, log_segundo) as segundo:
            _aguardar(
                lambda: int(cliente.get("ensaio:publicacoes:longa:concluidas") or 0) == 1,
                segundo, log_segundo, prazo=20,
            )
            assert int(cliente.get("ensaio:publicacoes:longa:iniciadas") or 0) == 2
            assert cliente.llen("pub_institucional") == 0


@pytest.mark.django_db
def test_dois_workers_publicacoes_dividem_vinte_mensagens_sem_perda(tmp_path):
    """Dois consumidores isolados processam uma carga concorrente sintética."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker,
        "GPP_ENSAIO_PING_ATRASO": "0.03",
    })
    log_redis = tmp_path / "redis-concorrencia.log"
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    comando_runner = [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner"]
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        log_a, log_b = tmp_path / "worker-a.log", tmp_path / "worker-b.log"
        ambiente_a = {**ambiente, "GPP_ENSAIO_WORKER_ID": "1"}
        ambiente_b = {**ambiente, "GPP_ENSAIO_WORKER_ID": "2"}
        with (
            _executar_processo(comando_runner + ["worker"], ambiente_a, log_a) as worker_a,
            _executar_processo(comando_runner + ["worker"], ambiente_b, log_b) as worker_b,
        ):
            for processo, log in ((worker_a, log_a), (worker_b, log_b)):
                _aguardar(
                    lambda log=log: "ENSAIO_REGISTRO_PUBLICACOES_EXCLUSIVO"
                    in log.read_text(encoding="utf-8"),
                    processo, log,
                )
            publicacao = subprocess.run(
                comando_runner + ["publicar-pings"], env=ambiente,
                capture_output=True, text=True, timeout=15, check=False,
            )
            assert publicacao.returncode == 0, publicacao.stderr[-500:]
            _aguardar(
                lambda: int(cliente.get("ensaio:publicacoes:processados") or 0) == 20,
                worker_a, log_a, prazo=20,
            )
            assert cliente.llen("pub_institucional") == 0
            assert int(cliente.get("ensaio:publicacoes:processados")) == 20
            assert int(cliente.get("ensaio:publicacoes:worker:1") or 0) > 0
            assert int(cliente.get("ensaio:publicacoes:worker:2") or 0) > 0


def _aguardar(condicao, processo, caminho_log, prazo=12):
    limite = time.monotonic() + prazo
    while time.monotonic() < limite:
        if condicao():
            return
        if processo.poll() is not None:
            break
        time.sleep(0.1)
    raise AssertionError(
        f"Processo do ensaio não atingiu o estado esperado: "
        f"{caminho_log.read_text(encoding='utf-8')[-1500:]}"
    )


@contextmanager
def _executar_processo(comando, ambiente, caminho_log):
    with caminho_log.open("w", encoding="utf-8") as saida:
        processo = subprocess.Popen(
            comando, env=ambiente, stdout=saida, stderr=subprocess.STDOUT,
        )
        try:
            yield processo
        finally:
            if processo.poll() is None:
                processo.terminate()
            try:
                processo.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait(timeout=5)


@pytest.mark.parametrize("canal", ["CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"])
def test_executor_recusa_broker_operacional_e_destino_divergente(canal):
    """A guarda deve falhar antes de carregar Django/Celery ou abrir conexão."""
    comando = [
        sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
        "worker",
    ]
    ambiente = os.environ.copy()
    ambiente["GPP_ENSAIO_TEST_DB_NAME"] = "test_gpp_plataform"
    for ensaio, celery in [
        ("redis://127.0.0.1:6379/0", "redis://127.0.0.1:6379/0"),
        ("redis://127.0.0.1:16379/0", "redis://127.0.0.1:0/0"),
    ]:
        ambiente["GPP_ENSAIO_BROKER_URL"] = ensaio
        for chave in ("CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"):
            ambiente[chave] = ensaio
        ambiente[canal] = celery
        resultado = subprocess.run(
            comando, env=ambiente, capture_output=True, text=True,
            timeout=5, check=False,
        )
        assert resultado.returncode != 0
        assert "Redis temporário em loopback" in resultado.stderr


@pytest.mark.django_db
def test_beat_e_worker_publicacoes_usam_fila_exclusiva(tmp_path):
    """Beat sintético publica; só o worker de Publicações consome sua fila."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    cliente_redis = redis.Redis(host="127.0.0.1", port=porta)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": f"redis://127.0.0.1:{porta}/0",
        "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-schedule"),
        "CELERY_BROKER_URL": f"redis://127.0.0.1:{porta}/0",
    })
    log_redis = tmp_path / "redis.log"
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    with _executar_processo(comando_redis, ambiente, log_redis) as redis_servidor:
        def redis_pronto():
            try:
                return cliente_redis.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, redis_servidor, log_redis)
        log_beat = tmp_path / "beat.log"
        comando_beat = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner", "beat",
        ]
        with _executar_processo(comando_beat, ambiente, log_beat) as beat:
            _aguardar(
                lambda: cliente_redis.llen("pub_institucional") >= 1,
                beat, log_beat,
            )
        assert cliente_redis.llen("carga_org_lot") == 0
        assert cliente_redis.llen("celery") == 0
        # Mensagem de prova inserida somente no Redis descartável. O worker
        # nunca deve ler esta fila, independentemente do formato do corpo.
        cliente_redis.lpush("carga_org_lot", "ensaio-fila-nao-consumida")
        assert cliente_redis.llen("carga_org_lot") == 1

        log_worker = tmp_path / "worker.log"
        comando_worker = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "worker",
        ]
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            _aguardar(
                lambda: int(cliente_redis.get("ensaio:publicacoes:processados") or 0) >= 1,
                worker, log_worker,
            )
            log = log_worker.read_text(encoding="utf-8")
            assert "ENSAIO_REGISTRO_PUBLICACOES_EXCLUSIVO" in log
            # Kombu pode exibir :**@ mesmo sem credenciais. Validar o destino,
            # não o espaçamento/banner; o runner confere separadamente os
            # objetos reais de leitura/escrita, sem usuário nem senha.
            destino = urlsplit(next(
                linha.split("transport:", 1)[1].strip()
                for linha in log.splitlines() if "transport:" in linha
            ))
            assert (destino.scheme, destino.hostname, destino.port, destino.path) == (
                "redis", "127.0.0.1", porta, "/0",
            )
            assert not destino.query and not destino.fragment
            assert destino.username in {None, ""} and destino.password in {None, "**"}
            assert ".> pub_institucional exchange=pub_institucional" in log
            assert cliente_redis.llen("pub_institucional") == 0
            assert cliente_redis.llen("carga_org_lot") == 1

        processados_antes = int(
            cliente_redis.get("ensaio:publicacoes:processados") or 0
        )
        ambiente_reinicio = dict(ambiente)
        ambiente_reinicio["GPP_ENSAIO_BEAT_SCHEDULE_FILE"] = str(
            tmp_path / "beat-schedule-reinicio"
        )
        with _executar_processo(
            comando_beat, ambiente_reinicio, tmp_path / "beat-reinicio.log"
        ) as beat_reiniciado:
            _aguardar(
                lambda: cliente_redis.llen("pub_institucional") >= 1,
                beat_reiniciado, tmp_path / "beat-reinicio.log",
            )
        with _executar_processo(
            comando_worker, ambiente, tmp_path / "worker-reinicio.log"
        ) as worker_reiniciado:
            _aguardar(
                lambda: int(
                    cliente_redis.get("ensaio:publicacoes:processados") or 0
                ) > processados_antes,
                worker_reiniciado, tmp_path / "worker-reinicio.log",
            )
            assert cliente_redis.llen("carga_org_lot") == 1
            assert cliente_redis.llen("celery") == 0


@pytest.mark.django_db
def test_beat_unico_e_workers_exclusivos_preservam_mensagens_pendentes(tmp_path):
    """Carga parada não impede Publicações; reinício recupera sua própria fila."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-duplo-schedule"),
        "CELERY_BROKER_URL": broker,
    })
    log_redis = tmp_path / "redis-duplo.log"
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        log_beat = tmp_path / "beat-duplo.log"
        comando_beat = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "beat-duplo",
        ]
        with _executar_processo(comando_beat, ambiente, log_beat) as beat:
            _aguardar(
                lambda: cliente.llen("carga_org_lot") >= 1
                and cliente.llen("pub_institucional") >= 1,
                beat, log_beat,
            )
        assert cliente.llen("celery") == 0

        comando_publicacoes = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "worker",
        ]
        log_publicacoes = tmp_path / "worker-publicacoes-duplo.log"
        with _executar_processo(
            comando_publicacoes, ambiente, log_publicacoes
        ) as worker:
            _aguardar(
                lambda: int(cliente.get("ensaio:publicacoes:processados") or 0) >= 1,
                worker, log_publicacoes,
            )
            assert cliente.llen("pub_institucional") == 0
            assert cliente.llen("carga_org_lot") >= 1

        comando_carga = [
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "worker-carga",
        ]
        log_carga = tmp_path / "worker-carga-duplo.log"
        with _executar_processo(comando_carga, ambiente, log_carga) as worker:
            _aguardar(
                lambda: int(cliente.get("ensaio:carga:processados") or 0) >= 1,
                worker, log_carga,
            )
            assert cliente.llen("carga_org_lot") == 0
            assert cliente.llen("pub_institucional") == 0
            assert "ENSAIO_REGISTRO_CARGA_ORG_LOT_EXCLUSIVO" in (
                log_carga.read_text(encoding="utf-8")
            )
        assert cliente.llen("celery") == 0


@pytest.mark.django_db
def test_mensagens_pendentes_resistem_ao_reinicio_do_broker(tmp_path):
    """AOF temporário preserva as duas filas; workers retomam após reconexão."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    porta = _porta_livre()
    broker = f"redis://127.0.0.1:{porta}/0"
    cliente = redis.Redis.from_url(broker)
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "GPP_ENSAIO_BROKER_URL": broker,
        "GPP_ENSAIO_BEAT_SCHEDULE_FILE": str(tmp_path / "beat-persistente"),
        "CELERY_BROKER_URL": broker,
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
        "--save", "", "--appendonly", "yes", "--appendfsync", "always",
        "--dir", str(tmp_path),
    ]

    def pronto():
        try:
            return cliente.ping()
        except redis.RedisError:
            return False

    with _executar_processo(
        comando_redis, ambiente, tmp_path / "redis-antes.log"
    ) as servidor:
        _aguardar(pronto, servidor, tmp_path / "redis-antes.log")
        log_beat = tmp_path / "beat-persistente.log"
        with _executar_processo([
            sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
            "beat-duplo",
        ], ambiente, log_beat) as beat:
            _aguardar(
                lambda: cliente.llen("carga_org_lot") >= 1
                and cliente.llen("pub_institucional") >= 1,
                beat, log_beat,
            )
        assert cliente.llen("celery") == 0

    with _executar_processo(
        comando_redis, ambiente, tmp_path / "redis-depois.log"
    ) as servidor:
        _aguardar(pronto, servidor, tmp_path / "redis-depois.log")
        assert cliente.llen("carga_org_lot") >= 1
        assert cliente.llen("pub_institucional") >= 1
        for modo, chave, fila in [
            ("worker", "ensaio:publicacoes:processados", "pub_institucional"),
            ("worker-carga", "ensaio:carga:processados", "carga_org_lot"),
        ]:
            log_worker = tmp_path / f"{modo}-persistente.log"
            with _executar_processo([
                sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner",
                modo,
            ], ambiente, log_worker) as worker:
                _aguardar(
                    lambda chave_atual=chave: int(
                        cliente.get(chave_atual) or 0
                    ) >= 1,
                    worker, log_worker,
                )
                assert cliente.llen(fila) == 0
        assert cliente.llen("celery") == 0
