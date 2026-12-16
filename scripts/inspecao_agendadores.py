"""Inspeção local de Celery Beat, sem settings, rede ou sinais de controle.

Somente processos visíveis do UID atual. Não é prova global entre usuários,
containers/hosts, exclusão mútua ou detector universal de wrappers/títulos.
Nunca devolver cmdline, ambiente, URL ou encerrar os processos observados.
"""

import argparse
import json
import os
from pathlib import Path
import re
import stat


LIMITE_PROCESSOS = 4096
LIMITE_COMANDO = 16384
OPCOES_COM_VALOR = {"-A", "--app", "-b", "--broker", "--result-backend", "--config", "--workdir"}


def classificar_comando(argumentos):  # pylint: disable=too-many-return-statements
    """Reconhece argv Celery conhecido; ambiguidade não vira ausência segura."""
    if not argumentos:
        return None
    primeiro = argumentos[0]
    if primeiro.startswith("celery beat ") or primeiro == "celery beat":
        return "BEAT_SEPARADO"
    if primeiro.startswith(("[celeryd", "celeryd:")):
        # setproctitle pode apagar a opção -B original. Sem ela não se pode
        # deduzir que o worker deixou de abrigar um Beat.
        return "INDETERMINADO"
    executavel = Path(primeiro).name
    resto = argumentos[1:]
    if re.fullmatch(r"python(?:[0-9]+(?:\.[0-9]+)*)?", executavel):
        while resto and (
            re.fullmatch(r"-[uIEBsSPq]+", resto[0]) or resto[0].startswith(("-X", "-W"))
        ):
            resto = resto[2:] if resto[0] in {"-X", "-W"} else resto[1:]
        if len(resto) >= 2 and resto[0] == "-m" and resto[1] in {"celery", "celery.__main__"}:
            resto = resto[2:]
        elif resto and Path(resto[0]).name == "celery":
            resto = resto[1:]
        else:
            return None
    elif executavel != "celery":
        return None
    indice = 0
    while indice < len(resto):
        argumento = resto[indice]
        if argumento in OPCOES_COM_VALOR:
            indice += 2
            continue
        if argumento in {"beat", "worker"}:
            if argumento == "beat":
                return "BEAT_SEPARADO"
            return "BEAT_EM_WORKER" if any(
                valor in {"-B", "--beat"} or valor.startswith(("-B", "--beat="))
                or re.fullmatch(r"-[BEqCD]+", valor) and "B" in valor
                for valor in resto[indice + 1:]
            ) else None
        if argumento in {"--quiet", "-q", "--no-color", "-C", "--skip-checks"} or (
            argumento.startswith("--") and "=" in argumento
        ) or (argumento.startswith("-A") and len(argumento) > 2):
            indice += 1
            continue
        return "INDETERMINADO"
    return "INDETERMINADO"


def _ler_comando(diretorio):
    descritor = os.open(diretorio / "cmdline", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        if not stat.S_ISREG(os.fstat(descritor).st_mode):
            raise ValueError("Objeto inesperado")
        conteudo = os.read(descritor, LIMITE_COMANDO + 1)
    finally:
        os.close(descritor)
    if len(conteudo) > LIMITE_COMANDO:
        raise ValueError("Comando fora do limite")
    argumentos = [parte.decode("utf-8", errors="strict") for parte in conteudo.split(b"\0") if parte]
    # Um título Celery reescrito pode conter espaços em argv[0]. Não tratar
    # qualquer string que contenha 'celery' como programa Celery.
    if argumentos and argumentos[0].startswith("[celery beat]"):
        return ["celery beat"]
    return argumentos


def inspecionar_agendadores(raiz=Path("/proc")):
    """Amostra de processos; conserva incerteza e nunca lê /proc/*/environ."""
    encontrados = []
    incompleta = False
    examinados = 0
    try:
        for diretorio in raiz.iterdir():
            if not diretorio.name.isdecimal():
                continue
            examinados += 1
            if examinados > LIMITE_PROCESSOS:
                incompleta = True
                break
            try:
                metadados = diretorio.lstat()
                if not stat.S_ISDIR(metadados.st_mode):
                    incompleta = True
                    continue
                if metadados.st_uid != os.getuid():
                    continue
                tipo = classificar_comando(_ler_comando(diretorio))
                if tipo:
                    encontrados.append({"pid": int(diretorio.name), "tipo": tipo})
            except (FileNotFoundError, ProcessLookupError):
                continue  # Processo pode terminar entre listagem e leitura.
            except (OSError, ValueError):
                incompleta = True
    except OSError:
        incompleta = True
    quantidade = sum(item["tipo"] != "INDETERMINADO" for item in encontrados)
    completa = not incompleta and all(item["tipo"] != "INDETERMINADO" for item in encontrados)
    return {
        "escopo": "UID_E_NAMESPACE_ATUAIS", "leitura_completa": completa,
        "agendadores_observados": quantidade, "processos": sorted(encontrados, key=lambda item: item["pid"]),
        "unicidade_global": "NAO_COMPROVADA",
    }


def main(argumentos=None):
    """Preflight de ausência não promete impedir partidas legadas concorrentes."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exigir-ausencia", action="store_true")
    opcoes = parser.parse_args(argumentos)
    resultado = inspecionar_agendadores()
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    esperado = 0 if opcoes.exigir_ausencia else 1
    return 0 if resultado["leitura_completa"] and resultado["agendadores_observados"] == esperado else 1


if __name__ == "__main__":
    raise SystemExit(main())
