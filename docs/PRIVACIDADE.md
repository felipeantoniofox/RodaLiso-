# Política de Privacidade do Roda Liso

> Rascunho técnico, escrito a partir do que o código faz. Preencha os campos entre colchetes e peça a revisão de um advogado antes de publicar.

**Responsável:** [nome ou empresa] · **Contato:** [e-mail] · **Atualizada em:** [data]

## Resumo

O Roda Liso funciona no seu computador. Ele não tem conta, anúncios nem estatísticas de uso, e não envia nada ao desenvolvedor. Só a IA na nuvem, se você escolher usá-la, envia dados a outra empresa.

## O que fica só no seu computador

Em `%LOCALAPPDATA%\RodaLiso`:

- preferências (tema, pastas de jogos que você indicou);
- cópias de segurança dos arquivos de configuração dos jogos que você alterou;
- estado anterior dos ajustes do Windows que você aplicou;
- os apps que você marcou em Apps em 2º plano, quem escreve as explicações do agente e qual IA responde no assistente dos tutoriais;
- os perfis de jogo que você criou (nome, nome do programa do jogo no Windows e as opções do Gerador de Quadros) e as opções dos filtros de imagem do Agente de IA e do Empurrãozinho;
- as opções e o atalho do Gerador de Quadros, e o limite de FPS anterior dos jogos enquanto a trava estiver ativa;
- sua chave da Groq, se você cadastrar uma, cifrada pelo Windows para a sua conta;
- os limites originais do processador, enquanto um ajuste da Performance AMD estiver ativo, e o teto de consumo descoberto no seu notebook.

Para apagar tudo, reverta os presets e ajustes que quiser desfazer e depois exclua essa pasta.

O Gerador de Quadros captura a imagem da janela do jogo que você escolher. A imagem é processada na placa de vídeo, não sai do computador. Ela só é gravada em disco se você apertar Ctrl+Alt+G: alguns segundos de imagens da janela do jogo vão para `%LOCALAPPDATA%\RodaLiso\gravacoes`, e você pode apagá-las quando quiser.

Se você usar a trava de FPS, o programa escreve o limite no perfil do jogo dentro do RivaTuner (programa de outra empresa, instalado por você) e devolve o valor anterior ao desligar.

## O que pode ser enviado pela internet

**Explicações com IA.** São opcionais e vêm desligadas.

- *IA local:* roda no seu computador. Nada é enviado.
- *IA na nuvem:* só funciona se você escolher essa opção, aceitar o aviso e cadastrar a sua chave. A cada sugestão, o programa envia à Groq, Inc. (Estados Unidos) a sua chave e um texto com o nome do jogo, o FPS, a meta, o uso da placa de vídeo e os níveis atual e sugerido. Como em qualquer conexão, a Groq também vê o seu endereço IP. Nenhum arquivo, nome ou e-mail é enviado. O tratamento segue a [política da Groq](https://groq.com/privacy-policy). Para parar, escolha outra opção ou clique em **Apagar chave**.

*Assistente de dúvidas (aba Tutoriais):* opcional, também vem desligado até você escolher uma IA.

- *IA local:* a pergunta fica no seu computador. Um arquivo temporário com o texto passa pela pasta do programa e é apagado em seguida.
- *IA na nuvem:* a cada pergunta, o programa envia à Groq a sua chave, o texto que você digitou, as últimas trocas da conversa e trechos do manual do programa. **Não escreva senhas nem dados pessoais.** A conversa não é gravada neste computador e some ao fechar o programa. Segundo o acordo de serviços da Groq, as entradas e saídas da API não são usadas para treinar modelos, e a Groq só as guarda pelo tempo necessário para prestar o serviço.

**Vigia de jogos.** Com perfis de jogo ou filtros automáticos configurados, o programa confere a cada poucos segundos se um processo com o nome cadastrado por você (por exemplo iw5mp.exe) está aberto. Só esses nomes são comparados: a lista dos outros programas não é guardada, mostrada nem enviada. Sem perfis nem filtros pedidos, nada é conferido. Desligue em *Avisar quando um jogo com perfil abrir*.

**Teclado.** O atalho do Gerador de Quadros é registrado no Windows. Como há jogos em que esse aviso não chega, o programa também pergunta ao Windows, algumas vezes por segundo, se as teclas do atalho escolhido estão apertadas. Só essas teclas são consultadas: o que você digita não é lido nem guardado.

**Links.** Tutoriais e os sites da Groq, do ReShade, do PawnIO e do RivaTuner abrem no seu navegador, e cada site segue a própria política.

**Reverter ajustes do Windows.** Reinstalar um aplicativo que uma versão antiga removeu usa a Microsoft Store ou o winget, serviços da Microsoft.

## Seus direitos

Como o desenvolvedor não recebe dados, não há dados seus para consultar, corrigir ou apagar do lado dele. Dúvidas sobre a LGPD: [e-mail].
