"""Agente: decide por regras, pede autorização e funciona sem IA, sem internet e sem LangGraph."""
import types

import pytest

import agent
import tools
from presets_jogos import NIVEIS

JOGO = "The Witcher 3 2015"


@pytest.fixture(autouse=True)
def ambiente(monkeypatch):
    for v in ("USAR_FILTRO_IMAGEM", "FILTRO_IMAGEM", "NITIDEZ_IMAGEM", "FILTRO_TELA_CHEIA", "RODALISO_MONITOR_ATIVO"):
        monkeypatch.delenv(v, raising=False)
    monkeypatch.setattr(agent.ia, "modo", lambda: agent.ia.REGRAS)
    agent._avisados_no_minimo.clear()
    agent.automacao_jogos.desarmar("agente")
    agent.automacao_jogos.para_desligar()


@pytest.fixture
def cena(monkeypatch):
    """Simula janela, preset e reabertura; guarda o que aconteceu."""
    c = types.SimpleNamespace(resposta=True, nivel=4, aplicados=[], perguntas=[], avisos=[], reabertos=[], sucesso=True)
    monkeypatch.setattr(agent.presets_motor, "nivel_atual", lambda j: c.nivel)
    monkeypatch.setattr(agent, "abrir_janela_confirmacao", lambda *a: (c.perguntas.append(a), c.resposta)[1])
    monkeypatch.setattr(agent, "avisar", c.avisos.append)
    monkeypatch.setattr(agent, "aplicar_preset_por_nivel",
                        lambda j, n: (c.aplicados.append((j, n)), (c.sucesso, "mensagem.", "C:\\jogo.exe"))[1])
    monkeypatch.setattr(agent, "reabrir_jogo", lambda j, e: (c.reabertos.append(e), "Reaberto.")[1])
    return c


def _telemetria(fps=24.0, **k):
    return {"telemetria": {"jogo": JOGO, "fps_atual": fps, "fps_alvo": 30.0, "cpu_usage": 50, "gpu_usage": 98, **k}}


@pytest.fixture(params=["grafo", "sequencia"])
def agente(request):
    return agent.agente_rodaliso if request.param == "grafo" else agent._SequenciaSimples()


def test_nunca_sugere_nivel_igual_ou_mais_pesado():
    for atual in range(2, 7):
        for gap in (0, 5, 15, 34.9, 35, 90):
            assert 1 <= agent.escolher_nivel(atual, gap) < atual
    assert agent.escolher_nivel(1, 80) is None
    assert agent.escolher_nivel(6, 10) == 5 and agent.escolher_nivel(6, 50) == 3


def test_aplica_so_depois_do_sim(agente, cena):
    r = agente.invoke(_telemetria())
    assert cena.aplicados == [(JOGO, NIVEIS[1])] and r["aplicado"] and cena.reabertos == ["C:\\jogo.exe"]


def test_sem_filtro_marcado_nada_e_armado(agente, cena):
    r = agente.invoke(_telemetria())
    assert agent.automacao_jogos.estado("agente") == "" and "filtro de imagem" not in r["status_final"]


def test_filtro_marcado_fica_armado_para_quando_o_jogo_abrir(agente, cena, monkeypatch):
    monkeypatch.setenv("USAR_FILTRO_IMAGEM", "True")
    monkeypatch.setenv("FILTRO_IMAGEM", "2")
    monkeypatch.setenv("NITIDEZ_IMAGEM", "0.85")
    monkeypatch.setenv("FILTRO_TELA_CHEIA", "True")
    r = agente.invoke(_telemetria())
    (a,) = agent.automacao_jogos.armados()
    assert (a["origem"], a["jogo"], a["filtro"], a["nitidez"], a["tela_cheia"]) == ("agente", JOGO, 2, 0.85, True)
    assert "witcher3.exe" in a["exes"] and "liga quando o jogo abrir" in r["status_final"]


def test_filtro_nao_e_armado_se_o_usuario_recusou(agente, cena, monkeypatch):
    monkeypatch.setenv("USAR_FILTRO_IMAGEM", "True")
    cena.resposta = False
    agente.invoke(_telemetria())
    assert agent.automacao_jogos.armados() == []


def test_valor_estranho_no_ambiente_nao_arma_nem_quebra(monkeypatch):
    monkeypatch.setenv("USAR_FILTRO_IMAGEM", "True")
    monkeypatch.setenv("FILTRO_IMAGEM", "abc")
    assert agent._armar_filtro_de_imagem(JOGO) == "" and agent.automacao_jogos.armados() == []


