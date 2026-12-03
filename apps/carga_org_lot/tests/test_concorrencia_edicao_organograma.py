"""E5: PUT, subárvore e disputas reais na edição local do organograma."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event
from unittest.mock import patch

import pytest
from django.db import DatabaseError, close_old_connections, connection
from rest_framework.generics import GenericAPIView
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import ImportacaoPlanilha, ItemLotacao, ItemOrganograma
from apps.carga_org_lot.serializers.organograma import ItemOrganogramaSerializer
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _estado
from apps.carga_org_lot.views.organograma import ItemOrganogramaViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700002, "usuario_nome": "Gestor da edição"}


@pytest.fixture
def arvore(patriarca, tipo_organograma, status_novo):
    importacao = ImportacaoPlanilha.objects.create(
        idpatriarca=patriarca, idtipocarga=tipo_organograma, idstatusprogresso=status_novo,
        strnomearquivo="sintetico.xlsx", inttamanhoarquivo=0, strhasharquivo="0" * 64, binconteudo=b"",
        created_by_id=700001,
    )
    raiz = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, strnome="Prefeitura", strsigla="PM", strnumero="1",
        created_by_id=700001,
    )
    a = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, idpai=raiz, strnome="Órgão A", strsigla="A", strnumero="1.1",
        created_by_id=700001,
    )
    b = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, idpai=raiz, strnome="Órgão B", strsigla="B", strnumero="1.2",
        created_by_id=700001,
    )
    filho = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, idpai=a, strnome="Setor", strsigla="SET", strnumero="1.1.1",
        created_by_id=700001,
    )
    return importacao, raiz, a, b, filho


def _requisitar(metodo, dados=None, pk=None, confirmar=False):
    caminho = "/api/carga-org-lot/itens-organograma/"
    if pk is not None:
        caminho += f"{pk}/"
    if confirmar:
        caminho += "?confirmar_subarvore=true"
    request = getattr(APIRequestFactory(), metodo)(caminho, dados or {}, format="json")
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    acao = {"post": "create", "put": "update", "patch": "partial_update", "delete": "destroy"}[metodo]
    return ItemOrganogramaViewSet.as_view({metodo: acao})(request, **({"pk": pk} if pk else {}))


def _executar(settings, metodo, dados=None, pk=None, confirmar=False, falha=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO, side_effect=falha):
        return _requisitar(metodo, dados, pk, confirmar)


def _put(importacao, item, **alteracoes):
    return {"idimportacaoplanilha_id": importacao.pk, "idpai_id": item.idpai_id,
            "strnome": item.strnome, "strsigla": item.strsigla, "strnumero": item.strnumero,
            **alteracoes}


def test_put_preserva_criador_e_congela_antes_depois(settings, arvore):
    importacao, _raiz, a, _b, _filho = arvore
    resposta = _executar(settings, "put", _put(importacao, a, strnome="Órgão atualizado", updated_by_id=999), pk=a.pk)
    assert resposta.status_code == 200, resposta.data
    a.refresh_from_db()
    importacao.refresh_from_db()
    assert (a.created_by_id, a.updated_by_id) == (700001, 700002)
    evento = importacao.idprocessocargainicial.historico.get(stracao="ITEM_ORGANOGRAMA_ALTERADO")
    assert evento.created_by_id == 700002
    assert evento.jsondetalhes["antes"]["strnome"] == "Órgão A"
    assert evento.jsondetalhes["depois"]["strnome"] == "Órgão atualizado"


@pytest.mark.parametrize("operacao", ["put", "subarvore"])
@pytest.mark.parametrize("depois", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_auditoria_desfaz_put_ou_toda_subarvore(settings, arvore, operacao, depois, sql):
    importacao, _raiz, a, _b, _filho = arvore
    anterior = _estado()
    original = workflow._record_history

    def falhar(*args, **kwargs):
        if depois:
            original(*args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica")

    with patch.object(workflow, "_record_history", side_effect=falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            if operacao == "put":
                _executar(settings, "put", _put(importacao, a, strnome="Alterado"), pk=a.pk)
            else:
                _executar(settings, "delete", pk=a.pk, confirmar=True)
    assert _estado() == anterior


def test_subarvore_exige_confirmacao_e_nao_afeta_ramo_irmao(settings, arvore):
    importacao, raiz, a, b, filho = arvore
    anterior = _estado()
    assert _executar(settings, "delete", pk=a.pk).status_code == 409
    assert _estado() == anterior
    assert _executar(settings, "delete", pk=a.pk, confirmar=True).status_code == 204
    assert list(importacao.itens_organograma.order_by("pk").values_list("pk", flat=True)) == [raiz.pk, b.pk]
    importacao.refresh_from_db()
    evento = importacao.idprocessocargainicial.historico.get(stracao="SUBARVORE_ORGANOGRAMA_EXCLUIDA")
    impacto = evento.jsondetalhes["impacto"]
    assert impacto["total_excluidos"] == 2
    assert impacto["unidade_raiz"]["iditemorganograma"] == a.pk
    assert [item["iditemorganograma"] for item in impacto["unidades"]] == [filho.pk]


@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_cascata_restaura_descendentes_e_auditoria(settings, arvore, sql):
    _importacao, _raiz, a, _b, _filho = arvore
    anterior = _estado()
    original = ItemOrganograma.delete

    def excluir_e_falhar(item):
        original(item)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha depois da cascata")

    with patch.object(ItemOrganograma, "delete", excluir_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, "delete", pk=a.pk, confirmar=True)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo", ["put", "delete"])
@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_iam_negativo_nao_altera_item_ou_subarvore(settings, arvore, metodo, falha, status):
    importacao, _raiz, a, _b, _filho = arvore
    anterior = _estado()
    resposta = _executar(settings, metodo, _put(importacao, a), pk=a.pk, confirmar=True, falha=falha())
    assert resposta.status_code == status
    assert _estado() == anterior


@pytest.mark.parametrize("campo", ["idpai_id", "idimportacaoplanilha_id"])
def test_put_rejeita_vinculo_de_outra_importacao(settings, arvore, campo):
    importacao, _raiz, a, _b, _filho = arvore
    outra = ImportacaoPlanilha.objects.get(pk=importacao.pk)
    outra.pk = None
    outra.save()
    outro_pai = ItemOrganograma.objects.create(idimportacaoplanilha=outra, strnome="Outra", strsigla="OUT")
    anterior = _estado()
    dados = _put(importacao, a, **{campo: outro_pai.pk if campo == "idpai_id" else outra.pk})
    assert _executar(settings, "put", dados, pk=a.pk).status_code == 400
    assert _estado() == anterior


def test_descendente_protegido_retorna_400_sem_auditoria_falsa(settings, arvore, tipo_lotacao):
    importacao, _raiz, a, _b, filho = arvore
    lotacao = ImportacaoPlanilha.objects.create(
        idpatriarca=importacao.idpatriarca, idtipocarga=tipo_lotacao,
        idstatusprogresso=importacao.idstatusprogresso, idimportacaoorganograma=importacao,
        strnomearquivo="sintetico.xlsx", inttamanhoarquivo=0, strhasharquivo="1" * 64, binconteudo=b"",
    )
    ItemLotacao.objects.create(
        idimportacaoplanilha=lotacao, idorgaoorganograma=a, idunidadeorganograma=filho,
        strsiglaorgao="A", strsiglaunidade="SET", strcpf="00000000000",
        strcargooriginal="Sintético", strcargonormalizado="SINTETICO", strabaorigem="Ensaio", intlinhaorigem=1,
    )
    anterior = _estado()
    assert _executar(settings, "delete", pk=a.pk, confirmar=True).status_code == 400
    assert _estado() == anterior


def _duas_requisicoes(settings, operacoes, *, ao_ler=None, ao_validar=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True

    def executar(operacao):
        close_old_connections()
        try:
            return operacao()
        finally:
            connection.close()

    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO) as decidir:
        with (
            patch.object(GenericAPIView, "get_object", ao_ler or GenericAPIView.get_object),
            patch.object(ItemOrganogramaSerializer, "is_valid", ao_validar or ItemOrganogramaSerializer.is_valid),
        ):
            with ThreadPoolExecutor(max_workers=2) as executor:
                resultados = list(executor.map(executar, operacoes))
    assert decidir.call_count == 2
    return resultados


def _sincronizar_leitura():
    barreira = Barrier(2)
    original = GenericAPIView.get_object

    def ler(visao):
        objeto = original(visao)
        if not getattr(visao, "_leitura_sincronizada_teste", False):
            visao._leitura_sincronizada_teste = True
            barreira.wait(timeout=15)
        return objeto

    return ler


@pytest.mark.django_db(transaction=True)
def test_patchs_concorrentes_nao_perdem_campos_e_snapshots_formam_cadeia(settings, arvore):
    importacao, _raiz, a, _b, _filho = arvore
    respostas = _duas_requisicoes(settings, [
        lambda: _requisitar("patch", {"strnome": "Nome final"}, a.pk),
        lambda: _requisitar("patch", {"strcargo": "Cargo final"}, a.pk),
    ], ao_ler=_sincronizar_leitura())
    assert [r.status_code for r in respostas] == [200, 200]
    a.refresh_from_db()
    assert (a.strnome, a.strcargo) == ("Nome final", "Cargo final")
    importacao.refresh_from_db()
    eventos = list(importacao.idprocessocargainicial.historico.filter(stracao="ITEM_ORGANOGRAMA_ALTERADO"))
    assert eventos[1].jsondetalhes["antes"] == eventos[0].jsondetalhes["depois"]


@pytest.mark.django_db(transaction=True)
def test_movimentos_concorrentes_nao_criam_ciclo(settings, arvore):
    _importacao, _raiz, a, b, _filho = arvore
    respostas = _duas_requisicoes(settings, [
        lambda: _requisitar("patch", {"idpai_id": b.pk}, a.pk),
        lambda: _requisitar("patch", {"idpai_id": a.pk}, b.pk),
    ], ao_ler=_sincronizar_leitura())
    assert sorted(r.status_code for r in respostas) == [200, 400]
    a.refresh_from_db()
    b.refresh_from_db()
    assert not (a.idpai_id == b.pk and b.idpai_id == a.pk)


@pytest.mark.django_db(transaction=True)
def test_deletes_concorrentes_nao_duplicam_evento_de_subarvore(settings, arvore):
    importacao, _raiz, a, _b, _filho = arvore
    respostas = _duas_requisicoes(settings, [
        lambda: _requisitar("delete", pk=a.pk, confirmar=True),
        lambda: _requisitar("delete", pk=a.pk, confirmar=True),
    ], ao_ler=_sincronizar_leitura())
    assert sorted(r.status_code for r in respostas) == [204, 404]
    importacao.refresh_from_db()
    assert importacao.idprocessocargainicial.historico.filter(stracao="SUBARVORE_ORGANOGRAMA_EXCLUIDA").count() == 1


@pytest.mark.django_db(transaction=True)
def test_put_que_leu_item_antes_do_delete_nao_o_recria(settings, arvore):
    importacao, _raiz, _a, b, _filho = arvore
    ler = _sincronizar_leitura()
    excluido = Event()

    def ler_e_aguardar(visao):
        objeto = ler(visao)
        if visao.request.method == "PUT":
            assert excluido.wait(timeout=15)
        return objeto

    def excluir():
        try:
            return _requisitar("delete", pk=b.pk)
        finally:
            excluido.set()

    respostas = _duas_requisicoes(settings, [
        excluir, lambda: _requisitar("put", _put(importacao, b, strnome="Não recriar"), b.pk),
    ], ao_ler=ler_e_aguardar)
    assert [r.status_code for r in respostas] == [204, 404]
    assert not ItemOrganograma.objects.filter(pk=b.pk).exists()


@pytest.mark.django_db(transaction=True)
def test_inclusoes_concorrentes_mesma_sigla_retornam_validacao_nao_erro_sql(settings, arvore):
    importacao, raiz, _a, _b, _filho = arvore
    barreira = Barrier(2)
    original = ItemOrganogramaSerializer.is_valid

    def validar(serializador, **kwargs):
        resultado = original(serializador, **kwargs)
        request = serializador.context["request"]
        if not getattr(request, "_validacao_sincronizada_teste", False):
            request._validacao_sincronizada_teste = True
            barreira.wait(timeout=15)
        return resultado

    dados = {"idimportacaoplanilha_id": importacao.pk, "idpai_id": raiz.pk,
             "strnome": "Novo órgão", "strsigla": "NOVO"}
    respostas = _duas_requisicoes(settings, [
        lambda: _requisitar("post", dados), lambda: _requisitar("post", dados),
    ], ao_validar=validar)
    assert sorted(r.status_code for r in respostas) == [201, 400]
    assert ItemOrganograma.objects.filter(idimportacaoplanilha=importacao, strsigla="NOVO").count() == 1


@pytest.mark.django_db(transaction=True)
def test_inclusoes_em_ramos_distintos_respeitam_unicidade_no_orgao(settings, arvore):
    importacao, _raiz, a, _b, filho = arvore
    outro_ramo = ItemOrganograma.objects.create(
        idimportacaoplanilha=importacao, idpai=a, strnome="Outro setor", strsigla="RAMO",
    )
    barreira = Barrier(2)
    original = ItemOrganogramaSerializer.is_valid

    def validar(serializador, **kwargs):
        resultado = original(serializador, **kwargs)
        request = serializador.context["request"]
        if not getattr(request, "_validacao_sincronizada_teste", False):
            request._validacao_sincronizada_teste = True
            barreira.wait(timeout=15)
        return resultado

    def incluir(pai):
        return _requisitar("post", {"idimportacaoplanilha_id": importacao.pk, "idpai_id": pai.pk,
                                    "strnome": "Unidade", "strsigla": "REP"})

    respostas = _duas_requisicoes(settings, [lambda: incluir(filho), lambda: incluir(outro_ramo)], ao_validar=validar)
    assert sorted(r.status_code for r in respostas) == [201, 400]
    assert ItemOrganograma.objects.filter(idimportacaoplanilha=importacao, strsigla="REP").count() == 1
