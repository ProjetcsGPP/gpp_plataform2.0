"""Testes do seed funcional de Publicações Institucionais."""

from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.db import DatabaseError, close_old_connections, connection, transaction

from apps.accounts.models import (Aplicacao, Capability, Menu, Role,
                                  RoleCapability)
from apps.pub_institucional.models import (
    ConfiguracaoVisaoPublicacao, EventoAuditoriaVisaoPublicacao, PatriarcaEdocs,
)
from apps.pub_institucional.services import auditoria_visoes, recursos_funcionais
from apps.pub_institucional.services.recursos_funcionais import (
    PERMISSOES_GESTOR_PUBLICACOES, VISOES_INICIAIS_PUBLICACAO,
)
from apps.pub_institucional.tests import test_atomicidade_visoes as ensaio

pytestmark = pytest.mark.django_db


def test_seed_preserva_visao_legada_editada_inativa_e_sua_selecao():
    visao = ConfiguracaoVisaoPublicacao.objects.create(
        codigo="MUNICIPIOS_EDOCS", nome="Visão do gestor", descricao="Descrição mantida",
        fonte="EDOCS", escopo="PERSONALIZADO", ativa=False, versao=7,
        criado_por_id=700001, criado_por_nome="Gestor original",
        atualizado_por_id=700002, atualizado_por_nome="Gestor atual",
    )
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla="PMTESTE", nome="Município sintético",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
    )
    visao.patriarcas.add(patriarca)
    antes = ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get()
    selecao = list(visao.selecoes_patriarcas.values())
    for _ in range(2):
        call_command("semear_publicacoes", stdout=StringIO())
    assert ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get() == antes
    assert list(visao.selecoes_patriarcas.values()) == selecao
    assert not EventoAuditoriaVisaoPublicacao.objects.filter(configuracao_id=visao.pk).exists()


def test_seed_cria_ausentes_com_ator_de_sistema_e_nao_duplica_eventos(
    django_capture_on_commit_callbacks,
):
    saida = StringIO()
    with django_capture_on_commit_callbacks(execute=True):
        call_command("semear_publicacoes", stdout=saida)
    assert "3 criadas e 0 preservadas" in saida.getvalue()
    assert ConfiguracaoVisaoPublicacao.objects.count() == 3
    eventos = list(EventoAuditoriaVisaoPublicacao.objects.all())
    assert len(eventos) == 3
    assert len({evento.correlacao for evento in eventos}) == 1
    for evento in eventos:
        visao = ConfiguracaoVisaoPublicacao.objects.get(pk=evento.configuracao_id)
        assert evento.acao == "INCLUSAO" and evento.origem == "INICIALIZACAO"
        assert evento.antes is None and evento.versao_anterior is None
        assert evento.versao_nova == visao.versao == 1
        assert evento.criado_por_id is evento.atualizado_por_id is None
        assert evento.criado_por_nome == evento.atualizado_por_nome == "Sistema: semear_publicacoes"
        assert visao.criado_por_nome == visao.atualizado_por_nome == evento.criado_por_nome
        assert visao.criado_por_id is visao.atualizado_por_id is None
        assert evento.depois == auditoria_visoes.fotografar_visao(visao)
        assert evento.patriarcas_incluidos == evento.patriarcas_removidos == []
    antes = list(ConfiguracaoVisaoPublicacao.objects.order_by("pk").values())
    auditoria = list(EventoAuditoriaVisaoPublicacao.objects.order_by("pk").values())
    saida = StringIO()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        call_command("semear_publicacoes", stdout=saida)
    assert "0 criadas e 3 preservadas" in saida.getvalue()
    assert list(ConfiguracaoVisaoPublicacao.objects.order_by("pk").values()) == antes
    assert list(EventoAuditoriaVisaoPublicacao.objects.order_by("pk").values()) == auditoria
    # Outros callbacks IAM podem existir; não emitir novo evento técnico de visão.
    assert not any(callback.__qualname__.endswith("emitir_log") for callback in callbacks)


@pytest.mark.parametrize("definicao", VISOES_INICIAIS_PUBLICACAO, ids=lambda item: item["codigo"])
def test_seed_nao_sobrescreve_qualquer_das_tres_visoes(definicao):
    visao = ConfiguracaoVisaoPublicacao.objects.create(
        **{**definicao, "nome": "Nome mantido", "descricao": "Descrição do gestor",
           "escopo": "PERSONALIZADO", "ativa": False, "versao": 9,
           "perfil_calculo_eflow": "COMPLETO_TECNICO" if definicao["fonte"] == "EFLOW" else ""},
    )
    antes = ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get()
    assert recursos_funcionais._semear_visoes_iniciais_publicacoes() == 2
    assert ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get() == antes
    assert EventoAuditoriaVisaoPublicacao.objects.count() == 2
    assert not EventoAuditoriaVisaoPublicacao.objects.filter(configuracao_id=visao.pk).exists()


