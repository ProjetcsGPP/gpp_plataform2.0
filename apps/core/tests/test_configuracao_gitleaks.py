"""A configuração de exclusões não pode desativar as regras de segredos."""

from pathlib import Path
import tomllib


def test_configuracao_gitleaks_carrega_regras_padrao():
    raiz = Path(__file__).resolve().parents[3]
    configuracao = tomllib.loads((raiz / ".gitleaks.toml").read_text(encoding="utf-8"))
    assert configuracao.get("extend", {}).get("useDefault") is True


def test_excecoes_gitleaks_limitadas_a_tres_achados_sinteticos_historicos():
    """Novos commits/linhas/segredos não herdam exceções destes testes M2M."""
    raiz = Path(__file__).resolve().parents[3]
    linhas = (raiz / ".gitleaksignore").read_text(encoding="utf-8").splitlines()
    excecoes = [linha for linha in linhas if linha and not linha.startswith("#")]
    commit = "8d615e7d9628ba941ae3e28e21dde9431593afad"
    assert len(excecoes) == 3
    assert set(excecoes) == {
        f"{commit}:apps/accounts/test_decisao_interna.py:generic-api-key:21",
        f"{commit}:apps/accounts/test_decisao_interna.py:generic-api-key:25",
        f"{commit}:apps/carga_org_lot/test_cliente_iam.py:generic-api-key:19",
    }
