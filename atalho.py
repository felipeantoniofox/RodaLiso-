"""Roda Liso - Atalho de teclado que funciona com o jogo na frente.

Registra a combinação com o RegisterHotKey do Windows e, além disso, pergunta algumas vezes por segundo se as teclas
dela estão apertadas: há jogos em que o aviso do Windows não chega. Só as teclas do atalho são consultadas; o programa
não lê o que se digita, não instala gancho de teclado e não toca no jogo.
"""
import ctypes
import threading
import time
import tkinter as tk
from ctypes import wintypes

import tema

ALT, CTRL, SHIFT, WIN = 1, 2, 4, 8
PADRAO = (ALT, 0x42)                      # Alt+B
_SEM_REPETIR = 0x4000
_WM_HOTKEY, _WM_QUIT = 0x0312, 0x0012
_CONSULTA_MS, _INTERVALO_MINIMO = 20, 0.3
_ESC = 0x1B
_MODIFICADORES = {0x10, 0x11, 0x12, 0x5B, 0x5C, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
_NOMES = {0x08: "Backspace", 0x09: "Tab", 0x0D: "Enter", 0x13: "Pause", 0x1B: "Esc", 0x20: "Espaço", 0x21: "Page Up",
          0x22: "Page Down", 0x23: "End", 0x24: "Home", 0x25: "Seta esquerda", 0x26: "Seta cima", 0x27: "Seta direita",
          0x28: "Seta baixo", 0x2D: "Insert", 0x2E: "Delete", 0x6A: "Num *", 0x6B: "Num +", 0x6D: "Num -",
          0x6E: "Num ,", 0x6F: "Num /"}
_SOZINHAS = {0x13, 0x2D} | set(range(0x70, 0x88))   # Pause, Insert e F1 a F24 podem ser usadas sem Ctrl/Alt
_DO_WINDOWS = {(ALT, 0x73), (ALT, 0x09), (ALT, 0x1B), (ALT, 0x20), (ALT, 0x0D), (CTRL, 0x1B), (CTRL | ALT, 0x2E),
               (CTRL | SHIFT, 0x1B), (ALT | SHIFT, 0x09), (CTRL | ALT, 0x09)}
_EDICAO = {(CTRL, ord(c)) for c in "ACVXYZSP"}
_DO_GERADOR = (CTRL | ALT, 0x78)          # Ctrl+Alt+F9: desligamento de emergência dentro da DLL


def nome(mods: int, vk: int) -> str:
    partes = [n for bit, n in ((CTRL, "Ctrl"), (ALT, "Alt"), (SHIFT, "Shift")) if mods & bit]
    if 0x70 <= vk <= 0x87:
        tecla = f"F{vk - 0x6F}"
    elif 0x60 <= vk <= 0x69:
        tecla = f"Num {vk - 0x60}"
    elif 0x30 <= vk <= 0x39 or 0x41 <= vk <= 0x5A:
        tecla = chr(vk)
    else:
        tecla = _NOMES.get(vk, "")
        if not tecla:  # Ç, acentos e pontuação mudam com o teclado: pergunta ao Windows
            letra = ctypes.windll.user32.MapVirtualKeyW(vk, 2) & 0xFFFF
            tecla = chr(letra).upper() if letra > 32 else f"Tecla {vk}"
    return "+".join(partes + [tecla])


def problema(mods: int, vk: int) -> str:
    """'' se a combinação pode ser usada; senão, o motivo."""
    if not 8 <= vk <= 0xFE or vk in _MODIFICADORES:
        return "Pressione também uma tecla comum."
    if mods & WIN:
        return "A tecla Windows é reservada pelo sistema."
    if vk == 0x7B and not mods:
        return "O F12 sozinho é reservado pelo Windows."
    if (mods, vk) in _DO_WINDOWS:
        return f"{nome(mods, vk)} é usado pelo Windows."
    if (mods, vk) in _EDICAO:
        return f"{nome(mods, vk)} é usado por quase todos os programas."
    if (mods, vk) == _DO_GERADOR:
        return "Ctrl+Alt+F9 já é o desligamento de emergência."
    if not mods & (ALT | CTRL) and vk not in _SOZINHAS:
        return "Use Ctrl ou Alt junto: essa tecla sozinha atrapalharia o jogo e a digitação."
    return ""


def apertada(mods: int, vk: int) -> bool:
    """A combinação está apertada agora, com exatamente esses modificadores?"""
    tecla = ctypes.windll.user32.GetAsyncKeyState

    def baixa(v):
        return bool(tecla(v) & 0x8000)

    return baixa(vk) and all(bool(mods & bit) == any(baixa(v) for v in vks) for bit, vks in (
        (CTRL, (0x11,)), (ALT, (0x12,)), (SHIFT, (0x10,)), (WIN, (0x5B, 0x5C))))


class Atalho:
    """Registra uma combinação. acionado(hwnd) é chamado em outra thread, com a janela que estava na frente."""

    def __init__(self, acionado, consultar=apertada):
        self._acionado = acionado
        self._consultar = consultar
        self._thread = None
        self._tid = 0

    def registrar(self, mods: int, vk: int) -> bool:
        """False se outro programa já usa a combinação."""
        self.soltar()
        pronto, resultado = threading.Event(), []
        u32 = ctypes.WinDLL("user32", use_last_error=True)
        u32.GetForegroundWindow.restype = wintypes.HWND
        u32.RegisterHotKey.argtypes = [wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT]
        u32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]

        def ouvir():
            msg = wintypes.MSG()
            u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 0)  # cria a fila antes de alguém mandar mensagem
            self._tid = ctypes.windll.kernel32.GetCurrentThreadId()
            ok = bool(u32.RegisterHotKey(None, 1, mods | _SEM_REPETIR, vk))
            resultado.append(ok)
            pronto.set()
            if not ok:
                return
            # "armado" evita ligar e desligar duas vezes: os dois avisos do mesmo aperto contam como um só
            armado, ultimo = not self._consultar(mods, vk), 0.0

            def disparar():
                nonlocal armado, ultimo
                if armado and time.monotonic() - ultimo >= _INTERVALO_MINIMO:
                    ultimo = time.monotonic()
                    self._acionado(u32.GetForegroundWindow() or 0)
                armado = False

            try:
                while True:
                    u32.MsgWaitForMultipleObjects(0, None, False, _CONSULTA_MS, 0x04FF)  # acorda com mensagem
                    while u32.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                        if msg.message == _WM_QUIT:
                            return
                        if msg.message == _WM_HOTKEY:
                            disparar()
                    if self._consultar(mods, vk):
                        disparar()
                    else:
                        armado = True
            finally:
                u32.UnregisterHotKey(None, 1)

        self._thread = threading.Thread(target=ouvir, daemon=True)
        self._thread.start()
        pronto.wait(3)
        return bool(resultado and resultado[0])

    def soltar(self):
        if self._thread and self._thread.is_alive():
            ctypes.windll.user32.PostThreadMessageW(self._tid, _WM_QUIT, 0, 0)
            self._thread.join(2)
        self._thread = None


