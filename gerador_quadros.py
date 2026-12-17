"""Roda Liso - Gerador de Quadros (interface e ponte com a rl_framegen.dll).

O trabalho pesado (captura, cálculo de movimento, ritmo) fica na DLL em C++, em uma thread própria: o Python só
escolhe a janela, envia a configuração e lê o estado. O código-fonte da DLL está em native/.

Como funciona para o jogador: o jogo roda, por exemplo, a 30 FPS em janela; a DLL cria quadros intermediários e
mostra 60 por cima, podendo ampliar para a tela inteira. O gerador não injeta nada no jogo. Quem injeta, se o usuário
quiser travar o FPS, é o RivaTuner (ver limitador_fps.py).
"""
import atexit
import ctypes
import json
import os
import sys
import threading
import time
import tkinter as tk
import webbrowser
from ctypes import wintypes
from tkinter import messagebox, simpledialog

import atalho
import automacao_jogos
import limitador_fps
import perfis_jogo
import tema
from caminhos import CONGELADO, dado, gravar_atomico, recurso

VERSAO_DLL = 4
ESPERA_JANELA_S = 120   # quanto tempo o perfil espera a janela do jogo aparecer depois do aviso
ESTABILIDADE_S = 3.0    # a janela precisa ficar do mesmo tamanho por esse tempo antes de ligar
ATALHO = "Ctrl+Alt+F9"     # desligamento de emergência, dentro da DLL
_ARQUIVO = "rodaliso_gerador.json"
PARADO, INICIANDO, ATIVO, AGUARDANDO, ERRO = range(5)

MULTIPLICADORES = {
    "2x (recomendado)": 2,
    "3x": 3,
    "4x": 4,
    "Automático (taxa do monitor)": 0,
    "1x (só nitidez)": 1,
}
MODOS = {
    "Desempenho (PC fraco)": 1,
    "Qualidade": 2,
    "Simples (quase sem GPU)": 0,
}
# "Extremo" é o máximo de cada filtro; no FSR 1 o RCAS passa duas vezes (ver rl_framegen.cpp), já que um passe só tem teto.
NITIDEZ = {"Desligada": 0.0, "Baixa": 0.3, "Média": 0.55, "Alta": 0.85, "Extremo": 1.0}
# Como a imagem é ampliada na tela cheia e recebe nitidez. FSR 1 (AMD) e NIS (NVIDIA) são código aberto
# (licença MIT) e funcionam em placa de vídeo de qualquer marca.
FILTROS = {"Padrão (leve)": 0, "AMD FSR 1": 1, "NVIDIA NIS": 2}

NITIDEZ_DO_FILTRO = {n: v for n, v in NITIDEZ.items() if v}  # na aba de filtros, "desligada" não faria nada

# Limite de FPS do jogo: -1 = calculado pela taxa do monitor, 0 = não travar
AUTOMATICO, SEM_LIMITE = -1, 0
_OUTRO = "Outro valor..."

# Jogos competitivos com anticheat. O gerador não toca no processo do jogo, mas a regra é de cada empresa.
COMPETITIVOS = {
    "cs2.exe", "valorant-win64-shipping.exe", "r5apex.exe", "r5apex_dx12.exe", "fortniteclient-win64-shipping.exe",
    "tslgame.exe", "rainbowsix.exe", "league of legends.exe", "cod.exe", "overwatch.exe", "gta5.exe", "dota2.exe",
    "escapefromtarkov.exe", "bf2042.exe", "marvel-win64-shipping.exe",
}
_IGNORAR = {"explorer.exe", "applicationframehost.exe", "textinputhost.exe", "systemsettings.exe", "shellexperiencehost.exe"}


class _Config(ctypes.Structure):
    _fields_ = [("tamanho", ctypes.c_uint32), ("multiplicador", ctypes.c_int32), ("modo", ctypes.c_int32),
                ("nitidez", ctypes.c_float), ("sempre_visivel", ctypes.c_int32), ("tela_cheia", ctypes.c_int32),
                ("contador", ctypes.c_int32), ("filtro", ctypes.c_int32)]


class Status(ctypes.Structure):
    _fields_ = [("tamanho", ctypes.c_uint32), ("estado", ctypes.c_int32), ("hr", ctypes.c_int32),
                ("fps_base", ctypes.c_float), ("fps_saida", ctypes.c_float), ("ms_gpu", ctypes.c_float),
                ("atraso_ms", ctypes.c_float), ("hz_monitor", ctypes.c_float),
                ("largura", ctypes.c_int32), ("altura", ctypes.c_int32),
                ("recuperacoes", ctypes.c_uint32), ("reservado", ctypes.c_uint32),
                ("capturados", ctypes.c_uint64), ("gerados", ctypes.c_uint64), ("reais", ctypes.c_uint64),
                ("perdidos", ctypes.c_uint64), ("saida_largura", ctypes.c_int32), ("saida_altura", ctypes.c_int32),
                ("gpu", ctypes.c_wchar * 128), ("mensagem", ctypes.c_wchar * 256)]


class GeradorIndisponivel(Exception):
    """Motivo (em português) de o gerador não poder ser usado neste PC."""


class Gerador:
    """Fachada da DLL. Carrega só quando é usada: se faltar, o resto do programa continua funcionando."""

    def __init__(self, caminho=None):
        if sys.platform != "win32" or sys.getwindowsversion().build < 19041:
            raise GeradorIndisponivel("O gerador de quadros precisa do Windows 10 versão 2004 ou mais novo.")
        caminho = caminho or recurso("rl_framegen.dll")
        if not os.path.isfile(caminho):
            raise GeradorIndisponivel("O arquivo rl_framegen.dll não foi encontrado. Compile com native\\compilar.bat.")
        try:
            dll = ctypes.CDLL(caminho)
            dll.rl_versao.restype = ctypes.c_int32
            if dll.rl_versao() != VERSAO_DLL:
                raise GeradorIndisponivel("A rl_framegen.dll é de outra versão do Roda Liso. Reinstale o programa.")
        except OSError as e:
            raise GeradorIndisponivel(f"Não consegui carregar a rl_framegen.dll: {e}") from e
        dll.rl_validar_janela.argtypes = [wintypes.HWND, ctypes.c_wchar_p, ctypes.c_int32]
        dll.rl_iniciar.argtypes = [wintypes.HWND, ctypes.POINTER(_Config)]
        dll.rl_configurar.argtypes = [ctypes.POINTER(_Config)]
        dll.rl_status.argtypes = [ctypes.POINTER(Status)]
        dll.rl_hz_da_janela.argtypes = [wintypes.HWND]
        dll.rl_pasta_gravacao.argtypes, dll.rl_pasta_gravacao.restype = [ctypes.c_wchar_p], None
        dll.rl_pasta_gravacao(dado("gravacoes"))
        dll.rl_parar.argtypes, dll.rl_parar.restype = [], None
        dll.rl_interpolar_imagens.argtypes = [
            ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32, ctypes.c_float, ctypes.c_int32,
            ctypes.c_float, ctypes.c_int32, ctypes.c_char_p]
        dll.rl_ampliar_imagem.argtypes = [
            ctypes.c_char_p, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32, ctypes.c_int32,
            ctypes.c_float, ctypes.c_int32, ctypes.c_char_p]
        self._dll = dll
        atexit.register(self.parar)  # nunca deixa a thread viva quando o programa fecha

    @staticmethod
    def _config(multiplicador, modo, nitidez, sempre_visivel=False, tela_cheia=False, contador=True, filtro=0):
        return _Config(ctypes.sizeof(_Config), multiplicador, modo, nitidez, int(sempre_visivel), int(tela_cheia),
                       int(contador), filtro)

    def validar(self, hwnd) -> str:
        """'' se a janela serve; senão, o motivo."""
        motivo = ctypes.create_unicode_buffer(256)
        return "" if self._dll.rl_validar_janela(hwnd, motivo, 256) else motivo.value

    def hz(self, hwnd=None) -> int:
        """Taxa de atualização do monitor onde a janela está."""
        return self._dll.rl_hz_da_janela(hwnd)

    def iniciar(self, hwnd, multiplicador=2, modo=1, nitidez=0.0, sempre_visivel=False, tela_cheia=False,
                contador=True, filtro=0) -> bool:
        config = self._config(multiplicador, modo, nitidez, sempre_visivel, tela_cheia, contador, filtro)
        return bool(self._dll.rl_iniciar(hwnd, ctypes.byref(config)))

    def configurar(self, multiplicador, modo, nitidez, tela_cheia=False, contador=True, filtro=0):
        config = self._config(multiplicador, modo, nitidez, False, tela_cheia, contador, filtro)
        self._dll.rl_configurar(ctypes.byref(config))

    def parar(self):
        self._dll.rl_parar()

    def status(self) -> Status:
        s = Status()
        s.tamanho = ctypes.sizeof(Status)
        self._dll.rl_status(ctypes.byref(s))
        return s

    def interpolar(self, anterior: bytes, atual: bytes, largura, altura, t=0.5, modo=1, nitidez=0.0, software=False) -> bytes:
        """Interpola duas imagens BGRA (usado pelos testes de qualidade)."""
        tamanho = largura * altura * 4
        if len(anterior) != tamanho or len(atual) != tamanho:
            raise ValueError("imagem com tamanho errado")
        saida = ctypes.create_string_buffer(tamanho)
        hr = self._dll.rl_interpolar_imagens(anterior, atual, largura, altura, t, modo, nitidez, int(software), saida)
        if hr != 0:
            raise OSError(f"interpolação falhou (0x{hr & 0xFFFFFFFF:08X})")
        return saida.raw

    def ampliar(self, imagem: bytes, largura, altura, nova_largura, nova_altura, filtro=0, nitidez=0.0,
                software=False) -> bytes:
        """Só a ampliação/nitidez de uma imagem BGRA (usado pelos testes de qualidade)."""
        if len(imagem) != largura * altura * 4:
            raise ValueError("imagem com tamanho errado")
        saida = ctypes.create_string_buffer(nova_largura * nova_altura * 4)
        hr = self._dll.rl_ampliar_imagem(imagem, largura, altura, nova_largura, nova_altura, filtro, nitidez,
                                         int(software), saida)
        if hr != 0:
            raise OSError(f"ampliação falhou (0x{hr & 0xFFFFFFFF:08X})")
        return saida.raw


