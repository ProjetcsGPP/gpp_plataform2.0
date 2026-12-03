"""Preparação, envio e acompanhamento do organograma na PRODEST."""

from __future__ import annotations

import hashlib
import json
import logging
from datetime import UTC, datetime, timedelta

from django.conf import settings
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.carga_org_lot.models import (
    EnvioOrganogramaProdest,
    EventoIntegracaoProdest,
    FaseIntegracaoProdest,
    ImportacaoPlanilha,
    OperacaoIntegracaoProdest,
    ResultadoRelatorioValidacao,
    StatusEnvioOrganograma,
    StatusEventoOperacional,
    StatusImportacaoLocal,
)

from .cargarh import (
    CargaRHClient,
    CargaRHConfigurationError,
    CargaRHRequestError,
)
from .integration_events import record_operational_event
from .submission_claim import reservar_tentativa_externa
from .organograma import ORGANOGRAMA_TYPE_ID
from .workflow import (
    AuditActor,
    get_or_create_active_process,
    register_organogram_monitoring_closed,
    register_organogram_revoked,
    register_organogram_result,
    register_organogram_submission,
)

logger = logging.getLogger(__name__)


class OrganogramSubmissionError(RuntimeError):
    def __init__(
        self,
        message,
        *,
        envio=None,
        details=None,
        kind="validation",
    ):
        super().__init__(message)
        self.envio = envio
        self.details = details or {}
        self.kind = kind


@transaction.atomic
def encerrar_atividade_por_revogacao(envio_id: int) -> bool:
    """Encerra a atividade local, preservando a resposta remota já registrada."""
    envio = EnvioOrganogramaProdest.objects.select_for_update().get(pk=envio_id)
    if envio.strstatus not in {
        StatusEnvioOrganograma.SOLICITANDO,
        StatusEnvioOrganograma.PROCESSANDO,
    }:
        return False
    resposta_registrada = bool(envio.idexternocarga)
    tentativa_externa_iniciada = resposta_registrada or (
        EventoIntegracaoProdest.objects.filter(
            idenvioorganograma_id=envio_id,
            strcodigo="ENVIO_EXTERNO_INICIADO",
        ).exists()
    )
    now = timezone.now()
    if resposta_registrada:
        mensagem = (
            "Atividade local encerrada porque a autorização do solicitante "
            "foi revogada. A PRODEST já aceitou o envio e pode continuar "
            "processando-o; não haverá novas consultas automáticas."
        )
    elif tentativa_externa_iniciada:
        mensagem = (
            "Atividade local encerrada por revogação. A tentativa externa "
            "foi iniciada, mas não há confirmação local de aceite pela "
            "PRODEST; nenhuma nova consulta ou tentativa automática será "
            "realizada."
        )
    else:
        mensagem = (
            "Envio externo não iniciado: a autorização do solicitante "
            "foi revogada."
        )
    envio.strstatus = (
        StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA
        if tentativa_externa_iniciada else StatusEnvioOrganograma.ERRO
    )
    envio.strmensagemerro = mensagem
    envio.datproximaconsulta = None
    envio.datfimmonitoramento = now if tentativa_externa_iniciada else None
    envio.datfinalizacao = now
    envio.save(update_fields=[
        "strstatus", "strmensagemerro", "datproximaconsulta",
        "datfimmonitoramento", "datfinalizacao", "updated_at",
    ])
    ator_sistema = AuditActor(user_name="Serviço IAM / Carga")
    register_organogram_revoked(envio, actor=ator_sistema)
    record_operational_event(
        envio,
        code="ATIVIDADE_ENCERRADA_REVOGACAO",
        phase=FaseIntegracaoProdest.CONCLUSAO,
        status=StatusEventoOperacional.AVISO,
        title="Atividade encerrada por revogação",
        message=mensagem,
        actor=ator_sistema,
        details={
            "solicitante_id": envio.created_by_id,
            "idexternocarga": str(envio.idexternocarga or ""),
            "resposta_prodest_registrada": resposta_registrada,
            "tentativa_externa_iniciada": tentativa_externa_iniciada,
            "cancelamento_remoto_confirmado": False,
        },
        deduplicate=False,
    )
    return True


