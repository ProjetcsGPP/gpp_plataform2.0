"""Inspeção local sem configuração; locks e HTTP reais em recursos próprios."""

from contextlib import contextmanager
from dataclasses import replace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import fcntl
import json
import os
import select
import subprocess
import sys
from threading import Thread
from unittest.mock import Mock

import pytest
import requests

from scripts import executar_servico_isolado as entrada
from scripts import inspecao_servicos as inspecao
from scripts.perfis_execucao import CAMINHOS_IAM, PERFIS


COMPONENTES = [
    ("iam", "api"), ("iam", "beat"), ("carga", "api"), ("carga", "worker"),
    ("publicacoes", "api"), ("publicacoes", "worker"), ("acoes", "api"),
]


@contextmanager
def _http(respostas):
    recebidas = []

    class Servidor(BaseHTTPRequestHandler):
        def do_GET(self):  # pylint: disable=invalid-name
            recebidas.append((self.path, dict(self.headers)))
            status, corpo, headers = respostas[self.path]
            self.send_response(status)
            self.send_header("Content-Length", str(len(corpo)))
            for nome, valor in headers.items():
                self.send_header(nome, valor)
            self.end_headers()
            try:
                self.wfile.write(corpo)
            except (BrokenPipeError, ConnectionResetError):
                pass  # Cliente fecha deliberadamente conteúdo fora do limite.

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Servidor) as servidor:
        thread = Thread(target=servidor.serve_forever, daemon=True)
        thread.start()
        try:
            yield servidor.server_port, recebidas
        finally:
            servidor.shutdown()
            thread.join(timeout=5)


def _resposta(servico, status="ok", codigo=200, **headers):
    return codigo, json.dumps({"status": status, "service": servico, "segredo": "nao-projetar"}).encode(), headers


def test_reserva_ausente_nao_cria_diretorio_ou_arquivo(tmp_path):
    destino = tmp_path / "inexistente"
    assert inspecao.inspecionar_reserva(destino, "iam-beat") == "AUSENTE"
    assert not destino.exists()


def test_reserva_livre_preserva_conteudo_modo_inode_e_nao_bloqueia_partida(tmp_path):
    arquivo = tmp_path / "iam-beat.lock"
    arquivo.write_bytes(b"evidencia-preservada")
    arquivo.chmod(0o600)
    antes = arquivo.stat()
    assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "LIVRE"
    assert arquivo.read_bytes() == b"evidencia-preservada"
    assert arquivo.stat().st_ino == antes.st_ino
    assert arquivo.stat().st_mode == antes.st_mode
    descritor = entrada.reservar_componente(tmp_path, "iam-beat")
    try:
        assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "ATIVA"
    finally:
        os.close(descritor)
    assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "LIVRE"


