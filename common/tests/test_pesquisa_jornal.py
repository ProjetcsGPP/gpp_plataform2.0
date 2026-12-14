"""Filtros combináveis respeitam aplicação, evento validado e fuso local."""

from dataclasses import FrozenInstanceError
from datetime import datetime
from io import StringIO
import json
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
import pytest

from common.services.arquivo_jornal import FalhaJornalLocal
from common.services.consulta_jornal import inspecionar_jornal
from common.services.jornal_local import EventoJornal, registrar_evento
from common.services.pesquisa_jornal import FiltrosPesquisaJornal


@pytest.fixture
def ambiente(settings, tmp_path):
    settings.GPP_JORNAL_LOCAL_APLICACOES = {}
    for app in ("PUB_INSTITUCIONAL", "CARGA_ORG_LOT"):
        (tmp_path / app).mkdir(mode=0o700)
        settings.GPP_JORNAL_LOCAL_APLICACOES[app] = {"habilitado": True, "diretorio": str(tmp_path)}
    return tmp_path


def _gravar(instante, *, app="PUB_INSTITUCIONAL", atividade="partial_update",
            tipo_evento="API_TENTATIVA_REJEITADA", correlacao="pesquisa-29"):
    evento = EventoJornal(app, tipo_evento, correlacao, {
        "acao": atividade, "resultado": "ACESSO_NEGADO", "status": 403,
    }, ocorrido_em=datetime.fromisoformat(instante))
    assert registrar_evento(evento).estado == "GRAVADO"
    return evento


def _pesquisar(**filtros):
    return inspecionar_jornal("PUB_INSTITUCIONAL", pesquisa=FiltrosPesquisaJornal(**filtros))


def _ids(resultado):
    return {item["id"] for item in resultado["registros"]}


def test_datas_locais_inclusivas_nao_usam_dia_utc(ambiente):
    _gravar("2026-12-14T02:59:59.999999+00:00")  # 13/12, 23:59:59 local.
    inicio = _gravar("2026-12-14T03:00:00+00:00")
    fim = _gravar("2026-12-15T02:59:59.999999+00:00")
    _gravar("2026-12-15T03:00:00+00:00")
    pasta = ambiente / "PUB_INSTITUCIONAL"
    antes = {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()}
    resultado = _pesquisar(data_inicial="2026-12-14", data_final="2026-12-14")
    assert _ids(resultado) == {str(inicio.identificador), str(fim.identificador)}
    assert resultado["contagem"]["eventos_validos"] == 4
    assert resultado["contagem"]["correspondentes"] == 2
    assert {arquivo.name: arquivo.read_bytes() for arquivo in pasta.iterdir()} == antes


def test_faixa_de_hora_repete_por_dia_sem_virar_intervalo_continuo(ambiente):
    esperados = []
    for dia in (14, 15):
        _gravar(f"2026-12-{dia}T10:59:59+00:00")
        esperados.append(_gravar(f"2026-12-{dia}T11:00:00+00:00"))
        esperados.append(_gravar(f"2026-12-{dia}T21:00:59.999999+00:00"))
        _gravar(f"2026-12-{dia}T21:01:00+00:00")
    resultado = _pesquisar(
        data_inicial="2026-12-14", data_final="2026-12-15", hora_inicial="08:00", hora_final="18:00",
    )
    assert _ids(resultado) == {str(evento.identificador) for evento in esperados}


@pytest.mark.parametrize("filtros,indices", [
    ({"hora_inicial": "08:00:30", "hora_final": "08:00:30"}, {1, 2}),
    ({"hora_final": "08:00:30"}, {0, 1, 2}),
    ({"hora_inicial": "08:00:30"}, {1, 2, 3}),
    ({"data_inicial": "2026-12-15"}, set()),
    ({"data_final": "2026-12-14"}, {0, 1, 2, 3}),
])
def test_limites_independentes_e_precisao_de_segundo(ambiente, filtros, indices):
    eventos = [_gravar(instante) for instante in (
        "2026-12-14T11:00:29.999999+00:00", "2026-12-14T11:00:30+00:00",
        "2026-12-14T11:00:30.999999+00:00", "2026-12-14T11:00:31+00:00",
    )]
    assert _ids(_pesquisar(**filtros)) == {str(eventos[indice].identificador) for indice in indices}


