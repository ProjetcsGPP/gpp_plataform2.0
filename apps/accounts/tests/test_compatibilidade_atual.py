"""FEC-03: checkpoint elegível versus fontes atuais congeladas, sem deploy."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
import json

import pytest
import requests
from rest_framework.renderers import JSONRenderer

from apps.accounts.models import UserRole
from apps.accounts.tests import artefatos_ensaio
from apps.accounts.tests.artefatos_ensaio import construir_artefato, construir_artefato_atual, validar_artefato
from apps.accounts.tests.test_compatibilidade_artefatos import (
    CAMINHOS, VIGENTE, _consultar, _iniciar, _manifesto, _topologia,
    sessoes as _sessoes, sessao_publicacoes as _sessao_publicacoes,
    test_mensagem_real_entre_registros_de_tarefas_de_versoes_distintas as _mensagem_entre_artefatos,
)
from apps.accounts.tests.test_isolamento_quatro_asgi_proxy import (
    _codigo_fechamento_websocket, _websocket_teste_aberto,
)
from apps.pub_institucional.tests.test_api_publica import _publicacao
from apps.pub_institucional.publico.projecoes import (
    projetar_publicacao, projetar_resumo_publicacao, projetar_series_publicacao,
)


BASELINE = "209ffbf470ef1f20225948c13fe4bb461d371c17"
BASE_PUBLICA = "/api/public/v1/publicacoes-institucionais/"
WEBSOCKETS = {"carga": "/ws/carga-org-lot/dashboard/", "publicacoes": "/ws/pub-institucional/edocs/"}
sessoes = _sessoes
sessao_publicacoes = _sessao_publicacoes


@pytest.fixture(scope="module")
def artefatos_atuais(tmp_path_factory):
    diretorio = tmp_path_factory.mktemp("compatibilidade-atual")
    artefatos = {
        "A": construir_artefato(BASELINE, diretorio / "A"),
        "B": construir_artefato_atual(diretorio / "B"),
    }
    resumos = {
        nome: {chave: valor for chave, valor in _manifesto(raiz).items() if chave != "arquivos"}
        for nome, raiz in artefatos.items()
    }
    (diretorio / "resumos.json").write_text(json.dumps(resumos, indent=2), encoding="utf-8")
    return artefatos


@pytest.fixture
def publicacao_congelada():
    # Massa sintética de contrato já publicada, com mapa/série/ranking; não
    # testa o workflow editorial nem lê publicações do banco operacional.
    return _publicacao()


def _publico(origem, certificado, publicacao):
    respostas = {}
    esperados = {
        VIGENTE: projetar_publicacao(publicacao),
        BASE_PUBLICA: {
            "schema_version": "1.0", "quantidade": 1, "resultados": [projetar_resumo_publicacao(publicacao)],
        },
        f"{BASE_PUBLICA}{publicacao.pk}/": projetar_publicacao(publicacao),
        f"{BASE_PUBLICA}{publicacao.pk}/series/": projetar_series_publicacao(publicacao),
    }
    for caminho in (VIGENTE, BASE_PUBLICA, f"{BASE_PUBLICA}{publicacao.pk}/", f"{BASE_PUBLICA}{publicacao.pk}/series/"):
        resposta = _consultar(origem, certificado, caminho)
        assert resposta.status_code == 200
        assert "Set-Cookie" not in resposta.headers
        bruto = resposta.text
        assert "Gestor sigiloso" not in bruto
        assert "segredo_interno" not in bruto
        assert resposta.json() == json.loads(JSONRenderer().render(esperados[caminho]))
        etag = resposta.headers["ETag"]
        condicional = requests.get(
            origem + caminho, verify=certificado, timeout=8, headers={"If-None-Match": etag},
        )
        assert condicional.status_code == 304
        assert condicional.headers["ETag"] == etag
        respostas[caminho] = (resposta.json(), etag)
    return respostas


def _abrir_websockets(pilha, origem, certificado, sessoes_por_servico):
    return {
        servico: pilha.enter_context(_websocket_teste_aberto(
            origem, certificado, caminho, sessoes_por_servico[servico],
        ))
        for servico, caminho in WEBSOCKETS.items()
    }


def test_artefatos_atuais_tem_origem_e_schema_identificados(artefatos_atuais):
    anterior, atual = (_manifesto(artefatos_atuais[nome]) for nome in ("A", "B"))
    assert anterior["commit"] == BASELINE
    assert anterior["origem"] == "commit"
    assert atual["origem"] == "worktree"
    assert anterior["sha256"] != atual["sha256"]
    assert anterior["dependencias"] == atual["dependencias"]
    for raiz in artefatos_atuais.values():
        validar_artefato(raiz, _manifesto(raiz)["sha256"])
        assert not (raiz / ".env").exists()
    # Neste retorno de código não há mudança de schema entre A/B. O teste
    # exige revisar a elegibilidade, não autoriza migrar/reverter o banco.

    def migracoes(manifesto):
        return {nome: resumo for nome, resumo in manifesto["arquivos"].items() if "/migrations/" in nome}
    assert migracoes(anterior) == migracoes(atual)


def test_snapshot_atual_exclui_configuracao_privada_e_arquivo_removido(tmp_path, monkeypatch):
    origem = tmp_path / "origem"
    (origem / "config").mkdir(parents=True)
    (origem / "config/exemplo.py").write_text("# fonte permitida\n", encoding="utf-8")
    (origem / "config/.env.py").write_text("# configuração privada sintética\n", encoding="utf-8")
    monkeypatch.setattr(artefatos_ensaio, "RAIZ", origem)

    def consultar_git(argumentos, **_kwargs):
        if "rev-parse" in argumentos:
            return BASELINE + "\n"
        return b"config/exemplo.py\0config/.env.py\0config/removido.py\0.env\0keys/chave.py\0"

    monkeypatch.setattr(artefatos_ensaio.subprocess, "check_output", consultar_git)
    copia = construir_artefato_atual(tmp_path / "copia")
    manifesto = _manifesto(copia)
    assert set(manifesto["arquivos"]) == {"config/exemplo.py"}
    assert manifesto["origem"] == "worktree"
    assert not (copia / "config/.env.py").exists()


@pytest.mark.parametrize("tipo", ["symlink", "diretorio"])
def test_snapshot_atual_rejeita_fonte_que_nao_e_arquivo_regular(tmp_path, monkeypatch, tipo):
    origem = tmp_path / "origem"
    (origem / "config").mkdir(parents=True)
    caminho = origem / "config/exemplo.py"
    if tipo == "symlink":
        caminho.symlink_to(tmp_path / "fora.py")
    else:
        caminho.mkdir()
    monkeypatch.setattr(artefatos_ensaio, "RAIZ", origem)
    monkeypatch.setattr(
        artefatos_ensaio.subprocess, "check_output",
        lambda argumentos, **_kwargs: BASELINE + "\n" if "rev-parse" in argumentos else b"config/exemplo.py\0",
    )
    with pytest.raises(ValueError, match="Fonte atual"):
        construir_artefato_atual(tmp_path / "copia")


def test_snapshot_atual_modificado_nao_pode_ser_iniciado(tmp_path):
    copia = construir_artefato_atual(tmp_path / "alterado")
    esperado = _manifesto(copia)["sha256"]
    (copia / "config/__init__.py").write_text("# alteração no ensaio\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Fonte do artefato alterada"):
        validar_artefato(copia, esperado)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("iam,dominio", [("A", "A"), ("A", "B"), ("B", "A"), ("B", "B")])
def test_matriz_atual_http_ws_e_publicacao_preenchida(
    artefatos_atuais, iam, dominio, tmp_path, sessoes, publicacao_congelada,
):
    with _topologia(artefatos_atuais, iam, dominio, tmp_path) as (origem, certificado, *_):
        for servico, caminho in CAMINHOS.items():
            assert _consultar(origem, certificado, caminho).status_code == 401
            assert _consultar(origem, certificado, caminho, sessoes["iam"]).status_code == 401
            assert _consultar(origem, certificado, caminho, sessoes[servico]).status_code == 200
        assert _consultar(origem, certificado, "/api/accounts/me/", sessoes["iam"]).status_code == 200
        assert _consultar(origem, certificado, "/api/portal/dashboard/", sessoes["iam"]).status_code == 200
        antes = _publico(origem, certificado, publicacao_congelada)
        with ExitStack() as canais:
            conexoes = _abrir_websockets(canais, origem, certificado, sessoes)
            UserRole.objects.filter(user_id=sessoes["publicacoes"].user_id).delete()
            resposta = _consultar(origem, certificado, CAMINHOS["publicacoes"], sessoes["publicacoes"])
            assert resposta.status_code == 403
            assert resposta.json()["errors"]["code"] == "permission_denied"
            assert _codigo_fechamento_websocket(*conexoes["publicacoes"]) == 4403
            assert _consultar(origem, certificado, CAMINHOS["carga"], sessoes["carga"]).status_code == 200
        assert _publico(origem, certificado, publicacao_congelada) == antes


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("alvo", ["iam", *CAMINHOS])
def test_retorno_individual_atual_preserva_demais_e_conteudo_publico(  # pylint: disable=too-many-locals
    artefatos_atuais, alvo, tmp_path, sessoes, publicacao_congelada,
):
    with _topologia(artefatos_atuais, "B", "B", tmp_path) as topologia:
        origem, certificado, pilhas, processos, portas, porta_proxy = topologia
        antes = _publico(origem, certificado, publicacao_congelada)
        pids = {servico: processo[1] for servico, processo in processos.items()}
        with ExitStack() as canais:
            conexoes = _abrir_websockets(canais, origem, certificado, sessoes)
            pilhas[alvo].close()
            if alvo == "iam":
                for servico, caminho in CAMINHOS.items():
                    resposta = _consultar(origem, certificado, caminho, sessoes[servico])
                    assert resposta.status_code == 503
                    assert resposta.json()["errors"]["code"] == "servico_iam_indisponivel"
                    assert "Set-Cookie" not in resposta.headers
                with ThreadPoolExecutor(max_workers=2) as executor:
                    codigos = list(executor.map(lambda canal: _codigo_fechamento_websocket(*canal), conexoes.values()))
                assert codigos == [4413, 4413]
                assert _publico(origem, certificado, publicacao_congelada) == antes
            else:
                assert _consultar(origem, certificado, CAMINHOS[alvo], sessoes[alvo]).status_code == 502
                for servico, caminho in CAMINHOS.items():
                    if servico != alvo:
                        assert _consultar(origem, certificado, caminho, sessoes[servico]).status_code == 200
                if alvo != "publicacoes":
                    assert _publico(origem, certificado, publicacao_congelada) == antes
            log = tmp_path / f"{alvo}-retorno-A.log"
            processos[alvo] = pilhas[alvo].enter_context(_iniciar(
                artefatos_atuais["A"], alvo, portas[alvo], porta_proxy, portas["iam"], log,
            ))
        assert _manifesto(artefatos_atuais["A"])["sha256"] in log.read_text()
        assert all(processos[servico][1] == pid for servico, pid in pids.items() if servico != alvo)
        for servico, caminho in CAMINHOS.items():
            assert _consultar(origem, certificado, caminho, sessoes[servico]).status_code == 200
        with ExitStack() as canais:
            _abrir_websockets(canais, origem, certificado, sessoes)
        assert _publico(origem, certificado, publicacao_congelada) == antes


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("produtor,consumidor", [("A", "B"), ("B", "A")])
@pytest.mark.parametrize("servico", ["carga", "publicacoes"])
def test_mensagens_atuais_entre_registros_reais(artefatos_atuais, produtor, consumidor, servico, tmp_path):
    _mensagem_entre_artefatos(artefatos_atuais, produtor, consumidor, servico, tmp_path)