def build_organogram_payload(importacao: ImportacaoPlanilha) -> dict:
    if importacao.idtipocarga_id != ORGANOGRAMA_TYPE_ID:
        raise OrganogramSubmissionError(
            "A importação selecionada não é de organograma."
        )
    if importacao.strstatusimportacao in {
        StatusImportacaoLocal.REJEITADA,
        StatusImportacaoLocal.ERRO_PROCESSAMENTO,
    }:
        raise OrganogramSubmissionError(
            "Uma importação rejeitada ou com erro não pode ser enviada."
        )
    report = getattr(importacao, "relatorio_validacao", None)
    if report is None or report.strresultado != ResultadoRelatorioValidacao.VALIDO:
        raise OrganogramSubmissionError(
            "A importação precisa possuir uma validação local concluída com sucesso."
        )

    items = list(importacao.itens_organograma.all())
    roots = [item for item in items if item.idpai_id is None]
    if len(roots) != 1:
        raise OrganogramSubmissionError(
            "O organograma deve possuir exatamente uma raiz antes do envio."
        )
    root = roots[0]
    by_id = {item.pk: item for item in items}
    organs = sorted(
        (item for item in items if item.idpai_id == root.pk),
        key=_item_order,
    )
    if not organs:
        raise OrganogramSubmissionError(
            "O organograma deve possuir ao menos um órgão antes do envio."
        )

    units_by_organ = {organ.pk: [] for organ in organs}
    for item in items:
        if root.pk in (item.pk, item.idpai_id):
            continue
        organ_id = _owning_organ_id(item, by_id, root.pk)
        if organ_id not in units_by_organ:
            raise OrganogramSubmissionError(
                "Há uma unidade fora da hierarquia de um órgão."
            )
        units_by_organ[organ_id].append(item)

    payload_organs = []
    for organ in organs:
        units = sorted(units_by_organ[organ.pk], key=_item_order)
        payload_organs.append(
            {
                "nome": organ.strnome,
                "sigla": organ.strsigla,
                "unidades": [
                    {
                        "nome": unit.strnome,
                        "sigla": unit.strsigla,
                        "unidadePai": (
                            None
                            if unit.idpai_id == organ.pk
                            else by_id[unit.idpai_id].strsigla
                        ),
                    }
                    for unit in units
                ],
            }
        )
    return {
        "patriarcaId": str(importacao.idpatriarca.idexternopatriarca),
        "orgaos": payload_organs,
    }


def submit_organogram(
    importacao: ImportacaoPlanilha,
    *,
    dry_run: bool,
    actor: AuditActor,
    client=None,
) -> EnvioOrganogramaProdest:
    envio = prepare_organogram_submission(
        importacao,
        dry_run=dry_run,
        actor=actor,
    )
    return execute_organogram_submission(envio, actor=actor, client=client)


@transaction.atomic
def prepare_organogram_submission(
    importacao: ImportacaoPlanilha,
    *,
    dry_run: bool,
    actor: AuditActor,
) -> EnvioOrganogramaProdest:
    payload = build_organogram_payload(importacao)
    canonical_payload = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    process = importacao.idprocessocargainicial
    if process is None:
        process = get_or_create_active_process(importacao.idpatriarca, actor)
        importacao.idprocessocargainicial = process
        importacao.save(update_fields=["idprocessocargainicial"])

    with transaction.atomic():
        previous_submission = (
            EnvioOrganogramaProdest.objects.filter(
                idprocessocargainicial=process,
            )
            .order_by("-datsolicitacao", "-idenvioorganograma")
            .first()
        )
        envio = EnvioOrganogramaProdest.objects.create(
            idimportacaoplanilha=importacao,
            idprocessocargainicial=process,
            idtentativaanterior=previous_submission,
            flgdryrun=dry_run,
            strambiente=settings.CARGARH_ENVIRONMENT,
            strstatus=StatusEnvioOrganograma.SOLICITANDO,
            jsonpayloadenviado=payload,
            strhashpayload=hashlib.sha256(
                canonical_payload.encode("utf-8")
            ).hexdigest(),
            created_by_id=actor.user_id,
            created_by_name=actor.user_name,
            updated_by_id=actor.user_id,
            updated_by_name=actor.user_name,
        )
        register_organogram_submission(envio, actor=actor)

    record_operational_event(
        envio,
        code="SOLICITACAO_RECEBIDA",
        phase=FaseIntegracaoProdest.PREPARACAO,
        status=StatusEventoOperacional.AGUARDANDO,
        title="Solicitação recebida",
        message="Solicitação registrada para processamento assíncrono.",
        actor=actor,
        deduplicate=False,
    )
    record_operational_event(
        envio,
        code="PAYLOAD_PREPARADO",
        phase=FaseIntegracaoProdest.PREPARACAO,
        status=StatusEventoOperacional.SUCESSO,
        title="Organograma preparado",
        message="O organograma foi validado e preparado para envio.",
        actor=actor,
        details={"quantidade_orgaos": len(payload.get("orgaos", []))},
        deduplicate=False,
    )
    return envio


