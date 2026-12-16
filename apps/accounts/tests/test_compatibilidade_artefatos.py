"""Código A/B real por commit; nenhum deploy, migração ou efeito externo."""

from contextlib import ExitStack, contextmanager
import base64
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import redis
import requests
from django.contrib.auth.models import Permission

from apps.accounts.models import UserRole
from apps.accounts.tests.artefatos_ensaio import (
    REVISOES, RUNNER, ambiente_ensaio, api_artefato, caminho_permitido,
    construir_artefato, processo_artefato, validar_artefato,
)
from apps.accounts.tests.test_celery_publicacoes_piloto import _aguardar, _executar_processo
from apps.accounts.tests.test_decisao_interna_banco import _sessao
from apps.accounts.tests.test_decisao_publicacoes_interna import sessao_publicacoes as _sessao_publicacoes
from apps.accounts.tests.test_isolamento_proxy_tls import _porta_livre, _proxy_tls


sessao_publicacoes = _sessao_publicacoes
CAMINHOS = {
    "carga": "/api/carga-org-lot/patriarcas/",
    "publicacoes": "/api/pub-institucional/patriarcas/",
    "acoes": "/api/acoes-pngi/eixos/",
}
VIGENTE = "/api/public/v1/publicacoes-institucionais/vigente/"


@pytest.fixture(scope="module")
def artefatos(tmp_path_factory):
    diretorio = tmp_path_factory.mktemp("artefatos-versoes")
    return {nome: construir_artefato(revisao, diretorio / nome) for nome, revisao in REVISOES.items()}


@pytest.fixture
def sessoes(gestor_carga, gestor_pngi, sessao_publicacoes, portal_admin):
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    return {
        "carga": _sessao(gestor_carga), "publicacoes": sessao_publicacoes,
        "acoes": _sessao(gestor_pngi, "ACOES_PNGI"),
        "iam": _sessao(portal_admin, "PORTAL"),
    }


def _manifesto(raiz):
    return json.loads((raiz / "manifesto.json").read_text(encoding="utf-8"))


def _iniciar(artefato, servico, porta, porta_proxy, porta_iam, log):
    perfil = "plataforma_quatro" if servico == "iam" else servico
    caminho_iam = {
        "iam": "", "carga": "/interno/iam/v1/decisoes/",
        "publicacoes": "/interno/iam/v1/decisoes-publicacoes/",
        "acoes": "/interno/iam/v1/decisoes-acoes/",
    }[servico]
    return api_artefato(
        artefato, perfil, porta, porta_proxy, f"http://127.0.0.1:{porta_iam}{caminho_iam}", log,
    )


@contextmanager
def _topologia(artefatos, iam, dominio, tmp_path):
    porta_proxy = _porta_livre()
    portas = {servico: _porta_livre() for servico in ("iam", *CAMINHOS)}
    with ExitStack() as todos:
        pilhas = {servico: todos.enter_context(ExitStack()) for servico in portas}
        processos = {}
        for servico, porta in portas.items():
            revisao = iam if servico == "iam" else dominio
            log = tmp_path / f"{servico}-{revisao}.log"
            processos[servico] = pilhas[servico].enter_context(_iniciar(
                artefatos[revisao], servico, porta, porta_proxy, portas["iam"], log,
            ))
            assert f"ENSAIO_ARTEFATO {_manifesto(artefatos[revisao])['commit']}" in log.read_text()
        origem, certificado = todos.enter_context(_proxy_tls(
            tmp_path, processos["iam"][0], processos["carga"][0], "nginx-isolamento-quatro.conf",
            porta=porta_proxy, publicacoes=processos["publicacoes"][0], acoes=processos["acoes"][0],
        ))
        yield origem, certificado, pilhas, processos, portas, porta_proxy


