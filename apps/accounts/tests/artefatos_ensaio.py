"""Artefatos de fonte por commit; não faz checkout, instalação ou deploy."""

from contextlib import contextmanager
import hashlib
from importlib.metadata import version
import io
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys
import tarfile
import time

import requests


RAIZ = Path(__file__).resolve().parents[3]
REVISOES = {"A": "b2b556b", "B": "67df829"}
RUNNER = Path(__file__).with_name("versoes_ensaio_runner.py")


def caminho_permitido(nome):
    """Allowlist de fontes/requirements: nunca copiar configuração privada."""
    caminho = PurePosixPath(nome)
    return (
        bool(caminho.parts) and not caminho.is_absolute()
        and not {"..", "runtime", "secrets", "keys"}.intersection(caminho.parts)
        and not any(parte.startswith(".") for parte in caminho.parts)
        and (
            nome in {"requirements.txt", "requirements-dev.txt"}
            or (caminho.parts[0] in {"apps", "common", "config", "scripts"} and caminho.suffix == ".py")
        )
    )


def _resumo(arquivos):
    return hashlib.sha256(json.dumps(arquivos, sort_keys=True).encode()).hexdigest()


def construir_artefato(revisao, destino):
    """Extrai somente arquivos regulares permitidos e registra sua integridade."""
    commit = subprocess.check_output(
        ["git", "rev-parse", "--verify", "--end-of-options", f"{revisao}^{{commit}}"],
        cwd=RAIZ, text=True, timeout=10,
    ).strip()
    pacote = subprocess.check_output(
        ["git", "archive", "--format=tar", commit, "--", "apps", "common", "config", "scripts",
         "requirements.txt", "requirements-dev.txt"], cwd=RAIZ, timeout=15,
    )
    destino.mkdir(mode=0o700)
    arquivos = {}
    with tarfile.open(fileobj=io.BytesIO(pacote)) as arquivo:
        for membro in arquivo.getmembers():
            if not caminho_permitido(membro.name):
                continue
            if not membro.isfile():
                raise ValueError("Fonte permitida não é arquivo regular")
            conteudo = arquivo.extractfile(membro).read()
            caminho = destino / membro.name
            caminho.parent.mkdir(parents=True, exist_ok=True)
            caminho.write_bytes(conteudo)
            arquivos[membro.name] = hashlib.sha256(conteudo).hexdigest()
    manifesto = {
        "commit": commit, "sha256": _resumo(arquivos), "arquivos": arquivos,
        "python": sys.version.split()[0],
        "dependencias": {nome: version(nome) for nome in (
            "Django", "celery", "channels", "daphne", "djangorestframework",
        )},
    }
    (destino / "manifesto.json").write_text(json.dumps(manifesto, sort_keys=True), encoding="utf-8")
    validar_artefato(destino, manifesto["sha256"])
    return destino


def validar_artefato(diretorio, esperado):
    """Verifica cada fonte antes de iniciar o interpretador da revisão escolhida."""
    manifesto = json.loads((diretorio / "manifesto.json").read_text(encoding="utf-8"))
    arquivos = manifesto["arquivos"]
    if manifesto["sha256"] != esperado or _resumo(arquivos) != esperado:
        raise ValueError("Manifesto do artefato divergente")
    for nome, resumo in arquivos.items():
        caminho = diretorio / nome
        if (
            not caminho_permitido(nome) or caminho.is_symlink() or not caminho.is_file()
            or not caminho.resolve().is_relative_to(diretorio.resolve())
        ):
            raise ValueError("Fonte do artefato inválida")
        if hashlib.sha256(caminho.read_bytes()).hexdigest() != resumo:
            raise ValueError("Fonte do artefato alterada")
    if {str(c.relative_to(diretorio)) for c in diretorio.rglob("*.py")} != {
        nome for nome in arquivos if nome.endswith(".py")
    }:
        raise ValueError("Artefato contém fonte adicional")
    return manifesto


def ambiente_ensaio():
    """Só transporta credenciais DB ao filho em ambiente, nunca argv/manifesto."""
    from django.db import connection  # pylint: disable=import-outside-toplevel

    banco = connection.settings_dict
    if banco["NAME"] != "test_gpp_plataform":
        raise ValueError("Ensaio de versões exige test_gpp_plataform")
    ambiente = {nome: os.environ[nome] for nome in ("PATH", "HOME", "LANG") if nome in os.environ}
    ambiente.update({f"DB_{chave}": str(banco[chave] or "") for chave in ("USER", "PASSWORD", "HOST", "PORT")})
    ambiente.update({
        "DB_NAME": "gpp_config_ensaio_inerte",
        "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform",
        "SECRET_KEY": "chave-sintetica-exclusiva-ensaio-versoes-sem-ambiente-real",
        "PYTHONUNBUFFERED": "1",
    })
    return ambiente


@contextmanager
def processo_artefato(artefato, modo, argumentos, log, extras=None):
    """Executa runner neutro com cwd/imports na fonte congelada, sem shell."""
    manifesto = json.loads((artefato / "manifesto.json").read_text(encoding="utf-8"))
    ambiente = {**ambiente_ensaio(), **(extras or {})}
    comando = [sys.executable, str(RUNNER), str(artefato), manifesto["sha256"], modo, *argumentos]
    with log.open("w", encoding="utf-8") as saida:
        processo = subprocess.Popen(comando, env=ambiente, cwd=artefato, stdout=saida, stderr=saida)
        try:
            yield processo
        finally:
            if processo.poll() is None:
                processo.terminate()
            try:
                processo.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait(timeout=5)


@contextmanager
def api_artefato(artefato, perfil, porta, porta_proxy, iam_url, log):
    with processo_artefato(
        artefato, "api", [perfil, str(porta), str(porta_proxy)], log,
        {"GPP_ENSAIO_IAM_URL": iam_url},
    ) as processo:
        origem = f"http://127.0.0.1:{porta}"
        limite = time.monotonic() + 15
        while time.monotonic() < limite:
            if processo.poll() is not None:
                break
            try:
                if requests.get(f"{origem}/api/health/", timeout=0.3).status_code == 200:
                    yield origem, processo.pid
                    return
            except requests.RequestException:
                pass
            time.sleep(0.1)
        # Não imprimir logs/tracebacks de driver que possam conter conninfo.
        raise AssertionError(f"API de artefato não iniciou; revisar log protegido: {log.name}")