def execute_organogram_submission(
    envio: EnvioOrganogramaProdest,
    *,
    actor: AuditActor,
    client=None,
) -> EnvioOrganogramaProdest:
    # A reserva temporal da task evita concorrência usual, mas não é uma
    # garantia de idempotência: o POST pode durar mais que cinco minutos.
    # A marca durável é criada sob o mesmo lock usado por outros workers e
    # pela revogação, antes de qualquer comunicação com a PRODEST.
    impedimento = reservar_tentativa_externa(envio.pk, actor)
    if impedimento:
        raise OrganogramSubmissionError(
            "O reenvio automático foi impedido; verifique a situação da tentativa.",
            envio=envio,
            kind=impedimento,
        )
    importacao = envio.idimportacaoplanilha
    process = envio.idprocessocargainicial
    payload = envio.jsonpayloadenviado
    record_operational_event(
        envio,
        code="AUTENTICACAO_INICIADA",
        phase=FaseIntegracaoProdest.AUTENTICACAO,
        status=StatusEventoOperacional.EM_ANDAMENTO,
        title="Validando acesso à PRODEST",
        message="O backend está validando a comunicação segura com a PRODEST.",
        actor=actor,
    )

    cargarh = client or CargaRHClient(
        patriarch_id=importacao.idpatriarca_id,
        process_id=process.pk,
        submission_id=envio.pk,
        actor=actor,
    )
    try:
        carga_id = cargarh.submit_organogram(
            importacao.idpatriarca.idexternopatriarca,
            payload,
            dry_run=envio.flgdryrun,
        )
    except (CargaRHConfigurationError, CargaRHRequestError) as exc:
        details = getattr(exc, "details", {})
        authentication_failure = (
            isinstance(exc, CargaRHConfigurationError)
            or getattr(exc, "operation", None)
            == OperacaoIntegracaoProdest.OBTER_TOKEN
        )
        failure_phase = (
            FaseIntegracaoProdest.AUTENTICACAO
            if authentication_failure
            else FaseIntegracaoProdest.ENVIO
        )
        operational_details = _operational_failure_details(
            envio,
            exc,
            phase=failure_phase,
        )
        _mark_submission_error(
            envio,
            str(exc),
            actor,
            details=details,
            status_code=getattr(exc, "status_code", None),
        )
        encerrado_por_revogacao = EnvioOrganogramaProdest.objects.filter(
            pk=envio.pk,
            strstatus=StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA,
        ).exists()
        record_operational_event(
            envio,
            code=(
                "AUTENTICACAO_REJEITADA"
                if authentication_failure
                else "ENVIO_REJEITADO"
            ),
            phase=failure_phase,
            status=StatusEventoOperacional.ERRO,
            title=(
                "Não foi possível autenticar na PRODEST"
                if authentication_failure
                else "Não foi possível enviar o organograma"
            ),
            message=(
                "Resposta da PRODEST registrada após encerramento local "
                "por revogação; o acompanhamento não será retomado. " + str(exc)
                if encerrado_por_revogacao else
                "Nenhuma carga remota foi confirmada. " + str(exc)
            ),
            actor=actor,
            details=(
                {**operational_details, "atividade_local_encerrada": True}
                if encerrado_por_revogacao else operational_details
            ),
            method=getattr(exc, "method", None) or "INTERNAL",
            endpoint=getattr(exc, "endpoint", None) or "local",
            http_status=getattr(exc, "status_code", None),
        )
        raise OrganogramSubmissionError(
            str(exc),
            envio=envio,
            details=details,
            kind=(
                "configuration"
                if isinstance(exc, CargaRHConfigurationError)
                else "upstream"
            ),
        ) from exc

    # A autorização pode ter sido revogada enquanto o POST estava em voo.
    # Guardar o aceite remoto sem reabrir uma atividade encerrada localmente.
    with transaction.atomic():
        envio_atual = EnvioOrganogramaProdest.objects.select_for_update().get(
            pk=envio.pk
        )
        encerrado_por_revogacao = (
            envio_atual.strstatus
            == StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA
            and EventoIntegracaoProdest.objects.filter(
                idenvioorganograma_id=envio.pk,
                strcodigo="ATIVIDADE_ENCERRADA_REVOGACAO",
            ).exists()
        )
        envio_atual.idexternocarga = carga_id
        if not encerrado_por_revogacao:
            envio_atual.strstatus = StatusEnvioOrganograma.PROCESSANDO
            envio_atual.strmensagemerro = ""
            now = timezone.now()
            envio_atual.datiniciomonitoramento = now
            envio_atual.datproximaconsulta = now + timedelta(
                seconds=settings.CARGA_ORG_LOT_MONITOR_INTERVAL_SECONDS
            )
            envio_atual.updated_by_id = actor.user_id
            envio_atual.updated_by_name = actor.user_name
        envio_atual.save()
        record_operational_event(
            envio_atual,
            code="CARGA_REMOTA_CRIADA",
            phase=(
                FaseIntegracaoProdest.CONCLUSAO
                if encerrado_por_revogacao
                else FaseIntegracaoProdest.PROCESSAMENTO
            ),
            status=StatusEventoOperacional.AVISO if encerrado_por_revogacao
            else StatusEventoOperacional.EM_ANDAMENTO,
            title="Carga recebida pela PRODEST",
            message=(
                "A PRODEST aceitou o envio após o encerramento local por "
                "revogação; não haverá acompanhamento automático."
                if encerrado_por_revogacao else
                "A PRODEST recebeu o organograma e iniciou o processamento."
            ),
            actor=actor,
            details={
                "idexternocarga": str(carga_id),
                "atividade_local_encerrada": encerrado_por_revogacao,
            },
        )
    envio.refresh_from_db()
    return envio


