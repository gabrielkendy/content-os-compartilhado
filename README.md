# Content OS

Sistema local de gestão editorial para descobrir, avaliar e produzir conteúdos.

## O que já funciona

- monitora os nove canais do YouTube a cada 15 minutos;
- coloca novos uploads na aba `Novidades`, com filtro por canal, link para assistir,
  duração real e fallback explícito `tempo n/d`;
- calcula potencial editorial explicável de 0 a 100, com conceito A–D e decomposição
  por relevância, tração, atualidade e clareza; essa nota não prevê CTR, retenção ou views;
- mantém `Referências` separada, com os nove canais e oportunidades por canal;
- oferece o `YouTube Lab`, com palavras-chave do radar, score de título e descrição,
  cinco testes de título e referências relacionadas; sem sobreposição lexical, retorna
  evidência insuficiente em vez de inventar associação com o corpus;
- mantém o pipeline editorial em uma área própria;
- aceita URL manual de vídeo ou Short;
- permite aprovar, rejeitar e mover cards por botões acessíveis em touch; drag-and-drop é atalho desktop;
- salva decisões editoriais por compare-and-swap (`expected_updated_at`), devolvendo
  HTTP 409 em edições concorrentes; a versão-base fica congelada enquanto há notas
  não salvas, com comparação local/servidor em caso de conflito;
- bloqueia o textarea e saves simultâneos enquanto o PATCH está em voo; o drawer é
  modal, sai do fluxo de teclado quando fechado, retém foco durante refresh e restaura
  o controle de origem mesmo quando cards são recriados;
- mantém histórico de decisões no SQLite;
- enfileira itens aprovados para um worker Hermes independente;
- associa a pasta produzida ao card;
- preserva aprovação humana antes de gravação, motion e publicação.

## Abrir

Use o atalho `Content OS` na Área de Trabalho. Ele verifica a saúde, reinicia o
servidor silenciosamente se necessário, aguarda a recuperação e abre o painel.
Para instalar ou reparar os atalhos, execute `INSTALL-STARTUP.cmd`.

Também é possível usar `ABRIR-CONTENT-OS.url` ou acessar:

`http://127.0.0.1:8765`

O sistema continua 100% local: SQLite em `data/content_os.db`, sem banco externo
e sem mensalidade. Startup e watchdogs mantêm o servidor disponível no Windows.

## Comandos

```bash
python app.py init
python app.py migrate
python app.py collect
python app.py enrich --status inbox --limit 50
python app.py add-url "https://youtube.com/watch?v=..."
python app.py add-url "https://youtube.com/watch?v=..." --process
python app.py worker-once --dry-run
python app.py serve --port 8765
```

## Pastas

- Banco: `data/content_os.db`
- Logs: `logs/`
- Projetos produzidos: `01-PROJETOS/` (criado em runtime)
- Método lido pelo worker: `00-METODO/` (já vem completo neste repositório — padrão mestre de roteiro, direção visual e processo passo a passo)

## Comportamento da fila

- `Radar`: aguarda sua decisão.
- `Fila aprovada`: pauta aprovada e preservada até o gateway seguro de geração estar habilitado.
- `Em produção`: reservado para uma execução com owner/lease válida.
- `Revisar materiais`: pacote produzido; precisa de revisão humana.
- `Pronto para gravar`: revisão aprovada.
- `Publicado`: histórico final.

Claims usam owner, lease, heartbeat e compare-and-swap. O manifesto de uma execução é JSON estruturado, identifica `run_id` e card e só é aceito quando lista entregáveis reais, não vazios e contidos no projeto.

Edições feitas pela interface também usam compare-and-swap. Cada `PATCH /api/items/:id`
deve enviar `expected_updated_at`; se o card mudou depois da leitura, a API responde
`409 Conflict` e não sobrescreve a versão mais nova. Fechar um drawer com texto não salvo
exige confirmação e respostas de refresh fora de ordem são descartadas.

O worker automático está **desabilitado por padrão e antes do claim**. `--safe-mode` e a remoção do terminal não formam um sandbox de filesystem/rede; por isso nenhum agente recebe `file` ou `web` enquanto esse isolamento não existir. O comando `worker-once --dry-run` permanece disponível para validar fila, lease, caminhos e manifesto sem chamar um modelo.

## Segurança local

