"""Broker e workers descartáveis; nenhuma tarefa/credencial de negócio."""

from contextlib import contextmanager
import json
import os
import socket
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import Mock

from celery import Celery
import pytest
import redis

from scripts import inspecao_filas as inspecao


@contextmanager
def _processo(comando, ambiente, log):
    with log.open("wb") as saida:
        processo = subprocess.Popen(comando, env=ambiente, stdout=saida, stderr=subprocess.STDOUT)
        try:
            yield processo
        finally:
            processo.terminate()
            try:
                processo.wait(timeout=5)
            except subprocess.TimeoutExpired:
                processo.kill()
                processo.wait(timeout=5)


def _aguardar(condicao, processo):
    prazo = time.monotonic() + 15
    while time.monotonic() < prazo and processo.poll() is None:
        if condicao():
            return
        time.sleep(0.1)
    pytest.fail("Recurso descartável não respondeu no prazo; consultar log local protegido")


@pytest.fixture
def broker(tmp_path):
    with socket.socket() as reserva:
        reserva.bind(("127.0.0.1", 0))
        porta = reserva.getsockname()[1]
    assert porta != 6379
    url = f"redis://127.0.0.1:{porta}/0"
    with redis.Redis.from_url(url, socket_timeout=1, socket_connect_timeout=1) as cliente:
        with _processo([
            "redis-server", "--bind", "127.0.0.1", "--port", str(porta),
            "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
        ], os.environ.copy(), tmp_path / "redis.log") as servidor:
            def pronto():
                try:
                    return cliente.ping()
                except redis.RedisError:
                    return False
            _aguardar(pronto, servidor)
            yield url, cliente


@pytest.mark.parametrize("servico,worker", [
    ("iam", "gpp-iam@ensaio"), ("acoes", "gpp-acoes@ensaio"),
    ("carga", "gpp-publicacoes@ensaio"), ("publicacoes", "gpp-carga@ensaio"),
    ("carga", "gpp-carga@*"), ("carga", "gpp-carga@%h"),
    ("carga", "gpp-carga@"), ("carga", "gpp-carga@x\n"), ("carga", None),
])
def test_recusa_destino_sem_consultar_rede(servico, worker, monkeypatch):
    executar = Mock(side_effect=AssertionError("Não executar"))
    monkeypatch.setattr(inspecao.subprocess, "run", executar)
    with pytest.raises(ValueError):
        inspecao.inspecionar_fila(servico, worker)
    executar.assert_not_called()


@pytest.mark.parametrize("url,opcoes", [
    ("redis://externo:6379/0", {}), ("redis://localhost:6379/0", {}),
    ("amqp://127.0.0.1:5672/0", {}), ("redis://127.0.0.1/0", {}),
    ("redis://127.0.0.1:6379", {}), ("redis://127.0.0.1:6379/0?x=1", {}),
    ("redis://127.0.0.1:6379/0", {"sep": ":"}),
    ("redis://127.0.0.1:6379/0", {"priority_steps": [3, 6]}),
    ("redis://127.0.0.1:6379/0", {"priority_steps": [0, True]}),
    ("redis://127.0.0.1:6379/0", {"priority_steps": [0, 3, 3]}),
    ("redis://127.0.0.1:6379/0", {"global_keyprefix": "outro\n"}),
    ("redis://127.0.0.1:6379/0", {"master_name": "sentinel"}),
    ("redis://127.0.0.1:6379/0", []),
])
def test_layout_desconhecido_nao_pode_retornar_fila_vazia(url, opcoes, monkeypatch):
    cliente = Mock(side_effect=AssertionError("Sem I/O"))
    monkeypatch.setattr(redis.Redis, "from_url", cliente)
    with pytest.raises(ValueError):
        inspecao.consultar_fila("carga", "gpp-carga@ensaio", url, opcoes)
    cliente.assert_not_called()


