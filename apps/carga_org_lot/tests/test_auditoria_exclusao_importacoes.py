"""Exclusão local auditada, sem integração externa ou aceite de lotação."""

import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch

import pytest
from django.db import DatabaseError, close_old_connections, connection
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import (
    ConjuntoLotacao, EnvioOrganogramaProdest, HistoricoProcessoCargaInicial, ImportacaoPlanilha,
)
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _estado, _executar
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha
from apps.carga_org_lot.views.importacoes import ImportacaoPlanilhaViewSet
from apps.carga_org_lot.views.catalogs import ProcessoCargaInicialViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700002, "usuario_nome": "Gestor da exclusão"}


@pytest.fixture
def organograma(settings, patriarca, tipo_organograma, status_novo):
    resposta = _executar(settings, "upload", {
        "idpatriarca_id": patriarca.pk, "idtipocarga_id": 3,
        "arquivo": arquivo_planilha(nome="nome-restrito-nao-auditar.xlsx"),
        "strreferencia": "referencia-restrita-nao-auditar",
    })
    assert resposta.status_code == 201, resposta.data
    return ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])


def _excluir(settings, identificador, *, falha=None, correlacao="auditoria-exclusao-20261202"):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
               return_value=DECISAO, side_effect=falha):
        return _requisitar_exclusao(identificador, correlacao)


def _requisitar_exclusao(identificador, correlacao="auditoria-exclusao-20261202"):
    request = APIRequestFactory().delete(
        f"/api/carga-org-lot/importacoes/{identificador}/",
        data={"created_by_id": 999, "correlacao": "forjada-no-corpo"}, format="json",
        HTTP_X_CORRELATION_ID=correlacao,
    )
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica-nao-auditar"
    return ImportacaoPlanilhaViewSet.as_view({"delete": "destroy"})(request, pk=identificador)


def test_exclusao_grava_ator_identidade_do_arquivo_e_contagem_sem_conteudo_restrito(
    settings, organograma, caplog, django_capture_on_commit_callbacks,
):
    processo = organograma.idprocessocargainicial
    anteriores = list(processo.historico.values())
    retrato_processo = list(type(processo).objects.filter(pk=processo.pk).values())
    identificador = organograma.pk
    quantidades = organograma.itens_organograma.count()
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="gpp.security"):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            resposta = _excluir(settings, identificador)
            assert "CARGA_IMPORTACAO_EXCLUIDA" not in caplog.text
    assert resposta.status_code == 204
    assert len(callbacks) == 1
    assert not ImportacaoPlanilha.objects.filter(pk=identificador).exists()
    assert list(processo.historico.filter(pk__in=[r["idhistoricoprocesso"] for r in anteriores]).values()) == anteriores
    assert list(type(processo).objects.filter(pk=processo.pk).values()) == retrato_processo
    evento = processo.historico.get(stracao="IMPORTACAO_EXCLUIDA")
    assert (evento.created_by_id, evento.created_by_name) == (700002, "Gestor da exclusão")
    dados = evento.jsondetalhes
    assert dados["versao"] == 1
    assert dados["importacao"]["idimportacaoplanilha"] == identificador
    assert dados["importacao"]["idpatriarca"] == organograma.idpatriarca_id
    assert dados["importacao"]["sha256_arquivo"] == organograma.strhasharquivo
    assert dados["quantidades_excluidas"]["carga_org_lot.ItemOrganograma"] == quantidades
    assert dados["quantidades_excluidas"]["carga_org_lot.ImportacaoPlanilha"] == 1
    assert dados["correlacao"] == "auditoria-exclusao-20261202"
    serializado = json.dumps(dados)
    for proibido in ("nome-restrito-nao-auditar", "referencia-restrita-nao-auditar", "binconteudo",
                     "sessao-sintetica-nao-auditar", "forjada-no-corpo"):
        assert proibido not in serializado
        assert proibido not in caplog.text
    assert "CARGA_IMPORTACAO_EXCLUIDA" in caplog.text


@pytest.mark.parametrize("depois", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_ao_auditar_restaura_importacao_cascata_e_historico(
    settings, organograma, depois, sql, django_capture_on_commit_callbacks,
):
    anterior = _estado()
    original = HistoricoProcessoCargaInicial.objects.create

    def falhar(**kwargs):
        if depois:
            original(**kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica de auditoria")

    with patch.object(HistoricoProcessoCargaInicial.objects, "create", side_effect=falhar):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises((RuntimeError, DatabaseError)):
                _excluir(settings, organograma.pk)
    assert callbacks == []
    assert _estado() == anterior


@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_sem_decisao_positiva_nao_exclui_nem_cria_evento(settings, organograma, falha, status):
    anterior = _estado()
    resposta = _excluir(settings, organograma.pk, falha=falha())
    assert resposta.status_code == status
    assert _estado() == anterior


@pytest.mark.parametrize("processo_existente", [False, True])
def test_legado_sem_vinculo_preserva_trilha_no_processo_ativo(settings, organograma, processo_existente):
    processo = organograma.idprocessocargainicial
    organograma.idprocessocargainicial = None
    organograma.save()
    if not processo_existente:
        processo.delete()
    resposta = _excluir(settings, organograma.pk)
    assert resposta.status_code == 204
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="IMPORTACAO_EXCLUIDA")
    assert evento.idprocessocargainicial.idpatriarca_id == organograma.idpatriarca_id
    if processo_existente:
        assert evento.idprocessocargainicial_id == processo.pk
        assert evento.idprocessocargainicial.created_by_id == 700001


def test_repetir_exclusao_retorna_404_sem_duplicar_evento(settings, organograma):
    assert _excluir(settings, organograma.pk).status_code == 204
    anterior = _estado()
    assert _excluir(settings, organograma.pk).status_code == 404
    assert _estado() == anterior


@pytest.mark.parametrize("correlacao", ["", "x" * 65, "entrada/nao-confiavel", "nao\ninjetar"])
def test_correlacao_invalida_e_substituida_sem_copiar_dados(settings, organograma, correlacao):
    assert _excluir(settings, organograma.pk, correlacao=correlacao).status_code == 204
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="IMPORTACAO_EXCLUIDA")
    assert re.fullmatch(r"[a-f0-9]{32}", evento.jsondetalhes["correlacao"])


