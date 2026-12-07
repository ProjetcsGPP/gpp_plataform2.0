"""Regressão do flush de schemas independentes no PostgreSQL de testes."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.management import call_command
from django.core.management.color import no_style
from django.db import connection

from apps.pub_institucional.models import (
    ConfiguracaoVisaoPublicacao, PatriarcaEdocs, PatriarcaVisaoPublicacao,
)


@pytest.mark.django_db(transaction=True)
def test_flush_alcanca_tabelas_sem_fk_para_schema_public():
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla="ENSAIO_FLUSH", nome="Ensaio de limpeza",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
    )
    visao = ConfiguracaoVisaoPublicacao.objects.create(
        codigo=f"ENSAIO_FLUSH_{uuid4().hex}", nome="Ensaio de limpeza",
        fonte="EDOCS", escopo="PERSONALIZADO",
    )
    visao.patriarcas.add(patriarca)
    call_command("flush", interactive=False, verbosity=0)
    assert not PatriarcaEdocs.objects.exists()
    assert not ConfiguracaoVisaoPublicacao.objects.exists()
    assert not PatriarcaVisaoPublicacao.objects.exists()


@pytest.mark.django_db
def test_flush_so_inclui_tabelas_existentes_de_modelos_instalados():
    comandos = connection.ops.sql_flush(no_style(), ["auth_user"])
    sql = " ".join(comandos)
    assert '"publicacoes"."patriarca_edocs"' in sql
    assert '"carga_org_lot"."tblitemorganograma"' in sql
    assert '"auth_user"' in sql
    assert "CASCADE" in sql
    assert '"publicacoes"."django_migrations"' not in sql


@pytest.mark.django_db
def test_backend_de_teste_nao_amplia_flush_fora_de_banco_test():
    with (
        patch.dict(connection.settings_dict, {"NAME": "nao_e_banco_de_teste"}),
        patch.object(connection.ops, "_tabelas_de_schemas_instalados") as tabelas,
    ):
        comandos = connection.ops.sql_flush(no_style(), ["auth_user"])
    tabelas.assert_not_called()
    assert "publicacoes" not in " ".join(comandos)
    assert "CASCADE" not in " ".join(comandos)
