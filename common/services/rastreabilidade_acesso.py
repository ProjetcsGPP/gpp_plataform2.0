"""Trilha técnica sem consultas, payload, sessão ou autoridade de autorização."""

import logging
import re
from uuid import UUID, uuid4

from django.db.models import Model
from rest_framework.exceptions import AuthenticationFailed, NotAuthenticated

from common.authentication import FalhaCsrf
from common.services.jornal_local import EventoJornal, registrar_evento

registrador = logging.getLogger("gpp.security")
APLICACOES = {"CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI", "PORTAL", "IAM"}


def _codigo_seguro(valor):
    return valor if isinstance(valor, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", valor) else "indisponivel"


def obter_correlacao_requisicao(requisicao):
    """Uma correlação validada por request, inclusive na ausência de header."""
    existente = getattr(requisicao, "_gpp_correlacao_acesso", None)
    if isinstance(existente, str) and re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", existente):
        return existente
    cabecalhos = getattr(requisicao, "headers", {})
    valor = cabecalhos.get("X-Correlation-ID")
    if not isinstance(valor, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", valor):
        valor = uuid4().hex
    if requisicao is not None:
        requisicao._gpp_correlacao_acesso = valor  # pylint: disable=protected-access
    return valor


def identificar_objeto_localizado(objeto):
    """Somente modelo já obtido pelo backend; nunca pesquisar PK da requisição."""
    if not isinstance(objeto, Model) or objeto._state.adding:  # pylint: disable=protected-access
        return None
    identificador = objeto.pk
    if isinstance(identificador, UUID):
        identificador = str(identificador)
    elif not (isinstance(identificador, int) and not isinstance(identificador, bool) and identificador > 0):
        return None
    return (_codigo_seguro(objeto._meta.label_lower), identificador)  # pylint: disable=protected-access


def _resultado(exc, resposta):
    if isinstance(exc, FalhaCsrf):
        return "CSRF_REJEITADO"
    if isinstance(exc, (AuthenticationFailed, NotAuthenticated)) or resposta.status_code == 401:
        return "SESSAO_INVALIDA"
    if resposta.status_code == 403:
        return "ACESSO_NEGADO"
    if resposta.status_code == 503 and getattr(exc, "default_code", None) == "servico_iam_indisponivel":
        return "IAM_INDISPONIVEL"
    return None


def registrar_tentativa_rejeitada(exc, contexto, resposta):
    """Registra diagnóstico seguro; não grava falso sucesso nem consulta IAM/DB."""
    resultado = _resultado(exc, resposta)
    if resultado is None:
        return
    requisicao, visao = contexto.get("request"), contexto.get("view")
    usuario = getattr(requisicao, "user", None)
    usuario_id = (getattr(usuario, "id", None) if getattr(usuario, "is_authenticated", False)
                  and resultado not in {"SESSAO_INVALIDA", "CSRF_REJEITADO"} else None)
    if not isinstance(usuario_id, int) or isinstance(usuario_id, bool) or usuario_id < 1:
        usuario_id = "indisponivel"
    app = getattr(visao, "codigo_aplicacao_auditoria", None)
    objeto = getattr(visao, "_objeto_localizado_auditoria", None)
    recurso, objeto_id = objeto or ("indisponivel", "indisponivel")
    acao = getattr(visao, "action", None)
    mapa = getattr(visao, "permission_map", None) or getattr(visao, "mapa_permissoes", {})
    permissao = getattr(visao, "required_permission", None) or (mapa.get(acao) if isinstance(mapa, dict) else None)
    _registrar_contexto_http(requisicao, app, {
        "status": resposta.status_code, "resultado": resultado,
        "visao": type(visao).__name__, "acao": acao, "permissao": permissao,
        "usuario_id": usuario_id, "recurso": recurso, "objeto_id": objeto_id,
    })


def registrar_tentativa_pre_drf(requisicao, *, aplicacao, status, resultado, etapa, motivo, usuario_id=None):
    """Metadados fornecidos pelo gate: nunca autenticar, resolver rota ou buscar alvo."""
    resultados = {
        401: {"SESSAO_INVALIDA"},
        403: {"ACESSO_NEGADO", "CSRF_REJEITADO"},
        503: {"IAM_INDISPONIVEL"},
    }
    if resultado not in resultados.get(status, set()):
        return
    # CSRF, sessão inválida ou IAM não alcançado não confirmam identidade.
    if resultado != "ACESSO_NEGADO":
        usuario_id = None
    _registrar_contexto_http(requisicao, aplicacao, {
        "status": status, "resultado": resultado, "visao": etapa, "acao": motivo,
        "permissao": None, "usuario_id": usuario_id,
        "recurso": "indisponivel", "objeto_id": "indisponivel",
    })


def _registrar_contexto_http(requisicao, app, dados):
    """Único emissor para DRF e gates Django; falhas de evidência não autorizam."""
    app = app if isinstance(app, str) and app in APLICACOES else "indisponivel"
    for campo in ("visao", "acao", "permissao", "recurso"):
        dados[campo] = _codigo_seguro(dados[campo])
    usuario_id = dados["usuario_id"]
    if not (isinstance(usuario_id, int) and not isinstance(usuario_id, bool) and 0 < usuario_id < 2 ** 63):
        dados["usuario_id"] = "indisponivel"
    metodo = getattr(requisicao, "method", None)
    metodos = {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}
    dados["metodo"] = metodo if metodo in metodos else "indisponivel"
    prefixo = {401: "401_UNAUTHORIZED", 403: "403_FORBIDDEN", 503: "503_IAM_UNAVAILABLE"}.get(
        dados["status"], "ACESSO_REJEITADO",
    )
    if dados["acao"] == "PERFIL_OBRIGATORIO" and dados["status"] == 403:
        prefixo = "403_FORBIDDEN_ROLE"
    correlacao = obter_correlacao_requisicao(requisicao)
    try:
        emitir = (registrador.error if dados["status"] == 503 and dados["acao"] == "DOMINIO_IAM_VIEW_SEM_GUARD"
                  else registrador.warning)
        emitir(
            "%s evento=API_TENTATIVA_REJEITADA status=%s resultado=%s app=%s visao=%s "
            "metodo=%s acao=%s permissao=%s usuario_id=%s recurso=%s objeto_id=%s correlacao=%s",
            prefixo, dados["status"], dados["resultado"], app, dados["visao"],
            dados["metodo"], dados["acao"], dados["permissao"], dados["usuario_id"],
            dados["recurso"], dados["objeto_id"], correlacao,
        )
    except Exception:  # pylint: disable=broad-exception-caught
        # Falha do log não pode mudar a negativa, conceder acesso ou repetir ação.
        pass
    # Independente do logger e da transação de negócio. Opt-in por app, sem
    # fila Celery/Redis: a queda da dependência não deve impedir esta evidência.
    # DRF é síncrono aqui; consumidores async usam registrar_evento_assincrono.
    if app in APLICACOES:
        try:
            registrar_evento(EventoJornal(app, "API_TENTATIVA_REJEITADA", correlacao, dados))
        except Exception:  # pylint: disable=broad-exception-caught
            # Até uma falha de construção/integração preserva a negativa original.
            try:
                registrador.error("JORNAL_LOCAL_FALHA app=%s motivo=ADAPTADOR_INVALIDO", app)
            except Exception:  # pylint: disable=broad-exception-caught
                pass
