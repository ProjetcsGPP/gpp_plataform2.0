"""Falhas pós-commit de despacho não invalidam uma revisão mensal persistida."""

import base64
import json
import os
import socket
import subprocess
import sys
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import patch

import pytest
import redis
from django.db import connection
from django.utils import timezone
from kombu.exceptions import OperationalError
from rest_framework.test import APIRequestFactory

from apps.accounts.tests.test_celery_publicacoes_piloto import _aguardar, _executar_processo
from apps.pub_institucional.models import ColetaMensalEdocs, CompetenciaEdocs, EventoAuditoriaColetaMensalEdocs
from apps.pub_institucional.services import despacho_coleta_edocs, edocs_mensal
from apps.pub_institucional.services.patriarcas_edocs import AtorAuditoriaEdocs
from apps.pub_institucional.tasks import recuperar_coletas_mensais_edocs
from apps.pub_institucional.tests.test_atomicidade_coletas import _post
from apps.pub_institucional.tests.test_edocs_mensal import ID_PATRIARCA
from apps.pub_institucional.models import PatriarcaEdocs
from apps.pub_institucional.visoes import VisaoColetaMensalEdocs
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida

pytestmark = pytest.mark.django_db(transaction=True)
CANARIO = "redis://usuario:segredo-sintetico@destino-invalido/0"


@pytest.fixture
def patriarca_despacho():
    return PatriarcaEdocs.objects.create(
        id_externo=ID_PATRIARCA, sigla="PMBJN", nome="Bom Jesus do Norte",
        tipo_agente=5, descricao_tipo_agente="Organizacao", coletar_detalhes=True,
    )


def _entrada(acao):
    if acao == "create":
        return {}, {"ano": 2024, "mes": 9}
    coleta = edocs_mensal.solicitar_coleta_mensal_edocs(
        ano=2024, mes=9, ator=AtorAuditoriaEdocs(700002, "Criador"), agendar=False,
    )
    return {"acao": "reencaminhar", "pk": coleta.pk}, {}


@pytest.mark.parametrize("acao", ["create", "reencaminhar"])
@pytest.mark.parametrize("erro", [OperationalError, RuntimeError])
@pytest.mark.parametrize("na_fabrica", [False, True])
def test_falha_de_despacho_preserva_202_revisao_e_auditoria(
    settings, patriarca_despacho, acao, erro, na_fabrica, caplog,
):
    kwargs, dados = _entrada(acao)
    with patch.object(edocs_mensal, "signature") as assinatura:
        if na_fabrica:
            assinatura.side_effect = erro(CANARIO)
        else:
            assinatura.return_value.delay.side_effect = erro(CANARIO)
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", dados, **kwargs)
    assert resposta.status_code == 202
    coleta = ColetaMensalEdocs.objects.get(pk=resposta.data["id"])
    assert (coleta.revisao, coleta.situacao) == (1, "SOLICITADA")
    assert coleta.patriarcas_solicitados[0]["id"] == patriarca_despacho.pk
    assert coleta.criado_por_id == (700001 if acao == "create" else 700002)
    assert coleta.atualizado_por_id == 700001
    assert ColetaMensalEdocs.objects.count() == CompetenciaEdocs.objects.count() == 1
    evento = coleta.eventos_auditoria.get(tipo_evento="DESPACHO_PENDENTE")
    assert evento.metadados == {"versao": 1, "origem": "API"}
    assert evento.criado_por_id is None
    assert "PUBLICACOES_DESPACHO_COLETA_NAO_CONFIRMADO" in caplog.text
    assert CANARIO not in caplog.text + str(resposta.data) + evento.mensagem + str(evento.metadados)


