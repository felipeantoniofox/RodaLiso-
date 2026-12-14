"""Roda Liso - Performance AMD: limite de consumo e clock da placa de vídeo integrada.

Como funciona
  O Ryzen tem um controlador de energia interno (SMU). Falamos com ele pelo PawnIO, um driver assinado que o
  próprio usuário instala (https://pawnio.eu). O Roda Liso não instala driver nenhum. O módulo
  pawnio/RyzenSMU.bin é o original assinado do projeto PawnIO.Modules (LGPL-2.1).
  Endereços e números dos comandos: documentados no projeto RyzenAdj (LGPL-3); nenhum código foi copiado.

De onde vem o ganho (medido em um Ryzen 5 7535HS)
  O controlador usa sempre o MENOR valor entre o pedido e o teto gravado na BIOS. Nos modos mais calmos da Lenovo o
  notebook usa 22 W contínuos e 25 W de pico, mas o teto dele é 27 W e 33 W. Para chegar lá, o programa:
  1. coloca o Windows no modo de energia "Melhor desempenho" (no modo automático da Lenovo, os limites seguem essa
     escolha depois de uns 10 s; no modo Desempenho do Fn+Q o notebook já está no teto);
  2. pede o consumo escolhido, até +50%, e relê para mostrar o que foi aceito de verdade;
  3. alonga o tempo da média do consumo contínuo (de 5 para 30 s), para o pico permitido durar mais.
  Acima do teto da BIOS não há comando que funcione; mexer na BIOS pode inutilizar o notebook e não é feito aqui.

Proteções
  * só processadores da lista FAMILIAS e só com o notebook na tomada;
  * o pedido máximo é +50% sobre o consumo lido do próprio notebook, e nunca passa do máximo da AMD;
  * a temperatura é medida a cada segundo: 90 °C, falha de leitura, bateria ou o notebook reduzindo o limite
    por conta própria desligam tudo na hora;
  * enquanto ativo, o processador recebe o limite térmico de 88 °C (o de fábrica costuma ser 100 °C): ele mesmo se
    segura antes dos 90 °C, e o ajuste pode continuar ligado durante o jogo;
  * os limites de corrente e de temperatura do gabinete nunca são alterados;
  * nada é gravado no processador: reiniciar o PC desfaz tudo. O modo de energia do Windows é devolvido ao desligar
    ou, se o PC caiu, na próxima abertura do programa;
  * um segundo processo devolve os valores originais se o Roda Liso fechar de repente.

Limitação: não existe comando conhecido para devolver o clock da GPU ao modo automático. Ao desligar, ele volta
ao máximo de fábrica; o automático só retorna ao reiniciar o PC. Por isso o clock é opcional e separado.
"""
import ctypes
import json
import os
import re
import struct
import subprocess
import sys
import threading
import time
import uuid
import winreg
from contextlib import contextmanager
from ctypes import wintypes

import psutil

from caminhos import CONGELADO, dado, gravar_atomico, recurso

TEMPERATURA_MAXIMA = 90.0   # °C: duas leituras seguidas (2 s) retiram as destravas
TEMPERATURA_CRITICA = 95.0  # °C: uma única leitura já retira
LIMITE_TERMICO = 88         # °C: o próprio processador se segura aqui, antes de chegar aos 90
AUMENTO_MAXIMO = 0.50       # +50% sobre o consumo lido do notebook
AUMENTO_CLOCK = 0.20        # +20% sobre o clock máximo de fábrica da placa integrada
MEDIA_S = 30                # s: maior tempo de média que o processador aceita
ESPERA_MODO_S = 15.0        # o notebook leva uns 10 s para trocar os limites depois do modo de energia
INTERVALO_S = 1.0
FALHAS_TOLERADAS = 3        # leituras seguidas com erro
REAPLICACOES_POR_MINUTO = 6

# (família, modelo) do processador -> dados da plataforma. Só entra aqui o que foi testado de verdade.
FAMILIAS = {
    (25, 68): {"nome": "Ryzen 6000 / 7035 (Rembrandt)", "codigo": 10, "tabelas": (0x450004, 0x450005),
               "media": {0x450005: 0xA84}},   # onde a tabela guarda o tempo da média (conferido só nesta versão),
}
LIMITES = ("stapm", "fast", "slow", "apu")
PRINCIPAIS = ("slow", "fast")  # o STAPM oscila sozinho com o calor do gabinete (30 a 33 W): não serve de sinal