def test_leitores_de_status_nao_se_confundem_com_componente_ativo(tmp_path):
    arquivo = tmp_path / "iam-beat.lock"
    arquivo.touch(mode=0o600)
    descritor = os.open(arquivo, os.O_RDONLY)
    try:
        fcntl.flock(descritor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "LIVRE"
    finally:
        os.close(descritor)


@pytest.mark.parametrize("tipo", ["pasta", "symlink-pasta", "arquivo", "symlink", "hardlink", "fifo", "diretorio"])
def test_reserva_insegura_nao_e_apagada_ou_corrigida(tmp_path, tipo):
    pasta = tmp_path
    arquivo = pasta / "iam-beat.lock"
    if tipo == "pasta":
        pasta.chmod(0o755)
    elif tipo == "symlink-pasta":
        pasta = tmp_path / "atalho"
        pasta.symlink_to(tmp_path, target_is_directory=True)
    elif tipo == "arquivo":
        arquivo.touch(mode=0o644)
    elif tipo in {"symlink", "hardlink"}:
        alvo = tmp_path / "alvo"
        alvo.touch(mode=0o600)
        if tipo == "symlink":
            arquivo.symlink_to(alvo)
        else:
            os.link(alvo, arquivo)
    elif tipo == "fifo":
        os.mkfifo(arquivo, mode=0o600)
    else:
        arquivo.mkdir(mode=0o700)
    assert inspecao.inspecionar_reserva(pasta, "iam-beat") == "INSEGURA"
    assert pasta.exists()
    if tipo not in {"pasta", "symlink-pasta"}:
        assert arquivo.exists()


@pytest.mark.parametrize("nome", ["../iam", "", "/tmp/alvo", "iam/beat", "iam\nbeat"])
def test_nome_nao_permitido_e_recusado(tmp_path, nome):
    with pytest.raises(ValueError, match="Nome de componente"):
        inspecao.inspecionar_reserva(tmp_path, nome)


def test_reserva_ativa_de_exec_real_se_torna_livre_apos_sigterm(tmp_path):
    codigo = (
        "import os,sys; from pathlib import Path; "
        "from scripts.executar_servico_isolado import reservar_componente; "
        "fd=reservar_componente(Path(sys.argv[1]), 'iam-beat'); "
        "os.execv(sys.executable, [sys.executable, '-c', \"print('pronto',flush=True); input()\"])"
    )
    with subprocess.Popen(
        [sys.executable, "-c", codigo, str(tmp_path)], stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True,
    ) as processo:
        try:
            assert select.select([processo.stdout], [], [], 5)[0]
            assert processo.stdout.readline().strip() == "pronto"
            assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "ATIVA"
        finally:
            processo.terminate()
            processo.wait(timeout=5)
    assert inspecao.inspecionar_reserva(tmp_path, "iam-beat") == "LIVRE"


@pytest.mark.parametrize("servico,componente", COMPONENTES)
def test_status_nao_carrega_settings_nem_abre_rede_ou_muda_ambiente(
    tmp_path, monkeypatch, capsys, servico, componente,
):
    destino = tmp_path / "ausente"
    monkeypatch.setattr(entrada, "DIRETORIO", destino)
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(side_effect=AssertionError))
    monkeypatch.setattr(entrada.os, "execv", Mock(side_effect=AssertionError))
    monkeypatch.setattr(inspecao.requests, "Session", Mock(side_effect=AssertionError))
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "configuracao.incompativel")
    assert entrada.main([servico, componente, "--status"]) == 1
    assert json.loads(capsys.readouterr().out) == {
        "servico": servico, "componente": componente, "reserva_local": "AUSENTE",
    }
    assert not destino.exists()
    assert os.environ["DJANGO_SETTINGS_MODULE"] == "configuracao.incompativel"


@pytest.mark.parametrize("servico,componente", COMPONENTES)
def test_reserva_ativa_tem_exit_zero_sem_promover_saude_do_componente(
    servico, componente, tmp_path, monkeypatch, capsys,
):
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path)
    descritor = entrada.reservar_componente(tmp_path, f"{servico}-{componente}")
    try:
        assert entrada.main([servico, componente, "--status"]) == 0
    finally:
        os.close(descritor)
    resultado = json.loads(capsys.readouterr().out)
    assert resultado["reserva_local"] == "ATIVA"
    assert "http" not in resultado
    assert "saudavel" not in resultado


def test_status_em_processo_novo_nao_importa_django_config_ou_env(tmp_path):
    codigo = (
        "import sys; from pathlib import Path; "
        "from scripts import executar_servico_isolado as entrada; "
        "entrada.DIRETORIO=Path(sys.argv[1]); "
        "saida=entrada.main(['iam','beat','--status']); "
        "assert 'django.conf' not in sys.modules; "
        "assert 'config' not in sys.modules; "
        "assert 'environ' not in sys.modules; sys.exit(saida)"
    )
    destino = tmp_path / "ausente"
    ambiente = {nome: os.environ[nome] for nome in ("PATH", "LANG") if nome in os.environ}
    ambiente["DJANGO_SETTINGS_MODULE"] = "configuracao.inexistente"
    resultado = subprocess.run(
        [sys.executable, "-c", codigo, str(destino)], env=ambiente,
        capture_output=True, text=True, timeout=10, check=False,
    )
    assert resultado.returncode == 1
    assert json.loads(resultado.stdout)["reserva_local"] == "AUSENTE"
    assert not destino.exists()


@pytest.mark.parametrize("argumentos", [
    ["iam", "beat", "--status", "--consultar-http"],
    ["carga", "api", "--consultar-http"],
    ["publicacoes", "api", "--status", "--executar"],
    ["acoes", "api", "--status", "--verificar"],
])
def test_http_ou_modo_incompativel_nao_inicia_nada(argumentos, monkeypatch):
    monkeypatch.setattr(entrada, "inspecionar_componente", Mock(side_effect=AssertionError))
    with pytest.raises(SystemExit) as erro:
        entrada.main(argumentos)
    assert erro.value.code == 2