def test_edicao_http_encadeia_com_inclusao_do_sistema_sem_perder_ator(settings):
    recursos_funcionais._semear_visoes_iniciais_publicacoes()
    visao = ConfiguracaoVisaoPublicacao.objects.get(codigo="MUNICIPIOS_EDOCS")
    inicial = EventoAuditoriaVisaoPublicacao.objects.get(configuracao_id=visao.pk)
    resposta = ensaio._executar(settings, {"nome": "Nome escolhido pelo gestor", "ativa": False}, pk=visao.pk)
    assert resposta.status_code == 200, resposta.data
    evento = EventoAuditoriaVisaoPublicacao.objects.get(configuracao_id=visao.pk, versao_nova=2)
    assert evento.antes == inicial.depois
    assert evento.origem == "HTTP_ADMIN" and evento.criado_por_id == 700001
    antes = ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get()
    assert recursos_funcionais._semear_visoes_iniciais_publicacoes() == 0
    assert ConfiguracaoVisaoPublicacao.objects.filter(pk=visao.pk).values().get() == antes
    assert EventoAuditoriaVisaoPublicacao.objects.filter(configuracao_id=visao.pk).count() == 2


@pytest.mark.parametrize("sql", [False, True])
def test_falha_na_auditoria_do_seed_desfaz_iam_visoes_eventos_e_callbacks(
    sql, django_capture_on_commit_callbacks,
):
    aplicacao = Aplicacao.objects.create(
        codigointerno="PUB_INSTITUCIONAL", nomeaplicacao="Nome preservado no rollback",
        isshowinportal=False,
    )
    antes = Aplicacao.objects.filter(pk=aplicacao.pk).values().get()
    salvar = EventoAuditoriaVisaoPublicacao.save

    def salvar_e_falhar(evento, *args, **kwargs):
        salvar(evento, *args, **kwargs)
        if EventoAuditoriaVisaoPublicacao.objects.count() == 2:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("Falha sintética após segunda inclusão")

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with patch.object(EventoAuditoriaVisaoPublicacao, "save", salvar_e_falhar):
            with pytest.raises(DatabaseError if sql else RuntimeError), transaction.atomic():
                recursos_funcionais.semear_recursos_funcionais_publicacoes()
    assert Aplicacao.objects.filter(pk=aplicacao.pk).values().get() == antes
    assert not Role.objects.filter(aplicacao=aplicacao).exists()
    assert not Menu.objects.filter(aplicacao=aplicacao).exists()
    assert not Capability.objects.filter(aplicacao=aplicacao).exists()
    assert not ConfiguracaoVisaoPublicacao.objects.exists()
    assert not EventoAuditoriaVisaoPublicacao.objects.exists()
    assert callbacks == []


def test_falha_no_logger_nao_apaga_inclusoes_auditadas(django_capture_on_commit_callbacks):
    with patch.object(auditoria_visoes.logger, "info", side_effect=RuntimeError("Falha sintética de log")):
        with django_capture_on_commit_callbacks(execute=True):
            recursos_funcionais._semear_visoes_iniciais_publicacoes()
    assert EventoAuditoriaVisaoPublicacao.objects.count() == 3
    assert ConfiguracaoVisaoPublicacao.objects.count() == 3


def test_http_nao_pode_usar_ator_de_sistema():
    with pytest.raises(ValueError, match="ator IAM identificado"):
        auditoria_visoes.registrar_evento_visao(
            configuracao=None, antes=None, ator=SimpleNamespace(usuario_id=None, nome="Sistema"),
        )


@pytest.mark.django_db(transaction=True)
def test_duas_inicializacoes_concorrentes_nao_duplicam_visao_ou_auditoria():
    entrou = Event()
    liberar = Event()
    segunda_iniciada = Event()
    processos = {}
    registrar = recursos_funcionais.registrar_inclusao_inicial_visao

    def registrar_com_pausa(**kwargs):
        if kwargs["configuracao"].codigo == "MUNICIPIOS_EDOCS":
            entrou.set()
            assert liberar.wait(10), "Ensaio não liberou a primeira transação"
        return registrar(**kwargs)

    def executar(segundo=False):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_backend_pid()")
                processos[segundo] = cursor.fetchone()[0]
            if segundo:
                segunda_iniciada.set()
            return recursos_funcionais._semear_visoes_iniciais_publicacoes()
        finally:
            connection.close()

    with patch.object(recursos_funcionais, "registrar_inclusao_inicial_visao", registrar_com_pausa):
        with ThreadPoolExecutor(max_workers=2) as executor:
            primeira = executor.submit(executar)
            try:
                assert entrou.wait(10)
                segunda = executor.submit(executar, True)
                assert segunda_iniciada.wait(10)
                limite = monotonic() + 5
                while monotonic() < limite:
                    with connection.cursor() as cursor:
                        cursor.execute(
                            "SELECT %s = ANY(pg_blocking_pids(%s))",
                            [processos[False], processos[True]],
                        )
                        if cursor.fetchone()[0]:
                            break
                    sleep(0.02)
                else:
                    pytest.fail("A segunda inclusão não aguardou a primeira no PostgreSQL")
            finally:
                liberar.set()
            assert sorted([primeira.result(timeout=15), segunda.result(timeout=15)]) == [0, 3]
    assert ConfiguracaoVisaoPublicacao.objects.count() == 3
    assert EventoAuditoriaVisaoPublicacao.objects.count() == 3


