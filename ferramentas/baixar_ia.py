"""Baixa a IA local para a pasta "ia" do projeto. Use ANTES de gerar o programa; quem joga não baixa nada.

    python ferramentas/baixar_ia.py

Se a conexão cair, continua de onde parou; rodar o comando de novo também continua. Confere o SHA-256 de cada
arquivo contra o valor fixado aqui. Versões fixas: nada muda sem alguém alterar este arquivo.
"""
import hashlib
import io
import os
import sys
import time
import urllib.error
import urllib.request
import zipfile

PASTA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ia")
LLAMA = ("https://github.com/ggml-org/llama.cpp/releases/download/b13171/llama-b13171-bin-win-cpu-x64.zip",
         "5d91f747a77f5418ba825ec7f6b7a51c31fdbada720a51ad6ba3c3982525fbef")
LICENCA_LLAMA = "https://raw.githubusercontent.com/ggml-org/llama.cpp/b13171/LICENSE"
_HF = "https://huggingface.co/Qwen/Qwen3-0.6B-GGUF/resolve/23749fefcc72300e3a2ad315e1317431b06b590a/"
MODELO = (_HF + "Qwen3-0.6B-Q8_0.gguf", "9465e63a22add5354d9bb4b99e90117043c7124007664907259bd16d043bb031")


def baixar(url, sha256=None) -> bytes:
    print("Baixando", url.rsplit("/", 1)[-1], "...")
    with urllib.request.urlopen(url, timeout=60) as r:  # só endereços https fixos acima
        conteudo = r.read()
    if sha256 and hashlib.sha256(conteudo).hexdigest() != sha256:
        sys.exit("O arquivo baixado não confere com o esperado. Nada foi gravado.")
    return conteudo


def _sha256(caminho) -> str:
    with open(caminho, "rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def baixar_grande(url, sha256, destino, tentativas=20, espera=3):
    """Baixa aos poucos direto para o disco. O arquivo só ganha o nome final depois de conferido."""
    if os.path.isfile(destino) and _sha256(destino) == sha256:
        return
    parcial = destino + ".parcial"
    for tentativa in range(1, tentativas + 1):
        ja = os.path.getsize(parcial) if os.path.exists(parcial) else 0
        pedido = urllib.request.Request(url, headers={"Range": f"bytes={ja}-"} if ja else {})
        try:
            with urllib.request.urlopen(pedido, timeout=60) as r:
                continua = r.status == 206  # 200 = o servidor mandou o arquivo desde o começo
                ja = ja if continua else 0
                falta = int(r.headers.get("Content-Length") or 0)
                total = ja + falta
                with open(parcial, "ab" if continua else "wb") as f:
                    while bloco := r.read(1 << 20):
                        f.write(bloco)
                        ja += len(bloco)
                        print(f"\r  {ja >> 20} de {total >> 20} MB", end="", flush=True)
            if ja >= total:
                break
        except urllib.error.HTTPError as e:
            if e.code == 416:  # já estava completo
                break
            print(f"\n  O servidor respondeu com erro {e.code}.")
        except OSError as e:
            print(f"\n  A conexão caiu ({type(e).__name__}). Continuando de onde parou...")
        if tentativa == tentativas:
            sys.exit("Não consegui terminar o download. Rode o comando de novo para continuar de onde parou.")
        time.sleep(espera)
    print()
    if _sha256(parcial) != sha256:
        os.remove(parcial)
        sys.exit("O arquivo baixado não confere com o esperado e foi apagado. Rode o comando de novo.")
    os.replace(parcial, destino)


def gravar(nome, conteudo):
    with open(os.path.join(PASTA, nome), "wb") as f:
        f.write(conteudo)


def main():
    pacote = zipfile.ZipFile(io.BytesIO(baixar(*LLAMA)))
    os.makedirs(PASTA, exist_ok=True)
    for nome in pacote.namelist():
        base = os.path.basename(nome)
        # só o necessário para gerar texto: sem servidor, sem ferramentas e sem acesso à rede
        if (base.startswith("ggml") and base.endswith(".dll") and "rpc" not in base) or base in (
                "llama.dll", "llama-common.dll", "libomp.dll", "mtmd.dll", "llama-completion.exe",
                "llama-completion-impl.dll", "LICENSE-LLVM-OpenMP"):
            gravar(base, pacote.read(nome))
    gravar("LICENCA_llama.cpp.txt", baixar(LICENCA_LLAMA))
    gravar("LICENCA_modelo_Qwen.txt", baixar(_HF + "LICENSE"))
    print("Baixando", MODELO[0].rsplit("/", 1)[-1], "(cerca de 600 MB) ...")
    baixar_grande(*MODELO, os.path.join(PASTA, "modelo.gguf"))  # por último: é ele que marca a pasta como completa
    print("Pronto:", PASTA)


if __name__ == "__main__":
    main()
