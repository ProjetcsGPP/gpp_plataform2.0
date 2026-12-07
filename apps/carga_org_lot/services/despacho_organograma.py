"""Despacho recuperável de uma solicitação já persistida, nunca de um POST remoto."""

import logging

from django.db import transaction

from ..models import (
    EnvioOrganogramaProdest,
    EventoIntegracaoProdest,
    FaseIntegracaoProdest,
    OperacaoIntegracaoProdest,
    ResultadoIntegracaoProdest,
    StatusEventoOperacional,
    TipoCargaIntegracao,
    VisibilidadeEventoIntegracao,
)

logger = logging.getLogger(__name__)
CODIGO_FALHA_DESPACHO = "DESPACHO_FILA_NAO_CONFIRMADO"


def _registrar_log(codigo, envio_id, origem):
    try:
        # Não registrar exceção, traceback ou URL do broker: podem conter senha.
        logger.error("%s envio_id=%s origem=%s", codigo, envio_id, origem)
    except Exception:  # pylint: disable=broad-exception-caught
        # Falha do sink não pode falsear o aceite local nem impedir a auditoria.
        pass


@transaction.atomic
def _auditar_falha_despacho(envio_id, origem):
    envio = EnvioOrganogramaProdest.objects.select_for_update().get(pk=envio_id)
    # Não usar record_operational_event aqui: ele alteraria o retrato corrente
    # e poderia regredir um worker que já recebeu a mensagem, ou uma revogação.
    EventoIntegracaoProdest.objects.create(
        idpatriarca_id=envio.idimportacaoplanilha.idpatriarca_id,
        idprocessocargainicial_id=envio.idprocessocargainicial_id,
        idenvioorganograma=envio,
        idexternocarga=envio.idexternocarga,
        strvisibilidade=VisibilidadeEventoIntegracao.TECNICA,
        strtipocarga=TipoCargaIntegracao.ORGANOGRAMA,
        strfase=FaseIntegracaoProdest.PREPARACAO,
        strcodigo=CODIGO_FALHA_DESPACHO,
        strstatusoperacional=StatusEventoOperacional.AVISO,
        strtitulo="Despacho na fila não confirmado",
        stroperacao=OperacaoIntegracaoProdest.FLUXO_OPERACIONAL,
        strmetodo="INTERNAL",
        strendpoint="celery:carga_org_lot.processar_envio_organograma",
        strresultado=ResultadoIntegracaoProdest.ERRO_CONEXAO,
        strmensagem=(
            "A solicitação está registrada, mas não foi possível confirmar seu despacho na fila. "
            "Não repita a solicitação; acompanhe o mesmo identificador."
        ),
        jsondetalhes={"versao": 1, "origem": origem},
        created_by_name="Sistema / despacho Carga",
        updated_by_name="Sistema / despacho Carga",
    )


def despachar_envio_organograma(envio_id, *, publicador, origem):
    """Invoca o publicador uma vez; falha não apaga nem duplica a solicitação.

    O chamador HTTP usa on_commit. O monitor retoma o mesmo ID; o worker
    continua responsável por IAM e reserva durável antes de qualquer POST.
    Não é outbox: uma queda do processo entre commit e callback ainda depende
    da varredura de pendências pelo monitor existente.
    """
    if origem not in {"API", "MONITOR"}:
        raise ValueError("Origem de despacho inválida.")
    try:
        publicador(envio_id)
    except Exception:  # pylint: disable=broad-exception-caught
        # Fronteira estreita do publicador: inclusive erro inesperado não prova
        # que o broker recusou a mensagem. Sem retry inline ou texto do driver.
        _registrar_log("CARGA_DESPACHO_FILA_NAO_CONFIRMADO", envio_id, origem)
        try:
            _auditar_falha_despacho(envio_id, origem)
        except Exception:  # pylint: disable=broad-exception-caught
            # A solicitação já existe. Falha SQL da evidência é isolada numa
            # transação própria; log de contingência não promete auditoria salva.
            _registrar_log("CARGA_AUDITORIA_DESPACHO_INDISPONIVEL", envio_id, origem)
        return False
    return True
