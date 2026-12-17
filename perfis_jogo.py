"""Roda Liso - Perfis de jogo do Gerador de Quadros: as opções de um jogo, guardadas com o nome do processo dele.

Quando o programa está aberto e o jogo do perfil começa, o Gerador de Quadros pergunta se pode aplicar o perfil.
Aqui ficam só a validação, o arquivo e a janelinha de cadastro; quem usa é gerador_quadros.py.
"""
import json
import re
import tkinter as tk

import tema
from caminhos import dado, gravar_atomico

_ARQUIVO = "rodaliso_perfis.json"
MAX_PERFIS = 50
MAX_NOME = 40
_EXE = re.compile(r"[a-z0-9][a-z0-9 ._()+\-]{0,58}\.exe")
_IGNORAR = {"explorer.exe", "rodaliso.exe", "python.exe", "pythonw.exe"}   # o próprio programa e o Windows
CAMPOS_LISTA = ("mult", "modo", "nitidez", "filtro")


def exe_valido(texto) -> str:
    """Nome do processo em minúsculas, ou '' se não servir. Aceita um caminho inteiro e fica só com o nome do arquivo."""
    nome = str(texto or "").strip().strip('"').replace("/", "\\").rsplit("\\", 1)[-1].strip().lower()
    return nome if _EXE.fullmatch(nome) and nome not in _IGNORAR else ""


def limpar(bruto, validos: dict, limite_ok) -> dict:
    """Perfil confiável a partir de um dicionário qualquer, ou {} se estiver estragado.
    validos: {campo: opções permitidas}; limite_ok(valor) diz se o limite de FPS serve."""
    try:
        nome = " ".join(str(bruto["nome"]).split())[:MAX_NOME]
        exe = exe_valido(bruto["exe"])
        perfil = {"nome": nome, "exe": exe}
        for campo in CAMPOS_LISTA:
            if bruto[campo] not in validos[campo]:
                return {}
            perfil[campo] = bruto[campo]
        limite = bruto["limite"]
        if isinstance(limite, bool) or not isinstance(limite, int) or not limite_ok(limite):
            return {}
        perfil["limite"] = limite
        for campo in ("tela_cheia", "contador", "avisar"):
            perfil[campo] = bruto.get(campo, True) is not False
    except (KeyError, TypeError, AttributeError):
        return {}
    return perfil if nome and exe else {}


def carregar(validos: dict, limite_ok) -> list:
    """Perfis guardados. Arquivo ausente ou estragado dá lista vazia; perfil estragado é ignorado."""
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            brutos = json.load(f)["perfis"]
        lista = [limpar(b, validos, limite_ok) for b in brutos[:MAX_PERFIS]]
    except (OSError, ValueError, KeyError, TypeError):
        return []
    return [p for p in lista if p]


def guardar(perfis: list):
    gravar_atomico(dado(_ARQUIVO), json.dumps({"perfis": perfis}, ensure_ascii=False, indent=1).encode())


def com_nome(perfis: list, nome: str):
    chave = nome.casefold()
    return next((p for p in perfis if p["nome"].casefold() == chave), None)


def com_exe(perfis: list, exe: str):
    return next((p for p in perfis if p["exe"] == exe), None)


def salvar(perfis: list, novo: dict) -> tuple:
    """(nova lista, erro). Mesmo nome substitui o perfil; o mesmo processo não pode estar em dois perfis."""
    dono = com_exe(perfis, novo["exe"])
    if dono and dono["nome"].casefold() != novo["nome"].casefold():
        return perfis, f"O perfil \"{dono['nome']}\" já usa o processo {novo['exe']}. Edite ou exclua esse perfil."
    existente = com_nome(perfis, novo["nome"])
    if existente is None and len(perfis) >= MAX_PERFIS:
        return perfis, f"O limite é de {MAX_PERFIS} perfis."
    resto = [p for p in perfis if p is not existente]
    return sorted(resto + [novo], key=lambda p: p["nome"].casefold()), ""


def excluir(perfis: list, nome: str) -> list:
    return [p for p in perfis if p["nome"].casefold() != nome.casefold()]


