"""Integração dos CRUDs auxiliares com a trilha de manutenção do domínio."""

from ..models import TokenEnvioCarga
from ..services.auditoria_manutencao import registrar_manutencao, resumir_manutencao
from ..services.workflow import AuditActor


class AuditoriaManutencaoMixin:
    """Usar com MutacaoAtomicaMixin antes dos hooks de persistência do DRF."""

    def get_queryset(self):
        consulta = super().get_queryset()
        if self.action in {"update", "partial_update", "destroy"}:
            # Evita joins anuláveis e OF com db_table qualificado por schema.
            # Os FK continuam disponíveis; a representação os consulta depois.
            consulta = consulta.select_related(None).select_for_update()
        return consulta

    def _auditar_manutencao(self, instancia, *, identificador, acao, antes, depois, token_alterado=False):
        usuario = self.request.user
        return registrar_manutencao(
            instancia, identificador=identificador, acao=acao, antes=antes, depois=depois,
            ator=AuditActor(usuario.pk, usuario.get_full_name().strip() or usuario.username),
            correlacao=self.request.headers.get("X-Correlation-ID"), token_alterado=token_alterado,
        )

    def perform_create(self, serializer):
        super().perform_create(serializer)
        instancia = serializer.instance
        self._auditar_manutencao(
            instancia, identificador=instancia.pk, acao="INCLUSAO", antes=None,
            depois=resumir_manutencao(instancia),
        )

    def perform_update(self, serializer):
        instancia = serializer.instance
        antes = resumir_manutencao(instancia)
        token_anterior = instancia.strtoken if isinstance(instancia, TokenEnvioCarga) else None
        super().perform_update(serializer)
        self._auditar_manutencao(
            instancia, identificador=instancia.pk, acao="ALTERACAO", antes=antes,
            depois=resumir_manutencao(instancia),
            token_alterado=isinstance(instancia, TokenEnvioCarga) and token_anterior != instancia.strtoken,
        )

    def perform_destroy(self, instance):
        identificador = instance.pk
        antes = resumir_manutencao(instance)
        filhos = (
            list(instance.detalhes.select_for_update().order_by("pk"))
            if isinstance(instance, TokenEnvioCarga) else []
        )
        super().perform_destroy(instance)
        for filho in filhos:
            self._auditar_manutencao(
                filho, identificador=filho.pk, acao="EXCLUSAO_CASCATA",
                antes=resumir_manutencao(filho), depois=None,
            )
        self._auditar_manutencao(instance, identificador=identificador, acao="EXCLUSAO", antes=antes, depois=None)