# ======================================================================================
# Janelas abertas
# ======================================================================================
def dados_da_janela(hwnd) -> tuple:
    """(hwnd, título, executável)"""
    import psutil
    u32 = ctypes.windll.user32
    titulo, pid = ctypes.create_unicode_buffer(256), wintypes.DWORD()
    u32.GetWindowTextW(wintypes.HWND(hwnd), titulo, 256)
    u32.GetWindowThreadProcessId(wintypes.HWND(hwnd), ctypes.byref(pid))
    try:
        exe = psutil.Process(pid.value).name()
    except psutil.Error:
        exe = "?"
    return hwnd, titulo.value.strip(), exe


def nomes_dos_limites(escolhido: int) -> dict:
    """{texto da lista: fps}. Um valor digitado pelo usuário entra na lista."""
    nomes = {"Automático (ideal)": AUTOMATICO}
    valores = sorted(set(limitador_fps.VALORES) | ({escolhido} if escolhido > 0 else set()))
    nomes.update({f"{v} FPS": v for v in valores})
    nomes.update({_OUTRO: None, "Não travar": SEM_LIMITE})
    return nomes


def _administrador() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def ler_preferencias() -> dict:
    """Opções e atalho da última vez; qualquer valor estranho volta ao padrão."""
    p = {"atalho": atalho.PADRAO, "usar_atalho": True, "mult": "2x (recomendado)", "modo": "Desempenho (PC fraco)",
         "nitidez": "Desligada", "filtro": "Padrão (leve)", "confirmados": [],
         "filtro_jogo": "AMD FSR 1", "nitidez_jogo": "Média", "cheia_jogo": False, "limite": AUTOMATICO, "tela_cheia": True, "contador": True,
         "vigiar_perfis": True}
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            g = json.load(f)
        mods, vk = (int(v) for v in g["atalho"])
        if not atalho.problema(mods, vk):
            p["atalho"] = (mods, vk)
        p["usar_atalho"] = g["usar_atalho"] is not False
        for nome, opcoes in (("mult", MULTIPLICADORES), ("modo", MODOS), ("nitidez", NITIDEZ)):
            if g[nome] in opcoes:
                p[nome] = g[nome]
        p["confirmados"] = [str(e) for e in g["confirmados"]]
        limite = g.get("limite", AUTOMATICO)  # opções novas: quem tinha o arquivo antigo mantém o resto
        if limite in (AUTOMATICO, SEM_LIMITE) or (isinstance(limite, int)
                                                  and limitador_fps.MINIMO <= limite <= limitador_fps.MAXIMO):
            p["limite"] = limite
        p["tela_cheia"] = g.get("tela_cheia", True) is not False
        p["contador"] = g.get("contador", True) is not False
        if g.get("filtro") in FILTROS:
            p["filtro"] = g["filtro"]
        for nome, opcoes in (("filtro_jogo", FILTROS), ("nitidez_jogo", NITIDEZ_DO_FILTRO)):
            if g.get(nome) in opcoes:
                p[nome] = g[nome]
        p["cheia_jogo"] = g.get("cheia_jogo") is True
        p["vigiar_perfis"] = g.get("vigiar_perfis", True) is not False
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return p


def _limite_ok(valor) -> bool:
    return valor in (AUTOMATICO, SEM_LIMITE) or limitador_fps.MINIMO <= valor <= limitador_fps.MAXIMO


def _area(hwnd) -> int:
    r = wintypes.RECT()
    if not ctypes.windll.user32.GetWindowRect(wintypes.HWND(hwnd), ctypes.byref(r)):
        return 0
    return max(0, r.right - r.left) * max(0, r.bottom - r.top)


def _perguntar_na_frente(texto, saida):
    """Pergunta Sim/Não por cima do jogo (roda em outra thread: a tela do programa não trava esperando)."""
    saida.append(ctypes.windll.user32.MessageBoxW(None, texto, "Roda Liso - perfil de jogo",
                                                  0x4 | 0x20 | 0x40000 | 0x10000) == 6)


def listar_janelas(validar) -> list:
    """[(hwnd, título, executável)] das janelas que podem ser um jogo, jogos conhecidos primeiro."""
    from presets_jogos import JOGOS
    conhecidos = {p for j in JOGOS.values() for p in j["processos"]} | COMPETITIVOS
    u32 = ctypes.windll.user32
    achadas = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visitar(hwnd, _):
        if not u32.IsWindowVisible(hwnd):
            return True
        if u32.GetWindowTextLengthW(hwnd) and not validar(hwnd):
            janela = dados_da_janela(hwnd)
            if janela[2].lower() not in _IGNORAR:
                achadas.append(janela)
        return True

    u32.EnumWindows(visitar, 0)
    achadas.sort(key=lambda j: (j[2].lower() not in conhecidos, j[1].lower()))
    return achadas


def proteger_do_limite_geral():
    """O limite geral do RivaTuner travaria a nossa própria janela. Devolve (aviso, cor) quando não dá para evitar."""
    if not limitador_fps.pasta_rtss():
        return None
    try:
        if _administrador():
            limitador_fps.proteger_programa()
        elif limitador_fps.limite_global():
            return (f"O RivaTuner tem um limite geral de {limitador_fps.limite_global()} FPS que também trava o Roda "
                    "Liso. Reabra o Roda Liso como administrador.", "#dc3545")
    except (limitador_fps.ErroLimite, OSError) as e:
        return str(e), "#ff9800"
    return None


