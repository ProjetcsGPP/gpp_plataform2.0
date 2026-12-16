"""
GPP Plataform 2.0 — Base Settings
Compartilhado entre development e production.
Nunca usar diretamente — sempre usar development.py ou production.py.

FASE-0: JWT/simplejwt removidos; AppContextAuthentication como padrão DRF;
        configurações de sessão, CSRF, CSP e AppContextMiddleware adicionados.
        CSP no formato django-csp >= 4.0 (CONTENT_SECURITY_POLICY dict).
FIX: AUTHORIZATION_EXEMPT_PATHS expandido para incluir /api/accounts/auth/
     (AplicacaoPublicaViewSet — AllowAny) e /api/accounts/logout/.
FIX: AUTHORIZATION_AUTHENTICATED_ONLY_PATHS adicionado para endpoints que
     exigem autenticação mas não exigem role de aplicação (ex: frontendlog).
"""

from pathlib import Path

import environ

# ─── Paths ────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent.parent

# ─── Environ ─────────────────────────────────────────────────────────────────#
env = environ.Env()

# Caminho absoluto para a raiz do projeto no WSL
ENV_PATH = Path("/home/gppusrubuntu/projects/backend/.env")

if ENV_PATH.exists():
    # O parâmetro override=True força o Django a usar o arquivo físico,
    # ignorando variáveis fantasmas que o VS Code injeta no terminal.
    environ.Env.read_env(str(ENV_PATH), override=True)
else:
    # Fallback de segurança usando o BASE_DIR
    environ.Env.read_env(BASE_DIR / ".env", override=True)

# environ.Env.read_env(BASE_DIR / ".env")

# ─── Security ────────────────────────────────────────────────────────────────
SECRET_KEY = env("SECRET_KEY")
DEBUG = False  # sobrescrito em development.py
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=[])

# Piloto de decisão IAM entre serviços. Sem previsão atual de hosts distintos:
# HTTP só é permitido para IAM em loopback no mesmo host; para outro host,
# exigir HTTPS verificado. Credencial exclusiva de Carga fica fora do Git.
# As flags continuam desligadas até validar a topologia e os gates do piloto.
IAM_DECISOES_INTERNAS_ATIVAS = env.bool(
    "GPP_IAM_DECISOES_INTERNAS_ATIVAS", default=False
)
IAM_DECISOES_PUBLICACOES_ATIVAS = env.bool(
    "GPP_IAM_DECISOES_PUBLICACOES_ATIVAS", default=False
)
IAM_DECISOES_ACOES_ATIVAS = env.bool(
    "GPP_IAM_DECISOES_ACOES_ATIVAS", default=False
)
IAM_TOKEN_SERVICO_CARGA = env("GPP_IAM_TOKEN_SERVICO_CARGA", default="").strip()
IAM_TOKEN_SERVICO_PUBLICACOES = env(
    "GPP_IAM_TOKEN_SERVICO_PUBLICACOES", default=""
).strip()
IAM_TOKEN_SERVICO_ACOES = env("GPP_IAM_TOKEN_SERVICO_ACOES", default="").strip()
IAM_URL_ACOES = env("GPP_ACOES_IAM_URL", default="").strip()
ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = env.bool(
    "GPP_ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA", default=False
)
IAM_URL_PUBLICACOES = env("GPP_PUBLICACOES_IAM_URL", default="").strip()
PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = env.bool(
    "GPP_PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA", default=False
)
PUBLICACOES_IAM_WEBSOCKET_REMOTO_ATIVO = env.bool(
    "GPP_PUBLICACOES_IAM_WEBSOCKET_REMOTO_ATIVO", default=False
)
PUBLICACOES_IAM_ATIVIDADES_REMOTAS_ATIVAS = env.bool(
    "GPP_PUBLICACOES_IAM_ATIVIDADES_REMOTAS_ATIVAS", default=False
)
PUBLICACOES_IAM_WEBSOCKET_REVALIDACAO_SEGUNDOS = max(
    30,
    min(300, env.int("GPP_PUBLICACOES_IAM_WEBSOCKET_REVALIDACAO_SEGUNDOS", default=300)),
)
IAM_URL_CARGA = env("GPP_CARGA_IAM_URL", default="").strip()
# Piloto HTTP controlado: ainda depende dos middlewares locais de sessão/roles.
# Não ativar como implantação independente antes dos gates de I2/I4.
CARGA_IAM_DECISAO_REMOTA_ATIVA = env.bool(
    "GPP_CARGA_IAM_DECISAO_REMOTA_ATIVA", default=False
)
# Piloto HTTP integral: remove leituras locais de sessão, aplicação e roles
# somente para /api/carga-org-lot/. Requer o IAM produtor com usuario_nome.
# Não ativar antes dos testes de I2/I4 no proxy e canal protegido.
CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = env.bool(
    "GPP_CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA", default=False
)
# Piloto independente para conexões WebSocket de Carga. Também continua
# dependente do middleware local de sessão até a extração de processo.
CARGA_IAM_WEBSOCKET_REMOTO_ATIVO = env.bool(
    "GPP_CARGA_IAM_WEBSOCKET_REMOTO_ATIVO", default=False
)
CARGA_IAM_ATIVIDADES_REMOTAS_ATIVAS = env.bool(
    "GPP_CARGA_IAM_ATIVIDADES_REMOTAS_ATIVAS", default=False
)
# Somente no piloto remoto: limita o tempo de uma conexão ociosa sem nova
# decisão IAM. O limite operacional fica entre 30 s e 5 min.
CARGA_IAM_WEBSOCKET_REVALIDACAO_SEGUNDOS = max(
    30,
    min(300, env.int("GPP_CARGA_IAM_WEBSOCKET_REVALIDACAO_SEGUNDOS", default=300)),
)

