"""Matriz E5 de efeitos e rollback dos oito CRUDs auxiliares de Carga."""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.apps import apps
from django.db import connection, transaction
from django.urls import resolve
from rest_framework.test import APIRequestFactory

from apps.carga_org_lot import models, views

pytestmark = pytest.mark.django_db
DECISAO = {"usuario_id": 700001, "usuario_nome": "Gestor IAM"}
OPERACOES = [("post", "create"), ("put", "update"),
             ("patch", "partial_update"), ("delete", "destroy")]
RECURSOS = [
    ("status-carga", "StatusCarga", "StatusCargaViewSet", "strdescricao"),
    ("status-progresso", "StatusProgresso", "StatusProgressoViewSet", "strdescricao"),
    ("tipos-carga", "TipoCarga", "TipoCargaViewSet", "strdescricao"),
    ("cargos-referencia", "CargoReferenciaGlobal", "CargoReferenciaGlobalViewSet", "strnome"),
    ("variacoes-cargo", "VariacaoCargoGlobal", "VariacaoCargoGlobalViewSet", "strdescricao"),
    ("mapeamentos-cargo-patriarca", "MapeamentoCargoPatriarca", "MapeamentoCargoPatriarcaViewSet", "flgativo"),
    ("cargas", "TokenEnvioCarga", "CargaOrgLotViewSet", "strtoken"),
    ("historico-cargas", "DetalheStatusCarga", "HistoricoCargaViewSet", "strmensagem"),
]


def _estado():
    return {modelo._meta.label: list(modelo.objects.order_by("pk").values())
            for modelo in apps.get_app_config("carga_org_lot").get_models()}


@pytest.fixture(params=RECURSOS, ids=[item[0] for item in RECURSOS])
def recurso(request, settings, patriarca, tipo_organograma, status_carga_recebida):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    rota, nome_modelo, nome_visao, campo = request.param
    cargo = models.CargoReferenciaGlobal.objects.create(
        strnome="Cargo de apoio", strchave="cargo-de-apoio", strstatus="CONFIRMADO",
    )
    variacao = models.VariacaoCargoGlobal.objects.create(strdescricao="Base", strchave="base")
    outra_variacao = models.VariacaoCargoGlobal.objects.create(strdescricao="Outra", strchave="outra")
    token = models.TokenEnvioCarga.objects.create(
        strtoken="sintetico-base", idtipocarga=tipo_organograma, idstatusprogresso=patriarca.idstatusprogresso,
    )
    entradas = {
        "StatusCarga": {"idstatuscarga": 50, "strdescricao": "Alvo", "flgsucesso": 0},
        "StatusProgresso": {"idstatusprogresso": 50, "strdescricao": "Alvo"},
        "TipoCarga": {"idtipocarga": 50, "strdescricao": "Alvo"},
        "CargoReferenciaGlobal": {"strnome": "Cargo alvo", "strchave": "cargo-alvo"},
        "VariacaoCargoGlobal": {"strdescricao": "Variação alvo", "strchave": "variacao-alvo"},
        "MapeamentoCargoPatriarca": {
            "idpatriarca": patriarca, "idvariacaocargo": variacao, "idcargoreferencia": cargo,
        },
        "TokenEnvioCarga": {
            "strtoken": "sintetico-alvo", "idtipocarga": tipo_organograma,
            "idstatusprogresso": patriarca.idstatusprogresso,
        },
        "DetalheStatusCarga": {
            "idtokenenviocarga": token, "idstatuscarga": status_carga_recebida, "strmensagem": "Alvo",
        },
    }
    modelo = getattr(models, nome_modelo)
    auditavel = hasattr(modelo, "created_by_id")
    alvo = modelo.objects.create(**entradas[nome_modelo], **({
        "created_by_id": 700000, "created_by_name": "Criador anterior",
        "updated_by_id": 700000, "updated_by_name": "Criador anterior",
    } if auditavel else {}))
    if nome_modelo == "TokenEnvioCarga":
        models.DetalheStatusCarga.objects.create(
            idtokenenviocarga=alvo, idstatuscarga=status_carga_recebida, strmensagem="Filho da exclusão",
        )
    dados = {
        "StatusCarga": {"idstatuscarga": 51, "strdescricao": "Novo", "flgsucesso": 1},
        "StatusProgresso": {"idstatusprogresso": 51, "strdescricao": "Novo"},
        "TipoCarga": {"idtipocarga": 51, "strdescricao": "Novo"},
        "CargoReferenciaGlobal": {"strnome": "Cargo novo"},
        "VariacaoCargoGlobal": {"strdescricao": "Variação nova"},
        "MapeamentoCargoPatriarca": {
            "idpatriarca_id": patriarca.pk, "idvariacaocargo_id": outra_variacao.pk,
            "idcargoreferencia_id": cargo.pk, "flgativo": False,
        },
        "TokenEnvioCarga": {
            "strtoken": "sintetico-novo", "idtipocarga_id": tipo_organograma.pk,
            "idstatusprogresso_id": patriarca.idstatusprogresso_id,
        },
        "DetalheStatusCarga": {
            "idtokenenviocarga_id": token.pk, "idstatuscarga_id": status_carga_recebida.pk,
            "strmensagem": "Mensagem nova",
        },
    }[nome_modelo]
    return SimpleNamespace(
        rota=rota, modelo=modelo, visao=getattr(views, nome_visao), alvo=alvo,
        dados=dados, campo=campo, auditavel=auditavel,
    )


