"""Despacho pós-commit não transforma solicitação aceita em rollback fictício."""

import base64
import json
import os
import sys
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
import redis
from celery import Celery
from django.db import connection
from django.utils import timezone
from kombu.exceptions import OperationalError

from apps.accounts.tests.test_celery_publicacoes_piloto import _aguardar, _executar_processo
from apps.accounts.tests.test_isolamento_proxy_tls import _porta_livre
from apps.carga_org_lot import tasks
from apps.carga_org_lot.models import (
    EnvioOrganogramaProdest, EventoIntegracaoProdest, ImportacaoPlanilha, Patriarca,
)
from apps.carga_org_lot.services import despacho_organograma
from apps.carga_org_lot.services.organogram_submission import prepare_organogram_submission
from apps.carga_org_lot.services.submission_claim import reservar_tentativa_externa
from apps.carga_org_lot.services.submission_workflow import build_submission_workflow
from apps.carga_org_lot.services.workflow import AuditActor
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _executar
from apps.carga_org_lot.tests.test_atomicidade_preparacao_envio import _solicitar
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha, conteudo_organograma

pytestmark = pytest.mark.django_db(transaction=True)
SEGREDO_SINTETICO = "redis://usuario:segredo-sintetico@destino-invalido/0"


@pytest.fixture
def importacao_despacho(settings, patriarca, tipo_organograma, status_novo):
    resposta = _executar(settings, "upload", {
        "idpatriarca_id": patriarca.pk, "idtipocarga_id": tipo_organograma.pk, "arquivo": arquivo_planilha(),
    })
    assert resposta.status_code == 201, resposta.data
    return ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])


