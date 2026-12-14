"""Garantias locais da lotação em desenvolvimento; não são aceite PRODEST."""

from unittest.mock import patch

import pytest
from django.db import DatabaseError, connection
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import (
    AlternativaResolucaoValidacao, CasoValidacaoImportacao, ImportacaoPlanilha,
    ItemOrganograma, ResolucaoValidacao,
)
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _estado, _executar
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha, conteudo_lotacao
from apps.carga_org_lot.views.importacoes import ImportacaoPlanilhaViewSet
from apps.carga_org_lot.views.lotacao import CasoValidacaoImportacaoViewSet

pytestmark = pytest.mark.django_db
ACOES = ("CORRIGIR_MANUALMENTE", "APLICAR_SUGESTAO", "ACEITAR_COMO_INFORMADO", "DESCARTAR_LINHAS")


@pytest.fixture
def critica(settings, patriarca, tipo_organograma, tipo_lotacao, status_novo):
    base = {"idpatriarca_id": patriarca.pk, "idtipocarga_id": 3, "arquivo": arquivo_planilha()}
    resposta = _executar(settings, "upload", base)
    assert resposta.status_code == 201, resposta.data
    base.update(idtipocarga_id=4, idimportacaoorganograma_id=resposta.data["idimportacaoplanilha"])
    linha = ("SEMAD", "Secretaria de Administração", "", "90396100457",
             "Auxiliar Administrativo", "SEMAD", "Secretaria de Administração")
    base["arquivo"] = arquivo_planilha(nome="lotacao.xlsx", conteudo=conteudo_lotacao([linha]))
    resposta = _executar(settings, "upload", base)
    assert resposta.status_code == 201, resposta.data
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    return importacao.relatorio_validacao.casos.get(strcodigo="nome_servidor_ausente")


def _postar(settings, caso, dados, *, incorporar=False, correlacao=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    if incorporar:
        objeto = caso.idrelatoriovalidacao.idimportacaoplanilha
        caminho = f"/api/carga-org-lot/importacoes/{objeto.pk}/incorporar-lotacao/"
        visao, acao, ator = ImportacaoPlanilhaViewSet, "incorporar_lotacao", 700004
    else:
        objeto = caso
        caminho = f"/api/carga-org-lot/casos-validacao-importacao/{caso.pk}/resolver/"
        visao, acao, ator = CasoValidacaoImportacaoViewSet, "resolver", 700003
    request = APIRequestFactory().post(caminho, dados, format="json")
    if correlacao is not None:
        request.META["HTTP_X_CORRELATION_ID"] = correlacao
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
               return_value={"usuario_id": ator, "usuario_nome": f"Gestor {ator}"}):
        return visao.as_view({"post": acao})(request, pk=objeto.pk)


def _dados(caso, acao):
    item = caso.itens.get()
    dados = {"acao": acao, "justificativa": "Conferido no ensaio local.", "updated_by_id": 999}
    if acao == "CORRIGIR_MANUALMENTE":
        dados["alteracoes"] = [{"iditemlotacaoimportado": item.pk, "campos": {"strnomeservidor": "Pessoa sintética"}}]
    elif acao == "APLICAR_SUGESTAO":
        alternativa = AlternativaResolucaoValidacao.objects.create(
            idcasovalidacao=caso, stracao=acao, strdescricao="Completar nome no ensaio",
            jsonpayload={"strnomeservidor": "Pessoa sintética"},
        )
        dados["alternativa_id"] = alternativa.pk
    elif acao == "ACEITAR_COMO_INFORMADO":
        # Exercita a transação de um AVISO controlado, não altera a regra
        # de classificação real de nome ausente nem libera um ERRO como aviso.
        caso.strseveridade = "AVISO"
        caso.save()
    return dados


@pytest.mark.parametrize("acao", ACOES)
def test_revisao_audita_estado_final_e_atualiza_autoria_dos_efeitos(settings, critica, acao):
    dados = _dados(critica, acao)
    resposta = _postar(settings, critica, dados)
    assert resposta.status_code == 200, resposta.data
    critica.refresh_from_db()
    item = critica.itens.get()
    importacao = critica.idrelatoriovalidacao.idimportacaoplanilha
    importacao.refresh_from_db()
    evento = critica.resolucoes.get()
    assert (evento.created_by_id, evento.created_by_name) == (700003, "Gestor 700003")
    assert evento.strjustificativa == "Conferido no ensaio local."
    assert critica.updated_by_id == 700003
    assert item.created_by_id == 700001
    assert item.updated_by_id == 700003
    assert importacao.created_by_id == 700001
    assert importacao.updated_by_id == 700003
    assert evento.jsondepois[0]["strsituacao"] == item.strsituacao


