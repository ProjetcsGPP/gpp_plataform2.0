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
    valor = requisicao.headers.get("X-Correlation-ID") if requisicao is not None else None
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
    if app not in APLICACOES:
        app = "indisponivel"
    objeto = getattr(visao, "_objeto_localizado_auditoria", None)
    recurso, objeto_id = objeto or ("indisponivel", "indisponivel")
    acao = getattr(visao, "action", None)
    mapa = getattr(visao, "permission_map", None) or getattr(visao, "mapa_permissoes", {})
    permissao = getattr(visao, "required_permission", None) or (mapa.get(acao) if isinstance(mapa, dict) else None)
    metodo = getattr(requisicao, "method", None)
    if metodo not in {"GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"}:
        metodo = "indisponivel"
    prefixo = {401: "401_UNAUTHORIZED", 403: "403_FORBIDDEN", 503: "503_IAM_UNAVAILABLE"}.get(
        resposta.status_code, "ACESSO_REJEITADO",
    )
    correlacao = obter_correlacao_requisicao(requisicao)
    try:
        registrador.warning(
            "%s evento=API_TENTATIVA_REJEITADA status=%s resultado=%s app=%s visao=%s "
            "metodo=%s acao=%s permissao=%s usuario_id=%s recurso=%s objeto_id=%s correlacao=%s",
            prefixo, resposta.status_code, resultado, app, _codigo_seguro(type(visao).__name__),
            metodo, _codigo_seguro(acao), _codigo_seguro(permissao), usuario_id,
            recurso, objeto_id, correlacao,
        )
    except Exception:  # pylint: disable=broad-exception-caught
        # Falha do log não pode mudar a negativa, conceder acesso ou repetir ação.
        pass
    # Independente do logger e da transação de negócio. Opt-in por app, sem
    # fila Celery/Redis: a queda da dependência não deve impedir esta evidência.
    # DRF é síncrono aqui; consumidores async usam registrar_evento_assincrono.
    if app in APLICACOES:
        try:
            registrar_evento(EventoJornal(app, "API_TENTATIVA_REJEITADA", correlacao, {
                "status": resposta.status_code, "resultado": resultado,
                "visao": _codigo_seguro(type(visao).__name__), "metodo": metodo,
                "acao": _codigo_seguro(acao), "permissao": _codigo_seguro(permissao),
                "usuario_id": usuario_id, "recurso": recurso, "objeto_id": objeto_id,
            }))
        except Exception:  # pylint: disable=broad-exception-caught
            # Até uma falha de construção/integração preserva a negativa original.
            try:
                registrador.error("JORNAL_LOCAL_FALHA app=%s motivo=ADAPTADOR_INVALIDO", app)
            except Exception:  # pylint: disable=broad-exception-caught
                pass
