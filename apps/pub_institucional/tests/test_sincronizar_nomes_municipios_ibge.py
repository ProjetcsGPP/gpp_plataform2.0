"""Testes da reconciliação dos nomes municipais com o IBGE."""

from io import StringIO
from unittest.mock import patch

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError

from apps.pub_institucional.models import (EventoAuditoriaMunicipioEdocs,
                                           MunicipioEdocs)
from apps.pub_institucional.services import municipios_edocs

pytestmark = pytest.mark.django_db


@patch(
    "apps.pub_institucional.management.commands."
    "sincronizar_nomes_municipios_ibge.listar_municipios_ibge"
)
def test_simula_e_aplica_nome_oficial_com_auditoria(listar_municipios):
    listar_municipios.return_value = [
        {"id": 3200102, "nome": "Afonso Cláudio", "codigo_uf": 32}
    ]
    municipio = MunicipioEdocs.objects.create(
        codigo_ibge=3200102,
        nome="3200102 - AFONSO CLAUDIO",
    )

    saida = StringIO()
    call_command("sincronizar_nomes_municipios_ibge", stdout=saida)
    municipio.refresh_from_db()
    assert municipio.nome == "3200102 - AFONSO CLAUDIO"
    assert "1 correção(ões) pendente(s)" in saida.getvalue()

    saida = StringIO()
    call_command(
        "sincronizar_nomes_municipios_ibge",
        "--aplicar",
        stdout=saida,
    )
    municipio.refresh_from_db()

    assert municipio.nome == "Afonso Cláudio"
    assert municipio.versao == 2
    evento = EventoAuditoriaMunicipioEdocs.objects.get(
        municipio=municipio,
        tipo_evento="CADASTRO_CORRIGIDO",
    )
    assert evento.dados_anteriores["nome"] == "3200102 - AFONSO CLAUDIO"
    assert evento.dados_atuais["nome"] == "Afonso Cláudio"
    assert evento.criado_por_nome == "sincronizacao_nomes_municipios_ibge"
    assert "1 alteração(ões)" in saida.getvalue()

    versao = municipio.versao
    atualizado_em = municipio.atualizado_em
    call_command("sincronizar_nomes_municipios_ibge", "--aplicar", stdout=StringIO())
    municipio.refresh_from_db()
    assert municipio.versao == versao
    assert municipio.atualizado_em == atualizado_em
    assert EventoAuditoriaMunicipioEdocs.objects.count() == 1


@pytest.fixture
def catalogo_dois_municipios():
    """Catálogo sintético; nenhum teste chama o IBGE real."""
    return [
        {"id": 3200102, "nome": "Afonso Cláudio", "codigo_uf": 32},
        {"id": 3200201, "nome": "Alegre", "codigo_uf": 32},
    ]


def _criar_municipios(catalogo):
    return [
        MunicipioEdocs.objects.create(codigo_ibge=item["id"], nome=f"Antigo {indice}")
        for indice, item in enumerate(catalogo)
    ]


def test_simulacao_nao_altera_cadastro_nem_cria_auditoria(catalogo_dois_municipios):
    municipios = _criar_municipios(catalogo_dois_municipios)
    antes = list(MunicipioEdocs.objects.order_by("codigo_ibge").values())
    with patch(
        "apps.pub_institucional.management.commands."
        "sincronizar_nomes_municipios_ibge.listar_municipios_ibge",
        return_value=catalogo_dois_municipios,
    ):
        call_command("sincronizar_nomes_municipios_ibge", stdout=StringIO())
    assert len(municipios) == 2
    assert list(MunicipioEdocs.objects.order_by("codigo_ibge").values()) == antes
    assert not EventoAuditoriaMunicipioEdocs.objects.exists()


def test_falha_de_auditoria_no_segundo_municipio_desfaz_lote(catalogo_dois_municipios):
    _criar_municipios(catalogo_dois_municipios)
    antes = list(MunicipioEdocs.objects.order_by("codigo_ibge").values())
    evento_original = municipios_edocs._evento  # pylint: disable=protected-access

    def evento_e_falha(municipio, *args, **kwargs):
        evento_original(municipio, *args, **kwargs)
        if municipio.codigo_ibge == 3200201:
            raise RuntimeError("Falha sintética na segunda auditoria")

    with patch(
        "apps.pub_institucional.management.commands."
        "sincronizar_nomes_municipios_ibge.listar_municipios_ibge",
        return_value=catalogo_dois_municipios,
    ), patch.object(municipios_edocs, "_evento", side_effect=evento_e_falha):
        with pytest.raises(RuntimeError, match="segunda auditoria"):
            call_command("sincronizar_nomes_municipios_ibge", "--aplicar", stdout=StringIO())
    assert list(MunicipioEdocs.objects.order_by("codigo_ibge").values()) == antes
    assert not EventoAuditoriaMunicipioEdocs.objects.exists()


def test_catalogo_incompleto_bloqueia_lote_antes_de_qualquer_gravacao(catalogo_dois_municipios):
    _criar_municipios(catalogo_dois_municipios)
    antes = list(MunicipioEdocs.objects.order_by("codigo_ibge").values())
    with patch(
        "apps.pub_institucional.management.commands."
        "sincronizar_nomes_municipios_ibge.listar_municipios_ibge",
        return_value=catalogo_dois_municipios[:1],
    ):
        with pytest.raises(CommandError, match="códigos ausentes"):
            call_command("sincronizar_nomes_municipios_ibge", "--aplicar", stdout=StringIO())
    assert list(MunicipioEdocs.objects.order_by("codigo_ibge").values()) == antes
    assert not EventoAuditoriaMunicipioEdocs.objects.exists()
