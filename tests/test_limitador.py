"""Limitador de FPS: o que é gravado no RivaTuner e, principalmente, o que é devolvido depois.
Usa um RivaTuner de mentira: os testes não mexem nos perfis de quem os roda."""
import pytest

import caminhos
import gerador_quadros as gq
import limitador_fps as lf


class RtssFalso:
    pasta = "nao-existe"

    def __init__(self, **perfis):
        self.perfis = {"": 30, **{f"{n}.exe": v for n, v in perfis.items()}}

    def existe(self, exe):
        return exe in self.perfis

    def ler(self, exe):
        return self.perfis.get(exe, self.perfis[""])

    def gravar(self, exe, fps):
        self.perfis[exe] = fps

    def apagar(self, exe):
        self.perfis.pop(exe, None)


@pytest.fixture(autouse=True)
def dados(tmp_path, monkeypatch):
    monkeypatch.setattr(caminhos, "DADOS", str(tmp_path))
    return tmp_path


def test_jogo_sem_perfil_volta_a_nao_ter_perfil():
    r = RtssFalso()
    lf.limitar("jogo.exe", 30, r, abrir=False)
    assert r.perfis["jogo.exe"] == 30 and lf.limitados() == ["jogo.exe"]
    assert lf.restaurar(rtss=r)
    assert "jogo.exe" not in r.perfis and lf.limitados() == []


def test_limite_que_o_usuario_ja_tinha_e_devolvido_mesmo_apos_varias_trocas():
    r = RtssFalso(jogo=72)
    for fps in (30, 20, 45):
        lf.limitar("jogo.exe", fps, r, abrir=False)
    assert r.perfis["jogo.exe"] == 45
    lf.restaurar("jogo.exe", r)
    assert r.perfis["jogo.exe"] == 72


def test_protege_o_proprio_programa_do_limite_geral_e_devolve():
    r = RtssFalso()
    lf.proteger_programa(r, "RodaLiso.exe")
    assert r.perfis["RodaLiso.exe"] == 0 and r.perfis[""] == 30  # o limite geral do usuário não é tocado
    lf.restaurar(rtss=r)
    assert "RodaLiso.exe" not in r.perfis


@pytest.mark.parametrize("exe", ["explorer.exe", "RodaLiso.exe", "", "..\\jogo.exe", "jogo.bat", "a/b.exe"])
def test_recusa_programas_que_nao_sao_jogo(exe):
    with pytest.raises(lf.ErroLimite):
        lf.limitar(exe, 30, RtssFalso(), abrir=False)


@pytest.mark.parametrize("fps", [0, 5, 100000])
def test_recusa_limites_absurdos(fps):
    with pytest.raises(lf.ErroLimite):
        lf.limitar("jogo.exe", fps, RtssFalso(), abrir=False)


def test_estado_corrompido_nao_quebra(dados):
    (dados / "rodaliso_limite.json").write_text("[1,2", encoding="utf-8")
    assert lf.limitados() == [] and not lf.restaurar(rtss=RtssFalso())


@pytest.mark.parametrize("hz,mult,fps", [(60, 2, 30), (60, 3, 20), (60, 4, 15), (60, 0, 30), (144, 2, 72),
                                         (60, 1, 0), (30, 4, 15)])
def test_limite_automatico_segue_o_monitor(hz, mult, fps):
    assert lf.limite_automatico(hz, mult) == fps


def test_lista_de_limites_traz_os_valores_pedidos_e_o_digitado():
    nomes = gq.nomes_dos_limites(75)
    assert [v for v in nomes.values() if v and v > 0] == [20, 30, 40, 45, 60, 75, 90]
    assert nomes["Não travar"] == 0 and nomes["Outro valor..."] is None and list(nomes.values())[0] == -1


@pytest.mark.parametrize("gravado,esperado", [(60, 60), (0, 0), (-1, -1), (7, -1), (99999, -1), ("30", -1), (None, -1)])
def test_preferencia_de_limite_invalida_volta_ao_automatico(dados, gravado, esperado):
    import json
    (dados / "rodaliso_gerador.json").write_text(json.dumps({
        "atalho": [1, 66], "usar_atalho": True, "mult": "3x", "modo": "Qualidade", "nitidez": "Alta",
        "confirmados": [], "limite": gravado}), encoding="utf-8")
    p = gq.ler_preferencias()
    assert p["limite"] == esperado and p["mult"] == "3x" and p["tela_cheia"] and p["contador"]