# ─── Applications ───────────────────────────────────────────────────────────
DJANGO_APPS = [
    # Deve preceder staticfiles para fornecer o runserver ASGI.
    "daphne",
    # "django.contrib.admin",
    "common.admin_config.PortalAdminConfig",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
]

THIRD_PARTY_APPS = [
    "channels",
    "rest_framework",
    "corsheaders",
    "django_extensions",
    "csp",  # django-csp >= 4.0 (Content Security Policy)
    "drf_spectacular",
]

LOCAL_APPS = [
    "apps.core",
    "apps.pub_institucional.apps.PublicacoesInstitucionaisConfig",
    "apps.accounts",
    "apps.portal",
    "apps.acoes_pngi",
    "apps.carga_org_lot",
    "common",
]

INSTALLED_APPS = DJANGO_APPS + THIRD_PARTY_APPS + LOCAL_APPS

# ─── Middleware ───────────────────────────────────────────────────────────────
CSRF_FAILURE_VIEW = "apps.core.csrf.falha_csrf"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    # ──────────────────────────────────────────────────────────────────────
    "apps.accounts.middleware.AppContextMiddleware",
    # ──────────────────────────────────────────────────────────────────────
    # CORE PLATFORM (mantidos — revisar dependências de JWT em próximas fases)
    "apps.core.middleware.application_context.ApplicationContextMiddleware",
    "apps.core.middleware.role_context.RoleContextMiddleware",
    "apps.core.middleware.authorization.AuthorizationMiddleware",
    # ──────────────────────────────────────────────────────────────────────
    "csp.middleware.CSPMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

# ─── Templates ──────────────────────────────────────────────────────────────────
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"

# ─── Database ──────────────────────────────────────────────────────────────────
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": env("DB_NAME", default="gpp_plataform"),
        "USER": env("DB_USER", default="postgres"),
        "PASSWORD": env("DB_PASSWORD"),
        "HOST": env("DB_HOST", default="localhost"),
        "PORT": env("DB_PORT", default="5432"),
        "OPTIONS": {
            "options": (
                "-c search_path=public,acoes_pngi,carga_org_lot,publicacoes"
            ),
        },
    }
}

DATABASE_ROUTERS = ["config.routers.SchemaRouter"]

# Limite de cada planilha armazenada no banco pela aplicação Carga Org/Lot.
CARGA_ORG_LOT_MAX_UPLOAD_BYTES = env.int(
    "CARGA_ORG_LOT_MAX_UPLOAD_BYTES",
    default=20 * 1024 * 1024,
)

# Integração servidor-servidor com o CargaRH/PRODEST. As credenciais nunca
# devem ser persistidas nos modelos nem devolvidas ao frontend.
CARGARH_ENVIRONMENT = env("CARGARH_ENVIRONMENT", default="HML").upper()
_CARGARH_LEGACY_TOKEN_URL = env("CARGARH_TOKEN_URL", default="").strip()
_CARGARH_LEGACY_API_BASE_URL = env("CARGARH_API_BASE_URL", default="").strip()
_CARGARH_LEGACY_CLIENT_SCOPE = env("CARGARH_CLIENT_SCOPE", default="").strip()
_CARGARH_LEGACY_TARGET_ENVIRONMENT = env(
    "CARGARH_TARGET_ENVIRONMENT",
    default="",
).strip()