def refresh_submission_status(
    envio: EnvioOrganogramaProdest,
    *,
    actor: AuditActor,
    client=None,
) -> EnvioOrganogramaProdest:
    if envio.idexternocarga is None:
        raise OrganogramSubmissionError(
            "Esta tentativa não possui um identificador de carga da PRODEST.",
            envio=envio,
        )
    cargarh = client or CargaRHClient(
        patriarch_id=envio.idimportacaoplanilha.idpatriarca_id,
        process_id=envio.idprocessocargainicial_id,
        submission_id=envio.pk,
        external_load_id=envio.idexternocarga,
        actor=actor,
    )
    try:
        remote_status = cargarh.get_status(envio.idexternocarga)
    except (CargaRHConfigurationError, CargaRHRequestError) as exc:
        with transaction.atomic():
            atual = EnvioOrganogramaProdest.objects.select_for_update().get(
                pk=envio.pk
            )
            if atual.strstatus == StatusEnvioOrganograma.PROCESSANDO:
                atual.strmensagemerro = str(exc)
                atual.datultimaconsulta = timezone.now()
                atual.updated_by_id = actor.user_id
                atual.updated_by_name = actor.user_name
                atual.save()
            else:
                record_operational_event(
                    atual,
                    code="CONSULTA_PRODEST_APOS_ENCERRAMENTO",
                    phase=FaseIntegracaoProdest.CONCLUSAO,
                    status=StatusEventoOperacional.AVISO,
                    title="Consulta retornou após encerramento local",
                    message=(
                        "A consulta à PRODEST retornou após a revogação; "
                        "o acompanhamento local permanece encerrado. " + str(exc)
                    ),
                    actor=actor,
                    details={"http_status": getattr(exc, "status_code", None)},
                )
        raise OrganogramSubmissionError(
            str(exc),
            envio=envio,
            details=getattr(exc, "details", {}),
            kind=(
                "configuration"
                if isinstance(exc, CargaRHConfigurationError)
                else "upstream"
            ),
        ) from exc

    with transaction.atomic():
        atual = EnvioOrganogramaProdest.objects.select_for_update().get(
            pk=envio.pk
        )
        if atual.strstatus != StatusEnvioOrganograma.PROCESSANDO:
            atual.jsonstatusprodest = remote_status
            atual.datultimaconsulta = timezone.now()
            atual.save(update_fields=["jsonstatusprodest", "datultimaconsulta", "updated_at"])
            record_operational_event(
                atual,
                code="RESPOSTA_PRODEST_APOS_ENCERRAMENTO",
                phase=FaseIntegracaoProdest.CONCLUSAO,
                status=StatusEventoOperacional.AVISO,
                title="Resposta recebida após encerramento local",
                message=(
                    "A resposta da PRODEST foi registrada após a revogação; "
                    "o acompanhamento local permanece encerrado."
                ),
                actor=actor,
                details={"finalizada": bool(remote_status.get("finalizada"))},
            )
            return atual
        return _aplicar_status_remoto(atual, remote_status, actor, cargarh)


