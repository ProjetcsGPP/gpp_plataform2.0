"""Armazenamento privado de eventos JSON em filesystem local Linux/WSL.

Não usa Django, banco, broker ou logger. Não apaga nem sobrescreve evidências.
Um .pendente não é recibo de gravação; requer conferência operacional.
"""

from contextlib import contextmanager
import fcntl
import os
from pathlib import Path
import stat
import time
from uuid import UUID


class FalhaJornalLocal(Exception):
    """Código fechado, sem caminho ou mensagem bruta do sistema operacional."""


def _validar_privado(descritor, *, diretorio=False):
    informacao = os.fstat(descritor)
    tipo_correto = stat.S_ISDIR(informacao.st_mode) if diretorio else stat.S_ISREG(informacao.st_mode)
    modo = 0o700 if diretorio else 0o600
    if (not tipo_correto or informacao.st_uid != os.getuid()
            or stat.S_IMODE(informacao.st_mode) != modo
            or (not diretorio and informacao.st_nlink != 1)):
        raise FalhaJornalLocal("PERMISSOES_INVALIDAS")


@contextmanager
def _abrir_diretorio(caminho):
    """Percorre por dir_fd: nem o destino nem ancestrais seguem symlinks."""
    partes = Path(caminho).parts
    if not Path(caminho).is_absolute() or len(partes) < 2 or ".." in partes:
        raise FalhaJornalLocal("CONFIGURACAO_INVALIDA")
    descritor = os.open("/", os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
    try:
        for parte in partes[1:]:
            proximo = os.open(parte, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC,
                              dir_fd=descritor)
            os.close(descritor)
            descritor = proximo
        _validar_privado(descritor, diretorio=True)
        yield descritor
    finally:
        os.close(descritor)


@contextmanager
def _travar(diretorio, espera):
    descritor = os.open(".escrita.lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC,
                        0o600, dir_fd=diretorio)
    try:
        _validar_privado(descritor)
        limite = time.monotonic() + espera
        while True:
            try:
                fcntl.flock(descritor, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= limite:
                    raise FalhaJornalLocal("TRAVA_OCUPADA") from None
                time.sleep(0.005)
        yield
    finally:
        # Fechar também libera flock; nunca substituir/remover o inode da trava.
        os.close(descritor)


def _ler_arquivo_privado(diretorio, nome):
    # O_NONBLOCK evita travar em FIFO antes de conferir o tipo no fstat.
    descritor = os.open(nome, os.O_RDONLY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK,
                        dir_fd=diretorio)
    try:
        _validar_privado(descritor)
        if os.fstat(descritor).st_size > 4096:
            raise FalhaJornalLocal("EVENTO_EXCESSIVO")
        conteudo = bytearray()
        while len(conteudo) <= 4096:
            parte = os.read(descritor, 4097 - len(conteudo))
            if not parte:
                return bytes(conteudo)
            conteudo.extend(parte)
        raise FalhaJornalLocal("EVENTO_EXCESSIVO")
    finally:
        os.close(descritor)


def percorrer_jornal(diretorio, *, limite_arquivos):
    """Leitura limitada, sem criar lock/arquivos, seguir links ou promover órfãos.

    Não é snapshot atômico de um diretório com writer ativo. Nomes desconhecidos
    e pendentes não são abertos; só códigos fechados chegam ao consumidor.
    """
    try:
        with _abrir_diretorio(diretorio) as descritor, os.scandir(descritor) as entradas:
            quantidade = 0
            for entrada in entradas:
                if entrada.name == ".escrita.lock":
                    continue
                if quantidade >= limite_arquivos:
                    yield "LIMITE_VARREDURA", None, None
                    return
                quantidade += 1
                if entrada.name.endswith(".pendente"):
                    yield "PENDENTE", None, None
                    continue
                nome = entrada.name
                try:
                    valido = nome.endswith(".json") and str(UUID(nome[:-5])) == nome[:-5]
                except ValueError:
                    valido = False
                if not valido:
                    yield "NOME_DESCONHECIDO", None, None
                    continue
                try:
                    conteudo = _ler_arquivo_privado(descritor, nome)
                except FalhaJornalLocal as exc:
                    yield str(exc), None, None
                except OSError:
                    yield "ARQUIVO_INDISPONIVEL", None, None
                else:
                    yield "JSON", nome[:-5], conteudo
    except OSError:
        raise FalhaJornalLocal("ARMAZENAMENTO_INDISPONIVEL") from None


class GravadorArquivosJson:
    """Publica um arquivo completo por evento, com limite e trava multiprocesso."""

    def __init__(self, diretorio, *, limite_registros, limite_bytes, espera_trava):
        self.diretorio = diretorio
        self.limite_registros = limite_registros
        self.limite_bytes = limite_bytes
        self.espera_trava = espera_trava

    def _conferir_capacidade(self, diretorio, tamanho):
        quantidade, total = 0, 0
        with os.scandir(diretorio) as entradas:
            for entrada in entradas:
                if entrada.name == ".escrita.lock":
                    continue
                # Órfãos/arquivos desconhecidos também consomem a cota. Nunca limpar.
                informacao = entrada.stat(follow_symlinks=False)
                if (not stat.S_ISREG(informacao.st_mode) or informacao.st_nlink != 1
                        or informacao.st_uid != os.getuid() or stat.S_IMODE(informacao.st_mode) != 0o600):
                    raise FalhaJornalLocal("CONTEUDO_INESPERADO")
                quantidade += 1
                total += informacao.st_size
                if quantidade >= self.limite_registros or total + tamanho > self.limite_bytes:
                    raise FalhaJornalLocal("CAPACIDADE_ESGOTADA")
        if total + tamanho > self.limite_bytes:
            raise FalhaJornalLocal("CAPACIDADE_ESGOTADA")

    @staticmethod
    def _publicar(diretorio, nome, conteudo):
        pendente = f".{nome}.pendente"
        descritor = os.open(pendente, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW | os.O_CLOEXEC,
                            0o600, dir_fd=diretorio)
        try:
            restante = memoryview(conteudo)
            while restante:
                gravados = os.write(descritor, restante)
                if gravados <= 0:
                    raise FalhaJornalLocal("ESCRITA_INCOMPLETA")
                restante = restante[gravados:]
            os.fsync(descritor)
        finally:
            os.close(descritor)
        # link é atômico e não substitui destino existente. rename simples sobrescreveria.
        os.link(pendente, nome, src_dir_fd=diretorio, dst_dir_fd=diretorio, follow_symlinks=False)
        os.unlink(pendente, dir_fd=diretorio)
        os.fsync(diretorio)

    def gravar(self, identificador, conteudo):
        """Só retorna após fsync de conteúdo e diretório; falha não autoriza retry."""
        try:
            valido = isinstance(identificador, str) and str(UUID(identificador)) == identificador
        except ValueError:
            valido = False
        if not valido or not isinstance(conteudo, bytes) or not 1 <= len(conteudo) <= 4096:
            raise FalhaJornalLocal("EVENTO_INVALIDO")
        try:
            with _abrir_diretorio(self.diretorio) as diretorio, _travar(diretorio, self.espera_trava):
                self._conferir_capacidade(diretorio, len(conteudo))
                self._publicar(diretorio, f"{identificador}.json", conteudo)
        except FalhaJornalLocal:
            raise
        except OSError:
            # Uma falha após publicar pode ter deixado o evento completo no disco.
            # Não apagar, repetir ou afirmar que o registro definitivamente se perdeu.
            raise FalhaJornalLocal("ARMAZENAMENTO_INDISPONIVEL") from None
