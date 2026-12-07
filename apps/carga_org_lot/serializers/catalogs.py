"""Serializers das tabelas de domínio."""

from rest_framework import serializers

from ..models import StatusCarga, StatusProgresso, TipoCarga


class CatalogoCargaSerializer(serializers.ModelSerializer):
    """A chave de catálogo é informada na criação, não reendereçada na edição."""

    def validate(self, attrs):
        attrs = super().validate(attrs)
        campo = self.Meta.model._meta.pk.name
        if self.instance is not None and attrs.get(campo, self.instance.pk) != self.instance.pk:
            raise serializers.ValidationError({campo: "O identificador do registro não pode ser alterado."})
        return attrs


class StatusCargaSerializer(CatalogoCargaSerializer):
    class Meta:
        model = StatusCarga
        fields = ["idstatuscarga", "strdescricao", "flgsucesso"]


class StatusProgressoSerializer(CatalogoCargaSerializer):
    class Meta:
        model = StatusProgresso
        fields = ["idstatusprogresso", "strdescricao"]


class TipoCargaSerializer(CatalogoCargaSerializer):
    class Meta:
        model = TipoCarga
        fields = ["idtipocarga", "strdescricao"]