@pytest.mark.parametrize("acao", ["create", "reencaminhar"])
def test_falha_serializacao_desfaz_gravacao_e_nao_despacha(settings, patriarca_despacho, acao):
    kwargs, dados = _entrada(acao)
    anterior = list(ColetaMensalEdocs.objects.values())
    eventos = list(EventoAuditoriaColetaMensalEdocs.objects.values())
    with (
        patch.object(VisaoColetaMensalEdocs, "get_serializer", side_effect=RuntimeError("resposta invalida")),
        patch.object(edocs_mensal, "signature") as assinatura,
    ):
        with pytest.raises(RuntimeError, match="resposta invalida"):
            _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", dados, **kwargs)
        assinatura.assert_not_called()
    assert list(ColetaMensalEdocs.objects.values()) == anterior
    assert list(EventoAuditoriaColetaMensalEdocs.objects.values()) == eventos
    assert CompetenciaEdocs.objects.count() == (0 if acao == "create" else 1)


def test_monitor_continua_e_reencaminha_mesmas_revisoes(settings, patriarca_despacho):
    settings.GPP_EDOCS_REQUEST_STALE_SECONDS = 120
    for mes in (8, 9):
        edocs_mensal.solicitar_coleta_mensal_edocs(ano=2024, mes=mes, agendar=False)
    ids = set(ColetaMensalEdocs.objects.values_list("pk", flat=True))
    ColetaMensalEdocs.objects.update(atualizado_em=timezone.now() - timedelta(minutes=3))
    with patch.object(edocs_mensal, "signature") as assinatura:
        assinatura.return_value.delay.side_effect = OperationalError(CANARIO)
        assert recuperar_coletas_mensais_edocs.run() == {"encontradas": 2, "reencaminhadas": 2}
    assert set(ColetaMensalEdocs.objects.values_list("pk", flat=True)) == ids
    assert set(ColetaMensalEdocs.objects.values_list("revisao", "situacao")) == {(1, "SOLICITADA")}
    eventos = EventoAuditoriaColetaMensalEdocs.objects.filter(tipo_evento="DESPACHO_PENDENTE")
    assert eventos.count() == 2
    assert all(evento.metadados == {"versao": 1, "origem": "MONITOR"} for evento in eventos)


@pytest.mark.parametrize("situacao", ["EXECUTANDO", "SUCESSO", "ERRO"])
def test_publish_ambiguo_nao_regride_coleta(settings, patriarca_despacho, situacao):
    retrato = []

    def publicar():
        ColetaMensalEdocs.objects.update(situacao=situacao, mensagem_erro="Estado corrente preservado")
        retrato.extend(ColetaMensalEdocs.objects.values())
        raise OperationalError(CANARIO)

    with patch.object(edocs_mensal, "signature") as assinatura:
        assinatura.return_value.delay.side_effect = publicar
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {"ano": 2024, "mes": 9})
        assert resposta.status_code == 202
    assert list(ColetaMensalEdocs.objects.values()) == retrato
    assert EventoAuditoriaColetaMensalEdocs.objects.filter(tipo_evento="DESPACHO_PENDENTE").count() == 1


@pytest.mark.parametrize("sql", [False, True])
def test_falha_da_auditoria_de_despacho_nao_desfaz_aceite(settings, patriarca_despacho, sql, caplog):
    original = EventoAuditoriaColetaMensalEdocs.objects.create

    def auditar(**dados):
        if dados.get("tipo_evento") == "DESPACHO_PENDENTE":
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError(CANARIO)
        return original(**dados)

    with (
        patch.object(edocs_mensal, "signature") as assinatura,
        patch.object(EventoAuditoriaColetaMensalEdocs.objects, "create", side_effect=auditar),
    ):
        assinatura.return_value.delay.side_effect = OperationalError(CANARIO)
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {"ano": 2024, "mes": 9})
    assert resposta.status_code == 202
    assert ColetaMensalEdocs.objects.get().situacao == "SOLICITADA"
    assert EventoAuditoriaColetaMensalEdocs.objects.get().tipo_evento == "SOLICITADA"
    assert "PUBLICACOES_AUDITORIA_DESPACHO_INDISPONIVEL" in caplog.text
    assert CANARIO not in caplog.text


