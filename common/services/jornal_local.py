"""Journal opt-in por aplicação: contrato mínimo e adaptador JSON independente.

Interface assíncrona confirma persistência, não mera entrada numa fila em RAM.
Este mecanismo complementa, não substitui a auditoria transacional de domínio.
"""

import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
import logging
import os
from pathlib import Path
import re
from threading import BoundedSemaphore, Lock
from types import MappingProxyType
from uuid import UUID, uuid4

from django.conf import settings

from common.services.arquivo_jornal import FalhaJornalLocal, GravadorArquivosJson

registrador = logging.getLogger("gpp.security")
_CAMPOS = {"resultado", "acao", "recurso", "objeto_id", "usuario_id", "visao", "metodo", "permissao", "status"}
_executor = None
_trava_executor = Lock()
_vagas = BoundedSemaphore(8)


def _reiniciar_apos_fork():
    """Worker fork não herda executor, vagas ocupadas ou locks do processo pai."""
    global _executor, _trava_executor, _vagas  # pylint: disable=global-statement
    _executor, _trava_executor, _vagas = None, Lock(), BoundedSemaphore(8)


os.register_at_fork(after_in_child=_reiniciar_apos_fork)


def _codigo(valor, limite=100):
    return isinstance(valor, str) and re.fullmatch(rf"[A-Za-z0-9_.:-]{{1,{limite}}}", valor) is not None


def _inteiro(valor, minimo, maximo):
    return isinstance(valor, int) and not isinstance(valor, bool) and minimo <= valor <= maximo


def _validar_dados(dados):
    if not isinstance(dados, dict) or not dados.keys() <= _CAMPOS:
        raise FalhaJornalLocal("EVENTO_INVALIDO")
    for campo, valor in dados.items():
        if campo == "status":
            valido = _inteiro(valor, 100, 599)
        elif campo in {"usuario_id", "objeto_id"}:
            valido = _inteiro(valor, 1, 2 ** 63 - 1) or valor == "indisponivel"
            if campo == "objeto_id" and isinstance(valor, str) and len(valor) == 36:
                try:
                    valido = str(UUID(valor)) == valor
                except ValueError:
                    valido = False
        else:
            valido = _codigo(valor)
        if not valido:
            raise FalhaJornalLocal("EVENTO_INVALIDO")
    return MappingProxyType(dados.copy())


