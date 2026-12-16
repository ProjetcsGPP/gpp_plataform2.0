"""
AuthorizationMiddleware

Responsabilidade:
  Última camada de segurança antes de chegar na view.
  Bloqueia requests de usuários sem autenticação ou sem role
  para a aplicação atual.

Depende de:
  - request.user          (SessionAuthentication via Django AuthenticationMiddleware)
  - request.user_roles    (RoleContextMiddleware)
  - request.is_portal_admin (RoleContextMiddleware)
  - request.app_context   (AppContextMiddleware de apps.accounts)

Regras:
  1. Rotas isentas (AUTHORIZATION_EXEMPT_PATHS) → passa sempre
  2. PORTAL_ADMIN → passa sempre
  3. Rotas autenticadas sem role (AUTHORIZATION_AUTHENTICATED_ONLY_PATHS)
     → exige apenas autenticação, não exige role de aplicação
  4. Usuário não autenticado → 401
  5. Usuário sem nenhuma role para a app atual → 403
  6. Path bate com AUTHORIZATION_REQUIRED_ROLES e usuário não tem
     nenhuma das roles requeridas → 403 permission_denied

FIX: EXEMPT_PATHS, AUTHENTICATED_ONLY_PATHS e REQUIRED_ROLES_MAP são lidos
     de settings a cada request (via `django.conf.settings`) em vez de no
     __init__ (load time). Isso garante que @override_settings nos testes
     funcione corretamente sem precisar de workarounds ou recriação do middleware.
"""
from django.conf import settings
from django.contrib.auth.models import AnonymousUser
from django.http import JsonResponse

from common.services.rastreabilidade_acesso import registrar_tentativa_pre_drf
from config.iam_boundary import aplicacao_http_auditoria, dominio_http_iam_remoto


class AuthorizationMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    @staticmethod
    def process_view(request, view_func, _view_args, _view_kwargs):
        """Impede que uma rota de domínio escape do guard remoto."""
        dominio = dominio_http_iam_remoto(request.path)
        if not dominio:
            return None
        classe = getattr(view_func, "cls", None)
        if classe is not None and any(
            getattr(permissao, "protege_identidade_iam_remota", False)
            for permissao in getattr(classe, "permission_classes", ())
        ):
            return None
        return AuthorizationMiddleware._negar(
            request, motivo="DOMINIO_IAM_VIEW_SEM_GUARD",
            status=503,
            code="servico_iam_indisponivel",
            detail="Serviço de autorização temporariamente indisponível.",
        )

    def __call__(self, request):
        # Carga remota é decidida no guard DRF; process_view exige sua presença.
        # Rotas públicas/isentas também não são bloqueadas nesta camada.
        # Lido de settings a cada request para suportar @override_settings nos testes
        if (
            dominio_http_iam_remoto(request.path)
            or self._is_exempt(request.path)
            or getattr(request, "is_portal_admin", False)
        ):
            return self.get_response(request)

        # Usuário não autenticado
        if not request.user or isinstance(request.user, AnonymousUser):
            return self._negar(
                request, motivo="AUTENTICACAO_OBRIGATORIA",
                status=401,
                code="not_authenticated",
                detail="Autenticação necessária.",
            )

        # Rotas autenticadas sem exigência de role de app
        # Ex: /api/core/frontendlog/ — qualquer usuário logado pode gravar logs do frontend
        if self._is_authenticated_only(request.path):
            return self.get_response(request)

        # Usuário autenticado mas sem role para esta aplicação
        user_roles = getattr(request, "user_roles", [])
        if not user_roles:
            app_context = self._resolve_app_context(request)
            return self._negar(
                request, motivo="PERFIL_AUSENTE", usuario_id=request.user.id,
                status=403,
                code="permission_denied",
                detail=(
                    f"Você não possui perfil de acesso para a aplicação '{app_context}'. "
                    "Entre em contato com o administrador."
                ),
            )

        # Verifica restrição de roles por path pattern (AUTHORIZATION_REQUIRED_ROLES)
        required_roles = self._get_required_roles(request.path)
        if required_roles:
            user_role_codes = {ur.role.codigoperfil for ur in user_roles}
            if not user_role_codes.intersection(set(required_roles)):
                app_context = self._resolve_app_context(request)
                return self._negar(
                    request, motivo="PERFIL_OBRIGATORIO", usuario_id=request.user.id,
                    status=403,
                    code="permission_denied",
                    detail=(
                        f"Você não possui o perfil necessário para acessar este recurso. "
                        f"Perfis requeridos: {', '.join(required_roles)}."
                    ),
                )

        return self.get_response(request)

    @staticmethod
    def _is_exempt(path):
        """
        Verifica se o path está isento de autenticação.
        Lido de settings a cada chamada para respeitar @override_settings nos testes.
        """
        exempt_paths = getattr(
            settings,
            "AUTHORIZATION_EXEMPT_PATHS",
            ["/api/accounts/login/", "/api/accounts/logout/", "/admin/", "/api/health/"],
        )
        return any(path.startswith(p) for p in exempt_paths)

    @staticmethod
    def _is_authenticated_only(path):
        """
        Verifica se o path exige apenas autenticação, sem necessidade de role de app.
        Usado para endpoints transversais como o log de erros do frontend.
        Lido de settings a cada chamada para respeitar @override_settings nos testes.
        """
        authenticated_only_paths = getattr(
            settings,
            "AUTHORIZATION_AUTHENTICATED_ONLY_PATHS",
            [],
        )
        return any(path.startswith(p) for p in authenticated_only_paths)

    @staticmethod
    def _get_required_roles(path):
        """
        Retorna a lista de roles requeridas para o path, ou None se não há restrição.
        Lido de settings a cada chamada para respeitar @override_settings nos testes.
        """
        required_roles_map = getattr(settings, "AUTHORIZATION_REQUIRED_ROLES", {})
        for pattern, roles in required_roles_map.items():
            if path.startswith(pattern):
                return roles
        return None

    @staticmethod
    def _resolve_app_context(request):
        """
        Resolve o código da aplicação atual para uso em logs e mensagens de erro.
        Usa request.app_context (Fase-0) com fallback para request.application.
        """
        app_context = getattr(request, "app_context", None)
        if not app_context:
            application = getattr(request, "application", None)
            app_context = application.codigointerno if application else "unknown"
        return app_context

    @staticmethod
    def _negar(request, *, status, code, detail, motivo, usuario_id=None):
        registrar_tentativa_pre_drf(
            request, aplicacao=aplicacao_http_auditoria(request.path), status=status,
            resultado={401: "SESSAO_INVALIDA", 403: "ACESSO_NEGADO", 503: "IAM_INDISPONIVEL"}[status],
            etapa="AuthorizationMiddleware", motivo=motivo, usuario_id=usuario_id,
        )
        return AuthorizationMiddleware._json_response(status, code, detail)

    @staticmethod
    def _json_response(status, code, detail):
        return JsonResponse(
            {
                "success": False,
                "status_code": status,
                "errors": {"code": code, "detail": detail},
            },
            status=status,
        )
