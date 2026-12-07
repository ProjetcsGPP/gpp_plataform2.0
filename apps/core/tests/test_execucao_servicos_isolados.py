"""Composição, preflight e locks reais sem iniciar serviços operacionais."""

from importlib import import_module
import json
import os
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from scripts.perfis_execucao import (
    CAMINHOS_IAM, FLAGS, PERFIS, TAREFAS_PERIODICAS, montar_comando, verificar_perfil,
)
from scripts import executar_servico_isolado as entrada


def _configuracao(servico):
    perfil = PERFIS[servico]
    configuracao = SimpleNamespace(
        SETTINGS_MODULE=f"config.settings.{perfil.modulo}",
        ROOT_URLCONF=f"config.urls_{perfil.modulo}",
        ASGI_APPLICATION=f"config.asgi_{perfil.modulo}.application",
        IAM_TOKEN_SERVICO_CARGA="c" * 64,
        IAM_TOKEN_SERVICO_PUBLICACOES="p" * 64,
        IAM_TOKEN_SERVICO_ACOES="a" * 64,
        GPP_CELERY_TASK_PACKAGES=(f"apps.{perfil.fila}",) if perfil.fila else (),
        CELERY_BEAT_SCHEDULE={},
        CELERY_TASK_ROUTES={f"{fila}.*": {"queue": fila} for fila in (
            "carga_org_lot", "pub_institucional",
        )},
    )
    for atributo in FLAGS[servico]:
        setattr(configuracao, atributo, True)
    if servico != "iam":
        setattr(configuracao, f"IAM_URL_{perfil.prefixo}", f"http://127.0.0.1:8000{CAMINHOS_IAM[servico]}")
        setattr(configuracao, f"GPP_BLOQUEAR_MIGRACOES_NO_PROCESSO_{perfil.sufixo}", True)
    else:
        configuracao.CELERY_BEAT_SCHEDULE = {
            str(indice): {"task": tarefa, "schedule": 30}
            for indice, tarefa in enumerate(sorted(TAREFAS_PERIODICAS))
        }
    return configuracao


@pytest.mark.parametrize("servico", PERFIS)
def test_manifesto_e_perfis_reais_coerentes(servico):
    configuracao = _configuracao(servico)
    assert verificar_perfil(servico, configuracao) == []
    modulo = import_module(configuracao.SETTINGS_MODULE)
    # Tokens são sintéticos; verifica flags/rotas/pacotes dos settings reais,
    # não disponibilidade de dependências nem provisionamento operacional.
    for atributo in (
        "ROOT_URLCONF", "ASGI_APPLICATION", "GPP_CELERY_TASK_PACKAGES",
        "CELERY_BEAT_SCHEDULE", "CELERY_TASK_ROUTES", *FLAGS[servico],
    ):
        setattr(configuracao, atributo, getattr(modulo, atributo, {}))
    assert verificar_perfil(servico, configuracao) == []


@pytest.mark.parametrize("servico", PERFIS)
def test_comandos_api_sem_reload_com_loopback_e_modulo_proprio(servico, tmp_path):
    comando = montar_comando(servico, "api", sys.executable, tmp_path)
    assert comando[1:6] == ["-m", "daphne", "-b", "127.0.0.1", "-p"]
    assert comando[-1] == f"config.asgi_{PERFIS[servico].modulo}:application"
    assert str(PERFIS[servico].porta) in comando


@pytest.mark.parametrize("servico", ("carga", "publicacoes"))
def test_worker_nunca_escuta_fila_padrao_ou_beat(servico, tmp_path):
    comando = montar_comando(servico, "worker", sys.executable, tmp_path)
    assert comando[comando.index("-Q") + 1] == PERFIS[servico].fila
    assert "-B" not in comando
    assert "--beat" not in comando
    assert "--hostname" in comando


@pytest.mark.parametrize("servico,componente", [
    ("iam", "worker"), ("acoes", "worker"), ("acoes", "beat"),
    ("carga", "beat"), ("publicacoes", "beat"),
])
def test_recusa_componentes_nao_permitidos(servico, componente, tmp_path):
    with pytest.raises(ValueError, match="Componente não permitido"):
        montar_comando(servico, componente, sys.executable, tmp_path)


def test_beat_tem_estado_exclusivo(tmp_path):
    comando = montar_comando("iam", "beat", sys.executable, tmp_path)
    assert comando[comando.index("--schedule") + 1] == str(tmp_path / "celerybeat-schedule")
    assert comando[comando.index("--pidfile") + 1] == str(tmp_path / "beat.pid")


