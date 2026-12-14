"""Visões editadas durante associação/recálculo: snapshots coerentes no PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection
from django.utils import timezone
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ColetaEflow, ColetaMensalEdocs, CompetenciaEdocs, ConfiguracaoVisaoPublicacao,
    DefinicaoFluxoEflow, HistoricoPublicacao, PatriarcaEdocs, Publicacao,
    ResultadoMensalPatriarcaEdocs, SecaoPublicacao,
)
from apps.pub_institucional.services import publicacoes as editorial
from apps.pub_institucional.visoes import VisaoConfiguracaoVisaoPublicacao, VisaoPublicacao

pytestmark = pytest.mark.django_db
ATOR = editorial.AtorAuditoriaPublicacao(700001, "Gestor do ensaio")


@pytest.fixture(autouse=True)
def dependencias_sinteticas(settings, monkeypatch):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    monkeypatch.setattr(editorial, "_catalogo_municipal_ibge", lambda: [
        {"id": 3200001, "nome": "Município um", "codigo_uf": 32},
        {"id": 3200002, "nome": "Município dois", "codigo_uf": 32},
    ])
    with patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", return_value={
        "usuario_id": ATOR.usuario_id, "usuario_nome": ATOR.nome,
    }):
        yield


@pytest.fixture
def fontes():
    patriarcas = [PatriarcaEdocs.objects.create(
        id_externo=uuid4(), nome=f"Município {indice}", sigla=f"PM{indice}",
        tipo_agente=5, descricao_tipo_agente="Organizacao", codigo_municipio=3200000 + indice,
    ) for indice in (1, 2)]
    competencia = CompetenciaEdocs.objects.create(ano=2024, mes=1)
    coleta_edocs = ColetaMensalEdocs.objects.create(
        competencia=competencia, revisao=1, ambiente="PRD", situacao="SUCESSO",
    )
    coleta_eflow = ColetaEflow.objects.create(
        situacao="CONCLUIDA", arquivo_nome="sintetico.csv", arquivo_hash_sha256="a" * 64,
        arquivo_tamanho_bytes=0, arquivo_conteudo=b"", iniciada_em=timezone.now(),
        concluida_em=timezone.now(), ano_vigencia_inicio=2024, mes_vigencia_inicio=1,
    )
    for indice, patriarca in enumerate(patriarcas, 1):
        ResultadoMensalPatriarcaEdocs.objects.create(
            coleta=coleta_edocs, patriarca=patriarca, id_patriarca_externo=patriarca.id_externo,
            nome_patriarca=patriarca.nome, sigla_patriarca=patriarca.sigla,
            codigo_municipio=patriarca.codigo_municipio, total_paginas=10 * indice,
            total_documentos=indice, total_processos=indice,
        )
        for numero in range(indice):
            DefinicaoFluxoEflow.objects.create(
                coleta=coleta_eflow, id_externo=uuid4(), nome=f"Fluxo {indice}/{numero}",
                versao_origem=1, publico_alvo="Cidadão", patriarca=patriarca,
                patriarca_texto=patriarca.nome, orgao=f"Órgão {indice}", setor=f"Setor {indice}",
            )
    return patriarcas


def _visao(fontes, fonte="EDOCS"):
    visao = ConfiguracaoVisaoPublicacao.objects.create(
        codigo=f"ENSAIO_{uuid4().hex}", nome="Visão original", fonte=fonte,
        escopo="PERSONALIZADO", perfil_calculo_eflow="COMPLETO_TECNICO" if fonte == "EFLOW" else "",
    )
    visao.patriarcas.set([fontes[0]])
    return visao


def _publicacao(*visoes):
    publicacao = editorial.criar_publicacao(titulo="Ensaio", ano=2024, mes=1, ator=ATOR)
    for ordem, visao in enumerate(visoes, 1):
        editorial.adicionar_secao(
            publicacao=publicacao, configuracao=visao, titulo=visao.nome, ordem=ordem, ator=ATOR,
        )
    return publicacao


def _editar(visao, dados):
    requisicao = APIRequestFactory().patch(
        f"/api/pub-institucional/visoes-publicacao/{visao.pk}/", dados, format="json",
    )
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    return VisaoConfiguracaoVisaoPublicacao.as_view({"patch": "partial_update"})(requisicao, pk=visao.pk)


def _recalcular(publicacao):
    return editorial.recalcular_publicacao(publicacao, ator=ATOR)


def _estado_editorial():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        Publicacao, SecaoPublicacao, HistoricoPublicacao,
    )]


def _sobrepor(primeira, segunda, iniciar, liberar):
    """Observa a espera real da segunda conexão, liberando sempre a primeira."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    segundo_iniciado = Event()
    identificadores = []

    def executar(operacao, indice):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                if indice == 2:
                    cursor.execute("SELECT pg_backend_pid()")
                    identificadores.append(cursor.fetchone()[0])
                    segundo_iniciado.set()
            return operacao()
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        primeiro = executor.submit(executar, primeira, 1)
        try:
            assert iniciar.wait(timeout=10)
            segundo = executor.submit(executar, segunda, 2)
            assert segundo_iniciado.wait(timeout=10)
            prazo = monotonic() + 5
            bloqueado = False
            while monotonic() < prazo and not segundo.done():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = %s",
                                   [identificadores[0]])
                    linha = cursor.fetchone()
                    bloqueado = bool(linha and linha[0])
                if bloqueado:
                    break
                sleep(0.01)
        finally:
            liberar.set()
        respostas = [primeiro.result(timeout=15), segundo.result(timeout=15)]
    return respostas, bloqueado


