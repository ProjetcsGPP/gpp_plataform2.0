"""Ensaio TLS opt-in dos quatro processos no banco permanente de testes."""

import base64
import os
import socket
import ssl
from contextlib import ExitStack, contextmanager
from concurrent.futures import ThreadPoolExecutor
import time
from uuid import uuid4

import pytest
import requests
from django.contrib.auth.models import Permission
from django.db import connection, transaction

from apps.accounts.models import UserRole
from apps.accounts.tests.test_decisao_interna_banco import _sessao
from apps.accounts.tests.test_decisao_publicacoes_interna import (
    sessao_publicacoes as _fixture_sessao_publicacoes,
)
from apps.accounts.tests.test_isolamento_asgi_proxy import _perfil_asgi
from apps.accounts.tests.test_isolamento_proxy_tls import _porta_livre, _proxy_tls
from apps.acoes_pngi.models import VigenciaPNGI


# Disponibiliza a fixture importada para o pytest sem redefinir um import
# com os parâmetros de mesmo nome dos testes consumidores.
sessao_publicacoes = _fixture_sessao_publicacoes


@contextmanager
def _websocket_teste_aberto(origem, certificado, caminho, sessao):
    """Mantém uma conexão TLS real aberta para verificar fechamento tardio."""
    porta = int(origem.rsplit(":", 1)[1])
    contexto = ssl.create_default_context(cafile=certificado)
    # Mesmo piso TLS dos ensaios HTTP/WS, sem relaxar certificado ou hostname.
    contexto.minimum_version = ssl.TLSVersion.TLSv1_2
    with socket.create_connection(("127.0.0.1", porta), timeout=5) as bruto:
        with contexto.wrap_socket(bruto, server_hostname="localhost") as canal:
            assert canal.version() in {"TLSv1.2", "TLSv1.3"}
            canal.settimeout(45)
            chave = base64.b64encode(os.urandom(16)).decode("ascii")
            requisicao = "\r\n".join([
                f"GET {caminho} HTTP/1.1", f"Host: localhost:{porta}",
                "Upgrade: websocket", "Connection: Upgrade",
                f"Sec-WebSocket-Key: {chave}", "Sec-WebSocket-Version: 13",
                f"Origin: {origem}",
                f"Cookie: {sessao.session_cookie_name}={sessao.session_key}",
                "", "",
            ])
            canal.sendall(requisicao.encode("ascii"))
            resposta = b""
            while b"\r\n\r\n" not in resposta and len(resposta) < 16384:
                parte = canal.recv(4096)
                assert parte, "WebSocket encerrou durante o handshake"
                resposta += parte
            cabecalho, _, restante = resposta.partition(b"\r\n\r\n")
            assert cabecalho.startswith(b"HTTP/1.1 101 "), cabecalho[:300]
            yield canal, restante


def _responder_controle_websocket(canal, opcode, corpo):
    """Frames de cliente devem ser mascarados, inclusive pong e close."""
    assert len(corpo) <= 125
    chave = os.urandom(4)
    resposta = bytes(valor ^ chave[indice % 4] for indice, valor in enumerate(corpo))
    canal.sendall(bytes([0x80 | opcode, 0x80 | len(corpo)]) + chave + resposta)


