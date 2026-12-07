"""Preparação local do envio: atomicidade e despacho posterior ao commit."""

from unittest.mock import patch

import pytest
from django.db import DatabaseError, connection
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import EnvioOrganogramaProdest, ImportacaoPlanilha
from apps.carga_org_lot.services import organogram_submission
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.services.workflow import AuditActor
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _estado, _executar
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha
from apps.carga_org_lot.views.organograma import EnvioOrganogramaProdestViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700002, "usuario_nome": "Gestor do envio"}


@pytest.fixture
def importacao(settings, patriarca, tipo_organograma, status_novo):
    resposta = _executar(settings, "upload", {
        "idpatriarca_id": patriarca.pk, "idtipocarga_id": tipo_organograma.pk, "arquivo": arquivo_planilha(),
    })
    assert resposta.status_code == 201
    return ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])


def _solicitar(settings, importacao, falha=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    request = APIRequestFactory().post("/api/carga-org-lot/envios-organograma-prodest/", {
        "idimportacaoplanilha_id": importacao.pk, "dry_run": True,
        "created_by_id": 999, "created_by_name": "Forjado",
    }, format="json")
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO, side_effect=falha):
        return EnvioOrganogramaProdestViewSet.as_view({"post": "create"})(request)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("entrada", ["api", "servico"])
@pytest.mark.parametrize("codigo", ["SOLICITACAO_RECEBIDA", "PAYLOAD_PREPARADO"])
@pytest.mark.parametrize("depois", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_evento_desfaz_toda_preparacao(
    settings, importacao, entrada, codigo, depois, sql, django_capture_on_commit_callbacks,
):
    anterior = _estado()
    original = organogram_submission.record_operational_event

    def registrar(*args, **kwargs):
        if kwargs["code"] != codigo:
            return original(*args, **kwargs)
        if depois:
            original(*args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica do evento operacional")

    with (
        patch.object(organogram_submission, "record_operational_event", registrar),
        patch("apps.carga_org_lot.views.organograma.processar_envio_organograma.delay") as despachar,
    ):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises((RuntimeError, DatabaseError)):
                if entrada == "api":
                    _solicitar(settings, importacao)
                else:
                    organogram_submission.prepare_organogram_submission(
                        importacao, dry_run=True, actor=AuditActor(700002, "Gestor"),
                    )
        assert callbacks == []
        despachar.assert_not_called()
    assert _estado() == anterior


def test_sucesso_202_somente_despacha_id_depois_do_commit(settings, importacao, django_capture_on_commit_callbacks):
    with patch("apps.carga_org_lot.views.organograma.processar_envio_organograma.delay") as despachar:
        with django_capture_on_commit_callbacks(execute=True):
            resposta = _solicitar(settings, importacao)
            assert resposta.status_code == 202, resposta.data
            despachar.assert_not_called()
        despachar.assert_called_once_with(resposta.data["idenvioorganograma"])
    envio = EnvioOrganogramaProdest.objects.get(pk=resposta.data["idenvioorganograma"])
    assert envio.strstatus == "SOLICITANDO"
    assert (envio.created_by_id, envio.created_by_name) == (700002, DECISAO["usuario_nome"])
    assert list(envio.eventos_integracao_prodest.order_by("pk").values_list("strcodigo", flat=True)) == [
        "SOLICITACAO_RECEBIDA", "PAYLOAD_PREPARADO",
    ]
    assert envio.idexternocarga is None


@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_iam_negativo_nao_prepara_nem_despacha(settings, importacao, falha, status):
    anterior = _estado()
    with patch("apps.carga_org_lot.views.organograma.processar_envio_organograma.delay") as despachar:
        assert _solicitar(settings, importacao, falha()).status_code == status
        despachar.assert_not_called()
    assert _estado() == anterior


def test_validacao_invalida_nao_prepara_envio(settings, importacao):
    relatorio = importacao.relatorio_validacao
    relatorio.strresultado = "INVALIDO"
    relatorio.save()
    anterior = _estado()
    with patch("apps.carga_org_lot.views.organograma.processar_envio_organograma.delay") as despachar:
        assert _solicitar(settings, importacao).status_code == 400
        despachar.assert_not_called()
    assert _estado() == anterior


@pytest.mark.django_db(transaction=True)
def test_falha_serializacao_http_desfaz_preparacao_e_callbacks(
    settings, importacao, django_capture_on_commit_callbacks,
):
    anterior = _estado()
    with (
        patch.object(EnvioOrganogramaProdestViewSet, "get_serializer", side_effect=RuntimeError("falha sintetica")),
        patch("apps.carga_org_lot.views.organograma.processar_envio_organograma.delay") as despachar,
    ):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises(RuntimeError):
                _solicitar(settings, importacao)
        assert callbacks == []
        despachar.assert_not_called()
    assert _estado() == anterior
