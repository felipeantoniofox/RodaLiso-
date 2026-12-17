"""Roda Liso - Vigia de jogos: avisa quando um jogo com perfil abre e liga o filtro de imagem armado pelo usuário.

Privacidade: o programa só compara os nomes dos processos com a lista de jogos que o próprio usuário cadastrou
(perfis e filtros armados). Nenhum outro nome é guardado, mostrado ou enviado, e sem lista nada é verificado.
"""
import threading

import psutil

INTERVALO_S = 3.0


def em_execucao(nomes) -> dict:
    """{(pid, início): nome} dos processos em execução cujo nome está em `nomes` (minúsculas)."""
    achados = {}
    for p in psutil.process_iter(["name", "create_time"]):
        try:
            nome = (p.info["name"] or "").lower()
            if nome in nomes:
                achados[(p.pid, round(p.info["create_time"] or 0, 2))] = nome  # o início distingue pid reaproveitado
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return achados


class Vigia:
    """Conferência dos processos em segundo plano, para a tela nunca esperar por ela."""

    def __init__(self, escanear=em_execucao, intervalo=INTERVALO_S):
        self._escanear, self._intervalo = escanear, intervalo
        self._lock = threading.Lock()
        self._nomes = frozenset()
        self._lido = (frozenset(), {})   # nomes que foram procurados e o que foi achado
        self._acordar = threading.Event()
        self._fim = threading.Event()
        self._linha = None

    def observar(self, nomes):
        """Define quais processos procurar. Vazio = não procura nada."""
        nomes = frozenset(n.lower() for n in nomes)
        with self._lock:
            if nomes == self._nomes:
                return
            self._nomes = nomes
            if not nomes:
                self._lido = (frozenset(), {})
        if nomes:
            self._acordar.set()
            if self._linha is None:
                self._linha = threading.Thread(target=self._rodar, daemon=True, name="vigia-de-jogos")
                self._linha.start()

    def ultimo(self, nomes):
        """O que foi achado, se a última conferência procurou todos os `nomes`; senão None."""
        with self._lock:
            procurados, achados = self._lido
        return dict(achados) if frozenset(n.lower() for n in nomes) <= procurados else None

    def parar(self):
        self._fim.set()
        self._acordar.set()

    def _rodar(self):
        while not self._fim.is_set():
            with self._lock:
                nomes = self._nomes
            if nomes:
                try:
                    achados = self._escanear(nomes)
                except Exception:   # a lista de processos nunca pode derrubar o programa
                    achados = None
                with self._lock:
                    if achados is not None and nomes == self._nomes:
                        self._lido = (nomes, achados)
            self._acordar.wait(self._intervalo)
            self._acordar.clear()


class Rastreador:
    """Separa o que é início de jogo do que já estava aberto quando o perfil começou a ser vigiado."""

    def __init__(self):
        self._conhecidos = set()
        self._base = set()      # nomes cuja base (processos já abertos) foi anotada

    def novos(self, achados: dict, nomes) -> list:
        """[(chave, nome)] de jogos que começaram desde a última chamada."""
        nomes = set(nomes)
        self._base &= nomes     # perfil que saiu da lista e voltou: anota de novo o que já estava aberto
        novos = []
        for chave, nome in achados.items():
            if nome not in nomes or chave in self._conhecidos:
                continue
            self._conhecidos.add(chave)
            if nome in self._base:
                novos.append((chave, nome))
        self._base |= nomes
        self._conhecidos &= set(achados)   # processo que fechou sai da memória
        return novos


# ----------------------------------------------------------------------------- filtros armados
# O Agente de IA e o Empurrãozinho pedem "ligue o filtro de imagem quando este jogo abrir". O pedido fica aqui
# (as duas abas e o agente rodam em threads diferentes) e quem liga é o painel do Gerador de Quadros.
_trava = threading.Lock()
_armados = {}
_desligar = set()


def armar(origem: str, jogo: str, exes, filtro: int, nitidez: float, tela_cheia: bool = False):
    with _trava:
        _armados[origem] = {"origem": origem, "jogo": jogo, "exes": frozenset(e.lower() for e in exes),
                            "filtro": int(filtro), "nitidez": float(nitidez), "tela_cheia": bool(tela_cheia),
                            "tratados": set(), "estado": "Aguardando o jogo abrir."}
        _desligar.discard(origem)


def desarmar(origem: str) -> bool:
    with _trava:
        existia = _armados.pop(origem, None) is not None
        if existia:
            _desligar.add(origem)
        return existia


def armados() -> list:
    with _trava:
        return [dict(a, tratados=set(a["tratados"])) for a in _armados.values()]


def marcar_tratado(origem: str, chave):
    with _trava:
        if origem in _armados:
            _armados[origem]["tratados"].add(chave)


def definir_estado(origem: str, texto: str):
    with _trava:
        if origem in _armados:
            _armados[origem]["estado"] = texto


def estado(origem: str) -> str:
    """'' se não há filtro armado por esta origem."""
    with _trava:
        return _armados[origem]["estado"] if origem in _armados else ""


def para_desligar() -> set:
    """Origens cujo filtro foi removido desde a última chamada (o painel desliga o que ela tinha ligado)."""
    with _trava:
        saida = set(_desligar)
        _desligar.clear()
        return saida
