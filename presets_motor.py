"""Roda Liso - Motor de presets: cria o preset a partir do arquivo do PRÓPRIO usuário.

Fluxo de aplicar():
  1. localiza o arquivo de configuração que o jogo instalado criou no PC do usuário;
  2. copia esse arquivo para o backup (só na primeira vez: o backup é sempre o original);
  3. monta uma versão nova trocando apenas as opções da tabela de presets_jogos.py; todo o resto
     (resolução, idioma, teclas, placa de vídeo, comentários, codificação) fica exatamente como estava;
  4. grava de forma atômica e confere relendo o arquivo.
reverter() devolve o original byte a byte.

Nenhum arquivo de jogo acompanha o Roda Liso.
"""
import hashlib
import json
import os
import re
import stat
import time

from caminhos import RECURSOS, CONGELADO, dado, gravar_atomico, pasta_documentos
from presets_jogos import JOGOS, NIVEIS

HISTORICO_MAX = 5  # cópias datadas guardadas por arquivo, além do original


class ErroPreset(Exception):
    """Erro com mensagem pronta para mostrar ao usuário."""


# ======================================================================================
# Leitura e gravação preservando a codificação
# ======================================================================================
def _decodificar(dados: bytes):
    """Devolve (texto, codificação, bom). A volta com _codificar() é idêntica byte a byte."""
    for bom, cod in ((b"\xef\xbb\xbf", "utf-8"), (b"\xff\xfe", "utf-16-le"), (b"\xfe\xff", "utf-16-be")):
        if dados.startswith(bom):
            return dados[len(bom):].decode(cod), cod, bom
    try:
        return dados.decode("utf-8"), "utf-8", b""
    except UnicodeDecodeError:
        return dados.decode("latin-1"), "latin-1", b""


def _codificar(texto: str, cod: str, bom: bytes) -> bytes:
    return bom + texto.encode(cod)


# ======================================================================================
# Editores: recebem o texto e {(seção, opção): valor} e devolvem (texto novo, alterações)
# alterações = lista de (seção, opção, antes, depois); antes = None quando a opção foi criada
# ======================================================================================
def _mesmo_valor(a, b) -> bool:
    if a == b:
        return True
    try:
        return float(a) == float(b)
    except (TypeError, ValueError):
        return str(a).strip().lower() == str(b).strip().lower()


def editar_ini(texto: str, ajustes: dict, adicionar: bool = False):
    fim = "\r\n" if "\r\n" in texto else "\n"
    linhas = texto.split(fim)
    pendentes = dict(ajustes)
    ultima_da_secao, mudancas, secao = {}, [], ""
    for i, linha in enumerate(linhas):
        s = linha.strip()
        if s.startswith("[") and s.endswith("]"):
            secao = s[1:-1]
            ultima_da_secao[secao] = i
            continue
        if s:
            ultima_da_secao[secao] = i
        if "=" not in linha or s.startswith((";", "#", "//")):
            continue
        antes_igual, depois_igual = linha.split("=", 1)
        chave = (secao, antes_igual.strip())
        if chave in pendentes:
            novo, atual = str(pendentes.pop(chave)), depois_igual.strip()
            if not _mesmo_valor(atual, novo):
                espaco = depois_igual[:len(depois_igual) - len(depois_igual.lstrip())]
                linhas[i] = f"{antes_igual}={espaco}{novo}"
                mudancas.append((*chave, atual, novo))
    if adicionar:
        # de trás para frente: inserir não desloca as posições das seções anteriores
        novas = {}
        for (sec, nome), valor in pendentes.items():
            if sec in ultima_da_secao:
                novas.setdefault(sec, []).append(f"{nome}={valor}")
                mudancas.append((sec, nome, None, str(valor)))
        for sec in sorted(novas, key=ultima_da_secao.get, reverse=True):
            linhas[ultima_da_secao[sec] + 1:ultima_da_secao[sec] + 1] = novas[sec]
    return fim.join(linhas), mudancas


