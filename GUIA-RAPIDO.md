# Guia rápido — Content OS

## Abrir o sistema

1. Abra `ABRIR-CONTENT-OS.url`.
2. Ou acesse `http://127.0.0.1:8765`.

O servidor inicia automaticamente no login. Se estiver indisponível, o watchdog tenta restaurá-lo em até cinco minutos.

## Fluxo diário

### 1. Radar

Novos uploads dos nove canais entram automaticamente em **Radar**. Cada card mostra canal, thumbnail, idade, visualizações e score preliminar.

- **Aprovar:** envia para a fila automática de produção.
- **Rejeitar:** preserva no arquivo, sem apagar o histórico.
- Clique no card para registrar o ângulo brasileiro e notas editoriais.

### 2. URL avulsa

Cole qualquer vídeo ou Short do YouTube em **Adicionar referência**.

- Com **Processar agora** desligado: entra no Radar para avaliação.
- Com **Processar agora** ligado: entra na fila de produção.

URLs repetidas atualizam o registro existente; não criam duplicatas.

### 3. Produção

Apenas um card aprovado é produzido por vez. O worker Hermes lê o método em `00-METODO` e cria o projeto em `01-PROJETOS`. Ele trabalha em safe mode, sem terminal; metadados, transcrições e páginas externas são tratados como conteúdo não confiável.

Fluxo:

`Radar → Fila aprovada → Em produção → Revisar materiais → Pronto para gravar → Publicado`

Uma falha vai para o arquivo como `error`, com log preservado e opção de tentar novamente.

O card só entra em **Revisar materiais** quando a execução produz um manifesto novo, não vazio e com `STATUS: READY_REVIEW`.

## Sessão local

Abra sempre o painel pelo atalho ou por `http://127.0.0.1:8765`. A primeira abertura cria uma sessão local no navegador. Se uma ação retornar “Acesso negado” depois de limpar cookies ou trocar de navegador, recarregue a página inicial.

O painel não deve ser exposto à rede ou publicado por túnel: autenticação remota e modo multiusuário não fazem parte deste MVP.

### 4. Aprovação humana

O worker prepara o pacote de pré-produção, mas não deve:

- publicar;
- iniciar motion;
- ultrapassar a aprovação dos B-rolls estáticos;
- marcar um projeto como pronto para gravação sem revisão.

### 5. Reunião editorial

Às segundas-feiras, às 10:00, o job editorial lê o banco central e produz o ranking semanal. Ele recomenda decisões, mas não muda cards sem aprovação.

## Outras áreas

- **Fontes:** nove canais cadastrados, estado e última coleta.
- **Histórico:** decisões e mudanças de status.
- **Ver rejeitados e erros:** arquivo recuperável.
- **Raspar agora:** força uma coleta sem esperar o próximo ciclo de 15 minutos.

## Arquivos centrais

- Aplicação: `C:\Users\Gabriel\Downloads\metodo youtube 01\03-CONTENT-OS`
- Banco: `data\content_os.db`
- Projetos: `C:\Users\Gabriel\Downloads\metodo youtube 01\01-PROJETOS`
- Logs: `logs\`