def test_log_indisponivel_nao_impede_auditoria(settings, patriarca_despacho):
    with (
        patch.object(edocs_mensal, "signature") as assinatura,
        patch.object(despacho_coleta_edocs.logger, "error", side_effect=RuntimeError(CANARIO)),
    ):
        assinatura.return_value.delay.side_effect = OperationalError(CANARIO)
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {"ano": 2024, "mes": 9})
        assert resposta.status_code == 202
    assert EventoAuditoriaColetaMensalEdocs.objects.filter(tipo_evento="DESPACHO_PENDENTE").count() == 1


@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_negativa_iam_nao_grava_nem_despacha(settings, patriarca_despacho, falha, status):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    requisicao = APIRequestFactory().post("/api/pub-institucional/coletas-mensais-edocs/", {"ano": 2024, "mes": 9})
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with (
        patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", side_effect=falha()),
        patch.object(edocs_mensal, "signature") as assinatura,
    ):
        assert VisaoColetaMensalEdocs.as_view({"post": "create"})(requisicao).status_code == status
        assinatura.assert_not_called()
    assert not ColetaMensalEdocs.objects.exists()
    assert not EventoAuditoriaColetaMensalEdocs.objects.exists()


@pytest.mark.parametrize("origem", ["OUTRA", "API\n"])
def test_origem_invalida_nao_despacha(origem):
    with patch.object(edocs_mensal, "signature") as assinatura:
        with pytest.raises(ValueError, match="Origem de despacho inválida"):
            despacho_coleta_edocs.despachar_coleta_mensal_edocs(1, publicador=assinatura, origem=origem)
        assinatura.assert_not_called()


@pytest.fixture
def broker_proprio():
    # Reserva a porta sem listen: a prova de conexão recusada não pode encontrar
    # um Redis alheio entre a escolha da porta e a falha do publicador.
    reserva = socket.socket()
    reserva.bind(("127.0.0.1", 0))
    porta = reserva.getsockname()[1]
    assert porta != 6379
    broker = f"redis://127.0.0.1:{porta}/0"
    ambiente = os.environ.copy()
    ambiente.update({
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform", "GPP_ENSAIO_BROKER_URL": broker,
        "CELERY_BROKER_URL": broker, "CELERY_BROKER_READ_URL": broker, "CELERY_BROKER_WRITE_URL": broker,
        "GPP_ENSAIO_USUARIO_ID": "700001",
    })
    cliente = redis.Redis.from_url(broker, socket_connect_timeout=1, socket_timeout=1)
    try:
        yield SimpleNamespace(porta=porta, ambiente=ambiente, cliente=cliente, reserva=reserva)
    finally:
        reserva.close()
        cliente.close()


def _publicador_no_runner(broker_proprio):
    def assinatura(nome, *, args):
        assert nome == "pub_institucional.processar_coleta_mensal_edocs"

        def publicar():
            ambiente = {**broker_proprio.ambiente, "GPP_ENSAIO_COLETA_ID": args[0]}
            resultado = subprocess.run([
                sys.executable, "-m", "apps.pub_institucional.tests.despacho_ensaio_runner", "publicar",
            ], env=ambiente, capture_output=True, text=True, timeout=10, check=False)
            if resultado.returncode:
                raise OperationalError("Publicador de ensaio indisponível; saída redigida")

        return SimpleNamespace(delay=publicar)
    return assinatura


