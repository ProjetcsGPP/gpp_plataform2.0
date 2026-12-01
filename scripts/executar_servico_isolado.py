"""Entrada opt-in, em primeiro plano, para componentes do piloto local.

Sem --executar, apenas apresenta argv ou verifica a configuração. Não executa
migrações, bootstrap, provisionamento de segredo ou detecção/kill por nome.
"""

import argparse
import fcntl
import json
import os
from pathlib import Path
import stat
import sys

from scripts.perfis_execucao import PERFIS, montar_comando, verificar_perfil

RAIZ = Path(__file__).resolve().parents[1]
DIRETORIO = RAIZ / "infra/publicacoes-dev/runtime/processos-isolados"


def reservar_componente(diretorio, nome):
    """Lock local persiste pelo exec; nunca apagar o arquivo para desbloquear.

    Não detecta Beat/worker iniciado por outro launcher. O gate operacional
    exige parar o monólito e inspecionar os consumidores antes do cutover.
    """
    diretorio.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadados = diretorio.lstat()
    if not (
        stat.S_ISDIR(metadados.st_mode) and stat.S_IMODE(metadados.st_mode) == 0o700
        and metadados.st_uid == os.getuid()
    ):
        raise ValueError("Diretório de locks inseguro")
    descritor = os.open(diretorio / f"{nome}.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        metadados = os.fstat(descritor)
        if not (
            stat.S_ISREG(metadados.st_mode) and stat.S_IMODE(metadados.st_mode) == 0o600
            and metadados.st_uid == os.getuid() and metadados.st_nlink == 1
        ):
            raise ValueError("Arquivo de lock inseguro")
        fcntl.flock(descritor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        os.set_inheritable(descritor, True)
    except BaseException:
        os.close(descritor)
        raise
    return descritor


def _executar(comando, nome):
    try:
        descritor = reservar_componente(DIRETORIO, nome)
    except (OSError, ValueError):
        print("PENDENTE: componente já reservado ou diretório/arquivo de lock inválido.")
        return 1
    print(f"Iniciando {nome} em primeiro plano (PID {os.getpid()}); encerre com SIGTERM/Ctrl+C.", flush=True)
    try:
        os.chdir(RAIZ)
        os.execv(comando[0], comando)
    except OSError:
        print("Falha ao iniciar componente; nenhum retry automático foi feito.")
        return 1
    finally:
        os.close(descritor)
    return 0  # execv não retorna; útil para executores substituídos em testes.


def verificar_configuracao(servico):
    """Carrega settings sem disparar a inicialização Django."""
    from django.conf import settings  # pylint: disable=import-outside-toplevel
    return verificar_perfil(servico, settings)


def main(argumentos=None):
    """Seleciona perfil fixo; falha antes de iniciar componente mal configurado."""
    # Escolher o perfil antes de qualquer import de config/Django: config
    # importa Celery e pode materializar development por setdefault.
    atual = os.environ.get("DJANGO_SETTINGS_MODULE")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("servico", choices=PERFIS)
    parser.add_argument("componente", choices=("api", "worker", "beat"))
    modo = parser.add_mutually_exclusive_group()
    modo.add_argument("--verificar", action="store_true")
    modo.add_argument("--executar", action="store_true")
    opcoes = parser.parse_args(argumentos)
    try:
        comando = montar_comando(opcoes.servico, opcoes.componente, sys.executable, DIRETORIO)
    except ValueError as exc:
        parser.error(str(exc))
    modulo = f"config.settings.{PERFIS[opcoes.servico].modulo}"
    if not (opcoes.verificar or opcoes.executar):
        print(json.dumps({"settings": modulo, "argv": comando}, ensure_ascii=False, indent=2))
        return 0
    if atual and atual != modulo:
        print("PENDENTE: DJANGO_SETTINGS_MODULE conflita com o serviço escolhido.")
        return 1
    os.environ["DJANGO_SETTINGS_MODULE"] = modulo
    try:
        # O processo final inicializa seu próprio Django.
        pendencias = verificar_configuracao(opcoes.servico)
        if os.environ.get("DJANGO_SETTINGS_MODULE") != modulo:
            pendencias.append("Arquivo de ambiente sobrescreveu o perfil escolhido")
    except Exception:  # Não imprimir exceção que possa carregar segredo de configuração.
        print("PENDENTE: não foi possível carregar/verificar o perfil; revise a configuração protegida.")
        return 1
    for pendencia in pendencias:
        print(f"PENDENTE: {pendencia}")
    if pendencias:
        return 1
    print("Configuração local coerente; isto não comprova dependências disponíveis.", flush=True)
    if not opcoes.executar:
        return 0
    return _executar(comando, f"{opcoes.servico}-{opcoes.componente}")


if __name__ == "__main__":
    raise SystemExit(main())
