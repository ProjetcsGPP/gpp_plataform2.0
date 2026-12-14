"""Exclusão lógica global: identidade preservada, auditoria e acesso revogado."""

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from importlib import import_module
from threading import Barrier
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from django.contrib import admin
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.models import AnonymousUser
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, close_old_connections, connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts.models import (
    AccountsSession, Aplicacao, EventoAuditoriaUsuario, UserAuthzState, UserProfile, UserRole,
)
from apps.accounts.policies import UserPolicy
from apps.accounts.serializers import UserProfileSerializer
from apps.accounts.services import decisao_interna
from apps.accounts.services.authorization_service import AuthorizationService
from apps.accounts.services.exclusao_usuario import excluir_usuario, excluir_usuarios
from apps.accounts.tests.factories import make_role, make_user, make_user_role

pytestmark = pytest.mark.django_db

OPERACOES_GESTAO_USUARIO = [
    ("can_create_user", "user_can_create_users", None),
    ("can_edit_user", "user_can_edit_users", None),
    ("can_create_user_in_application", "user_can_create_user_in_application", "aplicacao"),
    ("can_edit_target_user", "user_can_edit_target_user", "alvo"),
    ("can_manage_target_user", "user_can_manage_target_user", "alvo"),
]


@pytest.fixture
def contas():
    autor = make_user(is_superuser=True, is_staff=True, first_name="Autor", last_name="do ensaio")
    alvo = make_user()
    for codigo in ("PORTAL", "CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI"):
        aplicacao, _ = Aplicacao.objects.get_or_create(
            codigointerno=codigo, defaults={"nomeaplicacao": codigo},
        )
        role = make_role(aplicacao=aplicacao)
        make_user_role(user=alvo, role=role)
        AccountsSession.objects.create(
            user=alvo, session_key=f"sessao-sintetica-{codigo}", app_context=codigo,
            session_cookie_name=f"gpp_session_{codigo}", expires_at=timezone.now() + timedelta(hours=1),
        )
    return autor, alvo


def _estado(alvo):
    return (
        get_user_model().objects.filter(pk=alvo.pk).values().get(),
        UserProfile.objects.filter(pk=alvo.pk).values().get(),
        list(AccountsSession.objects.filter(user=alvo).order_by("pk").values()),
        list(EventoAuditoriaUsuario.objects.order_by("pk").values()),
        list(UserAuthzState.objects.filter(user=alvo).values()),
    )


def test_exclusao_preserva_conta_vinculos_e_audita_autor_e_sessoes(contas, django_capture_on_commit_callbacks, caplog):
    autor, alvo = contas
    vinculos = list(UserRole.objects.filter(user=alvo).order_by("pk").values())
    with django_capture_on_commit_callbacks(execute=True):
        perfil = excluir_usuario(usuario_id=alvo.pk, ator=autor)
    alvo.refresh_from_db()
    assert not alvo.is_active
    assert perfil.excluido
    assert perfil.data_exclusao is not None
    assert (perfil.excluido_por_id, perfil.excluido_por_nome) == (autor.pk, "Autor do ensaio")
    assert list(UserRole.objects.filter(user=alvo).order_by("pk").values()) == vinculos
    assert AccountsSession.objects.filter(user=alvo).count() == 4
    assert not AccountsSession.objects.filter(user=alvo, revoked=False).exists()
    evento = EventoAuditoriaUsuario.objects.get(usuario_id=alvo.pk)
    assert evento.criado_por_id == autor.pk
    assert evento.criado_por_nome == "Autor do ensaio"
    assert evento.antes["is_active"] is True
    assert evento.antes["excluido"] is False
    assert evento.depois["excluido"] is True
    assert evento.depois["data_exclusao"] == perfil.data_exclusao.isoformat()
    assert evento.sessoes_revogadas == 4
    assert "sessao-sintetica" not in str(evento.antes) + str(evento.depois) + caplog.text


def test_repeticao_preserva_primeiro_autor_e_data_sem_duplicar_auditoria(contas):
    autor, alvo = contas
    primeiro = excluir_usuario(usuario_id=alvo.pk, ator=autor)
    outro = make_user(is_superuser=True)
    segundo = excluir_usuario(usuario_id=alvo.pk, ator=outro)
    assert (primeiro.data_exclusao, primeiro.excluido_por_id) == (segundo.data_exclusao, segundo.excluido_por_id)
    assert EventoAuditoriaUsuario.objects.filter(usuario_id=alvo.pk).count() == 1


