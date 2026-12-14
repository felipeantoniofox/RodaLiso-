import os
import time
import shutil
import subprocess
import psutil
from agent import agente_rodaliso
from fps_presentmon import medir_fps_presentmon, rodando_como_admin
from otimizador_recursos import verificar_recursos
from presets_jogos import JOGOS

PROCESSOS_JOGOS = {processo: jogo for jogo, dados in JOGOS.items() for processo in dados["processos"]}
ESPERA_APLICADO_S = 120    # depois de aplicar um preset
ESPERA_RECUSADO_S = 900    # depois de um "Não": insistir a cada 2 minutos atrapalharia o jogo

_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
_avisou_gpu = False
_na_tela = None            # função da interface que recebe (texto, cor)


def _informar(texto: str, cor: str = "#aaaaaa"):
    """Mostra no terminal e, se houver, na aba do agente (o programa publicado não tem terminal)."""
    print(f"[RODALISO] {texto}")
    if _na_tela:
        _na_tela(texto, cor)


def agente_pausado() -> bool:
    """O botão PAUSAR do Roda Liso grava RODALISO_MONITOR_ATIVO=False e o ATIVAR grava True.
    Sem a variável (monitor.py rodando sozinho no terminal), o agente fica ativo."""
    return os.environ.get("RODALISO_MONITOR_ATIVO", "True").strip().lower() != "true"


def _fps_alvo_atual(padrao: float) -> float:
    """A interface pode mudar a meta de FPS com o agente já rodando (variável RODALISO_FPS_ALVO)."""
    try:
        return float(os.environ.get("RODALISO_FPS_ALVO", padrao))
    except ValueError:
        return padrao


def _dormir(segundos: float) -> bool:
    """Dorme em fatias de 1 s para o PAUSAR funcionar mesmo durante esperas longas.
    Retorna False se o agente foi pausado (ou o jogo escolhido mudou) no meio da espera."""
    fim = time.monotonic() + segundos
    alvo = os.environ.get("RODALISO_JOGO_ALVO")
    while time.monotonic() < fim:
        if agente_pausado() or os.environ.get("RODALISO_JOGO_ALVO") != alvo:  # trocou de jogo na interface
            return False
        time.sleep(max(0.0, min(1.0, fim - time.monotonic())))
    return True


def detectar_jogo_ativo():
    """Procura o jogo escolhido na interface (ou qualquer um da lista, no terminal): (jogo, executável)."""
    escolhido = os.environ.get("RODALISO_JOGO_ALVO", "")
    for proc in psutil.process_iter(['name']):
        try:
            nome_proc = (proc.info['name'] or "").lower()  # 'name' pode vir None (acesso negado)
            if nome_proc in PROCESSOS_JOGOS and escolhido in ("", PROCESSOS_JOGOS[nome_proc]):
                return PROCESSOS_JOGOS[nome_proc], nome_proc
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            pass
    return None, None


def _gpu_nvidia():
    """NVIDIA: uso de GPU e VRAM (%) via nvidia-smi."""
    saida = subprocess.run(
        ["nvidia-smi",
         "--query-gpu=utilization.gpu,memory.used,memory.total",
         "--format=csv,noheader,nounits"],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=3, creationflags=_NO_WINDOW
    ).stdout.strip().splitlines()[0]
    gpu, usada, total = [float(x) for x in saida.split(",")]
    return round(gpu, 1), round((usada / total) * 100, 1)


def _gpu_windows_generico():
    """AMD / Intel / qualquer GPU: contadores de desempenho do Windows via WMI.

    Usa classes WMI (não dependem do idioma do Windows, ao contrário do Get-Counter).
    Devolve o uso do motor 3D em %. O Windows não informa o total de VRAM por
    contador, então o percentual de VRAM fica None nesse caminho.
    """
    ps = (
        "$e=(Get-CimInstance Win32_PerfFormattedData_GPUPerformanceCounters_GPUEngine "
        "| Where-Object { $_.Name -like '*engtype_3D*' } "
        "| Measure-Object UtilizationPercentage -Sum).Sum; "
        "Write-Output $e"
    )
    saida = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=8, creationflags=_NO_WINDOW
    ).stdout.strip()
    gpu = float(saida.replace(",", ".")) if saida else 0.0
    return round(min(gpu, 100.0), 1), None


def obter_telemetria_gpu_vram():
    """Retorna (gpu_%, vram_%). Usa nvidia-smi se existir; senão, contadores do Windows.

    Nunca devolve valores inventados: se nada funcionar, devolve (None, None).
    """
    global _avisou_gpu
    try:
        if shutil.which("nvidia-smi"):
            return _gpu_nvidia()
        return _gpu_windows_generico()
    except Exception as e:
        if not _avisou_gpu:
            print(f"[AVISO] Não consegui ler GPU/VRAM: {e}")
            _avisou_gpu = True
        return None, None


