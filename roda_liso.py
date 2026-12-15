import sys

if __name__ == "__main__" and "--vigia-amd" in sys.argv:  # processo auxiliar, sem janela: só protege o ajuste da AMD
    import amd_energia
    amd_energia.vigiar_processo(int(sys.argv[sys.argv.index("--vigia-amd") + 1]))
    sys.exit(0)

import ctypes
import os
import shutil
import threading
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import filedialog, messagebox, ttk

import presets_motor
import tema
from caminhos import migrar_dados_antigos
from nitidez import (INSTALACAO_AUTOMATICA, JOGOS as JOGOS_NITIDEZ, URL_SITE_RESHADE, aplicar_nitidez,
                     instalar_reshade, localizar_pasta_exe, remover_nitidez, reshade_precisa_instalar,
                     salvar_pasta_manual)
from presets_jogos import JOGOS as JOGOS_PRESETS, NIVEIS

# Saída redirecionada usa cp1252 no Windows: um emoji em um print() não pode derrubar o programa.
for _saida in (sys.stdout, sys.stderr):
    if _saida is not None and hasattr(_saida, "reconfigure"):
        _saida.reconfigure(errors="replace")

# --- NITIDEZ EM TELAS COM ESCALA (125%, 150%...) ---
# Sem isso o Windows desenha a janela em 96 DPI e AMPLIA a imagem pronta (fica borrada).
# Declarando o programa "ciente de DPI", o Windows deixa o Tk desenhar direto na resolução nativa.
# Precisa rodar ANTES de criar a janela (tk.Tk()).
try:
    ctypes.windll.shcore.SetProcessDpiAwareness(1)      # Windows 8.1+
except Exception:
    try:
        ctypes.windll.user32.SetProcessDPIAware()       # Windows Vista/7/8
    except Exception:
        pass

ESCALA_UI = 1.0  # fator da escala do Windows (1.25 = 125%); calculado quando a janela é criada


def _px(valor):
    """Converte um tamanho em pixels 'de projeto' (96 DPI) para pixels reais da tela."""
    return int(round(valor * ESCALA_UI))


def _forma_arredondada(canvas, x1, y1, x2, y2, raio, **opcoes):
    """Desenha um retângulo arredondado suave em um Canvas do Tk."""
    raio = max(2, min(raio, (x2 - x1) / 2, (y2 - y1) / 2))
    pontos = [
        x1 + raio, y1, x2 - raio, y1,
        x2, y1, x2, y1 + raio,
        x2, y2 - raio, x2, y2,
        x2 - raio, y2, x1 + raio, y2,
        x1, y2, x1, y2 - raio,
        x1, y1 + raio, x1, y1,
    ]
    return canvas.create_polygon(pontos, smooth=True, splinesteps=32, **opcoes)


def _clarear_cor(cor, fator=0.12):
    try:
        r, g, b = (int(cor[i:i + 2], 16) for i in (1, 3, 5))
        r, g, b = (min(255, int(c + (255 - c) * fator)) for c in (r, g, b))
        return f"#{r:02x}{g:02x}{b:02x}"
    except (TypeError, ValueError):
        return cor


class PainelArredondado(tk.Frame):
    """Superfície com cantos arredondados que aceita widgets em `conteudo`."""

    _TOKENS = {
        "#000000": "fundo", "#121212": "painel", "#1a1a1a": "campo", "#222222": "borda",
        "#38b6ff": "destaque", "#28a745": "ok", "#dc3545": "perigo", "#ff9800": "aviso",
    }

    def __init__(self, master, papel="painel", borda="#222222", raio=14, padding=18, altura=None):
        try:
            fundo_pai = master.cget("bg")
        except tk.TclError:
            fundo_pai = "#000000"
        super().__init__(master, bg=fundo_pai, bd=0, highlightthickness=0)
        self._papel = papel
        self._cor_superficie = "#121212" if papel == "painel" else "#1a1a1a"
        self._token_borda = self._TOKENS.get(borda.lower()) if isinstance(borda, str) else None
        self._cor_borda = borda
        self._raio = _px(raio)
        self._padding = _px(padding)
        # Pede o mínimo: a largura vem do layout e a altura vem do conteúdo. Precisa sobrar altura para o conteúdo
        # aparecer, porque o Canvas não dimensiona o que está fora da área visível.
        self._canvas = tk.Canvas(self, bg=fundo_pai, bd=0, highlightthickness=0, width=1, height=2 * self._padding + 2)
        self._canvas.pack(fill="both", expand=True)
        self._altura_fixa = altura is not None
        self._vigiados = set()
        self.conteudo = tk.Frame(self._canvas, bg=self._cor_superficie, bd=0, highlightthickness=0)
        self._janela = self._canvas.create_window(
            self._padding, self._padding, anchor="nw", window=self.conteudo
        )
        if altura is not None:
            self.configure(height=_px(altura))
            self.pack_propagate(False)
            self.grid_propagate(False)
        self._canvas.bind("<Configure>", self._redesenhar)
        if altura is None:
            self.conteudo.bind("<Configure>", self._ajustar_altura_ao_conteudo, add="+")
            self.after_idle(self._ajustar_altura_ao_conteudo)

    def _ajustar_altura_ao_conteudo(self, _evento=None):
        try:
            # O tamanho do quadro interno é imposto pelo Canvas, então ele não avisa quando um texto cresce:
            # quem avisa são os filhos.
            for filho in self.conteudo.winfo_children():
                if filho not in self._vigiados:
                    self._vigiados.add(filho)
                    filho.bind("<Configure>", lambda _e: self.after_idle(self._ajustar_altura_ao_conteudo), add="+")
            altura_pedida = self.conteudo.winfo_reqheight() + 2 * self._padding
            if altura_pedida > 1 and self._canvas.winfo_reqheight() != altura_pedida:
                self._canvas.configure(height=altura_pedida)
                self.winfo_toplevel().event_generate("<<AlturaMudou>>")
        except tk.TclError:
            pass

    def _redesenhar(self, _evento=None):
        largura = self._canvas.winfo_width()
        altura = self._canvas.winfo_height()
        if largura < 4 or altura < 4:
            return
        self._canvas.delete("superficie")
        _forma_arredondada(
            self._canvas, 1, 1, largura - 1, altura - 1, self._raio,
            fill=self._cor_superficie, outline=self._cor_borda, width=1, tags="superficie"
        )
        self._canvas.tag_lower("superficie")
        interno_l = max(1, largura - 2 * self._padding)
        interno_a = max(1, altura - 2 * self._padding)
        self._canvas.coords(self._janela, self._padding, self._padding)
        self._canvas.itemconfigure(self._janela, width=interno_l, height=interno_a)
        if not self._altura_fixa:
            self.after_idle(self._ajustar_altura_ao_conteudo)

    def definir_borda(self, cor):
        self._token_borda = self._TOKENS.get(cor.lower()) if isinstance(cor, str) else None
        self._cor_borda = cor
        self._redesenhar()

    def _aplicar_paleta(self, pal):
        self._cor_superficie = pal.get(self._papel, self._cor_superficie)
        if self._token_borda:
            self._cor_borda = pal[self._token_borda]
        try:
            fundo_pai = self.master.cget("bg")
            self.configure(bg=fundo_pai)
            self._canvas.configure(bg=fundo_pai)
        except tk.TclError:
            pass
        self.conteudo.configure(bg=self._cor_superficie)
        self._redesenhar()


