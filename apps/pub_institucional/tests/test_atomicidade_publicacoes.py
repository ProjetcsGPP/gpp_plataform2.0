"""Efeitos editoriais, autoria IAM lógica e rollback real no PostgreSQL."""

from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import DatabaseError, close_old_connections, connection
from drf_spectacular.generators import SchemaGenerator
from rest_framework.test import APIClient, APIRequestFactory

from apps.pub_institucional.models import (
    ColetaMensalEdocs, CompetenciaEdocs, ConfiguracaoVisaoPublicacao,
    HistoricoPublicacao, PatriarcaEdocs, Publicacao, ResultadoMensalPatriarcaEdocs,
    SecaoPublicacao,
)
from apps.pub_institucional.services import publicacoes as editorial
from apps.pub_institucional.serializadores import SerializadorPublicacao
from apps.pub_institucional.visoes import VisaoPublicacao
from common.services.cliente_iam import IAMIndisponivel, PermissaoIAMNegada, SessaoIAMInvalida

pytestmark = pytest.mark.django_db
ATOR = editorial.AtorAuditoriaPublicacao(700002, "Preparador")
ACOES = (
    ("create", "add_publicacao", "CRIADA", 201),
    ("adicionar_secao", "change_publicacao", "ALTERADA", 200),
    ("recalcular", "calcular_publicacao", "VALIDADA", 200),
    ("reabrir", "change_publicacao", "ALTERADA", 200),
    ("remover_secao", "change_publicacao", "ALTERADA", 200),
    ("publicar", "publicar_publicacao", "PUBLICADA", 200),
    ("substituir", "substituir_publicacao", "SUBSTITUICAO_INICIADA", 201),
    ("revogar", "revogar_publicacao", "REVOGADA", 200),
)


@pytest.fixture
def fonte(monkeypatch):
    # Somente o catálogo externo é simulado; cálculo e persistência são reais.
    monkeypatch.setattr(editorial, "_catalogo_municipal_ibge", lambda: [
        {"id": 3200001, "nome": "Município do ensaio", "codigo_uf": 32},
    ])
    patriarca = PatriarcaEdocs.objects.create(
        id_externo=uuid4(), nome="Município do ensaio", sigla="PM",
        tipo_agente=5, descricao_tipo_agente="Organizacao", codigo_municipio=3200001,
    )
    competencia = CompetenciaEdocs.objects.create(ano=2024, mes=1)
    coleta = ColetaMensalEdocs.objects.create(
        competencia=competencia, revisao=1, ambiente="PRD", situacao="SUCESSO",
    )
    ResultadoMensalPatriarcaEdocs.objects.create(
        coleta=coleta, patriarca=patriarca, id_patriarca_externo=patriarca.id_externo,
        nome_patriarca=patriarca.nome, sigla_patriarca=patriarca.sigla,
        codigo_municipio=3200001, total_paginas=10, total_documentos=2, total_processos=1,
    )
    return ConfiguracaoVisaoPublicacao.objects.create(
        codigo="ENSAIO", nome="Visão do ensaio", fonte="EDOCS", escopo="TODOS",
    )


def _preparar(acao, fonte):
    if acao == "create":
        return None, {"titulo": "Nova publicação", "ano_referencia": 2024, "mes_referencia": 1}
    publicacao = editorial.criar_publicacao(titulo="Publicação", ano=2024, mes=1, ator=ATOR)
    dados = {}
    if acao == "adicionar_secao":
        dados = {"configuracao_visao_id": str(fonte.pk), "titulo": "E-Docs", "ordem": 1}
    else:
        secao = editorial.adicionar_secao(
            publicacao=publicacao, configuracao=fonte, titulo="E-Docs", ordem=1, ator=ATOR,
        )
        if acao == "remover_secao":
            dados = {"secao_id": str(secao.pk)}
        if acao in {"publicar", "reabrir", "substituir", "revogar"}:
            publicacao = editorial.recalcular_publicacao(publicacao, ator=ATOR)
        if acao in {"substituir", "revogar"}:
            publicacao = editorial.publicar_publicacao(
                publicacao, justificativa="Aprovada.", ator=ATOR,
                versao_registro=publicacao.versao_registro,
            )
        if acao in {"publicar", "revogar"}:
            dados = {"justificativa": " Decisão do gestor. ", "versao_registro": publicacao.versao_registro}
    publicacao.refresh_from_db()
    return publicacao, dados