@pytest.mark.parametrize("lote", [False, True])
def test_falha_de_log_pos_commit_nao_invalida_exclusao_confirmada(
    contas, lote, django_capture_on_commit_callbacks,
):
    autor, alvo = contas
    ids = [alvo.pk, make_user().pk] if lote else [alvo.pk]
    with patch(
        "apps.accounts.services.exclusao_usuario.logger.info", side_effect=RuntimeError("log indisponivel"),
    ) as log:
        with django_capture_on_commit_callbacks(execute=True) as callbacks:
            excluir_usuarios(usuarios_ids=ids, ator=autor)
    # gpp.security é compartilhado: a invalidação também emite INFO.
    # Conferir a falha na mensagem de exclusão, não contar todos os logs.
    exclusoes = [chamada for chamada in log.call_args_list
                 if chamada.args[0].startswith("IAM_USUARIO_EXCLUIDO ")]
    assert len(exclusoes) == len(ids)
    assert {chamada.args[1] for chamada in exclusoes} == set(ids)
    assert len(callbacks) == len(ids)
    assert not get_user_model().objects.filter(pk__in=ids, is_active=True).exists()
    assert UserProfile.objects.filter(pk__in=ids, excluido=True).count() == len(ids)
    assert EventoAuditoriaUsuario.objects.filter(usuario_id__in=ids).count() == len(ids)


@pytest.mark.parametrize("lote", [False, True])
def test_admin_exclui_por_update_e_confirmacao_nao_anuncia_cascata(contas, lote):
    autor, alvo = contas
    requisicao = APIRequestFactory().post("/admin/auth/user/")
    requisicao.user = autor
    administrador = admin.site._registry[get_user_model()]  # pylint: disable=protected-access
    _objetos, totais, permissoes, protegidos = administrador.get_deleted_objects([alvo], requisicao)
    assert sum(totais.values()) == 1
    assert not permissoes and not protegidos
    if lote:
        administrador.delete_queryset(requisicao, get_user_model().objects.filter(pk=alvo.pk))
    else:
        administrador.delete_model(requisicao, alvo)
    assert get_user_model().objects.filter(pk=alvo.pk).exists()
    assert UserProfile.objects.get(pk=alvo.pk).excluido
    assert EventoAuditoriaUsuario.objects.get(usuario_id=alvo.pk).origem == "ADMIN_USUARIO"


def test_admin_http_individual_e_lote_nao_apagam_relacoes(contas, client):
    autor, alvo = contas
    client.force_login(autor)
    resposta = client.post(f"/admin/auth/user/{alvo.pk}/delete/", {"post": "yes"})
    assert resposta.status_code == 302
    assert UserProfile.objects.get(pk=alvo.pk).excluido
    outro = make_user()
    resposta = client.post("/admin/auth/user/", {
        "action": "delete_selected", "_selected_action": [str(outro.pk)], "post": "yes",
    })
    assert resposta.status_code == 302
    assert UserProfile.objects.get(pk=outro.pk).excluido
    assert get_user_model().objects.filter(pk__in=[alvo.pk, outro.pk]).count() == 2


@pytest.mark.parametrize("perfil", [False, True])
@pytest.mark.parametrize("lote", [False, True])
def test_orm_recusa_exclusao_fisica_inclusive_em_lote(contas, perfil, lote):
    _autor, alvo = contas
    modelo = UserProfile if perfil else get_user_model()
    consulta = modelo.objects.filter(pk=alvo.pk)
    with pytest.raises(ValidationError, match="fisicamente"), transaction.atomic():
        (consulta if lote else consulta.get()).delete()
    assert get_user_model().objects.filter(pk=alvo.pk).exists()
    assert AccountsSession.objects.filter(user=alvo).count() == 4


@pytest.mark.parametrize("sql", [False, True])
def test_falha_de_auditoria_desfaz_exclusao_e_revogacao(contas, sql, django_capture_on_commit_callbacks):
    autor, alvo = contas
    anterior = _estado(alvo)
    salvar = EventoAuditoriaUsuario.save

    def gravar_e_falhar(evento, *args, **kwargs):
        salvar(evento, *args, **kwargs)
        if sql:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1 / 0")
        raise RuntimeError("falha sintetica apos auditoria")

    with django_capture_on_commit_callbacks(execute=True) as callbacks:
        with patch.object(EventoAuditoriaUsuario, "save", gravar_e_falhar):
            with pytest.raises(DatabaseError if sql else RuntimeError):
                excluir_usuario(usuario_id=alvo.pk, ator=autor)
    assert _estado(alvo) == anterior
    assert callbacks == []


