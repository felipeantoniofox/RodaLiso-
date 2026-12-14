"""Performance AMD com um processador simulado: nenhum teste toca no hardware."""
import json
import os
import time

import pytest

import amd_energia as amd
from caminhos import dado

ORIGINAL = {"stapm": 33.0, "fast": 33.0, "slow": 27.0, "apu": 27.0, "tctl": 100.0}
CPU = "AMD Ryzen 5 7535HS with Radeon Graphics"


class Falso:
    """Processador de mentira. Como o de verdade, responde "ok" e usa o menor valor entre o pedido e o teto."""

    def __init__(self, trava=False, teto=None, inicial=None):
        self.limites, self.temp = dict(inicial or ORIGINAL), 60.0
        self.teto = teto or (ORIGINAL if trava else {})
        self.quebrado, self.clocks, self.escritas, self.fechado = False, [], [], False

    def ler(self):
        if self.quebrado:
            raise amd.ErroAMD("sem resposta")
        return {**self.limites, "consumo": 10.0, "temperatura": self.temp}

    def definir(self, nome, valor):
        self.escritas.append((nome, valor))
        self.limites[nome] = min(valor, self.teto.get(nome, valor))

    def definir_clock(self, mhz):
        self.clocks.append(mhz)

    def fechar(self):
        self.fechado = True


@pytest.fixture
def cena(monkeypatch):
    monkeypatch.setattr(amd, "INTERVALO_S", 0.02)
    monkeypatch.setattr(amd, "na_tomada", lambda: True)
    monkeypatch.setattr(amd, "programa_em_conflito", lambda: None)
    monkeypatch.setattr(amd, "processador", lambda: (CPU, 25, 68))
    monkeypatch.setattr(amd, "ler_igpu", lambda: ("AMD Radeon(TM) Graphics", 400, 1899))
    monkeypatch.setattr(amd, "_abrir_vigia", lambda: None)
    modo = {"atual": amd.MODO_DESEMPENHO, "trocas": []}
    monkeypatch.setattr(amd, "modo_de_energia", lambda: modo["atual"])
    monkeypatch.setattr(amd, "definir_modo_de_energia",
                        lambda m: (modo["trocas"].append(m), modo.update(atual=m))[0] is None)
    avisos = []

    def montar(**k):
        f = Falso(**k)
        return f, amd.Controle(avisos.append, fabrica=lambda: f), avisos
    montar.modo = modo
    yield montar
    amd._apagar_estado()
    if os.path.exists(dado("amd_teto.json")):
        os.remove(dado("amd_teto.json"))


def _esperar(cond, s=3):
    fim = time.monotonic() + s
    while not cond() and time.monotonic() < fim:
        time.sleep(0.01)
    assert cond()


def _salvo():
    return os.path.exists(dado("amd_energia.json"))


def test_teto_de_50_por_cento_e_clock_de_20():
    assert amd.teto_watts(22, CPU) == 33 and amd.teto_watts(27, CPU) == 40
    assert amd.teto_watts(50, CPU) == 54                      # nunca passa do máximo da AMD
    assert amd.teto_watts(60, CPU) == 60                      # nem reduz o padrão
    assert amd.teto_watts(25, "AMD Ryzen 5 6600U with Radeon Graphics") == 30
    assert amd.teto_clock(1899) == 2278 and amd.teto_clock(2200) == 2640
    novo = amd.limites_para({**ORIGINAL, "media": 5.0}, 500, CPU)
    assert all(novo[n] <= ORIGINAL[n] * 1.5 + 0.1 for n in amd.LIMITES)
    assert novo["tctl"] == 88 and novo["media"] == amd.MEDIA_S
    assert amd.limites_para(ORIGINAL, 5, CPU) == {**ORIGINAL, "tctl": 88}   # nunca abaixo do padrão


def test_liga_e_desliga_devolvendo_tudo(cena):
    f, c, _ = cena()
    c.ativar(35)
    assert f.limites == {"stapm": 42.8, "fast": 42.8, "slow": 35, "apu": 35, "tctl": 88} and _salvo()
    assert f.escritas[0][0] == "tctl"                         # a proteção entra antes do aumento
    c.desativar()
    assert f.limites == ORIGINAL and f.fechado and not _salvo() and not f.clocks


def test_90_graus_retira_os_ajustes(cena):
    f, c, avisos = cena()
    c.ativar(35, 2200)
    f.temp = 90.0
    _esperar(lambda: avisos)
    assert not c.ativo and f.limites == ORIGINAL and f.clocks == [2200, 1899] and "90 °C" in avisos[0]


