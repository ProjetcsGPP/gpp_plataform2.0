"""Manifesto e preflight sem rede para os quatro perfis locais opt-in.

Composição de processos, não regra de negócio nem detector de processos
operacionais. Fica fora de config para não inicializar Celery/settings antes
da escolha do perfil. Não consulta banco, IAM, Redis ou serviços externos.
"""

from dataclasses import dataclass
from urllib.parse import urlsplit


@dataclass(frozen=True)
class PerfilExecucao:
    """Superfície fixa de cada processo; não aceita módulos/filas arbitrários."""

    modulo: str
    sufixo: str
    porta: int
    fila: str = ""
    prefixo: str = ""


PERFIS = {
    "iam": PerfilExecucao("plataforma_quatro_piloto", "", 8000),
    "carga": PerfilExecucao("carga_piloto", "CARGA", 8001, "carga_org_lot", "CARGA"),
    "publicacoes": PerfilExecucao(
        "publicacoes_piloto", "PUBLICACOES", 8002, "pub_institucional", "PUBLICACOES",
    ),
    "acoes": PerfilExecucao("acoes_piloto", "ACOES", 8003, prefixo="ACOES"),
}
CAMINHOS_IAM = {
    "carga": "/interno/iam/v1/decisoes/",
    "publicacoes": "/interno/iam/v1/decisoes-publicacoes/",
    "acoes": "/interno/iam/v1/decisoes-acoes/",
}
FLAGS = {
    "iam": (
        "IAM_DECISOES_INTERNAS_ATIVAS", "IAM_DECISOES_PUBLICACOES_ATIVAS",
        "IAM_DECISOES_ACOES_ATIVAS",
    ),
    "carga": (
        "CARGA_IAM_DECISAO_REMOTA_ATIVA", "CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA",
        "CARGA_IAM_WEBSOCKET_REMOTO_ATIVO", "CARGA_IAM_ATIVIDADES_REMOTAS_ATIVAS",
    ),
    "publicacoes": (
        "PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA",
        "PUBLICACOES_IAM_WEBSOCKET_REMOTO_ATIVO",
        "PUBLICACOES_IAM_ATIVIDADES_REMOTAS_ATIVAS",
    ),
    "acoes": ("ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA",),
}
TAREFAS_PERIODICAS = {
    "carga_org_lot.monitorar_envios_organograma",
    "pub_institucional.recuperar_coletas_mensais_edocs",
}


def montar_comando(servico, componente, python, diretorio):
    """Retorna argv sem shell, sem segredo e sem iniciar qualquer processo."""
    perfil = PERFIS[servico]
    if componente == "api":
        return [
            python, "-m", "daphne", "-b", "127.0.0.1", "-p", str(perfil.porta),
            f"config.asgi_{perfil.modulo}:application",
        ]
    if componente == "worker" and perfil.fila:
        return [
            python, "-m", "celery", "-A", "config", "worker",
            "-Q", perfil.fila, "--hostname", f"gpp-{servico}@%h", "--loglevel=INFO",
        ]
    if componente == "beat" and servico == "iam":
        return [
            python, "-m", "celery", "-A", "config", "beat", "--loglevel=INFO",
            "--schedule", str(diretorio / "celerybeat-schedule"),
            "--pidfile", str(diretorio / "beat.pid"),
        ]
    raise ValueError("Componente não permitido para este serviço")


def _url_local_valida(url, caminho):
    # Apenas o piloto de mesmo host. Hosts distintos exigem HTTPS verificado
    # e revisão do contrato de canal; não ampliar HTTP para uma rede interna.
    try:
        partes = urlsplit(url)
        return (
            partes.scheme == "http"
            and partes.hostname in {"localhost", "127.0.0.1", "::1"}
            and partes.port is not None and 0 < partes.port < 65536
            and partes.path == caminho
            and not partes.username and not partes.password
            and not partes.query and not partes.fragment
        )
    except (TypeError, ValueError):
        return False


def _verificar_credenciais(servico, configuracao):
    """Retorna somente nomes de pendências, nunca valores de credenciais."""
    pendencias = []
    tokens = {
        nome: getattr(configuracao, f"IAM_TOKEN_SERVICO_{perfil.sufixo}", "")
        for nome, perfil in PERFIS.items() if perfil.sufixo
    }
    alvos = tokens if servico == "iam" else (servico,)
    for nome in alvos:
        token = tokens[nome]
        if (
            not isinstance(token, str) or not 32 <= len(token) <= 256
            or any(ord(caractere) < 33 or ord(caractere) > 126 for caractere in token)
        ):
            pendencias.append(f"Token exclusivo ausente ou inválido: {nome}")
        elif any(token == outro for chave, outro in tokens.items() if chave != nome):
            pendencias.append(f"Token reutilizado por outro serviço: {nome}")
    return pendencias


def verificar_perfil(servico, configuracao):
    """Inspeciona configurações efetivas, sem setup Django e sem rede."""
    perfil = PERFIS[servico]
    pendencias = _verificar_credenciais(servico, configuracao)
    for atributo, esperado in (
        ("SETTINGS_MODULE", f"config.settings.{perfil.modulo}"),
        ("ROOT_URLCONF", f"config.urls_{perfil.modulo}"),
        ("ASGI_APPLICATION", f"config.asgi_{perfil.modulo}.application"),
    ):
        if getattr(configuracao, atributo, None) != esperado:
            pendencias.append(f"Composição divergente: {atributo}")
    for atributo in FLAGS[servico]:
        if getattr(configuracao, atributo, False) is not True:
            pendencias.append(f"Flag obrigatória desativada: {atributo}")
    if perfil.prefixo and not _url_local_valida(
        getattr(configuracao, f"IAM_URL_{perfil.prefixo}", ""), CAMINHOS_IAM[servico],
    ):
        pendencias.append("URL IAM incompatível com o piloto local")
    if perfil.prefixo and not getattr(
        configuracao, f"GPP_BLOQUEAR_MIGRACOES_NO_PROCESSO_{perfil.sufixo}", False,
    ):
        pendencias.append("Migrações não bloqueadas no domínio")
    pacotes = (f"apps.{perfil.fila}",) if perfil.fila else ()
    if getattr(configuracao, "GPP_CELERY_TASK_PACKAGES", None) != pacotes:
        pendencias.append("Descoberta Celery não exclusiva")
    if any(getattr(configuracao, atributo, ()) for atributo in ("CELERY_IMPORTS", "CELERY_INCLUDE")):
        pendencias.append("Imports Celery adicionais exigem revisão")
    if getattr(configuracao, "CELERY_TASK_ALWAYS_EAGER", False):
        pendencias.append("Execução Celery eager não permitida no perfil isolado")
    agenda = getattr(configuracao, "CELERY_BEAT_SCHEDULE", {})
    if servico != "iam" and agenda:
        pendencias.append("Domínio não pode oferecer agenda Beat")
    if servico == "iam":
        if (
            {item.get("task") for item in agenda.values()} != TAREFAS_PERIODICAS
            or len(agenda) != len(TAREFAS_PERIODICAS)
        ):
            pendencias.append("Agenda do Beat único diverge do inventário")
    filas = ("carga_org_lot", "pub_institucional") if servico == "iam" else (perfil.fila,)
    rotas = getattr(configuracao, "CELERY_TASK_ROUTES", {})
    for fila in filter(None, filas):
        if rotas.get(f"{fila}.*", {}).get("queue") != fila:
            pendencias.append(f"Roteamento da fila divergente: {fila}")
    return pendencias
