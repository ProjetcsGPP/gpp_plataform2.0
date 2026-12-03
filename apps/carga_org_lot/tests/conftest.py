# apps/carga_org_lot/tests/conftest.py
"""
Conftest local para a app carga_org_lot.

Reutiliza os helpers do conftest de accounts e os
client_* fixtures já disponíveis naquele escopo.

IMPORTANTE: O fixture autouse _ensure_base_data do conftest de accounts
NÃO se propaga automaticamente para apps irmãs — o pytest só carrega
conftest.py dos diretórios pai do arquivo de teste, nunca de apps irmãs.
Por isso declaramos _ensure_base_data_carga (autouse) aqui, que chama
_bootstrap_all() explicitamente antes de cada teste desta app.

Fixtures exportadas:
  gestor_carga_lot        — User com Role pk=6 (GESTOR_CARGA)
  client_gestor_carga_lot — APIClient autenticado como GESTOR_CARGA
  usuario_sem_role_carga  — User sem nenhuma role
  client_sem_role_carga   — APIClient SEM autenticação (sem token/sessão),
                            pois o login é bloqueado (reason=no_role) →
                            a API retorna 401 em vez de 403.
  client_anonimo_carga    — APIClient sem autenticação (anônimo puro)
  client_portal_admin     — APIClient autenticado como PORTAL_ADMIN
                            (bypass completo de roles — is_portal_admin=True)
"""
from uuid import uuid4

import pytest
from django.db import connection
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts.tests.conftest import (_assign_role, _bootstrap_all,
                                          _make_authenticated_client,
                                          _make_user)
from apps.carga_org_lot.models import (Patriarca, StatusCarga, StatusProgresso,
                                       TipoCarga, TokenEnvioCarga)


@pytest.fixture(autouse=True)
def _ensure_base_data_carga(db):
    """
    Garante que ClassificacaoUsuario, Aplicacao, Role e demais dados base
    existam no banco de teste antes de cada teste desta app.

    Necessário porque o _ensure_base_data (autouse) definido em
    apps/accounts/tests/conftest.py só é ativado automaticamente
    para testes dentro de apps/accounts/tests/ — não para apps irmãs.
    """
    _bootstrap_all()


@pytest.fixture
def status_novo(db):
    return StatusProgresso.objects.create(
        idstatusprogresso=1,
        strdescricao="Novo",
    )


@pytest.fixture
def status_processando(db):
    return StatusProgresso.objects.create(
        idstatusprogresso=2,
        strdescricao="Em progresso",
    )


@pytest.fixture
def tipo_organograma(db):
    return TipoCarga.objects.create(
        idtipocarga=3,
        strdescricao="Organograma",
    )


@pytest.fixture
def tipo_lotacao(db):
    return TipoCarga.objects.create(
        idtipocarga=4,
        strdescricao="Lotações",
    )


@pytest.fixture
def status_carga_recebida(db):
    return StatusCarga.objects.create(
        idstatuscarga=1,
        strdescricao="Recebida",
        flgsucesso=0,
    )


@pytest.fixture
def patriarca(status_novo):
    return Patriarca.objects.create(
        idexternopatriarca=uuid4(),
        strsiglapatriarca="PMVV",
        strnome="Prefeitura Municipal de Vila Velha",
        datcriacao=timezone.now(),
        idstatusprogresso=status_novo,
    )


@pytest.fixture
def carga(status_processando, tipo_organograma):
    return TokenEnvioCarga.objects.create(
        strtoken="credencial-que-nao-pode-ser-exposta",
        idtipocarga=tipo_organograma,
        idstatusprogresso=status_processando,
    )