for _cargarh_environment in ("HML", "PRD"):
    globals()[f"CARGARH_{_cargarh_environment}_TOKEN_URL"] = env(
        f"CARGARH_{_cargarh_environment}_TOKEN_URL",
        default=_CARGARH_LEGACY_TOKEN_URL,
    ).strip()
    globals()[f"CARGARH_{_cargarh_environment}_API_BASE_URL"] = env(
        f"CARGARH_{_cargarh_environment}_API_BASE_URL",
        default=_CARGARH_LEGACY_API_BASE_URL,
    ).strip().rstrip("/")
    globals()[f"CARGARH_{_cargarh_environment}_CLIENT_SCOPE"] = env(
        f"CARGARH_{_cargarh_environment}_CLIENT_SCOPE",
        default=_CARGARH_LEGACY_CLIENT_SCOPE,
    ).strip()
    globals()[f"CARGARH_{_cargarh_environment}_TARGET_ENVIRONMENT"] = env(
        f"CARGARH_{_cargarh_environment}_TARGET_ENVIRONMENT",
        default=_CARGARH_LEGACY_TARGET_ENVIRONMENT,
    ).strip()

CARGARH_TOKEN_URL = globals().get(
    f"CARGARH_{CARGARH_ENVIRONMENT}_TOKEN_URL",
    "",
)
CARGARH_API_BASE_URL = globals().get(
    f"CARGARH_{CARGARH_ENVIRONMENT}_API_BASE_URL",
    "",
)
CARGARH_CLIENT_SCOPE = globals().get(
    f"CARGARH_{CARGARH_ENVIRONMENT}_CLIENT_SCOPE",
    "",
)
CARGARH_TARGET_ENVIRONMENT = globals().get(
    f"CARGARH_{CARGARH_ENVIRONMENT}_TARGET_ENVIRONMENT",
    "",
)
CARGARH_CLIENT_ID = env("CARGARH_CLIENT_ID", default="").strip()
CARGARH_CLIENT_SECRET = env("CARGARH_CLIENT_SECRET", default="").strip()
CARGARH_CREDENTIALS_PROVIDER = env(
    "CARGARH_CREDENTIALS_PROVIDER",
    default="environment",
).strip().lower()
CARGARH_OPENBAO_MOUNT_POINT = env(
    "CARGARH_OPENBAO_MOUNT_POINT",
    default="carga-org-lot",
).strip()
for _cargarh_environment in ("HML", "PRD"):
    _cargarh_prefix = f"CARGARH_{_cargarh_environment}_OPENBAO"
    _cargarh_runtime_prefix = _cargarh_environment.lower()
    globals()[f"{_cargarh_prefix}_ROLE_ID_FILE"] = env(
        f"{_cargarh_prefix}_ROLE_ID_FILE",
        default=str(
            BASE_DIR
            / "infra/publicacoes-dev/runtime/openbao"
            / f"carga_org_lot_{_cargarh_runtime_prefix}_role_id"
        ),
    )
    globals()[f"{_cargarh_prefix}_SECRET_ID_FILE"] = env(
        f"{_cargarh_prefix}_SECRET_ID_FILE",
        default=str(
            BASE_DIR
            / "infra/publicacoes-dev/runtime/openbao"
            / f"carga_org_lot_{_cargarh_runtime_prefix}_secret_id"
        ),
    )
    globals()[f"{_cargarh_prefix}_SECRET_PATH"] = env(
        f"{_cargarh_prefix}_SECRET_PATH",
        default=f"dev/cargarh/{_cargarh_runtime_prefix}",
    ).strip()
OPENBAO_ADDR = env("OPENBAO_ADDR", default="http://127.0.0.1:58200").strip()
OPENBAO_TIMEOUT_SECONDS = env.float("OPENBAO_TIMEOUT_SECONDS", default=5)

