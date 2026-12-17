"""Assistente da aba Tutoriais: escolha da IA, manual, conversa, limpeza da resposta e falhas."""
import http.server
import json
import subprocess
import threading
import types

import pytest

import assistente as a
import ia
import ia_local
import ia_nuvem
from caminhos import dado

CHAVE = "gsk_" + "a1B2" * 12   # inventada


# ------------------------------------------------------------------ escolha da IA
def test_sem_escolha_nada_e_usado_e_a_escolha_do_agente_nao_muda():
    assert a.modo() == ""
    a.definir_modo(a.NUVEM)
    assert a.modo() == a.NUVEM and ia.modo() == ia.REGRAS      # arquivos separados
    ia.definir_modo(ia.LOCAL)
    assert a.modo() == a.NUVEM
    a.definir_modo("")
    assert a.modo() == ""


def test_arquivo_estragado_ou_valor_estranho_volta_a_sem_escolha():
    for lixo in (b"{ nao e json", b"[]", b'{"modo": "regras"}', b'{"modo": 5}'):
        with open(dado("rodaliso_assistente.json"), "wb") as f:
            f.write(lixo)
        assert a.modo() == ""
    a.definir_modo("qualquer coisa")
    assert a.modo() == ""


def test_sem_escolha_nao_chama_nenhuma_ia(monkeypatch):
    monkeypatch.setattr(ia_nuvem, "conversar", lambda *x: pytest.fail("foi para a internet"))
    monkeypatch.setattr(ia_local, "conversar", lambda *x: pytest.fail("rodou a IA local"))
    with pytest.raises(a.ErroAssistente, match="Escolha"):
        a.perguntar("Como ligo o gerador?", escolha="")
    with pytest.raises(a.ErroAssistente, match="Digite"):
        a.perguntar("   ", escolha=a.NUVEM)


# ------------------------------------------------------------------ manual
@pytest.mark.parametrize("pergunta,titulo", [
    ("Como crio um perfil para o iw5mp.exe?", "Perfis de jogo"),
    ("qual a diferença entre FSR e NIS?", "Filtros de imagem"),
    ("o atalho Alt+B não funciona", "Atalho Alt+B"),
    ("como travar o fps com o RivaTuner", "Travar o FPS"),
    ("Onde coloco a chave da Groq?", "IA na nuvem e IA local"),
    ("meu jogo está com pouco fps e travando", "Meu jogo está com pouco FPS"),
])
def test_acha_o_trecho_certo_mesmo_sem_acento_ou_maiuscula(pergunta, titulo):
    assert f"[{titulo}" in a.trechos(pergunta, 2600).split("\n")[0]


def test_pergunta_sem_ligacao_recebe_a_visao_geral_e_respeita_o_limite():
    assert a.trechos("qual a capital da França?", 2600).startswith("[Visão geral]")
    for p in ("gerador filtro perfil fps atalho agente ia", "x"):
        assert len(a.trechos(p, 1300)) <= 1300 + 200


def test_manual_nao_cita_recursos_que_nao_existem():
    tudo = " ".join(t for _t, _c, t in a.MANUAL).lower()
    for proibido in ("reshade", "grátis para sempre", "ganho garantido"):
        assert proibido not in tudo


# ------------------------------------------------------------------ resposta
def test_limpa_formatacao_e_raciocinio():
    bruto = "<think>pensando</think>\n**Passo 1:** abra o jogo.\n\n## Título\n2. Aperte `Alt+B`.  [end of text]"
    assert a.limpar_resposta(bruto) == "Passo 1: abra o jogo.\nTítulo\n2. Aperte Alt+B."
    assert a.limpar_resposta("") == "" and a.limpar_resposta("ok") == "" and a.limpar_resposta(None) == ""


def test_resposta_muito_longa_e_cortada():
    t = a.limpar_resposta("Frase de teste que se repete. " * 200)
    assert len(t) <= a.MAX_RESPOSTA + 4 and t.endswith("...")