@pytest.fixture(autouse=True)
def _clean_carga_org_lot_tables(_ensure_base_data_carga):
    """
    Isola as tabelas do schema ``carga_org_lot`` entre os testes.

    O ``flush`` padrão do Django inspeciona apenas o search path principal e
    não encontra de forma confiável tabelas cujo ``db_table`` contém o schema
    explicitamente. A limpeza manual evita vazamento de registros no banco de
    teste reutilizado por ``--reuse-db``.
    """
    from apps.carga_org_lot.models import (AlternativaResolucaoValidacao,
                                           CargoReferenciaGlobal,
                                           CasoValidacaoImportacao,
                                           ConjuntoLotacao, DetalheStatusCarga,
                                           EnvioOrganogramaProdest,
                                           EventoIntegracaoProdest,
                                           HistoricoConjuntoLotacao,
                                           HistoricoProcessoCargaInicial,
                                           ImportacaoPlanilha, ItemLotacao,
                                           ItemLotacaoImportado,
                                           ItemOrganograma,
                                           MapeamentoCargoPatriarca,
                                           OcorrenciaCargoImportacao,
                                           OcorrenciaValidacaoImportacao,
                                           Patriarca, ProcessoCargaInicial,
                                           RelatorioValidacaoImportacao,
                                           ResolucaoValidacao, StatusCarga,
                                           StatusProgresso, TipoCarga,
                                           TokenEnvioCarga,
                                           VariacaoCargoGlobal)

    def clean():
        assert connection.settings_dict["NAME"] == "test_gpp_plataform"
        DetalheStatusCarga.objects.all().delete()
        TokenEnvioCarga.objects.all().delete()
        EventoIntegracaoProdest.objects.all().delete()
        EnvioOrganogramaProdest.objects.all().delete()
        ResolucaoValidacao.objects.all().delete()
        AlternativaResolucaoValidacao.objects.all().delete()
        CasoValidacaoImportacao.objects.all().delete()
        ItemLotacao.objects.all().delete()
        ItemLotacaoImportado.objects.all().delete()
        MapeamentoCargoPatriarca.objects.all().delete()
        OcorrenciaCargoImportacao.objects.all().delete()
        OcorrenciaValidacaoImportacao.objects.all().delete()
        RelatorioValidacaoImportacao.objects.all().delete()
        HistoricoConjuntoLotacao.objects.all().delete()
        ItemOrganograma.objects.all().delete()
        ImportacaoPlanilha.objects.filter(
            idimportacaoorganograma__isnull=False
        ).delete()
        ConjuntoLotacao.objects.update(idconjuntoanterior=None)
        ConjuntoLotacao.objects.all().delete()
        ImportacaoPlanilha.objects.all().delete()
        HistoricoProcessoCargaInicial.objects.all().delete()
        ProcessoCargaInicial.objects.all().delete()
        # Exclusão física somente para limpeza controlada do banco de testes,
        # depois dos dependentes. O delete público do modelo agora é lógico.
        Patriarca.objects.all()._raw_delete(using="default")  # pylint: disable=protected-access
        VariacaoCargoGlobal.objects.all().delete()
        CargoReferenciaGlobal.objects.all().delete()
        StatusCarga.objects.all().delete()
        TipoCarga.objects.all().delete()
        StatusProgresso.objects.all().delete()

    clean()
    yield
    clean()


@pytest.fixture
def gestor_carga_lot(db):
    """Usuário com perfil GESTOR_CARGA (Role pk=6, CARGA_ORG_LOT)."""
    user = _make_user("gestor_carga_lot_test")
    _assign_role(user, role_pk=6)
    return user


@pytest.fixture
def client_gestor_carga_lot(db, gestor_carga_lot):
    """APIClient autenticado como GESTOR_CARGA via sessão Django real."""
    client, resp = _make_authenticated_client("gestor_carga_lot_test", "CARGA_ORG_LOT")
    assert resp.status_code == 200, (
        f"Falha no login do GESTOR_CARGA: status={resp.status_code} data={resp.data}"
    )
    return client


@pytest.fixture
def usuario_sem_role_carga(db):
    """Usuário sem nenhuma role — acesso negado em todos os endpoints."""
    return _make_user("sem_role_carga_test")


@pytest.fixture
def client_sem_role_carga(db, usuario_sem_role_carga):
    """
    APIClient sem autenticação válida.

    O login de um usuário sem role em CARGA_ORG_LOT é bloqueado pelo
    middleware (reason=no_role), portanto a sessão nunca é criada e a
    API retorna 401 (não autenticado) — não 403 (autenticado, sem permissão).

    Os testes de TestSemRole devem verificar 401 | 403 para cobrir ambos
    os cenários (usuário sem role vs. usuário sem autenticação).
    """
    return APIClient()  # sem credenciais — garante 401 nos endpoints


@pytest.fixture
def client_anonimo_carga():
    """APIClient sem autenticação."""
    return APIClient()


@pytest.fixture
def client_portal_admin(db):
    """
    APIClient autenticado como PORTAL_ADMIN.

    PORTAL_ADMIN tem is_portal_admin=True no middleware, o que faz
    _check_carga_role() retornar imediatamente sem verificar roles.
    Usado em TestPortalAdminBypass para garantir que o bypass funciona.
    """
    user = _make_user("portal_admin_carga_test")
    # Role pk=1 é PORTAL_ADMIN conforme _bootstrap_all()
    _assign_role(user, role_pk=1)
    client, resp = _make_authenticated_client("portal_admin_carga_test", "PORTAL")
    assert resp.status_code == 200, (
        f"Falha no login do PORTAL_ADMIN: status={resp.status_code} data={resp.data}"
    )
    return client
