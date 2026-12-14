from django.contrib import admin
from django.contrib.auth import get_user_model
from django.contrib.auth.admin import UserAdmin

from .models import (
    AccountsSession,
    Aplicacao,
    Attribute,
    Capability,
    ClassificacaoUsuario,
    EventoAuditoriaUsuario,
    Menu,
    Role,
    RoleCapability,
    StatusUsuario,
    TipoUsuario,
    UserPermissionOverride,
    UserProfile,
    UserRole,
)
from .services.exclusao_usuario import excluir_usuario, excluir_usuarios


class UsuarioAdmin(UserAdmin):
    """Conserva o formulário existente e substitui apenas a exclusão física."""

    list_filter = (*UserAdmin.list_filter, "profile__excluido")

    def get_readonly_fields(self, request, obj=None):
        campos = super().get_readonly_fields(request, obj)
        if obj is not None and UserProfile.objects.filter(user_id=obj.pk, excluido=True).exists():
            return (*campos, "is_active")
        return campos

    def delete_model(self, request, obj):
        excluir_usuario(usuario_id=obj.pk, ator=request.user, origem="ADMIN_USUARIO")

    def delete_queryset(self, request, queryset):
        excluir_usuarios(usuarios_ids=list(queryset.values_list("pk", flat=True)),
                         ator=request.user, origem="ADMIN_USUARIO")

    def get_deleted_objects(self, objs, request):
        # A confirmação não deve anunciar remoção de relações ou exigir
        # permissões de delete dos objetos que serão integralmente preservados.
        objetos = list(objs)
        return ([str(objeto) for objeto in objetos],
                {self.opts.verbose_name_plural: len(objetos)}, set(), [])

    def get_actions(self, request):
        acoes = super().get_actions(request)
        if "delete_selected" in acoes:
            funcao, nome, _ = acoes["delete_selected"]
            acoes["delete_selected"] = (funcao, nome, "Excluir logicamente usuários selecionados")
        return acoes


admin.site.unregister(get_user_model())
admin.site.register(get_user_model(), UsuarioAdmin)

# =====================
# TABELAS AUXILIARES
# =====================


@admin.register(StatusUsuario)
class StatusUsuarioAdmin(admin.ModelAdmin):
    list_display = ("idstatususuario", "strdescricao")
    search_fields = ("strdescricao",)
    ordering = ("idstatususuario",)


@admin.register(TipoUsuario)
class TipoUsuarioAdmin(admin.ModelAdmin):
    list_display = ("idtipousuario", "strdescricao")
    search_fields = ("strdescricao",)
    ordering = ("idtipousuario",)


@admin.register(ClassificacaoUsuario)
class ClassificacaoUsuarioAdmin(admin.ModelAdmin):
    list_display = ("idclassificacaousuario", "strdescricao")
    search_fields = ("strdescricao",)
    ordering = ("idclassificacaousuario",)


@admin.register(Aplicacao)
class AplicacaoAdmin(admin.ModelAdmin):
    list_display = ("codigointerno", "nomeaplicacao", "base_url", "isshowinportal")
    list_filter = ("isshowinportal",)
    search_fields = ("codigointerno", "nomeaplicacao")
    ordering = ("codigointerno",)


# =====================
# USER PROFILE
# =====================


@admin.register(UserProfile)
class UserProfileAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "name",
        "status_usuario",
        "tipo_usuario",
        "classificacao_usuario",
        "orgao",
        "excluido",
        "data_exclusao",
    )
    list_filter = ("status_usuario", "tipo_usuario", "classificacao_usuario", "excluido")
    search_fields = ("user__username", "user__email", "name", "orgao")
    readonly_fields = (
        "datacriacao",
        "data_alteracao",
        "idusuariocriacao",
        "idusuarioalteracao",
        "excluido", "data_exclusao", "excluido_por_id", "excluido_por_nome",
    )
    fieldsets = (
        (
            "Identificação",
            {
                "fields": ("user", "name", "orgao"),
            },
        ),
        (
            "Classificações",
            {
                "fields": ("status_usuario", "tipo_usuario", "classificacao_usuario"),
            },
        ),
        (
            "Auditoria",
            {
                "classes": ("collapse",),
                "fields": (
                    "idusuariocriacao",
                    "idusuarioalteracao",
                    "datacriacao",
                    "data_alteracao",
                    "excluido", "data_exclusao", "excluido_por_id", "excluido_por_nome",
                ),
            },
        ),
    )

    def has_delete_permission(self, request, obj=None):
        # Excluir apenas o perfil também destruiria dados da identidade.
        # A manutenção da conta é feita pelo Admin de Usuários, com auditoria.
        return False


@admin.register(EventoAuditoriaUsuario)
class EventoAuditoriaUsuarioAdmin(admin.ModelAdmin):
    list_display = ("id", "usuario_id", "acao", "criado_em", "criado_por_id", "origem")
    list_filter = ("acao", "origem")
    search_fields = ("usuario_id", "criado_por_nome", "correlacao")
    readonly_fields = tuple(campo.name for campo in EventoAuditoriaUsuario._meta.fields)

    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False


# =====================
# RBAC
# =====================


