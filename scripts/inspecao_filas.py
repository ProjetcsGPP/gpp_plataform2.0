"""Diagnóstico opt-in do Redis local e consumidor exclusivo; não é Monitor.

Só lê comprimentos das listas de prioridades. active_queues envia controle
Celery temporário, nunca tarefa de negócio. Um subprocesso limita também
carregamento de settings e reconexões internas das bibliotecas a 12 segundos.
Não usar a amostra como autorização, prova de conclusão ou gatilho de retry.
"""

import argparse
from contextlib import redirect_stdout
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from urllib.parse import urlsplit

from scripts.perfis_execucao import PERFIS


PRAZO_SEGUNDOS = 12
LIMITE_SAIDA = 4096
SEPARADOR = "\x06\x16"
PRIORIDADES = [0, 3, 6, 9]
SITUACOES_CONSUMIDOR = {
    "NAO_CONSULTADO", "SEM_RESPOSTA", "RESPOSTA_INVALIDA",
    "FILA_DIVERGENTE", "CONSUMIDOR_CONFIRMADO",
}


def validar_destino(servico, worker):
    """Somente nomes exatos da própria aplicação; nunca broadcast sem destino."""
    if servico not in {"carga", "publicacoes"} or not isinstance(worker, str):
        raise ValueError("Destino de inspeção inválido")
    if not re.fullmatch(rf"gpp-{servico}@[A-Za-z0-9][A-Za-z0-9_.-]{{0,127}}", worker):
        raise ValueError("Informe o nome exato do worker da própria aplicação")


def validar_broker(url, opcoes):
    """Recusa topologias/layouts não suportados, em vez de declarar fila vazia."""
    partes = urlsplit(url)
    if not (
        partes.scheme == "redis" and partes.hostname in {"127.0.0.1", "::1"}
        and partes.port and 0 < partes.port < 65536
        and re.fullmatch(r"/[0-9]{1,2}", partes.path)
        and not partes.query and not partes.fragment
        and isinstance(opcoes, dict)
        and not set(opcoes) - {"priority_steps", "sep", "global_keyprefix"}
    ):
        raise ValueError("Broker/layout não suportado pelo diagnóstico local")
    prioridades = opcoes.get("priority_steps", PRIORIDADES)
    prefixo = opcoes.get("global_keyprefix", "")
    if not (
        isinstance(prioridades, (list, tuple)) and 1 <= len(prioridades) <= 10
        and all(isinstance(valor, int) and not isinstance(valor, bool) and 0 <= valor <= 9 for valor in prioridades)
        and list(prioridades) == sorted(set(prioridades)) and prioridades[0] == 0
        and opcoes.get("sep", SEPARADOR) == SEPARADOR
        and isinstance(prefixo, str) and len(prefixo) <= 64
        and re.fullmatch(r"[A-Za-z0-9:_-]*", prefixo)
    ):
        raise ValueError("Layout de prioridades não suportado")
    return list(prioridades), prefixo


def projetar_consumidor(resposta, worker, fila):
    """Não devolve nomes alheios, exchanges, argumentos ou resposta bruta."""
    if not resposta:
        return "SEM_RESPOSTA"
    if not isinstance(resposta, dict) or set(resposta) != {worker}:
        return "RESPOSTA_INVALIDA"
    filas = resposta[worker]
    if not isinstance(filas, list) or not 1 <= len(filas) <= 64 or any(
        not isinstance(item, dict) or not isinstance(item.get("name"), str) for item in filas
    ):
        return "RESPOSTA_INVALIDA"
    return "CONSUMIDOR_CONFIRMADO" if [item["name"] for item in filas] == [fila] else "FILA_DIVERGENTE"


def _resultado(servico, worker):
    return {
        "servico": servico, "fila": PERFIS[servico].fila, "worker": worker,
        "broker": "NAO_CONFIRMADO", "aguardando": None,
        "consumidor": "NAO_CONSULTADO", "em_execucao": "NAO_AVALIADO",
    }


def _consultar_consumidor(url, opcoes, worker, fila):
    """Protocolo de controle Celery, sem app global nem pool de outro broker."""
    from kombu import Connection  # pylint: disable=import-outside-toplevel
    from kombu.pidbox import Mailbox  # pylint: disable=import-outside-toplevel

    with Connection(url, connect_timeout=1, transport_options={
        **opcoes, "socket_connect_timeout": 1, "socket_timeout": 2, "max_retries": 0,
    }) as conexao:
        caixa = Mailbox(
            "celery", type="fanout", connection=conexao, serializer="json", accept=["json"],
            reply_queue_ttl=3, reply_queue_expires=5,
        )
        respostas = caixa.call([worker], "active_queues", timeout=2)
        if not respostas:
            return "SEM_RESPOSTA"
        if not isinstance(respostas, list) or len(respostas) != 1:
            return "RESPOSTA_INVALIDA"
        return projetar_consumidor(respostas[0], worker, fila)