def _executar(recurso, metodo, acao, dados=None, *, ao_autorizar=None, cabecalhos=None):
    caminho = f"/api/carga-org-lot/{recurso.rota}/"
    if acao != "create":
        caminho += f"{recurso.alvo.pk}/"
    assert resolve(caminho).func.cls is recurso.visao
    entrada = dict(recurso.dados if dados is None else dados)
    if acao != "create" and not recurso.auditavel and dados is None:
        entrada[recurso.modelo._meta.pk.name] = recurso.alvo.pk
    requisicao = getattr(APIRequestFactory(), metodo)(caminho, entrada, format="json", **(cabecalhos or {}))
    requisicao.COOKIES["gpp_session_CARGA_ORG_LOT"] = "sessao-sintetica"
    with patch("apps.carga_org_lot.permissoes_iam.decidir_acesso_remoto",
               return_value=DECISAO, side_effect=ao_autorizar) as decidir:
        resposta = recurso.visao.as_view({metodo: acao})(
            requisicao, **({"pk": recurso.alvo.pk} if acao != "create" else {}),
        )
    assert decidir.call_count == 1
    assert decidir.call_args.kwargs["permissao"] == recurso.visao.permission_map[acao]
    return resposta


@pytest.mark.parametrize("metodo,acao", OPERACOES)
def test_crud_autorizado_preserva_ator_e_criador_quando_disponiveis(recurso, metodo, acao):
    dados = {**recurso.dados, "created_by_id": 999, "created_by_name": "Forjado",
             "updated_by_id": 999, "updated_by_name": "Forjado"}
    if acao != "create" and not recurso.auditavel:
        dados[recurso.modelo._meta.pk.name] = recurso.alvo.pk
    resposta = _executar(recurso, metodo, acao, dados)
    if acao == "destroy":
        assert resposta.status_code == 204
        assert not recurso.modelo.objects.filter(pk=recurso.alvo.pk).exists()
        return
    assert resposta.status_code == (201 if acao == "create" else 200), resposta.data
    pk = resposta.data[recurso.modelo._meta.pk.name]
    gravado = recurso.modelo.objects.get(pk=pk)
    assert getattr(gravado, recurso.campo) == recurso.dados[recurso.campo]
    if recurso.auditavel:
        assert gravado.created_by_id == (700001 if acao == "create" else 700000)
        assert (gravado.updated_by_id, gravado.updated_by_name) == (700001, "Gestor IAM")
    if recurso.modelo is models.TokenEnvioCarga:
        assert "strtoken" not in resposta.data
        assert "sintetico" not in str(resposta.data)


@pytest.mark.parametrize("metodo,acao", OPERACOES)
def test_falha_apos_gravacao_ou_cascata_desfaz_crud(recurso, metodo, acao):
    anterior = _estado()
    nome = "delete" if acao == "destroy" else "save"
    original = getattr(recurso.modelo, nome)

    def gravar_e_falhar(instancia, *args, **kwargs):
        original(instancia, *args, **kwargs)
        raise RuntimeError("Falha sintética após a mutação")

    with patch.object(recurso.modelo, nome, gravar_e_falhar):
        with pytest.raises(RuntimeError):
            _executar(recurso, metodo, acao)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo,acao", OPERACOES)
def test_falha_ao_construir_resposta_desfaz_crud(recurso, metodo, acao):
    anterior = _estado()
    with patch("rest_framework.response.Response.__init__", side_effect=RuntimeError("Falha da resposta")):
        with pytest.raises(RuntimeError):
            _executar(recurso, metodo, acao)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo,acao", OPERACOES[:3])
def test_falha_ao_representar_dados_desfaz_crud(recurso, metodo, acao):
    anterior = _estado()
    with patch.object(recurso.visao.serializer_class, "to_representation", side_effect=RuntimeError("Falha do corpo")):
        with pytest.raises(RuntimeError):
            _executar(recurso, metodo, acao)
    assert _estado() == anterior


@pytest.mark.parametrize("metodo,acao", OPERACOES[:3])
def test_entrada_invalida_nao_altera_dados(recurso, metodo, acao):
    anterior = _estado()
    invalido = "nao-e-booleano" if recurso.campo == "flgativo" else ""
    if recurso.campo == "strtoken":
        invalido = "x" * 201
    dados = {**recurso.dados, recurso.campo: invalido}
    if acao != "create" and not recurso.auditavel:
        dados[recurso.modelo._meta.pk.name] = recurso.alvo.pk
    resposta = _executar(recurso, metodo, acao, dados)
    assert resposta.status_code == 400, resposta.data
    assert recurso.campo in resposta.data["errors"]
    assert _estado() == anterior


