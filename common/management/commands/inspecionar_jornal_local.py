"""Consulta técnica local; não ativa, recupera ou apaga journal."""

import json
import logging
import os

from django.core.management.base import BaseCommand, CommandError

from common.services.arquivo_jornal import FalhaJornalLocal
from common.services.consulta_jornal import inspecionar_jornal
from common.services.pesquisa_jornal import FiltrosPesquisaJornal

registrador = logging.getLogger("gpp.security")


def _registrar_consulta(resultado, detalhar):
    try:
        registrador.info(
            "JORNAL_LOCAL_CONSULTA app=%s uid_so=%s detalhar=%s examinados=%s "
            "validos=%s pendentes=%s invalidos=%s completa=%s",
            resultado["aplicacao"], os.getuid(), detalhar, resultado["contagem"]["arquivos_examinados"],
            resultado["contagem"]["eventos_validos"], resultado["contagem"]["pendentes"],
            resultado["contagem"]["invalidos"], resultado["varredura_completa"],
        )
    except Exception:  # pylint: disable=broad-exception-caught
        # Não depende de journal recursivo para ler o próprio journal.
        pass


class Command(BaseCommand):
    help = ("Inspeciona journal por aplicação em somente leitura, sem banco/IAM. "
            "Datas e horas usam America/Sao_Paulo.")
    requires_system_checks = []
    requires_migrations_checks = False

    def add_arguments(self, parser):
        parser.add_argument("--aplicacao", required=True)
        parser.add_argument("--limite", type=int, default=100)
        parser.add_argument("--correlacao")
        parser.add_argument("--evento-id", dest="identificador")
        parser.add_argument("--data-inicial", help="Data local inclusiva: AAAA-MM-DD.")
        parser.add_argument("--data-final", help="Data local inclusiva: AAAA-MM-DD.")
        parser.add_argument("--hora-inicial", help="Hora diária local: HH:MM ou HH:MM:SS.")
        parser.add_argument("--hora-final", help="Hora diária local inclusiva: HH:MM ou HH:MM:SS.")
        parser.add_argument("--atividade", help="Código exato de dados.acao.")
        parser.add_argument("--tipo-evento", help="Código exato de evento.")
        parser.add_argument("--texto", help="Contém texto literal no JSON validado; sem diferenciar maiúsculas.")
        parser.add_argument("--detalhar", action="store_true", help="Inclui eventos validados no JSON de saída.")

    def handle(self, *args, **options):
        try:
            resultado = inspecionar_jornal(
                options["aplicacao"], limite=options["limite"],
                correlacao=options["correlacao"], identificador=options["identificador"],
                pesquisa=FiltrosPesquisaJornal(**{
                    campo: options[campo] for campo in (
                        "data_inicial", "data_final", "hora_inicial", "hora_final",
                        "atividade", "tipo_evento", "texto",
                    )
                }),
            )
        except FalhaJornalLocal as exc:
            raise CommandError(f"JORNAL_LOCAL_CONSULTA_FALHOU motivo={exc}") from None
        except Exception:  # pylint: disable=broad-exception-caught
            raise CommandError("JORNAL_LOCAL_CONSULTA_FALHOU motivo=FALHA_INTERNA") from None
        _registrar_consulta(resultado, options["detalhar"])
        if not options["detalhar"]:
            resultado.pop("registros")
        self.stdout.write(json.dumps(resultado, ensure_ascii=False, sort_keys=True))
