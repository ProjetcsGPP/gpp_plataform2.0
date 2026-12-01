"""Inclusão explícita em lote sem dispensar campos, comentários ou auditoria."""

from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from django.urls import resolve
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    DivergenciaPatriarcaEdocs, EventoAuditoriaPatriarcaEdocs, PatriarcaEdocs,
)
from apps.pub_institucional.services import patriarcas_edocs as catalogo
from apps.pub_institucional.tests.test_patriarcas_edocs import ClienteSimulado, registro_remoto
from apps.pub_institucional.visoes import VisaoColetaPatriarcasEdocs
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida

pytestmark = pytest.mark.django_db
ATOR = catalogo.AtorAuditoriaEdocs(700002, "Coletor")


@pytest.fixture
def coleta():
    return catalogo.sincronizar_patriarcas_edocs(
        ator=ATOR, cliente=ClienteSimulado([
            registro_remoto(id=str(UUID(int=indice)), nome=f"Patriarca {indice}", sigla=f"P{indice}")
            for indice in (1, 2, 3)
        ]),
    )


def _incluir(settings, coleta_id, dados=None, falha=None):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = f"/api/pub-institucional/coletas/{coleta_id}/incluir-novos/"
    assert resolve(caminho).func.cls is VisaoColetaPatriarcasEdocs
    requisicao = APIRequestFactory().post(
        caminho, dados if dados is not None else {"justificativa": "Comentário do gestor."}, format="json",
    )
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": 700001, "usuario_nome": "Gestor IAM"}, side_effect=falha,
    ) as decidir:
        resposta = VisaoColetaPatriarcasEdocs.as_view({"post": "incluir_novos"})(requisicao, pk=coleta_id)
    assert decidir.call_args.kwargs["permissao"] == "revisar_patriarcas_edocs"
    return resposta


@pytest.mark.parametrize("coletar", [None, False, True])
def test_inclui_todos_novos_preserva_dados_obrigatorios_comentario_e_autoria(
    settings, coleta, coletar, django_capture_on_commit_callbacks, caplog,
):
    dados = {"justificativa": " Comentário comum preservado. ", "revisado_por_id": 999}
    if coletar is not None:
        dados["coletar_detalhes"] = coletar
    with caplog.at_level("INFO", logger=catalogo.__name__):
        with django_capture_on_commit_callbacks(execute=True):
            resposta = _incluir(settings, coleta.pk, dados)
            assert "EDOCS_PATRIARCAS_INCLUIDOS_EM_LOTE" not in caplog.text
        assert "EDOCS_PATRIARCAS_INCLUIDOS_EM_LOTE" in caplog.text
    assert resposta.status_code == 200, resposta.data
    assert resposta.data["quantidade_incluidos"] == 3
    assert resposta.data["coleta_id"] == str(coleta.pk)
    assert set(resposta.data["patriarcas_ids"]) == set(PatriarcaEdocs.objects.values_list("pk", flat=True))
    assert len(resposta.data["divergencias_ids"]) == 3
    for patriarca in PatriarcaEdocs.objects.all():
        assert patriarca.nome and patriarca.id_externo and patriarca.sigla
        assert (patriarca.tipo_agente, patriarca.descricao_tipo_agente) == (5, "Organizacao")
        assert patriarca.coletar_detalhes is bool(coletar)
        assert patriarca.criado_por_id == 700001
        divergencia = coleta.divergencias.get(patriarca=patriarca)
        assert divergencia.justificativa == "Comentário comum preservado."
        assert divergencia.revisado_por_id == 700001
        assert divergencia.decisao == "ADICIONAR"
        evento = divergencia.eventos_auditoria.get(tipo_evento="CATALOGO_INCLUIDO")
        assert evento.metadados["justificativa"] == divergencia.justificativa
        assert evento.criado_por_nome == "Gestor IAM"


@pytest.mark.parametrize("dados", [{}, {"justificativa": " "}])
def test_justificativa_obrigatoria_sem_inclusao_parcial(settings, coleta, dados):
    resposta = _incluir(settings, coleta.pk, dados)
    assert resposta.status_code == 400, resposta.data
    assert not PatriarcaEdocs.objects.exists()
    assert coleta.divergencias.filter(situacao="PENDENTE").count() == 3


def test_falha_no_segundo_item_desfaz_lote_inteiro_e_notificacoes(settings, coleta, django_capture_on_commit_callbacks):
    original = catalogo._criar_evento
    incluidos = 0

    def falhar(**kwargs):
        nonlocal incluidos
        evento = original(**kwargs)
        if kwargs["tipo_evento"] == "CATALOGO_INCLUIDO":
            incluidos += 1
            if incluidos == 2:
                raise RuntimeError("falha sintetica no segundo item")
        return evento

    with patch.object(catalogo, "_criar_evento", side_effect=falhar), django_capture_on_commit_callbacks() as callbacks:
        with pytest.raises(RuntimeError, match="segundo item"):
            _incluir(settings, coleta.pk)
    assert incluidos == 2
    assert callbacks == []
    assert not PatriarcaEdocs.objects.exists()
    assert coleta.divergencias.filter(situacao="PENDENTE", revisado_por_id__isnull=True).count() == 3
    assert not EventoAuditoriaPatriarcaEdocs.objects.filter(tipo_evento="CATALOGO_INCLUIDO").exists()