def _codigo_fechamento_websocket(canal, inicial=b""):
    """Lê frames do servidor sem depender de cliente WebSocket adicional."""
    dados = bytearray(inicial)
    limite = time.monotonic() + 45

    def ler(tamanho):
        while len(dados) < tamanho:
            restante = limite - time.monotonic()
            assert restante > 0, "WebSocket não fechou no prazo do ensaio"
            canal.settimeout(restante)
            parte = canal.recv(tamanho - len(dados))
            if not parte:
                raise AssertionError("WebSocket encerrou sem frame de fechamento")
            dados.extend(parte)
        valor = bytes(dados[:tamanho])
        del dados[:tamanho]
        return valor

    for _ in range(5):
        primeiro, segundo = ler(2)
        tamanho = segundo & 0x7F
        if tamanho == 126:
            tamanho = int.from_bytes(ler(2), "big")
        elif tamanho == 127:
            tamanho = int.from_bytes(ler(8), "big")
        mascara = ler(4) if segundo & 0x80 else None
        corpo = ler(tamanho)
        if mascara:
            corpo = bytes(valor ^ mascara[indice % 4] for indice, valor in enumerate(corpo))
        if primeiro & 0x0F == 8:
            assert len(corpo) >= 2
            _responder_controle_websocket(canal, 8, corpo)
            return int.from_bytes(corpo[:2], "big")
        if primeiro & 0x0F == 9:
            # O cliente de ensaio responde ao ping do Daphne. Sem pong,
            # o timeout de transporte pode esconder a decisão do IAM.
            _responder_controle_websocket(canal, 10, corpo)
    raise AssertionError("WebSocket não enviou frame de fechamento")


@pytest.mark.django_db(transaction=True)
def test_websockets_abertos_fecham_4413_quando_iam_cai(  # pylint: disable=too-many-locals
    tmp_path, gestor_carga, sessao_publicacoes,
):
    """Conexões já aceitas não sobrevivem silenciosamente à perda do IAM."""
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    sessao_carga = _sessao(gestor_carga)
    portas = [_porta_livre() for _ in range(4)]
    porta_proxy, porta_iam, porta_carga, porta_publicacoes = portas
    with ExitStack() as processos:
        with ExitStack() as processo_iam:
            iam = processo_iam.enter_context(_perfil_asgi(
                "plataforma_separada", porta_iam, porta_proxy, banco, "", tmp_path,
            ))
            carga = processos.enter_context(_perfil_asgi(
                "carga", porta_carga, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes/", tmp_path,
            ))
            publicacoes = processos.enter_context(_perfil_asgi(
                "publicacoes", porta_publicacoes, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
            ))
            origem, certificado = processos.enter_context(_proxy_tls(
                tmp_path, iam, carga, "nginx-isolamento-tres.conf",
                porta=porta_proxy, publicacoes=publicacoes,
            ))
            carga_ws = processos.enter_context(_websocket_teste_aberto(
                origem, certificado, "/ws/carga-org-lot/dashboard/", sessao_carga,
            ))
            publicacoes_ws = processos.enter_context(_websocket_teste_aberto(
                origem, certificado, "/ws/pub-institucional/edocs/",
                sessao_publicacoes,
            ))
            publico = f"{origem}/api/public/v1/publicacoes-institucionais/vigente/"
            assert requests.get(publico, verify=certificado, timeout=8).status_code in {
                200, 404,
            }

        for canal, restante in (carga_ws, publicacoes_ws):
            assert _codigo_fechamento_websocket(canal, restante) == 4413
        assert requests.get(publico, verify=certificado, timeout=8).status_code in {
            200, 404,
        }


