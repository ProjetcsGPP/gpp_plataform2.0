"""Executa worker ou Beat do piloto apenas com broker e banco de testes."""

import os
import sys
import time
from urllib.parse import urlparse


def main():  # pylint: disable=too-many-statements,too-many-branches,too-many-locals
    modos = {
        "worker",
        "worker-carga",
        "beat",
        "beat-duplo",
        "publicar-longa",
        "publicar-pings",
        "publicar-real-carga",
        "publicar-real-publicacoes",
        "beat-recuperacao-edocs",
        "beat-recuperacao-carga",
        "publicar-processamento-carga",
    }
    if len(sys.argv) != 2 or sys.argv[1] not in modos:
        raise SystemExit("Modo de ensaio Celery inválido")
    modo = sys.argv[1]
    if os.environ.get("GPP_ENSAIO_TEST_DB_NAME") != "test_gpp_plataform":
        raise SystemExit("Ensaio Celery exige test_gpp_plataform")
    broker = os.environ.get("GPP_ENSAIO_BROKER_URL", "")
    destino = urlparse(broker)
    destino_local = (
        destino.scheme == "redis" and destino.hostname == "127.0.0.1"
        and destino.port not in {None, 6379} and destino.path == "/0"
    )
    if (
        not destino_local
        or any((destino.username is not None, destino.password is not None, destino.query, destino.fragment))
        or broker != os.environ.get("CELERY_BROKER_URL")
        or any(os.environ.get(chave, broker) != broker for chave in (
            "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
        ))
    ):
        raise SystemExit("Ensaio Celery exige Redis temporário em loopback")

    import redis  # pylint: disable=import-outside-toplevel

    perfis = {
        "worker": "config.settings.publicacoes_piloto",
        "worker-carga": "config.settings.carga_piloto",
        "beat": "config.settings.plataforma_separada_piloto",
        "beat-duplo": "config.settings.plataforma_separada_piloto",
        "beat-recuperacao-edocs": "config.settings.plataforma_separada_piloto",
        "beat-recuperacao-carga": "config.settings.plataforma_separada_piloto",
        "publicar-longa": "config.settings.publicacoes_piloto",
        "publicar-pings": "config.settings.publicacoes_piloto",
        "publicar-real-carga": "config.settings.carga_piloto",
        "publicar-processamento-carga": "config.settings.carga_piloto",
        "publicar-real-publicacoes": "config.settings.publicacoes_piloto",
    }
    os.environ["DJANGO_SETTINGS_MODULE"] = perfis[modo]

    from django.conf import settings  # pylint: disable=import-outside-toplevel

    if settings.DATABASES["default"]["NAME"] == "test_gpp_plataform":
        raise SystemExit("Banco de testes não pode coincidir com o banco normal")
    settings.DATABASES["default"]["NAME"] = "test_gpp_plataform"
    settings.CELERY_BROKER_URL = broker
    settings.CELERY_BROKER_READ_URL = broker
    settings.CELERY_BROKER_WRITE_URL = broker
    # read_env pode sobrescrever o ambiente inicial do filho. O destino já
    # validado do ensaio prevalece aqui nos três canais, sem editar o .env.
    for chave in ("CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"):
        os.environ[chave] = broker
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_TASK_IGNORE_RESULT = True
    if os.environ.get("GPP_ENSAIO_VISIBILITY_TIMEOUT"):
        settings.CELERY_BROKER_TRANSPORT_OPTIONS = {
            "visibility_timeout": int(os.environ["GPP_ENSAIO_VISIBILITY_TIMEOUT"]),
        }
    if modo.startswith("beat"):
        # Agenda exclusiva do ensaio; nunca inicia outros jobs reais.
        tarefa_agendada = {
            "beat-recuperacao-edocs": "pub_institucional.recuperar_coletas_mensais_edocs",
            "beat-recuperacao-carga": "carga_org_lot.monitorar_envios_organograma",
        }.get(modo, "ensaio.publicacoes.ping")
        fila_agendada = (
            "carga_org_lot" if modo == "beat-recuperacao-carga" else "pub_institucional"
        )
        settings.CELERY_BEAT_SCHEDULE = {
            "ensaio-publicacoes": {
                "task": tarefa_agendada,
                "schedule": 1.0,
                "options": {"queue": fila_agendada},
            },
        }
        if modo == "beat-duplo":
            settings.CELERY_BEAT_SCHEDULE["ensaio-ping-carga"] = {
                "task": "ensaio.carga.ping",
                "schedule": 1.0,
                "options": {"queue": "carga_org_lot"},
            }

    from config.celery import app  # pylint: disable=import-outside-toplevel

    if app.conf.broker_url != broker:
        raise SystemExit("Celery não está conectado ao Redis temporário do ensaio")
    for conexao in (app.connection_for_read(), app.connection_for_write()):
        if not (
            conexao.transport.driver_type == "redis"
            and conexao.hostname == "127.0.0.1" and conexao.port == destino.port
            and conexao.virtual_host == "0" and not conexao.userid and not conexao.password
        ):
            raise SystemExit("Conexão Celery efetiva fora do Redis temporário do ensaio")
    if os.environ.get("GPP_ENSAIO_VISIBILITY_TIMEOUT"):
        esperado = int(os.environ["GPP_ENSAIO_VISIBILITY_TIMEOUT"])
        if app.conf.broker_transport_options.get("visibility_timeout") != esperado:
            raise SystemExit("Visibility timeout do ensaio não foi aplicado")

    @app.task(name="ensaio.publicacoes.ping")
    def ping_sintetico():
        """Marca processamento exclusivamente no Redis temporário do ensaio."""
        time.sleep(float(os.environ.get("GPP_ENSAIO_PING_ATRASO", "0")))
        cliente = redis.Redis.from_url(broker)
        cliente.incr("ensaio:publicacoes:processados")
        identificador = os.environ.get("GPP_ENSAIO_WORKER_ID")
        if identificador:
            cliente.incr(f"ensaio:publicacoes:worker:{identificador}")

    @app.task(name="ensaio.carga.ping")
    def ping_carga_sintetico():
        """Marca processamento da Carga somente no broker descartável."""
        redis.Redis.from_url(broker).incr("ensaio:carga:processados")

    @app.task(name="ensaio.publicacoes.longa", acks_late=True)
    def tarefa_longa_sintetica():
        """Simula queda após recebimento, antes da confirmação ao broker."""
        cliente = redis.Redis.from_url(broker)
        cliente.incr("ensaio:publicacoes:longa:iniciadas")
        time.sleep(float(os.environ.get("GPP_ENSAIO_LONGA_SEGUNDOS", "0")))
        cliente.incr("ensaio:publicacoes:longa:concluidas")

    tarefas_reais = {
        "carga": ("carga_org_lot.monitorar_envios_organograma", "carga_org_lot"),
        "publicacoes": (
            "pub_institucional.recuperar_coletas_mensais_edocs",
            "pub_institucional",
        ),
    }
    if modo == "publicar-longa":
        app.send_task("ensaio.publicacoes.longa", queue="pub_institucional")
    elif modo == "publicar-pings":
        for _ in range(20):
            app.send_task("ensaio.publicacoes.ping", queue="pub_institucional")
    elif modo == "publicar-processamento-carga":
        envio_id = os.environ.get("GPP_ENSAIO_ENVIO_ID", "")
        if not envio_id.isdigit():
            raise SystemExit("Envio de ensaio inválido")
        app.send_task(
            "carga_org_lot.processar_envio_organograma",
            args=[int(envio_id)],
            queue="carga_org_lot",
        )
    elif modo.startswith("publicar-real-"):
        nome, fila = tarefas_reais[modo.removeprefix("publicar-real-")]
        app.send_task(nome, queue=fila)
    elif modo in {"worker", "worker-carga"}:
        app.loader.import_default_modules()
        tarefas = set(app.tasks)
        carga = modo == "worker-carga"
        propria = (
            "carga_org_lot.processar_envio_organograma"
            if carga
            else "pub_institucional.processar_coleta_mensal_edocs"
        )
        indevido = "pub_institucional." if carga else "carga_org_lot."
        fila = "carga_org_lot" if carga else "pub_institucional"
        if propria not in tarefas:
            raise SystemExit(f"Worker não registrou tarefa de {fila}")
        if any(nome.startswith(indevido) for nome in tarefas):
            raise SystemExit(f"Worker de {fila} registrou tarefa de outra app")
        if os.environ.get("GPP_ENSAIO_INTERCEPTAR_TAREFA_REAL") == "1":
            # O ensaio interrompe o worker antes de qualquer lógica de domínio.
            # Preserva a configuração de ACK da própria tarefa de produção.
            nome_real, fila_real = tarefas_reais["carga" if carga else "publicacoes"]
            if fila_real != fila or nome_real not in tarefas:
                raise SystemExit("Tarefa real de ensaio não registrada")
            tarefa_real = app.tasks[nome_real]

            def interromper_antes_do_dominio(*_args, **_kwargs):
                cliente_ensaio = redis.Redis.from_url(broker)
                cliente_ensaio.set(f"ensaio:{fila}:real:pid", os.getpid())
                cliente_ensaio.set(f"ensaio:{fila}:real:ppid", os.getppid())
                cliente_ensaio.incr(f"ensaio:{fila}:real:iniciadas")
                time.sleep(30)

            tarefa_real.run = interromper_antes_do_dominio
        if os.environ.get("GPP_ENSAIO_INTERCEPTAR_PROCESSAMENTO_EDOCS") == "1":
            if carga:
                raise SystemExit("Interceptação E-Docs exige worker de Publicações")

            def processamento_edocs_sem_rede(*_args, **_kwargs):
                redis.Redis.from_url(broker).incr("ensaio:edocs:processar:recebidas")

            app.tasks[propria].run = processamento_edocs_sem_rede
        if os.environ.get("GPP_ENSAIO_OBSERVAR_RECUPERACAO_EDOCS") == "1":
            if carga:
                raise SystemExit("Observação E-Docs exige worker de Publicações")
            tarefa_recuperacao = app.tasks[
                "pub_institucional.recuperar_coletas_mensais_edocs"
            ]
            recuperar_original = tarefa_recuperacao.run

            def observar_recuperacao(*args, **kwargs):
                redis.Redis.from_url(broker).incr("ensaio:edocs:recuperacoes")
                return recuperar_original(*args, **kwargs)

            tarefa_recuperacao.run = observar_recuperacao
        if carga and os.environ.get("GPP_ENSAIO_PRODEST_SEM_REDE") == "1":
            from apps.carga_org_lot import tasks as tarefas_carga  # pylint: disable=import-outside-toplevel
            from apps.carga_org_lot.services import (
                organogram_submission,
            )  # pylint: disable=import-outside-toplevel

            usuario_ensaio = os.environ.get("GPP_ENSAIO_USUARIO_ID", "")
            if not usuario_ensaio.isdigit() or int(usuario_ensaio) < 1:
                raise SystemExit("Ensaio PRODEST exige solicitante identificado")
            if not settings.CARGA_IAM_ATIVIDADES_REMOTAS_ATIVAS:
                raise SystemExit("Ensaio PRODEST exige guarda IAM de atividades ativa")

            def autorizar_atividade_sem_rede(*, usuario_id, permissao, correlacao):
                if not (
                    usuario_id == int(usuario_ensaio)
                    and permissao == "change_importacaoplanilha"
                    and correlacao == f"envio-org-{os.environ.get('GPP_ENSAIO_ENVIO_ID')}"
                ):
                    raise AssertionError("Identidade/ação divergente no ensaio de atividade")
                redis.Redis.from_url(broker).incr("ensaio:carga:iam:decisoes")
                return {
                    "usuario_id": usuario_id, "versao_autorizacao": 1,
                    "decisao_id": "decisao-sintetica-recuperacao-carga",
                }

            # Somente o transporte de decisão é substituído neste processo
            # descartável; a task continua invocando sua guarda real. O contrato
            # HTTP/revogação é comprovado nos testes específicos de IAM.
            tarefas_carga.decidir_atividade_remota = autorizar_atividade_sem_rede

            class ClienteProdestEnsaio:  # pylint: disable=too-few-public-methods
                """Substitui o cliente externo somente no processo descartável."""

                def __init__(self, **kwargs):
                    if str(kwargs.get("submission_id")) != os.environ.get(
                        "GPP_ENSAIO_ENVIO_ID"
                    ):
                        raise AssertionError("Envio alheio ao ensaio")

                def submit_organogram(self, *_args, **_kwargs):
                    redis.Redis.from_url(broker).incr("ensaio:carga:prodest:chamadas")
                    if os.environ.get("GPP_ENSAIO_INTERROMPER_FILHO_PRODEST") == "1":
                        os._exit(73)  # pylint: disable=protected-access
                    raise AssertionError("Reenvio externo inesperado no ensaio")

            organogram_submission.CargaRHClient = ClienteProdestEnsaio
        marcador = (
            "ENSAIO_REGISTRO_CARGA_ORG_LOT_EXCLUSIVO"
            if carga
            else "ENSAIO_REGISTRO_PUBLICACOES_EXCLUSIVO"
        )
        print(marcador, flush=True)
        identificador = os.environ.get("GPP_ENSAIO_WORKER_ID", "0")
        if not identificador.isdigit():
            raise SystemExit("ID de worker de ensaio inválido")
        pool = os.environ.get("GPP_ENSAIO_WORKER_POOL", "solo")
        if pool not in {"solo", "prefork"}:
            raise SystemExit("Pool de worker de ensaio inválido")
        app.worker_main(
            [
                "worker",
                "-Q",
                fila,
                f"--pool={pool}",
                "--concurrency=1",
                "--loglevel=WARNING",
                f"--hostname={fila}-ensaio-{identificador}@localhost",
                "--without-gossip",
                "--without-mingle",
                "--without-heartbeat",
            ]
        )
    else:
        agenda = os.environ["GPP_ENSAIO_BEAT_SCHEDULE_FILE"]
        app.start(
            ["beat", "--loglevel=WARNING", "--schedule", agenda, "--max-interval", "1"]
        )


if __name__ == "__main__":
    main()
