"""Motor de presets. Os arquivos de exemplo abaixo foram escritos à mão para o teste: não vêm de jogo nenhum."""
import json
import os
import stat

import pytest

import presets_motor as motor
from presets_jogos import JOGOS, NIVEIS

W3, GTA, CP, AC4 = "The Witcher 3 2015", "GTA V", "Cyberpunk 2077", "Assassin's Creed IV Black Flag"

INI_W3 = ("; comentário do usuário\r\n[Viewport]\r\nVSync=true\r\nResolution=\"2560x1440\"\r\n"
          "[Localization]\r\nTextLanguage=PL\r\n[PostProcess]\r\nAllowBloom=true\r\n[Engine]\r\nLimitFPS=60\r\n"
          "[Rendering]\r\nGrassDensity=1600\r\nMaxCascadeCount=3\r\nDecalsChance=1\r\nTextureMemoryBudget=800\r\n\r\n")
INI_DX12 = ("[Viewport]\nResolution=\"1920x1080\"\n[Rendering]\nGrassDensity=1400\nMaxSpotShadowSize=1024\n"
            "SSREnabled=true\nMeshLODDistanceScale=0.5\n[Engine]\nLimitFPS=0\n")
XML_GTA = ('<?xml version="1.0" encoding="UTF-8"?>\r\n<Settings>\r\n  <graphics>\r\n    <ShadowQuality value="3" />\r\n'
           '    <MSAA value="8" />\r\n    <CityDensity value="1.000000" />\r\n  </graphics>\r\n  <video>\r\n'
           '    <ScreenWidth value="2560" />\r\n    <VSync value="1" />\r\n  </video>\r\n'
           '  <VideoCardDescription>Placa do Usuario</VideoCardDescription>\r\n</Settings>')
JSON_CP = json.dumps({"version": 1, "data": [
    {"group_name": "/graphics/advanced", "options": [
        {"name": "AmbientOcclusion", "type": "string_list", "is_dynamic": False, "value": "High", "index": 3,
         "default_index": 1, "values": ["Off", "Low", "Medium", "High"]},
        {"name": "LODPreset", "type": "string_list", "is_dynamic": False, "value": "X", "index": 0, "values": ["X", "Y"]},
        {"name": "ContactShadows", "type": "bool", "value": True, "default_value": True}]},
    {"group_name": "/video/display", "options": [
        {"name": "MaximumFPS_OnOff", "type": "bool", "value": False},
        {"name": "MaximumFPS_Value", "type": "int", "value": 60, "min_value": 10, "max_value": 240},
        {"name": "Resolution", "type": "string_list", "is_dynamic": True, "value": "1x1", "index": 0}]}]}, indent=4)


@pytest.fixture
def pc(tmp_path, monkeypatch):
    """Um "PC" de mentira com os jogos configurados."""
    docs, local = tmp_path / "Docs", tmp_path / "Local"
    arquivos = {
        docs / "The Witcher 3" / "user.settings": INI_W3,
        docs / "The Witcher 3" / "dx12user.settings": INI_DX12,
        docs / "Rockstar Games" / "GTA V" / "settings.xml": XML_GTA,
        local / "CD Projekt Red" / "Cyberpunk 2077" / "UserSettings.json": JSON_CP,
        docs / "Assassin's Creed IV Black Flag" / "Assassin4.ini":
            "[Graphics_DX11]\nShadowQuality=4\nAdapterVendorID=1\n[Input]\nSelectedInput=Controle\n",
    }
    for caminho, texto in arquivos.items():
        caminho.parent.mkdir(parents=True, exist_ok=True)
        caminho.write_bytes(texto.encode())
    monkeypatch.setattr(motor, "pasta_documentos", lambda: str(docs))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(motor, "dado", lambda *p: _dado(tmp_path / "dados", *p))
    monkeypatch.setattr(motor, "_jogo_aberto", lambda j: False)
    return {os.path.basename(c): c for c in arquivos}


