"""Transições do processo local de preparação da carga inicial."""

from __future__ import annotations

from dataclasses import dataclass
import logging
import re
from uuid import uuid4

from django.db import transaction
from django.utils import timezone

from apps.carga_org_lot.models import (
    EnvioOrganogramaProdest,
    FaseProcessoCargaInicial,
    HistoricoProcessoCargaInicial,
    ImportacaoPlanilha,
    Patriarca,
    ProcessoCargaInicial,
    StatusEnvioOrganograma,
    StatusImportacaoLocal,
    StatusLotacaoProcesso,
    StatusOrganogramaProcesso,
)

logger = logging.getLogger("gpp.security")


@dataclass(frozen=True)
class AuditActor:
    user_id: int | None = None
    user_name: str = ""

    @classmethod
    def from_validated_data(cls, data: dict) -> "AuditActor":
        return cls(
            user_id=data.get("created_by_id") or data.get("updated_by_id"),
            user_name=data.get("created_by_name") or data.get("updated_by_name", ""),
        )


@transaction.atomic
def get_or_create_active_process(patriarca, actor: AuditActor) -> ProcessoCargaInicial:
    process, created = ProcessoCargaInicial.objects.get_or_create(
        idpatriarca=patriarca,
        flgativo=True,
        defaults={
            "created_by_id": actor.user_id,
            "created_by_name": actor.user_name,
            "updated_by_id": actor.user_id,
            "updated_by_name": actor.user_name,
        },
    )
    if created:
        _record_history(
            process,
            actor,
            action="PROCESSO_CRIADO",
            previous=("", "", ""),
            message="Processo de carga inicial criado com o Patriarca.",
        )
    return process


def retrato_cadastro_patriarca(patriarca):
    """Allowlist cadastral, sem copiar payload, credenciais ou dados de sessão."""
    return {
        "idpatriarca": patriarca.pk,
        "idexternopatriarca": str(patriarca.idexternopatriarca),
        "strsiglapatriarca": patriarca.strsiglapatriarca,
        "strnome": patriarca.strnome,
        "idstatusprogresso_id": patriarca.idstatusprogresso_id,
    }


@transaction.atomic
def registrar_alteracao_patriarca(patriarca, *, antes, ator):
    """Preserva a revisão cadastral sem alterar o estado do processo existente."""
    processo = (
        ProcessoCargaInicial.objects.select_for_update().filter(idpatriarca=patriarca)
        .order_by("-flgativo", "-pk").first()
    )
    if processo is None:
        processo = get_or_create_active_process(patriarca, ator)
    evento = _record_history(
        processo, ator, action="PATRIARCA_ALTERADO", previous=_snapshot(processo),
        message="Cadastro de Patriarca atualizado.",
        details={"versao": 1, "antes": antes, "depois": retrato_cadastro_patriarca(patriarca)},
    )
    transaction.on_commit(
        lambda: logger.info(
            "CARGA_PATRIARCA_ALTERADO patriarca_id=%s evento_id=%s usuario_id=%s",
            patriarca.pk, evento.pk, ator.user_id,
        ), robust=True,
    )
    return evento


