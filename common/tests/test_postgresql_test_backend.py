"""Garantias do backend PostgreSQL usado apenas na suíte."""

from types import SimpleNamespace
from unittest.mock import patch

from django.core.management.color import no_style

from config.db_backends.postgresql_test.operations import DatabaseOperations


def test_flush_cascade_apenas_no_banco_de_teste():
    conexao = SimpleNamespace(settings_dict={"NAME": "test_gpp_plataform"})
    operacoes = DatabaseOperations(conexao)

    # O caso isola a política de CASCADE; a introspecção real dos schemas tem
    # prova PostgreSQL em apps/core/tests/test_limpeza_banco_teste.py.
    with patch.object(operacoes, "_tabelas_de_schemas_instalados", return_value=set()) as tabelas:
        comando = operacoes.sql_flush(no_style(), ["auth_user"])
        tabelas.assert_called_once_with()
        assert "CASCADE" in comando[0]

        tabelas.reset_mock()
        conexao.settings_dict["NAME"] = "gpp_plataform"
        comando = operacoes.sql_flush(no_style(), ["auth_user"])
        tabelas.assert_not_called()
        assert "CASCADE" not in comando[0]