@pytest.mark.parametrize("resposta,esperado", [
    (None, "SEM_RESPOSTA"), ({}, "SEM_RESPOSTA"),
    ([], "SEM_RESPOSTA"), ("segredo", "RESPOSTA_INVALIDA"),
    ({"outro": []}, "RESPOSTA_INVALIDA"),
    ({"gpp-carga@ensaio": []}, "RESPOSTA_INVALIDA"),
    ({"gpp-carga@ensaio": [{"argumento": "segredo"}]}, "RESPOSTA_INVALIDA"),
    ({"gpp-carga@ensaio": [{"name": "carga_org_lot", "exchange": "segredo"}]}, "CONSUMIDOR_CONFIRMADO"),
    ({"gpp-carga@ensaio": [{"name": "pub_institucional"}]}, "FILA_DIVERGENTE"),
    ({"gpp-carga@ensaio": [{"name": "carga_org_lot"}, {"name": "outra"}]}, "FILA_DIVERGENTE"),
])
def test_resposta_de_controle_so_projeta_classificacao(resposta, esperado):
    assert inspecao.projetar_consumidor(resposta, "gpp-carga@ensaio", "carga_org_lot") == esperado


def test_broker_caido_nao_vira_fila_vazia_nem_expoe_credencial(monkeypatch, capsys):
    monkeypatch.setattr(redis.Redis, "from_url", Mock(side_effect=redis.ConnectionError("credencial-interna")))
    resultado = inspecao.consultar_fila(
        "carga", "gpp-carga@ensaio", "redis://usuario:credencial-interna@127.0.0.1:6379/0", {},
    )
    assert resultado["broker"] == "NAO_CONFIRMADO"
    assert resultado["aguardando"] is None
    assert resultado["consumidor"] == "NAO_CONSULTADO"
    assert "credencial-interna" not in json.dumps(resultado) + capsys.readouterr().out


@pytest.mark.parametrize("falha", ["timeout", "oserror", "json", "grande", "retorno", "tipo", "consumidor-lista"])
def test_supervisor_falha_fechado_sem_expor_saida_filha(monkeypatch, falha):
    def executar(argv, **opcoes):
        assert "--amostra-interna" in argv
        assert opcoes["timeout"] == 12 and opcoes["stderr"] == subprocess.DEVNULL
        if falha == "timeout":
            raise subprocess.TimeoutExpired("credencial-interna", 12)
        if falha == "oserror":
            raise OSError("credencial-interna")
        conteudo = b"credencial-interna" * (500 if falha == "grande" else 1)
        if falha == "tipo":
            conteudo = json.dumps({
                "broker": "DISPONIVEL", "aguardando": True, "consumidor": "CONSUMIDOR_CONFIRMADO",
            }).encode()
        if falha == "consumidor-lista":
            conteudo = json.dumps({"broker": "DISPONIVEL", "aguardando": 1, "consumidor": []}).encode()
        opcoes["stdout"].write(conteudo)
        return SimpleNamespace(returncode=1 if falha == "retorno" else 0)
    monkeypatch.setattr(inspecao.subprocess, "run", executar)
    resultado = inspecao.inspecionar_fila("carga", "gpp-carga@ensaio")
    assert resultado["broker"] == "NAO_CONFIRMADO"
    assert "credencial-interna" not in json.dumps(resultado)


def test_supervisor_preserva_broker_quando_worker_nao_responde(monkeypatch):
    def executar(_argv, **opcoes):
        opcoes["stdout"].write(json.dumps({
            "broker": "DISPONIVEL", "aguardando": 7, "consumidor": "SEM_RESPOSTA",
            "segredo": "nao-projetar", "servico": "outro",
        }).encode())
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(inspecao.subprocess, "run", executar)
    assert inspecao.inspecionar_fila("carga", "gpp-carga@ensaio") == {
        "servico": "carga", "fila": "carga_org_lot", "worker": "gpp-carga@ensaio",
        "broker": "DISPONIVEL", "aguardando": 7, "consumidor": "SEM_RESPOSTA",
        "em_execucao": "NAO_AVALIADO",
    }


def test_prazo_externo_mata_filhos_sem_deixar_processo(monkeypatch):
    executar = subprocess.run
    inicio = time.monotonic()
    monkeypatch.setattr(inspecao, "PRAZO_SEGUNDOS", 0.1)

    def lento(_argv, **opcoes):
        opcoes.pop("check")
        return executar([sys.executable, "-c", "import time; time.sleep(60)"], check=False, **opcoes)
    monkeypatch.setattr(inspecao.subprocess, "run", lento)
    assert inspecao.inspecionar_fila("carga", "gpp-carga@ensaio")["broker"] == "NAO_CONFIRMADO"
    assert time.monotonic() - inicio < 3