def test_historico_vai_junto_mas_so_as_ultimas_trocas():
    hist = [("voce", f"p{i}") for i in range(10)] + [("assistente", "r" * 2000)]
    m = a.mensagens("nova?", hist)
    assert len(m) == a.MENSAGENS_DE_HISTORICO + 1 and m[-1] == {"role": "user", "content": "nova?"}
    assert m[-2]["role"] == "assistant" and len(m[-2]["content"]) == a.TRECHO_DO_HISTORICO


def test_instrucao_tem_as_regras_de_seguranca():
    for trecho in ("SOMENTE o Manual", "não executa nada", "Nunca peça senha, chave de API"):
        assert trecho in a.INSTRUCAO


def test_perguntar_monta_o_pedido_e_limpa_a_resposta(monkeypatch):
    visto = []
    monkeypatch.setattr(ia_nuvem, "conversar", lambda ins, msgs: (visto.append((ins, msgs)), "**1.** Aperte Alt+B no jogo.")[1])
    r = a.perguntar("  Como   ligo o gerador?  ", [("voce", "oi"), ("assistente", "olá")], a.NUVEM)
    assert r == "1. Aperte Alt+B no jogo."
    ins, msgs = visto[0]
    assert "[Gerador de Quadros]" in ins and msgs[-1]["content"] == "Como ligo o gerador?" and len(msgs) == 3


def test_pergunta_gigante_e_cortada(monkeypatch):
    visto = []
    monkeypatch.setattr(ia_nuvem, "conversar", lambda ins, msgs: (visto.append(msgs), "Resposta de teste ok.")[1])
    a.perguntar("fps " * 1000, escolha=a.NUVEM)
    assert len(visto[0][-1]["content"]) <= a.MAX_PERGUNTA


def test_erros_viram_mensagem_para_o_usuario(monkeypatch):
    def falha(*x):
        raise ia_nuvem.ErroNuvem("Sem internet.")
    monkeypatch.setattr(ia_nuvem, "conversar", falha)
    with pytest.raises(a.ErroAssistente, match="Sem internet"):
        a.perguntar("oi, tudo bem?", escolha=a.NUVEM)
    monkeypatch.setattr(ia_nuvem, "conversar", lambda *x: "<think>x</think>")
    with pytest.raises(a.ErroAssistente, match="não conseguiu"):
        a.perguntar("oi, tudo bem?", escolha=a.NUVEM)


# ------------------------------------------------------------------ nuvem de verdade (servidor local)
@pytest.fixture
def groq(monkeypatch):
    estado = {"codigo": 200, "pedidos": []}

    class H(http.server.BaseHTTPRequestHandler):
        def do_POST(self):
            estado["pedidos"].append((self.headers, json.loads(self.rfile.read(int(self.headers["Content-Length"])))))
            self.send_response(estado["codigo"])
            self.end_headers()
            self.wfile.write(json.dumps({"choices": [{"message": {"content": "Aperte Alt+B com o jogo na frente."}}]}).encode())

        def log_message(self, *x):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    monkeypatch.setattr(ia_nuvem, "URL", f"http://127.0.0.1:{s.server_port}/")
    yield estado
    ia_nuvem.guardar_chave("")
    s.shutdown()
    s.server_close()


def test_nuvem_sem_chave_nao_sai_da_maquina(groq):
    with pytest.raises(a.ErroAssistente, match="chave"):
        a.perguntar("Como ligo o gerador?", escolha=a.NUVEM)
    assert groq["pedidos"] == []


def test_nuvem_envia_so_o_necessario(groq):
    ia_nuvem.guardar_chave(CHAVE)
    assert a.perguntar("Como ligo o gerador?", escolha=a.NUVEM) == "Aperte Alt+B com o jogo na frente."
    cab, corpo = groq["pedidos"][0]
    assert cab["Authorization"] == f"Bearer {CHAVE}"
    assert [m["role"] for m in corpo["messages"]] == ["system", "user"]
    assert corpo["messages"][1]["content"] == "Como ligo o gerador?"
    assert set(corpo) == {"model", "temperature", "max_completion_tokens", "reasoning_effort", "messages"}


