# Content OS — arquitetura do MVP

## Objetivo

Sistema local para descobrir, avaliar, produzir e rastrear conteúdos de referência. O YouTube é o primeiro coletor; novas fontes entram por adaptadores sem alterar o Kanban.

## Fluxo

```text
Canais / URL manual
        ↓
Collectors → SQLite → Caixa de entrada
                         ↓ decisão humana
                    Aprovado / Rejeitado
                         ↓
              Worker Hermes (1 por vez)
                         ↓
                 Revisar materiais
                         ↓
                 Pronto para gravar
                         ↓
                    Publicado
```

## Estados

- `inbox`: novidade aguardando avaliação.
- `approved`: aprovado e aguardando worker.
- `processing`: Hermes produzindo o pacote.
- `ready_review`: materiais produzidos, aguardando revisão.
- `ready_record`: aprovado para gravação.
- `published`: publicado.
- `rejected`: rejeitado/arquivado.
- `error`: falha que pode ser reenfileirada.

## Componentes

- `app.py`: CLI e servidor HTTP local.
- `content_os/db.py`: esquema SQLite e operações atômicas.
- `content_os/collectors.py`: adaptadores de fontes e prioridade preliminar.
- `content_os/pipeline.py`: fila serial de produção com Hermes.
- `static/`: painel Kanban responsivo.
- `data/content_os.db`: estado durável.
- `logs/`: logs de coleta e produção.

## Segurança e limites

- Servidor vinculado somente a `127.0.0.1`.
- URLs manuais aceitam apenas YouTube no MVP.
- O worker não publica conteúdo e não inicia motion automaticamente.
- Uma produção por vez para evitar concorrência em arquivos e custos inesperados.
- Toda produção aprovada mantém log e caminho do projeto.

## Plataforma multicanal planejada

O YouTube é o primeiro vertical, não o limite da plataforma. A evolução deve
manter as origens separadas na interface e normalizadas no núcleo:

- **Novidades — YouTube:** uploads dos canais monitorados;
- **Novidades — Sites:** artigos, changelogs, blogs e páginas atualizadas;
- **Referências:** biblioteca pesquisável por origem e tema;
- **Produções:** pautas aprovadas, em produção, prontas, publicadas e arquivadas;
- **Já produzidos:** vínculo explícito entre cada fonte e o conteúdo brasileiro
  que já foi criado a partir dela, evitando repetir pauta sem intenção.

Novos coletores implementarão o mesmo contrato:

```python
collect(source) -> list[NormalizedItem]
```

Exemplos futuros: RSS, blogs, newsletters, changelogs, páginas com sitemap,
podcasts, TikTok, Instagram, Google Drive e pautas digitadas manualmente.

Cada item normalizado deve preservar `platform`, `source_id`, URL canônica,
título, autor/canal, data, resumo, data da detecção e hash/ID de deduplicação.
Uma atualização nunca deve apagar a avaliação editorial anterior.

### Geração com GPT-SOL sem MCP

A geração futura não dependerá de MCP. O desenho previsto é:

```text
Item aprovado
     ↓
generation_jobs (SQLite, owner/lease/status)
     ↓
Gateway local de geração
     ↓ autenticação do plano/OAuth disponível
GPT-SOL
     ↓ saída estruturada e validada
Artefatos do projeto + revisão humana
```

- usar o plano/OAuth configurado no Hermes ou no provedor local, sem exigir
  uma chave avulsa quando o plano já oferecer acesso;
- registrar modelo, horário, prompt versionado, fontes utilizadas e custo ou
  quota observável quando o provedor informar;
- não conceder ferramentas amplas ao modelo: coleta e escrita ficam no
  orquestrador, enquanto o modelo devolve uma saída estruturada;
- separar pesquisa, geração, revisão factual e publicação em jobs diferentes;
- manter aprovação humana antes de gravação, motion ou publicação;
- tratar texto de sites, vídeos e transcrições como dados não confiáveis;
- produzir adaptação brasileira original, nunca copiar roteiro, identidade,
  thumbnail ou promessa da fonte.

### Persistência de linhagem

Uma tabela futura `content_lineage` ligará a referência original ao projeto
produzido. Ela permitirá mostrar na plataforma:

- `novo`: ainda não avaliado;
- `interessante`: salvo como oportunidade;
- `em produção`;
- `já produzido`;
- `publicado`;
- `descartado`;
- `revisitar`: fonte antiga que voltou a ganhar demanda.

Essa evolução é roadmap e não faz parte do escopo da entrega atual.
