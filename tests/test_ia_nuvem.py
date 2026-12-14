"""IA na nuvem: chave cifrada, só sai o texto das regras e qualquer falha cai no texto das regras."""
import http.server
import json
import os
import threading

import pytest

import ia
import ia_nuvem as n
from caminhos import dado

CHAVE = "gsk_" + "a1B2" * 12          # inventada
ORIGINAL = "GTA V está com 22 FPS e a meta é 30. A placa de vídeo está em 98% de uso. Nível 2 alivia a placa de vídeo."
BOA = "O GTA V está com 22 FPS, abaixo da meta de 30, e o nível 2 alivia a placa de vídeo."


@pytest.fixture
def servidor(monkeypatch):
    estado = {"codigo": 200, "texto": BOA, "pedidos": []}

    class Groq(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            corpo = self.rfile.read(int(self.headers["Content-Length"])).decode()
            estado["pedidos"].append((self.headers, corpo))
            self.send_response(estado["codigo"])
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": estado["texto"]}}]}).encode()
                             if estado["texto"] is not None else b"lixo")

        def log_message(self, *a):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), Groq)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(n, "URL", f"http://127.0.0.1:{s.server_port}/")
    n.guardar_chave(CHAVE)
    yield estado
    n.guardar_chave("")
    s.shutdown()
    s.server_close()


def test_chave_fica_cifrada_e_pode_ser_apagada():
    n.guardar_chave(CHAVE)
    with open(dado("rodaliso_chave_ia.bin"), "rb") as f:
        assert CHAVE.encode() not in f.read()
    assert n.chave() == CHAVE
    n.guardar_chave("")
    assert n.chave() == "" and not os.path.exists(dado("rodaliso_chave_ia.bin"))


def test_le_a_chave_de_um_api_env():
    assert n.extrair_chave(f"GROQ_API_KEY={CHAVE}\r\nGROQ_MODEL=x") == CHAVE
    assert n.extrair_chave(f' "{CHAVE}" ') == CHAVE
    assert n.extrair_chave("sk-outra-empresa") == "" and n.extrair_chave("") == ""


def test_envia_so_o_texto_das_regras(servidor):
    assert n.explicar(ORIGINAL) == BOA
    cabecalho, corpo = servidor["pedidos"][0]
    mensagens = json.loads(corpo)["messages"]
    assert mensagens[1]["content"] == n.PEDIDO + ORIGINAL and len(mensagens) == 2
    assert os.environ["USERNAME"].lower() not in (corpo + str(cabecalho)).lower() if os.environ.get("USERNAME") else True


@pytest.mark.parametrize("codigo, texto", [
    (401, BOA), (429, BOA), (500, BOA), (200, None), (200, "O GTA V vai para 60 FPS com o nível 2 na placa de vídeo.")])
def test_falha_ou_resposta_ruim_cai_nas_regras(servidor, codigo, texto, capsys):
    servidor.update(codigo=codigo, texto=texto)
    assert n.explicar(ORIGINAL) == ""
    assert CHAVE not in capsys.readouterr().out


def test_sem_internet(monkeypatch):
    n.guardar_chave(CHAVE)
    monkeypatch.setattr(n, "URL", "http://127.0.0.1:1/")
    assert n.explicar(ORIGINAL) == ""
    with pytest.raises(n.ErroNuvem, match="internet"):
        n.testar(CHAVE)
    n.guardar_chave("")


def test_escolha_vem_desligada_e_fica_salva():
    if os.path.exists(dado("rodaliso_ia.json")):
        os.remove(dado("rodaliso_ia.json"))
    assert ia.modo() == ia.REGRAS and ia.explicar(ORIGINAL) == ""
    ia.definir_modo(ia.NUVEM)
    assert ia.modo() == ia.NUVEM and not ia.pronta(ia.NUVEM) and ia.explicar(ORIGINAL) == ""
    with open(dado("rodaliso_ia.json"), "w") as f:
        f.write('{"ligada": true}')           # formato antigo
    assert ia.modo() == ia.REGRAS
