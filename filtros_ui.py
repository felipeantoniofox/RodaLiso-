"""Roda Liso - Bloco "Filtro de imagem" das abas Agente de IA e Empurrãozinho.

Mesmas opções da aba Filtros de Imagem (Padrão leve, AMD FSR 1, NVIDIA NIS e nível de nitidez). Aqui o usuário só
escolhe: quem liga o filtro é o painel do Gerador de Quadros, quando a janela do jogo aparece (automacao_jogos.py).
O pedido vale enquanto o Roda Liso estiver aberto e não é gravado.
"""
import json
import time
import tkinter as tk

import automacao_jogos
import tema
from caminhos import dado, gravar_atomico
from gerador_quadros import FILTROS, NITIDEZ_DO_FILTRO
from presets_jogos import JOGOS

_ARQUIVO = "rodaliso_filtros_jogo.json"
PADRAO = {"filtro": "AMD FSR 1", "nitidez": "Média", "cheia": False, "junto": False}


def ler_preferencias(origem: str) -> dict:
    """Opções da última vez nessa aba; valor estranho volta ao padrão."""
    p = dict(PADRAO)
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            g = json.load(f)[origem]
        if g.get("filtro") in FILTROS:
            p["filtro"] = g["filtro"]
        if g.get("nitidez") in NITIDEZ_DO_FILTRO:
            p["nitidez"] = g["nitidez"]
        p["cheia"] = g.get("cheia") is True
        p["junto"] = g.get("junto") is True
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        pass
    return p


def guardar_preferencias(origem: str, p: dict):
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            tudo = json.load(f)
        if not isinstance(tudo, dict):
            tudo = {}
    except (OSError, ValueError):
        tudo = {}
    tudo[origem] = p
    gravar_atomico(dado(_ARQUIVO), json.dumps(tudo, ensure_ascii=False).encode())


