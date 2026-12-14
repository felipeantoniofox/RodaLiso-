"""Download do modelo: continua depois de uma queda e nunca aceita arquivo errado. Servidor local, sem internet."""
import hashlib
import http.server
import os
import sys
import threading

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "ferramentas"))
import baixar_ia as b  # noqa: E402

DADOS = os.urandom(5_000_000)
SHA = hashlib.sha256(DADOS).hexdigest()


@pytest.fixture
def servidor():
    estado = {"quedas": 2, "range": True, "pedidos": []}

    class S(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            faixa = self.headers.get("Range")
            estado["pedidos"].append(faixa)
            ini = int(faixa.split("=")[1].rstrip("-")) if faixa and estado["range"] else 0
            resto = DADOS[ini:]
            self.send_response(206 if ini else 200)
            self.send_header("Content-Length", str(len(resto)))
            self.end_headers()
            if estado["quedas"]:
                estado["quedas"] -= 1
                resto = resto[:2_000_000]       # anuncia tudo, manda um pedaço e desliga
            self.wfile.write(resto)

        def log_message(self, *a):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), S)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    estado["url"] = f"http://127.0.0.1:{s.server_port}/m"
    yield estado
    s.shutdown()
    s.server_close()


@pytest.mark.parametrize("aceita_range", [True, False])
def test_continua_depois_da_queda(servidor, tmp_path, aceita_range):
    servidor["range"] = aceita_range
    destino = tmp_path / "modelo.gguf"
    b.baixar_grande(servidor["url"], SHA, str(destino), espera=0)
    assert destino.read_bytes() == DADOS and os.listdir(tmp_path) == ["modelo.gguf"]
    assert servidor["pedidos"][0] is None and servidor["pedidos"][1].startswith("bytes=")
    n = len(servidor["pedidos"])
    b.baixar_grande(servidor["url"], SHA, str(destino))   # já está pronto: não baixa de novo
    assert len(servidor["pedidos"]) == n


def test_arquivo_errado_e_queda_permanente(servidor, tmp_path):
    destino = str(tmp_path / "modelo.gguf")
    with pytest.raises(SystemExit, match="não confere"):
        b.baixar_grande(servidor["url"], "0" * 64, destino, espera=0)
    assert os.listdir(tmp_path) == []
    servidor["quedas"] = 99
    with pytest.raises(SystemExit, match="continuar"):
        b.baixar_grande(servidor["url"], SHA, destino, tentativas=1, espera=0)
    assert not os.path.exists(destino) and os.path.exists(destino + ".parcial")
