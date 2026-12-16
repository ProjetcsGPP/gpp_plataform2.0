"""Leitura pontual do piloto local; não é emissor ou contrato do futuro Monitor."""

import fcntl
import json
import os
import stat
import time

import requests


SERVICOS_HTTP = {
    "iam": "plataforma", "carga": "carga_org_lot",
    "publicacoes": "pub_institucional", "acoes": "acoes_pngi",
}
LIMITE_RESPOSTA = 4096
PRAZO_CORPO_SEGUNDOS = 5


def _metadados_seguros(metadados, *, diretorio=False):
    formato = stat.S_ISDIR if diretorio else stat.S_ISREG
    return (
        formato(metadados.st_mode)
        and stat.S_IMODE(metadados.st_mode) == (0o700 if diretorio else 0o600)
        and metadados.st_uid == os.getuid()
        and (diretorio or metadados.st_nlink == 1)
    )


def inspecionar_reserva(diretorio, nome):
    """Não cria/remove arquivos; prova só a reserva local, não saúde ou PID."""
    if not isinstance(nome, str) or not nome or any(
        caractere not in "abcdefghijklmnopqrstuvwxyz-_" for caractere in nome
    ):
        raise ValueError("Nome de componente inválido")
    pasta = descritor = None
    try:
        pasta = os.open(diretorio, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
        if not _metadados_seguros(os.fstat(pasta), diretorio=True):
            return "INSEGURA"
        descritor = os.open(
            f"{nome}.lock", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=pasta,
        )
        if not _metadados_seguros(os.fstat(descritor)):
            return "INSEGURA"
        try:
            # Leitores de status podem coexistir entre si; o componente
            # real reserva com LOCK_EX e conflita com esta leitura breve.
            fcntl.flock(descritor, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return "ATIVA"
        return "LIVRE"
    except FileNotFoundError:
        return "AUSENTE"
    except OSError:
        return "INSEGURA"
    finally:
        # Mesmo LIVRE não mantém uma reserva após a inspeção. É uma amostra,
        # não exclusão mútua da próxima partida nem prova do componente real.
        for arquivo in (descritor, pasta):
            if arquivo is not None:
                os.close(arquivo)


def consultar_probe(porta, caminho, servico_esperado):
    """GET loopback com resposta limitada, sem sessão, proxy do ambiente ou retry."""
    if (
        isinstance(porta, bool) or not isinstance(porta, int) or not 1 <= porta <= 65535
        or caminho not in {"/api/health/", "/api/ready/"}
        or servico_esperado not in SERVICOS_HTTP.values()
    ):
        raise ValueError("Destino de probe inválido")
    inicio = time.monotonic()
    resultado = {"situacao": "SEM_RESPOSTA", "status_http": None}
    try:
        # Uma sessão nova por probe evita transportar cookies recebidos em
        # outro GET. Nunca usar .netrc, HTTP_PROXY ou seguir redirecionamento.
        with requests.Session() as cliente:
            cliente.trust_env = False
            with cliente.get(
                f"http://127.0.0.1:{porta}{caminho}",
                headers={"Accept": "application/json", "Accept-Encoding": "identity"},
                timeout=(1, 2), allow_redirects=False, stream=True,
            ) as resposta:
                resultado["status_http"] = resposta.status_code
                resultado["situacao"] = "RESPOSTA_INVALIDA"
                if (
                    resposta.status_code not in {200, 503}
                    or resposta.headers.get("Content-Encoding", "identity").lower() != "identity"
                ):
                    return resultado
                conteudo = bytearray()
                for parte in resposta.iter_content(chunk_size=1):
                    conteudo.extend(parte)
                    if len(conteudo) > LIMITE_RESPOSTA or time.monotonic() - inicio > PRAZO_CORPO_SEGUNDOS:
                        return resultado
                dados = json.loads(conteudo)
                if not isinstance(dados, dict) or dados.get("service") != servico_esperado:
                    return resultado
                esperado = "ok" if caminho == "/api/health/" else "pronto"
                if resposta.status_code == 200 and dados.get("status") == esperado:
                    resultado["situacao"] = "VIVO" if esperado == "ok" else "PRONTO"
                elif (
                    caminho == "/api/ready/" and resposta.status_code == 503
                    and dados.get("status") == "indisponivel"
                ):
                    resultado["situacao"] = "INDISPONIVEL"
    except (requests.RequestException, ValueError):
        # Exceção, headers e corpo podem conter credenciais/detalhes internos.
        # Nunca projetá-los nem deduzir queda do banco a partir de timeout.
        resultado["situacao"] = "SEM_RESPOSTA" if resultado["status_http"] is None else "RESPOSTA_INVALIDA"
    finally:
        resultado["duracao_ms"] = round((time.monotonic() - inicio) * 1000, 2)
    return resultado


def inspecionar_componente(servico, componente, perfil, diretorio, *, consultar_http=False):
    """Agrega evidência local sem settings, ORM, broker ou ação de recuperação."""
    reserva = inspecionar_reserva(diretorio, f"{servico}-{componente}")
    resultado = {"servico": servico, "componente": componente, "reserva_local": reserva}
    codigo = 0 if reserva == "ATIVA" else 1
    if consultar_http:
        if componente != "api":
            raise ValueError("Consulta HTTP permitida somente para API")
        resultado["http"] = {
            "vivacidade": consultar_probe(perfil.porta, "/api/health/", SERVICOS_HTTP[servico]),
            "prontidao_local": consultar_probe(perfil.porta, "/api/ready/", SERVICOS_HTTP[servico]),
        }
        if (
            resultado["http"]["vivacidade"]["situacao"] != "VIVO"
            or resultado["http"]["prontidao_local"]["situacao"] != "PRONTO"
        ):
            codigo = 1
    return resultado, codigo