def test_seed_publicacoes_reconcilia_contrato_funcional_sem_ativar_operacao():
    aplicacao, _ = Aplicacao.objects.update_or_create(
        codigointerno="PUB_INSTITUCIONAL",
        defaults={
            "nomeaplicacao": "Nome anterior",
            "base_url": "https://publicacoes.exemplo.local/",
            "isshowinportal": False,
            "isappbloqueada": True,
            "isappproductionready": True,
        },
    )

    call_command("semear_publicacoes", stdout=StringIO())
    call_command("semear_publicacoes", stdout=StringIO())

    aplicacao.refresh_from_db()
    assert aplicacao.nomeaplicacao == "Publicações Institucionais"
    assert aplicacao.base_url == "https://publicacoes.exemplo.local/"
    assert aplicacao.isshowinportal is True
    assert aplicacao.isappbloqueada is True
    assert aplicacao.isappproductionready is True

    perfil = Role.objects.get(
        aplicacao=aplicacao,
        codigoperfil="GESTOR_PUBLICACOES",
    )
    assert perfil.nomeperfil == "Gestor de Publicações"
    assert perfil.group.name == "PUB_INSTITUCIONAL_GESTOR_PUBLICACOES"
    assert set(
        perfil.group.permissions.filter(
            content_type__app_label="pub_institucional"
        ).values_list("codename", flat=True)
    ) >= set(PERMISSOES_GESTOR_PUBLICACOES)

    assert set(
        Capability.objects.filter(aplicacao=aplicacao).values_list(
            "codigo", flat=True
        )
    ) >= {
        "CATALOGO_EDOCS",
        "COLETAS_EDOCS",
        "DIVERGENCIAS_EDOCS",
        "AUDITORIA_EDOCS",
        "COLETA_DADOS",
        "PUBLICACOES",
    }
    assert set(
        RoleCapability.objects.filter(
            aplicacao=aplicacao,
            role=perfil,
        ).values_list("capability__codigo", flat=True)
    ) >= {
        "CATALOGO_EDOCS",
        "COLETAS_EDOCS",
        "DIVERGENCIAS_EDOCS",
        "AUDITORIA_EDOCS",
        "COLETA_DADOS",
        "PUBLICACOES",
    }

    menus = {
        codigo: (rota, capability, parent, nome)
        for codigo, rota, capability, parent, nome in Menu.objects.filter(
            aplicacao=aplicacao,
            codigo__in={
                "PATRIARCAS",
                "PATRIARCAS_EDOCS",
                "COLETAS_EDOCS",
                "DIVERGENCIAS_EDOCS",
                "AUDITORIA_EDOCS",
                "COLETA_DADOS",
                "COLETA_EDOCS_MENSAL",
                "COLETA_EFLOW",
                "PUBLICACOES",
                "GESTAO_PUBLICACOES",
                "VISOES_PUBLICACAO",
                "HISTORICO_PUBLICACOES",
            },
        )
        .values_list(
            "codigo",
            "rota",
            "capability__codigo",
            "parent__codigo",
            "nome",
        )
    }
    assert menus == {
        "PATRIARCAS": ("", None, None, "Patriarcas"),
        "PATRIARCAS_EDOCS": (
            "/publicacoes/patriarcas",
            "CATALOGO_EDOCS",
            "PATRIARCAS",
            "Catálogo",
        ),
        "COLETAS_EDOCS": (
            "/publicacoes/coletas",
            "COLETAS_EDOCS",
            "PATRIARCAS",
            "Coletas",
        ),
        "DIVERGENCIAS_EDOCS": (
            "/publicacoes/divergencias",
            "DIVERGENCIAS_EDOCS",
            "PATRIARCAS",
            "Divergências",
        ),
        "AUDITORIA_EDOCS": (
            "/publicacoes/auditoria",
            "AUDITORIA_EDOCS",
            "PATRIARCAS",
            "Auditoria",
        ),
        "COLETA_DADOS": ("", None, None, "Coleta de Dados"),
        "COLETA_EDOCS_MENSAL": (
            "/publicacoes/coleta-dados/edocs",
            "COLETA_DADOS",
            "COLETA_DADOS",
            "E-Docs",
        ),
        "COLETA_EFLOW": (
            "/publicacoes/coleta-dados/eflow",
            "COLETA_DADOS",
            "COLETA_DADOS",
            "E-Flow",
        ),
        "PUBLICACOES": ("", None, None, "Publicações"),
        "GESTAO_PUBLICACOES": (
            "/publicacoes/gestao",
            "PUBLICACOES",
            "PUBLICACOES",
            "Gestão",
        ),
        "VISOES_PUBLICACAO": (
            "/publicacoes/visoes",
            "PUBLICACOES",
            "PUBLICACOES",
            "Visões",
        ),
        "HISTORICO_PUBLICACOES": (
            "/publicacoes/historico",
            "PUBLICACOES",
            "PUBLICACOES",
            "Histórico",
        ),
    }
