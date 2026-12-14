"""Catálogo global e sugestões explicáveis para cargos de lotação."""

from __future__ import annotations

from collections import defaultdict
import hashlib
import re
import unicodedata
from uuid import uuid4

from django.db import transaction
from django.db.models import Count, Sum
from rapidfuzz import fuzz

from apps.carga_org_lot.models import (
    AcaoResolucaoValidacao,
    CargoReferenciaGlobal,
    EscopoMapeamentoCargo,
    ItemLotacaoImportado,
    MapeamentoCargoPatriarca,
    OcorrenciaCargoImportacao,
    StatusCargoReferencia,
    StatusItemLotacaoImportado,
    StatusVariacaoCargo,
    VariacaoCargoGlobal,
)
from apps.carga_org_lot.services.lotacao import LotacaoIssue
from apps.carga_org_lot.services.auditoria_manutencao import registrar_manutencao, resumir_manutencao
from apps.carga_org_lot.services.workflow import AuditActor


CARGO_RULES_VERSION = "cargos-v1"
MINIMUM_SUGGESTION_SCORE = 80
MAX_SUGGESTIONS = 5

ABBREVIATIONS = {
    "ADM": "ADMINISTRATIVO",
    "ADMIN": "ADMINISTRATIVO",
    "ASSIST": "ASSISTENTE",
    "AUX": "AUXILIAR",
    "COORD": "COORDENADOR",
    "DIR": "DIRETOR",
    "EDUC": "EDUCACAO",
    "ENF": "ENFERMEIRO",
    "PROF": "PROFESSOR",
    "TEC": "TECNICO",
}


def cargo_key(value: str) -> str:
    """Chave estável de pesquisa; o texto original continua preservado."""
    text = unicodedata.normalize("NFKD", (value or "").strip().upper())
    text = "".join(char for char in text if not unicodedata.combining(char))
    key = re.sub(r"[^A-Z0-9]+", " ", text).strip()
    if len(key) <= 255:
        return key
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return f"{key[:230].rstrip()} {digest}"


def _expanded_key(value: str) -> str:
    return " ".join(ABBREVIATIONS.get(token, token) for token in cargo_key(value).split())


def _score(source: str, candidate: str) -> float:
    expanded_source = _expanded_key(source)
    expanded_candidate = _expanded_key(candidate)
    return round(
        max(
            fuzz.WRatio(expanded_source, expanded_candidate),
            fuzz.token_set_ratio(expanded_source, expanded_candidate),
        ),
        2,
    )


def _audit_fields(audit_data: dict) -> dict:
    return {
        key: audit_data.get(key)
        for key in (
            "created_by_id",
            "created_by_name",
            "updated_by_id",
            "updated_by_name",
        )
    }


def _refresh_variation_statistics(variation: VariacaoCargoGlobal) -> None:
    statistics = variation.ocorrencias.aggregate(
        total=Sum("intquantidade"),
        imports=Count("idimportacaoplanilha", distinct=True),
        patriarchs=Count("idpatriarca", distinct=True),
    )
    variation.inttotalocorrencias = statistics["total"] or 0
    variation.inttotalimportacoes = statistics["imports"] or 0
    variation.inttotalpatriarcas = statistics["patriarchs"] or 0
    variation.save(
        update_fields=[
            "inttotalocorrencias",
            "inttotalimportacoes",
            "inttotalpatriarcas",
            "datultimaocorrencia",
            "updated_at",
        ]
    )


def _resolved_reference(importacao, variation):
    local = (
        MapeamentoCargoPatriarca.objects.select_related("idcargoreferencia")
        .filter(
            idpatriarca=importacao.idpatriarca,
            idvariacaocargo=variation,
            flgativo=True,
            idcargoreferencia__flgativo=True,
            idcargoreferencia__strstatus=StatusCargoReferencia.CONFIRMADO,
        )
        .first()
    )
    if local is not None:
        return local.idcargoreferencia
    if (
        variation.idcargoreferencia_id
        and variation.idcargoreferencia.flgativo
        and variation.idcargoreferencia.strstatus
        == StatusCargoReferencia.CONFIRMADO
    ):
        return variation.idcargoreferencia
    return None


