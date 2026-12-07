"""Acrescenta tipo de auditoria; não cria uma nova situação de coleta."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("pub_institucional", "0016_alter_eventoauditoriacoletamensaledocs_tipo_evento")]

    operations = [
        migrations.AlterField(
            model_name="eventoauditoriacoletamensaledocs", name="tipo_evento",
            field=models.CharField(max_length=20, choices=[
                ("SOLICITADA", "Coleta solicitada"),
                ("EXECUCAO_INICIADA", "Execução iniciada"),
                ("SUCESSO", "Coleta concluída com sucesso"),
                ("ERRO", "Coleta concluída com erro"),
                ("REENCAMINHADA", "Solicitação reencaminhada"),
                ("AUTORIZACAO_VALIDADA", "Autorização revalidada"),
                ("DESPACHO_PENDENTE", "Despacho na fila não confirmado"),
            ]),
        ),
    ]
