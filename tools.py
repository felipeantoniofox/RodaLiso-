"""Roda Liso - Ações que o agente executa DEPOIS que o usuário clica em Sim.

A IA nunca chama nada daqui: quem decide é a regra de agent.escolher_nivel() e quem autoriza é o jogador.
"""
import os
import subprocess

import psutil

import presets_motor
from nitidez import pasta_instalacao_steam
from presets_jogos import JOGOS

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def _processos_do_jogo(jogo: str) -> list:
    achados = []
    for p in psutil.process_iter(["name", "exe"]):
        if (p.info["name"] or "").lower() in JOGOS[jogo]["processos"]:
            achados.append(p)
    return achados


def fechar_jogo(jogo: str, espera: float = 10):
    """Pede para o jogo fechar (como clicar no X) e só força se ele não responder.
    Retorna (fechou, caminho do executável ou None)."""
    processos = _processos_do_jogo(jogo)
    exe = next((p.info.get("exe") for p in processos if p.info.get("exe")), None)
    for p in processos:
        subprocess.run(["taskkill", "/PID", str(p.pid)], stdin=subprocess.DEVNULL, capture_output=True, creationflags=_NO_WINDOW)
    _, vivos = psutil.wait_procs(processos, timeout=espera)
    for p in vivos:
        try:
            p.kill()
        except (psutil.AccessDenied, psutil.NoSuchProcess):
            pass
    _, vivos = psutil.wait_procs(vivos, timeout=5)
    return not vivos, exe


def aplicar_preset_por_nivel(jogo: str, nivel: str):
    """Fecha o jogo e cria o preset a partir do arquivo do usuário (com backup).
    Retorna (sucesso, mensagem, executável que estava aberto)."""
    if jogo not in JOGOS:
        return False, f"O Roda Liso ainda não tem presets para {jogo}.", None
    if not presets_motor.localizar(jogo):  # confere antes: não fecha o jogo à toa
        return False, f"Não encontrei {presets_motor.nomes_arquivos(jogo)}; o jogo não foi fechado.", None
    fechou, exe = fechar_jogo(jogo)
    if not fechou:
        return False, f"Não consegui fechar {jogo}. Feche-o e aplique pela aba Empurrãozinho.", exe
    sucesso, mensagem = presets_motor.aplicar(jogo, nivel)
    return sucesso, mensagem, exe


def reabrir_jogo(jogo: str, exe) -> str:
    """Abre o jogo de novo pela loja de onde ele veio. Retorna uma frase com o resultado."""
    if not exe:
        return "Abra o jogo de novo."
    try:
        for appid in JOGOS[jogo]["appids"]:
            pasta = pasta_instalacao_steam([appid])
            if pasta and os.path.normcase(exe).startswith(os.path.normcase(pasta) + os.sep):
                os.startfile(f"steam://rungameid/{appid}")
                return f"{jogo} está sendo reaberto pela Steam."
        # Fora da Steam: pelo Explorer o jogo abre sem herdar a permissão de administrador do Roda Liso
        subprocess.Popen(["explorer.exe", exe])
        return f"{jogo} está sendo reaberto."
    except OSError as e:
        return f"Abra o jogo manualmente ({e})."
