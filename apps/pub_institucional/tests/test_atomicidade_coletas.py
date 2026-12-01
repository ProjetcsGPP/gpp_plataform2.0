"""Efeitos autorizados e falhas de auditoria em coletas, sem rede externa."""

import hashlib
from unittest.mock import patch
from uuid import uuid4

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from rest_framework.test import APIRequestFactory

from apps.pub_institucional.models import (
    ColetaEflow, ColetaMensalEdocs, CompetenciaEdocs, ImplantacaoPatriarcaEdocs,
    MunicipioEdocs, PatriarcaEdocs,
)
from apps.pub_institucional.services import edocs_mensal, eflow
from apps.pub_institucional.services.patriarcas_edocs import AtorAuditoriaEdocs
from apps.pub_institucional.tests.test_edocs_mensal import (
    ClienteEdocsMensalSimulado, ID_PATRIARCA,
)
from apps.pub_institucional.visoes import VisaoColetaEflow, VisaoColetaMensalEdocs

pytestmark = pytest.mark.django_db


@pytest.fixture
def patriarca():
    return PatriarcaEdocs.objects.create(
        id_externo=ID_PATRIARCA, sigla="PMBJN", nome="Bom Jesus do Norte",
        tipo_agente=5, descricao_tipo_agente="Organizacao",
        coletar_detalhes=True, codigo_municipio=3201100,
    )


def _csv():
    return (
        "ID;Nome;Versão;Público-alvo;Patriarca;Órgão;Setor\n"
        f"{uuid4()};Fluxo;1;Cidadão;PMBJN - Bom Jesus do Norte;Órgão;Setor\n"
    ).encode()


def _post(settings, visao, recurso, dados, *, acao="create", pk=None, multipart=False):
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    caminho = f"/api/pub-institucional/{recurso}/"
    if pk:
        caminho += f"{pk}/reencaminhar/"
    requisicao = APIRequestFactory().post(
        caminho, dados, format="multipart" if multipart else "json",
    )
    requisicao.COOKIES["gpp_session_PUB_INSTITUCIONAL"] = "sessao-sintetica"
    with patch(
        "apps.pub_institucional.permissoes_iam.decidir_acesso_remoto",
        return_value={"usuario_id": 700001, "usuario_nome": "Gestor IAM"},
    ):
        return visao.as_view({"post": acao})(
            requisicao, **({"pk": pk} if pk else {}),
        )


def _falhar_apos_evento(original, tipo_alvo):
    def registrar_e_falhar(coleta, ator, tipo_evento, *args, **kwargs):
        resultado = original(coleta, ator, tipo_evento, *args, **kwargs)
        if tipo_evento == tipo_alvo:
            raise RuntimeError("falha sintetica de auditoria")
        return resultado
    return registrar_e_falhar


def test_solicitacao_edocs_audita_ator_e_so_envia_apos_commit(
    settings, patriarca, django_capture_on_commit_callbacks,
):
    with patch.object(edocs_mensal, "signature") as tarefa:
        with django_capture_on_commit_callbacks(execute=True):
            resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {
                "ano": 2024, "mes": 9, "criado_por_id": 999, "revisao": 999,
            })
            tarefa.assert_not_called()
        assert resposta.status_code == 202, resposta.data
        coleta = ColetaMensalEdocs.objects.get(pk=resposta.data["id"])
        assert coleta.revisao == 1
        assert coleta.criado_por_id == 700001
        assert coleta.patriarcas_solicitados[0]["id"] == patriarca.pk
        evento = coleta.eventos_auditoria.get()
        assert (evento.tipo_evento, evento.criado_por_nome) == ("SOLICITADA", "Gestor IAM")
        tarefa.assert_called_once_with(
            "pub_institucional.processar_coleta_mensal_edocs", args=(str(coleta.pk),),
        )
        tarefa.return_value.delay.assert_called_once_with()


