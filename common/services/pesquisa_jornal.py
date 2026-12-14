"""Predicados locais sobre eventos já validados; sem leitura de payload bruto."""

from dataclasses import dataclass, field
from datetime import date, datetime, time
from functools import lru_cache
import json
import re
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from common.services.arquivo_jornal import FalhaJornalLocal

FUSO_PESQUISA = "America/Sao_Paulo"


@lru_cache(maxsize=1)
def _fuso():
    try:
        return ZoneInfo(FUSO_PESQUISA)
    except ZoneInfoNotFoundError:
        raise FalhaJornalLocal("FUSO_INDISPONIVEL") from None


def _data(valor):
    if valor is None:
        return None
    try:
        if not isinstance(valor, str) or not re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", valor):
            raise ValueError
        return date.fromisoformat(valor)
    except ValueError:
        raise FalhaJornalLocal("FILTRO_INVALIDO") from None


def _hora(valor, *, final=False):
    if valor is None:
        return None
    try:
        if not isinstance(valor, str) or not re.fullmatch(r"[0-9]{2}:[0-9]{2}(?::[0-9]{2})?", valor):
            raise ValueError
        hora = time.fromisoformat(valor)
        if final:
            hora = hora.replace(second=59 if len(valor) == 5 else hora.second, microsecond=999999)
        return hora
    except ValueError:
        raise FalhaJornalLocal("FILTRO_INVALIDO") from None


def _dentro(valor, inicio, fim):
    return (inicio is None or valor >= inicio) and (fim is None or valor <= fim)


@dataclass(frozen=True)
class FiltrosPesquisaJornal:
    """Datas e horas independentes; limites inclusivos e AND entre filtros.

    Não guarda termos em logger/recibo. Texto é literal, não regex/SQL LIKE.
    Campos privados têm repr=False para evitar reprodução involuntária.
    """

    data_inicial: str | None = None
    data_final: str | None = None
    hora_inicial: str | None = None
    hora_final: str | None = None
    atividade: str | None = None
    tipo_evento: str | None = None
    texto: str | None = field(default=None, repr=False)
    _datas: tuple = field(init=False, repr=False)
    _horas: tuple = field(init=False, repr=False)
    _texto_normalizado: str | None = field(init=False, repr=False)

    def __post_init__(self):
        datas = (_data(self.data_inicial), _data(self.data_final))
        horas = (_hora(self.hora_inicial), _hora(self.hora_final, final=True))
        for inicio, fim in (datas, horas):
            if inicio is not None and fim is not None and inicio > fim:
                raise FalhaJornalLocal("FILTRO_INVALIDO")
        for codigo in (self.atividade, self.tipo_evento):
            valido = isinstance(codigo, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,100}", codigo)
            if codigo is not None and not valido:
                raise FalhaJornalLocal("FILTRO_INVALIDO")
        if self.texto is not None:
            if (not isinstance(self.texto, str) or not 1 <= len(self.texto) <= 200
                    or not self.texto.isprintable() or not self.texto.strip()):
                raise FalhaJornalLocal("FILTRO_INVALIDO")
        object.__setattr__(self, "_datas", datas)
        object.__setattr__(self, "_horas", horas)
        object.__setattr__(self, "_texto_normalizado", self.texto.strip().casefold() if self.texto else None)
        if any(valor is not None for valor in (*datas, *horas)):
            _fuso()  # Falhar antes da varredura se os dados IANA não estiverem disponíveis.

    def _corresponde_periodo(self, evento):
        if self._datas == (None, None) and self._horas == (None, None):
            return True
        try:
            instante = datetime.fromisoformat(evento["ocorrido_em"]).astimezone(_fuso())
        except OverflowError:
            # Um extremo UTC pode cair fora dos anos 1..9999 no fuso local.
            raise FalhaJornalLocal("DATA_FORA_INTERVALO") from None
        return _dentro(instante.date(), *self._datas) and _dentro(instante.time(), *self._horas)

    def corresponde(self, evento):
        if self.atividade is not None and evento["dados"].get("acao") != self.atividade:
            return False
        if self.tipo_evento is not None and evento["evento"] != self.tipo_evento:
            return False
        if not self._corresponde_periodo(evento):
            return False
        if self._texto_normalizado is not None:
            texto = json.dumps(evento, ensure_ascii=False, sort_keys=True, separators=(",", ":")).casefold()
            return self._texto_normalizado in texto
        return True
