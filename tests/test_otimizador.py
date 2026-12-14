"""Otimizador de SO com um Registro de mentira: aplicar e reverter deixam tudo como estava."""
import pytest

import otimizador_so as so


@pytest.fixture
def reg(monkeypatch):
    dados, servicos = {}, {"WSAIFabricSvc": {"existe": True, "start": 3, "atrasado": False}}
    r = type("R", (), {"dados": dados, "servicos": servicos, "ucpd": False, "abertos": [], "onedrive": True})()

    def escrever(h, s, n, v, t):
        if r.ucpd and "Dsh" in s:
            raise PermissionError(5, "Acesso negado")
        dados[h, s, n] = (v, t)
    monkeypatch.setattr(so, "ler_reg", lambda h, s, n: {"existia": True, "valor": dados[h, s, n][0],
                                                        "regtype": dados[h, s, n][1]} if (h, s, n) in dados
                        else {"existia": False})
    monkeypatch.setattr(so, "escrever_reg", escrever)
    monkeypatch.setattr(so, "apagar_reg", lambda h, s, n: dados.pop((h, s, n), None))
    monkeypatch.setattr(so, "_estado_svc", lambda n: dict(servicos.get(n, {"existe": False})))
    monkeypatch.setattr(so, "_sc_config", lambda n, s, a=False: servicos[n].update(start=s, atrasado=a))
    monkeypatch.setattr(so.subprocess, "run", lambda *a, **k: pytest.fail(f"comando inesperado: {a}")
                        if a[0][0] != "sc" else None)
    monkeypatch.setattr(so, "_fechar_apps", lambda *a: None)
    monkeypatch.setattr(so, "_abrir", r.abertos.append)
    monkeypatch.setattr(so, "_onedrive_instalado", lambda: r.onedrive)
    monkeypatch.setattr(so, "_PACOTES", {"microsoftwindows.client.webexperience"})
    so.salvar_backup({"versao": 2, "opcoes": {}})
    return r


def test_nenhum_item_desinstala():
    for oid, op in so.OPCOES.items():
        assert {a["tipo"] for a in op["acoes"]} <= {"reg", "svc", "loja_db", "fechar", "widgets"}, oid
    assert {"onedrive", "ai", "widgets"} <= set(so.OPCOES)


@pytest.mark.parametrize("oid", ["widgets", "onedrive", "ai"])
def test_aplicar_e_reverter_volta_igual(reg, oid):
    reg.dados["HKLM", r"SOFTWARE\Policies\WindowsNotepad", "DisableAIFeatures"] = (0, 4)
    antes, serv = dict(reg.dados), {k: dict(v) for k, v in reg.servicos.items()}
    assert so.aplicar_opcao(oid) == (True, "aplicado e confirmado", [])
    assert so.estado_opcao(so.OPCOES[oid]) == "ativo" and reg.dados != antes
    assert so.reverter_opcao(oid)[0]
    assert reg.dados == antes and reg.servicos == serv and not so.carregar_backup()["opcoes"]


def test_widgets_protegidos_pelo_windows_pedem_o_clique(reg):
    reg.ucpd = True
    ok, msg, avisos = so.aplicar_opcao("widgets")
    assert ok and "clique" in msg and avisos and reg.abertos == ["ms-settings:taskbar"]
    botao = so._WIDGETS_BOTAO
    reg.dados[botao] = (0, 4)                                  # o usuário desligou a chave
    assert so.estado_opcao(so.OPCOES["widgets"]) == "ativo"
    ok, _, avisos = so.reverter_opcao("widgets")
    assert ok and "ligue" in avisos[0]


def test_snapshot_antigo_de_remocao_ainda_reinstala(reg, monkeypatch):
    chamados = []
    reg.onedrive = False
    monkeypatch.setattr(so, "_reinstalar_onedrive", lambda: (chamados.append(1), setattr(reg, "onedrive", True)))
    so.salvar_backup({"versao": 2, "opcoes": {"onedrive": {"aplicado_em": "x", "antes": [
        {"tipo": "onedrive", "instalado": True}]}}})
    assert so.reverter_opcao("onedrive")[0] and chamados == [1] and not so.carregar_backup()["opcoes"]


def test_snapshot_antigo_nao_atrapalha_o_novo(reg):
    so.salvar_backup({"versao": 2, "opcoes": {"onedrive": {"aplicado_em": "x", "antes": [
        {"tipo": "onedrive", "instalado": True}]}}})
    so.aplicar_opcao("onedrive")
    assert so.reverter_opcao("onedrive")[0] and not reg.dados
