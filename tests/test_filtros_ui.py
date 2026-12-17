"""Preferências do bloco de filtro das abas Agente de IA e Empurrãozinho."""
import json

import caminhos
import filtros_ui


def _usar_pasta(monkeypatch, tmp_path):
    monkeypatch.setattr(caminhos, "DADOS", str(tmp_path))
    return tmp_path / filtros_ui._ARQUIVO


def test_sem_arquivo_usa_o_padrao(monkeypatch, tmp_path):
    _usar_pasta(monkeypatch, tmp_path)
    assert filtros_ui.ler_preferencias("agente") == filtros_ui.PADRAO


def test_guarda_por_origem_sem_misturar(monkeypatch, tmp_path):
    _usar_pasta(monkeypatch, tmp_path)
    filtros_ui.guardar_preferencias("agente", {"filtro": "NVIDIA NIS", "nitidez": "Alta", "cheia": True, "junto": True})
    assert filtros_ui.ler_preferencias("agente") == {"filtro": "NVIDIA NIS", "nitidez": "Alta", "cheia": True, "junto": True}
    assert filtros_ui.ler_preferencias("empurrao") == filtros_ui.PADRAO
    filtros_ui.guardar_preferencias("empurrao", {"filtro": "Padrão (leve)", "nitidez": "Baixa", "cheia": False, "junto": False})
    assert filtros_ui.ler_preferencias("agente")["filtro"] == "NVIDIA NIS"  # a outra aba não apagou esta


def test_arquivo_estragado_ou_valor_estranho_volta_ao_padrao(monkeypatch, tmp_path):
    arq = _usar_pasta(monkeypatch, tmp_path)
    for conteudo in ("{ não é json", "[1, 2]", json.dumps({"agente": "x"}), json.dumps({"agente": None})):
        arq.write_text(conteudo, encoding="utf-8")
        assert filtros_ui.ler_preferencias("agente") == filtros_ui.PADRAO
    arq.write_text(json.dumps({"agente": {"filtro": "ReShade", "nitidez": "Máxima", "cheia": "sim", "junto": 1}}),
                   encoding="utf-8")
    assert filtros_ui.ler_preferencias("agente") == filtros_ui.PADRAO
    filtros_ui.guardar_preferencias("agente", filtros_ui.PADRAO)   # arquivo estragado não impede de gravar de novo
    assert json.loads(arq.read_text(encoding="utf-8"))["agente"] == filtros_ui.PADRAO
