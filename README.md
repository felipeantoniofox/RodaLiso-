<div align="center">

# RODA LISO

### Performance Hub · Otimização de jogos e do Windows com monitoramento e IA

**Uma central desktop para acompanhar o FPS real, aplicar configurações gráficas, gerenciar recursos e explorar otimizações: com o usuário no controle.**

[![Python](https://img.shields.io/badge/Python-3.13%2B-3776AB?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![Windows](https://img.shields.io/badge/Windows-10%20%7C%2011-0078D4?style=for-the-badge&logo=windows&logoColor=white)](https://www.microsoft.com/windows)
[![LangGraph](https://img.shields.io/badge/IA-LangGraph-222222?style=for-the-badge)](https://github.com/langchain-ai/langgraph)
[![IA opcional](https://img.shields.io/badge/IA-local%20ou%20nuvem-F55036?style=for-the-badge)](https://github.com/ggml-org/llama.cpp)
[![PresentMon](https://img.shields.io/badge/FPS-PresentMon-16A085?style=for-the-badge)](https://github.com/GameTechDev/PresentMon)

[![GitHub last commit](https://img.shields.io/github/last-commit/felipeantoniofox/RodaLiso-?style=flat-square)](https://github.com/felipeantoniofox/RodaLiso-/commits/main)
[![GitHub repo size](https://img.shields.io/github/repo-size/felipeantoniofox/RodaLiso-?style=flat-square)](https://github.com/felipeantoniofox/RodaLiso-)
[![GitHub Actions](https://img.shields.io/github/actions/workflow/status/felipeantoniofox/RodaLiso-/devsecops.yml?branch=main&style=flat-square&label=DevSecOps)](https://github.com/felipeantoniofox/RodaLiso-/actions)

[**Funcionalidades**](#funcionalidades) · [**Instalação**](#instalação-e-execução) · [**Como usar**](#como-usar) · [**Arquitetura**](#arquitetura-e-fluxo-da-ia) · [**Gerador de Quadros**](#gerador-de-quadros) · [**Jogos**](#jogos-e-compatibilidade) · [**Segurança**](#segurança-e-reversão)

> **Projeto em desenvolvimento:** as funcionalidades dependem do jogo, da configuração local, das permissões do Windows e dos serviços externos. Nem todos os jogos listados oferecem presets automáticos.

</div>

---

## Sobre o projeto

O **Roda Liso** é uma aplicação gráfica para Windows, desenvolvida principalmente em **Python + Tkinter/ttk**, que concentra diferentes ferramentas voltadas à experiência de jogos no PC:

- **Performance AMD**: limite de consumo e clock da iGPU em notebooks Ryzen compatíveis, com vigilância de temperatura.
- **Apps em 2º plano**: encerra apps que continuam na memória depois que a janela é fechada (opcional, desligado por padrão).
- Monitoramento de **FPS real** por meio do **PresentMon (ETW)**.
- Coleta de telemetria de **CPU, RAM, GPU e VRAM**, conforme a disponibilidade dos contadores.
- **Agente de IA** que analisa déficit de desempenho, explica recomendações e solicita aprovação.
- **Presets gráficos em 6 níveis**, criados a partir do arquivo do jogo instalado no PC do usuário, com backup e reversão.
- **Gerador de quadros** próprio (motor em C++), que funciona por cima do jogo sem alterá-lo.
- Filtros de imagem **AMD FSR 1** e **NVIDIA NIS**, com níveis de nitidez, em quatro abas.
- Sugestões de liberação de recursos quando CPU ou RAM estão sob alta utilização.
- Painel de **otimizações do Windows**, com inspeção de estado, backups e reversão quando possível.
- Interface ajustável, com **tema claro/escuro** e atenção a escalas de DPI.

### Objetivo

Facilitar o acesso a ajustes de desempenho e apresentar informações compreensíveis para o jogador, combinando **monitoramento real**, **regras de otimização**, **IA opcional (local ou na nuvem) para explicações** e **ações confirmadas pelo usuário**.

> **Importante:** o Roda Liso não aumenta a capacidade física do hardware, não garante ganho de FPS e não substitui benchmarks comparativos. Resultados dependem do jogo, de drivers, temperatura, gargalos e configurações.

---

## Funcionalidades

### 1. Apps em 2º plano

Alguns apps, como Chrome e Opera GX, continuam na memória depois que a janela é fechada. Se o usuário **ligar a opção**, o Roda Liso encerra os apps marcados que ficarem 20 segundos sem nenhuma janela.

| Proteção | Como funciona |
|---|---|
| Desligado por padrão | Só age depois que o usuário liga, confirma e marca os apps. |
| Lista permitida | Nada fora da lista de `segundo_plano.py` é tocado. Windows, drivers, antivírus, Steam e jogos ficam de fora. |
| Janela minimizada | Conta como aberta. |
| Downloads e automação | App transferindo dados ou controlado por outro programa não é fechado. |
| Fechamento limpo | Primeiro pede para o app fechar; só encerra o que não responder. |

Funciona enquanto o Roda Liso estiver aberto.

### 2. Central de tutoriais e assistente de IA

A aba tem um **assistente de dúvidas**: pergunte sobre o programa ou sobre como melhorar o FPS e escolha quem responde, **IA na nuvem** (Groq, com a chave gratuita do próprio usuário) ou **IA local** (sem internet). Ele só explica: não executa nada no PC. Sem escolha feita, nada é enviado. A conversa não é gravada.

A central reúne acesso a conteúdos sobre:

- Limpeza de sistema e *debloat*;
- *Undervolt* e gerenciamento térmico;
- Ajustes de processadores Ryzen;
- *Overclock* de GPU;
- Conversão de DirectX para Vulkan usando DXVK;
- Instalação e manutenção de drivers antigos.

Os botões abrem links e materiais externos: **não executam automaticamente esses procedimentos**.

### 3. Correção de problemas

Cria pequenos arquivos de configuração:

| Correção | O que faz |
|---|---|
| GTA V: janela sem bordas | `commandline.txt` com `-borderless`, modo que o Gerador de Quadros precisa. |
| GTA V: não perder os gráficos | `commandline.txt` com `-ignoreDifferentVideoCard`. |
| Counter-Strike 2 | `autoexec.cfg` sem limite de FPS. |
| DXVK (genérico) | `dxvk.conf` com fila de quadros menor. |

O usuário escolhe a pasta. Se o arquivo já existir, ele é copiado para `.bak` (ou `.bak2`, `.bak3`...) antes; uma cópia anterior nunca é sobrescrita.

### 4. Performance AMD

Ajusta o limite de consumo do processador e o clock da placa de vídeo integrada, no estilo do Universal x86 Tuning Utility. Usa o [PawnIO](https://pawnio.eu/), um driver assinado que **o usuário instala**; o Roda Liso não instala driver.

- **Compatível:** Ryzen 6000 e 7035 para notebook (Rembrandt). Testado em um Ryzen 5 7535HS.
- **Consumo:** pede até 50% acima do padrão, sem passar do máximo da AMD, e mostra o valor que o processador aceitou de verdade.
- **Clock da placa integrada:** até 20% acima do máximo de fábrica, que o programa lê do driver (Radeon 660M: 1899 → 2278 MHz).
- **Modo de energia:** enquanto o ajuste de consumo está ligado, o Windows fica em "Melhor desempenho"; depois volta ao modo anterior.
- **Temperatura:** com o ajuste ligado, o processador se segura em 88 °C. Duas leituras seguidas de 90 °C, ou uma de 95 °C, retiram tudo.
- **Também retira** se o notebook sair da tomada, se a leitura falhar, se o notebook reduzir o limite sozinho ou se o programa fechar. Um segundo processo cuida do caso de queda.
- **Nada fica gravado:** reiniciar o PC volta ao padrão.

**Limites conhecidos:**

- Cada fabricante grava um teto na BIOS, e o processador usa sempre o menor valor. No IdeaPad Slim 3 15ARP10 o teto é 27 W contínuos e 33 W de pico. Partindo dos 22 W de um modo mais calmo da Lenovo (limites simulados no teste), o processador fez cerca de 9% mais trabalho em carga total. No modo Desempenho (Fn+Q), que já usa 27 W, o ganho é pequeno.
- O programa não altera a BIOS: um erro ali pode inutilizar o notebook.
- Não há comando conhecido para devolver o clock da iGPU ao modo automático. Ao desligar, ele volta ao máximo de fábrica; o automático só retorna ao reiniciar.

### 5. Empurrãozinho: presets gráficos

**Nenhum arquivo de jogo acompanha o programa.** O preset é criado na hora, a partir do arquivo que o próprio jogo gravou no PC do usuário:

| Etapa | O que acontece |
|:---:|---|
| 1 | Localiza o arquivo de configuração do jogo instalado (ou pede para o usuário apontar). |
| 2 | Mostra a prévia: cada opção com o valor de antes e o de depois. |
| 3 | Copia o arquivo original para `%LOCALAPPDATA%\RodaLiso\backups`. |
| 4 | Troca só as opções gráficas do nível escolhido. Resolução, idioma, teclas e placa de vídeo ficam como estavam. |
| 5 | Grava de uma vez só e confere o resultado. Se algo falhar, desfaz. |
| 6 | **Reverter** devolve o original byte a byte, mesmo depois de fechar o programa. |

| Nível | Perfil |
|:---:|---|
| 1 | Mais baixo: **abaixo do mínimo do menu do jogo**, para PCs fracos |
| 2 | Baixo |
| 3 | Normal |
| 4 | Alto |
| 5 | Muito alto |
| 6 | Ultra |

Jogos: The Witcher 3 (DX11 e DX12), GTA V Legacy, Cyberpunk 2077, Resident Evil 3 Remake e Assassin's Creed IV Black Flag. Para incluir outro, basta acrescentar uma tabela em `presets_jogos.py`.

### Gerador de Quadros

Cria quadros intermediários para o movimento parecer mais fluido: um jogo travado em 30 FPS é mostrado a 60.

```text
jogo em janela ou janela sem bordas
   └─ captura (Windows.Graphics.Capture) ─ textura na GPU
        └─ estimativa de movimento + interpolação (compute shaders, Direct3D 11)
             └─ apresentação no ritmo do monitor, em uma janela transparente por cima do jogo
```

- **Não injeta nada no jogo** nem lê a memória dele: usa a captura oficial do Windows.
- Multiplicador de 2x, 3x, 4x ou automático; modos Simples, Desempenho e Qualidade; quatro níveis de nitidez, o último chamado Extremo.
- **Filtro de ampliação e nitidez:** Padrão (leve), **AMD FidelityFX Super Resolution 1.0** ou **NVIDIA Image Scaling** (amplia até 2x). Os dois últimos são o código aberto original das fabricantes (licença MIT) e funcionam em placa de qualquer marca.
- **Perfis de jogo:** guarde as opções do gerador com o nome do programa do jogo (por exemplo `iw5mp.exe`). Com o Roda Liso aberto, quando o jogo iniciar o programa pergunta se deve aplicar o perfil e ligar o gerador. O vigia só compara os nomes cadastrados por você.
- **Aba Filtros de Imagem:** liga a nitidez e a ampliação em uma janela sem gerar quadros e sem preset. Filtro e gerador usam o mesmo motor, então ligar um desliga o outro.
- Some quando o jogo perde o foco, desliga quando ele fecha e volta sozinho se a placa de vídeo reiniciar. **Ctrl+Alt+F9** desliga a qualquer momento.
- **Atalho:** **Alt+B** liga e desliga na janela que estiver na frente. Dá para trocar por outra combinação. O programa registra o atalho no Windows e consulta só as teclas dele, sem gancho de teclado.
- **Tela cheia sem bordas:** amplia a janela do jogo para o monitor inteiro, mantendo a proporção. O mouse fica preso ao jogo enquanto a imagem está ampliada e é solto ao desligar.
- **Contador de FPS** no canto superior esquerdo: `Jogo 30 → Tela 60 FPS`.
- **Trava de FPS** (20, 30, 40, 45, 60, 90, outro valor ou automática pela taxa do monitor), feita pelo [RivaTuner](https://www.guru3d.com/download/rtss-rivatuner-statistics-server-download/) que o usuário instalar. Só o perfil daquele jogo muda, e é devolvido ao desligar. Diferente do gerador, o RivaTuner carrega um componente dentro do jogo; por isso o programa não trava jogos competitivos.
- Precisa de Windows 10 versão 2004 ou mais novo e do jogo em **janela** (tela cheia exclusiva não funciona).
- **Como administrador funciona melhor:** o programa consegue prioridade na placa de vídeo. Em teste com a placa ocupada, chegaram à tela 60 FPS com a prioridade e 53 sem ela.

**Limites:** o comando demora um pouco mais a responder (cerca de 46 ms estimados com o jogo a 30 FPS), objetos rápidos podem mostrar falhas e o jogo precisa segurar o FPS base com folga de GPU. Não é indicado para jogos competitivos.

### 6. Agente de IA com LangGraph

O projeto utiliza **LangGraph** para orquestrar estados e decisões. Uma IA pode reescrever a explicação em linguagem simples, mas é **opcional**: sem ela, o agente usa o texto das regras e funciona igual. O usuário escolhe na aba:

| Opção | Memória RAM | Internet | Observação |
|---|---|---|---|
| **Sem IA** (padrão) | Nada a mais | Não | Texto das regras |
| **IA na nuvem (Groq)** | Quase nada | Sim | Precisa da chave gratuita do próprio usuário |
| **IA local (Qwen3 0.6B)** | Cerca de 0,8 GB por uns 3 s | Não | Só se a pasta `ia/` acompanhar o programa |

O agente pode:

1. Observar o jogo escolhido na interface.
2. Aguardar o período inicial de estabilização.
3. Medir FPS e utilização dos principais recursos.
4. Comparar o FPS atual com a **meta definida pelo usuário**.
5. Detectar queda persistente abaixo da meta.
6. Calcular o déficit percentual e inspecionar a qualidade gráfica atual, quando suportada.
7. Selecionar um nível de preset, sempre mais leve que o atual, usando **regras programadas em Python**.
8. Pedir à IA escolhida, se houver, uma **explicação textual** dessa decisão.
9. Abrir uma janela nativa do Windows para **aprovação**.
10. Quando aprovado e viável: aplicar o preset, configurar nitidez opcional e tentar reiniciar o jogo via atalho configurado.

#### Parâmetros atuais do monitoramento

| Parâmetro | Comportamento padrão no código |
|---|---|
| Aquecimento inicial | **120 s** após a detecção de um jogo |
| Janela de captura de FPS | **2 s** por leitura do PresentMon |
| Queda persistente | **10 s** abaixo da meta antes de invocar o agente |
| Espera depois de aplicar | **120 s** |
| Espera depois de um “Não” | **15 min** |
| Meta inicial da rotina | **30 FPS** quando não fornecida outra meta |
| IA local (opcional) | [llama.cpp](https://github.com/ggml-org/llama.cpp) com Qwen3 0.6B, carregado só durante a explicação |
| IA na nuvem (opcional) | Groq, modelo `openai/gpt-oss-20b`, com espera máxima de 12 s |

O botão **Pausar** suspende novas leituras e sugestões no loop de monitoramento; o botão **Ativar** pode retomar o processo.

> **Como a IA é usada de verdade:** o modelo só reescreve a **justificativa textual**, e o texto é descartado se trouxer número novo, promessa ou outro idioma. O nível de preset é definido por condicionais do próprio `agent.py`, considerando o déficit e a qualidade atual. Isso significa que o sistema é **híbrido (IA + regras determinísticas)**, e não um modelo treinado para prever o melhor preset.

> **Atenção ao desligamento:** depois do “Sim”, o jogo recebe um pedido para fechar e, se não responder em 10 s, é encerrado. Salve o progresso antes.

### 7. FPS real com PresentMon

O módulo `fps_presentmon.py` usa o **PresentMon 2.x** para obter dados de apresentação de quadros e calcula uma média de FPS a partir dos intervalos entre frames registrados em CSV.

- Integração com **ETW** (*Event Tracing for Windows*).
- Identificação do jogo pelo nome do processo.
- Capturas temporárias com tratamento de falhas.
- Cálculo baseado nos tempos entre quadros, em vez de contar simplesmente as linhas por um tempo nominal.
- Tratamento de leitura inválida para não confundir falha do monitor com **0 FPS**.
- Para NVIDIA, tentativa de consulta da GPU/VRAM via `nvidia-smi`; para outras GPUs, tentativa de consulta de contadores do Windows.

A captura pode exigir **execução como administrador** ou permissões adequadas de monitoramento de desempenho no Windows.

### 8. Otimização de CPU e RAM

O módulo `otimizador_recursos.py` observa níveis elevados de uso e pode recomendar o fechamento de aplicações conhecidas em segundo plano.

- Gatilho padrão: **95% de CPU ou RAM**, em **3 leituras seguidas**.
- Intervalo entre sugestões: **5 minutos**.
- Lista permitida de candidatos (por exemplo, navegadores, Discord e Spotify). A Steam nunca é fechada.
- Filtragem de processos protegidos, do sistema e de outros usuários.
- Confirmação antes de tentar fechar aplicações.
- Tentativa de encerramento normal e, se necessário, **forçado**.

> O fechamento pode causar perda de conteúdo não salvo. A lista de aplicações candidatas não implica que todas serão encerradas a cada execução.

### 9. Filtros de imagem (FSR 1 e NIS) em quatro lugares

Nitidez e ampliação com **Padrão (leve)**, **AMD FSR 1** ou **NVIDIA NIS** e quatro níveis de nitidez (Baixa, Média, Alta e Extremo; no FSR 1 o Extremo aplica o realce duas vezes, para quem quer mais efeito, e pode mostrar halos), com as mesmas opções em quatro abas:

| Aba | Como o filtro é usado |
|---|---|
| Filtros de Imagem | Liga em qualquer janela, sem gerar quadros e sem preset |
| Gerador de Quadros | Junto com a geração de quadros |
| Agente de IA | Marque *Ligar o filtro junto com o preset sugerido pelo agente*, ou use APLICAR FILTRO: o filtro liga sozinho quando o jogo abrir |
| Empurrãozinho | Igual ao agente, junto com APLICAR PRESET ou com APLICAR FILTRO |

Nas abas Agente de IA e Empurrãozinho o pedido vale enquanto o Roda Liso estiver aberto (não é gravado); quem liga o filtro é o motor do Gerador de Quadros, então só um dos dois fica ligado por vez. O antigo filtro por ReShade saiu da interface; o arquivo `nitidez.py` não é mais usado.

### 10. Otimizador de sistema operacional

O painel `otimizador_so.py` reúne **11 grupos de ajustes** para Windows, com verificação de estado, seleção de opções e tentativa de reversão.

| Grupo | Ajuste | Efeito principal |
|---|---|---|
| Essenciais | Consumer Features | Reduz sugestões e conteúdo promocional. |
| Essenciais | Delivery Optimization | Ajusta o compartilhamento P2P de atualizações. |
| Essenciais | Localização | Desativa recursos de localização. |
| Essenciais | Sugestões da Store | Reduz sugestões na pesquisa do Windows. |
| Essenciais | Serviços | Altera o modo de inicialização de serviços selecionados. |
| Essenciais | Telemetria | Altera políticas e serviços de diagnóstico. |
| Essenciais | Widgets | Desliga os Widgets. Se o Windows proteger a opção, abre a tela certa para o usuário confirmar. |
| Preferências | Bing no Menu Iniciar | Desativa resultados web na pesquisa local. |
| Avançado | Microsoft Edge | Aplica políticas para reduzir recursos opcionais. |
| Avançado | OneDrive | Impede de abrir e sincronizar, por política oficial. O programa e os arquivos ficam no PC. |
| Avançado | IA do Windows | Desliga o serviço de IA, o Clique para Fazer, a IA do Bloco de Notas e o Copilot integrado. |

Nenhum item desinstala nada. Versões antigas removiam Widgets, OneDrive e apps de IA; **Reverter** ainda sabe reinstalá-los pela internet.

**Recursos adicionais:**

- Exibição de descrição, benefícios previstos, impactos e risco de cada opção.
- Estimativas de memória liberada, **não medições verificadas**.
- Registro de estado anterior em `rodaliso_so_backup.json`.
- Leitura do estado após aplicar os ajustes.
- Reversão para o estado exato de antes.
- Opção de criar **ponto de restauração** do sistema.

> **Atenção ao OneDrive:** enquanto ele estiver desativado, nada é enviado para a nuvem e os arquivos "somente online" não abrem. Se Documentos, Área de Trabalho ou Imagens ficam no OneDrive, baixe tudo antes.

### 11. Interface e personalização

- Temas **noturno** e **claro**.
- Preferência de aparência persistida em `rodaliso_tema.json`.
- Ajustes para escalonamento de tela (DPI).
- Componentes e abas que se reorganizam conforme o espaço disponível.
- Cores de status, indicadores e caixas de confirmação.

---

## Jogos e compatibilidade

| Jogo | Presets e agente | Nitidez por ReShade |
|---|:---:|:---:|
| The Witcher 3 (2015) | Sim | Sim |
| Cyberpunk 2077 | Sim | Sim |
| GTA V | Sim (Legacy) | Só no modo história |
| Resident Evil 3 Remake | Sim | - |
| Assassin's Creed IV Black Flag | Sim | - |
| Counter-Strike 2 | - | Bloqueado |
| Red Dead Redemption 2 | - | Instalação manual |

O **Gerador de Quadros** não depende desta lista: funciona com qualquer jogo em janela sem bordas.

---

## Tecnologias utilizadas

| Camada | Tecnologias | Aplicação |
|---|---|---|
| Linguagem | **Python** | Lógica de aplicação e integração com Windows |
| Interface | **Tkinter, ttk** | Janelas, abas, menus e controles |
| Orquestração | **LangGraph** | Grafo de estados do agente |
| IA local | **llama.cpp, Qwen3 0.6B** | Explicações em linguagem simples, sem internet |
| IA na nuvem | **API da Groq** | A mesma função sem ocupar a memória do PC |
| Energia AMD | **PawnIO, módulo RyzenSMU** | Leitura e ajuste do processador |
| Monitoramento | **PresentMon, ETW** | Captura de tempos entre quadros e FPS |
| Processos/recursos | **psutil** | CPU, RAM, processos e gerenciamento |
| Hardware/SO | **PowerShell, CIM/WMI, winreg, ctypes** | Consulta e ajustes no Windows |
| Gerador de quadros | **C++20, Direct3D 11, Windows.Graphics.Capture, DirectComposition** | Captura, interpolação e apresentação |
| Gráficos | **ReShade, shader CAS** | Nitidez de pós-processamento |
| Persistência | **JSON, arquivos `.ini`, `.cfg` e configurações de jogos** | Preferências, presets e backups |
| Automação | **GitHub Actions** | Pipeline de análise e empacotamento |
| Distribuição | **PyInstaller** | Geração da pasta com o `.exe` |

**Observação:** não há implementação de PostgreSQL, RAG ou treinamento de modelo próprio nos arquivos principais examinados.

---

## Instalação e execução

### Pré-requisitos

- **Windows 10 ou 11** (o código utiliza APIs específicas do Windows).
- **Python 3.13** ou mais novo (o desenvolvimento usa o 3.14).
- **Git**, para clonar o repositório.
- Internet só para abrir tutoriais, reinstalar apps do Windows e, se escolhida, usar a IA na nuvem.
- Permissões administrativas ou equivalentes para algumas medições e otimizações de sistema.
- Jogos e arquivos de configuração compatíveis instalados localmente.

### 1. Clone o repositório

```powershell
git clone https://github.com/felipeantoniofox/RodaLiso-.git
cd RodaLiso-
```

### 2. Crie e ative um ambiente virtual

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

> Se a política de execução do PowerShell impedir a ativação, use o terminal `cmd` com `.venv\Scripts\activate.bat` ou invoque diretamente `.venv\Scripts\python.exe`.

### 3. Instale as dependências Python

```powershell
python -m pip install -r requirements.txt
```

### 4. Explicações com IA (opcional)

**Na nuvem:** crie uma chave gratuita no [site da Groq](https://console.groq.com/keys), abra a aba **Agente de IA**, escolha **IA na nuvem** e cole a chave. Ela fica cifrada pelo Windows em `%LOCALAPPDATA%\RodaLiso`. Nunca coloque a chave no código nem no programa publicado.

**Local:**

```powershell
python ferramentas/baixar_ia.py
```

Baixa o llama.cpp e o modelo (cerca de 630 MB) para a pasta `ia/`, conferindo o SHA-256 de cada arquivo. Se a pasta existir ao gerar o programa, ela vai junto, e quem joga não baixa nada. Sem ela, o agente usa o texto das regras.

### 5. Execute a aplicação

```powershell
python roda_liso.py
```

Para o monitoramento de FPS, o repositório inclui `PresentMon.exe` na raiz, onde `fps_presentmon.py` espera encontrá-lo. Caso o monitor retorne falhas de ETW, confirme as permissões do Windows e a compatibilidade do executável.

### 6. Permissões

Precisam de **administrador**: medir o FPS de outro programa (Agente de IA), o Otimizador de SO, a Performance AMD e a trava de FPS do gerador. O Gerador de Quadros funciona sem isso, mas com menos fluidez quando o jogo usa toda a placa de vídeo. Presets não precisam.

### 7. Gerar o programa

```powershell
python -m pip install -r requirements-dev.txt
native\compilar.bat                      # só se mudar o código C++ (precisa do Visual Studio Build Tools 2022)
python -m pytest -q
python ferramentas\gerar_licencas.py
pyinstaller --noconfirm RodaLiso.spec
dist\RodaLiso\RodaLiso.exe --autoteste   # grava o resultado em %LOCALAPPDATA%\RodaLiso\autoteste.txt
```

O resultado é a pasta `dist/RodaLiso`. Antes de publicar, leia [docs/ANALISE_STEAM.md](docs/ANALISE_STEAM.md).

---

## Como usar

<details>
<summary><strong>Fechar apps que ficam em segundo plano</strong></summary>

1. Abra **Apps em 2º plano**.
2. Marque os apps que podem ser encerrados.
3. Ligue a primeira opção e confirme.
4. Deixe o Roda Liso aberto. O que for fechado aparece no histórico da aba.

</details>

<details>
<summary><strong>Usar a Performance AMD</strong></summary>

1. Instale o [PawnIO](https://pawnio.eu/) e abra o Roda Liso como administrador, com o notebook na tomada.
2. Feche o Universal x86 Tuning Utility ou outro programa parecido.
3. Escolha o consumo (**Máximo que o notebook aceitar** descobre o teto sozinho), o clock ou os dois e clique em **ATIVAR**. Suba o clock um passo por vez e teste no jogo.
4. Clique em **DESLIGAR** para voltar ao padrão.

</details>

<details>
<summary><strong>Aplicar um preset gráfico</strong></summary>

1. Feche o jogo e abra **Empurrãozinho**.
2. Escolha o jogo e o nível.
3. Confira, à direita, o que vai mudar no seu arquivo.
4. Clique em **Aplicar preset**. Se o arquivo não for encontrado, use **Localizar arquivo**.
5. Não gostou? **Reverter** devolve a configuração original.

</details>

<details>
<summary><strong>Usar o Gerador de Quadros</strong></summary>

1. Abra o Roda Liso como administrador (há um botão para isso na aba).
2. No jogo, escolha o **modo janela** ou janela sem bordas. Para a ampliação em tela cheia valer a pena, use uma resolução menor que a do monitor (por exemplo 1280x720).
3. Com o jogo na frente, aperte **Alt+B**. Aperte de novo para desligar. O Roda Liso precisa estar aberto (pode ficar minimizado).
4. Para a trava de FPS, instale o RivaTuner. Sem ele, limite o FPS nas opções do próprio jogo (30 em monitor de 60 Hz).
5. **Ctrl+Alt+F9** também desliga.

</details>

<details>
<summary><strong>Ativar o agente de IA</strong></summary>

1. Abra o Roda Liso como administrador.
2. Abra **Agente de IA**.
3. Selecione o jogo desejado na interface e a meta de FPS.
4. Se desejar, habilite a opção de nitidez e escolha uma intensidade.
5. Clique em **Ativar Agente** e inicie o jogo.
6. Aguarde o período inicial de aquecimento e as medições.
7. Em caso de desempenho insuficiente persistente, analise a recomendação.
8. **Aceite ou recuse** a aplicação do preset.
9. Utilize **Pausar Agente** para interromper novas leituras e sugestões.

**Importante:** a detecção do processo, os presets e os atalhos de reinício não são equivalentes para todos os jogos. **Salvar o jogo antes de aprovar uma alteração é essencial.**

</details>

<details>
<summary><strong>Ativar ou remover nitidez</strong></summary>

1. Abra a aba **Agente de IA**.
2. Selecione um jogo cadastrado e o nível de nitidez.
3. Utilize o controle de aplicação do filtro.
4. (Legado) O antigo filtro por ReShade não aparece mais na interface.
5. Para desfazer, use a opção de remoção do filtro.

**Atenção:** efeitos que se integram ao renderizador podem ser incompatíveis com jogos online, anticheats ou outros injetores. O projeto bloqueia CS 2 para esse recurso.

</details>

<details>
<summary><strong>Usar o otimizador do Windows</strong></summary>

1. Abra **Otimizador de SO**.
2. Leia a descrição, impactos negativos e nível de risco de cada opção.
3. Considere criar um ponto de restauração antes de modificar o Windows.
4. Selecione apenas as alterações que compreende.
5. Aplique as opções desejadas e confira o status.
6. Use a reversão se precisar restaurar o estado anterior, lembrando que remoções de aplicativos podem exigir reinstalação.

**Não aplique indiscriminadamente todos os ajustes, especialmente os classificados como avançados.**

</details>

---

## Arquitetura e fluxo da IA

### Visão dos componentes

| Componente | Responsabilidade | Integração principal |
|---|---|---|
| `roda_liso.py` | Interface principal, seleção de jogos e comandos do usuário. | `monitor.py`, `tema.py` e otimizador do Windows. |
| `monitor.py` | Detecta processos e acompanha o desempenho do jogo. | `fps_presentmon.py` e `otimizador_recursos.py`. |
| `fps_presentmon.py` | Captura tempos entre quadros e calcula o FPS médio. | PresentMon e arquivos CSV temporários. |
| `otimizador_recursos.py` | Identifica uso elevado de CPU ou RAM e solicita autorização para fechar aplicativos. | `psutil` e recursos do Windows. |
| `agent.py` | Coordena a análise de desempenho e a solicitação de autorização. | LangGraph, `ia.py` e `tools.py`. |
| `ia.py` | Guarda a escolha do usuário: regras, IA local ou nuvem. | `ia_local.py` e `ia_nuvem.py`. |
| `tools.py` | Fecha o jogo, pede o preset ao motor e reabre. | `presets_motor.py` e Steam. |
| `presets_motor.py` | Cria o preset a partir do arquivo do usuário, com backup e reversão. | `presets_jogos.py`. |
| `gerador_quadros.py` | Tela do gerador e ponte com a DLL. | `rl_framegen.dll` (código em `native/`) e `atalho.py`. |
| `atalho.py` | Registra o atalho escolhido e a janela para trocá-lo. | Windows (`RegisterHotKey`). |
| `caminhos.py` | Separa os arquivos do programa dos dados do usuário. | Todos os módulos. |
| `nitidez.py` | Legado: filtro CAS por ReShade, sem uso na interface atual. | ReShade e shaders. |
| `automacao_jogos.py`, `perfis_jogo.py`, `filtros_ui.py` | Vigia de processos, perfis de jogo e bloco de filtro das abas. | psutil, `gerador_quadros.py`. |
| `assistente.py` | Assistente de dúvidas da aba Tutoriais (manual, conversa, limpeza da resposta). | `ia_nuvem.py`, `ia_local.py`. |
| `otimizador_so.py` | Aplica e reverte ajustes do sistema operacional. | Registro, serviços e PowerShell. |
| `amd_energia.py` | Lê e ajusta o processador, com vigilância de temperatura. | PawnIO. |
| `segundo_plano.py` | Encerra apps escolhidos que ficaram sem janela. | `psutil` e janelas do Windows. |
| `paineis.py` | Telas de Performance AMD e Apps em 2º plano, e escolha da IA. | `amd_energia.py`, `segundo_plano.py` e `ia.py`. |

### Fluxo do agente de IA

| Etapa | Módulo ou ação | O que acontece |
|:---:|---|---|
| 1 | Interface | O usuário ativa o agente e define a meta de FPS. |
| 2 | `monitor.py` | O aplicativo espera o jogo escolhido abrir. |
| 3 | `fps_presentmon.py` | O PresentMon captura dados de quadros e calcula o FPS. |
| 4 | Verificação de desempenho | O monitor compara o FPS capturado com a meta configurada. |
| 5 | Detecção de queda | Caso a taxa fique abaixo da meta pelo período configurado, o agente é acionado. |
| 6 | `calcular_deficit` | Calcula o déficit percentual e verifica a qualidade gráfica atual, quando possível. |
| 7 | `sugerir_otimizacao` | Regras Python escolhem o preset; a IA escolhida, se houver, reescreve a explicação. |
| 8 | `notificar_windows` | Solicita aprovação do usuário para alterar a configuração. |
| 9A | Usuário recusa | O fluxo termina sem aplicar alterações. |
| 9B | Usuário aprova | O fluxo chama `executar_mudancas`. |
| 10 | `executar_mudancas` | Aplica backup e preset; opcionalmente ajusta a nitidez e tenta reiniciar o jogo. |
| 11 | Encerramento | Registra o resultado da execução. |

### Estados do LangGraph

| Estado | Entrada | Saída / próxima etapa |
|---|---|---|
| `calcular_deficit` | Telemetria e meta de FPS. | Déficit e qualidade atual; continua para `sugerir_otimizacao`. |
| `sugerir_otimizacao` | Déficit, qualidade atual e presets. | Texto de recomendação e preset escolhido; continua para `notificar_windows`. |
| `notificar_windows` | Recomendação e dados do jogo. | Resposta do usuário; passa para a verificação de autorização. |
| `checar_autorizacao` | Resposta do usuário. | Se aprovada, executa mudanças; caso contrário, encerra. |
| `executar_mudancas` | Preset escolhido e autorização. | Status da aplicação; encerra o fluxo. |

O estado compartilhado `RodalisoState` armazena telemetria, déficit percentual, qualidade atual, recomendação, aprovação e status final.

**Fórmula utilizada para o déficit:**

```text
deficit (%) = max(0, (FPS_alvo - FPS_atual) / FPS_alvo × 100)
```

> A regra de escolha de preset tem limites fixos no `agent.py`. O uso de um LLM **não significa que ele execute comandos arbitrários**: a aplicação de configurações passa pelas funções existentes em `tools.py`.

### Principais arquivos

```text
RodaLiso-/
├── roda_liso.py               # Janela principal e abas
├── presets_jogos.py           # Tabelas: opções e valores dos 6 níveis de cada jogo
├── presets_motor.py           # Cria, aplica e reverte presets
├── gerador_quadros.py         # Tela do gerador e ponte com a DLL
├── native/                    # Motor do gerador em C++ e HLSL, e a janela de teste
├── rl_framegen.dll            # Motor compilado
├── agent.py                   # Estados e regras do agente
├── ia.py                      # Escolha: regras, IA local ou nuvem
├── ia_local.py                # Explicação por IA no próprio PC
├── ia_nuvem.py                # Explicação por IA na Groq, com a chave do usuário
├── atalho.py                  # Atalho de teclado do gerador
├── amd_energia.py             # Consumo e clock da iGPU em notebooks Ryzen
├── segundo_plano.py           # Apps que ficaram abertos sem janela
├── paineis.py                 # Telas das duas abas acima
├── pawnio/                    # Módulo assinado do PawnIO.Modules (LGPL-2.1)
├── tools.py                   # Fecha, aplica e reabre o jogo
├── monitor.py                 # Detecção do jogo e loop de monitoramento
├── fps_presentmon.py          # Captura de FPS via PresentMon
├── confirmacao.py             # Confirmação nativa do Windows
├── otimizador_recursos.py     # Sugestões de liberação de CPU/RAM
├── otimizador_so.py           # Painel de ajustes do Windows
├── nitidez.py                 # legado (ReShade), sem uso na interface
├── tema.py                    # Temas, estilos e componentes da interface
├── caminhos.py                # Pasta do programa x pasta de dados do usuário
├── PresentMon.exe             # Ferramenta da Intel (MIT)
├── licencas/                  # Textos de licença de terceiros
├── ferramentas/               # Gera as licenças e baixa a IA local
├── tests/                     # Testes automáticos
├── docs/                      # Análise para a Steam e política de privacidade
└── RodaLiso.spec              # Receita do programa publicado (lista branca de arquivos)
```

Preferências, backups e estado ficam em `%LOCALAPPDATA%\RodaLiso`, nunca na pasta do programa.

---

## Segurança e reversão

O projeto inclui mecanismos de proteção, mas também realiza ações potencialmente invasivas. Antes de usar:

1. **Salve seus jogos e documentos** antes de permitir o fechamento de processos.
2. **Faça backup de configurações**; os backups automáticos dependem de caminhos e permissões válidos.
3. **Não compartilhe `api.env`** nem chaves de API.
4. **Revise alterações no Windows**: Registro, serviços e aplicativos podem ser afetados.
5. **Respeite anticheats e regras de jogos online**; instalar filtros de terceiros pode causar conflitos ou penalidades.
6. **Prefira alterações graduais**, medindo FPS, frametime e estabilidade antes e depois.
7. **Não interprete estimativas de RAM como ganhos garantidos.**

| Ação | Reversão prevista | Observação |
|---|---|---|
| Preset (manual ou pelo agente) | Original em `%LOCALAPPDATA%\RodaLiso\backups` | Desinstalar o programa não apaga o backup. |
| Nitidez CAS | Restauração de preset/configuração anterior | Dependência do estado salvo e da instalação do ReShade. |
| Políticas/serviços do Windows | Snapshot de valores anteriores | Requer privilégios, e o resultado depende do Windows. |
| Remoção de aplicativos do Windows | Reinstalação ou recuperação parcial | Pode exigir internet, Store, `winget` ou reparo. |

---

## Integração contínua (DevSecOps)

O workflow `.github/workflows/devsecops.yml` roda a cada push e pull request:

1. **Falha** se houver chave de API ou material de terceiros versionado.
2. Compila o gerador de quadros em C++.
3. Roda os testes automáticos.
4. Analisa o código com Bandit e as dependências com pip-audit.
5. Gera as licenças e o programa, e confere o pacote com `--autoteste`.

O programa gerado **não leva chave de API**. Acompanhe em [**Actions: RodaLiso**](https://github.com/felipeantoniofox/RodaLiso-/actions).

---

## Roadmap e oportunidades

Abaixo estão **ideias para evolução**, e **não funcionalidades prometidas como prontas**:

- [x] Criar `requirements.txt` ou `pyproject.toml` com versões controladas.
- [x] Adicionar instalador/empacotamento que inclua todos os recursos necessários.
- [x] Separar arquivos de estado e backups da pasta de código e do controle de versão.
- [x] Adicionar testes automatizados para regras, caminhos, presets e reversões.
- [ ] Validar cada nível de preset dentro dos jogos e ampliar a lista.
- [ ] Validar o Gerador de Quadros em jogos reais e em placas NVIDIA e Intel.
- [ ] Testar a Performance AMD em outros notebooks Ryzen 6000 e 7035.
- [x] Fazer a seleção da interface filtrar explicitamente o jogo monitorado.
- [ ] Medir FPS médio, **1% low**, frametime e variação antes/depois de ajustes.
- [ ] Adicionar histórico de benchmarks reproduzíveis e comparações.
- [ ] Aprimorar o tratamento de exceções e mensagens de falha de cada integração.
- [ ] Revisar o risco de alterações agressivas do Windows e exigir confirmações adequadas.
- [ ] Criar documentação de contribuição e capturas reais da interface.

---

## Como contribuir

Sugestões, correções e melhorias podem ser discutidas por meio de [**Issues**](https://github.com/felipeantoniofox/RodaLiso-/issues) e [**Pull Requests**](https://github.com/felipeantoniofox/RodaLiso-/pulls).

Ao propor uma mudança, procure informar:

- Versão do Windows e do Python;
- Jogo, versão e launcher utilizados, quando aplicável;
- Hardware, drivers e etapas para reproduzir o comportamento;
- Logs e mensagens de erro **sem chaves de API, tokens ou dados pessoais**;
- Efeito esperado versus resultado observado;
- Como a alteração foi testada e revertida.

---

## Perguntas frequentes

<details>
<summary><strong>O Roda Liso aumenta FPS automaticamente em qualquer jogo?</strong></summary>

Não. O monitoramento reconhece um conjunto específico de executáveis e a aplicação de presets depende de arquivos cadastrados. Ganhos de desempenho não são garantidos.

</details>

<details>
<summary><strong>Preciso de internet para usar o programa?</strong></summary>

Não. Só os tutoriais e a reinstalação de apps do Windows usam a rede, além da IA na nuvem, se você escolher essa opção.

</details>

<details>
<summary><strong>O agente de IA toma decisões sem minha autorização?</strong></summary>

O fluxo de aplicação de presets possui uma etapa de confirmação antes das alterações. Entretanto, outras ações da interface podem modificar arquivos ou o Windows quando acionadas pelo usuário; revise cada operação.

</details>

<details>
<summary><strong>O programa tem o FSR 1.0 completo?</strong></summary>

Sim: o código aberto original da AMD (EASU e RCAS, licença MIT) e o NVIDIA Image Scaling (licença MIT) estão no motor do Gerador de Quadros e funcionam em placa de qualquer marca. É a versão 1: não usa dados do jogo como o FSR 2 e posteriores.

</details>

<details>
<summary><strong>Posso usar o projeto em Linux ou macOS?</strong></summary>

A implementação atual é direcionada ao Windows e utiliza ETW, Registro, PowerShell e APIs específicas desse sistema. Não há suporte multiplataforma demonstrado.

</details>

<details>
<summary><strong>O projeto utiliza um banco PostgreSQL ou RAG?</strong></summary>

Não nos módulos principais atualmente presentes. Preferências e snapshots usam JSON, e a IA opcional é um modelo local.

</details>

---

## Referências e ferramentas de terceiros

- [Python](https://www.python.org/): linguagem de programação.
- [LangGraph](https://github.com/langchain-ai/langgraph): orquestração de agentes e estados.
- [llama.cpp](https://github.com/ggml-org/llama.cpp) e [Qwen3](https://huggingface.co/Qwen/Qwen3-0.6B-GGUF): IA local.
- [PawnIO](https://pawnio.eu/) e [PawnIO.Modules](https://github.com/namazso/PawnIO.Modules): acesso ao processador.
- [RyzenAdj](https://github.com/FlyGoat/RyzenAdj): documentação dos comandos dos processadores Ryzen.
- [Intel PresentMon](https://github.com/GameTechDev/PresentMon): ferramenta de análise de apresentação de quadros.
- [ReShade](https://reshade.me/): plataforma de pós-processamento gráfico.
- [AMD FidelityFX](https://gpuopen.com/fidelityfx/): família de tecnologias gráficas.
- [psutil](https://github.com/giampaolo/psutil): informações de recursos e processos.
- [DXVK](https://github.com/doitsujin/dxvk): camada Direct3D/Vulkan citada nos tutoriais e configurações.
- [WinUtil](https://github.com/ChrisTitusTech/winutil): base dos ajustes do Otimizador de SO.

**Marcas, jogos e ferramentas mencionados pertencem a seus respectivos titulares.** As integrações com terceiros não implicam endosso oficial.

### Licenciamento

As licenças do que acompanha o programa estão em `licencas/` e, completas, em `LICENCAS_TERCEIROS.txt` (gerado no build). O projeto **ainda não tem um `LICENSE` próprio**: sem ele, vale “todos os direitos reservados”.

---

<div align="center">

### Mais controle. Mais informação. Ajustes conscientes.

**Roda Liso: Performance Hub**

Desenvolvido como projeto de software para explorar **monitoramento, otimização e integração de IA** na experiência de jogos para PC.

[Voltar ao topo](#roda-liso)

</div>
