"""Preserva os limites corretivos conhecidos, sem substituir a auditoria."""

from pathlib import Path

import pytest
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name
from packaging.version import Version


@pytest.mark.parametrize("nome,versao_minima", [
    ("django", "5.2.20"),
    ("certifi", "2026.11.20"),
    ("filelock", "4.3.0"),
    ("twisted", "26.10.0"),
    ("virtualenv", "21.14.13"),
])
def test_requirements_preserva_versao_estavel_corretiva(nome, versao_minima):
    raiz = Path(__file__).resolve().parents[3]
    requisitos = [
        Requirement(linha.strip())
        for linha in (raiz / "requirements.txt").read_text(encoding="utf-8").splitlines()
        if linha.strip() and not linha.lstrip().startswith("#")
    ]
    correspondentes = [r for r in requisitos if canonicalize_name(r.name) == nome]
    assert len(correspondentes) == 1, f"Fixe uma versão global explícita para {nome}."
    requisito = correspondentes[0]
    assert requisito.url is None and requisito.marker is None
    especificacoes = list(requisito.specifier)
    assert len(especificacoes) == 1 and especificacoes[0].operator == "=="
    versao = Version(especificacoes[0].version)
    assert not versao.is_prerelease and not versao.is_devrelease
    assert versao >= Version(versao_minima)