def consultar_fila(servico, worker, url, opcoes):
    """Uma amostra; LLEN não enxerga reservadas, ETA ou hash global unacked."""
    validar_destino(servico, worker)
    prioridades, prefixo = validar_broker(url, opcoes)
    # Imports tardios: o supervisor do diagnóstico não inicializa Celery/Django.
    import redis  # pylint: disable=import-outside-toplevel
    from redis.backoff import NoBackoff  # pylint: disable=import-outside-toplevel
    from redis.retry import Retry  # pylint: disable=import-outside-toplevel

    resultado = _resultado(servico, worker)
    fila = resultado["fila"]
    try:
        with redis.Redis.from_url(
            url, socket_connect_timeout=1, socket_timeout=2,
            retry=Retry(NoBackoff(), 0), retry_on_timeout=False,
        ) as cliente:
            cliente.ping()
            # Não ler conteúdo de lista, unacked global ou catálogo de chaves.
            with cliente.pipeline(transaction=False) as consultas:
                for prioridade in prioridades:
                    chave = f"{prefixo}{fila}" + (f"{SEPARADOR}{prioridade}" if prioridade else "")
                    consultas.llen(chave)
                resultado["aguardando"] = sum(consultas.execute())
            resultado["broker"] = "DISPONIVEL"
    except redis.RedisError:
        return resultado  # Nunca imprimir URL, credencial ou texto da exceção.
    try:
        resultado["consumidor"] = _consultar_consumidor(url, opcoes, worker, fila)
    except Exception:  # Bibliotecas de transporte variam; nunca projetar a exceção.
        resultado["consumidor"] = "SEM_RESPOSTA"
    return resultado


def _consultar_perfil(servico, worker):
    """Carrega somente o perfil escolhido, sem django.setup/provisionamento."""
    modulo = f"config.settings.{PERFIS[servico].modulo}"
    atual = os.environ.get("DJANGO_SETTINGS_MODULE")
    if atual and atual != modulo:
        raise ValueError("Perfil conflitante")
    os.environ["DJANGO_SETTINGS_MODULE"] = modulo
    from django.conf import settings  # pylint: disable=import-outside-toplevel

    url = settings.CELERY_BROKER_URL
    opcoes = getattr(settings, "CELERY_BROKER_TRANSPORT_OPTIONS", {})
    if (
        os.environ.get("DJANGO_SETTINGS_MODULE") != modulo
        or getattr(settings, "CELERY_CONTROL_EXCHANGE", "celery") != "celery"
        or any(
            getattr(settings, nome, url) not in (None, url)
            for nome in ("CELERY_BROKER_READ_URL", "CELERY_BROKER_WRITE_URL")
        )
    ):
        raise ValueError("Perfil/broker divergente")
    return consultar_fila(servico, worker, url, opcoes)


def inspecionar_fila(servico, worker):
    """Prazo externo inclui settings, sockets e retry interno do controle Celery."""
    validar_destino(servico, worker)
    resultado = _resultado(servico, worker)
    # Arquivo temporário 0600 evita buffering ilimitado em memória. Saída do
    # filho é apenas projeção JSON; logs de biblioteca nunca são publicados.
    with tempfile.TemporaryFile() as saida:
        try:
            processo = subprocess.run(
                [sys.executable, "-m", "scripts.inspecao_filas", servico,
                 "--worker", worker, "--amostra-interna"],
                cwd=os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                stdout=saida, stderr=subprocess.DEVNULL, timeout=PRAZO_SEGUNDOS,
                check=False,
            )
            saida.seek(0)
            conteudo = saida.read(LIMITE_SAIDA + 1)
            if processo.returncode != 0 or len(conteudo) > LIMITE_SAIDA:
                return resultado
            amostra = json.loads(conteudo)
            if not isinstance(amostra, dict):
                return resultado
            # Projeção fechada mesmo em falha/alteração do executor filho.
            if (
                amostra.get("broker") == "DISPONIVEL"
                and isinstance(amostra.get("aguardando"), int)
                and not isinstance(amostra["aguardando"], bool) and amostra["aguardando"] >= 0
                and amostra.get("consumidor") in SITUACOES_CONSUMIDOR
            ):
                resultado.update({nome: amostra[nome] for nome in ("broker", "aguardando", "consumidor")})
        except (OSError, TypeError, ValueError, subprocess.TimeoutExpired):
            pass
    return resultado


def main(argumentos=None):
    """Somente consulta explícita; não aceita URL, fila ou comando de controle."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("servico", choices=("carga", "publicacoes"))
    parser.add_argument("--worker", required=True, help="Nome exato: gpp-<servico>@<hostname>")
    parser.add_argument("--amostra-interna", action="store_true", help=argparse.SUPPRESS)
    opcoes = parser.parse_args(argumentos)
    try:
        validar_destino(opcoes.servico, opcoes.worker)
    except ValueError as exc:
        parser.error(str(exc))
    if opcoes.amostra_interna:
        # Settings/libs podem escrever detalhes de conexão. Não repassar ao pai.
        logging.disable(logging.CRITICAL)
        try:
            with open(os.devnull, "w", encoding="utf-8") as descarte, redirect_stdout(descarte):
                resultado = _consultar_perfil(opcoes.servico, opcoes.worker)
        except Exception:
            resultado = _resultado(opcoes.servico, opcoes.worker)
    else:
        resultado = inspecionar_fila(opcoes.servico, opcoes.worker)
    print(json.dumps(resultado, ensure_ascii=False, indent=2))
    if opcoes.amostra_interna:
        return 0  # Transporte da amostra, não aceite de saúde do consumidor.
    return 0 if resultado["consumidor"] == "CONSUMIDOR_CONFIRMADO" else 1


if __name__ == "__main__":
    raise SystemExit(main())
