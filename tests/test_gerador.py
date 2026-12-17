"""Gerador de quadros: qualidade da interpolação e ciclo de vida. Usa o renderizador por CPU do Windows (WARP)
nos testes de imagem, então roda também em máquinas sem placa de vídeo (GitHub Actions)."""
import ctypes
import math
import os
import random
import subprocess
import time
from ctypes import wintypes

import pytest

import gerador_quadros as gq
from caminhos import recurso

L, A = 320, 192
JANELA_TESTE = recurso("native", "teste", "janela_teste.exe")

try:
    GERADOR = gq.Gerador()
except gq.GeradorIndisponivel as e:
    pytest.skip(str(e), allow_module_level=True)


def _textura(semente):
    """Textura suave e aleatória, grande o bastante para deslizar dentro dela."""
    r = random.Random(semente)
    passo, gl, ga = 16, 40, 30
    grade = [[r.randrange(256) for _ in range(gl)] for _ in range(ga)]

    def valor(x, y):
        gx, gy = x / passo, y / passo
        i, j = int(gx), int(gy)
        fx, fy = gx - i, gy - j
        cima = grade[j][i] * (1 - fx) + grade[j][i + 1] * fx
        baixo = grade[j + 1][i] * (1 - fx) + grade[j + 1][i + 1] * fx
        return int(cima * (1 - fy) + baixo * fy)
    return [[valor(x, y) for x in range(gl * passo - passo)] for y in range(ga * passo - passo)]


TEXTURA = _textura(1)


def _imagem(dx, dy, hud=True):
    saida = bytearray()
    for y in range(A):
        linha = TEXTURA[y + 60 + dy]
        for x in range(L):
            v = 230 if hud and 8 <= x < 72 and 8 <= y < 24 else linha[x + 100 + dx]
            saida += bytes((v, v, v, 255))
    return bytes(saida)


def _psnr(a, b, margem=40):
    soma = n = 0
    for y in range(margem, A - margem):
        for x in range(margem, L - margem):
            i = (y * L + x) * 4
            soma += (a[i] - b[i]) ** 2
            n += 1
    return 99.0 if soma == 0 else 10 * math.log10(255 ** 2 / (soma / n))