@pytest.mark.parametrize("codigo,texto", [(401, "recusada"), (429, "limite gratuito"), (500, "erro 500")])
def test_nuvem_erros_http(groq, codigo, texto):
    ia_nuvem.guardar_chave(CHAVE)
    groq["codigo"] = codigo
    with pytest.raises(a.ErroAssistente, match=texto) as e:
        a.perguntar("Como ligo o gerador?", escolha=a.NUVEM)
    assert CHAVE not in str(e.value)


# ------------------------------------------------------------------ local (sem rodar o programa de verdade)
@pytest.fixture
def local(monkeypatch, tmp_path):
    (tmp_path / "ia").mkdir()
    for n in ("llama-completion.exe", "modelo.gguf"):
        (tmp_path / "ia" / n).write_bytes(b"x")
    monkeypatch.setattr(ia_local, "recurso", lambda *p: str(tmp_path.joinpath(*p)))
    monkeypatch.setattr(ia_local.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=4 * 1024 ** 3))
    return tmp_path


def test_local_monta_o_pedido_e_apaga_o_arquivo_da_pergunta(local, monkeypatch):
    visto = {}

    def rodar(cmd, **k):
        prompt = open(cmd[cmd.index("-f") + 1], encoding="utf-8").read()
        visto.update(cmd=cmd, prompt=prompt, arquivo=cmd[cmd.index("-f") + 1], k=k)
        return types.SimpleNamespace(returncode=0, stdout="1. Aperte Alt+B.\n[end of text]".encode())

    monkeypatch.setattr(ia_local.subprocess, "run", rodar)
    r = a.perguntar("Como ligo o gerador?", [("voce", "oi"), ("assistente", "olá")], a.LOCAL)
    assert r == "1. Aperte Alt+B."
    p = visto["prompt"]
    assert p.startswith("<|im_start|>system\n") and p.count("<|im_start|>user") == 2 and p.endswith("<think>\n\n</think>\n\n")
    assert "-no-cnv" in visto["cmd"] and visto["cmd"][visto["cmd"].index("-c") + 1] == "2048"
    assert visto["k"]["stdin"] == subprocess.DEVNULL and visto["k"]["timeout"] == ia_local.TEMPO_CONVERSA_S
    import os
    assert not os.path.exists(visto["arquivo"])


@pytest.mark.parametrize("erro,texto", [(subprocess.TimeoutExpired("ia", 1), "demorou"), (OSError("x"), "executar")])
def test_local_falhas_viram_mensagem(local, monkeypatch, erro, texto):
    def falhar(*x, **k):
        raise erro
    monkeypatch.setattr(ia_local.subprocess, "run", falhar)
    with pytest.raises(a.ErroAssistente, match=texto):
        a.perguntar("Como ligo o gerador?", escolha=a.LOCAL)


def test_local_sem_arquivos_ou_sem_memoria(local, monkeypatch):
    monkeypatch.setattr(ia_local.subprocess, "run", lambda *x, **k: pytest.fail("rodou"))
    monkeypatch.setattr(ia_local.psutil, "virtual_memory", lambda: types.SimpleNamespace(available=100))
    with pytest.raises(a.ErroAssistente, match="memória"):
        a.perguntar("Como ligo o gerador?", escolha=a.LOCAL)
    monkeypatch.setattr(ia_local, "instalada", lambda: False)
    with pytest.raises(a.ErroAssistente, match="não acompanha"):
        a.perguntar("Como ligo o gerador?", escolha=a.LOCAL)


def test_local_saida_com_erro(local, monkeypatch):
    monkeypatch.setattr(ia_local.subprocess, "run", lambda *x, **k: types.SimpleNamespace(returncode=1, stdout=b""))
    with pytest.raises(a.ErroAssistente, match="erro"):
        a.perguntar("Como ligo o gerador?", escolha=a.LOCAL)
