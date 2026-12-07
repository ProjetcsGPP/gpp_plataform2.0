"""Regressões de fronteira que imports literais e relações ORM não cobrem."""

import pytest

from apps.core.tests.analise_fronteiras import (
    DOMINIOS, SQL_REVISADO, analisar_acessos_dinamicos,
)
from apps.core.tests.test_fronteiras_dominio import RAIZ_PROJETO, _arquivos_producao


def test_acessos_dinamicos_e_sql_respeitam_fronteiras_de_producao():
    violacoes = []
    origens = [(origem, RAIZ_PROJETO / "apps" / origem) for origem in sorted(DOMINIOS)]
    origens.extend([
        ("core", RAIZ_PROJETO / "apps" / "core"),
        ("common", RAIZ_PROJETO / "common"),
    ])
    for origem, pasta in origens:
        for arquivo in _arquivos_producao(pasta):
            caminho = arquivo.relative_to(RAIZ_PROJETO).as_posix()
            resultados = analisar_acessos_dinamicos(
                arquivo.read_text(encoding="utf-8"), origem=origem, caminho=caminho,
            )
            violacoes.extend(f"{caminho}:{linha}: {motivo}" for linha, motivo in resultados)
    assert not violacoes, "Acessos fora da fronteira:\n" + "\n".join(violacoes)


@pytest.mark.parametrize("origem", sorted(DOMINIOS))
@pytest.mark.parametrize("destino", ["acoes_pngi", "carga_org_lot", "pub_institucional", "accounts"])
def test_import_dinamico_nao_contorna_isolamento(origem, destino):
    codigo = f'from importlib import import_module as carregar\ncarregar("apps.{destino}.models")'
    resultado = analisar_acessos_dinamicos(codigo, origem=origem, caminho="novo.py")
    assert bool(resultado) == (origem != destino)


@pytest.mark.parametrize("codigo", [
    'import importlib as modulos\nmodulos.import_module("apps.carga_org_lot.models")',
    '__import__("apps.carga_org_lot.models")',
    'from builtins import __import__ as carregar\ncarregar("apps.carga_org_lot.models")',
    '__import__("apps", fromlist=["carga_org_lot"])',
    'from django.utils.module_loading import import_string as carregar\n'
    'carregar("apps.carga_org_lot.models.Patriarca")',
    'from django.apps import apps as registro\nregistro.get_model("carga_org_lot", "Patriarca")',
    'apps.get_model(app_label="carga_org_lot.Patriarca")',
    'import importlib\nimportlib.import_module(destino)',
    'import importlib\nimportlib.import_module(f"apps.{destino}.models")',
    'import importlib\nimportlib.import_module(".models", package="apps.carga_org_lot")',
    'apps.get_model(app_label=origem, model_name="Patriarca")',
])
def test_destinos_indiretos_cruzados_ou_desconhecidos_exigem_revisao(codigo):
    assert analisar_acessos_dinamicos(codigo, origem="pub_institucional", caminho="novo.py")


@pytest.mark.parametrize("origem", ["core", "common"])
def test_compartilhado_nao_acessa_modelo_de_dominio_dinamicamente(origem):
    codigo = 'apps.get_model("pub_institucional", "PatriarcaEdocs")'
    assert analisar_acessos_dinamicos(codigo, origem=origem, caminho="novo.py")


@pytest.mark.parametrize("codigo", [
    'from importlib import import_module as carregar\ncarregar("apps.pub_institucional.models")',
    'apps.get_model("pub_institucional", "PatriarcaEdocs")',
    'apps.get_model(app_label="pub_institucional.PatriarcaEdocs")',
])
def test_destino_do_proprio_dominio_literal_e_permitido(codigo):
    assert not analisar_acessos_dinamicos(codigo, origem="pub_institucional", caminho="novo.py")


@pytest.mark.parametrize("codigo", [
    'cursor.execute("SELECT * FROM carga_org_lot.tblpatriarca")',
    'cursor.execute(sql)',
    'cursor.execute(f"SELECT * FROM {tabela}")',
    'cursor.executemany("SELECT 1", parametros)',
    'cursor.callproc("procedimento", parametros)',
    'Modelo.objects.raw("SELECT 1")',
    'Modelo.objects.extra(select={"dado": "SELECT 1"})',
    'from django.db.models.expressions import RawSQL as consulta\nconsulta("SELECT 1", [])',
    'connection.cursor()',
])
def test_sql_novo_nao_contorna_fronteira(codigo):
    assert analisar_acessos_dinamicos(codigo, origem="pub_institucional", caminho="novo.py")


@pytest.mark.parametrize("caminho", sorted(SQL_REVISADO))
def test_excecao_sql_nao_autoriza_nova_instrucao_no_mesmo_arquivo(caminho):
    assert analisar_acessos_dinamicos(
        'cursor.execute("DELETE FROM public.auth_user")', origem="common", caminho=caminho,
    )


@pytest.mark.parametrize(
    ("caminho", "sql"),
    [(caminho, sql) for caminho, instrucoes in SQL_REVISADO.items() for sql in sorted(instrucoes)],
)
def test_sql_revisado_continua_limitado_ao_arquivo_de_origem(caminho, sql):
    codigo = f"cursor.execute({sql!r})"
    assert not analisar_acessos_dinamicos(codigo, origem="common", caminho=caminho)
    assert analisar_acessos_dinamicos(codigo, origem="common", caminho="outro.py")
