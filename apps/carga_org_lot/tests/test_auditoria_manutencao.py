"""Trilha independente, mínima e atômica dos oito CRUDs auxiliares."""

import json
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, close_old_connections, connection, transaction
from django.db.migrations.exceptions import IrreversibleError
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot.models import EventoAuditoriaManutencao, TokenEnvioCarga
from apps.carga_org_lot.services import auditoria_manutencao as auditoria
from apps.carga_org_lot.tests import test_atomicidade_catalogos_legados as matriz
from apps.carga_org_lot.tests.test_atomicidade_catalogos_legados import OPERACOES, _estado, _executar

recurso = matriz.recurso

pytestmark = pytest.mark.django_db


@pytest.mark.parametrize("metodo,acao", OPERACOES)
def test_toda_manutencao_tem_evento_com_ator_e_snapshots(recurso, metodo, acao):
    antes = auditoria.resumir_manutencao(recurso.alvo)
    resposta = _executar(recurso, metodo, acao)
    assert resposta.status_code == (201 if acao == "create" else 204 if acao == "destroy" else 200)
    pk = resposta.data[recurso.modelo._meta.pk.name] if acao == "create" else recurso.alvo.pk
    evento = EventoAuditoriaManutencao.objects.get(
        recurso=auditoria.RECURSOS[recurso.modelo][0], identificador=str(pk),
    )
    assert evento.acao == {"create": "INCLUSAO", "update": "ALTERACAO",
                           "partial_update": "ALTERACAO", "destroy": "EXCLUSAO"}[acao]
    assert (evento.criado_por_id, evento.criado_por_nome) == (700001, "Gestor IAM")
    assert evento.antes == (None if acao == "create" else antes)
    if acao == "destroy":
        assert evento.depois is None
    else:
        assert evento.depois == auditoria.resumir_manutencao(recurso.modelo.objects.get(pk=pk))
    assert len(evento.correlacao) == 32
    assert "sintetico" not in json.dumps(list(EventoAuditoriaManutencao.objects.values()), default=str)


