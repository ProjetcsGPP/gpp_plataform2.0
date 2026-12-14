"""Guarda do inventário E5; referências de testes não são prova de aceite.

Composição de testes, não contrato/runtime entre apps. Uma rota nova exige
classificação explícita; a matriz dinâmica de negativas, sozinha, não prova
efeitos, auditoria ou autorização por objeto da nova operação.
"""

import ast
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Permission
from django.urls import URLResolver, path
from rest_framework.views import APIView

from apps.accounts.tests.test_mutacoes_dominios_iam import _acoes_mutaveis
from apps.carga_org_lot import urls as urls_carga
from apps.pub_institucional import urls as urls_publicacoes
from apps.pub_institucional.publico import urls as urls_publicas

RAIZ = Path(__file__).resolve().parents[3]
CRUD = (("post", "create"), ("put", "update"), ("patch", "partial_update"), ("delete", "destroy"))


@dataclass(frozen=True)
class GrupoMutacoes:
    codigo: str
    aplicacao: str
    recursos: tuple[str, ...]
    operacoes: tuple[tuple[str, str], ...]
    testes: tuple[str, ...]
    trilha: str
    limite: str


GRUPOS = (
    GrupoMutacoes("C01", "carga_org_lot", ("patriarcas",), CRUD,
                  ("test_atomicidade_cadastros_lotacao", "test_auditoria_edicao_patriarcas",
                   "test_exclusao_logica_patriarcas"),
                  "HistoricoProcessoCargaInicial", "Unicidade entre cadastros distintos e retenção operacional."),
    GrupoMutacoes("C02", "carga_org_lot", (
        "status-carga", "status-progresso", "tipos-carga", "cargos-referencia",
        "variacoes-cargo", "mapeamentos-cargo-patriarca", "cargas", "historico-cargas",
    ), CRUD, ("test_atomicidade_catalogos_legados", "test_auditoria_manutencao"),
        "EventoAuditoriaManutencao", "Trilha HTTP não cobre aprendizado automático, ORM ou SQL privilegiado."),
    GrupoMutacoes("C03", "carga_org_lot", ("importacoes",), (
        *CRUD, ("post", "upload"), ("post", "criar_organograma_inicial"), ("post", "incorporar_lotacao"),
    ), ("test_atomicidade_importacoes", "test_auditoria_exclusao_importacoes", "test_atomicidade_revisao_lotacao"),
        "HistoricoProcessoCargaInicial e ResolucaoValidacao", "Lotação sem aceite funcional externo."),
    GrupoMutacoes("C04", "carga_org_lot", ("conjuntos-lotacao",), (
        ("post", "create"), ("post", "adicionar_importacao"), ("post", "ativar"),
        ("post", "cancelar"), ("post", "homologar"),
    ), ("test_atomicidade_cadastros_lotacao", "test_atomicidade_importacao_adicional"),
        "HistoricoConjuntoLotacao", "Não certifica todas as disputas entre conjuntos distintos."),
    GrupoMutacoes("C05", "carga_org_lot", ("itens-organograma",), CRUD,
                  ("test_atomicidade_organograma", "test_concorrencia_edicao_organograma"),
                  "HistoricoProcessoCargaInicial", "Retenção do histórico e concorrências não ensaiadas."),
    GrupoMutacoes("C06", "carga_org_lot", ("casos-validacao-importacao",), (("post", "resolver"),),
                  ("test_atomicidade_revisao_lotacao", "test_cargos"),
                  "ResolucaoValidacao", "Aprendizado não equivale à trilha HTTP de manutenção dos catálogos."),
    GrupoMutacoes("C07", "carga_org_lot", ("envios-organograma-prodest",), (
        ("post", "create"), ("post", "testar_conexao"), ("post", "consultar_status"),
        ("post", "consultar_relatorio"), ("post", "encerrar_monitoramento"),
    ), ("test_atomicidade_preparacao_envio", "test_despacho_envio_organograma",
        "test_views_prodest", "test_revogacao_atividade"),
        "EventoIntegracaoProdest e workflow", "Resposta externa persistida não deve ser revertida por falha HTTP."),
    GrupoMutacoes("P01", "pub_institucional", ("municipios-edocs",), (
        ("post", "create"), ("patch", "cadastro"), ("patch", "situacao"),
    ), ("test_atomicidade_cadastros",), "EventoAuditoriaMunicipioEdocs", "Retenção e SQL privilegiado."),
    GrupoMutacoes("P02", "pub_institucional", ("patriarcas",), (
        ("patch", "indicador_municipio_sem_edocs"), ("patch", "indicadores_municipais"), ("patch", "selecao_coleta"),
    ), ("test_atomicidade_cadastros", "test_atomicidade_catalogo"),
        "Auditoria municipal e de patriarcas", "Cadastro compartilhado, sem propriedade individual presumida."),
    GrupoMutacoes("P03", "pub_institucional", ("coletas",), (
        ("post", "create"), ("post", "incluir_novos"),
    ), ("test_atomicidade_catalogo", "test_inclusao_lote_patriarcas"),
        "EventoAuditoriaPatriarcaEdocs", "Fonte remota e conclusão podem sobreviver à perda da resposta HTTP."),
    GrupoMutacoes("P04", "pub_institucional", ("coletas-mensais-edocs",), (
        ("post", "create"), ("post", "reencaminhar"),
    ), ("test_atomicidade_coletas", "test_despacho_coletas_edocs", "test_edocs_mensal"),
        "EventoAuditoriaColetaMensalEdocs", "Despacho pós-commit e efeito externo não são transação distribuída."),
    GrupoMutacoes("P05", "pub_institucional", ("coletas-eflow",), (("post", "create"),),
                  ("test_atomicidade_coletas", "test_eflow"), "EventoAuditoriaEflow",
                  "Início confirmado pode permanecer após queda/falha contínua do armazenamento."),
    GrupoMutacoes("P06", "pub_institucional", ("preferencias-eflow",), (("patch", "minha"),),
                  ("test_eflow", "test_permissoes_apresentacao"), "EventoAuditoriaPreferenciaEflow",
                  "Preferência por usuário; GET também pode inicializar com auditoria."),
    GrupoMutacoes("P07", "pub_institucional", ("divergencias",), (("post", "decidir"),),
                  ("test_atomicidade_catalogo",), "EventoAuditoriaPatriarcaEdocs",
                  "Somente decisão explícita atualiza o catálogo definitivo."),
    GrupoMutacoes("P08", "pub_institucional", ("visoes-publicacao",), (
        ("post", "create"), ("patch", "partial_update"),
    ), ("test_atomicidade_visoes", "test_auditoria_visoes", "test_concorrencia_congelamento_visoes",
        "test_recursos_funcionais"), "EventoAuditoriaVisaoPublicacao",
        "Inicializador só inclui ausentes; não cria história anterior nem cobre SQL privilegiado."),
    GrupoMutacoes("P09", "pub_institucional", ("publicacoes",), (
        ("post", "create"), ("post", "adicionar_secao"), ("post", "publicar"), ("post", "reabrir"),
        ("post", "recalcular"), ("post", "remover_secao"), ("post", "revogar"), ("post", "substituir"),
    ), ("test_atomicidade_publicacoes", "test_publicacoes", "test_concorrencia_congelamento_visoes"),
        "HistoricoPublicacao", "Snapshot público congelado, sem reconstrução por cadastro corrente."),
)
ROTEADORES = {
    "carga_org_lot": urls_carga.router,
    "pub_institucional": urls_publicacoes.roteador,
}