# Integração compartilhada com relatórios do E-Docs/PRODEST. As credenciais
# ficam fora do código e dos arquivos de seleção de patriarcas.
GPP_EDOCS_ENVIRONMENT = env("GPP_EDOCS_ENVIRONMENT", default="HML").upper()
GPP_EDOCS_CREDENTIALS_PROVIDER = env(
    "GPP_EDOCS_CREDENTIALS_PROVIDER",
    default="environment",
).strip().lower()
GPP_EDOCS_CLIENT_ID = env("GPP_EDOCS_CLIENT_ID", default="").strip()
GPP_EDOCS_CLIENT_SECRET = env("GPP_EDOCS_CLIENT_SECRET", default="").strip()
GPP_EDOCS_OPENBAO_MOUNT_POINT = env(
    "GPP_EDOCS_OPENBAO_MOUNT_POINT",
    default="gpp-shared",
).strip()
_GPP_EDOCS_DEFAULTS = {
    "HML": {
        "api_base_url": "https://api.treinamento.e-docs.es.gov.br",
        "token_url": "https://acessocidadao.es.gov.br/is/connect/token",
        "scope": "api-sigades-consultar",
    },
    "PRD": {
        "api_base_url": "https://api.e-docs.es.gov.br",
        "token_url": "https://acessocidadao.es.gov.br/is/connect/token",
        "scope": "api-sigades-consultar",
    },
}
for _edocs_environment, _edocs_defaults in _GPP_EDOCS_DEFAULTS.items():
    _edocs_prefix = f"GPP_EDOCS_{_edocs_environment}"
    _edocs_runtime_prefix = _edocs_environment.lower()
    globals()[f"{_edocs_prefix}_API_BASE_URL"] = env(
        f"{_edocs_prefix}_API_BASE_URL",
        default=_edocs_defaults["api_base_url"],
    ).strip().rstrip("/")
    globals()[f"{_edocs_prefix}_TOKEN_URL"] = env(
        f"{_edocs_prefix}_TOKEN_URL",
        default=_edocs_defaults["token_url"],
    ).strip()
    globals()[f"{_edocs_prefix}_SCOPE"] = env(
        f"{_edocs_prefix}_SCOPE",
        default=_edocs_defaults["scope"],
    ).strip()
    globals()[f"{_edocs_prefix}_OPENBAO_ROLE_ID_FILE"] = env(
        f"{_edocs_prefix}_OPENBAO_ROLE_ID_FILE",
        default=str(
            BASE_DIR
            / "infra/publicacoes-dev/runtime/openbao"
            / f"gpp_shared_edocs_{_edocs_runtime_prefix}_role_id"
        ),
    )
    globals()[f"{_edocs_prefix}_OPENBAO_SECRET_ID_FILE"] = env(
        f"{_edocs_prefix}_OPENBAO_SECRET_ID_FILE",
        default=str(
            BASE_DIR
            / "infra/publicacoes-dev/runtime/openbao"
            / f"gpp_shared_edocs_{_edocs_runtime_prefix}_secret_id"
        ),
    )
    globals()[f"{_edocs_prefix}_OPENBAO_SECRET_PATH"] = env(
        f"{_edocs_prefix}_OPENBAO_SECRET_PATH",
        default=f"dev/edocs/{_edocs_runtime_prefix}",
    ).strip()

GPP_EDOCS_CONNECT_TIMEOUT_SECONDS = env.float(
    "GPP_EDOCS_CONNECT_TIMEOUT_SECONDS",
    default=10,
)
GPP_EDOCS_READ_TIMEOUT_SECONDS = env.float(
    "GPP_EDOCS_READ_TIMEOUT_SECONDS",
    default=60,
)
GPP_EDOCS_GET_MAX_RETRIES = env.int("GPP_EDOCS_GET_MAX_RETRIES", default=2)
GPP_EDOCS_RETRY_BACKOFF_SECONDS = env.float(
    "GPP_EDOCS_RETRY_BACKOFF_SECONDS",
    default=0.5,
)

# ─── Localidades IBGE (recurso compartilhado) ───────────────────────────────
IBGE_UF_PADRAO = env.int("IBGE_UF_PADRAO", default=32)
IBGE_LOCALIDADES_BASE_URL = env(
    "IBGE_LOCALIDADES_BASE_URL",
    default="https://servicodados.ibge.gov.br/api/v1/localidades/",
)
IBGE_LOCALIDADES_CONNECT_TIMEOUT_SECONDS = env.float(
    "IBGE_LOCALIDADES_CONNECT_TIMEOUT_SECONDS",
    default=5,
)
IBGE_LOCALIDADES_READ_TIMEOUT_SECONDS = env.float(
    "IBGE_LOCALIDADES_READ_TIMEOUT_SECONDS",
    default=15,
)
IBGE_LOCALIDADES_MAX_RETRIES = env.int(
    "IBGE_LOCALIDADES_MAX_RETRIES",
    default=2,
)
IBGE_LOCALIDADES_CACHE_SECONDS = env.int(
    "IBGE_LOCALIDADES_CACHE_SECONDS",
    default=86400,
)
GPP_EFLOW_CSV_MAX_BYTES = env.int(
    "GPP_EFLOW_CSV_MAX_BYTES",
    default=10 * 1024 * 1024,
)
GPP_EFLOW_CSV_MAX_ROWS = env.int(
    "GPP_EFLOW_CSV_MAX_ROWS",
    default=100_000,
)
CARGARH_CONNECT_TIMEOUT_SECONDS = env.float(
    "CARGARH_CONNECT_TIMEOUT_SECONDS",
    default=10,
)
CARGARH_READ_TIMEOUT_SECONDS = env.float(
    "CARGARH_READ_TIMEOUT_SECONDS",
    default=60,
)
CARGARH_TOKEN_SAFETY_MARGIN_SECONDS = env.int(
    "CARGARH_TOKEN_SAFETY_MARGIN_SECONDS",
    default=60,
)
CARGARH_TOKEN_CACHE_ALIAS = env(
    "CARGARH_TOKEN_CACHE_ALIAS",
    default="default",
).strip() or "default"
CARGARH_GET_MAX_RETRIES = env.int("CARGARH_GET_MAX_RETRIES", default=2)
CARGARH_RETRY_BACKOFF_SECONDS = env.float(
    "CARGARH_RETRY_BACKOFF_SECONDS",
    default=0.5,
)

