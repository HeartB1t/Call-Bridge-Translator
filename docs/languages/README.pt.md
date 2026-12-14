# Call Bridge Translator

[English](../../README.md) · [Italiano](README.it.md) · [Español](README.es.md) · [Français](README.fr.md) · [Deutsch](README.de.md) · **Português** · [简体中文](README.zh-CN.md) · [日本語](README.ja.md) · [한국어](README.ko.md)

Tradução em tempo real das suas videochamadas (Zoom, Teams, Meet, WhatsApp para Windows). Você fala no seu
idioma e do outro lado ouvem o deles. Por padrão, tudo roda no seu próprio PC.

## Para que serve

O Call Bridge Translator é para quem precisa trabalhar num idioma que não é o seu: chamadas de suporte, reuniões com colegas
de outros países, chamadas mistas em que uns falam o seu idioma e outros não. Ele não entra na reunião como um bot
e não exige nada do outro lado: para o aplicativo da chamada, é apenas um microfone.

## Como funciona

1. **Escuta.** O Call Bridge Translator captura o áudio da chamada e o transcreve com o Whisper. A tradução aparece como
   legenda numa pequena barra que fica por cima das outras janelas.
2. **Tradução.** Cada frase é traduzida por um modelo de linguagem que roda no seu PC (Ollama), uma frase de cada
   vez, para que as primeiras palavras cheguem sem esperar o fim de uma fala longa.
3. **Voz.** Mantenha uma tecla pressionada, fale no seu idioma e solte: a tradução é dita por uma voz sintética
   (Piper) num microfone virtual (VB-CABLE) que você escolhe no aplicativo da chamada.

Opcionais: **modo intérprete** (você também *ouve* a tradução nos fones, com a voz original baixa por baixo),
**voz direta** (sem a tecla, a sua voz real vai para a chamada, para quem fala o seu idioma), **voz de fundo** (a
sua voz real fica baixa por baixo da tradução) e **Mudo**. Todos são interruptores na barra, explicados pelo botão
(i).

## Privacidade

- **Local por padrão.** O reconhecimento, a tradução e a voz rodam no seu PC. Nada sai dele a menos que você
  mesmo ative um serviço em nuvem (Claude para a tradução, ElevenLabs para a voz) com a sua própria chave.
- Com a tradução do Claude ativa, endereços IP, nomes de host, usuários, e-mails, hashes e caminhos são mascarados
  antes do envio e restaurados depois da tradução.
- **A voz ElevenLabs recebe o texto sem máscara**, porque precisa dizer os valores reais. Não a use em chamadas
  com dados confidenciais.
- As chaves ficam no Gerenciador de Credenciais do Windows. As transcrições vêm desativadas. O registro contém
  estados e erros, nunca o que foi dito.
- Modelos, vozes e instaladores baixados são verificados com impressões digitais SHA-256 fixas ou assinaturas
  digitais.
- **Bloqueio de Internet** (opcional, na configuração guiada ou em Configurações › Privacidade). Se você ativar,
  o Windows não deixa mais o Call Bridge Translator se conectar à Internet e tudo fica no PC. A voz e a tradução na nuvem e a
  verificação de atualizações param de funcionar. É melhor ativar depois de terminar a instalação e os primeiros
  testes. Ele é desativado no mesmo lugar; o Windows pede permissão de administrador.

## Idiomas

Os 100 idiomas reconhecidos pelo Whisper, em níveis declarados: **completo** (voz local e verificação de números
e datas) para italiano, inglês, francês, alemão, espanhol e português; **voz local** para mais 51; **legendas e
tradução** para os demais. As configurações dizem o que falta para o par escolhido. A qualidade da tradução foi
medida para italiano, inglês, francês, alemão e espanhol (pelo menos 9 frases certas em 10, com números e datas).
Todos os outros idiomas, incluindo português e chinês, aparecem como **experimentais** nas listas: confira as
frases, sobretudo dias, números e datas.