def _aplicar_status_remoto(envio, remote_status, actor, cargarh):
    """Aplica a resposta sob bloqueio da tentativa, sem reabrir revogações."""

    previous_status = envio.strstatus
    previous_remote_status = envio.jsonstatusprodest
    envio.jsonstatusprodest = remote_status
    envio.datultimaconsulta = timezone.now()
    envio.strmensagemerro = ""
    if remote_status.get("finalizada"):
        success = not _remote_status_has_error(remote_status)
        source_changed = success and _source_changed_since_submission(envio)
        if source_changed:
            envio.strstatus = StatusEnvioOrganograma.CONCLUIDO_DESATUALIZADO
        else:
            envio.strstatus = (
                StatusEnvioOrganograma.CONCLUIDO
                if success
                else StatusEnvioOrganograma.ERRO
            )
        envio.datfinalizacao = timezone.now()
        envio.datfimmonitoramento = envio.datfinalizacao
        envio.datproximaconsulta = None
        if source_changed:
            envio.strmensagemerro = (
                "A PRODEST concluiu a carga, mas o organograma local foi "
                "alterado após a solicitação. Realize uma nova tentativa."
            )
        elif not success:
            envio.strmensagemerro = _remote_error_message(remote_status)
    else:
        success = False
        source_changed = False
        envio.strstatus = StatusEnvioOrganograma.PROCESSANDO
        envio.datproximaconsulta = timezone.now() + timedelta(
            seconds=settings.CARGA_ORG_LOT_MONITOR_INTERVAL_SECONDS
        )
    envio.updated_by_id = actor.user_id
    envio.updated_by_name = actor.user_name
    envio.save()

    if remote_status != previous_remote_status:
        record_operational_event(
            envio,
            code=(
                "PROCESSAMENTO_CONCLUIDO"
                if remote_status.get("finalizada") and success
                else "PROCESSAMENTO_COM_ERRO"
                if remote_status.get("finalizada")
                else "ETAPA_PRODEST_ATUALIZADA"
            ),
            phase=(
                FaseIntegracaoProdest.RELATORIO
                if remote_status.get("finalizada") and success
                else FaseIntegracaoProdest.CONCLUSAO
                if remote_status.get("finalizada")
                else FaseIntegracaoProdest.PROCESSAMENTO
            ),
            status=(
                StatusEventoOperacional.SUCESSO
                if remote_status.get("finalizada") and success
                else StatusEventoOperacional.ERRO
                if remote_status.get("finalizada")
                else StatusEventoOperacional.EM_ANDAMENTO
            ),
            title=(
                "Processamento concluído"
                if remote_status.get("finalizada") and success
                else "Processamento encerrado com erro"
                if remote_status.get("finalizada")
                else "Etapa da PRODEST atualizada"
            ),
            message=(
                "A PRODEST concluiu o processamento do organograma."
                if remote_status.get("finalizada") and success
                else envio.strmensagemerro
                if remote_status.get("finalizada")
                else "A PRODEST atualizou a etapa de processamento da carga."
            ),
            actor=actor,
            details={"etapas": remote_status.get("etapas", [])},
        )

    _record_remote_stale_warning(envio, remote_status, actor=actor)

    if remote_status.get("finalizada") and not envio.jsonrelatorioprodest:
        try:
            envio.jsonrelatorioprodest = cargarh.get_report(
                envio.idexternocarga
            )
            envio.save(update_fields=["jsonrelatorioprodest", "updated_at"])
            record_operational_event(
                envio,
                code="RELATORIO_DISPONIVEL",
                phase=FaseIntegracaoProdest.CONCLUSAO,
                status=StatusEventoOperacional.SUCESSO,
                title="Relatório disponível",
                message="O relatório final da PRODEST está disponível.",
                actor=actor,
            )
        except (CargaRHConfigurationError, CargaRHRequestError) as exc:
            # O status confirmado não deve ser perdido caso o relatório ainda
            # esteja sendo consolidado. O endpoint explícito permite tentar de
            # novo sem reenviar a carga.
            logger.info(
                "CARGARH_REPORT_NOT_READY envio=%s type=%s",
                envio.pk,
                type(exc).__name__,
            )

    if remote_status.get("finalizada") and previous_status != envio.strstatus:
        register_organogram_result(
            envio,
            success=success,
            source_changed=source_changed,
            actor=actor,
        )
    return envio


