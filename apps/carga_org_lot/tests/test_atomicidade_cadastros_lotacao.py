"""E5: cadastro de Patriarca e transições auditadas de conjuntos de lotação."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection
from django.urls import resolve
from rest_framework import serializers
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import (
    ConjuntoLotacao, HistoricoConjuntoLotacao, HistoricoProcessoCargaInicial,
    ImportacaoPlanilha, ItemLotacao, ItemOrganograma, Patriarca, ProcessoCargaInicial,
)
from apps.carga_org_lot.services import lotacao_sets, workflow
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.views.catalogs import PatriarcaViewSet
from apps.carga_org_lot.views.conjuntos_lotacao import ConjuntoLotacaoViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}
CRIADOR = workflow.AuditActor(700002, "Criador")
CASOS = ("create", "homologar", "ativar", "cancelar")


def _estado():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        Patriarca, ProcessoCargaInicial, HistoricoProcessoCargaInicial,
        ImportacaoPlanilha, ItemOrganograma, ItemLotacao, ConjuntoLotacao, HistoricoConjuntoLotacao,
    )]


def _executar(settings, visao, acao, dados, *, pk=None, falha=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    recurso = "patriarcas" if visao is PatriarcaViewSet else "conjuntos-lotacao"
    caminho = f"/api/carga-org-lot/{recurso}/"
    if pk is not None:
        caminho += f"{pk}/{acao}/"
    assert resolve(caminho).func.cls is visao
    request = APIRequestFactory().post(caminho, dados, format="json")
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch(
        "apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
        return_value=DECISAO, side_effect=falha,
    ) as decidir:
        resposta = visao.as_view({"post": acao})(request, **({"pk": pk} if pk is not None else {}))
    assert decidir.call_count == 1
    assert decidir.call_args.kwargs["permissao"] == visao.permission_map[acao]
    return resposta


@pytest.fixture
def estrutura(patriarca, tipo_organograma, tipo_lotacao, status_novo):
    organograma = ImportacaoPlanilha.objects.create(
        idpatriarca=patriarca, idtipocarga=tipo_organograma, idstatusprogresso=status_novo,
        strnomearquivo="organograma.xlsx", inttamanhoarquivo=0, strhasharquivo="0" * 64,
        binconteudo=b"", strstatusimportacao="INCORPORADA",
    )
    orgao = ItemOrganograma.objects.create(
        idimportacaoplanilha=organograma, strnome="Secretaria", strsigla="SEC",
    )
    conjunto = lotacao_sets.create_lotation_set(
        patriarca=patriarca, organograma=organograma, reference="Ensaio", actor=CRIADOR,
    )
    importacao = ImportacaoPlanilha.objects.create(
        idpatriarca=patriarca, idtipocarga=tipo_lotacao, idstatusprogresso=status_novo,
        idimportacaoorganograma=organograma, idconjuntolotacao=conjunto,
        strnomearquivo="lotacao.xlsx", inttamanhoarquivo=0, strhasharquivo="1" * 64,
        binconteudo=b"", strstatusimportacao="INCORPORADA",
    )
    ItemLotacao.objects.create(
        idimportacaoplanilha=importacao, idorgaoorganograma=orgao, idunidadeorganograma=orgao,
        strsiglaorgao="SEC", strcpf="00000000000", strcargooriginal="Cargo sintético",
        strcargonormalizado="CARGO SINTETICO", strsiglaunidade="SEC",
        strabaorigem="Ensaio", intlinhaorigem=1,
    )
    return conjunto


def _entrada(caso, conjunto):
    if caso == "create":
        return None, {"idpatriarca_id": conjunto.idpatriarca_id,
                      "idimportacaoorganograma_id": conjunto.idimportacaoorganograma_id,
                      "strreferencia": "Novo conjunto", "created_by_id": 999}
    if caso == "ativar":
        conjunto = lotacao_sets.homologate_lotation_set(conjunto, justification="Conferido.", actor=CRIADOR)
    return conjunto.pk, {"justificativa": " Conferido pelo gestor. ", "updated_by_id": 999}


def _registrar_e_falhar(original, sql):
    def falhar(*args, **kwargs):
        original(*args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos auditoria")
    return falhar


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("sql", [False, True])
def test_criar_patriarca_desfaz_cadastro_processo_e_historico(settings, status_novo, sql):
    anterior = _estado()
    with patch.object(workflow, "_record_history", side_effect=_registrar_e_falhar(workflow._record_history, sql)):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, PatriarcaViewSet, "create", {
                "idexternopatriarca": str(uuid4()), "strsiglapatriarca": "PMENSAIO", "strnome": "Ensaio",
            })
    assert _estado() == anterior


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("sql", [False, True])
def test_criar_processo_diretamente_nao_deixa_registro_sem_historico(patriarca, sql):
    anterior = _estado()
    with patch.object(workflow, "_record_history", side_effect=_registrar_e_falhar(workflow._record_history, sql)):
        with pytest.raises((RuntimeError, DatabaseError)):
            workflow.get_or_create_active_process(patriarca, CRIADOR)
    assert _estado() == anterior


def test_criar_patriarca_audita_ator_iam_e_idempotencia_do_processo(settings, status_novo):
    resposta = _executar(settings, PatriarcaViewSet, "create", {
        "idexternopatriarca": str(uuid4()), "strsiglapatriarca": "pmteste", "strnome": " Ensaio ",
        "created_by_id": 999, "created_by_name": "Forjado",
    })
    assert resposta.status_code == 201, resposta.data
    patriarca = Patriarca.objects.get(pk=resposta.data["idpatriarca"])
    processo = patriarca.processos_carga_inicial.get()
    evento = processo.historico.get()
    assert patriarca.strsiglapatriarca == "PMTESTE"
    assert patriarca.strnome == "Ensaio"
    assert evento.stracao == "PROCESSO_CRIADO"
    assert all((obj.created_by_id, obj.created_by_name) == (700001, "Gestor IAM")
               for obj in (patriarca, processo, evento))
    anterior = _estado()
    assert workflow.get_or_create_active_process(patriarca, CRIADOR).pk == processo.pk
    assert _estado() == anterior


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("sql", [False, True])
def test_falha_de_auditoria_desfaz_transicao_e_eventos(settings, estrutura, caso, sql):
    pk, dados = _entrada(caso, estrutura)
    anterior = _estado()
    with patch.object(lotacao_sets, "_record_history",
                      side_effect=_registrar_e_falhar(lotacao_sets._record_history, sql)):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, ConjuntoLotacaoViewSet, caso, dados, pk=pk)
    assert _estado() == anterior


@pytest.mark.parametrize("caso", CASOS)
def test_transicao_audita_ator_preserva_criador_e_exige_so_permissao_da_acao(settings, estrutura, caso):
    pk, dados = _entrada(caso, estrutura)
    resposta = _executar(settings, ConjuntoLotacaoViewSet, caso, dados, pk=pk)
    assert resposta.status_code == (201 if caso == "create" else 200), resposta.data
    conjunto = ConjuntoLotacao.objects.get(pk=resposta.data["idconjuntolotacao"])
    evento = conjunto.historico.order_by("-pk").first()
    esperado = {"create": "CONJUNTO_CRIADO", "homologar": "CONJUNTO_HOMOLOGADO",
                "ativar": "CONJUNTO_ATIVADO", "cancelar": "CONJUNTO_CANCELADO"}
    assert evento.stracao == esperado[caso]
    assert (evento.created_by_id, evento.created_by_name) == (700001, "Gestor IAM")
    assert conjunto.created_by_id == (700001 if caso == "create" else CRIADOR.user_id)
    assert conjunto.updated_by_id == 700001
    if caso != "create":
        assert evento.strmensagem == "Conferido pelo gestor."


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("falha,codigo", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_negativa_ou_indisponibilidade_nao_grava_sucesso(settings, estrutura, caso, falha, codigo):
    pk, dados = _entrada(caso, estrutura)
    anterior = _estado()
    resposta = _executar(settings, ConjuntoLotacaoViewSet, caso, dados, pk=pk, falha=falha())
    assert resposta.status_code == codigo, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("caso", CASOS[1:])
def test_justificativa_obrigatoria_e_objeto_ausente_nao_gravam(settings, estrutura, caso):
    pk, _dados = _entrada(caso, estrutura)
    anterior = _estado()
    assert _executar(settings, ConjuntoLotacaoViewSet, caso, {"justificativa": " "}, pk=pk).status_code == 400
    resposta = _executar(settings, ConjuntoLotacaoViewSet, caso, {"justificativa": "Ensaio"}, pk=999999999)
    assert resposta.status_code == 404
    assert _estado() == anterior


@pytest.mark.parametrize("caso", CASOS[1:])
def test_repetir_transicao_encerrada_nao_reabre_estado_nem_duplica_auditoria(settings, estrutura, caso):
    pk, dados = _entrada(caso, estrutura)
    assert _executar(settings, ConjuntoLotacaoViewSet, caso, dados, pk=pk).status_code == 200
    anterior = _estado()
    resposta = _executar(settings, ConjuntoLotacaoViewSet, caso, dados, pk=pk)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


def test_conjunto_recusa_organograma_de_outro_patriarca(settings, estrutura, status_novo):
    outro = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="OUTRO", strnome="Outro",
        datcriacao=estrutura.idpatriarca.datcriacao, idstatusprogresso=status_novo,
    )
    anterior = _estado()
    resposta = _executar(settings, ConjuntoLotacaoViewSet, "create", {
        "idpatriarca_id": outro.pk, "idimportacaoorganograma_id": estrutura.idimportacaoorganograma_id,
    })
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_ativar_substituta_desfaz_os_dois_conjuntos_e_eventos(settings, estrutura, sql):
    atual = lotacao_sets.homologate_lotation_set(estrutura, justification="Conferido", actor=CRIADOR)
    atual = lotacao_sets.activate_lotation_set(atual, justification="Ativar", actor=CRIADOR)
    nova = lotacao_sets.create_lotation_set(
        patriarca=atual.idpatriarca, organograma=atual.idimportacaoorganograma, reference="Nova", actor=CRIADOR,
    )
    nova.strsituacao = "HOMOLOGADO"
    nova.save()
    anterior = _estado()
    original = lotacao_sets._record_history

    def falhar_na_nova(*args, **kwargs):
        if kwargs.get("action") == "CONJUNTO_ATIVADO":
            return _registrar_e_falhar(original, sql)(*args, **kwargs)
        return original(*args, **kwargs)

    with patch.object(lotacao_sets, "_record_history", side_effect=falhar_na_nova):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, ConjuntoLotacaoViewSet, "ativar", {"justificativa": "Substituir"}, pk=nova.pk)
    assert _estado() == anterior


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("caso", ["homologar", "ativar"])
def test_transicao_concorrente_do_mesmo_conjunto_tem_um_vencedor(estrutura, caso):
    _entrada(caso, estrutura)
    barreira = Barrier(2)
    anterior = estrutura.historico.count()
    transicao = (lotacao_sets.homologate_lotation_set if caso == "homologar" else lotacao_sets.activate_lotation_set)

    def executar(indice):
        close_old_connections()
        try:
            barreira.wait(timeout=15)
            try:
                transicao(estrutura, justification="Conferido", actor=workflow.AuditActor(800000 + indice, "Gestor"))
            except serializers.ValidationError:
                return "CONFLITO"
            return "SUCESSO"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(executar, (1, 2)))
    assert sorted(resultados) == ["CONFLITO", "SUCESSO"]
    # Homologação pode registrar o recálculo prévio de RASCUNHO para PRONTO.
    acao = "CONJUNTO_HOMOLOGADO" if caso == "homologar" else "CONJUNTO_ATIVADO"
    assert estrutura.historico.filter(stracao=acao).count() == 1
    assert estrutura.historico.count() > anterior