def test_divergencia_mais_recente_desfaz_ate_inclusoes_anteriores_no_lote(settings, coleta):
    catalogo.sincronizar_patriarcas_edocs(
        ator=ATOR, cliente=ClienteSimulado([registro_remoto(id=str(UUID(int=2)))]),
    )
    resposta = _incluir(settings, coleta.pk)
    assert resposta.status_code == 409, resposta.data
    assert not PatriarcaEdocs.objects.exists()
    assert coleta.divergencias.filter(situacao="PENDENTE").count() == 3


def test_lote_nao_reverte_manter_nem_aplica_alteracoes_ou_ausencias(settings, coleta):
    mantida = coleta.divergencias.get(id_externo=UUID(int=1))
    catalogo.aplicar_decisao_divergencia_patriarca(
        mantida.pk, decisao="MANTER", justificativa="Não incluir este.", ator=ATOR,
    )
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), nome="Existente", sigla="EX", tipo_agente=5, descricao_tipo_agente="Organizacao",
    )
    for comparacao in ("ALTERADO", "AUSENTE"):
        DivergenciaPatriarcaEdocs.objects.create(
            coleta=coleta, patriarca=patriarca, id_externo=patriarca.id_externo,
            comparacao=comparacao, dados_esperados={"versao": 1}, dados_observados={"nome": "Não aplicar"},
        )
    resposta = _incluir(settings, coleta.pk)
    assert resposta.status_code == 200, resposta.data
    assert resposta.data["quantidade_incluidos"] == 2
    mantida.refresh_from_db()
    patriarca.refresh_from_db()
    assert mantida.situacao == "MANTIDA"
    assert mantida.justificativa == "Não incluir este."
    assert patriarca.nome == "Existente" and patriarca.ativo
    assert coleta.divergencias.filter(comparacao__in=["ALTERADO", "AUSENTE"], situacao="PENDENTE").count() == 2


def test_repetir_lote_nao_duplica_e_retorna_conflito(settings, coleta):
    assert _incluir(settings, coleta.pk).status_code == 200
    resposta = _incluir(settings, coleta.pk)
    assert resposta.status_code == 409
    assert PatriarcaEdocs.objects.count() == 3
    assert EventoAuditoriaPatriarcaEdocs.objects.filter(tipo_evento="CATALOGO_INCLUIDO").count() == 3


def test_coleta_inexistente_retorna_404(settings):
    assert _incluir(settings, uuid4()).status_code == 404
    assert not PatriarcaEdocs.objects.exists()


@pytest.mark.parametrize("situacao", ["EM_EXECUCAO", "FALHOU"])
def test_coleta_nao_concluida_nao_permite_lote(settings, coleta, situacao):
    coleta.situacao = situacao
    coleta.save()
    assert _incluir(settings, coleta.pk).status_code == 409
    assert not PatriarcaEdocs.objects.exists()


@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_sem_decisao_iam_valida_nao_inclui_nem_cria_auditoria_de_sucesso(settings, coleta, falha, status):
    resposta = _incluir(settings, coleta.pk, falha=falha())
    assert resposta.status_code == status
    assert not PatriarcaEdocs.objects.exists()
    assert not coleta.eventos_auditoria.filter(tipo_evento="CATALOGO_INCLUIDO").exists()


@pytest.mark.parametrize("cookie", ["gpp_session_PORTAL", "gpp_session_CARGA_ORG_LOT", "gpp_session_PUB"])
def test_cookie_precisa_ser_exatamente_da_aplicacao(settings, coleta, cookie):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = f"/api/pub-institucional/coletas/{coleta.pk}/incluir-novos/"
    requisicao = APIRequestFactory().post(caminho, {"justificativa": "Comentário."}, format="json")
    requisicao.COOKIES[cookie] = "sessao-sintetica"
    with patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto") as decidir:
        resposta = VisaoColetaPatriarcasEdocs.as_view({"post": "incluir_novos"})(requisicao, pk=coleta.pk)
    assert resposta.status_code == 401
    decidir.assert_not_called()
    assert not PatriarcaEdocs.objects.exists()


def test_openapi_documenta_cookie_proprio_justificativa_obrigatoria_e_resumo():
    esquema = SchemaGenerator().get_schema(request=None, public=True)
    operacao = esquema["paths"]["/api/pub-institucional/coletas/{id}/incluir-novos/"]["post"]
    assert operacao["security"] == [{"publicacoesAuth": []}]
    componentes = esquema["components"]["schemas"]
    entrada = componentes["SerializadorInclusaoLotePatriarcas"]
    assert "justificativa" in entrada["required"]
    saida = componentes["SerializadorResultadoInclusaoLotePatriarcas"]
    assert set(saida["properties"]) == {
        "coleta_id", "quantidade_incluidos", "patriarcas_ids", "divergencias_ids",
    }
