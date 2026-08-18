# Entrega — Content OS v0.2.0

Data de referência: 03/08/2026

## Acesso

- Painel local: `http://127.0.0.1:8765`
- Atalho: `ABRIR-CONTENT-OS.url`
- Inicialização manual: `RUN-CONTENT-OS.cmd`
- Raiz: `C:\Users\Gabriel\Downloads\metodo youtube 01\03-CONTENT-OS`
- Banco: `data\content_os.db`

## Estado preservado

- 9 fontes do YouTube ativas;
- 27 cards no Radar;
- 108 referências rejeitadas/arquivadas;
- projeto NOIZ vs ElevenLabs em revisão;
- zero IDs duplicados;
- schema SQLite versão 2, com integridade `ok`.

## Recursos entregues

- coleta automática dos nove canais a cada 15 minutos;
- formulário para URL manual de vídeo ou Short;
- deduplicação por ID canônico do YouTube;
- métricas de views, idade e views por dia;
- Kanban editorial e histórico persistente;
- aprovação, rejeição, restauração e busca;
- fila serial para pré-produção Hermes;
- criação e associação de projetos em `01-PROJETOS`;
- watchdog a cada cinco minutos;
- backup SQLite diário às 03:00, com integridade e retenção de 30 snapshots;
- reunião editorial semanal baseada no banco central.

## Hardening v0.2.0

- scores e notas validados também no limite do banco;
- todos os IDs e URLs do YouTube são validados e canonicalizados;
- caminhos de projeto são resolvidos e obrigatoriamente contidos em `01-PROJETOS`;
- a ação de abrir aceita somente diretórios existentes nessa raiz;
- API protegida por sessão local HttpOnly, Host/Origin local e JSON estrito de até 64 KiB;
- CSP, anti-framing, `nosniff` e política de referência habilitados;
- sockets têm timeout e o servidor usa limite de threads;
- worker usa owner, lease, heartbeat e compare-and-swap;
- timeout ou exceção finaliza somente o card pertencente ao worker;
- resultado anterior é removido e o sucesso exige manifesto novo, não vazio e com `STATUS: READY_REVIEW`;
- metadados externos ficam em manifesto marcado como não confiável;
- subprocesso Hermes usa `--safe-mode` e somente os toolsets `file,web`, sem terminal;
- coleta periódica sobrevive a falhas inesperadas de ciclo;
- upsert e claim foram tornados atômicos para concorrência SQLite.

## Validação executada

- 24/24 testes automatizados aprovados;
- compilação dos módulos Python aprovada;
- sintaxe de `static/app.js` aprovada;
- teste HTTP real aprovou sessão, CSP, Host hostil, JSON inválido e acesso sem cookie;
- banco real migrado para schema 2 com `PRAGMA integrity_check = ok`;
- contagens 27/108/1 preservadas e zero duplicatas;
- servidor reiniciado pelo watchdog e `/api/health` respondeu com versão `0.2.0`;
- dashboard recarregado sem erros de console ou regressão visual observada.

## Limites operacionais

- o sistema permanece local em `127.0.0.1` e não oferece acesso remoto ou multiusuário;
- processos com acesso ao mesmo usuário do Windows e ao arquivo SQLite estão fora do limite de isolamento do MVP;
- funcionamento contínuo depende do computador ligado e da sessão do usuário disponível;
- publicação, motion e passagem para gravação continuam sujeitos a aprovação humana;
- a direção visual do piloto NOIZ continua aguardando aprovação dos B-rolls estáticos.
