"""Manutenções HTTP: trilha independente, redação, imutabilidade e rollback."""

import hashlib
from importlib import import_module
import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import UUID, uuid4

import pytest
from django.apps import apps
from django.core.exceptions import ValidationError
from django.db import DatabaseError, connection, transaction
from drf_spectacular.generators import SchemaGenerator

from apps.pub_institucional.models import (
    ConfiguracaoVisaoPublicacao, EventoAuditoriaVisaoPublicacao, PatriarcaEdocs,
)
from apps.pub_institucional.services import auditoria_visoes
from apps.pub_institucional.tests import test_atomicidade_visoes as ensaio

pytestmark = pytest.mark.django_db


@pytest.fixture
def patriarcas():
    return [PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla=f"PM{indice}", nome=f"Município {indice}",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
    ) for indice in (1, 2)]


def _referencia(patriarca):
    return {"id": patriarca.pk, "id_externo": str(patriarca.id_externo)}


def _eventos(visao):
    return EventoAuditoriaVisaoPublicacao.objects.filter(configuracao_id=visao.pk).order_by("versao_nova")


def test_inclusao_preserva_ator_versao_selecao_e_redige_descricao(settings, patriarcas):
    descricao = "Texto livre restrito de ensaio: ação de configuração"
    with patch.object(auditoria_visoes.logger, "info") as log:
        resposta = ensaio._executar(settings, {
            "codigo": uuid4().hex, "nome": "Visão", "descricao": descricao,
            "fonte": "EDOCS", "escopo": "PERSONALIZADO", "patriarcas_ids": [patriarcas[0].pk],
            "criado_por_id": 999, "correlacao": "forjada", "versao": 999,
        }, correlacao="ensaio:inclusao-1")
        assert resposta.status_code == 201, resposta.data
        log.assert_not_called()  # Somente após commit, nunca antes da resposta.
    evento = EventoAuditoriaVisaoPublicacao.objects.get(configuracao_id=resposta.data["id"])
    assert (evento.acao, evento.versao_anterior, evento.versao_nova) == ("INCLUSAO", None, 1)
    assert (evento.criado_por_id, evento.criado_por_nome) == (700001, "Gestor 700001")
    assert evento.origem == "HTTP_ADMIN"
    assert evento.correlacao == "ensaio:inclusao-1"
    assert evento.antes is None
    assert evento.depois["patriarcas"] == evento.patriarcas_incluidos == [_referencia(patriarcas[0])]
    assert evento.patriarcas_removidos == []
    assert evento.depois["descricao"] == {
        "bytes_utf8": len(descricao.encode("utf-8")),
        "sha256": hashlib.sha256(descricao.encode("utf-8")).hexdigest(),
    }
    assert descricao not in json.dumps(evento.depois, ensure_ascii=False)
    assert "sessao" not in evento.depois


def test_remocao_da_selecao_conserva_referencia_e_cadeia(settings, patriarcas):
    visao = ensaio._criar(settings, patriarcas)
    anterior = _eventos(visao).get()
    resposta = ensaio._executar(settings, {"patriarcas_ids": [patriarcas[1].pk]}, pk=visao.pk, ator=700002)
    assert resposta.status_code == 200, resposta.data
    evento = _eventos(visao).last()
    assert evento.antes == anterior.depois
    assert evento.campos_alterados == ["patriarcas"]
    assert evento.patriarcas_removidos == [_referencia(patriarcas[0])]
    assert evento.patriarcas_incluidos == [_referencia(patriarcas[1])]
    assert evento.criado_por_id == 700002
    assert not visao.selecoes_patriarcas.filter(patriarca=patriarcas[0]).exists()
    assert evento.depois == auditoria_visoes.fotografar_visao(ConfiguracaoVisaoPublicacao.objects.get(pk=visao.pk))


def test_patch_sem_delta_funcional_e_auditado_sem_inventar_mudancas(settings, patriarcas):
    visao = ensaio._criar(settings, patriarcas)
    resposta = ensaio._executar(settings, {}, pk=visao.pk)
    assert resposta.status_code == 200, resposta.data
    evento = _eventos(visao).last()
    assert (evento.versao_anterior, evento.versao_nova) == (1, 2)
    assert evento.campos_alterados == evento.patriarcas_incluidos == evento.patriarcas_removidos == []


def test_inativacao_e_reativacao_preservam_historico(settings, patriarcas):
    visao = ensaio._criar(settings, patriarcas)
    for versao, ativa in [(2, False), (3, True)]:
        resposta = ensaio._executar(settings, {"ativa": ativa}, pk=visao.pk)
        assert resposta.status_code == 200, resposta.data
        evento = _eventos(visao).last()
        assert evento.versao_nova == versao
        assert evento.campos_alterados == ["ativa"]
        assert evento.depois["ativa"] is ativa