# Processamento assíncrono e atualização em tempo real da Carga Org/Lot.
CELERY_BROKER_URL = env(
    "CELERY_BROKER_URL",
    default="redis://127.0.0.1:6379/0",
)
CELERY_TASK_IGNORE_RESULT = True
CELERY_TASK_SERIALIZER = "json"
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TIMEZONE = "America/Sao_Paulo"
CARGA_ORG_LOT_MONITOR_INTERVAL_SECONDS = env.int(
    "CARGA_ORG_LOT_MONITOR_INTERVAL_SECONDS",
    default=60,
)
CARGA_ORG_LOT_REMOTE_STALE_WARNING_SECONDS = env.int(
    "CARGA_ORG_LOT_REMOTE_STALE_WARNING_SECONDS",
    default=1800,
)
CARGA_ORG_LOT_REMOTE_INDETERMINATE_AFTER_SECONDS = env.int(
    "CARGA_ORG_LOT_REMOTE_INDETERMINATE_AFTER_SECONDS",
    default=7200,
)
GPP_EDOCS_RECOVERY_INTERVAL_SECONDS = env.int(
    "GPP_EDOCS_RECOVERY_INTERVAL_SECONDS",
    default=60,
)
GPP_EDOCS_REQUEST_STALE_SECONDS = env.int(
    "GPP_EDOCS_REQUEST_STALE_SECONDS",
    default=120,
)
# Só ativar após TODOS os workers E-Docs adotarem bloqueio de execução.
# Na implantação mista, um worker antigo não detém o bloqueio e pode ser
# confundido com uma execução órfã.
GPP_EDOCS_ORPHAN_RECOVERY_ENABLED = env.bool(
    "GPP_EDOCS_ORPHAN_RECOVERY_ENABLED", default=False,
)
GPP_EDOCS_EXECUTION_STALE_SECONDS = env.int(
    "GPP_EDOCS_EXECUTION_STALE_SECONDS", default=3600,
)
CELERY_BEAT_SCHEDULE = {
    "monitorar-envios-organograma-prodest": {
        "task": "carga_org_lot.monitorar_envios_organograma",
        "schedule": CARGA_ORG_LOT_MONITOR_INTERVAL_SECONDS,
    },
    "recuperar-coletas-mensais-edocs": {
        "task": "pub_institucional.recuperar_coletas_mensais_edocs",
        "schedule": GPP_EDOCS_RECOVERY_INTERVAL_SECONDS,
    },
}

CHANNEL_REDIS_URL = env(
    "CHANNEL_REDIS_URL",
    default="redis://127.0.0.1:6379/1",
)
CHANNEL_LAYERS = {
    "default": {
        "BACKEND": "channels_redis.core.RedisChannelLayer",
        "CONFIG": {"hosts": [CHANNEL_REDIS_URL]},
    }
}

# ─── Cache (Memcached) ──────────────────────────────────────────────────────────────
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.memcached.PyMemcacheCache",
        "LOCATION": env("MEMCACHED_LOCATION", default="127.0.0.1:11211"),
        "TIMEOUT": 300,
        "BINARY": True,
        "OPTIONS": {
            "no_delay": True,
        },
    }
}

# ─── Auth ──────────────────────────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ─── Internacionalização ───────────────────────────────────────────────────────────
LANGUAGE_CODE = "pt-br"
TIME_ZONE = "America/Sao_Paulo"
USE_I18N = True
USE_TZ = True

# ─── Static ───────────────────────────────────────────────────────────────────────────
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# ─── CORS ───────────────────────────────────────────────────────────────────────────
CORS_ALLOWED_ORIGINS = env.list("CORS_ALLOWED_ORIGINS", default=[])
CORS_ALLOW_CREDENTIALS = True  # obrigatório para cookie de sessão

