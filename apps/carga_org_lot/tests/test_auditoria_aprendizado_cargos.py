"""Aprendizado humano compartilha a transação e a trilha do catálogo local."""

import json
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch

import pytest
from django.db import DatabaseError, close_old_connections, connection

from apps.carga_org_lot.models import (
    CargoReferenciaGlobal, EventoAuditoriaManutencao, MapeamentoCargoPatriarca,
    ResolucaoValidacao, VariacaoCargoGlobal,
)
from apps.carga_org_lot.services.auditoria_manutencao import resumir_manutencao
from apps.carga_org_lot.services import cargos
from apps.carga_org_lot.services.cargos import learn_position_resolution
from apps.carga_org_lot.services.workflow import AuditActor
from apps.carga_org_lot.tests.test_atomicidade_importacoes import _estado
from apps.carga_org_lot.tests import test_atomicidade_revisao_lotacao as revisao
from apps.carga_org_lot.tests.test_atomicidade_revisao_lotacao import _dados, _postar

pytestmark = pytest.mark.django_db
critica = revisao.critica


def _eventos_aprendizado():
    return EventoAuditoriaManutencao.objects.filter(acao__startswith="APRENDIZADO_")


@pytest.fixture
def aprendizado(critica):
    critica.strcodigo = "cargo_correspondencia_sugerida"
    critica.save()
    return critica


def _preparar(caso, acao="CORRIGIR_MANUALMENTE", escopo="GLOBAL", *, nova=False):
    dados = _dados(caso, acao)
    dados.update(memorizar_cargo=True, escopo_cargo=escopo)
    if nova:
        dados["alteracoes"][0]["campos"]["strcargonormalizado"] = "Cargo sintético novo"
        return dados, None
    item = caso.itens.get()
    referencia = CargoReferenciaGlobal.objects.get(strchave=item.strcargonormalizado.upper())
    referencia.created_by_id = 700000
    referencia.created_by_name = "Criador original"
    referencia.save()
    if acao == "APLICAR_SUGESTAO":
        alternativa = caso.alternativas.get(pk=dados["alternativa_id"])
        alternativa.idcargoreferencia = referencia
        alternativa.save()
    return dados, referencia


@pytest.mark.parametrize("escopo", ["GLOBAL", "PATRIARCA"])
@pytest.mark.parametrize("acao", ["CORRIGIR_MANUALMENTE", "ACEITAR_COMO_INFORMADO", "APLICAR_SUGESTAO"])
def test_aprendizado_http_audita_confirmacao_e_vinculo(settings, aprendizado, escopo, acao):
    dados, referencia = _preparar(aprendizado, acao, escopo)
    variacao = aprendizado.itens.get().idvariacaocargo
    antes_referencia = resumir_manutencao(referencia)
    antes_variacao = resumir_manutencao(variacao)
    resposta = _postar(settings, aprendizado, dados, correlacao="aprendizado-ensaio-24")
    assert resposta.status_code == 200, resposta.data
    eventos = list(_eventos_aprendizado().order_by("pk"))
    assert len(eventos) == 2
    referencia.refresh_from_db()
    variacao.refresh_from_db()
    assert eventos[0].acao == "APRENDIZADO_ALTERACAO"
    assert eventos[0].antes == antes_referencia
    assert eventos[0].depois == resumir_manutencao(referencia)
    assert eventos[0].campos_alterados == ["strstatus"]
    assert referencia.created_by_id == 700000
    alvo = variacao if escopo == "GLOBAL" else MapeamentoCargoPatriarca.objects.get()
    assert eventos[1].recurso == ("VARIACAO_CARGO" if escopo == "GLOBAL" else "MAPEAMENTO_CARGO")
    assert eventos[1].antes == (antes_variacao if escopo == "GLOBAL" else None)
    assert eventos[1].depois == resumir_manutencao(alvo)
    assert eventos[1].acao == ("APRENDIZADO_ALTERACAO" if escopo == "GLOBAL" else "APRENDIZADO_INCLUSAO")
    if escopo == "PATRIARCA":
        assert resumir_manutencao(variacao) == antes_variacao
    for evento in eventos:
        assert (evento.criado_por_id, evento.criado_por_nome) == (700003, "Gestor 700003")
        assert evento.correlacao == "aprendizado-ensaio-24"
    assert aprendizado.resolucoes.count() == 1
    evidencia = json.dumps([evento.antes for evento in eventos] + [evento.depois for evento in eventos])
    assert "90396100457" not in evidencia
    assert "Pessoa sintética" not in evidencia
    assert "sessao-sintetica" not in evidencia