def _executar(settings, acao, publicacao, dados, *, falha=None):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminhos = {"adicionar_secao": "secoes", "remover_secao": "remover-secao"}
    caminho = "/api/pub-institucional/publicacoes/"
    if publicacao is not None:
        caminho += f"{publicacao.pk}/{caminhos.get(acao, acao)}/"
    requisicao = APIRequestFactory().post(caminho, dados, format="json")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": 700001, "usuario_nome": "Gestor IAM"}, side_effect=falha,
    ) as decidir:
        resposta = VisaoPublicacao.as_view({"post": acao})(
            requisicao, **({"pk": publicacao.pk} if publicacao else {}),
        )
    assert decidir.call_args_list[0].kwargs["permissao"] == dict(
        (item[0], item[1]) for item in ACOES
    )[acao]
    return resposta


def _estado():
    return [list(modelo.objects.order_by("pk").values()) for modelo in (
        Publicacao, SecaoPublicacao, HistoricoPublicacao,
    )]


def _falhar_evento(tipo, *, sql=False):
    original = editorial._evento

    def registrar_e_falhar(publicacao, ator, evento, anterior, atual, **kwargs):
        resultado = original(publicacao, ator, evento, anterior, atual, **kwargs)
        if evento == tipo:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica de auditoria editorial")
        return resultado
    return patch.object(editorial, "_evento", side_effect=registrar_e_falhar)


@pytest.mark.parametrize("acao,permissao,evento,status", ACOES)
def test_acao_http_registra_autor_real_e_evento(settings, fonte, acao, permissao, evento, status):
    publicacao, dados = _preparar(acao, fonte)
    ultimo_id = HistoricoPublicacao.objects.order_by("-pk").values_list("pk", flat=True).first() or 0
    dados.update({"criado_por_id": 999, "publicada_por_id": 999})
    resposta = _executar(settings, acao, publicacao, dados)
    assert resposta.status_code == status, (permissao, resposta.data)
    resultado = Publicacao.objects.get(pk=resposta.data["id"])
    auditoria = HistoricoPublicacao.objects.filter(pk__gt=ultimo_id)
    assert evento in set(auditoria.values_list("tipo_evento", flat=True))
    assert set(auditoria.values_list("criado_por_id", "criado_por_nome")) == {(700001, "Gestor IAM")}
    assert resultado.atualizado_por_id == 700001
    if acao in {"create", "substituir"}:
        assert resultado.criado_por_id == 700001
    else:
        assert resultado.criado_por_id == ATOR.usuario_id
    if acao == "publicar":
        assert resultado.publicada_por_id == 700001
        assert resultado.justificativa_publicacao == "Decisão do gestor."
    if acao == "revogar":
        assert resultado.historico.first().justificativa == "Decisão do gestor."
    if acao == "substituir":
        publicacao.refresh_from_db()
        assert publicacao.situacao == "PUBLICADA"
        assert resultado.situacao == "RASCUNHO"
        assert resultado.serie_id == publicacao.serie_id
        assert resultado.versao == publicacao.versao + 1
        assert all(not secao.hash_resultado for secao in resultado.secoes.all())


@pytest.mark.parametrize("acao,permissao,evento,status", ACOES)
def test_falha_auditoria_desfaz_todos_efeitos(settings, fonte, acao, permissao, evento, status):
    publicacao, dados = _preparar(acao, fonte)
    anterior = _estado()
    with _falhar_evento(evento):
        with pytest.raises(RuntimeError, match="auditoria editorial"):
            _executar(settings, acao, publicacao, dados)
    assert _estado() == anterior, (permissao, status)