@dataclass(frozen=True)
class EventoJornal:
    """Somente códigos/IDs allowlisted: sem corpo, nome, cookie ou texto livre."""

    aplicacao: str
    evento: str
    correlacao: str
    dados: dict
    identificador: UUID = field(default_factory=uuid4)
    ocorrido_em: datetime = field(default_factory=lambda: datetime.now(timezone.utc))

    def __post_init__(self):
        app_valida = isinstance(self.aplicacao, str) and re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", self.aplicacao)
        data_valida = isinstance(self.ocorrido_em, datetime) and self.ocorrido_em.utcoffset() is not None
        if (not app_valida or not _codigo(self.evento) or not _codigo(self.correlacao, 64)
                or not isinstance(self.identificador, UUID) or not data_valida):
            raise FalhaJornalLocal("EVENTO_INVALIDO")
        object.__setattr__(self, "dados", _validar_dados(self.dados))

    def serializar(self):
        conteudo = json.dumps({
            "versao": 1, "id": str(self.identificador), "aplicacao": self.aplicacao,
            "evento": self.evento, "correlacao": self.correlacao,
            "ocorrido_em": self.ocorrido_em.astimezone(timezone.utc).isoformat(), "dados": dict(self.dados),
        }, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8") + b"\n"
        if len(conteudo) > 4096:
            raise FalhaJornalLocal("EVENTO_EXCESSIVO")
        return conteudo


@dataclass(frozen=True)
class ReciboJornal:
    estado: str
    identificador: str | None = None
    motivo: str | None = None


@dataclass(frozen=True)
class ConfiguracaoJornal:
    diretorio: str
    limite_registros: int
    limite_bytes: int
    espera_trava: float


def obter_configuracao_jornal(aplicacao, *, para_consulta=False):
    """Consulta explícita pode ler journal configurado com escritor desligado."""
    if not isinstance(aplicacao, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{0,63}", aplicacao):
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    configuracoes = getattr(settings, "GPP_JORNAL_LOCAL_APLICACOES", {})
    if not isinstance(configuracoes, dict):
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    if aplicacao not in configuracoes:
        return None
    configuracao = configuracoes.get(aplicacao, {})
    if not isinstance(configuracao, dict) or not isinstance(configuracao.get("habilitado", False), bool):
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    if not configuracao.keys() <= {"habilitado", "diretorio", "limite_registros", "limite_bytes", "espera_trava"}:
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    if not para_consulta and not configuracao.get("habilitado", False):
        return None
    raiz = configuracao.get("diretorio")
    registros = configuracao.get("limite_registros", 10_000)
    tamanho = configuracao.get("limite_bytes", 50 * 1024 * 1024)
    espera = configuracao.get("espera_trava", 0.2)
    raiz_valida = (isinstance(raiz, str) and Path(raiz).is_absolute()
                   and len(Path(raiz).parts) > 1 and ".." not in Path(raiz).parts)
    espera_valida = isinstance(espera, (int, float)) and not isinstance(espera, bool) and 0 <= espera <= 1
    if (not raiz_valida or not _inteiro(registros, 1, 100_000)
            or not _inteiro(tamanho, 4096, 1024 * 1024 * 1024) or not espera_valida):
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    # Aplicação nunca vira nome de diretório a partir de header/URL. Validada no evento.
    return ConfiguracaoJornal(str(Path(raiz) / aplicacao), registros, tamanho, espera)


def _obter_gravador(aplicacao):
    configuracao = obter_configuracao_jornal(aplicacao)
    if configuracao is None:
        return None
    return GravadorArquivosJson(
        configuracao.diretorio, limite_registros=configuracao.limite_registros,
        limite_bytes=configuracao.limite_bytes, espera_trava=configuracao.espera_trava,
    )


def _falha(aplicacao, motivo, identificador=None):
    try:
        registrador.error("JORNAL_LOCAL_FALHA app=%s motivo=%s evento_id=%s",
                          aplicacao, motivo, identificador or "indisponivel")
    except Exception:  # pylint: disable=broad-exception-caught
        pass  # Não recursar para o journal nem alterar uma negativa por falha do log.
    return ReciboJornal("FALHA", identificador, motivo)


def registrar_evento(evento):
    """Adaptador síncrono para DRF/serviços síncronos; sem dependência ORM/Celery."""
    if not isinstance(evento, EventoJornal):
        return _falha("indisponivel", "EVENTO_INVALIDO")
    identificador = str(evento.identificador)
    try:
        gravador = _obter_gravador(evento.aplicacao)
        if gravador is None:
            return ReciboJornal("DESABILITADO")
        gravador.gravar(identificador, evento.serializar())
        return ReciboJornal("GRAVADO", identificador)
    except FalhaJornalLocal as exc:
        return _falha(evento.aplicacao, str(exc), identificador)
    except Exception:  # pylint: disable=broad-exception-caught
        return _falha(evento.aplicacao, "FALHA_INTERNA", identificador)


async def registrar_evento_assincrono(evento):
    """Até oito pendências/processo e dois escritores; nunca fire-and-forget.

Cancelamento antes de começar pode cancelar a submissão. Em voo não cancela
a syscall; ausência de recibo não prova ausência de arquivo. Não reenviar.
    """
    global _executor  # pylint: disable=global-statement
    if not isinstance(evento, EventoJornal):
        return _falha("indisponivel", "EVENTO_INVALIDO")
    try:
        if _obter_gravador(evento.aplicacao) is None:
            return ReciboJornal("DESABILITADO")
    except FalhaJornalLocal as exc:
        return _falha(evento.aplicacao, str(exc), str(evento.identificador))
    vagas = _vagas
    # A vaga vive até a conclusão do Future, não só até cancelar o await.
    # pylint: disable-next=consider-using-with
    if not vagas.acquire(blocking=False):
        return _falha("indisponivel", "FILA_LOCAL_CHEIA")
    try:
        with _trava_executor:
            if _executor is None:
                # Executor de vida do processo, não um novo pool por evento.
                # Context manager faria o await bloquear ao fechar o pool.
                # pylint: disable-next=consider-using-with
                _executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="gpp-jornal")
            futuro = _executor.submit(registrar_evento, evento)
    except Exception:  # pylint: disable=broad-exception-caught
        vagas.release()
        return _falha("indisponivel", "EXECUTOR_INDISPONIVEL")
    futuro.add_done_callback(lambda _conclusao: vagas.release())
    return await asyncio.wrap_future(futuro)
