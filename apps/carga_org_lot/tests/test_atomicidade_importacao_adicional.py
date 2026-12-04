"""E5: inclusão adicional preserva conjunto, autoria e fronteira transacional."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import pytest
from django.apps import apps
from django.db import DatabaseError, close_old_connections, connection
from django.urls import resolve
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import ConjuntoLotacao, ImportacaoPlanilha
from apps.carga_org_lot.serializers import ImportacaoPlanilhaSerializer
from apps.carga_org_lot.services import lotacao_sets
from apps.carga_org_lot.services.cliente_iam import (
    IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida,
)
from apps.carga_org_lot.services.workflow import AuditActor
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha, conteudo_lotacao
from apps.carga_org_lot.views.conjuntos_lotacao import ConjuntoLotacaoViewSet
from apps.carga_org_lot.views.importacoes import ImportacaoPlanilhaViewSet

pytestmark = pytest.mark.django_db
ATOR = AuditActor(700001, "Gestor IAM")
DECISAO = {"usuario_id": ATOR.user_id, "usuario_nome": ATOR.user_name}


def _estado():
    return {modelo._meta.label: list(modelo.objects.order_by("pk").values())
            for modelo in apps.get_app_config("carga_org_lot").get_models()}


def _adicionar(conjunto, *, dados=None, falha=None, arquivo=None):
    caminho = f"/api/carga-org-lot/conjuntos-lotacao/{conjunto.pk}/importacoes/"
    assert resolve(caminho).func.cls is ConjuntoLotacaoViewSet
    entrada = {"arquivo": arquivo if arquivo is not None else arquivo_planilha(
        nome="adicional.xlsx", conteudo=conteudo_lotacao(),
    ), **(dados or {})}
    requisicao = APIRequestFactory().post(caminho, entrada, format="multipart")
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
               return_value=DECISAO, side_effect=falha) as decidir:
        resposta = ConjuntoLotacaoViewSet.as_view({"post": "adicionar_importacao"})(
            requisicao, pk=conjunto.pk,
        )
    assert decidir.call_count == 1
    assert decidir.call_args.kwargs["permissao"] == "add_importacaoplanilha"
    return resposta


@pytest.fixture
def estrutura(settings, patriarca, tipo_organograma, tipo_lotacao, status_novo):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    requisicao = APIRequestFactory().post("/api/carga-org-lot/importacoes/upload/", {
        "idpatriarca_id": patriarca.pk, "idtipocarga_id": tipo_organograma.pk,
        "arquivo": arquivo_planilha(),
    }, format="multipart")
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO):
        resposta = ImportacaoPlanilhaViewSet.as_view({"post": "upload"})(requisicao)
    assert resposta.status_code == 201
    organograma = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    conjunto = lotacao_sets.create_lotation_set(
        patriarca=patriarca, organograma=organograma, reference="Ensaio", actor=ATOR,
    )
    assert _adicionar(conjunto).status_code == 201
    conjunto.refresh_from_db()
    assert conjunto.strsituacao == "PRONTO_PARA_HOMOLOGACAO"
    return conjunto


def test_adicional_audita_ator_ignora_destinos_forjados_e_preserva_arquivo(estrutura):
    original = _estado()
    resposta = _adicionar(estrutura, dados={
        "idpatriarca_id": 99999999, "idimportacaoorganograma_id": 99999999,
        "idconjuntolotacao_id": 99999999, "created_by_id": 99999999,
        "created_by_name": "Forjado",
    })
    assert resposta.status_code == 201, resposta.data
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    assert (importacao.idpatriarca_id, importacao.idimportacaoorganograma_id,
            importacao.idconjuntolotacao_id) == (
        estrutura.idpatriarca_id, estrutura.idimportacaoorganograma_id, estrutura.pk,
    )
    assert importacao.strtipooperacaolotacao == "ACRESCIMO"
    assert hashlib.sha256(bytes(importacao.binconteudo)).hexdigest() == importacao.strhasharquivo
    assert importacao.inttamanhoarquivo == len(importacao.binconteudo)
    evento = estrutura.historico.get(
        stracao="PLANILHA_IMPORTADA", jsondetalhes__idimportacaoplanilha=importacao.pk,
    )
    assert all((obj.created_by_id, obj.created_by_name) == (ATOR.user_id, ATOR.user_name)
               for obj in (importacao, evento, *importacao.itens_lotacao.all()))
    assert len(original[ImportacaoPlanilha._meta.label]) + 1 == ImportacaoPlanilha.objects.count()


@pytest.mark.parametrize("falha,codigo", [
    (SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503),
])
def test_adicional_sem_decisao_iam_nao_grava(estrutura, falha, codigo):
    anterior = _estado()
    resposta = _adicionar(estrutura, falha=falha())
    assert resposta.status_code == codigo
    assert _estado() == anterior


@pytest.mark.parametrize("situacao", ["HOMOLOGADO", "ATIVO", "CANCELADO", "SUBSTITUIDO"])
def test_conjunto_fechado_recusa_planilha_sem_efeitos(estrutura, situacao):
    ConjuntoLotacao.objects.filter(pk=estrutura.pk).update(strsituacao=situacao)
    anterior = _estado()
    assert _adicionar(estrutura).status_code == 400
    assert _estado() == anterior


@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_evento_desfaz_toda_importacao_adicional(estrutura, sql):
    anterior = _estado()
    registrar = lotacao_sets._record_history

    def registrar_e_falhar(*args, **kwargs):
        evento = registrar(*args, **kwargs)
        if kwargs["action"] == "PLANILHA_IMPORTADA":
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("Falha sintética de auditoria")
        return evento

    with patch.object(lotacao_sets, "_record_history", side_effect=registrar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _adicionar(estrutura)
    assert _estado() == anterior


@pytest.mark.parametrize("fronteira", ["corpo", "resposta"])
def test_falha_na_resposta_nao_confirma_importacao_invisivel(estrutura, fronteira):
    anterior = _estado()
    alvo = (
        "apps.carga_org_lot.serializers.ImportacaoPlanilhaSerializer.to_representation"
        if fronteira == "corpo"
        else "rest_framework.response.Response.__init__"
    )
    with patch(alvo, side_effect=RuntimeError("Falha sintética ao compor resposta")):
        with pytest.raises(RuntimeError):
            _adicionar(estrutura)
    assert _estado() == anterior


@pytest.mark.parametrize("acao,tipo", [
    ("create", "organograma"), ("upload", "organograma"),
    ("criar_organograma_inicial", "organograma"),
    ("create", "lotacao"), ("upload", "lotacao"),
])
@pytest.mark.parametrize("fronteira", ["corpo", "cabecalhos", "resposta"])
def test_demais_entradas_nao_confirmam_importacao_se_a_resposta_falhar(
    estrutura, acao, tipo, fronteira,
):
    caminho = "/api/carga-org-lot/importacoes/"
    if acao != "create":
        caminho += acao.replace("_", "-") + "/"
    dados = {"idpatriarca_id": estrutura.idpatriarca_id, "idtipocarga_id": 3}
    if acao != "criar_organograma_inicial":
        dados["arquivo"] = arquivo_planilha()
    if tipo == "lotacao":
        dados.update(
            idtipocarga_id=4, idimportacaoorganograma_id=estrutura.idimportacaoorganograma_id,
            idconjuntolotacao_id=estrutura.pk,
            arquivo=arquivo_planilha(nome="lotacao.xlsx", conteudo=conteudo_lotacao()),
        )
    requisicao = APIRequestFactory().post(caminho, dados, format="multipart")
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    alvo = {
        "corpo": "apps.carga_org_lot.serializers.ImportacaoPlanilhaSerializer.to_representation",
        "cabecalhos": "apps.carga_org_lot.views.importacoes.ImportacaoPlanilhaViewSet.get_success_headers",
        "resposta": "rest_framework.response.Response.__init__",
    }[fronteira]
    anterior = _estado()
    with (
        patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO),
        patch(alvo, side_effect=RuntimeError("Falha sintética da resposta")),
    ):
        with pytest.raises(RuntimeError):
            ImportacaoPlanilhaViewSet.as_view({"post": acao})(requisicao)
    assert _estado() == anterior


def test_arquivo_rejeitado_preserva_evidencia_e_auditoria(estrutura):
    resposta = _adicionar(estrutura, arquivo=arquivo_planilha(conteudo=b"arquivo invalido"))
    assert resposta.status_code == 400
    importacao = estrutura.importacoes.order_by("-pk").first()
    assert importacao.strstatusimportacao == "REJEITADA"
    assert bytes(importacao.binconteudo) == b"arquivo invalido"
    assert importacao.relatorio_validacao is not None
    assert estrutura.historico.filter(
        stracao="PLANILHA_IMPORTADA", jsondetalhes__idimportacaoplanilha=importacao.pk,
    ).exists()


@pytest.mark.parametrize("acao", ["create", "upload"])
def test_rotas_de_importacao_tambem_rejeitam_lotacao_ilegivel(estrutura, acao):
    caminho = "/api/carga-org-lot/importacoes/" + ("upload/" if acao == "upload" else "")
    requisicao = APIRequestFactory().post(caminho, {
        "idpatriarca_id": estrutura.idpatriarca_id, "idtipocarga_id": 4,
        "idimportacaoorganograma_id": estrutura.idimportacaoorganograma_id,
        "idconjuntolotacao_id": estrutura.pk,
        "arquivo": arquivo_planilha(conteudo=b"arquivo invalido"),
    }, format="multipart")
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO):
        resposta = ImportacaoPlanilhaViewSet.as_view({"post": acao})(requisicao)
    assert resposta.status_code == 400
    assert estrutura.importacoes.order_by("-pk").first().strstatusimportacao == "REJEITADA"


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("transicao", ["homologate_lotation_set", "cancel_lotation_set"])
def test_fechamento_confirmado_apos_validacao_nao_permite_importacao(estrutura, transicao):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    validar = ImportacaoPlanilhaSerializer.validate
    confirmado = []

    def fechar():
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '5s'")
            getattr(lotacao_sets, transicao)(
                ConjuntoLotacao.objects.get(pk=estrutura.pk),
                justification="Fechamento concorrente confirmado.", actor=ATOR,
            )
        finally:
            connection.close()

    def validar_e_fechar(serializer, dados):
        resultado = validar(serializer, dados)
        with ThreadPoolExecutor(max_workers=1) as executor:
            executor.submit(fechar).result(timeout=10)
        confirmado.append(_estado())
        return resultado

    with patch.object(ImportacaoPlanilhaSerializer, "validate", validar_e_fechar):
        resposta = _adicionar(estrutura)
    assert resposta.status_code == 400
    assert _estado() == confirmado[0]
