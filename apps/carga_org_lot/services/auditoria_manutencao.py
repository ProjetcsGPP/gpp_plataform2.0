"""Snapshots mínimos de manutenção, sem credenciais ou texto livre de carga."""

import hashlib
import logging
import re
from uuid import uuid4

from django.db import transaction

from ..models import (
    CargoReferenciaGlobal, DetalheStatusCarga, EventoAuditoriaManutencao,
    MapeamentoCargoPatriarca, OcorrenciaCargoImportacao, StatusCarga, StatusProgresso, TipoCarga,
    TokenEnvioCarga, VariacaoCargoGlobal,
)

logger = logging.getLogger("gpp.security")

# Allowlist de dados de domínio; nunca copiar request.data/serializer.data.
RECURSOS = {
    StatusCarga: ("STATUS_CARGA", ("strdescricao", "flgsucesso")),
    StatusProgresso: ("STATUS_PROGRESSO", ("strdescricao",)),
    TipoCarga: ("TIPO_CARGA", ("strdescricao",)),
    CargoReferenciaGlobal: (
        "CARGO_REFERENCIA", ("strnome", "strchave", "strdescricao", "strstatus", "strorigem", "flgativo"),
    ),
    VariacaoCargoGlobal: ("VARIACAO_CARGO", ("strdescricao", "strchave", "strstatus", "idcargoreferencia_id")),
    MapeamentoCargoPatriarca: (
        "MAPEAMENTO_CARGO", ("idpatriarca_id", "idvariacaocargo_id", "idcargoreferencia_id", "flgativo"),
    ),
    OcorrenciaCargoImportacao: (
        "OCORRENCIA_CARGO", ("idpatriarca_id", "idvariacaocargo_id", "idimportacaoplanilha_id",
                             "intquantidade", "jsonlocalizacoes"),
    ),
    TokenEnvioCarga: ("CARGA_LEGADA", ("idtipocarga_id", "idstatusprogresso_id")),
    DetalheStatusCarga: ("HISTORICO_CARGA_LEGADO", ("idtokenenviocarga_id", "idstatuscarga_id")),
}


def resumir_manutencao(instancia):
    """Projeta somente campos aprovados e identificadores lógicos."""
    _recurso, campos = RECURSOS[type(instancia)]
    resumo = {campo: getattr(instancia, campo) for campo in campos}
    resumo[instancia._meta.pk.name] = instancia.pk
    if isinstance(instancia, TokenEnvioCarga):
        resumo["possui_token"] = bool(instancia.strtoken)
    elif isinstance(instancia, DetalheStatusCarga):
        conteudo = instancia.strmensagem.encode("utf-8")
        resumo["mensagem"] = {"tamanho_bytes": len(conteudo), "sha256": hashlib.sha256(conteudo).hexdigest()}
    return resumo


def registrar_manutencao(instancia, *, identificador, acao, antes, depois, ator, correlacao, token_alterado=False):
    """Falha de auditoria deve desfazer a mutação da mesma transação local."""
    banco = instancia._state.db or "default"
    if not transaction.get_connection(banco).in_atomic_block:
        raise RuntimeError("A auditoria de manutenção exige transação com a mutação.")
    recurso, _campos = RECURSOS[type(instancia)]
    if not isinstance(correlacao, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", correlacao):
        correlacao = uuid4().hex
    campos_alterados = sorted(
        campo for campo in (antes or {}).keys() | (depois or {}).keys()
        if (antes or {}).get(campo) != (depois or {}).get(campo)
    )
    if token_alterado:
        campos_alterados.append("strtoken")  # Somente o nome, nunca valor/hash da credencial.
    evento = EventoAuditoriaManutencao.objects.using(banco).create(
        recurso=recurso, identificador=str(identificador), acao=acao,
        antes=antes, depois=depois, campos_alterados=campos_alterados, correlacao=correlacao,
        criado_por_id=ator.user_id, criado_por_nome=ator.user_name,
        atualizado_por_id=ator.user_id, atualizado_por_nome=ator.user_name,
    )
    transaction.on_commit(lambda: logger.info(
        "CARGA_MANUTENCAO_AUDITADA recurso=%s objeto_id=%s acao=%s evento_id=%s usuario_id=%s correlacao=%s",
        recurso, identificador, acao, evento.pk, ator.user_id, correlacao,
    ), using=banco, robust=True)
    return evento
