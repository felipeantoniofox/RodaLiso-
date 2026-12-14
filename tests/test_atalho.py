"""Atalho do gerador: combinações aceitas, conflito com outro programa e preferências."""
import ctypes
import json
import time

import pytest

import atalho as at
import gerador_quadros as gq
from caminhos import dado

RARA = (at.CTRL | at.ALT | at.SHIFT, 0x85)     # Ctrl+Alt+Shift+F22: nenhum programa usa


def test_nomes_e_padrao():
    assert at.nome(*at.PADRAO) == "Alt+B" and at.problema(*at.PADRAO) == ""
    assert at.nome(at.CTRL | at.SHIFT, 0x47) == "Ctrl+Shift+G" and at.nome(0, 0x77) == "F8"


@pytest.mark.parametrize("mods, vk", [
    (0, 0x42), (at.SHIFT, 0x42),                # letra sozinha
    (at.ALT, 0x73), (at.ALT, 0x09), (at.CTRL | at.ALT, 0x2E),   # Alt+F4, Alt+Tab, Ctrl+Alt+Del
    (at.CTRL, 0x43), (at.WIN, 0x42), (0, 0x7B), (at.CTRL | at.ALT, 0x78), (at.ALT, 0x12), (at.ALT, 0), (at.ALT, 999)])
def test_recusa_combinacao_ruim(mods, vk):
    assert at.problema(mods, vk)


def test_registra_avisa_e_solta():
    recebidos = []
    a, b = at.Atalho(recebidos.append), at.Atalho(recebidos.append)
    assert a.registrar(*RARA)
    try:
        assert not b.registrar(*RARA)           # já está em uso
        ctypes.windll.user32.PostThreadMessageW(a._tid, 0x0312, 1, 0)
        fim = time.monotonic() + 2
        while not recebidos and time.monotonic() < fim:
            time.sleep(0.01)
        assert len(recebidos) == 1
    finally:
        a.soltar()
    assert b.registrar(*RARA)                   # soltou mesmo
    b.soltar()


def test_preferencias_estranhas_voltam_ao_padrao():
    def gravar(**k):
        base = {"atalho": [1, 66], "usar_atalho": True, "mult": "3x", "modo": "Qualidade", "nitidez": "Alta",
                "confirmados": []}
        with open(dado("rodaliso_gerador.json"), "w", encoding="utf-8") as f:
            json.dump({**base, **k}, f)
    gravar(atalho=[2, 0x43], mult="99x")        # Ctrl+C e multiplicador inexistente
    p = gq.ler_preferencias()
    assert p["atalho"] == at.PADRAO and p["mult"] == "2x (recomendado)" and p["modo"] == "Qualidade"
    gravar(atalho=[6, 0x47], usar_atalho=False)
    p = gq.ler_preferencias()
    assert p["atalho"] == (6, 0x47) and not p["usar_atalho"] and p["mult"] == "3x"
    with open(dado("rodaliso_gerador.json"), "w") as f:
        f.write("{quebrado")
    assert gq.ler_preferencias()["atalho"] == at.PADRAO
