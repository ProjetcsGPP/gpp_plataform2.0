"""Estado de exclusão e trilha independente; reversão não apaga evidências."""

from django.db import migrations, models


def impedir_reversao_com_exclusoes(apps, schema_editor):
    perfis = apps.get_model("accounts", "UserProfile")
    eventos = apps.get_model("accounts", "EventoAuditoriaUsuario")
    alias = schema_editor.connection.alias
    if perfis.objects.using(alias).filter(excluido=True).exists() or eventos.objects.using(alias).exists():
        raise RuntimeError("Reversão bloqueada: existem exclusões lógicas ou auditoria de usuários a preservar.")


class Migration(migrations.Migration):
    dependencies = [("accounts", "0015_alter_menu_nome")]

    operations = [
        migrations.AddField(model_name="userprofile", name="excluido",
                            field=models.BooleanField(default=False, editable=False)),
        migrations.AddField(model_name="userprofile", name="data_exclusao",
                            field=models.DateTimeField(blank=True, editable=False, null=True)),
        migrations.AddField(model_name="userprofile", name="excluido_por_id",
                            field=models.BigIntegerField(blank=True, editable=False, null=True)),
        migrations.AddField(model_name="userprofile", name="excluido_por_nome",
                            field=models.CharField(blank=True, default="", editable=False, max_length=200)),
        migrations.AddConstraint(
            model_name="userprofile",
            constraint=models.CheckConstraint(
                condition=(models.Q(excluido=False, data_exclusao__isnull=True,
                                    excluido_por_id__isnull=True, excluido_por_nome="")
                           | (models.Q(excluido=True, data_exclusao__isnull=False,
                                       excluido_por_id__isnull=False) & ~models.Q(excluido_por_nome=""))),
                name="usuario_exclusao_com_auditoria",
            ),
        ),
        migrations.CreateModel(
            name="EventoAuditoriaUsuario",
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
                ("usuario_id", models.BigIntegerField(db_index=True)),
                ("acao", models.CharField(default="EXCLUSAO_LOGICA", editable=False, max_length=32)),
                ("origem", models.CharField(max_length=32)),
                ("antes", models.JSONField()),
                ("depois", models.JSONField()),
                ("sessoes_revogadas", models.PositiveIntegerField()),
                ("correlacao", models.UUIDField()),
            ],
            options={
                "db_table": "accounts_evento_auditoria_usuario",
                "ordering": ("criado_em", "id"),
                "default_permissions": ("view",),
                "base_manager_name": "objects", "default_manager_name": "objects",
            },
        ),
        migrations.RunPython(migrations.RunPython.noop, reverse_code=impedir_reversao_com_exclusoes),
    ]
