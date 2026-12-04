"""Despacho após commit; não altera revisão, resultado ou situação da coleta."""

import logging

from django.db import transaction

from ..models import ColetaMensalEdocs, EventoAuditoriaColetaMensalEdocs, TipoEventoColetaMensalEdocs

logger = logging.getLogger(__name__)


def _registrar_log(codigo, coleta_id, origem):
    try:
        # Exceção/traceback podem conter a URL autenticada do broker.
        logger.error("%s coleta_id=%s origem=%s", codigo, coleta_id, origem)
    except Exception:  # pylint: disable=broad-exception-caught
        # A indisponibilidade do sink não impede tentar a auditoria no banco.
        pass


@transaction.atomic
def _auditar_despacho_pendente(coleta_id, origem):
    coleta = ColetaMensalEdocs.objects.select_for_update().get(pk=coleta_id)
    # Mensagem pode ter sido aceita e até processada. Não salvar a coleta:
    # manter situação, datas de recuperação, seleção e autoria correntes.
    EventoAuditoriaColetaMensalEdocs.objects.create(
        coleta=coleta,
        tipo_evento=TipoEventoColetaMensalEdocs.DESPACHO_PENDENTE,
        mensagem=(
            "A solicitação está registrada, mas seu despacho na fila não foi confirmado. "
            "Acompanhe a mesma revisão; não crie outra solicitação por esse motivo."
        ),
        metadados={"versao": 1, "origem": origem},
        criado_por_nome="despacho_assincrono",
        atualizado_por_nome="despacho_assincrono",
    )


def despachar_coleta_mensal_edocs(coleta_id, *, publicador, origem):
    """Invoca o publicador uma vez, sem fazer retry de HTTP/coleta ou novo UUID.

    Exceção pode ser confirmação perdida. O monitor ou o gestor reencaminha
    a mesma revisão; o worker continua dono da reserva e da revalidação IAM.
    Não é outbox: morte entre commit e callback depende do monitor existente.
    """
    if origem not in {"API", "MONITOR"}:
        raise ValueError("Origem de despacho inválida.")
    try:
        publicador(str(coleta_id))
    except Exception:  # pylint: disable=broad-exception-caught
        _registrar_log("PUBLICACOES_DESPACHO_COLETA_NAO_CONFIRMADO", coleta_id, origem)
        try:
            _auditar_despacho_pendente(coleta_id, origem)
        except Exception:  # pylint: disable=broad-exception-caught
            # Não prometer auditoria salva quando o próprio armazenamento falhou.
            _registrar_log("PUBLICACOES_AUDITORIA_DESPACHO_INDISPONIVEL", coleta_id, origem)
        return False
    return True