- O servidor aceita somente Host/Origin locais e continua vinculado a `127.0.0.1`.
- Ao abrir o painel, o servidor emite uma sessão HttpOnly; o token completo é escrito
  e sincronizado em temporário, publicado por `os.replace` sob lock interprocesso,
  validado em formato exato e protegido por permissão restrita. Inicializações
  concorrentes convergem e arquivos parciais são recuperados sob o lock. APIs
  editoriais recusam chamadas sem essa sessão.
- URLs de canais aceitam somente HTTPS canônico do YouTube, sem credenciais,
  porta, query ou fragmento, nos formatos `/@handle[/videos]` ou
  `/channel/<channel_id>[/videos]`.
- Corpos JSON são limitados a 64 KiB e validados por schema, tipo e faixa.
- Atualizações editoriais são atômicas e condicionadas à versão lida pelo cliente.
- IDs e URLs do YouTube são canonicalizados; caminhos de projeto precisam permanecer em `01-PROJETOS`.
- Append de logs usa `O_APPEND`, lock interprocesso, escrita única e rollover em 5 MB;
  o limite inclui o banner de rollover e o histórico não é relido/regravado.
- No Windows, subprocessos iniciam suspensos dentro de um Job Object com
  `KILL_ON_JOB_CLOSE`; no POSIX usam sessão/grupo dedicado. O encerramento verifica a
  árvore mesmo se o processo-pai já tiver terminado e aguarda o grupo desaparecer.
- CSP, anti-framing, timeout de socket e limite de threads estão habilitados.
- A suíte padrão executa seis scripts JS, incluindo Playwright headless no Edge para
  validar foco, `inert`, teclado, refresh do modal e bloqueio real durante PATCH.

O MVP não substitui o isolamento do Windows: qualquer processo que já tenha acesso ao mesmo usuário e ao arquivo SQLite permanece dentro do mesmo limite de confiança local.

## Operação contínua

- O servidor coleta os nove canais a cada 15 minutos.
- `Content OS.vbs` foi instalado na pasta Startup do usuário para iniciar no login sem exigir administrador.
- O cron `Watchdog — Content OS` verifica `/api/health` a cada cinco minutos e reinicia o servidor somente quando necessário.
- O cron `Backup diário — Content OS` cria um snapshot SQLite verificado às 03:00 e mantém 30 dias em `backups/`.
- O radar diário antigo foi pausado para evitar coletas duplicadas.
- A reunião editorial semanal lê diretamente `data/content_os.db` e não muda cards sem aprovação.

Em condições normais, basta abrir `ABRIR-CONTENT-OS.url`. Para depuração com console visível, execute `RUN-CONTENT-OS.cmd`.

## Adicionar futuras fontes

O banco já separa `kind` e `platform`. Para RSS, blogs, podcasts ou redes sociais, adicione um coletor que devolva o mesmo formato normalizado usado em `content_os/collectors.py`.

O roadmap multicanal está detalhado em `ARCHITECTURE.md`: áreas separadas para
YouTube, sites, referências e produções; marcação de conteúdo já produzido; e
uma fila local de geração pelo GPT-SOL usando plano/OAuth, **sem MCP**. Essa
expansão está documentada, mas não é parte da implementação atual.

## Setup para quem recebeu este repositório

> Este repo é um snapshot limpo: sem histórico, sem banco, sem logs, sem credenciais.
> O **método completo já vem incluso** na pasta `00-METODO/` — padrão mestre de roteiro, direção visual de B-rolls e o processo passo a passo com checklist de QA. Nada precisa ser criado do zero.

### 1. Dependências

```bash
python -m pip install -r requirements.txt
npm install
```

### 2. yt-dlp — OBRIGATÓRIO (senão o download falha com 403)

Crie `%APPDATA%\yt-dlp\config` no Windows com:

```
--extractor-args
youtube:player_client=web_embedded
```

(`web_embedded` burla o HTTP 403 do YouTube e mantém 1080p; `android` limita a 360p.)

### 3. Claude Code (produção editorial)

Rode `claude` uma vez no terminal para autenticar com sua conta Anthropic.

### 4. Canais monitorados

Edite `config/default-channels.json` com os canais que você quer seguir.

### 5. Inicializar e rodar

```bash
python app.py init
python app.py migrate
python app.py serve --port 8765
```

Abra `http://127.0.0.1:8765`. No Windows, `INSTALL-STARTUP.cmd` cria os atalhos.

### O que NÃO está neste repositório (de propósito)

- `data/` — banco SQLite local (recriado pelo `init`)
- `logs/`, `backups/` — gerados em runtime
- qualquer chave, token ou credencial
