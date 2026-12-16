"""Negativas anteriores ao DRF: sem enriquecer identidade, objeto ou payload."""

import json
from types import SimpleNamespace
from unittest.mock import Mock, patch
from uuid import UUID

import pytest
from django.contrib.auth.models import AnonymousUser
from django.http import JsonResponse
from django.test import Client, RequestFactory
from django.urls import path
from django.utils.functional import SimpleLazyObject
from django.views.csrf import csrf_failure
from rest_framework.test import APIClient

from apps.accounts.middleware import AppContextMiddleware
from apps.core.middleware.authorization import AuthorizationMiddleware
from config.iam_boundary import aplicacao_http_auditoria


CONTEXTOS = [
    ("CARGA_ORG_LOT", "carga-org-lot"),
    ("PUB_INSTITUCIONAL", "pub-institucional"),
    ("ACOES_PNGI", "acoes-pngi"),
    ("PORTAL", "portal"),
]


def _mutacao_django(_request):
    raise AssertionError("A negativa CSRF não pode executar a view.")


urlpatterns = [path(f"api/{prefixo}/acao-nao-drf/", _mutacao_django) for _, prefixo in CONTEXTOS]


@pytest.fixture
def destinos(settings, tmp_path):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    for app in [*(codigo for codigo, _ in CONTEXTOS), "IAM"]:
        (tmp_path / app).mkdir(mode=0o700)
        settings.GPP_JORNAL_LOCAL_APLICACOES[app] = {
            "habilitado": True, "diretorio": str(tmp_path),
        }
    return tmp_path


def _request(prefixo, *, usuario=None, correlacao="negativa-pre-drf-30"):
    request = RequestFactory().post(
        f"/api/{prefixo}/segredo-na-rota/?token=segredo-na-query",
        {"usuario_id": 999, "objeto_id": 999, "senha": "segredo-no-corpo"},
        HTTP_X_APPLICATION_CODE="IAM", HTTP_X_CORRELATION_ID=correlacao,
    )
    request.user = usuario if usuario is not None else AnonymousUser()
    request.user_roles = []
    request.app_context = "IAM"  # Não é fonte de propriedade para o novo evento.
    request.application = SimpleNamespace(codigointerno="IAM")
    request.is_portal_admin = False
    return request


def _evento(destinos, app, *, permissao="indisponivel"):
    arquivos = list(destinos.rglob("*.json"))
    assert len(arquivos) == 1
    assert arquivos[0].parent == destinos / app
    conteudo = arquivos[0].read_text(encoding="utf-8")
    assert "segredo-" not in conteudo
    evento = json.loads(conteudo)
    assert evento["evento"] == "API_TENTATIVA_REJEITADA"
    assert evento["dados"]["objeto_id"] == "indisponivel"
    assert evento["dados"]["recurso"] == "indisponivel"
    assert evento["dados"]["permissao"] == permissao
    return evento


@pytest.mark.parametrize("app,prefixo", CONTEXTOS)
def test_sessao_invalida_preserva_401_cookie_e_grava_sem_usuario(
        destinos, app, prefixo, django_assert_num_queries, caplog):
    request = _request(prefixo, usuario=SimpleNamespace(id=7, is_authenticated=True))
    request.COOKIES[f"gpp_session_{app}"] = "segredo-na-sessao"
    continuar = Mock(side_effect=AssertionError("Não pode chegar à view."))
    with (patch("apps.accounts.middleware.AccountsSession.objects.filter") as consultar,
          django_assert_num_queries(0)):
        consultar.return_value.select_related.return_value.first.return_value = None
        resposta = AppContextMiddleware(continuar)._authenticate_specific_cookie(request, app)
    assert resposta.status_code == 401
    assert json.loads(resposta.content) == {"detail": f"Sessão {app} inválida.", "code": "session_invalid"}
    assert resposta.cookies[f"gpp_session_{app}"]["max-age"] == 0
    continuar.assert_not_called()
    assert consultar.call_count == 1  # Consulta original simulada, sem enriquecimento.
    evento = _evento(destinos, app)
    assert evento["dados"]["resultado"] == "SESSAO_INVALIDA"
    assert evento["dados"]["usuario_id"] == "indisponivel"
    assert "segredo-" not in caplog.text


