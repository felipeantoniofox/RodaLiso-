"""Vigia de jogos: só olha os nomes pedidos, separa início de jogo do que já estava aberto e atende os filtros armados."""
import time

import automacao_jogos as aj


def test_rastreador_ignora_o_que_ja_estava_aberto_e_avisa_do_novo():
    r = aj.Rastreador()
    assert r.novos({(1, 1.0): "jogo.exe"}, {"jogo.exe"}) == []                  # já estava aberto
    assert r.novos({(1, 1.0): "jogo.exe"}, {"jogo.exe"}) == []
    assert r.novos({(1, 1.0): "jogo.exe", (2, 5.0): "jogo.exe"}, {"jogo.exe"}) == [((2, 5.0), "jogo.exe")]
    assert r.novos({(1, 1.0): "jogo.exe", (2, 5.0): "jogo.exe"}, {"jogo.exe"}) == []   # avisa uma vez só
    assert r.novos({}, {"jogo.exe"}) == []                                       # fechou
    assert r.novos({(3, 9.0): "jogo.exe"}, {"jogo.exe"}) == [((3, 9.0), "jogo.exe")]   # abriu de novo


def test_rastreador_perfil_criado_com_o_jogo_aberto_nao_incomoda():
    r = aj.Rastreador()
    assert r.novos({}, {"a.exe"}) == []
    achados = {(1, 1.0): "a.exe", (2, 2.0): "b.exe"}
    # a.exe abriu agora (vale); b.exe entrou na lista com o jogo já aberto (não vale)
    assert r.novos(achados, {"a.exe", "b.exe"}) == [((1, 1.0), "a.exe")]
    assert r.novos(achados, {"a.exe", "b.exe"}) == []


def test_rastreador_pid_reaproveitado_conta_como_jogo_novo():
    r = aj.Rastreador()
    r.novos({}, {"a.exe"})
    assert r.novos({(7, 1.0): "a.exe"}, {"a.exe"}) == [((7, 1.0), "a.exe")]
    assert r.novos({(7, 99.0): "a.exe"}, {"a.exe"}) == [((7, 99.0), "a.exe")]  # mesmo pid, outro início


def test_vigia_so_procura_o_que_foi_pedido_e_nao_faz_nada_sem_lista():
    chamadas = []

    def falso(nomes):
        chamadas.append(set(nomes))
        return {(1, 1.0): "a.exe"}

    v = aj.Vigia(falso, intervalo=0.05)
    v.observar([])
    time.sleep(0.2)
    assert chamadas == [] and v.ultimo(["a.exe"]) is None                       # sem lista, nada é verificado
    v.observar(["A.exe"])
    fim = time.time() + 2
    while v.ultimo(["a.exe"]) is None and time.time() < fim:
        time.sleep(0.02)
    assert v.ultimo(["a.exe"]) == {(1, 1.0): "a.exe"} and chamadas[0] == {"a.exe"}
    assert v.ultimo(["a.exe", "b.exe"]) is None                                 # b.exe ainda não foi procurado
    v.observar([])
    assert v.ultimo(["a.exe"]) is None
    v.parar()


def test_vigia_sobrevive_a_erro_ao_listar_processos():
    estado = {"n": 0}

    def quebra(nomes):
        estado["n"] += 1
        if estado["n"] == 1:
            raise RuntimeError("acesso negado")
        return {(1, 1.0): "a.exe"}

    v = aj.Vigia(quebra, intervalo=0.05)
    v.observar(["a.exe"])
    fim = time.time() + 2
    while v.ultimo(["a.exe"]) is None and time.time() < fim:
        time.sleep(0.02)
    assert v.ultimo(["a.exe"]) == {(1, 1.0): "a.exe"}
    v.parar()


def test_filtros_armados():
    for o in ("agente", "empurrao"):
        aj.desarmar(o)
    aj.para_desligar()
    aj.armar("agente", "Witcher", ["Witcher3.exe"], 1, 0.55)
    [a] = aj.armados()
    assert a["exes"] == {"witcher3.exe"} and a["filtro"] == 1 and aj.estado("agente").startswith("Aguardando")
    aj.marcar_tratado("agente", (1, 1.0))
    assert aj.armados()[0]["tratados"] == {(1, 1.0)}
    aj.armar("agente", "Witcher", ["witcher3.exe"], 2, 0.85)                   # armar de novo recomeça
    assert aj.armados()[0]["tratados"] == set() and aj.armados()[0]["filtro"] == 2
    aj.definir_estado("agente", "Ligado.")
    assert aj.estado("agente") == "Ligado."
    assert aj.desarmar("agente") and not aj.desarmar("agente")
    assert aj.armados() == [] and aj.estado("agente") == "" and aj.para_desligar() == {"agente"}
    assert aj.para_desligar() == set()