def test_falha_auditoria_solicitacao_desfaz_competencia_e_nao_envia_tarefa(
    settings, patriarca, django_capture_on_commit_callbacks,
):
    falha = _falhar_apos_evento(edocs_mensal._criar_evento, "SOLICITADA")
    with (
        patch.object(edocs_mensal, "_criar_evento", side_effect=falha),
        patch.object(edocs_mensal, "signature") as tarefa,
        django_capture_on_commit_callbacks(execute=True) as callbacks,
    ):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {"ano": 2024, "mes": 9})
    assert not CompetenciaEdocs.objects.exists()
    assert not ColetaMensalEdocs.objects.exists()
    assert callbacks == []
    tarefa.assert_not_called()


def test_reencaminhar_preserva_revisao_criador_e_audita_novo_ator(
    settings, patriarca, django_capture_on_commit_callbacks,
):
    coleta = edocs_mensal.solicitar_coleta_mensal_edocs(
        ano=2024, mes=9, ator=AtorAuditoriaEdocs(700002, "Criador"), agendar=False,
    )
    with (
        patch.object(edocs_mensal, "signature") as tarefa,
        django_capture_on_commit_callbacks(execute=True),
    ):
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {},
                         acao="reencaminhar", pk=coleta.pk)
    assert resposta.status_code == 202, resposta.data
    coleta.refresh_from_db()
    assert (coleta.revisao, coleta.criado_por_id, coleta.atualizado_por_id) == (1, 700002, 700001)
    assert coleta.eventos_auditoria.get(tipo_evento="REENCAMINHADA").criado_por_id == 700001
    assert ColetaMensalEdocs.objects.count() == 1
    tarefa.return_value.delay.assert_called_once_with()


@pytest.mark.parametrize("situacao", ["EXECUTANDO", "SUCESSO", "ERRO"])
def test_reencaminhar_estado_nao_solicitado_nao_grava_nem_agenda(settings, patriarca, situacao):
    coleta = edocs_mensal.solicitar_coleta_mensal_edocs(ano=2024, mes=9, agendar=False)
    ColetaMensalEdocs.objects.filter(pk=coleta.pk).update(situacao=situacao)
    with patch.object(edocs_mensal, "_agendar_processamento") as agendar:
        resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {},
                         acao="reencaminhar", pk=coleta.pk)
    assert resposta.status_code == 409, resposta.data
    assert coleta.eventos_auditoria.count() == 1
    agendar.assert_not_called()


def test_reencaminhar_uuid_inexistente_retorna_404(settings):
    resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {},
                     acao="reencaminhar", pk=uuid4())
    assert resposta.status_code == 404
    assert not ColetaMensalEdocs.objects.exists()


def test_falha_auditoria_reencaminhamento_preserva_ator_e_nao_agenda(
    settings, patriarca, django_capture_on_commit_callbacks,
):
    coleta = edocs_mensal.solicitar_coleta_mensal_edocs(
        ano=2024, mes=9, ator=AtorAuditoriaEdocs(700002, "Criador"), agendar=False,
    )
    falha = _falhar_apos_evento(edocs_mensal._criar_evento, "REENCAMINHADA")
    with (
        patch.object(edocs_mensal, "_criar_evento", side_effect=falha),
        patch.object(edocs_mensal, "signature") as tarefa,
        django_capture_on_commit_callbacks(execute=True) as callbacks,
    ):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", {},
                  acao="reencaminhar", pk=coleta.pk)
    coleta.refresh_from_db()
    assert coleta.atualizado_por_id == 700002
    assert coleta.eventos_auditoria.count() == 1
    assert callbacks == []
    tarefa.assert_not_called()


@pytest.mark.parametrize("dados", [{"ano": 2024, "mes": 13}, {"ano": 2024}])
def test_solicitacao_invalida_nao_grava_competencia(settings, dados):
    resposta = _post(settings, VisaoColetaMensalEdocs, "coletas-mensais-edocs", dados)
    assert resposta.status_code == 400, resposta.data
    assert not CompetenciaEdocs.objects.exists()