def _record_remote_stale_warning(envio, remote_status, *, actor):
    limit_seconds = settings.CARGA_ORG_LOT_REMOTE_STALE_WARNING_SECONDS
    if limit_seconds <= 0 or remote_status.get("finalizada"):
        return
    raw_updated_at = remote_status.get("dataUltimaAtualizacaoUtc")
    try:
        updated_at = parse_datetime(raw_updated_at) if raw_updated_at else None
    except ValueError:
        updated_at = None
    if updated_at is not None and timezone.is_naive(updated_at):
        updated_at = updated_at.replace(tzinfo=UTC)
    reference = (
        updated_at
        or envio.datiniciomonitoramento
        or envio.datsolicitacao
    )
    if timezone.now() - reference < timedelta(seconds=limit_seconds):
        return
    record_operational_event(
        envio,
        code="PROCESSAMENTO_SEM_ATUALIZACAO",
        phase=FaseIntegracaoProdest.PROCESSAMENTO,
        status=StatusEventoOperacional.AVISO,
        title="Processamento remoto sem atualização",
        message=(
            "A PRODEST continua respondendo, mas ainda não atualizou a "
            "situação desta carga. O monitoramento permanece ativo."
        ),
        actor=actor,
        details={
            "limite_segundos": limit_seconds,
            "ultima_atualizacao_prodest": raw_updated_at,
        },
    )


def monitoring_closure_availability(
    envio: EnvioOrganogramaProdest,
    *,
    now=None,
) -> dict:
    """Informa quando uma carga remota indefinida pode ser liberada localmente."""
    now = now or timezone.now()
    wait_seconds = max(
        0,
        settings.CARGA_ORG_LOT_REMOTE_INDETERMINATE_AFTER_SECONDS,
    )
    reference = _remote_status_updated_at(envio.jsonstatusprodest)
    reference = (
        reference
        or envio.datiniciomonitoramento
        or envio.datsolicitacao
    )
    available_at = (
        reference + timedelta(seconds=wait_seconds) if reference else None
    )
    active_remote = (
        envio.strstatus == StatusEnvioOrganograma.PROCESSANDO
        and envio.idexternocarga is not None
        and not envio.jsonstatusprodest.get("finalizada")
    )
    remaining = (
        max(0, int((available_at - now).total_seconds()))
        if available_at
        else wait_seconds
    )
    allowed = bool(active_remote and available_at and remaining == 0)
    options = []
    if active_remote:
        options.append("CONTINUAR_AGUARDANDO")
    if allowed:
        options.append("LIBERAR_NOVO_ENVIO")
    return {
        "permitido": allowed,
        "opcoes_disponiveis": options,
        "carencia_segundos": wait_seconds,
        "referencia_em": reference.isoformat() if reference else None,
        "disponivel_em": available_at.isoformat() if available_at else None,
        "segundos_restantes": remaining if active_remote else None,
        "situacao_remota_finalizada": bool(
            envio.jsonstatusprodest.get("finalizada")
        ),
    }


