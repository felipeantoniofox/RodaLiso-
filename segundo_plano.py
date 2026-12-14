"""Roda Liso - Fecha apps que continuam abertos em segundo plano depois que o usuário fecha a janela.

Vem DESLIGADO. Só age depois que o usuário liga a opção e marca os apps, e só enquanto o Roda Liso está aberto.

Um app só é fechado quando TUDO isto é verdade:
  * está na lista APPS e foi marcado pelo usuário (lista permitida; qualquer outro programa é ignorado);
  * não tem nenhuma janela, nem minimizada nem em outra área de trabalho, há ESPERA_S segundos seguidos;
  * não acabou de ser iniciado (pode estar abrindo a janela);
  * não está baixando nem gravando nada relevante;
  * não está sendo controlado por outro programa (navegador em modo de automação);
  * é do próprio usuário e não fica na pasta do Windows.
Nada é desinstalado nem configurado: basta abrir o app de novo.
"""
import ctypes
import json
import threading
import time
from ctypes import wintypes

import psutil

from caminhos import dado, gravar_atomico
from otimizador_recursos import _eh_protegido

ESPERA_S = 20            # tempo sem janela antes de fechar
IDADE_MINIMA_S = 60      # app recém-iniciado não é tocado
INTERVALO_S = 2.0
ATIVIDADE_BYTES_S = 150_000   # acima disso o app está trabalhando (download, atualização)
_ARQUIVO = "rodaliso_segundo_plano.json"

# processo -> (nome, marcado de início, observação)
APPS = {
    "chrome.exe": ("Google Chrome", True, ""),
    "opera.exe": ("Opera / Opera GX", True, ""),
    "msedge.exe": ("Microsoft Edge", True, ""),
    "brave.exe": ("Brave", True, ""),
    "firefox.exe": ("Mozilla Firefox", True, ""),
    "vivaldi.exe": ("Vivaldi", True, ""),
    "discord.exe": ("Discord", False, "você deixa de receber mensagens e sai da chamada de voz"),
    "spotify.exe": ("Spotify", False, "a música para"),
    "telegram.exe": ("Telegram", False, "você deixa de receber mensagens"),
    "ms-teams.exe": ("Microsoft Teams", False, "você deixa de receber mensagens e chamadas"),
    "epicgameslauncher.exe": ("Epic Games Launcher", False, "pausa downloads de jogos e pode afetar jogos da Epic abertos"),
}


# ======================================================================================
# Preferência
# ======================================================================================
def carregar() -> dict:
    padrao = {"ativo": False, "apps": [e for e, (_, marcado, _) in APPS.items() if marcado]}
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            d = json.load(f)
        return {"ativo": d.get("ativo") is True, "apps": [a for a in d["apps"] if a in APPS]}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return padrao


def salvar(ativo: bool, apps):
    gravar_atomico(dado(_ARQUIVO), json.dumps({"ativo": bool(ativo), "apps": list(apps)}).encode())


# ======================================================================================
# Windows
# ======================================================================================
_user32 = ctypes.WinDLL("user32", use_last_error=True)
_PROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
_user32.EnumWindows.argtypes = [_PROC, wintypes.LPARAM]
_user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
_user32.IsWindowVisible.argtypes = [wintypes.HWND]
_user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
_user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
_WM_CLOSE = 0x0010


def _janelas():
    """[(handle, pid, visível)]. Minimizada conta como visível; janelinhas técnicas de 1 pixel, não."""
    achadas = []

    def visitar(h, _):
        pid, r = wintypes.DWORD(), wintypes.RECT()
        _user32.GetWindowThreadProcessId(h, ctypes.byref(pid))
        _user32.GetWindowRect(h, ctypes.byref(r))
        visivel = bool(_user32.IsWindowVisible(h)) and r.right - r.left > 1 and r.bottom - r.top > 1
        achadas.append((h, pid.value, visivel))
        return True

    if not _user32.EnumWindows(_PROC(visitar), 0):
        raise OSError("não foi possível listar as janelas")  # sem a lista não dá para saber quem está em uso
    return achadas


def _processos(apps) -> dict:
    """{exe: [processos]} dos apps escolhidos. Se UM processo do app for protegido, o app inteiro fica de fora."""
    grupos, barrados = {}, set()
    for p in psutil.process_iter(["name"]):
        nome = (p.info["name"] or "").lower()
        if nome in apps and nome in APPS:
            if p.is_running() and _eh_protegido(p, nome):
                barrados.add(nome)
            grupos.setdefault(nome, []).append(p)
    return {n: ps for n, ps in grupos.items() if n not in barrados}


