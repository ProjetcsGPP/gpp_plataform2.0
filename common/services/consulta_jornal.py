"""Inspeção local restrita: projeções validadas, nunca payload bruto do arquivo."""

from collections import Counter
from datetime import datetime
import heapq
import json
import re
from uuid import UUID

from common.services.arquivo_jornal import FalhaJornalLocal, percorrer_jornal
from common.services.jornal_local import EventoJornal, obter_configuracao_jornal
from common.services.pesquisa_jornal import FiltrosPesquisaJornal

_CAMPOS_EVENTO = {"versao", "id", "aplicacao", "evento", "correlacao", "ocorrido_em", "dados"}


def _objeto_sem_duplicatas(pares):
    objeto = {}
    for chave, valor in pares:
        if chave in objeto:
            raise FalhaJornalLocal("JSON_INVALIDO")
        objeto[chave] = valor
    return objeto


def _validar_evento(conteudo, identificador, aplicacao):
    try:
        objeto = json.loads(conteudo.decode("utf-8"), object_pairs_hook=_objeto_sem_duplicatas)
        if not isinstance(objeto, dict) or objeto.keys() != _CAMPOS_EVENTO:
            raise FalhaJornalLocal("EVENTO_INVALIDO")
        if (not isinstance(objeto["versao"], int) or isinstance(objeto["versao"], bool)
                or objeto["versao"] != 1):
            raise FalhaJornalLocal("VERSAO_INCOMPATIVEL")
        if objeto["id"] != identificador or objeto["aplicacao"] != aplicacao:
            raise FalhaJornalLocal("IDENTIDADE_DIVERGENTE")
        evento = EventoJornal(
            aplicacao, objeto["evento"], objeto["correlacao"], objeto["dados"],
            identificador=UUID(objeto["id"]), ocorrido_em=datetime.fromisoformat(objeto["ocorrido_em"]),
        )
        return json.loads(evento.serializar())
    except FalhaJornalLocal:
        raise
    except (ValueError, TypeError, OverflowError, RecursionError):
        raise FalhaJornalLocal("JSON_INVALIDO") from None


def _validar_filtros(limite, correlacao, identificador):
    if not isinstance(limite, int) or isinstance(limite, bool) or not 1 <= limite <= 1000:
        raise FalhaJornalLocal("FILTRO_INVALIDO")
    correlacao_valida = isinstance(correlacao, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,64}", correlacao)
    if correlacao is not None and not correlacao_valida:
        raise FalhaJornalLocal("FILTRO_INVALIDO")
    if identificador is not None:
        try:
            if not isinstance(identificador, str) or str(UUID(identificador)) != identificador:
                raise ValueError
        except ValueError:
            raise FalhaJornalLocal("FILTRO_INVALIDO") from None


def inspecionar_jornal(aplicacao, *, limite=100, correlacao=None, identificador=None, pesquisa=None):
    """Mais recentes dentre a varredura limitada; não afirma durabilidade/WORM.

    Arquivos inválidos não viram evento público nem são copiados à saída.
    Acesso depende do usuário do SO/settings, não de uma nova API sem permissão.
    """
    _validar_filtros(limite, correlacao, identificador)
    if pesquisa is None:
        pesquisa = FiltrosPesquisaJornal()
    if not isinstance(pesquisa, FiltrosPesquisaJornal):
        raise FalhaJornalLocal("FILTRO_INVALIDO")
    configuracao = obter_configuracao_jornal(aplicacao, para_consulta=True)
    if configuracao is None:
        raise FalhaJornalLocal("NAO_CONFIGURADO")
    contagem = Counter(arquivos_examinados=0, eventos_validos=0, correspondentes=0, pendentes=0, invalidos=0)
    motivos, selecionados = Counter(), []
    completa = True
    for situacao, evento_id, conteudo in percorrer_jornal(
            configuracao.diretorio, limite_arquivos=configuracao.limite_registros):
        if situacao == "LIMITE_VARREDURA":
            completa = False
            motivos[situacao] += 1
            continue  # Consome o término do generator e fecha o diretório explicitamente.
        contagem["arquivos_examinados"] += 1
        if situacao == "PENDENTE":
            contagem["pendentes"] += 1
            continue
        try:
            if situacao != "JSON":
                raise FalhaJornalLocal(situacao)
            evento = _validar_evento(conteudo, evento_id, aplicacao)
        except FalhaJornalLocal as exc:
            contagem["invalidos"] += 1
            motivos[str(exc)] += 1
            continue
        contagem["eventos_validos"] += 1
        if ((correlacao is not None and evento["correlacao"] != correlacao)
                or (identificador is not None and evento["id"] != identificador)):
            continue
        if not pesquisa.corresponde(evento):
            continue
        contagem["correspondentes"] += 1
        heapq.heappush(selecionados, (datetime.fromisoformat(evento["ocorrido_em"]), evento["id"], evento))
        if len(selecionados) > limite:
            heapq.heappop(selecionados)
    return {
        "versao": 1, "aplicacao": aplicacao, "varredura_completa": completa,
        "requer_conferencia": not completa or bool(contagem["pendentes"] or contagem["invalidos"]),
        "contagem": dict(contagem), "motivos": dict(motivos),
        "registros_omitidos": contagem["correspondentes"] - len(selecionados),
        "registros": [item[2] for item in sorted(selecionados, reverse=True)],
    }
