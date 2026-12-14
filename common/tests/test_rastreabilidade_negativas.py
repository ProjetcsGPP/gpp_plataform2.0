"""Trilha técnica segura: negativa não é manutenção de domínio bem-sucedida."""

import json
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

import pytest
from rest_framework import generics
from rest_framework.exceptions import NotAuthenticated, PermissionDenied
from rest_framework.permissions import BasePermission
from rest_framework.request import Request
from rest_framework.test import APIRequestFactory, force_authenticate

from common.authentication import FalhaCsrf
from common.exceptions import gpp_exception_handler
from common.mixins import MixinRastreabilidadeObjeto

pytestmark = pytest.mark.django_db


def _requisicao(correlacao="negativa-ensaio-26"):
    bruto = APIRequestFactory().patch(
        "/api/recurso/segredo-no-caminho/?token=segredo-na-query",
        {"usuario_id": 999, "objeto_id": 999, "senha": "segredo-no-corpo"}, format="json",
    )
    if correlacao is not None:
        bruto.META["HTTP_X_CORRELATION_ID"] = correlacao
    request = Request(bruto)
    request.user = SimpleNamespace(id=7, is_authenticated=True)
    return request


def _visao():
    return SimpleNamespace(
        codigo_aplicacao_auditoria="PUB_INSTITUCIONAL", action="partial_update",
        required_permission="change_municipioedocs", kwargs={"pk": "id-forjado"},
    )


def test_texto_livre_da_excecao_e_caminho_nao_vazam_no_log(caplog):
    resposta = gpp_exception_handler(PermissionDenied("segredo-na-excecao"), {
        "request": _requisicao(), "view": _visao(),
    })
    assert resposta.status_code == 403
    assert resposta.data["errors"]["detail"] == "segredo-na-excecao"
    assert "segredo-" not in caplog.text


def test_trilha_de_negativa_tem_contexto_seguro_sem_confirmar_pk_da_rota(caplog):
    gpp_exception_handler(PermissionDenied("Não permitido."), {
        "request": _requisicao(), "view": _visao(),
    })
    assert "evento=API_TENTATIVA_REJEITADA" in caplog.text
    assert "app=PUB_INSTITUCIONAL" in caplog.text
    assert "acao=partial_update" in caplog.text
    assert "permissao=change_municipioedocs" in caplog.text
    assert "objeto_id=indisponivel" in caplog.text
    assert "id-forjado" not in caplog.text
    assert "correlacao=negativa-ensaio-26" in caplog.text


@pytest.mark.parametrize("correlacao", [None, "invalida/segredo", "x" * 65, "á"])
def test_correlacao_invalida_e_unica_por_requisicao(correlacao):
    from common.services.rastreabilidade_acesso import obter_correlacao_requisicao
    request = _requisicao(correlacao)
    valor = obter_correlacao_requisicao(request)
    assert len(valor) == 32
    assert valor == obter_correlacao_requisicao(request)
    assert valor != obter_correlacao_requisicao(_requisicao(correlacao))


def test_negativa_nao_busca_objeto_ou_dados_do_corpo(django_assert_num_queries, caplog):
    request = _requisicao()
    visao = _visao()
    visao.get_queryset = SimpleNamespace()
    with django_assert_num_queries(0):
        resposta = gpp_exception_handler(PermissionDenied(), {"request": request, "view": visao})
    assert resposta.status_code == 403
    assert "usuario_id=7" in caplog.text
    assert "objeto_id=indisponivel" in caplog.text


def test_falha_do_logger_nao_muda_resposta_ou_autoriza():
    with patch("common.services.rastreabilidade_acesso.registrador.warning", side_effect=RuntimeError("não copiar")):
        resposta = gpp_exception_handler(PermissionDenied(), {"request": _requisicao(), "view": _visao()})
    assert resposta.status_code == 403
    assert resposta.data["success"] is False


@pytest.mark.parametrize("excecao,resultado", [
    (FalhaCsrf("CSRF Failed: segredo-na-causa"), "CSRF_REJEITADO"),
    (NotAuthenticated("segredo-na-causa"), "SESSAO_INVALIDA"),
    (PermissionDenied("segredo-na-causa"), "ACESSO_NEGADO"),
])
def test_causas_distintas_sem_copiar_texto(excecao, resultado, caplog):
    resposta = gpp_exception_handler(excecao, {"request": _requisicao(), "view": _visao()})
    assert resposta.status_code in {401, 403}
    assert f"resultado={resultado}" in caplog.text
    assert "segredo-" not in caplog.text


def test_usuario_nao_estabelecido_nao_vem_do_corpo(caplog):
    request = _requisicao()
    request.user = SimpleNamespace(id=999, is_authenticated=False)
    gpp_exception_handler(NotAuthenticated(), {"request": request, "view": _visao()})
    assert "usuario_id=indisponivel" in caplog.text
    assert "usuario_id=999" not in caplog.text