def editar_xml(texto: str, ajustes: dict, adicionar: bool = False):
    """Formato <Opcao value="x" /> dentro de um bloco <secao>...</secao> (GTA V)."""
    mudancas = []
    for (secao, nome), valor in ajustes.items():
        bloco = re.search(rf"<{re.escape(secao)}>(.*?)</{re.escape(secao)}>", texto, re.S)
        if not bloco:
            continue
        m = re.compile(rf'(<{re.escape(nome)}\s+value=")([^"]*)(")').search(texto, bloco.start(1), bloco.end(1))
        if m and not _mesmo_valor(m.group(2), valor):
            mudancas.append((secao, nome, m.group(2), str(valor)))
            texto = texto[:m.start(2)] + str(valor) + texto[m.end(2):]
    return texto, mudancas


def editar_cp77(texto: str, ajustes: dict, adicionar: bool = False):
    """UserSettings.json do Cyberpunk 2077. O arquivo lista os valores aceitos: nada fora deles é gravado."""
    arvore = json.loads(texto)
    opcoes = {(g.get("group_name"), o.get("name")): o for g in arvore["data"] for o in g.get("options", [])}
    mudancas = []
    for chave, valor in ajustes.items():
        o = opcoes.get(chave)
        if o is None or o.get("is_dynamic") or _mesmo_valor(o.get("value"), valor):
            continue
        tipo = o.get("type")
        if "values" in o:
            if valor not in o["values"]:
                continue
            indice = o["values"].index(valor)
        elif tipo == "bool":
            if not isinstance(valor, bool):
                continue
            indice = None
        elif tipo in ("int", "float"):
            if not o.get("min_value", valor) <= valor <= o.get("max_value", valor):
                continue
            indice = None
        else:
            continue
        mudancas.append((*chave, o.get("value"), valor))
        o["value"] = valor
        if indice is not None:
            o["index"] = indice
    if not mudancas:
        return texto, mudancas
    novo = json.dumps(arvore, indent=4, ensure_ascii=False)
    return (novo.replace("\n", "\r\n") if "\r\n" in texto else novo), mudancas


EDITORES = {"ini": editar_ini, "xml": editar_xml, "cp77": editar_cp77}


def _ler_opcoes(formato: str, texto: str) -> dict:
    if formato == "ini":
        valores, secao = {}, ""
        for linha in texto.splitlines():
            s = linha.strip()
            if s.startswith("[") and s.endswith("]"):
                secao = s[1:-1]
            elif "=" in s and not s.startswith((";", "#", "//")):
                nome, valor = s.split("=", 1)
                valores[(secao, nome.strip())] = valor.strip()
        return valores
    if formato == "xml":
        valores = {}
        for secao in ("graphics", "video"):
            bloco = re.search(rf"<{secao}>(.*?)</{secao}>", texto, re.S)
            if bloco:
                for nome, valor in re.findall(r'<(\w+)\s+value="([^"]*)"', bloco.group(1)):
                    valores[(secao, nome)] = valor
        return valores
    return {(g.get("group_name"), o.get("name")): o.get("value")
            for g in json.loads(texto)["data"] for o in g.get("options", [])}


def _conferir_formato(formato: str, texto: str, nome: str):
    """Recusa arquivo vazio, corrompido ou de outro jogo, em vez de gravar por cima."""
    try:
        opcoes = _ler_opcoes(formato, texto)
    except (ValueError, KeyError, TypeError, AttributeError):
        opcoes = {}
    if not opcoes:
        raise ErroPreset(f"O arquivo {nome} está vazio ou não é o esperado. Abra o jogo uma vez para ele recriar a "
                         "configuração e tente de novo.")
    return opcoes