def excluir_patriarca(patriarca, *, ator, banco=None):
    """Exclusão lógica auditada; não encerra processos nem cancela envios."""
    banco = banco or "default"
    if patriarca.pk is None:
        raise ValueError("O Patriarca precisa estar persistido para ser excluído.")
    with transaction.atomic(using=banco):
        cadastro = Patriarca.objects.using(banco).select_for_update().get(pk=patriarca.pk)
        if cadastro.excluido_em is not None:
            patriarca.excluido_em = cadastro.excluido_em
            return 0, {Patriarca._meta.label: 0}
        cadastro.excluido_em = timezone.now()
        cadastro.datalteracao = cadastro.excluido_em
        cadastro.updated_by_id = ator.user_id
        cadastro.updated_by_name = ator.user_name
        cadastro.save(using=banco, update_fields=[
            "excluido_em", "datalteracao", "updated_by_id", "updated_by_name", "updated_at",
        ])
        processo = (
            ProcessoCargaInicial.objects.using(banco).select_for_update()
            .filter(idpatriarca=cadastro).order_by("-flgativo", "-pk").first()
        )
        if processo is None:
            processo = ProcessoCargaInicial.objects.using(banco).create(
                idpatriarca=cadastro, created_by_id=ator.user_id, created_by_name=ator.user_name,
                updated_by_id=ator.user_id, updated_by_name=ator.user_name,
            )
        evento = _record_history(
            processo, ator, action="PATRIARCA_EXCLUIDO", previous=_snapshot(processo),
            message="Cadastro de Patriarca excluído logicamente; vínculos e histórico preservados.",
            details={"versao": 1, "idpatriarca": cadastro.pk, "excluido_em": cadastro.excluido_em.isoformat()},
        )
        transaction.on_commit(
            lambda: logger.info(
                "CARGA_PATRIARCA_EXCLUIDO_LOGICAMENTE patriarca_id=%s evento_id=%s usuario_id=%s",
                cadastro.pk, evento.pk, ator.user_id,
            ), using=banco, robust=True,
        )
    patriarca.excluido_em = cadastro.excluido_em
    return 1, {Patriarca._meta.label: 1}


@transaction.atomic
def registrar_exclusao_importacao(importacao, *, identificador, quantidades, ator, correlacao=None):
    """Audita o DELETE local na mesma transação que removeu a importação.

    O histórico sobrevive ao arquivo/importação e à exclusão lógica do
    Patriarca. Não é um cofre independente da retenção do processo.
    Nunca reutilizar EventoIntegracaoProdest para uma exclusão apenas local.
    """
    processo = (
        ProcessoCargaInicial.objects.select_for_update().get(pk=importacao.idprocessocargainicial_id)
        if importacao.idprocessocargainicial_id is not None
        else get_or_create_active_process(importacao.idpatriarca, ator)
    )
    if not isinstance(correlacao, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", correlacao):
        correlacao = uuid4().hex
    hash_arquivo = importacao.strhasharquivo
    detalhes = {
        "versao": 1,
        "correlacao": correlacao,
        "importacao": {
            "idimportacaoplanilha": identificador,
            "idpatriarca": importacao.idpatriarca_id,
            "idtipocarga": importacao.idtipocarga_id,
            "idprocessocargainicial": importacao.idprocessocargainicial_id,
            "idimportacaoorganograma": importacao.idimportacaoorganograma_id,
            "sha256_arquivo": hash_arquivo if re.fullmatch(r"[a-fA-F0-9]{64}", hash_arquivo) else None,
            "tamanho_arquivo": importacao.inttamanhoarquivo,
        },
        # Resultado efetivo do ORM, incluindo fast deletes e vínculos M2M.
        # Sem nome de arquivo, aba, referência, linhas, CPF ou binário.
        "quantidades_excluidas": dict(quantidades),
    }
    evento = _record_history(
        processo, ator, action="IMPORTACAO_EXCLUIDA", previous=_snapshot(processo),
        message="Importação local excluída com seus dados dependentes.", details=detalhes,
    )
    transaction.on_commit(
        lambda: logger.info(
            "CARGA_IMPORTACAO_EXCLUIDA importacao_id=%s processo_id=%s evento_id=%s usuario_id=%s correlacao=%s",
            identificador, processo.pk, evento.pk, ator.user_id, correlacao,
        ),
        robust=True,
    )
    return evento


@transaction.atomic
def register_organogram_import(
    process: ProcessoCargaInicial,
    *,
    valid: bool,
    actor: AuditActor,
    message: str = "",
) -> ProcessoCargaInicial:
    process = ProcessoCargaInicial.objects.select_for_update().get(pk=process.pk)
    previous = _snapshot(process)
    had_lotation = process.strstatuslotacao not in {
        StatusLotacaoProcesso.BLOQUEADA,
        StatusLotacaoProcesso.NAO_INICIADA,
    }
    process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_ORGANOGRAMA
    process.strstatusorganograma = (
        StatusOrganogramaProcesso.EM_PREPARACAO
        if valid
        else StatusOrganogramaProcesso.COM_PENDENCIAS
    )
    if had_lotation:
        process.strstatuslotacao = StatusLotacaoProcesso.DESATUALIZADA
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action=("ORGANOGRAMA_IMPORTADO" if valid else "ORGANOGRAMA_REJEITADO"),
        previous=previous,
        message=message,
    )
    return process


