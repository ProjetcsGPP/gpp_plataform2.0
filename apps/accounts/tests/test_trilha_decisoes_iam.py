"""Trilha segura das decisões, distinta de auditoria de sucesso do domínio."""

from datetime import timedelta
from contextlib import nullcontext
import logging
import re
from unittest.mock import patch
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.utils import timezone

from apps.accounts import views_internas
from apps.accounts.models import AccountsSession, Aplicacao

pytestmark = pytest.mark.django_db
CASOS = (
    ("CARGA_ORG_LOT", "decisoes", "decidir_acesso_carga", "add_patriarca"),
    ("PUB_INSTITUCIONAL", "decisoes-publicacoes", "decidir_acesso_publicacoes", "add_municipioedocs"),
    ("ACOES_PNGI", "decisoes-acoes", "decidir_acesso_acoes", "add_acoes"),
)
TOKENS = {
    "CARGA_ORG_LOT": "credencial-sintetica-carga-trilha-iam-20261202",
    "PUB_INSTITUCIONAL": "credencial-sintetica-publicacoes-trilha-iam-20261202",
    "ACOES_PNGI": "credencial-sintetica-acoes-trilha-iam-20261202",
}


def _preparar(settings, caso):
    app, _rota, _servico, acao = caso
    settings.IAM_DECISOES_INTERNAS_ATIVAS = True
    settings.IAM_DECISOES_PUBLICACOES_ATIVAS = True
    settings.IAM_DECISOES_ACOES_ATIVAS = True
    settings.IAM_TOKEN_SERVICO_CARGA = TOKENS["CARGA_ORG_LOT"]
    settings.IAM_TOKEN_SERVICO_PUBLICACOES = TOKENS["PUB_INSTITUCIONAL"]
    settings.IAM_TOKEN_SERVICO_ACOES = TOKENS["ACOES_PNGI"]
    Aplicacao.objects.get_or_create(codigointerno=app, defaults={"nomeaplicacao": app})
    usuario = User.objects.create_user(username="usuario_sem_permissao_ensaio")
    sessao = AccountsSession.objects.create(
        user=usuario, session_key=f"sessao-opaca-nao-logar-{usuario.pk}",
        session_cookie_name=f"gpp_session_{app}", app_context=app,
        expires_at=timezone.now() + timedelta(hours=1),
    )
    corpo = {"acao": acao, "credenciais_usuario": [
        {"nome_cookie": sessao.session_cookie_name, "valor": sessao.session_key},
    ]}
    return usuario, sessao, corpo


def _consultar(caso, corpo, *, correlacao="trilha-iam-20261202", token=None, atividade=False):
    app, rota, _servico, _acao = caso
    if atividade:
        rota = "decisoes-atividade" if app == "CARGA_ORG_LOT" else "decisoes-atividade-publicacoes"
    return Client().post(
        f"/interno/iam/v1/{rota}/", data=corpo, content_type="application/json",
        HTTP_AUTHORIZATION=f"Bearer {token or TOKENS[app]}", HTTP_X_CORRELATION_ID=correlacao,
    )


def _mensagem(caplog, prefixo):
    registros = [r.getMessage() for r in caplog.records
                 if r.name == "gpp.security" and r.getMessage().startswith(prefixo + " ")]
    assert len(registros) == 1, registros
    return registros[0]


def _sem_segredos(caplog, sessao):
    for segredo in (*TOKENS.values(), sessao.session_key, "segredo-sintetico-na-excecao"):
        assert segredo not in caplog.text