# ======================================================================================
# Tela
# ======================================================================================
class PainelGeradorQuadros(tk.Frame):
    """Conteúdo da aba. Recebe as classes visuais do roda_liso.py para manter o mesmo estilo."""

    def __init__(self, master, painel_cls, combo_cls, botao, titulo_card, px, duas_colunas, quebrar):
        super().__init__(master, bg="#000000")
        self._px = px
        self._janelas = []
        self._gerador = None
        self._erro = ""
        self._tarefa = None
        self._travado = None  # (hwnd, exe) do jogo com o FPS travado por nós
        self._alvo = None     # (hwnd, exe) do jogo com o gerador ligado
        self._ligado = False  # o motor está ligado por esta aba (ele também serve à aba Filtros de Imagem)
        self.filtro = None    # o painel dessa outra aba
        self._pref = ler_preferencias()
        self._perfis = perfis_jogo.carregar({"mult": MULTIPLICADORES, "modo": MODOS, "nitidez": NITIDEZ, "filtro": FILTROS},
                                            _limite_ok)
        self._vigia = automacao_jogos.Vigia()
        self._rastreador = automacao_jogos.Rastreador()
        self._fila = []        # perfis de jogos que abriram e ainda não foram perguntados
        self._pergunta = None  # (resposta, perfil) da pergunta que está na tela
        self._pendencia = None  # perfil aceito, esperando a janela do jogo
        self._estaveis = {}
        self._tick = None
        self._nomes = []
        self._acionados = []  # janelas que estavam na frente quando o atalho foi pressionado (vem de outra thread)
        self._atalho = atalho.Atalho(self._acionados.append)
        try:
            self._gerador = Gerador()
        except GeradorIndisponivel as e:
            self._erro = str(e)

        esq = painel_cls(self, raio=14, padding=20)
        col = esq.conteudo
        titulo_card(col, "Configuração", "Abra o jogo em janela e aperte o atalho. O resto já vem pronto.")

        def rotulo(onde, texto):
            tk.Label(onde, text=texto, font=(tema.FONTE, 10, "bold"), fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, px(4)))

        rotulo(col, "Janela do jogo")
        linha = tk.Frame(col, bg="#121212")
        linha.pack(fill="x", pady=(0, px(10)))
        botao(linha, "ATUALIZAR", self.atualizar_janelas, cor="#4b5563").pack(side="right", padx=(px(8), 0))
        self.combo_janela = combo_cls(linha, [], fonte=(tema.FONTE, 10), altura=40)
        self.combo_janela.pack(side="left", fill="x", expand=True)

        botoes = tk.Frame(col, bg="#121212")
        botoes.pack(fill="x", pady=(0, px(14)))
        for i in (0, 1):
            botoes.grid_columnconfigure(i, weight=1, uniform="gerador")
        self.btn_ligar = botao(botoes, "LIGAR", self.ligar)
        self.btn_ligar.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.btn_desligar = botao(botoes, "DESLIGAR", self.desligar, cor="#4b5563", state="disabled")
        self.btn_desligar.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        grade = tk.Frame(col, bg="#121212")
        grade.pack(fill="x")
        for i in (0, 1):
            grade.grid_columnconfigure(i, weight=1, uniform="opcoes")

        def seletor(linha_, coluna, texto, opcoes, padrao, ao_mudar, colunas=1):
            caixa = tk.Frame(grade, bg="#121212")
            margem = (0, 0) if colunas > 1 else (0, 5) if not coluna else (5, 0)
            caixa.grid(row=linha_, column=coluna, columnspan=colunas, sticky="ew", padx=margem, pady=(0, px(10)))
            rotulo(caixa, texto)
            c = combo_cls(caixa, list(opcoes), fonte=(tema.FONTE, 10), altura=40)
            c.config(width=1)  # sem isso cada lista pede uma largura grande e as duas estouram o cartão
            c.set(padrao)
            c.pack(fill="x")
            c.bind("<<ComboboxSelected>>", lambda _e: ao_mudar())
            return c

        limites = nomes_dos_limites(self._pref["limite"])
        self.combo_mult = seletor(0, 0, "Multiplicador", MULTIPLICADORES, self._pref["mult"], self._reconfigurar)
        self.combo_limite = seletor(0, 1, "Travar o FPS do jogo em", limites,
                                    next(n for n, v in limites.items() if v == self._pref["limite"]), self._mudou_limite)
        self.combo_modo = seletor(1, 0, "Modo", MODOS, self._pref["modo"], self._reconfigurar)
        self.combo_nitidez = seletor(1, 1, "Nitidez", NITIDEZ, self._pref["nitidez"], self._reconfigurar)
        self.combo_filtro = seletor(2, 0, "Filtro de ampliação e nitidez", FILTROS, self._pref["filtro"],
                                    self._reconfigurar, colunas=2)

        linha_limite = tk.Frame(col, bg="#121212")
        linha_limite.pack(fill="x", pady=(0, px(10)))
        self.btn_travar = botao(linha_limite, "SÓ TRAVAR O FPS", self.alternar_trava, cor="#4b5563")
        self.btn_travar.pack(side="left")
        self.btn_rtss = botao(linha_limite, "BAIXAR RIVATUNER", self._baixar_rtss, cor="#4b5563")
        if not limitador_fps.pasta_rtss():
            self.btn_rtss.pack(side="left", padx=(px(8), 0))
        self.lbl_limite = tk.Label(col, font=(tema.FONTE, 9), fg="#aaaaaa", bg="#121212", anchor="w", justify="left")
        quebrar(self.lbl_limite).pack(fill="x", pady=(0, px(8)))

        def marcacao(onde, texto, variavel, ao_mudar, fonte=(tema.FONTE, 10, "bold")):
            return tk.Checkbutton(
                onde, text=texto, variable=variavel, command=ao_mudar, bg="#121212", fg="#ffffff", selectcolor="#1a1a1a",
                activebackground="#121212", activeforeground="#ffffff", anchor="w", bd=0, font=fonte)

        self.var_tela_cheia = tk.BooleanVar(value=self._pref["tela_cheia"])
        self.var_contador = tk.BooleanVar(value=self._pref["contador"])
        marcacao(col, " Ampliar para tela cheia sem bordas", self.var_tela_cheia, self._reconfigurar).pack(fill="x")
        marcacao(col, " Mostrar o FPS no canto superior esquerdo", self.var_contador, self._reconfigurar).pack(
            fill="x", pady=(0, px(10)))

        rotulo(col, "Atalho para ligar e desligar dentro do jogo")
        linha_atalho = tk.Frame(col, bg="#121212")
        linha_atalho.pack(fill="x", pady=(0, px(10)))
        self.btn_atalho = botao(linha_atalho, "ALTERAR", self.alterar_atalho, cor="#4b5563")
        self.btn_atalho.pack(side="right", padx=(px(8), 0))
        self.var_atalho = tk.BooleanVar(value=self._pref["usar_atalho"])
        self.chk_atalho = marcacao(linha_atalho, "", self.var_atalho, self._trocar_uso_do_atalho, (tema.FONTE, 12, "bold"))
        self.chk_atalho.config(fg="#38b6ff")
        self.chk_atalho.pack(side="left", fill="x", expand=True)

        direita = tk.Frame(self, bg="#000000")
        cartao_perfis = painel_cls(direita, raio=14, padding=20)
        cartao_perfis.pack(fill="x", pady=(0, px(14)))
        self._montar_perfis(cartao_perfis.conteudo, combo_cls, botao, titulo_card, px, quebrar)
        dir_ = painel_cls(direita, raio=14, padding=20)
        dir_.pack(fill="both", expand=True)
        duas_colunas(self, esq, direita)
        info = dir_.conteudo
        titulo_card(info, "Medição ao vivo", "Valores medidos pelo próprio gerador.")
        self.lbl_fps = tk.Label(info, text="—", font=(tema.FONTE, 24, "bold"), fg="#38b6ff", bg="#121212", anchor="w")
        self.lbl_fps.pack(fill="x")
        self.lbl_detalhes = tk.Label(info, text="", font=(tema.FONTE, 10), fg="#aaaaaa", bg="#121212", anchor="w", justify="left")
        self.lbl_detalhes.pack(fill="x", pady=(px(4), px(8)))
        self.lbl_status = tk.Label(info, text="Desligado.", font=(tema.FONTE, 10, "bold"), fg="#aaaaaa", bg="#121212",
                                   anchor="w", justify="left")
        quebrar(self.lbl_status).pack(fill="x", pady=(0, px(12)))
        if not _administrador():
            aviso = tk.Label(info, font=(tema.FONTE, 10), fg="#ff9800", bg="#121212", anchor="w", justify="left",
                             text="Sem permissão de administrador o gerador perde fluidez com o jogo pesado (parte dos "
                                  "quadros não chega à tela) e não consigo travar o FPS.")
            quebrar(aviso).pack(fill="x", pady=(0, px(6)))
            botao(info, "REABRIR COMO ADMINISTRADOR", self._reabrir_como_admin).pack(anchor="w", pady=(0, px(12)))
        lbl_ajuda = tk.Label(
            info, font=(tema.FONTE, 10), fg="#aaaaaa", bg="#121212", anchor="nw", justify="left",
            text="Como usar:\n"
                 "1. No jogo, escolha o modo janela ou janela sem bordas (tela cheia exclusiva não funciona).\n"
                 "2. Com o jogo na frente, aperte o atalho. Aperte de novo para desligar.\n\n"
                 "• Travar o FPS é o que deixa o movimento liso: o jogo precisa segurar esse valor com folga de placa "
                 "de vídeo. Se não segurar, abaixe os gráficos do jogo ou trave em um valor menor.\n"
                 "• Para ampliar para tela cheia, deixe a janela do jogo menor que a tela (por exemplo 1280x720). "
                 "Assim o jogo também fica mais leve.\n"
                 "• Filtro: o AMD FSR 1 e o NVIDIA NIS ampliam acompanhando as bordas e dão mais nitidez, gastando um "
                 "pouco mais da placa de vídeo. O NIS amplia no máximo 2x.\n"
                 "• O comando demora um pouco mais a responder: não é indicado para jogos competitivos.\n"
                 "• Objetos rápidos podem mostrar pequenas falhas.\n"
                 f"• {ATALHO} também desliga a qualquer momento.\n"
                 "• Ctrl+Alt+G grava alguns segundos do jogo (só no seu PC), para investigar falhas.")
        quebrar(lbl_ajuda).pack(fill="both", expand=True)

        self._mostrar_atalho()
        atexit.register(self._soltar_fps)  # nunca deixa o jogo travado depois que o programa fecha
        self._soltar_fps()                 # e devolve o que tenha ficado de um fechamento forçado
        self.bind("<Destroy>", self._ao_destruir)
        if self._gerador:
            self.after(300, self.atualizar_janelas)
            self._tick = self.after(1500, self._vigiar)
            self._registrar_atalho()
            self._ouvir_atalho()
        else:
            self._mostrar(self._erro, "#dc3545")
            for b in (self.btn_ligar, self.btn_atalho, self.chk_atalho, self.btn_travar):
                b.config(state="disabled")

    def _ao_destruir(self, ev):
        if ev.widget is self:
            self._atalho.soltar()
            self._vigia.parar()

    # ----- atalho e preferências -----
    def _guardar(self):
        self._pref.update(mult=self.combo_mult.get(), modo=self.combo_modo.get(), nitidez=self.combo_nitidez.get(),
                          filtro=self.combo_filtro.get(),
                          usar_atalho=self.var_atalho.get(), tela_cheia=self.var_tela_cheia.get(),
                          contador=self.var_contador.get(), vigiar_perfis=self.var_vigiar.get())
        try:
            gravar_atomico(dado(_ARQUIVO), json.dumps(self._pref, ensure_ascii=False).encode())
        except OSError as e:
            self._mostrar(f"Não consegui guardar a preferência: {e}", "#ff9800")

    def _mostrar_atalho(self):
        self.chk_atalho.config(text=f" {atalho.nome(*self._pref['atalho'])}")

    def _registrar_atalho(self) -> bool:
        if not self.var_atalho.get():
            self._atalho.soltar()
            return True
        if self._atalho.registrar(*self._pref["atalho"]):
            return True
        self._mostrar(f"{atalho.nome(*self._pref['atalho'])} já está em uso por outro programa (o Lossless Scaling, por "
                      "exemplo). Feche-o ou escolha outra combinação em ALTERAR.", "#ff9800")
        return False

    def _trocar_uso_do_atalho(self):
        self._guardar()
        if self._registrar_atalho():
            self._mostrar("Atalho ligado." if self.var_atalho.get() else "Atalho desligado.")

    def alterar_atalho(self):
        self._atalho.soltar()  # senão a combinação atual acionaria o gerador em vez de chegar à janela
        antigo = self._pref["atalho"]
        novo = atalho.perguntar(self, antigo, self._px)
        if novo and novo != antigo:
            self._pref["atalho"] = novo
            self.var_atalho.set(True)
            if not self._registrar_atalho():
                self._pref["atalho"] = antigo
                self._mostrar(f"{atalho.nome(*novo)} já está em uso por outro programa. Continua "
                              f"{atalho.nome(*antigo)}.", "#ff9800")
                self._atalho.registrar(*antigo)
            else:
                self._mostrar(f"Atalho alterado para {atalho.nome(*novo)}.", "#28a745")
            self._guardar()
            self._mostrar_atalho()
        else:
            self._registrar_atalho()

    def _ouvir_atalho(self):
        if self._acionados:
            hwnd = self._acionados[-1]
            self._acionados.clear()
            self.alternar(hwnd)
        self.after(40, self._ouvir_atalho)

    def alternar(self, hwnd):
        """Atalho pressionado: desliga se estiver ligado; senão liga na janela que estava na frente."""
        if self._ligado and self._gerador.status().estado in (INICIANDO, ATIVO, AGUARDANDO):
            self.desligar()
            return
        alvo = None
        if hwnd and not self._gerador.validar(hwnd):
            alvo = dados_da_janela(hwnd)
            if alvo[2].lower() in _IGNORAR:
                alvo = None
        alvo = alvo or self._janela_escolhida()  # com o Roda Liso na frente, vale a janela escolhida na lista
        if not alvo:
            self._mostrar("Atalho: deixe o jogo na frente, em modo janela, e tente de novo.", "#ff9800")
        if not alvo or not self._iniciar(alvo, pelo_atalho=True):
            ctypes.windll.user32.MessageBeep(0x30)  # o jogador está olhando o jogo, não esta tela

    def _mostrar(self, texto, cor="#aaaaaa"):
        self.lbl_status.config(text=texto, fg=cor)

    def atualizar_janelas(self):
        if not self._gerador:
            return
        atual = self._janela_escolhida()
        self._janelas = listar_janelas(self._gerador.validar)
        nomes = []
        for i, (_, titulo, exe) in enumerate(self._janelas):
            nome = f"{titulo[:44]} ({exe})"
            nomes.append(nome if nome not in nomes else f"{nome} #{i + 1}")
        self._nomes = nomes
        self.combo_janela.configurar_valores(nomes)
        if atual:
            self.combo_janela.set(next((n for n, j in zip(nomes, self._janelas) if j[0] == atual[0]), ""))
        if not nomes:
            self._mostrar("Nenhuma janela encontrada. Abra o jogo e clique em ATUALIZAR.", "#ff9800")

    def _janela_escolhida(self):
        i = self.combo_janela.current()
        return self._janelas[i] if 0 <= i < len(self._janelas) else None

    def _opcoes(self):
        return MULTIPLICADORES[self.combo_mult.get()], MODOS[self.combo_modo.get()], NITIDEZ[self.combo_nitidez.get()]

    def _extras(self):
        return {"tela_cheia": self.var_tela_cheia.get(), "contador": self.var_contador.get(),
                "filtro": FILTROS[self.combo_filtro.get()]}

    def _reconfigurar(self):
        if self._gerador and self._ligado:
            self._gerador.configurar(*self._opcoes(), **self._extras())
        self._guardar()
        self._aplicar_limite()  # o limite automático muda junto com o multiplicador


    # ----- perfis de jogo -----
    def _montar_perfis(self, col, combo_cls, botao, titulo_card, px, quebrar):
        titulo_card(col, "Perfis de jogo", "Guarde as opções de um jogo. Quando ele abrir, o Roda Liso pergunta se aplica.")
        self.combo_perfis = combo_cls(col, [], fonte=(tema.FONTE, 10), altura=40)
        self.combo_perfis.config(width=1)
        self.combo_perfis.pack(fill="x", pady=(0, px(8)))
        self.combo_perfis.bind("<<ComboboxSelected>>", lambda _e: self._escolheu_perfil())
        self.lbl_perfil = tk.Label(col, font=(tema.FONTE, 9), fg="#aaaaaa", bg="#121212", anchor="w", justify="left")
        quebrar(self.lbl_perfil).pack(fill="x", pady=(0, px(8)))
        linha = tk.Frame(col, bg="#121212")
        linha.pack(fill="x", pady=(0, px(8)))
        botao(linha, "SALVAR PERFIL...", self.salvar_perfil).pack(side="left")
        self.btn_excluir_perfil = botao(linha, "EXCLUIR", self.excluir_perfil, cor="#4b5563")
        self.btn_excluir_perfil.pack(side="left", padx=(px(8), 0))
        self.var_vigiar = tk.BooleanVar(value=self._pref["vigiar_perfis"])
        tk.Checkbutton(
            col, text=" Avisar quando um jogo com perfil abrir", variable=self.var_vigiar, command=self._guardar,
            bg="#121212", fg="#ffffff", selectcolor="#1a1a1a", activebackground="#121212", activeforeground="#ffffff",
            anchor="w", bd=0, font=(tema.FONTE, 10, "bold")).pack(fill="x")
        self.lbl_vigia = tk.Label(col, font=(tema.FONTE, 9), fg="#aaaaaa", bg="#121212", anchor="w", justify="left")
        quebrar(self.lbl_vigia).pack(fill="x", pady=(px(4), 0))
        self._listar_perfis()

    def _listar_perfis(self, escolher=""):
        self.combo_perfis.configurar_valores([p["nome"] for p in self._perfis])
        self.combo_perfis.set(escolher)
        self.lbl_perfil.config(text=("" if self._perfis else
                                     "Nenhum perfil ainda. Escolha a janela do jogo, ajuste as opções e clique em "
                                     "SALVAR PERFIL."))
        self.btn_excluir_perfil.config(state="normal" if escolher else "disabled")

    def _perfil_escolhido(self):
        return perfis_jogo.com_nome(self._perfis, self.combo_perfis.get())

    def _escolheu_perfil(self):
        p = self._perfil_escolhido()
        if p:
            self._carregar_perfil(p)

    def _carregar_perfil(self, p):
        """Coloca as opções do perfil nos controles (liga o gerador só quem chama _iniciar)."""
        self.combo_mult.set(p["mult"])
        self.combo_modo.set(p["modo"])
        self.combo_nitidez.set(p["nitidez"])
        self.combo_filtro.set(p["filtro"])
        self.var_tela_cheia.set(p["tela_cheia"])
        self.var_contador.set(p["contador"])
        self._definir_limite(p["limite"], aplicar=False)
        self.combo_perfis.set(p["nome"])
        self.btn_excluir_perfil.config(state="normal")
        self.lbl_perfil.config(text=f"{p['exe']}: {perfis_jogo.resumo(p)}")
        self._reconfigurar()

    def _perfil_dos_controles(self, nome, exe, avisar):
        return {"nome": nome, "exe": exe, "mult": self.combo_mult.get(), "modo": self.combo_modo.get(),
                "nitidez": self.combo_nitidez.get(), "filtro": self.combo_filtro.get(), "limite": self._pref["limite"],
                "tela_cheia": self.var_tela_cheia.get(), "contador": self.var_contador.get(), "avisar": avisar}

    def salvar_perfil(self):
        atual, janela = self._perfil_escolhido(), self._janela_escolhida()
        if atual:
            nome, exe, avisar = atual["nome"], atual["exe"], atual["avisar"]
        else:
            nome, exe, avisar = (janela[1][:perfis_jogo.MAX_NOME], janela[2], True) if janela else ("", "", True)
        while True:
            resposta = perfis_jogo.perguntar(self, self._px, nome, exe, avisar)
            if not resposta:
                return
            nome, exe, avisar = resposta["nome"], resposta["exe"], resposta["avisar"]
            igual = perfis_jogo.com_nome(self._perfis, nome)
            if igual and not (atual and igual["nome"].casefold() == atual["nome"].casefold()) and not messagebox.askyesno(
                    "Perfil de jogo", f"Já existe um perfil chamado \"{igual['nome']}\". Substituir pelas opções atuais?"):
                continue
            lista, erro = perfis_jogo.salvar(self._perfis, self._perfil_dos_controles(nome, exe, avisar))
            if erro:
                messagebox.showwarning("Perfil de jogo", erro)
                continue
            try:
                perfis_jogo.guardar(lista)
            except OSError as e:
                messagebox.showerror("Perfil de jogo", f"Não consegui guardar o perfil: {e}")
                return
            self._perfis = lista
            self._listar_perfis(nome)
            self.lbl_perfil.config(text=f"Perfil salvo. {exe}: {perfis_jogo.resumo(perfis_jogo.com_nome(lista, nome))}")
            return

    def excluir_perfil(self):
        p = self._perfil_escolhido()
        if not p or not messagebox.askyesno("Perfil de jogo", f"Excluir o perfil \"{p['nome']}\"?"):
            return
        lista = perfis_jogo.excluir(self._perfis, p["nome"])
        try:
            perfis_jogo.guardar(lista)
        except OSError as e:
            messagebox.showerror("Perfil de jogo", f"Não consegui guardar a lista: {e}")
            return
        self._perfis = lista
        self._listar_perfis()

    # ----- vigia: perfis e filtros armados -----
    def _vigiar(self):
        self._tick = None
        try:
            self._vigiar_uma_vez()
        except Exception as e:  # o vigia nunca derruba o programa; o motivo aparece na tela
            self.lbl_vigia.config(text=f"O aviso de jogos parou: {e}", fg="#ff9800")
        self._tick = self.after(1000, self._vigiar)

    def _vigiar_uma_vez(self):
        avisar = {p["exe"]: p for p in self._perfis if p["avisar"]} if self.var_vigiar.get() else {}
        armados = automacao_jogos.armados()
        nomes = set(avisar) | {e for a in armados for e in a["exes"]}
        self._vigia.observar(nomes)
        texto = ("Aguardando: " + ", ".join(sorted(avisar))) if avisar else (
            "Aviso desligado." if not self.var_vigiar.get() else "Nenhum perfil com aviso.")
        if self.lbl_vigia.cget("text") != texto or self.lbl_vigia.cget("fg") != "#aaaaaa":
            self.lbl_vigia.config(text=texto, fg="#aaaaaa")
        self._desligar_removidos()
        achados = self._vigia.ultimo(nomes) if nomes else {}
        if achados is not None:
            for _chave, exe in self._rastreador.novos(achados, set(avisar)):
                self._fila.append(avisar[exe])
            self._ligar_armados(achados, armados)
        self._andar_perguntas()
        self._andar_pendencia()

    def _andar_perguntas(self):
        if self._pergunta:
            saida, perfil = self._pergunta
            if saida:
                self._pergunta = None
                if saida[0]:
                    self._pendencia = {"perfil": perfil, "fim": time.monotonic() + ESPERA_JANELA_S}
            return
        while self._fila:
            perfil = self._fila.pop(0)
            if self._ligado and self._alvo and self._alvo[1].lower() == perfil["exe"]:
                continue  # o gerador já está nesse jogo
            texto = (f"{perfil['nome']} ({perfil['exe']}) abriu.\n\nAplicar o perfil e ligar o Gerador de Quadros quando "
                     f"a janela do jogo aparecer?\n\n{perfis_jogo.resumo(perfil)}")
            saida = []
            threading.Thread(target=_perguntar_na_frente, args=(texto, saida), daemon=True, name="pergunta-perfil").start()
            self._pergunta = (saida, perfil)
            return

    def _andar_pendencia(self):
        pend = self._pendencia
        if not pend:
            return
        perfil = pend["perfil"]
        if time.monotonic() > pend["fim"]:
            self._pendencia = None
            self._mostrar(f"A janela de {perfil['nome']} não apareceu a tempo. Escolha a janela e clique em LIGAR.", "#ff9800")
            ctypes.windll.user32.MessageBeep(0x30)
            return
        alvo = self._janela_estavel({perfil["exe"]})
        if alvo:
            self._pendencia = None
            self._aplicar_e_ligar(perfil, alvo)

    def _aplicar_e_ligar(self, perfil, alvo):
        self._carregar_perfil(perfil)
        self.atualizar_janelas()
        self.combo_janela.set(next((n for n, j in zip(self._nomes, self._janelas) if j[0] == alvo[0]), ""))
        self._iniciar(alvo, pelo_atalho=True)

    def _janela_estavel(self, exes):
        """Maior janela de jogo desses processos, depois de ficar do mesmo tamanho por alguns segundos
        (assim não pega a tela de abertura nem o iniciador do jogo)."""
        chave = tuple(sorted(exes))
        candidatas = [j for j in listar_janelas(self._gerador.validar) if j[2].lower() in exes]
        if not candidatas:
            self._estaveis.pop(chave, None)
            return None
        melhor = max(candidatas, key=lambda j: _area(j[0]))
        marca, agora = (melhor[0], _area(melhor[0])), time.monotonic()
        visto = self._estaveis.get(chave)
        if not visto or visto[0] != marca:
            self._estaveis[chave] = (marca, agora)
            return None
        return melhor if agora - visto[1] >= ESTABILIDADE_S else None

    def _motor_ocupado(self) -> bool:
        return self._ligado or bool(self.filtro and self.filtro._ligado)

    def _ligar_armados(self, achados, armados):
        """Filtro de imagem pedido pelo Agente de IA ou pelo Empurrãozinho: liga quando o jogo abre."""
        if not self.filtro:
            return
        for a in armados:
            novos = [c for c, n in achados.items() if n in a["exes"] and c not in a["tratados"]]
            if not novos:
                continue
            if self._motor_ocupado():
                automacao_jogos.definir_estado(a["origem"], "Jogo aberto. Aguardando o Gerador de Quadros ou o filtro "
                                                            "atual terminar para ligar.")
                continue
            alvo = self._janela_estavel(a["exes"])
            if not alvo:
                automacao_jogos.definir_estado(a["origem"], f"{a['jogo']} aberto. Aguardando a janela do jogo.")
                continue
            for c in novos:
                automacao_jogos.marcar_tratado(a["origem"], c)
            ok = self.filtro.ligar_automatico(a["origem"], alvo, a["filtro"], a["nitidez"], a["tela_cheia"])
            automacao_jogos.definir_estado(a["origem"], f"Filtro ligado em {a['jogo']}." if ok else
                                           "Não consegui ligar o filtro: " + self.filtro.lbl_status.cget("text"))
            return  # um motor só: o resto espera

    def _desligar_removidos(self):
        removidos = automacao_jogos.para_desligar()
        if removidos and self.filtro and self.filtro.origem in removidos:
            self.filtro.desligar()

    # ----- limite de FPS -----
    def _mudou_limite(self):
        nomes = nomes_dos_limites(self._pref["limite"])
        valor = nomes.get(self.combo_limite.get(), AUTOMATICO)
        if valor is None:  # "Outro valor..."
            valor = simpledialog.askinteger(
                "Limite de FPS", f"Travar o jogo em quantos FPS? ({limitador_fps.MINIMO} a {limitador_fps.MAXIMO})",
                parent=self, minvalue=limitador_fps.MINIMO, maxvalue=limitador_fps.MAXIMO)
            if valor is None:
                valor = self._pref["limite"]
        self._definir_limite(valor)

    def _definir_limite(self, valor, aplicar=True):
        self._pref["limite"] = valor
        nomes = nomes_dos_limites(valor)
        self.combo_limite.configurar_valores(list(nomes))
        self.combo_limite.set(next(n for n, v in nomes.items() if v == valor))
        if aplicar:
            self._guardar()
            self._aplicar_limite()

    def _aplicar_limite(self):
        alvo = self._alvo or self._travado
        if alvo:
            self._travar(*alvo)

    def _fps_do_limite(self, hwnd) -> int:
        v = self._pref["limite"]
        if v != AUTOMATICO:
            return v
        return limitador_fps.limite_automatico(self._gerador.hz(hwnd), MULTIPLICADORES[self.combo_mult.get()])

    def _avisar_limite(self, texto, cor="#aaaaaa"):
        self.lbl_limite.config(text=texto, fg=cor)

    def _travar(self, hwnd, exe) -> bool:
        """Trava o jogo no FPS escolhido. O gerador funciona mesmo se não der; só avisa o motivo."""
        fps = self._fps_do_limite(hwnd)
        if not fps:
            self._soltar_jogo(exe)  # a proteção do próprio gerador continua
            self._avisar_limite("FPS do jogo não travado.")
            return False
        if exe.lower() in COMPETITIVOS:
            self._avisar_limite(f"Jogo com anticheat: não travo o FPS por fora. Se quiser, limite em {fps} FPS nas "
                                "opções do próprio jogo.", "#ff9800")
            return False
        if not limitador_fps.pasta_rtss():
            self._avisar_limite(f"Para travar o FPS instale o RivaTuner (gratuito), ou limite em {fps} FPS nas opções "
                                "do próprio jogo.", "#ff9800")
            return False
        if not _administrador():
            self._avisar_limite(f"Para travar o FPS abra o Roda Liso como administrador, ou limite em {fps} FPS nas "
                                "opções do próprio jogo.", "#ff9800")
            return False
        try:
            limitador_fps.limitar(exe, fps)
        except (limitador_fps.ErroLimite, OSError) as e:
            self._avisar_limite(str(e), "#ff9800")
            return False
        self._travado = (hwnd, exe)
        self.btn_travar.config(text="SOLTAR O FPS")
        self._avisar_limite(f"{exe} travado em {fps} FPS pelo RivaTuner (pode levar alguns segundos para valer).",
                            "#28a745")
        return True

    def _proteger_gerador(self):
        aviso = proteger_do_limite_geral()
        if aviso:
            self._avisar_limite(*aviso)

    def _soltar_jogo(self, exe):
        self._travado = None
        self.btn_travar.config(text="SÓ TRAVAR O FPS")
        try:
            limitador_fps.restaurar(exe)
        except (limitador_fps.ErroLimite, OSError) as e:
            self._avisar_limite(str(e), "#ff9800")

    def _soltar_fps(self):
        self._travado = self._alvo = None
        try:
            limitador_fps.restaurar()
        except (limitador_fps.ErroLimite, OSError):
            pass  # sem permissão agora: o estado fica guardado e é devolvido na próxima vez
        try:
            self.btn_travar.config(text="SÓ TRAVAR O FPS")
            self._avisar_limite("")
        except tk.TclError:
            pass  # janela já fechada (chamada ao sair)

    def alternar_trava(self):
        if self._travado:
            self._soltar_fps()
            return
        alvo = self._janela_escolhida()
        if not alvo:
            self._avisar_limite("Escolha a janela do jogo.", "#ff9800")
            return
        self._travar(alvo[0], alvo[2])

    def _baixar_rtss(self):
        webbrowser.open(limitador_fps.URL_RTSS)

    def _reabrir_como_admin(self):
        # no executável publicado sys.executable já é o programa; no código-fonte é o Python + o script
        partes = sys.argv[1:] if CONGELADO else [os.path.abspath(sys.argv[0]), *sys.argv[1:]]
        args = " ".join(f'"{a}"' for a in partes)
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, args, os.getcwd(), 1) > 32:
            self.winfo_toplevel().destroy()

    def ligar(self):
        alvo = self._janela_escolhida()
        if not alvo:
            self._mostrar("Escolha a janela do jogo.", "#ff9800")
            return
        self._iniciar(alvo)

    def _confirmar(self, titulo, exe, pelo_atalho) -> bool:
        """Jogos online: pergunta uma vez por jogo."""
        if exe.lower() not in COMPETITIVOS or exe.lower() in self._pref["confirmados"]:
            return True
        texto = (f"{titulo} é um jogo com modo online e anticheat.\n\nO Roda Liso não altera nem lê o jogo, mas cada empresa "
                 "decide o que permite, e isto aumenta o atraso dos comandos.\n\nUsar mesmo assim? (não pergunto de novo "
                 "para este jogo)")
        if pelo_atalho:  # o jogo está na frente: a pergunta precisa aparecer por cima dele
            sim = ctypes.windll.user32.MessageBoxW(None, texto, "Roda Liso - jogo online", 0x4 | 0x30 | 0x10000 | 0x40000) == 6
        else:
            sim = messagebox.askyesno("Jogo online", texto)
        if sim:
            self._pref["confirmados"].append(exe.lower())
            self._guardar()
        return sim

    def _iniciar(self, alvo, pelo_atalho=False) -> bool:
        hwnd, titulo, exe = alvo
        if not self._confirmar(titulo, exe, pelo_atalho):
            return True  # foi uma escolha, não um erro
        if self.filtro:
            self.filtro.ceder_motor()
        self._soltar_fps()
        self._proteger_gerador()
        self._ligado = False
        if not self._gerador.iniciar(hwnd, *self._opcoes(), **self._extras()):
            self._soltar_fps()
            self._mostrar(self._gerador.status().mensagem or "Não consegui iniciar.", "#dc3545")
            if not pelo_atalho:
                self.atualizar_janelas()
            return False
        self.btn_ligar.config(state="disabled")
        self.btn_desligar.config(state="normal")
        self._ligado = True
        self._alvo = (hwnd, exe)
        self._travar(hwnd, exe)
        ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(hwnd))
        self._acompanhar()
        return True

    def ceder_motor(self):
        """A aba Filtros de Imagem vai usar o motor: o gerador desliga."""
        if not self._ligado:
            return
        if self._tarefa:
            self.after_cancel(self._tarefa)
            self._tarefa = None
        self.desligar()
        self.lbl_fps.config(text="—")
        self._mostrar("Desligado: o filtro da aba Filtros de Imagem foi ligado.")

    def desligar(self):
        self._ligado = False
        if self._gerador:
            self._gerador.parar()
        self._soltar_fps()
        self._atualizar_tela()

    def _acompanhar(self):
        if self._tarefa:
            self.after_cancel(self._tarefa)
        self._tarefa = None
        if self._atualizar_tela():
            self._tarefa = self.after(500, self._acompanhar)
        else:
            self._ligado = False
            self._soltar_fps()  # desligou sozinho: o jogo fechou ou foi usado Ctrl+Alt+F9

    def _atualizar_tela(self) -> bool:
        """Devolve True enquanto o gerador estiver ligado."""
        s = self._gerador.status()
        ligado = s.estado in (INICIANDO, ATIVO, AGUARDANDO)
        cor = {ATIVO: "#28a745", ERRO: "#dc3545", AGUARDANDO: "#ff9800"}.get(s.estado, "#aaaaaa")
        self._mostrar(s.mensagem, cor)
        if s.fps_saida > 0:
            self.lbl_fps.config(text=f"{s.fps_base:.0f} → {s.fps_saida:.0f} FPS")
        elif not ligado:
            self.lbl_fps.config(text="—")
        if s.largura:
            tamanho = f"{s.largura}x{s.altura}"
            if (s.saida_largura, s.saida_altura) != (s.largura, s.altura):
                tamanho += f" ampliado para {s.saida_largura}x{s.saida_altura}"
            self.lbl_detalhes.config(
                text=f"{tamanho}, monitor de {s.hz_monitor:.0f} Hz\nGPU: {s.ms_gpu:.1f} ms por quadro gerado\n"
                     f"Atraso adicionado: cerca de {s.atraso_ms:.0f} ms\nQuadros pulados: {s.perdidos}")
        if not ligado:
            self.btn_ligar.config(state="normal")
            self.btn_desligar.config(state="disabled")
        return ligado