@pytest.mark.django_db(transaction=True)
def test_quatro_processos_rotas_revogacao_e_parada_individual(  # pylint: disable=too-many-locals
    tmp_path, gestor_pngi, gestor_carga,
):
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    # O ensaio depende da permissão técnica efetiva, não apenas do nome da Role.
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    sessao_acoes = _sessao(gestor_pngi, "ACOES_PNGI")
    sessao_carga = _sessao(gestor_carga)
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = (
        _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre()
    )
    with ExitStack() as processos:
        iam = processos.enter_context(_perfil_asgi(
            "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
        ))
        carga = processos.enter_context(_perfil_asgi(
            "carga", porta_carga, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes/", tmp_path,
        ))
        publicacoes = processos.enter_context(_perfil_asgi(
            "publicacoes", porta_publicacoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
        ))
        with ExitStack() as processo_acoes:
            acoes = processo_acoes.enter_context(_perfil_asgi(
                "acoes", porta_acoes, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
            ))
            origem, certificado = processos.enter_context(_proxy_tls(
                tmp_path, iam, carga, "nginx-isolamento-quatro.conf",
                porta=porta_proxy, publicacoes=publicacoes, acoes=acoes,
            ))

            def consultar(caminho, sessao=None):
                cookies = None
                if sessao is not None:
                    cookies = {sessao.session_cookie_name: sessao.session_key}
                return requests.get(
                    f"{origem}{caminho}", cookies=cookies,
                    verify=certificado, timeout=8,
                )

            for caminho, servico in (
                ("/api/health/", "plataforma"),
                ("/api/carga-org-lot/health/", "carga_org_lot"),
                ("/api/pub-institucional/health/", "pub_institucional"),
                ("/api/acoes-pngi/health/", "acoes_pngi"),
                ("/api/acoes-pngi/ready/", "acoes_pngi"),
            ):
                resposta = consultar(caminho)
                assert resposta.status_code == 200
                assert resposta.json()["service"] == servico
            assert consultar("/interno/iam/v1/decisoes-acoes/").status_code == 404
            assert consultar("/api/acoes-pngi/eixos/").status_code == 401
            assert consultar(
                "/api/acoes-pngi/eixos/", sessao_carga,
            ).status_code == 401
            autorizado = consultar("/api/acoes-pngi/eixos/", sessao_acoes)
            assert autorizado.status_code == 200, autorizado.text[:500]
            assert consultar(
                "/api/carga-org-lot/patriarcas/", sessao_carga,
            ).status_code == 200
            assert consultar(
                "/api/public/v1/publicacoes-institucionais/vigente/"
            ).status_code in {200, 404}

            UserRole.objects.filter(user_id=gestor_pngi.pk).delete()
            revogado = consultar("/api/acoes-pngi/eixos/", sessao_acoes)
            assert revogado.status_code == 403
            assert revogado.json()["errors"]["code"] == "permission_denied"

            processo_acoes.close()
            assert consultar("/api/acoes-pngi/health/").status_code == 502
            assert consultar("/api/health/").status_code == 200
            assert consultar("/api/carga-org-lot/health/").status_code == 200
            assert consultar("/api/pub-institucional/health/").status_code == 200


@pytest.mark.django_db(transaction=True)
def test_quatro_processos_falham_fechado_sem_iam_e_preservam_vitrine(
    tmp_path, gestor_pngi,
):  # pylint: disable=too-many-locals
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    sessao_acoes = _sessao(gestor_pngi, "ACOES_PNGI")
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    portas = [_porta_livre() for _ in range(5)]
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = portas
    with ExitStack() as processos:
        with ExitStack() as processo_iam:
            iam = processo_iam.enter_context(_perfil_asgi(
                "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
            ))
            carga = processos.enter_context(_perfil_asgi(
                "carga", porta_carga, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes/", tmp_path,
            ))
            publicacoes = processos.enter_context(_perfil_asgi(
                "publicacoes", porta_publicacoes, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
            ))
            acoes = processos.enter_context(_perfil_asgi(
                "acoes", porta_acoes, porta_proxy, banco,
                f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
            ))
            origem, certificado = processos.enter_context(_proxy_tls(
                tmp_path, iam, carga, "nginx-isolamento-quatro.conf",
                porta=porta_proxy, publicacoes=publicacoes, acoes=acoes,
            ))
            cookies = {
                sessao_acoes.session_cookie_name: sessao_acoes.session_key
            }
            recurso = f"{origem}/api/acoes-pngi/eixos/"
            assert requests.get(
                recurso, cookies=cookies, verify=certificado, timeout=8,
            ).status_code == 200
            publico = f"{origem}/api/public/v1/publicacoes-institucionais/vigente/"
            antes = requests.get(publico, verify=certificado, timeout=8)
            assert antes.status_code in {200, 404}

        quantidade = VigenciaPNGI.objects.count()
        falha = requests.get(
            recurso, cookies=cookies, verify=certificado, timeout=8,
        )
        assert falha.status_code == 503
        assert falha.json()["errors"]["code"] == "servico_iam_indisponivel"
        mutacao = requests.post(
            f"{origem}/api/acoes-pngi/vigencias/", json={},
            cookies=cookies, verify=certificado, timeout=8,
        )
        assert mutacao.status_code == 503
        assert VigenciaPNGI.objects.count() == quantidade
        assert requests.get(
            f"{origem}/api/acoes-pngi/health/",
            verify=certificado, timeout=8,
        ).status_code == 200
        depois = requests.get(publico, verify=certificado, timeout=8)
        assert depois.status_code == antes.status_code
        assert depois.content == antes.content