@pytest.mark.parametrize("app,prefixo", CONTEXTOS)
@pytest.mark.parametrize("motivo,status", [("anonimo", 401), ("sem_perfil", 403), ("perfil_obrigatorio", 403)])
def test_autorizador_grava_negativa_sem_buscar_objeto_ou_confiar_no_header(
        destinos, settings, app, prefixo, motivo, status, django_assert_num_queries, caplog):
    usuario = None if motivo == "anonimo" else SimpleNamespace(id=7, is_authenticated=True)
    request = _request(prefixo, usuario=usuario)
    if motivo == "perfil_obrigatorio":
        settings.AUTHORIZATION_REQUIRED_ROLES = {f"/api/{prefixo}/": ["PERFIL_NECESSARIO"]}
        request.user_roles = [SimpleNamespace(role=SimpleNamespace(codigoperfil="OUTRO_PERFIL"))]
    continuar = Mock(side_effect=AssertionError("Não pode executar o domínio."))
    with django_assert_num_queries(0):
        resposta = AuthorizationMiddleware(continuar)(request)
    assert resposta.status_code == status
    assert json.loads(resposta.content)["errors"]["code"] == (
        "not_authenticated" if status == 401 else "permission_denied"
    )
    continuar.assert_not_called()
    evento = _evento(destinos, app)
    assert evento["correlacao"] == "negativa-pre-drf-30"
    assert evento["dados"]["usuario_id"] == ("indisponivel" if status == 401 else 7)
    assert "segredo-" not in caplog.text


@pytest.mark.parametrize("app,prefixo", CONTEXTOS[:3])
def test_falta_de_guard_remoto_e_503_sem_estabelecer_identidade(
        destinos, settings, app, prefixo, django_assert_num_queries, caplog):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    request = _request(prefixo, usuario=SimpleNamespace(id=7, is_authenticated=True))
    with django_assert_num_queries(0):
        resposta = AuthorizationMiddleware.process_view(request, lambda _request: None, (), {})
    assert resposta.status_code == 503
    assert json.loads(resposta.content)["errors"]["code"] == "servico_iam_indisponivel"
    assert not resposta.cookies
    evento = _evento(destinos, app)
    assert evento["dados"]["resultado"] == "IAM_INDISPONIVEL"
    assert evento["dados"]["usuario_id"] == "indisponivel"
    assert evento["dados"]["acao"] == "DOMINIO_IAM_VIEW_SEM_GUARD"
    assert any(r.levelname == "ERROR" and "DOMINIO_IAM_VIEW_SEM_GUARD" in r.message for r in caplog.records)
    assert "segredo-" not in caplog.text


@pytest.mark.parametrize("app,prefixo", CONTEXTOS)
def test_csrf_django_real_grava_uma_vez_sem_executar_view(destinos, settings, app, prefixo):
    settings.ROOT_URLCONF = __name__
    settings.MIDDLEWARE = ["django.middleware.csrf.CsrfViewMiddleware"]
    resposta = Client(enforce_csrf_checks=True).post(
        f"/api/{prefixo}/acao-nao-drf/", {"usuario_id": 999, "senha": "segredo-no-corpo"},
        HTTP_X_APPLICATION_CODE="IAM", HTTP_X_CORRELATION_ID="csrf-django-30",
    )
    assert resposta.status_code == 403
    assert resposta["Content-Type"].startswith("text/html")
    assert not resposta.cookies
    evento = _evento(destinos, app)
    assert evento["dados"]["resultado"] == "CSRF_REJEITADO"
    assert evento["dados"]["usuario_id"] == "indisponivel"


def test_csrf_preserva_html_padrao_sem_avaliar_usuario(destinos, django_assert_num_queries):
    from apps.core.csrf import falha_csrf

    request = _request("portal")
    request.user = SimpleLazyObject(lambda: (_ for _ in ()).throw(AssertionError("Consulta extra de usuário")))
    motivo = "segredo-na-causa-csrf"
    with django_assert_num_queries(0):
        esperada = csrf_failure(request, reason=motivo)
        resposta = falha_csrf(request, reason=motivo)
    assert resposta.content == esperada.content
    assert dict(resposta.items()) == dict(esperada.items())
    assert resposta.status_code == esperada.status_code == 403
    assert _evento(destinos, "PORTAL")["dados"]["usuario_id"] == "indisponivel"


