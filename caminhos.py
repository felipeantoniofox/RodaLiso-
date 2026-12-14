"""Roda Liso - Onde ficam os arquivos do programa e os dados do usuário.

Regra: a pasta do programa é SOMENTE LEITURA. Na Steam ela é apagada ao desinstalar e reescrita a cada
atualização, então backup ou preferência guardados ali seriam perdidos (e, pior, os dados de quem compilou o
programa iriam junto para todos os jogadores). Tudo o que muda fica em %LOCALAPPDATA%\\RodaLiso.
"""
import ctypes
import os
import shutil
import sys
import time

CONGELADO = bool(getattr(sys, "frozen", False))  # True no executável gerado pelo PyInstaller

# Arquivos que acompanham o programa (PresentMon.exe, rl_framegen.dll, assets...)
RECURSOS = getattr(sys, "_MEIPASS", None) or os.path.dirname(os.path.abspath(__file__))

# Dados do usuário. RODALISO_DADOS permite usar outra pasta (testes automáticos).
DADOS = os.environ.get("RODALISO_DADOS") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "RodaLiso")


def recurso(*partes) -> str:
    return os.path.join(RECURSOS, *partes)


def dado(*partes) -> str:
    """Caminho dentro da pasta de dados; cria as pastas que faltarem."""
    caminho = os.path.join(DADOS, *partes)
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    return caminho


def gravar_atomico(caminho: str, conteudo: bytes):
    """Grava tudo ou nada: se faltar luz ou espaço no meio, o arquivo antigo continua inteiro."""
    temporario = f"{caminho}.rodaliso.tmp"
    try:
        with open(temporario, "wb") as f:
            f.write(conteudo)
            f.flush()
            os.fsync(f.fileno())
        for tentativa in range(10):
            try:
                os.replace(temporario, caminho)
                break
            except PermissionError:  # antivírus ou indexador lendo o arquivo neste instante: espera e tenta de novo
                if tentativa == 9:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(temporario):
            os.remove(temporario)


def pasta_documentos() -> str:
    """Pasta Documentos de verdade (funciona com OneDrive, outro idioma ou outro disco)."""
    try:
        buffer = ctypes.create_unicode_buffer(260)
        if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buffer) == 0 and buffer.value:
            return buffer.value
    except (AttributeError, OSError):
        pass
    return os.path.join(os.path.expanduser("~"), "Documents")


def migrar_dados_antigos():
    """Versões antigas gravavam ao lado do código. Copia uma única vez, e só quando roda pelo código-fonte:
    no programa publicado esses arquivos seriam do computador de quem compilou."""
    if CONGELADO or os.environ.get("RODALISO_DADOS"):
        return
    for nome in ("rodaliso_tema.json", "rodaliso_nitidez.json", "rodaliso_so_backup.json"):
        antigo = os.path.join(RECURSOS, nome)
        try:
            novo = dado(nome)
            if os.path.isfile(antigo) and not os.path.exists(novo):
                shutil.copy2(antigo, novo)
        except OSError:
            pass
