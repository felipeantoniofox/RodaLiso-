"""Roda Liso - Telas das abas Performance AMD e Apps em 2º plano, a escolha da IA do agente e o assistente dos tutoriais."""
import threading
import tkinter as tk
import webbrowser
from tkinter import filedialog, messagebox

import amd_energia as amd
import assistente
import ia
import ia_local
import ia_nuvem
import segundo_plano as sp
import tema

_CINZA, _VERDE, _LARANJA, _VERMELHO, _AZUL = "#aaaaaa", "#28a745", "#ff9800", "#dc3545", "#38b6ff"


def _caixa(master, texto, variavel, comando, quebrar, px, cor="#ffffff", negrito=False):
    c = tk.Checkbutton(
        master, text=texto, variable=variavel, command=comando, bg="#121212", fg=cor, selectcolor="#1a1a1a",
        activebackground="#121212", activeforeground="#ffffff", justify="left", anchor="w", bd=0,
        font=(tema.FONTE, 10, "bold") if negrito else (tema.FONTE, 10))
    return quebrar(c, margem=px(34))


class PainelAMD(tk.Frame):
    AUTOMATICO = "Automático (recomendado)"

    def __init__(self, master, painel_cls, combo_cls, botao, titulo_card, px, duas_colunas, quebrar):
        super().__init__(master, bg="#000000")
        self._aviso = None       # texto vindo da vigilância (outra thread)
        self._leitura = None     # (dados, gpu) ou texto de erro
        self._dados = None
        self._base = None        # consumo contínuo padrão usado na lista
        self.controle = amd.Controle(ao_mudar=lambda texto: setattr(self, "_aviso", texto))
        self._ocupado = False
        self._fechar = threading.Event()
        self._visivel = False
        rotulo = {"font": (tema.FONTE, 10, "bold"), "fg": "#ffffff", "bg": "#121212"}

        esq, dir_ = painel_cls(self, raio=14, padding=20), painel_cls(self, raio=14, padding=20)
        duas_colunas(self, esq, dir_)
        e, d = esq.conteudo, dir_.conteudo

        titulo_card(e, "Ajuste do notebook", "Vale só enquanto o Roda Liso estiver aberto e o notebook na tomada.")
        tk.Label(e, text="Consumo contínuo do processador", **rotulo).pack(anchor="w", pady=(0, px(6)))
        self.combo_watts = combo_cls(e, [], fonte=(tema.FONTE, 10))
        self.combo_watts.pack(fill="x", pady=(0, px(14)))
        tk.Label(e, text="Clock da placa de vídeo integrada", **rotulo).pack(anchor="w", pady=(0, px(6)))
        self.combo_clock = combo_cls(e, [self.AUTOMATICO], fonte=(tema.FONTE, 10))
        self.combo_clock.set(self.AUTOMATICO)
        self.combo_clock.pack(fill="x", pady=(0, px(10)))
        self.lbl_detectado = tk.Label(e, text="", font=(tema.FONTE, 9), fg=_AZUL, bg="#121212", justify="left", anchor="w")
        quebrar(self.lbl_detectado).pack(fill="x", pady=(0, px(12)))
        botoes = tk.Frame(e, bg="#121212")
        botoes.pack(fill="x")
        for i in (0, 1):
            botoes.grid_columnconfigure(i, weight=1, uniform="amd")
        self.btn_ativar = botao(botoes, "ATIVAR", self.ativar, state="disabled")
        self.btn_ativar.grid(row=0, column=0, sticky="ew", padx=(0, 5))
        self.btn_desligar = botao(botoes, "DESLIGAR", self.desligar, cor="#4b5563", state="disabled")
        self.btn_desligar.grid(row=0, column=1, sticky="ew", padx=(5, 0))
        self.btn_pawnio = botao(e, "ABRIR O SITE DO PAWNIO", lambda: webbrowser.open("https://pawnio.eu/"),
                                cor="#4b5563")
        self.lbl_status = tk.Label(e, text="Verificando o processador...", font=(tema.FONTE, 10), fg=_CINZA,
                                   bg="#121212", justify="left", anchor="w")
        quebrar(self.lbl_status).pack(fill="x", pady=(px(14), 0))

        titulo_card(d, "Leitura agora", "Direto do processador, atualizada a cada 2 segundos.")
        self._campos = {}
        for nome in ("Temperatura", "Consumo", "Limite contínuo", "Limite de pico", "Clock da GPU"):
            linha = tk.Frame(d, bg="#121212")
            linha.pack(fill="x", pady=px(4))
            tk.Label(linha, text=nome, font=(tema.FONTE, 10), fg=_CINZA, bg="#121212").pack(side="left")
            self._campos[nome] = tk.Label(linha, text="–", font=(tema.FONTE, 12, "bold"), fg="#ffffff", bg="#121212")
            self._campos[nome].pack(side="right")
        quebrar(tk.Label(
            d, font=(tema.FONTE, 9), fg=_CINZA, bg="#121212", justify="left", anchor="w",
            text=(f"Proteções: no máximo {amd.AUMENTO_MAXIMO:.0%} a mais de consumo e {amd.AUMENTO_CLOCK:.0%} a mais de "
                  f"clock. Enquanto ativo, o processador se segura em {amd.LIMITE_TERMICO} °C; se mesmo assim chegar a "
                  f"{amd.TEMPERATURA_MAXIMA:.0f} °C, o Roda Liso retira tudo sozinho. Também retira se o notebook sair da "
                  "tomada, se a leitura falhar ou se o programa fechar. Nada fica gravado no processador: reiniciar o PC "
                  "sempre volta ao padrão."))).pack(fill="x", pady=(px(16), px(10)))
        quebrar(tk.Label(
            d, font=(tema.FONTE, 9), fg=_LARANJA, bg="#121212", justify="left", anchor="w",
            text=("Atenção: mais consumo e clock geram mais calor e ruído, podem travar o jogo ou o PC e podem afetar a "
                  "garantia. Cada fabricante grava um teto de consumo na BIOS. O Roda Liso vai até ele e mostra o valor que "
                  "foi aceito de verdade; acima dele o processador ignora o pedido."))
                ).pack(fill="x")

        self.bind("<Map>", lambda ev: setattr(self, "_visivel", True))
        self.bind("<Unmap>", lambda ev: setattr(self, "_visivel", False))
        self.bind("<Destroy>", lambda ev: self._fechar.set() if ev.widget is self else None)
        threading.Thread(target=self._ler_sempre, daemon=True).start()
        self._atualizar()

    # ----- leitura em segundo plano -----
    def _ler_sempre(self):
        try:
            amd.recuperar()  # o programa caiu com o ajuste ligado? devolve agora
        except (amd.ErroAMD, OSError):
            pass
        cpu = None
        while True:
            if self._visivel and not self._ocupado:
                try:
                    if self.controle.ativo:
                        self._leitura = (self.controle.ultima, amd.ler_igpu())
                    else:
                        situacao, texto = amd.verificar()
                        if situacao != "ok":
                            self._leitura = (situacao, texto)
                        else:
                            if self._dados is None:
                                self._dados = self.controle.preparar()
                            cpu = cpu or amd.Processador()
                            self._leitura = (cpu.ler(), amd.ler_igpu())
                except (amd.ErroAMD, OSError) as erro:
                    self._leitura = ("erro", str(erro))
                    if cpu:
                        cpu.fechar()
                    cpu = None
            if self._fechar.wait(2):
                break
        if cpu:
            cpu.fechar()

    def _atualizar(self):
        leitura, self._leitura = self._leitura, None
        if self._aviso:
            self._status(self._aviso, _LARANJA)
            self._aviso = None
        if leitura and isinstance(leitura[0], str):
            self._status(leitura[1], _LARANJA)
            if leitura[0] == "pawnio" and not self.btn_pawnio.winfo_manager():
                self.btn_pawnio.pack(fill="x", pady=(10, 0), before=self.lbl_status)
            elif leitura[0] != "pawnio":
                self.btn_pawnio.pack_forget()
        elif leitura and leitura[0]:
            self._mostrar(*leitura)
        if not self._ocupado:
            pronto = bool(self._dados)
            self.btn_ativar.config(state="normal" if pronto and not self.controle.ativo else "disabled")
            self.btn_desligar.config(state="normal" if self.controle.ativo else "disabled")
        self.after(400, self._atualizar)

    def _mostrar(self, d, gpu):
        t = d["temperatura"]
        self._campos["Temperatura"].config(
            text=f"{t:.0f} °C", fg=_VERMELHO if t >= amd.TEMPERATURA_MAXIMA else _LARANJA if t >= 80 else _VERDE)
        self._campos["Consumo"].config(text=f"{d['consumo']:.0f} W")
        self._campos["Limite contínuo"].config(text=f"{d['slow']:.0f} W")
        self._campos["Limite de pico"].config(text=f"{d['fast']:.0f} W")
        self._campos["Clock da GPU"].config(text=f"{gpu[1]} MHz" if gpu else "–")
        # o notebook muda o padrão sozinho (Fn+Q, modo automático): a lista acompanha
        if self._dados and not self.controle.ativo and not self._ocupado and round(d["slow"]) != self._base:
            self._preencher(d["slow"])

    def _preencher(self, padrao):
        primeira, quer_maximo = self._base is None, self.combo_watts.get().startswith("Máximo")
        base = self._base = round(padrao)
        teto, visto = amd.teto_watts(padrao, amd.processador()[0]), amd.ler_teto_visto()
        ate = min(teto, int(visto["slow"])) if visto else teto
        self._watts = {f"{base} W (padrão do notebook agora)": base,
                       f"Máximo que o notebook aceitar (até {teto} W)": 999}
        self._watts.update({f"{w} W (+{(w / base - 1) * 100:.0f}%)": w for w in range(base + 1, ate + 1)})
        self.combo_watts.configurar_valores(self._watts)
        self.combo_watts.current(1 if quer_maximo else 0)
        self._mostrar_detectado()
        if not primeira:
            return
        self._clocks = {self.AUTOMATICO: None}
        if self._dados["gpu"]:
            fabrica = self._dados["gpu"][2]
            self._clocks[f"{fabrica} MHz fixo (máximo de fábrica)"] = fabrica
            teto = self._dados["teto_clock"]
            passos = [c for c in range((fabrica // 50 + 1) * 50, teto, 50) if c - fabrica >= 5 and teto - c >= 5] + [teto]
            self._clocks.update({f"{c} MHz (+{(c / fabrica - 1) * 100:.0f}%)": c for c in passos})
        self.combo_clock.configurar_valores(self._clocks)
        if not self.combo_clock.get():
            self.combo_clock.set(self.AUTOMATICO)
        self._status("Pronto. Escolha o consumo, o clock ou os dois e clique em ATIVAR.", _CINZA)

    def _mostrar_detectado(self):
        gpu, visto = self._dados["gpu"], amd.ler_teto_visto()
        texto = f"Detectado: {amd.processador()[0]}."
        if gpu:
            texto += f" Placa integrada: {gpu[2]} MHz de fábrica, até {self._dados['teto_clock']} MHz aqui."
        texto += (f" Teto de consumo do fabricante: {visto['slow']:.0f} W contínuos e {visto['fast']:.0f} W de pico."
                  if visto else " O teto de consumo do fabricante é descoberto na primeira ativação.")
        self.lbl_detectado.config(text=texto)

    def _status(self, texto, cor):
        self.lbl_status.config(text=texto, fg=cor)

    # ----- ações -----
    def ativar(self):
        watts, clock = self._watts.get(self.combo_watts.get()), self._clocks.get(self.combo_clock.get())
        if watts is None:
            return
        texto = ("Você vai mudar limites de energia do processador por sua conta.\n\n"
                 "• O notebook vai esquentar e fazer mais barulho. Use em superfície firme, com as saídas de ar livres.\n"
                 f"• O Roda Liso retira os ajustes ao chegar a {amd.TEMPERATURA_MAXIMA:.0f} °C.\n"
                 "• O modo de energia do Windows fica em \"Melhor desempenho\" enquanto o ajuste de consumo estiver ligado.\n"
                 "• Isso pode afetar a garantia do fabricante.")
        if clock:
            texto += ("\n\nSobre o clock da placa de vídeo: se a tela travar, segure o botão de ligar por 10 segundos e "
                      "ligue de novo; nada fica gravado. Ao desligar, o clock volta ao máximo de fábrica, mas o modo "
                      "automático só retorna ao REINICIAR o PC.")
        if not messagebox.askyesno("Ativar ajustes", texto + "\n\nAtivar agora?", icon="warning"):
            return
        self._rodar(lambda: self.controle.ativar(watts, clock), self._ativou)

    def _ativou(self):
        c, texto = self.controle, "Ativo. Vigiando a temperatura a cada segundo."
        if c.ultima and c.padrao and not c.consumo_recusado and amd.ganhou(c.ultima, c.padrao):
            if any(c.ultima[n] > c.padrao[n] + 0.5 for n in amd.PRINCIPAIS):
                texto += (f" Consumo: de {c.padrao['slow']:.0f} para {c.ultima['slow']:.0f} W contínuos e de "
                          f"{c.padrao['fast']:.0f} para {c.ultima['fast']:.0f} W de pico.")
                if c.consumo_limitado:
                    texto += " É o teto do fabricante para este notebook."
            else:
                texto += (f" O notebook já estava no teto do fabricante ({c.ultima['slow']:.0f} W contínuos e "
                          f"{c.ultima['fast']:.0f} W de pico): o ajuste só deixa o pico durar mais, e o ganho é pequeno.")
        elif c.consumo_recusado:
            texto += " O clock foi aplicado; o consumo já estava no teto do fabricante e continua no padrão."
        if c.consumo_limitado:  # teto descoberto: a lista deixa de oferecer o que o processador ignora
            self.combo_watts.current(1)
            self._preencher(c.padrao["slow"])
        self._mostrar_detectado()
        self._status(texto, _LARANJA if c.consumo_recusado else _VERDE)

    def desligar(self):
        self._rodar(self.controle.desativar, lambda: None)

    def _rodar(self, tarefa, depois):
        if self._ocupado:
            return
        self._ocupado = True
        self.btn_ativar.config(state="disabled")
        self.btn_desligar.config(state="disabled")
        self._status("Conversando com o processador... pode levar até 20 segundos.", _CINZA)
        resultado = {}

        def alvo():
            try:
                tarefa()
            except Exception as erro:
                resultado["erro"] = str(erro)

        t = threading.Thread(target=alvo, daemon=True)
        t.start()

        def acompanhar():
            if t.is_alive():
                self.after(100, acompanhar)
                return
            self._ocupado = False
            if "erro" in resultado:
                self._status(resultado["erro"], _VERMELHO)
            else:
                depois()

        acompanhar()


class PainelSegundoPlano(tk.Frame):
    def __init__(self, master, painel_cls, titulo_card, px, duas_colunas, quebrar):
        super().__init__(master, bg="#000000")
        self._novos = []  # mensagens vindas da vigia (outra thread)
        self.vigia = sp.Vigia(ao_fechar=self._novos.append)
        pref = sp.carregar()
        esq, dir_ = painel_cls(self, raio=14, padding=20), painel_cls(self, raio=14, padding=20)
        duas_colunas(self, esq, dir_)
        e, d = esq.conteudo, dir_.conteudo

        titulo_card(e, "Fechar o que ficou aberto", "Vem desligado. Você escolhe se quer usar e em quais apps.")
        self.var_ativo = tk.BooleanVar(value=pref["ativo"])
        _caixa(e, "Fechar estes apps quando eles continuarem abertos sem nenhuma janela", self.var_ativo, self._alternar,
               quebrar, px, cor=_AZUL, negrito=True).pack(fill="x", pady=(0, px(12)))
        self.vars = {}
        for exe, (nome, _, obs) in sp.APPS.items():
            v = self.vars[exe] = tk.BooleanVar(value=exe in pref["apps"])
            _caixa(e, nome + (f" ({obs})" if obs else ""), v, self._guardar, quebrar, px).pack(fill="x", pady=px(1))
        self.lbl_status = tk.Label(e, text="", font=(tema.FONTE, 10, "bold"), bg="#121212", justify="left", anchor="w")
        quebrar(self.lbl_status).pack(fill="x", pady=(px(12), 0))

        titulo_card(d, "Como funciona", "Navegadores como Chrome e Opera GX podem seguir na memória depois de fechados.")
        quebrar(tk.Label(
            d, font=(tema.FONTE, 10), fg=_CINZA, bg="#121212", justify="left", anchor="w",
            text=(f"1. Você fecha a janela do app.\n\n2. Se ele continuar na memória por {sp.ESPERA_S} segundos sem nenhuma "
                  "janela, o Roda Liso o encerra.\n\n3. Para usar de novo, é só abrir o app normalmente.\n\n"
                  "Janela minimizada conta como aberta. Um app que esteja baixando algo não é fechado. Só os apps "
                  "marcados nesta lista são tocados: Windows, drivers, antivírus, Steam e jogos ficam sempre de fora."))
                ).pack(fill="x")
        tk.Label(d, text="Fechados nesta sessão", font=(tema.FONTE, 10, "bold"), fg="#ffffff", bg="#121212",
                 anchor="w").pack(fill="x", pady=(px(16), px(6)))
        self.lbl_historico = tk.Label(d, text="Nenhum ainda.", font=(tema.FONTE, 9), fg=_CINZA, bg="#121212",
                                      justify="left", anchor="nw")
        quebrar(self.lbl_historico).pack(fill="both", expand=True)
        self._historico = []
        self._aplicar()
        self._receber()

    def _escolhidos(self):
        return [exe for exe, v in self.vars.items() if v.get()]

    def _alternar(self):
        if self.var_ativo.get() and not messagebox.askyesno(
                "Fechar apps em segundo plano",
                "O Roda Liso vai encerrar sozinho os apps marcados quando eles ficarem abertos sem nenhuma janela.\n\n"
                "Você para de receber notificações deles até abrir de novo. Dá para desligar aqui a qualquer momento."
                "\n\nAtivar?"):
            self.var_ativo.set(False)
        self._guardar()

    def _guardar(self):
        try:
            sp.salvar(self.var_ativo.get(), self._escolhidos())
        except OSError as erro:
            self.var_ativo.set(False)
            self.vigia.desligar()
            self.lbl_status.config(text=f"Não consegui guardar a preferência: {erro}", fg=_VERMELHO)
            return
        self._aplicar()

    def _aplicar(self):
        apps = self._escolhidos()
        if self.var_ativo.get() and apps:
            self.vigia.ligar(apps)
            self.lbl_status.config(text="Ligado enquanto o Roda Liso estiver aberto.", fg=_VERDE)
        else:
            self.vigia.desligar()
            self.lbl_status.config(text="Marque pelo menos um app." if self.var_ativo.get() else "Desligado.",
                                   fg=_LARANJA if self.var_ativo.get() else _CINZA)

    def _receber(self):
        if self._novos:
            while self._novos:
                self._historico.insert(0, self._novos.pop(0))
            self.lbl_historico.config(text="\n".join(self._historico[:8]))
        self.after(1000, self._receber)


class SeletorIA(tk.Frame):
    """Quem escreve a explicação das sugestões do agente."""
    OPCOES = {"Sem IA: texto das regras (mais leve)": ia.REGRAS,
              "IA na nuvem: leve, usa internet": ia.NUVEM,
              "IA local: sem internet, usa mais RAM": ia.LOCAL}
    EXPLICACAO = {
        ia.REGRAS: "Não usa memória extra nem internet. O agente funciona igual: só o texto é mais simples.",
        ia.NUVEM: "Quase não usa memória do PC. Precisa de internet e da sua chave gratuita da Groq. Envia só o nome do "
                  "jogo, o FPS, o uso da placa de vídeo e o nível sugerido.",
        ia.LOCAL: "Funciona sem internet e nada sai do PC, mas consome mais memória RAM: cerca de 0,8 GB por uns 3 "
                  "segundos a cada sugestão. Em PC com 8 GB ou menos, prefira a nuvem. Se faltar RAM livre, o agente usa "
                  "o texto das regras."}

    TITULO = "Quem escreve as explicações"
    PADRAO = ia.REGRAS    # para onde volta se a chave for apagada
    SEM_ESCOLHA = ""
    SEM_LOCAL = "A IA local não acompanha esta cópia do programa. Escolha a nuvem ou o texto das regras."
    TEXTO_NUVEM = (
        "A cada sugestão, o Roda Liso vai enviar pela internet à Groq (empresa dos Estados Unidos) o nome do jogo, o "
        "FPS, a meta, o uso da placa de vídeo e o nível sugerido. Nenhum arquivo ou dado pessoal é enviado.\n\n"
        "Usar a IA na nuvem?")

    def __init__(self, master, combo_cls, botao, px, quebrar, ao_mudar=None):
        super().__init__(master, bg="#121212")
        self._botao, self._px, self._ao_mudar = botao, px, ao_mudar
        tk.Label(self, text=self.TITULO, font=(tema.FONTE, 10, "bold"), fg="#ffffff",
                 bg="#121212").pack(anchor="w", pady=(0, px(6)))
        self.combo = combo_cls(self, list(self.OPCOES), fonte=(tema.FONTE, 10), altura=42)
        self.combo.pack(fill="x", pady=(0, px(6)))
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self._escolher())
        self.lbl = tk.Label(self, text="", font=(tema.FONTE, 9), fg=_CINZA, bg="#121212", justify="left", anchor="w")
        quebrar(self.lbl).pack(fill="x")
        self.btn_chave = botao(self, "CHAVE DA GROQ", self.pedir_chave, cor="#4b5563")
        self._mostrar()

    def _ler(self):
        return ia.modo()

    def _gravar(self, m):
        ia.definir_modo(m)

    def _mostrar(self, aviso="", cor=_LARANJA):
        m = self._ler()
        self.combo.set(next((n for n, v in self.OPCOES.items() if v == m), ""))
        self.lbl.config(text=aviso or self.EXPLICACAO.get(m, self.SEM_ESCOLHA), fg=cor if aviso else _CINZA)
        if m == ia.NUVEM:
            self.btn_chave.pack(fill="x", pady=(self._px(8), 0))
        else:
            self.btn_chave.pack_forget()
        if self._ao_mudar:
            self._ao_mudar()

    def _definir(self, m):
        try:
            self._gravar(m)
        except OSError as erro:
            self._mostrar(f"Não consegui guardar a escolha: {erro}", _VERMELHO)
            return
        self._mostrar()

    def _escolher(self):
        m = self.OPCOES[self.combo.get()]
        if m == self._ler():
            return
        if m == ia.LOCAL and not ia_local.instalada():
            self._mostrar(self.SEM_LOCAL)
        elif m == ia.NUVEM and not ia_nuvem.chave():
            self._mostrar()
            self.pedir_chave()
        elif m == ia.NUVEM and not self._concorda():
            self._mostrar()
        else:
            self._definir(m)

    def _concorda(self):
        return messagebox.askyesno("IA na nuvem", self.TEXTO_NUVEM)

    def pedir_chave(self):
        px = self._px
        j = tk.Toplevel(self, bg="#121212")
        j.title("Chave da Groq")
        j.resizable(False, False)
        j.transient(self.winfo_toplevel())
        corpo = tk.Frame(j, bg="#121212")
        corpo.pack(padx=px(24), pady=px(20))
        tk.Label(corpo, text="Sua chave gratuita da Groq", font=(tema.FONTE, 13, "bold"), fg="#ffffff",
                 bg="#121212").pack(anchor="w")
        tk.Label(corpo, text="Crie a chave no site, copie e cole aqui. Ela fica só neste PC, cifrada pelo Windows para a sua "
                             "conta. Nunca compartilhe essa chave.", font=(tema.FONTE, 9), fg=_CINZA, bg="#121212",
                 wraplength=px(420), justify="left").pack(anchor="w", pady=(px(6), px(12)))
        campo = tk.Entry(corpo, show="•", font=(tema.FONTE, 11), bg="#1a1a1a", fg="#ffffff", insertbackground="#ffffff",
                         relief="flat", width=46)
        campo.pack(fill="x", ipady=px(6))
        estado = tk.Label(corpo, text="Já existe uma chave guardada." if ia_nuvem.chave() else "", font=(tema.FONTE, 9),
                          fg=_CINZA, bg="#121212", wraplength=px(420), justify="left")
        estado.pack(anchor="w", pady=px(8))
        linha = tk.Frame(corpo, bg="#121212")
        linha.pack(fill="x")

        def importar():
            caminho = filedialog.askopenfilename(parent=j, title="Arquivo com a chave (api.env)",
                                                 filetypes=[("Chave", "*.env *.txt"), ("Todos", "*.*")])
            if not caminho:
                return
            try:
                with open(caminho, "r", encoding="utf-8-sig", errors="replace") as f:
                    achada = ia_nuvem.extrair_chave(f.read(4096))
            except OSError:
                achada = ""
            campo.delete(0, "end")
            campo.insert(0, achada)
            estado.config(text="Chave encontrada. Clique em SALVAR." if achada else "Não achei uma chave nesse arquivo.",
                          fg=_VERDE if achada else _LARANJA)

        def salvar():
            k = ia_nuvem.extrair_chave(campo.get())
            if not k:
                estado.config(text="A chave da Groq começa com gsk_. Confira se copiou inteira.", fg=_LARANJA)
                return
            if not self._concorda():
                return
            btn.config(state="disabled")
            estado.config(text="Testando a chave...", fg=_CINZA)
            fim = []

            def testar():
                try:
                    ia_nuvem.testar(k)
                    fim.append("")
                except Exception as erro:
                    fim.append(str(erro))

            threading.Thread(target=testar, daemon=True).start()

            def acompanhar():
                if not j.winfo_exists():
                    return
                if not fim:
                    j.after(100, acompanhar)
                    return
                btn.config(state="normal")
                erro = fim[0]
                if not erro:
                    try:
                        ia_nuvem.guardar_chave(k)
                    except OSError as e:
                        erro = f"Não consegui guardar a chave: {e}"
                if erro:
                    estado.config(text=erro, fg=_VERMELHO)
                    return
                j.destroy()
                self._definir(ia.NUVEM)

            acompanhar()

        def apagar():
            ia_nuvem.guardar_chave("")
            if self._ler() == ia.NUVEM:
                self._definir(self.PADRAO)
            j.destroy()

        btn = self._botao(linha, "SALVAR", salvar)
        btn.pack(side="left")
        self._botao(linha, "CRIAR NO SITE", lambda: webbrowser.open(ia_nuvem.URL_CHAVES), cor="#4b5563").pack(
            side="left", padx=px(8))
        self._botao(linha, "ABRIR ARQUIVO", importar, cor="#4b5563").pack(side="left")
        self._botao(linha, "APAGAR CHAVE", apagar, cor="#4b5563").pack(side="left", padx=(px(8), 0))
        campo.focus_set()
        j.bind("<Return>", lambda _e: salvar())
        j.bind("<Escape>", lambda _e: j.destroy())
        self._janela_chave = j


class SeletorAssistente(SeletorIA):
    """Qual IA responde no assistente da aba Tutoriais (a escolha é separada da do agente)."""
    TITULO = "Qual IA responde"
    OPCOES = {"IA na nuvem: leve, usa internet": ia.NUVEM,
              "IA local: sem internet, usa mais RAM": ia.LOCAL}
    PADRAO = ""
    SEM_ESCOLHA = ("Escolha uma opção para o assistente responder. Enquanto você não escolher, nada é enviado pela "
                   "internet nem carregado na memória.")
    EXPLICACAO = {
        ia.NUVEM: "Quase não usa memória do PC. Precisa de internet e da sua chave gratuita da Groq (a mesma do agente). "
                  "Cada pergunta que você digitar vai para a Groq.",
        ia.LOCAL: "Funciona sem internet e a pergunta não sai do PC, mas consome mais memória RAM (cerca de 0,8 GB) "
                  "enquanto responde e pode levar alguns segundos. Em PC com 8 GB ou menos, prefira a nuvem."}
    SEM_LOCAL = "A IA local não acompanha esta cópia do programa. Escolha a nuvem."
    TEXTO_NUVEM = (
        "A cada pergunta, o Roda Liso vai enviar pela internet à Groq (empresa dos Estados Unidos) o texto que você "
        "digitar e alguns trechos do manual do programa. Não escreva senhas nem dados pessoais. A conversa não é "
        "gravada neste PC.\n\nUsar a IA na nuvem?")

    def _ler(self):
        return assistente.modo()

    def _gravar(self, m):
        assistente.definir_modo(m)


class PainelAssistente(tk.Frame):
    """Conversa com o assistente: o histórico só existe na memória e some ao fechar o programa."""
    SUGESTOES = ("Como ligo o gerador de quadros?", "FSR 1 ou NIS: qual escolher?", "Como crio um perfil de jogo?",
                 "Meu jogo está com pouco FPS. O que faço?")

    def __init__(self, master, painel_cls, combo_cls, botao, titulo_card, px, quebrar):
        super().__init__(master, bg="#000000")
        self._px, self._botao = px, botao
        self._historico = []      # [("voce"|"assistente", texto)]
        self._espera = None       # lista que recebe a resposta da thread
        self.lbl_aviso = None     # criado no fim; o seletor já chama _atualizar_aviso ao nascer
        card = painel_cls(self, raio=14, padding=20)
        card.pack(fill="x")
        col = card.conteudo
        titulo_card(col, "Assistente de dúvidas", "Pergunte sobre o Roda Liso ou sobre como melhorar o FPS. "
                                                  "Ele só explica: não altera nada no seu PC.")
        self.seletor = SeletorAssistente(col, combo_cls, botao, px, quebrar, ao_mudar=self._atualizar_aviso)
        self.seletor.pack(fill="x", pady=(0, px(12)))

        moldura = tk.Frame(col, bg="#1a1a1a")
        moldura.pack(fill="x")
        self.texto = tk.Text(moldura, height=11, wrap="word", font=(tema.FONTE, 10), bg="#1a1a1a", fg="#e0e0e0",
                             relief="flat", bd=0, padx=px(12), pady=px(10), selectbackground="#2f81f7", state="disabled")
        barra = tk.Scrollbar(moldura, command=self.texto.yview)
        self.texto.config(yscrollcommand=barra.set)
        barra.pack(side="right", fill="y")
        self.texto.pack(side="left", fill="both", expand=True)
        self.texto.tag_config("voce", foreground="#38b6ff", font=(tema.FONTE, 10, "bold"), spacing1=px(8))
        self.texto.tag_config("ia", foreground="#e0e0e0", lmargin1=px(10), lmargin2=px(10))
        self.texto.tag_config("aviso", foreground=_LARANJA, lmargin1=px(10), lmargin2=px(10))
        self.texto.tag_config("suave", foreground=_CINZA)
        self._escrever("Olá! Escolha a IA acima e faça sua pergunta, ou clique em uma sugestão.", "suave")

        linha_sug = tk.Frame(col, bg="#121212")
        linha_sug.pack(fill="x", pady=(px(10), px(6)))
        for i, s in enumerate(self.SUGESTOES):
            botao(linha_sug, s, lambda s=s: self.enviar(s), cor="#4b5563").grid(
                row=i // 2, column=i % 2, sticky="ew", padx=(0 if i % 2 == 0 else px(6), 0), pady=(0, px(6)))
        for c in (0, 1):
            linha_sug.grid_columnconfigure(c, weight=1, uniform="sugestoes")

        linha = tk.Frame(col, bg="#121212")
        linha.pack(fill="x", pady=(px(4), px(6)))
        self.campo = tk.Entry(linha, font=(tema.FONTE, 11), bg="#1a1a1a", fg="#ffffff", insertbackground="#ffffff",
                              relief="flat")
        self.campo.pack(side="left", fill="x", expand=True, ipady=px(8))
        self.campo.bind("<Return>", lambda _e: self.enviar())
        self.btn_enviar = botao(linha, "ENVIAR", self.enviar)
        self.btn_enviar.pack(side="left", padx=(px(8), 0))
        botao(linha, "LIMPAR", self.limpar, cor="#4b5563").pack(side="left", padx=(px(8), 0))
        self.lbl_aviso = tk.Label(col, font=(tema.FONTE, 9), fg=_CINZA, bg="#121212", anchor="w", justify="left")
        quebrar(self.lbl_aviso).pack(fill="x")
        self._atualizar_aviso()

    def _atualizar_aviso(self):
        if self.lbl_aviso is None:
            return
        m = assistente.modo()
        self.lbl_aviso.config(text={
            ia.NUVEM: "Sua pergunta é enviada à Groq pela internet. Não escreva senhas nem dados pessoais. A conversa não "
                      "é gravada neste PC.",
            ia.LOCAL: "A pergunta fica no seu PC. A conversa não é gravada e some ao fechar o programa."}.get(m, ""))

    def _escrever(self, texto, estilo):
        self.texto.config(state="normal")
        self.texto.insert("end", texto + "\n", estilo)
        self.texto.config(state="disabled")
        self.texto.see("end")

    def limpar(self):
        if self._espera is not None:
            return  # há uma resposta a caminho
        self._historico.clear()
        self.texto.config(state="normal")
        self.texto.delete("1.0", "end")
        self.texto.config(state="disabled")
        self._escrever("Conversa apagada. Pode perguntar de novo.", "suave")

    def enviar(self, pergunta=None):
        if self._espera is not None:
            return
        pergunta = " ".join((pergunta if pergunta is not None else self.campo.get()).split())[:assistente.MAX_PERGUNTA]
        if not pergunta:
            return
        escolha = assistente.modo()
        if not escolha:
            self._escrever("Escolha acima qual IA vai responder: na nuvem ou local.", "aviso")
            return
        self.campo.delete(0, "end")
        self._escrever("Você: " + pergunta, "voce")
        self._escrever("Pensando...", "suave")
        espera = self._espera = []
        historico = list(self._historico)

        def trabalho():
            try:
                espera.append((True, assistente.perguntar(pergunta, historico, escolha)))
            except assistente.ErroAssistente as e:
                espera.append((False, str(e)))
            except Exception as e:  # a conversa nunca pode derrubar o programa
                espera.append((False, f"Não consegui responder ({type(e).__name__})."))

        threading.Thread(target=trabalho, daemon=True, name="assistente").start()
        self.btn_enviar.config(state="disabled")
        self._acompanhar(pergunta)

    def _acompanhar(self, pergunta):
        if not self.winfo_exists():
            return
        if not self._espera:
            self.after(150, self._acompanhar, pergunta)
            return
        ok, texto = self._espera[0]
        self._espera = None
        self.texto.config(state="normal")
        self.texto.delete("end-2l", "end-1c")   # apaga "Pensando..."
        self.texto.config(state="disabled")
        if ok:
            self._historico += [("voce", pergunta), ("assistente", texto)]
            self._historico = self._historico[-2 * assistente.MENSAGENS_DE_HISTORICO:]
            self._escrever(texto, "ia")
            self._escrever(ia.ASSINATURA[assistente.modo()] if assistente.modo() in ia.ASSINATURA else "", "suave")
        else:
            self._escrever(texto, "aviso")
        self.btn_enviar.config(state="normal")