def test_falha_final_edocs_preserva_fontes_sem_resultados_ou_implantacao(settings, patriarca):
    settings.PUBLICACOES_IAM_ATIVIDADES_REMOTAS_ATIVAS = False
    coleta = edocs_mensal.solicitar_coleta_mensal_edocs(ano=2024, mes=9, agendar=False)
    falha = _falhar_apos_evento(edocs_mensal._criar_evento, "SUCESSO")
    with patch.object(edocs_mensal, "_criar_evento", side_effect=falha):
        coleta = edocs_mensal.executar_coleta_mensal_edocs(coleta.pk, cliente=ClienteEdocsMensalSimulado())
    assert coleta.situacao == "ERRO"
    assert coleta.fontes_brutas.count() == 5
    assert coleta.resultados_patriarcas.count() == 0
    assert coleta.resultados_organizacoes.count() == 0
    assert not ImplantacaoPatriarcaEdocs.objects.exists()
    assert not MunicipioEdocs.objects.exists()
    assert not coleta.eventos_auditoria.filter(tipo_evento="SUCESSO").exists()
    assert coleta.eventos_auditoria.filter(tipo_evento="ERRO").count() == 1


def test_importacao_eflow_http_preserva_arquivo_ator_e_dois_perfis(settings, patriarca):
    conteudo = _csv()
    resposta = _post(settings, VisaoColetaEflow, "coletas-eflow", {
        "arquivo": SimpleUploadedFile("ensaio.csv", conteudo, content_type="text/csv"),
        "ano_vigencia_inicio": 2024, "mes_vigencia_inicio": 1, "criado_por_id": 999,
    }, multipart=True)
    assert resposta.status_code == 201, resposta.data
    coleta = ColetaEflow.objects.get(pk=resposta.data["id"])
    assert coleta.situacao == "CONCLUIDA"
    assert coleta.criado_por_id == 700001
    assert bytes(coleta.arquivo_conteudo) == conteudo
    assert coleta.arquivo_hash_sha256 == hashlib.sha256(conteudo).hexdigest()
    assert coleta.resultados_calculo.count() == 2
    assert coleta.definicoes.get().patriarca_id == patriarca.pk
    assert set(coleta.eventos_auditoria.values_list("criado_por_id", flat=True)) == {700001}


@pytest.mark.parametrize("nome,status", [("invalido.txt", 400), ("invalido.csv", 201)])
def test_erro_eflow_distingue_transporte_de_snapshot_reprovado(settings, nome, status):
    resposta = _post(settings, VisaoColetaEflow, "coletas-eflow", {
        "arquivo": SimpleUploadedFile(nome, b"invalido", content_type="text/csv"),
        "ano_vigencia_inicio": 2024, "mes_vigencia_inicio": 1,
    }, multipart=True)
    assert resposta.status_code == status, resposta.data
    if status == 400:
        assert not ColetaEflow.objects.exists()
    else:
        coleta = ColetaEflow.objects.get()
        assert resposta.data["situacao"] == coleta.situacao == "FALHOU"
        assert coleta.codigo_erro == "CABECALHO_INVALIDO"
        assert coleta.definicoes.count() == coleta.resultados_calculo.count() == 0
        assert bytes(coleta.arquivo_conteudo) == b"invalido"
        assert set(coleta.eventos_auditoria.values_list("tipo_evento", flat=True)) == {
            "COLETA_INICIADA", "COLETA_FALHOU",
        }


def test_falha_auditoria_inicial_eflow_nao_deixa_snapshot():
    falha = _falhar_apos_evento(eflow._evento, "COLETA_INICIADA")
    with patch.object(eflow, "_evento", side_effect=falha):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            eflow.importar_csv_eflow(
                nome_arquivo="ensaio.csv", conteudo=_csv(), ator=eflow.AtorAuditoriaEflow(700001, "Gestor"),
            )
    assert not ColetaEflow.objects.exists()