# ======================================================================================
# Valores de cada nível
# ======================================================================================
def _relativo(piso: dict, original: dict, nivel: int) -> dict:
    """Nível 1 = piso; níveis seguintes caminham até 5/6 do valor original. Nunca fica acima do original."""
    ajustes = {}
    fracao = nivel / 6.0
    for chave, (minimo, tipo) in piso.items():
        atual = original.get(chave)
        if atual is None:
            continue
        if tipo == "bool":
            # recursos caros (reflexos, ray tracing): só os dois últimos níveis mantêm o que o usuário usava
            ajustes[chave] = atual if nivel >= 4 else minimo
            continue
        try:
            a, m = float(atual), float(minimo)
        except ValueError:
            continue
        if a <= m:  # o usuário já usa um valor igual ou mais leve
            continue
        v = m + (a - m) * fracao
        if tipo == "pot2":
            p = 1
            while p * 2 <= v + 1e-6:
                p *= 2
            v = max(p, m)
        ajustes[chave] = str(int(v + 1e-6)) if tipo in ("int", "pot2") else f"{v:.3f}".rstrip("0").rstrip(".")
    return ajustes


def _ajustes(arquivo: dict, nivel: int, original: dict, limite_fps) -> dict:
    if "relativo" in arquivo:
        ajustes = _relativo(arquivo["relativo"], original, nivel)
    else:
        ajustes = {chave: valores[nivel] for chave, valores in arquivo["opcoes"].items()}
    if limite_fps is not None:
        for chave, conversor in arquivo.get("limite_fps", {}).items():
            valor = conversor(limite_fps)
            if valor is not None:
                ajustes[chave] = valor
    return ajustes


# ======================================================================================
# Onde está o arquivo do jogo
# ======================================================================================
def _pasta_base(jogo: str, arquivo: dict):
    if arquivo["local"] == "documentos":
        return pasta_documentos()
    if arquivo["local"] == "localappdata":
        return os.environ.get("LOCALAPPDATA")
    from nitidez import pasta_instalacao_steam
    return pasta_instalacao_steam(JOGOS[jogo]["appids"])


def localizar(jogo: str) -> list:
    """[(definição do arquivo, caminho)] dos arquivos que existem neste PC."""
    achados = []
    escolhidos = _manifesto().get("manuais", {}).get(jogo, {})
    for arquivo in JOGOS[jogo]["arquivos"]:
        base = _pasta_base(jogo, arquivo)
        candidatos = [os.path.join(base, arquivo["pasta"], arquivo["nome"])] if base else []
        if arquivo["nome"] in escolhidos:
            candidatos.insert(0, escolhidos[arquivo["nome"]])
        caminho = next((c for c in candidatos if os.path.isfile(c)), None)
        if caminho:
            achados.append((arquivo, caminho))
    return achados


def definir_caminho_manual(jogo: str, caminho: str):
    """O usuário apontou o arquivo. Só aceita o nome certo: evita gravar em um arquivo qualquer."""
    nome = os.path.basename(caminho).lower()
    arquivo = next((a for a in JOGOS[jogo]["arquivos"] if a["nome"].lower() == nome), None)
    if not arquivo:
        nomes = " ou ".join(a["nome"] for a in JOGOS[jogo]["arquivos"])
        raise ErroPreset(f"Selecione o arquivo {nomes} do jogo.")
    with open(caminho, "rb") as f:
        _conferir_formato(arquivo["formato"], _decodificar(f.read())[0], arquivo["nome"])
    m = _manifesto()
    m.setdefault("manuais", {}).setdefault(jogo, {})[arquivo["nome"]] = os.path.normpath(caminho)
    _salvar_manifesto(m)


# ======================================================================================
# Backup
# ======================================================================================
def _arq_manifesto():
    return dado("backups", "manifesto.json")


def _manifesto() -> dict:
    try:
        with open(_arq_manifesto(), "r", encoding="utf-8") as f:
            m = json.load(f)
            if isinstance(m, dict):
                m.setdefault("arquivos", {})
                return m
    except (OSError, ValueError):
        pass
    return {"versao": 1, "arquivos": {}}


