"""Unidades só geradas/verificadas; processos próprios, sem instalar supervisor."""

import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import time
from unittest.mock import Mock

import pytest

from scripts import executar_servico_isolado as entrada
from scripts import inspecao_agendadores as agendadores
from scripts import unidades_servicos as unidades
from scripts.inspecao_servicos import inspecionar_reserva


COMPONENTES = [
    ("iam", "api"), ("iam", "beat"), ("carga", "api"), ("carga", "worker"),
    ("publicacoes", "api"), ("publicacoes", "worker"), ("acoes", "api"),
]


@pytest.mark.parametrize("argumentos,esperado", [
    (["/venv/bin/celery", "-A", "config", "beat"], "BEAT_SEPARADO"),
    (["python3.12", "-m", "celery", "-A", "config", "beat"], "BEAT_SEPARADO"),
    (["python3.12", "-u", "-X", "dev", "-m", "celery", "beat"], "BEAT_SEPARADO"),
    (["python", "-IB", "-Wignore", "-m", "celery", "worker"], None),
    (["python", "/venv/bin/celery", "--app=config", "beat"], "BEAT_SEPARADO"),
    (["celery", "-Aconfig", "worker", "-B"], "BEAT_EM_WORKER"),
    (["celery", "-Aconfig", "worker", "-EB"], "BEAT_EM_WORKER"),
    (["celery", "--broker", "nao-projetar", "worker", "--beat"], "BEAT_EM_WORKER"),
    (["celery", "-A", "beat", "worker"], None),
    (["celery", "-A", "config", "worker", "-Q", "carga_org_lot"], None),
    (["celery beat -A config"], "BEAT_SEPARADO"),
    (["[celeryd:worker:MainProcess] -active-"], "INDETERMINADO"),
    (["celery", "--opcao-desconhecida", "worker"], "INDETERMINADO"),
    (["celery"], "INDETERMINADO"),
    (["python", "-c", "texto com celery beat"], None),
    (["bash", "-c", "celery beat"], None),
    ([], None),
])
def test_classificacao_limitada_sem_inferir_ausencia_por_titulo_incompleto(argumentos, esperado):
    assert agendadores.classificar_comando(argumentos) == esperado


def _proc(raiz, pid, argumentos):
    diretorio = raiz / str(pid)
    diretorio.mkdir()
    (diretorio / "cmdline").write_bytes(b"\0".join(valor.encode() for valor in argumentos) + b"\0")
    return diretorio


def test_inventario_encontra_dois_agendadores_de_checkouts_distintos_sem_projetar_segredos(tmp_path):
    _proc(tmp_path, 41, ["/checkout-a/.venv/bin/celery", "-b", "credencial-nao-projetar", "beat"])
    _proc(tmp_path, 42, ["/checkout-b/.venv/bin/celery", "worker", "-B"])
    _proc(tmp_path, 43, ["python", "-c", "nao-projetar-outro-processo"])
    resultado = agendadores.inspecionar_agendadores(tmp_path)
    assert resultado["agendadores_observados"] == 2 and resultado["leitura_completa"]
    assert resultado["processos"] == [{"pid": 41, "tipo": "BEAT_SEPARADO"}, {"pid": 42, "tipo": "BEAT_EM_WORKER"}]
    assert resultado["unicidade_global"] == "NAO_COMPROVADA"
    assert "credencial" not in json.dumps(resultado) and "checkout" not in json.dumps(resultado)


@pytest.mark.parametrize("falha", ["symlink", "fifo", "grande", "invalido", "negado", "titulo"])
def test_leitura_inconclusiva_nao_libera_preflight(tmp_path, monkeypatch, falha):
    processo = _proc(tmp_path, 50, ["celery", "beat"])
    if falha in {"symlink", "fifo"}:
        (processo / "cmdline").unlink()
        if falha == "symlink":
            (processo / "cmdline").symlink_to(tmp_path / "alvo")
        else:
            os.mkfifo(processo / "cmdline")
    elif falha == "grande":
        (processo / "cmdline").write_bytes(b"x" * (agendadores.LIMITE_COMANDO + 1))
    elif falha == "invalido":
        (processo / "cmdline").write_bytes(b"\xff\0")
    elif falha == "titulo":
        (processo / "cmdline").write_bytes(b"[celeryd:host:MainProcess] -active-\0")
    else:
        monkeypatch.setattr(agendadores, "_ler_comando", Mock(side_effect=PermissionError("nao-projetar")))
    resultado = agendadores.inspecionar_agendadores(tmp_path)
    assert not resultado["leitura_completa"]
    monkeypatch.setattr(agendadores, "inspecionar_agendadores", Mock(return_value=resultado))
    assert agendadores.main(["--exigir-ausencia"]) == 1