@pytest.mark.parametrize("acao,permissao,evento,status", ACOES)
@pytest.mark.parametrize("falha,status_erro", [
    (SessaoIAMInvalida, 401), (PermissaoIAMNegada, 403), (IAMIndisponivel, 503),
])
def test_negativa_iam_nao_altera_agregado_ou_inventa_auditoria(
    settings, fonte, acao, permissao, evento, status, falha, status_erro,
):
    publicacao, dados = _preparar(acao, fonte)
    anterior = _estado()
    resposta = _executar(settings, acao, publicacao, dados, falha=falha())
    assert resposta.status_code == status_erro, (permissao, evento, status, resposta.data)
    assert _estado() == anterior


@pytest.mark.parametrize("acao,permissao,evento,status", ACOES)
def test_falha_iam_na_projecao_das_acoes_nao_ocorre_apos_gravacao(
    settings, fonte, acao, permissao, evento, status,
):
    publicacao, dados = _preparar(acao, fonte)
    anterior = _estado()
    resposta = _executar(settings, acao, publicacao, dados, falha=[
        {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}, IAMIndisponivel(),
    ])
    assert resposta.status_code == 503, (permissao, evento, status, resposta.data)
    assert _estado() == anterior


def test_consultas_de_permissoes_terminam_antes_da_primeira_gravacao(settings, fonte):
    publicacao, dados = _preparar("create", fonte)

    def decidir(**_kwargs):
        assert not Publicacao.objects.exists(), "consulta IAM ocorreu após gravar"
        return {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}

    resposta = _executar(settings, "create", publicacao, dados, falha=decidir)
    assert resposta.status_code == 201, resposta.data
    assert Publicacao.objects.count() == 1


def test_decisoes_de_apresentacao_nao_sao_reutilizadas_em_outra_requisicao(settings, fonte):
    publicacao, dados = _preparar("create", fonte)
    assert _executar(settings, "create", publicacao, dados).status_code == 201
    anterior = _estado()
    resposta = _executar(settings, "create", None, dados, falha=PermissaoIAMNegada())
    assert resposta.status_code == 403, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao,permissao,evento,status", ACOES[1:])
def test_negativa_da_propria_acao_na_projecao_interrompe_mutacao(
    settings, fonte, acao, permissao, evento, status,
):
    publicacao, dados = _preparar(acao, fonte)
    anterior = _estado()
    consultas_da_acao = []

    def decidir(**kwargs):
        if kwargs["permissao"] == permissao:
            consultas_da_acao.append(permissao)
            if len(consultas_da_acao) == 2:
                raise PermissaoIAMNegada()
        return {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}

    resposta = _executar(settings, acao, publicacao, dados, falha=decidir)
    assert resposta.status_code == 403, (evento, status, resposta.data)
    assert len(consultas_da_acao) == 2
    assert _estado() == anterior


def test_negativa_de_permissoes_auxiliares_nao_exige_direitos_extras(settings, fonte):
    publicacao, dados = _preparar("create", fonte)

    def decidir(**kwargs):
        if kwargs["permissao"] != "add_publicacao":
            raise PermissaoIAMNegada()
        return {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}

    resposta = _executar(settings, "create", publicacao, dados, falha=decidir)
    assert resposta.status_code == 201, resposta.data
    assert resposta.data["acoes_disponiveis"] == []


def test_adicao_secao_audita_fonte_visao_e_objeto(settings, fonte):
    publicacao, dados = _preparar("adicionar_secao", fonte)
    resposta = _executar(settings, "adicionar_secao", publicacao, dados)
    assert resposta.status_code == 200
    secao = publicacao.secoes.get()
    evento = publicacao.historico.get(tipo_evento="ALTERADA")
    assert evento.metadados == {
        "secao_adicionada_id": str(secao.pk), "configuracao_visao_id": str(fonte.pk),
        "fonte": "EDOCS", "coleta_id": str(secao.coleta_edocs_id), "ordem": 1,
    }