# Caixa de mensagens MP1 do Rembrandt
_MSG, _RESPOSTA, _ARGUMENTOS = 0x3B10528, 0x3B10578, 0x3B10998
_CMD = {"stapm": 0x14, "fast": 0x15, "slow": 0x16, "apu": 0x23, "tctl": 0x19, "media": 0x17}
_CMD_CLOCK = 0x89           # caixa RSMU
_POSICAO = {"stapm": 0, "fast": 2, "slow": 4, "apu": 6, "tctl": 16}   # posição na tabela do processador
_CONSUMO = 3                # instantâneo (a posição 5 é a média, que sobe devagar)
_TEMPERATURAS = (17, 19, 21)

_CONFLITOS = ("universal x86 tuning utility.exe", "ryzenadj.exe", "ryzen controller.exe", "g-helper.exe",
              "ghelper.exe", "handheld companion.exe")
_ARQUIVO = "amd_energia.json"
_ARQUIVO_TETO = "amd_teto.json"
_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class ErroAMD(RuntimeError):
    """Mensagem pronta para mostrar ao usuário."""


# ======================================================================================
# O que este computador aceita
# ======================================================================================
def processador():
    """(nome, família, modelo) lidos do registro."""
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
            nome = " ".join(winreg.QueryValueEx(k, "ProcessorNameString")[0].split())
            ident = winreg.QueryValueEx(k, "Identifier")[0]
            fabricante = winreg.QueryValueEx(k, "VendorIdentifier")[0]
    except OSError:
        return "Processador desconhecido", 0, 0
    m = re.search(r"Family (\d+) Model (\d+)", ident)
    if fabricante != "AuthenticAMD" or not m:
        return nome, 0, 0
    return nome, int(m.group(1)), int(m.group(2))


def maximo_da_amd(nome: str) -> int:
    """Maior consumo configurável que a AMD prevê: 54 W na linha H/HS/HX e 30 W na linha U."""
    return 54 if re.search(r"\d{4}H[SX]?\b", nome) else 30


def caminho_pawnio():
    pasta = os.environ.get("ProgramW6432") or os.environ.get("ProgramFiles") or r"C:\Program Files"
    dll = os.path.join(pasta, "PawnIO", "PawnIOLib.dll")
    return dll if os.path.isfile(dll) else None


def _administrador() -> bool:
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except (AttributeError, OSError):
        return False


def na_tomada() -> bool:
    b = psutil.sensors_battery()
    return b is None or bool(b.power_plugged)


def programa_em_conflito():
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in _CONFLITOS:
            return p.info["name"]
    return None


def verificar():
    """(situação, texto). Situações: 'ok', 'cpu', 'pawnio', 'admin'."""
    nome, familia, modelo = processador()
    if (familia, modelo) not in FAMILIAS:
        return "cpu", (f"{nome}: ainda não é compatível. Este recurso funciona nos Ryzen 6000 e 7035 para notebook "
                       "(por exemplo 6600H, 6800HS, 7535HS e 7735HS).")
    if not caminho_pawnio():
        return "pawnio", "Falta o PawnIO, o driver gratuito que permite conversar com o processador."
    if not _administrador():
        return "admin", "Abra o Roda Liso como administrador para usar este recurso."
    return "ok", nome