@pytest.mark.parametrize("recurso", RECURSOS[:3], indirect=True, ids=[item[0] for item in RECURSOS[:3]])
@pytest.mark.parametrize("metodo,acao", OPERACOES[1:3])
@pytest.mark.parametrize("destino_existente", [False, True])
def test_catalogo_nao_permite_reenderecar_identificador(recurso, metodo, acao, destino_existente):
    if destino_existente:
        recurso.modelo.objects.create(
            pk=51, strdescricao="Outro registro", **({"flgsucesso": 0} if recurso.modelo is models.StatusCarga else {}),
        )
    anterior = _estado()
    resposta = _executar(recurso, metodo, acao, recurso.dados)
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


@pytest.mark.parametrize("recurso", RECURSOS[4:], indirect=True, ids=[item[0] for item in RECURSOS[4:]])
@pytest.mark.parametrize("metodo,acao", OPERACOES[:3])
def test_vinculo_inexistente_recusado_sem_efeitos(recurso, metodo, acao):
    anterior = _estado()
    campo = {
        models.VariacaoCargoGlobal: "idcargoreferencia_id",
        models.MapeamentoCargoPatriarca: "idcargoreferencia_id",
        models.TokenEnvioCarga: "idtipocarga_id",
        models.DetalheStatusCarga: "idstatuscarga_id",
    }[recurso.modelo]
    resposta = _executar(recurso, metodo, acao, {**recurso.dados, campo: 999999})
    assert resposta.status_code == 400, resposta.data
    assert _estado() == anterior


def test_exclusao_respeita_protecao_ou_cascata_e_preserva_pais(recurso):
    modelo = recurso.modelo
    alvo = recurso.alvo
    if modelo is models.StatusCarga:
        models.DetalheStatusCarga.objects.create(
            idtokenenviocarga=models.TokenEnvioCarga.objects.first(), idstatuscarga=alvo, strmensagem="Vínculo",
        )
    elif modelo in {models.StatusProgresso, models.TipoCarga}:
        token = models.TokenEnvioCarga.objects.first()
        setattr(token, "idstatusprogresso" if modelo is models.StatusProgresso else "idtipocarga", alvo)
        token.save()
    elif modelo is models.CargoReferenciaGlobal:
        models.VariacaoCargoGlobal.objects.create(
            strdescricao="Vinculada", strchave="vinculada", idcargoreferencia=alvo,
        )
    elif modelo is models.VariacaoCargoGlobal:
        models.MapeamentoCargoPatriarca.objects.create(
            idpatriarca=models.Patriarca.objects.first(), idvariacaocargo=alvo,
            idcargoreferencia=models.CargoReferenciaGlobal.objects.first(),
        )
    anterior = _estado()
    resposta = _executar(recurso, "delete", "destroy")
    if modelo in {models.StatusCarga, models.StatusProgresso, models.TipoCarga,
                  models.CargoReferenciaGlobal, models.VariacaoCargoGlobal}:
        assert resposta.status_code == 400
        assert _estado() == anterior
    else:
        assert resposta.status_code == 204
        assert not modelo.objects.filter(pk=alvo.pk).exists()
        if modelo is models.TokenEnvioCarga:
            assert not models.DetalheStatusCarga.objects.filter(idtokenenviocarga_id=alvo.pk).exists()
        for pai in (models.Patriarca, models.TipoCarga, models.StatusCarga,
                    models.CargoReferenciaGlobal, models.VariacaoCargoGlobal):
            assert list(pai.objects.order_by("pk").values()) == anterior[pai._meta.label]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("falha_resposta", [False, True])
def test_decisao_fora_da_transacao_e_callbacks_somente_apos_commit(recurso, falha_resposta):
    assert connection.settings_dict["NAME"] == "test_gpp_plataform"
    etapas = []
    anterior = _estado()
    salvar = recurso.modelo.save

    def autorizar(*args, **kwargs):
        etapas.append(("iam", connection.in_atomic_block))
        return DECISAO

    def gravar(instancia, *args, **kwargs):
        salvar(instancia, *args, **kwargs)
        etapas.append(("gravar", connection.in_atomic_block))
        transaction.on_commit(lambda: etapas.append(("callback", connection.in_atomic_block)))

    with patch.object(recurso.modelo, "save", gravar):
        if falha_resposta:
            with patch("rest_framework.response.Response.__init__", side_effect=RuntimeError("Resposta")):
                with pytest.raises(RuntimeError):
                    _executar(recurso, "post", "create", ao_autorizar=autorizar)
        else:
            assert _executar(recurso, "post", "create", ao_autorizar=autorizar).status_code == 201
    assert etapas[:2] == [("iam", False), ("gravar", True)]
    if falha_resposta:
        assert len(etapas) == 2
        assert _estado() == anterior
    else:
        assert etapas[2:] == [("callback", False)]