# ─── Session ─────────────────────────────────────────────────────────────────────
SESSION_ENGINE = "django.contrib.sessions.backends.db"
# constante removida para criar cookies por aplicação.
# SESSION_COOKIE_NAME = "gpp_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 3600  # 1 hora
SESSION_SAVE_EVERY_REQUEST = True
# SESSION_COOKIE_SECURE — definido por ambiente (False em dev, True em prod)

# ─── CSRF ──────────────────────────────────────────────────────────────────────────────
CSRF_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_HTTPONLY = False  # Frontend precisa ler o csrftoken para enviar no header
CSRF_TRUSTED_ORIGINS = env.list(
    "CSRF_TRUSTED_ORIGINS", default=["http://localhost:3000"]
)
# CSRF_COOKIE_SECURE — definido por ambiente (False em dev, True em prod)

# ─── DRF ──────────────────────────────────────────────────────────────────────────────
LOGIN_THROTTLE_RATE = env("LOGIN_THROTTLE_RATE", default="5/min")
PUBLICACOES_PUBLIC_THROTTLE_RATE = env(
    "PUBLICACOES_PUBLIC_THROTTLE_RATE",
    default="60/min",
)
DRF_NUM_PROXIES = env.int("DRF_NUM_PROXIES", default=0)

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "apps.accounts.authentication.AppContextAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_THROTTLE_CLASSES": [
        "rest_framework.throttling.AnonRateThrottle",
        "rest_framework.throttling.UserRateThrottle",
    ],
    "DEFAULT_THROTTLE_RATES": {
        "anon": "20/min",
        "user": "200/min",
        "login": LOGIN_THROTTLE_RATE,
        "publicacoes_publicas": PUBLICACOES_PUBLIC_THROTTLE_RATE,
    },
    # Só confia em X-Forwarded-For quando a quantidade exata de proxies
    # institucionais for configurada. O default usa REMOTE_ADDR e evita spoof.
    "NUM_PROXIES": DRF_NUM_PROXIES,
    "DEFAULT_PAGINATION_CLASS": "common.pagination.StandardResultsSetPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_RENDERER_CLASSES": [
        "rest_framework.renderers.JSONRenderer",
    ],
    "EXCEPTION_HANDLER": "common.exceptions.gpp_exception_handler",
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

# ─── CSP relaxada para Swagger UI (development only) ─────────────────────────
# O base.py usa nonce-based CSP que bloqueia CDN externo.
# Em dev, liberamos cdn.jsdelivr.net para o Swagger UI funcionar.
CONTENT_SECURITY_POLICY = {
    "DIRECTIVES": {
        "default-src": ("'self'",),
        "script-src": ("'self'", "'unsafe-inline'", "cdn.jsdelivr.net"),
        "script-src-elem": ("'self'", "'unsafe-inline'", "cdn.jsdelivr.net"),
        "style-src": ("'self'", "'unsafe-inline'", "cdn.jsdelivr.net"),
        "style-src-elem": ("'self'", "'unsafe-inline'", "cdn.jsdelivr.net"),
        "img-src": ("'self'", "data:", "cdn.jsdelivr.net"),
        "font-src": ("'self'", "cdn.jsdelivr.net"),
        "worker-src": ("blob:",),
        "object-src": ("'none'",),
        "base-uri": ("'self'",),
        "frame-ancestors": ("'none'",),
    }
}

