"""Logs e representações IAM não podem expor chaves reutilizáveis de sessão."""

import pytest
from rest_framework.test import APIClient

from apps.accounts.models import AccountsSession, Aplicacao
from apps.accounts.tests.factories import make_role, make_user, make_user_role


@pytest.mark.parametrize("contexto", [
    "PORTAL", "CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI",
])
def test_representacao_da_sessao_nao_expoe_chave(contexto):
    sessao = AccountsSession(
        pk=456, user_id=321, app_context=contexto,
        session_key="chave-sintetica-nao-utilizavel",
    )
    for representacao in (str(sessao), repr(sessao)):
        assert sessao.session_key not in representacao
        assert str(sessao.pk) in representacao
        assert str(sessao.user_id) in representacao
        assert contexto in representacao


@pytest.mark.django_db
@pytest.mark.parametrize("contexto,perfil", [
    ("PORTAL", "PORTAL_ADMIN"),
    ("CARGA_ORG_LOT", "GESTOR_CARGA"),
    ("PUB_INSTITUCIONAL", "GESTOR_PUBLICACOES"),
    ("ACOES_PNGI", "GESTOR_PNGI"),
])
def test_logout_registra_ator_e_revogacao_sem_expor_chave(contexto, perfil, caplog):
    aplicacao, _ = Aplicacao.objects.get_or_create(
        codigointerno=contexto,
        defaults={"nomeaplicacao": contexto, "isappproductionready": True},
    )
    usuario = make_user()
    make_user_role(usuario, make_role(codigoperfil=perfil, aplicacao=aplicacao))
    cliente = APIClient()
    resposta = cliente.post("/api/accounts/login/", {
        "username": usuario.username, "password": "TestPass@2026",
        "app_context": contexto,
    }, format="json")
    assert resposta.status_code == 200
    chave = cliente.cookies[f"gpp_session_{contexto}"].value
    sessao = AccountsSession.objects.get(user=usuario, session_key=chave)
    caplog.clear()

    resposta = cliente.post("/api/accounts/logout/", format="json")

    assert resposta.status_code == 200
    registros = [r.getMessage() for r in caplog.records if (
        r.name == "gpp.security" and r.getMessage().startswith("LOGOUT ")
    )]
    assert len(registros) == 1
    assert chave not in caplog.text
    assert "session_key=" not in registros[0]
    assert f"user_id={usuario.pk}" in registros[0]
    assert "sessoes_revogadas=1" in registros[0]
    sessao.refresh_from_db()
    assert sessao.revoked and sessao.revoked_at is not None