def _salvar_manifesto(m: dict):
    gravar_atomico(_arq_manifesto(), json.dumps(m, indent=2, ensure_ascii=False).encode("utf-8"))


def _id(caminho: str) -> str:
    return os.path.normcase(os.path.abspath(caminho))


def _pasta_backup(jogo: str, caminho: str) -> str:
    # o resumo do caminho separa duas instalações do mesmo jogo
    nome = re.sub(r"[^\w\- ]", "", jogo).strip()
    return os.path.join("backups", nome, hashlib.sha256(_id(caminho).encode()).hexdigest()[:8])


def _guardar_original(jogo: str, caminho: str, dados: bytes) -> dict:
    """Garante o backup do original. Devolve o registro do manifesto (já existente ou novo)."""
    m = _manifesto()
    reg = m["arquivos"].get(_id(caminho))
    if reg and os.path.isfile(reg["backup"]):
        return reg
    destino = dado(_pasta_backup(jogo, caminho), "original", os.path.basename(caminho))
    gravar_atomico(destino, dados)
    with open(destino, "rb") as f:
        if f.read() != dados:
            raise ErroPreset("Não consegui conferir o backup; nada foi alterado.")
    reg = {"jogo": jogo, "caminho": os.path.abspath(caminho), "backup": destino, "nivel": None,
           "criado_em": time.strftime("%d/%m/%Y %H:%M")}
    m["arquivos"][_id(caminho)] = reg
    _salvar_manifesto(m)
    return reg


def _limpar(caminho: str):
    """Apaga uma cópia que não é mais usada. Se o arquivo estiver preso (antivírus), sobra uma cópia e só."""
    try:
        os.remove(caminho)
    except OSError:
        pass


def _guardar_historico(jogo: str, caminho: str, dados: bytes):
    pasta = os.path.dirname(dado(_pasta_backup(jogo, caminho), "historico", "x"))
    nome = f"{time.strftime('%Y%m%d-%H%M%S')}-{time.time_ns() % 10**9:09d}_{os.path.basename(caminho)}"
    gravar_atomico(os.path.join(pasta, nome), dados)
    for antigo in sorted(os.listdir(pasta))[:-HISTORICO_MAX]:
        _limpar(os.path.join(pasta, antigo))


def _gravar_no_jogo(caminho: str, dados: bytes):
    """Alguns jogadores marcam o arquivo como somente leitura: libera, grava e marca de novo."""
    modo = os.stat(caminho).st_mode
    somente_leitura = not modo & stat.S_IWRITE
    if somente_leitura:
        os.chmod(caminho, modo | stat.S_IWRITE)
    try:
        gravar_atomico(caminho, dados)
        with open(caminho, "rb") as f:
            if f.read() != dados:
                raise ErroPreset(f"O arquivo {os.path.basename(caminho)} não foi gravado corretamente.")
    finally:
        if somente_leitura:
            os.chmod(caminho, modo)


def _jogo_aberto(jogo: str) -> bool:
    import psutil
    alvos = JOGOS[jogo]["processos"]
    for p in psutil.process_iter(["name"]):
        if (p.info["name"] or "").lower() in alvos:
            return True
    return False


# ======================================================================================
# API usada pela interface e pelo agente
# ======================================================================================
def nomes_arquivos(jogo: str) -> str:
    return " e ".join(a["nome"] for a in JOGOS[jogo]["arquivos"])


def aceita_limite_fps(jogo: str) -> bool:
    return any(a.get("limite_fps") for a in JOGOS[jogo]["arquivos"])


def _indice(nivel) -> int:
    if isinstance(nivel, int) and 0 <= nivel < 6:
        return nivel
    if nivel in NIVEIS:
        return NIVEIS.index(nivel)
    raise ErroPreset(f"Nível desconhecido: {nivel}")


