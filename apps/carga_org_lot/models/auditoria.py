"""Trilha de manutenção independente dos objetos auxiliares de Carga."""

from django.core.exceptions import ValidationError
from django.db import models

from common.models import ModeloAuditavel


class ConsultaEventosManutencao(models.QuerySet):
    """A API ORM suportada permite somente acrescentar eventos."""

    def update(self, **kwargs):
        raise ValidationError("Eventos de auditoria não podem ser alterados.")

    def delete(self):
        raise ValidationError("Eventos de auditoria não podem ser excluídos.")

    def bulk_update(self, objs, fields, batch_size=None):
        raise ValidationError("Eventos de auditoria não podem ser alterados.")

    def bulk_create(self, objs, **kwargs):
        if kwargs.get("update_conflicts") or kwargs.get("ignore_conflicts"):
            raise ValidationError("Conflitos de auditoria não podem ser sobrescritos ou ignorados.")
        return super().bulk_create(objs, **kwargs)


class EventoAuditoriaManutencao(ModeloAuditavel):
    """Sem FK: exclusão do objeto/patriarca não apaga a evidência.

    A proteção ORM não substitui grants/backup nem impede SQL privilegiado;
    esses controles pertencem ao gate operacional de banco.
    """

    objects = ConsultaEventosManutencao.as_manager()

    id = models.BigAutoField(primary_key=True)
    recurso = models.CharField(max_length=64)
    identificador = models.CharField(max_length=64)
    acao = models.CharField(max_length=32)
    antes = models.JSONField(null=True)
    depois = models.JSONField(null=True)
    campos_alterados = models.JSONField(default=list)
    correlacao = models.CharField(max_length=64, db_index=True)

    def save(self, *args, **kwargs):
        if not self._state.adding or kwargs.get("force_update"):
            raise ValidationError("Eventos de auditoria não podem ser alterados.")
        # Mesmo uma instância nova com PK informada nunca pode virar UPDATE.
        kwargs["force_insert"] = True
        return super().save(*args, **kwargs)

    def delete(self, using=None, keep_parents=False):
        raise ValidationError("Eventos de auditoria não podem ser excluídos.")

    class Meta:
        db_table = '"carga_org_lot"."evento_auditoria_manutencao"'
        ordering = ["criado_em", "id"]
        base_manager_name = "objects"
        default_manager_name = "objects"
        default_permissions = ("view",)
        indexes = [models.Index(fields=["recurso", "identificador", "criado_em"], name="ix_carga_auditoria_objeto")]