class ComboModerno(tk.Canvas):
    """Seletor arredondado com popup escuro, hover e destaque de foco."""

    def __init__(self, master, valores, fonte=("Segoe UI", 10), altura=44):
        try:
            fundo_pai = master.cget("bg")
        except tk.TclError:
            fundo_pai = "#121212"
        super().__init__(
            master, height=_px(altura), bg=fundo_pai, bd=0, highlightthickness=0,
            cursor="hand2", takefocus=1
        )
        self._valores = list(valores)
        self._valor = ""
        self._fonte = fonte
        self._popup = None
        self._sobre = False
        self._foco = False
        self._cores = {
            "campo": "#1f2630", "borda": "#2a313c", "texto": "#e6edf3",
            "suave": "#8b949e", "destaque": "#4cc2ff", "painel": "#161b22",
        }
        self.bind("<Configure>", self._desenhar)
        self.bind("<Button-1>", self._alternar_popup)
        self.bind("<Enter>", lambda _e: self._mudar_sobre(True))
        self.bind("<Leave>", lambda _e: self._mudar_sobre(False))
        self.bind("<FocusIn>", lambda _e: self._mudar_foco(True))
        self.bind("<FocusOut>", lambda _e: self._mudar_foco(False))
        self.bind("<Return>", self._alternar_popup)
        self.bind("<space>", self._alternar_popup)
        self.bind("<Escape>", lambda _e: self._fechar_popup())
        self.bind("<Down>", lambda _e: self._mover(1))
        self.bind("<Up>", lambda _e: self._mover(-1))

    def _mudar_sobre(self, ativo):
        self._sobre = ativo
        self._desenhar()

    def _mudar_foco(self, ativo):
        self._foco = ativo
        self._desenhar()

    def _desenhar(self, _evento=None):
        largura, altura = self.winfo_width(), self.winfo_height()
        if largura < 4 or altura < 4:
            return
        self.delete("all")
        cor_borda = self._cores["destaque"] if (self._foco or self._popup) else self._cores["borda"]
        cor_campo = _clarear_cor(self._cores["campo"], 0.045) if self._sobre else self._cores["campo"]
        _forma_arredondada(
            self, 1, 1, largura - 1, altura - 1, _px(10),
            fill=cor_campo, outline=cor_borda, width=2 if (self._foco or self._popup) else 1
        )
        texto = self._valor or "Selecione uma opção"
        cabe = largura - _px(46)
        if tkfont.Font(font=self._fonte).measure(texto) > cabe:
            while texto and tkfont.Font(font=self._fonte).measure(texto + "…") > cabe:
                texto = texto[:-1]
            texto += "…"
        self.create_text(
            _px(14), altura / 2, text=texto, anchor="w", font=self._fonte,
            fill=self._cores["texto"] if self._valor else self._cores["suave"]
        )
        x = largura - _px(17)
        y = altura / 2
        self.create_line(x - _px(4), y - _px(2), x, y + _px(2), fill=self._cores["suave"], width=2)
        self.create_line(x, y + _px(2), x + _px(4), y - _px(2), fill=self._cores["suave"], width=2)

    def _alternar_popup(self, _evento=None):
        self.focus_set()
        if self._popup and self._popup.winfo_exists():
            self._fechar_popup()
        else:
            self._abrir_popup()
        return "break"

    def _abrir_popup(self):
        if not self._valores:
            return
        topo = tk.Toplevel(self)
        self._popup = topo
        topo.withdraw()
        topo.overrideredirect(True)
        topo.transient(self.winfo_toplevel())
        transparente = "#010203"
        topo.configure(bg=transparente)
        try:
            topo.wm_attributes("-transparentcolor", transparente)
        except tk.TclError:
            transparente = self._cores["painel"]
            topo.configure(bg=transparente)
        largura = max(self.winfo_width(), _px(220))
        linhas = min(8, len(self._valores))
        altura_linha = _px(36)
        margem = _px(6)
        altura = linhas * altura_linha + margem * 2
        x = self.winfo_rootx()
        y = self.winfo_rooty() + self.winfo_height() + _px(4)
        if y + altura > self.winfo_screenheight() - _px(12):
            y = self.winfo_rooty() - altura - _px(4)
        topo.geometry(f"{largura}x{altura}+{x}+{y}")

        caixa = tk.Canvas(
            topo, width=largura, height=altura, bg=transparente, bd=0,
            highlightthickness=0, cursor="hand2", takefocus=1
        )
        caixa.pack(fill="both", expand=True)
        atual = self._valores.index(self._valor) if self._valor in self._valores else 0
        estado = {
            "ativo": atual,
            "inicio": max(0, min(atual - linhas // 2, len(self._valores) - linhas)),
        }

        def manter_visivel():
            if estado["ativo"] < estado["inicio"]:
                estado["inicio"] = estado["ativo"]
            elif estado["ativo"] >= estado["inicio"] + linhas:
                estado["inicio"] = estado["ativo"] - linhas + 1

        def desenhar_opcoes():
            caixa.delete("all")
            _forma_arredondada(
                caixa, 1, 1, largura - 1, altura - 1, _px(11),
                fill=self._cores["painel"], outline=self._cores["borda"], width=1
            )
            fim = min(len(self._valores), estado["inicio"] + linhas)
            for posicao, indice in enumerate(range(estado["inicio"], fim)):
                y1 = margem + posicao * altura_linha
                y2 = y1 + altura_linha
                if indice == estado["ativo"]:
                    _forma_arredondada(
                        caixa, margem, y1 + _px(2), largura - margem, y2 - _px(2), _px(8),
                        fill=_clarear_cor(self._cores["campo"], 0.08), outline=""
                    )
                    caixa.create_rectangle(
                        margem, y1 + _px(10), margem + _px(3), y2 - _px(10),
                        fill=self._cores["destaque"], outline=""
                    )
                caixa.create_text(
                    margem + _px(14), (y1 + y2) / 2, text=self._valores[indice],
                    anchor="w", font=self._fonte, fill=self._cores["texto"]
                )
                if self._valores[indice] == self._valor:
                    caixa.create_text(
                        largura - margem - _px(12), (y1 + y2) / 2, text="\u2713",
                        anchor="e", font=("Segoe UI", 10, "bold"), fill=self._cores["destaque"]
                    )

        def indice_do_mouse(evento):
            posicao = int((evento.y - margem) // altura_linha)
            if 0 <= posicao < linhas:
                indice = estado["inicio"] + posicao
                if indice < len(self._valores):
                    return indice
            return None

        def escolher(_evento=None):
            indice = estado["ativo"]
            if _evento is not None and getattr(_evento, "num", None) == 1:
                indice_apontado = indice_do_mouse(_evento)
                if indice_apontado is not None:
                    indice = indice_apontado
            if 0 <= indice < len(self._valores):
                self.set(self._valores[indice])
                self._fechar_popup()
                self.event_generate("<<ComboboxSelected>>")
            return "break"

        def acompanhar_mouse(evento):
            indice = indice_do_mouse(evento)
            if indice is not None and indice != estado["ativo"]:
                estado["ativo"] = indice
                desenhar_opcoes()

        def mover_popup(passo):
            estado["ativo"] = max(0, min(len(self._valores) - 1, estado["ativo"] + passo))
            manter_visivel()
            desenhar_opcoes()
            return "break"

        def rolar(evento):
            passo = -1 if evento.delta > 0 else 1
            limite = max(0, len(self._valores) - linhas)
            estado["inicio"] = max(0, min(limite, estado["inicio"] + passo))
            estado["ativo"] = max(
                estado["inicio"], min(estado["ativo"], estado["inicio"] + linhas - 1)
            )
            desenhar_opcoes()
            return "break"

        desenhar_opcoes()
        caixa.bind("<Motion>", acompanhar_mouse)
        caixa.bind("<ButtonRelease-1>", escolher)
        caixa.bind("<Return>", escolher)
        caixa.bind("<Up>", lambda _e: mover_popup(-1))
        caixa.bind("<Down>", lambda _e: mover_popup(1))
        caixa.bind("<MouseWheel>", rolar)
        caixa.bind("<Escape>", lambda _e: self._fechar_popup())
        topo.bind("<FocusOut>", lambda _e: topo.after(80, self._fechar_se_perdeu_foco))
        topo.deiconify()
        topo.lift()
        caixa.focus_set()
        self._desenhar()

    def _fechar_se_perdeu_foco(self):
        if self._popup and self._popup.winfo_exists():
            foco = self._popup.focus_get()
            if foco is None:
                self._fechar_popup()

    def _fechar_popup(self):
        if self._popup and self._popup.winfo_exists():
            self._popup.destroy()
        self._popup = None
        self._desenhar()

    def _mover(self, passo):
        if not self._valores:
            return "break"
        atual = self._valores.index(self._valor) if self._valor in self._valores else -1
        self.set(self._valores[(atual + passo) % len(self._valores)])
        self.event_generate("<<ComboboxSelected>>")
        return "break"

    def get(self):
        return self._valor

    def set(self, valor):
        self._valor = str(valor)
        self._desenhar()

    def current(self, indice=None):
        if indice is None:
            return self._valores.index(self._valor) if self._valor in self._valores else -1
        if 0 <= indice < len(self._valores):
            self.set(self._valores[indice])

    def configurar_valores(self, valores):
        self._valores = list(valores)
        if self._valor not in self._valores:
            self.set("")

    def _aplicar_paleta(self, pal):
        self._cores.update({k: pal[k] for k in self._cores if k in pal})
        try:
            self.configure(bg=self.master.cget("bg"))
        except tk.TclError:
            pass
        self._desenhar()


class BotaoModerno(tk.Canvas):
    """Botão primário arredondado com estados de hover e clique."""

    def __init__(self, master, texto, comando, fonte=("Segoe UI", 10, "bold"), altura=46):
        try:
            fundo_pai = master.cget("bg")
        except tk.TclError:
            fundo_pai = "#121212"
        super().__init__(master, height=_px(altura), bg=fundo_pai, bd=0, highlightthickness=0, cursor="hand2")
        self._texto = texto
        self._comando = comando
        self._fonte = fonte
        self._cor = "#2f81f7"
        self._sobre = False
        self._pressionado = False
        self.bind("<Configure>", self._desenhar)
        self.bind("<Enter>", lambda _e: self._estado(sobre=True))
        self.bind("<Leave>", lambda _e: self._estado(sobre=False, pressionado=False))
        self.bind("<ButtonPress-1>", lambda _e: self._estado(pressionado=True))
        self.bind("<ButtonRelease-1>", self._clicar)

    def _estado(self, sobre=None, pressionado=None):
        if sobre is not None:
            self._sobre = sobre
        if pressionado is not None:
            self._pressionado = pressionado
        self._desenhar()

    def _clicar(self, evento):
        estava_pressionado = self._pressionado
        self._pressionado = False
        self._desenhar()
        if estava_pressionado and 0 <= evento.x <= self.winfo_width() and 0 <= evento.y <= self.winfo_height():
            self._comando()

    def _desenhar(self, _evento=None):
        largura, altura = self.winfo_width(), self.winfo_height()
        if largura < 4 or altura < 4:
            return
        self.delete("all")
        cor = _clarear_cor(self._cor, 0.12 if self._sobre else 0.0)
        if self._pressionado:
            cor = self._cor
        _forma_arredondada(self, 1, 1, largura - 1, altura - 1, _px(10), fill=cor, outline=cor)
        self.create_text(largura / 2, altura / 2, text=self._texto, font=self._fonte, fill="#ffffff")

    def _aplicar_paleta(self, pal):
        self._cor = pal.get("azul", self._cor)
        try:
            self.configure(bg=self.master.cget("bg"))
        except tk.TclError:
            pass
        self._desenhar()


class AreaRolavel(tk.Frame):
    """Conteúdo de uma aba: ocupa a altura toda e, se não couber (tela pequena), ganha rolagem."""

    def __init__(self, master):
        super().__init__(master, bg="#000000")
        self.canvas = tk.Canvas(self, bg="#000000", bd=0, highlightthickness=0, width=1, height=1)
        self.canvas.pack(fill="both", expand=True)
        self.conteudo = tk.Frame(self.canvas, bg="#000000", padx=_px(26), pady=_px(22))
        self._janela = self.canvas.create_window(0, 0, anchor="nw", window=self.conteudo)
        # sobre a margem direita, para a largura do conteúdo não mudar quando a barra aparece
        self._barra = tema.BarraRolagem(self, command=self.canvas.yview)
        self._agendado = False
        self.canvas.configure(yscrollcommand=self._barra.set)
        self.canvas.bind("<Configure>", self._agendar)
        self.winfo_toplevel().bind("<<AlturaMudou>>", self._agendar, add="+")

    def _agendar(self, _evento=None):
        if not self._agendado:
            self._agendado = True
            self.after(15, self._ajustar)  # depois que o Tk propagar a altura nova pelos quadros

    def _ajustar(self):
        self._agendado = False
        largura, visivel = self.canvas.winfo_width(), self.canvas.winfo_height()
        altura = max(visivel, self.conteudo.winfo_reqheight())
        self.canvas.itemconfigure(self._janela, width=largura, height=altura)
        self.canvas.configure(scrollregion=(0, 0, largura, altura))
        if altura > visivel:
            self._barra.place(relx=1.0, x=-_px(4), y=0, anchor="ne", relheight=1.0)
        else:
            self._barra.place_forget()

    def rolar(self, evento):
        if self.conteudo.winfo_height() > self.canvas.winfo_height():
            self.canvas.yview_scroll(-1 if evento.delta > 0 else 1, "units")


def _duas_colunas(corpo, esquerda, direita, pesos=(1, 1)):
    """Dois cartões lado a lado; um embaixo do outro quando a janela está estreita."""
    estado = {"empilhado": None}
    for i in (0, 1):
        corpo.grid_columnconfigure(i, weight=pesos[i], uniform="colunas")

    def organizar(_evento=None):
        largura = corpo.winfo_width()
        empilhar = 1 < largura < _px(620)
        if empilhar == estado["empilhado"]:
            return
        estado["empilhado"] = empilhar
        corpo.grid_rowconfigure(0, weight=0 if empilhar else 1)
        corpo.grid_rowconfigure(1, weight=1 if empilhar else 0)
        if empilhar:
            esquerda.grid(row=0, column=0, columnspan=2, sticky="nsew", padx=0, pady=(0, _px(14)))
            direita.grid(row=1, column=0, columnspan=2, sticky="nsew", padx=0, pady=0)
        else:
            esquerda.grid(row=0, column=0, columnspan=1, sticky="nsew", padx=(0, _px(8)), pady=0)
            direita.grid(row=0, column=1, columnspan=1, sticky="nsew", padx=(_px(8), 0), pady=0)
        corpo.winfo_toplevel().event_generate("<<AlturaMudou>>")

    corpo.bind("<Configure>", organizar)
    organizar()


def _quebrar(rotulo, margem=4):
    """Quebra o texto na largura que o rótulo realmente tem (precisa de fill="x"). Devolve o rótulo."""
    def ajustar(evento):
        nova = max(80, evento.width - margem)
        if abs(int(str(rotulo.cget("wraplength")) or 0) - nova) > 1:
            rotulo.configure(wraplength=nova)
    rotulo.bind("<Configure>", ajustar, add="+")
    return rotulo


def _cabecalho_aba(master, titulo, subtitulo):
    cabecalho = tk.Frame(master, bg="#000000")
    cabecalho.pack(fill="x", pady=(0, _px(16)))
    tk.Label(
        cabecalho, text=titulo, font=(tema.FONTE, 20, "bold"),
        fg="#ffffff", bg="#000000", anchor="w"
    ).pack(fill="x")
    _quebrar(tk.Label(
        cabecalho, text=subtitulo, font=(tema.FONTE, 10),
        fg="#aaaaaa", bg="#000000", anchor="w", justify="left"
    )).pack(fill="x", pady=(_px(4), 0))
    return cabecalho


def _titulo_card(master, titulo, subtitulo=None):
    tk.Label(
        master, text=titulo, font=(tema.FONTE, 13, "bold"),
        fg="#ffffff", bg="#121212", anchor="w", justify="left"
    ).pack(fill="x")
    if subtitulo:
        _quebrar(tk.Label(
            master, text=subtitulo, font=(tema.FONTE, 9),
            fg="#aaaaaa", bg="#121212", anchor="w", justify="left"
        )).pack(fill="x", pady=(_px(4), _px(16)))


def _botao_acao(master, texto, comando=None, cor="#2f81f7", state="normal"):
    return tk.Button(
        master, text=texto, command=comando, state=state,
        bg=cor, activebackground=_clarear_cor(cor, 0.1), fg="white",
        activeforeground="white", disabledforeground="#7d8590",
        font=(tema.FONTE, 10, "bold"), relief="flat", bd=0,
        padx=_px(16), pady=_px(10), cursor="hand2"
    )

# --- DADOS DAS ABAS ---
TUTORIAIS = {
    "Limpeza de Sistema e Debloat": {
        "desc": "Remova aplicativos desnecessários em segundo plano do Windows 10/11 para liberar memória RAM e ciclos de CPU.",
        "url": "https://www.youtube.com/results?search_query=debloat+windows+10+11"
    },
    "Undervolt e Gestão Térmica": {
        "desc": "Aprenda a reduzir as temperaturas da GPU mantendo ou aumentando o desempenho com curvas de tensão otimizadas.",
        "url": "https://www.youtube.com/results?search_query=tutorial+undervolt+gpu+ptbr"
    },
    "Gestão Térmica Processadores Ryzen": {
        "desc": "Ajuste limites de consumo (PPT/TDC/EDC) e curva de fans para diminuir o aquecimento dos processadores AMD.",
        "url": "https://www.youtube.com/watch?v=frsiS3g0-Mk"
    },
    "Overclock Seguro em Placa de Vídeo": {
        "desc": "Aumente os clocks de memória e núcleo via MSI Afterburner mantendo a estabilidade em jogos pesados.",
        "url": "https://www.youtube.com/watch?v=BUMwelj3SaY"
    },
    "Conversão DirectX para Vulkan (DXVK)": {
        "desc": "Guia para traduzir chamadas DirectX 9/10/11 para Vulkan, eliminando engasgos (stuttering) em jogos antigos.",
        "url": "https://github.com/doitsujin/DXVK"
    },
    "Otimização de Drivers Legacy": {
        "desc": "Como realizar a instalação limpa de drivers descontinuados para GPUs antigas usando DDU.",
        "url": "https://www.youtube.com/results?search_query=como+instalar+drivers+antigos+corretamente"
    }
}

FIXES = {
    "GTA V - Janela sem bordas": {
        "arquivo_alvo": "commandline.txt",
        "descricao": "Faz o jogo abrir em janela sem bordas, o modo que o Gerador de Quadros precisa. "
                     "Salve na pasta onde está o GTA5.exe.",
        "conteudo": "-borderless\n"
    },
    "GTA V - Não perder os gráficos ao trocar de placa": {
        "arquivo_alvo": "commandline.txt",
        "descricao": "Impede o jogo de apagar suas configurações gráficas quando detecta outra placa de vídeo "
                     "(comum em notebooks com duas placas). Salve na pasta onde está o GTA5.exe.",
        "conteudo": "-ignoreDifferentVideoCard\n"
    },
    "CS 2 - Autoexec de Alto Desempenho": {
        "arquivo_alvo": "autoexec.cfg",
        "descricao": "Remove o limite de FPS e ajusta a espera entre quadros. Salve em game\\csgo\\cfg. Se você já tem "
                     "um autoexec.cfg com atalhos seus, copie as linhas para ele em vez de substituir.",
        "conteudo": "fps_max 0\nengine_low_latency_sleep_after_client_tick true\n"
    },
    "Geral - DXVK com menos atraso": {
        "arquivo_alvo": "dxvk.conf",
        "descricao": "Só para jogos em que você já usa o DXVK: reduz a fila de quadros e o atraso dos comandos. "
                     "Salve na pasta do executável do jogo.",
        "conteudo": "dxgi.maxFrameLatency = 1\nd3d9.maxFrameLatency = 1\n"
    }
}

# O que esperar de cada um dos 6 níveis (a tabela de valores está em presets_jogos.py)
DESCRICAO_NIVEIS = (
    "Abaixo do mínimo que o menu do jogo permite. Perde muita qualidade de imagem: é para PCs que não conseguem "
    "rodar o jogo de outra forma.",
    "Quase tudo no mínimo. Para PCs fracos.",
    "Equilíbrio para PCs de entrada.",
    "Boa imagem em placas intermediárias.",
    "Qualidade alta. Pede uma placa de vídeo boa.",
    "Tudo no máximo. Para PCs fortes: este nível diminui o FPS.",
)
LIMITES_FPS = {"Não alterar": None, "Sem limite": 0, "30 FPS": 30, "40 FPS": 40, "45 FPS": 45, "60 FPS": 60,
               "72 FPS": 72, "90 FPS": 90, "120 FPS": 120}

def abrir_video(url):
    webbrowser.open(url)

# --- LÓGICA DA ABA 2 (TUTORIAIS CLEAN) ---
def selecionar_tutorial(event=None):
    tut_nome = combo_tutoriais.get()
    if tut_nome in TUTORIAIS:
        dados = TUTORIAIS[tut_nome]
        lbl_tut_titulo.config(text=tut_nome)
        lbl_tut_desc.config(text=dados["desc"], fg="#e0e0e0")
        btn_abrir_tut.config(state="normal", command=lambda: abrir_video(dados["url"]))

# --- LÓGICA DA ABA 3 (CORREÇÃO CLEAN) ---
def atualizar_descricao_fix(event=None):
    fix_selecionado = combo_fixes.get()
    if fix_selecionado in FIXES:
        dados = FIXES[fix_selecionado]
        lbl_fix_alvo.config(text=f"Arquivo Alvo: {dados['arquivo_alvo']}", fg="#38b6ff")
        lbl_desc_fix.config(text=dados["descricao"], fg="#e0e0e0")
        txt_preview_fix.config(state="normal")
        txt_preview_fix.delete("1.0", tk.END)
        txt_preview_fix.insert(tk.END, dados["conteudo"])
        txt_preview_fix.config(state="disabled")

def _copia_de_seguranca(caminho):
    """Copia para .bak sem nunca sobrescrever uma cópia anterior (a primeira é o arquivo original)."""
    destino, n = caminho + ".bak", 2
    while os.path.exists(destino):
        destino, n = f"{caminho}.bak{n}", n + 1
    shutil.copy2(caminho, destino)
    return destino

def aplicar_correcao_arquivo():
    dados_fix = FIXES.get(combo_fixes.get())
    if not dados_fix:
        lbl_resultado_fix.config(text="Selecione uma correção.", fg="#ff9800")
        return

    nome_arquivo = dados_fix["arquivo_alvo"]
    caminho_destino = filedialog.asksaveasfilename(
        title=f"Selecione a pasta do jogo para salvar {nome_arquivo}",
        initialfile=nome_arquivo,
        filetypes=[(nome_arquivo, nome_arquivo), ("Todos os arquivos", "*.*")]
    )
    if not caminho_destino:
        return
    if os.path.basename(caminho_destino).lower() != nome_arquivo:
        lbl_resultado_fix.config(text=f"O arquivo precisa se chamar {nome_arquivo}. Nada foi gravado.", fg="#dc3545")
        return
    try:
        copia = _copia_de_seguranca(caminho_destino) if os.path.exists(caminho_destino) else None
        with open(caminho_destino, "w", encoding="utf-8") as f:
            f.write(dados_fix["conteudo"])
        detalhe = (f"O anterior foi guardado como {os.path.basename(copia)}, na mesma pasta." if copia
                   else "Para desfazer, apague esse arquivo.")
        lbl_resultado_fix.config(text=f"{nome_arquivo} gravado. {detalhe}", fg="#28a745")
    except OSError as e:
        lbl_resultado_fix.config(text=f"Não consegui gravar: {e.strerror or e}", fg="#dc3545")

# --- LÓGICA DA ABA 5 (EMPURRÃOZINHO) ---
def _cor(sucesso):
    return "#28a745" if sucesso else "#dc3545"

def _limite_escolhido(jogo):
    return LIMITES_FPS[combo_limite_empurrao.get()] if presets_motor.aceita_limite_fps(jogo) else None

def atualizar_niveis_empurrao(event=None):
    """Trocou o jogo: mostra o arquivo encontrado, o nível ativo e a prévia."""
    jogo = combo_jogo_empurrao.get()
    if jogo not in JOGOS_PRESETS:
        return
    if presets_motor.aceita_limite_fps(jogo):
        campo_limite5.pack(fill="x", before=lbl_empurrao_alvo)
    else:
        campo_limite5.pack_forget()
    if not combo_nivel_empurrao.get():
        combo_nivel_empurrao.set(NIVEIS[1])
    lbl_resultado_empurrao.config(text="")
    atualizar_preview_empurrao()

def atualizar_preview_empurrao(event=None):
    """Mostra o que mudaria no arquivo do usuário. Não grava nada."""
    jogo, nivel = combo_jogo_empurrao.get(), combo_nivel_empurrao.get()
    if jogo not in JOGOS_PRESETS or nivel not in NIVEIS:
        return
    ativo = presets_motor.estado(jogo)
    btn_reverter.config(state="normal" if ativo else "disabled")
    lbl_desc_empurrao.config(
        text=f"{DESCRICAO_NIVEIS[NIVEIS.index(nivel)]} {JOGOS_PRESETS[jogo]['nota']}".strip())

    linhas, total = [], 0
    try:
        arquivos = presets_motor.previa(jogo, nivel, _limite_escolhido(jogo))
    except (OSError, ValueError, presets_motor.ErroPreset) as e:
        arquivos, linhas = [], [str(e)]
    for nome, caminho, mudancas in arquivos:
        linhas += [f"{nome}  ({os.path.dirname(caminho)})", ""]
        secao_atual = None
        for secao, opcao, antes, depois in mudancas:
            if secao and secao != secao_atual:
                linhas.append(f"[{secao}]")
                secao_atual = secao
            linhas.append(f"  {opcao}: {'(não existia)' if antes is None else antes}  →  {depois}")
        if not mudancas:
            linhas.append("  Nada a mudar: o arquivo já tem esses valores.")
        linhas.append("")
        total += len(mudancas)

    if arquivos:
        texto = f"Encontrado: {presets_motor.nomes_arquivos(jogo)}. {total} opções mudam neste nível."
        parecido = presets_motor.nivel_atual(jogo)
        if parecido:
            texto += f" Hoje ele está mais parecido com o nível {parecido}."
        if ativo:
            texto = f"Ativo: {ativo['nivel']} (desde {ativo['aplicado_em']}). {total} opções mudam no nível escolhido."
        lbl_empurrao_alvo.config(text=texto, fg="#38b6ff")
    else:
        lbl_empurrao_alvo.config(
            text=f"Não encontrei {presets_motor.nomes_arquivos(jogo)} neste PC. Abra o jogo uma vez ou use "
                 "LOCALIZAR ARQUIVO.", fg="#ff9800")
        linhas = linhas or ["O preset é criado a partir do arquivo do seu jogo,", "por isso ele precisa existir."]
    txt_preview_empurrao.config(state="normal")
    txt_preview_empurrao.delete("1.0", tk.END)
    txt_preview_empurrao.insert(tk.END, "\n".join(linhas))
    txt_preview_empurrao.config(state="disabled")

def localizar_arquivo_empurrao():
    """O usuário aponta o arquivo quando a busca automática falha. Retorna True se deu certo."""
    jogo = combo_jogo_empurrao.get()
    nomes = [a["nome"] for a in JOGOS_PRESETS[jogo]["arquivos"]]
    caminho = filedialog.askopenfilename(
        title=f"Selecione o arquivo {' ou '.join(nomes)} de {jogo}",
        filetypes=[("Configuração do jogo", " ".join(nomes)), ("Todos os arquivos", "*.*")])
    if not caminho:
        return False
    try:
        presets_motor.definir_caminho_manual(jogo, caminho)
    except (OSError, ValueError, presets_motor.ErroPreset) as e:
        lbl_resultado_empurrao.config(text=str(e), fg="#dc3545")
        return False
    atualizar_niveis_empurrao()
    return True

def aplicar_preset_empurrao():
    jogo, nivel = combo_jogo_empurrao.get(), combo_nivel_empurrao.get()
    if not presets_motor.localizar(jogo) and not localizar_arquivo_empurrao():
        return
    sucesso, mensagem = presets_motor.aplicar(jogo, nivel, _limite_escolhido(jogo))
    atualizar_preview_empurrao()
    lbl_resultado_empurrao.config(text=mensagem, fg=_cor(sucesso))

def _confirmar_reversao(jogo):
    return messagebox.askyesno(
        "Restaurar original",
        f"Devolver a configuração original de {jogo}, como estava antes do primeiro preset?")

def reverter_preset_empurrao():
    jogo = combo_jogo_empurrao.get()
    if _confirmar_reversao(jogo):
        sucesso, mensagem = presets_motor.reverter(jogo)
        atualizar_preview_empurrao()
        lbl_resultado_empurrao.config(text=mensagem, fg=_cor(sucesso))

# --- LÓGICA DA ABA 6 (AGENTE DE IA) ---
thread_monitor = None

def executar_monitoramento_ia_thread(fps_alvo: float):
    def na_tela(texto, cor):
        root.after(0, _mostrar_status_ia, texto, cor)
    try:
        # importado aqui: o LangGraph demora a carregar e, se faltar algo, só esta aba é afetada
        from monitor import iniciar_monitoramento_tempo_real
        iniciar_monitoramento_tempo_real(limite_fps=fps_alvo, segundos_consecutivos=10, delay_inicio_jogo=120, na_tela=na_tela)
    except Exception as e:
        na_tela(f"O agente parou: {type(e).__name__}: {e}", "#dc3545")

def ativar_agente_ia():
    global thread_monitor
    jogo_selecionado = combo_jogos_ia.get()
    if not jogo_selecionado:
        _mostrar_status_ia("Selecione um jogo para monitorar.", "#ff9800")
        return
    fps_alvo = float(combo_fps_ia.get() or 30)

    os.environ["RODALISO_MONITOR_ATIVO"] = "True"
    os.environ["RODALISO_JOGO_ALVO"] = jogo_selecionado
    os.environ["RODALISO_FPS_ALVO"] = str(fps_alvo)
    os.environ["USAR_FSR_1"] = str(var_fsr.get())
    os.environ["FSR_SHARPNESS"] = combo_nitidez_fsr.get()

    _mostrar_status_ia(f"Ativo. Aguardando {jogo_selecionado} abrir (meta de {fps_alvo:.0f} FPS).", "#28a745")
    if thread_monitor is None or not thread_monitor.is_alive():
        thread_monitor = threading.Thread(target=executar_monitoramento_ia_thread, args=(fps_alvo,), daemon=True)
        thread_monitor.start()

def pausar_agente_ia():
    if thread_monitor is None or not thread_monitor.is_alive():
        _mostrar_status_ia("O agente ainda não foi ativado.", "#aaaaaa")
        return
    os.environ["RODALISO_MONITOR_ATIVO"] = "False"
    _mostrar_status_ia("Pausado: nada será medido ou sugerido até você clicar em ATIVAR AGENTE.", "#ff9800")

def _mostrar_status_ia(texto: str, cor: str):
    lbl_status_ia.config(text=texto, fg=cor)

def aplicar_nitidez_ia():
    jogo_selecionado = combo_jogos_ia.get()
    if not jogo_selecionado:
        _mostrar_status_ia("Selecione um jogo para aplicar a nitidez.", "#ff9800")
        return
    if jogo_selecionado not in JOGOS_NITIDEZ:
        _mostrar_status_ia(f"O filtro do ReShade não está disponível para {jogo_selecionado}. Use a nitidez da aba "
                           "Gerador de Quadros.", "#ff9800")
        return
    if localizar_pasta_exe(jogo_selecionado) is None:
        pasta = filedialog.askdirectory(title=f"Selecione a pasta onde fica o executável de {jogo_selecionado}")
        if not pasta:
            return
        salvar_pasta_manual(jogo_selecionado, pasta)
    nivel = combo_nitidez_fsr.get()

    if reshade_precisa_instalar(jogo_selecionado) and not INSTALACAO_AUTOMATICA:
        if messagebox.askyesno(
                "ReShade necessário",
                "Este filtro usa o ReShade, um programa gratuito de outro autor, que não está na pasta do jogo.\n\n"
                "A aba Gerador de Quadros tem nitidez própria e não precisa dele.\n\n"
                "Abrir o site oficial do ReShade?"):
            webbrowser.open(URL_SITE_RESHADE)
        return
    if reshade_precisa_instalar(jogo_selecionado):
        if not messagebox.askyesno(
                "Instalar ReShade",
                "O ReShade (que roda o filtro de nitidez) ainda não está na pasta do jogo.\n\n"
                "O Roda Liso pode baixar e instalar sozinho agora (ReShade oficial + efeito CAS).\n"
                "Só são ADICIONADOS arquivos na pasta do jogo; nada do jogo é apagado.\n\n"
                "Instalar e aplicar a nitidez?"):
            return
        _mostrar_status_ia("⏳ Preparando a instalação do ReShade...", "#38b6ff")

        def _tarefa():
            def _progresso(texto):
                root.after(0, _mostrar_status_ia, "⏳ " + texto, "#38b6ff")
            ok, msg = instalar_reshade(jogo_selecionado, progresso=_progresso)
            if ok:
                ok, msg2 = aplicar_nitidez(jogo_selecionado, nivel)
                msg = msg + " " + msg2
            root.after(0, _mostrar_status_ia, ("✨ " if ok else "🔴 ") + msg, "#28a745" if ok else "#dc3545")

        threading.Thread(target=_tarefa, daemon=True).start()
        return

    sucesso, mensagem = aplicar_nitidez(jogo_selecionado, nivel)
    _mostrar_status_ia(("✨ " if sucesso else "🔴 ") + mensagem, "#28a745" if sucesso else "#dc3545")

def remover_nitidez_ia():
    jogo_selecionado = combo_jogos_ia.get()
    if not jogo_selecionado:
        _mostrar_status_ia("Selecione um jogo para remover a nitidez.", "#ff9800")
        return
    sucesso, mensagem = remover_nitidez(jogo_selecionado)
    _mostrar_status_ia(("🔄 " if sucesso else "ℹ️ ") + mensagem, "#28a745" if sucesso else "#ff9800")

def reverter_agente_ia():
    jogo = combo_jogos_ia.get()
    if not presets_motor.estado(jogo):
        _mostrar_status_ia(f"O Roda Liso não alterou {jogo}: não há o que reverter.", "#ff9800")
    elif _confirmar_reversao(jogo):
        sucesso, mensagem = presets_motor.reverter(jogo)
        _mostrar_status_ia(mensagem, _cor(sucesso))
        atualizar_preview_empurrao()


def autoteste():
    """RodaLiso.exe --autoteste: confere se o pacote publicado está completo, sem abrir a janela.
    Devolve 0 se tudo carregou e grava o detalhe em %LOCALAPPDATA%\\RodaLiso\\autoteste.txt."""
    from caminhos import CONGELADO, dado, recurso

    def agente():
        import agent
        import monitor  # noqa: F401
        assert type(agent.agente_rodaliso).__name__ != "_SequenciaSimples", "LangGraph ausente"

    def ia():
        import ia as _ia
        import ia_local
        import ia_nuvem
        assert _ia.modo() and ia_nuvem._dpapi("CryptUnprotectData", ia_nuvem._dpapi("CryptProtectData", b"x")) == b"x"
        assert not os.path.exists(recurso("api.env")) or not CONGELADO, "o pacote não pode levar chave de API"
        if os.path.isdir(recurso("ia")):  # é opcional, mas se for junto tem de ir completa
            assert ia_local.instalada(), "pasta ia incompleta"

    def amd():
        import amd_energia
        import paineis  # noqa: F401
        assert os.path.getsize(recurso("pawnio", "RyzenSMU.bin")) > 10_000
        amd_energia.verificar()

    def gerador():
        from gerador_quadros import Gerador
        quadro = bytes(64 * 64 * 4)
        assert len(Gerador().interpolar(quadro, quadro, 64, 64, software=True)) == len(quadro)

    def arquivos():
        faltam = [n for n in ("PresentMon.exe", "LICENCAS_TERCEIROS.txt", "assets/velocimetro.png")
                  if not os.path.isfile(recurso(n))]
        assert not faltam, f"faltam {faltam}"

    def otimizador():
        import otimizador_so  # noqa: F401

    linhas = []
    for teste in (agente, ia, amd, gerador, arquivos, otimizador):
        try:
            teste()
            linhas.append(f"ok    {teste.__name__}")
        except Exception as e:
            linhas.append(f"FALHA {teste.__name__}: {type(e).__name__}: {e}")
    with open(dado("autoteste.txt"), "w", encoding="utf-8") as f:
        f.write("\n".join(linhas) + "\n")
    return int(any(linha.startswith("FALHA") for linha in linhas))


# --- UI SETUP ---
if __name__ == '__main__':
    if "--autoteste" in sys.argv:
        sys.exit(autoteste())
    migrar_dados_antigos()
    presets_motor.migrar_backup_antigo()
    root = tk.Tk()
    root.title("Roda Liso - Performance Hub")
    # Tamanho inicial nunca maior que a tela; tamanho mínimo pequeno o bastante para encaixar em METADE da tela
    # (Win+←/→). As abas e o Otimizador de SO se reorganizam sozinhos quando a janela fica estreita.
    ESCALA_UI = max(1.0, root.winfo_fpixels("1i") / 96.0)   # 125% -> 1.25 (o Tk já escala as fontes sozinho)
    _sw, _sh = root.winfo_screenwidth(), root.winfo_screenheight()
    root.geometry(f"{min(_px(1100), _sw - 40)}x{min(_px(760), _sh - 100)}")
    root.minsize(min(_px(640), _sw // 2), min(_px(520), _sh // 2))
    root.configure(bg="#000000")

    style = ttk.Style()
    style.theme_use("clam")

    style.configure("TNotebook", background="#000000", borderwidth=0)
    style.configure(
        "TNotebook.Tab", 
        background="#1a1a1a", 
        foreground="#aaaaaa", 
        padding=[12, 6], 
        font=("Arial", 9, "bold"),
        borderwidth=0
    )
    style.map(
        "TNotebook.Tab", 
        background=[("selected", "#000000")], 
        foreground=[("selected", "#38b6ff")]
    )
    style.configure("TFrame", background="#000000")

    nb = ttk.Notebook(root)
    nb.pack(pady=10, padx=10, expand=True, fill="both")

    areas = {}  # aba -> AreaRolavel (o Otimizador de SO já tem rolagem própria)

    def area_da_aba(aba):
        area = AreaRolavel(aba)
        area.pack(fill="both", expand=True)
        areas[str(aba)] = area
        return area.conteudo

    def rolar_aba(evento):
        area = areas.get(nb.select())
        # o popup dos seletores e as caixas de texto têm rolagem própria
        if area and not isinstance(evento.widget, (str, tk.Text)) and evento.widget.winfo_toplevel() is root:
            area.rolar(evento)

    root.bind("<MouseWheel>", rolar_aba)

    f1 = ttk.Frame(nb)
    f2 = ttk.Frame(nb)
    f3 = ttk.Frame(nb)
    f4 = ttk.Frame(nb)
    f5 = ttk.Frame(nb)
    f6 = ttk.Frame(nb)
    f7 = ttk.Frame(nb)
    f8 = ttk.Frame(nb)
    f9 = ttk.Frame(nb)

    nb.add(f5, text="Empurrãozinho")
    nb.add(f8, text="Gerador de Quadros")
    nb.add(f9, text="Filtros de Imagem")
    nb.add(f6, text="Agente de IA")
    nb.add(f4, text="Performance AMD")
    nb.add(f1, text="Apps em 2º plano")
    nb.add(f7, text="Otimizador de SO")
    nb.add(f3, text="Correção de Problemas")
    nb.add(f2, text="Tutoriais")

    D_FONTE = tema.FONTE
    D_CARD_TITULO = (D_FONTE, 13, "bold")
    D_LABEL = (D_FONTE, 10, "bold")
    D_CORPO = (D_FONTE, 10)
    D_PEQUENO = (D_FONTE, 9)

    # ==========================================
    # --- ABA 2: TUTORIAIS ---
    # ==========================================
    frame_aba2 = area_da_aba(f2)

    _cabecalho_aba(
        frame_aba2, "Tutoriais",
        "Guias rápidos para configurar jogos, drivers e recursos do Roda Liso."
    )
    corpo2 = tk.Frame(frame_aba2, bg="#000000")
    corpo2.pack(fill="both", expand=True)

    painel_esq2 = PainelArredondado(corpo2, raio=14, padding=20)
    col_esq2 = painel_esq2.conteudo
    _titulo_card(
        col_esq2, "Central de conhecimento",
        "Escolha um assunto para ver um resumo antes de abrir o conteúdo completo."
    )
    tk.Label(
        col_esq2, text="Tópico", font=D_LABEL, fg="#ffffff", bg="#121212"
    ).pack(anchor="w", pady=(0, _px(6)))
    combo_tutoriais = ComboModerno(col_esq2, list(TUTORIAIS.keys()), fonte=D_CORPO)
    combo_tutoriais.pack(fill="x", pady=(0, _px(18)))
    combo_tutoriais.bind("<<ComboboxSelected>>", selecionar_tutorial)
    _quebrar(tk.Label(
        col_esq2,
        text="Os tutoriais são abertos no navegador e não alteram nenhuma configuração automaticamente.",
        font=D_PEQUENO, fg="#aaaaaa", bg="#121212", justify="left", anchor="w"
    )).pack(fill="x", anchor="w")

    painel_dir2 = PainelArredondado(corpo2, raio=14, padding=20)
    _duas_colunas(corpo2, painel_esq2, painel_dir2)
    col_dir2 = painel_dir2.conteudo
    _titulo_card(col_dir2, "Detalhes do tutorial", "Uma visão rápida do conteúdo selecionado.")
    lbl_tut_titulo = tk.Label(
        col_dir2, text="Selecione um guia ao lado", font=D_CARD_TITULO,
        bg="#121212", fg="#ffffff", justify="left", anchor="w"
    )
    _quebrar(lbl_tut_titulo).pack(fill="x", pady=(_px(18), _px(8)))
    lbl_tut_desc = tk.Label(
        col_dir2,
        text="Escolha uma opção no menu para exibir as instruções e o link correspondente.",
        font=D_CORPO, fg="#aaaaaa", bg="#121212",
        justify="left", anchor="nw"
    )
    _quebrar(lbl_tut_desc).pack(fill="both", expand=True, pady=(0, _px(18)))
    btn_abrir_tut = _botao_acao(col_dir2, "ASSISTIR TUTORIAL", state="disabled")
    btn_abrir_tut.pack(fill="x")

    # ==========================================
    # --- ABA 3: CORREÇÃO ---
    # ==========================================
    frame_aba3 = area_da_aba(f3)

    _cabecalho_aba(
        frame_aba3, "Correção de Problemas",
        "Cria pequenos arquivos de configuração. Se já existir um, ele é guardado antes."
    )
    corpo3 = tk.Frame(frame_aba3, bg="#000000")
    corpo3.pack(fill="both", expand=True)

    painel_esq3 = PainelArredondado(corpo3, raio=14, padding=20)
    col_esq3 = painel_esq3.conteudo
    _titulo_card(
        col_esq3, "Escolha uma correção",
        "Confira o arquivo de destino e revise o conteúdo antes de salvar."
    )
    tk.Label(col_esq3, text="Correção", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_fixes = ComboModerno(col_esq3, list(FIXES.keys()), fonte=D_CORPO)
    combo_fixes.pack(fill="x", pady=(0, _px(10)))
    combo_fixes.bind("<<ComboboxSelected>>", atualizar_descricao_fix)

    lbl_fix_alvo = tk.Label(col_esq3, text="Arquivo alvo: nenhum", font=D_PEQUENO, fg="#38b6ff", bg="#121212")
    lbl_fix_alvo.pack(anchor="w", pady=(0, _px(18)))

    btn_fix = _botao_acao(col_esq3, "APLICAR CORREÇÃO", aplicar_correcao_arquivo)
    btn_fix.pack(fill="x")

    lbl_resultado_fix = tk.Label(
        col_esq3, text="", font=D_LABEL, bg="#121212", justify="left",
        anchor="w"
    )
    _quebrar(lbl_resultado_fix).pack(fill="x", anchor="w", pady=(_px(14), 0))

    painel_dir3 = PainelArredondado(corpo3, raio=14, padding=20)
    _duas_colunas(corpo3, painel_esq3, painel_dir3)
    col_dir3 = painel_dir3.conteudo
    _titulo_card(col_dir3, "Detalhes da otimização", "Descrição e prévia do arquivo que será criado.")
    lbl_desc_fix = tk.Label(
        col_dir3, text="Selecione uma correção para ver a descrição e os parâmetros aplicados.",
        font=D_CORPO, fg="#aaaaaa", bg="#121212",
        justify="left", anchor="w"
    )
    _quebrar(lbl_desc_fix).pack(fill="x", anchor="w", pady=(0, _px(14)))
    tk.Label(col_dir3, text="Conteúdo do arquivo", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    txt_preview_fix = tk.Text(
        col_dir3, height=8, width=25, font=("Consolas", 9), bg="#1a1a1a",
        fg="#e0e0e0", insertbackground="white", relief="flat", bd=0,
        padx=_px(12), pady=_px(10), selectbackground="#2f81f7"
    )
    txt_preview_fix.pack(fill="both", expand=True)
    txt_preview_fix.config(state="disabled")

    # ==========================================
    # --- ABA 4: PERFORMANCE AMD ---
    # ==========================================
    f4_content = area_da_aba(f4)

    _cabecalho_aba(
        f4_content, "Performance AMD",
        "Aumenta o limite de consumo e o clock da placa de vídeo integrada, com vigilância de temperatura."
    )
    painel_amd = None
    try:
        from paineis import PainelAMD
        painel_amd = PainelAMD(
            f4_content, painel_cls=PainelArredondado, combo_cls=ComboModerno, botao=_botao_acao,
            titulo_card=_titulo_card, px=_px, duas_colunas=_duas_colunas, quebrar=_quebrar)
        painel_amd.pack(fill="both", expand=True)
    except Exception as erro_amd:
        tk.Label(f4_content, text=f"Não foi possível carregar a Performance AMD:\n{erro_amd}", fg="#dc3545",
                 bg="#000000", font=(tema.FONTE, 10), justify="left").pack(padx=20, pady=20, anchor="w")

    # ==========================================
    # --- ABA 1: APPS EM 2º PLANO ---
    # ==========================================
    f1_content = area_da_aba(f1)
    _cabecalho_aba(
        f1_content, "Apps em 2º plano",
        "Libera a memória de apps que continuam abertos depois que você fecha a janela."
    )
    try:
        from paineis import PainelSegundoPlano
        PainelSegundoPlano(
            f1_content, painel_cls=PainelArredondado, titulo_card=_titulo_card, px=_px,
            duas_colunas=_duas_colunas, quebrar=_quebrar).pack(fill="both", expand=True)
    except Exception as erro_sp:
        tk.Label(f1_content, text=f"Não foi possível carregar esta aba:\n{erro_sp}", fg="#dc3545",
                 bg="#000000", font=(tema.FONTE, 10), justify="left").pack(padx=20, pady=20, anchor="w")

    # ==========================================
    # --- ABA 5: EMPURRÃOZINHO ---
    # ==========================================
    frame_aba5 = area_da_aba(f5)

    _cabecalho_aba(
        frame_aba5, "Empurrãozinho",
        "Seis níveis gráficos criados a partir do arquivo do seu próprio jogo, com backup automático."
    )
    corpo5 = tk.Frame(frame_aba5, bg="#000000")
    corpo5.pack(fill="both", expand=True)

    painel_esq5 = PainelArredondado(corpo5, raio=14, padding=20)
    col_esq5 = painel_esq5.conteudo
    bloco5 = tk.Frame(col_esq5, bg="#121212")
    bloco5.pack(fill="both", expand=True)
    _titulo_card(bloco5, "Configuração do preset", "Selecione o jogo e a intensidade do ajuste.")

    tk.Label(bloco5, text="Jogo", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_jogo_empurrao = ComboModerno(bloco5, list(JOGOS_PRESETS), fonte=D_CORPO)
    combo_jogo_empurrao.pack(fill="x", pady=(0, _px(12)))
    combo_jogo_empurrao.bind("<<ComboboxSelected>>", atualizar_niveis_empurrao)

    tk.Label(bloco5, text="Nível", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_nivel_empurrao = ComboModerno(bloco5, NIVEIS, fonte=D_CORPO)
    combo_nivel_empurrao.pack(fill="x", pady=(0, _px(10)))
    combo_nivel_empurrao.bind("<<ComboboxSelected>>", atualizar_preview_empurrao)

    campo_limite5 = tk.Frame(bloco5, bg="#121212")  # só aparece nos jogos em que o limite fica no arquivo
    tk.Label(campo_limite5, text="Limite de FPS do jogo", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_limite_empurrao = ComboModerno(campo_limite5, list(LIMITES_FPS), fonte=D_CORPO)
    combo_limite_empurrao.set("Não alterar")
    combo_limite_empurrao.pack(fill="x", pady=(0, _px(10)))
    combo_limite_empurrao.bind("<<ComboboxSelected>>", atualizar_preview_empurrao)

    lbl_empurrao_alvo = tk.Label(bloco5, text="", font=D_PEQUENO, fg="#38b6ff", bg="#121212", anchor="w", justify="left")
    _quebrar(lbl_empurrao_alvo).pack(fill="x", pady=(0, _px(12)))

    frame_botoes = tk.Frame(bloco5, bg="#121212")
    frame_botoes.pack(fill="x", pady=5)
    frame_botoes.grid_columnconfigure(0, weight=1, uniform="preset")
    frame_botoes.grid_columnconfigure(1, weight=1, uniform="preset")

    btn_empurrao = _botao_acao(frame_botoes, "APLICAR PRESET", aplicar_preset_empurrao)
    btn_empurrao.grid(row=0, column=0, sticky="ew", padx=(0, 5))

    btn_reverter = _botao_acao(frame_botoes, "REVERTER", reverter_preset_empurrao, cor="#4b5563", state="disabled")
    btn_reverter.grid(row=0, column=1, sticky="ew", padx=(5, 0))
    btn_localizar = _botao_acao(frame_botoes, "LOCALIZAR ARQUIVO", localizar_arquivo_empurrao, cor="#4b5563")
    btn_localizar.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(10, 0))

    lbl_resultado_empurrao = tk.Label(
        bloco5, text="", font=D_LABEL, bg="#121212", justify="left",
        anchor="w"
    )
    _quebrar(lbl_resultado_empurrao).pack(fill="x", anchor="w", pady=(_px(12), 0))

    painel_dir5 = PainelArredondado(corpo5, raio=14, padding=20)
    _duas_colunas(corpo5, painel_esq5, painel_dir5)
    col_dir5 = painel_dir5.conteudo
    _titulo_card(col_dir5, "O que vai mudar", "Só estas opções do seu arquivo. Resolução, idioma e teclas ficam como estão.")

    lbl_desc_empurrao = tk.Label(
        col_dir5, text="Selecione um jogo para ver os detalhes.", font=D_CORPO,
        fg="#aaaaaa", bg="#121212", justify="left", anchor="w"
    )
    _quebrar(lbl_desc_empurrao).pack(fill="x", anchor="w", pady=(0, _px(10)))

    txt_preview_empurrao = tk.Text(
        col_dir5, height=5, width=25, font=("Consolas", 9), bg="#1a1a1a",
        fg="#e0e0e0", insertbackground="white", relief="flat", bd=0,
        padx=_px(10), pady=_px(8), selectbackground="#2f81f7"
    )
    txt_preview_empurrao.pack(fill="both", expand=True)
    txt_preview_empurrao.config(state="disabled")

    # ==========================================
    # --- ABA GERADOR DE QUADROS ---
    # ==========================================
    frame_aba8 = area_da_aba(f8)
    _cabecalho_aba(
        frame_aba8, "Gerador de Quadros",
        "Cria quadros intermediários para o jogo parecer mais fluido, sem alterar o jogo."
    )
    painel_gerador = None
    try:
        from gerador_quadros import PainelGeradorQuadros
        painel_gerador = PainelGeradorQuadros(
            frame_aba8, painel_cls=PainelArredondado, combo_cls=ComboModerno, botao=_botao_acao,
            titulo_card=_titulo_card, px=_px, duas_colunas=_duas_colunas, quebrar=_quebrar
        )
        painel_gerador.pack(fill="both", expand=True)
    except Exception as erro_gerador:
        tk.Label(frame_aba8, text=f"Não foi possível carregar o Gerador de Quadros:\n{erro_gerador}", fg="#dc3545",
                 bg="#000000", font=(tema.FONTE, 10), justify="left").pack(padx=20, pady=20, anchor="w")

    # ==========================================
    # --- ABA FILTROS DE IMAGEM ---
    # ==========================================
    frame_aba9 = area_da_aba(f9)
    _cabecalho_aba(
        frame_aba9, "Filtros de Imagem",
        "Nitidez e ampliação com AMD FSR 1 ou NVIDIA NIS, a qualquer momento, sem preset e sem gerar quadros."
    )
    if painel_gerador:
        from gerador_quadros import PainelFiltros
        PainelFiltros(
            frame_aba9, painel_gerador, painel_cls=PainelArredondado, combo_cls=ComboModerno, botao=_botao_acao,
            titulo_card=_titulo_card, px=_px, duas_colunas=_duas_colunas, quebrar=_quebrar
        ).pack(fill="both", expand=True)
    else:
        tk.Label(frame_aba9, text="Os filtros usam o motor do Gerador de Quadros, que não carregou neste computador.",
                 fg="#dc3545", bg="#000000", font=(tema.FONTE, 10), justify="left").pack(padx=20, pady=20, anchor="w")

    # ==========================================
    # --- ABA 6: AGENTE DE IA ---
    # ==========================================
    frame_aba6 = area_da_aba(f6)

    _cabecalho_aba(
        frame_aba6, "Agente de IA",
        "Mede o FPS do jogo e sugere um preset quando ele fica abaixo da sua meta."
    )
    corpo6 = tk.Frame(frame_aba6, bg="#000000")
    corpo6.pack(fill="both", expand=True)

    painel_esq6 = PainelArredondado(corpo6, raio=14, padding=20)
    col_esq6 = painel_esq6.conteudo
    bloco6 = tk.Frame(col_esq6, bg="#121212")
    bloco6.pack(fill="both", expand=True)
    _titulo_card(bloco6, "Configuração do agente", "Escolha o jogo, a meta e o nível de nitidez.")

    campo_jogo6 = tk.Frame(bloco6, bg="#121212")
    campo_jogo6.pack(fill="x")
    campo_fps6 = tk.Frame(bloco6, bg="#121212")
    campo_fps6.pack(fill="x")
    tk.Label(campo_jogo6, text="Jogo instalado", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_jogos_ia = ComboModerno(campo_jogo6, list(JOGOS_PRESETS), fonte=D_CORPO, altura=42)
    combo_jogos_ia.pack(fill="x", pady=(0, _px(12)))

    tk.Label(campo_fps6, text="Meta de FPS", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_fps_ia = ComboModerno(campo_fps6, ["24", "30", "40", "60", "90", "120"], fonte=D_CORPO, altura=42)
    combo_fps_ia.set("30")
    combo_fps_ia.pack(fill="x", pady=(0, _px(12)))

    var_fsr = tk.BooleanVar(value=False)
    chk_fsr = tk.Checkbutton(
        bloco6, 
        text="Aplicar nitidez (ReShade) junto com o preset sugerido",
        variable=var_fsr, 
        font=D_LABEL,
        bg="#121212",
        fg="#38b6ff", 
        selectcolor="#1a1a1a", 
        activebackground="#121212",
        activeforeground="#ffffff", justify="left", anchor="w", bd=0
    )
    _quebrar(chk_fsr, margem=_px(34)).pack(fill="x", pady=(0, _px(8)))

    tk.Label(bloco6, text="Nível do filtro de nitidez", font=D_LABEL, fg="#ffffff", bg="#121212").pack(anchor="w", pady=(0, _px(6)))
    combo_nitidez_fsr = ComboModerno(
        bloco6, ["Baixa (Suave)", "Média (Padrão)", "Alta (Nítida)", "Máxima (Agressiva)"],
        fonte=D_CORPO, altura=42
    )
    combo_nitidez_fsr.set("Média (Padrão)")
    combo_nitidez_fsr.pack(fill="x", pady=(0, _px(8)))

    frame_botoes_nitidez = tk.Frame(bloco6, bg="#121212")
    frame_botoes_nitidez.pack(fill="x", pady=(0, _px(14)))
    frame_botoes_nitidez.grid_columnconfigure(0, weight=1, uniform="nitidez")
    frame_botoes_nitidez.grid_columnconfigure(1, weight=1, uniform="nitidez")
    _botao_acao(frame_botoes_nitidez, "APLICAR NITIDEZ", aplicar_nitidez_ia).grid(row=0, column=0, sticky="ew", padx=(0, 5))
    _botao_acao(frame_botoes_nitidez, "REMOVER NITIDEZ", remover_nitidez_ia, cor="#4b5563").grid(row=0, column=1, sticky="ew", padx=(5, 0))

    # O status fica FORA do bloco: textos longos dele não podem alargar as colunas acima
    lbl_status_ia = tk.Label(
        bloco6, text="Status: aguardando inicialização", font=D_PEQUENO,
        fg="#aaaaaa", bg="#121212", justify="left", anchor="w"
    )

    from paineis import SeletorIA
    SeletorIA(bloco6, combo_cls=ComboModerno, botao=_botao_acao, px=_px, quebrar=_quebrar).pack(
        fill="x", pady=(0, _px(12)))

    frame_botoes_ia = tk.Frame(bloco6, bg="#121212")
    frame_botoes_ia.pack(fill="x", pady=5)

    btn_ativar_ia = _botao_acao(frame_botoes_ia, "ATIVAR AGENTE", ativar_agente_ia)
    btn_ativar_ia.pack(side="left", fill="x", expand=True, padx=(0, 10))

    btn_pausar_ia = _botao_acao(frame_botoes_ia, "PAUSAR", pausar_agente_ia, cor="#4b5563")
    btn_pausar_ia.pack(side="left", fill="x", expand=True, padx=(0, 10))

    btn_reverter_ia = _botao_acao(frame_botoes_ia, "REVERTER", reverter_agente_ia, cor="#4b5563")
    btn_reverter_ia.pack(side="left", fill="x", expand=True)
    _quebrar(lbl_status_ia).pack(fill="x", anchor="w", pady=(_px(10), 0))

    painel_dir6 = PainelArredondado(corpo6, raio=14, padding=20)
    _duas_colunas(corpo6, painel_esq6, painel_dir6)
    col_dir6 = painel_dir6.conteudo
    _titulo_card(col_dir6, "Como o agente funciona", "Controle, segurança e reversibilidade em primeiro lugar.")

    lbl_info_ia = tema.TextoJustificado(
        col_dir6,
        texto="1. Mede o FPS do jogo escolhido com o PresentMon (precisa abrir o Roda Liso como administrador).\n\n"
              "2. Se ficar 10 segundos abaixo da meta, sugere um nível mais leve que o atual e pergunta antes.\n\n"
              "3. Só se você clicar em Sim, fecha o jogo, guarda o original, aplica o preset e reabre.\n\n"
              "A escolha do nível é feita por regras no seu PC. A IA é opcional e só escreve a explicação: "
              "você escolhe entre a nuvem (leve, usa internet) e a local (sem internet, mas consome mais memória RAM).\n\n"
              "PAUSAR interrompe medições e sugestões. REVERTER devolve a configuração original.",
        fonte=(tema.FONTE, 10), fg="#aaaaaa", bg="#121212"
    )
    lbl_info_ia.pack(fill="both", expand=True, pady=(_px(8), 0))

    # ==========================================
    # --- ABA 7: OTIMIZADOR DE SO (painel embutido, reversível) ---
    # ==========================================
    frame_aba7 = tk.Frame(f7, bg="#000000", padx=_px(26), pady=_px(22))
    frame_aba7.pack(fill="both", expand=True)
    _cabecalho_aba(
        frame_aba7, "Otimizador de SO",
        "Ajustes reversíveis do Windows, organizados por impacto e nível de risco."
    )
    try:
        from otimizador_so import PainelOtimizadorSO
        PainelOtimizadorSO(frame_aba7, painel_cls=PainelArredondado).pack(fill="both", expand=True)
    except Exception as erro_so:
        tk.Label(frame_aba7, text=f"Não foi possível carregar o Otimizador de SO:\n{erro_so}", fg="#dc3545",
                 bg="#000000", font=("Arial", 10), justify="left").pack(padx=20, pady=20, anchor="w")

    if TUTORIAIS:
        combo_tutoriais.current(0)
        selecionar_tutorial()

    if FIXES:
        combo_fixes.current(0)
        atualizar_descricao_fix()

    if JOGOS_PRESETS:
        combo_jogo_empurrao.current(0)
        atualizar_niveis_empurrao()
        combo_jogos_ia.current(0)

    # tema salvo (noturno por padrão) + barra de abas em largura total, com um ícone depois do nome de cada aba
    ICONES_ABAS = {
        "Apps em 2º plano": "🧹", "Tutoriais": "📖", "Correção de Problemas": "🔧", "Performance AMD": "⚡",
        "Empurrãozinho": "🚀", "Gerador de Quadros": "🎞️", "Filtros de Imagem": "✨", "Agente de IA": "🤖", "Otimizador de SO": "⚙️",
    }
    tema.instalar(root, antes_de=nb, icones_abas=ICONES_ABAS)
    root.mainloop()
    if painel_amd:
        painel_amd.controle.desativar()  # fechou a janela: devolve os limites do processador