@pytest.mark.parametrize("escopo", ["GLOBAL", "PATRIARCA"])
@pytest.mark.parametrize("correlacao", [None, "invalido\nnao-copiar"])
def test_inclusao_de_referencia_tem_evento_e_correlacao_unica(settings, aprendizado, escopo, correlacao):
    dados, _ = _preparar(aprendizado, escopo=escopo, nova=True)
    resposta = _postar(settings, aprendizado, dados, correlacao=correlacao)
    assert resposta.status_code == 200, resposta.data
    eventos = list(_eventos_aprendizado().order_by("pk"))
    assert len(eventos) == 2
    referencia = CargoReferenciaGlobal.objects.get(strchave="CARGO SINTETICO NOVO")
    assert eventos[0].acao == "APRENDIZADO_INCLUSAO"
    assert eventos[0].antes is None
    assert eventos[0].depois == resumir_manutencao(referencia)
    assert referencia.created_by_id == 700003
    assert eventos[0].correlacao == eventos[1].correlacao
    assert len(eventos[0].correlacao) == 32


def test_mapeamento_local_existente_reassocia_reativa_e_preserva_criador(settings, aprendizado):
    dados, referencia = _preparar(aprendizado, escopo="PATRIARCA")
    outro = CargoReferenciaGlobal.objects.create(strnome="Outro", strchave="OUTRO")
    mapeamento = MapeamentoCargoPatriarca.objects.create(
        idpatriarca=aprendizado.idrelatoriovalidacao.idimportacaoplanilha.idpatriarca,
        idvariacaocargo=aprendizado.itens.get().idvariacaocargo,
        idcargoreferencia=outro, flgativo=False, created_by_id=700000,
    )
    antes = resumir_manutencao(mapeamento)
    assert _postar(settings, aprendizado, dados).status_code == 200
    evento = EventoAuditoriaManutencao.objects.get(recurso="MAPEAMENTO_CARGO")
    mapeamento.refresh_from_db()
    assert evento.antes == antes
    assert evento.depois == resumir_manutencao(mapeamento)
    assert evento.campos_alterados == ["flgativo", "idcargoreferencia_id"]
    assert mapeamento.created_by_id == 700000
    assert mapeamento.updated_by_id == 700003
    assert mapeamento.idcargoreferencia == referencia


@pytest.mark.parametrize("escopo", ["GLOBAL", "PATRIARCA"])
def test_vinculo_inalterado_nao_inventa_manutencao(settings, aprendizado, escopo):
    dados, referencia = _preparar(aprendizado, escopo=escopo)
    referencia.strstatus = "CONFIRMADO"
    referencia.save()
    variacao = aprendizado.itens.get().idvariacaocargo
    if escopo == "GLOBAL":
        variacao.strstatus = "CONFIRMADA"
        variacao.idcargoreferencia = referencia
        variacao.save()
    else:
        MapeamentoCargoPatriarca.objects.create(
            idpatriarca=aprendizado.idrelatoriovalidacao.idimportacaoplanilha.idpatriarca,
            idvariacaocargo=variacao, idcargoreferencia=referencia,
        )
    assert _postar(settings, aprendizado, dados).status_code == 200
    assert aprendizado.resolucoes.count() == 1
    assert not _eventos_aprendizado().exists()


@pytest.mark.parametrize("sql", [False, True])
@pytest.mark.parametrize("recurso,escopo", [
    ("CARGO_REFERENCIA", "GLOBAL"), ("VARIACAO_CARGO", "GLOBAL"), ("MAPEAMENTO_CARGO", "PATRIARCA"),
])
def test_falha_da_auditoria_desfaz_aprendizado_e_resolucao(
    settings, aprendizado, recurso, escopo, sql, django_capture_on_commit_callbacks, caplog,
):
    dados, _ = _preparar(aprendizado, escopo=escopo)
    antes = _estado()
    salvar = EventoAuditoriaManutencao.save

    def salvar_e_falhar(instancia, *args, **kwargs):
        salvar(instancia, *args, **kwargs)
        if instancia.recurso == recurso:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica na auditoria de aprendizado")

    caplog.clear()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with patch.object(EventoAuditoriaManutencao, "save", salvar_e_falhar):
            with pytest.raises((RuntimeError, DatabaseError)):
                _postar(settings, aprendizado, dados)
    assert _estado() == antes
    assert not callbacks
    assert "CARGA_MANUTENCAO_AUDITADA" not in caplog.text