def _montar(jogo: str, nivel: int, arquivo: dict, caminho: str, limite_fps):
    """Devolve (dados atuais, dados novos, alterações) sem gravar nada."""
    with open(caminho, "rb") as f:
        atuais = f.read()
    texto, cod, bom = _decodificar(atuais)
    original = _conferir_formato(arquivo["formato"], texto, arquivo["nome"])
    if "relativo" in arquivo:  # compara sempre com o ORIGINAL, e não com um preset já aplicado
        reg = _manifesto()["arquivos"].get(_id(caminho))
        if reg and os.path.isfile(reg["backup"]):
            with open(reg["backup"], "rb") as f:
                original = _ler_opcoes(arquivo["formato"], _decodificar(f.read())[0])
    ajustes = _ajustes(arquivo, nivel, original, limite_fps)
    novo, mudancas = EDITORES[arquivo["formato"]](texto, ajustes, arquivo.get("adicionar", False))
    return atuais, _codificar(novo, cod, bom), mudancas


def previa(jogo: str, nivel, limite_fps=None) -> list:
    """[(arquivo, caminho, alterações)] do que seria mudado no arquivo do usuário."""
    n = _indice(nivel)
    return [(a["nome"], c, _montar(jogo, n, a, c, limite_fps)[2]) for a, c in localizar(jogo)]


def aplicar(jogo: str, nivel, limite_fps=None):
    """Aplica o nível. limite_fps: None = não mexe, 0 = sem limite. Retorna (sucesso, mensagem)."""
    feitos = []  # para desfazer tudo se o segundo arquivo falhar
    try:
        if jogo not in JOGOS:
            raise ErroPreset(f"O Roda Liso ainda não tem presets para {jogo}.")
        n = _indice(nivel)
        alvos = localizar(jogo)
        if not alvos:
            raise ErroPreset(f"Não encontrei {nomes_arquivos(jogo)}. Abra o jogo uma vez para ele criar o arquivo "
                             "ou localize-o manualmente.")
        if _jogo_aberto(jogo):
            raise ErroPreset(f"Feche {jogo} antes de aplicar: ao sair, o jogo regrava a configuração por cima.")
        planos = [(a, c, *_montar(jogo, n, a, c, limite_fps)) for a, c in alvos]
        for _, caminho, atuais, _, _ in planos:
            _guardar_original(jogo, caminho, atuais)
        total = 0
        for _, caminho, atuais, novos, mudancas in planos:
            if mudancas:
                _guardar_historico(jogo, caminho, atuais)
                feitos.append((caminho, atuais))
                _gravar_no_jogo(caminho, novos)
                total += len(mudancas)
        m = _manifesto()
        for _, caminho, *_ in planos:
            m["arquivos"][_id(caminho)]["nivel"] = NIVEIS[n]
            m["arquivos"][_id(caminho)]["aplicado_em"] = time.strftime("%d/%m/%Y %H:%M")
        _salvar_manifesto(m)
        if not total:
            return True, f"{NIVEIS[n]}: seu arquivo já estava com esses valores."
        return True, f"{NIVEIS[n]} aplicado: {total} {'opção alterada' if total == 1 else 'opções alteradas'}. O original está guardado no backup."
    except ErroPreset as e:
        erro = str(e)
    except PermissionError:
        erro = ("O Windows bloqueou a gravação. Feche o jogo e, se usar o \"Acesso controlado a pastas\" do "
                "Windows, permita o Roda Liso.")
    except OSError as e:
        erro = f"Não consegui gravar a configuração: {e.strerror or e}"
    for caminho, atuais in feitos:
        try:
            _gravar_no_jogo(caminho, atuais)
        except (OSError, ErroPreset):
            pass
    return False, erro


def estado(jogo: str):
    """{'nivel', 'aplicado_em'} se há preset aplicado pelo Roda Liso (vale entre uma abertura e outra), ou None."""
    for reg in _manifesto()["arquivos"].values():
        if reg.get("jogo") == jogo and os.path.isfile(reg["backup"]):
            return {"nivel": reg.get("nivel"), "aplicado_em": reg.get("aplicado_em") or reg.get("criado_em")}
    return None


