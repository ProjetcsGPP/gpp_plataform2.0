"""API administrativa de Publicações Institucionais."""

# pylint: disable=too-many-lines

from uuid import UUID

from django.conf import settings
from django.db import transaction
from django.shortcuts import get_object_or_404
from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.filters import OrderingFilter, SearchFilter
from rest_framework.parsers import FormParser, MultiPartParser
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.pub_institucional.models import (ColetaEflow, ColetaMensalEdocs,
                                           ColetaPatriarcasEdocs,
                                           ConfiguracaoVisaoPublicacao,
                                           DefinicaoFluxoEflow,
                                           DivergenciaPatriarcaEdocs,
                                           EventoAuditoriaColetaMensalEdocs,
                                           EventoAuditoriaEflow,
                                           EventoAuditoriaMunicipioEdocs,
                                           EventoAuditoriaPatriarcaEdocs,
                                           EventoAuditoriaPreferenciaEflow,
                                           FonteBrutaColetaMensalEdocs,
                                           HistoricoPublicacao,
                                           ImplantacaoPatriarcaEdocs,
                                           MunicipioEdocs, PatriarcaEdocs,
                                           PerfilCalculoEflow, Publicacao,
                                           PublicoAlvoEflow,
                                           ResultadoCalculoEflow,
                                           ResultadoMensalOrganizacaoEdocs,
                                           ResultadoMensalPatriarcaEdocs,
                                           SituacaoColetaEflow,
                                           SituacaoColetaMensalEdocs,
                                           SituacaoColetaPatriarcas,
                                           SituacaoDivergenciaPatriarca,
                                           TipoComparacaoPatriarca,
                                           TipoEventoAuditoriaEflow,
                                           TipoEventoAuditoriaPatriarca)
from apps.pub_institucional.permissoes_iam import (
    CanPermissionPublicacoes, PermissaoPublicacoesNegada, pode_acao_adicional)
from apps.pub_institucional.serializadores import (
    SerializadorAlteracaoPreferenciaEflow,
    SerializadorAlteracaoSituacaoMunicipioEdocs, SerializadorArquivoEflow,
    SerializadorColetaEflow, SerializadorColetaMensalEdocs,
    SerializadorColetaPatriarcasEdocs, SerializadorConfiguracaoIbge,
    SerializadorConfiguracaoVisaoPublicacao,
    SerializadorCorrecaoMunicipioEdocs, SerializadorCriacaoMunicipioEdocs,
    SerializadorCriacaoPublicacao, SerializadorCriacaoSecaoPublicacao,
    SerializadorDecisaoDivergencia, SerializadorDefinicaoFluxoEflow,
    SerializadorDivergenciaPatriarcaEdocs, SerializadorEstadoIbge,
    SerializadorEventoAuditoriaColetaMensalEdocs,
    SerializadorEventoAuditoriaEflow,
    SerializadorEventoAuditoriaMunicipioEdocs,
    SerializadorEventoAuditoriaPatriarcaEdocs,
    SerializadorEventoAuditoriaPreferenciaEflow,
    SerializadorFonteBrutaColetaMensalEdocs, SerializadorHistoricoPublicacao,
    SerializadorImplantacaoPatriarcaEdocs,
    SerializadorInclusaoLotePatriarcas,
    SerializadorIndicadoresMunicipaisEdocs,
    SerializadorIndicadorMunicipioSemEdocs, SerializadorMunicipioEdocs,
    SerializadorMunicipioIbge, SerializadorOpcaoMunicipioIbge,
    SerializadorPatriarcaEdocs, SerializadorPreferenciaExibicaoEflow,
    SerializadorPublicacao, SerializadorRemocaoSecaoPublicacao,
    SerializadorResultadoCalculoEflow,
    SerializadorResultadoInclusaoLotePatriarcas,
    SerializadorResultadoMensalOrganizacaoEdocs,
    SerializadorResultadoMensalPatriarcaEdocs, SerializadorSelecaoColeta,
    SerializadorSolicitacaoColetaMensalEdocs,
    SerializadorSolicitacaoPublicacao,
    SerializadorTotaisHistoricosEdocs, SerializadorTotaisResultadoMensalEdocs,
    SerializadorTransicaoPublicacao)
from apps.pub_institucional.services.edocs_mensal import (
    ErroColetaMensalEdocs, obter_totais_historicos_edocs,
    obter_totais_resultados_mensais_edocs, reencaminhar_coleta_mensal_edocs,
    solicitar_coleta_mensal_edocs)
from apps.pub_institucional.services.auditoria_visoes import (
    fotografar_visao, registrar_evento_visao)
from apps.pub_institucional.services.eflow import (
    AtorAuditoriaEflow, ErroValidacaoEflow, alterar_preferencia_exibicao_eflow,
    importar_csv_eflow, obter_preferencia_exibicao_eflow)
from apps.pub_institucional.services.municipios_edocs import (
    ErroMunicipioEdocs, alterar_situacao_municipio_edocs,
    cadastrar_municipio_edocs, corrigir_cadastro_municipio_edocs)
from apps.pub_institucional.services.patriarcas_edocs import (
    AtorAuditoriaEdocs, ErroDecisaoPatriarcaEdocs,
    aplicar_decisao_divergencia_patriarca,
    definir_indicador_municipio_sem_edocs,
    definir_indicadores_municipais_patriarca, definir_selecao_coleta_patriarca,
    incluir_novos_patriarcas_coleta,
    sincronizar_patriarcas_edocs)
from apps.pub_institucional.services.publicacoes import (
    AtorAuditoriaPublicacao, ErroPublicacao, adicionar_secao, criar_publicacao,
    iniciar_substituicao, publicar_publicacao, reabrir_publicacao,
    recalcular_publicacao, remover_secao, revogar_publicacao)
from common.mixins import MixinRastreabilidadeObjeto, MutacaoAtomicaMixin
from common.services.ibge import (ErroIbge, listar_estados_ibge,
                                  listar_municipios_ibge)


class ConflitoCatalogoEdocs(APIException):
    """Indica que o estado canônico mudou ou impede a decisão solicitada."""

    status_code = status.HTTP_409_CONFLICT
    default_code = "conflito_catalogo_edocs"
    default_detail = "A operação conflita com o estado atual do catálogo."

    def __init__(self, detalhe=None):
        super().__init__(
            {
                "codigo": self.default_code,
                "detalhe": detalhe or self.default_detail,
            },
            code=self.default_code,
        )


