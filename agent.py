"""Roda Liso - Agente: escolhe o preset, explica, pede autorização e aplica.

Divisão de responsabilidades (é também o "guardrail" declarado à Steam):
  * a REGRA em escolher_nivel() decide o nível. É previsível, testada e funciona sem internet;
  * a IA (opcional: local ou na nuvem, o usuário escolhe) apenas reescreve em linguagem simples a explicação que as
    regras montaram. Ela não escolhe, não executa e não vê arquivos (ver ia.py, ia_local.py e ia_nuvem.py);
  * nada é alterado sem o usuário clicar em Sim.

Sem IA escolhida, sem internet ou com erro, aparece o texto das regras e o resto funciona igual.
"""
import os
from typing import Optional, TypedDict

import ia
import presets_motor
from confirmacao import abrir_janela_confirmacao, avisar
import automacao_jogos
from presets_jogos import JOGOS, NIVEIS
from tools import aplicar_preset_por_nivel, reabrir_jogo

_avisados_no_minimo = set()  # para não repetir o aviso do nível 1 a cada medição


class RodalisoState(TypedDict, total=False):
    telemetria: dict
    gap_desempenho: float
    nivel_atual: Optional[int]
    recomendacao: dict
    aprovado: Optional[bool]
    aplicado: bool
    status_final: str


def _agente_pausado() -> bool:
    """Mesma flag do botão PAUSAR do Roda Liso (RODALISO_MONITOR_ATIVO)."""
    return os.environ.get("RODALISO_MONITOR_ATIVO", "True").strip().lower() != "true"


# ======================================================================================
# Decisão
# ======================================================================================
def escolher_nivel(nivel_atual, gap: float):
    """Nível sugerido (1 a 6), sempre ABAIXO do atual. None = já está no mínimo.
    Quanto maior o déficit de FPS, mais níveis desce de uma vez."""
    atual = nivel_atual or 4  # arquivo não reconhecido: parte do meio da escala
    if atual <= 1:
        return None
    descer = 3 if gap >= 35 else 2 if gap >= 15 else 1
    return max(1, atual - descer)


def _limite_e_processador(t: dict) -> bool:
    gpu, cpu = t.get("gpu_usage"), t.get("cpu_usage")
    return gpu is not None and cpu is not None and gpu < 60 and cpu >= 85


def _explicacao_local(t: dict, atual, sugerido: int) -> str:
    texto = f"{NIVEIS[sugerido - 1]} alivia a placa de vídeo"
    texto += f" (o jogo parece estar no {NIVEIS[atual - 1].split(' - ')[0]})." if atual else "."
    if _limite_e_processador(t):
        texto += " O processador está no limite e a placa de vídeo tem folga: o ganho pode ser pequeno."
    return texto


def node_calcular_deficit(state: RodalisoState) -> dict:
    t = state["telemetria"]
    alvo = max(1.0, float(t.get("fps_alvo") or 30.0))
    gap = (alvo - float(t["fps_atual"])) / alvo * 100
    return {"gap_desempenho": max(0.0, gap), "nivel_atual": presets_motor.nivel_atual(t["jogo"])}


def node_sugerir_otimizacao(state: RodalisoState) -> dict:
    t, atual, gap = state["telemetria"], state["nivel_atual"], state["gap_desempenho"]
    jogo = t["jogo"]
    sugerido = escolher_nivel(atual, gap) if jogo in JOGOS else None
    if sugerido is None:
        return {"recomendacao": {"jogo": jogo, "nivel_preset": None, "mensagem": (
            f"{jogo} já está no nível mais leve e continua abaixo da meta.\n\nO que ainda pode ajudar: diminuir a "
            "resolução dentro do jogo ou travar o FPS em 30 e ligar o Gerador de Quadros.")}}
    local = _explicacao_local(t, atual, sugerido)
    contexto = f"{jogo} está com {t['fps_atual']:.0f} FPS e a meta é {t['fps_alvo']:.0f}. "
    if t.get("gpu_usage") is not None:
        contexto += f"A placa de vídeo está em {t['gpu_usage']:.0f}% de uso. "
    frase = ia.explicar(contexto + local)
    return {"recomendacao": {"jogo": jogo, "nivel_preset": NIVEIS[sugerido - 1],
                             "mensagem": frase or local}}


