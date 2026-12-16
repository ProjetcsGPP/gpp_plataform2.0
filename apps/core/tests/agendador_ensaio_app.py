"""App Celery exclusivamente para Beat real com agenda vazia e sem Django."""

import os
import sys
from urllib.parse import urlsplit

from celery import Celery


url = os.environ["GPP_ENSAIO_AGENDADOR_BROKER"]
partes = urlsplit(url)
if not (
    partes.scheme == "redis" and partes.hostname == "127.0.0.1"
    and partes.port and partes.port != 6379 and partes.path == "/0"
    and not partes.username and not partes.password
    and not os.environ.get("DJANGO_SETTINGS_MODULE") and not os.environ.get("CELERY_CONFIG_MODULE")
    and all(os.environ.get(nome, url) == url for nome in (
        "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
    ))
):
    raise ValueError("Destino não permitido ao Beat de ensaio")

aplicativo = Celery("ensaio_agendador", broker=url, set_as_current=False, fixups=[])
aplicativo.conf.update(beat_schedule={}, result_expires=0, task_ignore_result=True)
if (
    aplicativo.conf.broker_url != url or aplicativo.conf.broker_read_url != url
    or aplicativo.conf.broker_write_url != url or "config" in sys.modules or "django.conf" in sys.modules
):
    raise ValueError("Beat de ensaio não está isolado")