@pytest.mark.parametrize("erro", [OperationalError, RuntimeError])
def test_falha_de_publish_preserva_202_identificador_e_auditoria(settings, importacao_despacho, erro, caplog):
    with patch.object(tasks.processar_envio_organograma, "delay", side_effect=erro(SEGREDO_SINTETICO)) as publicar:
        resposta = _solicitar(settings, importacao_despacho)
    assert resposta.status_code == 202
    publicar.assert_called_once_with(resposta.data["idenvioorganograma"])
    envio = EnvioOrganogramaProdest.objects.get(pk=resposta.data["idenvioorganograma"])
    assert envio.strstatus == "SOLICITANDO"
    assert envio.idexternocarga is None
    evento = envio.eventos_integracao_prodest.get(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO")
    assert evento.strvisibilidade == "TECNICA"
    assert evento.inthttpstatus is None
    assert evento.jsondetalhes == {"versao": 1, "origem": "API"}
    assert evento.created_by_id is None  # Falha do despachante, não uma nova ação do gestor.
    assert (envio.created_by_id, envio.created_by_name) == (700002, "Gestor do envio")
    assert "CARGA_DESPACHO_FILA_NAO_CONFIRMADO" in caplog.text
    assert SEGREDO_SINTETICO not in caplog.text + str(resposta.data) + str(evento.jsondetalhes) + evento.strmensagem


@pytest.mark.parametrize("estado", ["PROCESSANDO", "CONCLUIDO", "SITUACAO_REMOTA_INDETERMINADA"])
def test_erro_apos_publish_ambiguo_nao_regride_envio(settings, importacao_despacho, estado):
    retrato = {}

    def publicar(identificador):
        envio = EnvioOrganogramaProdest.objects.get(pk=identificador)
        envio.strstatus = estado
        envio.strfaseatual = "PROCESSAMENTO"
        envio.strmensagematual = "Estado mais recente do worker"
        envio.save()
        retrato.update(envio=envio, fluxo=build_submission_workflow(envio))
        raise OperationalError(SEGREDO_SINTETICO)

    with patch.object(tasks.processar_envio_organograma, "delay", side_effect=publicar):
        resposta = _solicitar(settings, importacao_despacho)
    assert resposta.status_code == 202
    envio = retrato["envio"]
    envio.refresh_from_db()
    assert envio.strstatus == estado
    assert envio.strmensagematual == "Estado mais recente do worker"
    assert build_submission_workflow(envio) == retrato["fluxo"]
    assert envio.eventos_integracao_prodest.filter(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO").count() == 1


@pytest.mark.parametrize("sql", [False, True])
def test_falha_da_auditoria_pos_commit_nao_perde_solicitacao(settings, importacao_despacho, sql, caplog):
    original = EventoIntegracaoProdest.objects.create

    def auditar(**campos):
        if campos.get("strcodigo") == "DESPACHO_FILA_NAO_CONFIRMADO":
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError(SEGREDO_SINTETICO)
        return original(**campos)

    with (
        patch.object(tasks.processar_envio_organograma, "delay", side_effect=OperationalError(SEGREDO_SINTETICO)),
        patch.object(EventoIntegracaoProdest.objects, "create", side_effect=auditar),
    ):
        resposta = _solicitar(settings, importacao_despacho)
    assert resposta.status_code == 202
    envio = EnvioOrganogramaProdest.objects.get(pk=resposta.data["idenvioorganograma"])
    assert envio.strstatus == "SOLICITANDO"
    assert envio.eventos_integracao_prodest.count() == 2
    assert "CARGA_AUDITORIA_DESPACHO_INDISPONIVEL" in caplog.text
    assert SEGREDO_SINTETICO not in caplog.text


def test_monitor_persiste_falha_e_recupera_mesmo_identificador(settings, importacao_despacho):
    with patch.object(tasks.processar_envio_organograma, "delay"):
        resposta = _solicitar(settings, importacao_despacho)
    identificador = resposta.data["idenvioorganograma"]
    with patch.object(tasks.processar_envio_organograma, "delay", side_effect=OperationalError(SEGREDO_SINTETICO)):
        resultado = tasks.monitorar_envios_organograma.run()
    assert resultado == {"agendados": 0, "despachos_nao_confirmados": 1}
    evento = EventoIntegracaoProdest.objects.get(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO")
    assert evento.jsondetalhes == {"versao": 1, "origem": "MONITOR"}
    with patch.object(tasks.processar_envio_organograma, "delay") as publicar:
        assert tasks.monitorar_envios_organograma.run() == {"agendados": 1}
        publicar.assert_called_once_with(identificador)
    assert EnvioOrganogramaProdest.objects.count() == 1
    assert EventoIntegracaoProdest.objects.filter(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO").count() == 1


def test_log_indisponivel_nao_impede_auditoria_ou_202(settings, importacao_despacho):
    with (
        patch.object(tasks.processar_envio_organograma, "delay", side_effect=OperationalError(SEGREDO_SINTETICO)),
        patch.object(despacho_organograma.logger, "error", side_effect=RuntimeError(SEGREDO_SINTETICO)),
    ):
        resposta = _solicitar(settings, importacao_despacho)
    assert resposta.status_code == 202
    assert EventoIntegracaoProdest.objects.get(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO").idenvioorganograma_id == (
        resposta.data["idenvioorganograma"]
    )


def test_monitor_continua_outros_envios_apos_falha(settings, importacao_despacho):
    primeiro = prepare_organogram_submission(importacao_despacho, dry_run=True, actor=AuditActor(700002, "Gestor"))
    outro_patriarca = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="OUTRO", strnome="Outro patriarca",
        idstatusprogresso=importacao_despacho.idstatusprogresso, datcriacao=timezone.now(),
    )
    resposta = _executar(settings, "upload", {
        "idpatriarca_id": outro_patriarca.pk, "idtipocarga_id": importacao_despacho.idtipocarga_id,
        "arquivo": arquivo_planilha(conteudo=conteudo_organograma(linhas=[
            (1, "Outro patriarca", "OUTRO"), ("1.1", "Secretaria de Administração", "SEMAD"),
        ])),
    })
    assert resposta.status_code == 201, resposta.data
    outra_importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    outro = prepare_organogram_submission(
        outra_importacao, dry_run=True, actor=AuditActor(700002, "Gestor"),
    )

    def publicar(identificador):
        if identificador == primeiro.pk:
            raise OperationalError(SEGREDO_SINTETICO)

    with patch.object(tasks.processar_envio_organograma, "delay", side_effect=publicar) as publicador:
        assert tasks.monitorar_envios_organograma.run() == {"agendados": 1, "despachos_nao_confirmados": 1}
    assert sorted(chamada.args[0] for chamada in publicador.call_args_list) == sorted([primeiro.pk, outro.pk])
    assert EventoIntegracaoProdest.objects.filter(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO").count() == 1


@pytest.mark.parametrize("origem", ["DESCONHECIDA", "API\n"])
def test_origem_invalida_nao_publica_nem_grava(origem):
    with patch.object(tasks.processar_envio_organograma, "delay") as publicar:
        with pytest.raises(ValueError, match="Origem de despacho inválida"):
            despacho_organograma.despachar_envio_organograma(1, publicador=publicar, origem=origem)
        publicar.assert_not_called()
    assert not EventoIntegracaoProdest.objects.exists()


@pytest.mark.parametrize("tentativa_previa", [False, True])
def test_redis_worker_recuperam_id_sem_repetir_post_externo(
    settings, importacao_despacho, tmp_path, tentativa_previa, broker_despacho,
):
    """Broker e task reais; decisão IAM e cliente PRODEST substituídos no runner."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"

    def publicar(identificador):
        return broker_despacho.app.send_task(
            "carga_org_lot.processar_envio_organograma", args=[identificador],
            queue="carga_org_lot", retry=False,
        )

    # Ainda não há Redis nesta porta: falha real de conexão, sem mock do broker.
    with patch.object(tasks.processar_envio_organograma, "delay", side_effect=publicar) as publicador:
        resposta = _solicitar(settings, importacao_despacho)
    assert resposta.status_code == 202
    identificador = resposta.data["idenvioorganograma"]
    publicador.assert_called_once_with(identificador)
    envio = EnvioOrganogramaProdest.objects.get(pk=identificador)
    assert envio.eventos_integracao_prodest.filter(strcodigo="DESPACHO_FILA_NAO_CONFIRMADO").count() == 1
    assert EnvioOrganogramaProdest.objects.count() == 1
    if tentativa_previa:
        # Representa uma tentativa externa prévia cuja resposta se perdeu.
        assert reservar_tentativa_externa(identificador, AuditActor(700002, "Gestor")) is None
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform", "GPP_ENSAIO_BROKER_URL": broker_despacho.broker,
        "CELERY_BROKER_URL": broker_despacho.broker, "GPP_ENSAIO_PRODEST_SEM_REDE": "1",
        "GPP_ENSAIO_ENVIO_ID": str(identificador), "GPP_ENSAIO_USUARIO_ID": "700002",
    })
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(broker_despacho.porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    log_redis = tmp_path / "redis.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def redis_pronto():
            try:
                return broker_despacho.cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(redis_pronto, servidor, log_redis)
        with patch.object(tasks.processar_envio_organograma, "delay", side_effect=publicar):
            assert tasks.monitorar_envios_organograma.run() == {"agendados": 1}
        mensagem = json.loads(broker_despacho.cliente.lindex("carga_org_lot", 0))
        assert mensagem["headers"]["task"] == "carga_org_lot.processar_envio_organograma"
        assert json.loads(base64.b64decode(mensagem["body"]))[0] == [identificador]
        assert broker_despacho.cliente.llen("celery") == broker_despacho.cliente.llen("pub_institucional") == 0
        log_worker = tmp_path / "worker.log"
        comando_worker = [sys.executable, "-m", "apps.accounts.tests.celery_ensaio_runner", "worker-carga"]
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            codigo = "REENVIO_AUTOMATICO_BLOQUEADO" if tentativa_previa else "ENVIO_EXTERNO_INICIADO"
            _aguardar(
                lambda: envio.eventos_integracao_prodest.filter(strcodigo=codigo).exists(),
                worker, log_worker, prazo=20,
            )
            if not tentativa_previa:
                # O cliente simulado lança falha após marcar a tentativa;
                # nunca chama a rede e não simula aceite da PRODEST.
                _aguardar(
                    lambda: int(broker_despacho.cliente.get("ensaio:carga:prodest:chamadas") or 0) == 1,
                    worker, log_worker,
                )
                EnvioOrganogramaProdest.objects.filter(pk=identificador).update(
                    datproximaconsulta=timezone.now() - timedelta(seconds=1),
                )
                with patch.object(tasks.processar_envio_organograma, "delay", side_effect=publicar):
                    assert tasks.monitorar_envios_organograma.run() == {"agendados": 1}
                _aguardar(
                    lambda: envio.eventos_integracao_prodest.filter(
                        strcodigo="REENVIO_AUTOMATICO_BLOQUEADO",
                    ).exists(), worker, log_worker,
                )
            assert int(broker_despacho.cliente.get("ensaio:carga:prodest:chamadas") or 0) == (
                0 if tentativa_previa else 1
            )
            assert int(broker_despacho.cliente.get("ensaio:carga:iam:decisoes") or 0) >= 1
        assert envio.eventos_integracao_prodest.filter(strcodigo="ENVIO_EXTERNO_INICIADO").count() == 1
        assert EnvioOrganogramaProdest.objects.count() == 1
        envio.refresh_from_db()
        assert envio.idexternocarga is None


@pytest.fixture
def broker_despacho(monkeypatch):
    """A URL do ambiente prevalece sobre o argumento broker do Celery."""
    porta = _porta_livre()
    assert porta != 6379
    broker = f"redis://127.0.0.1:{porta}/0"
    for variavel in ("CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"):
        monkeypatch.setenv(variavel, broker)
    cliente = redis.Redis.from_url(broker)
    app = Celery("ensaio-despacho", broker=broker, set_as_current=False)
    app.conf.update(
        task_always_eager=False, task_ignore_result=True,
        broker_transport_options={"socket_connect_timeout": 0.25, "socket_timeout": 1, "max_retries": 0},
    )
    try:
        conexao = app.connection_for_write()
        if not (
            app.conf.broker_url == broker and conexao.transport.driver_type == "redis"
            and conexao.hostname == "127.0.0.1" and conexao.port == porta
        ):
            raise AssertionError("Ensaio exige seu próprio Redis descartável")
        yield SimpleNamespace(broker=broker, porta=porta, app=app, cliente=cliente)
    finally:
        app.close()
        cliente.close()