def test_processos_encerrados_uid_alheio_e_limite_nao_se_confundem_com_ausencia(tmp_path, monkeypatch):
    _proc(tmp_path, 60, ["celery", "beat"])
    monkeypatch.setattr(agendadores, "_ler_comando", Mock(side_effect=FileNotFoundError))
    assert agendadores.inspecionar_agendadores(tmp_path)["leitura_completa"]
    monkeypatch.setattr(agendadores.os, "getuid", lambda: -1)
    assert agendadores.inspecionar_agendadores(tmp_path)["agendadores_observados"] == 0
    monkeypatch.setattr(agendadores, "LIMITE_PROCESSOS", 0)
    assert not agendadores.inspecionar_agendadores(tmp_path)["leitura_completa"]
    assert not agendadores.inspecionar_agendadores(tmp_path / "ausente")["leitura_completa"]


@pytest.mark.parametrize("quantidade", [0, 1, 2])
def test_cli_separa_ausencia_unico_e_duplicacao(tmp_path, monkeypatch, capsys, quantidade):
    for pid in range(quantidade):
        _proc(tmp_path, pid + 100, ["celery", "beat"])
    resultado = agendadores.inspecionar_agendadores(tmp_path)
    monkeypatch.setattr(agendadores, "inspecionar_agendadores", Mock(return_value=resultado))
    assert agendadores.main([]) == (0 if quantidade == 1 else 1)
    assert agendadores.main(["--exigir-ausencia"]) == (0 if quantidade == 0 else 1)
    assert "UID_E_NAMESPACE_ATUAIS" in capsys.readouterr().out


@pytest.mark.parametrize("servico,componente", COMPONENTES)
def test_unidade_propria_sem_propagacao_de_falha_restart_automatico_ou_shell(servico, componente):
    unidade = unidades.montar_unidade(servico, componente, "/srv/gpp/versao-a", "/srv/gpp/venv/bin/python")
    assert f" {servico} {componente} --diretorio-execucao %S/gpp-isolamento --executar" in unidade
    assert "StateDirectory=gpp-isolamento\nStateDirectoryMode=0700" in unidade
    assert "Restart=no" in unidade and "Type=exec" in unidade and "UMask=0077" in unidade
    assert "KillMode=mixed" in unidade and "TimeoutStopSec=infinity" in unidade and "SendSIGKILL=no" in unidade
    assert not any(valor in unidade for valor in (
        "Requires=", "BindsTo=", "PartOf=", "bash", "ExecStop=", "EnvironmentFile=",
    ))
    assert ("scripts.inspecao_agendadores --exigir-ausencia" in unidade) == (componente == "beat")
    assert ("After=gpp-iam-api.service" in unidade) == ((servico, componente) != ("iam", "api"))


@pytest.mark.parametrize("caminho", [
    "relativo", "/tmp/../outro", "/tmp/com espaco", "/tmp/%n", "/tmp/a\nb", "/tmp/$VAR",
])
def test_gerador_recusa_expansao_injecao_e_caminho_relativo(caminho):
    with pytest.raises(ValueError):
        unidades.montar_unidade("carga", "api", caminho, sys.executable)


@pytest.mark.parametrize("servico,componente", [
    ("iam", "worker"), ("carga", "beat"), ("publicacoes", "beat"), ("acoes", "worker"),
])
def test_gerador_preserva_manifesto_sem_componentes_indevidos(servico, componente):
    with pytest.raises(ValueError):
        unidades.montar_unidade(servico, componente, "/srv/gpp", sys.executable)


