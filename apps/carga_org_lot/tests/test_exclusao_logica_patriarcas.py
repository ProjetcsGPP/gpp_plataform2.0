"""Exclusão lógica de Patriarca por API/modelo/lote, sem cascata física."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection
from rest_framework import serializers
from rest_framework.exceptions import NotFound
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import HistoricoProcessoCargaInicial, ImportacaoPlanilha, Patriarca
from apps.carga_org_lot.serializers.cargos import MapeamentoCargoPatriarcaSerializer
from apps.carga_org_lot.serializers.conjunto_lotacao import ConjuntoLotacaoSerializer
from apps.carga_org_lot.serializers.importacoes import CriarOrganogramaInicialSerializer, ImportacaoPlanilhaSerializer
from apps.carga_org_lot.serializers.organograma import ConsultarCargasIniciaisProdestSerializer
from apps.carga_org_lot.serializers.workflow import PatriarcaSerializer
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.tests.test_atomicidade_cadastros_lotacao import _estado
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _executar
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha
from apps.carga_org_lot.views.catalogs import PatriarcaViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700002, "usuario_nome": "Gestor da exclusão lógica"}


def _requisitar(identificador=None, metodo="delete", dados=None):
    caminho = "/api/carga-org-lot/patriarcas/"
    if identificador is not None:
        caminho += f"{identificador}/"
    request = getattr(APIRequestFactory(), metodo)(caminho, dados or {}, format="json")
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    acao = {"delete": "destroy", "get": "retrieve" if identificador else "list", "patch": "partial_update"}[metodo]
    return PatriarcaViewSet.as_view({metodo: acao})(request, **({"pk": identificador} if identificador else {}))


def _excluir(settings, identificador, *, falha=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO, side_effect=falha):
        return _requisitar(identificador, dados={"updated_by_id": 999})


def test_api_preserva_importacao_processo_historico_e_audita_ator(
    settings, patriarca, tipo_organograma, django_capture_on_commit_callbacks, caplog,
):
    resposta = _executar(settings, "upload", {
        "idpatriarca_id": patriarca.pk, "idtipocarga_id": 3, "arquivo": arquivo_planilha(),
    })
    assert resposta.status_code == 201
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    processo = importacao.idprocessocargainicial
    historico = list(processo.historico.values())
    estado_processo = list(type(processo).objects.filter(pk=processo.pk).values())
    estado_importacao = list(ImportacaoPlanilha.objects.values())
    itens = list(importacao.itens_organograma.values())
    criador = patriarca.created_by_id
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert _excluir(settings, patriarca.pk).status_code == 204
        assert "CARGA_PATRIARCA_EXCLUIDO_LOGICAMENTE" not in caplog.text
    assert len(callbacks) == 1
    assert "CARGA_PATRIARCA_EXCLUIDO_LOGICAMENTE" in caplog.text
    patriarca.refresh_from_db()
    assert patriarca.excluido_em is not None
    assert patriarca.created_by_id == criador
    assert (patriarca.updated_by_id, patriarca.updated_by_name) == (700002, DECISAO["usuario_nome"])
    assert patriarca.datalteracao == patriarca.excluido_em
    assert list(type(processo).objects.filter(pk=processo.pk).values()) == estado_processo
    assert list(ImportacaoPlanilha.objects.values()) == estado_importacao
    assert list(importacao.itens_organograma.values()) == itens
    assert list(processo.historico.exclude(stracao="PATRIARCA_EXCLUIDO").values()) == historico
    evento = processo.historico.get(stracao="PATRIARCA_EXCLUIDO")
    assert evento.created_by_id == 700002
    assert evento.jsondetalhes["idpatriarca"] == patriarca.pk
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO):
        resposta = _requisitar(metodo="get")
        assert resposta.data["count"] == 0
        assert _requisitar(patriarca.pk, metodo="get").status_code == 404
        assert _requisitar(patriarca.pk, metodo="patch", dados={"excluido_em": None}).status_code == 404
    assert _excluir(settings, patriarca.pk).status_code == 404
    assert processo.historico.filter(stracao="PATRIARCA_EXCLUIDO").count() == 1


@pytest.mark.parametrize("via", ["modelo", "queryset", "base_manager"])
def test_orm_tambem_nao_remove_fisicamente(patriarca, via):
    if via == "modelo":
        resultado = patriarca.delete(usuario_id=700002, usuario_nome="Gestor")
    else:
        gestor = Patriarca._base_manager if via == "base_manager" else Patriarca.objects
        resultado = gestor.filter(pk=patriarca.pk).delete(usuario_id=700002, usuario_nome="Gestor")
    assert resultado == (1, {"carga_org_lot.Patriarca": 1})
    patriarca.refresh_from_db()
    assert patriarca.excluido_em is not None
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="PATRIARCA_EXCLUIDO")
    assert evento.created_by_id == 700002
    assert patriarca.delete() == (0, {"carga_org_lot.Patriarca": 0})
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_EXCLUIDO").count() == 1


@pytest.mark.parametrize("existente", [True, False])
@pytest.mark.parametrize("depois", [True, False])
@pytest.mark.parametrize("sql", [True, False])
def test_falha_auditoria_desfaz_marcacao_e_eventual_processo(
    settings, patriarca, existente, depois, sql, django_capture_on_commit_callbacks,
):
    if existente:
        workflow.get_or_create_active_process(patriarca, workflow.AuditActor(700001, "Criador"))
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
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises((RuntimeError, DatabaseError)):
                _excluir(settings, patriarca.pk)
    assert callbacks == []
    assert _estado() == anterior


@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_negativa_iam_nao_marca_excluido(settings, patriarca, falha, status):
    anterior = _estado()
    assert _excluir(settings, patriarca.pk, falha=falha()).status_code == status
    assert _estado() == anterior


@pytest.mark.parametrize("serializador,campo", [
    (CriarOrganogramaInicialSerializer, "idpatriarca_id"),
    (ImportacaoPlanilhaSerializer, "idpatriarca_id"),
    (ConjuntoLotacaoSerializer, "idpatriarca_id"),
    (MapeamentoCargoPatriarcaSerializer, "idpatriarca_id"),
    (ConsultarCargasIniciaisProdestSerializer, "patriarca"),
])
def test_excluido_nao_pode_ser_selecionado_para_novo_vinculo(patriarca, serializador, campo):
    patriarca.delete()
    with pytest.raises(serializers.ValidationError):
        serializador().fields[campo].run_validation(patriarca.pk)


def test_exclusao_em_lote_atomica_preserva_identidades(patriarca):
    outro = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="OUTRO", strnome="Outro",
        datcriacao=patriarca.datcriacao, idstatusprogresso=patriarca.idstatusprogresso,
    )
    original = workflow._record_history
    anterior = _estado()

    def falhar_no_segundo(*args, **kwargs):
        if args[0].idpatriarca_id == outro.pk:
            raise RuntimeError("falha no segundo cadastro")
        return original(*args, **kwargs)

    with patch.object(workflow, "_record_history", side_effect=falhar_no_segundo):
        with pytest.raises(RuntimeError):
            Patriarca.objects.filter(pk__in=[patriarca.pk, outro.pk]).delete()
    assert _estado() == anterior
    assert Patriarca.objects.filter(pk__in=[patriarca.pk, outro.pk]).delete()[0] == 2
    assert Patriarca.objects.count() == 2
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_EXCLUIDO").count() == 2


def test_falha_log_pos_commit_nao_falseia_exclusao_auditada(
    settings, patriarca, django_capture_on_commit_callbacks,
):
    with patch.object(workflow.logger, "info", side_effect=RuntimeError("log indisponivel")):
        with django_capture_on_commit_callbacks(execute=True):
            assert _excluir(settings, patriarca.pk).status_code == 204
    assert Patriarca.objects.filter(pk=patriarca.pk, excluido_em__isnull=False).exists()
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_EXCLUIDO").count() == 1


def test_excluir_nao_reabre_processo_encerrado(patriarca):
    processo = workflow.get_or_create_active_process(patriarca, workflow.AuditActor(700001, "Criador"))
    processo.flgativo = False
    processo.save()
    anterior = list(type(processo).objects.values())
    patriarca.delete()
    assert list(type(processo).objects.values()) == anterior
    assert processo.historico.get(stracao="PATRIARCA_EXCLUIDO").created_by_id is None


def test_timestamp_nao_pode_ser_forjado_por_patch(settings, patriarca):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO):
        resposta = _requisitar(patriarca.pk, metodo="patch", dados={"excluido_em": "2024-01-01T00:00:00Z"})
    assert resposta.status_code == 200
    assert resposta.data["excluido_em"] is None
    patriarca.refresh_from_db()
    assert patriarca.excluido_em is None
    assert not HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_EXCLUIDO").exists()


def test_edicao_validada_antes_da_exclusao_nao_reativa_cadastro(patriarca):
    formulario = PatriarcaSerializer(patriarca, data={"strnome": "Não reaparecer"}, partial=True)
    assert formulario.is_valid(), formulario.errors
    original = Patriarca.objects.get(pk=patriarca.pk).strnome
    Patriarca.objects.get(pk=patriarca.pk).delete()
    with pytest.raises(NotFound):
        formulario.save(updated_by_id=999)
    patriarca.refresh_from_db()
    assert patriarca.strnome == original
    assert patriarca.excluido_em is not None


@pytest.mark.django_db(transaction=True)
def test_duas_exclusoes_api_concorrentes_registram_um_evento(settings, patriarca):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    barreira = Barrier(2)
    original = PatriarcaViewSet.get_object

    def ler_e_esperar(visao):
        objeto = original(visao)
        barreira.wait(timeout=15)
        return objeto

    def excluir(_indice):
        close_old_connections()
        try:
            return _requisitar(patriarca.pk).status_code
        finally:
            connection.close()

    with (
        patch.object(PatriarcaViewSet, "get_object", ler_e_esperar),
        patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO),
    ):
        with ThreadPoolExecutor(max_workers=2) as executor:
            assert list(executor.map(excluir, (1, 2))) == [204, 204]
    assert Patriarca.objects.filter(pk=patriarca.pk, excluido_em__isnull=False).exists()
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_EXCLUIDO").count() == 1
