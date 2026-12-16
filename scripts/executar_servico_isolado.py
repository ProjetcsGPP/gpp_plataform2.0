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
from scripts.inspecao_servicos import inspecionar_componente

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


def _executar(comando, nome, *, diretorio=None):
    try:
        descritor = reservar_componente(diretorio or DIRETORIO, nome)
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


def main(argumentos=None):  # pylint: disable=too-many-return-statements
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
    modo.add_argument("--status", action="store_true", help="Inspeciona só a reserva local, sem settings/rede.")
    parser.add_argument(
        "--consultar-http", action="store_true", help="Com --status de API, consulta health/ready locais.",
    )
    parser.add_argument(
        "--diretorio-execucao", type=Path,
        help="Diretório absoluto compartilhado de locks/estado da topologia local gerenciada.",
    )
    opcoes = parser.parse_args(argumentos)
    diretorio = opcoes.diretorio_execucao or DIRETORIO
    if not diretorio.is_absolute() or ".." in diretorio.parts:
        parser.error("O diretório de execução deve ser absoluto, sem '..'")
    try:
        comando = montar_comando(opcoes.servico, opcoes.componente, sys.executable, diretorio)
    except ValueError as exc:
        parser.error(str(exc))
    if opcoes.consultar_http and (not opcoes.status or opcoes.componente != "api"):
        parser.error("--consultar-http exige --status de um componente api")
    if opcoes.status:
        resultado, codigo = inspecionar_componente(
            opcoes.servico, opcoes.componente, PERFIS[opcoes.servico], diretorio,
            consultar_http=opcoes.consultar_http,
        )
        print(json.dumps(resultado, ensure_ascii=False, indent=2))
        return codigo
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
    if opcoes.diretorio_execucao:
        return _executar(comando, f"{opcoes.servico}-{opcoes.componente}", diretorio=diretorio)
    return _executar(comando, f"{opcoes.servico}-{opcoes.componente}")


if __name__ == "__main__":
    raise SystemExit(main())
