"""Exclusão lógica auditada: conserva identidade, relações e evidências do IAM."""

import logging
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone

from apps.accounts.authz_versioning import bump_authz_version
from apps.accounts.models import AccountsSession, EventoAuditoriaUsuario, UserProfile

logger = logging.getLogger("gpp.security")


def _estado(usuario, perfil):
    return {
        "usuario_id": usuario.pk, "is_active": usuario.is_active,
        "excluido": perfil.excluido,
        "data_exclusao": perfil.data_exclusao.isoformat() if perfil.data_exclusao else None,
        "excluido_por_id": perfil.excluido_por_id,
        "excluido_por_nome": perfil.excluido_por_nome,
    }


def _apos_exclusao(usuario_id, evento_id, correlacao):
    # Reutiliza a invalidação vigente. Segurança não depende do cache:
    # is_active e AccountsSession.revoked já foram confirmados no banco.
    from apps.accounts.signals import _bump_user_version

    try:
        _bump_user_version(usuario_id)
    except Exception:  # Falha pós-commit não pode alegar rollback da exclusão.
        logger.warning("IAM_EXCLUSAO_CACHE_INDISPONIVEL usuario_id=%s", usuario_id)
    logger.info("IAM_USUARIO_EXCLUIDO usuario_id=%s evento_id=%s correlacao=%s",
                usuario_id, evento_id, correlacao)


@transaction.atomic
def excluir_usuarios(*, usuarios_ids, ator, origem="SERVICO"):
    """Operação global, autorizada por auth.delete_user; idempotente por usuário.

    Sem exclusão física de contas, perfis, roles, overrides ou sessões.
    Os registros de sessões são revogados e permanecem como evidência.
    """
    if origem not in {"SERVICO", "ADMIN_USUARIO", "ADMIN_PERFIL"}:
        raise ValueError("Origem de exclusão inválida.")
    if not getattr(ator, "pk", None) or not getattr(ator, "is_authenticated", False):
        raise PermissionDenied("Exclusão de usuário requer autor autenticado.")
    ids = set(usuarios_ids)
    usuarios = {usuario.pk: usuario for usuario in get_user_model().objects.filter(
        pk__in=ids | {ator.pk},
    ).order_by("pk").select_for_update()}
    autor = usuarios.get(ator.pk)
    if autor is None or not autor.is_active or not autor.has_perm("auth.delete_user"):
        logger.warning("IAM_EXCLUSAO_NEGADA ator_id=%s", ator.pk)
        raise PermissionDenied("Sem permissão global para excluir usuários.")
    if ids - usuarios.keys():
        raise get_user_model().DoesNotExist("Usuário não encontrado.")
    nome_autor = (autor.get_full_name().strip() or autor.get_username())[:200]
    correlacao = uuid4()
    perfis = []
    for usuario_id in sorted(ids):
        usuario = usuarios[usuario_id]
        perfil, _ = UserProfile.objects.get_or_create(user_id=usuario.pk)
        if perfil.excluido:
            perfis.append(perfil)
            continue
        antes = _estado(usuario, perfil)
        agora = timezone.now()
        perfil.excluido = True
        perfil.data_exclusao = agora
        perfil.excluido_por_id = autor.pk
        perfil.excluido_por_nome = nome_autor
        perfil.idusuarioalteracao = autor
        perfil._exclusao_logica_autorizada = True  # pylint: disable=protected-access
        try:
            perfil.save(update_fields=["excluido", "data_exclusao", "excluido_por_id",
                                       "excluido_por_nome", "idusuarioalteracao", "data_alteracao"])
        finally:
            del perfil._exclusao_logica_autorizada  # pylint: disable=protected-access
        usuario.is_active = False
        usuario.save(update_fields=["is_active"])
        revogadas = AccountsSession.objects.filter(user_id=usuario.pk, revoked=False).update(
            revoked=True, revoked_at=agora,
        )
        evento = EventoAuditoriaUsuario.objects.create(
            usuario_id=usuario.pk, origem=origem, antes=antes, depois=_estado(usuario, perfil),
            sessoes_revogadas=revogadas, correlacao=correlacao,
            criado_por_id=autor.pk, criado_por_nome=nome_autor,
            atualizado_por_id=autor.pk, atualizado_por_nome=nome_autor,
        )
        bump_authz_version(usuario.pk)
        # Capturar por valor em cada item do lote e fornecer __qualname__ ao
        # Django; partial falha ao relatar exceções de callbacks robustos.
        transaction.on_commit(
            lambda usuario_id=usuario.pk, evento_id=evento.pk, identificador=correlacao:
            _apos_exclusao(usuario_id, evento_id, identificador),
            robust=True,
        )
        perfis.append(perfil)
    return perfis


def excluir_usuario(*, usuario_id, ator, origem="SERVICO"):
    return excluir_usuarios(usuarios_ids=[usuario_id], ator=ator, origem=origem)[0]