# ─── Swagger / OpenAPI (drf-spectacular) ──────────────────────────────────────
SPECTACULAR_SETTINGS = {
    "TITLE": "GPP Plataforma 2.0 — API",
    "DESCRIPTION": (
        "## Bem-vindo à API da Plataforma GPP 2.0\n\n"
        "Esta documentação descreve todos os endpoints da API REST da Plataforma GPP 2.0.\n\n"
        "---\n\n"
        "## 🔐 Como autenticar\n\n"
        "Todos os endpoints (exceto os da seção **0 - Autenticação**) exigem uma sessão ativa. "
        "Siga os passos abaixo antes de usar qualquer outro método:\n\n"
        "1. Localize a seção **0 - Autenticação** no menu\n"
        "2. Abra o endpoint **POST /api/accounts/login/**\n"
        "3. Clique em **Try it out**\n"
        "4. Preencha o body com suas credenciais:\n\n"
        "```json\n"
        "{\n"
        '  "identifier": "seu.usuario",\n'
        '  "password": "sua_senha",\n'
        '  "app_context": "PORTAL"\n'
        "}\n"
        "```\n\n"
        "5. Clique em **Execute**\n"
        "6. Aguarde o retorno **200 OK** — a sessão será criada automaticamente no browser\n"
        "7. A partir deste momento, todos os endpoints estarão disponíveis nesta aba\n\n"
        "> ⚠️ **Importante:** o login deve ser feito diretamente nesta página do Swagger. "
        "Sessões criadas externamente (Postman, scripts) não são compartilhadas com o browser.\n\n"
        "---\n\n"
        "## 🍪 Mecanismo de autenticação\n\n"
        "A API utiliza **AppContextAuthentication** com cookies HttpOnly por aplicação. "
        "O nome do cookie varia conforme o `app_context` usado no login: "
        "`gpp_session_PORTAL`, `gpp_session_CARGA_ORG_LOT`, "
        "`gpp_session_ACOES_PNGI` e `gpp_session_PUB_INSTITUCIONAL`. "
        "O browser envia o cookie correto automaticamente em todas as requisições desta aba.\n\n"
        "---\n\n"
        "## 📋 Estrutura dos módulos\n\n"
        "| Seção | Descrição |\n"
        "|---|---|\n"
        "| **0 - Autenticação** | Login, logout e resolução de usuário |\n"
        "| **1 - Usuários** | Perfis, roles, permissões e overrides |\n"
        "| **2 - Portal** | Dashboard e aplicações visíveis no portal |\n"
        "| **3 - Ações PNGI** | Ações, prazos, anotações e destaques |\n"
        "| **4 - Carga Org/Lot** | Carga de organogramas e loteamentos |\n"
        "| **5 - Utilitários** | Health check e logs de frontend |\n"
        "| **6 - Recursos Funcionais** | Capabilities e menus dinâmicos |\n"
        "| **7 - Publicações Institucionais** | Catálogo e coletas E-Docs |\n"
    ),
    "VERSION": "2.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    # Segurança: lista os três schemes — browser envia automaticamente o cookie ativo
    "SECURITY": [
        {"portalAuth": []},
        {"cargaOrgLotAuth": []},
        {"acoesPngiAuth": []},
        {"publicacoesAuth": []},
    ],
    "COMPONENTS": {
        "securitySchemes": {
            "portalAuth": {
                "type": "apiKey",
                "in": "cookie",
                "name": "gpp_session_PORTAL",
                "description": "Sessão criada com app_context=PORTAL",
            },
            "cargaOrgLotAuth": {
                "type": "apiKey",
                "in": "cookie",
                "name": "gpp_session_CARGA_ORG_LOT",
                "description": "Sessão criada com app_context=CARGA_ORG_LOT",
            },
            "acoesPngiAuth": {
                "type": "apiKey",
                "in": "cookie",
                "name": "gpp_session_ACOES_PNGI",
                "description": "Sessão criada com app_context=ACOES_PNGI",
            },
            "publicacoesAuth": {
                "type": "apiKey",
                "in": "cookie",
                "name": "gpp_session_PUB_INSTITUCIONAL",
                "description": (
                    "Sessão criada com app_context=PUB_INSTITUCIONAL"
                ),
            },
        },
    },
    "EXTENSIONS_INFO": {},
    "EXTENSIONS": [
        "apps.accounts.openapi.AppContextAuthenticationExtension",
    ],
    # ── Ordem das seções no Swagger UI ────────────────────────────────────────
    "TAGS": [
        {
            "name": "0 - Autenticação",
            "description": "Login, logout e sessão do usuário",
        },
        {"name": "1 - Usuários", "description": "Perfis, roles e permissões"},
        {"name": "2 - Portal", "description": "Dashboard e aplicações do portal"},
        {
            "name": "3 - Ações PNGI",
            "description": "Ações, prazos, anotações e destaques",
        },
        {
            "name": "4 - Carga Org/Lot",
            "description": "Carga de organogramas e loteamentos",
        },
        {"name": "5 - Utilitários", "description": "Health check e logs de frontend"},
        {
            "name": "6 - Recursos Funcionais",
            "description": "Capabilities e navegação funcional por aplicação",
        },
        {
            "name": "7 - Publicações Institucionais",
            "description": "Catálogo, coletas, divergências e auditoria E-Docs",
        },
    ],
    # Filtra paths que não devem aparecer na documentação
    "PREPROCESSING_HOOKS": [
        "drf_spectacular.hooks.preprocess_exclude_path_format",
    ],
    # Melhora a aparência no Swagger UI + corrige CSRF para SessionAuthentication
    "SWAGGER_UI_SETTINGS": {
        "persistAuthorization": True,
        "displayOperationId": False,
        "tagsSorter": "alpha",
        "operationsSorter": "alpha",
        "withCredentials": True,  # envia cookies automaticamente no Try it out
        "csrfCookieName": "csrftoken",  # nome do cookie CSRF padrão do Django
        "csrfHeaderName": "X-CSRFToken",  # header que o DRF valida
    },
}