def _consultar(origem, certificado, caminho, sessao=None):
    return requests.get(
        origem + caminho, verify=certificado, timeout=8,
        cookies={sessao.session_cookie_name: sessao.session_key} if sessao else None,
    )


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("iam,dominio", [("A", "A"), ("A", "B"), ("B", "A"), ("B", "B")])
def test_iam_e_consumidores_de_revisoes_distintas(artefatos, iam, dominio, tmp_path, sessoes):
    with _topologia(artefatos, iam, dominio, tmp_path) as (origem, certificado, *_):
        for servico, caminho in CAMINHOS.items():
            assert _consultar(origem, certificado, caminho).status_code == 401
            assert _consultar(origem, certificado, caminho, sessoes["iam"]).status_code == 401
            resposta = _consultar(origem, certificado, caminho, sessoes[servico])
            assert resposta.status_code == 200, (servico, resposta.status_code)
        assert _consultar(origem, certificado, "/api/accounts/me/", sessoes["iam"]).status_code == 200
        assert _consultar(origem, certificado, VIGENTE).status_code in {200, 404}
        UserRole.objects.filter(user_id=sessoes["publicacoes"].user_id).delete()
        resposta = _consultar(origem, certificado, CAMINHOS["publicacoes"], sessoes["publicacoes"])
        assert resposta.status_code == 403
        assert resposta.json()["errors"]["code"] == "permission_denied"
        assert _consultar(origem, certificado, CAMINHOS["carga"], sessoes["carga"]).status_code == 200


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("alvo", ["iam", *CAMINHOS])
def test_rollback_individual_para_artefato_anterior(artefatos, alvo, tmp_path, sessoes):
    with _topologia(artefatos, "B", "B", tmp_path) as topologia:
        origem, certificado, pilhas, processos, portas, porta_proxy = topologia
        pids = {servico: processo[1] for servico, processo in processos.items()}
        pilhas[alvo].close()
        if alvo == "iam":
            for servico, caminho in CAMINHOS.items():
                resposta = _consultar(origem, certificado, caminho, sessoes[servico])
                assert resposta.status_code == 503
                assert resposta.json()["errors"]["code"] == "servico_iam_indisponivel"
            assert _consultar(origem, certificado, VIGENTE).status_code in {200, 404}
        else:
            assert _consultar(origem, certificado, CAMINHOS[alvo], sessoes[alvo]).status_code == 502
            for servico, caminho in CAMINHOS.items():
                if servico != alvo:
                    assert _consultar(origem, certificado, caminho, sessoes[servico]).status_code == 200
        log = tmp_path / f"{alvo}-rollback-A.log"
        processos[alvo] = pilhas[alvo].enter_context(_iniciar(
            artefatos["A"], alvo, portas[alvo], porta_proxy, portas["iam"], log,
        ))
        assert f"ENSAIO_ARTEFATO {_manifesto(artefatos['A'])['commit']}" in log.read_text()
        for servico, caminho in CAMINHOS.items():
            assert _consultar(origem, certificado, caminho, sessoes[servico]).status_code == 200
        assert _consultar(origem, certificado, VIGENTE).status_code in {200, 404}
        assert all(processos[servico][1] == pid for servico, pid in pids.items() if servico != alvo)


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("produtor,consumidor", [("A", "B"), ("B", "A")])
@pytest.mark.parametrize("servico", ["carga", "publicacoes"])
def test_mensagem_real_entre_registros_de_tarefas_de_versoes_distintas(
    artefatos, produtor, consumidor, servico, tmp_path,
):
    broker = f"redis://127.0.0.1:{_porta_livre()}/0"
    cliente = redis.Redis.from_url(broker)
    porta = str(cliente.connection_pool.connection_kwargs["port"])
    log_redis = tmp_path / "redis.log"
    with _executar_processo([
        "redis-server", "--bind", "127.0.0.1", "--port", porta,
        "--save", "", "--appendonly", "no", "--dir", str(tmp_path),
    ], ambiente_ensaio(), log_redis) as servidor:
        def pronto():
            try:
                return cliente.ping()
            except redis.RedisError:
                return False

        _aguardar(pronto, servidor, log_redis)
        extras = {"GPP_ENSAIO_BROKER_URL": broker}
        with processo_artefato(
            artefatos[produtor], "publicar", [servico], tmp_path / "produtor.log", extras,
        ) as publicador:
            assert publicador.wait(timeout=15) == 0
        fila = "carga_org_lot" if servico == "carga" else "pub_institucional"
        assert cliente.llen(fila) == 1
        envelope = json.loads(cliente.lindex(fila, 0))
        assert "gpp_session_" not in json.dumps(envelope)
        assert b"gpp_session_" not in base64.b64decode(envelope["body"])
        log_worker = tmp_path / "worker.log"
        with processo_artefato(artefatos[consumidor], "worker", [servico], log_worker, extras) as worker:
            _aguardar(lambda: cliente.llen("ensaio:versoes:recebidas") == 1, worker, log_worker)
            recebida = json.loads(cliente.lindex("ensaio:versoes:recebidas", 0))
            assert recebida["commit"] == _manifesto(artefatos[consumidor])["commit"]
            assert recebida["sha256"] == _manifesto(artefatos[consumidor])["sha256"]
            assert recebida["fonte"] == f"apps/{fila}/tasks.py"
            assert recebida["args"] == (
                [32000] if servico == "carga" else ["00000000-0000-4000-8000-000000032000"]
            )
            assert recebida["kwargs"] == {}