def resumo(p: dict) -> str:
    """Uma linha com o que o perfil faz, para mostrar ao usuário."""
    limite = {-1: "FPS travado no automático", 0: "FPS não travado"}.get(p["limite"], f"FPS travado em {p['limite']}")
    return (f"{p['mult']}, {p['modo']}, filtro {p['filtro']}, nitidez {p['nitidez']}"
            f"{', tela cheia' if p['tela_cheia'] else ''}. {limite}.")


def perguntar(master, px, nome: str, exe: str, avisar: bool, ocupados=()):
    """Janela de cadastro. Devolve {"nome", "exe", "avisar"} ou None se cancelar."""
    j = tk.Toplevel(master, bg="#121212")
    j.title("Perfil de jogo")
    j.resizable(False, False)
    j.transient(master.winfo_toplevel())
    corpo = tk.Frame(j, bg="#121212")
    corpo.pack(padx=px(26), pady=px(22))
    fonte, suave = (tema.FONTE, 10, "bold"), (tema.FONTE, 9)

    def campo(rotulo, valor, dica):
        tk.Label(corpo, text=rotulo, font=fonte, fg="#ffffff", bg="#121212").pack(anchor="w")
        e = tk.Entry(corpo, font=(tema.FONTE, 11), bg="#1a1a1a", fg="#ffffff", insertbackground="#ffffff",
                     relief="flat", width=44)
        e.insert(0, valor)
        e.pack(fill="x", ipady=px(6), pady=(px(4), px(2)))
        tk.Label(corpo, text=dica, font=suave, fg="#aaaaaa", bg="#121212", justify="left",
                 wraplength=px(420)).pack(anchor="w", pady=(0, px(12)))
        return e

    e_nome = campo("Nome do perfil", nome, "Como o perfil aparece na lista. Exemplo: Modern Warfare 3.")
    e_exe = campo("Processo do jogo (.exe)", exe,
                  "É o nome do programa do jogo no Windows, por exemplo iw5mp.exe. Dica: escolha a janela do jogo na "
                  "lista antes de criar o perfil e o nome já vem preenchido.")
    var = tk.BooleanVar(value=avisar)
    tk.Checkbutton(corpo, text=" Perguntar quando este jogo abrir", variable=var, font=fonte, bg="#121212", fg="#ffffff",
                   selectcolor="#1a1a1a", activebackground="#121212", activeforeground="#ffffff", bd=0,
                   anchor="w").pack(fill="x", pady=(0, px(8)))
    erro = tk.Label(corpo, text="", font=suave, fg="#ff9800", bg="#121212", justify="left", wraplength=px(420))
    erro.pack(anchor="w", pady=(0, px(8)))
    resposta = []

    def ok():
        n, x = " ".join(e_nome.get().split())[:MAX_NOME], exe_valido(e_exe.get())
        if not n:
            erro.config(text="Dê um nome ao perfil.")
        elif not x:
            erro.config(text="O processo precisa terminar em .exe (exemplo: iw5mp.exe).")
        elif x in ocupados:
            erro.config(text=f"Já existe outro perfil para {x}.")
        else:
            resposta.append({"nome": n, "exe": x, "avisar": var.get()})
            j.destroy()

    linha = tk.Frame(corpo, bg="#121212")
    linha.pack(fill="x")
    for texto, cmd, cor in (("SALVAR", ok, "#2f81f7"), ("CANCELAR", j.destroy, "#4b5563")):
        tk.Button(linha, text=texto, command=cmd, bg=cor, activebackground=cor, fg="white", activeforeground="white",
                  font=(tema.FONTE, 10, "bold"), relief="flat", bd=0, padx=px(16), pady=px(8), cursor="hand2").pack(
            side="left", padx=(0, px(8)))
    j.bind("<Return>", lambda _e: ok())
    j.bind("<Escape>", lambda _e: j.destroy())
    j.update_idletasks()
    dono = master.winfo_toplevel()
    j.geometry(f"+{dono.winfo_rootx() + max(0, (dono.winfo_width() - j.winfo_reqwidth()) // 2)}"
               f"+{dono.winfo_rooty() + max(0, (dono.winfo_height() - j.winfo_reqheight()) // 3)}")
    try:
        j.wait_visibility()
        j.grab_set()
    except tk.TclError:
        pass
    if j.winfo_exists():
        e_nome.focus_set()
        j.wait_window()
    return resposta[0] if resposta else None