def _dado(base, *partes):
    caminho = os.path.join(str(base), *partes)
    os.makedirs(os.path.dirname(caminho), exist_ok=True)
    return caminho


def test_tabela_completa():
    for nome, jogo in JOGOS.items():
        for arquivo in jogo["arquivos"]:
            for chave, valores in arquivo.get("opcoes", {}).items():
                assert len(valores) == 6, (nome, chave)


def test_tabela_nao_tem_dado_pessoal_nem_de_hardware():
    proibidas = ("resolution", "screenwidth", "screenheight", "adapter", "language", "videocard", "vendorid",
                 "deviceid", "button", "hasseen", "dlcenabled", "displaywidth", "difficulty")
    for jogo in JOGOS.values():
        for arquivo in jogo["arquivos"]:
            for _, opcao in (arquivo.get("opcoes") or arquivo["relativo"]):
                if opcao not in ("PCFidelityFXResolution", "CascadedShadowsResolution", "DistantShadowsResolution",
                                 "VolumetricFogResolution"):
                    assert not any(p in opcao.lower() for p in proibidas), opcao


@pytest.mark.parametrize("jogo", [W3, GTA, CP, AC4])
@pytest.mark.parametrize("nivel", NIVEIS)
def test_aplicar_e_reverter_devolve_byte_a_byte(pc, jogo, nivel):
    antes = {n: c.read_bytes() for n, c in pc.items()}
    ok, msg = motor.aplicar(jogo, nivel, 30)
    assert ok, msg
    assert motor.estado(jogo)["nivel"] == nivel
    mudou = [n for n, c in pc.items() if c.read_bytes() != antes[n]]
    assert mudou and set(mudou) <= {a["nome"] for a in JOGOS[jogo]["arquivos"]}
    ok, msg = motor.reverter(jogo)
    assert ok, msg
    assert {n: c.read_bytes() for n, c in pc.items()} == antes
    assert motor.estado(jogo) is None


def test_preserva_o_que_e_do_usuario(pc):
    motor.aplicar(W3, 0, 30)
    t = pc["user.settings"].read_bytes().decode()
    assert "; comentário do usuário\r\n" in t and 'Resolution="2560x1440"' in t and "TextLanguage=PL" in t
    assert "GrassDensity=200\r\n" in t and "VSync=false" in t and "LimitFPS=30" in t and "AllowBloom=true" in t
    assert "\n" not in t.replace("\r\n", "")  # fim de linha mantido
    motor.aplicar(GTA, 0)
    t = pc["settings.xml"].read_text()
    assert "Placa do Usuario" in t and 'ScreenWidth value="2560"' in t and 'MSAA value="0"' in t


def test_backup_e_sempre_o_original_mesmo_trocando_de_nivel(pc):
    original = pc["user.settings"].read_bytes()
    for nivel in (0, 5, 2):
        assert motor.aplicar(W3, nivel)[0]
    motor.reverter(W3)
    assert pc["user.settings"].read_bytes() == original


def test_trocar_de_nivel_da_o_mesmo_resultado_que_aplicar_direto(pc):
    motor.aplicar(W3, 5)
    direto = [pc[n].read_bytes() for n in ("user.settings", "dx12user.settings")]
    motor.aplicar(W3, 0)
    motor.aplicar(W3, 5)
    assert [pc[n].read_bytes() for n in ("user.settings", "dx12user.settings")] == direto


def test_dx12_nunca_fica_mais_pesado_que_o_original(pc):
    for nivel in range(6):
        motor.aplicar(W3, nivel)
        v = motor._ler_opcoes("ini", pc["dx12user.settings"].read_text())
        assert int(v[("Rendering", "GrassDensity")]) < 1400
        assert int(v[("Rendering", "MaxSpotShadowSize")]) in (256, 512)
        assert v[("Rendering", "MeshLODDistanceScale")] == "0.5"  # já era mais leve que o piso
        assert v[("Engine", "LimitFPS")] == "0"  # sem pedir limite, não mexe