def test_ordem_de_secao_duplicada_retorna_conflito_sem_gravar(settings, fonte):
    publicacao, dados = _preparar("adicionar_secao", fonte)
    assert _executar(settings, "adicionar_secao", publicacao, dados).status_code == 200
    anterior = _estado()
    resposta = _executar(settings, "adicionar_secao", publicacao, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


def test_substituicao_repetida_retorna_conflito_sem_gravar(settings, fonte):
    publicacao, dados = _preparar("substituir", fonte)
    assert _executar(settings, "substituir", publicacao, dados).status_code == 201
    anterior = _estado()
    resposta = _executar(settings, "substituir", publicacao, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


def test_acoes_disponiveis_nao_oferecem_segunda_substituicao(fonte):
    publicacao, _ = _preparar("substituir", fonte)
    contexto = {"permissoes_acoes": {"substituir_publicacao", "revogar_publicacao"}}
    assert "substituir" in SerializadorPublicacao(publicacao, context=contexto).data["acoes_disponiveis"]
    editorial.iniciar_substituicao(publicacao, ator=ATOR)
    assert SerializadorPublicacao(publicacao, context=contexto).data["acoes_disponiveis"] == ["revogar"]


def test_publicar_exige_versao_do_cliente(settings, fonte):
    publicacao, dados = _preparar("publicar", fonte)
    dados.pop("versao_registro")
    anterior = _estado()
    resposta = _executar(settings, "publicar", publicacao, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao", ["publicar", "revogar"])
def test_justificativa_em_branco_nao_transiciona(settings, fonte, acao):
    publicacao, dados = _preparar(acao, fonte)
    dados["justificativa"] = "  "
    anterior = _estado()
    resposta = _executar(settings, acao, publicacao, dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao", [item[0] for item in ACOES if item[0] != "create"])
def test_publicacao_inexistente_retorna_404_sem_gravar(settings, fonte, acao):
    publicacao, dados = _preparar(acao, fonte)
    publicacao.pk = uuid4()
    anterior = _estado()
    resposta = _executar(settings, acao, publicacao, dados)
    assert resposta.status_code == 404, resposta.data
    assert _estado() == anterior


def test_versao_antiga_nao_publica_candidato_recalculado(settings, fonte):
    publicacao, dados = _preparar("publicar", fonte)
    editorial.reabrir_publicacao(publicacao, ator=ATOR)
    editorial.recalcular_publicacao(publicacao, ator=ATOR)
    anterior = _estado()
    resposta = _executar(settings, "publicar", publicacao, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


def test_secao_de_outra_publicacao_nao_pode_ser_removida(settings, fonte):
    publicacao, dados = _preparar("remover_secao", fonte)
    outra, _ = _preparar("remover_secao", fonte)
    anterior = _estado()
    resposta = _executar(settings, "remover_secao", outra, dados)
    assert resposta.status_code == 409, resposta.data
    assert publicacao.secoes.exists()
    assert _estado() == anterior


def test_coleta_de_outra_competencia_nao_pode_ser_associada(settings, fonte):
    publicacao, dados = _preparar("adicionar_secao", fonte)
    outra_competencia = CompetenciaEdocs.objects.create(ano=2024, mes=2)
    outra_coleta = ColetaMensalEdocs.objects.create(
        competencia=outra_competencia, revisao=1, ambiente="PRD", situacao="SUCESSO",
    )
    dados["coleta_id"] = str(outra_coleta.pk)
    anterior = _estado()
    resposta = _executar(settings, "adicionar_secao", publicacao, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("acao", ["adicionar_secao", "recalcular", "reabrir", "remover_secao", "publicar"])
def test_publicacao_publicada_nao_aceita_mutacao_de_conteudo(settings, fonte, acao):
    publicacao, _ = _preparar("revogar", fonte)
    dados = {
        "configuracao_visao_id": str(fonte.pk), "titulo": "Invasão", "ordem": 2,
        "secao_id": str(publicacao.secoes.get().pk), "justificativa": "Alterar.",
        "versao_registro": publicacao.versao_registro,
    }
    anterior = _estado()
    resposta = _executar(settings, acao, publicacao, dados)
    assert resposta.status_code == 409, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("sql", [False, True])
def test_falha_na_publicacao_substituta_preserva_ambas_versoes(settings, fonte, sql):
    anterior, _ = _preparar("substituir", fonte)
    nova = editorial.iniciar_substituicao(anterior, ator=ATOR)
    nova = editorial.recalcular_publicacao(nova, ator=ATOR)
    estado = _estado()
    # Falhar no último evento comprova rollback da substituição já gravada.
    with _falhar_evento("PUBLICADA", sql=sql):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, "publicar", nova, {
                "justificativa": "Substituir.", "versao_registro": nova.versao_registro,
            })
    assert _estado() == estado


@pytest.mark.parametrize("sql", [False, True])
def test_falha_no_segundo_calculo_desfaz_primeira_secao(settings, fonte, sql):
    publicacao, _ = _preparar("recalcular", fonte)
    editorial.adicionar_secao(
        publicacao=publicacao, configuracao=fonte, titulo="Segunda seção", ordem=2, ator=ATOR,
    )
    anterior = _estado()
    original = editorial._resultado_edocs
    chamadas = []

    def calcular_e_falhar(secao, ids, secoes):
        chamadas.append(secao.pk)
        if len(chamadas) == 2:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica no segundo calculo")
        return original(secao, ids, secoes)

    with patch.object(editorial, "_resultado_edocs", side_effect=calcular_e_falhar):
        with pytest.raises((RuntimeError, DatabaseError)):
            _executar(settings, "recalcular", publicacao, {})
    assert len(chamadas) == 2
    assert _estado() == anterior


def test_secao_eflow_usa_snapshot_vigente_e_calculo_real(settings, fonte):
    from apps.pub_institucional.services.eflow import AtorAuditoriaEflow, importar_csv_eflow

    coleta = importar_csv_eflow(
        nome_arquivo="ensaio.csv", ator=AtorAuditoriaEflow(700002, "Preparador"),
        conteudo=(
            "ID;Nome;Versão;Público-alvo;Patriarca;Órgão;Setor\n"
            f"{uuid4()};Fluxo;1;Cidadão;PM - Município do ensaio;Órgão;Setor\n"
        ).encode(),
    )
    assert coleta.situacao == "CONCLUIDA"
    fonte.fonte = "EFLOW"
    fonte.save()
    publicacao, dados = _preparar("adicionar_secao", fonte)
    resposta = _executar(settings, "adicionar_secao", publicacao, dados)
    assert resposta.status_code == 200, resposta.data
    secao = publicacao.secoes.get()
    assert secao.coleta_eflow_id == coleta.pk
    assert secao.coleta_edocs_id is None
    resposta = _executar(settings, "recalcular", publicacao, {})
    assert resposta.status_code == 200, resposta.data
    secao.refresh_from_db()
    assert secao.resultado["quantidade_fluxos"] == 1
    assert secao.resultado["series_historicas"][0]["natureza"] == "ESTOQUE_VIGENTE"
    assert secao.configuracao_congelada["snapshot_eflow"]["coleta_id"] == str(coleta.pk)


def test_openapi_exige_versao_apenas_para_publicar():
    esquema = SchemaGenerator().get_schema(public=True)
    publicar = esquema["paths"]["/api/pub-institucional/publicacoes/{id}/publicar/"]["post"]
    revogar = esquema["paths"]["/api/pub-institucional/publicacoes/{id}/revogar/"]["post"]

    def campos_obrigatorios(operacao):
        referencia = operacao["requestBody"]["content"]["application/json"]["schema"]["$ref"]
        return esquema["components"]["schemas"][referencia.rsplit("/", 1)[-1]]["required"]

    assert "versao_registro" in campos_obrigatorios(publicar)
    assert "versao_registro" not in campos_obrigatorios(revogar)


def test_substituicao_bem_sucedida_audita_duas_versoes(settings, fonte):
    anterior, _ = _preparar("substituir", fonte)
    nova = editorial.iniciar_substituicao(anterior, ator=ATOR)
    nova = editorial.recalcular_publicacao(nova, ator=ATOR)
    conteudo_anterior = list(anterior.secoes.values())
    versao_anterior = anterior.versao_registro
    resposta = _executar(settings, "publicar", nova, {
        "justificativa": " Substituição aprovada. ", "versao_registro": nova.versao_registro,
    })
    assert resposta.status_code == 200, resposta.data
    anterior.refresh_from_db()
    assert anterior.situacao == "SUBSTITUIDA"
    assert anterior.atualizado_por_id == 700001
    assert anterior.versao_registro == versao_anterior + 1
    assert list(anterior.secoes.values()) == conteudo_anterior
    evento = anterior.historico.get(tipo_evento="SUBSTITUIDA")
    assert evento.metadados == {"substituida_por": str(nova.pk)}
    assert evento.justificativa == "Substituição aprovada."
    assert evento.criado_por_id == 700001
    assert Publicacao.objects.filter(serie_id=anterior.serie_id, situacao="PUBLICADA").count() == 1


def test_workflow_real_atualiza_ponteiro_publico_sem_depender_do_iam(settings, fonte):
    anterior, _ = _preparar("substituir", fonte)
    cliente = APIClient()
    base = "/api/public/v1/publicacoes-institucionais/"
    primeira = cliente.get(f"{base}vigente/")
    assert primeira.status_code == 200
    nova = editorial.iniciar_substituicao(anterior, ator=ATOR)
    # Criar a substituta não tira a versão publicada do ar.
    assert cliente.get(f"{base}vigente/").json()["id"] == str(anterior.pk)
    nova = editorial.recalcular_publicacao(nova, ator=ATOR)
    resposta = _executar(settings, "publicar", nova, {
        "justificativa": "Nova versão conferida.", "versao_registro": nova.versao_registro,
    })
    assert resposta.status_code == 200
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        side_effect=AssertionError("API pública não deve consultar IAM"),
    ):
        atual = cliente.get(f"{base}vigente/", HTTP_IF_NONE_MATCH=primeira["ETag"])
        assert atual.status_code == 200
        assert atual.json()["id"] == str(nova.pk)
        assert atual["ETag"] != primeira["ETag"]
        assert cliente.get(f"{base}{anterior.pk}/").status_code == 200
    resposta = _executar(settings, "revogar", nova, {"justificativa": "Revogada pelo gestor."})
    assert resposta.status_code == 200
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        side_effect=AssertionError("API pública não deve consultar IAM"),
    ):
        # A revogação prevalece mesmo com um ETag válido da versão publicada.
        revogada = cliente.get(f"{base}{nova.pk}/", HTTP_IF_NONE_MATCH=atual["ETag"])
        assert revogada.status_code == 410
        assert revogada["Cache-Control"] == "no-store"
        assert cliente.get(f"{base}vigente/").status_code == 404


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("acao", ["publicar", "substituir", "adicionar_secao"])
def test_duas_transacoes_concorrentes_tem_um_unico_vencedor(fonte, acao):
    publicacao, _ = _preparar(acao, fonte)
    barreira = Barrier(2)

    def executar(indice):
        close_old_connections()
        try:
            objeto = Publicacao.objects.get(pk=publicacao.pk)
            ator = editorial.AtorAuditoriaPublicacao(800000 + indice, f"Gestor {indice}")
            barreira.wait(timeout=15)
            try:
                if acao == "publicar":
                    editorial.publicar_publicacao(
                        objeto, justificativa="Ensaio concorrente.", ator=ator,
                        versao_registro=publicacao.versao_registro,
                    )
                elif acao == "substituir":
                    editorial.iniciar_substituicao(objeto, ator=ator)
                else:
                    editorial.adicionar_secao(
                        publicacao=objeto, configuracao=fonte, titulo="Concorrente", ordem=1, ator=ator,
                    )
            except editorial.ErroPublicacao as exc:
                return exc.codigo
            return "SUCESSO"
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        resultados = list(executor.map(executar, (1, 2)))
    conflito = {
        "publicar": "CONCORRENCIA_PUBLICACAO", "substituir": "SUBSTITUICAO_JA_INICIADA",
        "adicionar_secao": "ORDEM_SECAO_OCUPADA",
    }[acao]
    assert sorted(resultados) == sorted(["SUCESSO", conflito])
    evento = {
        "publicar": "PUBLICADA", "substituir": "SUBSTITUICAO_INICIADA", "adicionar_secao": "ALTERADA",
    }[acao]
    assert HistoricoPublicacao.objects.filter(tipo_evento=evento, criado_por_id__gte=800001).count() == 1
