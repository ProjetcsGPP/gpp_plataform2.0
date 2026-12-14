"""Importações locais: arquivo preservado, efeitos atômicos e identidade IAM."""

import hashlib
from unittest.mock import patch

import pytest
from django.apps import apps
from django.db import DatabaseError, connection
from django.urls import resolve
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import ImportacaoPlanilha, ItemOrganograma
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha, conteudo_organograma
from apps.carga_org_lot.views.importacoes import ImportacaoPlanilhaViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}


def _estado():
    return {modelo._meta.label: list(modelo.objects.order_by("pk").values())
            for modelo in apps.get_app_config("carga_org_lot").get_models()}


def _executar(settings, acao, dados=None, *, pk=None, metodo="post", multipart=True, ator=None, correlacao=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = "/api/carga-org-lot/importacoes/"
    if pk is not None:
        caminho += f"{pk}/"
    elif acao != "create":
        caminho += acao.replace("_", "-") + "/"
    assert resolve(caminho).func.cls is ImportacaoPlanilhaViewSet
    request = getattr(APIRequestFactory(), metodo)(
        caminho, dados or {}, format="multipart" if multipart else "json",
    )
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    if correlacao is not None:
        request.META["HTTP_X_CORRELATION_ID"] = correlacao
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=ator or DECISAO) as decidir:
        resposta = ImportacaoPlanilhaViewSet.as_view({metodo: acao})(request, **({"pk": pk} if pk else {}))
    assert decidir.call_count == 1
    return resposta


def _dados(patriarca, acao="upload"):
    dados = {"idpatriarca_id": patriarca.pk, "idtipocarga_id": 3, "strreferencia": "Ensaio"}
    if acao != "criar_organograma_inicial":
        dados["arquivo"] = arquivo_planilha()
    return dados


@pytest.fixture
def organograma(settings, patriarca, tipo_organograma, status_novo):
    resposta = _executar(settings, "upload", _dados(patriarca))
    assert resposta.status_code == 201, resposta.data
    return ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])


@pytest.mark.parametrize("acao", ["create", "upload", "criar_organograma_inicial"])
def test_importacao_de_organograma_audita_ator_e_preserva_arquivo(
    settings, patriarca, tipo_organograma, status_novo, acao,
):
    dados = _dados(patriarca, acao)
    dados.update(created_by_id=999, updated_by_id=999, created_by_name="Forjado")
    resposta = _executar(settings, acao, dados)
    assert resposta.status_code == 201, resposta.data
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    assert hashlib.sha256(bytes(importacao.binconteudo)).hexdigest() == importacao.strhasharquivo
    assert importacao.inttamanhoarquivo == len(importacao.binconteudo)
    assert importacao.itens_organograma.exists()
    evento = importacao.idprocessocargainicial.historico.order_by("-pk").first()
    assert evento.stracao == "ORGANOGRAMA_IMPORTADO"
    assert all((obj.created_by_id, obj.created_by_name) == (700001, "Gestor IAM")
               for obj in (importacao, evento, *importacao.itens_organograma.all()))


@pytest.mark.parametrize("acao", ["create", "upload", "criar_organograma_inicial"])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_historico_desfaz_arquivo_relatorio_itens_e_processo(
    settings, patriarca, tipo_organograma, status_novo, acao, sql,
):
    anterior = _estado()
    original = workflow._record_history

    def registrar_e_falhar(*args, **kwargs):
        resultado = original(*args, **kwargs)
        if kwargs.get("action") == "ORGANOGRAMA_IMPORTADO":
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica apos historico")
        return resultado

    with patch.object(workflow, "_record_history", side_effect=registrar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, acao, _dados(patriarca, acao))
    assert _estado() == anterior


def test_planilha_rejeitada_preserva_diagnostico_nao_e_rollback(settings, patriarca, tipo_organograma, status_novo):
    dados = _dados(patriarca)
    dados["arquivo"] = arquivo_planilha(conteudo=conteudo_organograma(cabecalho=("Numero", "Invalido", "Sigla")))
    resposta = _executar(settings, "upload", dados)
    assert resposta.status_code == 400, resposta.data
    importacao = ImportacaoPlanilha.objects.get()
    assert importacao.strstatusimportacao == "REJEITADA"
    assert importacao.relatorio_validacao.strresultado == "INVALIDO"
    assert not importacao.itens_organograma.exists()
    assert importacao.idprocessocargainicial.historico.filter(stracao="ORGANOGRAMA_REJEITADO").exists()


