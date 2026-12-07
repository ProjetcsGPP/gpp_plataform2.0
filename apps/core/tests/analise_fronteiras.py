"""Análise estática de acessos dinâmicos e SQL sujeitos à revisão de E1.

Não executa o código analisado. Não substitui revisão de reflexão arbitrária,
permissões PostgreSQL nem inspeção de constraints físicas no gate de dados.
"""

import ast


DOMINIOS = frozenset({"acoes_pngi", "carga_org_lot", "pub_institucional"})
IMPORTADORES_DINAMICOS = frozenset({
    "importlib.import_module", "__import__", "builtins.__import__",
    "django.utils.module_loading.import_string",
})
SQL_REVISADO = {
    "common/health.py": frozenset({"SELECT 1"}),
    "apps/pub_institucional/services/bloqueio_coleta_edocs.py": frozenset({
        "SELECT pg_try_advisory_lock(%s)",
        "SELECT pg_advisory_unlock(%s)",
    }),
}


def _nome(no, importados):
    if isinstance(no, ast.Name):
        return importados.get(no.id, no.id)
    if isinstance(no, ast.Attribute):
        return f"{_nome(no.value, importados)}.{no.attr}"
    return ""


def _argumento_textual(chamada, posicao, chave):
    valor = next(
        (item.value for item in chamada.keywords if item.arg == chave),
        chamada.args[posicao] if len(chamada.args) > posicao else None,
    )
    if isinstance(valor, ast.Constant) and isinstance(valor.value, str):
        return valor.value
    return None


def _destino_proibido(origem, destino):
    partes = destino.split(".")
    aplicacao = partes[1] if partes[0] == "apps" and len(partes) > 1 else partes[0]
    return (
        aplicacao in DOMINIOS - {origem}
        or origem in DOMINIOS and aplicacao == "accounts"
    )


def _nomes_importados(arvore):
    importados = {}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Import):
            for item in no.names:
                importados[item.asname or item.name.split(".")[0]] = (
                    item.name if item.asname else item.name.split(".")[0]
                )
        elif isinstance(no, ast.ImportFrom) and no.module:
            for item in no.names:
                importados[item.asname or item.name] = f"{no.module}.{item.name}"
    return importados


def analisar_acessos_dinamicos(codigo, *, origem, caminho):
    """Exige destino literal e congela as três instruções SQL já revisadas.

    Detecta aliases de import declarados no arquivo, import_module,
    __import__, get_model e os acessos SQL usuais. Atribuições/reflexão que
    construam funções em tempo de execução exigem revisão separada.
    """
    arvore = ast.parse(codigo)
    importados = _nomes_importados(arvore)

    violacoes = []
    for no in ast.walk(arvore):
        if not isinstance(no, ast.Call):
            continue
        nome = _nome(no.func, importados)
        metodo = nome.rsplit(".", 1)[-1]
        if nome in IMPORTADORES_DINAMICOS:
            chave = "dotted_path" if metodo == "import_string" else "name"
            destino = _argumento_textual(no, 0, chave)
            if not destino or destino == "apps" or destino.startswith("."):
                violacoes.append((no.lineno, "import dinâmico sem destino absoluto literal"))
            elif _destino_proibido(origem, destino):
                violacoes.append((no.lineno, f"import dinâmico fora da fronteira: {destino}"))
        elif metodo == "get_model":
            destino = _argumento_textual(no, 0, "app_label")
            if not destino:
                violacoes.append((no.lineno, "get_model sem aplicação literal"))
            elif _destino_proibido(origem, destino):
                violacoes.append((no.lineno, f"get_model fora da fronteira: {destino}"))
        elif metodo == "cursor":
            if caminho not in SQL_REVISADO:
                violacoes.append((no.lineno, "cursor SQL sem revisão de fronteira"))
        elif metodo in {"execute", "executemany", "callproc", "raw", "extra", "RawSQL"}:
            sql = _argumento_textual(no, 0, "sql")
            if metodo != "execute" or sql not in SQL_REVISADO.get(caminho, ()):
                violacoes.append((no.lineno, f"SQL novo ou não literal: {metodo}"))
    return violacoes