def _candidate_suggestions(key: str, references) -> list[dict]:
    candidates = []
    for reference in references:
        score = _score(key, reference.strchave)
        if score < MINIMUM_SUGGESTION_SCORE:
            continue
        candidates.append(
            {
                "cargo_referencia_id": reference.pk,
                "descricao": f"Usar o cargo {reference.strnome}.",
                "alteracoes": {"strcargonormalizado": reference.strnome},
                "confianca": score,
            }
        )
    return sorted(
        candidates,
        key=lambda entry: (-entry["confianca"], entry["descricao"]),
    )[:MAX_SUGGESTIONS]


def _register_observation(importacao, key, items, fields, *, ator, correlacao):
    representative = items[0].strcargooriginal.strip()[:255]
    variation, variation_created = VariacaoCargoGlobal.objects.select_for_update().get_or_create(
        strchave=key,
        defaults={"strdescricao": representative, **fields},
    )
    antes_variacao = None if variation_created else resumir_manutencao(variation)
    locations = [
        {"aba": item.strabaorigem, "linha": item.intlinhaorigem}
        for item in items
    ]
    occurrence, occurrence_created = OcorrenciaCargoImportacao.objects.select_for_update().get_or_create(
        idvariacaocargo=variation,
        idimportacaoplanilha=importacao,
        defaults={
            "idpatriarca": importacao.idpatriarca,
            "intquantidade": len(items),
            "jsonlocalizacoes": locations,
            **fields,
        },
    )
    antes_ocorrencia = None if occurrence_created else resumir_manutencao(occurrence)
    if not occurrence_created:
        occurrence.intquantidade = len(items)
        occurrence.jsonlocalizacoes = locations
        occurrence.updated_by_id = fields["updated_by_id"]
        occurrence.updated_by_name = fields["updated_by_name"]
        occurrence.save()
    _auditar_catalogo(occurrence, antes_ocorrencia, ator, correlacao, origem="IMPORTACAO")
    _refresh_variation_statistics(variation)

    exact_reference = CargoReferenciaGlobal.objects.filter(
        strchave=key,
        strstatus=StatusCargoReferencia.CONFIRMADO,
        flgativo=True,
    ).first()
    if exact_reference and variation.idcargoreferencia_id is None:
        variation.idcargoreferencia = exact_reference
        variation.strstatus = StatusVariacaoCargo.CONFIRMADA
        variation.updated_by_id = fields["updated_by_id"]
        variation.updated_by_name = fields["updated_by_name"]
        variation.save()

    if variation.idcargoreferencia_id is None and len(representative) <= 100:
        observed_reference, reference_created = CargoReferenciaGlobal.objects.get_or_create(
            strchave=key,
            defaults={
                "strnome": representative,
                "strstatus": StatusCargoReferencia.NOVO,
                "strorigem": "IMPORTACAO",
                **fields,
            },
        )
        if reference_created:
            _auditar_catalogo(observed_reference, None, ator, correlacao, origem="IMPORTACAO")
        variation.idcargoreferencia = observed_reference
        variation.updated_by_id = fields["updated_by_id"]
        variation.updated_by_name = fields["updated_by_name"]
        variation.save()
    return variation, representative, antes_variacao


def _apply_reference(items, variation, reference):
    for item in items:
        item.idvariacaocargo = variation
        item.idcargoreferencia = reference
        item.strcargonormalizado = reference.strnome
    ItemLotacaoImportado.objects.bulk_update(
        items,
        ["idvariacaocargo", "idcargoreferencia", "strcargonormalizado"],
    )


def _append_suggestion_issues(report, items, key, representative, suggestions):
    message = (
        f'O cargo "{representative}" é semelhante a cargo(s) já '
        "confirmado(s). Escolha a correspondência correta ou mantenha o "
        "valor informado."
    )
    status_updates = []
    for item in items:
        if item.strsituacao == StatusItemLotacaoImportado.ACEITO:
            item.strsituacao = StatusItemLotacaoImportado.COM_AVISOS
            status_updates.append(item)
        report.issues.append(
            LotacaoIssue(
                codigo="cargo_correspondencia_sugerida",
                mensagem=message,
                severidade="AVISO",
                aba=item.strabaorigem,
                linha=item.intlinhaorigem,
                campo="strcargonormalizado",
                valor_original=item.strcargooriginal,
                valor_normalizado=key,
                regra_aplicada=(
                    f"{CARGO_RULES_VERSION}: similaridade lexical e expansão "
                    "de abreviações"
                ),
                sugestoes=tuple(suggestions),
            )
        )
    if status_updates:
        ItemLotacaoImportado.objects.bulk_update(status_updates, ["strsituacao"])