@pytest.mark.parametrize("correlacao", [None, "invalida/segredo-na-correlacao", "x" * 65])
def test_correlacao_segura_unica_na_negativa_pre_drf(destinos, correlacao):
    request = _request("portal", correlacao=correlacao or "")
    resposta = AuthorizationMiddleware(lambda _request: JsonResponse({}))(request)
    assert resposta.status_code == 401
    valor = _evento(destinos, "PORTAL")["correlacao"]
    assert UUID(hex=valor).version == 4
    assert valor == request._gpp_correlacao_acesso  # pylint: disable=protected-access


@pytest.mark.parametrize("app,prefixo", CONTEXTOS)
def test_pipeline_django_sessao_invalida_nao_alcanca_registro_ou_drf(destinos, app, prefixo):
    cliente = APIClient()
    cliente.cookies[f"gpp_session_{app}"] = "segredo-na-sessao"
    with (patch("apps.accounts.middleware.AccountsSession.objects.filter") as consultar,
          patch("apps.core.middleware.application_context.ApplicationRegistry.get") as registro):
        consultar.return_value.select_related.return_value.first.return_value = None
        resposta = cliente.get(f"/api/{prefixo}/", HTTP_X_APPLICATION_CODE="IAM")
    assert resposta.status_code == 401
    registro.assert_not_called()
    assert resposta.cookies[f"gpp_session_{app}"]["max-age"] == 0
    assert _evento(destinos, app)["dados"]["visao"] == "AppContextMiddleware"


@pytest.mark.parametrize("app,prefixo,modulo,recurso,permissao", [
    ("CARGA_ORG_LOT", "carga-org-lot", "carga_org_lot", "patriarcas", "add_patriarca"),
    ("PUB_INSTITUCIONAL", "pub-institucional", "pub_institucional", "municipios-edocs", "add_municipioedocs"),
    ("ACOES_PNGI", "acoes-pngi", "acoes_pngi", "acoes", "add_acoes"),
])
def test_pipeline_csrf_drf_nao_duplica_evento_django(destinos, settings, app, prefixo, modulo, recurso, permissao):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    cliente = APIClient(enforce_csrf_checks=True)
    cliente.cookies[f"gpp_session_{app}"] = "segredo-na-sessao"
    with patch(f"apps.{modulo}.permissoes_iam.decidir_acesso_remoto", return_value={
        "usuario_id": 7, "usuario_nome": "Gestora Sintética", "decisao_id": "decisao-sintetica",
    }) as decidir:
        resposta = cliente.post(f"/api/{prefixo}/{recurso}/", {}, format="json")
    assert resposta.status_code == 403
    decidir.assert_called_once()
    evento = _evento(destinos, app, permissao=permissao)
    assert evento["dados"]["resultado"] == "CSRF_REJEITADO"
    assert evento["dados"]["visao"] != "CsrfViewMiddleware"
    assert evento["correlacao"] == decidir.call_args.kwargs["correlacao"]


@pytest.mark.parametrize("alvo", ["registrador.warning", "EventoJornal", "registrar_evento"])
def test_falha_de_evidencia_preserva_negativa_pre_drf(destinos, alvo, caplog):
    request = _request("portal")
    continuar = Mock(side_effect=AssertionError("Falha da evidência não pode liberar a view."))
    with patch(f"common.services.rastreabilidade_acesso.{alvo}", side_effect=OSError("segredo-na-falha")):
        resposta = AuthorizationMiddleware(continuar)(request)
    assert resposta.status_code == 401
    assert json.loads(resposta.content)["errors"]["code"] == "not_authenticated"
    assert not resposta.cookies
    continuar.assert_not_called()
    assert "segredo-" not in caplog.text
    if alvo == "registrador.warning":
        assert _evento(destinos, "PORTAL")["dados"]["status"] == 401
    else:
        assert not list(destinos.rglob("*.json"))
        assert "motivo=ADAPTADOR_INVALIDO" in caplog.text