# ======================================================================================
# Comunicação com o processador
# ======================================================================================
class Processador:
    """Acesso ao SMU pelo PawnIO."""

    def __init__(self):
        _, familia, modelo = processador()
        self.info = FAMILIAS.get((familia, modelo))
        dll = caminho_pawnio()
        if not self.info or not dll:
            raise ErroAMD(verificar()[1])
        u64p = ctypes.POINTER(ctypes.c_uint64)
        self._lib = lib = ctypes.WinDLL(dll)
        lib.pawnio_open.argtypes = [ctypes.POINTER(wintypes.HANDLE)]
        lib.pawnio_load.argtypes = [wintypes.HANDLE, ctypes.c_char_p, ctypes.c_size_t]
        lib.pawnio_execute.argtypes = [wintypes.HANDLE, ctypes.c_char_p, u64p, ctypes.c_size_t, u64p,
                                       ctypes.c_size_t, ctypes.POINTER(ctypes.c_size_t)]
        lib.pawnio_close.argtypes = [wintypes.HANDLE]
        self._k32 = k = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateMutexW.argtypes = [ctypes.c_void_p, wintypes.BOOL, wintypes.LPCWSTR]
        k.CreateMutexW.restype = wintypes.HANDLE
        for f in (k.ReleaseMutex, k.CloseHandle):
            f.argtypes = [wintypes.HANDLE]
        k.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        self._trava = threading.RLock()
        self._h = wintypes.HANDLE()
        self._mutex = None
        with open(recurso("pawnio", "RyzenSMU.bin"), "rb") as f:
            modulo = f.read()
        if lib.pawnio_open(ctypes.byref(self._h)) != 0:
            raise ErroAMD("O PawnIO não respondeu. Reinicie o PC ou reinstale o PawnIO.")
        try:
            if lib.pawnio_load(self._h, modulo, len(modulo)) != 0:
                raise ErroAMD("O PawnIO recusou o módulo do processador. Atualize o PawnIO.")
            # nome combinado entre os programas de monitoramento, para não falarem ao mesmo tempo
            self._mutex = k.CreateMutexW(None, False, "Global\\Access_PCI")
            if not self._mutex:
                raise ErroAMD("Não foi possível reservar o acesso ao processador.")
            if self._executar("ioctl_get_code_name", [], 1)[0] != self.info["codigo"]:
                raise ErroAMD("O processador não é o esperado.")
            with self._exclusivo():
                self.tabela = self._executar("ioctl_resolve_pm_table", [], 2)[0]
            if self.tabela not in self.info["tabelas"]:
                raise ErroAMD(f"Versão de BIOS ainda não conhecida (tabela {self.tabela:#x}).")
        except BaseException:
            self.fechar()
            raise

    def fechar(self):
        with self._trava:
            if self._h:
                self._lib.pawnio_close(self._h)
                self._h = wintypes.HANDLE()
            if self._mutex:
                self._k32.CloseHandle(self._mutex)
                self._mutex = None

    @contextmanager
    def _exclusivo(self):
        with self._trava:
            if not self._mutex:
                raise ErroAMD("O acesso ao processador já foi encerrado.")
            # 0 = reservado; 0x80 = o programa que tinha a reserva fechou sem liberar
            if self._k32.WaitForSingleObject(self._mutex, 2000) not in (0, 0x80):
                raise ErroAMD("Outro programa está usando o controlador do processador.")
            try:
                yield
            finally:
                self._k32.ReleaseMutex(self._mutex)

    def _executar(self, funcao, entrada, n_saida):
        ent = (ctypes.c_uint64 * max(1, len(entrada)))(*entrada)
        sai = (ctypes.c_uint64 * max(1, n_saida))()
        n = ctypes.c_size_t()
        r = self._lib.pawnio_execute(self._h, funcao.encode(), ent, len(entrada), sai, n_saida, ctypes.byref(n))
        if r != 0:
            raise ErroAMD(f"O processador não aceitou o pedido ({r & 0xFFFFFFFF:#010x}).")
        return list(sai)[:n_saida]

    def _reg(self, endereco):
        return self._executar("ioctl_read_smu_register", [endereco], 1)[0]

    def _gravar_reg(self, endereco, valor):
        self._executar("ioctl_write_smu_register", [endereco, valor], 0)

    def _esperar_resposta(self):
        fim = time.monotonic() + 0.5
        while time.monotonic() < fim:
            r = self._reg(_RESPOSTA)
            if r:
                return r
        raise ErroAMD("O controlador do processador demorou a responder.")

    def _mp1(self, comando, valor):
        with self._exclusivo():
            self._esperar_resposta()
            self._gravar_reg(_RESPOSTA, 0)
            for i in range(6):
                self._gravar_reg(_ARGUMENTOS + 4 * i, valor if i == 0 else 0)
            self._gravar_reg(_MSG, comando)
            r = self._esperar_resposta()
        if r != 1:
            raise ErroAMD(f"O processador recusou o ajuste (resposta {r:#x}).")

    def ler(self) -> dict:
        """Limites (W), consumo (W) e temperatura (°C) deste momento."""
        with self._exclusivo():
            for tentativa in range(3):  # o SMU recusa pedidos muito próximos
                try:
                    self._executar("ioctl_update_pm_table", [], 0)
                    break
                except ErroAMD:
                    if tentativa == 2:
                        raise
                    time.sleep(0.05)
            onde = self.info["media"].get(self.tabela)
            n = onde // 8 + 1 if onde else 16
            bruto = self._executar("ioctl_read_pm_table", [], n)
        v = struct.unpack(f"<{2 * n}f", struct.pack(f"<{n}Q", *bruto))
        return interpretar(v, v[onde // 4] if onde else None)

    def definir(self, qual, valor):
        """Limite em watts (°C em 'tctl', segundos em 'media')."""
        self._mp1(_CMD[qual], int(round(valor * 1000)) if qual in LIMITES else int(round(valor)))

    def definir_clock(self, mhz):
        with self._exclusivo():
            self._executar("ioctl_send_smu_command", [_CMD_CLOCK, int(mhz), 0, 0, 0, 0, 0], 6)


def interpretar(v, media=None) -> dict:
    """Transforma a tabela do processador em dados e recusa qualquer coisa fora do normal."""
    d = {nome: float(v[i]) for nome, i in _POSICAO.items()}
    d["consumo"] = float(v[_CONSUMO])
    d["temperatura"] = max(float(v[i]) for i in _TEMPERATURAS)
    ok = (all(3 <= d[n] <= 150 for n in LIMITES) and 60 <= d["tctl"] <= 115
          and 1 <= d["temperatura"] <= 125 and 0 <= d["consumo"] <= 200
          and all(float(v[i]) == float(v[i]) for i in _TEMPERATURAS))   # NaN é diferente de si mesmo
    if not ok:
        raise ErroAMD("O processador devolveu valores inesperados.")
    if media is not None and 1 <= media <= 300:  # fora disso a posição não é a esperada: não mexe nesse ajuste
        d["media"] = float(media)
    return d


# ======================================================================================
# Contas (sem tocar no hardware)
# ======================================================================================
def teto_watts(padrao: float, nome_cpu: str) -> int:
    """Maior consumo contínuo que pode ser pedido: +50%, sem passar do previsto pela AMD."""
    return max(int(padrao), min(int(padrao * (1 + AUMENTO_MAXIMO) + 0.01), maximo_da_amd(nome_cpu)))


def teto_clock(padrao: int) -> int:
    """Maior clock da placa integrada: 20% acima do de fábrica, que o próprio driver informa."""
    return int(padrao * (1 + AUMENTO_CLOCK))


def limites_para(originais: dict, watts: float, nome_cpu: str) -> dict:
    """Limites para o consumo pedido. Todos sobem na mesma proporção; nenhum cai nem passa de +50%."""
    watts = min(max(watts, originais["slow"]), teto_watts(originais["slow"], nome_cpu))
    fator = watts / originais["slow"]
    amd = maximo_da_amd(nome_cpu)
    novo = {n: round(max(originais[n], min(originais[n] * fator, amd)), 1) for n in LIMITES}
    novo["tctl"] = min(originais["tctl"], LIMITE_TERMICO)
    if "media" in originais:
        novo["media"] = max(originais["media"], MEDIA_S) if fator > 1.01 else originais["media"]
    return novo


def ganhou(real: dict, originais: dict) -> bool:
    """True se algum limite de consumo ficou mesmo acima do padrão."""
    return (any(real[n] > originais[n] + 0.5 for n in PRINCIPAIS)
            or real.get("media", 0) > originais.get("media", real.get("media", 0)) + 0.5)


def ler_teto_visto():
    """Teto da BIOS descoberto em uma ativação anterior: {'slow': W, 'fast': W} ou None."""
    try:
        with open(dado(_ARQUIVO_TETO), "r", encoding="utf-8") as f:
            t = json.load(f)
        return {n: float(t[n]) for n in ("slow", "fast")} if all(3 <= t[n] <= 150 for n in ("slow", "fast")) else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


# ======================================================================================
# Modo de energia do Windows (o mesmo de Configurações > Sistema > Energia)
# ======================================================================================
MODO_DESEMPENHO = "ded574b5-45a0-4f42-8737-46345c09c238"


class _Guid(ctypes.Structure):
    _fields_ = [("b", ctypes.c_ubyte * 16)]


def modo_de_energia():
    """Identificação do modo atual, ou None se este Windows não informar."""
    try:
        g = _Guid()
        if ctypes.WinDLL("powrprof").PowerGetEffectiveOverlayScheme(ctypes.byref(g)) == 0:
            return str(uuid.UUID(bytes_le=bytes(g.b)))
    except (AttributeError, OSError):
        pass
    return None


def definir_modo_de_energia(modo: str) -> bool:
    try:
        f = ctypes.WinDLL("powrprof").PowerSetActiveOverlayScheme
        f.argtypes = [_Guid]
        return f(_Guid((ctypes.c_ubyte * 16)(*uuid.UUID(modo).bytes_le))) == 0
    except (AttributeError, OSError, ValueError):
        return False


def _devolver_modo(anterior):
    """Só desfaz a nossa troca: se o usuário escolheu outro modo nesse meio tempo, vale a escolha dele."""
    if anterior and anterior != MODO_DESEMPENHO and modo_de_energia() == MODO_DESEMPENHO:
        definir_modo_de_energia(anterior)


# ======================================================================================
# Clock da placa integrada, informado pelo Windows (o mesmo dado do Gerenciador de Tarefas)
# ======================================================================================
class _Luid(ctypes.Structure):
    _fields_ = [("baixo", wintypes.DWORD), ("alto", wintypes.LONG)]


class _Adaptador(ctypes.Structure):
    _fields_ = [("h", ctypes.c_uint), ("luid", _Luid), ("fontes", ctypes.c_ulong), ("preciso", wintypes.BOOL)]


class _Lista(ctypes.Structure):
    _fields_ = [("n", ctypes.c_ulong), ("itens", _Adaptador * 16)]


class _Consulta(ctypes.Structure):
    _fields_ = [("h", ctypes.c_uint), ("tipo", ctypes.c_int), ("dados", ctypes.c_void_p), ("tam", ctypes.c_uint)]


class _Fechar(ctypes.Structure):
    _fields_ = [("h", ctypes.c_uint)]


class _Desempenho(ctypes.Structure):
    _fields_ = [("no", ctypes.c_uint32), ("fisico", ctypes.c_uint32), ("freq", ctypes.c_uint64),
                ("maximo", ctypes.c_uint64), ("maximo_oc", ctypes.c_uint64), ("tensao", ctypes.c_ulong),
                ("tensao_max", ctypes.c_ulong), ("tensao_oc", ctypes.c_ulong), ("latencia", ctypes.c_uint64)]


class _Nomes(ctypes.Structure):
    _fields_ = [("adaptador", ctypes.c_wchar * 260), ("bios", ctypes.c_wchar * 260),
                ("dac", ctypes.c_wchar * 260), ("chip", ctypes.c_wchar * 260)]


def ler_igpu():
    """(nome, clock atual, clock máximo) em MHz, ou None se o driver não informar."""
    try:
        gdi = ctypes.WinDLL("gdi32")
        lista = _Lista()
        if gdi.D3DKMTEnumAdapters(ctypes.byref(lista)) != 0:
            return None
        achado = None
        for a in lista.itens[:lista.n]:
            nomes, d = _Nomes(), _Desempenho()
            q1 = _Consulta(a.h, 8, ctypes.addressof(nomes), ctypes.sizeof(nomes))
            q2 = _Consulta(a.h, 61, ctypes.addressof(d), ctypes.sizeof(d))
            if (gdi.D3DKMTQueryAdapterInfo(ctypes.byref(q1)) == 0
                    and re.search(r"Radeon.*(\b6[68]0M\b|Graphics$)", nomes.adaptador)
                    and gdi.D3DKMTQueryAdapterInfo(ctypes.byref(q2)) == 0 and d.maximo):
                achado = nomes.adaptador, round(d.freq / 1e6), round(d.maximo / 1e6)
            gdi.D3DKMTCloseAdapter(ctypes.byref(_Fechar(a.h)))
        return achado
    except (AttributeError, OSError):
        return None


# ======================================================================================
# Estado salvo (para recuperar depois de uma queda)
# ======================================================================================
def _ler_estado():
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            e = json.load(f)
        if abs(e["inicio_pc"] - psutil.boot_time()) >= 120:
            _devolver_modo(e.get("modo"))  # é do Windows e sobrevive ao reinício
        # Reiniciar o PC já desfez tudo: o registro de antes não vale mais
        return e if abs(e["inicio_pc"] - psutil.boot_time()) < 120 else None
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _apagar_estado():
    for _ in range(10):
        try:
            os.remove(dado(_ARQUIVO))
            return
        except FileNotFoundError:
            return
        except OSError:  # preso por um instante (antivírus); se sobrar, a próxima abertura só repete a devolução
            time.sleep(0.05)


def _devolver(cpu, originais, pedidos, clock_seguro=None, modo=None):
    """Volta tudo ao original. Se o próprio notebook reduziu algum limite nesse meio tempo, o valor dele prevalece."""
    erros = []
    _devolver_modo(modo)
    try:
        atual = cpu.ler()
    except ErroAMD:
        atual = originais  # sem leitura, restaura tudo
    for nome, nosso in pedidos.items():
        # mesmo um aumento ignorado pelo notebook fica anotado no processador, por isso também é desfeito
        reduzido = nome in PRINCIPAIS and atual.get(nome, originais[nome]) < originais[nome] - 0.6
        if nosso != originais[nome] and not reduzido:
            for tentativa in range(3):
                try:
                    cpu.definir(nome, originais[nome])
                    break
                except ErroAMD as e:
                    if tentativa == 2:
                        erros.append(str(e))
                    time.sleep(0.05)
    if clock_seguro:
        try:
            cpu.definir_clock(clock_seguro)
        except ErroAMD as e:
            erros.append(str(e))
    if erros:
        raise ErroAMD(erros[0])


def _dono_aberto(e) -> bool:
    """True se o Roda Liso que fez o ajuste ainda está aberto (por exemplo, uma segunda janela foi iniciada)."""
    try:
        return abs(psutil.Process(e["pid"]).create_time() - e["criado"]) < 1
    except (psutil.Error, KeyError, TypeError):
        return False


def recuperar() -> bool:
    """Desfaz ajustes deixados por um fechamento inesperado. True se havia algo a desfazer."""
    e = _ler_estado()
    if not e:
        _apagar_estado()
        return False
    if _dono_aberto(e):
        return False
    cpu = Processador()
    try:
        _devolver(cpu, e["originais"], e["aplicados"], e.get("clock_padrao") if e.get("clock") else None, e.get("modo"))
    finally:
        cpu.fechar()
    _apagar_estado()
    return True


def vigiar_processo(pid: int):
    """Segundo processo (--vigia-amd): espera o Roda Liso terminar e, se ele caiu, devolve os valores."""
    try:
        pai = psutil.Process(pid)
    except psutil.NoSuchProcess:
        pai = None
    while pai and pai.is_running():
        if not os.path.exists(dado(_ARQUIVO)):
            return  # desligado do jeito normal
        time.sleep(1)
    for _ in range(5):
        try:
            recuperar()
            return
        except (ErroAMD, OSError):
            time.sleep(1)


def _abrir_vigia():
    cmd = [sys.executable] if CONGELADO else [sys.executable, recurso("roda_liso.py")]
    subprocess.Popen(cmd + ["--vigia-amd", str(os.getpid())], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, creationflags=_NO_WINDOW, close_fds=True)


# ======================================================================================
# Controle (o que a tela usa)
# ======================================================================================
class Controle:
    def __init__(self, ao_mudar=None, fabrica=Processador):
        self._fabrica = fabrica
        self._ao_mudar = ao_mudar or (lambda texto: None)  # chamado de outra thread
        self._trava = threading.RLock()
        self._parar = threading.Event()
        self.ativo = False
        self.ultima = None
        self.consumo_recusado = False  # nada subiu
        self.consumo_limitado = False  # subiu, mas o teto da BIOS ficou abaixo do pedido
        self.padrao = None             # limites de antes da ativação

    def preparar(self) -> dict:
        """Dados para montar a tela: leitura atual, tetos e clock de fábrica."""
        cpu = self._fabrica()
        try:
            leitura = cpu.ler()
        finally:
            cpu.fechar()
        gpu = ler_igpu()
        nome = processador()[0]
        return {"leitura": leitura, "teto": teto_watts(leitura["slow"], nome), "gpu": gpu, "teto_visto": ler_teto_visto(),
                "teto_clock": teto_clock(gpu[2]) if gpu else 0}

    def ativar(self, watts: float, clock=None):
        """Liga os ajustes e a vigilância. clock em MHz, ou None para deixar no automático."""
        with self._trava:
            if self.ativo:
                raise ErroAMD("Os ajustes já estão ligados. Desligue antes de mudar.")
            if not na_tomada():
                raise ErroAMD("Ligue o notebook na tomada. Na bateria este recurso fica bloqueado.")
            outro = programa_em_conflito()
            if outro:
                raise ErroAMD(f"Feche o {outro} antes: dois programas mudando o mesmo limite se atrapalham.")
            cpu = self._fabrica()
            try:
                self._ligar(cpu, watts, clock)
            except BaseException:
                cpu.fechar()
                raise
            self._cpu, self.ativo = cpu, True
            self._parar.clear()
            threading.Thread(target=self._vigiar, daemon=True).start()

    def _ligar(self, cpu, watts, clock):
        leitura = cpu.ler()
        if leitura["temperatura"] >= TEMPERATURA_MAXIMA - 5:  # pode ser um pico: confirma
            time.sleep(INTERVALO_S)
            leitura = cpu.ler()
            if leitura["temperatura"] >= TEMPERATURA_MAXIMA - 5:
                raise ErroAMD(f"O processador já está a {leitura['temperatura']:.0f} °C. Espere esfriar.")
        gpu = ler_igpu() if clock else None
        if clock:
            if not gpu:
                raise ErroAMD("O driver não informou o clock da placa integrada; deixe no automático.")
            clock = int(min(max(clock, gpu[2]), teto_clock(gpu[2])))
        originais = {n: leitura[n] for n in (*_POSICAO, "media") if n in leitura}
        pedidos = limites_para(originais, watts, processador()[0])
        quer_consumo = pedidos["slow"] > originais["slow"] + 0.5
        if not quer_consumo and not clock:
            raise ErroAMD("Escolha um consumo acima do padrão ou um clock para a placa de vídeo.")
        self._originais, self._pedidos, self._clock = originais, pedidos, clock
        self._clock_padrao = gpu[2] if gpu else None
        self.consumo_recusado = self.consumo_limitado = False
        self.padrao = originais
        modo = modo_de_energia() if quer_consumo else None
        self._modo = modo if modo != MODO_DESEMPENHO else None
        gravar_atomico(dado(_ARQUIVO), json.dumps(
            {"inicio_pc": psutil.boot_time(), "pid": os.getpid(), "criado": psutil.Process().create_time(),
             "originais": originais, "aplicados": pedidos, "clock": clock,
             "clock_padrao": self._clock_padrao, "modo": self._modo}).encode())
        clock_tocado = False
        try:
            _abrir_vigia()
            if self._modo and definir_modo_de_energia(MODO_DESEMPENHO):
                self._esperar_modo(cpu)
            self._aplicar(cpu)
            time.sleep(0.5)
            self.ultima = real = cpu.ler()
            self._aplicados = {n: real[n] for n in pedidos}
            if real["tctl"] > pedidos["tctl"] + 0.6:
                raise ErroAMD("O processador não aceitou o limite térmico de segurança. Nada foi alterado.")
            if quer_consumo:
                self.consumo_limitado = real["slow"] < pedidos["slow"] - 0.6
                visto = ler_teto_visto()
                if self.consumo_limitado or (visto and real["slow"] > visto["slow"]):  # teto da BIOS, para a tela mostrar
                    gravar_atomico(dado(_ARQUIVO_TETO), json.dumps({n: round(real[n], 1) for n in ("slow", "fast")}).encode())
                if not ganhou(real, originais):
                    self.consumo_recusado = True
                    if not clock:
                        raise ErroAMD(
                            f"O seu notebook já está no teto do fabricante: {originais['slow']:.0f} W contínuos e "
                            f"{originais['fast']:.0f} W de pico. O processador ignora pedidos acima disso. Tudo voltou ao "
                            "padrão.\n\nO clock da placa de vídeo ainda pode ser ajustado.")
            if clock:
                clock_tocado = True
                cpu.definir_clock(clock)
        except BaseException:
            _devolver(cpu, originais, pedidos, self._clock_padrao if clock_tocado else None, self._modo)
            _apagar_estado()
            raise

    @staticmethod
    def _esperar_modo(cpu):
        """Espera o notebook trocar os limites dele; senão ele escreveria por cima dos nossos logo depois."""
        fim, inicial, anterior = time.monotonic() + ESPERA_MODO_S, None, None
        while time.monotonic() < fim:
            atual = [round(cpu.ler()[n]) for n in PRINCIPAIS]
            inicial = inicial or atual
            if atual != inicial and atual == anterior:
                return  # mudou e ficou estável
            anterior = atual
            time.sleep(INTERVALO_S * 2)

    def _aplicar(self, cpu):
        # o limite térmico vem primeiro: a proteção entra antes do aumento
        for nome in ("tctl", "media", "stapm", "fast", "slow", "apu"):
            if nome in self._pedidos and self._pedidos[nome] != self._originais[nome]:
                cpu.definir(nome, self._pedidos[nome])

    def _vigiar(self):
        falhas, quentes, reaplicadas, insistiu = 0, 0, [], False
        while not self._parar.wait(INTERVALO_S):
            motivo = ""
            try:
                atual = self._cpu.ler()
                falhas, self.ultima = 0, atual
                quentes = quentes + 1 if atual["temperatura"] >= TEMPERATURA_MAXIMA else 0
                if quentes >= 2 or atual["temperatura"] >= TEMPERATURA_CRITICA:
                    motivo = (f"A temperatura chegou a {atual['temperatura']:.0f} °C. Os ajustes foram retirados "
                              "para proteger o notebook.")
                elif not na_tomada():
                    motivo = "O notebook saiu da tomada. Os ajustes foram retirados."
                elif any(atual[n] < self._originais[n] - 0.6 for n in PRINCIPAIS):
                    motivo = ("O próprio notebook reduziu o limite de energia (modo silencioso ou proteção). "
                              "Os ajustes foram retirados.")
                elif self._saiu_do_lugar(atual):
                    agora = time.monotonic()
                    reaplicadas = [t for t in reaplicadas if agora - t < 60] + [agora]
                    if atual["tctl"] > self._aplicados["tctl"] + 0.6 and insistiu:
                        motivo = "O notebook desfez o limite térmico de segurança. Os ajustes foram retirados."
                    elif len(reaplicadas) > REAPLICACOES_POR_MINUTO:
                        motivo = "O notebook insiste no limite de fábrica. Os ajustes foram retirados."
                    elif insistiu:  # pediu de novo e não subiu: o teto do notebook mudou
                        self._aplicados = {n: atual[n] for n in self._aplicados if n in atual}
                        if not ganhou(atual, self._originais) and not self._clock:
                            motivo = "O notebook voltou ao limite de fábrica. Os ajustes foram retirados."
                    else:
                        self._aplicar(self._cpu)
                        insistiu = True
                        continue
                insistiu = False
            except Exception as e:  # sem leitura confiável não há como proteger: desliga
                falhas += 1
                if falhas >= FALHAS_TOLERADAS:
                    motivo = f"Não foi possível ler a temperatura ({e}). Os ajustes foram retirados."
            if motivo:
                self.desativar(motivo)
                return

    def _saiu_do_lugar(self, atual) -> bool:
        """True se algum limite caiu (ou o térmico subiu). Se o notebook liberou mais, só atualiza a referência."""
        for n in PRINCIPAIS:
            if self._aplicados[n] < atual[n] <= self._pedidos[n] + 0.6:
                self._aplicados[n] = atual[n]
        return (atual["tctl"] > self._aplicados["tctl"] + 0.6
                or any(atual[n] < self._aplicados[n] - 0.6 for n in (*PRINCIPAIS, "media")
                       if n in self._aplicados and n in atual))

    def desativar(self, motivo="Ajustes desligados. O consumo voltou ao padrão do notebook."):
        with self._trava:
            if not self.ativo:
                return
            self._parar.set()
            self.ativo = False
            try:
                _devolver(self._cpu, self._originais, self._pedidos, self._clock_padrao if self._clock else None,
                          self._modo)
                _apagar_estado()
            except ErroAMD as e:
                # o registro fica salvo: a próxima abertura do programa tenta de novo
                motivo += f" Atenção: nem tudo voltou ao padrão ({e}). Reinicie o PC para garantir."
            finally:
                self._cpu.fechar()
            if self._clock:
                motivo += " O clock da GPU voltou ao máximo de fábrica; o modo automático volta ao reiniciar o PC."
        self._ao_mudar(motivo)
