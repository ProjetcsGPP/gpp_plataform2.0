"""Guarda dos escritores CLI e da ausência de cadastro direto no Admin."""

from django.contrib import admin
from django.core.management import get_commands


def test_comandos_publicacoes_exigem_classificacao_explicita():
    """Novo comando exige revisar o inventário, não ganha autorização implícita."""
    esperados = {
        "coletar_edocs_mensal",  # Exportação legada; não persiste coleta mensal ORM.
        "sincronizar_edocs_patriarcas",  # Observações/divergências, não aprovação.
        "importar_codigos_municipios_edocs",  # Manutenção do catálogo, auditada.
        "sincronizar_nomes_municipios_ibge",  # Simulação ou manutenção auditada.
        "importar_eflow_csv",  # Mesmo serviço de snapshot da API.
        "gerar_resultados_eflow",  # Só perfis ausentes de coletas concluídas.
        "semear_publicacoes",  # Bootstrap explícito, nunca sincronização de domínio.
    }
    atuais = {
        nome for nome, aplicacao in get_commands().items()
        if aplicacao == "apps.pub_institucional"
    }
    assert atuais == esperados, (
        "Revisar escritores privilegiados no inventário FEC-01 antes de "
        "aceitar alteração dos comandos de Publicações"
    )


def test_dominios_piloto_nao_possuem_escritor_direto_no_django_admin():
    """Se passar a existir, classificar permissões/escopo/auditoria específicos."""
    registrados = {
        modelo._meta.label_lower  # pylint: disable=protected-access
        for modelo in admin.site._registry  # pylint: disable=protected-access
        if modelo._meta.app_label in {"carga_org_lot", "pub_institucional"}  # pylint: disable=protected-access
    }
    assert not registrados, (
        "Cadastro Admin de domínio requer contrato próprio; não pressupor "
        "a auditoria do serviço HTTP nem instalar signals universais"
    )
