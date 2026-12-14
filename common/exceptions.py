"""
GPP Plataform 2.0 — Exception Handler customizado para DRF.
Padroniza todas as respostas de erro da API.
"""

from rest_framework.views import exception_handler

from common.services.rastreabilidade_acesso import registrar_tentativa_rejeitada


def gpp_exception_handler(exc, context):
    """Handler centralizado. Padroniza erros e loga eventos de segurança."""
    response = exception_handler(exc, context)

    if response is not None:
        registrar_tentativa_rejeitada(exc, context, response)
        errors = getattr(exc, "structured_errors", response.data)
        response.data = {
            "success": False,
            "status_code": response.status_code,
            "errors": errors,
        }

    return response
