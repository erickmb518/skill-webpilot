# Validação de plugins de habilidade

O instalador do nexStudio e o validador do Kit Dev rodam as mesmas checagens (`libs/skill_contract/validation/`). O
laudo lista todas elas, cada uma como **passou**, **falhou** ou **não avaliada** (quando uma anterior falhou). A
habilidade só é ativada com o laudo inteiro aprovado.

Cada falha traz o que falhou, como corrigir e o link para a seção abaixo.

Ordem: manifesto → conexão → ferramentas MCP → documentação → telas → execução e aceite.

## Manifesto

<a id="manifest-schema"></a>
### manifest.schema

Confere se `/.well-known/nexstudio-skill.json` existe, é JSON e segue o formato do contrato: campos obrigatórios,
nenhum campo desconhecido, `id`, `mcp.domain` e `version` nos padrões, e os três esquemas de cada tipo de artefato
(`schema`, `input_schema`, `result_schema`) como JSON Schema válido com raiz `object`. `schema` e `input_schema`
precisam ser fechados (`additionalProperties: false`).

**Como corrigir:** compare o manifesto com `docs/skills/MANIFESTO.md` e com o formato `manifest.schema.json` do Kit
Dev. Se esta checagem falhar, todas as outras ficam como não avaliadas.

<a id="manifest-contract-version"></a>
### manifest.contract_version

O plugin declara a versão do contrato que segue (`contract_version`, `MAIOR.MENOR`). É aceito o mesmo número maior,
com o menor igual ou anterior ao deste nexStudio.

**Como corrigir:** baixe o Kit Dev desta instalação e atualize o plugin para a versão do contrato que ele traz.

<a id="manifest-labels"></a>
### manifest.labels

O nome da habilidade e os rótulos dos tipos de artefato têm no máximo 2 palavras, em cada idioma, e nenhum texto do
manifesto cita tecnologia interna (lista em `libs/skill_contract/ui_rules.py`).

**Como corrigir:** troque por um nome curto de função de negócio ("Leitor Notas", não "Leitor de Notas Fiscais").

<a id="manifest-acceptance-coverage"></a>
### manifest.acceptance_coverage

Cada tipo de artefato precisa de pelo menos um cenário de aceite que termina em sucesso, um que termina em falha e,
se for cancelável, um de cancelamento (com `cancel_after_seconds`).

**Como corrigir:** acrescente os cenários que faltam em `acceptance`.

## Conexão

<a id="conn-status-tool"></a>
### conn.status_tool

O nexStudio chama `<domínio>_status` com um token válido. A resposta precisa ser `{ok: true, version,
contract_version}`, com a mesma versão do manifesto e um contrato compatível.

**Como corrigir:** confira se o serviço está no ar no endereço registrado e se a ferramenta de situação devolve os
três campos.

<a id="conn-rejects-no-token"></a>
### conn.rejects_no_token

Chamada sem `Authorization` precisa ser recusada com erro de autenticação.

<a id="conn-rejects-wrong-audience"></a>
### conn.rejects_wrong_audience

Token assinado pelo nexStudio, mas para outro plugin (`aud` diferente do `id` do manifesto), precisa ser recusado.

<a id="conn-rejects-expired"></a>
### conn.rejects_expired

Token vencido precisa ser recusado.

<a id="conn-rejects-tenant-mismatch"></a>
### conn.rejects_tenant_mismatch

Se o cabeçalho `X-Tenant-Id` não for a empresa do token, a chamada precisa ser recusada.

**Como corrigir (as quatro acima):** use o contexto do SDK (`nexstudio_skill`), que confere assinatura pela chave
pública do nexStudio, destinatário, validade e empresa antes de qualquer ferramenta rodar. Recuse com 401, sem
derrubar a conexão.

## Ferramentas MCP

<a id="mcp-required-tools"></a>
### mcp.required_tools

As quatro ferramentas obrigatórias existem com o alcance do contrato: `<domínio>_status` e `<domínio>_validate`
(`read`), `<domínio>_execute` e `<domínio>_cancel` (`production`). Sem elas a execução não é avaliada.

<a id="mcp-names"></a>
### mcp.names

Toda ferramenta se chama `<domínio>_<ação>`, em snake_case minúsculo, com até 64 caracteres.

<a id="mcp-scope"></a>
### mcp.scope

Toda ferramenta declara exatamente um alcance em `_meta["nexstudio/scope"]`: `read` (só lê), `draft` (grava algo que
não muda o atendimento) ou `production` (muda o que está em produção; o nexStudio pede aprovação quando o Coach chama).

**Como corrigir:** declare com `@tool(scope=...)` do SDK.

<a id="mcp-descriptions"></a>
### mcp.descriptions

Toda ferramenta tem descrição útil (pelo menos 15 caracteres) e todo parâmetro tem `description`. É o que o Coach lê
para decidir o que chamar.

<a id="mcp-closed-schema"></a>
### mcp.closed_schema

O esquema de entrada de toda ferramenta é um objeto fechado (`additionalProperties: false`).

<a id="mcp-no-identity-args"></a>
### mcp.no_identity_args

Nenhuma ferramenta recebe a identidade de quem chama como argumento (`tenant_id`, `empresa`, `user`, `role` e
parecidos). Empresa, usuário e papel chegam no token assinado e o SDK os entrega no contexto.

<a id="mcp-instructions-refer-existing"></a>
### mcp.instructions_refer_existing