@pytest.mark.parametrize("nome", [
    ".env", "config/.env", "config/.env.py", "keys/chave.py", "../config/base.py", "",
])
def test_artefato_nao_inclui_segredos_ou_caminho_externo(nome):
    assert not caminho_permitido(nome)


def test_artefatos_identificados_sem_configuracao_privada(artefatos):
    manifestos = [_manifesto(raiz) for raiz in artefatos.values()]
    assert len({m["commit"] for m in manifestos}) == 2
    assert len({m["sha256"] for m in manifestos}) == 2
    assert manifestos[0]["dependencias"] == manifestos[1]["dependencias"]
    assert manifestos[0]["python"] == manifestos[1]["python"] == sys.version.split()[0]
    for raiz in artefatos.values():
        manifesto = validar_artefato(raiz, _manifesto(raiz)["sha256"])
        assert not (raiz / ".env").exists()
        assert all(caminho_permitido(nome) for nome in manifesto["arquivos"])


def test_integridade_recusa_fonte_modificada(tmp_path):
    raiz = construir_artefato(REVISOES["A"], tmp_path / "alterado")
    caminho = raiz / "config/__init__.py"
    caminho.write_text("# alterado no ensaio\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Fonte do artefato alterada"):
        validar_artefato(raiz, _manifesto(raiz)["sha256"])


@pytest.mark.parametrize("banco", ["gpp_plataform", "test_gpp_plataform", ""])
def test_runner_recusa_banco_sem_guarda_e_nao_imprime_segredo(banco):
    ambiente = {
        "PATH": os.environ["PATH"], "GPP_ENSAIO_TEST_DB_NAME": banco,
        "DB_NAME": "gpp_plataform", "DB_PASSWORD": "senha-sintetica-nao-imprimir",
    }
    resultado = subprocess.run(
        [sys.executable, str(RUNNER), "/inexistente", "resumo", "api", "carga"],
        env=ambiente, capture_output=True, text=True, timeout=10, check=False,
    )
    assert resultado.returncode == 1
    assert "ENSAIO_FALHA ValueError" in resultado.stdout
    assert "senha-sintetica" not in resultado.stdout + resultado.stderr


def test_pipeline_disponibiliza_commits_do_ensaio():
    import yaml  # pylint: disable=import-outside-toplevel

    caminho = Path(__file__).resolve().parents[3] / ".github/workflows/security.yml"
    fluxo = yaml.safe_load(caminho.read_text(encoding="utf-8"))
    checkout = fluxo["jobs"]["tests"]["steps"][0]
    assert checkout["uses"].startswith("actions/checkout@")
    assert checkout["with"]["fetch-depth"] == 0
