"""Trilha independente das visões; reversão não apaga eventos existentes."""

from django.db import migrations, models


def impedir_reversao_com_eventos(apps, schema_editor):
    eventos = apps.get_model("pub_institucional", "EventoAuditoriaVisaoPublicacao")
    if eventos.objects.using(schema_editor.connection.alias).exists():
        raise RuntimeError("Reversão bloqueada: preservar a auditoria das visões de publicação.")


class Migration(migrations.Migration):
    dependencies = [("pub_institucional", "0017_evento_despacho_coleta_edocs")]

    operations = [
        migrations.CreateModel(
            name="EventoAuditoriaVisaoPublicacao",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("criado_por_id", models.IntegerField(
                    blank=True, editable=False, null=True, help_text="ID lógico do usuário que criou o registro.")),
                ("criado_por_nome", models.CharField(
                    blank=True, default="", editable=False, max_length=200,
                    help_text="Nome do usuário preservado no momento da criação.")),
                ("atualizado_por_id", models.IntegerField(
                    blank=True, editable=False, null=True, help_text="ID lógico do usuário que alterou o registro.")),
                ("atualizado_por_nome", models.CharField(
                    blank=True, default="", editable=False, max_length=200,
                    help_text="Nome do usuário preservado na última alteração.")),
                ("criado_em", models.DateTimeField(auto_now_add=True)),
                ("atualizado_em", models.DateTimeField(auto_now=True)),
                ("configuracao_id", models.UUIDField()),
                ("acao", models.CharField(max_length=12)),
                ("versao_anterior", models.PositiveIntegerField(blank=True, null=True)),
                ("versao_nova", models.PositiveIntegerField()),
                ("antes", models.JSONField(blank=True, null=True)),
                ("depois", models.JSONField()),
                ("campos_alterados", models.JSONField(default=list)),
                ("patriarcas_incluidos", models.JSONField(default=list)),
                ("patriarcas_removidos", models.JSONField(default=list)),
                ("origem", models.CharField(max_length=32)),
                ("correlacao", models.CharField(max_length=64)),
            ],
            options={
                "db_table": '"publicacoes"."evento_auditoria_visao_publicacao"',
                "ordering": ("criado_em", "id"), "default_permissions": ("view",),
                "base_manager_name": "objects", "default_manager_name": "objects",
                "indexes": [models.Index(fields=["configuracao_id", "criado_em"],
                                         name="ix_auditoria_visao_criada")],
                "constraints": [models.UniqueConstraint(fields=("configuracao_id", "versao_nova"),
                                                        name="uq_auditoria_visao_versao")],
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, reverse_code=impedir_reversao_com_eventos),
    ]