@transaction.atomic
def register_lotation_import(
    process: ProcessoCargaInicial,
    *,
    valid: bool,
    actor: AuditActor,
    pending_review: bool = False,
) -> ProcessoCargaInicial:
    process = ProcessoCargaInicial.objects.select_for_update().get(pk=process.pk)
    previous = _snapshot(process)
    process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_LOTACOES
    process.strstatusorganograma = StatusOrganogramaProcesso.PRONTO
    process.strstatuslotacao = (
        StatusLotacaoProcesso.EM_PREPARACAO
        if valid
        else StatusLotacaoProcesso.COM_PENDENCIAS
    )
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action=(
            "LOTACAO_IMPORTADA"
            if valid
            else (
                "LOTACAO_AGUARDANDO_REVISAO"
                if pending_review
                else "LOTACAO_REJEITADA"
            )
        ),
        previous=previous,
        message=(
            "Importação de lotação incorporada ao processo em preparação."
            if valid
            else (
                "Importação de lotação aguardando revisão das críticas."
                if pending_review
                else "Importação de lotação rejeitada pela validação."
            )
        ),
    )
    return process


@transaction.atomic
def register_organogram_item_change(
    importacao: ImportacaoPlanilha,
    *,
    actor: AuditActor,
    action: str,
    message: str,
    details: dict,
) -> ProcessoCargaInicial:
    importacao = ImportacaoPlanilha.objects.select_for_update().get(pk=importacao.pk)
    process = (
        ProcessoCargaInicial.objects.get(pk=importacao.idprocessocargainicial_id)
        if importacao.idprocessocargainicial_id is not None
        else None
    )
    if process is None:
        process = get_or_create_active_process(importacao.idpatriarca, actor)
        importacao.idprocessocargainicial = process

    now = timezone.now()
    if importacao.datprimeiraalteracao is None:
        importacao.datprimeiraalteracao = now
    importacao.datultimaalteracao = now
    importacao.flgpossuialteracoes = True
    importacao.strstatusimportacao = StatusImportacaoLocal.ALTERADA
    importacao.updated_by_id = actor.user_id
    importacao.updated_by_name = actor.user_name
    importacao.save()

    process = ProcessoCargaInicial.objects.select_for_update().get(pk=process.pk)
    previous = _snapshot(process)
    process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_ORGANOGRAMA
    process.strstatusorganograma = StatusOrganogramaProcesso.EM_PREPARACAO
    possui_lotacao = importacao.importacoes_lotacao.exists() or (
        process.strstatuslotacao
        not in {
            StatusLotacaoProcesso.BLOQUEADA,
            StatusLotacaoProcesso.NAO_INICIADA,
        }
    )
    if possui_lotacao:
        process.strstatuslotacao = StatusLotacaoProcesso.DESATUALIZADA
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action=action,
        previous=previous,
        message=message,
        details=details,
    )
    latest_completed = (
        EnvioOrganogramaProdest.objects.filter(
            idimportacaoplanilha=importacao,
            strstatus="CONCLUIDO",
        )
        .order_by("-datsolicitacao", "-pk")
        .first()
    )
    if latest_completed:
        latest_completed.strstatus = "CONCLUIDO_DESATUALIZADO"
        latest_completed.save(update_fields=["strstatus", "updated_at"])
        from .integration_events import record_operational_event

        record_operational_event(
            latest_completed,
            code="ORIGEM_LOCAL_DESATUALIZADA",
            phase="CONCLUSAO",
            status="AVISO",
            title="Organograma local alterado",
            message=(
                "O organograma foi alterado depois do envio. "
                "Será necessária uma nova tentativa para atualizar a PRODEST."
            ),
            actor=actor,
            details=details,
        )
    return process