def test_recusa_nao_altera_nada(agente, cena):
    cena.resposta = False
    r = agente.invoke(_telemetria())
    assert not cena.aplicados and not r.get("aplicado") and "nada foi alterado" in r["status_final"]


def test_pausado_nao_mostra_janela(agente, cena, monkeypatch):
    monkeypatch.setenv("RODALISO_MONITOR_ATIVO", "False")
    agente.invoke(_telemetria())
    assert not cena.perguntas and not cena.aplicados


def test_no_nivel_minimo_avisa_uma_vez_e_indica_o_gerador(agente, cena):
    cena.nivel = 1
    for _ in range(2):
        agente.invoke(_telemetria())
    assert len(cena.avisos) == 1 and "Gerador de Quadros" in cena.avisos[0] and not cena.perguntas


def test_reabre_o_jogo_mesmo_se_o_preset_falhar(agente, cena):
    cena.sucesso = False
    r = agente.invoke(_telemetria())
    assert cena.reabertos and not r["aplicado"]


def test_explica_quando_o_limite_e_o_processador(cena):
    agent.agente_rodaliso.invoke(_telemetria(cpu_usage=99, gpu_usage=40))
    assert "processador está no limite" in cena.perguntas[0][3]


@pytest.mark.parametrize("modo", ["regras", "local", "nuvem"])
def test_sem_ia_pronta_usa_as_regras(cena, monkeypatch, modo):
    monkeypatch.setattr(agent.ia, "modo", lambda: modo)
    monkeypatch.setattr(agent.ia.ia_local, "instalada", lambda: False)
    monkeypatch.setattr(agent.ia.ia_nuvem, "chave", lambda: "")
    monkeypatch.setattr(agent.ia.ia_local.subprocess, "run", lambda *a, **k: pytest.fail("não deveria chamar a IA"))
    monkeypatch.setattr(agent.ia.ia_nuvem.urllib.request, "urlopen", lambda *a, **k: pytest.fail("usou a internet"))
    agent.agente_rodaliso.invoke(_telemetria())
    assert "alivia a placa de vídeo" in cena.perguntas[0][3] and "IA" not in cena.perguntas[0][3]


@pytest.mark.parametrize("modo, modulo", [("local", "ia_local"), ("nuvem", "ia_nuvem")])
def test_ia_recebe_so_os_fatos_e_nao_muda_o_nivel(cena, monkeypatch, modo, modulo):
    pedidos = []
    monkeypatch.setattr(agent.ia, "modo", lambda: modo)
    monkeypatch.setattr(getattr(agent.ia, modulo), "explicar", lambda t: (pedidos.append(t), "Use o Nível 6 para melhorar.")[1])
    agent.agente_rodaliso.invoke(_telemetria())
    _, nivel, _, texto = cena.perguntas[0]
    assert nivel == NIVEIS[1] and agent.ia.ASSINATURA[modo] in texto
    assert "24 FPS" in pedidos[0] and ":\\" not in pedidos[0]


def test_nao_fecha_o_jogo_se_nao_ha_arquivo_para_alterar(monkeypatch):
    monkeypatch.setattr(tools.presets_motor, "localizar", lambda j: [])
    monkeypatch.setattr(tools, "fechar_jogo", lambda j: pytest.fail("fechou o jogo à toa"))
    ok, msg, exe = tools.aplicar_preset_por_nivel(JOGO, NIVEIS[0])
    assert not ok and "não foi fechado" in msg and exe is None


def test_fechar_jogo_de_verdade(monkeypatch, tmp_path):
    """Fecha um processo nosso (a janela de teste) como se fosse o jogo."""
    import os
    import subprocess
    import time
    from caminhos import recurso
    exe = recurso("native", "teste", "janela_teste.exe")
    if not os.path.isfile(exe) or os.environ.get("CI"):
        pytest.skip("sem janela de teste")
    monkeypatch.setitem(tools.JOGOS[JOGO], "processos", ("janela_teste.exe",))
    p = subprocess.Popen([exe, "30", "320", "200", "30"])
    time.sleep(1.5)
    fechou, caminho = tools.fechar_jogo(JOGO, espera=5)
    assert fechou and p.poll() is not None and os.path.samefile(caminho, exe)
