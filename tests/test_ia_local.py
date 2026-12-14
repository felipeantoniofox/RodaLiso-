"""IA local: opcional, isolada em um processo e com a resposta conferida."""
import subprocess
import types

import pytest

import ia_local as ia

ORIGINAL = "GTA V está com 22 FPS e a meta é 30. Nível 2 alivia a placa de vídeo."


@pytest.mark.parametrize("texto", [
    "O GTA V vai para 60 FPS com o nível 2.",               # inventou número
    "Garantimos que o GTA V vai rodar bem no nível 2.",     # promessa
    "Atualize o driver da placa de vídeo antes de jogar.",  # conselho que as regras não deram
    "**GTA V** está com 22 FPS e a meta é 30.",             # formatação
    "游戏 GTA V está com 22 FPS e a meta é 30.",             # outro idioma
    "Curto.", "a" * 300 + ".", "", "O GTA V está com 22 FPS e a meta",
])
def test_recusa_resposta_ruim(texto):
    assert ia.conferir(texto, ORIGINAL) == ""


def test_aceita_resposta_boa():
    boa = "O GTA V está com 22 FPS, abaixo da meta de 30, e o nível 2 alivia a placa de vídeo."
    assert ia.conferir(f'"{boa}" [end of text]\n', ORIGINAL) == boa


@pytest.fixture
def instalada(monkeypatch, tmp_path):
    (tmp_path / "ia").mkdir()
    for n in ("llama-completion.exe", "modelo.gguf"):
        (tmp_path / "ia" / n).write_bytes(b"x")
    monkeypatch.setattr(ia, "recurso", lambda *p: str(tmp_path.joinpath(*p)))
    monkeypatch.setattr(ia.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=4 * 1024 ** 3))


def test_erro_e_demora_caem_no_texto_das_regras(instalada, monkeypatch):
    for erro in (OSError("x"), subprocess.TimeoutExpired("ia", 25)):
        def falhar(*a, _e=erro, **k):
            raise _e
        monkeypatch.setattr(ia.subprocess, "run", falhar)
        assert ia.explicar(ORIGINAL) == ""


def test_sem_memoria_nao_roda(instalada, monkeypatch):
    monkeypatch.setattr(ia.subprocess, "run", lambda *a, **k: pytest.fail("rodou a IA"))
    monkeypatch.setattr(ia.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=100))
    assert ia.explicar(ORIGINAL) == ""


def test_respostas_reais_dos_modelos():
    """Saídas reais da comparação de 13/12/2026: passam as fiéis e caem as que mudaram a peça ou o sentido."""
    gta = ("GTA V está com 22 FPS e a meta é 30. A placa de vídeo está em 98% de uso. Trocar para o nível 2 "
           "alivia a placa de vídeo. A imagem fica mais simples.")
    cs2 = ("CS 2 está com 41 FPS e a meta é 60. O processador está em 97% de uso e a placa de vídeo tem folga. "
           "Trocar para o nível 1 pode ajudar pouco.")
    cyber = ("Cyberpunk 2077 está com 27 FPS e a meta é 30. A placa de vídeo está em 99% de uso. Trocar para o "
             "nível 3 alivia a placa de vídeo. A imagem fica um pouco mais simples.")
    boas = [
        (gta, "GTA V tem 22 FPS, a meta é 30, a placa de vídeo está em 98% de uso e trocar para o nível 2 alivia a placa."),
        (cyber, "Cyberpunk 2077 tem 27 FPS, a meta é 30, a placa de vídeo está em 99% de uso e trocar para o nível 3 "
                "alivia a placa. A imagem fica mais simples."),
    ]
    ruins = [
        (cs2, "CS 2 está com 41 FPS, a meta é 60, o processo está em 97% de uso e a placa de vídeo tem folga. "
              "Trocar para o nível 1 pode ajudar pouco."),
        (cyber, "Cyberpunk 2077 está abaixo de 30 FPS, usando 99% da placa de vídeo. Subir para nível 3 melhora a imagem."),
    ]
    for original, texto in boas:
        assert ia.conferir(texto + " [end of text]", original) == texto
    for original, texto in ruins:
        assert ia.conferir(texto + " [end of text]", original) == ""