def test_hash_legado_invalido_nao_e_copiado_para_auditoria(settings, organograma):
    organograma.strhasharquivo = "valor-restrito-fora-do-formato"
    organograma.save()
    assert _excluir(settings, organograma.pk).status_code == 204
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="IMPORTACAO_EXCLUIDA")
    assert evento.jsondetalhes["importacao"]["sha256_arquivo"] is None
    assert "valor-restrito" not in json.dumps(evento.jsondetalhes)


def test_falha_no_log_pos_commit_nao_invalida_exclusao_auditada(
    settings, organograma, django_capture_on_commit_callbacks,
):
    with patch("apps.carga_org_lot.services.workflow.logger.info", side_effect=RuntimeError("log indisponivel")):
        with django_capture_on_commit_callbacks(execute=True):
            resposta = _excluir(settings, organograma.pk)
    assert resposta.status_code == 204
    assert not ImportacaoPlanilha.objects.filter(pk=organograma.pk).exists()
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="IMPORTACAO_EXCLUIDA").count() == 1


def test_envio_prodest_protege_importacao_e_nao_deixa_evento_falso(
    settings, organograma, django_capture_on_commit_callbacks,
):
    EnvioOrganogramaProdest.objects.create(
        idimportacaoplanilha=organograma, idprocessocargainicial=organograma.idprocessocargainicial,
        strambiente="HML", strhashpayload="0" * 64,
    )
    anterior = _estado()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        resposta = _excluir(settings, organograma.pk)
    assert resposta.status_code == 400
    assert callbacks == []
    assert _estado() == anterior


def test_importacao_em_conjunto_permanece_protegida(settings, organograma, tipo_lotacao):
    conjunto = ConjuntoLotacao.objects.create(
        idpatriarca=organograma.idpatriarca, idimportacaoorganograma=organograma,
    )
    importacao = ImportacaoPlanilha.objects.create(
        idpatriarca=organograma.idpatriarca, idtipocarga=tipo_lotacao,
        idstatusprogresso_id=1, idimportacaoorganograma=organograma, idconjuntolotacao=conjunto,
        strnomearquivo="lotacao.xlsx", strhasharquivo="0" * 64, inttamanhoarquivo=0, binconteudo=b"",
    )
    anterior = _estado()
    assert _excluir(settings, importacao.pk).status_code == 400
    assert _estado() == anterior


def test_historico_existente_entrega_evento_mesmo_sem_importacao(settings, organograma):
    processo_id = organograma.idprocessocargainicial_id
    identificador = organograma.pk
    assert _excluir(settings, identificador).status_code == 204
    request = APIRequestFactory().get(f"/api/carga-org-lot/processos-carga-inicial/{processo_id}/")
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica-nao-auditar"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO):
        resposta = ProcessoCargaInicialViewSet.as_view({"get": "retrieve"})(request, pk=processo_id)
    assert resposta.status_code == 200
    evento = next(item for item in resposta.data["historico"] if item["stracao"] == "IMPORTACAO_EXCLUIDA")
    assert evento["jsondetalhes"]["importacao"]["idimportacaoplanilha"] == identificador
    assert evento["created_by_id"] == 700002


def test_processo_encerrado_original_nao_e_substituido_por_novo_ativo(settings, organograma):
    processo = organograma.idprocessocargainicial
    processo.flgativo = False
    processo.save()
    assert _excluir(settings, organograma.pk).status_code == 204
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="IMPORTACAO_EXCLUIDA")
    assert evento.idprocessocargainicial_id == processo.pk
    assert not type(processo).objects.filter(idpatriarca_id=processo.idpatriarca_id, flgativo=True).exists()


def test_exclusao_logica_do_patriarca_preserva_historico_da_importacao(settings, organograma):
    patriarca = organograma.idpatriarca
    assert _excluir(settings, organograma.pk).status_code == 204
    evento_id = HistoricoProcessoCargaInicial.objects.get(stracao="IMPORTACAO_EXCLUIDA").pk
    patriarca.delete()
    patriarca.refresh_from_db()
    assert patriarca.excluido_em is not None
    assert HistoricoProcessoCargaInicial.objects.filter(pk=evento_id).exists()


@pytest.mark.django_db(transaction=True)
def test_duas_exclusoes_concorrentes_nao_duplicam_evento(settings, organograma):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    barreira = Barrier(2)
    identificador = organograma.pk
    original = ImportacaoPlanilhaViewSet.get_object

    def ler_e_esperar(visao):
        objeto = original(visao)
        barreira.wait(timeout=15)
        return objeto

    def excluir(_indice):
        close_old_connections()
        try:
            return _requisitar_exclusao(identificador).status_code
        finally:
            connection.close()

    with (
        patch.object(ImportacaoPlanilhaViewSet, "get_object", ler_e_esperar),
        patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO),
    ):
        with ThreadPoolExecutor(max_workers=2) as executor:
            resultados = list(executor.map(excluir, (1, 2)))
    assert sorted(resultados) == [204, 404]
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="IMPORTACAO_EXCLUIDA").count() == 1