def _modificadores_agora() -> int:
    tecla = ctypes.windll.user32.GetKeyState
    return sum(bit for bit, vks in ((CTRL, (0x11,)), (ALT, (0x12,)), (SHIFT, (0x10,)), (WIN, (0x5B, 0x5C)))
               if any(tecla(v) & 0x8000 for v in vks))


def perguntar(master, atual: tuple, px, ler_mods=_modificadores_agora):
    """Janela que espera o usuário pressionar a combinação. Devolve (mods, vk) ou None se cancelar."""
    j = tk.Toplevel(master, bg="#121212")
    j.title("Escolher atalho")
    j.resizable(False, False)
    j.transient(master.winfo_toplevel())
    tk.Label(j, text="Pressione a combinação que você quer usar", font=(tema.FONTE, 12, "bold"), fg="#ffffff",
             bg="#121212").pack(padx=px(28), pady=(px(22), px(8)))
    mostra = tk.Label(j, text=nome(*atual), font=(tema.FONTE, 20, "bold"), fg="#38b6ff", bg="#121212")
    mostra.pack(padx=px(28), pady=px(6))
    aviso = tk.Label(j, text="Exemplos: Alt+B, Ctrl+Shift+G, F8. Esc cancela.", font=(tema.FONTE, 10), fg="#aaaaaa",
                     bg="#121212", wraplength=px(380))
    aviso.pack(padx=px(28), pady=(px(6), px(22)))
    escolha = []

    def tecla(evento):
        mods, vk = ler_mods(), evento.keycode
        if vk == _ESC and not mods:
            j.destroy()
        elif vk in _MODIFICADORES:
            partes = [n for bit, n in ((CTRL, "Ctrl"), (ALT, "Alt"), (SHIFT, "Shift")) if mods & bit]
            mostra.config(text="+".join(partes + ["..."]))
        else:
            erro = problema(mods, vk)
            mostra.config(text=nome(mods, vk))
            if erro:
                aviso.config(text=erro, fg="#ff9800")
            else:
                escolha.append((mods, vk))
                j.destroy()
        return "break"

    j.bind("<KeyPress>", tecla)
    j.update_idletasks()
    dono = master.winfo_toplevel()
    j.geometry(f"+{dono.winfo_rootx() + (dono.winfo_width() - j.winfo_reqwidth()) // 2}"
               f"+{dono.winfo_rooty() + (dono.winfo_height() - j.winfo_reqheight()) // 2}")
    try:
        j.wait_visibility()  # o Windows recusa prender o foco em janela que ainda não apareceu
        j.grab_set()
    except tk.TclError:
        pass                 # fechada antes de aparecer, ou outra janela com o foco: segue sem prender
    if j.winfo_exists():
        j.focus_force()
        j.wait_window()
    return escolha[0] if escolha else None