def _inventario_esperado():
    return {(grupo.aplicacao, recurso, metodo, acao)
            for grupo in GRUPOS for recurso in grupo.recursos for metodo, acao in grupo.operacoes}


def _inventario_atual():
    return {(aplicacao, caminho.split('/')[3], metodo, acao): (caminho, visao)
            for aplicacao, roteador in ROTEADORES.items()
            for metodo, acao, caminho, visao, _ in _acoes_mutaveis(roteador, aplicacao)}


def test_rotas_mutaveis_exigem_classificacao_explicita_sem_duplicacao():
    esperado = _inventario_esperado()
    atual = set(_inventario_atual())
    assert len(esperado) == sum(len(g.recursos) * len(g.operacoes) for g in GRUPOS)
    assert atual == esperado, {"sem_classificacao": atual - esperado, "removidas": esperado - atual}
    assert {app: sum(chave[0] == app for chave in atual) for app in ROTEADORES} == {
        "carga_org_lot": 58, "pub_institucional": 23,
    }


@pytest.mark.django_db
@pytest.mark.parametrize('grupo', GRUPOS, ids=lambda grupo: grupo.codigo)
def test_toda_operacao_tem_guarda_iam_e_permissao_existente(grupo, settings):
    settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA = True
    for (app, recurso, metodo, acao), (caminho, callback) in _inventario_atual().items():
        if app != grupo.aplicacao or recurso not in grupo.recursos:
            continue
        visao = callback.cls()
        visao.action = acao
        visao.request = SimpleNamespace(method=metodo.upper(), path=caminho)
        permissoes = visao.get_permissions()
        assert any(getattr(permissao, 'protege_identidade_iam_remota', False) for permissao in permissoes)
        codigo = visao.required_permission
        assert codigo and Permission.objects.filter(content_type__app_label=app, codename=codigo).exists(), (
            grupo.codigo, metodo, caminho, codigo,
        )