def _congelamento(secao, visao, patriarca, *, versao, nome, quantidade):
    secao.refresh_from_db()
    assert secao.configuracao_congelada["versao"] == versao
    assert secao.configuracao_congelada["nome"] == nome
    assert secao.configuracao_congelada["patriarcas_ids"] == [patriarca.pk]
    assert secao.configuracao_congelada["fonte"] == visao.fonte == secao.fonte
    if secao.fonte == "EDOCS":
        assert int(secao.resultado["totais"]["total_paginas"]) == quantidade * 10
    else:
        assert secao.resultado["quantidade_fluxos"] == quantidade
    assert secao.hash_resultado == editorial._hash({  # pylint: disable=protected-access
        "configuracao": secao.configuracao_congelada, "resultado": secao.resultado,
    })


@pytest.mark.parametrize("fonte", ["EDOCS", "EFLOW"])
@pytest.mark.django_db(transaction=True)
def test_edicao_aguarda_congelamento_e_nao_mistura_versao_com_selecao(fontes, fonte):
    visao = _visao(fontes, fonte)
    publicacao = _publicacao(visao)
    secao = publicacao.secoes.get()
    iniciar, liberar = Event(), Event()
    selecionar = editorial._ids_patriarcas  # pylint: disable=protected-access

    def selecionar_e_aguardar(configuracao):
        iniciar.set()
        assert liberar.wait(timeout=10)
        return selecionar(configuracao)

    with patch.object(editorial, "_ids_patriarcas", side_effect=selecionar_e_aguardar):
        respostas, bloqueado = _sobrepor(
            lambda: _recalcular(publicacao),
            lambda: _editar(visao, {"nome": "Visão nova", "patriarcas_ids": [fontes[1].pk]}),
            iniciar, liberar,
        )
    assert respostas[1].status_code == 200, respostas[1].data
    _congelamento(secao, visao, fontes[0], versao=1, nome="Visão original", quantidade=1)
    assert bloqueado, "Editar a visão deve aguardar seu congelamento."
    visao.refresh_from_db()
    assert (visao.versao, visao.nome) == (2, "Visão nova")
    assert list(visao.patriarcas.all()) == [fontes[1]]


@pytest.mark.parametrize("fonte", ["EDOCS", "EFLOW"])
@pytest.mark.django_db(transaction=True)
def test_congelamento_aguarda_edicao_e_carrega_versao_confirmada(fontes, fonte):
    visao = _visao(fontes, fonte)
    publicacao = _publicacao(visao)
    iniciar, liberar = Event(), Event()
    atualizar = VisaoConfiguracaoVisaoPublicacao.perform_update

    def atualizar_e_aguardar(instancia, serializador):
        atualizar(instancia, serializador)
        iniciar.set()
        assert liberar.wait(timeout=10)

    with patch.object(VisaoConfiguracaoVisaoPublicacao, "perform_update", atualizar_e_aguardar):
        respostas, bloqueado = _sobrepor(
            lambda: _editar(visao, {"nome": "Visão nova", "patriarcas_ids": [fontes[1].pk]}),
            lambda: _recalcular(publicacao), iniciar, liberar,
        )
    assert respostas[0].status_code == 200, respostas[0].data
    _congelamento(publicacao.secoes.get(), visao, fontes[1], versao=2, nome="Visão nova", quantidade=2)
    assert bloqueado, "O congelamento deve aguardar a edição em andamento."


def test_inclusao_revalida_visao_inativada_apos_leitura(fontes):
    visao = _visao(fontes)
    publicacao = _publicacao()
    assert _editar(visao, {"ativa": False}).status_code == 200
    anterior = _estado_editorial()
    with pytest.raises(editorial.ErroPublicacao) as erro:
        editorial.adicionar_secao(publicacao=publicacao, configuracao=visao, titulo="E-Docs", ordem=1, ator=ATOR)
    assert erro.value.codigo == "VISAO_INATIVA"
    assert _estado_editorial() == anterior


def test_inclusao_carrega_fonte_confirmada_em_vez_da_instancia_antiga(fontes):
    visao = _visao(fontes)
    publicacao = _publicacao()
    assert _editar(visao, {"fonte": "EFLOW", "perfil_calculo_eflow": "COMPLETO_TECNICO"}).status_code == 200
    secao = editorial.adicionar_secao(
        publicacao=publicacao, configuracao=visao, titulo="E-Flow", ordem=1, ator=ATOR,
    )
    assert secao.fonte == "EFLOW"
    assert secao.coleta_edocs_id is None
    assert secao.coleta_eflow_id is not None