@pytest.mark.parametrize("acao", ACOES)
@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_resolucao_desfaz_itens_estado_e_auditoria(settings, critica, acao, sql):
    dados = _dados(critica, acao)
    anterior = _estado()
    original = ResolucaoValidacao.objects.create

    def registrar_e_falhar(**kwargs):
        original(**kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos resolucao")

    with patch.object(ResolucaoValidacao.objects, "create", side_effect=registrar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _postar(settings, critica, dados)
    assert _estado() == anterior


@pytest.mark.parametrize("acao", ACOES)
def test_alternativa_de_outro_caso_nao_pode_integrar_auditoria(settings, critica, acao):
    dados = _dados(critica, acao)
    outro = CasoValidacaoImportacao.objects.create(
        idrelatoriovalidacao=critica.idrelatoriovalidacao, strchaveagrupamento="outro",
        strcodigo="cpf_ausente", strseveridade="ERRO", strtitulo="Outro caso", strmensagem="Ensaio",
    )
    alternativa = AlternativaResolucaoValidacao.objects.create(
        idcasovalidacao=outro, stracao="APLICAR_SUGESTAO", jsonpayload={"strnomeservidor": "Outro"},
    )
    dados["alternativa_id"] = alternativa.pk
    anterior = _estado()
    resposta = _postar(settings, critica, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


def test_correcao_de_critica_nao_aceita_orgao_de_outro_organograma(settings, critica):
    dados = _dados(critica, "CORRIGIR_MANUALMENTE")
    importacao = critica.idrelatoriovalidacao.idimportacaoplanilha
    outro = ImportacaoPlanilha.objects.create(
        idpatriarca=importacao.idpatriarca, idtipocarga_id=3, idstatusprogresso_id=1,
        strnomearquivo="outro.xlsx", inttamanhoarquivo=0, strhasharquivo="0" * 64, binconteudo=b"",
    )
    orgao = ItemOrganograma.objects.create(idimportacaoplanilha=outro, strnome="Outro", strsigla="OUTRO")
    dados["alteracoes"][0]["campos"]["idorgaoorganograma_id"] = orgao.pk
    anterior = _estado()
    resposta = _postar(settings, critica, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


def test_incorporacao_preserva_criador_e_audita_ator_em_todos_os_efeitos(settings, critica):
    assert _postar(settings, critica, _dados(critica, "CORRIGIR_MANUALMENTE")).status_code == 200
    resposta = _postar(settings, critica, {}, incorporar=True)
    assert resposta.status_code == 200, resposta.data
    importacao = critica.idrelatoriovalidacao.idimportacaoplanilha
    importacao.refresh_from_db()
    item = critica.itens.get()
    definitivo = item.item_incorporado
    assert definitivo.created_by_id == 700004
    assert item.created_by_id == importacao.created_by_id == 700001
    assert item.updated_by_id == importacao.updated_by_id == 700004
    anterior = _estado()
    assert _postar(settings, critica, {}, incorporar=True).status_code == 400
    assert _estado() == anterior


def test_incorporacao_nao_confia_so_no_estado_se_existe_critica_pendente(settings, critica):
    importacao = critica.idrelatoriovalidacao.idimportacaoplanilha
    item = critica.itens.get()
    item.strnomeservidor = "Pessoa sintética"
    item.save()
    importacao.strstatusimportacao = "PRONTA_PARA_INCORPORAR"
    importacao.save()
    anterior = _estado()
    resposta = _postar(settings, critica, {}, incorporar=True)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao", ACOES[:3])
def test_snapshot_posterior_corresponde_ao_estado_commitado(settings, critica, acao):
    resposta = _postar(settings, critica, _dados(critica, acao))
    assert resposta.status_code == 200, resposta.data
    evento = critica.resolucoes.get()
    assert evento.jsondepois[0]["strsituacao"] == critica.itens.get().strsituacao


@pytest.mark.parametrize("sql", [False, True])
def test_falha_terminal_da_incorporacao_desfaz_definitivos_e_estados(settings, critica, sql):
    assert _postar(settings, critica, _dados(critica, "CORRIGIR_MANUALMENTE")).status_code == 200
    anterior = _estado()
    original = workflow._record_history

    def registrar_e_falhar(*args, **kwargs):
        original(*args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos incorporar")

    with patch.object(workflow, "_record_history", side_effect=registrar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _postar(settings, critica, {}, incorporar=True)
    assert _estado() == anterior


@pytest.mark.parametrize("escopo", ["GLOBAL", "PATRIARCA"])
def test_aprendizado_de_cargo_nao_sobrevive_a_falha_da_resolucao(settings, critica, escopo):
    critica.strcodigo = "cargo_correspondencia_sugerida"
    critica.save()
    dados = _dados(critica, "CORRIGIR_MANUALMENTE")
    dados.update(memorizar_cargo=True, escopo_cargo=escopo)
    anterior = _estado()
    original = ResolucaoValidacao.objects.create

    def registrar_e_falhar(**kwargs):
        original(**kwargs)
        raise RuntimeError("falha sintetica apos aprendizado")

    with patch.object(ResolucaoValidacao.objects, "create", side_effect=registrar_e_falhar):
        with pytest.raises(RuntimeError):
            _postar(settings, critica, dados)
    assert _estado() == anterior
