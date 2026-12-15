# Roda Liso: direitos autorais e publicação na Steam

Análise técnica de 13/12/2026. Não é parecer jurídico: antes de vender, confirme os pontos de licença com um advogado.

## Faça primeiro

1. **Revogue a chave da Groq.** O `.gitignore` antigo estava em UTF-16 e o Git não conseguia lê-lo, então o `api.env` pode ter ido para o GitHub. Em 14/12/2026 essa chave ainda funcionava: revogue no [console da Groq](https://console.groq.com/keys) e crie outra só para o seu uso. Apagar o arquivo do repositório não basta, porque ele continua no histórico.
2. **Tire do repositório público o que não é seu.** O `.gitignore` novo só impede arquivos novos. Os que já foram enviados saem com:

   ```powershell
   git rm -r --cached --ignore-unmatch api.env presets capas backup "backup de vdd" "outras coisas" "Parametros do crysis adquirido" Rodaliso_Backups shaders rodaliso_tema.json rodaliso_nitidez.json rodaliso_so_backup.json
   ```

   Os arquivos continuam no seu PC. Para remover também do histórico, o mais simples é criar um repositório novo só com os arquivos atuais.

## O que não pode ser distribuído

A Steam proíbe publicar conteúdo sobre o qual você não tem direitos e aplicativos que modificam o computador do cliente de forma inesperada ou prejudicial ([regras de publicação](https://partner.steamgames.com/doc/gettingstarted/onboarding)).

| Item | Problema | Situação |
|---|---|---|
| `presets/` | Arquivos gerados pelos jogos, com dados do seu PC (resolução 1360x768, GTX 950, idioma, teclas) | Substituído: o preset nasce do arquivo do usuário |
| `capas/gtav.png` | Arte da Rockstar | Fora do programa: a aba Diagnóstico foi removida |
| `Parametros do crysis adquirido/` | Arquivos obtidos de um jogo da Crytek | Não é usado nem empacotado |
| `outras coisas/` | Instaladores de drivers e RyzenAdj, cujo pacote de Windows traz o driver WinRing0, [bloqueado pelo Microsoft Defender](https://support.microsoft.com/en-us/windows/security/threat-malware-protection/microsoft-defender-antivirus-alert-vulnerabledriver-winnt-winring0) | Não é usado nem empacotado |
| ReShade | O autor pede para [não repassar os arquivos e indicar o site](https://reshade.me) | A versão publicada só abre o site oficial |
| `assets/velocimetro.png` | Origem desconhecida | **Pendente:** confirme que é sua ou troque |

Nomes de jogos podem ser citados para dizer com o que o programa é compatível. Não use logotipos, capas ou imagens dos jogos na página da loja, nem dê a entender parceria. Também evite citar o Lossless Scaling na página.

### O que pode, com aviso de licença

PresentMon (MIT), AMD FidelityFX CAS e FSR 1 (MIT), NVIDIA Image Scaling (MIT), WinUtil (MIT), llama.cpp (MIT), modelo Qwen3 0.6B (Apache-2.0), Python, psutil, LangGraph e dependências têm licenças permissivas ou MPL-2.0. Nenhuma é GPL, que [não combina com o Steamworks SDK](https://partner.steamgames.com/doc/sdk/uploading/distributing_opensource). O módulo `pawnio/RyzenSMU.bin` é LGPL-2.1: vai como arquivo separado, sem alteração, com a licença e o endereço do código-fonte. Os textos vão no `LICENCAS_TERCEIROS.txt`, gerado a cada build. A MIT libera o código, não as marcas: "AMD FSR" e "NVIDIA NIS" aparecem só para dizer qual algoritmo está sendo usado, sem logotipos e sem sugerir parceria ou aprovação das fabricantes.

## Riscos por função

| Função | Risco | O que foi feito | Pendente |
|---|---|---|---|
| Presets | Baixo | Só muda opções gráficas, com prévia, backup e reversão | Testar cada nível dentro dos jogos |
| Gerador de quadros | Baixo a médio | Não injeta nada; avisa em jogos competitivos; o atalho usa o registro do Windows e consulta só as teclas dele, sem gancho de teclado; o mouse só é preso com a imagem ampliada e o jogo na frente | Testar em jogos reais. Cada anticheat decide o que aceita |
| Trava de FPS (RivaTuner) | Médio | O programa não distribui o RivaTuner: só grava o limite no perfil do jogo que o usuário escolheu e devolve depois; não trava jogos competitivos | O RivaTuner injeta no jogo. Dizer na página da loja que a trava depende dele |
| Otimizador de SO | Médio | Nada é desinstalado: tudo é desativado, com aviso, backup e reversão testada | Ainda mexe em serviços e políticas do Windows; a decisão final é da Valve |
| Agente de IA | Baixo a médio | Regras decidem; IA opcional, local ou na nuvem, desligada por padrão. Na nuvem, a chave é do usuário, com aviso do que é enviado | Declarar a IA (abaixo) |
| Nitidez por ReShade | Médio | CS 2 bloqueado; sem download na versão publicada | A nitidez do gerador já cobre essa função |
| Fechar programas | Baixo a médio | Desligado por padrão, lista permitida escolhida pelo usuário; nunca fecha a Steam | - |
| Performance AMD | **Alto** | Pedido de até 50% no consumo e 20% no clock, sem passar do teto da BIOS; retirada a 90 °C, aviso e confirmação, nada permanente no processador; o driver é instalado pelo usuário | Muda limites do hardware e depende de um driver externo: **pergunte à Valve antes** ou lance sem a aba. Testar em mais notebooks |

### IA

A Steam pede para declarar IA que gera conteúdo durante o uso e descrever as proteções ([pesquisa de conteúdo](https://partner.steamgames.com/doc/gettingstarted/contentsurvey)). Texto sugerido para o formulário:

> O programa pode exibir uma frase, gerada por um modelo de linguagem, que explica uma recomendação de configuração gráfica. A recomendação é decidida por regras fixas, não pela IA. A IA não executa ações, não recebe texto do usuário e recebe apenas nome do jogo, FPS, uso da GPU e o texto montado pelas regras. O usuário escolhe entre um modelo no próprio computador, sem internet, e um serviço na nuvem (Groq), com a chave dele e aviso prévio. A resposta tem no máximo 260 caracteres e é descartada se trouxer números novos, promessas ou outro idioma. O recurso é opcional e vem desligado.

**Nunca publique com a sua chave dentro.** Qualquer pessoa consegue extrair a chave do programa e gastar o seu limite. O pacote não leva o `api.env`, e o `--autoteste` confere isso. Cada jogador usa a chave gratuita dele; confirme os termos da Groq antes de lançar e informe na página da loja que a opção depende de um serviço externo.

A IA local só aparece se a pasta `ia/` existir ao gerar o programa (cerca de 630 MB a mais). Sem ela, continuam a nuvem e o texto das regras.

## Antes de enviar

- [ ] Chave antiga revogada e repositório limpo
- [ ] Nenhum `api.env` dentro da pasta `dist/RodaLiso`
- [ ] Logotipo e ícone de autoria confirmada
- [ ] Cada nível de preset testado em cada jogo
- [ ] Gerador testado em jogos reais, com placas NVIDIA, AMD e Intel
- [ ] [PRIVACIDADE.md](PRIVACIDADE.md) preenchida, revisada e publicada
- [ ] Performance AMD e Otimizador de SO descritos ao suporte do Steamworks antes do envio
- [ ] Página sem promessa de FPS: diga "pode melhorar" e cite os limites do gerador
- [ ] Requisitos na loja: Windows 10 versão 2004 ou mais novo, placa com Direct3D 11; RivaTuner só para a trava de FPS
- [ ] `RodaLiso.exe` assinado digitalmente (reduz alertas do SmartScreen e de antivírus)
- [ ] Teste em um PC sem Python e em uma conta sem administrador