@pytest.mark.parametrize("revogada", [False, True])
def test_redis_worker_recuperam_mesma_revisao_com_guarda_iam(
    settings, patriarca_despacho, tmp_path, broker_proprio, revogada,
):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    assinatura = _publicador_no_runner(broker_proprio)
    with patch.object(edocs_mensal, "signature", side_effect=assinatura):
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {"ano": 2024, "mes": 9})
    assert resposta.status_code == 202
    coleta = ColetaMensalEdocs.objects.get(pk=resposta.data["id"])
    assert coleta.eventos_auditoria.filter(tipo_evento="DESPACHO_PENDENTE").count() == 1
    ambiente = {**broker_proprio.ambiente, "GPP_ENSAIO_COLETA_ID": str(coleta.pk)}
    ambiente["GPP_ENSAIO_AUTORIZACAO_REVOGADA"] = "1" if revogada else "0"
    comando_redis = [
        "redis-server", "--bind", "127.0.0.1", "--port", str(broker_proprio.porta),
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ]
    broker_proprio.reserva.close()
    log_redis = tmp_path / "redis.log"
    with _executar_processo(comando_redis, ambiente, log_redis) as servidor:
        def pronto():
            if servidor.poll() is not None or "Ready to accept connections" not in log_redis.read_text():
                return False
            try:
                return broker_proprio.cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(pronto, servidor, log_redis)
        ColetaMensalEdocs.objects.filter(pk=coleta.pk).update(
            atualizado_em=timezone.now() - timedelta(minutes=3),
        )
        with patch.object(edocs_mensal, "signature", side_effect=assinatura):
            assert recuperar_coletas_mensais_edocs.run() == {"encontradas": 1, "reencaminhadas": 1}
        mensagem = json.loads(broker_proprio.cliente.lindex("pub_institucional", 0))
        assert mensagem["headers"]["task"] == "pub_institucional.processar_coleta_mensal_edocs"
        assert json.loads(base64.b64decode(mensagem["body"]))[0] == [str(coleta.pk)]
        assert broker_proprio.cliente.llen("celery") == broker_proprio.cliente.llen("carga_org_lot") == 0
        comando_worker = [sys.executable, "-m", "apps.pub_institucional.tests.despacho_ensaio_runner", "worker"]
        log_worker = tmp_path / "worker.log"
        with _executar_processo(comando_worker, ambiente, log_worker) as worker:
            _aguardar(
                lambda: int(broker_proprio.cliente.get("ensaio:despacho:execucoes:terminadas") or 0) == 1,
                worker, log_worker, prazo=25,
            )
            coleta.refresh_from_db()
            assert coleta.situacao == ("ERRO" if revogada else "SUCESSO")
            assert coleta.fontes_brutas.count() == (0 if revogada else 5)
            assert coleta.codigo_erro == ("AutorizacaoColetaRevogada" if revogada else "")
            # Reentrega simulada no broker, não novo pedido HTTP/competência.
            with patch.object(edocs_mensal, "signature", side_effect=assinatura):
                edocs_mensal._agendar_processamento(coleta.pk)
            _aguardar(
                lambda: int(broker_proprio.cliente.get("ensaio:despacho:execucoes:terminadas") or 0) == 2,
                worker, log_worker,
            )
            assert int(broker_proprio.cliente.get("ensaio:despacho:edocs:catalogos") or 0) == (0 if revogada else 1)
            assert int(broker_proprio.cliente.get("ensaio:despacho:iam:decisoes") or 0) >= 1
        coleta.refresh_from_db()
        assert coleta.fontes_brutas.count() == (0 if revogada else 5)
        assert coleta.eventos_auditoria.filter(tipo_evento="EXECUCAO_INICIADA").count() == 1
        assert ColetaMensalEdocs.objects.count() == 1
        assert coleta.revisao == 1


@pytest.mark.parametrize("falha", ["porta_compartilhada", "leitura_divergente", "banco_divergente"])
def test_runner_recusa_destino_indevido_sem_publicar(broker_proprio, falha):
    ambiente = dict(broker_proprio.ambiente)
    if falha == "porta_compartilhada":
        for variavel in (
            "GPP_ENSAIO_BROKER_URL", "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
        ):
            ambiente[variavel] = "redis://127.0.0.1:6379/0"
    elif falha == "leitura_divergente":
        ambiente["CELERY_BROKER_READ_URL"] = "redis://127.0.0.1:6379/0"
    else:
        ambiente["GPP_ENSAIO_TEST_DB_NAME"] = "banco-nao-autorizado"
    resultado = subprocess.run([
        sys.executable, "-m", "apps.pub_institucional.tests.despacho_ensaio_runner", "publicar",
    ], env=ambiente, capture_output=True, text=True, timeout=5, check=False)
    assert resultado.returncode == 1
    assert "Ensaio não concluído" in resultado.stderr
    assert "redis://" not in resultado.stderr