@pytest.mark.django_db(transaction=True)
def test_consumidores_sobem_antes_do_iam_e_recuperam_sem_reiniciar(  # pylint: disable=too-many-locals
    tmp_path, gestor_pngi, gestor_carga, sessao_publicacoes,
):
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    sessoes = {
        "carga": _sessao(gestor_carga),
        "publicacoes": sessao_publicacoes,
        "acoes": _sessao(gestor_pngi, "ACOES_PNGI"),
    }
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = (
        _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre()
    )
    iam = f"http://127.0.0.1:{porta_iam}"
    with ExitStack() as processos:
        carga = processos.enter_context(_perfil_asgi(
            "carga", porta_carga, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes/", tmp_path,
        ))
        publicacoes = processos.enter_context(_perfil_asgi(
            "publicacoes", porta_publicacoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
        ))
        acoes = processos.enter_context(_perfil_asgi(
            "acoes", porta_acoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
        ))
        origem, certificado = processos.enter_context(_proxy_tls(
            tmp_path, iam, carga, "nginx-isolamento-quatro.conf",
            porta=porta_proxy, publicacoes=publicacoes, acoes=acoes,
        ))

        def consultar(caminho, sessao=None):
            cookies = (
                {sessao.session_cookie_name: sessao.session_key}
                if sessao else None
            )
            return requests.get(
                f"{origem}{caminho}", cookies=cookies,
                verify=certificado, timeout=8,
            )

        recursos = {
            "carga": "/api/carga-org-lot/patriarcas/",
            "publicacoes": "/api/pub-institucional/patriarcas/",
            "acoes": "/api/acoes-pngi/eixos/",
        }
        publico = "/api/public/v1/publicacoes-institucionais/vigente/"
        assert consultar("/api/health/").status_code == 502
        # Prontidão local não é um sinal de disponibilidade da autorização.
        for caminho in (
            "/api/carga-org-lot/ready/",
            "/api/pub-institucional/ready/",
            "/api/acoes-pngi/ready/",
        ):
            assert consultar(caminho).status_code == 200
        assert consultar(publico).status_code in {200, 404}
        for dominio, caminho in recursos.items():
            resposta = consultar(caminho, sessoes[dominio])
            assert resposta.status_code == 503, (dominio, resposta.text[:300])
            assert resposta.json()["errors"]["code"] == "servico_iam_indisponivel"

        with _perfil_asgi(
            "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
        ):
            assert consultar("/api/health/").status_code == 200
            for dominio, caminho in recursos.items():
                resposta = consultar(caminho, sessoes[dominio])
                assert resposta.status_code == 200, (dominio, resposta.text[:300])
            assert consultar(publico).status_code in {200, 404}

        for dominio, caminho in recursos.items():
            assert consultar(caminho, sessoes[dominio]).status_code == 503
        assert consultar(publico).status_code in {200, 404}