def test_falha_de_disco_e_logger_nao_altera_403(destinos, caplog):
    usuario = SimpleNamespace(id=7, is_authenticated=True)
    request = _request("portal", usuario=usuario)
    with (patch("common.services.arquivo_jornal.os.write", side_effect=OSError("segredo-no-disco")),
          patch("common.services.rastreabilidade_acesso.registrador.warning", side_effect=OSError()),
          patch("common.services.jornal_local.registrador.error", side_effect=OSError())):
        resposta = AuthorizationMiddleware(Mock())(request)
    assert resposta.status_code == 403
    assert json.loads(resposta.content)["errors"]["code"] == "permission_denied"
    assert "segredo-" not in caplog.text
    assert not list(destinos.rglob("*.json"))
    assert len(list(destinos.rglob("*.pendente"))) == 1


def test_journal_desligado_nao_inicia_armazenamento(settings, tmp_path):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    with patch("common.services.jornal_local.GravadorArquivosJson") as gravador:
        resposta = AuthorizationMiddleware(Mock())(_request("portal"))
    assert resposta.status_code == 401
    gravador.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_sucesso_e_rotas_isentas_nao_geram_negativa(destinos):
    for caminho in ("/api/accounts/login/", "/api/public/v1/publicacoes-institucionais/vigente/"):
        request = RequestFactory().get(caminho)
        request.user = AnonymousUser()
        assert AuthorizationMiddleware(lambda _r: JsonResponse({}))(request).status_code == 200
    request = _request("portal", usuario=SimpleNamespace(id=7, is_authenticated=True))
    request.user_roles = [SimpleNamespace(role=SimpleNamespace(codigoperfil="GESTOR_SINTETICO"))]
    assert AuthorizationMiddleware(lambda _r: JsonResponse({}))(request).status_code == 200
    assert not list(destinos.rglob("*.json"))


@pytest.mark.django_db
def test_api_publica_permanece_sem_iam_cookie_ou_journal(destinos):
    cliente = APIClient()
    cliente.cookies["gpp_session_PUB_INSTITUCIONAL"] = "segredo-na-sessao"
    with (patch("apps.accounts.middleware.AccountsSession.objects.filter") as sessoes,
          patch("apps.core.middleware.application_context.ApplicationRegistry.get") as registro,
          patch("common.services.rastreabilidade_acesso.registrar_evento") as gravar):
        resposta = cliente.get(
            "/api/public/v1/publicacoes-institucionais/vigente/", HTTP_X_APPLICATION_CODE="IAM",
        )
    assert resposta.status_code in {200, 404}
    assert not resposta.cookies
    sessoes.assert_not_called()
    registro.assert_not_called()
    gravar.assert_not_called()
    assert not list(destinos.rglob("*.json"))


@pytest.mark.parametrize("caminho,app", [
    ("/api/accounts/me/", "IAM"), ("/admin/login/", "IAM"), ("/interno/iam/v1/decisoes/", "IAM"),
    ("/api/carga-org-lot/", "CARGA_ORG_LOT"), ("/api/pub-institucional/", "PUB_INSTITUCIONAL"),
    ("/api/acoes-pngi/", "ACOES_PNGI"), ("/api/portal/", "PORTAL"),
    ("/api/public/v1/publicacoes-institucionais/vigente/", None),
    ("/api/pub-institucional-malicioso/", None), ("/admin-malicioso/", None),
    ("/interno/iam-malicioso/", None), ("/desconhecido/", None),
])
def test_contexto_estatico_nao_amplia_fronteiras(caminho, app, django_assert_num_queries):
    with django_assert_num_queries(0):
        assert aplicacao_http_auditoria(caminho) == app


def test_contexto_desconhecido_nao_herda_app_de_header_ou_request(destinos, caplog):
    request = _request("pub-institucional-malicioso")
    assert AuthorizationMiddleware(Mock())(request).status_code == 401
    assert "app=indisponivel" in caplog.text
    assert "segredo-" not in caplog.text
    assert not list(destinos.rglob("*.json"))