@pytest.mark.parametrize("caso", CASOS)
@pytest.mark.parametrize("revogada", [False, True])
def test_negativa_e_sessao_invalida_tem_trilha_com_acao_sem_expor_credenciais(settings, caplog, caso, revogada):
    usuario, sessao, corpo = _preparar(settings, caso)
    sessao.revoked = revogada
    sessao.save(update_fields=["revoked"])
    caplog.clear()
    with caplog.at_level(logging.INFO, logger="gpp.security"):
        resposta = _consultar(caso, corpo)
    dados = resposta.json()
    esperado = "SESSAO_INVALIDA" if revogada else "NEGADO"
    assert resposta.status_code == 200
    assert dados["resultado"] == esperado
    mensagem = _mensagem(caplog, "IAM_DECISAO")
    for trecho in (f"resultado={esperado}", f"acao={caso[3]}", f"app={caso[0]}",
                   f"decisao_id={dados['decisao_id']}", "correlacao=trilha-iam-20261202"):
        assert trecho in mensagem
    if revogada:
        assert "usuario_id=indisponivel" in mensagem
        assert "usuario_id" not in dados
    else:
        assert f"usuario_id={usuario.pk}" in mensagem
        assert dados["usuario_id"] == usuario.pk
    assert resposta["Cache-Control"] == "no-store"
    _sem_segredos(caplog, sessao)


@pytest.mark.parametrize("caso", CASOS)
def test_falha_interna_e_indisponibilidade_nao_negativa_ou_autorizacao(settings, caplog, caso):
    _usuario, sessao, corpo = _preparar(settings, caso)
    caplog.clear()
    with patch(f"apps.accounts.views_internas.{caso[2]}", side_effect=RuntimeError("segredo-sintetico-na-excecao")):
        resposta = _consultar(caso, corpo)
    assert resposta.status_code == 503
    dados = resposta.json()
    assert "resultado" not in dados
    mensagem = _mensagem(caplog, "IAM_DECISAO_INDISPONIVEL")
    for trecho in (f"decisao_id={dados['decisao_id']}", f"app={caso[0]}", f"acao={caso[3]}",
                   "tipo=RuntimeError", "correlacao=trilha-iam-20261202"):
        assert trecho in mensagem
    assert not any(r.getMessage().startswith("IAM_DECISAO ") for r in caplog.records)
    _sem_segredos(caplog, sessao)


@pytest.mark.parametrize("caso", CASOS)
def test_m2m_invalido_nao_produz_decisao_confiavel(settings, caplog, caso):
    _usuario, sessao, corpo = _preparar(settings, caso)
    caplog.clear()
    with patch(f"apps.accounts.views_internas.{caso[2]}") as decidir:
        resposta = _consultar(caso, corpo, token="credencial-nao-confiavel")
    assert resposta.status_code == 401
    decidir.assert_not_called()
    assert not any(r.getMessage().startswith("IAM_DECISAO ") for r in caplog.records)
    _sem_segredos(caplog, sessao)


@pytest.mark.parametrize("caso", CASOS)
def test_correlacao_invalida_e_substituida_antes_de_logar(settings, caplog, caso):
    _usuario, sessao, corpo = _preparar(settings, caso)
    caplog.clear()
    resposta = _consultar(caso, corpo, correlacao="entrada/nao-confiavel")
    assert resposta.status_code == 200
    mensagem = _mensagem(caplog, "IAM_DECISAO")
    assert "entrada/nao-confiavel" not in mensagem
    assert re.search(r"correlacao=[a-f0-9]{32}(?: |$)", mensagem)
    _sem_segredos(caplog, sessao)