def test_cyberpunk_so_grava_valor_aceito_e_acerta_o_indice(pc):
    motor.aplicar(CP, 0, 40)
    d = json.loads(pc["UserSettings.json"].read_text())
    o = {x["name"]: x for g in d["data"] for x in g["options"]}
    assert (o["AmbientOcclusion"]["value"], o["AmbientOcclusion"]["index"]) == ("Off", 0)
    assert o["LODPreset"]["value"] == "X"  # "Low" não está na lista do arquivo: não grava
    assert o["ContactShadows"]["value"] is False
    assert (o["MaximumFPS_OnOff"]["value"], o["MaximumFPS_Value"]["value"]) == (True, 40)
    assert o["Resolution"]["value"] == "1x1"


def test_jogo_aberto_nao_altera(pc, monkeypatch):
    monkeypatch.setattr(motor, "_jogo_aberto", lambda j: True)
    antes = pc["user.settings"].read_bytes()
    ok, msg = motor.aplicar(W3, 0)
    assert not ok and "Feche" in msg and pc["user.settings"].read_bytes() == antes


@pytest.mark.parametrize("conteudo", [b"", b"\x00\x01lixo", b"{}"])
def test_arquivo_corrompido_e_recusado(pc, conteudo):
    for nome, jogo in (("settings.xml", GTA), ("UserSettings.json", CP), ("Assassin4.ini", AC4)):
        pc[nome].write_bytes(conteudo)
        ok, _ = motor.aplicar(jogo, 0)
        assert not ok and pc[nome].read_bytes() == conteudo


def test_sem_o_jogo(pc):
    pc["settings.xml"].unlink()
    ok, msg = motor.aplicar(GTA, 0)
    assert not ok and "settings.xml" in msg
    assert not motor.reverter(GTA)[0]


def test_somente_leitura_continua_somente_leitura(pc):
    c = pc["settings.xml"]
    os.chmod(c, stat.S_IREAD)
    assert motor.aplicar(GTA, 0)[0]
    assert not os.stat(c).st_mode & stat.S_IWRITE and 'MSAA value="0"' in c.read_text()
    os.chmod(c, stat.S_IWRITE)


def test_falha_no_segundo_arquivo_desfaz_o_primeiro(pc, monkeypatch):
    antes = pc["user.settings"].read_bytes()
    gravar = motor._gravar_no_jogo

    def falha(caminho, dados):
        if caminho.endswith("dx12user.settings"):
            raise PermissionError
        gravar(caminho, dados)
    monkeypatch.setattr(motor, "_gravar_no_jogo", falha)
    assert not motor.aplicar(W3, 0)[0]
    assert pc["user.settings"].read_bytes() == antes


def test_codificacoes_ida_e_volta():
    for dados in (b"\xff\xfe" + "[a]\r\nx=ç".encode("utf-16-le"), b"\xef\xbb\xbf[a]\nx=1", "[a]\nx=ç".encode("latin-1")):
        assert motor._codificar(*motor._decodificar(dados)) == dados


def test_previa_nao_grava(pc):
    antes = pc["user.settings"].read_bytes()
    p = motor.previa(W3, 0)
    assert len(p) == 2 and ("Rendering", "GrassDensity", "1600", "200") in p[0][2]
    assert pc["user.settings"].read_bytes() == antes


def test_arquivo_manual_com_nome_errado(pc, tmp_path):
    outro = tmp_path / "documento.txt"
    outro.write_text("importante=1")
    with pytest.raises(motor.ErroPreset):
        motor.definir_caminho_manual(W3, str(outro))


@pytest.mark.parametrize("nivel", range(6))
def test_nivel_atual_reconhece_o_preset(pc, nivel):
    motor.aplicar(W3, nivel)
    assert motor.nivel_atual(W3) == nivel + 1