@pytest.mark.parametrize("servico", ["carga", "publicacoes"])
def test_redis_prioridades_prefixo_fila_alheia_e_unacked_preservados(broker, servico, monkeypatch):
    url, cliente = broker
    fila = inspecao.PERFIS[servico].fila
    opcoes = {"global_keyprefix": "ensaio:", "priority_steps": [0, 2, 9]}
    chaves = [f"ensaio:{fila}", f"ensaio:{fila}{inspecao.SEPARADOR}2", f"ensaio:{fila}{inspecao.SEPARADOR}9"]
    for indice, chave in enumerate(chaves, 1):
        cliente.rpush(chave, *([b"nao-ler-corpo"] * indice))
    cliente.rpush("ensaio:fila_alheia", b"nao-ler-alheio")
    cliente.hset("ensaio:unacked", "id", "nao-ler-reservadas")
    antes = {chave: cliente.lrange(chave, 0, -1) for chave in chaves}
    # Simula só o controle: LLEN/prioridades/prefixo são Redis real.
    monkeypatch.setattr(inspecao, "_consultar_consumidor", Mock(return_value="SEM_RESPOSTA"))
    resultado = inspecao.consultar_fila(servico, f"gpp-{servico}@ensaio", url, opcoes)
    assert resultado["aguardando"] == 6 and resultado["broker"] == "DISPONIVEL"
    assert resultado["em_execucao"] == "NAO_AVALIADO"
    assert {chave: cliente.lrange(chave, 0, -1) for chave in chaves} == antes
    assert cliente.lrange("ensaio:fila_alheia", 0, -1) == [b"nao-ler-alheio"]
    assert cliente.hget("ensaio:unacked", "id") == b"nao-ler-reservadas"


@pytest.mark.parametrize("servico", ["carga", "publicacoes"])
def test_worker_real_divergencia_parada_retorno_e_consumo_sintetico(broker, tmp_path, servico, monkeypatch):
    url, cliente = broker
    fila = inspecao.PERFIS[servico].fila
    worker = f"gpp-{servico}@ensaio"
    for nome in ("CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL"):
        monkeypatch.delenv(nome, raising=False)
    ambiente = {**os.environ, "GPP_ENSAIO_INSPECAO_BROKER": url,
                "GPP_ENSAIO_INSPECAO_WORKER": worker, "GPP_ENSAIO_INSPECAO_FILA": "ensaio_divergente"}
    ambiente.pop("CELERY_CONFIG_MODULE", None)
    # Mesmo com settings inválido no ambiente, o worker não deve ativar Django.
    ambiente["DJANGO_SETTINGS_MODULE"] = "nao_deve_ser_importado"
    ambiente.update({nome: url for nome in (
        "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
    )})
    comando = [sys.executable, "-m", "apps.core.tests.worker_inspecao_runner"]
    cliente.rpush(fila, b"evidencia-sem-worker")
    sem_worker = inspecao.consultar_fila(servico, worker, url, {})
    assert sem_worker["aguardando"] == 1 and sem_worker["consumidor"] == "SEM_RESPOSTA"
    with _processo(comando, ambiente, tmp_path / "worker-divergente.log") as processo:
        _aguardar(
            lambda: inspecao.consultar_fila(servico, worker, url, {})["consumidor"] == "FILA_DIVERGENTE", processo,
        )
        assert cliente.lrange(fila, 0, -1) == [b"evidencia-sem-worker"]
    assert cliente.lpop(fila) == b"evidencia-sem-worker"  # Somente mensagem sintética criada por este teste.
    ambiente["GPP_ENSAIO_INSPECAO_FILA"] = fila
    for rodada in range(2):
        with _processo(comando, ambiente, tmp_path / f"worker-correto-{rodada}.log") as processo:
            _aguardar(
                lambda: inspecao.consultar_fila(servico, worker, url, {})["consumidor"] == "CONSUMIDOR_CONFIRMADO",
                processo,
            )
            # Dispatch explícito de teste: o diagnóstico não publica esta tarefa.
            with Celery("publicador_ensaio", broker=url, set_as_current=False, fixups=[]) as aplicativo:
                aplicativo.send_task("ensaio_inspecao.confirmar", queue=fila, serializer="json")
            _aguardar(lambda numero=rodada: int(cliente.get("ensaio:consumidas") or 0) == numero + 1, processo)
        parado = inspecao.consultar_fila(servico, worker, url, {})
        assert parado["broker"] == "DISPONIVEL" and parado["aguardando"] == 0
        assert parado["consumidor"] == "SEM_RESPOSTA"
    porta = cliente.connection_pool.connection_kwargs["port"]
    for nome in ("worker-divergente.log", "worker-correto-0.log", "worker-correto-1.log"):
        conteudo = (tmp_path / nome).read_bytes()
        assert f":{porta}/0".encode() in conteudo
        assert b":6379/" not in conteudo


