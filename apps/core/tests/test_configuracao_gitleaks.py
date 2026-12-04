"""A configuração de exclusões não pode desativar as regras de segredos."""

from pathlib import Path
import tomllib


def test_configuracao_gitleaks_carrega_regras_padrao():
    raiz = Path(__file__).resolve().parents[3]
    configuracao = tomllib.loads((raiz / ".gitleaks.toml").read_text(encoding="utf-8"))
    assert configuracao.get("extend", {}).get("useDefault") is True