@pytest.mark.parametrize("servico", inspecao.SERVICOS_HTTP.values())
@pytest.mark.parametrize("caminho,status,esperado", [
    ("/api/health/", "ok", "VIVO"), ("/api/ready/", "pronto", "PRONTO"),
])
def test_probes_reais_validam_identidade_por_servico(servico, caminho, status, esperado):
    with _http({caminho: _resposta(servico, status)}) as (porta, recebidas):
        resultado = inspecao.consultar_probe(porta, caminho, servico)
    assert resultado["situacao"] == esperado
    assert resultado["status_http"] == 200
    assert resultado["duracao_ms"] >= 0
    assert len(recebidas) == 1
    assert "nao-projetar" not in json.dumps(resultado)


def test_http_nao_usa_proxy_netrc_cookie_ou_redirecionamento(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:1")
    monkeypatch.setenv("HTTPS_PROXY", "http://127.0.0.1:1")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.setattr(requests.sessions, "get_netrc_auth", Mock(side_effect=AssertionError))
    respostas = {
        "/api/health/": _resposta("plataforma", **{"Set-Cookie": "sessao=nao-enviar"}),
        "/api/ready/": (302, b"", {"Location": "http://externo.invalid/segredo"}),
    }
    with _http(respostas) as (porta, recebidas):
        assert inspecao.consultar_probe(porta, "/api/health/", "plataforma")["situacao"] == "VIVO"
        resultado = inspecao.consultar_probe(porta, "/api/ready/", "plataforma")
    assert resultado["situacao"] == "RESPOSTA_INVALIDA"
    assert resultado["status_http"] == 302
    assert len(recebidas) == 2
    for _, headers in recebidas:
        assert "Cookie" not in headers
        assert "Authorization" not in headers
    assert "segredo" not in json.dumps(resultado)


@pytest.mark.parametrize("resposta", [
    (200, b"[]", {}), (200, b"invalido", {}), (200, b"\xff", {}),
    (200, b"x" * 4097, {}), (200, b"nao-descompactar", {"Content-Encoding": "gzip"}),
    _resposta("outro-servico"), _resposta("plataforma", "indisponivel"),
    _resposta("plataforma", "pronto", 503),
])
def test_resposta_invalida_nao_revela_corpo_e_nao_finge_prontidao(resposta):
    with _http({"/api/ready/": resposta}) as (porta, _):
        resultado = inspecao.consultar_probe(porta, "/api/ready/", "plataforma")
    assert resultado["situacao"] == "RESPOSTA_INVALIDA"
    assert set(resultado) == {"situacao", "status_http", "duracao_ms"}


def test_cli_reporta_banco_indisponivel_sem_confundir_com_queda_do_processo(tmp_path, monkeypatch, capsys):
    respostas = {
        "/api/health/": _resposta("pub_institucional"),
        "/api/ready/": _resposta("pub_institucional", "indisponivel", 503),
    }
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path)
    descritor = entrada.reservar_componente(tmp_path, "publicacoes-api")
    try:
        with _http(respostas) as (porta, _):
            monkeypatch.setitem(entrada.PERFIS, "publicacoes", replace(PERFIS["publicacoes"], porta=porta))
            assert entrada.main(["publicacoes", "api", "--status", "--consultar-http"]) == 1
    finally:
        os.close(descritor)
    resultado = json.loads(capsys.readouterr().out)
    assert resultado["reserva_local"] == "ATIVA"
    assert resultado["http"]["vivacidade"]["situacao"] == "VIVO"
    assert resultado["http"]["prontidao_local"]["situacao"] == "INDISPONIVEL"


@pytest.mark.parametrize("reservado", [True, False])
def test_http_saudavel_nao_mascara_ausencia_da_reserva_local(tmp_path, monkeypatch, capsys, reservado):
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path)
    descritor = entrada.reservar_componente(tmp_path, "publicacoes-api") if reservado else None
    try:
        with _http({
            "/api/health/": _resposta("pub_institucional"),
            "/api/ready/": _resposta("pub_institucional", "pronto"),
        }) as (porta, _):
            monkeypatch.setitem(entrada.PERFIS, "publicacoes", replace(PERFIS["publicacoes"], porta=porta))
            assert entrada.main(["publicacoes", "api", "--status", "--consultar-http"]) == (0 if reservado else 1)
    finally:
        if descritor is not None:
            os.close(descritor)
    resultado = json.loads(capsys.readouterr().out)
    assert resultado["reserva_local"] == ("ATIVA" if reservado else "AUSENTE")
    assert resultado["http"]["vivacidade"]["situacao"] == "VIVO"
    assert resultado["http"]["prontidao_local"]["situacao"] == "PRONTO"


