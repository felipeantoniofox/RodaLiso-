"""Apps em 2º plano: desligado por padrão e só fecha o que realmente ficou sem janela."""
import types

import pytest

import segundo_plano as sp


@pytest.fixture
def cena(monkeypatch):
    c = types.SimpleNamespace(agora=1000.0, janelas=[], procs=[types.SimpleNamespace(pid=10)], bytes=0, idade=500,
                              auto=False, fechados=[], avisos=[])
    monkeypatch.setattr(sp.time, "monotonic", lambda: c.agora)
    monkeypatch.setattr(sp, "_janelas", lambda: c.janelas)
    monkeypatch.setattr(sp, "_processos", lambda apps: {e: c.procs for e in apps if c.procs})
    monkeypatch.setattr(sp, "_medir", lambda p: (115, c.bytes, c.idade))
    monkeypatch.setattr(sp, "_automatizado", lambda p: c.auto)
    monkeypatch.setattr(sp, "_encerrar", lambda e, p: (c.fechados.append(e), True)[1])
    v = sp.Vigia(c.avisos.append)
    v._apps = {"chrome.exe"}

    def passar(segundos, por_s=0):
        for _ in range(int(segundos / 2)):
            c.agora += 2
            c.bytes += por_s * 2
            v._verificar(v._parar)
    c.passar = passar
    return c


def test_vem_desligado_e_guarda_a_escolha():
    assert sp.carregar()["ativo"] is False and "discord.exe" not in sp.carregar()["apps"]
    sp.salvar(True, ["chrome.exe", "explorer.exe"])
    assert sp.carregar() == {"ativo": True, "apps": ["chrome.exe"]}  # só aceita apps da lista
    sp.salvar(False, [])


def test_lista_nao_tem_nada_perigoso():
    from otimizador_recursos import PROTEGIDOS
    assert not set(sp.APPS) & PROTEGIDOS and not any("steam" in a for a in sp.APPS)


def test_fecha_so_depois_da_espera(cena):
    cena.passar(sp.ESPERA_S - 2)
    assert not cena.fechados
    cena.passar(6)
    assert cena.fechados == ["chrome.exe"] and "115 MB" in cena.avisos[0]


def test_janela_aberta_reinicia_a_espera(cena):
    cena.passar(sp.ESPERA_S - 4)
    cena.janelas = [(1, 10, True)]
    cena.passar(60)
    cena.janelas = [(1, 10, False)]
    cena.passar(sp.ESPERA_S - 4)
    assert not cena.fechados


@pytest.mark.parametrize("campo,valor", [("idade", 5), ("auto", True)])
def test_nao_fecha_app_abrindo_ou_automatizado(cena, campo, valor):
    setattr(cena, campo, valor)
    cena.passar(120)
    assert not cena.fechados


def test_nao_fecha_durante_download(cena):
    cena.passar(120, por_s=1_000_000)
    assert not cena.fechados
    cena.passar(sp.ESPERA_S + 6)
    assert cena.fechados


def test_app_com_processo_protegido_fica_de_fora(monkeypatch):
    p = [types.SimpleNamespace(pid=i, info={"name": "chrome.exe"}, is_running=lambda: True) for i in (1, 2)]
    monkeypatch.setattr(sp.psutil, "process_iter", lambda a: p)
    monkeypatch.setattr(sp, "_eh_protegido", lambda q, n: q.pid == 2)
    assert sp._processos({"chrome.exe"}) == {}
