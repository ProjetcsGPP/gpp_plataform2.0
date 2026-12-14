"""Atomicidade e autoria de visões editoriais sob identidade IAM lógica."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Event
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.db.models.signals import m2m_changed
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ConfiguracaoVisaoPublicacao, EventoAuditoriaVisaoPublicacao, PatriarcaEdocs, PatriarcaVisaoPublicacao,
)
from apps.pub_institucional.serializadores import SerializadorConfiguracaoVisaoPublicacao
from apps.pub_institucional.visoes import VisaoConfiguracaoVisaoPublicacao
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida

pytestmark = pytest.mark.django_db


@pytest.fixture
def patriarcas():
    return [PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla=f"PM{indice}", nome=f"Município {indice}",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
    ) for indice in (1, 2)]


def _executar(settings, dados, *, pk=None, ator=700001, falha=None, correlacao=None):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": ator, "usuario_nome": f"Gestor {ator}"},
        side_effect=falha,
    ):
        return _requisitar(dados, pk=pk, ator=ator, correlacao=correlacao)


def _requisitar(dados, *, pk=None, ator=700001, correlacao=None):
    caminho = "/api/pub-institucional/visoes-publicacao/"
    metodo, acao = ("patch", "partial_update") if pk else ("post", "create")
    if pk:
        caminho += f"{pk}/"
    requisicao = getattr(APIRequestFactory(), metodo)(caminho, dados, format="json")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = f"sintetica-{ator}"
    if correlacao is not None:
        requisicao.META["HTTP_X_CORRELATION_ID"] = correlacao
    return VisaoConfiguracaoVisaoPublicacao.as_view({metodo: acao})(
        requisicao, **({"pk": pk} if pk else {}),
    )


def _criar(settings, patriarcas):
    resposta = _executar(settings, {
        "codigo": f"ENSAIO_{uuid4().hex}", "nome": "Visão original", "fonte": "EDOCS",
        "escopo": "PERSONALIZADO", "patriarcas_ids": [patriarcas[0].pk],
        "criado_por_id": 999, "versao": 999,
    })
    assert resposta.status_code == 201, resposta.data
    return ConfiguracaoVisaoPublicacao.objects.get(pk=resposta.data["id"])


@contextmanager
def _falha_apos_vincular():
    def falhar(sender, **kwargs):
        if kwargs["action"] == "post_add":
            raise RuntimeError("falha sintetica apos vincular patriarca")

    m2m_changed.connect(falhar, sender=PatriarcaVisaoPublicacao)
    try:
        yield
    finally:
        m2m_changed.disconnect(falhar, sender=PatriarcaVisaoPublicacao)


def test_falha_na_selecao_desfaz_criacao_da_visao(settings, patriarcas):
    total_visoes = ConfiguracaoVisaoPublicacao.objects.count()
    total_selecoes = PatriarcaVisaoPublicacao.objects.count()
    with _falha_apos_vincular():
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _criar(settings, patriarcas)
    assert ConfiguracaoVisaoPublicacao.objects.count() == total_visoes
    assert PatriarcaVisaoPublicacao.objects.count() == total_selecoes


def test_falha_na_selecao_desfaz_nome_versao_e_auditoria(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    with _falha_apos_vincular():
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _executar(settings, {
                "nome": "Nome alterado", "patriarcas_ids": [patriarcas[1].pk],
            }, pk=visao.pk, ator=700002)
    visao.refresh_from_db()
    assert visao.nome == "Visão original"
    assert visao.versao == 1
    assert visao.atualizado_por_id == 700001
    assert list(visao.patriarcas.all()) == [patriarcas[0]]


def test_atualizacao_preserva_criador_das_selecoes_retidas(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    resposta = _executar(settings, {
        "nome": "Nome atualizado", "patriarcas_ids": [p.pk for p in patriarcas],
        "criado_por_id": 999, "atualizado_por_id": 999, "versao": 999,
    }, pk=visao.pk, ator=700002)
    assert resposta.status_code == 200, resposta.data
    visao.refresh_from_db()
    antiga = visao.selecoes_patriarcas.get(patriarca=patriarcas[0])
    nova = visao.selecoes_patriarcas.get(patriarca=patriarcas[1])
    assert (visao.criado_por_id, visao.atualizado_por_id, visao.versao) == (
        700001, 700002, 2,
    )
    assert (antiga.criado_por_id, antiga.criado_por_nome) == (700001, "Gestor 700001")
    assert antiga.atualizado_por_id == 700002
    assert antiga.atualizado_em == visao.atualizado_em
    assert (nova.criado_por_id, nova.atualizado_por_id) == (700002, 700002)
    assert nova.atualizado_em >= nova.criado_em


def test_selecao_personalizada_vazia_e_rejeitada_sem_gravar(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    resposta = _executar(settings, {"patriarcas_ids": []}, pk=visao.pk)
    assert resposta.status_code == 400, resposta.data
    assert list(visao.patriarcas.all()) == [patriarcas[0]]
    visao.refresh_from_db()
    assert visao.versao == 1


def test_patch_sem_selecao_preserva_patriarcas(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    resposta = _executar(settings, {"descricao": "Descrição"}, pk=visao.pk)
    assert resposta.status_code == 200, resposta.data
    assert list(visao.patriarcas.all()) == [patriarcas[0]]


def test_patriarca_inexistente_nao_altera_visao(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    resposta = _executar(settings, {
        "nome": "Não deve gravar", "patriarcas_ids": [999999999],
    }, pk=visao.pk)
    assert resposta.status_code == 400, resposta.data
    visao.refresh_from_db()
    assert (visao.nome, visao.versao) == ("Visão original", 1)


def test_patch_nao_inventa_criador_para_vinculo_legado(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    visao.selecoes_patriarcas.update(criado_por_id=None, criado_por_nome="")
    resposta = _executar(settings, {"descricao": "Revisada"}, pk=visao.pk, ator=700002)
    assert resposta.status_code == 200, resposta.data
    selecao = visao.selecoes_patriarcas.get()
    assert (selecao.criado_por_id, selecao.criado_por_nome) == (None, "")
    assert selecao.atualizado_por_id == 700002


def test_criacao_personalizada_sem_patriarcas_nao_grava(settings):
    codigo = f"ENSAIO_{uuid4().hex}"
    resposta = _executar(settings, {
        "codigo": codigo, "nome": "Inválida", "fonte": "EDOCS",
        "escopo": "PERSONALIZADO", "patriarcas_ids": [],
    })
    assert resposta.status_code == 400, resposta.data
    assert not ConfiguracaoVisaoPublicacao.objects.filter(codigo=codigo).exists()


def _estado():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        ConfiguracaoVisaoPublicacao, PatriarcaVisaoPublicacao, EventoAuditoriaVisaoPublicacao,
    )]


@pytest.mark.parametrize("atualizar", [False, True])
@pytest.mark.parametrize("sql", [False, True])
def test_falha_na_resposta_desfaz_visao_selecao_autoria_e_callback(
    settings, patriarcas, atualizar, sql, django_capture_on_commit_callbacks,
):
    visao = _criar(settings, patriarcas)
    anterior = _estado()
    callbacks = []
    representar = SerializadorConfiguracaoVisaoPublicacao.to_representation

    def representar_e_falhar(serializador, objeto):
        representar(serializador, objeto)
        transaction.on_commit(lambda: callbacks.append("nao deve executar"))
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica na composicao da resposta")

    dados = {
        "codigo": f"ENSAIO_{uuid4().hex}", "nome": "Não persistir",
        "fonte": "EDOCS", "escopo": "PERSONALIZADO",
        "patriarcas_ids": [patriarcas[1].pk],
    }
    with django_capture_on_commit_callbacks(execute=True) as registrados:
        with patch.object(SerializadorConfiguracaoVisaoPublicacao, "to_representation", representar_e_falhar):
            with pytest.raises(DatabaseError if sql else RuntimeError):
                _executar(settings, dados, pk=visao.pk if atualizar else None, ator=700002)
    assert _estado() == anterior
    assert registrados == []
    assert callbacks == []


@pytest.mark.parametrize("atualizar", [False, True])
@pytest.mark.parametrize("falha,status", [
    (SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503),
])
def test_negativa_iam_nao_altera_visao_ou_auditoria(settings, patriarcas, atualizar, falha, status):
    visao = _criar(settings, patriarcas)
    anterior = _estado()
    resposta = _executar(settings, {
        "codigo": f"ENSAIO_{uuid4().hex}", "nome": "Não persistir",
        "fonte": "EDOCS", "escopo": "TODOS", "patriarcas_ids": [patriarcas[1].pk],
    }, pk=visao.pk if atualizar else None, falha=falha("falha sintetica"))
    assert resposta.status_code == status, resposta.data
    assert _estado() == anterior


def test_objeto_inexistente_nao_altera_visao_ou_auditoria(settings, patriarcas):
    _criar(settings, patriarcas)
    anterior = _estado()
    resposta = _executar(settings, {"nome": "Não persistir"}, pk=uuid4())
    assert resposta.status_code == 404, resposta.data
    assert _estado() == anterior


def _edicoes_sobrepostas(settings, visao, primeira_entrada, segunda_entrada):
    """Mantém a primeira validação aberta e observa a espera real do escritor."""
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    validada, liberar, segundo_iniciado = Event(), Event(), Event()
    identificadores = []
    validar = SerializadorConfiguracaoVisaoPublicacao.is_valid

    def autorizar(*, credenciais, **kwargs):
        ator = int(credenciais["gpp_session_PUB_INSTITUCIONAL"].split("-")[-1])
        return {"usuario_id": ator, "usuario_nome": f"Gestor {ator}"}

    def validar_e_aguardar(serializador, **kwargs):
        resultado = validar(serializador, **kwargs)
        if serializador.initial_data == primeira_entrada:
            validada.set()
            assert liberar.wait(timeout=10)
        return resultado

    def executar(indice, dados):
        close_old_connections()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SET lock_timeout = '10s'")
                if indice == 2:
                    cursor.execute("SELECT pg_backend_pid()")
                    identificadores.append(cursor.fetchone()[0])
                    segundo_iniciado.set()
            return _requisitar(dados, pk=visao.pk, ator=700000 + indice)
        finally:
            connection.close()

    with (
        patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", side_effect=autorizar),
        patch.object(SerializadorConfiguracaoVisaoPublicacao, "is_valid", validar_e_aguardar),
        ThreadPoolExecutor(max_workers=2) as executor,
    ):
        primeiro = executor.submit(executar, 1, primeira_entrada)
        try:
            assert validada.wait(timeout=10)
            segundo = executor.submit(executar, 2, segunda_entrada)
            assert segundo_iniciado.wait(timeout=10)
            prazo = monotonic() + 5
            bloqueado = False
            while monotonic() < prazo and not segundo.done():
                with connection.cursor() as cursor:
                    cursor.execute("SELECT wait_event_type = 'Lock' FROM pg_stat_activity WHERE pid = %s",
                                   [identificadores[0]])
                    bloqueado = cursor.fetchone()[0]
                if bloqueado:
                    break
                sleep(0.01)
        finally:
            liberar.set()
        respostas = [primeiro.result(timeout=15), segundo.result(timeout=15)]
    assert bloqueado, "O segundo escritor deve aguardar o lock real antes de validar."
    return respostas


@pytest.mark.django_db(transaction=True)
def test_patchs_concorrentes_preservam_campos_versoes_e_autoria(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    respostas = _edicoes_sobrepostas(
        settings, visao, {"nome": "Nome final"}, {"descricao": "Descrição final"},
    )
    assert [resposta.status_code for resposta in respostas] == [200, 200]
    assert [resposta.data["versao"] for resposta in respostas] == [2, 3]
    visao.refresh_from_db()
    assert (visao.nome, visao.descricao, visao.versao) == ("Nome final", "Descrição final", 3)
    assert (visao.criado_por_id, visao.atualizado_por_id) == (700001, 700002)
    selecao = visao.selecoes_patriarcas.get()
    assert (selecao.criado_por_id, selecao.atualizado_por_id) == (700001, 700002)
    assert selecao.atualizado_em == visao.atualizado_em


@pytest.mark.django_db(transaction=True)
def test_patch_revalida_inativacao_concorrente(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    respostas = _edicoes_sobrepostas(settings, visao, {"ativa": False}, {"nome": "Não alterar"})
    assert [resposta.status_code for resposta in respostas] == [200, 400]
    visao.refresh_from_db()
    assert (visao.ativa, visao.nome, visao.versao) == (False, "Visão original", 2)
    assert visao.atualizado_por_id == 700001


@pytest.mark.django_db(transaction=True)
def test_patch_revalida_escopo_e_selecao_concorrentes(settings, patriarcas):
    visao = _criar(settings, patriarcas)
    visao.escopo = "TODOS"
    visao.save(update_fields=["escopo"])
    respostas = _edicoes_sobrepostas(
        settings, visao, {"escopo": "PERSONALIZADO"}, {"patriarcas_ids": []},
    )
    assert [resposta.status_code for resposta in respostas] == [200, 400]
    visao.refresh_from_db()
    assert (visao.escopo, visao.versao) == ("PERSONALIZADO", 2)
    assert list(visao.patriarcas.all()) == [patriarcas[0]]