def test_todos_filtros_em_and_com_escopo_obrigatorio_de_app(ambiente):
    instante = "2026-12-14T12:00:00+00:00"
    desejado = _gravar(instante)
    _gravar(instante, app="CARGA_ORG_LOT")
    _gravar(instante, atividade="create")
    _gravar(instante, tipo_evento="OUTRO_EVENTO")
    _gravar("2026-12-14T23:00:00+00:00")
    pesquisa = FiltrosPesquisaJornal(
        data_inicial="2026-12-14", data_final="2026-12-14", hora_inicial="08:00", hora_final="18:00",
        atividade="partial_update", tipo_evento="API_TENTATIVA_REJEITADA", texto="acesso_negado",
    )
    resultado = inspecionar_jornal("PUB_INSTITUCIONAL", pesquisa=pesquisa, correlacao="pesquisa-29")
    assert _ids(resultado) == {str(desejado.identificador)}
    assert resultado["contagem"]["arquivos_examinados"] == 4  # Não lê outra aplicação.
    assert all(item["aplicacao"] == "PUB_INSTITUCIONAL" for item in resultado["registros"])
    individual = inspecionar_jornal(
        "PUB_INSTITUCIONAL", pesquisa=pesquisa, identificador=str(desejado.identificador),
    )
    assert _ids(individual) == {str(desejado.identificador)}


@pytest.mark.parametrize("texto,encontra", [
    (" acesso_negado ", True), ("AcEsSo_NeGaDo", True), ("\"status\":403", True),
    ("partial_", True), ("partial%", False), (".*", False), ("%", False),
])
def test_texto_contem_literal_sobre_json_canonico_sem_regex_ou_wildcards(ambiente, texto, encontra):
    _gravar("2026-12-14T12:00:00+00:00")
    assert bool(_pesquisar(texto=texto)["registros"]) is encontra


def test_texto_nao_pesquisa_conteudo_invalido_ou_pendente(ambiente):
    evento = _gravar("2026-12-14T12:00:00+00:00")
    pasta = ambiente / "PUB_INSTITUCIONAL"
    arquivo = pasta / f"{evento.identificador}.json"
    conteudo = json.loads(arquivo.read_bytes())
    conteudo["senha"] = "segredo-nao-expor"
    arquivo.write_text(json.dumps(conteudo), encoding="utf-8")
    pendente = pasta / ".interrompido.pendente"
    pendente.write_text("segredo-nao-expor", encoding="utf-8")
    resultado = _pesquisar(texto="segredo-nao-expor")
    assert resultado["registros"] == []
    assert resultado["contagem"]["invalidos"] == 1
    assert resultado["contagem"]["pendentes"] == 1
    assert "segredo-nao-expor" not in json.dumps(resultado)


def test_filtro_atividade_exato_e_limite_aplicado_depois_da_pesquisa(ambiente):
    _gravar("2026-12-14T12:00:00+00:00", atividade="create")
    _gravar("2026-12-13T12:00:00+00:00")
    recente = _gravar("2026-12-14T11:00:00+00:00")
    resultado = inspecionar_jornal(
        "PUB_INSTITUCIONAL", limite=1, pesquisa=FiltrosPesquisaJornal(atividade="partial_update"),
    )
    assert _ids(resultado) == {str(recente.identificador)}
    assert resultado["registros_omitidos"] == 1
    assert _pesquisar(atividade="PARTIAL_UPDATE")["registros"] == []
    assert _pesquisar(tipo_evento="api_tentativa_rejeitada")["registros"] == []


