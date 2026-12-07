"""Permissões auxiliares não podem falhar depois de gravar ou enfileirar."""

import ast
import inspect
from unittest.mock import patch
from uuid import uuid4

import pytest
from rest_framework.test import APIRequestFactory

from apps.pub_institucional import visoes
from apps.pub_institucional.models import (
    ColetaMensalEdocs, CompetenciaEdocs, DivergenciaPatriarcaEdocs,
    EventoAuditoriaColetaMensalEdocs, EventoAuditoriaPatriarcaEdocs,
    EventoAuditoriaPreferenciaEflow, PatriarcaEdocs, PreferenciaExibicaoEflow, Publicacao,
)
from apps.pub_institucional.services import edocs_mensal, patriarcas_edocs
from apps.pub_institucional.tests.test_patriarcas_edocs import ClienteSimulado, registro_remoto
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}
CASOS = ("mensal", "reencaminhar", "decidir", "preferencia_get", "preferencia_patch")


def _estado():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        CompetenciaEdocs, ColetaMensalEdocs, EventoAuditoriaColetaMensalEdocs,
        PatriarcaEdocs, DivergenciaPatriarcaEdocs, EventoAuditoriaPatriarcaEdocs,
        PreferenciaExibicaoEflow, EventoAuditoriaPreferenciaEflow,
    )]


def _preparar(caso):
    ator = patriarcas_edocs.AtorAuditoriaEdocs(700002, "Preparador")
    PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla="PM", nome="Município do ensaio", tipo_agente=5,
        descricao_tipo_agente="Organizacao", coletar_detalhes=True,
    )
    pk = None
    if caso in {"mensal", "reencaminhar"}:
        visao = visoes.VisaoColetaMensalEdocs
        acao, metodo = ("create" if caso == "mensal" else "reencaminhar"), "post"
        caminho = "/api/pub-institucional/coletas-mensais-edocs/"
        dados = {"ano": 2024, "mes": 1}
        permissao = "solicitar_coleta_mensal_edocs"
        esperado = 202
        if caso == "reencaminhar":
            coleta = edocs_mensal.solicitar_coleta_mensal_edocs(ano=2024, mes=1, ator=ator, agendar=False)
            pk = coleta.pk
            caminho += f"{pk}/reencaminhar/"
            dados = {}
    elif caso == "decidir":
        coleta = patriarcas_edocs.sincronizar_patriarcas_edocs(
            ator=ator, cliente=ClienteSimulado([registro_remoto()]),
        )
        pk = coleta.divergencias.get(comparacao="NOVO").pk
        visao, acao, metodo = visoes.VisaoDivergenciaPatriarcaEdocs, "decidir", "post"
        caminho = f"/api/pub-institucional/divergencias/{pk}/decidir/"
        dados = {"decisao": "ADICIONAR", "justificativa": "Cadastro conferido."}
        permissao, esperado = "revisar_patriarcas_edocs", 200
    else:
        visao, acao = visoes.VisaoPreferenciaExibicaoEflow, "minha"
        metodo = "get" if caso == "preferencia_get" else "patch"
        caminho = "/api/pub-institucional/preferencias-eflow/minha/"
        dados = {} if metodo == "get" else {"perfil_preferido": "COMPLETO_TECNICO"}
        permissao = "view_preferenciaexibicaoeflow" if metodo == "get" else "alterar_preferencia_exibicao_eflow"
        esperado = 200
    return visao, acao, metodo, caminho, dados, pk, permissao, esperado


def _executar(settings, entrada, decidir):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    visao, acao, metodo, caminho, dados, pk, permissao, _esperado = entrada
    request = getattr(APIRequestFactory(), metodo)(caminho, dados, format="json")
    request.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", side_effect=decidir,
    ) as consultar:
        resposta = visao.as_view({metodo: acao})(request, **({"pk": pk} if pk else {}))
    assert consultar.call_args_list[0].kwargs["permissao"] == permissao
    return resposta


@pytest.mark.parametrize("caso", CASOS)
def test_falha_auxiliar_antes_de_gravar_agendar_ou_inicializar_preferencia(
    settings, caso, django_capture_on_commit_callbacks,
):
    entrada = _preparar(caso)
    anterior = _estado()
    with patch.object(edocs_mensal, "signature") as agendar:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            resposta = _executar(settings, entrada, [DECISAO, IAMIndisponivel()])
    assert resposta.status_code == 503, resposta.data
    agendar.assert_not_called()
    assert callbacks == []
    assert _estado() == anterior


@pytest.mark.parametrize("caso", CASOS)
def test_sucesso_nao_consulta_iam_depois_de_persistir(settings, caso, django_capture_on_commit_callbacks):
    entrada = _preparar(caso)
    anterior = _estado()

    def decidir(**_kwargs):
        assert _estado() == anterior, "consulta IAM tardia após persistir"
        return DECISAO

    with patch.object(edocs_mensal, "signature") as agendar:
        with django_capture_on_commit_callbacks(execute=True):
            resposta = _executar(settings, entrada, decidir)
    assert resposta.status_code == entrada[-1], resposta.data
    if caso in {"mensal", "reencaminhar"}:
        agendar.return_value.delay.assert_called_once_with()
    else:
        agendar.assert_not_called()


@pytest.mark.parametrize("caso", ["mensal", "reencaminhar", "decidir", "preferencia_patch"])
def test_negativa_da_propria_acao_auxiliar_interrompe_antes_de_persistir(settings, caso):
    entrada = _preparar(caso)
    anterior = _estado()
    resposta = _executar(settings, entrada, [DECISAO, PermissaoIAMNegada()])
    assert resposta.status_code == 403, resposta.data
    assert _estado() == anterior


def test_somente_composicao_local_consulta_permissoes_de_apresentacao():
    arvore = ast.parse(inspect.getsource(visoes))
    consumidores = []
    for classe in (item for item in arvore.body if isinstance(item, ast.ClassDef)):
        for chamada in ast.walk(classe):
            if isinstance(chamada, ast.Call) and isinstance(chamada.func, ast.Name):
                if chamada.func.id == "pode_acao_adicional":
                    consumidores.append(classe.name)
    assert consumidores == ["MixinPermissaoPorAcao"]


@pytest.mark.parametrize("negar_previa", [True, False])
def test_previa_interrompe_em_negativa_propria_mas_nao_exige_acao_auxiliar(settings, negar_previa):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    publicacao = Publicacao.objects.create(titulo="Prévia", ano_referencia=2024, mes_referencia=1)
    request = APIRequestFactory().get(f"/api/pub-institucional/publicacoes/{publicacao.pk}/previa/")
    request.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    consultas = []

    def decidir(**kwargs):
        permissao = kwargs["permissao"]
        if permissao == "visualizar_previa_publicacao":
            consultas.append(permissao)
            if len(consultas) == 2 and negar_previa:
                raise PermissaoIAMNegada()
        if permissao == "calcular_publicacao":
            raise PermissaoIAMNegada()
        return DECISAO

    with patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", side_effect=decidir):
        resposta = visoes.VisaoPublicacao.as_view({"get": "previa"})(request, pk=publicacao.pk)
    assert len(consultas) == 2
    assert resposta.status_code == (403 if negar_previa else 200), resposta.data
    if negar_previa:
        assert "id" not in resposta.data
    else:
        assert resposta["Cache-Control"] == "private, no-store"
