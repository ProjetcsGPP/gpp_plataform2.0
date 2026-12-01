"""Catálogo e decisões autorizadas: auditoria e rollback no PostgreSQL."""

from unittest.mock import patch
from uuid import uuid4

import pytest
from django.db import connection
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ColetaPatriarcasEdocs, DivergenciaPatriarcaEdocs, MunicipioEdocs,
    ObservacaoPatriarcaEdocs, PatriarcaEdocs,
)
from apps.pub_institucional.services import patriarcas_edocs as catalogo
from apps.pub_institucional.tests.test_patriarcas_edocs import (
    ClienteSimulado, criar_patriarca_catalogo, registro_remoto,
)
from apps.pub_institucional.visoes import (
    VisaoColetaPatriarcasEdocs, VisaoDivergenciaPatriarcaEdocs, VisaoPatriarcaEdocs,
)

pytestmark = pytest.mark.django_db
ATOR = catalogo.AtorAuditoriaEdocs(700002, "Criador")


def _requisicao(settings, visao, metodo, acao, caminho, dados=None, pk=None):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    requisicao = getattr(APIRequestFactory(), metodo)(caminho, dados or {}, format="json")
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": 700001, "usuario_nome": "Gestor IAM"},
    ):
        return visao.as_view({metodo: acao})(requisicao, **({"pk": pk} if pk else {}))


def _divergencia(comparacao):
    if comparacao != "NOVO":
        criar_patriarca_catalogo(coletar_detalhes=True)
    registro = registro_remoto(nome="Nome recebido")
    if comparacao == "AUSENTE":
        registro = registro_remoto(id=str(uuid4()), sigla="OUTRO")
    coleta = catalogo.sincronizar_patriarcas_edocs(ator=ATOR, cliente=ClienteSimulado([registro]))
    return coleta.divergencias.get(comparacao=comparacao)


def _decidir(settings, divergencia, decisao):
    return _requisicao(
        settings, VisaoDivergenciaPatriarcaEdocs, "post", "decidir",
        f"/api/pub-institucional/divergencias/{divergencia.pk}/decidir/",
        {"decisao": decisao, "justificativa": "Comentário do gestor.", "revisado_por_id": 999},
        pk=divergencia.pk,
    )


def _falhar_no_evento(tipo_alvo, *, sql=False):
    original = catalogo._criar_evento

    def registrar_e_falhar(**kwargs):
        evento = original(**kwargs)
        if kwargs["tipo_evento"] == tipo_alvo:
            if sql:
                with connection.cursor() as cursor:
                    cursor.execute("SELECT 1 / 0")
            raise RuntimeError("falha sintetica de auditoria")
        return evento
    return patch.object(catalogo, "_criar_evento", side_effect=registrar_e_falhar)


def test_coleta_http_nao_aprova_cadastro_e_audita_ator(settings):
    with patch.object(catalogo, "ClienteEdocs", return_value=ClienteSimulado([registro_remoto()])):
        resposta = _requisicao(
            settings, VisaoColetaPatriarcasEdocs, "post", "create", "/api/pub-institucional/coletas/",
        )
    assert resposta.status_code == 201, resposta.data
    coleta = ColetaPatriarcasEdocs.objects.get(pk=resposta.data["id"])
    assert coleta.criado_por_id == 700001
    assert coleta.observacoes.count() == coleta.divergencias.count() == 1
    assert not PatriarcaEdocs.objects.exists()
    assert set(coleta.eventos_auditoria.values_list("criado_por_id", flat=True)) == {700001}


def test_falha_evento_inicial_desfaz_coleta_e_nao_consulta_remoto():
    with _falhar_no_evento("COLETA_INICIADA"), patch.object(catalogo, "ClienteEdocs") as cliente:
        with pytest.raises(RuntimeError, match="falha sintetica"):
            catalogo.sincronizar_patriarcas_edocs(ator=ATOR)
    cliente.assert_not_called()
    assert not ColetaPatriarcasEdocs.objects.exists()
    assert not ObservacaoPatriarcaEdocs.objects.exists()


