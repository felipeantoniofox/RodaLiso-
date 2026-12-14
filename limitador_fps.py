"""Roda Liso - Limitador de FPS por jogo, usando o RivaTuner Statistics Server (RTSS) que o usuário instalou.

Travar o FPS é o que dá ao gerador de quadros um ritmo estável e sobra de placa de vídeo para ele trabalhar. Quem
limita é o RTSS (o mesmo do MSI Afterburner): o Roda Liso só escreve o limite no perfil do jogo, pela interface que o
RTSS oferece a outros programas. Nada do RTSS é copiado nem distribuído.

Atenção: para limitar, o RTSS carrega um componente dele dentro do jogo. É o comportamento normal dessa ferramenta,
mas em jogo online quem decide o que é permitido é o anticheat.
"""
import ctypes
import json
import os
import time
import winreg

import psutil

from caminhos import dado, gravar_atomico

URL_RTSS = "https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/"
VALORES = (20, 30, 40, 45, 60, 90)
MINIMO, MAXIMO = 15, 500
_PROPRIEDADE = b"FramerateLimit"
_ARQUIVO = "rodaliso_limite.json"
_PROTEGIDOS = {"explorer.exe", "dwm.exe", "csrss.exe", "winlogon.exe", "rodaliso.exe", "python.exe", "pythonw.exe",
               "steam.exe", "steamwebhelper.exe", "rtss.exe", "msiafterburner.exe"}


class ErroLimite(RuntimeError):
    """Mensagem pronta para mostrar ao usuário."""


def pasta_rtss():
    """Pasta onde o RTSS está instalado, ou None."""
    candidatas = []
    for vista in (winreg.KEY_WOW64_32KEY, winreg.KEY_WOW64_64KEY):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Unwinder\RTSS", 0, winreg.KEY_READ | vista) as k:
                candidatas.append(os.path.dirname(winreg.QueryValueEx(k, "InstallPath")[0]))
        except OSError:
            pass
    candidatas.append(os.path.join(os.environ.get("ProgramFiles(x86)") or r"C:\Program Files (x86)",
                                   "RivaTuner Statistics Server"))
    return next((p for p in candidatas if os.path.isfile(os.path.join(p, "RTSSHooks64.dll"))), None)


def _aberto() -> bool:
    return any((p.info["name"] or "").lower() == "rtss.exe" for p in psutil.process_iter(["name"]))


def _abrir_rtss(pasta):
    if _aberto():
        return
    try:
        # o RTSS pede administrador; "startfile" deixa o Windows mostrar essa confirmação
        os.startfile(os.path.join(pasta, "RTSS.exe"))
    except OSError:
        raise ErroLimite("Não consegui abrir o RivaTuner. Abra-o pelo menu Iniciar e tente de novo.") from None
    for _ in range(100):
        if _aberto():
            time.sleep(1.5)  # tempo para ele começar a atender os jogos
            return
        time.sleep(0.1)
    raise ErroLimite("O RivaTuner não abriu. Abra-o pelo menu Iniciar e tente de novo.")


class Rtss:
    """Acesso aos perfis pela RTSSHooks64.dll."""

    def __init__(self):
        self.pasta = pasta_rtss()
        if not self.pasta:
            raise ErroLimite("O limitador usa o RivaTuner (RTSS), que não está instalado neste PC.")
        try:
            d = ctypes.CDLL(os.path.join(self.pasta, "RTSSHooks64.dll"))
            for nome in ("LoadProfile", "SaveProfile", "DeleteProfile"):
                getattr(d, nome).argtypes, getattr(d, nome).restype = [ctypes.c_char_p], None
            for nome in ("GetProfileProperty", "SetProfileProperty"):
                getattr(d, nome).argtypes = [ctypes.c_char_p, ctypes.c_void_p, ctypes.c_uint32]
                getattr(d, nome).restype = ctypes.c_int
            d.UpdateProfiles.argtypes, d.UpdateProfiles.restype = [], None
        except (OSError, AttributeError):
            raise ErroLimite("Não consegui conversar com o RivaTuner. Atualize-o.") from None
        self._d = d

    def existe(self, exe: str) -> bool:
        return os.path.isfile(os.path.join(self.pasta, "Profiles", exe + ".cfg"))

    def ler(self, exe: str) -> int:
        v = ctypes.c_uint32()
        self._d.LoadProfile(exe.encode("mbcs"))
        if not self._d.GetProfileProperty(_PROPRIEDADE, ctypes.byref(v), 4):
            raise ErroLimite("O RivaTuner não informou o limite atual.")
        return v.value

    def gravar(self, exe: str, fps: int):
        v = ctypes.c_uint32(fps)
        self._d.LoadProfile(exe.encode("mbcs"))
        if not self._d.SetProfileProperty(_PROPRIEDADE, ctypes.byref(v), 4):
            raise ErroLimite("O RivaTuner não aceitou o limite.")
        self._d.SaveProfile(exe.encode("mbcs"))
        self._d.UpdateProfiles()
        if not self.existe(exe) or self.ler(exe) != fps:
            raise ErroLimite("O RivaTuner não gravou o limite. Abra o Roda Liso como administrador.")

    def apagar(self, exe: str):
        self._d.DeleteProfile(exe.encode("mbcs"))
        self._d.UpdateProfiles()


