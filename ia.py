"""Roda Liso - Quem escreve a explicação do agente: só as regras, a IA local ou a IA na nuvem. O usuário escolhe.

Em todos os casos o nível é decidido pelas regras de agent.py; a IA só reescreve a frase.
"""
import json

import ia_local
import ia_nuvem
from caminhos import dado, gravar_atomico

REGRAS, LOCAL, NUVEM = "regras", "local", "nuvem"
ASSINATURA = {LOCAL: "(texto escrito por IA, no seu PC)", NUVEM: "(texto escrito por IA, pela internet)"}
_ARQUIVO = "rodaliso_ia.json"


def modo() -> str:
    """Sem escolha feita, nada vai para a internet e nada pesado é carregado."""
    try:
        with open(dado(_ARQUIVO), "r", encoding="utf-8") as f:
            m = json.load(f).get("modo")
        return m if m in (REGRAS, LOCAL, NUVEM) else REGRAS
    except (OSError, ValueError, AttributeError):
        return REGRAS


def definir_modo(m: str):
    gravar_atomico(dado(_ARQUIVO), json.dumps({"modo": m}).encode())


def pronta(m: str) -> bool:
    return m == REGRAS or (ia_local.instalada() if m == LOCAL else bool(ia_nuvem.chave()))


def explicar(original: str) -> str:
    """Frase da IA já com a assinatura, ou '' para usar o texto das regras."""
    m = modo()
    texto = {LOCAL: ia_local.explicar, NUVEM: ia_nuvem.explicar}.get(m, lambda t: "")(original)
    return f"{texto}\n{ASSINATURA[m]}" if texto else ""
