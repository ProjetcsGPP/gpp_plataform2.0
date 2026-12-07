"""E5: autoria, trilha e rollback de PUT/PATCH cadastral de Patriarca."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, IntegrityError, close_old_connections, connection
from rest_framework.generics import GenericAPIView
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import HistoricoProcessoCargaInicial, Patriarca
from apps.carga_org_lot.serializers.workflow import PatriarcaSerializer
from apps.carga_org_lot.services import workflow
from apps.carga_org_lot.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida
from apps.carga_org_lot.tests.test_atomicidade_cadastros_lotacao import _estado
from apps.carga_org_lot.views.catalogs import PatriarcaViewSet

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700002, "usuario_nome": "Gestor da atualização"}


def _requisitar(patriarca, metodo="patch", dados=None):
    request = getattr(APIRequestFactory(), metodo)(
        f"/api/carga-org-lot/patriarcas/{patriarca.pk}/", dados or {}, format="json",
    )
    request.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    acao = "update" if metodo == "put" else "partial_update"
    return PatriarcaViewSet.as_view({metodo: acao})(request, pk=patriarca.pk)


def _dados(patriarca, metodo):
    dados = {"strnome": " Nome atualizado ", "strsiglapatriarca": " pmnovo ",
             "created_by_id": 999, "updated_by_id": 999, "updated_by_name": "Forjado"}
    if metodo == "put":
        dados["idexternopatriarca"] = str(patriarca.idexternopatriarca)
    return dados


def _executar(settings, patriarca, metodo, dados=None, falha=None):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO, side_effect=falha):
        return _requisitar(patriarca, metodo, dados or _dados(patriarca, metodo))


@pytest.mark.parametrize("metodo", ["put", "patch"])
@pytest.mark.parametrize("processo_existente", [False, True])
def test_edicao_audita_antes_depois_ator_e_nao_reabre_processo(
    settings, patriarca, metodo, processo_existente, django_capture_on_commit_callbacks, caplog,
):
    if processo_existente:
        processo = workflow.get_or_create_active_process(patriarca, workflow.AuditActor(700001, "Criador"))
        processo.flgativo = False
        processo.save()
        anterior = list(type(processo).objects.values())
    criador = patriarca.created_by_id
    nome = patriarca.strnome
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        resposta = _executar(settings, patriarca, metodo)
        assert "CARGA_PATRIARCA_ALTERADO" not in caplog.text
    assert resposta.status_code == 200, resposta.data
    assert len(callbacks) == 1
    assert "CARGA_PATRIARCA_ALTERADO" in caplog.text
    patriarca.refresh_from_db()
    assert patriarca.created_by_id == criador
    assert patriarca.updated_by_id == 700002
    assert patriarca.updated_by_name == DECISAO["usuario_nome"]
    assert (patriarca.strnome, patriarca.strsiglapatriarca) == ("Nome atualizado", "PMNOVO")
    evento = HistoricoProcessoCargaInicial.objects.get(stracao="PATRIARCA_ALTERADO")
    assert evento.created_by_id == 700002
    assert evento.jsondetalhes["antes"]["strnome"] == nome
    assert evento.jsondetalhes["depois"]["strnome"] == "Nome atualizado"
    assert evento.jsondetalhes["depois"]["idpatriarca"] == patriarca.pk
    if processo_existente:
        assert evento.idprocessocargainicial_id == processo.pk
        assert list(type(processo).objects.values()) == anterior


@pytest.mark.parametrize("metodo", ["put", "patch"])
@pytest.mark.parametrize("depois", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_auditoria_desfaz_edicao_processo_e_historico(settings, patriarca, metodo, depois, sql):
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
            _executar(settings, patriarca, metodo)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo", ["put", "patch"])
@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_iam_negativo_nao_edita_nem_cria_historico(settings, patriarca, metodo, falha, status):
    anterior = _estado()
    assert _executar(settings, patriarca, metodo, falha=falha()).status_code == status
    assert _estado() == anterior


def test_falha_log_nao_falseia_edicao_auditada(settings, patriarca, django_capture_on_commit_callbacks):
    with patch.object(workflow.logger, "info", side_effect=RuntimeError("log indisponivel")):
        with django_capture_on_commit_callbacks(execute=True):
            assert _executar(settings, patriarca, "patch").status_code == 200
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_ALTERADO").count() == 1


def test_audita_correcao_de_uuid_e_status_sem_alterar_chave_interna(settings, patriarca, status_processando):
    uuid_anterior = str(patriarca.idexternopatriarca)
    status_anterior = patriarca.idstatusprogresso_id
    identificador = str(uuid4())
    resposta = _executar(settings, patriarca, "patch", {
        "idexternopatriarca": identificador, "idstatusprogresso_id": status_processando.pk,
    })
    assert resposta.status_code == 200
    assert resposta.data["idpatriarca"] == patriarca.pk
    dados = HistoricoProcessoCargaInicial.objects.get(stracao="PATRIARCA_ALTERADO").jsondetalhes
    assert dados["antes"]["idexternopatriarca"] == uuid_anterior
    assert dados["depois"]["idexternopatriarca"] == identificador
    assert dados["antes"]["idstatusprogresso_id"] == status_anterior
    assert dados["depois"]["idstatusprogresso_id"] == status_processando.pk


def test_erro_de_integridade_nao_relacionado_nao_e_mascarado(settings, patriarca):
    anterior = _estado()
    original = Patriarca.save

    def salvar_e_falhar(cadastro, *args, **kwargs):
        original(cadastro, *args, **kwargs)
        raise IntegrityError("falha sintetica nao relacionada")

    with patch.object(Patriarca, "save", salvar_e_falhar):
        with pytest.raises(IntegrityError):
            _executar(settings, patriarca, "put")
    assert _estado() == anterior


def test_sigla_de_excluido_continua_reservada(settings, patriarca):
    outro = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="RESERVADA", strnome="Outro",
        datcriacao=patriarca.datcriacao, idstatusprogresso=patriarca.idstatusprogresso,
    )
    outro.delete()
    anterior = _estado()
    resposta = _executar(settings, patriarca, "patch", {"strsiglapatriarca": " reservada "})
    assert resposta.status_code == 400
    assert _estado() == anterior


def _duas_edicoes(settings, operacoes, *, sincronizar_validacao=False):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    barreira = Barrier(2)
    original = GenericAPIView.get_object
    validar_original = PatriarcaSerializer.is_valid

    def ler(visao):
        objeto = original(visao)
        barreira.wait(timeout=15)
        return objeto

    def executar(operacao):
        close_old_connections()
        try:
            return operacao()
        finally:
            connection.close()

    def validar(serializador, **kwargs):
        resultado = validar_original(serializador, **kwargs)
        if sincronizar_validacao:
            barreira.wait(timeout=15)
        return resultado

    with (
        patch.object(GenericAPIView, "get_object", ler),
        patch.object(PatriarcaSerializer, "is_valid", validar),
        patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO),
    ):
        with ThreadPoolExecutor(max_workers=2) as executor:
            return list(executor.map(executar, operacoes))


@pytest.mark.django_db(transaction=True)
def test_edicoes_parciais_concorrentes_preservam_campos_e_cadeia_de_auditoria(settings, patriarca):
    respostas = _duas_edicoes(settings, [
        lambda: _requisitar(patriarca, dados={"strnome": "Nome final"}),
        lambda: _requisitar(patriarca, dados={"strsiglapatriarca": "SIGLAFINAL"}),
    ])
    assert [r.status_code for r in respostas] == [200, 200]
    patriarca.refresh_from_db()
    assert (patriarca.strnome, patriarca.strsiglapatriarca) == ("Nome final", "SIGLAFINAL")
    eventos = list(HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_ALTERADO"))
    assert len(eventos) == 2
    assert eventos[1].jsondetalhes["antes"] == eventos[0].jsondetalhes["depois"]


@pytest.mark.django_db(transaction=True)
def test_uuid_em_disputa_retorna_validacao_sem_erro_sql(settings, patriarca):
    outro = Patriarca.objects.create(
        idexternopatriarca=uuid4(), strsiglapatriarca="OUTRO", strnome="Outro",
        datcriacao=patriarca.datcriacao, idstatusprogresso=patriarca.idstatusprogresso,
    )
    identificador = str(uuid4())
    respostas = _duas_edicoes(settings, [
        lambda: _requisitar(patriarca, dados={"idexternopatriarca": identificador}),
        lambda: _requisitar(outro, dados={"idexternopatriarca": identificador}),
    ], sincronizar_validacao=True)
    assert sorted(r.status_code for r in respostas) == [200, 400]
    assert Patriarca.objects.filter(idexternopatriarca=identificador).count() == 1
    assert HistoricoProcessoCargaInicial.objects.filter(stracao="PATRIARCA_ALTERADO").count() == 1
