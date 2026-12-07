"""Preserva cadastros e seus vínculos na exclusão de Patriarca."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("carga_org_lot", "0021_envio_monitoramento_indeterminado")]

    operations = [
        migrations.AddField(
            model_name="patriarca", name="excluido_em",
            field=models.DateTimeField(blank=True, db_index=True, editable=False, null=True),
        ),
        migrations.AlterModelOptions(
            name="patriarca",
            options={"base_manager_name": "objects", "default_manager_name": "objects"},
        ),
    ]