class PainelFiltros(tk.Frame):
    """Aba Filtros de Imagem: nitidez e ampliação (FSR 1 / NIS) sem gerar quadros e sem preset.
    Usa o mesmo motor do Gerador de Quadros, então só um dos dois fica ligado por vez."""

    def __init__(self, master, gerador, painel_cls, combo_cls, botao, titulo_card, px, duas_colunas, quebrar):
        super().__init__(master, bg="#000000")
        self._g = gerador  # PainelGeradorQuadros: dono do motor, das preferências e do aviso de jogo online
        gerador.filtro = self
        self._motor = gerador._gerador
        self._ligado = False
        self.origem = None  # "agente"/"empurrao" quando o filtro foi ligado automaticamente por eles
        self._tarefa = None
        self._janelas = []
        pref = gerador._pref

        esq = painel_cls(self, raio=14, padding=20)
        col = esq.conteudo
        titulo_card(col, "Filtro", "Só nitidez e ampliação, sem gerar quadros e sem mexer no jogo.")

        def rotulo(texto):
            tk.Label(col, text=texto, font=(tema.FONTE, 10, "bold"), fg="#ffffff", bg="#121212").pack(
                anchor="w", pady=(0, px(4)))

        def seletor(texto, opcoes, padrao):
            rotulo(texto)
            c = combo_cls(col, list(opcoes), fonte=(tema.FONTE, 10), altura=40)
            c.config(width=1)
            c.set(padrao)
            c.pack(fill="x", pady=(0, px(10)))
            c.bind("<<ComboboxSelected>>", lambda _e: self._mudou())
            return c

        rotulo("Janela do jogo")
        linha = tk.Frame(col, bg="#121212")
        linha.pack(fill="x", pady=(0, px(10)))
        botao(linha, "ATUALIZAR", self.atualizar_janelas, cor="#4b5563").pack(side="right", padx=(px(8), 0))
        self.combo_janela = combo_cls(linha, [], fonte=(tema.FONTE, 10), altura=40)
        self.combo_janela.pack(side="left", fill="x", expand=True)

        botoes = tk.Frame(col, bg="#121212")
        botoes.pack(fill="x", pady=(0, px(14)))
        for i in (0, 1):
            botoes.grid_columnconfigure(i, weight=1, uniform="filtros")
        self.btn_ligar = botao(botoes, "LIGAR FILTRO", self.ligar)
        self.btn_ligar.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.btn_desligar = botao(botoes, "DESLIGAR", self.desligar, cor="#4b5563", state="disabled")
        self.btn_desligar.grid(row=0, column=1, sticky="ew", padx=(5, 0))

        self.combo_filtro = seletor("Filtro", FILTROS, pref["filtro_jogo"])
        self.combo_nitidez = seletor("Nitidez", NITIDEZ_DO_FILTRO, pref["nitidez_jogo"])
        self.var_tela_cheia = tk.BooleanVar(value=pref["cheia_jogo"])
        tk.Checkbutton(
            col, text=" Ampliar para tela cheia sem bordas", variable=self.var_tela_cheia, command=self._mudou,
            bg="#121212", fg="#ffffff", selectcolor="#1a1a1a", activebackground="#121212", activeforeground="#ffffff",
            anchor="w", bd=0, font=(tema.FONTE, 10, "bold")).pack(fill="x", pady=(0, px(10)))

        dir_ = painel_cls(self, raio=14, padding=20)
        duas_colunas(self, esq, dir_)
        info = dir_.conteudo
        titulo_card(info, "Situação", "O filtro vale enquanto a janela escolhida estiver na frente.")
        self.lbl_status = tk.Label(info, text="Desligado.", font=(tema.FONTE, 10, "bold"), fg="#aaaaaa",
                                   bg="#121212", anchor="w", justify="left")
        quebrar(self.lbl_status).pack(fill="x", pady=(0, px(4)))
        self.lbl_detalhes = tk.Label(info, text="", font=(tema.FONTE, 10), fg="#aaaaaa", bg="#121212", anchor="w",
                                     justify="left")
        quebrar(self.lbl_detalhes).pack(fill="x", pady=(0, px(12)))
        ajuda = tk.Label(
            info, font=(tema.FONTE, 10), fg="#aaaaaa", bg="#121212", anchor="nw", justify="left",
            text="Como usar:\n"
                 "1. No jogo, escolha o modo janela ou janela sem bordas.\n"
                 "2. Escolha a janela, o filtro e a nitidez, e clique em LIGAR FILTRO.\n\n"
                 "• Para desligar: botão DESLIGAR ou Ctrl+Alt+F9.\n"
                 "• Nitidez não aumenta o FPS. O ganho vem de rodar o jogo em resolução menor (por exemplo 1280x720) "
                 "e marcar a tela cheia. O NIS amplia no máximo 2x.\n"
                 "• Aumenta um pouco o atraso dos comandos: não é indicado para jogos competitivos.\n"
                 "• Ligar o filtro desliga o Gerador de Quadros, que já tem estes filtros nas opções dele.")
        quebrar(ajuda).pack(fill="both", expand=True)

        if self._motor:
            self.bind("<Map>", lambda _e: self.atualizar_janelas())  # ao abrir a aba
        else:
            self._mostrar(gerador._erro, "#dc3545")
            self.btn_ligar.config(state="disabled")

    def _mostrar(self, texto, cor="#aaaaaa"):
        self.lbl_status.config(text=texto, fg=cor)

    def atualizar_janelas(self):
        i = self.combo_janela.current()
        atual = self._janelas[i] if 0 <= i < len(self._janelas) else None
        self._janelas = listar_janelas(self._motor.validar)
        nomes = []
        for n, (_, titulo, exe) in enumerate(self._janelas):
            nome = f"{titulo[:44]} ({exe})"
            nomes.append(nome if nome not in nomes else f"{nome} #{n + 1}")
        self.combo_janela.configurar_valores(nomes)
        if atual:
            self.combo_janela.set(next((n for n, j in zip(nomes, self._janelas) if j[0] == atual[0]), ""))

    def _opcoes(self):
        """Argumentos do motor: multiplicador 1 = não gera quadros."""
        return (1, MODOS["Desempenho (PC fraco)"], NITIDEZ_DO_FILTRO[self.combo_nitidez.get()]), {
            "tela_cheia": self.var_tela_cheia.get(), "contador": False, "filtro": FILTROS[self.combo_filtro.get()]}

    def _mudou(self):
        self._g._pref.update(filtro_jogo=self.combo_filtro.get(), nitidez_jogo=self.combo_nitidez.get(),
                             cheia_jogo=self.var_tela_cheia.get())
        self._g._guardar()
        if self._ligado:
            posicionais, nomeados = self._opcoes()
            self._motor.configurar(*posicionais, **nomeados)

    def ligar(self):
        i = self.combo_janela.current()
        if not 0 <= i < len(self._janelas):
            self._mostrar("Escolha a janela do jogo.", "#ff9800")
            return
        self._iniciar(self._janelas[i], False)

    def ligar_automatico(self, origem, alvo, filtro, nitidez, tela_cheia) -> bool:
        """Liga o filtro pedido pelo Agente de IA ou pelo Empurrãozinho (o jogo acabou de abrir)."""
        self.combo_filtro.set(next((n for n, v in FILTROS.items() if v == filtro), "AMD FSR 1"))
        self.combo_nitidez.set(next((n for n, v in NITIDEZ_DO_FILTRO.items() if abs(v - nitidez) < 1e-6), "Média"))
        self.var_tela_cheia.set(tela_cheia)
        if not self._iniciar(alvo, True):
            return False
        self.origem = origem
        return self._ligado

    def _iniciar(self, alvo, pelo_atalho) -> bool:
        hwnd, titulo, exe = alvo
        if not self._g._confirmar(titulo, exe, pelo_atalho):
            return False
        self._g.ceder_motor()
        aviso = proteger_do_limite_geral()
        posicionais, nomeados = self._opcoes()
        if not self._motor.iniciar(hwnd, *posicionais, **nomeados):
            self._encerrar(self._motor.status().mensagem or "Não consegui iniciar.", "#dc3545")
            self.atualizar_janelas()
            return False
        self.origem = None
        self._ligado = True
        self.btn_ligar.config(state="disabled")
        self.btn_desligar.config(state="normal")
        self.lbl_detalhes.config(text=aviso[0] if aviso else "", fg=aviso[1] if aviso else "#aaaaaa")
        ctypes.windll.user32.SetForegroundWindow(wintypes.HWND(hwnd))
        self._acompanhar()
        return True

    def desligar(self):
        if self._ligado:
            self._motor.parar()
        self._encerrar("Desligado.")

    def ceder_motor(self):
        """O Gerador de Quadros vai usar o motor: o filtro desliga."""
        if self._ligado:
            self._motor.parar()
            self._encerrar("Desligado: o Gerador de Quadros foi ligado.")

    def _encerrar(self, texto, cor="#aaaaaa"):
        self._ligado = False
        self.origem = None
        if self._tarefa:
            self.after_cancel(self._tarefa)
            self._tarefa = None
        self.btn_ligar.config(state="normal")
        self.btn_desligar.config(state="disabled")
        self.lbl_detalhes.config(text="", fg="#aaaaaa")
        self._mostrar(texto, cor)

    def _acompanhar(self):
        self._tarefa = None
        s = self._motor.status()
        if s.estado not in (INICIANDO, ATIVO, AGUARDANDO):  # o jogo fechou, erro ou Ctrl+Alt+F9
            self._encerrar(s.mensagem, "#dc3545" if s.estado == ERRO else "#aaaaaa")
            return
        self._mostrar(s.mensagem, {ATIVO: "#28a745", AGUARDANDO: "#ff9800"}.get(s.estado, "#aaaaaa"))
        if s.largura and self.lbl_detalhes.cget("fg") == "#aaaaaa":  # não cobre um aviso em destaque
            tamanho = f"{s.largura}x{s.altura}"
            if (s.saida_largura, s.saida_altura) != (s.largura, s.altura):
                tamanho += f" ampliado para {s.saida_largura}x{s.saida_altura}"
            self.lbl_detalhes.config(text=tamanho)
        self._tarefa = self.after(500, self._acompanhar)