class BlocoFiltroDoJogo(tk.Frame):
    """origem: "agente" ou "empurrao". jogo_atual(): nome do jogo escolhido na aba (chave de presets_jogos.JOGOS)."""

    def __init__(self, master, origem, combo_cls, botao, px, quebrar, jogo_atual, texto_junto):
        super().__init__(master, bg="#121212")
        self.origem, self._jogo_atual = origem, jogo_atual
        self._aviso, self._tarefa = None, None
        pref = ler_preferencias(origem)

        def rotulo(texto):
            tk.Label(self, text=texto, font=(tema.FONTE, 10, "bold"), fg="#ffffff", bg="#121212").pack(
                anchor="w", pady=(0, px(6)))

        def seletor(texto, opcoes, padrao):
            rotulo(texto)
            c = combo_cls(self, list(opcoes), fonte=(tema.FONTE, 10), altura=42)
            c.config(width=1)
            c.set(padrao)
            c.pack(fill="x", pady=(0, px(10)))
            c.bind("<<ComboboxSelected>>", lambda _e: self._guardar())
            return c

        def marcacao(texto, var):
            c = tk.Checkbutton(self, text=" " + texto, variable=var, command=self._guardar, bg="#121212", fg="#ffffff",
                               selectcolor="#1a1a1a", activebackground="#121212", activeforeground="#ffffff",
                               anchor="w", justify="left", bd=0, font=(tema.FONTE, 10, "bold"))
            quebrar(c, margem=px(34)).pack(fill="x", pady=(0, px(8)))

        tk.Label(self, text="Filtro de imagem (FSR 1 / NIS)", font=(tema.FONTE, 12, "bold"), fg="#38b6ff",
                 bg="#121212").pack(anchor="w", pady=(px(4), px(2)))
        explica = tk.Label(self, font=(tema.FONTE, 9), fg="#aaaaaa", bg="#121212", anchor="w", justify="left",
                           text="Liga sozinho quando o jogo abrir, com o Roda Liso aberto. É o mesmo filtro da aba "
                                "Filtros de Imagem.")
        quebrar(explica).pack(fill="x", pady=(0, px(10)))
        self.combo_filtro = seletor("Filtro", FILTROS, pref["filtro"])
        self.combo_nitidez = seletor("Nível de nitidez", NITIDEZ_DO_FILTRO, pref["nitidez"])
        self.var_cheia = tk.BooleanVar(value=pref["cheia"])
        marcacao("Ampliar para tela cheia sem bordas", self.var_cheia)
        self.var_junto = tk.BooleanVar(value=pref["junto"])
        marcacao(texto_junto, self.var_junto)

        linha = tk.Frame(self, bg="#121212")
        linha.pack(fill="x", pady=(0, px(6)))
        linha.grid_columnconfigure(0, weight=1, uniform="filtro_jogo")
        linha.grid_columnconfigure(1, weight=1, uniform="filtro_jogo")
        botao(linha, "APLICAR FILTRO", self.armar_agora).grid(row=0, column=0, sticky="ew", padx=(0, 5))
        botao(linha, "REMOVER FILTRO", self.remover, cor="#4b5563").grid(row=0, column=1, sticky="ew", padx=(5, 0))
        self.lbl_estado = tk.Label(self, font=(tema.FONTE, 9, "bold"), fg="#aaaaaa", bg="#121212", anchor="w",
                                   justify="left")
        quebrar(self.lbl_estado).pack(fill="x")
        self._atualizar()

    def _guardar(self):
        try:
            guardar_preferencias(self.origem, self.valores())
        except OSError:
            pass  # só deixa de lembrar a escolha; o filtro em si não depende do arquivo

    def valores(self) -> dict:
        return {"filtro": self.combo_filtro.get(), "nitidez": self.combo_nitidez.get(),
                "cheia": self.var_cheia.get(), "junto": self.var_junto.get()}

    def ambiente(self) -> dict:
        """Escolhas em texto, para o agente (que roda em outra thread) ler das variáveis de ambiente."""
        v = self.valores()
        return {"USAR_FILTRO_IMAGEM": str(v["junto"]), "FILTRO_IMAGEM": str(FILTROS[v["filtro"]]),
                "NITIDEZ_IMAGEM": str(NITIDEZ_DO_FILTRO[v["nitidez"]]), "FILTRO_TELA_CHEIA": str(v["cheia"])}

    def armar_agora(self, jogo=None) -> bool:
        jogo = jogo or self._jogo_atual()
        if jogo not in JOGOS:
            self._mostrar("Escolha um jogo primeiro.", "#ff9800")
            return False
        v = self.valores()
        automacao_jogos.armar(self.origem, jogo, JOGOS[jogo]["processos"], FILTROS[v["filtro"]],
                              NITIDEZ_DO_FILTRO[v["nitidez"]], v["cheia"])
        self._mostrar()
        return True

    def remover(self):
        self._mostrar("Filtro removido." if automacao_jogos.desarmar(self.origem) else "Nenhum filtro armado.")

    def _mostrar(self, texto=None, cor="#aaaaaa"):
        """Com texto: mensagem do momento (fica uns segundos). Sem texto: volta a mostrar o estado do pedido."""
        self._aviso = (texto, cor, time.monotonic() + 5) if texto else None
        self._atualizar()

    def _atualizar(self):
        if not self.winfo_exists():
            return
        if self._aviso and time.monotonic() < self._aviso[2]:
            self.lbl_estado.config(text=self._aviso[0], fg=self._aviso[1])
        else:
            estado = automacao_jogos.estado(self.origem)
            cor = "#28a745" if estado.startswith("Filtro ligado") else "#ff9800" if estado.startswith("Não consegui") else "#38b6ff"
            self.lbl_estado.config(text=estado or "Nenhum filtro armado.", fg=cor if estado else "#aaaaaa")
        if self._tarefa is None:
            self._tarefa = self.after(1000, self._repetir)

    def _repetir(self):
        self._tarefa = None
        self._atualizar()