@transaction.atomic
def register_organogram_submission(
    envio: EnvioOrganogramaProdest,
    *,
    actor: AuditActor,
) -> ProcessoCargaInicial:
    process = ProcessoCargaInicial.objects.select_for_update().get(
        pk=envio.idprocessocargainicial_id
    )
    previous = _snapshot(process)
    process.strfaseatual = (
        FaseProcessoCargaInicial.SIMULANDO
        if envio.flgdryrun
        else FaseProcessoCargaInicial.ENVIANDO
    )
    process.strstatusorganograma = StatusOrganogramaProcesso.PROCESSANDO_NA_PRODEST
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action=(
            "ORGANOGRAMA_SIMULACAO_SOLICITADA"
            if envio.flgdryrun
            else "ORGANOGRAMA_ENVIO_SOLICITADO"
        ),
        previous=previous,
        message=(
            "Simulação do organograma solicitada à PRODEST."
            if envio.flgdryrun
            else "Envio definitivo do organograma solicitado à PRODEST."
        ),
        details={
            "idenvioorganograma": envio.pk,
            "idimportacaoplanilha": envio.idimportacaoplanilha_id,
            "dry_run": envio.flgdryrun,
        },
    )
    return process


@transaction.atomic
def register_organogram_result(
    envio: EnvioOrganogramaProdest,
    *,
    success: bool,
    source_changed: bool = False,
    actor: AuditActor,
) -> ProcessoCargaInicial:
    process = ProcessoCargaInicial.objects.select_for_update().get(
        pk=envio.idprocessocargainicial_id
    )
    latest_id = (
        EnvioOrganogramaProdest.objects.filter(
            idprocessocargainicial=process,
        )
        .order_by("-datsolicitacao", "-idenvioorganograma")
        .values_list("pk", flat=True)
        .first()
    )
    if latest_id != envio.pk:
        return process

    previous = _snapshot(process)
    if source_changed:
        pass
    elif success and envio.flgdryrun:
        process.strfaseatual = FaseProcessoCargaInicial.PRONTO_PARA_ENVIO
        process.strstatusorganograma = StatusOrganogramaProcesso.PRONTO
    elif success:
        process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_LOTACOES
        process.strstatusorganograma = StatusOrganogramaProcesso.CONCLUIDO
        if process.strstatuslotacao == StatusLotacaoProcesso.BLOQUEADA:
            process.strstatuslotacao = StatusLotacaoProcesso.NAO_INICIADA
    else:
        process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_ORGANOGRAMA
        process.strstatusorganograma = StatusOrganogramaProcesso.ERRO
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action=_organogram_result_action(
            envio.flgdryrun,
            success,
            source_changed,
        ),
        previous=previous,
        message=_organogram_result_message(
            envio.flgdryrun,
            success,
            source_changed,
        ),
        details={
            "idenvioorganograma": envio.pk,
            "idimportacaoplanilha": envio.idimportacaoplanilha_id,
            "carga_id": str(envio.idexternocarga or ""),
            "dry_run": envio.flgdryrun,
            "origem_alterada": source_changed,
        },
    )
    return process


@transaction.atomic
def register_organogram_revoked(
    envio: EnvioOrganogramaProdest, *, actor: AuditActor
) -> ProcessoCargaInicial:
    """Registra encerramento local; não afirma cancelamento na PRODEST."""
    process = ProcessoCargaInicial.objects.select_for_update().get(
        pk=envio.idprocessocargainicial_id
    )
    previous = _snapshot(process)
    situacao_remota_indeterminada = (
        envio.strstatus == StatusEnvioOrganograma.SITUACAO_REMOTA_INDETERMINADA
    )
    if situacao_remota_indeterminada:
        process.strfaseatual = FaseProcessoCargaInicial.PRONTO_PARA_ENVIO
        process.strstatusorganograma = StatusOrganogramaProcesso.PRONTO
    else:
        process.strfaseatual = FaseProcessoCargaInicial.PREPARANDO_ORGANOGRAMA
        process.strstatusorganograma = StatusOrganogramaProcesso.ERRO
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action="ORGANOGRAMA_ATIVIDADE_ENCERRADA_REVOGACAO",
        previous=previous,
        message=envio.strmensagemerro,
        details={
            "idenvioorganograma": envio.pk,
            "idexternocarga": str(envio.idexternocarga or ""),
            "solicitante_id": envio.created_by_id,
            "resposta_prodest_registrada": bool(envio.idexternocarga),
            "situacao_remota_indeterminada": situacao_remota_indeterminada,
        },
    )
    return process


