"""Provas de disco privado/concorrência; não são aceite de retenção institucional."""

import asyncio
from dataclasses import FrozenInstanceError
import fcntl
import json
import os
import subprocess
import sys
from threading import Event, Lock
from unittest.mock import patch
from uuid import UUID

import pytest
from django.db import transaction

from common.services.arquivo_jornal import FalhaJornalLocal
from common.services.jornal_local import EventoJornal, registrar_evento, registrar_evento_assincrono


def _evento(app="PUB_INSTITUCIONAL", **dados):
    return EventoJornal(app, "API_TENTATIVA_REJEITADA", "ensaio-local-27", {
        "status": 403, "resultado": "ACESSO_NEGADO", "usuario_id": 7,
        "objeto_id": "indisponivel", "acao": "partial_update", **dados,
    })


@pytest.fixture
def destino(settings, tmp_path):
    diretorio = tmp_path / "PUB_INSTITUCIONAL"
    diretorio.mkdir(mode=0o700)
    settings.GPP_JORNAL_LOCAL_APLICACOES = {
        "PUB_INSTITUCIONAL": {"habilitado": True, "diretorio": str(tmp_path)},
    }
    return diretorio


def _ler(destino):
    return [json.loads(arquivo.read_text(encoding="utf-8")) for arquivo in destino.glob("*.json")]


def test_desabilitado_nao_toca_disco_nem_inicia_executor(settings, tmp_path):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    with patch("common.services.jornal_local.GravadorArquivosJson") as gravador:
        assert registrar_evento(_evento()).estado == "DESABILITADO"
    gravador.assert_not_called()
    with patch("common.services.jornal_local.ThreadPoolExecutor") as executor:
        assert asyncio.run(registrar_evento_assincrono(_evento())).estado == "DESABILITADO"
    executor.assert_not_called()
    assert not list(tmp_path.iterdir())


@pytest.mark.django_db
def test_json_versionado_utc_privado_e_com_recibo(destino, django_assert_num_queries):
    evento = _evento()
    with django_assert_num_queries(0):
        recibo = registrar_evento(evento)
    assert recibo.estado == "GRAVADO"
    assert UUID(recibo.identificador) == evento.identificador
    arquivo = destino / f"{recibo.identificador}.json"
    assert arquivo.stat().st_mode & 0o777 == 0o600
    assert (destino / ".escrita.lock").stat().st_mode & 0o777 == 0o600
    assert not list(destino.glob("*.pendente"))
    registro, = _ler(destino)
    assert registro["versao"] == 1
    assert registro["ocorrido_em"].endswith("+00:00")
    assert registro["aplicacao"] == "PUB_INSTITUCIONAL"
    assert registro["dados"] == dict(evento.dados)


def test_evento_nao_muda_apos_entrega_da_entrada():
    dados = {"resultado": "ACESSO_NEGADO"}
    evento = EventoJornal("PORTAL", "API_TENTATIVA_REJEITADA", "correlacao", dados)
    dados["resultado"] = "ALTERADO"
    assert evento.dados["resultado"] == "ACESSO_NEGADO"
    with pytest.raises(TypeError):
        evento.dados["resultado"] = "ALTERADO"
    with pytest.raises(FrozenInstanceError):
        evento.aplicacao = "IAM"


@pytest.mark.parametrize("app", [None, "../IAM", "portal", "A/B", "A" * 65])
def test_aplicacao_invalida_nao_vira_caminho(app):
    with pytest.raises(FalhaJornalLocal, match="^EVENTO_INVALIDO$"):
        _evento(app)


@pytest.mark.parametrize("dados", [
    {"senha": "segredo"}, {"cookie": "segredo"}, {"corpo": {}}, {"status": True},
    {"status": 99}, {"usuario_id": True}, {"usuario_id": 0}, {"objeto_id": "../123"},
    {"resultado": "linha\nforjada"}, {"acao": "segredo/valor"}, {"permissao": ["qualquer"]},
])
def test_campos_livres_credenciais_e_tipos_invalidos_sao_rejeitados(dados):
    with pytest.raises(FalhaJornalLocal, match="^EVENTO_INVALIDO$"):
        _evento(**dados)