@pytest.mark.parametrize("servico", ["carga", "publicacoes"])
def test_perfil_conflitante_nao_carrega_settings(servico, monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "nao_carregar")
    with pytest.raises(ValueError, match="Perfil conflitante"):
        inspecao._consultar_perfil(servico, f"gpp-{servico}@ensaio")  # pylint: disable=protected-access


def test_cli_nao_aceita_comandos_filas_broker_ou_destino_de_outra_app():
    for argumentos in [
        ["carga", "--worker", "gpp-publicacoes@ensaio"],
        ["iam", "--worker", "gpp-iam@ensaio"],
        ["carga", "--worker", "gpp-carga@ensaio", "--purge"],
        ["carga", "--worker", "gpp-carga@ensaio", "--broker", "redis://127.0.0.1:6379/0"],
    ]:
        with pytest.raises(SystemExit) as erro:
            inspecao.main(argumentos)
        assert erro.value.code == 2


@pytest.mark.parametrize("ajuste", ["correto", "read", "write", "exchange", "sobrescrita"])
def test_configuracao_limitada_ao_broker_e_perfil_escolhidos(monkeypatch, ajuste):
    monkeypatch.delenv("DJANGO_SETTINGS_MODULE", raising=False)
    url = "redis://127.0.0.1:32123/0"
    configuracao = SimpleNamespace(CELERY_BROKER_URL=url)
    if ajuste in {"read", "write"}:
        setattr(configuracao, f"CELERY_BROKER_{ajuste.upper()}_URL", "redis://outro:6379/0")
    if ajuste == "exchange":
        configuracao.CELERY_CONTROL_EXCHANGE = "outro"

    class Settings:
        def __getattr__(self, nome):
            if ajuste == "sobrescrita":
                os.environ["DJANGO_SETTINGS_MODULE"] = "perfil_divergente"
            return getattr(configuracao, nome)

    monkeypatch.setitem(sys.modules, "django.conf", SimpleNamespace(settings=Settings()))
    consultar = Mock(return_value={"amostra": "restrita"})
    monkeypatch.setattr(inspecao, "consultar_fila", consultar)
    if ajuste == "correto":
        assert inspecao._consultar_perfil("carga", "gpp-carga@ensaio") == {  # pylint: disable=protected-access
            "amostra": "restrita",
        }
        consultar.assert_called_once_with("carga", "gpp-carga@ensaio", url, {})
    else:
        with pytest.raises(ValueError):
            inspecao._consultar_perfil("carga", "gpp-carga@ensaio")  # pylint: disable=protected-access
        consultar.assert_not_called()