@transaction.atomic
def register_organogram_monitoring_closed(
    envio: EnvioOrganogramaProdest,
    *,
    justification: str,
    analyst_notified: bool,
    analyst_replied: bool,
    analyst_response: str,
    actor: AuditActor,
) -> ProcessoCargaInicial:
    """Libera novo envio sem afirmar que a carga remota foi cancelada."""
    process = ProcessoCargaInicial.objects.select_for_update().get(
        pk=envio.idprocessocargainicial_id
    )
    previous = _snapshot(process)
    process.strfaseatual = FaseProcessoCargaInicial.PRONTO_PARA_ENVIO
    process.strstatusorganograma = StatusOrganogramaProcesso.PRONTO
    process.updated_by_id = actor.user_id
    process.updated_by_name = actor.user_name
    process.save()
    _record_history(
        process,
        actor,
        action="ORGANOGRAMA_MONITORAMENTO_ENCERRADO",
        previous=previous,
        message=(
            "O acompanhamento local foi encerrado com situação remota "
            "indeterminada. Um novo envio foi liberado."
        ),
        details={
            "idenvioorganograma": envio.pk,
            "idimportacaoplanilha": envio.idimportacaoplanilha_id,
            "carga_id": str(envio.idexternocarga or ""),
            "justificativa": justification,
            "analista_prodest_avisado": analyst_notified,
            "analista_prodest_respondeu": analyst_replied,
            "retorno_analista_prodest": analyst_response,
            "cancelamento_remoto_confirmado": False,
        },
    )
    return process


def _organogram_result_action(
    dry_run: bool,
    success: bool,
    source_changed: bool,
) -> str:
    prefix = "ORGANOGRAMA_SIMULACAO" if dry_run else "ORGANOGRAMA_ENVIO"
    if source_changed:
        return f"{prefix}_CONCLUIDA_ORIGEM_ALTERADA"
    return f"{prefix}_{'CONCLUIDA' if success else 'ERRO'}"


def _organogram_result_message(
    dry_run: bool,
    success: bool,
    source_changed: bool,
) -> str:
    operation = "Simulação" if dry_run else "Envio definitivo"
    if source_changed:
        completion = "concluída" if dry_run else "concluído"
        return (
            f"{operation} {completion} na PRODEST, mas o organograma local foi "
            "alterado depois da solicitação. É necessário realizar nova tentativa."
        )
    if dry_run:
        result = "concluída com sucesso" if success else "encerrada com erro"
    else:
        result = "concluído com sucesso" if success else "encerrado com erro"
    return f"{operation} do organograma {result} na PRODEST."


def _snapshot(process: ProcessoCargaInicial) -> tuple[str, str, str]:
    return (
        process.strfaseatual,
        process.strstatusorganograma,
        process.strstatuslotacao,
    )


def _record_history(
    process: ProcessoCargaInicial,
    actor: AuditActor,
    *,
    action: str,
    previous: tuple[str, str, str],
    message: str,
    details: dict | None = None,
) -> HistoricoProcessoCargaInicial:
    return HistoricoProcessoCargaInicial.objects.create(
        idprocessocargainicial=process,
        stracao=action,
        strfaseanterior=previous[0],
        strfasenova=process.strfaseatual,
        strstatusorganogramaanterior=previous[1],
        strstatusorganogramanovo=process.strstatusorganograma,
        strstatuslotacaoanterior=previous[2],
        strstatuslotacaonovo=process.strstatuslotacao,
        strmensagem=message,
        jsondetalhes=details or {},
        created_by_id=actor.user_id,
        created_by_name=actor.user_name,
        updated_by_id=actor.user_id,
        updated_by_name=actor.user_name,
    )
