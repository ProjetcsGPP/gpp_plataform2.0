"""Gera uma unidade systemd de usuário; só stdout, nunca instala/ativa serviços."""

import argparse
from pathlib import Path
import re

from scripts.perfis_execucao import PERFIS, montar_comando


def _caminho_seguro(valor):
    caminho = Path(valor)
    if not caminho.is_absolute() or ".." in caminho.parts or not re.fullmatch(r"/[A-Za-z0-9_./-]+", str(valor)):
        raise ValueError("Use caminho absoluto sem espaços, '%' ou caracteres de expansão")
    return str(caminho)


def montar_unidade(servico, componente, raiz, python):
    """Composição por componente e artefato fixo, sem dependências de domínio."""
    raiz = _caminho_seguro(raiz)
    python = _caminho_seguro(python)
    montar_comando(servico, componente, python, Path("/estado-nao-utilizado"))  # Valida o manifesto.
    # %S é resolvido pelo systemd, não pelo shell. Estado/locks persistem entre
    # paradas/reboots, no MESMO usuário/topologia. Não usar o runtime da demo.
    comando = f"{python} -m scripts.executar_servico_isolado {servico} {componente}"
    linhas = [
        "[Unit]", f"Description=GPP isolado - {servico}/{componente}",
    ]
    if servico != "iam" or componente == "beat":
        # Somente ordenação quando ambas estiverem na mesma transação. Não
        # derrubar Publicações pública nem propagar restart por falha de IAM.
        linhas.append("After=gpp-iam-api.service")
    linhas.extend([
        "", "[Service]", "Type=exec", f"WorkingDirectory={raiz}",
        f"Environment=DJANGO_SETTINGS_MODULE=config.settings.{PERFIS[servico].modulo}",
        "StateDirectory=gpp-isolamento", "StateDirectoryMode=0700", "UMask=0077",
    ])
    if componente == "beat":
        linhas.append(f"ExecStartPre={python} -m scripts.inspecao_agendadores --exigir-ausencia")
    linhas.extend([
        f"ExecStart={comando} --diretorio-execucao %S/gpp-isolamento --executar",
        "Restart=no", "KillMode=mixed", "KillSignal=SIGTERM",
        "TimeoutStopSec=infinity", "SendSIGKILL=no",
        "StandardOutput=journal", "StandardError=journal",
        "", "[Install]", "WantedBy=default.target", "",
    ])
    return "\n".join(linhas)


def main(argumentos=None):
    """Plano de unidade, sem executar systemctl, ler settings ou criar arquivos."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("servico", choices=PERFIS)
    parser.add_argument("componente", choices=("api", "worker", "beat"))
    parser.add_argument("--raiz", required=True)
    parser.add_argument("--python", required=True)
    opcoes = parser.parse_args(argumentos)
    try:
        unidade = montar_unidade(opcoes.servico, opcoes.componente, opcoes.raiz, opcoes.python)
    except ValueError as exc:
        parser.error(str(exc))
    print(unidade, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