@pytest.mark.parametrize("dx,dy", [(8, 0), (24, 12), (-40, 8)])
def test_movimento_muito_melhor_que_mistura(dx, dy):
    ant, atu, certo = _imagem(0, 0, False), _imagem(dx, dy, False), _imagem(dx // 2, dy // 2, False)
    mistura = _psnr(GERADOR.interpolar(ant, atu, L, A, 0.5, 0, software=True), certo)
    for modo in (1, 2):
        movimento = _psnr(GERADOR.interpolar(ant, atu, L, A, 0.5, modo, software=True), certo)
        assert movimento > 30 and movimento > mistura + 6, (modo, movimento, mistura)


def test_hud_parado_fica_intacto():
    r = GERADOR.interpolar(_imagem(0, 0), _imagem(20, 0), L, A, 0.5, 1, software=True)
    assert all(r[(y * L + x) * 4] == 230 for y in range(10, 22) for x in range(10, 70))


def test_quadros_iguais_nao_mudam():
    a = _imagem(0, 0)
    assert GERADOR.interpolar(a, a, L, A, 0.5, 2, software=True) == a


def test_corte_de_cena_mostra_um_quadro_inteiro_e_nao_um_fantasma():
    branco, preto = bytes((255, 255, 255, 255)) * (L * A), bytes((0, 0, 0, 255)) * (L * A)
    assert GERADOR.interpolar(preto, branco, L, A, 0.5, 1, software=True) == branco


def test_extremos_devolvem_os_quadros_reais():
    a, b = _imagem(0, 0, False), _imagem(16, 0, False)
    assert _psnr(GERADOR.interpolar(a, b, L, A, 0.0, 1, software=True), a) > 45
    assert _psnr(GERADOR.interpolar(a, b, L, A, 1.0, 1, software=True), b) > 45


def test_entradas_invalidas():
    with pytest.raises(ValueError):
        GERADOR.interpolar(b"123", b"123", L, A)
    with pytest.raises(OSError):
        GERADOR.interpolar(b"\0" * 4, b"\0" * 4, 1, 1)
    assert "não existe" in GERADOR.validar(None)
    assert not GERADOR.iniciar(None)
    assert GERADOR.status().estado == gq.ERRO
    GERADOR.parar()  # parar sem ter iniciado não pode travar


# ------------------------------------------------------------------ ampliação e nitidez
def _listras(largura, altura):
    """Bordas retas e inclinadas sobre um degradê: onde um filtro de ampliação/nitidez faz diferença."""
    saida = bytearray()
    for y in range(altura):
        for x in range(largura):
            v = (170 if (x + y // 2) // 7 % 2 else 80) + x * 20 // largura
            saida += bytes((v, v, v, 255))
    return bytes(saida)


def _detalhe(img, largura, altura, margem=4):
    return sum(abs(img[(y * largura + x) * 4] - img[(y * largura + x + 1) * 4])
               + abs(img[(y * largura + x) * 4] - img[((y + 1) * largura + x) * 4])
               for y in range(margem, altura - margem) for x in range(margem, largura - margem))


def _cinza(img, largura, x, y):
    return img[(y * largura + x) * 4]


@pytest.mark.parametrize("filtro", list(gq.FILTROS.values()))
def test_ampliacao_de_cada_filtro_mantem_a_imagem_no_lugar(filtro):
    l, a, dl, da = 128, 96, 192, 144
    origem = _listras(l, a)
    saida = GERADOR.ampliar(origem, l, a, dl, da, filtro, 0.55, software=True)
    erro = [abs(_cinza(saida, dl, x, y) - _cinza(origem, l, x * l // dl, y * a // da))
            for y in range(6, da - 6) for x in range(6, dl - 6)]
    assert sum(erro) / len(erro) < 20  # mesma imagem, sem deslocar, inverter cores ou ficar preta


@pytest.mark.parametrize("filtro", list(gq.FILTROS.values()))
def test_nitidez_de_cada_filtro_realca_as_bordas(filtro):
    l, a = 128, 96
    borrada = GERADOR.ampliar(_listras(64, 64), 64, 64, l, a, 0, 0.0, software=True)
    assert GERADOR.ampliar(borrada, l, a, l, a, filtro, 0.0, software=True) == borrada  # desligada = intacta
    nitida = GERADOR.ampliar(borrada, l, a, l, a, filtro, 0.85, software=True)
    assert _detalhe(nitida, l, a) > _detalhe(borrada, l, a) * 1.03


def test_fsr_e_nis_dao_mais_nitidez_que_o_padrao():
    l, a = 128, 96
    borrada = GERADOR.ampliar(_listras(64, 64), 64, 64, l, a, 0, 0.0, software=True)
    padrao, fsr, nis = (_detalhe(GERADOR.ampliar(borrada, l, a, l, a, f, 0.85, software=True), l, a)
                        for f in (0, 1, 2))
    assert fsr > padrao and nis > padrao


def test_fsr_extremo_afia_bem_mais_que_o_alto_sem_estourar_a_imagem():
    l, a = 128, 96
    borrada = GERADOR.ampliar(_listras(64, 64), 64, 64, l, a, 0, 0.0, software=True)
    alto, extremo = (GERADOR.ampliar(borrada, l, a, l, a, 1, n, software=True) for n in (gq.NITIDEZ["Alta"], gq.NITIDEZ["Extremo"]))
    assert _detalhe(extremo, l, a) > _detalhe(alto, l, a) * 1.2
    assert all(extremo[i + 3] == 255 for i in range(0, len(extremo), 4))  # continua opaca


def test_extremo_existe_em_todas_as_listas_de_nitidez():
    assert gq.NITIDEZ["Extremo"] == 1.0 and gq.NITIDEZ_DO_FILTRO["Extremo"] == 1.0
    assert list(gq.NITIDEZ)[-1] == "Extremo"


def test_nis_alem_de_2x_usa_o_padrao():
    origem = _listras(64, 64)
    assert (GERADOR.ampliar(origem, 64, 64, 192, 192, 2, 0.5, software=True)
            == GERADOR.ampliar(origem, 64, 64, 192, 192, 0, 0.5, software=True))


# ------------------------------------------------------------------ ao vivo (precisa de área de trabalho e GPU)
aovivo = pytest.mark.skipif(not os.path.isfile(JANELA_TESTE) or bool(os.environ.get("CI")),
                            reason="precisa da janela de teste compilada e de uma área de trabalho com GPU")


@pytest.fixture
def jogo():
    p = subprocess.Popen([JANELA_TESTE, "30", "960", "540", "60"])
    u = ctypes.windll.user32
    u.FindWindowW.restype = wintypes.HWND
    hwnd = None
    for _ in range(80):
        time.sleep(0.1)
        hwnd = u.FindWindowW("RodaLisoJanelaTeste", None)
        if hwnd:
            break
    yield p, hwnd
    GERADOR.parar()
    p.kill()
    p.wait()


def _rivatuner_aberto():
    import psutil
    return any((p.info["name"] or "").lower() == "rtss.exe" for p in psutil.process_iter(["name"]))


@aovivo
def test_dobra_o_fps(jogo):
    if _rivatuner_aberto():
        pytest.skip("o limite geral do RivaTuner aberto também vale para o gerador e falsearia a medição")
    assert GERADOR.iniciar(jogo[1], 2, 1, sempre_visivel=True)
    time.sleep(4)
    s = GERADOR.status()
    assert s.estado == gq.ATIVO, s.mensagem
    if s.hz_monitor >= 59:
        assert 27 <= s.fps_base <= 33 and 54 <= s.fps_saida <= 66


@aovivo
def test_volta_sozinho_quando_a_gpu_reinicia(jogo):
    GERADOR.iniciar(jogo[1], 2, 1, sempre_visivel=True)
    time.sleep(1.5)
    GERADOR._dll.rl_simular_perda_gpu()
    time.sleep(3)
    s = GERADOR.status()
    assert s.estado == gq.ATIVO and s.recuperacoes == 1, s.mensagem


@aovivo
def test_desliga_quando_o_jogo_fecha(jogo):
    GERADOR.iniciar(jogo[1], 2, 1, sempre_visivel=True)
    time.sleep(1)
    jogo[0].kill()
    time.sleep(1)
    s = GERADOR.status()
    assert s.estado == gq.PARADO and "fechado" in s.mensagem


@aovivo
def test_ligar_e_desligar_varias_vezes(jogo):
    for _ in range(8):
        assert GERADOR.iniciar(jogo[1], 2, 1, sempre_visivel=True)
        time.sleep(0.1)
        GERADOR.parar()
    assert GERADOR.status().estado == gq.PARADO


def _area_de_recorte():
    r = wintypes.RECT()
    ctypes.windll.user32.GetClipCursor(ctypes.byref(r))
    return r.left, r.top, r.right, r.bottom


@aovivo
def test_tela_cheia_amplia_mantendo_a_proporcao_e_desfaz(jogo):
    assert GERADOR.iniciar(jogo[1], 2, 1, 0.5, sempre_visivel=True, tela_cheia=True)
    time.sleep(2.5)
    s = GERADOR.status()
    assert s.estado == gq.ATIVO, s.mensagem
    assert (s.largura, s.altura) == (960, 540)
    assert s.saida_largura > 960 and abs(s.saida_largura / s.saida_altura - 16 / 9) < 0.01
    GERADOR.configurar(2, 1, 0.0, tela_cheia=False)  # trocar com o gerador ligado
    time.sleep(1.5)
    s = GERADOR.status()
    assert s.estado == gq.ATIVO and (s.saida_largura, s.saida_altura) == (960, 540), s.mensagem


@aovivo
def test_desligar_devolve_o_mouse(jogo):
    antes = _area_de_recorte()
    for _ in range(3):
        assert GERADOR.iniciar(jogo[1], 2, 1, sempre_visivel=True, tela_cheia=True)
        time.sleep(0.6)
        GERADOR.parar()
    assert _area_de_recorte() == antes


@aovivo
def test_hz_do_monitor(jogo):
    assert 23 <= GERADOR.hz(jogo[1]) <= 1000


@aovivo
@pytest.mark.parametrize("filtro", list(gq.FILTROS.values()))
def test_filtros_ligados_no_jogo(jogo, filtro):
    """Ampliando e só centralizando, trocando de filtro e de nitidez com o gerador ligado."""
    assert GERADOR.iniciar(jogo[1], 2, 1, 0.5, sempre_visivel=True, tela_cheia=True, filtro=filtro)
    fim = time.monotonic() + 10
    while GERADOR.status().estado == gq.INICIANDO and time.monotonic() < fim:
        time.sleep(0.1)
    for nitidez, cheia in ((0.5, True), (0.0, True), (0.85, False), (0.0, False)):
        GERADOR.configurar(2, 1, nitidez, tela_cheia=cheia, filtro=filtro)
        time.sleep(1.0)
        s = GERADOR.status()
        assert s.estado == gq.ATIVO and s.fps_saida > 0, (nitidez, cheia, s.mensagem)