def test_prazo_de_corpo_aplicado_sem_retry(monkeypatch):
    monkeypatch.setattr(inspecao, "PRAZO_CORPO_SEGUNDOS", 0)
    with _http({"/api/health/": _resposta("plataforma")}) as (porta, recebidas):
        resultado = inspecao.consultar_probe(porta, "/api/health/", "plataforma")
    assert resultado["situacao"] == "RESPOSTA_INVALIDA"
    assert len(recebidas) == 1


def test_excecao_de_rede_nao_expoe_credencial_e_nao_repete(monkeypatch):
    cliente = Mock()
    cliente.get.side_effect = requests.ConnectionError("senha-sintetica-nao-imprimir")
    sessao = Mock()
    sessao.__enter__ = Mock(return_value=cliente)
    sessao.__exit__ = Mock(return_value=False)
    monkeypatch.setattr(inspecao.requests, "Session", Mock(return_value=sessao))
    resultado = inspecao.consultar_probe(12345, "/api/health/", "plataforma")
    assert resultado["situacao"] == "SEM_RESPOSTA"
    assert resultado["status_http"] is None
    assert "senha" not in json.dumps(resultado)
    cliente.get.assert_called_once()


@pytest.mark.parametrize("porta,caminho,servico", [
    (True, "/api/health/", "plataforma"), (65536, "/api/health/", "plataforma"),
    (80, "/interno/iam/", "plataforma"), (80, "/api/health/", "gpp_plataform2"),
])
def test_destino_invalido_nao_faz_requisicao(porta, caminho, servico, monkeypatch):
    monkeypatch.setattr(inspecao.requests, "Session", Mock(side_effect=AssertionError))
    with pytest.raises(ValueError, match="Destino de probe"):
        inspecao.consultar_probe(porta, caminho, servico)


def test_fim_do_servidor_e_detectado_sem_encerrar_reserva(tmp_path):
    descritor = entrada.reservar_componente(tmp_path, "iam-api")
    try:
        with _http({"/api/health/": _resposta("plataforma")}) as (porta, _):
            assert inspecao.consultar_probe(porta, "/api/health/", "plataforma")["situacao"] == "VIVO"
        # Servidor próprio foi encerrado; a reserva continua aberta. Não
        # chamar isso de serviço saudável nem encerrar/reiniciar pelo status.
        assert inspecao.inspecionar_reserva(tmp_path, "iam-api") == "ATIVA"
        resultado = inspecao.consultar_probe(porta, "/api/health/", "plataforma")
        assert resultado["situacao"] == "SEM_RESPOSTA"
        assert resultado["status_http"] is None
    finally:
        os.close(descritor)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("servico,perfil", [
    ("iam", "plataforma_quatro"), ("carga", "carga"),
    ("publicacoes", "publicacoes"), ("acoes", "acoes"),
])
def test_inspecao_dos_probes_asgi_reais_no_banco_de_testes(tmp_path, servico, perfil):
    from django.db import connection  # pylint: disable=import-outside-toplevel
    from apps.accounts.tests.test_isolamento_asgi_proxy import _perfil_asgi  # pylint: disable=import-outside-toplevel
    from apps.accounts.tests.test_isolamento_proxy_tls import _porta_livre  # pylint: disable=import-outside-toplevel

    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    porta, porta_proxy = _porta_livre(), _porta_livre()
    # Consumidores sobem sem IAM. Health/ready locais não consultam decisão
    # IAM, não retiram a vitrine e nunca autorizam uma operação protegida.
    with _perfil_asgi(
        perfil, porta, porta_proxy, banco,
        f"http://127.0.0.1:1{CAMINHOS_IAM.get(servico, '')}", tmp_path,
    ):
        esperado = inspecao.SERVICOS_HTTP[servico]
        assert inspecao.consultar_probe(porta, "/api/health/", esperado)["situacao"] == "VIVO"
        assert inspecao.consultar_probe(porta, "/api/ready/", esperado)["situacao"] == "PRONTO"
