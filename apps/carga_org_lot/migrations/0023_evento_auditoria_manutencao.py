"""Trilha local sem FK; não remove nem reconstrói históricos existentes."""

from django.db import migrations, models
from django.db.migrations.exceptions import IrreversibleError


def proteger_trilha_na_reversao(apps, schema_editor):
    """Retorno de binário conserva tabela aditiva; não apagar eventos por migrate."""
    evento = apps.get_model("carga_org_lot", "EventoAuditoriaManutencao")
    if evento.objects.using(schema_editor.connection.alias).exists():
        raise IrreversibleError("A trilha contém eventos; preserve a tabela ao retornar o binário.")


class Migration(migrations.Migration):
    dependencies = [("carga_org_lot", "0022_patriarca_exclusao_logica")]

    operations = [
        migrations.CreateModel(
            name="EventoAuditoriaManutencao",
            fields=[
                ("criado_por_id", models.IntegerField(
                    blank=True, editable=False, null=True,
                    help_text="ID lógico do usuário que criou o registro.",
                )),
                ("criado_por_nome", models.CharField(
                    blank=True, default="", editable=False, max_length=200,
                    help_text="Nome do usuário preservado no momento da criação.",
                )),
                ("atualizado_por_id", models.IntegerField(
                    blank=True, editable=False, null=True,
                    help_text="ID lógico do usuário que alterou o registro.",
                )),
                ("atualizado_por_nome", models.CharField(
                    blank=True, default="", editable=False, max_length=200,
                    help_text="Nome do usuário preservado na última alteração.",
                )),
                ("criado_em", models.DateTimeField(auto_now_add=True)),
                ("atualizado_em", models.DateTimeField(auto_now=True)),
                ("id", models.BigAutoField(primary_key=True, serialize=False)),
                ("recurso", models.CharField(max_length=64)),
                ("identificador", models.CharField(max_length=64)),
                ("acao", models.CharField(max_length=32)),
                ("antes", models.JSONField(null=True)),
                ("depois", models.JSONField(null=True)),
                ("campos_alterados", models.JSONField(default=list)),
                ("correlacao", models.CharField(db_index=True, max_length=64)),
            ],
            options={
                "db_table": '"carga_org_lot"."evento_auditoria_manutencao"',
                "ordering": ["criado_em", "id"],
                "base_manager_name": "objects",
                "default_manager_name": "objects",
                "default_permissions": ("view",),
                "indexes": [models.Index(fields=["recurso", "identificador", "criado_em"],
                                         name="ix_carga_auditoria_objeto")],
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, reverse_code=proteger_trilha_na_reversao),
    ]