@pytest.mark.parametrize("tipo_evento", ["RESULTADOS_CALCULADOS", "COLETA_CONCLUIDA"])
def test_falha_processamento_eflow_preserva_fonte_sem_indicadores_parciais(patriarca, tipo_evento):
    conteudo = _csv()
    falha = _falhar_apos_evento(eflow._evento, tipo_evento)
    with patch.object(eflow, "_evento", side_effect=falha):
        coleta = eflow.importar_csv_eflow(
            nome_arquivo="ensaio.csv", conteudo=conteudo, ator=eflow.AtorAuditoriaEflow(700001, "Gestor"),
        )
    assert coleta.situacao == "FALHOU"
    assert coleta.quantidade_fluxos == 0
    assert coleta.orgaos_maior_quantidade_fluxos == []
    assert coleta.distribuicao_publico_alvo == []
    assert coleta.definicoes.count() == 0
    assert coleta.resultados_calculo.count() == 0
    assert bytes(coleta.arquivo_conteudo) == conteudo
    assert set(coleta.eventos_auditoria.values_list("tipo_evento", flat=True)) == {
        "COLETA_INICIADA", "COLETA_FALHOU",
    }
    coleta.refresh_from_db()
    assert coleta.quantidade_fluxos == 0


def test_falha_na_auditoria_de_erro_eflow_nao_persiste_falhou():
    falha = _falhar_apos_evento(eflow._evento, "COLETA_FALHOU")
    with patch.object(eflow, "_evento", side_effect=falha):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            eflow.importar_csv_eflow(
                nome_arquivo="invalido.csv", conteudo=b"invalido",
                ator=eflow.AtorAuditoriaEflow(700001, "Gestor"),
            )
    coleta = ColetaEflow.objects.get()
    assert coleta.situacao == "EM_PROCESSAMENTO"
    assert coleta.codigo_erro == ""
    assert list(coleta.eventos_auditoria.values_list("tipo_evento", flat=True)) == ["COLETA_INICIADA"]


def test_erro_sql_real_na_conclusao_eflow_nao_contamina_transacao_de_falha(patriarca):
    evento_original = eflow._evento

    def registrar_com_erro_sql(coleta, ator, tipo_evento, *args, **kwargs):
        evento = evento_original(coleta, ator, tipo_evento, *args, **kwargs)
        if tipo_evento == "COLETA_CONCLUIDA":
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        return evento

    with patch.object(eflow, "_evento", side_effect=registrar_com_erro_sql):
        coleta = eflow.importar_csv_eflow(
            nome_arquivo="ensaio.csv", conteudo=_csv(), ator=eflow.AtorAuditoriaEflow(700001, "Gestor"),
        )
    assert coleta.situacao == "FALHOU"
    assert coleta.quantidade_fluxos == coleta.definicoes.count() == coleta.resultados_calculo.count() == 0
    assert coleta.eventos_auditoria.filter(tipo_evento="COLETA_FALHOU").count() == 1


def test_reconciliacao_de_perfis_eflow_desfaz_resultados_se_auditoria_falhar(patriarca):
    ator = eflow.AtorAuditoriaEflow(700001, "Gestor")
    coleta = eflow.importar_csv_eflow(nome_arquivo="ensaio.csv", conteudo=_csv(), ator=ator)
    coleta.resultados_calculo.all().delete()  # Simula snapshot legado sem perfis.
    eventos_anteriores = coleta.eventos_auditoria.count()
    falha = _falhar_apos_evento(eflow._evento, "RESULTADOS_CALCULADOS")
    with patch.object(eflow, "_evento", side_effect=falha):
        with pytest.raises(RuntimeError, match="falha sintetica"):
            eflow.garantir_resultados_calculo_eflow(coleta, ator=ator)
    assert coleta.resultados_calculo.count() == 0
    assert coleta.eventos_auditoria.count() == eventos_anteriores
    coleta.refresh_from_db()
    assert coleta.situacao == "CONCLUIDA"
    assert coleta.quantidade_fluxos == 1


def test_reconciliar_perfis_existentes_e_idempotente_sem_nova_auditoria(patriarca):
    ator = eflow.AtorAuditoriaEflow(700001, "Gestor")
    coleta = eflow.importar_csv_eflow(nome_arquivo="ensaio.csv", conteudo=_csv(), ator=ator)
    ids = set(coleta.resultados_calculo.values_list("pk", flat=True))
    eventos = coleta.eventos_auditoria.count()
    eflow.garantir_resultados_calculo_eflow(coleta, ator=ator)
    assert set(coleta.resultados_calculo.values_list("pk", flat=True)) == ids
    assert coleta.eventos_auditoria.count() == eventos