@transaction.atomic
def analyze_imported_positions(importacao, report, staged_items, audit_data, *, correlacao=None) -> dict:
    """Registra todos os cargos e inclui críticas somente quando há decisão real."""
    fields = _audit_fields(audit_data)
    ator = AuditActor(
        user_id=fields.get("updated_by_id") or fields.get("created_by_id"),
        user_name=fields.get("updated_by_name") or fields.get("created_by_name") or "",
    )
    if not isinstance(correlacao, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", correlacao):
        correlacao = uuid4().hex
    confirmed_references = list(
        CargoReferenciaGlobal.objects.filter(
            strstatus=StatusCargoReferencia.CONFIRMADO,
            flgativo=True,
        )
    )
    grouped = defaultdict(list)
    for item in staged_items.values():
        key = cargo_key(item.strcargooriginal)
        if key:
            grouped[key].append(item)

    summary = {
        "versao_regras": CARGO_RULES_VERSION,
        "total_descricoes_distintas": len(grouped),
        "total_correspondencias_confirmadas": 0,
        "total_descricoes_novas": 0,
        "total_descricoes_em_analise": 0,
    }
    # Mesma ordem por PK do aprendizado humano para os registros existentes;
    # chaves ausentes são criadas em ordem estável. Nenhum join é bloqueado.
    list(VariacaoCargoGlobal.objects.select_for_update().filter(strchave__in=grouped).order_by("pk"))
    for key in sorted(grouped):
        items = grouped[key]
        variation, representative, antes_variacao = _register_observation(
            importacao,
            key,
            items,
            fields,
            ator=ator,
            correlacao=correlacao,
        )

        reference = _resolved_reference(importacao, variation)
        if reference is not None:
            summary["total_correspondencias_confirmadas"] += 1
            if (
                variation.idcargoreferencia_id == reference.pk
                and variation.strstatus != StatusVariacaoCargo.CONFIRMADA
            ):
                variation.strstatus = StatusVariacaoCargo.CONFIRMADA
                variation.updated_by_id = fields["updated_by_id"]
                variation.updated_by_name = fields["updated_by_name"]
                variation.save()
            _apply_reference(items, variation, reference)
            _auditar_catalogo(variation, antes_variacao, ator, correlacao, origem="IMPORTACAO")
            continue

        suggestions = _candidate_suggestions(key, confirmed_references)
        variation.strstatus = (
            StatusVariacaoCargo.EM_ANALISE
            if suggestions
            else StatusVariacaoCargo.NOVA
        )
        variation.updated_by_id = fields["updated_by_id"]
        variation.updated_by_name = fields["updated_by_name"]
        variation.save()
        _auditar_catalogo(variation, antes_variacao, ator, correlacao, origem="IMPORTACAO")
        for item in items:
            item.idvariacaocargo = variation
        ItemLotacaoImportado.objects.bulk_update(items, ["idvariacaocargo"])

        if not suggestions:
            summary["total_descricoes_novas"] += 1
            continue

        summary["total_descricoes_em_analise"] += 1
        _append_suggestion_issues(
            report,
            items,
            key,
            representative,
            suggestions,
        )
    report.cargo_summary = summary
    return summary


def _auditar_catalogo(instancia, antes, ator, correlacao, *, origem):
    """Registra mudança efetiva, distinguindo importação e decisão humana."""
    depois = resumir_manutencao(instancia)
    if antes == depois:
        return
    registrar_manutencao(
        instancia, identificador=instancia.pk,
        acao=f"{origem}_INCLUSAO" if antes is None else f"{origem}_ALTERACAO",
        antes=antes, depois=depois, ator=ator, correlacao=correlacao,
    )


def _obter_referencia_aprendizado(itens, ator):
    nome = itens[0].strcargonormalizado.strip()
    chave = cargo_key(nome)
    if not chave:
        return None, False
    return CargoReferenciaGlobal.objects.select_for_update().get_or_create(
        strchave=chave,
        defaults={
            "strnome": nome[:100],
            "strstatus": StatusCargoReferencia.CONFIRMADO,
            "strorigem": "REVISAO_IMPORTACAO",
            "created_by_id": ator.user_id,
            "created_by_name": ator.user_name,
            "updated_by_id": ator.user_id,
            "updated_by_name": ator.user_name,
        },
    )


@transaction.atomic
def learn_position_resolution(
    case,
    items,
    *,
    action,
    alternative,
    actor,
    scope=EscopoMapeamentoCargo.GLOBAL,
    remember=False,
    correlacao=None,
) -> None:
    """Aprende após decisão humana, com catálogo e auditoria na mesma transação."""
    if case.strcodigo != "cargo_correspondencia_sugerida" or not items:
        return
    if action == AcaoResolucaoValidacao.APLICAR_SUGESTAO:
        reference = getattr(alternative, "idcargoreferencia", None)
        should_remember = reference is not None
    elif action in {
        AcaoResolucaoValidacao.ACEITAR_COMO_INFORMADO,
        AcaoResolucaoValidacao.CORRIGIR_MANUALMENTE,
    }:
        reference = None
        should_remember = remember
    else:
        return
    # Importação e aprendizado bloqueiam variações antes de referências.
    variation_ids = ({item.idvariacaocargo_id for item in items if item.idvariacaocargo_id is not None}
                     if reference is not None or should_remember else set())
    variations = list(VariacaoCargoGlobal.objects.select_for_update().filter(pk__in=variation_ids).order_by("pk"))
    reference_created = False
    if reference is None and should_remember:
        reference, reference_created = _obter_referencia_aprendizado(items, actor)
    if reference is None:
        return
    if not isinstance(correlacao, str) or not re.fullmatch(r"[A-Za-z0-9._:-]{1,64}", correlacao):
        correlacao = uuid4().hex
    # Recarregar também a sugestão: ela pode conter um objeto já desatualizado.
    reference = CargoReferenciaGlobal.objects.select_for_update().get(pk=reference.pk)
    before_reference = None if reference_created else resumir_manutencao(reference)
    if reference.strstatus != StatusCargoReferencia.CONFIRMADO:
        reference.strstatus = StatusCargoReferencia.CONFIRMADO
        reference.updated_by_id = actor.user_id
        reference.updated_by_name = actor.user_name
        reference.save()
    _auditar_catalogo(reference, before_reference, actor, correlacao, origem="APRENDIZADO")

    for variation in variations:
        if scope == EscopoMapeamentoCargo.GLOBAL:
            before_variation = resumir_manutencao(variation)
            variation.idcargoreferencia = reference
            variation.strstatus = StatusVariacaoCargo.CONFIRMADA
            variation.updated_by_id = actor.user_id
            variation.updated_by_name = actor.user_name
            variation.save()
            _auditar_catalogo(variation, before_variation, actor, correlacao, origem="APRENDIZADO")
        elif scope == EscopoMapeamentoCargo.PATRIARCA:
            mapping, mapping_created = MapeamentoCargoPatriarca.objects.select_for_update().get_or_create(
                idpatriarca=case.idrelatoriovalidacao.idimportacaoplanilha.idpatriarca,
                idvariacaocargo=variation,
                defaults={
                    "idcargoreferencia": reference,
                    "flgativo": True,
                    "updated_by_id": actor.user_id,
                    "updated_by_name": actor.user_name,
                    "created_by_id": actor.user_id,
                    "created_by_name": actor.user_name,
                },
            )
            before_mapping = None if mapping_created else resumir_manutencao(mapping)
            if not mapping_created:
                mapping.idcargoreferencia = reference
                mapping.flgativo = True
                mapping.updated_by_id = actor.user_id
                mapping.updated_by_name = actor.user_name
                mapping.save()
            _auditar_catalogo(mapping, before_mapping, actor, correlacao, origem="APRENDIZADO")
        for item in items:
            if item.idvariacaocargo_id != variation.pk:
                continue
            item.idcargoreferencia = reference
            item.strcargonormalizado = reference.strnome
            item.updated_by_id = actor.user_id
            item.updated_by_name = actor.user_name
            item.save(
                update_fields=[
                    "idcargoreferencia",
                    "strcargonormalizado",
                    "updated_by_id",
                    "updated_by_name",
                    "updated_at",
                ]
            )