class ConflitoMunicipioEdocs(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflito_municipio_edocs"

    def __init__(self, detalhe):
        super().__init__(
            {"codigo": self.default_code, "detalhe": detalhe},
            code=self.default_code,
        )


class ServicoIbgeIndisponivel(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_code = "servico_ibge_indisponivel"
    default_detail = "O serviço de localidades do IBGE está indisponível."


class ConflitoPublicacao(APIException):
    status_code = status.HTTP_409_CONFLICT
    default_code = "conflito_publicacao"

    def __init__(self, exc: ErroPublicacao):
        super().__init__(
            {"codigo": exc.codigo, "detalhe": str(exc)},
            code=exc.codigo,
        )


class MixinPermissaoPorAcao(MixinRastreabilidadeObjeto):
    """Compõe a guarda e a apresentação da API administrativa de Publicações."""

    permission_classes = [CanPermissionPublicacoes, IsAuthenticated]
    codigo_aplicacao_auditoria = "PUB_INSTITUCIONAL"
    mapa_permissoes: dict[str, str] = {}
    permissoes_apresentacao: tuple[str, ...] = ()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._permissoes_apresentacao = None

    def get_permissions(self):
        self.required_permission = self.mapa_permissoes.get(self.action)
        return [classe() for classe in self.permission_classes]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Inclusive leituras que inicializam uma preferência. Não consultar
        # IAM para montar ações depois de gravar/enfileirar a operação.
        if self.permissoes_apresentacao:
            self._obter_permissoes_apresentacao()

    def _obter_permissoes_apresentacao(self):
        # Composição específica de CanPermissionPublicacoes, sem novo
        # autorizador e sem cache compartilhado entre requisições/sessões.
        if self._permissoes_apresentacao is None:
            permissoes = set()
            for codigo in self.permissoes_apresentacao:
                if pode_acao_adicional(self.request, codigo):
                    permissoes.add(codigo)
                elif codigo == self.required_permission:
                    raise PermissaoPublicacoesNegada()
            self._permissoes_apresentacao = permissoes
        return self._permissoes_apresentacao

    def pode_apresentar_acao(self, codigo):
        return codigo in self._obter_permissoes_apresentacao()


def _ator_do_usuario(usuario):
    nome = usuario.get_full_name().strip() or usuario.get_username()
    return AtorAuditoriaEdocs(usuario_id=usuario.pk, nome=nome)


def _ator_eflow_do_usuario(usuario):
    nome = usuario.get_full_name().strip() or usuario.get_username()
    return AtorAuditoriaEflow(usuario_id=usuario.pk, nome=nome)


def _ator_publicacao_do_usuario(usuario):
    nome = usuario.get_full_name().strip() or usuario.get_username()
    return AtorAuditoriaPublicacao(usuario_id=usuario.pk, nome=nome)


def _parametro_booleano(request, nome):
    valor = request.query_params.get(nome)
    if valor is None:
        return None
    normalizado = valor.strip().lower()
    if normalizado in {"true", "1"}:
        return True
    if normalizado in {"false", "0"}:
        return False
    raise ValidationError({nome: "Use true, false, 1 ou 0."})


def _parametro_escolha(request, nome, permitidos):
    valor = request.query_params.get(nome)
    if valor is None:
        return None
    if valor not in permitidos:
        raise ValidationError({nome: "Valor não reconhecido."})
    return valor


def _parametro_uuid(request, nome):
    valor = request.query_params.get(nome)
    if valor is None:
        return None
    try:
        return UUID(valor)
    except (TypeError, ValueError, AttributeError) as exc:
        raise ValidationError({nome: "Informe um UUID válido."}) from exc


def _parametro_inteiro(request, nome):
    valor = request.query_params.get(nome)
    if valor is None:
        return None
    try:
        convertido = int(valor)
    except (TypeError, ValueError) as exc:
        raise ValidationError({nome: "Informe um número inteiro válido."}) from exc
    if convertido <= 0:
        raise ValidationError({nome: "Informe um número inteiro positivo."})
    return convertido


class VisaoIbgeBase(APIView):
    permission_classes = [CanPermissionPublicacoes, IsAuthenticated]
    required_permission = "view_municipioedocs"

    @staticmethod
    def _municipios(codigo_uf):
        try:
            return listar_municipios_ibge(codigo_uf)
        except ValueError as exc:
            raise ValidationError({"codigo_uf": str(exc)}) from exc
        except ErroIbge as exc:
            raise ServicoIbgeIndisponivel() from exc


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoConfiguracaoIbge(VisaoIbgeBase):
    @extend_schema(responses=SerializadorConfiguracaoIbge)
    def get(self, request):
        return Response({"codigo_uf_padrao": settings.IBGE_UF_PADRAO})


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEstadosIbge(VisaoIbgeBase):
    @extend_schema(responses=SerializadorEstadoIbge(many=True))
    def get(self, request):
        try:
            estados = listar_estados_ibge()
        except ErroIbge as exc:
            raise ServicoIbgeIndisponivel() from exc
        return Response(estados)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoMunicipiosIbge(VisaoIbgeBase):
    @extend_schema(responses=SerializadorMunicipioIbge(many=True))
    def get(self, request, codigo_uf):
        return Response(self._municipios(codigo_uf))


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoMunicipiosUfPadraoIbge(VisaoIbgeBase):
    @extend_schema(responses=SerializadorOpcaoMunicipioIbge(many=True))
    def get(self, request):
        cadastrados = set(
            MunicipioEdocs.objects.values_list("codigo_ibge", flat=True)
        )
        disponiveis = [
            {"nome": item["nome"], "codigo_ibge": item["id"]}
            for item in self._municipios(settings.IBGE_UF_PADRAO)
            if item["id"] not in cadastrados
        ]
        disponiveis.sort(
            key=lambda item: (item["nome"].casefold(), item["codigo_ibge"])
        )
        return Response(
            SerializadorOpcaoMunicipioIbge(disponiveis, many=True).data
        )


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoMunicipioEdocs(MixinPermissaoPorAcao, viewsets.ReadOnlyModelViewSet):
    """Cadastro municipal manual, independente da existência de patriarca."""

    queryset = MunicipioEdocs.objects.prefetch_related("vigencias_situacao")
    serializer_class = SerializadorMunicipioEdocs
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["nome", "codigo_ibge"]
    ordering_fields = ["nome", "codigo_ibge", "ativo", "atualizado_em"]
    ordering = ["nome", "codigo_ibge"]
    permissoes_apresentacao = ("change_municipioedocs", "alterar_situacao_municipio_edocs")
    mapa_permissoes = {
        "list": "view_municipioedocs",
        "retrieve": "view_municipioedocs",
        "create": "add_municipioedocs",
        "situacao": "alterar_situacao_municipio_edocs",
        "cadastro": "change_municipioedocs",
    }

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["patriarcas_por_codigo"] = {
            item.codigo_municipio: item
            for item in PatriarcaEdocs.objects.filter(
                codigo_municipio__isnull=False,
                ativo=True,
            ).select_related("implantacao_edocs_observada")
        }
        contexto["pode_corrigir_cadastro"] = self.pode_apresentar_acao("change_municipioedocs")
        contexto["pode_alterar"] = self.pode_apresentar_acao("alterar_situacao_municipio_edocs")
        return contexto

    @extend_schema(
        request=SerializadorCriacaoMunicipioEdocs,
        responses={201: SerializadorMunicipioEdocs},
    )
    def create(self, request):
        entrada = SerializadorCriacaoMunicipioEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            municipio = cadastrar_municipio_edocs(
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroMunicipioEdocs as exc:
            raise ConflitoMunicipioEdocs(str(exc)) from exc
        return Response(
            self.get_serializer(municipio).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=SerializadorAlteracaoSituacaoMunicipioEdocs,
        responses=SerializadorMunicipioEdocs,
    )
    @action(detail=True, methods=["patch"], url_path="situacao")
    def situacao(self, request, pk=None):
        municipio = self.get_object()
        entrada = SerializadorAlteracaoSituacaoMunicipioEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            municipio = alterar_situacao_municipio_edocs(
                municipio.pk,
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroMunicipioEdocs as exc:
            raise ConflitoMunicipioEdocs(str(exc)) from exc
        return Response(self.get_serializer(municipio).data)

    @extend_schema(
        request=SerializadorCorrecaoMunicipioEdocs,
        responses=SerializadorMunicipioEdocs,
    )
    @action(detail=True, methods=["patch"], url_path="cadastro")
    def cadastro(self, request, pk=None):
        municipio = self.get_object()
        entrada = SerializadorCorrecaoMunicipioEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            municipio = corrigir_cadastro_municipio_edocs(
                municipio.pk,
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroMunicipioEdocs as exc:
            raise ConflitoMunicipioEdocs(str(exc)) from exc
        return Response(self.get_serializer(municipio).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEventoAuditoriaMunicipioEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = EventoAuditoriaMunicipioEdocs.objects.select_related("municipio")
    serializer_class = SerializadorEventoAuditoriaMunicipioEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "tipo_evento", "municipio_id"]
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_eventoauditoriamunicipioedocs",
        "retrieve": "view_eventoauditoriamunicipioedocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        municipio_id = _parametro_inteiro(self.request, "municipio_id")
        if municipio_id is not None:
            consulta = consulta.filter(municipio_id=municipio_id)
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoPatriarcaEdocs(MixinPermissaoPorAcao, viewsets.ReadOnlyModelViewSet):
    """Consulta o catálogo e executa suas alterações manuais auditadas."""

    queryset = PatriarcaEdocs.objects.select_related("implantacao_edocs_observada")
    serializer_class = SerializadorPatriarcaEdocs
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["sigla", "nome", "id_externo", "codigo_municipio"]
    ordering_fields = [
        "nome",
        "sigla",
        "ativo",
        "coletar_detalhes",
        "codigo_municipio",
        "municipio_implantado",
        "municipio_em_implantacao",
        "municipio_manifestou_interesse",
        "municipio_implantado_sem_uso_edocs",
        "atualizado_em",
    ]
    ordering = ["nome", "id"]
    permissoes_apresentacao = (
        "selecionar_patriarcas_coleta",
        "alterar_indicador_municipio_sem_edocs",
        "alterar_indicadores_municipais_edocs",
    )
    mapa_permissoes = {
        "list": "view_patriarcaedocs",
        "retrieve": "view_patriarcaedocs",
        "selecao_coleta": "selecionar_patriarcas_coleta",
        "indicador_municipio_sem_edocs": (
            "alterar_indicador_municipio_sem_edocs"
        ),
        "indicadores_municipais": "alterar_indicadores_municipais_edocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        ativo = _parametro_booleano(self.request, "ativo")
        coletar = _parametro_booleano(self.request, "coletar_detalhes")
        sem_uso_edocs = _parametro_booleano(
            self.request,
            "municipio_implantado_sem_uso_edocs",
        )
        implantado = _parametro_booleano(self.request, "municipio_implantado")
        em_implantacao = _parametro_booleano(
            self.request,
            "municipio_em_implantacao",
        )
        manifestou_interesse = _parametro_booleano(
            self.request,
            "municipio_manifestou_interesse",
        )
        if ativo is not None:
            consulta = consulta.filter(ativo=ativo)
        if coletar is not None:
            consulta = consulta.filter(coletar_detalhes=coletar)
        if sem_uso_edocs is not None:
            consulta = consulta.filter(
                municipio_implantado_sem_uso_edocs=sem_uso_edocs
            )
        if implantado is not None:
            consulta = consulta.filter(municipio_implantado=implantado)
        if em_implantacao is not None:
            consulta = consulta.filter(
                municipio_em_implantacao=em_implantacao
            )
        if manifestou_interesse is not None:
            consulta = consulta.filter(
                municipio_manifestou_interesse=manifestou_interesse
            )
        return consulta

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["pode_selecionar"] = self.pode_apresentar_acao("selecionar_patriarcas_coleta")
        contexto["pode_alterar_indicador"] = self.pode_apresentar_acao("alterar_indicador_municipio_sem_edocs")
        contexto["pode_alterar_indicadores_municipais"] = self.pode_apresentar_acao(
            "alterar_indicadores_municipais_edocs"
        )
        return contexto

    @extend_schema(
        request=SerializadorSelecaoColeta,
        responses=SerializadorPatriarcaEdocs,
    )
    @action(detail=True, methods=["patch"], url_path="selecao-coleta")
    def selecao_coleta(self, request, pk=None):
        patriarca = self.get_object()
        entrada = SerializadorSelecaoColeta(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            patriarca = definir_selecao_coleta_patriarca(
                patriarca.pk,
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroDecisaoPatriarcaEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(self.get_serializer(patriarca).data)

    @extend_schema(
        request=SerializadorIndicadorMunicipioSemEdocs,
        responses=SerializadorPatriarcaEdocs,
    )
    @action(
        detail=True,
        methods=["patch"],
        url_path="indicador-municipio-sem-edocs",
    )
    def indicador_municipio_sem_edocs(self, request, pk=None):
        patriarca = self.get_object()
        entrada = SerializadorIndicadorMunicipioSemEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            patriarca = definir_indicador_municipio_sem_edocs(
                patriarca.pk,
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroDecisaoPatriarcaEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(self.get_serializer(patriarca).data)

    @extend_schema(
        request=SerializadorIndicadoresMunicipaisEdocs,
        responses=SerializadorPatriarcaEdocs,
    )
    @action(detail=True, methods=["patch"], url_path="indicadores-municipais")
    def indicadores_municipais(self, request, pk=None):
        patriarca = self.get_object()
        entrada = SerializadorIndicadoresMunicipaisEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = dict(entrada.validated_data)
        justificativa = dados.pop("justificativa")
        try:
            patriarca = definir_indicadores_municipais_patriarca(
                patriarca.pk,
                ator=_ator_do_usuario(request.user),
                justificativa=justificativa,
                **dados,
            )
        except ErroDecisaoPatriarcaEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(self.get_serializer(patriarca).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoColetaPatriarcasEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Lista execuções e permite solicitar uma nova comparação remota."""

    queryset = ColetaPatriarcasEdocs.objects.all()
    serializer_class = SerializadorColetaPatriarcasEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["iniciada_em", "concluida_em", "situacao"]
    ordering = ["-iniciada_em"]
    mapa_permissoes = {
        "list": "view_coletapatriarcasedocs",
        "retrieve": "view_coletapatriarcasedocs",
        "create": "solicitar_coleta_patriarcas_edocs",
        "incluir_novos": "revisar_patriarcas_edocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        situacao = _parametro_escolha(
            self.request,
            "situacao",
            SituacaoColetaPatriarcas.values,
        )
        return consulta.filter(situacao=situacao) if situacao else consulta

    @extend_schema(
        request=None,
        responses={status.HTTP_201_CREATED: SerializadorColetaPatriarcasEdocs},
    )
    def create(self, request, *args, **kwargs):
        coleta = sincronizar_patriarcas_edocs(ator=_ator_do_usuario(request.user))
        return Response(
            self.get_serializer(coleta).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=SerializadorInclusaoLotePatriarcas,
        responses=SerializadorResultadoInclusaoLotePatriarcas,
        auth=[{"publicacoesAuth": []}],
        description=(
            "Inclui todos os patriarcas novos pendentes desta coleta, mantendo "
            "justificativa e auditoria individual. Não aplica outras divergências."
        ),
    )
    @action(detail=True, methods=["post"], url_path="incluir-novos")
    def incluir_novos(self, request, pk=None):
        coleta = self.get_object()
        entrada = SerializadorInclusaoLotePatriarcas(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            divergencias = incluir_novos_patriarcas_coleta(
                coleta.pk, ator=_ator_do_usuario(request.user), **entrada.validated_data,
            )
        except ErroDecisaoPatriarcaEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(SerializadorResultadoInclusaoLotePatriarcas({
            "coleta_id": coleta.pk,
            "quantidade_incluidos": len(divergencias),
            "patriarcas_ids": [item.patriarca_id for item in divergencias],
            "divergencias_ids": [item.pk for item in divergencias],
        }).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoDivergenciaPatriarcaEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Consulta divergências e recebe uma decisão humana explícita."""

    queryset = DivergenciaPatriarcaEdocs.objects.select_related(
        "coleta", "patriarca"
    )
    serializer_class = SerializadorDivergenciaPatriarcaEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "situacao", "comparacao"]
    ordering = ["-criado_em", "-id"]
    permissoes_apresentacao = ("revisar_patriarcas_edocs",)
    mapa_permissoes = {
        "list": "view_divergenciapatriarcaedocs",
        "retrieve": "view_divergenciapatriarcaedocs",
        "decidir": "revisar_patriarcas_edocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        filtros = {
            "situacao": _parametro_escolha(
                self.request,
                "situacao",
                SituacaoDivergenciaPatriarca.values,
            ),
            "comparacao": _parametro_escolha(
                self.request,
                "comparacao",
                TipoComparacaoPatriarca.values,
            ),
            "coleta_id": _parametro_uuid(self.request, "coleta_id"),
            "patriarca_id": _parametro_inteiro(self.request, "patriarca_id"),
        }
        for campo, valor in filtros.items():
            if valor is not None:
                consulta = consulta.filter(**{campo: valor})
        return consulta

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["pode_revisar"] = self.pode_apresentar_acao("revisar_patriarcas_edocs")
        return contexto

    @extend_schema(
        request=SerializadorDecisaoDivergencia,
        responses=SerializadorDivergenciaPatriarcaEdocs,
    )
    @action(detail=True, methods=["post"])
    def decidir(self, request, pk=None):
        divergencia = self.get_object()
        entrada = SerializadorDecisaoDivergencia(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            divergencia = aplicar_decisao_divergencia_patriarca(
                divergencia.pk,
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroDecisaoPatriarcaEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(self.get_serializer(divergencia).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEventoAuditoriaPatriarcaEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Expõe, sem mutação, os fatos e decisões do catálogo."""

    queryset = EventoAuditoriaPatriarcaEdocs.objects.select_related(
        "coleta", "patriarca", "divergencia"
    )
    serializer_class = SerializadorEventoAuditoriaPatriarcaEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "tipo_evento"]
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_eventoauditoriapatriarcaedocs",
        "retrieve": "view_eventoauditoriapatriarcaedocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        filtros = {
            "tipo_evento": _parametro_escolha(
                self.request,
                "tipo_evento",
                TipoEventoAuditoriaPatriarca.values,
            ),
            "coleta_id": _parametro_uuid(self.request, "coleta_id"),
            "patriarca_id": _parametro_inteiro(self.request, "patriarca_id"),
            "divergencia_id": _parametro_inteiro(
                self.request,
                "divergencia_id",
            ),
        }
        for campo, valor in filtros.items():
            if valor is not None:
                consulta = consulta.filter(**{campo: valor})
        return consulta


class OrdenacaoColetaMensalEdocs(OrderingFilter):
    """Expande a competência lógica para ano e mês no banco de dados."""

    def filter_queryset(self, request, queryset, view):
        ordenacao = self.get_ordering(request, queryset, view)
        if not ordenacao:
            return queryset
        campos = []
        for campo in ordenacao:
            if campo.lstrip("-") == "competencia":
                prefixo = "-" if campo.startswith("-") else ""
                campos.extend(
                    (f"{prefixo}competencia__ano", f"{prefixo}competencia__mes")
                )
            else:
                campos.append(campo)
        return queryset.order_by(*campos)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoColetaMensalEdocs(MixinPermissaoPorAcao, viewsets.ReadOnlyModelViewSet):
    """Solicita e acompanha revisões mensais dos relatórios E-Docs."""

    queryset = ColetaMensalEdocs.objects.select_related("competencia")
    serializer_class = SerializadorColetaMensalEdocs
    filter_backends = [OrdenacaoColetaMensalEdocs]
    ordering_fields = [
        "competencia",
        "criado_em",
        "iniciada_em",
        "concluida_em",
        "revisao",
    ]
    ordering = ["-criado_em"]
    permissoes_apresentacao = ("solicitar_coleta_mensal_edocs",)
    mapa_permissoes = {
        "list": "view_coletamensaledocs",
        "retrieve": "view_coletamensaledocs",
        "create": "solicitar_coleta_mensal_edocs",
        "reencaminhar": "solicitar_coleta_mensal_edocs",
    }

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["pode_solicitar"] = self.pode_apresentar_acao("solicitar_coleta_mensal_edocs")
        return contexto

    def get_queryset(self):
        consulta = super().get_queryset()
        ano = _parametro_inteiro(self.request, "ano")
        mes = _parametro_inteiro(self.request, "mes")
        situacao = _parametro_escolha(
            self.request,
            "situacao",
            SituacaoColetaMensalEdocs.values,
        )
        if ano is not None:
            consulta = consulta.filter(competencia__ano=ano)
        if mes is not None:
            if mes > 12:
                raise ValidationError({"mes": "Informe um mês entre 1 e 12."})
            consulta = consulta.filter(competencia__mes=mes)
        if situacao is not None:
            consulta = consulta.filter(situacao=situacao)
        return consulta

    @extend_schema(
        request=SerializadorSolicitacaoColetaMensalEdocs,
        responses={status.HTTP_202_ACCEPTED: SerializadorColetaMensalEdocs},
        description=(
            "202 confirma a revisão persistida localmente, não o recebimento pela fila. "
            "Acompanhe o ID retornado; falha de despacho é registrada na auditoria."
        ),
    )
    @transaction.atomic
    def create(self, request, *args, **kwargs):
        entrada = SerializadorSolicitacaoColetaMensalEdocs(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            coleta = solicitar_coleta_mensal_edocs(
                ator=_ator_do_usuario(request.user),
                **entrada.validated_data,
            )
        except ErroColetaMensalEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(
            self.get_serializer(coleta).data,
            status=status.HTTP_202_ACCEPTED,
        )

    @extend_schema(
        request=None,
        responses={status.HTTP_202_ACCEPTED: SerializadorColetaMensalEdocs},
        description=(
            "Registra o reencaminhamento da mesma revisão solicitada. "
            "202 não confirma entrega ao broker nem início da execução."
        ),
    )
    @action(detail=True, methods=["post"])
    @transaction.atomic
    def reencaminhar(self, request, pk=None):
        coleta = self.get_object()
        try:
            coleta = reencaminhar_coleta_mensal_edocs(
                coleta.pk,
                ator=_ator_do_usuario(request.user),
            )
        except ErroColetaMensalEdocs as exc:
            raise ConflitoCatalogoEdocs(str(exc)) from exc
        return Response(
            self.get_serializer(coleta).data,
            status=status.HTTP_202_ACCEPTED,
        )


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoResultadoMensalPatriarcaEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = ResultadoMensalPatriarcaEdocs.objects.select_related(
        "coleta", "patriarca"
    )
    serializer_class = SerializadorResultadoMensalPatriarcaEdocs
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["sigla_patriarca", "nome_patriarca"]
    ordering_fields = ["nome_patriarca", "total_processos", "total_documentos"]
    ordering = ["nome_patriarca", "id"]
    mapa_permissoes = {
        "list": "view_resultadomensalpatriarcaedocs",
        "retrieve": "view_resultadomensalpatriarcaedocs",
        "totais": "view_resultadomensalpatriarcaedocs",
        "totais_historicos": "view_resultadomensalpatriarcaedocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        coleta_id = _parametro_uuid(self.request, "coleta_id")
        patriarca_id = _parametro_inteiro(self.request, "patriarca_id")
        if coleta_id is not None:
            consulta = consulta.filter(coleta_id=coleta_id)
        if patriarca_id is not None:
            consulta = consulta.filter(patriarca_id=patriarca_id)
        return consulta

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="coleta_id",
                type=OpenApiTypes.UUID,
                location=OpenApiParameter.QUERY,
                required=True,
                description="Revisão mensal cujos municípios serão somados.",
            )
        ],
        responses={status.HTTP_200_OK: SerializadorTotaisResultadoMensalEdocs},
    )
    @action(detail=False, methods=["get"])
    def totais(self, request):
        coleta_id = _parametro_uuid(request, "coleta_id")
        if coleta_id is None:
            raise ValidationError(
                {"coleta_id": "Informe a coleta mensal a ser consolidada."}
            )
        get_object_or_404(ColetaMensalEdocs, pk=coleta_id)
        totais = obter_totais_resultados_mensais_edocs(coleta_id)
        return Response(SerializadorTotaisResultadoMensalEdocs(totais).data)

    @extend_schema(
        parameters=[
            OpenApiParameter(
                name="ano",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Ano a consolidar; omitido soma todos os anos.",
            ),
            OpenApiParameter(
                name="patriarca_id",
                type=OpenApiTypes.INT,
                location=OpenApiParameter.QUERY,
                required=False,
                description="Município a consolidar; omitido soma todos.",
            ),
        ],
        responses={status.HTTP_200_OK: SerializadorTotaisHistoricosEdocs},
    )
    @action(detail=False, methods=["get"], url_path="totais-historicos")
    def totais_historicos(self, request):
        ano = _parametro_inteiro(request, "ano")
        if ano is not None and not 2000 <= ano <= 9999:
            raise ValidationError({"ano": "Informe um ano entre 2000 e 9999."})
        patriarca_id = _parametro_inteiro(request, "patriarca_id")
        if patriarca_id is not None:
            get_object_or_404(PatriarcaEdocs, pk=patriarca_id)
        totais = obter_totais_historicos_edocs(
            ano=ano,
            patriarca_id=patriarca_id,
        )
        return Response(SerializadorTotaisHistoricosEdocs(totais).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoResultadoMensalOrganizacaoEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = ResultadoMensalOrganizacaoEdocs.objects.select_related(
        "coleta", "patriarca"
    )
    serializer_class = SerializadorResultadoMensalOrganizacaoEdocs
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["nome_patriarca", "nome_organizacao"]
    ordering_fields = ["nome_organizacao", "total_processos", "total_documentos"]
    ordering = ["nome_patriarca", "nome_organizacao", "id"]
    mapa_permissoes = {
        "list": "view_resultadomensalorganizacaoedocs",
        "retrieve": "view_resultadomensalorganizacaoedocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        coleta_id = _parametro_uuid(self.request, "coleta_id")
        patriarca_id = _parametro_inteiro(self.request, "patriarca_id")
        if coleta_id is not None:
            consulta = consulta.filter(coleta_id=coleta_id)
        if patriarca_id is not None:
            consulta = consulta.filter(patriarca_id=patriarca_id)
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoFonteBrutaColetaMensalEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = FonteBrutaColetaMensalEdocs.objects.select_related(
        "coleta", "patriarca"
    )
    serializer_class = SerializadorFonteBrutaColetaMensalEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "codigo_fonte"]
    ordering = ["codigo_fonte", "id_patriarca_externo"]
    mapa_permissoes = {
        "list": "view_fontebrutacoletamensaledocs",
        "retrieve": "view_fontebrutacoletamensaledocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        coleta_id = _parametro_uuid(self.request, "coleta_id")
        return consulta.filter(coleta_id=coleta_id) if coleta_id else consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoImplantacaoPatriarcaEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = ImplantacaoPatriarcaEdocs.objects.select_related(
        "patriarca", "coleta_evidencia"
    )
    serializer_class = SerializadorImplantacaoPatriarcaEdocs
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["patriarca__sigla", "patriarca__nome"]
    ordering_fields = ["ano", "mes", "criado_em"]
    ordering = ["ano", "mes", "patriarca__nome"]
    mapa_permissoes = {
        "list": "view_implantacaopatriarcaedocs",
        "retrieve": "view_implantacaopatriarcaedocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        ano = _parametro_inteiro(self.request, "ano")
        mes = _parametro_inteiro(self.request, "mes")
        if ano:
            consulta = consulta.filter(ano=ano)
        if mes:
            consulta = consulta.filter(mes=mes)
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEventoAuditoriaColetaMensalEdocs(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = EventoAuditoriaColetaMensalEdocs.objects.select_related("coleta")
    serializer_class = SerializadorEventoAuditoriaColetaMensalEdocs
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "tipo_evento"]
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_eventoauditoriacoletamensaledocs",
        "retrieve": "view_eventoauditoriacoletamensaledocs",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        coleta_id = _parametro_uuid(self.request, "coleta_id")
        return consulta.filter(coleta_id=coleta_id) if coleta_id else consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoColetaEflow(MixinPermissaoPorAcao, viewsets.ReadOnlyModelViewSet):
    """Importa e consulta snapshots das definições disponíveis do E-Flow."""

    queryset = ColetaEflow.objects.prefetch_related("resultados_calculo")
    serializer_class = SerializadorColetaEflow
    parser_classes = [MultiPartParser, FormParser]
    filter_backends = [OrderingFilter]
    ordering_fields = ["iniciada_em", "concluida_em", "situacao"]
    ordering = ["-iniciada_em"]
    mapa_permissoes = {
        "list": "view_coletaeflow",
        "retrieve": "view_coletaeflow",
        "create": "importar_coleta_eflow",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        situacao = _parametro_escolha(
            self.request,
            "situacao",
            SituacaoColetaEflow.values,
        )
        return consulta.filter(situacao=situacao) if situacao else consulta

    @extend_schema(
        request=SerializadorArquivoEflow,
        responses={status.HTTP_201_CREATED: SerializadorColetaEflow},
    )
    def create(self, request, *args, **kwargs):
        entrada = SerializadorArquivoEflow(data=request.data)
        entrada.is_valid(raise_exception=True)
        arquivo = entrada.validated_data["arquivo"]
        try:
            coleta = importar_csv_eflow(
                nome_arquivo=arquivo.name,
                conteudo=arquivo.read(),
                ano_vigencia_inicio=entrada.validated_data[
                    "ano_vigencia_inicio"
                ],
                mes_vigencia_inicio=entrada.validated_data[
                    "mes_vigencia_inicio"
                ],
                vigencia_retroativa=entrada.validated_data[
                    "vigencia_retroativa"
                ],
                ator=_ator_eflow_do_usuario(request.user),
            )
        except ErroValidacaoEflow as exc:
            raise ValidationError(
                {"arquivo": {"codigo": exc.codigo, "detalhe": str(exc)}}
            ) from exc
        return Response(
            self.get_serializer(coleta).data,
            status=status.HTTP_201_CREATED,
        )


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoDefinicaoFluxoEflow(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Consulta as linhas normalizadas de um snapshot E-Flow."""

    queryset = DefinicaoFluxoEflow.objects.select_related("coleta", "patriarca")
    serializer_class = SerializadorDefinicaoFluxoEflow
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["nome", "orgao", "setor", "patriarca__sigla"]
    ordering_fields = ["nome", "orgao", "setor", "publico_alvo"]
    ordering = ["nome", "id"]
    mapa_permissoes = {
        "list": "view_definicaofluxoeflow",
        "retrieve": "view_definicaofluxoeflow",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        filtros = {
            "coleta_id": _parametro_uuid(self.request, "coleta_id"),
            "patriarca_id": _parametro_inteiro(self.request, "patriarca_id"),
            "publico_alvo": _parametro_escolha(
                self.request,
                "publico_alvo",
                PublicoAlvoEflow.values,
            ),
        }
        for campo, valor in filtros.items():
            if valor is not None:
                consulta = consulta.filter(**{campo: valor})
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoResultadoCalculoEflow(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Consulta os dois resultados calculados de cada snapshot."""

    queryset = ResultadoCalculoEflow.objects.select_related("coleta")
    serializer_class = SerializadorResultadoCalculoEflow
    filter_backends = [OrderingFilter]
    ordering_fields = ["calculado_em", "perfil"]
    ordering = ["perfil"]
    mapa_permissoes = {
        "list": "view_resultadocalculoeflow",
        "retrieve": "view_resultadocalculoeflow",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        filtros = {
            "coleta_id": _parametro_uuid(self.request, "coleta_id"),
            "perfil": _parametro_escolha(
                self.request,
                "perfil",
                PerfilCalculoEflow.values,
            ),
        }
        for campo, valor in filtros.items():
            if valor is not None:
                consulta = consulta.filter(**{campo: valor})
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoPreferenciaExibicaoEflow(MixinPermissaoPorAcao, viewsets.ViewSet):
    """Consulta e altera apenas a preferência do usuário autenticado."""

    required_permission = None
    permissoes_apresentacao = ("alterar_preferencia_exibicao_eflow",)

    def get_permissions(self):
        self.required_permission = (
            "alterar_preferencia_exibicao_eflow"
            if self.request.method == "PATCH"
            else "view_preferenciaexibicaoeflow"
        )
        return [classe() for classe in self.permission_classes]

    def _contexto_serializador(self, request):
        return {
            "request": request,
            "pode_alterar": self.pode_apresentar_acao("alterar_preferencia_exibicao_eflow"),
        }

    @extend_schema(
        methods=["GET"],
        responses=SerializadorPreferenciaExibicaoEflow,
    )
    @extend_schema(
        methods=["PATCH"],
        request=SerializadorAlteracaoPreferenciaEflow,
        responses=SerializadorPreferenciaExibicaoEflow,
    )
    @action(detail=False, methods=["get", "patch"], url_path="minha")
    def minha(self, request):
        ator = _ator_eflow_do_usuario(request.user)
        if request.method == "PATCH":
            entrada = SerializadorAlteracaoPreferenciaEflow(data=request.data)
            entrada.is_valid(raise_exception=True)
            preferencia = alterar_preferencia_exibicao_eflow(
                request.user,
                ator=ator,
                **entrada.validated_data,
            )
        else:
            preferencia = obter_preferencia_exibicao_eflow(
                request.user,
                ator=ator,
            )
        saida = SerializadorPreferenciaExibicaoEflow(
            preferencia,
            context=self._contexto_serializador(request),
        )
        return Response(saida.data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEventoAuditoriaPreferenciaEflow(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Consulta a auditoria da preferência do próprio usuário."""

    queryset = EventoAuditoriaPreferenciaEflow.objects.none()
    serializer_class = SerializadorEventoAuditoriaPreferenciaEflow
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "tipo_evento"]
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_eventoauditoriapreferenciaeflow",
        "retrieve": "view_eventoauditoriapreferenciaeflow",
    }

    def get_queryset(self):
        return EventoAuditoriaPreferenciaEflow.objects.filter(
            preferencia__usuario_id=self.request.user.pk
        ).select_related("preferencia")


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoEventoAuditoriaEflow(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    """Consulta os eventos imutáveis das importações E-Flow."""

    queryset = EventoAuditoriaEflow.objects.select_related("coleta")
    serializer_class = SerializadorEventoAuditoriaEflow
    filter_backends = [OrderingFilter]
    ordering_fields = ["criado_em", "tipo_evento"]
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_eventoauditoriaeflow",
        "retrieve": "view_eventoauditoriaeflow",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        filtros = {
            "coleta_id": _parametro_uuid(self.request, "coleta_id"),
            "tipo_evento": _parametro_escolha(
                self.request,
                "tipo_evento",
                TipoEventoAuditoriaEflow.values,
            ),
        }
        for campo, valor in filtros.items():
            if valor is not None:
                consulta = consulta.filter(**{campo: valor})
        return consulta


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoConfiguracaoVisaoPublicacao(
    MixinPermissaoPorAcao,
    MutacaoAtomicaMixin,
    viewsets.ModelViewSet,
):
    """Mantém filtros editoriais reutilizáveis e versionados."""

    queryset = ConfiguracaoVisaoPublicacao.objects.prefetch_related("patriarcas")
    serializer_class = SerializadorConfiguracaoVisaoPublicacao
    http_method_names = ["get", "post", "patch", "head", "options"]
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["codigo", "nome", "descricao"]
    ordering_fields = ["nome", "codigo", "fonte", "ativa"]
    ordering = ["nome"]
    mapa_permissoes = {
        "list": "view_configuracaovisaopublicacao",
        "retrieve": "view_configuracaovisaopublicacao",
        "create": "configurar_visao_publicacao",
        "partial_update": "configurar_visao_publicacao",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        if self.action == "partial_update":
            # O mixin mantém o lock desde a leitura, antes da validação do
            # escopo/seleção, até compor a resposta. Ler apenas em perform_update
            # permitiria validar e salvar uma instância obsoleta entre gestores.
            consulta = consulta.select_for_update()
        return consulta

    def _auditoria(self):
        ator = _ator_publicacao_do_usuario(self.request.user)
        return {
            "criado_por_id": ator.usuario_id,
            "criado_por_nome": ator.nome,
            "atualizado_por_id": ator.usuario_id,
            "atualizado_por_nome": ator.nome,
        }

    @transaction.atomic
    def perform_create(self, serializer):
        objeto = serializer.save(**self._auditoria())
        objeto.selecoes_patriarcas.update(**self._auditoria())
        registrar_evento_visao(
            configuracao=objeto, antes=None, ator=_ator_publicacao_do_usuario(self.request.user),
            correlacao=self.request.headers.get("X-Correlation-ID"),
        )

    @transaction.atomic
    def perform_update(self, serializer):
        objeto = serializer.instance
        if not objeto.ativa and "ativa" not in serializer.validated_data:
            raise ValidationError({"ativa": "A visão inativa não pode ser alterada."})
        antes = fotografar_visao(objeto)
        selecoes_anteriores = list(objeto.selecoes_patriarcas.values_list("pk", flat=True))
        auditoria = self._auditoria()
        auditoria.pop("criado_por_id")
        auditoria.pop("criado_por_nome")
        objeto = serializer.save(versao=objeto.versao + 1, **auditoria)
        # Vínculos retidos preservam seu criador, inclusive em registros legados.
        objeto.selecoes_patriarcas.exclude(pk__in=selecoes_anteriores).update(
            **self._auditoria(),
        )
        objeto.selecoes_patriarcas.filter(pk__in=selecoes_anteriores).update(
            atualizado_em=objeto.atualizado_em, **auditoria,
        )
        registrar_evento_visao(
            configuracao=objeto, antes=antes, ator=_ator_publicacao_do_usuario(self.request.user),
            correlacao=self.request.headers.get("X-Correlation-ID"),
        )


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoPublicacao(MixinPermissaoPorAcao, viewsets.ReadOnlyModelViewSet):
    """Cria candidatos e executa transições editoriais explícitas."""

    queryset = Publicacao.objects.prefetch_related("secoes", "historico", "versoes_substitutas")
    serializer_class = SerializadorPublicacao
    filter_backends = [SearchFilter, OrderingFilter]
    search_fields = ["titulo", "hash_conteudo"]
    ordering_fields = [
        "ano_referencia",
        "mes_referencia",
        "situacao",
        "publicada_em",
        "criado_em",
    ]
    ordering = ["-ano_referencia", "-mes_referencia", "-versao"]
    mapa_permissoes = {
        "list": "view_publicacao",
        "retrieve": "view_publicacao",
        "create": "add_publicacao",
        "adicionar_secao": "change_publicacao",
        "recalcular": "calcular_publicacao",
        "reabrir": "change_publicacao",
        "remover_secao": "change_publicacao",
        "previa": "visualizar_previa_publicacao",
        "publicar": "publicar_publicacao",
        "substituir": "substituir_publicacao",
        "revogar": "revogar_publicacao",
    }

    permissoes_apresentacao = (
        "calcular_publicacao",
        "change_publicacao",
        "publicar_publicacao",
        "substituir_publicacao",
        "revogar_publicacao",
        "visualizar_previa_publicacao",
    )

    def get_queryset(self):
        consulta = super().get_queryset()
        ano = _parametro_inteiro(self.request, "ano_referencia")
        mes = _parametro_inteiro(self.request, "mes_referencia")
        situacao = self.request.query_params.get("situacao")
        if ano:
            consulta = consulta.filter(ano_referencia=ano)
        if mes:
            consulta = consulta.filter(mes_referencia=mes)
        if situacao:
            consulta = consulta.filter(situacao=situacao)
        return consulta

    def get_serializer_context(self):
        contexto = super().get_serializer_context()
        contexto["permissoes_acoes"] = self._obter_permissoes_apresentacao()
        return contexto

    @extend_schema(
        request=SerializadorCriacaoPublicacao,
        responses={status.HTTP_201_CREATED: SerializadorPublicacao},
    )
    def create(self, request):
        entrada = SerializadorCriacaoPublicacao(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            publicacao = criar_publicacao(
                titulo=entrada.validated_data["titulo"],
                ano=entrada.validated_data["ano_referencia"],
                mes=entrada.validated_data["mes_referencia"],
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(
            self.get_serializer(publicacao).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=SerializadorCriacaoSecaoPublicacao,
        responses=SerializadorPublicacao,
    )
    @action(detail=True, methods=["post"], url_path="secoes")
    def adicionar_secao(self, request, pk=None):
        entrada = SerializadorCriacaoSecaoPublicacao(data=request.data)
        entrada.is_valid(raise_exception=True)
        publicacao = self.get_object()
        configuracao = get_object_or_404(
            ConfiguracaoVisaoPublicacao,
            pk=entrada.validated_data["configuracao_visao_id"],
        )
        try:
            adicionar_secao(
                publicacao=publicacao,
                configuracao=configuracao,
                titulo=entrada.validated_data["titulo"],
                ordem=entrada.validated_data["ordem"],
                coleta_id=entrada.validated_data.get("coleta_id"),
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        publicacao.refresh_from_db()
        return Response(self.get_serializer(publicacao).data)

    @extend_schema(
        request=None,
        responses={
            status.HTTP_200_OK: SerializadorPublicacao,
            status.HTTP_409_CONFLICT: OpenApiResponse(
                response={
                    "type": "object",
                    "required": ["success", "status_code", "errors"],
                    "properties": {
                        "success": {"type": "boolean", "enum": [False]},
                        "status_code": {"type": "integer", "enum": [409]},
                        "errors": {
                            "type": "object", "required": ["codigo", "detalhe"],
                            "properties": {
                                "codigo": {"type": "string"}, "detalhe": {"type": "string"},
                            },
                        },
                    },
                },
                description=(
                    "Conflito editorial, incluindo FONTE_VISAO_DIVERGENTE. "
                    "O estado anterior é preservado; não repetir automaticamente."
                ),
            ),
        },
    )
    @action(detail=True, methods=["post"])
    def recalcular(self, request, pk=None):
        try:
            publicacao = recalcular_publicacao(
                self.get_object(),
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except (ErroPublicacao, ErroValidacaoEflow) as exc:
            if isinstance(exc, ErroPublicacao):
                raise ConflitoPublicacao(exc) from exc
            raise ValidationError(
                {"codigo": exc.codigo, "detalhe": str(exc)}
            ) from exc
        return Response(self.get_serializer(publicacao).data)

    @extend_schema(request=None, responses=SerializadorPublicacao)
    @action(detail=True, methods=["post"])
    def reabrir(self, request, pk=None):
        try:
            publicacao = reabrir_publicacao(
                self.get_object(),
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(self.get_serializer(publicacao).data)

    @extend_schema(
        request=SerializadorRemocaoSecaoPublicacao,
        responses=SerializadorPublicacao,
    )
    @action(detail=True, methods=["post"], url_path="remover-secao")
    def remover_secao(self, request, pk=None):
        entrada = SerializadorRemocaoSecaoPublicacao(data=request.data)
        entrada.is_valid(raise_exception=True)
        try:
            publicacao = remover_secao(
                self.get_object(),
                secao_id=entrada.validated_data["secao_id"],
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(self.get_serializer(publicacao).data)

    @extend_schema(responses=SerializadorPublicacao)
    @action(detail=True, methods=["get"])
    def previa(self, request, pk=None):
        resposta = Response(self.get_serializer(self.get_object()).data)
        resposta["Cache-Control"] = "private, no-store"
        return resposta

    def _transicao(self, request):
        entrada = SerializadorTransicaoPublicacao(data=request.data)
        entrada.is_valid(raise_exception=True)
        return entrada.validated_data

    @extend_schema(
        request=SerializadorSolicitacaoPublicacao,
        responses=SerializadorPublicacao,
    )
    @action(detail=True, methods=["post"])
    def publicar(self, request, pk=None):
        entrada = SerializadorSolicitacaoPublicacao(data=request.data)
        entrada.is_valid(raise_exception=True)
        dados = entrada.validated_data
        try:
            publicacao = publicar_publicacao(
                self.get_object(),
                justificativa=dados["justificativa"],
                versao_registro=dados["versao_registro"],
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(self.get_serializer(publicacao).data)

    @extend_schema(request=None, responses=SerializadorPublicacao)
    @action(detail=True, methods=["post"])
    def substituir(self, request, pk=None):
        try:
            publicacao = iniciar_substituicao(
                self.get_object(),
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(
            self.get_serializer(publicacao).data,
            status=status.HTTP_201_CREATED,
        )

    @extend_schema(
        request=SerializadorTransicaoPublicacao,
        responses=SerializadorPublicacao,
    )
    @action(detail=True, methods=["post"])
    def revogar(self, request, pk=None):
        dados = self._transicao(request)
        try:
            publicacao = revogar_publicacao(
                self.get_object(),
                justificativa=dados["justificativa"],
                ator=_ator_publicacao_do_usuario(request.user),
            )
        except ErroPublicacao as exc:
            raise ConflitoPublicacao(exc) from exc
        return Response(self.get_serializer(publicacao).data)


@extend_schema(tags=["7 - Publicações Institucionais"])
class VisaoHistoricoPublicacao(
    MixinPermissaoPorAcao,
    viewsets.ReadOnlyModelViewSet,
):
    queryset = HistoricoPublicacao.objects.select_related("publicacao")
    serializer_class = SerializadorHistoricoPublicacao
    ordering = ["-criado_em", "-id"]
    mapa_permissoes = {
        "list": "view_historicopublicacao",
        "retrieve": "view_historicopublicacao",
    }

    def get_queryset(self):
        consulta = super().get_queryset()
        publicacao_id = _parametro_uuid(self.request, "publicacao_id")
        return (
            consulta.filter(publicacao_id=publicacao_id)
            if publicacao_id
            else consulta
        )
