import ctypes

_SIM_NAO, _PERGUNTA, _INFORMACAO, _SEMPRE_NO_TOPO = 4, 32, 64, 4096


def abrir_janela_confirmacao(nome_jogo: str, nivel_sugerido: str, gap_desempenho: float, explicacao: str) -> bool:
    """Pergunta antes de qualquer alteração. True somente se o usuário clicar em Sim."""
    texto = (
        f"{nome_jogo} está {gap_desempenho:.0f}% abaixo da sua meta de FPS.\n\n"
        f"{explicacao}\n\n"
        f"Aplicar {nivel_sugerido} agora?\n\n"
        "ATENÇÃO: o jogo será FECHADO e reaberto. Salve seu progresso antes de clicar em Sim.\n"
        "O arquivo original fica no backup e pode ser restaurado em REVERTER."
    )
    return ctypes.windll.user32.MessageBoxW(
        0, texto, "Roda Liso - Sugestão de desempenho", _SIM_NAO | _PERGUNTA | _SEMPRE_NO_TOPO) == 6


def avisar(texto: str):
    ctypes.windll.user32.MessageBoxW(0, texto, "Roda Liso", _INFORMACAO | _SEMPRE_NO_TOPO)