def test_controle_usa_so_active_queues_destino_exato_e_conexao_explicita(monkeypatch):
    conexao = Mock()
    construtor = Mock()
    construtor.return_value.__enter__ = Mock(return_value=conexao)
    construtor.return_value.__exit__ = Mock(return_value=False)
    caixa = Mock()
    caixa.call.return_value = [{"gpp-carga@ensaio": [{"name": "carga_org_lot"}]}]
    fabrica = Mock(return_value=caixa)
    monkeypatch.setattr("kombu.Connection", construtor)
    monkeypatch.setattr("kombu.pidbox.Mailbox", fabrica)
    monkeypatch.setenv("CELERY_BROKER_URL", "amqp://nao-acessar")
    monkeypatch.setenv("CELERY_BROKER_READ_URL", "amqp://nao-acessar")
    monkeypatch.setenv("CELERY_BROKER_WRITE_URL", "amqp://nao-acessar")
    resultado = inspecao._consultar_consumidor(  # pylint: disable=protected-access
        "redis://127.0.0.1:32123/0", {}, "gpp-carga@ensaio", "carga_org_lot",
    )
    assert resultado == "CONSUMIDOR_CONFIRMADO"
    assert construtor.call_args.args == ("redis://127.0.0.1:32123/0",)
    assert fabrica.call_args.kwargs["connection"] is conexao
    caixa.call.assert_called_once_with(["gpp-carga@ensaio"], "active_queues", timeout=2)
    assert fabrica.call_args.kwargs["accept"] == ["json"]


@pytest.mark.parametrize("respostas", [[{}, {}], "invalida"])
def test_controle_rejeita_respostas_ambiguas(monkeypatch, respostas):
    from kombu import Connection  # pylint: disable=import-outside-toplevel

    monkeypatch.setattr(Connection, "__enter__", lambda self: self)
    caixa = Mock()
    caixa.call.return_value = respostas
    monkeypatch.setattr("kombu.pidbox.Mailbox", Mock(return_value=caixa))
    assert inspecao._consultar_consumidor(  # pylint: disable=protected-access
        "redis://127.0.0.1:32123/0", {}, "gpp-carga@ensaio", "carga_org_lot",
    ) == "RESPOSTA_INVALIDA"


def test_cli_filho_nao_expoe_falha_de_settings_e_pai_distingue_saida(monkeypatch, capsys):
    monkeypatch.setattr(inspecao, "_consultar_perfil", Mock(side_effect=ValueError("segredo-local")))
    # Não desabilitar logs da sessão pytest, somente simular o efeito do filho.
    monkeypatch.setattr(inspecao.logging, "disable", Mock())
    assert inspecao.main(["carga", "--worker", "gpp-carga@ensaio", "--amostra-interna"]) == 0
    saida = capsys.readouterr().out
    assert "segredo-local" not in saida
    assert json.loads(saida)["broker"] == "NAO_CONFIRMADO"
    monkeypatch.setattr(inspecao, "inspecionar_fila", Mock(return_value=json.loads(saida)))
    assert inspecao.main(["carga", "--worker", "gpp-carga@ensaio"]) == 1


def test_importar_supervisor_nao_carrega_django_config_ou_dominios():
    codigo = (
        "import sys; import scripts.inspecao_filas; "
        "assert not any(n == 'config' or n.startswith(('django', 'apps.', 'celery', 'kombu', 'redis')) "
        "for n in sys.modules)"
    )
    processo = subprocess.run([sys.executable, "-c", codigo], capture_output=True, timeout=5, check=False)
    assert processo.returncode == 0  # Não projetar stderr de eventual falha de imports.


@pytest.mark.parametrize("variavel", [
    "GPP_ENSAIO_INSPECAO_BROKER", "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL",
    "CELERY_BROKER_WRITE_URL", "CELERY_CONFIG_MODULE",
])
def test_runner_recusa_destino_operacional_antes_de_iniciar_worker(variavel):
    url = "redis://127.0.0.1:32123/0"
    ambiente = {**os.environ, "GPP_ENSAIO_INSPECAO_BROKER": url,
                "GPP_ENSAIO_INSPECAO_WORKER": "gpp-carga@ensaio",
                "GPP_ENSAIO_INSPECAO_FILA": "carga_org_lot",
                "CELERY_BROKER_URL": url, "CELERY_BROKER_READ_URL": url, "CELERY_BROKER_WRITE_URL": url}
    ambiente.pop("CELERY_CONFIG_MODULE", None)
    ambiente[variavel] = "redis://127.0.0.1:6379/0"
    processo = subprocess.run(
        [sys.executable, "-m", "apps.core.tests.worker_inspecao_runner"],
        env=ambiente, capture_output=True, timeout=5, check=False,
    )
    assert processo.returncode != 0
    assert b"Destino n\xc3\xa3o permitido" in processo.stderr
    assert b"transport:" not in processo.stdout
