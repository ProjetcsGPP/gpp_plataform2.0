"""Fronteiras HTTP no ponto de composição; metadado de auditoria não autoriza."""

from django.conf import settings


def aplicacao_http_auditoria(caminho):
    """Propriedade estática da rota; sem header, cookie, cadastro ou fallback."""
    for prefixo, codigo in (
        ("/api/carga-org-lot/", "CARGA_ORG_LOT"),
        ("/api/pub-institucional/", "PUB_INSTITUCIONAL"),
        ("/api/acoes-pngi/", "ACOES_PNGI"),
        ("/api/portal/", "PORTAL"),
        ("/api/accounts/", "IAM"),
        ("/admin/", "IAM"),
        ("/interno/iam/", "IAM"),
    ):
        if caminho.startswith(prefixo):
            return codigo
    # API pública e caminhos desconhecidos não herdam o contexto do navegador.
    return None


def carga_http_iam_remoto(caminho):
    """Restringe o bypass local ao prefixo exato da API de Carga."""
    return bool(
        settings.CARGA_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA
        and caminho.startswith("/api/carga-org-lot/")
    )


def publicacoes_http_iam_remoto(caminho):
    """Restringe o IAM remoto à API administrativa, nunca à API pública."""
    return bool(
        settings.PUBLICACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA
        and caminho.startswith("/api/pub-institucional/")
    )


def acoes_http_iam_remoto(caminho):
    """Restringe a decisão remota à API administrativa de Ações PNGI."""
    return bool(
        settings.ACOES_IAM_IDENTIDADE_HTTP_REMOTA_ATIVA
        and caminho.startswith("/api/acoes-pngi/")
    )


def dominio_http_iam_remoto(caminho):
    """Retorna o código do domínio remoto ou None para o fluxo local."""
    if carga_http_iam_remoto(caminho):
        return "CARGA_ORG_LOT"
    if publicacoes_http_iam_remoto(caminho):
        return "PUB_INSTITUCIONAL"
    if acoes_http_iam_remoto(caminho):
        return "ACOES_PNGI"
    return None
