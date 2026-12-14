"""Inspeção restrita não é recuperação, expurgo ou nova API de auditoria."""

from datetime import datetime, timezone
import hashlib
from io import StringIO
import json
import os
from unittest.mock import patch
from uuid import uuid4

from django.core.management import call_command
from django.core.management.base import CommandError
import pytest

from common.services.arquivo_jornal import FalhaJornalLocal
from common.services.consulta_jornal import inspecionar_jornal
from common.services.jornal_local import EventoJornal, registrar_evento


@pytest.fixture
def destino(settings, tmp_path):
    pasta = tmp_path / "PUB_INSTITUCIONAL"
    pasta.mkdir(mode=0o700)
    settings.GPP_JORNAL_LOCAL_APLICACOES = {
        "PUB_INSTITUCIONAL": {"habilitado": True, "diretorio": str(tmp_path)},
    }
    return pasta


def _gravar(*, correlacao="consulta-28", ano=2026):
    evento = EventoJornal("PUB_INSTITUCIONAL", "API_TENTATIVA_REJEITADA", correlacao,
                          {"status": 403, "resultado": "ACESSO_NEGADO"},
                          ocorrido_em=datetime(ano, 1, 1, tzinfo=timezone.utc))
    assert registrar_evento(evento).estado == "GRAVADO"
    return evento


def _fotografar(pasta):
    return {arquivo.name: (
        hashlib.sha256(arquivo.read_bytes()).hexdigest(), arquivo.stat().st_mtime_ns,
        arquivo.stat().st_mode, arquivo.stat().st_ino,
    ) for arquivo in pasta.iterdir()}


@pytest.mark.django_db
def test_consulta_privada_sem_consultas_db_ou_escritas(destino, django_assert_num_queries):
    evento = _gravar()
    antes = _fotografar(destino)
    with (django_assert_num_queries(0), patch("common.services.jornal_local.ThreadPoolExecutor") as executor,
          patch("common.services.arquivo_jornal.os.write", side_effect=AssertionError("escrita"))):
        resultado = inspecionar_jornal("PUB_INSTITUCIONAL")
    assert resultado["requer_conferencia"] is False
    assert resultado["varredura_completa"] is True
    assert resultado["registros"][0]["id"] == str(evento.identificador)
    assert resultado["contagem"]["eventos_validos"] == 1
    assert _fotografar(destino) == antes
    executor.assert_not_called()


def test_leitura_com_escritor_desligado_nao_reativa_configuracao(destino, settings):
    _gravar()
    settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["habilitado"] = False
    assert len(inspecionar_jornal("PUB_INSTITUCIONAL")["registros"]) == 1
    assert registrar_evento(EventoJornal("PUB_INSTITUCIONAL", "TESTE", "teste", {})).estado == "DESABILITADO"
    assert settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["habilitado"] is False


def test_diretorio_vazio_nao_cria_arquivo_de_lock(destino):
    assert inspecionar_jornal("PUB_INSTITUCIONAL")["contagem"]["arquivos_examinados"] == 0
    assert not list(destino.iterdir())


def test_consulta_sem_configuracao_nao_descobre_outros_destinos(settings):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    with patch("common.services.consulta_jornal.percorrer_jornal") as percorrer:
        with pytest.raises(FalhaJornalLocal, match="^NAO_CONFIGURADO$"):
            inspecionar_jornal("PUB_INSTITUCIONAL")
    percorrer.assert_not_called()


def test_consulta_limita_resultado_e_ordena_instante_do_evento(destino):
    primeiro = _gravar(correlacao="antiga", ano=2024)
    meio = _gravar(correlacao="meio", ano=2025)
    ultimo = _gravar(correlacao="ultima", ano=2026)
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL", limite=2)
    assert [item["id"] for item in resultado["registros"]] == [str(ultimo.identificador), str(meio.identificador)]
    assert resultado["registros_omitidos"] == 1
    filtrado = inspecionar_jornal("PUB_INSTITUCIONAL", correlacao="antiga")
    assert [item["id"] for item in filtrado["registros"]] == [str(primeiro.identificador)]
    filtrado = inspecionar_jornal("PUB_INSTITUCIONAL", identificador=str(meio.identificador))
    assert len(filtrado["registros"]) == 1
    assert inspecionar_jornal("PUB_INSTITUCIONAL", identificador=str(uuid4()))["registros"] == []


def test_varredura_limitada_nao_afirma_inventario_completo(destino, settings):
    for ano in (2024, 2025, 2026):
        _gravar(ano=ano)
    settings.GPP_JORNAL_LOCAL_APLICACOES["PUB_INSTITUCIONAL"]["limite_registros"] = 2
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL")
    assert resultado["varredura_completa"] is False
    assert resultado["requer_conferencia"] is True
    assert resultado["contagem"]["arquivos_examinados"] == 2
    assert resultado["motivos"] == {"LIMITE_VARREDURA": 1}


@pytest.mark.parametrize("filtro", [
    {"limite": 0}, {"limite": True}, {"limite": 1001}, {"correlacao": "linha\nforjada"},
    {"correlacao": []}, {"identificador": "../segredo"}, {"identificador": 7},
])
def test_filtros_invalidos_nao_viram_caminho(destino, filtro):
    with pytest.raises(FalhaJornalLocal, match="^FILTRO_INVALIDO$"):
        inspecionar_jornal("PUB_INSTITUCIONAL", **filtro)
    assert not list(destino.iterdir())


