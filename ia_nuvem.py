"""Roda Liso - IA na nuvem (Groq), opcional: a opção leve, que quase não usa memória do PC.

  * só funciona se o próprio usuário escolher esta opção e cadastrar a chave gratuita DELE;
  * a chave nunca acompanha o programa. Ela fica em %LOCALAPPDATA%\\RodaLiso, cifrada pelo Windows (DPAPI) para a
    conta do usuário: copiar o arquivo para outro PC ou outra conta não serve para nada;
  * envia só o texto das regras (jogo, FPS, uso da placa de vídeo e nível sugerido);
  * a resposta passa pelo mesmo filtro da IA local. Sem internet, com erro ou demora, vale o texto das regras.
"""
import ctypes
import json
import os
import re
import urllib.error
import urllib.request
from ctypes import wintypes

from caminhos import CONGELADO, dado, gravar_atomico, recurso
from ia_local import PEDIDO, INSTRUCAO, conferir

URL = "https://api.groq.com/openai/v1/chat/completions"
URL_CHAVES = "https://console.groq.com/keys"
MODELO = "openai/gpt-oss-20b"
TEMPO_MAXIMO_S = 12
TEMPO_CONVERSA_S = 40
_ARQUIVO = "rodaliso_chave_ia.bin"


class ErroNuvem(RuntimeError):
    """Mensagem pronta para mostrar ao usuário. Nunca contém a chave."""


# ----------------------------------------------------------------------------- chave
class _Blob(ctypes.Structure):
    _fields_ = [("n", wintypes.DWORD), ("p", ctypes.POINTER(ctypes.c_char))]


def _dpapi(funcao: str, dados: bytes) -> bytes:
    entrada = _Blob(len(dados), ctypes.cast(ctypes.create_string_buffer(dados, len(dados)), ctypes.POINTER(ctypes.c_char)))
    saida = _Blob()
    k32 = ctypes.WinDLL("kernel32")
    k32.LocalFree.argtypes = [ctypes.c_void_p]
    sem_janela = 1
    if not getattr(ctypes.WinDLL("crypt32"), funcao)(ctypes.byref(entrada), None, None, None, None, sem_janela,
                                                     ctypes.byref(saida)):
        raise OSError("o Windows não conseguiu proteger a chave")
    try:
        return ctypes.string_at(saida.p, saida.n)
    finally:
        k32.LocalFree(saida.p)


def extrair_chave(texto: str) -> str:
    """Aceita a chave pura ou o conteúdo de um api.env (GROQ_API_KEY=...). '' se não parecer uma chave da Groq."""
    m = re.search(r"\bgsk_[A-Za-z0-9]{20,200}\b", texto)
    return m.group(0) if m else ""


def guardar_chave(chave: str):
    """'' apaga a chave guardada."""
    caminho = dado(_ARQUIVO)
    if chave:
        gravar_atomico(caminho, _dpapi("CryptProtectData", chave.encode()))
    elif os.path.exists(caminho):
        os.remove(caminho)


def chave() -> str:
    try:
        with open(dado(_ARQUIVO), "rb") as f:
            return extrair_chave(_dpapi("CryptUnprotectData", f.read()).decode("ascii"))
    except (OSError, UnicodeDecodeError):
        pass
    if not CONGELADO and not os.environ.get("RODALISO_DADOS"):  # só para quem desenvolve: nunca no programa publicado
        try:
            with open(recurso("api.env"), "r", encoding="utf-8-sig") as f:
                return extrair_chave(f.read(4096))
        except (OSError, UnicodeDecodeError):
            pass
    return ""


# ----------------------------------------------------------------------------- pedido
def _pedir(texto: str, k: str) -> str:
    return _enviar([{"role": "system", "content": INSTRUCAO}, {"role": "user", "content": PEDIDO + texto}], k, 400,
                   TEMPO_MAXIMO_S)


def conversar(instrucao: str, mensagens: list) -> str:
    """Resposta da IA a uma conversa do assistente (aba Tutoriais). `mensagens`: [{"role": "user"|"assistant", ...}].
    Levanta ErroNuvem, com texto pronto para o usuário, se não houver chave, internet ou resposta."""
    k = chave()
    if not k:
        raise ErroNuvem("Não há chave da Groq guardada. Use o botão CHAVE DA GROQ.")
    return _enviar([{"role": "system", "content": instrucao}] + list(mensagens), k, 800, TEMPO_CONVERSA_S)


def _enviar(mensagens: list, k: str, limite: int, tempo: int) -> str:
    corpo = {"model": MODELO, "temperature": 0.2, "max_completion_tokens": limite, "reasoning_effort": "low",
             "messages": mensagens}
    pedido = urllib.request.Request(URL, json.dumps(corpo).encode(), {
        "Authorization": f"Bearer {k}", "Content-Type": "application/json", "User-Agent": "python-client/1.0"})
    try:
        with urllib.request.urlopen(pedido, timeout=tempo) as r:
            return str(json.loads(r.read(200_000))["choices"][0]["message"]["content"] or "")
    except urllib.error.HTTPError as e:
        motivo = {401: "A chave foi recusada pela Groq. Gere outra no site.",
                  403: "A Groq bloqueou o acesso desta chave ou desta rede.",
                  404: "O modelo não está mais disponível na Groq.",
                  429: "O limite gratuito da Groq foi atingido. Tente mais tarde."}.get(e.code)
        raise ErroNuvem(motivo or f"A Groq respondeu com erro {e.code}.") from None
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        raise ErroNuvem("Não consegui falar com a Groq. Confira a internet.") from None


def testar(k: str):
    """Confere a chave com um pedido de exemplo. ErroNuvem se não funcionar."""
    _pedir("Teste.", k)


def explicar(original: str) -> str:
    """Frase da IA, ou '' para usar o texto das regras."""
    k = chave()
    if not k:
        return ""
    try:
        return conferir(_pedir(original, k), original)
    except ErroNuvem as e:
        print(f"[IA NA NUVEM] {e} Usando a explicação das regras.")
        return ""
