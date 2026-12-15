"""Gera LICENCAS_TERCEIROS.txt: o texto de licença de tudo o que acompanha o programa publicado.

As licenças MIT, BSD e Apache permitem distribuir (inclusive em programa pago), mas exigem que o aviso vá junto.
Rode antes do PyInstaller, no mesmo ambiente Python do build.
"""
import os
import re
import sys
from importlib import metadata

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXAS = (
    ("PresentMon (Intel) - medição de FPS", "PresentMon.txt"),
    ("AMD FidelityFX CAS - algoritmo do filtro de nitidez", "FidelityFX-CAS.txt"),
    ("AMD FidelityFX Super Resolution 1.0 - ampliação e nitidez do Gerador de Quadros", "FidelityFX-FSR1.txt"),
    ("NVIDIA Image Scaling 1.0.3 - ampliação e nitidez do Gerador de Quadros", "NVIDIA-ImageScaling.txt"),
    ("WinUtil (CT Tech Group) - base dos ajustes do Otimizador de SO", "WinUtil.txt"),
)


def dependencias():
    """Pacotes do requirements.txt e tudo o que eles puxam."""
    with open(os.path.join(RAIZ, "requirements.txt"), encoding="utf-8") as f:
        fila = [re.split(r"[=<>\[; ]", linha, maxsplit=1)[0] for linha in f if linha.strip() and linha[0] != "#"]
    vistos = {}
    while fila:
        nome = re.sub(r"[-_.]+", "-", fila.pop().strip()).lower()
        if nome in vistos:
            continue
        try:
            dist = metadata.distribution(nome)
        except metadata.PackageNotFoundError:
            continue
        vistos[nome] = dist
        fila += [re.split(r"[ =<>!~\[;(]", r, maxsplit=1)[0] for r in dist.requires or [] if "extra ==" not in r]
    return dict(sorted(vistos.items()))


def texto_da_licenca(dist):
    achados = []
    for arquivo in dist.files or []:
        if ".dist-info" in str(arquivo) and re.search(r"(licen[cs]e|copying|notice)", arquivo.name, re.I):
            try:
                achados.append(arquivo.read_text(encoding="utf-8").strip())
            except (OSError, UnicodeDecodeError):
                pass
    return "\n\n".join(dict.fromkeys(achados))


def main():
    partes = ["LICENÇAS DE TERCEIROS\n\nO Roda Liso inclui ou usa como base os componentes abaixo.\n"
              "Marcas e nomes de jogos pertencem aos seus donos; o Roda Liso não é afiliado a eles."]

    def secao(titulo, texto):
        partes.append("=" * 100 + f"\n{titulo}\n" + "=" * 100 + f"\n{texto}")

    for titulo, arquivo in FIXAS:
        with open(os.path.join(RAIZ, "licencas", arquivo), encoding="utf-8") as f:
            secao(titulo, f.read().strip())
    with open(os.path.join(RAIZ, "pawnio", "COPYING_PawnIO.Modules.txt"), encoding="utf-8") as f:
        secao("PawnIO.Modules 0.2.12, arquivo pawnio/RyzenSMU.bin sem alterações - LGPL-2.1-or-later",
              "Copyright (C) 2025 namazso. Código-fonte: https://github.com/namazso/PawnIO.Modules/tree/0.2.12\n\n" + f.read().strip())
    for titulo, arquivo in (("llama.cpp - executa a IA local", "LICENCA_llama.cpp.txt"),
                            ("Modelo Qwen3 0.6B", "LICENCA_modelo_Qwen.txt"),
                            ("LLVM OpenMP (libomp.dll)", "LICENSE-LLVM-OpenMP")):
        caminho = os.path.join(RAIZ, "ia", arquivo)
        if os.path.isfile(os.path.join(RAIZ, "ia", "modelo.gguf")):  # só quando a IA vai junto
            with open(caminho, encoding="utf-8", errors="replace") as f:
                secao(titulo, f.read().strip())
    for candidato in (os.path.join(sys.base_prefix, "LICENSE.txt"), os.path.join(sys.base_prefix, "LICENSE")):
        if os.path.isfile(candidato):
            with open(candidato, encoding="utf-8", errors="replace") as f:
                secao("Python e Tcl/Tk", f.read().strip())
            break
    else:
        sys.exit("Não encontrei a licença do Python.")
    faltando = []
    for nome, dist in dependencias().items():
        texto = texto_da_licenca(dist)
        meta = dist.metadata
        licenca = meta.get("License-Expression") or (meta.get("License") or "").split("\n")[0] or "; ".join(
            c.split("::")[-1].strip() for c in meta.get_all("Classifier") or [] if c.startswith("License"))
        if not texto:
            faltando.append(f"{nome} ({licenca or 'licença não informada'})")
            texto = f"Licença declarada pelo autor: {licenca or 'não informada'}. Texto: {meta.get('Home-page') or 'ver PyPI'}"
        secao(f"{nome} {dist.version} - {licenca}", texto)
        print(f"{nome:28} {licenca[:60]}")
    with open(os.path.join(RAIZ, "LICENCAS_TERCEIROS.txt"), "w", encoding="utf-8") as f:
        f.write("\n\n\n".join(partes) + "\n")
    print(f"\nLICENCAS_TERCEIROS.txt gerado. Sem texto de licença no pacote (conferir à mão): {faltando or 'nenhum'}")


if __name__ == "__main__":
    main()