def test_pico_de_um_instante_nao_desliga_mas_95_desliga(cena):
    f, c, avisos = cena()
    c.ativar(35)
    leituras, normal = [91.0, 70.0] * 5, f.ler
    f.ler = lambda: {**normal(), "temperatura": leituras.pop(0) if leituras else 60.0}
    _esperar(lambda: not leituras)
    assert c.ativo and not avisos
    leituras.append(95.0)
    _esperar(lambda: not c.ativo)


def test_sem_leitura_retira_os_ajustes(cena):
    f, c, avisos = cena()
    c.ativar(35)
    f.quebrado = True
    _esperar(lambda: avisos)
    assert f.limites == ORIGINAL


def test_saiu_da_tomada_ou_notebook_reduziu(cena, monkeypatch):
    f, c, avisos = cena()
    c.ativar(35)
    f.limites["slow"] = 15.0                                  # modo silencioso do notebook
    _esperar(lambda: avisos)
    assert f.limites["slow"] == 15.0                          # o valor dele prevalece
    f, c, _ = cena()
    c.ativar(35)
    monkeypatch.setattr(amd, "na_tomada", lambda: False)
    _esperar(lambda: not c.ativo)
    assert f.limites == ORIGINAL


def test_fabricante_trava_o_consumo(cena):
    f, c, _ = cena(trava=True)
    with pytest.raises(amd.ErroAMD, match="teto do fabricante"):
        c.ativar(35)
    assert not c.ativo and f.limites == ORIGINAL and f.fechado and not _salvo()
    assert ("slow", 27.0) in f.escritas                       # desfaz também o pedido ignorado
    f, c, _ = cena(trava=True)
    c.ativar(35, 2000)                                        # o clock ainda vale
    assert c.ativo and c.consumo_recusado and f.clocks == [2000]
    c.desativar()


EQUILIBRADO = {"stapm": 25.0, "fast": 25.0, "slow": 22.0, "apu": 27.0, "tctl": 100.0, "media": 5.0}
TETO = {"stapm": 33.0, "fast": 33.0, "slow": 27.0, "apu": 27.0, "media": 30}


def test_chega_ao_teto_real_do_notebook_e_volta(cena):
    """Os números são os medidos no 7535HS: 22/25 W no modo equilibrado, teto de 27/33 W na BIOS."""
    cena.modo["atual"] = "00000000-0000-0000-0000-000000000000"
    f, c, _ = cena(teto=TETO, inicial=EQUILIBRADO)
    amd.ESPERA_MODO_S, antes = 0.1, amd.ESPERA_MODO_S
    try:
        c.ativar(999)
    finally:
        amd.ESPERA_MODO_S = antes
    assert c.ativo and c.consumo_limitado and not c.consumo_recusado
    assert f.limites == {**TETO, "tctl": 88} and cena.modo["atual"] == amd.MODO_DESEMPENHO
    assert amd.ler_teto_visto() == {"slow": 27.0, "fast": 33.0}
    c.desativar()
    assert f.limites == EQUILIBRADO and cena.modo["trocas"][-1].startswith("00000000")


def test_modo_escolhido_pelo_usuario_prevalece(cena):
    cena.modo["atual"] = "00000000-0000-0000-0000-000000000000"
    f, c, _ = cena(teto=TETO, inicial=EQUILIBRADO)
    c._esperar_modo = lambda cpu: None
    c.ativar(33)
    cena.modo["atual"] = "961cc777-2547-4f9d-8174-7d86181b8a7a"   # trocou para economia durante o uso
    c.desativar()
    assert cena.modo["atual"].startswith("961cc777")


def test_modo_do_windows_volta_depois_de_reiniciar(cena):
    cena.modo["atual"] = "00000000-0000-0000-0000-000000000000"
    f, c, _ = cena(teto=TETO, inicial=EQUILIBRADO)
    c._esperar_modo = lambda cpu: None
    c.ativar(33)
    c._parar.set()                                            # acabou a luz com o ajuste ligado
    with open(dado("amd_energia.json"), encoding="utf-8") as a:
        e = json.load(a)
    e["inicio_pc"] -= 5000
    with open(dado("amd_energia.json"), "w", encoding="utf-8") as a:
        json.dump(e, a)
    escritas = len(f.escritas)
    assert not amd.recuperar() and not _salvo()
    assert cena.modo["atual"].startswith("00000000") and len(f.escritas) == escritas