@pytest.mark.parametrize("servico,atributo", [
    (servico, atributo) for servico, atributos in FLAGS.items() for atributo in atributos
])
def test_flag_remota_desativada_bloqueia_execucao(servico, atributo):
    configuracao = _configuracao(servico)
    setattr(configuracao, atributo, False)
    assert f"Flag obrigatória desativada: {atributo}" in verificar_perfil(servico, configuracao)


@pytest.mark.parametrize("url", [
    "http://externo:8000/interno/iam/v1/decisoes/",
    "http://segredo:senha@localhost:8000/interno/iam/v1/decisoes/",
    "http://localhost:8000/interno/iam/v1/decisoes/?token=segredo",
    "http://localhost:99999/interno/iam/v1/decisoes/",
    "http://localhost:8000/outro/", "",
])
def test_url_insegura_recusada_sem_expor_valor(url):
    configuracao = _configuracao("carga")
    configuracao.IAM_URL_CARGA = url
    pendencias = verificar_perfil("carga", configuracao)
    assert "URL IAM incompatível com o piloto local" in pendencias
    assert "senha" not in str(pendencias)
    assert "token=segredo" not in str(pendencias)


@pytest.mark.parametrize("atributo,valor", [
    ("GPP_CELERY_TASK_PACKAGES", ("apps.carga_org_lot", "apps.pub_institucional")),
    ("CELERY_BEAT_SCHEDULE", {"indevido": {"task": "outra"}}),
    ("CELERY_TASK_ROUTES", {}), ("CELERY_TASK_ALWAYS_EAGER", True),
    ("CELERY_IMPORTS", ("apps.pub_institucional.tasks",)),
    ("CELERY_INCLUDE", ("apps.pub_institucional.tasks",)),
    ("GPP_BLOQUEAR_MIGRACOES_NO_PROCESSO_CARGA", False),
    ("SETTINGS_MODULE", "config.settings.development"),
    ("ROOT_URLCONF", "config.urls"), ("ASGI_APPLICATION", "config.asgi.application"),
    ("IAM_TOKEN_SERVICO_CARGA", ""), ("IAM_TOKEN_SERVICO_CARGA", "p" * 64),
    ("IAM_TOKEN_SERVICO_CARGA", "x" * 63 + "\n"),
])
def test_preflight_recusa_configuracao_incoerente(atributo, valor):
    configuracao = _configuracao("carga")
    setattr(configuracao, atributo, valor)
    assert verificar_perfil("carga", configuracao)


def test_plano_padrao_nao_carrega_settings_nem_cria_locks(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path / "nao-criado")
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(side_effect=AssertionError))
    assert entrada.main(["publicacoes", "api"]) == 0
    assert json.loads(capsys.readouterr().out)["settings"] == "config.settings.publicacoes_piloto"
    assert not (tmp_path / "nao-criado").exists()


def test_settings_conflitante_nao_inicia(monkeypatch, capsys):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.development")
    assert entrada.main(["carga", "api", "--executar"]) == 1
    assert "conflita" in capsys.readouterr().out


def test_configuracao_invalida_nao_expoe_excecao_ou_inicia(monkeypatch, capsys):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.carga_piloto")
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(side_effect=ValueError("senha-secreta")))
    executar = Mock()
    monkeypatch.setattr(entrada.os, "execv", executar)
    assert entrada.main(["carga", "api", "--executar"]) == 1
    assert "senha-secreta" not in capsys.readouterr().out
    executar.assert_not_called()


def test_verificacao_valida_nao_inicia_componente(monkeypatch):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.carga_piloto")
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(return_value=[]))
    executar = Mock()
    monkeypatch.setattr(entrada.os, "execv", executar)
    assert entrada.main(["carga", "api", "--verificar"]) == 0
    executar.assert_not_called()


def test_execucao_preserva_pid_e_comando_sem_shell(monkeypatch, tmp_path):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.carga_piloto")
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path)
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(return_value=[]))
    executar = Mock()
    monkeypatch.setattr(entrada.os, "execv", executar)
    assert entrada.main(["carga", "worker", "--executar"]) == 0
    executar.assert_called_once_with(
        sys.executable, montar_comando("carga", "worker", sys.executable, tmp_path),
    )