def test_lote_e_atomico_se_ultima_auditoria_falhar(contas):
    autor, alvo = contas
    outro = make_user()
    salvar = EventoAuditoriaUsuario.save
    anterior = _estado(alvo)

    def gravar_e_falhar(evento, *args, **kwargs):
        salvar(evento, *args, **kwargs)
        if evento.usuario_id == outro.pk:
            raise RuntimeError("falha sintetica no ultimo evento")

    with patch.object(EventoAuditoriaUsuario, "save", gravar_e_falhar):
        with pytest.raises(RuntimeError):
            excluir_usuarios(usuarios_ids=[alvo.pk, outro.pk], ator=autor)
    assert _estado(alvo) == anterior
    assert not UserProfile.objects.get(pk=outro.pk).excluido


def test_sem_permissao_e_autor_inativo_nao_excluem(contas):
    autor, alvo = contas
    anterior = _estado(alvo)
    sem_permissao = make_user()
    for ator in (sem_permissao, None):
        with pytest.raises(PermissionDenied):
            excluir_usuario(usuario_id=alvo.pk, ator=ator)
    autor.is_active = False
    autor.save(update_fields=["is_active"])
    with pytest.raises(PermissionDenied):
        excluir_usuario(usuario_id=alvo.pk, ator=autor)
    assert _estado(alvo) == anterior


def test_excluido_nao_pode_logar_ou_reativar_por_save_ou_serializer(contas):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    alvo.refresh_from_db()
    assert authenticate(username=alvo.username, password="TestPass@2026") is None
    assert not AuthorizationService(alvo).can("qualquer_permissao")
    alvo.is_active = True
    with pytest.raises(ValidationError, match="reativado"):
        alvo.save(update_fields=["is_active"])
    perfil = UserProfile.objects.get(pk=alvo.pk)
    serializador = UserProfileSerializer(
        perfil, data={"excluido": False, "excluido_por_id": autor.pk + 1}, partial=True,
    )
    assert serializador.is_valid(), serializador.errors
    assert serializador.validated_data == {}
    perfil.excluido = False
    with pytest.raises(ValidationError, match="reescritos"):
        perfil.save()


def test_orm_nao_pode_marcar_exclusao_sem_servico_auditado(contas):
    _autor, alvo = contas
    perfil = alvo.profile
    perfil.excluido = True
    with pytest.raises(ValidationError, match="serviço auditado"):
        perfil.save()
    assert not UserProfile.objects.get(pk=alvo.pk).excluido
    assert not EventoAuditoriaUsuario.objects.filter(usuario_id=alvo.pk).exists()


@pytest.mark.parametrize("privilegio", ["SUPERUSUARIO", "PORTAL_ADMIN"])
@pytest.mark.parametrize("metodo_politica,metodo_servico,argumento", OPERACOES_GESTAO_USUARIO)
def test_exclusao_recusa_atalhos_administrativos_mesmo_com_cache(
    contas, privilegio, metodo_politica, metodo_servico, argumento,
):
    autor, alvo = contas
    aplicacao = Aplicacao.objects.get(codigointerno="PORTAL")
    if privilegio == "PORTAL_ADMIN":
        autor.is_superuser = False
        autor.save(update_fields=["is_superuser"])
        make_user_role(user=autor, role=make_role(codigoperfil="PORTAL_ADMIN", aplicacao=aplicacao))
    politica = UserPolicy(autor)
    servico = AuthorizationService(autor)
    argumentos = {None: (), "aplicacao": (aplicacao,), "alvo": (alvo,)}[argumento]
    assert getattr(politica, metodo_politica)(*argumentos) is True
    assert getattr(servico, metodo_servico)(*argumentos) is True
    excluir_usuario(usuario_id=autor.pk, ator=make_user(is_superuser=True))
    autor.refresh_from_db()
    # A política/serviço já tinham sido usados: cache de admin não pode liberar.
    assert getattr(politica, metodo_politica)(*argumentos) is False
    assert getattr(servico, metodo_servico)(*argumentos) is False


@pytest.mark.parametrize("anonimo", [None, AnonymousUser()])
@pytest.mark.parametrize("metodo_politica,metodo_servico,argumento", OPERACOES_GESTAO_USUARIO)
def test_gestao_de_usuario_recusa_identidade_anonima(
    contas, anonimo, metodo_politica, metodo_servico, argumento,
):
    _autor, alvo = contas
    aplicacao = Aplicacao.objects.get(codigointerno="PORTAL")
    argumentos = {None: (), "aplicacao": (aplicacao,), "alvo": (alvo,)}[argumento]
    assert getattr(UserPolicy(anonimo), metodo_politica)(*argumentos) is False
    assert getattr(AuthorizationService(anonimo), metodo_servico)(*argumentos) is False


