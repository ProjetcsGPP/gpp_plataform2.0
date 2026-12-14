"""Observação automática de cargos conserva evidências sem virar decisão humana."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.db import DatabaseError, close_old_connections, connection

from apps.carga_org_lot.models import (
    CargoReferenciaGlobal, EventoAuditoriaManutencao, ImportacaoPlanilha,
    OcorrenciaCargoImportacao, VariacaoCargoGlobal,
)
from apps.carga_org_lot.services.auditoria_manutencao import resumir_manutencao
from apps.carga_org_lot.services import cargos
from apps.carga_org_lot.services.cargos import analyze_imported_positions, learn_position_resolution
from apps.carga_org_lot.services.lotacao import LotacaoValidationReport
from apps.carga_org_lot.services.workflow import AuditActor
from apps.carga_org_lot.tests import test_atomicidade_importacoes as importacoes
from apps.carga_org_lot.tests.view_helpers import arquivo_planilha, conteudo_lotacao

pytestmark = pytest.mark.django_db
organograma = importacoes.organograma


def _importar(settings, organograma, *, cargo="Auxiliar Administrativo", correlacao=None):
    linha = ("SEMAD", "Secretaria de Administração", "Pessoa sintética", "90396100457",
             cargo, "SEMAD", "Secretaria de Administração")
    return importacoes._executar(settings, "upload", {
        "idpatriarca_id": organograma.idpatriarca_id, "idtipocarga_id": 4,
        "idimportacaoorganograma_id": organograma.pk,
        "arquivo": arquivo_planilha(nome="lotacao.xlsx", conteudo=conteudo_lotacao([linha])),
        "created_by_id": 999, "updated_by_id": 999,
    }, correlacao=correlacao)


@pytest.mark.parametrize("correlacao", ["observacao-ensaio-25", None, "invalido\nnao-copiar"])
def test_importacao_audita_referencia_variacao_e_ocorrencia(settings, organograma, tipo_lotacao, correlacao):
    resposta = _importar(settings, organograma, correlacao=correlacao)
    assert resposta.status_code == 201, resposta.data
    eventos = list(EventoAuditoriaManutencao.objects.filter(acao__startswith="IMPORTACAO_"))
    assert len(eventos) == 3
    assert {evento.recurso for evento in eventos} == {"CARGO_REFERENCIA", "VARIACAO_CARGO", "OCORRENCIA_CARGO"}
    for evento in eventos:
        assert evento.acao == "IMPORTACAO_INCLUSAO"
        assert evento.antes is None
        assert (evento.criado_por_id, evento.criado_por_nome) == (700001, "Gestor IAM")
    assert len({evento.correlacao for evento in eventos}) == 1
    if correlacao == "observacao-ensaio-25":
        assert eventos[0].correlacao == correlacao
    else:
        assert len(eventos[0].correlacao) == 32
    variacao = VariacaoCargoGlobal.objects.get()
    referencia = CargoReferenciaGlobal.objects.get()
    ocorrencia = OcorrenciaCargoImportacao.objects.get()
    assert referencia.strstatus == "NOVO"  # Observação não equivale a confirmação humana.
    for alvo in (referencia, variacao, ocorrencia):
        recurso = {CargoReferenciaGlobal: "CARGO_REFERENCIA", VariacaoCargoGlobal: "VARIACAO_CARGO",
                   OcorrenciaCargoImportacao: "OCORRENCIA_CARGO"}[type(alvo)]
        evento = next(evento for evento in eventos if evento.recurso == recurso)
        assert evento.depois == resumir_manutencao(alvo)
    evidencia = json.dumps([evento.depois for evento in eventos])
    assert "90396100457" not in evidencia and "Pessoa sintética" not in evidencia
    assert "sessao-sintetica" not in evidencia


def test_segunda_importacao_nao_inventa_mudanca_de_catalogo(settings, organograma, tipo_lotacao):
    assert _importar(settings, organograma).status_code == 201
    quantidade = EventoAuditoriaManutencao.objects.count()
    assert _importar(settings, organograma).status_code == 201
    novos = list(EventoAuditoriaManutencao.objects.order_by("pk"))[quantidade:]
    assert len(novos) == 1 and novos[0].recurso == "OCORRENCIA_CARGO"
    variacao = VariacaoCargoGlobal.objects.get()
    assert variacao.inttotalocorrencias == variacao.inttotalimportacoes == 2
    assert variacao.inttotalpatriarcas == 1


@pytest.mark.parametrize("confirmada", [False, True])
def test_classificacao_nova_sugestao_ou_confirmacao_fica_auditada(settings, organograma, tipo_lotacao, confirmada):
    CargoReferenciaGlobal.objects.create(
        strnome="Auxiliar Administrativo", strchave="AUXILIAR ADMINISTRATIVO", strstatus="CONFIRMADO",
    )
    cargo = "Auxiliar Administrativo" if confirmada else "Aux. Adm."
    assert _importar(settings, organograma, cargo=cargo).status_code == 201
    variacao = VariacaoCargoGlobal.objects.get()
    assert variacao.strstatus == ("CONFIRMADA" if confirmada else "EM_ANALISE")
    evento = EventoAuditoriaManutencao.objects.get(recurso="VARIACAO_CARGO")
    assert evento.depois == resumir_manutencao(variacao)
    assert not EventoAuditoriaManutencao.objects.filter(acao__startswith="APRENDIZADO_").exists()


@pytest.mark.parametrize("sql", [False, True])
@pytest.mark.parametrize("recurso", ["CARGO_REFERENCIA", "VARIACAO_CARGO", "OCORRENCIA_CARGO"])
def test_falha_de_evento_desfaz_toda_importacao(settings, organograma, tipo_lotacao, recurso, sql):
    antes = importacoes._estado()
    salvar = EventoAuditoriaManutencao.save

    def salvar_e_falhar(instancia, *args, **kwargs):
        salvar(instancia, *args, **kwargs)
        if instancia.recurso == recurso:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica na auditoria de observacao")

    with patch.object(EventoAuditoriaManutencao, "save", salvar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _importar(settings, organograma)
    assert importacoes._estado() == antes


def test_reanalise_sem_mudanca_nao_duplica_eventos(settings, organograma, tipo_lotacao):
    resposta = _importar(settings, organograma)
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    itens = {item.pk: item for item in importacao.itens_lotacao_importados.all()}
    antes = list(EventoAuditoriaManutencao.objects.values())
    analyze_imported_positions(importacao, LotacaoValidationReport(), itens, {
        "created_by_id": 700002, "created_by_name": "Gestor 2",
        "updated_by_id": 700002, "updated_by_name": "Gestor 2",
    })
    assert list(EventoAuditoriaManutencao.objects.values()) == antes


@pytest.mark.parametrize("nova_linha", [False, True])
def test_reanalise_audita_alteracao_com_autoria_e_preserva_criador(settings, organograma, tipo_lotacao, nova_linha):
    resposta = _importar(settings, organograma, cargo="Aux. Adm.")
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    if nova_linha:
        item = importacao.itens_lotacao_importados.get()
        item.pk = None
        item.intlinhaorigem += 1
        item.save()
        alvo = OcorrenciaCargoImportacao.objects.get()
    else:
        CargoReferenciaGlobal.objects.create(
            strnome="Auxiliar Administrativo", strchave="AUXILIAR ADMINISTRATIVO", strstatus="CONFIRMADO",
        )
        alvo = VariacaoCargoGlobal.objects.get()
    antes = resumir_manutencao(alvo)
    quantidade = EventoAuditoriaManutencao.objects.count()
    itens = {item.pk: item for item in importacao.itens_lotacao_importados.all()}
    analyze_imported_positions(importacao, LotacaoValidationReport(), itens, {
        "created_by_id": 700002, "created_by_name": "Gestor 2",
        "updated_by_id": 700002, "updated_by_name": "Gestor 2",
    }, correlacao="reanalise-25")
    novos = list(EventoAuditoriaManutencao.objects.order_by("pk"))[quantidade:]
    assert len(novos) == 1
    evento = novos[0]
    alvo.refresh_from_db()
    assert evento.acao == "IMPORTACAO_ALTERACAO"
    assert evento.antes == antes
    assert evento.depois == resumir_manutencao(alvo)
    assert evento.criado_por_id == alvo.updated_by_id == 700002
    assert alvo.created_by_id == 700001
    assert evento.correlacao == "reanalise-25"


def test_eventos_sobrevivem_a_remocao_da_ocorrencia_sem_liberar_exclusao_historica(settings, organograma, tipo_lotacao):
    resposta = _importar(settings, organograma)
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    ocorrencia = OcorrenciaCargoImportacao.objects.get()
    antes = importacoes._estado()
    assert importacoes._executar(settings, "destroy", pk=importacao.pk, metodo="delete").status_code == 400
    assert importacoes._estado() == antes
    identificador = ocorrencia.pk
    ocorrencia.delete()  # Ensaio da retenção sem FK; não é uma operação oferecida pela API.
    evento = EventoAuditoriaManutencao.objects.get(recurso="OCORRENCIA_CARGO")
    assert evento.depois["idimportacaoplanilha_id"] == importacao.pk
    assert evento.identificador == str(identificador)
    assert not OcorrenciaCargoImportacao.objects.filter(pk=identificador).exists()


@pytest.mark.parametrize("falha", [False, True])
def test_log_de_observacao_so_sai_apos_commit(
    settings, organograma, tipo_lotacao, falha, django_capture_on_commit_callbacks, caplog,
):
    caplog.clear()
    with django_capture_on_commit_callbacks(execute=True):
        if falha:
            with patch("rest_framework.response.Response.__init__", side_effect=RuntimeError("falha sintetica")):
                with pytest.raises(RuntimeError):
                    _importar(settings, organograma)
        else:
            assert _importar(settings, organograma).status_code == 201
        assert "CARGA_MANUTENCAO_AUDITADA" not in caplog.text
    mensagens = [registro.getMessage() for registro in caplog.records
                 if "CARGA_MANUTENCAO_AUDITADA" in registro.getMessage()]
    assert len(mensagens) == (0 if falha else 3)
    assert all("90396100457" not in mensagem and "Pessoa" not in mensagem for mensagem in mensagens)


@pytest.mark.django_db(transaction=True)
def test_observacao_aguarda_aprendizado_e_nao_desfaz_confirmacao(settings, organograma, tipo_lotacao):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    resposta = _importar(settings, organograma)
    importacao = ImportacaoPlanilha.objects.get(pk=resposta.data["idimportacaoplanilha"])
    gravado, liberar, iniciado = Event(), Event(), Event()
    identificadores = []
    registrar = cargos.registrar_manutencao

    def registrar_e_aguardar(*args, **kwargs):
        evento = registrar(*args, **kwargs)
        if evento.acao.startswith("APRENDIZADO_") and evento.recurso == "CARGO_REFERENCIA":
            gravado.set()
            assert liberar.wait(timeout=10)
        return evento

    def executar(aprender):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                if not aprender:
                    cursor.execute("SELECT pg_backend_pid()")
                    identificadores.append(cursor.fetchone()[0])
                    iniciado.set()
            itens = list(importacao.itens_lotacao_importados.all())
            if aprender:
                # Contexto mínimo do serviço; não é teste da autorização HTTP da resolução.
                learn_position_resolution(
                    SimpleNamespace(strcodigo="cargo_correspondencia_sugerida"), itens,
                    action="CORRIGIR_MANUALMENTE", alternative=None,
                    actor=AuditActor(700002, "Gestor 2"), remember=True,
                )
                return None
            return analyze_imported_positions(
                importacao, LotacaoValidationReport(), {item.pk: item for item in itens},
                {"updated_by_id": 700003, "updated_by_name": "Gestor 3"},
            )
        finally:
            connection.close()

    with (patch.object(cargos, "registrar_manutencao", side_effect=registrar_e_aguardar),
          ThreadPoolExecutor(max_workers=2) as executor):
        primeiro = executor.submit(executar, True)
        try:
            assert gravado.wait(timeout=10)
            segundo = executor.submit(executar, False)
            assert iniciado.wait(timeout=10)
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
            assert bloqueado, "A observação deve aguardar o lock real do aprendizado."
        finally:
            liberar.set()
        primeiro.result(timeout=15)
        resumo = segundo.result(timeout=15)
    assert resumo["total_correspondencias_confirmadas"] == 1
    assert VariacaoCargoGlobal.objects.get().strstatus == "CONFIRMADA"
    assert EventoAuditoriaManutencao.objects.filter(acao="IMPORTACAO_ALTERACAO").count() == 0
    assert EventoAuditoriaManutencao.objects.filter(acao__startswith="APRENDIZADO_").count() == 2
