"""Publicador/worker exclusivos do ensaio E-Docs, sem IAM ou API externa reais."""

import os
import sys
from urllib.parse import urlsplit
from uuid import UUID


def _destino_ensaio():
    broker = os.environ.get("GPP_ENSAIO_BROKER_URL", "")
    destino = urlsplit(broker)
    if not (
        os.environ.get("GPP_ENSAIO_TEST_DB_NAME") == "test_gpp_plataform"
        and destino.scheme == "redis" and destino.hostname == "127.0.0.1"
        and destino.port not in {None, 6379} and destino.path == "/0"
        and destino.username is None and destino.password is None
        and all(os.environ.get(variavel) == broker for variavel in (
            "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
        ))
    ):
        raise ValueError("Ensaio exige banco de testes e Redis descartável exclusivo")
    return broker, destino


def main():  # pylint: disable=too-many-locals,too-many-statements,import-outside-toplevel
    if len(sys.argv) != 2 or sys.argv[1] not in {"publicar", "worker"}:
        raise ValueError("Modo de ensaio inválido")
    broker, destino = _destino_ensaio()
    identificador = str(UUID(os.environ["GPP_ENSAIO_COLETA_ID"]))
    usuario_id = int(os.environ["GPP_ENSAIO_USUARIO_ID"])
    if usuario_id < 1:
        raise ValueError("Solicitante de ensaio inválido")
    os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings.publicacoes_piloto"
    import django
    from django.conf import settings

    if settings.DATABASES["default"]["NAME"] == "test_gpp_plataform":
        raise ValueError("Banco operacional não pode coincidir com o banco de teste")
    settings.DATABASES["default"]["NAME"] = "test_gpp_plataform"
    settings.CELERY_BROKER_URL = broker
    settings.CELERY_BROKER_READ_URL = broker
    settings.CELERY_BROKER_WRITE_URL = broker
    settings.CELERY_TASK_ALWAYS_EAGER = False
    settings.CELERY_TASK_IGNORE_RESULT = True
    settings.CELERY_BROKER_TRANSPORT_OPTIONS = {"socket_connect_timeout": 0.25, "socket_timeout": 1}
    settings.CELERY_BEAT_SCHEDULE = {}
    settings.CHANNEL_LAYERS = {"default": {"BACKEND": "channels.layers.InMemoryChannelLayer"}}
    settings.CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
    settings.EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
    settings.LOGGING = {
        "version": 1, "disable_existing_loggers": False,
        "handlers": {"console": {"class": "logging.StreamHandler"}},
        "root": {"handlers": ["console"], "level": "WARNING"},
    }
    django.setup()
    from config.celery import app
    from apps.pub_institucional.models import ColetaMensalEdocs

    conexao = app.connection_for_write()
    if not (
        app.conf.broker_url == broker and conexao.transport.driver_type == "redis"
        and conexao.hostname == "127.0.0.1" and conexao.port == destino.port
    ):
        raise ValueError("Conexão efetiva não é o Redis descartável")
    if ColetaMensalEdocs.objects.get(pk=identificador).criado_por_id != usuario_id:
        raise ValueError("Solicitante difere da coleta de ensaio")
    nome = "pub_institucional.processar_coleta_mensal_edocs"
    if sys.argv[1] == "publicar":
        app.send_task(nome, args=[identificador], queue="pub_institucional", retry=False)
        app.close()
        return

    import redis
    from apps.pub_institucional.services import edocs_mensal
    from apps.pub_institucional.tests.test_edocs_mensal import ClienteEdocsMensalSimulado
    from common.services.cliente_iam import PermissaoIAMNegada

    if not settings.PUBLICACOES_IAM_ATIVIDADES_REMOTAS_ATIVAS:
        raise ValueError("Worker de ensaio exige guarda IAM ativa")
    cliente = redis.Redis.from_url(broker)

    def decidir_sem_rede(**dados):
        if not (
            dados["usuario_id"] == usuario_id and dados["correlacao"] == identificador
            and dados["permissao"] == "solicitar_coleta_mensal_edocs"
        ):
            raise ValueError("Decisão divergente do alvo de ensaio")
        cliente.incr("ensaio:despacho:iam:decisoes")
        if os.environ.get("GPP_ENSAIO_AUTORIZACAO_REVOGADA") == "1":
            raise PermissaoIAMNegada("revogacao-sintetica")
        return {"decisao_id": "ensaio-despacho", "versao_autorizacao": 1}

    class ClienteSemRede(ClienteEdocsMensalSimulado):
        """Todos os métodos herdados retornam somente JSONs sintéticos."""

        def listar_patriarcas(self):
            cliente.incr("ensaio:despacho:edocs:catalogos")
            return super().listar_patriarcas()

    edocs_mensal.decidir_atividade_remota = decidir_sem_rede
    edocs_mensal.ClienteEdocs = ClienteSemRede
    app.loader.import_default_modules()
    if nome not in app.tasks or any(tarefa.startswith("carga_org_lot.") for tarefa in app.tasks):
        raise ValueError("Registro de tarefas não é exclusivo de Publicações")
    executar_original = app.tasks[nome].run

    def executar_observado(coleta_id):
        if str(coleta_id) != identificador:
            raise ValueError("Coleta alheia ao ensaio")
        try:
            return executar_original(coleta_id)
        finally:
            cliente.incr("ensaio:despacho:execucoes:terminadas")

    app.tasks[nome].run = executar_observado
    try:
        app.worker_main([
            "worker", "-Q", "pub_institucional", "--pool=solo", "--concurrency=1",
            "--loglevel=WARNING", "--hostname=despacho-edocs-ensaio@localhost",
            "--without-gossip", "--without-mingle", "--without-heartbeat",
        ])
    finally:
        cliente.close()
        app.close()


if __name__ == "__main__":
    try:
        main()
    except Exception:  # pylint: disable=broad-exception-caught
        # Nunca imprimir configuração ou conninfo em erros do publicador/DB.
        print("Ensaio não concluído; verificar guardas e recursos descartáveis.", file=sys.stderr)
        raise SystemExit(1) from None