def test_admin_nao_oferece_reativacao_da_conta_excluida(contas):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    requisicao = APIRequestFactory().get("/admin/auth/user/")
    requisicao.user = autor
    administrador = admin.site._registry[get_user_model()]  # pylint: disable=protected-access
    assert "is_active" in administrador.get_readonly_fields(requisicao, alvo)
    assert "is_active" not in administrador.get_form(requisicao, alvo).base_fields


@pytest.mark.parametrize("aplicacao", ["PORTAL", "CARGA_ORG_LOT", "PUB_INSTITUCIONAL", "ACOES_PNGI"])
def test_sessao_de_todas_as_apps_fica_invalida(contas, aplicacao):
    autor, alvo = contas
    cliente = APIClient()
    cliente.cookies[f"gpp_session_{aplicacao}"] = f"sessao-sintetica-{aplicacao}"
    assert cliente.get("/api/accounts/me/", HTTP_X_APP_CODE=aplicacao).status_code == 200
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    resposta = cliente.get("/api/accounts/me/", HTTP_X_APP_CODE=aplicacao)
    assert resposta.status_code == 401
    login = cliente.post("/api/accounts/login/", {
        "identifier": alvo.username, "password": "TestPass@2026", "app_context": aplicacao,
    }, format="json")
    assert login.status_code == 401


@pytest.mark.parametrize("aplicacao,decidir", [
    ("CARGA_ORG_LOT", decisao_interna.decidir_acesso_carga),
    ("PUB_INSTITUCIONAL", decisao_interna.decidir_acesso_publicacoes),
    ("ACOES_PNGI", decisao_interna.decidir_acesso_acoes),
])
def test_iam_remoto_recusa_sessao_excluida(contas, aplicacao, decidir):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    assert decidir(credenciais={f"gpp_session_{aplicacao}": f"sessao-sintetica-{aplicacao}"},
                   permissao="qualquer_permissao") == {"resultado": "SESSAO_INVALIDA"}


@pytest.mark.parametrize("decidir", [decisao_interna.decidir_atividade_carga,
                                     decisao_interna.decidir_atividade_publicacoes])
def test_atividades_sem_sessao_perdem_autorizacao(contas, decidir):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    assert decidir(usuario_id=alvo.pk, permissao="qualquer_permissao") == {
        "resultado": "NEGADO", "usuario_id": alvo.pk,
    }


@pytest.mark.parametrize("operacao", ["save", "update", "delete", "bulk_update", "upsert", "pk_existente"])
def test_auditoria_nao_pode_ser_alterada_ou_apagada(contas, operacao):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    evento = EventoAuditoriaUsuario.objects.get(usuario_id=alvo.pk)
    with pytest.raises((ValidationError, DatabaseError)), transaction.atomic():
        if operacao == "save":
            evento.save()
        elif operacao == "update":
            EventoAuditoriaUsuario.objects.filter(pk=evento.pk).update(origem="FALSO")
        elif operacao == "delete":
            EventoAuditoriaUsuario.objects.filter(pk=evento.pk).delete()
        elif operacao == "bulk_update":
            EventoAuditoriaUsuario.objects.bulk_update([evento], ["origem"])
        elif operacao == "upsert":
            EventoAuditoriaUsuario.objects.bulk_create([evento], update_conflicts=True,
                                                       update_fields=["origem"], unique_fields=["pk"])
        else:
            duplicado = EventoAuditoriaUsuario.objects.get(pk=evento.pk)
            duplicado._state.adding = True  # pylint: disable=protected-access
            duplicado.save()


def test_reversao_recusa_descartar_auditoria(contas):
    autor, alvo = contas
    excluir_usuario(usuario_id=alvo.pk, ator=autor)
    from django.apps import apps

    migracao = import_module("apps.accounts.migrations.0016_exclusao_logica_usuario")
    with pytest.raises(RuntimeError, match="preservar"):
        migracao.impedir_reversao_com_exclusoes(apps, SimpleNamespace(connection=connection))


@pytest.mark.django_db(transaction=True)
def test_exclusoes_concorrentes_preservam_primeiro_evento(contas):
    autor, alvo = contas
    barreira = Barrier(2)

    def executar():
        close_old_connections()
        try:
            barreira.wait(timeout=10)
            return excluir_usuario(usuario_id=alvo.pk, ator=autor)
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as executor:
        respostas = list(executor.map(lambda _: executar(), range(2)))
    assert respostas[0].data_exclusao == respostas[1].data_exclusao
    assert EventoAuditoriaUsuario.objects.filter(usuario_id=alvo.pk).count() == 1
