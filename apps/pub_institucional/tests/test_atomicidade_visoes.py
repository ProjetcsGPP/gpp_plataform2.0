"""Atomicidade e autoria de visões editoriais sob identidade IAM lógica."""

from contextlib import contextmanager
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db.models.signals import m2m_changed
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ConfiguracaoVisaoPublicacao, PatriarcaEdocs, PatriarcaVisaoPublicacao,
)
from apps.pub_institucional.visoes import VisaoConfiguracaoVisaoPublicacao

pytestmark = pytest.mark.django_db


@pytest.fixture
def patriarcas():
    return [PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla=f"PM{indice}", nome=f"Município {indice}",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
    ) for indice in (1, 2)]


def _executar(settings, dados, *, pk=None, ator=700001):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = "/api/pub-institucional/visoes-publicacao/"
    metodo, acao = ("patch", "partial_update") if pk else ("post", "create")
    if pk:
        caminho += f"{pk}/"
    requisicao = getattr(APIRequestFactory(), metodo)(caminho, dados, format="json")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": ator, "usuario_nome": f"Gestor {ator}"},
    ):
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
