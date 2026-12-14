"""Evidência independente das manutenções de visões editoriais."""

from django.core.exceptions import ValidationError
from django.db import models

from common.models import ModeloAuditavel


class ConsultaAuditoriaVisaoPublicacao(models.QuerySet):
    """Somente inserções; SQL privilegiado permanece fora destas guardas."""

    def update(self, **kwargs):
        raise ValidationError("A auditoria da visão não pode ser alterada.")

    def delete(self):
        raise ValidationError("A auditoria da visão não pode ser excluída.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("A auditoria da visão não pode ser alterada.")

    def bulk_create(self, objs, **kwargs):
        if kwargs.get("update_conflicts") or kwargs.get("ignore_conflicts"):
            raise ValidationError("Conflitos de auditoria não podem ser sobrescritos ou ignorados.")
        return super().bulk_create(objs, **kwargs)


class EventoAuditoriaVisaoPublicacao(ModeloAuditavel):
    """Sem FK: conserva configuração, ator e vínculos removidos na revisão."""

    objects = ConsultaAuditoriaVisaoPublicacao.as_manager()
    configuracao_id = models.UUIDField()
    acao = models.CharField(max_length=12)
    versao_anterior = models.PositiveIntegerField(null=True, blank=True)
    versao_nova = models.PositiveIntegerField()
    antes = models.JSONField(null=True, blank=True)
    depois = models.JSONField()
    campos_alterados = models.JSONField(default=list)
    patriarcas_incluidos = models.JSONField(default=list)
    patriarcas_removidos = models.JSONField(default=list)
    origem = models.CharField(max_length=32)
    correlacao = models.CharField(max_length=64)

    def save(self, *args, **kwargs):
        if not self._state.adding or kwargs.get("force_update"):
            raise ValidationError("A auditoria da visão não pode ser alterada.")
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):
        raise ValidationError("A auditoria da visão não pode ser excluída.")

    class Meta:
        db_table = '"publicacoes"."evento_auditoria_visao_publicacao"'
        ordering = ("criado_em", "id")
        default_permissions = ("view",)
        base_manager_name = "objects"
        default_manager_name = "objects"
        constraints = [models.UniqueConstraint(
            fields=("configuracao_id", "versao_nova"), name="uq_auditoria_visao_versao",
        )]
        indexes = [models.Index(
            fields=("configuracao_id", "criado_em"), name="ix_auditoria_visao_criada",
        )]