@pytest.mark.parametrize("sql", [False, True])
def test_falha_conclusao_nao_salva_contagens_sem_observacoes(sql):
    with _falhar_no_evento("COLETA_CONCLUIDA", sql=sql):
        coleta = catalogo.sincronizar_patriarcas_edocs(ator=ATOR, cliente=ClienteSimulado([registro_remoto()]))
    assert coleta.situacao == "FALHOU"
    assert coleta.quantidade_observados == coleta.quantidade_novos == coleta.quantidade_pendentes == 0
    assert coleta.hash_fonte == ""
    assert not coleta.observacoes.exists()
    assert not coleta.divergencias.exists()
    assert not PatriarcaEdocs.objects.exists()
    assert set(coleta.eventos_auditoria.values_list("tipo_evento", flat=True)) == {
        "COLETA_INICIADA", "COLETA_FALHOU",
    }
    coleta.refresh_from_db()
    assert coleta.quantidade_observados == 0


def test_falha_auditoria_de_erro_nao_confirma_estado_terminal():
    with _falhar_no_evento("COLETA_FALHOU"):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            catalogo.sincronizar_patriarcas_edocs(ator=ATOR, cliente=ClienteSimulado([]))
    coleta = ColetaPatriarcasEdocs.objects.get()
    assert coleta.situacao == "EM_EXECUCAO"
    assert coleta.codigo_erro == ""
    assert list(coleta.eventos_auditoria.values_list("tipo_evento", flat=True)) == ["COLETA_INICIADA"]


@pytest.mark.parametrize("comparacao,decisao,evento", [
    ("NOVO", "ADICIONAR", "CATALOGO_INCLUIDO"),
    ("NOVO", "MANTER", "CATALOGO_MANTIDO"),
    ("ALTERADO", "ATUALIZAR", "CATALOGO_ATUALIZADO"),
    ("ALTERADO", "MANTER", "CATALOGO_MANTIDO"),
    ("AUSENTE", "DESATIVAR", "CATALOGO_DESATIVADO"),
    ("AUSENTE", "MANTER", "CATALOGO_MANTIDO"),
])
def test_decisoes_http_auditam_autor_justificativa_e_somente_objeto_alvo(settings, comparacao, decisao, evento):
    divergencia = _divergencia(comparacao)
    resposta = _decidir(settings, divergencia, decisao)
    assert resposta.status_code == 200, resposta.data
    divergencia.refresh_from_db()
    assert divergencia.revisado_por_id == 700001
    assert divergencia.justificativa == "Comentário do gestor."
    auditoria = divergencia.eventos_auditoria.get(tipo_evento=evento)
    assert auditoria.criado_por_id == 700001
    assert auditoria.metadados["justificativa"] == divergencia.justificativa
    if comparacao == "NOVO":
        assert PatriarcaEdocs.objects.count() == int(decisao == "ADICIONAR")
    else:
        patriarca = PatriarcaEdocs.objects.get()
        assert patriarca.ativo is (decisao != "DESATIVAR")
        assert patriarca.nome == ("Nome recebido" if decisao == "ATUALIZAR" else registro_remoto()["nome"])
    if comparacao == "AUSENTE":
        assert divergencia.coleta.divergencias.get(comparacao="NOVO").situacao == "PENDENTE"


@pytest.mark.parametrize("comparacao,decisao,evento", [
    ("NOVO", "ADICIONAR", "CATALOGO_INCLUIDO"),
    ("ALTERADO", "ATUALIZAR", "CATALOGO_ATUALIZADO"),
    ("AUSENTE", "DESATIVAR", "CATALOGO_DESATIVADO"),
    ("NOVO", "MANTER", "CATALOGO_MANTIDO"),
])
def test_falha_decisao_desfaz_cadastro_revisao_e_auditoria(
    settings, comparacao, decisao, evento, django_capture_on_commit_callbacks,
):
    divergencia = _divergencia(comparacao)
    with _falhar_no_evento(evento), django_capture_on_commit_callbacks() as callbacks:
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _decidir(settings, divergencia, decisao)
    assert callbacks == []
    divergencia.refresh_from_db()
    assert divergencia.situacao == "PENDENTE"
    assert divergencia.revisado_por_id is None
    assert not divergencia.eventos_auditoria.filter(tipo_evento=evento).exists()
    if comparacao == "NOVO":
        assert not PatriarcaEdocs.objects.exists()
    else:
        patriarca = PatriarcaEdocs.objects.get()
        assert patriarca.ativo and patriarca.coletar_detalhes and patriarca.versao == 1
        assert patriarca.nome == registro_remoto()["nome"]


