"""Perfis de jogo: validação, arquivo e regras de nome e processo."""
import json

import pytest

import perfis_jogo as pj
from caminhos import dado

VALIDOS = {"mult": {"2x", "3x"}, "modo": {"Desempenho", "Qualidade"}, "nitidez": {"Desligada", "Média"},
           "filtro": {"Padrão", "AMD FSR 1"}}


def limite_ok(v):
    return v in (-1, 0) or 20 <= v <= 240


def perfil(nome="MW3", exe="iw5mp.exe", **resto):
    p = {"nome": nome, "exe": exe, "mult": "2x", "modo": "Desempenho", "nitidez": "Média", "filtro": "AMD FSR 1",
         "limite": -1, "tela_cheia": True, "contador": False, "avisar": True}
    return {**p, **resto}


@pytest.mark.parametrize("texto,esperado", [
    ("iw5mp.exe", "iw5mp.exe"), ("  IW5MP.EXE ", "iw5mp.exe"),
    (r'"C:\Jogos\Call of Duty MW3\iw5mp.exe"', "iw5mp.exe"), ("D:/Steam/jogo.exe", "jogo.exe"),
    ("iw5mp", ""), ("", ""), (None, ""), ("a" * 80 + ".exe", ""), ("jogo.exe.bat", ""), ("explorer.exe", ""),
    ("RodaLiso.exe", ""), ("jogo;calc.exe", ""),
])
def test_nome_do_processo(texto, esperado):
    assert pj.exe_valido(texto) == esperado


def test_limpar_aceita_o_certo_e_recusa_o_estragado():
    assert pj.limpar(perfil(), VALIDOS, limite_ok) == perfil()
    assert pj.limpar(perfil(nome="  A   B  "), VALIDOS, limite_ok)["nome"] == "A B"
    for ruim in (perfil(mult="9x"), perfil(filtro="X"), perfil(limite=5), perfil(limite=True), perfil(limite="30"),
                 perfil(nome=""), perfil(exe="nada"), {"nome": "x"}, "texto", None):
        assert pj.limpar(ruim, VALIDOS, limite_ok) == {}
    assert pj.limpar(perfil(avisar="sim"), VALIDOS, limite_ok)["avisar"] is True   # só "false" desliga


def test_guarda_e_le_e_ignora_arquivo_estragado():
    assert pj.carregar(VALIDOS, limite_ok) == []
    lista = [perfil(), perfil("Outro", "outro.exe", avisar=False)]
    pj.guardar(lista)
    assert pj.carregar(VALIDOS, limite_ok) == lista
    with open(dado("rodaliso_perfis.json"), "w", encoding="utf-8") as f:
        json.dump({"perfis": [perfil(), {"lixo": 1}, perfil("Ruim", "ruim.exe", modo="?")]}, f)
    assert pj.carregar(VALIDOS, limite_ok) == [perfil()]
    with open(dado("rodaliso_perfis.json"), "w", encoding="utf-8") as f:
        f.write("{não é json")
    assert pj.carregar(VALIDOS, limite_ok) == []


def test_salvar_substitui_o_mesmo_nome_e_barra_processo_repetido():
    lista, erro = pj.salvar([], perfil())
    assert erro == "" and len(lista) == 1
    lista, erro = pj.salvar(lista, perfil("mw3", "iw5mp.exe", mult="3x"))   # mesmo nome: substitui
    assert erro == "" and len(lista) == 1 and lista[0]["mult"] == "3x"
    outra, erro = pj.salvar(lista, perfil("Cópia", "iw5mp.exe"))            # outro nome, mesmo processo
    assert "já usa o processo" in erro and outra == lista
    lista, erro = pj.salvar(lista, perfil("Batman", "batman.exe"))
    assert erro == "" and [p["nome"] for p in lista] == ["Batman", "mw3"]   # em ordem alfabética
    cheia = [perfil(f"J{i}", f"j{i}.exe") for i in range(pj.MAX_PERFIS)]
    assert "limite" in pj.salvar(cheia, perfil("Novo", "novo.exe"))[1]
    assert pj.salvar(cheia, perfil("J0", "j0.exe", mult="3x"))[1] == ""     # editar um existente continua valendo


def test_excluir_e_buscas():
    lista = [perfil(), perfil("Batman", "batman.exe")]
    assert pj.com_exe(lista, "batman.exe")["nome"] == "Batman" and pj.com_exe(lista, "x.exe") is None
    assert pj.com_nome(lista, "MW3")["exe"] == "iw5mp.exe"
    assert [p["nome"] for p in pj.excluir(lista, "mw3")] == ["Batman"]


def test_resumo_diz_o_que_o_perfil_faz():
    assert "2x" in pj.resumo(perfil()) and "tela cheia" in pj.resumo(perfil())
    assert "não travado" in pj.resumo(perfil(limite=0)) and "travado em 30" in pj.resumo(perfil(limite=30))
