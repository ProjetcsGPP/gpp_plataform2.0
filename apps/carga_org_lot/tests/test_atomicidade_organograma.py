"""Efeitos e auditoria locais após decisão IAM simulada, sem chamada externa."""

from unittest.mock import patch

import pytest
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import ImportacaoPlanilha, ItemOrganograma
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.views.organograma import ItemOrganogramaViewSet

pytestmark = pytest.mark.django_db


@pytest.fixture
def estrutura(patriarca, tipo_organograma, status_novo):
    importacao = ImportacaoPlanilha.objects.create(
        idpatriarca=patriarca,
        idtipocarga=tipo_organograma,
        idstatusprogresso=status_novo,
        strnomearquivo="ensaio.xlsx",
        strtipomime="application/octet-stream",
        inttamanhoarquivo=0,
        strhasharquivo="0" * 64,
        binconteudo=b"",
    )
    raiz = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, strnome="Prefeitura", strsigla="PM",
    )
    return importacao, raiz


def _executar(settings, metodo, acao, dados, pk=None, consulta=""):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = "/api/carga-org-lot/itens-organograma/"
    if pk is not None:
        caminho += f"{pk}/"
    requisicao = getattr(APIRequestFactory(), metodo)(
        caminho + consulta, data=dados, format="json",
    )
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch(
        "apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": 700001, "usuario_nome": "Gestor IAM"},
    ):
        return ItemOrganogramaViewSet.as_view({metodo: acao})(
            requisicao, **({"pk": pk} if pk is not None else {}),
        )


@pytest.mark.parametrize("acao", ["create", "partial_update", "destroy"])
def test_falha_da_auditoria_desfaz_item_workflow_e_historico(
    settings, estrutura, acao,
):
    importacao, raiz = estrutura
    historico_original = workflow._record_history  # pylint: disable=protected-access

    def registrar_e_falhar(*args, **kwargs):
        historico_original(*args, **kwargs)
        raise RuntimeError("falha sintetica apos registrar auditoria")

    metodo = {"create": "post", "partial_update": "patch", "destroy": "delete"}[acao]
    dados = (
        {"idimportacaoplanilha_id": importacao.pk, "idpai_id": raiz.pk,
         "strnome": "Secretaria", "strsigla": "SEC"}
        if acao == "create" else {"strnome": "Nome alterado"}
    )
    with patch.object(workflow, "_record_history", side_effect=registrar_e_falhar):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _executar(
                settings, metodo, acao, dados,
                pk=None if acao == "create" else raiz.pk,
            )
    importacao.refresh_from_db()
    raiz.refresh_from_db()
    assert raiz.strnome == "Prefeitura"
    assert ItemOrganograma.objects.filter(idimportacaoplanilha=importacao).count() == 1
    assert not importacao.flgpossuialteracoes
    assert importacao.idprocessocargainicial_id is None
    assert importacao.datultimaalteracao is None
    assert not importacao.idpatriarca.processos_carga_inicial.exists()


def test_crud_preserva_ator_iam_e_auditoria_duravel(settings, estrutura):
    importacao, raiz = estrutura
    resposta = _executar(settings, "post", "create", {
        "idimportacaoplanilha_id": importacao.pk, "idpai_id": raiz.pk,
        "strnome": "Secretaria", "strsigla": "SEC",
        "created_by_id": 999, "created_by_name": "Forjado",
    })
    assert resposta.status_code == 201, resposta.data
    item = ItemOrganograma.objects.get(pk=resposta.data["iditemorganograma"])
    assert (item.created_by_id, item.created_by_name) == (700001, "Gestor IAM")
    resposta = _executar(
        settings, "patch", "partial_update", {
            "strnome": "Secretaria nova", "created_by_id": 999,
            "updated_by_id": 999, "updated_by_name": "Forjado",
        }, pk=item.pk,
    )
    assert resposta.status_code == 200, resposta.data
    item.refresh_from_db()
    assert (item.created_by_id, item.updated_by_id) == (700001, 700001)
    assert item.updated_by_name == "Gestor IAM"
    resposta = _executar(settings, "delete", "destroy", {}, pk=item.pk)
    assert resposta.status_code == 204
    importacao.refresh_from_db()
    eventos = list(importacao.idprocessocargainicial.historico.all())
    assert [evento.stracao for evento in eventos][-3:] == [
        "ITEM_ORGANOGRAMA_INCLUIDO", "ITEM_ORGANOGRAMA_ALTERADO",
        "ITEM_ORGANOGRAMA_EXCLUIDO",
    ]
    assert all(evento.created_by_id == 700001 for evento in eventos)
    assert eventos[-2].jsondetalhes["antes"]["strnome"] == "Secretaria"
    assert eventos[-2].jsondetalhes["depois"]["strnome"] == "Secretaria nova"
    assert not ItemOrganograma.objects.filter(pk=item.pk).exists()


@pytest.mark.parametrize("campo", ["idpai_id", "idimportacaoplanilha_id"])
def test_item_nao_pode_cruzar_importacoes(settings, estrutura, campo):
    importacao, raiz = estrutura
    outra = ImportacaoPlanilha.objects.get(pk=importacao.pk)
    outra.pk = None
    outra.save()
    outro_pai = ItemOrganograma.objects.create(
        idimportacaoplanilha=outra, strnome="Outra raiz", strsigla="OUTRA",
    )
    valor = outro_pai.pk if campo == "idpai_id" else outra.pk
    resposta = _executar(
        settings, "patch", "partial_update", {campo: valor}, pk=raiz.pk,
    )
    assert resposta.status_code == 400, resposta.data
    raiz.refresh_from_db()
    assert raiz.idimportacaoplanilha_id == importacao.pk
    assert raiz.idpai_id is None
    importacao.refresh_from_db()
    assert importacao.idprocessocargainicial_id is None


def test_exclusao_desfeita_nao_deixa_evento_de_sucesso(settings, estrutura):
    importacao, raiz = estrutura
    excluir_original = ItemOrganograma.delete

    def excluir_e_falhar(item):
        excluir_original(item)
        raise RuntimeError("falha sintetica apos excluir item")

    with patch.object(ItemOrganograma, "delete", excluir_e_falhar):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _executar(settings, "delete", "destroy", {}, pk=raiz.pk)
    raiz.refresh_from_db()
    importacao.refresh_from_db()
    assert importacao.idprocessocargainicial_id is None
    assert not importacao.flgpossuialteracoes
    assert not importacao.idpatriarca.processos_carga_inicial.exists()
