"""Runner neutro de versões: fontes congeladas, sem .env nem serviços reais."""

import inspect
import json
import os
from pathlib import Path
import runpy
import sys
import traceback
from urllib.parse import urlsplit

from artefatos_ensaio import validar_artefato


TAREFAS = {
    "carga": ("carga_org_lot.processar_envio_organograma", "carga_org_lot", [32000]),
    "publicacoes": (
        "pub_institucional.processar_coleta_mensal_edocs", "pub_institucional",
        ["00000000-0000-4000-8000-000000032000"],
    ),
}


def _celery(modo, servico, raiz, manifesto):
    from django.conf import settings  # pylint: disable=import-outside-toplevel
    import django  # pylint: disable=import-outside-toplevel
    import redis  # pylint: disable=import-outside-toplevel

    broker = os.environ.get("GPP_ENSAIO_BROKER_URL", "")
    partes = urlsplit(broker)
    if not (
        partes.scheme == "redis" and partes.hostname == "127.0.0.1"
        and partes.port not in {None, 6379} and partes.path == "/0"
        and not partes.username and not partes.password and not partes.query and not partes.fragment
    ):
        raise ValueError("Broker do ensaio inválido")
    settings.DATABASES["default"]["NAME"] = "test_gpp_plataform"
    settings.CELERY_BROKER_URL = broker
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_TASK_IGNORE_RESULT = True
    settings.CELERY_BEAT_SCHEDULE = {}
    settings.EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    django.setup()
    from config.celery import app  # pylint: disable=import-outside-toplevel

    app.loader.import_default_modules()
    nome, fila, argumentos = TAREFAS[servico]
    indevido = "pub_institucional." if servico == "carga" else "carga_org_lot."
    if app.conf.broker_url != broker or any(tarefa.startswith(indevido) for tarefa in app.tasks):
        raise ValueError("Worker/broker não exclusivo")
    tarefa = app.tasks[nome]
    fonte = Path(inspect.getsourcefile(tarefa.run)).resolve()
    if not fonte.is_relative_to(raiz):
        raise ValueError("Tarefa foi importada fora do artefato")
    inspect.signature(tarefa.run).bind(*argumentos)
    if modo == "publicar":
        tarefa.apply_async(args=argumentos, queue=fila)
        return

    def receber_sem_dominio(*args, **kwargs):
        # Intercepta antes de IAM, E-Docs ou PRODEST. Comprova entrega e
        # assinatura serializada, não efeito externo/idempotência do negócio.
        redis.Redis.from_url(broker).rpush("ensaio:versoes:recebidas", json.dumps({
            "commit": manifesto["commit"], "tarefa": nome,
            "sha256": manifesto["sha256"],
            "args": args, "kwargs": kwargs, "fonte": str(fonte.relative_to(raiz)),
        }))

    tarefa.run = receber_sem_dominio
    app.worker_main([
        "worker", "-Q", fila, "--pool=solo", "--concurrency=1", "--loglevel=WARNING",
        "--without-gossip", "--without-mingle", "--without-heartbeat",
        f"--hostname=versoes-{servico}@localhost",
    ])


def main():
    if (
        len(sys.argv) < 5 or os.environ.get("GPP_ENSAIO_TEST_DB_NAME") != "test_gpp_plataform"
        or os.environ.get("DB_NAME") != "gpp_config_ensaio_inerte"
    ):
        raise ValueError("Ensaio exige argumentos e banco de testes")
    raiz = Path(sys.argv[1]).resolve()
    manifesto = validar_artefato(raiz, sys.argv[2])
    modo, argumentos = sys.argv[3], sys.argv[4:]
    if raiz != Path.cwd().resolve() or modo not in {"api", "publicar", "worker"}:
        raise ValueError("Raiz/modo do ensaio inválido")
    # Não permitir imports do worktree por executar este runner externo.
    sys.path[0] = str(raiz)
    # Logs são estado de execução, ignorado pelo Git. Cada cópia recebe seu
    # diretório privado; nunca copiar logs ou configurações do ambiente real.
    (raiz / "logs").mkdir(mode=0o700, exist_ok=True)
    import environ  # pylint: disable=import-outside-toplevel

    # Somente neste processo descartável. Impede o ENV_PATH absoluto dos
    # artefatos antigos de ler o .env operacional durante a inicialização.
    environ.Env.read_env = classmethod(lambda *_args, **_kwargs: None)
    if modo == "api":
        if len(argumentos) != 3 or argumentos[0] not in {
            "plataforma_quatro", "carga", "publicacoes", "acoes",
        }:
            raise ValueError("Perfil API de ensaio inválido")
        runner = raiz / "apps/accounts/tests/asgi_ensaio_runner.py"
        sys.argv = [str(runner), *argumentos]
        print(f"ENSAIO_ARTEFATO {manifesto['commit']} {manifesto['sha256']}", flush=True)
        runpy.run_path(str(runner), run_name="__main__")
    else:
        if len(argumentos) != 1 or argumentos[0] not in TAREFAS:
            raise ValueError("Serviço Celery de ensaio inválido")
        os.environ["DJANGO_SETTINGS_MODULE"] = f"config.settings.{argumentos[0]}_piloto"
        _celery(modo, argumentos[0], raiz, manifesto)


if __name__ == "__main__":
    try:
        main()
    except Exception as erro:  # Não imprimir mensagens de driver/segredos.
        print(f"ENSAIO_FALHA {type(erro).__name__}", flush=True)
        for quadro in traceback.extract_tb(erro.__traceback__):
            print(f"ENSAIO_LOCAL {Path(quadro.filename).name}:{quadro.lineno} {quadro.name}", flush=True)
        raise SystemExit(1) from None