@admin.register(Role)
class RoleAdmin(admin.ModelAdmin):
    list_display = ("codigoperfil", "nomeperfil", "aplicacao", "group")
    list_filter = ("aplicacao",)
    search_fields = ("codigoperfil", "nomeperfil")
    ordering = ("aplicacao", "codigoperfil")
    readonly_fields = ("group",)
    fieldsets = (
        (
            None,
            {
                "fields": ("aplicacao", "codigoperfil", "nomeperfil"),
            },
        ),
        (
            "Grupo Django (gerado automaticamente)",
            {
                "classes": ("collapse",),
                "description": (
                    "O auth.Group é criado automaticamente via signal ao salvar uma Role "
                    "sem group definido. Gerencie as permissões do grupo diretamente no "
                    "admin de Grupos do Django."
                ),
                "fields": ("group",),
            },
        ),
    )

    def get_readonly_fields(self, request, obj=None):
        if obj:
            return self.readonly_fields
        return ()


@admin.register(UserRole)
class UserRoleAdmin(admin.ModelAdmin):
    list_display = ("user", "aplicacao", "role", "get_group")
    list_filter = ("aplicacao", "role__aplicacao")
    search_fields = ("user__username", "user__email", "role__codigoperfil")
    ordering = ("user__username", "aplicacao")

    @admin.display(description="Grupo Django (auth.Group)")
    def get_group(self, obj):
        return obj.role.group if obj.role else "-"


# =====================
# RECURSOS FUNCIONAIS
# =====================


@admin.register(Capability)
class CapabilityAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "nome",
        "aplicacao",
        "ativo",
    )
    list_filter = (
        "aplicacao",
        "ativo",
    )
    search_fields = (
        "codigo",
        "nome",
        "descricao",
    )
    ordering = (
        "aplicacao",
        "codigo",
    )


@admin.register(RoleCapability)
class RoleCapabilityAdmin(admin.ModelAdmin):
    list_display = (
        "aplicacao",
        "role",
        "capability",
    )
    list_filter = (
        "aplicacao",
        "role__aplicacao",
        "capability__aplicacao",
    )
    search_fields = (
        "role__codigoperfil",
        "role__nomeperfil",
        "capability__codigo",
        "capability__nome",
    )
    ordering = (
        "aplicacao",
        "role__codigoperfil",
        "capability__codigo",
    )


@admin.register(Menu)
class MenuAdmin(admin.ModelAdmin):
    list_display = (
        "codigo",
        "nome",
        "aplicacao",
        "parent",
        "capability",
        "ordem",
        "ativo",
    )
    list_filter = (
        "aplicacao",
        "ativo",
    )
    search_fields = (
        "codigo",
        "nome",
        "descricao",
        "rota",
    )
    ordering = (
        "aplicacao",
        "parent_id",
        "ordem",
        "codigo",
    )


# =====================
# ABAC — Atributos
# =====================


@admin.register(Attribute)
class AttributeAdmin(admin.ModelAdmin):
    list_display = ("user", "aplicacao", "key", "value")
    list_filter = ("aplicacao",)
    search_fields = ("user__username", "key", "value")
    ordering = ("user__username", "aplicacao", "key")


# =====================
# SESSION (sessão Django)
# =====================


@admin.register(AccountsSession)
class AccountsSessionAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "session_key_short",
        "app_context",
        "ip_address",
        "created_at",
        "expires_at",
        "revoked",
    )
    list_filter = ("revoked", "app_context")
    search_fields = ("user__username", "session_key", "ip_address", "app_context")
    readonly_fields = (
        "user",
        "session_key",
        "app_context",
        "created_at",
        "expires_at",
        "ip_address",
        "user_agent",
        "revoked_at",
    )
    ordering = ("-created_at",)
    actions = ["revoke_sessions"]

    @admin.display(description="Session Key")
    def session_key_short(self, obj):
        return f"{obj.session_key[:12]}..."

    @admin.action(description="Revogar sessões selecionadas")
    def revoke_sessions(self, request, queryset):
        from django.utils import timezone

        updated = queryset.filter(revoked=False).update(
            revoked=True,
            revoked_at=timezone.now(),
        )
        self.message_user(request, f"{updated} sessão(ões) revogada(s) com sucesso.")


# =====================
# PERMISSION OVERRIDES (Fase 3)
# =====================


@admin.register(UserPermissionOverride)
class UserPermissionOverrideAdmin(admin.ModelAdmin):
    list_display = (
        "user",
        "permission",
        "mode",
        "source",
        "created_by",
        "created_at",
        "updated_at",
    )
    list_filter = ("mode",)
    search_fields = (
        "user__username",
        "user__email",
        "permission__codename",
        "permission__content_type__app_label",
        "source",
    )
    ordering = ("user__username", "permission__codename", "mode")
    readonly_fields = ("created_at", "updated_at", "created_by", "updated_by")
    fieldsets = (
        (
            "Override",
            {
                "fields": ("user", "permission", "mode"),
            },
        ),
        (
            "Contexto",
            {
                "fields": ("source", "reason"),
            },
        ),
        (
            "Auditoria",
            {
                "classes": ("collapse",),
                "fields": ("created_by", "updated_by", "created_at", "updated_at"),
            },
        ),
    )

    def save_model(self, request, obj, form, change):
        if not change:
            obj.created_by = request.user
        obj.updated_by = request.user
        super().save_model(request, obj, form, change)