def test_log_somente_apos_commit_sem_dados_da_linha(
    settings, aprendizado, django_capture_on_commit_callbacks, caplog,
):
    dados, _ = _preparar(aprendizado)
    caplog.clear()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert _postar(settings, aprendizado, dados, correlacao="aprendizado-log").status_code == 200
        assert "CARGA_MANUTENCAO_AUDITADA" not in caplog.text
    assert len(callbacks) == 2
    mensagens = [registro.getMessage() for registro in caplog.records
                 if "CARGA_MANUTENCAO_AUDITADA" in registro.getMessage()]
    assert len(mensagens) == 2
    assert all("correlacao=aprendizado-log" in mensagem for mensagem in mensagens)
    assert all("90396100457" not in mensagem and "Auxiliar" not in mensagem for mensagem in mensagens)


def test_objeto_desatualizado_nao_inventa_confirmacao(aprendizado):
    dados, referencia = _preparar(aprendizado, "APLICAR_SUGESTAO")
    alternativa = aprendizado.alternativas.get(pk=dados["alternativa_id"])
    assert alternativa.idcargoreferencia.strstatus != "CONFIRMADO"
    CargoReferenciaGlobal.objects.filter(pk=referencia.pk).update(strstatus="CONFIRMADO")
    learn_position_resolution(
        aprendizado, list(aprendizado.itens.all()), action="APLICAR_SUGESTAO",
        alternative=alternativa, actor=AuditActor(700003, "Gestor 700003"),
    )
    assert not _eventos_aprendizado().filter(recurso="CARGO_REFERENCIA").exists()
    assert _eventos_aprendizado().filter(recurso="VARIACAO_CARGO").count() == 1


@pytest.mark.parametrize("acao", ["CORRIGIR_MANUALMENTE", "ACEITAR_COMO_INFORMADO", "DESCARTAR_LINHAS"])
def test_sem_memorizacao_nao_altera_catalogo_nem_audita(settings, aprendizado, acao):
    dados = _dados(aprendizado, acao)
    antes = list(CargoReferenciaGlobal.objects.values()), list(VariacaoCargoGlobal.objects.values())
    assert _postar(settings, aprendizado, dados).status_code == 200
    assert antes == (list(CargoReferenciaGlobal.objects.values()), list(VariacaoCargoGlobal.objects.values()))
    assert not _eventos_aprendizado().exists()
    assert ResolucaoValidacao.objects.count() == 1


def test_chamada_direta_do_servico_tambem_desfaz_aprendizado(aprendizado):
    dados, _ = _preparar(aprendizado, "APLICAR_SUGESTAO")
    alternativa = aprendizado.alternativas.get(pk=dados["alternativa_id"])
    antes = _estado()
    with patch.object(EventoAuditoriaManutencao, "save", side_effect=RuntimeError("falha sintetica")):
        with pytest.raises(RuntimeError):
            learn_position_resolution(
                aprendizado, list(aprendizado.itens.all()), action="APLICAR_SUGESTAO",
                alternative=alternativa, actor=AuditActor(700003, "Gestor 700003"),
            )
    assert _estado() == antes


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("escopo", ["GLOBAL", "PATRIARCA"])
def test_decisoes_concorrentes_recarregam_vinculo_e_encadeiam_eventos(aprendizado, escopo):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    referencias = [CargoReferenciaGlobal.objects.create(
        strnome=f"Cargo {indice}", strchave=f"CARGO {indice}", strstatus="CONFIRMADO",
    ) for indice in (1, 2)]
    primeiro_gravado, liberar, segundo_iniciado = Event(), Event(), Event()
    identificadores = []
    registrar = cargos.registrar_manutencao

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
            itens = list(aprendizado.itens.all())
            itens[0].strcargonormalizado = referencias[indice - 1].strnome
            learn_position_resolution(
                aprendizado, itens, action="CORRIGIR_MANUALMENTE", alternative=None,
                actor=AuditActor(700000 + indice, f"Gestor {indice}"), remember=True,
                scope=escopo, correlacao=f"concorrencia-aprendizado-{indice}",
            )
        finally:
            connection.close()

    with (patch.object(cargos, "registrar_manutencao", side_effect=registrar_e_aguardar),
          ThreadPoolExecutor(max_workers=2) as executor):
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
            assert bloqueado, "O segundo escritor precisa aguardar o lock real do primeiro."
        finally:
            liberar.set()
        primeiro.result(timeout=15)
        segundo.result(timeout=15)
    eventos = list(_eventos_aprendizado().order_by("pk"))
    assert len(eventos) == 2
    assert [evento.criado_por_id for evento in eventos] == [700001, 700002]
    assert eventos[1].antes == eventos[0].depois
    assert eventos[1].depois["idcargoreferencia_id"] == referencias[1].pk