def test_notebook_reescreve_o_limite_e_o_programa_reaplica(cena):
    f, c, avisos = cena(teto=TETO, inicial=EQUILIBRADO)
    c.ativar(33)
    f.limites.update(slow=22.0, fast=25.0)
    _esperar(lambda: f.limites["slow"] == 27.0)
    time.sleep(0.1)
    assert c.ativo and not avisos
    f.limites["stapm"] = 24.0                                 # oscilação normal com o calor: não é sinal de nada
    f.teto = {**TETO, "fast": 29.0}                           # teto menor, mas ainda há ganho: continua ligado
    f.limites["fast"] = 29.0
    time.sleep(0.2)
    assert c.ativo and not avisos
    f.teto = dict(EQUILIBRADO)                                # perdeu todo o ganho: desliga e avisa
    f.limites.update({n: EQUILIBRADO[n] for n in ("fast", "slow", "media")})
    _esperar(lambda: avisos)
    assert f.limites == EQUILIBRADO


def test_clock_fora_da_faixa_e_limitado(cena):
    f, c, _ = cena()
    c.ativar(27, 9999)
    assert f.clocks == [2278]
    c.desativar()


def test_recusas_antes_de_tocar_no_processador(cena, monkeypatch):
    f, c, _ = cena()
    f.temp = 88
    with pytest.raises(amd.ErroAMD, match="esfriar"):
        c.ativar(35)
    f.temp = 60
    with pytest.raises(amd.ErroAMD, match="Escolha"):
        c.ativar(27)
    monkeypatch.setattr(amd, "programa_em_conflito", lambda: "UXTU")
    with pytest.raises(amd.ErroAMD, match="UXTU"):
        c.ativar(35)
    monkeypatch.setattr(amd, "na_tomada", lambda: False)
    with pytest.raises(amd.ErroAMD, match="tomada"):
        c.ativar(35)
    assert not f.escritas and not f.clocks


def test_recupera_depois_de_queda(cena, monkeypatch):
    f, c, _ = cena()
    c.ativar(35, 2100)
    c._parar.set()                                            # o programa "morreu" com o ajuste ligado
    monkeypatch.setattr(amd, "Processador", lambda: f)
    assert not amd.recuperar() and f.limites["slow"] == 35    # dono vivo: não mexe
    with open(dado("amd_energia.json"), encoding="utf-8") as a:
        e = json.load(a)
    e["pid"] = 999_999_999
    with open(dado("amd_energia.json"), "w", encoding="utf-8") as a:
        json.dump(e, a)
    assert amd.recuperar() and f.limites == ORIGINAL and f.clocks[-1] == 1899 and not _salvo()


def test_leitura_estranha_e_recusada():
    v = [0.0] * 32
    for i, x in {0: 33, 2: 33, 4: 27, 6: 27, 5: 5, 16: 100, 17: 50, 19: 47, 21: 48}.items():
        v[i] = float(x)
    assert amd.interpretar(v)["temperatura"] == 50
    for i, ruim in ((17, float("nan")), (21, float("nan")), (4, 0.0), (0, 9999.0), (17, 300.0)):
        x = list(v)
        x[i] = ruim
        with pytest.raises(amd.ErroAMD):
            amd.interpretar(x)


def test_tempo_da_media_so_com_valor_plausivel():
    v = [0.0] * 32
    for i, x in {0: 33, 2: 33, 4: 27, 6: 27, 5: 5, 16: 100, 17: 50, 19: 47, 21: 48}.items():
        v[i] = float(x)
    assert amd.interpretar(v, 5.0)["media"] == 5
    for ruim in (None, 0.0, 4000.0, float("nan")):
        assert "media" not in amd.interpretar(v, ruim)


def test_so_processador_conhecido(monkeypatch):
    monkeypatch.setattr(amd, "processador", lambda: ("Intel Core i7", 0, 0))
    assert amd.verificar()[0] == "cpu"


def test_registro_preso_nao_impede_o_desligamento(cena, monkeypatch):
    f, c, avisos = cena()
    c.ativar(35)
    remover, falhas = os.remove, [1, 1, 1]

    def preso(caminho):
        if falhas:
            falhas.pop()
            raise PermissionError(32, "em uso")
        remover(caminho)
    monkeypatch.setattr(amd.os, "remove", preso)
    c.desativar()
    assert f.limites == ORIGINAL and avisos and not _salvo()