def node_notificar_windows(state: RodalisoState) -> dict:
    if _agente_pausado():  # pausou enquanto a IA pensava: não incomoda o jogador com a janela
        return {"aprovado": False, "status_final": "Agente pausado: sugestão descartada."}
    r = state["recomendacao"]
    if r["nivel_preset"] is None:
        if r["jogo"] not in _avisados_no_minimo:
            _avisados_no_minimo.add(r["jogo"])
            avisar(r["mensagem"])
        return {"aprovado": False, "status_final": f"{r['jogo']} já está no nível mais leve."}
    aprovado = abrir_janela_confirmacao(r["jogo"], r["nivel_preset"], state["gap_desempenho"], r["mensagem"])
    return {"aprovado": aprovado, "status_final": "" if aprovado else "Sugestão recusada: nada foi alterado."}


def _armar_filtro_de_imagem(jogo: str) -> str:
    """Se o usuário marcou o filtro de imagem na aba do agente, pede para ligá-lo quando o jogo abrir de novo.
    Quem liga é o Gerador de Quadros (automacao_jogos.py); aqui só fica o pedido."""
    if os.environ.get("USAR_FILTRO_IMAGEM", "False") != "True" or jogo not in JOGOS:
        return ""
    try:
        filtro = int(os.environ.get("FILTRO_IMAGEM", "1"))
        nitidez = float(os.environ.get("NITIDEZ_IMAGEM", "0.55"))
    except ValueError:
        return ""
    automacao_jogos.armar("agente", jogo, JOGOS[jogo]["processos"], filtro, nitidez,
                          os.environ.get("FILTRO_TELA_CHEIA", "False") == "True")
    return " O filtro de imagem liga quando o jogo abrir."


def node_executar_mudancas(state: RodalisoState) -> dict:
    if _agente_pausado():  # pausou com a janela aberta: não altera nada
        return {"aplicado": False, "status_final": "Agente pausado: nenhuma alteração foi feita."}
    r = state["recomendacao"]
    sucesso, mensagem, exe = aplicar_preset_por_nivel(r["jogo"], r["nivel_preset"])
    mensagem += _armar_filtro_de_imagem(r["jogo"])
    if exe:  # reabre mesmo se o preset falhou: foi o Roda Liso que fechou o jogo
        mensagem += " " + reabrir_jogo(r["jogo"], exe)
    return {"aplicado": sucesso, "status_final": mensagem}


def checar_autorizacao(state: RodalisoState) -> str:
    return "executar_mudancas" if state.get("aprovado") else "fim"


# ======================================================================================
# Grafo
# ======================================================================================
def _montar_grafo():
    from langgraph.graph import END, StateGraph
    b = StateGraph(RodalisoState)
    b.add_node("calcular_deficit", node_calcular_deficit)
    b.add_node("sugerir_otimizacao", node_sugerir_otimizacao)
    b.add_node("notificar_windows", node_notificar_windows)
    b.add_node("executar_mudancas", node_executar_mudancas)
    b.set_entry_point("calcular_deficit")
    b.add_edge("calcular_deficit", "sugerir_otimizacao")
    b.add_edge("sugerir_otimizacao", "notificar_windows")
    b.add_conditional_edges("notificar_windows", checar_autorizacao,
                            {"executar_mudancas": "executar_mudancas", "fim": END})
    b.add_edge("executar_mudancas", END)
    return b.compile()


class _SequenciaSimples:
    """Mesmo fluxo do grafo, para quando o LangGraph não estiver instalado."""

    def invoke(self, entrada: dict) -> dict:
        estado = dict(entrada)
        for no in (node_calcular_deficit, node_sugerir_otimizacao, node_notificar_windows):
            estado.update(no(estado))
        if checar_autorizacao(estado) == "executar_mudancas":
            estado.update(node_executar_mudancas(estado))
        return estado


try:
    agente_rodaliso = _montar_grafo()
except ImportError:
    agente_rodaliso = _SequenciaSimples()