@pytest.mark.parametrize("tipo", [
    "json_parcial", "utf8_invalido", "utf16", "profundidade", "versao_nova", "versao_bool",
    "campo_extra", "campo_ausente",
    "outra_app", "outro_id", "dados_secretos", "duplicado", "data_invalida", "excessivo",
])
def test_arquivo_invalido_e_resumido_sem_expor_conteudo(destino, tipo):
    evento = _gravar()
    arquivo = destino / f"{evento.identificador}.json"
    objeto = json.loads(arquivo.read_bytes())
    mutacoes = {
        "versao_nova": {"versao": 2}, "versao_bool": {"versao": True},
        "campo_extra": {"senha": "segredo-nao-expor"}, "outra_app": {"aplicacao": "IAM"},
        "outro_id": {"id": str(uuid4())}, "dados_secretos": {"dados": {"token": "segredo-nao-expor"}},
        "data_invalida": {"ocorrido_em": "segredo-nao-expor"},
    }
    objeto.update(mutacoes.get(tipo, {}))
    if tipo == "campo_ausente":
        objeto.pop("dados")
    conteudo = json.dumps(objeto).encode()
    conteudo = {
        "json_parcial": b'{"segredo-nao-expor":', "utf8_invalido": b'\xff',
        "utf16": conteudo.decode().encode("utf-16"), "profundidade": b'[' * 1500 + b']' * 1500,
        "duplicado": conteudo.replace(b'"versao": 1', b'"versao": 1, "versao": 1'),
        "excessivo": b'x' * 4097,
    }.get(tipo, conteudo)
    arquivo.write_bytes(conteudo)
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL")
    assert resultado["registros"] == []
    assert resultado["contagem"]["invalidos"] == 1
    assert resultado["requer_conferencia"] is True
    assert "segredo-nao-expor" not in json.dumps(resultado)
    assert arquivo.read_bytes() == conteudo


def test_pendentes_e_nomes_desconhecidos_nao_sao_abertos_ou_removidos(destino):
    pendente = destino / ".interrompido.pendente"
    pendente.write_text("segredo-no-pendente", encoding="utf-8")
    estranho = destino / "segredo-no-nome"
    estranho.write_text("segredo-no-conteudo", encoding="utf-8")
    antes = _fotografar(destino)
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL")
    assert resultado["contagem"]["pendentes"] == 1
    assert resultado["contagem"]["invalidos"] == 1
    assert resultado["motivos"] == {"NOME_DESCONHECIDO": 1}
    assert "segredo-" not in json.dumps(resultado)
    assert _fotografar(destino) == antes


@pytest.mark.parametrize("tipo", ["symlink", "fifo", "permissao", "hardlink"])
def test_arquivo_nao_regular_privado_nao_e_lido(destino, tmp_path, tipo):
    evento = _gravar()
    arquivo = destino / f"{evento.identificador}.json"
    if tipo in {"symlink", "fifo"}:
        arquivo.unlink()  # Somente o artefato sintético recém-criado pela fixture.
        if tipo == "symlink":
            externo = tmp_path / "externo"
            externo.write_text("segredo-fora-do-journal", encoding="utf-8")
            arquivo.symlink_to(externo)
        else:
            os.mkfifo(arquivo, 0o600)
    elif tipo == "permissao":
        arquivo.chmod(0o644)
    else:
        os.link(arquivo, destino / ".duplicado.pendente")
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL")
    assert resultado["registros"] == []
    assert resultado["contagem"]["invalidos"] == 1
    assert "segredo-" not in json.dumps(resultado)


def test_comando_resumo_e_detalhe_explicito(destino, caplog):
    caplog.set_level("INFO", logger="gpp.security")
    evento = _gravar()
    resumo, detalhe = StringIO(), StringIO()
    call_command("inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL", stdout=resumo)
    assert "registros" not in json.loads(resumo.getvalue())
    call_command("inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL", detalhar=True, stdout=detalhe)
    assert json.loads(detalhe.getvalue())["registros"][0]["id"] == str(evento.identificador)
    assert "JORNAL_LOCAL_CONSULTA app=PUB_INSTITUCIONAL" in caplog.text
    assert f"uid_so={os.getuid()}" in caplog.text
    assert str(evento.identificador) not in caplog.text


def test_comando_redige_falha_inesperada_e_nao_roda_checks_de_banco(destino):
    with (patch("common.management.commands.inspecionar_jornal_local.inspecionar_jornal",
                side_effect=OSError("senha-sintetica-no-driver")),
          patch("common.management.commands.inspecionar_jornal_local.Command.check",
                side_effect=AssertionError("check nao autorizado"))):
        with pytest.raises(CommandError, match="^JORNAL_LOCAL_CONSULTA_FALHOU motivo=FALHA_INTERNA$"):
            call_command("inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL")


def test_comando_sem_destino_retorna_codigo_fechado(settings):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    with pytest.raises(CommandError, match="motivo=NAO_CONFIGURADO$"):
        call_command("inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL")
