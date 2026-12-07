"""Serializers do processo de carga inicial e do patriarca."""

from django.db import IntegrityError, transaction
from django.utils import timezone
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers
from rest_framework.exceptions import NotFound

from common.serializers import AuditableModelSerializer

from ..models import (
    HistoricoProcessoCargaInicial,
    Patriarca,
    ProcessoCargaInicial,
    StatusProgresso,
)
from ..services.workflow import (
    AuditActor, get_or_create_active_process, registrar_alteracao_patriarca, retrato_cadastro_patriarca,
)
from .catalogs import StatusProgressoSerializer


class HistoricoProcessoCargaInicialSerializer(AuditableModelSerializer):
    class Meta(AuditableModelSerializer.Meta):
        model = HistoricoProcessoCargaInicial
        fields = AuditableModelSerializer.Meta.fields + [
            "idhistoricoprocesso",
            "stracao",
            "strfaseanterior",
            "strfasenova",
            "strstatusorganogramaanterior",
            "strstatusorganogramanovo",
            "strstatuslotacaoanterior",
            "strstatuslotacaonovo",
            "strmensagem",
            "jsondetalhes",
        ]
        read_only_fields = fields


class ProcessoCargaInicialSerializer(AuditableModelSerializer):
    idpatriarca_id = serializers.IntegerField(read_only=True)
    fase_nome = serializers.CharField(source="get_strfaseatual_display", read_only=True)
    status_organograma_nome = serializers.CharField(
        source="get_strstatusorganograma_display",
        read_only=True,
    )
    status_lotacao_nome = serializers.CharField(
        source="get_strstatuslotacao_display",
        read_only=True,
    )
    historico = HistoricoProcessoCargaInicialSerializer(many=True, read_only=True)

    class Meta(AuditableModelSerializer.Meta):
        model = ProcessoCargaInicial
        fields = AuditableModelSerializer.Meta.fields + [
            "idprocessocargainicial",
            "idpatriarca_id",
            "strfaseatual",
            "fase_nome",
            "strstatusorganograma",
            "status_organograma_nome",
            "strstatuslotacao",
            "status_lotacao_nome",
            "flgativo",
            "databertura",
            "dataconclusao",
            "historico",
        ]
        read_only_fields = fields


class PatriarcaSerializer(AuditableModelSerializer):
    organograma_download_url = serializers.SerializerMethodField()
    processo_ativo = serializers.SerializerMethodField()
    idstatusprogresso_id = serializers.PrimaryKeyRelatedField(
        source="idstatusprogresso",
        queryset=StatusProgresso.objects.all(),
        required=False,
    )
    status = StatusProgressoSerializer(source="idstatusprogresso", read_only=True)

    class Meta(AuditableModelSerializer.Meta):
        model = Patriarca
        fields = AuditableModelSerializer.Meta.fields + [
            "idpatriarca",
            "idexternopatriarca",
            "strsiglapatriarca",
            "strnome",
            "datcriacao",
            "datalteracao",
            "excluido_em",
            "idstatusprogresso_id",
            "status",
            "organograma_download_url",
            "processo_ativo",
        ]
        read_only_fields = AuditableModelSerializer.Meta.read_only_fields + [
            "idpatriarca",
            "datcriacao",
            "datalteracao",
            "excluido_em",
            "status",
            "organograma_download_url",
            "processo_ativo",
        ]

    def get_organograma_download_url(self, instance) -> str:
        request = self.context.get("request")
        path = f"/api/carga-org-lot/patriarcas/{instance.pk}/" "organograma/download/"
        return request.build_absolute_uri(path) if request else path

    @extend_schema_field(ProcessoCargaInicialSerializer(allow_null=True))
    def get_processo_ativo(self, instance):
        process = instance.processos_carga_inicial.filter(flgativo=True).first()
        if process is None:
            return None
        return ProcessoCargaInicialSerializer(process, context=self.context).data

    def validate_strsiglapatriarca(self, value):
        sigla = value.strip().upper()
        if not sigla:
            raise serializers.ValidationError("A sigla do patriarca é obrigatória.")

        existentes = Patriarca.objects.filter(strsiglapatriarca__iexact=sigla)
        if self.instance is not None:
            existentes = existentes.exclude(pk=self.instance.pk)
        if existentes.exists():
            raise serializers.ValidationError(
                "Já existe um patriarca cadastrado com esta sigla."
            )
        return sigla

    def validate_strnome(self, value):
        nome = value.strip()
        if not nome:
            raise serializers.ValidationError("O nome do patriarca é obrigatório.")
        return nome

    @transaction.atomic
    def create(self, validated_data):
        if "idstatusprogresso" not in validated_data:
            validated_data["idstatusprogresso"] = StatusProgresso.objects.get(pk=1)
        validated_data["datcriacao"] = timezone.now()
        actor = AuditActor.from_validated_data(validated_data)
        instance = super().create(validated_data)
        get_or_create_active_process(instance, actor)
        return instance

    @transaction.atomic
    def update(self, instance, validated_data):
        # Um formulário validado antes do DELETE não pode reativar o cadastro
        # ao salvar uma instância antiga cujo excluido_em ainda esteja nulo.
        try:
            instance = Patriarca.objects.select_for_update().get(pk=instance.pk, excluido_em__isnull=True)
        except Patriarca.DoesNotExist as exc:
            raise NotFound("O Patriarca não está mais disponível para edição.") from exc
        antes = retrato_cadastro_patriarca(instance)
        validated_data["datalteracao"] = timezone.now()
        try:
            # Savepoint permite reconhecer a corrida de UUID sem consultar
            # uma transação abortada nem esconder falhas SQL não relacionadas.
            with transaction.atomic():
                atualizado = super().update(instance, validated_data)
        except IntegrityError as exc:
            identificador = validated_data.get("idexternopatriarca")
            if (
                getattr(exc.__cause__, "sqlstate", None) == "23505"
                and identificador is not None
                and Patriarca.objects.exclude(pk=instance.pk).filter(idexternopatriarca=identificador).exists()
            ):
                raise serializers.ValidationError({
                    "idexternopatriarca": "Já existe um Patriarca com este identificador externo.",
                }) from exc
            raise
        registrar_alteracao_patriarca(
            atualizado, antes=antes,
            ator=AuditActor(validated_data.get("updated_by_id"), validated_data.get("updated_by_name", "")),
        )
        return atualizado