def reverter(jogo: str):
    """Devolve o arquivo original do usuário. Retorna (sucesso, mensagem)."""
    m = _manifesto()
    regs = [(k, r) for k, r in m["arquivos"].items() if r.get("jogo") == jogo and os.path.isfile(r["backup"])]
    if not regs:
        return False, f"Não há backup de {jogo}: o Roda Liso não alterou esse jogo."
    if _jogo_aberto(jogo):
        return False, f"Feche {jogo} antes de reverter: ao sair, o jogo regrava a configuração por cima."
    try:
        for chave, reg in regs:
            with open(reg["backup"], "rb") as f:
                original = f.read()
            if os.path.isfile(reg["caminho"]):
                with open(reg["caminho"], "rb") as f:
                    _guardar_historico(jogo, reg["caminho"], f.read())
                _gravar_no_jogo(reg["caminho"], original)
            else:
                os.makedirs(os.path.dirname(reg["caminho"]), exist_ok=True)
                gravar_atomico(reg["caminho"], original)
            _guardar_historico(jogo, reg["caminho"], original)
            # o próximo preset faz um backup novo, com o que o usuário tiver configurado até lá
            del m["arquivos"][chave]
            _salvar_manifesto(m)
            _limpar(reg["backup"])
    except PermissionError:
        return False, "O Windows bloqueou a gravação. Feche o jogo e tente de novo."
    except (OSError, ErroPreset) as e:
        return False, f"Erro ao reverter: {e}"
    return True, f"Configuração original de {jogo} restaurada."


def nivel_atual(jogo: str):
    """Nível (1 a 6) mais parecido com o arquivo atual do usuário, ou None se não der para saber."""
    try:
        for arquivo, caminho in localizar(jogo):
            if "opcoes" not in arquivo:
                continue
            with open(caminho, "rb") as f:
                atuais = _ler_opcoes(arquivo["formato"], _decodificar(f.read())[0])
            # só as opções que mudam de um nível para outro ajudam a distinguir
            uteis = {k: v for k, v in arquivo["opcoes"].items() if k in atuais and len(set(v)) > 1}
            if len(uteis) < 3:
                continue
            notas = []
            for n in range(6):
                nota = 0.0
                for k, valores in uteis.items():
                    posicoes = [i for i, v in enumerate(valores) if _mesmo_valor(atuais[k], v)]
                    if posicoes:
                        nota += 1 - min(abs(n - i) for i in posicoes) / 6
                    else:
                        try:  # valor mais alto que o do nível 6: conta como nível 6
                            alto = float(atuais[k]) > max(float(v) for v in valores)
                        except (TypeError, ValueError):
                            alto = False
                        nota += n / 5 if alto else 0.0
                notas.append(nota)
            return notas.index(max(notas)) + 1
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return None


def migrar_backup_antigo():
    """Aproveita o backup do Witcher 3 feito por versões antigas (só rodando pelo código-fonte)."""
    if CONGELADO or os.environ.get("RODALISO_DADOS"):
        return
    jogo = "The Witcher 3 2015"
    antigo = os.path.join(RECURSOS, "Rodaliso_Backups", jogo, "user.settings.bak")
    try:
        marca = dado("backups", "migrado.txt")
        if os.path.exists(marca):
            return
        achado = next((c for a, c in localizar(jogo) if a["nome"] == "user.settings"), None)
        if achado and os.path.isfile(antigo) and _id(achado) not in _manifesto()["arquivos"]:
            with open(antigo, "rb") as f:
                _guardar_original(jogo, achado, f.read())
        with open(marca, "w", encoding="utf-8") as f:
            f.write("Backup antigo verificado.\n")
    except (OSError, ErroPreset):
        pass