@pytest.mark.parametrize("atualizar", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_gravar_evento_desfaz_toda_manutencao(
    settings, patriarcas, atualizar, sql, django_capture_on_commit_callbacks,
):
    visao = ensaio._criar(settings, patriarcas)
    antes = ensaio._estado()
    salvar = EventoAuditoriaVisaoPublicacao.save

    def salvar_e_falhar(evento, *args, **kwargs):
        salvar(evento, *args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos evento")

    dados = {"codigo": uuid4().hex, "nome": "Novo nome", "fonte": "EDOCS", "escopo": "TODOS"}
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with patch.object(EventoAuditoriaVisaoPublicacao, "save", salvar_e_falhar):
            with pytest.raises(DatabaseError if sql else RuntimeError):
                ensaio._executar(settings, dados, pk=visao.pk if atualizar else None)
    assert ensaio._estado() == antes
    assert callbacks == []


def test_log_pos_commit_nao_contem_snapshots(settings, patriarcas, django_capture_on_commit_callbacks, caplog):
    with django_capture_on_commit_callbacks(execute=True):
        visao = ensaio._criar(settings, patriarcas)
    evento = _eventos(visao).get()
    mensagem = next(registro.getMessage() for registro in caplog.records
                    if "PUBLICACOES_VISAO_AUDITADA" in registro.getMessage())
    assert str(evento.pk) in mensagem and str(visao.pk) in mensagem
    assert "Visão original" not in mensagem
    assert "Gestor 700001" not in mensagem
    assert "sintetica-700001" not in mensagem


def test_falha_do_log_nao_apaga_evento_confirmado(settings, patriarcas, django_capture_on_commit_callbacks):
    with patch.object(auditoria_visoes.logger, "info", side_effect=RuntimeError("falha de log sintetica")):
        with django_capture_on_commit_callbacks(execute=True):
            visao = ensaio._criar(settings, patriarcas)
    assert _eventos(visao).count() == 1


@pytest.mark.parametrize("correlacao", [None, "", "x" * 65, "inválida", "quebra\r\nlinha"])
def test_correlacao_invalida_recebe_uuid_local(settings, patriarcas, correlacao):
    resposta = ensaio._executar(settings, {
        "codigo": uuid4().hex, "nome": "Visão", "fonte": "EDOCS", "escopo": "TODOS",
    }, correlacao=correlacao)
    assert resposta.status_code == 201, resposta.data
    evento = EventoAuditoriaVisaoPublicacao.objects.get(configuracao_id=resposta.data["id"])
    assert UUID(evento.correlacao).hex == evento.correlacao


@pytest.mark.parametrize("operacao", [
    "save", "delete", "update", "queryset_delete", "bulk_update", "upsert", "ignorar_conflito", "pk_existente",
])
def test_evento_recusa_alteracao_ou_remocao(settings, patriarcas, operacao):
    visao = ensaio._criar(settings, patriarcas)
    evento = _eventos(visao).get()
    with pytest.raises((ValidationError, DatabaseError)), transaction.atomic():
        if operacao == "save":
            evento.save()
        elif operacao == "delete":
            evento.delete()
        elif operacao == "update":
            _eventos(visao).update(origem="FORJADA")
        elif operacao == "queryset_delete":
            _eventos(visao).delete()
        elif operacao == "bulk_update":
            EventoAuditoriaVisaoPublicacao.objects.bulk_update([evento], ["origem"])
        elif operacao == "upsert":
            EventoAuditoriaVisaoPublicacao.objects.bulk_create(
                [evento], update_conflicts=True, update_fields=["origem"], unique_fields=["pk"],
            )
        elif operacao == "ignorar_conflito":
            EventoAuditoriaVisaoPublicacao.objects.bulk_create([evento], ignore_conflicts=True)
        else:
            evento._state.adding = True  # pylint: disable=protected-access
            evento.save()
    assert _eventos(visao).count() == 1
    assert _eventos(visao).get().origem == "HTTP_ADMIN"


def test_guarda_de_reversao_e_independencia_do_modelo(settings, patriarcas):
    migracao = import_module("apps.pub_institucional.migrations.0018_evento_auditoria_visao_publicacao")
    migracao.impedir_reversao_com_eventos(apps, SimpleNamespace(connection=connection))
    ensaio._criar(settings, patriarcas)
    with pytest.raises(RuntimeError, match="preservar"):
        migracao.impedir_reversao_com_eventos(apps, SimpleNamespace(connection=connection))
    assert not any(campo.is_relation for campo in EventoAuditoriaVisaoPublicacao._meta.get_fields())


def test_visao_legada_nao_ganha_historico_ficticio(settings):
    visao = ConfiguracaoVisaoPublicacao.objects.create(
        codigo=uuid4().hex, nome="Legada", fonte="EDOCS", escopo="TODOS", versao=4,
    )
    resposta = ensaio._executar(settings, {"nome": "Revisada"}, pk=visao.pk)
    assert resposta.status_code == 200, resposta.data
    evento = _eventos(visao).get()
    assert (evento.versao_anterior, evento.versao_nova) == (4, 5)


@pytest.mark.django_db(transaction=True)
def test_concorrencia_preserva_cadeia_de_eventos_e_selecao_removida(settings, patriarcas):
    visao = ensaio._criar(settings, patriarcas)
    respostas = ensaio._edicoes_sobrepostas(
        settings, visao, {"patriarcas_ids": [p.pk for p in patriarcas]},
        {"patriarcas_ids": [patriarcas[1].pk]},
    )
    assert [resposta.status_code for resposta in respostas] == [200, 200]
    eventos = list(_eventos(visao))
    assert [evento.versao_nova for evento in eventos] == [1, 2, 3]
    assert eventos[0].depois == eventos[1].antes
    assert eventos[1].depois == eventos[2].antes
    assert eventos[2].patriarcas_removidos == [_referencia(patriarcas[0])]


def test_auditoria_nao_e_exposta_no_schema_publico():
    esquema = SchemaGenerator().get_schema(request=None, public=True)
    assert not any("EventoAuditoriaVisaoPublicacao" in nome for nome in esquema["components"]["schemas"])
