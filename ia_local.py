"""Roda Liso - IA local e opcional: reescreve, em linguagem simples, a explicação que as regras já montaram.

  * roda no PC do usuário (llama.cpp, licença MIT + modelo Qwen, licença Apache-2.0): sem internet, sem chave, sem
    cadastro e sem enviar nada para ninguém;
  * só é carregada na hora de explicar uma sugestão. É um processo separado que termina em seguida, então a
    memória volta inteira para o jogo;
  * não decide nada: o nível vem das regras de agent.py. O texto só é aceito se passar por conferir();
  * sem os arquivos na pasta "ia", sem memória livre, com erro ou demora, vale o texto das regras.
"""
import os
import re
import subprocess

import psutil

from caminhos import dado, recurso

EXECUTAVEL = ("ia", "llama-completion.exe")
MODELO = ("ia", "modelo.gguf")
TEMPO_MAXIMO_S = 25
TEMPO_CONVERSA_S = 120    # a conversa gera mais texto: em PC fraco leva dezenas de segundos
FOLGA_MB = 500            # memória livre exigida além do tamanho do modelo
INSTRUCAO = "Você reescreve avisos para jogadores em português do Brasil, com linguagem simples e direta."
PEDIDO = ("Reescreva em uma única frase curta e amigável, sem acrescentar nenhuma informação e sem mudar os "
          "números:\n")


def instalada() -> bool:
    return os.path.isfile(recurso(*EXECUTAVEL)) and os.path.isfile(recurso(*MODELO))


def conferir(texto: str, original: str) -> str:
    """Devolve a frase pronta para mostrar, ou '' se a IA inventou número, saiu do assunto ou do idioma."""
    texto = " ".join(re.sub(r"<think>.*?</think>|<\|.*?\|>|\[end of text\]", " ", texto, flags=re.S).split()).strip('"“” ')
    if not 25 <= len(texto) <= 260 or not texto.endswith((".", "!")):
        return ""
    if re.search(r"[^\w\s.,;:!?%()/°\"'“”–-]", texto) or re.search(r"[^\x00-ɏ‐-‟]", texto):
        return ""  # símbolos de formatação ou letras de outro alfabeto
    if set(re.findall(r"\d+", texto)) - set(re.findall(r"\d+", original)):
        return ""
    if re.search(r"garant|dobr|overclock|driver|reinici", texto, re.I):
        return ""  # promessa ou conselho que as regras não deram
    if any((t in texto.lower()) != (t in original.lower()) for t in ("processador", "placa de vídeo", "melhor")):
        return ""  # trocou a peça ("processo" por "processador") ou o sentido ("melhora a imagem")
    return texto


class ErroLocal(RuntimeError):
    """Mensagem pronta para mostrar ao usuário."""


def _rodar(prompt: str, tokens: int, contexto: int, tempo: int) -> str:
    """Executa a IA local uma vez e devolve o texto bruto. ErroLocal se não der."""
    if not instalada():
        raise ErroLocal("A IA local não acompanha esta cópia do programa.")
    modelo = recurso(*MODELO)
    if psutil.virtual_memory().available < os.path.getsize(modelo) + FOLGA_MB * 1024 ** 2:
        raise ErroLocal("Falta memória livre para a IA local agora. Feche programas ou use a IA na nuvem.")
    entrada = dado("ia_assistente.txt")  # a pergunta só passa por este arquivo, apagado logo depois
    threads = max(1, min(4, (psutil.cpu_count(logical=False) or 2) // 2))
    try:
        with open(entrada, "w", encoding="utf-8", newline="\n") as f:
            f.write(prompt)
        r = subprocess.run(
            [recurso(*EXECUTAVEL), "-m", modelo, "-f", entrada, "-n", str(tokens), "-c", str(contexto), "-t",
             str(threads), "--temp", "0.3", "--seed", "1", "--no-display-prompt", "--simple-io", "-no-cnv"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=tempo,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
    except subprocess.TimeoutExpired:
        raise ErroLocal("A IA local demorou demais. Tente uma pergunta mais curta ou use a IA na nuvem.") from None
    except (OSError, subprocess.SubprocessError):
        raise ErroLocal("Não consegui executar a IA local.") from None
    finally:
        if os.path.exists(entrada):
            os.remove(entrada)
    if r.returncode != 0:
        raise ErroLocal("A IA local terminou com erro.")
    return r.stdout.decode("utf-8", "replace")


def conversar(instrucao: str, mensagens: list) -> str:
    """Resposta da IA local a uma conversa do assistente (aba Tutoriais). Levanta ErroLocal se não der."""
    prompt = f"<|im_start|>system\n{instrucao}<|im_end|>\n"
    for m in mensagens:
        papel = "assistant" if m["role"] == "assistant" else "user"
        prompt += f"<|im_start|>{papel}\n{m['content']}<|im_end|>\n"
    prompt += "<|im_start|>assistant\n<think>\n\n</think>\n\n"
    return _rodar(prompt, 260, 2048, TEMPO_CONVERSA_S)


def explicar(original: str) -> str:
    """Frase da IA, ou '' para usar o texto das regras."""
    if not instalada():
        return ""
    modelo = recurso(*MODELO)
    if psutil.virtual_memory().available < os.path.getsize(modelo) + FOLGA_MB * 1024 ** 2:
        return ""  # com a memória cheia, a IA atrapalharia o jogo que queremos ajudar
    entrada = dado("ia_pergunta.txt")
    prompt = (f"<|im_start|>system\n{INSTRUCAO}<|im_end|>\n<|im_start|>user\n{PEDIDO}{original}<|im_end|>\n"
              "<|im_start|>assistant\n<think>\n\n</think>\n\n")  # sem a etapa de raciocínio: resposta em ~3 s
    threads = max(1, min(4, (psutil.cpu_count(logical=False) or 2) // 2))
    try:
        with open(entrada, "w", encoding="utf-8", newline="\n") as f:
            f.write(prompt)
        r = subprocess.run(
            [recurso(*EXECUTAVEL), "-m", modelo, "-f", entrada, "-n", "90", "-c", "1024", "-t", str(threads),
             "--temp", "0.2", "--seed", "1", "--no-display-prompt", "--simple-io", "-no-cnv"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=TEMPO_MAXIMO_S,
            creationflags=subprocess.CREATE_NO_WINDOW | subprocess.BELOW_NORMAL_PRIORITY_CLASS)
        return conferir(r.stdout.decode("utf-8", "replace"), original) if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError) as e:
        print(f"[IA LOCAL] indisponível ({type(e).__name__}); usando a explicação das regras.")
        return ""
    finally:
        if os.path.exists(entrada):
            os.remove(entrada)
