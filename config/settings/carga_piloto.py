"""Perfil local opt-in para a API e o worker exclusivos de Carga Org/Lot."""

# pylint: disable=wildcard-import,unused-wildcard-import
from .development import *  # noqa: F401,F403
from .development import IAM_URL_CARGA, INSTALLED_APPS, MIDDLEWARE

# A barra de depuração de DEV exige sua própria rota; não a oferecemos na
# superfície HTTP exclusiva de Carga e tampouco deixamos o middleware ativo.
INSTALLED_APPS = [app for app in INSTALLED_APPS if app != "debug_toolbar"]
MIDDLEWARE = [
    middleware
    for middleware in MIDDLEWARE
    if middleware != "debug_toolbar.middleware.DebugToolbarMiddleware"
]

ROOT_URLCONF = "config.urls_carga_piloto"
ASGI_APPLICATION = "config.asgi_carga_piloto.application"
GPP_BLOQUEAR_MIGRACOES_NO_PROCESSO_CARGA = True

# Selecionar este perfil é o opt-in; não depender das flags do monólito no
# .env. Sem IAM/token válidos, as decisões continuam falhando fechadas.
CARGA_IAM_DECISAO_REMOTA_ATIVA = True
CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
CARGA_IAM_WEBSOCKET_REMOTO_ATIVO = True
CARGA_IAM_ATIVIDADES_REMOTAS_ATIVAS = True
IAM_URL_CARGA = IAM_URL_CARGA or (
    "http://127.0.0.1:8000/interno/iam/v1/decisoes/"
)

# A Carga não inicia um segundo Beat; a plataforma roteia seus agendamentos.
CELERY_BEAT_SCHEDULE = {}
CELERY_TASK_ROUTES = {"carga_org_lot.*": {"queue": "carga_org_lot"}}
GPP_CELERY_TASK_PACKAGES = ("apps.carga_org_lot",)