@pytest.mark.parametrize('grupo', GRUPOS, ids=lambda grupo: grupo.codigo)
def test_grupo_tem_referencia_de_testes_trilha_e_limite(grupo):
    assert grupo.trilha and grupo.limite and grupo.testes
    for nome in grupo.testes:
        arquivo = RAIZ / 'apps' / grupo.aplicacao / 'tests' / f'{nome}.py'
        arvore = ast.parse(arquivo.read_text(encoding='utf-8'))
        assert any(isinstance(no, (ast.FunctionDef, ast.AsyncFunctionDef)) and no.name.startswith('test_')
                   for no in ast.walk(arvore)), arquivo


def _rotas_fora_do_router(padroes):
    for rota in padroes:
        if isinstance(rota, URLResolver):
            yield from _rotas_fora_do_router(rota.url_patterns)
        elif not getattr(rota.callback, 'actions', None):
            yield rota


@pytest.mark.parametrize('modulo', [urls_carga, urls_publicacoes, urls_publicas])
def test_nao_ha_mutacao_http_fora_do_inventario_ou_na_api_publica(modulo):
    for rota in _rotas_fora_do_router(modulo.urlpatterns):
        classe = getattr(rota.callback, 'cls', None)
        assert classe is not None, f'Nova rota precisa de classificação: {rota.name}'
        for metodo in ('post', 'put', 'patch', 'delete'):
            assert metodo not in classe.http_method_names or not hasattr(classe, metodo), (rota.name, metodo)


@pytest.mark.parametrize('alteracao', ['nova', 'removida'])
def test_guarda_reprova_rota_mutavel_sem_revisao(monkeypatch, alteracao):
    alterado = _inventario_atual()
    if alteracao == 'nova':
        alterado[('pub_institucional', 'recurso-nao-revisado', 'post', 'create')] = next(iter(alterado.values()))
    else:
        alterado.pop(next(iter(alterado)))
    monkeypatch.setattr(f'{__name__}._inventario_atual', lambda: alterado)
    with pytest.raises(AssertionError):
        test_rotas_mutaveis_exigem_classificacao_explicita_sem_duplicacao()


def test_guarda_reprova_mutacao_em_apiview_fora_do_router():
    class RotaNaoClassificada(APIView):
        def post(self, request):
            return None  # Handler não executado: apenas calibrar a descoberta.

    modulo = SimpleNamespace(urlpatterns=[path('nova/', RotaNaoClassificada.as_view(), name='nova')])
    with pytest.raises(AssertionError, match='nova'):
        test_nao_ha_mutacao_http_fora_do_inventario_ou_na_api_publica(modulo)


@pytest.mark.django_db
def test_get_de_preferencia_com_inicializacao_esta_explicitamente_classificado():
    for rota in urls_publicacoes.roteador.urls:
        if rota.name == 'preferencia-eflow-minha' and 'format' not in rota.pattern.regex.groupindex:
            # DRF acrescenta HEAD ao primeiro atendimento GET desse callback.
            assert {metodo: acao for metodo, acao in rota.callback.actions.items() if metodo != 'head'} == {
                'get': 'minha', 'patch': 'minha',
            }
            assert rota.callback.actions.get('head', 'minha') == 'minha'
            visao = rota.callback.cls()
            visao.action = 'minha'
            visao.request = SimpleNamespace(method='GET')
            assert any(getattr(p, 'protege_identidade_iam_remota', False) for p in visao.get_permissions())
            assert visao.required_permission == 'view_preferenciaexibicaoeflow'
            assert Permission.objects.filter(
                content_type__app_label='pub_institucional', codename=visao.required_permission,
            ).exists()
            break
    else:
        pytest.fail('Revisar o contrato GET/PATCH da preferência individual')


def test_superficie_publica_continua_sem_autenticacao_iam():
    for rota in _rotas_fora_do_router(urls_publicas.urlpatterns):
        assert rota.callback.cls.authentication_classes == []
        assert not any(getattr(p, 'protege_identidade_iam_remota', False)
                       for p in rota.callback.cls.permission_classes)
