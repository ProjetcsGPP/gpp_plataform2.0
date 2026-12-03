"""Cadastro municipal e compatibilidade de patriarcas: efeitos, IAM e auditoria."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection
from django.urls import resolve
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ColetaMensalEdocs, CompetenciaEdocs, EventoAuditoriaImplantacaoEdocs,
    EventoAuditoriaMunicipioEdocs, EventoAuditoriaPatriarcaEdocs, ImplantacaoPatriarcaEdocs,
    MunicipioEdocs, PatriarcaEdocs, ResultadoMensalPatriarcaEdocs, VigenciaSituacaoMunicipioEdocs,
)
from apps.pub_institucional.services import implantacao_edocs
from apps.pub_institucional.services import municipios_edocs as municipal
from apps.pub_institucional.services import patriarcas_edocs as catalogo
from apps.pub_institucional.visoes import VisaoMunicipioEdocs, VisaoPatriarcaEdocs
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida

pytestmark = pytest.mark.django_db
ATOR = municipal.AtorAuditoriaMunicipioEdocs(700002, "Criador")
DECISAO = {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}
ACOES = (
    ("create", "municipios-edocs", "post", "", "add_municipioedocs", "MUNICIPIO_CADASTRADO"),
    ("situacao", "municipios-edocs", "patch", "situacao", "alterar_situacao_municipio_edocs", "SITUACAO_ALTERADA"),
    ("cadastro", "municipios-edocs", "patch", "cadastro", "change_municipioedocs", "CADASTRO_CORRIGIDO"),
    ("selecao_coleta", "patriarcas", "patch", "selecao-coleta",
     "selecionar_patriarcas_coleta", "SELECAO_COLETA_ALTERADA"),
    ("indicador_municipio_sem_edocs", "patriarcas", "patch", "indicador-municipio-sem-edocs",
     "alterar_indicador_municipio_sem_edocs", "INDICADOR_SEM_EDOCS_ALTERADO"),
    ("indicadores_municipais", "patriarcas", "patch", "indicadores-municipais",
     "alterar_indicadores_municipais_edocs", "INDICADORES_MUNICIPAIS_ALTERADOS"),
)


@pytest.fixture
def registros():
    municipio = municipal.cadastrar_municipio_edocs(
        codigo_ibge=3200102, nome="Cadastro original", situacao="MANIFESTOU_INTERESSE",
        ano_inicio=2024, mes_inicio=1, justificativa="Cadastro conferido.", ator=ATOR,
    )
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), sigla="PM", nome="Patriarca original", tipo_agente=5,
        descricao_tipo_agente="Organizacao", criado_por_id=ATOR.usuario_id,
        criado_por_nome=ATOR.nome, atualizado_por_id=ATOR.usuario_id, atualizado_por_nome=ATOR.nome,
    )
    return municipio, patriarca


def _entrada(acao, registros):
    municipio, patriarca = registros
    dados = {"justificativa": " Comentário do gestor. ", "criado_por_id": 999, "atualizado_por_id": 999}
    objeto = municipio
    if acao == "create":
        objeto = None
        dados.update(codigo_ibge=3200201, nome="Novo município", situacao="EM_IMPLANTACAO",
                     ano_inicio=2024, mes_inicio=1)
    elif acao == "situacao":
        dados.update(situacao="EM_IMPLANTACAO", ano_inicio=2025, mes_inicio=1, versao=municipio.versao)
    elif acao == "cadastro":
        dados.update(codigo_ibge=3200102, nome="Nome corrigido", versao=municipio.versao)
    else:
        objeto = patriarca
        if acao == "selecao_coleta":
            dados.update(coletar_detalhes=True)
        elif acao == "indicador_municipio_sem_edocs":
            dados.update(municipio_implantado_sem_uso_edocs=True, ano_inicio=2024, mes_inicio=6)
        else:
            dados.update(codigo_municipio=3201100, municipio_em_implantacao=True)
    return objeto, dados


def _executar(settings, caso, objeto, dados, *, falha=None):
    acao, recurso, metodo, slug, permissao, _evento = caso
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = f"/api/pub-institucional/{recurso}/"
    if objeto is not None:
        caminho += f"{objeto.pk}/{slug}/"
    visao = VisaoMunicipioEdocs if recurso == "municipios-edocs" else VisaoPatriarcaEdocs
    assert resolve(caminho).func.cls is visao
    requisicao = getattr(APIRequestFactory(), metodo)(caminho, dados, format="json")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", return_value=DECISAO, side_effect=falha,
    ) as decidir:
        resposta = visao.as_view({metodo: acao})(requisicao, **({"pk": objeto.pk} if objeto else {}))
    assert decidir.call_args_list[0].kwargs["permissao"] == permissao
    return resposta


def _estado():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        MunicipioEdocs, VigenciaSituacaoMunicipioEdocs, EventoAuditoriaMunicipioEdocs,
        PatriarcaEdocs, EventoAuditoriaPatriarcaEdocs,
        ImplantacaoPatriarcaEdocs, EventoAuditoriaImplantacaoEdocs,
    )]


@pytest.mark.parametrize("caso", ACOES)
def test_mutacao_preserva_criador_e_audita_ator_comentario_e_objeto(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados)
    assert resposta.status_code == (201 if caso[0] == "create" else 200), resposta.data
    modelo = MunicipioEdocs if caso[1] == "municipios-edocs" else PatriarcaEdocs
    alterado = modelo.objects.get(pk=resposta.data["id"])
    assert alterado.criado_por_id == (700001 if caso[0] == "create" else ATOR.usuario_id)
    assert alterado.atualizado_por_id == 700001
    assert alterado.versao == (1 if caso[0] == "create" else 2)
    evento = alterado.eventos_auditoria.get(tipo_evento=caso[5])
    assert evento.criado_por_id == 700001
    assert evento.criado_por_nome == "Gestor IAM"
    assert evento.metadados["justificativa"] == "Comentário do gestor."
    if caso[1] == "municipios-edocs":
        assert list(PatriarcaEdocs.objects.order_by("pk").values()) == anterior[3]
        assert resposta.data["patriarca_edocs"] is None
    else:
        assert alterado.id_externo == registros[1].id_externo


@pytest.mark.parametrize("caso", ACOES)
@pytest.mark.parametrize("sql", [False, True])
def test_falha_apos_auditoria_desfaz_cadastro_vigencias_e_eventos(
    settings, registros, caso, sql, django_capture_on_commit_callbacks,
):
    objeto, dados = _entrada(caso[0], registros)
    anterior = _estado()
    modulo = municipal if caso[1] == "municipios-edocs" else catalogo
    nome = "_evento" if modulo is municipal else "_criar_evento"
    original = getattr(modulo, nome)

    def registrar_e_falhar(*args, **kwargs):
        original(*args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica depois da auditoria")

    with patch.object(modulo, nome, side_effect=registrar_e_falhar):
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            with pytest.raises((RuntimeError, DatabaseError)):
                _executar(settings, caso, objeto, dados)
        assert callbacks == []
    assert _estado() == anterior


@pytest.mark.parametrize("caso", ACOES)
@pytest.mark.parametrize("falha,status", [(SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503)])
def test_negativa_inicial_nao_grava_nem_gera_sucesso(settings, registros, caso, falha, status):
    objeto, dados = _entrada(caso[0], registros)
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados, falha=falha())
    assert resposta.status_code == status, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("caso", ACOES)
def test_acao_autorizada_nao_exige_permissoes_auxiliares(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)

    def decidir(**kwargs):
        if kwargs["permissao"] != caso[4]:
            raise PermissaoIAMNegada()
        return DECISAO

    resposta = _executar(settings, caso, objeto, dados, falha=decidir)
    assert resposta.status_code == (201 if caso[0] == "create" else 200), resposta.data


@pytest.mark.parametrize("caso", ACOES)
def test_iam_cai_na_projecao_sem_gravar(settings, registros, caso, django_capture_on_commit_callbacks):
    objeto, dados = _entrada(caso[0], registros)
    anterior = _estado()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        resposta = _executar(settings, caso, objeto, dados, falha=[DECISAO, IAMIndisponivel()])
    assert resposta.status_code == 503, resposta.data
    assert callbacks == []
    assert _estado() == anterior


@pytest.mark.parametrize("caso", [ACOES[1], *ACOES[3:]])
def test_negativa_da_propria_acao_na_projecao_nao_e_so_ocultacao(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)
    anterior = _estado()
    consultas = []

    def decidir(**kwargs):
        if kwargs["permissao"] == caso[4]:
            consultas.append(True)
            if len(consultas) == 2:
                raise PermissaoIAMNegada()
        return DECISAO

    resposta = _executar(settings, caso, objeto, dados, falha=decidir)
    assert resposta.status_code == 403, resposta.data
    assert len(consultas) == 2
    assert _estado() == anterior


@pytest.mark.parametrize("caso", ACOES)
def test_comentario_vazio_retorna_400_sem_gravar(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)
    dados["justificativa"] = " "
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("caso", ACOES[1:])
def test_objeto_inexistente_retorna_404_sem_gravar(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)
    objeto.pk = 999999999
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados)
    assert resposta.status_code == 404, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("caso", ACOES[1:3])
def test_versao_antiga_retorna_conflito_sem_gravar(settings, registros, caso):
    objeto, dados = _entrada(caso[0], registros)
    municipal.corrigir_cadastro_municipio_edocs(
        objeto.pk, codigo_ibge=objeto.codigo_ibge, nome="Outra edição", versao=objeto.versao,
        justificativa="Atualização concorrente.", ator=ATOR,
    )
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao", ["create", "cadastro"])
def test_codigo_ibge_duplicado_retorna_409_sem_evento_falso(settings, registros, acao):
    caso = ACOES[0] if acao == "create" else ACOES[2]
    objeto, dados = _entrada(acao, registros)
    if acao == "create":
        dados["codigo_ibge"] = registros[0].codigo_ibge
    else:
        MunicipioEdocs.objects.create(codigo_ibge=3200201, nome="Outro cadastro")
        dados["codigo_ibge"] = 3200201
    anterior = _estado()
    resposta = _executar(settings, caso, objeto, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("ano,mes", [(2023, 12), (2024, 13), (2024, 0)])
def test_competencia_invalida_nao_altera_historico(settings, registros, ano, mes):
    objeto, dados = _entrada("situacao", registros)
    dados.update(ano_inicio=ano, mes_inicio=mes)
    anterior = _estado()
    resposta = _executar(settings, ACOES[1], objeto, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


def test_nao_sobrepoe_vigencia_na_mesma_competencia(settings, registros):
    objeto, dados = _entrada("situacao", registros)
    dados.update(ano_inicio=2024, mes_inicio=1)
    anterior = _estado()
    resposta = _executar(settings, ACOES[1], objeto, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


def test_fechamento_da_vigencia_preserva_criador_e_atualiza_autor(settings, registros):
    objeto, dados = _entrada("situacao", registros)
    resposta = _executar(settings, ACOES[1], objeto, dados)
    assert resposta.status_code == 200, resposta.data
    fechada, aberta = objeto.vigencias_situacao.order_by("ano_inicio", "mes_inicio")
    assert (fechada.ano_fim, fechada.mes_fim) == (2024, 12)
    assert fechada.criado_por_id == ATOR.usuario_id
    assert fechada.atualizado_por_id == aberta.criado_por_id == 700001


def _evidencia_api(registros):
    municipio, patriarca = registros
    patriarca.codigo_municipio = municipio.codigo_ibge
    patriarca.save()
    competencia = CompetenciaEdocs.objects.create(ano=2024, mes=6)
    coleta = ColetaMensalEdocs.objects.create(
        competencia=competencia, revisao=1, ambiente="PRD", situacao="SUCESSO",
    )
    resultado = ResultadoMensalPatriarcaEdocs.objects.create(
        coleta=coleta, patriarca=patriarca, codigo_municipio=municipio.codigo_ibge,
        id_patriarca_externo=patriarca.id_externo, nome_patriarca=patriarca.nome,
        sigla_patriarca=patriarca.sigla, total_paginas=1,
    )
    return coleta, resultado


def test_fechamento_por_evidencia_api_atualiza_autoria_sem_acao_humana(registros):
    coleta, resultado = _evidencia_api(registros)
    ator = catalogo.AtorAuditoriaEdocs(700001, "Coletor da API")
    implantacao_edocs.registrar_implantacoes_observadas(coleta, [resultado], ator=ator)
    vigencia = registros[0].vigencias_situacao.get()
    assert (vigencia.ano_fim, vigencia.mes_fim) == (2024, 5)
    assert vigencia.criado_por_id == ATOR.usuario_id
    assert (vigencia.atualizado_por_id, vigencia.atualizado_por_nome) == (ator.usuario_id, ator.nome)
    evento = registros[0].eventos_auditoria.get(tipo_evento="IMPLANTACAO_COM_USO_OBSERVADA")
    assert evento.criado_por_id == ator.usuario_id
    assert evento.metadados["origem"] == "API_OFICIAL_EDOCS"
    anterior = _estado()
    assert implantacao_edocs.registrar_implantacoes_observadas(coleta, [resultado], ator=ator) == []
    assert _estado() == anterior


@pytest.mark.parametrize("sql", [False, True])
def test_falha_auditoria_da_implantacao_desfaz_fechamento_e_primeira_evidencia(registros, sql):
    coleta, resultado = _evidencia_api(registros)
    anterior = _estado()
    original = EventoAuditoriaMunicipioEdocs.objects.create

    def registrar_e_falhar(**kwargs):
        original(**kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica na implantacao")

    with patch.object(EventoAuditoriaMunicipioEdocs.objects, "create", side_effect=registrar_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            implantacao_edocs.registrar_implantacoes_observadas(
                coleta, [resultado], ator=catalogo.AtorAuditoriaEdocs(700001, "Coletor"),
            )
    assert _estado() == anterior


@pytest.mark.parametrize("permissoes,esperadas", [
    ({"change_municipioedocs"}, ["corrigir_cadastro"]),
    ({"alterar_situacao_municipio_edocs"}, ["alterar_situacao"]),
    ({"change_municipioedocs", "alterar_situacao_municipio_edocs"}, ["corrigir_cadastro", "alterar_situacao"]),
    (set(), []),
])
def test_acoes_municipais_usam_as_permissoes_dos_respectivos_endpoints(settings, registros, permissoes, esperadas):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    request = APIRequestFactory().get(f"/api/pub-institucional/municipios-edocs/{registros[0].pk}/")
    request.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"

    def decidir(**kwargs):
        if kwargs["permissao"] != "view_municipioedocs" and kwargs["permissao"] not in permissoes:
            raise PermissaoIAMNegada()
        return DECISAO

    with patch("apps.pub_institucional.permissoes_iam.decidir_acesso_remoto", side_effect=decidir):
        resposta = VisaoMunicipioEdocs.as_view({"get": "retrieve"})(request, pk=registros[0].pk)
    assert resposta.status_code == 200, resposta.data
    assert resposta.data["acoes_disponiveis"] == esperadas


@pytest.mark.parametrize("caso", ACOES[3:])
def test_repetir_mesma_decisao_legada_nao_duplica_versao_evento_ou_callback(
    settings, registros, caso, django_capture_on_commit_callbacks,
):
    objeto, dados = _entrada(caso[0], registros)
    with django_capture_on_commit_callbacks(execute=True):
        assert _executar(settings, caso, objeto, dados).status_code == 200
    anterior = _estado()
    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        assert _executar(settings, caso, objeto, dados).status_code == 200
    assert callbacks == []
    assert _estado() == anterior


def test_patriarca_inativo_nao_pode_ser_selecionado(settings, registros):
    objeto, dados = _entrada("selecao_coleta", registros)
    objeto.ativo = False
    objeto.save()
    anterior = _estado()
    resposta = _executar(settings, ACOES[3], objeto, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("tipo", ["situacao", "cadastro", "criacao", "selecao"])
def test_duas_transacoes_nao_duplicam_decisao_ou_codigo(registros, tipo):
    municipio, patriarca = registros
    barreira = Barrier(2)

    def executar(indice):
        close_old_connections()
        ator = municipal.AtorAuditoriaMunicipioEdocs(800000 + indice, f"Gestor {indice}")
        try:
            barreira.wait(timeout=15)
            try:
                if tipo == "situacao":
                    municipal.alterar_situacao_municipio_edocs(
                        municipio.pk, situacao="EM_IMPLANTACAO", ano_inicio=2025, mes_inicio=1,
                        versao=1, justificativa="Nova vigência.", ator=ator,
                    )
                elif tipo == "cadastro":
                    municipal.corrigir_cadastro_municipio_edocs(
                        municipio.pk, codigo_ibge=municipio.codigo_ibge, nome=f"Nome {indice}",
                        versao=1, justificativa="Correção concorrente.", ator=ator,
                    )
                elif tipo == "criacao":
                    municipal.cadastrar_municipio_edocs(
                        codigo_ibge=3200201, nome=f"Novo {indice}", situacao="EM_IMPLANTACAO",
                        ano_inicio=2024, mes_inicio=1, justificativa="Novo município.", ator=ator,
                    )
                else:
                    catalogo.definir_selecao_coleta_patriarca(
                        patriarca.pk, coletar_detalhes=True, justificativa="Selecionar.", ator=ator,
                    )
            except municipal.ErroMunicipioEdocs:
                return "CONFLITO"
            return "SUCESSO"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(executar, (1, 2)))
    if tipo == "selecao":
        assert resultados == ["SUCESSO", "SUCESSO"]
        patriarca.refresh_from_db()
        assert patriarca.versao == 2
        assert patriarca.eventos_auditoria.count() == 1
    else:
        assert sorted(resultados) == ["CONFLITO", "SUCESSO"]
        assert EventoAuditoriaMunicipioEdocs.objects.filter(criado_por_id__gte=800001).count() == 1