def test_diretorio_compartilhado_no_plano_status_e_execucao_sem_mudar_padrao(tmp_path, monkeypatch, capsys):
    estado = tmp_path / "compartilhado"
    argumentos = ["iam", "beat", "--diretorio-execucao", str(estado)]
    assert entrada.main(argumentos) == 0
    assert str(estado / "celerybeat-schedule") in json.loads(capsys.readouterr().out)["argv"]
    assert not estado.exists()
    assert entrada.main([*argumentos, "--status"]) == 1
    assert json.loads(capsys.readouterr().out)["reserva_local"] == "AUSENTE"
    assert not estado.exists()
    monkeypatch.setenv("DJANGO_SETTINGS_MODULE", "config.settings.plataforma_quatro_piloto")
    monkeypatch.setattr(entrada, "verificar_configuracao", Mock(return_value=[]))
    executar = Mock(return_value=0)
    monkeypatch.setattr(entrada, "_executar", executar)
    assert entrada.main([*argumentos, "--executar"]) == 0
    assert executar.call_args.kwargs == {"diretorio": estado}


@pytest.mark.parametrize("caminho", ["relativo", "/tmp/../fora"])
def test_launcher_recusa_diretorio_compartilhado_invalido(caminho):
    with pytest.raises(SystemExit) as erro:
        entrada.main(["iam", "beat", "--diretorio-execucao", caminho])
    assert erro.value.code == 2


def test_geradores_importam_sem_django_config_e_nao_executam_systemctl(tmp_path):
    codigo = (
        "import sys; from scripts.unidades_servicos import montar_unidade; "
        "import scripts.inspecao_agendadores; "
        "montar_unidade('iam', 'beat', '/srv/gpp', '/usr/bin/python3'); "
        "assert not any(n == 'config' or n.startswith(('django', 'apps.', 'celery')) for n in sys.modules)"
    )
    resultado = subprocess.run(
        [sys.executable, "-c", codigo], cwd=Path.cwd(), capture_output=True, timeout=5, check=False,
    )
    assert resultado.returncode == 0
    assert not list(tmp_path.iterdir())


def test_gerador_cli_so_imprime_unidade_sem_executar_ou_gravar(tmp_path, monkeypatch, capsys):
    executar = Mock(side_effect=AssertionError("Não executar"))
    monkeypatch.setattr(subprocess, "run", executar)
    assert unidades.main([
        "publicacoes", "api", "--raiz", str(tmp_path), "--python", sys.executable,
    ]) == 0
    assert "Description=GPP isolado - publicacoes/api" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())
    executar.assert_not_called()
    with pytest.raises(SystemExit) as erro:
        unidades.main(["carga", "beat", "--raiz", str(tmp_path), "--python", sys.executable])
    assert erro.value.code == 2


@pytest.mark.parametrize("variavel", [
    "GPP_ENSAIO_AGENDADOR_BROKER", "CELERY_BROKER_URL", "DJANGO_SETTINGS_MODULE", "CELERY_CONFIG_MODULE",
])
def test_beat_de_ensaio_recusa_configuracao_operacional_antes_da_partida(variavel):
    url = "redis://127.0.0.1:32123/0"
    ambiente = os.environ.copy()
    for nome in ("DJANGO_SETTINGS_MODULE", "CELERY_CONFIG_MODULE"):
        ambiente.pop(nome, None)
    ambiente.update({nome: url for nome in (
        "GPP_ENSAIO_AGENDADOR_BROKER", "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
    )})
    ambiente[variavel] = "redis://127.0.0.1:6379/0"
    resultado = subprocess.run(
        [sys.executable, "-c", "import apps.core.tests.agendador_ensaio_app"],
        env=ambiente, capture_output=True, timeout=5, check=False,
    )
    assert resultado.returncode != 0 and b"Destino n\xc3\xa3o permitido" in resultado.stderr
    assert b"transport:" not in resultado.stdout


