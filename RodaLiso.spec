# PyInstaller: python ferramentas/gerar_licencas.py && pyinstaller --noconfirm RodaLiso.spec
# Resultado: dist/RodaLiso/ (é essa pasta que vai para o depot da Steam).
#
# Lista branca: só entra o que está escrito aqui. Nunca troque por "pegar a pasta toda": ela pode ter chave de API,
# backups pessoais, arquivos de jogos e programas de terceiros que não podem ser distribuídos.
import os

ARQUIVOS = ["PresentMon.exe", "rl_framegen.dll", "LICENCAS_TERCEIROS.txt"]
for nome in ARQUIVOS + ["assets/velocimetro.png", "pawnio/RyzenSMU.bin"]:
    if not os.path.isfile(nome):
        raise SystemExit(f"Falta {nome}. Veja 'Gerar o programa' no README.")

IA = [("ia", "ia")] if os.path.isfile("ia/modelo.gguf") else []  # opcional: ferramentas/baixar_ia.py

a = Analysis(
    ["roda_liso.py"],
    datas=[("LICENCAS_TERCEIROS.txt", "."), ("assets/velocimetro.png", "assets"), ("pawnio", "pawnio")] + IA,
    binaries=[("PresentMon.exe", "."), ("rl_framegen.dll", ".")],
    hiddenimports=["monitor", "agent", "gerador_quadros", "otimizador_so", "langgraph.graph",
                   "ia", "ia_local", "ia_nuvem", "atalho", "amd_energia", "segundo_plano", "paineis", "limitador_fps",
                   "automacao_jogos", "perfis_jogo", "assistente", "filtros_ui"],
    excludes=["pytest", "IPython", "matplotlib", "numpy", "PIL", "pandas"],
)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, exclude_binaries=True, name="RodaLiso", console=False, upx=False)
coll = COLLECT(exe, a.binaries, a.datas, name="RodaLiso", upx=False)  # sem UPX: ele provoca alarme falso em antivírus
