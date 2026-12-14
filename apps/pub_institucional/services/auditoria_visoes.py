"""Eventos transacionais das manutenções HTTP e inclusões iniciais de visões."""

import hashlib
import logging
from uuid import uuid4

from django.db import transaction

from apps.pub_institucional.models import EventoAuditoriaVisaoPublicacao

logger = logging.getLogger("gpp.security")
NOME_SISTEMA_INICIALIZACAO = "Sistema: semear_publicacoes"


def fotografar_visao(configuracao):
    """Não persiste descrição livre nem depende de publicação ou ator atual."""
    descricao = configuracao.descricao.encode("utf-8")
    return {
        "codigo": configuracao.codigo,
        "nome": configuracao.nome,
        "fonte": configuracao.fonte,
        "escopo": configuracao.escopo,
        "perfil_calculo_eflow": configuracao.perfil_calculo_eflow,
        "ativa": configuracao.ativa,
        "versao": configuracao.versao,
        "descricao": {"bytes_utf8": len(descricao), "sha256": hashlib.sha256(descricao).hexdigest()},
        # values/order_by força nova consulta, não reutiliza prefetch anterior ao PATCH.
        "patriarcas": [
            {"id": item["pk"], "id_externo": str(item["id_externo"])}
            for item in configuracao.patriarcas.order_by("pk").values("pk", "id_externo")
        ],
    }


def _correlacao(valor):
    # Mesmo limite/alfabeto do transporte IAM; nunca propagar texto livre ao log.
    if isinstance(valor, str) and 1 <= len(valor) <= 64 and all(
        caractere.isascii() and (caractere.isalnum() or caractere in "._:-") for caractere in valor
    ):
        return valor
    return uuid4().hex


def registrar_evento_visao(*, configuracao, antes, ator, correlacao=None):
    """Chamado após salvar configuração/M2M, dentro da mesma transação HTTP.

    O lock anterior à validação pertence à view. Não é um autorizador nem
    um signal para cobrir escritores arbitrários de ORM/SQL/inicialização.
    """
    if not isinstance(ator.usuario_id, int) or isinstance(ator.usuario_id, bool) or ator.usuario_id < 1:
        raise ValueError("A manutenção HTTP exige ator IAM identificado.")
    return _registrar_evento(
        configuracao=configuracao, antes=antes, usuario_id=ator.usuario_id,
        nome=ator.nome, origem="HTTP_ADMIN", correlacao=correlacao,
    )


def registrar_inclusao_inicial_visao(*, configuracao, correlacao):
    """Somente a criação atual do comando; nunca simula usuário nem histórico.

    O inicializador chama esta fronteira apenas quando get_or_create criou
    a visão na mesma transação. Visões existentes não recebem linha de base.
    """
    return _registrar_evento(
        configuracao=configuracao, antes=None, usuario_id=None,
        nome=NOME_SISTEMA_INICIALIZACAO, origem="INICIALIZACAO", correlacao=correlacao,
    )


def _registrar_evento(*, configuracao, antes, usuario_id, nome, origem, correlacao):
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("A auditoria da visão exige a transação da manutenção.")
    depois = fotografar_visao(configuracao)
    versao_anterior = antes["versao"] if antes else None
    if depois["versao"] != (versao_anterior + 1 if versao_anterior is not None else 1):
        raise ValueError("Versões incoerentes na auditoria da visão.")
    anteriores = {item["id"]: item for item in antes["patriarcas"]} if antes else {}
    atuais = {item["id"]: item for item in depois["patriarcas"]}
    evento = EventoAuditoriaVisaoPublicacao.objects.create(
        configuracao_id=configuracao.pk,
        acao="ALTERACAO" if antes else "INCLUSAO",
        versao_anterior=versao_anterior, versao_nova=depois["versao"],
        antes=antes, depois=depois,
        campos_alterados=sorted(
            campo for campo, valor in depois.items() if campo != "versao" and (antes is None or antes[campo] != valor)
        ),
        patriarcas_incluidos=[atuais[chave] for chave in sorted(atuais.keys() - anteriores.keys())],
        patriarcas_removidos=[anteriores[chave] for chave in sorted(anteriores.keys() - atuais.keys())],
        origem=origem, correlacao=_correlacao(correlacao),
        criado_por_id=usuario_id, criado_por_nome=nome,
        atualizado_por_id=usuario_id, atualizado_por_nome=nome,
    )

    def emitir_log():
        # Callback nomeado: Django usa __qualname__ ao relatar falha robusta;
        # functools.partial não fornece esse atributo e pode mascarar o commit.
        logger.info(
            "PUBLICACOES_VISAO_AUDITADA evento_id=%s configuracao_id=%s acao=%s ator_id=%s "
            "versao_anterior=%s versao_nova=%s correlacao=%s origem=%s",
            evento.pk, evento.configuracao_id, evento.acao, usuario_id,
            evento.versao_anterior, evento.versao_nova, evento.correlacao, evento.origem,
        )

    transaction.on_commit(emitir_log, robust=True)
    return evento