@transaction.atomic
def close_indeterminate_monitoring(
    envio: EnvioOrganogramaProdest,
    *,
    justification: str,
    analyst_notified: bool,
    analyst_replied: bool,
    analyst_response: str,
    actor: AuditActor,
    final_consultation: str,
) -> EnvioOrganogramaProdest:
    """Encerra apenas o monitoramento local de uma carga remota indefinida."""
    locked = EnvioOrganogramaProdest.objects.select_for_update().get(pk=envio.pk)
    availability = monitoring_closure_availability(locked)
    if not availability["permitido"]:
        raise OrganogramSubmissionError(
            "O acompanhamento ainda não pode ser encerrado.",
            envio=locked,
            details=availability,
            kind="conflict",
        )

    now = timezone.now()
    locked.strstatus = StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA
    locked.strfaseatual = FaseIntegracaoProdest.CONCLUSAO
    locked.strstatusoperacional = StatusEventoOperacional.AVISO
    locked.strmensagematual = (
        "O acompanhamento local foi encerrado. A situação da carga na "
        "PRODEST permanece indeterminada."
    )
    locked.datproximaconsulta = None
    locked.datfimmonitoramento = now
    locked.datencerramentomanual = now
    locked.strjustificativaencerramento = justification
    locked.flganalistaprodestavisado = analyst_notified
    locked.flganalistaprodestrespondeu = analyst_replied
    locked.strretornoanalistaprodest = analyst_response
    locked.encerrado_by_id = actor.user_id
    locked.encerrado_by_name = actor.user_name
    locked.updated_by_id = actor.user_id
    locked.updated_by_name = actor.user_name
    locked.save()

    register_organogram_monitoring_closed(
        locked,
        justification=justification,
        analyst_notified=analyst_notified,
        analyst_replied=analyst_replied,
        analyst_response=analyst_response,
        actor=actor,
    )
    record_operational_event(
        locked,
        code="MONITORAMENTO_ENCERRADO_SITUACAO_INDETERMINADA",
        phase=FaseIntegracaoProdest.CONCLUSAO,
        status=StatusEventoOperacional.AVISO,
        title="Acompanhamento encerrado",
        message=(
            "O acompanhamento local foi encerrado por decisão do usuário. "
            "Isso não cancela nem confirma o encerramento da carga na PRODEST."
        ),
        actor=actor,
        details={
            "justificativa": justification,
            "analista_prodest_avisado": analyst_notified,
            "analista_prodest_respondeu": analyst_replied,
            "retorno_analista_prodest": analyst_response,
            "consulta_final": final_consultation,
            "idexternocarga": str(locked.idexternocarga),
            "cancelamento_remoto_confirmado": False,
        },
        deduplicate=False,
    )
    return locked


def _remote_status_updated_at(remote_status) -> datetime | None:
    raw_updated_at = (remote_status or {}).get("dataUltimaAtualizacaoUtc")
    try:
        updated_at = parse_datetime(raw_updated_at) if raw_updated_at else None
    except ValueError:
        return None
    if updated_at is not None and timezone.is_naive(updated_at):
        updated_at = updated_at.replace(tzinfo=UTC)
    return updated_at


def refresh_submission_report(
    envio: EnvioOrganogramaProdest,
    *,
    actor: AuditActor,
    client=None,
) -> EnvioOrganogramaProdest:
    if envio.idexternocarga is None:
        raise OrganogramSubmissionError(
            "Esta tentativa não possui um identificador de carga da PRODEST.",
            envio=envio,
        )
    cargarh = client or CargaRHClient(
        patriarch_id=envio.idimportacaoplanilha.idpatriarca_id,
        process_id=envio.idprocessocargainicial_id,
        submission_id=envio.pk,
        external_load_id=envio.idexternocarga,
        actor=actor,
    )
    try:
        report = cargarh.get_report(envio.idexternocarga)
    except (CargaRHConfigurationError, CargaRHRequestError) as exc:
        raise OrganogramSubmissionError(
            str(exc),
            envio=envio,
            details=getattr(exc, "details", {}),
            kind=(
                "configuration"
                if isinstance(exc, CargaRHConfigurationError)
                else "upstream"
            ),
        ) from exc
    envio.jsonrelatorioprodest = report
    envio.datultimaconsulta = timezone.now()
    envio.updated_by_id = actor.user_id
    envio.updated_by_name = actor.user_name
    envio.save()
    record_operational_event(
        envio,
        code="RELATORIO_DISPONIVEL",
        phase=FaseIntegracaoProdest.CONCLUSAO,
        status=StatusEventoOperacional.SUCESSO,
        title="Relatório disponível",
        message="O relatório final da PRODEST está disponível.",
        actor=actor,
    )
    return envio


