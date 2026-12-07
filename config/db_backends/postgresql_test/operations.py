"""Operações PostgreSQL específicas da suíte de testes."""

from django.apps import apps
from django.db.backends.postgresql.operations import (
    DatabaseOperations as PostgresOperations,
)


class DatabaseOperations(PostgresOperations):
    """Limpa também dependências em schemas não visíveis na introspecção."""

    def sql_flush(self, style, tables, *, reset_sequences=False, allow_cascade=False):
        nome_banco = self.connection.settings_dict["NAME"]
        banco_teste = str(nome_banco).startswith("test_")
        if banco_teste:
            # A introspecção padrão considera apenas o search_path. CASCADE não
            # alcança schemas independentes sem FK, como Publicações após I1.
            tables = sorted(set(tables) | self._tabelas_de_schemas_instalados())
        return super().sql_flush(
            style,
            tables,
            reset_sequences=reset_sequences,
            allow_cascade=allow_cascade or banco_teste,
        )

    def _tabelas_de_schemas_instalados(self):
        with self.connection.cursor() as cursor:
            cursor.execute(
                "SELECT schemaname, tablename FROM pg_tables "
                "WHERE schemaname NOT IN ('pg_catalog', 'information_schema', 'public')"
            )
            existentes = {
                f"{self.quote_name(schema)}.{self.quote_name(tabela)}"
                for schema, tabela in cursor.fetchall()
            }
        return {
            modelo._meta.db_table
            for modelo in apps.get_models(include_auto_created=True)
            if modelo._meta.managed and not modelo._meta.proxy
            and modelo._meta.db_table in existentes
        }