@pytest.mark.parametrize("metodo,acao", [("put", "update"), ("patch", "partial_update")])
def test_editar_referencia_preserva_arquivo_opcao_de_criacao_e_criador(settings, organograma, metodo, acao):
    # Legado: uma importação pode já ter usado geração de unidades espelho.
    organograma.flgcriarunidadesespelho = True
    organograma.save()
    arquivo = bytes(organograma.binconteudo)
    criador = organograma.created_by_id
    dados = {"strreferencia": "Referência corrigida", "created_by_id": 999}
    if metodo == "put":
        dados.update(idpatriarca_id=organograma.idpatriarca_id, idtipocarga_id=organograma.idtipocarga_id)
    resposta = _executar(
        settings, acao, dados, pk=organograma.pk, metodo=metodo, multipart=False,
        ator={"usuario_id": 700002, "usuario_nome": "Editor IAM"},
    )
    assert resposta.status_code == 200, resposta.data
    organograma.refresh_from_db()
    assert organograma.strreferencia == "Referência corrigida"
    assert bytes(organograma.binconteudo) == arquivo
    assert organograma.flgcriarunidadesespelho
    assert organograma.created_by_id == criador
    assert (organograma.updated_by_id, organograma.updated_by_name) == (700002, "Editor IAM")


@pytest.mark.parametrize("metodo,acao", [("put", "update"), ("patch", "partial_update")])
def test_nao_pode_substituir_arquivo_original(settings, organograma, metodo, acao):
    anterior = _estado()
    resposta = _executar(settings, acao, _dados(organograma.idpatriarca), pk=organograma.pk, metodo=metodo)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_excluir_desfaz_cascata(settings, organograma, sql):
    anterior = _estado()
    original = ImportacaoPlanilha.delete

    def excluir_e_falhar(instancia, *args, **kwargs):
        original(instancia, *args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos excluir")

    with patch.object(ImportacaoPlanilha, "delete", excluir_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, "destroy", pk=organograma.pk, metodo="delete", multipart=False)
    assert _estado() == anterior


def test_excluir_importacao_remove_cascata_mas_preserva_processo(settings, organograma):
    processo = organograma.idprocessocargainicial
    eventos = list(processo.historico.values())
    resposta = _executar(settings, "destroy", pk=organograma.pk, metodo="delete", multipart=False)
    assert resposta.status_code == 204
    assert not ImportacaoPlanilha.objects.filter(pk=organograma.pk).exists()
    assert not ItemOrganograma.objects.filter(idimportacaoplanilha=organograma.pk).exists()
    assert list(processo.historico.exclude(stracao="IMPORTACAO_EXCLUIDA").values()) == eventos
    assert processo.historico.filter(stracao="IMPORTACAO_EXCLUIDA").count() == 1


@pytest.mark.parametrize("metodo,acao", [("put", "update"), ("patch", "partial_update")])
@pytest.mark.parametrize("sql", [False, True])
def test_edicao_de_metadado_falha_sem_deixar_alteracao_parcial(settings, organograma, metodo, acao, sql):
    anterior = _estado()
    original = ImportacaoPlanilha.save

    def salvar_e_falhar(instancia, *args, **kwargs):
        original(instancia, *args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos atualizar")

    dados = {"idpatriarca_id": organograma.idpatriarca_id, "idtipocarga_id": 3, "strreferencia": "Outra"}
    with patch.object(ImportacaoPlanilha, "save", salvar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, acao, dados, pk=organograma.pk, metodo=metodo, multipart=False)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo,acao", [("put", "update"), ("patch", "partial_update")])
@pytest.mark.parametrize("valor", [True, False])
def test_opcao_de_criacao_explicita_continua_imutavel(settings, organograma, metodo, acao, valor):
    anterior = _estado()
    dados = {"idpatriarca_id": organograma.idpatriarca_id, "idtipocarga_id": 3, "criar_unidades_espelho": valor}
    resposta = _executar(settings, acao, dados, pk=organograma.pk, metodo=metodo, multipart=False)
    assert resposta.status_code == 400
    assert _estado() == anterior


def test_organograma_referenciado_nao_e_excluido(settings, organograma, tipo_lotacao):
    ImportacaoPlanilha.objects.create(
        idpatriarca=organograma.idpatriarca, idtipocarga=tipo_lotacao, idstatusprogresso_id=1,
        idimportacaoorganograma=organograma, strnomearquivo="lotacao.xlsx", inttamanhoarquivo=0,
        strhasharquivo="0" * 64, binconteudo=b"",
    )
    anterior = _estado()
    resposta = _executar(settings, "destroy", pk=organograma.pk, metodo="delete", multipart=False)
    assert resposta.status_code == 400
    assert _estado() == anterior
