"""SIGKILL real do importador, com estado observado por outra conexão PostgreSQL."""

import hashlib
import json
import os
from pathlib import Path
import select
import signal
import subprocess
import sys
from io import StringIO
from uuid import UUID

import pytest
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection

from apps.pub_institucional.models import ColetaEflow, PatriarcaEdocs
from apps.pub_institucional.services.publicacoes import selecionar_coleta_eflow

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.mark.parametrize("etapa", [
    "inicio_nao_confirmado", "inicio_confirmado", "conclusao_nao_confirmada",
])
def test_queda_real_nao_inventa_conclusao_nem_recupera_snapshot(etapa):
    """Mata somente o filho próprio, nunca um backend PostgreSQL/serviço externo."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_database()")
        assert cursor.fetchone()[0] == "test_gpp_plataform"
    PatriarcaEdocs.objects.create(
        id_externo=UUID("142e5085-4248-4211-80e5-f9e7d0ca4f9e"),
        sigla="PMAB", nome="Águia Branca", tipo_agente=5,
        descricao_tipo_agente="Organizacao",
    )
    ambiente = {**os.environ, "GPP_ENSAIO_TEST_DB_NAME": "test_gpp_plataform"}
    raiz = Path(__file__).resolve().parents[3]
    with subprocess.Popen(
        [sys.executable, "-m", "apps.pub_institucional.tests.interrupcao_eflow_runner", etapa],
        cwd=raiz, env=ambiente, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        text=True,
    ) as processo:
        try:
            pronto, _, _ = select.select([processo.stdout], [], [], 40)
            assert pronto, "Processo não alcançou a barreira em 40 segundos"
            mensagem = processo.stdout.readline()
            assert mensagem, "Processo terminou antes da barreira (detalhes sensíveis omitidos)"
            barreira = json.loads(mensagem)
            assert barreira["etapa"] == etapa
            coleta_id = UUID(barreira["coleta_id"])
            processo.kill()
            processo.communicate(timeout=10)
            assert processo.returncode == -signal.SIGKILL
        finally:
            if processo.poll() is None:
                processo.kill()
                processo.communicate(timeout=10)

    if etapa == "inicio_nao_confirmado":
        assert not ColetaEflow.objects.exists()
        return

    coleta = ColetaEflow.objects.get(pk=coleta_id)
    assert coleta.situacao == "EM_PROCESSAMENTO"
    assert coleta.concluida_em is None
    assert coleta.codigo_erro == coleta.mensagem_erro == ""
    assert coleta.quantidade_fluxos == 0
    assert coleta.quantidade_orgaos_participantes == coleta.quantidade_setores_ativos == 0
    assert coleta.orgaos_maior_quantidade_fluxos == coleta.distribuicao_publico_alvo == []
    assert coleta.definicoes.count() == coleta.resultados_calculo.count() == 0
    assert coleta.criado_por_id == 700031
    conteudo = bytes(coleta.arquivo_conteudo)
    assert coleta.arquivo_tamanho_bytes == len(conteudo)
    assert coleta.arquivo_hash_sha256 == hashlib.sha256(conteudo).hexdigest()
    evento = coleta.eventos_auditoria.get()
    assert evento.tipo_evento == "COLETA_INICIADA"
    assert evento.criado_por_id == 700031
    assert evento.criado_por_nome == "Ensaio de interrupção"
    assert selecionar_coleta_eflow(2024, 1) is None

    # O comando de perfis legados não é um recuperador de importações. Não
    # mudar estado nem criar resultados/auditoria a partir de uma fonte parcial.
    with pytest.raises(CommandError, match="Nenhuma coleta E-Flow concluída"):
        call_command("gerar_resultados_eflow", coleta_id=str(coleta.pk), stdout=StringIO())
    coleta.refresh_from_db()
    assert coleta.situacao == "EM_PROCESSAMENTO"
    assert coleta.resultados_calculo.count() == 0
    assert coleta.eventos_auditoria.count() == 1
