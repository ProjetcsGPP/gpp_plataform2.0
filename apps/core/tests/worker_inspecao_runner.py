"""Worker sintético exclusivo dos ensaios; não inicializa Django/domínios."""

import os
import sys
from urllib.parse import urlsplit

from celery import Celery
import redis


def main():
    """Recusa broker padrão e aceita só filas de ensaio/preflight."""
    url = os.environ["GPP_ENSAIO_INSPECAO_BROKER"]
    partes = urlsplit(url)
    fila = os.environ["GPP_ENSAIO_INSPECAO_FILA"]
    worker = os.environ["GPP_ENSAIO_INSPECAO_WORKER"]
    if not (
        partes.scheme == "redis" and partes.hostname == "127.0.0.1"
        and partes.port and partes.port != 6379 and partes.path == "/0"
        and not partes.username and not partes.password
        and fila in {"carga_org_lot", "pub_institucional", "ensaio_divergente"}
        and worker in {"gpp-carga@ensaio", "gpp-publicacoes@ensaio"}
        and all(os.environ.get(nome, url) == url for nome in (
            "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
        ))
        and not os.environ.get("CELERY_CONFIG_MODULE")
    ):
        raise ValueError("Destino não permitido ao runner de ensaio")
    # O fixup Django do Celery lê DJANGO_SETTINGS_MODULE e pode carregar .env
    # com override, trocando o broker mesmo após a guarda acima. Não habilitar
    # integração Django neste worker puramente sintético.
    aplicativo = Celery("ensaio_inspecao", broker=url, set_as_current=False, fixups=[])
    aplicativo.conf.update(
        task_ignore_result=True, accept_content=["json"], task_serializer="json",
        worker_prefetch_multiplier=1, broker_connection_retry_on_startup=False,
    )
    if (
        aplicativo.conf.broker_url != url or aplicativo.conf.broker_read_url != url
        or aplicativo.conf.broker_write_url != url
        or any(nome == "config" or nome == "django.conf" or nome.startswith("apps.")
               and nome not in {"apps.core", "apps.core.tests"} for nome in sys.modules)
    ):
        raise ValueError("Configuração efetiva do ensaio não está isolada")

    @aplicativo.task(name="ensaio_inspecao.confirmar")
    def confirmar():
        with redis.Redis.from_url(url) as cliente:
            cliente.incr("ensaio:consumidas")

    aplicativo.worker_main([
        "worker", "--pool=solo", "--concurrency=1", "--loglevel=WARNING",
        "--without-gossip", "--without-mingle", "--without-heartbeat",
        "--hostname", worker, "-Q", fila,
    ])


if __name__ == "__main__":
    main()