@pytest.mark.parametrize("motivo", ["repetida", "versao", "mais_recente"])
def test_decisao_conflitante_retorna_409_sem_sobrescrever(settings, motivo):
    divergencia = _divergencia("ALTERADO")
    if motivo == "repetida":
        assert _decidir(settings, divergencia, "MANTER").status_code == 200
    elif motivo == "versao":
        PatriarcaEdocs.objects.update(versao=2)
    else:
        catalogo.sincronizar_patriarcas_edocs(ator=ATOR, cliente=ClienteSimulado([registro_remoto(nome="Mais novo")]))
    total_eventos = divergencia.eventos_auditoria.count()
    resposta = _decidir(settings, divergencia, "ATUALIZAR")
    assert resposta.status_code == 409, resposta.data
    assert divergencia.eventos_auditoria.count() == total_eventos
    assert PatriarcaEdocs.objects.get().nome == registro_remoto()["nome"]


@pytest.mark.parametrize("acao,slug,dados,evento", [
    ("selecao_coleta", "selecao-coleta", {"coletar_detalhes": True}, "SELECAO_COLETA_ALTERADA"),
    ("indicador_municipio_sem_edocs", "indicador-municipio-sem-edocs",
     {"municipio_implantado_sem_uso_edocs": True, "ano_inicio": 2024, "mes_inicio": 6},
     "INDICADOR_SEM_EDOCS_ALTERADO"),
    ("indicadores_municipais", "indicadores-municipais",
     {"codigo_municipio": 3201100, "municipio_em_implantacao": True}, "INDICADORES_MUNICIPAIS_ALTERADOS"),
])
@pytest.mark.parametrize("falhar", [False, True])
def test_mutacoes_manuais_sao_auditadas_ou_desfeitas(settings, acao, slug, dados, evento, falhar):
    patriarca = criar_patriarca_catalogo()
    caminho = f"/api/pub-institucional/patriarcas/{patriarca.pk}/{slug}/"
    dados = {**dados, "justificativa": "Comentário obrigatório.", "criado_por_id": 999}
    if falhar:
        with _falhar_no_evento(evento), pytest.raises(RuntimeError, match="falha sintetica"):
            _requisicao(settings, VisaoPatriarcaEdocs, "patch", acao, caminho, dados, patriarca.pk)
        patriarca.refresh_from_db()
        assert patriarca.versao == 1
        assert not patriarca.eventos_auditoria.exists()
        assert not MunicipioEdocs.objects.exists()
    else:
        resposta = _requisicao(settings, VisaoPatriarcaEdocs, "patch", acao, caminho, dados, patriarca.pk)
        assert resposta.status_code == 200, resposta.data
        auditoria = patriarca.eventos_auditoria.get(tipo_evento=evento)
        assert auditoria.criado_por_id == 700001
        assert auditoria.metadados["justificativa"] == "Comentário obrigatório."
        patriarca.refresh_from_db()
        assert patriarca.versao == 2


def test_decisao_inexistente_retorna_404_sem_gravar(settings):
    resposta = _requisicao(
        settings, VisaoDivergenciaPatriarcaEdocs, "post", "decidir",
        "/api/pub-institucional/divergencias/999999999/decidir/", pk=999999999,
    )
    assert resposta.status_code == 404
    assert not DivergenciaPatriarcaEdocs.objects.exists()