@pytest.mark.parametrize("metodo,acao", OPERACOES)
@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_inserir_evento_desfaz_mutacao_e_cascata(recurso, metodo, acao, sql):
    antes = _estado()
    salvar = EventoAuditoriaManutencao.save

    def salvar_e_falhar(instancia, *args, **kwargs):
        salvar(instancia, *args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("Falha sintética de auditoria")

    with patch.object(EventoAuditoriaManutencao, "save", salvar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(recurso, metodo, acao)
    assert _estado() == antes


def test_evento_sobrevive_a_remocao_do_objeto(recurso):
    assert _executar(recurso, "post", "create").status_code == 201
    evento = EventoAuditoriaManutencao.objects.get(acao="INCLUSAO")
    recurso.alvo = recurso.modelo.objects.get(pk=evento.identificador)
    assert _executar(recurso, "delete", "destroy").status_code == 204
    evento.refresh_from_db()
    assert evento.depois[recurso.modelo._meta.pk.name] == int(evento.identificador)
    assert not recurso.modelo.objects.filter(pk=evento.identificador).exists()


@pytest.mark.parametrize("operacao", [
    "save", "update", "delete", "delete_queryset", "bulk_update", "upsert", "ignorar",
])
def test_eventos_nao_sao_editaveis_pela_api_orm(recurso, operacao):
    assert _executar(recurso, "post", "create").status_code == 201
    evento = EventoAuditoriaManutencao.objects.get(acao="INCLUSAO")
    antes = list(EventoAuditoriaManutencao.objects.values())
    with pytest.raises(ValidationError):
        if operacao == "save":
            evento.acao = "FORJADO"
            evento.save()
        elif operacao == "update":
            EventoAuditoriaManutencao.objects.filter(pk=evento.pk).update(acao="FORJADO")
        elif operacao == "delete":
            evento.delete()
        elif operacao == "delete_queryset":
            EventoAuditoriaManutencao.objects.all().delete()
        elif operacao == "bulk_update":
            EventoAuditoriaManutencao.objects.bulk_update([evento], ["acao"])
        elif operacao == "upsert":
            EventoAuditoriaManutencao.objects.bulk_create(
                [evento], update_conflicts=True, update_fields=["acao"], unique_fields=["id"],
            )
        else:
            EventoAuditoriaManutencao.objects.bulk_create([evento], ignore_conflicts=True)
    assert list(EventoAuditoriaManutencao.objects.values()) == antes


def test_instancia_nova_com_pk_antigo_nao_sobrescreve_evento(recurso):
    assert _executar(recurso, "post", "create").status_code == 201
    evento = EventoAuditoriaManutencao.objects.get(acao="INCLUSAO")
    antes = list(EventoAuditoriaManutencao.objects.values())
    copia = EventoAuditoriaManutencao(**{
        campo.attname: getattr(evento, campo.attname) for campo in evento._meta.concrete_fields
    })
    with pytest.raises(IntegrityError), transaction.atomic():
        copia.save()
    assert list(EventoAuditoriaManutencao.objects.values()) == antes


def test_token_e_mensagem_nao_sao_copiados_e_cascata_tem_trilha(recurso):
    if recurso.modelo is not TokenEnvioCarga:
        # Os demais recursos continuam exercitando a projeção allowlist.
        assert "strtoken" not in auditoria.resumir_manutencao(recurso.alvo)
        return
    alvo = recurso.alvo
    detalhe = alvo.detalhes.get()
    detalhe.strmensagem = "Mensagem restrita sintética de integração"
    detalhe.save()
    assert _executar(recurso, "patch", "partial_update").status_code == 200
    assert _executar(recurso, "delete", "destroy").status_code == 204
    eventos = list(EventoAuditoriaManutencao.objects.values())
    texto = json.dumps(eventos, default=str)
    assert "sintetico" not in texto
    assert "Mensagem restrita" not in texto
    cascata = EventoAuditoriaManutencao.objects.get(acao="EXCLUSAO_CASCATA")
    assert cascata.identificador == str(detalhe.pk)
    assert cascata.antes["mensagem"]["tamanho_bytes"] > 0
    assert len(cascata.antes["mensagem"]["sha256"]) == 64
    assert EventoAuditoriaManutencao.objects.get(acao="ALTERACAO").campos_alterados == ["strtoken"]


@pytest.mark.parametrize("correlacao", ["ensaio-carga-123", "valor invalido\nrestrito"])
def test_correlacao_validada_e_campos_extras_nao_entram_no_evento(recurso, correlacao):
    resposta = _executar(recurso, "post", "create", {
        **recurso.dados, "antes": {"senha": "nao-copiar"}, "correlacao": "forjada",
        "criado_por_id": 999, "senha": "nao-copiar",
    }, cabecalhos={"HTTP_X_CORRELATION_ID": correlacao})
    assert resposta.status_code == 201
    evento = EventoAuditoriaManutencao.objects.get()
    assert evento.correlacao == correlacao if correlacao == "ensaio-carga-123" else len(evento.correlacao) == 32
    assert evento.criado_por_id == 700001
    assert "nao-copiar" not in json.dumps(list(EventoAuditoriaManutencao.objects.values()), default=str)
    assert "restrito" not in evento.correlacao


@pytest.mark.parametrize("com_evento", [False, True])
def test_guard_da_reversao_nao_remove_evidencia(recurso, com_evento):
    modulo = import_module("apps.carga_org_lot.migrations.0023_evento_auditoria_manutencao")
    if com_evento:
        assert _executar(recurso, "post", "create").status_code == 201
    antes = _estado()
    if com_evento:
        with pytest.raises(IrreversibleError):
            modulo.proteger_trilha_na_reversao(apps, SimpleNamespace(connection=connection))
    else:
        modulo.proteger_trilha_na_reversao(apps, SimpleNamespace(connection=connection))
    assert _estado() == antes


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("falha_resposta", [False, True])
def test_log_tecnico_somente_apos_commit_sem_dados_livres(recurso, caplog, falha_resposta):
    caplog.set_level("INFO", logger="gpp.security")
    if falha_resposta:
        with patch("rest_framework.response.Response.__init__", side_effect=RuntimeError("Falha sintética")):
            with pytest.raises(RuntimeError):
                _executar(recurso, "post", "create")
    else:
        assert _executar(recurso, "post", "create").status_code == 201
    logs = [registro.getMessage() for registro in caplog.records
            if registro.getMessage().startswith("CARGA_MANUTENCAO_AUDITADA")]
    assert len(logs) == (0 if falha_resposta else 1)
    assert "sintetico" not in " ".join(logs)
    assert EventoAuditoriaManutencao.objects.count() == len(logs)


@pytest.mark.django_db(transaction=True)
def test_edicoes_concorrentes_preservam_cadeia_de_auditoria(recurso):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    primeiro_gravado, liberar, segundo_iniciado = Event(), Event(), Event()
    identificadores = []
    registrar = auditoria.registrar_manutencao

    def autorizar(*, credenciais, **kwargs):
        indice = int(credenciais["gpp_session_CARGA_ORG_LOT"][-1])
        return {"usuario_id": 700000 + indice, "usuario_nome": f"Gestor {indice}"}

    def registrar_e_aguardar(*args, **kwargs):
        evento = registrar(*args, **kwargs)
        if kwargs["ator"].user_id == 700001:
            primeiro_gravado.set()
            assert liberar.wait(timeout=10)
        return evento

    def executar(indice):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                if indice == 2:
                    cursor.execute("SELECT pg_backend_pid()")
                    identificadores.append(cursor.fetchone()[0])
                    segundo_iniciado.set()
            valor = (indice == 2) if recurso.campo == "flgativo" else f"Edicao {indice}"
            caminho = f"/api/carga-org-lot/{recurso.rota}/{recurso.alvo.pk}/"
            requisicao = APIRequestFactory().patch(caminho, {recurso.campo: valor}, format="json")
            requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = f"sintetico-{indice}"
            return recurso.visao.as_view({"patch": "partial_update"})(requisicao, pk=recurso.alvo.pk)
        finally:
            connection.close()

    with (
        patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto", side_effect=autorizar),
        patch("apps.carga_org_lot.views.auditoria.registrar_manutencao", side_effect=registrar_e_aguardar),
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        primeiro = executor.submit(executar, 1)
        try:
            assert primeiro_gravado.wait(timeout=10)
            segundo = executor.submit(executar, 2)
            assert segundo_iniciado.wait(timeout=10)
            prazo = monotonic() + 5
            bloqueado = False
            while monotonic() < prazo:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = %s",
                                   [identificadores[0]])
                    bloqueado = cursor.fetchone()[0]
                if bloqueado:
                    break
                sleep(0.01)
            assert bloqueado, "O segundo escritor deve aguardar o lock real do primeiro."
        finally:
            liberar.set()
        assert [primeiro.result(timeout=15).status_code, segundo.result(timeout=15).status_code] == [200, 200]
    eventos = list(EventoAuditoriaManutencao.objects.order_by("id"))
    assert len(eventos) == 2
    assert [evento.criado_por_id for evento in eventos] == [700001, 700002]
    assert eventos[1].antes == eventos[0].depois