O servidor MCP tem `instructions` (manual curto para o Coach) e toda ferramenta citada nelas entre crases existe.

## Documentação

<a id="docs-present"></a>
### docs.present

Cada documento declarado em `docs` (visão geral, manual do MCP, guia do Coach, erros e histórico de versões) é
servido pelo plugin, em Markdown, com pelo menos 200 caracteres.

<a id="docs-tools-covered"></a>
### docs.tools_covered

O manual do MCP cita cada ferramenta pelo nome exato.

<a id="docs-errors-have-fix"></a>
### docs.errors_have_fix

O documento de erros lista cada código como título (`## CODIGO_DO_ERRO`) e cada seção tem "Como corrigir:".

<a id="docs-changelog-has-version"></a>
### docs.changelog_has_version

O histórico de versões cita a versão do manifesto.

## Telas

As telas são árvores de linhas e colunas (`docs/skills/TELAS.md`). O nexStudio desenha cada componente; o plugin só
diz onde fica e o que mostra.

<a id="screen-components"></a>
### screen.components

Todo componente existe na biblioteca, usa só as propriedades dele, não passa de um nível de aninhamento, botões
apontam para ferramentas que existem e a tela de edição não está vazia.

<a id="screen-widths"></a>
### screen.widths

As larguras das colunas de cada linha somam até 12.

<a id="screen-sources"></a>
### screen.sources

Todo `source` aponta para um campo declarado no esquema que a tela pode ler: `artifact.*` na edição, `input.*` na
entrada de teste e `execution.result.*`, `execution.input.*`, `execution.files.<nome>` ou `execution.events` (só na
`timeline`) no resultado. Campos de entrada só gravam no artefato (edição) ou na entrada (teste). Nos formulários do contrato 1.2, o nó do
diagrama lê e grava em `node.*` e o item de um `repeat` em `item.*`.

<a id="screen-labels"></a>
### screen.labels

Campos de entrada e botões têm rótulo, e todo rótulo tem no máximo 2 palavras.

<a id="screen-forbidden-terms"></a>
### screen.forbidden_terms

Nenhum texto de tela (rótulo, ajuda, texto fixo, opções, colunas de tabela) cita tecnologia interna.

<a id="screen-panel-justified"></a>
### screen.panel_justified

Todo `custom_panel` usado na tela está declarado em `custom_panels`, com justificativa. Painel próprio é a exceção:
o conteúdo dele não passa pelas checagens de tela e o admin vê no laudo que a habilidade tem um.

<a id="screen-flow"></a>
### screen.flow

A partir do contrato 1.2. O `flow` é um só e ocupa sozinho uma linha de primeiro nível da tela de edição (largura 12; outras linhas, como nome e descrição, podem vir antes); `source` e `props.edges`
apontam para listas do item; o tipo de artefato declara `node_types`, e quem declara `node_types` tem um `flow`. Cada
tipo de nó tem rótulo de até 2 palavras, `config_schema` com raiz objeto e um formulário que passa pelas mesmas
checagens de tela, com `source` em `node.label` ou `node.config.*`. `node_test_tool`, se houver, é ferramenta própria
de leitura ou rascunho. As ferramentas de `options_from` e `schema_from` são próprias e de leitura.

## Execução

O instalador roda cada cenário de aceite do manifesto numa execução de conformidade (não aparece nas listas). As
checagens abaixo olham como o plugin se comportou nessas execuções.

<a id="exec-validate-rejects-invalid"></a>
### exec.validate_rejects_invalid

`<domínio>_validate` recebe um artefato com um campo desconhecido e precisa responder `valid: false` com pelo menos
um erro (`path`, `code`, `message`, `fix`), em vez de aceitar ou quebrar.

<a id="exec-accepts-fast"></a>
### exec.accepts_fast

`<domínio>_execute` responde `{accepted: true}` em menos de 5 segundos. O trabalho segue em segundo plano e é relatado
pela API de hospedagem.

<a id="exec-states-valid"></a>
### exec.states_valid

Toda execução começa em `queued`, passa para `running` no primeiro evento e termina em `succeeded`, `failed` ou
`cancelled` dentro do prazo (`max_duration_seconds`). Sem `finish` no prazo, ou sem sinal de vida, o nexStudio marca
`expired`.

<a id="exec-events-ordered"></a>
### exec.events_ordered

Os eventos seguem o formato do contrato e são numerados a partir de 1, sem pular. Nenhuma chamada à API de hospedagem
foi recusada (evento fora de ordem, depois do fim, resultado fora do esquema).

<a id="exec-failure-formatted"></a>
### exec.failure_formatted

Toda execução com falha traz `error` com `code` (MAIÚSCULAS_COM_SUBLINHADO), `what`, `why` e `fix`.

<a id="exec-cancel-works"></a>
### exec.cancel_works

Depois de `<domínio>_cancel`, a execução termina em `cancelled`.

<a id="exec-heartbeat"></a>
### exec.heartbeat

O plugin envia um sinal de vida ao começar e depois a cada `heartbeat_seconds`. O `HostClient` do SDK faz isso
sozinho.

## Aceite

<a id="acceptance"></a>
### acceptance.&lt;cenário&gt;

Uma checagem por cenário do manifesto: a execução terminou no estado esperado, com o código de erro esperado, com o
resultado contendo `result_contains` e com os tipos de evento de `event_types`.

**Como corrigir:** ajuste o plugin para o comportamento declarado ou, se o cenário estiver errado, o cenário.