@pytest.mark.parametrize("configuracao", [
    [], {"habilitado": "true"}, {"habilitado": True},
    {"habilitado": True, "diretorio": "relativo"},
    {"habilitado": True, "diretorio": "/tmp/../tmp"},
    {"habilitado": True, "diretorio": "/tmp", "limite_registros": True},
    {"habilitado": True, "diretorio": "/tmp", "limite_bytes": 0},
    {"habilitado": True, "diretorio": "/tmp", "espera_trava": float("nan")},
])
def test_configuracao_invalida_nao_copia_valor_ao_log(settings, configuracao, caplog):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {"PUB_INSTITUCIONAL": configuracao}
    recibo = registrar_evento(_evento())
    assert recibo.estado == "FALHA"
    assert recibo.motivo == "CONFIGURACAO_INVALIDA"
    assert "/tmp" not in caplog.text


def test_cada_aplicacao_tem_destino_proprio_e_adesao_independente(destino, settings):
    outro = destino.parent / "CARGA_ORG_LOT"
    outro.mkdir(mode=0o700)
    settings.GPP_JORNAL_LOCAL_APLICACOES["CARGA_ORG_LOT"] = {
        "habilitado": True, "diretorio": str(destino.parent),
    }
    assert registrar_evento(_evento()).estado == "GRAVADO"
    assert registrar_evento(_evento("CARGA_ORG_LOT")).estado == "GRAVADO"
    assert registrar_evento(_evento("PORTAL")).estado == "DESABILITADO"
    assert _ler(outro)[0]["aplicacao"] == "CARGA_ORG_LOT"
    assert _ler(destino)[0]["aplicacao"] == "PUB_INSTITUCIONAL"
    assert not (destino.parent / "PORTAL").exists()


def test_diretorio_ausente_nao_e_provisionado_implicitamente(destino):
    destino.rmdir()  # Diretório vazio descartável criado exclusivamente pela fixture.
    assert registrar_evento(_evento()).motivo == "ARMAZENAMENTO_INDISPONIVEL"
    assert not destino.exists()


def test_diretorio_nao_privado_e_rejeitado(destino):
    destino.chmod(0o755)
    assert registrar_evento(_evento()).motivo == "PERMISSOES_INVALIDAS"
    assert not _ler(destino)


@pytest.mark.parametrize("onde", ["destino", "ancestral", "trava"])
def test_symlink_nao_e_seguido(destino, settings, tmp_path, onde):
    externo = tmp_path / "externo"
    externo.mkdir(mode=0o700)
    if onde == "destino":
        destino.rmdir()
        destino.symlink_to(externo, target_is_directory=True)
    elif onde == "ancestral":
        atalho = tmp_path / "atalho"
        atalho.symlink_to(tmp_path, target_is_directory=True)
        settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["diretorio"] = str(atalho)
    else:
        alvo = externo / "nao-alterar"
        alvo.write_text("preservar", encoding="utf-8")
        (destino / ".escrita.lock").symlink_to(alvo)
    assert registrar_evento(_evento()).estado == "FALHA"
    assert not list(externo.glob("*.json"))
    if onde == "trava":
        assert alvo.read_text(encoding="utf-8") == "preservar"


def test_nao_sobrescreve_mesmo_identificador(destino):
    evento = _evento()
    assert registrar_evento(evento).estado == "GRAVADO"
    arquivo = destino / f"{evento.identificador}.json"
    anterior = arquivo.read_bytes()
    assert registrar_evento(evento).estado == "FALHA"
    assert arquivo.read_bytes() == anterior