# ─── Security Headers ───────────────────────────────────────────────────────────
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# ─── Application Domain Map ────────────────────────────────────────────────────────
APPLICATION_DOMAIN_MAP = {
    "pngi.api.gov.br": "acoes_pngi",
    "carga.api.gov.br": "carga_org_lot",
    "portal.api.gov.br": "portal",
}

# ─── Rotas isentas de autenticação ────────────────────────────────────────────────────
# Prefixos: qualquer path que COMECE com estes valores é liberado pelo
# AuthorizationMiddleware sem checagem de autenticação/roles.
AUTHORIZATION_EXEMPT_PATHS = [
    "/interno/iam/v1/decisoes-acoes/",  # M2M na propria view
    "/interno/iam/v1/decisoes-atividade-publicacoes/",  # M2M na própria view
    "/interno/iam/v1/decisoes-atividade/",  # M2M na própria view
    "/interno/iam/v1/decisoes-publicacoes/",  # M2M na própria view
    "/interno/iam/v1/decisoes/",  # autenticação M2M feita na própria view
    "/api/accounts/login/",  # login via sessão
    "/api/accounts/logout/",  # logout (IsAuthenticated no DRF, mas sem roles)
    "/api/accounts/auth/",  # AplicacaoPublicaViewSet (AllowAny) — seletor de login
    "/admin/",
    "/admin",
    "/api/health/",
    "/api/ready/",
    "/api/public/v1/publicacoes-institucionais/",
    "/__debug__/",
    "/api/schema/",  # ← schema JSON
    "/api/docs/",  # ← Swagger UI
    "/api/redoc/",  # ← ReDoc UI
]

# Endpoints públicos que não devem resolver sessão, aplicação ou roles. A lista
# é deliberadamente mais restrita que AUTHORIZATION_EXEMPT_PATHS.
PUBLIC_ANONYMOUS_PATHS = [
    "/interno/iam/v1/decisoes-acoes/",  # sem cookie do navegador
    "/interno/iam/v1/decisoes-atividade-publicacoes/",  # sem cookie do navegador
    "/interno/iam/v1/decisoes-atividade/",  # sem cookie do navegador
    "/interno/iam/v1/decisoes-publicacoes/",  # não resolver cookie do navegador
    "/interno/iam/v1/decisoes/",  # não resolver cookie do navegador neste endpoint
    "/api/health/",  # vivacidade: não depende do cadastro de aplicações/IAM
    "/api/ready/",  # prontidão local: sem sessão ou decisão IAM
    "/api/public/v1/publicacoes-institucionais/",
]

# ─── Rotas autenticadas sem exigência de role de aplicação ────────────────────────
# Prefixos: qualquer path que COMECE com estes valores é liberado pelo
# AuthorizationMiddleware após confirmação de autenticação, SEM checar user_roles.
# Use para endpoints transversais que qualquer usuário logado pode acessar,
# independente de ter role em alguma aplicação específica.
AUTHORIZATION_AUTHENTICATED_ONLY_PATHS = [
    "/api/core/frontendlog/",  # log de erros do frontend — qualquer usuário autenticado
]

# Journal independente de negativas HTTP. Adesão explícita por app/perfil;
# nenhum diretório é provisionado nem escritor iniciado com o mapa vazio.
# Contrato: docs/SHARED/BACKEND_JORNAL_LOCAL.md. Não confundir com LOGGING.
GPP_JORNAL_LOCAL_APLICACOES = {}

# ─── Logging de Segurança ──────────────────────────────────────────────────────────
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "security": {
            "format": "{asctime} [{levelname}] {name} | {message}",
            "style": "{",
        },
        "verbose": {
            "format": "{asctime} [{levelname}] {name}:{lineno} | {message}",
            "style": "{",
        },
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "formatter": "verbose",
        },
        "security_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(BASE_DIR / "logs" / "security.log"),
            "maxBytes": 10 * 1024 * 1024,
            "backupCount": 30,
            "formatter": "security",
        },
        "frontend_log_file": {
            "class": "logging.handlers.RotatingFileHandler",
            "filename": str(BASE_DIR / "logs" / "frontend.log"),
            "maxBytes": 10 * 1024 * 1024,
            "backupCount": 30,
            "formatter": "security",
        },
    },
    "loggers": {
        "gpp.security": {
            "handlers": ["security_file", "console"],
            "level": "INFO",
            "propagate": True,
        },
        "gpp.frontend_log": {
            "handlers": ["frontend_log_file", "console"],  # ← handler próprio
            "level": "INFO",
            "propagate": False,  # ← não propaga para o root — evita duplicação
        },
        "django": {
            "handlers": ["console"],
            "level": "INFO",
        },
    },
}
