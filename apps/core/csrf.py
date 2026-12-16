"""Hook público do Django: preservar o 403/HTML e registrar contexto mínimo."""

from django.views.csrf import CSRF_FAILURE_TEMPLATE_NAME, csrf_failure

from common.services.rastreabilidade_acesso import registrar_tentativa_pre_drf
from config.iam_boundary import aplicacao_http_auditoria


def falha_csrf(request, reason="", template_name=CSRF_FAILURE_TEMPLATE_NAME):
    resposta = csrf_failure(request, reason=reason, template_name=template_name)
    aplicacao = aplicacao_http_auditoria(request.path)
    if aplicacao is not None:
        registrar_tentativa_pre_drf(
            request, aplicacao=aplicacao, status=403, resultado="CSRF_REJEITADO",
            etapa="CsrfViewMiddleware", motivo="CSRF_DJANGO_REJEITADO",
        )
    return resposta