def test_cota_nao_exclui_evidencia_anterior(destino, settings):
    settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["limite_registros"] = 1
    assert registrar_evento(_evento()).estado == "GRAVADO"
    assert registrar_evento(_evento()).motivo == "CAPACIDADE_ESGOTADA"
    assert len(_ler(destino)) == 1


def test_cota_bytes_inclui_pendentes(destino, settings):
    settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["limite_bytes"] = 4096
    pendente = destino / ".orfao.pendente"
    pendente.write_bytes(b"x" * 4090)
    pendente.chmod(0o600)
    assert registrar_evento(_evento()).motivo == "CAPACIDADE_ESGOTADA"
    assert pendente.stat().st_size == 4090


def test_trava_ocupada_tem_espera_limitada(destino, settings):
    settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["espera_trava"] = 0
    descritor = os.open(destino / ".escrita.lock", os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(descritor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert registrar_evento(_evento()).motivo == "TRAVA_OCUPADA"
    finally:
        os.close(descritor)
    assert registrar_evento(_evento()).estado == "GRAVADO"


def test_erro_disco_e_logger_nao_vazam_causa_nem_simulam_sucesso(destino, caplog):
    with patch("common.services.arquivo_jornal.os.write", side_effect=OSError("senha-sintetica")):
        assert registrar_evento(_evento()).motivo == "ARMAZENAMENTO_INDISPONIVEL"
    assert "senha-sintetica" not in caplog.text
    assert "JORNAL_LOCAL_FALHA" in caplog.text
    assert not _ler(destino)
    assert list(destino.glob("*.pendente"))
    with (patch("common.services.arquivo_jornal.os.write", side_effect=OSError()),
          patch("common.services.jornal_local.registrador.error", side_effect=RuntimeError())):
        assert registrar_evento(_evento()).estado == "FALHA"


def test_fsync_diretorio_falha_sem_apagar_json_completo(destino):
    sincronizar = os.fsync
    chamadas = 0

    def falhar_segunda(descritor):
        nonlocal chamadas
        chamadas += 1
        if chamadas == 2:
            raise OSError("falha-sintetica")
        sincronizar(descritor)

    with patch("common.services.arquivo_jornal.os.fsync", side_effect=falhar_segunda):
        assert registrar_evento(_evento()).estado == "FALHA"
    assert len(_ler(destino)) == 1  # Resultado indeterminado, não ausência de registro.


def test_fsync_arquivo_falha_sem_publicar_evento(destino):
    with patch("common.services.arquivo_jornal.os.fsync", side_effect=OSError()):
        assert registrar_evento(_evento()).estado == "FALHA"
    assert not _ler(destino)
    assert len(list(destino.glob("*.pendente"))) == 1


def test_escrita_parcial_e_retomada_ate_o_fim(destino):
    original = os.write
    with patch("common.services.arquivo_jornal.os.write", side_effect=lambda fd, dados: original(fd, dados[:7])):
        assert registrar_evento(_evento()).estado == "GRAVADO"
    assert _ler(destino)[0]["dados"]["status"] == 403


def test_escrita_zero_nao_produz_sucesso(destino):
    with patch("common.services.arquivo_jornal.os.write", return_value=0):
        assert registrar_evento(_evento()).motivo == "ESCRITA_INCOMPLETA"
    assert not _ler(destino)


def test_evidencia_com_permissao_aberta_nao_e_ignorada(destino):
    assert registrar_evento(_evento()).estado == "GRAVADO"
    arquivo, = destino.glob("*.json")
    arquivo.chmod(0o644)
    assert registrar_evento(_evento()).motivo == "CONTEUDO_INESPERADO"
    assert arquivo.exists()


@pytest.mark.django_db(transaction=True)
def test_evidencia_sobrevive_rollback_de_negocio(destino, django_user_model):
    with pytest.raises(ValueError), transaction.atomic():
        django_user_model.objects.create_user(username="rollback-journal-27")
        assert registrar_evento(_evento()).estado == "GRAVADO"
        raise ValueError("rollback esperado")
    assert not django_user_model.objects.filter(username="rollback-journal-27").exists()
    assert len(_ler(destino)) == 1


def test_interface_assincrona_retorna_apenas_apos_gravacao(destino):
    recibo = asyncio.run(registrar_evento_assincrono(_evento()))
    assert recibo.estado == "GRAVADO"
    assert (destino / f"{recibo.identificador}.json").exists()


def test_executor_assincrono_limitado_nao_bloqueia_loop_e_cancela_sem_retry(destino):
    iniciado, liberar = Event(), Event()
    concluidos, trava = Event(), Lock()
    quantidade = 0
    original = registrar_evento

    def lento(evento):
        nonlocal quantidade
        iniciado.set()
        assert liberar.wait(5)
        try:
            return original(evento)
        finally:
            with trava:
                quantidade += 1
                if quantidade == 8:
                    concluidos.set()

    async def ensaiar():
        tarefas = [asyncio.create_task(registrar_evento_assincrono(_evento())) for _ in range(8)]
        try:
            for _ in range(100):
                if iniciado.is_set():
                    break
                await asyncio.sleep(0.001)
            assert iniciado.is_set()
            assert not any(tarefa.done() for tarefa in tarefas)
            assert (await registrar_evento_assincrono(_evento())).motivo == "FILA_LOCAL_CHEIA"
            # Primeira chamada já em voo: cancelar o await não desfaz a escrita.
            tarefas[0].cancel()
            with pytest.raises(asyncio.CancelledError):
                await tarefas[0]
            assert (await registrar_evento_assincrono(_evento())).motivo == "FILA_LOCAL_CHEIA"
        finally:
            liberar.set()
            await asyncio.gather(*tarefas, return_exceptions=True)
            assert await asyncio.to_thread(concluidos.wait, 5)

    with patch("common.services.jornal_local.registrar_evento", side_effect=lento):
        asyncio.run(ensaiar())
    assert len(_ler(destino)) == 8


def test_escritores_em_processos_independentes_nao_perdem_eventos(destino):
    codigo = """
import sys
from uuid import uuid4
from common.services.arquivo_jornal import GravadorArquivosJson
gravador = GravadorArquivosJson(sys.argv[1], limite_registros=100, limite_bytes=100000, espera_trava=1)
for indice in range(8):
    gravador.gravar(str(uuid4()), b'{"sintetico":true}\\n')
"""
    # Popen concorrentes; o finally encerra somente os filhos deste ensaio.
    # pylint: disable-next=consider-using-with
    processos = [subprocess.Popen(
        [sys.executable, "-c", codigo, str(destino)],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    ) for _ in range(4)]
    try:
        assert all(processo.wait(timeout=15) == 0 for processo in processos)
    finally:
        for processo in processos:
            if processo.poll() is None:
                processo.kill()
                processo.wait(timeout=5)
    assert len(_ler(destino)) == 32
    assert not list(destino.glob("*.pendente"))


def test_queda_real_durante_escrita_nao_publica_json_parcial(destino):
    codigo = """
import os, signal, sys
from uuid import uuid4
from common.services.arquivo_jornal import GravadorArquivosJson
original = os.write
def interromper(fd, dados):
    original(fd, dados[:5])
    os.kill(os.getpid(), signal.SIGKILL)
os.write = interromper
GravadorArquivosJson(sys.argv[1], limite_registros=100, limite_bytes=100000, espera_trava=1).gravar(
    str(uuid4()), b'{"sintetico":true}\\n')
"""
    processo = subprocess.run([sys.executable, "-c", codigo, str(destino)],
                              capture_output=True, check=False, timeout=15)
    assert processo.returncode == -9
    assert not _ler(destino)
    pendente, = destino.glob("*.pendente")
    assert pendente.stat().st_size == 5
    assert registrar_evento(_evento()).estado == "GRAVADO"
    assert pendente.exists()  # Conferência humana futura; não descartar evidência incompleta.
