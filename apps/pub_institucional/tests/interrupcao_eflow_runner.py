"""Processo descartável para interromper a importação real no banco de testes."""

import json
import os
import signal
import sys
from unittest.mock import patch


def main():
    """Sinaliza uma barreira conhecida; somente o pai pode encerrar este filho."""
    etapas = {"inicio_nao_confirmado", "inicio_confirmado", "conclusao_nao_confirmada"}
    if len(sys.argv) != 2 or sys.argv[1] not in etapas:
        raise SystemExit("Etapa de interrupção inválida")
    if os.environ.get("GPP_ENSAIO_TEST_DB_NAME") != "test_gpp_plataform":
        raise SystemExit("Ensaio exige autorização explícita para o banco de testes")

    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.test"
    import django  # pylint: disable=import-outside-toplevel
    from django.conf import settings  # pylint: disable=import-outside-toplevel

    banco = settings.DATABASES["default"]
    if banco.get("TEST", {}).get("NAME") != "test_gpp_plataform":
        raise SystemExit("Destino de testes incompatível")
    banco["NAME"] = "test_gpp_plataform"
    banco.setdefault("OPTIONS", {})["connect_timeout"] = 5
    django.setup()

    from django.db import connection  # pylint: disable=import-outside-toplevel
    from apps.pub_institucional.services import eflow  # pylint: disable=import-outside-toplevel

    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        if cursor.fetchone()[0] != "test_gpp_plataform":
            raise SystemExit("Conexão fora do banco de testes")

    etapa = sys.argv[1]
    evento_original = eflow._evento  # pylint: disable=protected-access
    ler_original = eflow._ler_registros  # pylint: disable=protected-access

    def aguardar(coleta_id):
        print(json.dumps({"etapa": etapa, "coleta_id": str(coleta_id)}), flush=True)
        # Sem finally/handler de SIGKILL: o ensaio verifica o rollback que o
        # PostgreSQL faz ao perder a conexão, não uma exceção Python simulada.
        while True:
            signal.pause()

    def evento(coleta, ator, tipo_evento, *args, **kwargs):
        resultado = evento_original(coleta, ator, tipo_evento, *args, **kwargs)
        if (
            etapa == "inicio_nao_confirmado" and tipo_evento == "COLETA_INICIADA"
        ) or (
            etapa == "conclusao_nao_confirmada" and tipo_evento == "COLETA_CONCLUIDA"
        ):
            aguardar(coleta.pk)
        return resultado

    def ler(conteudo):
        if etapa == "inicio_confirmado":
            coleta = eflow.ColetaEflow.objects.get(arquivo_nome="interrupcao-ensaio.csv")
            aguardar(coleta.pk)
        return ler_original(conteudo)

    conteudo = (
        "ID;Nome;Versão;Público-alvo;Patriarca;Órgão;Setor\n"
        "00000000-0000-0000-0000-000000000031;Fluxo;1;Cidadão;"
        "PMAB - Águia Branca;Órgão;Setor\n"
    ).encode()
    with patch.object(eflow, "_evento", side_effect=evento), patch.object(eflow, "_ler_registros", side_effect=ler):
        eflow.importar_csv_eflow(
            nome_arquivo="interrupcao-ensaio.csv", conteudo=conteudo,
            ator=eflow.AtorAuditoriaEflow(700031, "Ensaio de interrupção"),
        )
    raise SystemExit("Importação terminou sem alcançar a barreira esperada")


if __name__ == "__main__":
    try:
        main()
    except Exception:  # pylint: disable=broad-exception-caught
        # O erro do driver pode conter conninfo. Não imprimir traceback/segredos.
        raise SystemExit("Falha no processo de ensaio E-Flow") from None