**Interface em 200 idiomas.** Menus, botões e mensagens existem em 200 idiomas (Configurações > Idiomas). 103 são idiomas que o Call Bridge Translator também reconhece nas chamadas (os 100 do Whisper, mais chinês tradicional de Taiwan, português europeu e sérvio em alfabeto latino). Os outros 97 são **só menus**: você pode usá-los na interface, mas uma chamada nesse idioma não é reconhecida; na lista eles ficam num grupo separado, com uma nota que avisa. O italiano é o original; todos os outros idiomas foram traduzidos com IA e nenhum foi revisado ainda por um falante nativo. 41 são considerados confiáveis; os outros 159 têm sob o menu a nota *a revisar*, e um texto ainda não traduzido aparece em inglês. Lista completa (chamadas sim ou só menus, direção da escrita, fonte do Windows e confiabilidade): [docs/INTERFACE-LANGUAGES.md](../INTERFACE-LANGUAGES.md).

## Requisitos

- Windows 10 ou 11, 64 bits.
- Recomenda-se uma placa de vídeo NVIDIA (cerca de 1 s por frase). Sem ela funciona no processador, mais devagar
  (cerca de 2-4 s por frase).
- Fones de ouvido (com alto-falantes a tradução voltaria para a chamada).
- Espaço em disco: cerca de 7 GB sem placa NVIDIA, 9-10 GB com uma placa de 4-8 GB, 12-13 GB com uma placa de 10 GB
  ou mais. O instalador avisa antes de baixar.
- Conexão à Internet apenas durante a instalação: são baixados 6-11 GB, cerca de 20-35 minutos a 50 Mbit/s.

## Instalação

Baixe `CallBridgeTranslator-Setup-<versão>.exe` da página Releases e execute-o (não precisa de direitos de administrador,
exceto para o driver de áudio). Ele instala um Python privado, as bibliotecas, o Ollama e o driver VB-CABLE, e
depois abre uma configuração guiada passo a passo: microfone e fones, modelo de tradução, vozes e o que escolher
no Zoom, Teams ou Meet. O instalador ainda não tem assinatura digital, por isso o Windows SmartScreen pede
confirmação.

## Limitações

- Somente Windows.
- A tradução automática e o reconhecimento de voz cometem erros: números e datas são verificados (nos idiomas de
  nível completo) e uma frase duvidosa espera o seu OK, mas confira sempre o que é importante.
- O modo intérprete precisa de um segundo cabo virtual (Hi-Fi Cable), que você mesmo instala.
- O uso profissional do VB-CABLE exige uma licença da VB-Audio (veja abaixo).

## Créditos

- Reconhecimento de voz: [faster-whisper](https://github.com/SYSTRAN/faster-whisper) com os modelos Whisper da OpenAI.
- Tradução: [Ollama](https://ollama.com) com modelos Qwen; opcionalmente Claude (Anthropic).
- Vozes: [Piper](https://github.com/rhasspy/piper) e as suas vozes; opcionalmente ElevenLabs.
- Microfone virtual: VB-CABLE da VB-Audio Software ([www.vb-cable.com](https://www.vb-cable.com)), donationware;
  o uso profissional exige uma licença da VB-Audio.

## Mais

- Guia técnico (em italiano): [docs/TECHNICAL-GUIDE.md](../TECHNICAL-GUIDE.md)
- Notas de versão (em italiano): [CHANGELOG.md](../../CHANGELOG.md)
- O que o instalador contém e onde guarda os dados (em italiano): [PRIVACY.txt](../../PRIVACY.txt)
- Licença: [GPL-3.0 ou posterior](../../LICENSE), software livre. Vozes, modelos e outros componentes têm licenças próprias: [docs/THIRD-PARTY-NOTICES.md](../THIRD-PARTY-NOTICES.md) (em inglês).