def test_falha_previa_a_permissao_usa_apenas_mapa_estatico(caplog):
    visao = _visao()
    del visao.required_permission
    visao.mapa_permissoes = {"partial_update": "change_municipioedocs"}
    gpp_exception_handler(FalhaCsrf("CSRF Failed: não copiar"), {"request": _requisicao(), "view": visao})
    assert "permissao=change_municipioedocs" in caplog.text
    assert "metodo=PATCH" in caplog.text
    assert "usuario_id=indisponivel" in caplog.text


def test_metadados_desconhecidos_nao_copiam_cabecalhos_ou_valores_livres(caplog):
    visao = _visao()
    visao.codigo_aplicacao_auditoria = "APP/segredo-no-header"
    visao.action = "segredo-na-acao/"
    visao.required_permission = "segredo-na-permissao/"
    gpp_exception_handler(PermissionDenied(), {"request": _requisicao(), "view": visao})
    assert "segredo-" not in caplog.text
    assert "app=indisponivel" in caplog.text


def test_excecao_nao_tratada_permanece_erro_e_nao_gera_negativa(caplog):
    assert gpp_exception_handler(RuntimeError("segredo-na-excecao"), {"request": _requisicao()}) is None
    assert "API_TENTATIVA_REJEITADA" not in caplog.text


@pytest.mark.parametrize("alvo", ["EventoJornal", "registrar_evento"])
def test_falha_do_adaptador_jornal_nao_muda_negativa(alvo, caplog):
    with patch(f"common.services.rastreabilidade_acesso.{alvo}", side_effect=RuntimeError("senha-sintetica")):
        resposta = gpp_exception_handler(PermissionDenied("negativa"), {
            "request": _requisicao(), "view": _visao(),
        })
    assert resposta.status_code == 403
    assert resposta.data["errors"]["detail"] == "negativa"
    assert "senha-sintetica" not in caplog.text
    assert "motivo=ADAPTADOR_INVALIDO" in caplog.text


def test_logger_indisponivel_nao_impede_journal(settings, tmp_path):
    destino = tmp_path / "PUB_INSTITUCIONAL"
    destino.mkdir(mode=0o700)
    settings.GPP_JORNAL_LOCAL_APLICACOES = {
        "PUB_INSTITUCIONAL": {"habilitado": True, "diretorio": str(tmp_path)},
    }
    with patch("common.services.rastreabilidade_acesso.registrador.warning", side_effect=OSError()):
        resposta = gpp_exception_handler(PermissionDenied(), {"request": _requisicao(), "view": _visao()})
    assert resposta.status_code == 403
    assert len(list(destino.glob("*.json"))) == 1


def test_journal_sem_disco_preserva_resposta_original(settings, tmp_path, caplog):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {
        "PUB_INSTITUCIONAL": {"habilitado": True, "diretorio": str(tmp_path)},
    }
    resposta = gpp_exception_handler(PermissionDenied(), {"request": _requisicao(), "view": _visao()})
    assert resposta.status_code == 403
    assert "JORNAL_LOCAL_FALHA" in caplog.text
    assert "ARMAZENAMENTO_INDISPONIVEL" in caplog.text


def test_identificacao_aceita_uuid_de_modelo_carregado_sem_consulta(django_assert_num_queries):
    from apps.pub_institucional.models import ConfiguracaoVisaoPublicacao
    from common.services.rastreabilidade_acesso import identificar_objeto_localizado
    identificador = uuid4()
    # Simula a materialização ORM para testar somente projeção, não a busca.
    objeto = ConfiguracaoVisaoPublicacao.from_db(
        "default", [ConfiguracaoVisaoPublicacao._meta.pk.attname], [identificador],
    )
    with django_assert_num_queries(0):
        esperado = ("pub_institucional.configuracaovisaopublicacao", str(identificador))
        assert identificar_objeto_localizado(objeto) == esperado
        assert identificar_objeto_localizado(ConfiguracaoVisaoPublicacao(pk=identificador)) is None
        assert identificar_objeto_localizado(SimpleNamespace(pk=999)) is None


class _NegarObjeto(BasePermission):
    def has_permission(self, request, view):
        return True

    def has_object_permission(self, request, view, obj):
        return False