def _automatizado(procs) -> bool:
    for p in procs:
        try:
            if any(a.startswith(("--headless", "--remote-debugging", "--enable-automation", "-headless", "-marionette"))
                   for a in p.cmdline()):
                return True
        except psutil.NoSuchProcess:
            pass
        except psutil.AccessDenied:
            return True  # na dúvida, não mexe
    return False


def _medir(procs):
    """(RAM exclusiva em MB, bytes lidos e gravados até agora, idade em s do processo principal)."""
    ram = total = 0
    nascimento = time.time()
    for p in procs:
        try:
            ram += p.memory_full_info().uss
            io = p.io_counters()
            total += io.write_bytes + io.other_bytes
            nascimento = min(nascimento, p.create_time())
        except psutil.Error:
            pass
    return ram / 1024 ** 2, total, time.time() - nascimento


def _encerrar(exe, procs) -> bool:
    """Pede para fechar; o que sobrar é encerrado. Desiste se o usuário reabrir o app no meio."""
    pids = {p.pid for p in procs}
    for h, pid, _ in _janelas():
        if pid in pids:
            _user32.PostMessageW(h, _WM_CLOSE, 0, 0)
    _, vivos = psutil.wait_procs(procs, timeout=5)
    if not vivos:
        return True
    atuais = {p.pid for p in _processos({exe}).get(exe, [])}
    if any(visivel and pid in atuais | pids for _, pid, visivel in _janelas()):
        return False
    vivos.sort(key=lambda p: p.pid not in pids or _filho(p, pids))  # o processo principal primeiro
    for p in vivos:
        try:
            p.terminate()  # o psutil confere que o PID ainda é do mesmo processo
        except psutil.Error:
            pass
    return not psutil.wait_procs(vivos, timeout=5)[1]


def _filho(p, pids) -> bool:
    try:
        return p.ppid() in pids
    except psutil.Error:
        return True


# ======================================================================================
# Vigia
# ======================================================================================
class Vigia:
    def __init__(self, ao_fechar=None):
        self._ao_fechar = ao_fechar or (lambda texto: None)  # chamado de outra thread
        self._apps = set()
        self._parar = threading.Event()
        self._thread = None
        self._sem_janela = {}   # exe -> (desde quando, bytes na última medida, hora da medida)

    @property
    def ligado(self) -> bool:
        return self._thread is not None

    def ligar(self, apps):
        self._apps = set(apps) & set(APPS)
        if self._thread:
            return
        self._parar, self._sem_janela = threading.Event(), {}
        self._thread = threading.Thread(target=self._rodar, args=(self._parar,), daemon=True)
        self._thread.start()

    def desligar(self):
        self._parar.set()
        self._thread = None

    def _rodar(self, parar):
        while not parar.wait(INTERVALO_S):
            try:
                self._verificar(parar)
            except (OSError, psutil.Error) as e:
                self._sem_janela.clear()  # leitura incompleta: recomeça a contagem
                print(f"[SEGUNDO PLANO] {e}")

    def _verificar(self, parar):
        apps = set(self._apps)
        com_janela = {pid for _, pid, visivel in _janelas() if visivel}
        grupos = _processos(apps)
        for exe in list(self._sem_janela):
            if exe not in grupos:
                del self._sem_janela[exe]
        agora = time.monotonic()
        for exe, procs in grupos.items():
            if any(p.pid in com_janela for p in procs):
                self._sem_janela.pop(exe, None)
                continue
            ram, total, idade = _medir(procs)
            desde, antes, quando = self._sem_janela.get(exe, (agora, total, agora))
            if agora > quando and abs(total - antes) / (agora - quando) > ATIVIDADE_BYTES_S:
                desde = agora  # trabalhando: recomeça a espera
            self._sem_janela[exe] = (desde, total, agora)
            if agora - desde < ESPERA_S or idade < IDADE_MINIMA_S or _automatizado(procs) or parar.is_set():
                continue
            del self._sem_janela[exe]
            if _encerrar(exe, procs):
                self._ao_fechar(f"{time.strftime('%H:%M')}  {APPS[exe][0]} fechado: cerca de {ram:.0f} MB liberados")