@pytest.mark.django_db(transaction=True)
def test_reinicio_individual_dos_tres_dominios_preserva_os_demais(  # pylint: disable=too-many-locals
    tmp_path, gestor_pngi, gestor_carga, sessao_publicacoes,
):
    """Cada domínio volta na mesma porta sem reiniciar IAM ou os outros."""
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    sessoes = {
        "carga": _sessao(gestor_carga),
        "publicacoes": sessao_publicacoes,
        "acoes": _sessao(gestor_pngi, "ACOES_PNGI"),
    }
    recursos = {
        "carga": "/api/carga-org-lot/patriarcas/",
        "publicacoes": "/api/pub-institucional/patriarcas/",
        "acoes": "/api/acoes-pngi/eixos/",
    }
    saudes = {
        "carga": "/api/carga-org-lot/health/",
        "publicacoes": "/api/pub-institucional/health/",
        "acoes": "/api/acoes-pngi/health/",
    }
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = (
        _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre()
    )
    portas = {
        "carga": porta_carga,
        "publicacoes": porta_publicacoes,
        "acoes": porta_acoes,
    }
    caminhos_iam = {
        "carga": "decisoes/",
        "publicacoes": "decisoes-publicacoes/",
        "acoes": "decisoes-acoes/",
    }
    with ExitStack() as processos:
        iam = processos.enter_context(_perfil_asgi(
            "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
        ))
        pilhas = {}
        origens = {}

        def iniciar(dominio):
            pilha = processos.enter_context(ExitStack())
            origem = pilha.enter_context(_perfil_asgi(
                dominio, portas[dominio], porta_proxy, banco,
                f"{iam}/interno/iam/v1/{caminhos_iam[dominio]}", tmp_path,
            ))
            pilhas[dominio] = pilha
            origens[dominio] = origem

        for dominio in recursos:
            iniciar(dominio)
        origem_proxy, certificado = processos.enter_context(_proxy_tls(
            tmp_path, iam, origens["carga"], "nginx-isolamento-quatro.conf",
            porta=porta_proxy, publicacoes=origens["publicacoes"],
            acoes=origens["acoes"],
        ))

        def consultar(caminho, sessao=None):
            cookies = (
                {sessao.session_cookie_name: sessao.session_key}
                if sessao else None
            )
            return requests.get(
                f"{origem_proxy}{caminho}", cookies=cookies,
                verify=certificado, timeout=8,
            )

        publico = "/api/public/v1/publicacoes-institucionais/vigente/"
        for dominio, caminho in recursos.items():
            assert consultar(caminho, sessoes[dominio]).status_code == 200
        assert consultar("/api/health/").status_code == 200
        assert consultar(publico).status_code in {200, 404}

        for dominio, caminho in recursos.items():
            pilhas[dominio].close()
            assert consultar(saudes[dominio]).status_code == 502
            assert consultar("/api/health/").status_code == 200
            for outro, recurso in recursos.items():
                if outro != dominio:
                    resposta = consultar(recurso, sessoes[outro])
                    assert resposta.status_code == 200, (outro, resposta.text[:300])
            assert consultar(publico).status_code in (
                {502} if dominio == "publicacoes" else {200, 404}
            )

            iniciar(dominio)
            assert consultar(saudes[dominio]).status_code == 200
            resposta = consultar(caminho, sessoes[dominio])
            assert resposta.status_code == 200, (dominio, resposta.text[:300])
            assert consultar(publico).status_code in {200, 404}