def test_objeto_localizado_e_registrado_sem_conceder_permissao(django_user_model, caplog):
    usuario = django_user_model.objects.create_user(username="ator_sintetico")
    alvo = django_user_model.objects.create_user(username="objeto_sintetico")

    class VisaoSintetica(MixinRastreabilidadeObjeto, generics.GenericAPIView):
        codigo_aplicacao_auditoria = "PORTAL"
        queryset = django_user_model.objects.all()
        permission_classes = [_NegarObjeto]

        def patch(self, request, pk):
            self.get_object()
            raise AssertionError("Ação negada não pode ser executada.")

    request = APIRequestFactory().patch("/alvo/", {"objeto_id": 999}, format="json")
    force_authenticate(request, user=usuario)
    resposta = VisaoSintetica.as_view()(request, pk=alvo.pk)
    assert resposta.status_code == 403
    assert f"objeto_id={alvo.pk}" in caplog.text
    assert f"usuario_id={usuario.pk}" in caplog.text
    assert "recurso=auth.user" in caplog.text
    assert "objeto_id=999" not in caplog.text


@pytest.mark.parametrize("codigo", ["CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI"])
@pytest.mark.parametrize("resultado,status", [("sessao", 401), ("negado", 403), ("indisponivel", 503)])
def test_guardas_reais_compartilham_correlacao_sem_chamar_mutacao(
        settings, caplog, tmp_path, codigo, resultado, status):
    _ativar_pilotos(settings)
    destino = tmp_path / codigo
    destino.mkdir(mode=0o700)
    settings.GPP_JORNAL_LOCAL_APLICACOES = {codigo: {"habilitado": True, "diretorio": str(tmp_path)}}
    classe, modulo, rota, cliente = _contexto_dominio(codigo)
    falha = {"sessao": cliente.SessaoIAMInvalida, "negado": cliente.PermissaoIAMNegada,
             "indisponivel": cliente.IAMIndisponivel}[resultado]
    request = APIRequestFactory().post(f"/api/{rota}/", {"usuario_id": 999}, format="json")
    request.COOKIES[f"gpp_session_{codigo}"] = "sessao-sintetica-nao-copiar"
    with (patch(f"apps.{modulo}.permissoes_iam.decidir_acesso_remoto", side_effect=falha()) as decidir,
          patch.object(classe, "create", side_effect=AssertionError("mutação executada")) as mutar):
        resposta = classe.as_view({"post": "create"})(request)
    assert resposta.status_code == status
    mutar.assert_not_called()
    correlacao = decidir.call_args.kwargs["correlacao"]
    assert len(correlacao) == 32
    assert f"correlacao={correlacao}" in caplog.text
    assert f"app={codigo}" in caplog.text
    assert "usuario_id=indisponivel" in caplog.text
    assert "objeto_id=indisponivel" in caplog.text
    assert "sessao-sintetica-nao-copiar" not in caplog.text
    arquivo, = destino.glob("*.json")
    evento = json.loads(arquivo.read_text(encoding="utf-8"))
    assert evento["dados"]["status"] == status
    assert evento["dados"]["usuario_id"] == "indisponivel"
    assert evento["correlacao"] == correlacao
    assert "sessao-sintetica-nao-copiar" not in arquivo.read_text(encoding="utf-8")


def _ativar_pilotos(settings):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True


def _contexto_dominio(codigo):
    from apps.carga_org_lot.views.catalogs import PatriarcaViewSet
    from apps.pub_institucional.visoes import VisaoMunicipioEdocs
    from apps.acoes_pngi.views import AcaoViewSet
    from apps.carga_org_lot.services import cliente_iam as cliente_carga
    from common.services import cliente_iam as cliente_comum

    contexto = {
        "CARGA_ORG_LOT": (PatriarcaViewSet, "carga_org_lot", "carga-org-lot/patriarcas", cliente_carga),
        "PUB_INSTITUCIONAL": (VisaoMunicipioEdocs, "pub_institucional",
                              "pub-institucional/municipios-edocs", cliente_comum),
        "ACOES_PNGI": (AcaoViewSet, "acoes_pngi", "acoes-pngi/acoes", cliente_comum),
    }
    return contexto[codigo]


@pytest.mark.parametrize("codigo", ["CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI"])
def test_csrf_real_preservado_e_sem_identidade_http_prematura(settings, caplog, codigo):
    _ativar_pilotos(settings)
    classe, modulo, rota, _cliente = _contexto_dominio(codigo)
    request = APIRequestFactory(enforce_csrf_checks=True).post(f"/api/{rota}/", {}, format="json")
    request.COOKIES[f"gpp_session_{codigo}"] = "sessao-sintetica-nao-copiar"
    with (patch(f"apps.{modulo}.permissoes_iam.decidir_acesso_remoto",
                return_value={"usuario_id": 7, "usuario_nome": "Gestor", "decisao_id": "teste"}),
          patch.object(classe, "create", side_effect=AssertionError("mutação executada")) as mutar):
        resposta = classe.as_view({"post": "create"})(request)
    assert resposta.status_code == 403
    mutar.assert_not_called()
    assert "resultado=CSRF_REJEITADO" in caplog.text
    assert str(resposta.data["errors"]["detail"]).startswith("CSRF Failed:")
    assert f"app={codigo}" in caplog.text
    assert "usuario_id=indisponivel" in caplog.text