@pytest.mark.parametrize("fonte", ["EDOCS", "EFLOW"])
def test_recusa_fonte_alterada_sem_apagar_congelamento_anterior(fontes, fonte):
    visao = _visao(fontes, fonte)
    publicacao = _publicacao(visao)
    publicacao = _recalcular(publicacao)
    publicacao = editorial.reabrir_publicacao(publicacao, ator=ATOR)
    destino = "EFLOW" if fonte == "EDOCS" else "EDOCS"
    assert _editar(visao, {
        "fonte": destino, "perfil_calculo_eflow": "COMPLETO_TECNICO" if destino == "EFLOW" else "",
    }).status_code == 200
    anterior = _estado_editorial()
    requisicao = APIRequestFactory().post(f"/api/pub-institucional/publicacoes/{publicacao.pk}/recalcular/")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    resposta = VisaoPublicacao.as_view({"post": "recalcular"})(requisicao, pk=publicacao.pk)
    assert resposta.status_code == 409, resposta.data
    assert resposta.data["errors"]["codigo"] == "FONTE_VISAO_DIVERGENTE"
    assert _estado_editorial() == anterior


@pytest.mark.parametrize("fonte", ["EDOCS", "EFLOW"])
def test_edicao_da_visao_nao_modifica_publicacao_publicada(fontes, fonte):
    visao = _visao(fontes, fonte)
    publicacao = _recalcular(_publicacao(visao))
    editorial.publicar_publicacao(
        publicacao, justificativa="Ensaio conferido.", ator=ATOR,
        versao_registro=publicacao.versao_registro,
    )
    anterior = _estado_editorial()
    resposta = _editar(visao, {"nome": "Visão nova", "patriarcas_ids": [fontes[1].pk]})
    assert resposta.status_code == 200, resposta.data
    assert _estado_editorial() == anterior


@pytest.mark.parametrize("sql", [False, True])
@pytest.mark.django_db(transaction=True)
def test_rollback_do_congelamento_libera_visao_para_editor(fontes, sql):
    visao = _visao(fontes)
    publicacao = _publicacao(visao)
    anterior = _estado_editorial()
    iniciar, liberar = Event(), Event()
    registrar = editorial._evento  # pylint: disable=protected-access

    def registrar_e_falhar(*args, **kwargs):
        evento = registrar(*args, **kwargs)
        if args[2] == "VALIDADA":
            iniciar.set()
            assert liberar.wait(timeout=10)
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica apos congelar")
        return evento

    def recalcular_com_falha():
        with pytest.raises(DatabaseError if sql else RuntimeError):
            _recalcular(publicacao)

    with patch.object(editorial, "_evento", side_effect=registrar_e_falhar):
        respostas, bloqueado = _sobrepor(
            recalcular_com_falha, lambda: _editar(visao, {"nome": "Edição após rollback"}), iniciar, liberar,
        )
    assert bloqueado, "A edição só prossegue após a transação do cálculo terminar."
    assert respostas[1].status_code == 200, respostas[1].data
    assert _estado_editorial() == anterior
    visao.refresh_from_db()
    assert (visao.nome, visao.versao) == ("Edição após rollback", 2)


def test_openapi_documenta_conflito_do_recalculo_sem_exigir_nova_entrada():
    esquema = SchemaGenerator().get_schema(public=True)
    operacao = esquema["paths"]["/api/pub-institucional/publicacoes/{id}/recalcular/"]["post"]
    assert "requestBody" not in operacao
    conflito = operacao["responses"]["409"]
    assert "FONTE_VISAO_DIVERGENTE" in conflito["description"]
    resposta = conflito["content"]["application/json"]["schema"]
    assert set(resposta["required"]) == {"success", "status_code", "errors"}
    assert resposta["properties"]["status_code"]["enum"] == [409]


@pytest.mark.django_db(transaction=True)
def test_publicacoes_com_ordens_inversas_compartilham_visoes_sem_deadlock(fontes):
    visoes = [_visao(fontes), _visao(fontes)]
    primeira = _publicacao(*visoes)
    segunda = _publicacao(*reversed(visoes))
    iniciar, liberar = Event(), Event()
    selecionar = editorial._ids_patriarcas  # pylint: disable=protected-access

    def selecionar_e_aguardar(configuracao):
        if not iniciar.is_set():
            iniciar.set()
            assert liberar.wait(timeout=10)
        return selecionar(configuracao)

    with patch.object(editorial, "_ids_patriarcas", side_effect=selecionar_e_aguardar):
        respostas, bloqueado = _sobrepor(
            lambda: _recalcular(primeira), lambda: _recalcular(segunda), iniciar, liberar,
        )
    assert [publicacao.situacao for publicacao in respostas] == ["AGUARDANDO_PUBLICACAO"] * 2
    assert bloqueado, "Os recálculos devem bloquear as visões compartilhadas na mesma ordem."
    for publicacao in (primeira, segunda):
        for secao in publicacao.secoes.select_related("configuracao_visao"):
            _congelamento(secao, secao.configuracao_visao, fontes[0], versao=1,
                          nome="Visão original", quantidade=1)