@pytest.mark.django_db(transaction=True)
def test_parada_de_acoes_com_leitura_em_voo_nao_afeta_outros_servicos(  # pylint: disable=too-many-locals
    tmp_path, gestor_pngi, gestor_carga, sessao_publicacoes,
):
    """Interrompe uma leitura comprovadamente bloqueada no banco de testes."""
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="view_eixo", content_type__app_label="acoes_pngi",
    ))
    sessao_acoes = _sessao(gestor_pngi, "ACOES_PNGI")
    sessao_carga = _sessao(gestor_carga)
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = (
        _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre()
    )
    with ExitStack() as processos:
        iam = processos.enter_context(_perfil_asgi(
            "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
        ))
        carga = processos.enter_context(_perfil_asgi(
            "carga", porta_carga, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes/", tmp_path,
        ))
        publicacoes = processos.enter_context(_perfil_asgi(
            "publicacoes", porta_publicacoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
        ))
        processo_acoes = processos.enter_context(ExitStack())
        acoes = processo_acoes.enter_context(_perfil_asgi(
            "acoes", porta_acoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
        ))
        origem, certificado = processos.enter_context(_proxy_tls(
            tmp_path, iam, carga, "nginx-isolamento-quatro.conf",
            porta=porta_proxy, publicacoes=publicacoes, acoes=acoes,
        ))

        def consultar(caminho, sessao=None):
            cookies = (
                {sessao.session_cookie_name: sessao.session_key}
                if sessao else None
            )
            return requests.get(
                f"{origem}{caminho}", cookies=cookies,
                verify=certificado, timeout=12,
            )

        recurso = "/api/acoes-pngi/eixos/"
        assert consultar(recurso, sessao_acoes).status_code == 200
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    'LOCK TABLE "acoes_pngi"."tbleixos" IN ACCESS EXCLUSIVE MODE'
                )
            with ThreadPoolExecutor(max_workers=1) as executor:
                pendente = executor.submit(consultar, recurso, sessao_acoes)
                limite = time.monotonic() + 8
                while time.monotonic() < limite:
                    with connection.cursor() as cursor:
                        # pg_stat_activity mantém snapshot dentro da transação.
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute(
                            """SELECT EXISTS (
                                SELECT 1 FROM pg_stat_activity
                                WHERE datname = current_database()
                                  AND pid <> pg_backend_pid()
                                  AND state = 'active'
                                  AND wait_event_type = 'Lock'
                                  AND query ILIKE '%%tbleixos%%'
                            )"""
                        )
                        if cursor.fetchone()[0]:
                            break
                    time.sleep(0.1)
                else:
                    if pendente.done():
                        resposta = pendente.result()
                        estado = f"{resposta.status_code}: {resposta.text[:300]}"
                    else:
                        estado = "ainda em andamento"
                    raise AssertionError(
                        "Leitura de Ações não chegou ao bloqueio; "
                        f"requisição={estado}"
                    )

                # A leitura já está no serviço; somente agora ele é parado.
                processo_acoes.close()
                assert pendente.result(timeout=12).status_code == 502
                assert requests.get(
                    f"{origem}/api/acoes-pngi/health/",
                    verify=certificado, timeout=8,
                ).status_code == 502
                assert consultar("/api/acoes-pngi/health/").status_code == 502
                assert consultar("/api/health/").status_code == 200
                assert consultar(
                    "/api/carga-org-lot/patriarcas/", sessao_carga,
                ).status_code == 200
                assert consultar(
                    "/api/pub-institucional/patriarcas/", sessao_publicacoes,
                ).status_code == 200
                assert consultar(
                    "/api/public/v1/publicacoes-institucionais/vigente/"
                ).status_code in {200, 404}

        with _perfil_asgi(
            "acoes", porta_acoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
        ):
            assert consultar(recurso, sessao_acoes).status_code == 200