def test_lock_recusa_duplicacao_e_relibera_apos_saida(tmp_path):
    primeiro = entrada.reservar_componente(tmp_path, "iam-beat")
    try:
        with pytest.raises(BlockingIOError):
            entrada.reservar_componente(tmp_path, "iam-beat")
        outro = entrada.reservar_componente(tmp_path, "publicacoes-worker")
        os.close(outro)
    finally:
        os.close(primeiro)
    novo = entrada.reservar_componente(tmp_path, "iam-beat")
    os.close(novo)


@pytest.mark.parametrize("tipo", ("diretorio", "permissao", "symlink", "hardlink"))
def test_lock_recusa_diretorio_ou_arquivo_inseguro(tmp_path, tipo):
    caminho = tmp_path / "iam-beat.lock"
    if tipo == "diretorio":
        tmp_path.chmod(0o755)
    elif tipo == "permissao":
        caminho.touch(mode=0o644)
    else:
        destino = tmp_path / "destino"
        destino.touch(mode=0o600)
        if tipo == "symlink":
            caminho.symlink_to(destino)
        else:
            os.link(destino, caminho)
    with pytest.raises((OSError, ValueError)):
        entrada.reservar_componente(tmp_path, "iam-beat")


def test_lock_persiste_em_exec_real_e_libera_apos_sigterm(tmp_path):
    codigo = (
        "import os, sys; from pathlib import Path; "
        "from scripts.executar_servico_isolado import reservar_componente; "
        "fd = reservar_componente(Path(sys.argv[1]), 'iam-beat'); "
        "os.execv(sys.executable, [sys.executable, '-c', "
        "\"print('reservado', flush=True); input()\"])"
    )
    with subprocess.Popen(
        [sys.executable, "-c", codigo, str(tmp_path)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
    ) as processo:
        try:
            # select limita a espera sem deixar teste travado em readline.
            import select  # pylint: disable=import-outside-toplevel

            assert select.select([processo.stdout], [], [], 5)[0]
            assert processo.stdout.readline().strip() == "reservado"
            with pytest.raises(BlockingIOError):
                entrada.reservar_componente(tmp_path, "iam-beat")
        finally:
            processo.terminate()
            processo.wait(timeout=5)
    novo = entrada.reservar_componente(tmp_path, "iam-beat")
    os.close(novo)
    assert Path(tmp_path / "iam-beat.lock").exists()


def test_preflight_em_processo_novo_nao_conflita_com_default_do_celery():
    ambiente = os.environ.copy()
    ambiente.pop("DJANGO_SETTINGS_MODULE", None)
    resultado = subprocess.run(
        [sys.executable, "-m", "scripts.executar_servico_isolado", "carga", "api", "--verificar"],
        env=ambiente, capture_output=True, text=True, timeout=10, check=False,
    )
    # Configuração operacional pode estar incompleta; nunca revelar valores.
    assert resultado.returncode in (0, 1)
    assert "conflita" not in resultado.stdout
    assert "sobrescreveu o perfil" not in resultado.stdout
    assert "Composição divergente" not in resultado.stdout
    assert "Flag obrigatória desativada" not in resultado.stdout
    assert "Configuração local coerente" in resultado.stdout or "PENDENTE:" in resultado.stdout


def test_pendencia_impede_execucao_sem_criar_lock(monkeypatch, tmp_path):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.carga_piloto")
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path / "ausente")
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(return_value=["Token ausente"]))
    executar = Mock()
    monkeypatch.setattr(entrada.os, "execv", executar)
    assert entrada.main(["carga", "api", "--executar"]) == 1
    executar.assert_not_called()
    assert not entrada.DIRETORIO.exists()


def test_falha_de_exec_libera_lock_sem_repetir_ou_expor_erro(monkeypatch, tmp_path, capsys):
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.carga_piloto")
    monkeypatch.setattr(entrada, "DIRETORIO", tmp_path)
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(return_value=[]))
    executar = Mock(side_effect=OSError("senha-secreta"))
    monkeypatch.setattr(entrada.os, "execv", executar)
    assert entrada.main(["carga", "api", "--executar"]) == 1
    executar.assert_called_once()
    assert "senha-secreta" not in capsys.readouterr().out
    descritor = entrada.reservar_componente(tmp_path, "carga-api")
    os.close(descritor)


def test_beat_recusa_agenda_com_mesma_tarefa_duplicada():
    configuracao = _configuracao("iam")
    configuracao.CELERY_BEAT_SCHEDULE["duplicada"] = configuracao.CELERY_BEAT_SCHEDULE["0"].copy()
    assert "Agenda do Beat único diverge do inventário" in verificar_perfil("iam", configuracao)