@pytest.mark.parametrize("filtros", [
    {"data_inicial": "14/12/2026"}, {"data_final": "2026-02-30"}, {"data_inicial": "20261214"},
    {"data_inicial": "2026-W51-1"}, {"data_final": True}, {"data_inicial": ""},
    {"data_inicial": "2026-12-15", "data_final": "2026-12-14"},
    {"hora_inicial": "8:00"}, {"hora_final": "24:00"}, {"hora_final": "12:60"},
    {"hora_inicial": "08:00:60"}, {"hora_inicial": "08:00-03:00"}, {"hora_final": "08:00:00.5"},
    {"hora_inicial": 800}, {"hora_inicial": "22:00", "hora_final": "02:00"},
    {"atividade": "../recurso"}, {"atividade": []}, {"tipo_evento": "linha\nforjada"},
    {"texto": ""}, {"texto": "   "}, {"texto": "segredo\nforjado"}, {"texto": "x" * 201}, {"texto": []},
])
def test_filtros_invalidos_rejeitados_sem_copiar_valores(filtros):
    with pytest.raises(FalhaJornalLocal, match="^FILTRO_INVALIDO$"):
        FiltrosPesquisaJornal(**filtros)


def test_objeto_de_pesquisa_invalido_falha_antes_de_acessar_disco(ambiente):
    with patch("common.services.consulta_jornal.percorrer_jornal") as percorrer:
        with pytest.raises(FalhaJornalLocal, match="^FILTRO_INVALIDO$"):
            inspecionar_jornal("PUB_INSTITUCIONAL", pesquisa={"texto": "busca"})
    percorrer.assert_not_called()


def test_filtros_imutaveis_e_texto_ausente_do_repr():
    filtros = FiltrosPesquisaJornal(texto="termo-que-nao-vai-ao-log")
    assert "termo-que-nao-vai-ao-log" not in repr(filtros)
    with pytest.raises(FrozenInstanceError):
        filtros.atividade = "create"


def test_fuso_usa_base_iana_e_nao_offset_fixo(ambiente):
    # Mesmo horário UTC cai em horas locais diferentes conforme a data histórica.
    verao = _gravar("2018-12-14T10:00:00+00:00")
    _gravar("2026-12-14T10:00:00+00:00")
    resultado = _pesquisar(hora_inicial="08:00", hora_final="08:00")
    assert _ids(resultado) == {str(verao.identificador)}


def test_fuso_indisponivel_falha_antes_da_varredura(ambiente):
    with (patch("common.services.pesquisa_jornal._fuso", side_effect=FalhaJornalLocal("FUSO_INDISPONIVEL")),
          patch("common.services.consulta_jornal.percorrer_jornal") as percorrer):
        with pytest.raises(FalhaJornalLocal, match="^FUSO_INDISPONIVEL$"):
            _pesquisar(data_inicial="2026-12-14")
    percorrer.assert_not_called()


def test_instante_extremo_sem_representacao_local_nao_vira_resultado_falso(ambiente):
    _gravar("0001-01-01T00:00:00+00:00")
    with pytest.raises(FalhaJornalLocal, match="^DATA_FORA_INTERVALO$"):
        _pesquisar(data_final="2026-12-14")


def test_comando_encaminha_filtros_sem_registrar_termo(ambiente, caplog):
    caplog.set_level("INFO", logger="gpp.security")
    desejado = _gravar("2026-12-14T12:00:00+00:00", correlacao="termo-privado-do-filtro")
    _gravar("2026-12-15T12:00:00+00:00")
    saida = StringIO()
    call_command(
        "inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL", detalhar=True, stdout=saida,
        data_inicial="2026-12-14", data_final="2026-12-14", hora_inicial="08:00", hora_final="18:00",
        atividade="partial_update", tipo_evento="API_TENTATIVA_REJEITADA", texto="TERMO-PRIVADO-DO-FILTRO",
    )
    assert _ids(json.loads(saida.getvalue())) == {str(desejado.identificador)}
    assert "JORNAL_LOCAL_CONSULTA" in caplog.text
    assert "termo-privado-do-filtro" not in caplog.text.lower()


def test_comando_data_invalida_responde_sem_valor_bruto(ambiente):
    with pytest.raises(CommandError, match="^JORNAL_LOCAL_CONSULTA_FALHOU motivo=FILTRO_INVALIDO$"):
        call_command("inspecionar_jornal_local", aplicacao="PUB_INSTITUCIONAL", data_inicial="segredo-no-filtro")