@pytest.mark.django_db(transaction=True)
def test_502_durante_criacao_em_voo_nao_repete_automaticamente(  # pylint: disable=too-many-locals,too-many-statements
    tmp_path, gestor_pngi,
):
    """O proxy pode perder a resposta de uma gravação já aceita pelo banco."""
    banco = connection.settings_dict["NAME"]
    assert banco == "test_gpp_plataform"
    gestor_pngi.user_permissions.add(Permission.objects.get(
        codename="add_vigenciapngi", content_type__app_label="acoes_pngi",
    ))
    sessao = _sessao(gestor_pngi, "ACOES_PNGI")
    porta_proxy, porta_iam, porta_carga, porta_publicacoes, porta_acoes = (
        _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre(), _porta_livre()
    )
    descricao = f"PNGI interrupcao de criacao {uuid4().hex}"
    assert not VigenciaPNGI.objects.filter(strdescricao=descricao).exists()
    with ExitStack() as processos:
        processos.callback(
            lambda: VigenciaPNGI.objects.filter(strdescricao=descricao).delete()
        )
        iam = processos.enter_context(_perfil_asgi(
            "plataforma_quatro", porta_iam, porta_proxy, banco, "", tmp_path,
        ))
        carga = processos.enter_context(_perfil_asgi(
            "carga", porta_carga, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes/", tmp_path,
        ))
        publicacoes = processos.enter_context(_perfil_asgi(
            "publicacoes", porta_publicacoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-publicacoes/", tmp_path,
        ))
        processo_acoes = processos.enter_context(ExitStack())
        acoes = processo_acoes.enter_context(_perfil_asgi(
            "acoes", porta_acoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
        ))
        origem, certificado = processos.enter_context(_proxy_tls(
            tmp_path, iam, carga, "nginx-isolamento-quatro.conf",
            porta=porta_proxy, publicacoes=publicacoes, acoes=acoes,
        ))
        navegador = requests.Session()
        navegador.verify = certificado
        assert navegador.get(
            f"{origem}/api/accounts/auth/csrf/", timeout=8,
        ).status_code == 200
        csrf = navegador.cookies.get("csrftoken")
        assert csrf
        navegador.cookies.set(sessao.session_cookie_name, sessao.session_key)
        recurso = f"{origem}/api/acoes-pngi/vigencias/"

        def criar():
            return navegador.post(
                recurso,
                json={
                    "strdescricao": descricao,
                    "datiniciovigencia": "2031-01-01",
                },
                headers={"X-CSRFToken": csrf, "Referer": f"{origem}/"},
                timeout=12,
            )

        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute(
                    'LOCK TABLE "acoes_pngi"."tblvigenciapngi" '
                    'IN ACCESS EXCLUSIVE MODE'
                )
            with ThreadPoolExecutor(max_workers=1) as executor:
                pendente = executor.submit(criar)
                limite = time.monotonic() + 8
                while time.monotonic() < limite:
                    with connection.cursor() as cursor:
                        cursor.execute("SELECT pg_stat_clear_snapshot()")
                        cursor.execute(
                            """SELECT EXISTS (
                                SELECT 1 FROM pg_stat_activity
                                WHERE datname = current_database()
                                  AND pid <> pg_backend_pid()
                                  AND state = 'active'
                                  AND wait_event_type = 'Lock'
                                  AND query ILIKE '%%tblvigenciapngi%%'
                            )"""
                        )
                        if cursor.fetchone()[0]:
                            break
                    time.sleep(0.1)
                else:
                    if pendente.done():
                        resposta = pendente.result()
                        estado = f"{resposta.status_code}: {resposta.text[:300]}"
                    else:
                        estado = "ainda em andamento"
                    raise AssertionError(
                        "Criação não chegou ao bloqueio; "
                        f"requisição={estado}"
                    )

                processo_acoes.close()
                assert pendente.result(timeout=12).status_code == 502
                assert requests.get(
                    f"{origem}/api/acoes-pngi/health/",
                    verify=certificado, timeout=8,
                ).status_code == 502
                assert requests.get(
                    f"{origem}/api/health/", verify=certificado, timeout=8,
                ).status_code == 200
                assert requests.get(
                    f"{origem}/api/public/v1/publicacoes-institucionais/vigente/",
                    verify=certificado, timeout=8,
                ).status_code in {200, 404}

        # O backend pode concluir o INSERT após o proxy já ter enviado 502.
        limite = time.monotonic() + 3
        while time.monotonic() < limite:
            if VigenciaPNGI.objects.filter(strdescricao=descricao).exists():
                break
            time.sleep(0.1)
        antes_restart = VigenciaPNGI.objects.filter(strdescricao=descricao).count()
        assert antes_restart in {0, 1}
        if antes_restart:
            assert VigenciaPNGI.objects.get(
                strdescricao=descricao
            ).created_by_id == gestor_pngi.pk
        with _perfil_asgi(
            "acoes", porta_acoes, porta_proxy, banco,
            f"{iam}/interno/iam/v1/decisoes-acoes/", tmp_path,
        ):
            depois_restart = VigenciaPNGI.objects.filter(
                strdescricao=descricao
            ).count()
            assert depois_restart == antes_restart
            if not depois_restart:
                # Uma nova tentativa deve ser escolha explícita do cliente.
                resposta = criar()
                assert resposta.status_code == 201, resposta.text[:300]
                assert VigenciaPNGI.objects.filter(
                    strdescricao=descricao
                ).count() == 1
