"""Reconcilia o contrato IAM inicial de Publicações Institucionais."""

from django.core.management.base import BaseCommand, CommandError

from apps.pub_institucional.services.recursos_funcionais import (
    semear_recursos_funcionais_publicacoes,
)


class Command(BaseCommand):
    help = (
        "Reconcilia recursos IAM e cria visões ausentes com auditoria. "
        "Preserva integralmente as visões existentes."
    )

    def handle(self, *args, **options):
        try:
            resultado = semear_recursos_funcionais_publicacoes()
        except RuntimeError as exc:
            raise CommandError(str(exc)) from exc

        self.stdout.write(
            self.style.SUCCESS(
                "Recursos de PUB_INSTITUCIONAL sincronizados: "
                f"{resultado['capabilities']} capabilities, "
                f"{resultado['associacoes']} associações, "
                f"{resultado['menus']} menus e "
                f"{resultado['permissoes']} permissões técnicas. "
                f"Visões: {resultado['visoes_criadas']} criadas e "
                f"{resultado['visoes_preservadas']} preservadas."
            )
        )