@pytest.mark.parametrize("caso", CASOS[:2])
@pytest.mark.parametrize("indisponivel", [False, True])
def test_trilha_de_atividade_distingue_revogacao_e_falha(settings, caplog, caso, indisponivel):
    usuario, sessao, _corpo = _preparar(settings, caso)
    corpo = {"usuario_id": usuario.pk, "acao": "change_importacaoplanilha" if caso[0] == "CARGA_ORG_LOT"
             else "solicitar_coleta_mensal_edocs"}
    servico = "decidir_atividade_carga" if caso[0] == "CARGA_ORG_LOT" else "decidir_atividade_publicacoes"
    caplog.clear()
    with patch(f"apps.accounts.views_internas.{servico}", wraps=getattr(views_internas, servico),
               side_effect=RuntimeError("segredo-sintetico-na-excecao") if indisponivel else None):
        resposta = _consultar(caso, corpo, atividade=True)
    dados = resposta.json()
    assert resposta.status_code == (503 if indisponivel else 200)
    mensagem = _mensagem(caplog, "IAM_ATIVIDADE_INDISPONIVEL" if indisponivel else "IAM_ATIVIDADE")
    for trecho in (f"acao={corpo['acao']}", f"app={caso[0]}", f"decisao_id={dados['decisao_id']}"):
        assert trecho in mensagem
    if indisponivel:
        assert "resultado" not in dados
    else:
        assert dados["resultado"] == "NEGADO"
        assert f"usuario_id={usuario.pk}" in mensagem
    _sem_segredos(caplog, sessao)


@pytest.mark.parametrize("caso", CASOS[:2])
@pytest.mark.parametrize("motivo,status", [("sem_role", 403), ("sessao_revogada", 401), ("iam_falhou", 503)])
def test_negativa_chega_ao_dominio_sem_executar_mutacao_e_preserva_correlacao(settings, caplog, caso, motivo, status):
    _usuario, sessao, _corpo = _preparar(settings, caso)
    if motivo == "sessao_revogada":
        sessao.revoked = True
        sessao.save(update_fields=["revoked"])
    app = caso[0]
    if app == "CARGA_ORG_LOT":
        from apps.carga_org_lot.views.catalogs import PatriarcaViewSet as Visao
        caminho = "/api/carga-org-lot/patriarcas/"
        settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
        settings.IAM_URL_CARGA = f"http://127.0.0.1:8000/interno/iam/v1/{caso[1]}/"
    else:
        from apps.pub_institucional.visoes import VisaoMunicipioEdocs as Visao
        caminho = "/api/pub-institucional/municipios-edocs/"
        settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
        settings.IAM_URL_PUBLICACOES = f"http://127.0.0.1:8000/interno/iam/v1/{caso[1]}/"

    def transportar(url, **kwargs):
        resposta = Client().post(
            urlsplit(url).path, data=kwargs["json"], content_type="application/json",
            HTTP_AUTHORIZATION=kwargs["headers"]["Authorization"],
            HTTP_X_CORRELATION_ID=kwargs["headers"]["X-Correlation-ID"],
        )
        return SimpleNamespace(status_code=resposta.status_code, json=resposta.json)

    cliente = Client()
    cliente.cookies[sessao.session_cookie_name] = sessao.session_key
    falhar = (patch(f"apps.accounts.views_internas.{caso[2]}", side_effect=RuntimeError("segredo-sintetico-na-excecao"))
              if motivo == "iam_falhou" else nullcontext())
    caplog.clear()
    with (
        patch("requests.post", side_effect=transportar), falhar,
        patch.object(Visao, "create", side_effect=AssertionError("dominio executado")) as mutacao,
    ):
        resposta = cliente.post(caminho, data={}, content_type="application/json",
                                HTTP_X_CORRELATION_ID="trilha-negativa-integrada")
    assert resposta.status_code == status, resposta.content
    codigos = {401: "session_invalid", 403: "permission_denied", 503: "servico_iam_indisponivel"}
    assert resposta.json()["errors"]["code"] == codigos[status]
    mutacao.assert_not_called()
    assert sessao.session_cookie_name not in resposta.cookies
    sessao.refresh_from_db()
    assert sessao.revoked == (motivo == "sessao_revogada")
    prefixo = "IAM_DECISAO_INDISPONIVEL" if motivo == "iam_falhou" else "IAM_DECISAO"
    mensagem = _mensagem(caplog, prefixo)
    for trecho in (f"app={app}", f"acao={caso[3]}", "correlacao=trilha-negativa-integrada"):
        assert trecho in mensagem
    _sem_segredos(caplog, sessao)