@transaction.atomic
def _mark_submission_error(
    envio,
    message,
    actor,
    *,
    details=None,
    status_code=None,
):
    atual = EnvioOrganogramaProdest.objects.select_for_update().get(pk=envio.pk)
    atual.jsonstatusprodest = {
        "falha_solicitacao": {
            "http_status": status_code,
            "problem": details or {},
        }
    }
    if atual.strstatus == StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA:
        # A falha chegou depois da revogação: preservar a decisão local e
        # registrar a resposta remota sem reabrir o processo.
        atual.save(update_fields=["jsonstatusprodest", "updated_at"])
        return
    atual.strstatus = StatusEnvioOrganograma.ERRO
    atual.strmensagemerro = message
    atual.datfinalizacao = timezone.now()
    atual.updated_by_id = actor.user_id
    atual.updated_by_name = actor.user_name
    atual.save()
    register_organogram_result(atual, success=False, actor=actor)


def _operational_failure_details(envio, exc, *, phase):
    """Expõe ao gestor apenas metadados permitidos para diagnóstico."""
    provider_details = getattr(exc, "details", {}) or {}
    details = {
        "ambiente": envio.strambiente,
        "etapa": phase,
        "servico": (
            "Acesso Cidadão"
            if phase == FaseIntegracaoProdest.AUTENTICACAO
            else "API CargaRH"
        ),
        "modo": "SIMULACAO" if envio.flgdryrun else "DEFINITIVO",
    }
    operation = getattr(exc, "operation", None)
    if operation:
        details["operacao"] = operation
    method = getattr(exc, "method", None)
    if method:
        details["metodo"] = method
    endpoint = getattr(exc, "endpoint", None)
    if endpoint:
        details["endpoint"] = endpoint
    status_code = getattr(exc, "status_code", None)
    if status_code is not None:
        details["http_status"] = status_code
    if phase == FaseIntegracaoProdest.AUTENTICACAO:
        details["escopos_solicitados"] = (
            settings.CARGARH_CLIENT_SCOPE.split()
        )

    allowed_provider_fields = {
        "error": "codigo_erro",
        "title": "titulo_provedor",
        "detail": "detalhe_provedor",
        "status": "status_provedor",
        "errors": "erros_provedor",
        "traceId": "trace_id",
    }
    for source, target in allowed_provider_fields.items():
        if source in provider_details:
            details[target] = provider_details[source]
    return details


def _owning_organ_id(item, by_id, root_id):
    parent = by_id.get(item.idpai_id)
    visited = set()
    while parent is not None and parent.pk not in visited:
        if parent.idpai_id == root_id:
            return parent.pk
        visited.add(parent.pk)
        parent = by_id.get(parent.idpai_id)
    return None


def _item_order(item):
    return (item.strnumero, item.intlinhaorigem, item.pk)


def _source_changed_since_submission(envio):
    try:
        current_payload = build_organogram_payload(envio.idimportacaoplanilha)
    except OrganogramSubmissionError:
        return True
    canonical_payload = json.dumps(
        current_payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    )
    current_hash = hashlib.sha256(canonical_payload.encode("utf-8")).hexdigest()
    return current_hash != envio.strhashpayload


def _remote_status_has_error(remote_status):
    if remote_status.get("mensagemErro"):
        return True
    return any(
        stage.get("status") in {4, "4", "Erro"}
        for stage in remote_status.get("etapas", [])
        if isinstance(stage, dict)
    )


def _remote_error_message(remote_status):
    if remote_status.get("mensagemErro"):
        return str(remote_status["mensagemErro"])
    messages = [
        str(stage["mensagemErro"])
        for stage in remote_status.get("etapas", [])
        if isinstance(stage, dict) and stage.get("mensagemErro")
    ]
    return " | ".join(messages) or "A carga foi finalizada com erro na PRODEST."