def _estado() -> dict:
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            e = json.load(f)
        return {str(k): v for k, v in e.items() if v is None or isinstance(v, int)}
    except (OSError, ValueError, AttributeError):
        return {}


def _salvar(estado: dict):
    if estado:
        gravar_atomico(dado(_ARQUIVO), json.dumps(estado).encode())
    elif os.path.exists(dado(_ARQUIVO)):
        os.remove(dado(_ARQUIVO))


def validar_exe(exe: str) -> str:
    nome = (exe or "").strip()
    if (not nome.lower().endswith(".exe") or os.path.basename(nome) != nome or nome.lower() in _PROTEGIDOS
            or any(c in nome for c in '<>:"/\\|?*')):
        raise ErroLimite("Escolha a janela de um jogo para limitar.")
    return nome


def limitar(exe: str, fps: int, rtss=None, abrir=True):
    """Trava o jogo em fps. O que havia antes no perfil dele é guardado para ser devolvido."""
    exe = validar_exe(exe)
    if not MINIMO <= int(fps) <= MAXIMO:
        raise ErroLimite(f"Escolha um limite entre {MINIMO} e {MAXIMO} FPS.")
    rtss = rtss or Rtss()
    if abrir:
        _abrir_rtss(rtss.pasta)
    estado = _estado()
    if exe not in estado:  # None = o jogo não tinha perfil: ao restaurar, ele é apagado
        estado[exe] = rtss.ler(exe) if rtss.existe(exe) else None
        _salvar(estado)
    rtss.gravar(exe, int(fps))


def restaurar(exe: str = None, rtss=None) -> bool:
    """Devolve o perfil de um jogo (ou de todos). True se havia o que devolver."""
    estado = _estado()
    alvos = [exe] if exe else list(estado)
    alvos = [a for a in alvos if a in estado]
    if not alvos:
        return False
    rtss = rtss or Rtss()
    for a in alvos:
        antigo = estado.pop(a)
        if antigo is None:
            rtss.apagar(a)
        else:
            rtss.gravar(a, antigo)
        _salvar(estado)
    return True


def proteger_programa(rtss=None, nome: str = None):
    """O limite global do RTSS vale também para o nosso gerador de quadros (ele desenharia a 30 em vez de 60).
    Cria para este programa um perfil sem limite, devolvido depois junto com os outros."""
    nome = nome or psutil.Process().name()  # RodaLiso.exe no programa publicado, python.exe no código-fonte
    rtss = rtss or Rtss()
    if rtss.existe(nome) and rtss.ler(nome) == 0:
        return
    estado = _estado()
    if nome not in estado:
        estado[nome] = rtss.ler(nome) if rtss.existe(nome) else None
        _salvar(estado)
    rtss.gravar(nome, 0)


def limite_global(rtss=None) -> int:
    """Limite que o usuário deixou no perfil geral do RTSS (0 = nenhum). Só lê."""
    rtss = rtss or Rtss()
    return rtss.ler("")


def limite_automatico(hz: int, multiplicador: int) -> int:
    """FPS em que travar o jogo para os quadros gerados caberem certinho no monitor. 0 = não travar."""
    if multiplicador == 1:
        return 0
    return max(MINIMO, min(MAXIMO, round(hz / (multiplicador or 2))))


def limitados() -> list:
    return list(_estado())