def test_unidades_verificadas_offline_por_systemd_sem_instalacao(tmp_path):
    arquivos = []
    for servico, componente in COMPONENTES:
        arquivo = tmp_path / f"gpp-{servico}-{componente}.service"
        arquivo.write_text(
            unidades.montar_unidade(servico, componente, str(Path.cwd()), sys.executable), encoding="utf-8",
        )
        arquivos.append(str(arquivo))
    resultado = subprocess.run(
        ["systemd-analyze", "verify", "--man=no", *arquivos],
        capture_output=True, text=True, timeout=15, check=False,
    )
    assert resultado.returncode == 0, "Verificação offline falhou; revisar stderr protegido do ensaio"


def test_beat_real_herda_lock_entre_checkouts_e_para_sem_afetar_outros_componentes(tmp_path):
    with socket.socket() as reserva:
        reserva.bind(("127.0.0.1", 0))
        porta = reserva.getsockname()[1]
    assert porta != 6379
    url = f"redis://127.0.0.1:{porta}/0"  # Sem Redis: agenda vazia, nenhum publish.
    ambiente = os.environ.copy()
    for nome in ("DJANGO_SETTINGS_MODULE", "CELERY_CONFIG_MODULE"):
        ambiente.pop(nome, None)
    ambiente.update({nome: url for nome in (
        "GPP_ENSAIO_AGENDADOR_BROKER", "CELERY_BROKER_URL", "CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL",
    )})
    ambiente["PYTHONPATH"] = str(Path.cwd())
    estado = tmp_path / "estado"
    comando = [
        sys.executable, "-m", "celery", "-A", "apps.core.tests.agendador_ensaio_app:aplicativo", "beat",
        "--schedule", str(estado / "agenda"), "--pidfile", str(estado / "beat.pid"),
        "--max-interval", "1", "--loglevel=WARNING",
    ]
    codigo = (
        "import os,sys; from pathlib import Path; "
        "from scripts.executar_servico_isolado import reservar_componente; "
        "fd=reservar_componente(Path(sys.argv[1]), 'iam-beat'); "
        "os.execv(sys.executable, sys.argv[2:])"
    )
    for nome in ("checkout-a", "checkout-b"):
        (tmp_path / nome).mkdir()
    estado.mkdir(mode=0o700)
    outros = [entrada.reservar_componente(estado, nome) for nome in ("carga-worker", "publicacoes-api")]
    try:
        with (tmp_path / "beat.log").open("wb") as log, subprocess.Popen(
            [sys.executable, "-c", codigo, str(estado), *comando],
            env=ambiente, cwd=tmp_path / "checkout-a", stdout=log, stderr=subprocess.STDOUT,
        ) as processo:
            try:
                prazo = time.monotonic() + 12
                while time.monotonic() < prazo and processo.poll() is None:
                    if (estado / "beat.pid").exists() and any(estado.glob("agenda*")):
                        break
                    time.sleep(0.1)
                assert processo.poll() is None and (estado / "beat.pid").exists()
                argumentos = agendadores._ler_comando(  # pylint: disable=protected-access
                    Path("/proc") / str(processo.pid),
                )
                assert agendadores.classificar_comando(argumentos) == "BEAT_SEPARADO"
                assert inspecionar_reserva(estado, "iam-beat") == "ATIVA"
                segundo = subprocess.run(
                    [sys.executable, "-c", codigo, str(estado), *comando],
                    env=ambiente, cwd=tmp_path / "checkout-b", capture_output=True, timeout=5, check=False,
                )
                assert segundo.returncode != 0 and b"BlockingIOError" in segundo.stderr
            finally:
                processo.terminate()
                try:
                    processo.wait(timeout=8)
                except subprocess.TimeoutExpired:
                    processo.kill()  # Somente este Beat sintético de agenda vazia, nunca processo operacional.
                    processo.wait(timeout=5)
        assert inspecionar_reserva(estado, "iam-beat") == "LIVRE"
        assert inspecionar_reserva(estado, "carga-worker") == "ATIVA"
        assert inspecionar_reserva(estado, "publicacoes-api") == "ATIVA"
        assert any(estado.glob("agenda*"))
        novo = entrada.reservar_componente(estado, "iam-beat")
        os.close(novo)
    finally:
        for descritor in outros:
            os.close(descritor)
