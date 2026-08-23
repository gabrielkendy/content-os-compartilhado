# ESTRUTURA OBRIGATÓRIA DA PASTA

Use esta árvore para cada novo vídeo:

```text
[ID]-[TEMA]/
├── 00-FONTE/
│   ├── source-video.mp4
│   ├── source.info.json
│   ├── source-thumbnail.jpg
│   ├── source-original.srt
│   └── frames-referencia/
├── 01-CONTEUDO/
│   ├── 01-TRANSCRICAO-TRADUZIDA-PTBR.md
│   ├── 02-ROTEIRO-LIMPO-PARA-GRAVAR.md
│   ├── 03-ROTEIRO-COM-TIMECODES.md
│   └── 04-LEGENDA-PTBR.srt
├── 02-PUBLICACAO/
│   ├── PUBLICACAO-YOUTUBE-COMPLETA.md
│   ├── TITULOS-E-HEADLINES.md
│   └── PROMPT-THUMBNAIL.md
├── 03-THUMBNAIL/
│   ├── THUMB-FINAL.png
│   └── THUMB-PREVIA-120PX.png
├── 04-BROLLS-ESTATICOS/
│   ├── 00-INDICE-DOS-PROMPTS.md
│   ├── B01-[nome].png
│   ├── B01-[nome]-PROMPT.md
│   ├── B02-[nome].png
│   ├── B02-[nome]-PROMPT.md
│   └── ...
├── 05-PLANEJAMENTO/
│   ├── MAPA-DE-BROLLS.md
│   ├── PADRAO-VISUAL.md
│   └── FOLHA-DE-CONTATO.jpg
├── 06-HYPERFRAMES/
│   ├── projeto-editavel/
│   └── renders/
│       ├── B01.mp4
│       ├── B02.mp4
│       └── ...
├── 07-ENTREGA/
│   ├── APROVACAO-ESTATICOS.zip
│   └── ENTREGA-FINAL-COMPLETA.zip
└── MANIFESTO-DA-ENTREGA.md
```

## Convenção de nomes

- Usar letras maiúsculas para documentos principais.
- Não usar nomes como `final-final-2`.
- Versões: `v1`, `v2`, `v3`.
- IDs visuais nunca mudam depois da aprovação.
- O prompt deve ter exatamente o mesmo ID da imagem correspondente.
- Arquivos para publicação usam nomes descritivos em português.
- Renders usam o mesmo ID do PNG para evitar trocas na edição.

## Manifesto

O `MANIFESTO-DA-ENTREGA.md` deve listar:

- link original;
- título original;
- data da coleta;
- duração;
- documentos produzidos;
- quantidade de B-rolls;
- IDs aprovados;
- versão da thumbnail;
- status do HyperFrames;
- pendências de links, patrocínio ou timecodes.