def iniciar_monitoramento_tempo_real(limite_fps=30.0, segundos_consecutivos=10, delay_inicio_jogo=120, na_tela=None):
    global _na_tela
    _na_tela = na_tela
    print("[RODALISO] Monitoramento de Hardware em Tempo Real (via PresentMon ETW) Ativado...")
    print(f"[CONFIG] Alvo: {limite_fps} FPS | Tolerância: {segundos_consecutivos}s | Aquecimento: {delay_inicio_jogo}s")

    if not rodando_como_admin():
        print("[AVISO] Não estou rodando como Administrador. O PresentMon pode falhar. "
              "Abra o terminal/VS Code como Administrador ou adicione seu usuário ao grupo 'Performance Log Users'.")

    jogo_anterior = None
    inicio_abaixo_limite = None  # instante (time.monotonic) em que o FPS caiu abaixo do alvo
    avisou_pausa = False
    falhas_seguidas = 0

    psutil.cpu_percent(interval=None)  # "aquece" o contador de CPU (a 1ª chamada sempre retorna 0.0)

    while True:
        # ---- Botão PAUSAR: sem medir, sem PresentMon, sem alertas, até o ATIVAR AGENTE ----
        if agente_pausado():
            if not avisou_pausa:
                print("\n[RODALISO] ⏸️ Agente pausado: nenhuma medição será feita até você clicar em ATIVAR AGENTE.")
                avisou_pausa = True
            inicio_abaixo_limite = None
            time.sleep(1)
            continue
        if avisou_pausa:
            print("[RODALISO] ▶️ Agente retomado.")
            avisou_pausa = False

        limite_fps = _fps_alvo_atual(limite_fps)  # acompanha a meta escolhida na interface
        jogo_atual, exe_jogo = detectar_jogo_ativo()

        if jogo_atual:
            # Se o jogo acabou de ser iniciado no Windows, aguarda o tempo de aquecimento (2 min)
            if jogo_atual != jogo_anterior:
                _informar(f"{jogo_atual} detectado. Começo a medir em {delay_inicio_jogo} s, depois dos menus.", "#38b6ff")
                if not _dormir(delay_inicio_jogo):  # pausado durante o aquecimento
                    continue
                jogo_anterior = jogo_atual
                inicio_abaixo_limite = None
                print("▶️ Aquecimento concluído. Medindo FPS real via PresentMon...")

            # A medição de FPS já leva ~2-3s, então CPU usa a média desde a última volta (sem sleep extra)
            fps_atual = medir_fps_presentmon(exe_jogo, duracao_segundos=2, debug=True)
            cpu_usage = psutil.cpu_percent(interval=None)
            ram_usage = psutil.virtual_memory().percent
            gpu_usage, vram_usage = obter_telemetria_gpu_vram()

            # Falha de leitura NÃO é "FPS baixo": ignora esta rodada e tenta de novo
            if fps_atual is None:
                inicio_abaixo_limite = None
                falhas_seguidas += 1
                if falhas_seguidas == 3:
                    _informar("Não consegui medir o FPS. " + (
                        "O jogo está minimizado ou carregando?" if rodando_como_admin() else
                        "Abra o Roda Liso como administrador: o Windows exige isso para medir outro programa."),
                        "#ff9800")
                time.sleep(1)
                continue

            falhas_seguidas = 0
            if _na_tela:
                _na_tela(f"{jogo_atual}: {fps_atual:.0f} FPS (meta {limite_fps:.0f})",
                         "#28a745" if fps_atual >= limite_fps else "#ff9800")
            print(f"[{jogo_atual}] FPS Real: {fps_atual} | CPU: {cpu_usage}% | GPU: {gpu_usage}% | "
                  f"RAM: {ram_usage}% | VRAM: {vram_usage}%")

            # CPU/RAM no limite: sugere fechar apps em segundo plano (só com confirmação do usuário)
            try:
                msg_recursos = verificar_recursos(jogo_atual, cpu_usage, ram_usage)
            except Exception as e:
                msg_recursos = f"Erro no otimizador de recursos: {e}"
            if msg_recursos:
                _informar(msg_recursos)
                inicio_abaixo_limite = None  # a janela bloqueia o loop: recomeça a contagem de FPS

            if fps_atual < limite_fps:
                if inicio_abaixo_limite is None:
                    inicio_abaixo_limite = time.monotonic()
                tempo_abaixo = time.monotonic() - inicio_abaixo_limite
                print(f"⚠️ FPS abaixo de {limite_fps:.0f}! Há {tempo_abaixo:.0f}s/{segundos_consecutivos}s")

                if tempo_abaixo >= segundos_consecutivos:
                    print(f"\n🚨 [ALERTA RODALISO] Desempenho instável detectado por {segundos_consecutivos}s! Invocando Agente de IA...")

                    telemetria = {
                        "jogo": jogo_atual,
                        "fps_atual": fps_atual,
                        "fps_alvo": limite_fps,
                        "cpu_usage": cpu_usage,
                        "gpu_usage": gpu_usage,
                        "ram_usage": ram_usage,
                        "vram_usage": vram_usage
                    }

                    aplicado = False
                    try:
                        estado = agente_rodaliso.invoke({"telemetria": telemetria})
                        aplicado = bool(estado.get("aplicado"))
                        _informar(estado.get("status_final") or "Nada foi alterado.", "#28a745" if aplicado else "#aaaaaa")
                    except Exception as e:
                        _informar(f"O agente falhou e nada foi alterado: {e}", "#dc3545")

                    # Espera para não repetir a janela em sequência (o PAUSAR também interrompe)
                    _dormir(ESPERA_APLICADO_S if aplicado else ESPERA_RECUSADO_S)
                    inicio_abaixo_limite = None
            else:
                inicio_abaixo_limite = None
        else:
            if jogo_anterior:
                _informar(f"{jogo_anterior} foi fechado. Aguardando ele abrir de novo.")
            jogo_anterior = None
            inicio_abaixo_limite = None
            falhas_seguidas = 0
            time.sleep(3)


if __name__ == "__main__":
    try:
        iniciar_monitoramento_tempo_real()
    except KeyboardInterrupt:
        print("\n[RODALISO] Monitoramento encerrado pelo usuário.")
