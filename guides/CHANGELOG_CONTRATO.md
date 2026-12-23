# Versões do contrato de habilidades

O contrato tem versão `MAIOR.MENOR` (`contract_version` no manifesto). O nexStudio aceita plugins com o mesmo número
maior e o menor igual ou anterior ao dele. Mudança que quebra plugins existentes sobe o número maior; acréscimo
compatível sobe o menor.

## 1.3 (2026-12)

Acréscimo compatível: plugins 1.0 a 1.2 continuam aceitos.

- `trigger_tool` no tipo de artefato: ferramenta própria de leitura chamada com `{artifact_type, artifact}` (conteúdo
  publicado) que devolve `{triggers: [{system, topic}]}` (até 10). O nexStudio assina esses eventos no Hub BDI e roda
  o item publicado com a entrada `{event}` quando um chega. Execuções assim têm `trigger = "event"`.
- Checagem `mcp.required_tools`: a `trigger_tool` precisa existir e ser de leitura.

## 1.2 (2026-12)

Acréscimo compatível: plugins 1.0 e 1.1 continuam aceitos. Combinado na pergunta #128 do SRE (caminho b: diagrama
nativo do nexStudio).

- Componente `flow`: o diagrama do item, só na tela `editor`, sozinho numa linha de largura 12. Lê e grava a lista de
  nós (`source`) e a de ligações (`props.edges`) do item.
- `node_types` no tipo de artefato: `type`, `label`, `description`, `icon` (Lucide), `category` (`trigger`, `logic`,
  `action`, `code`), `inputs` e `outputs` (portas com `name`, `label` e `max_edges`), `outputs_when` (saídas que mudam
  com um campo do nó), `dynamic_outputs` (uma saída por item de uma lista, como os casos de uma escolha),
  `max_instances`, `config_schema` (padrões preenchem o nó novo) e `form`, um layout com `source` em `node.*`.
- `node_test_tool`: ferramenta própria de leitura ou rascunho que roda um nó só, chamada com `{node}`.
- Componente `repeat`: lista de objetos, cada item desenhado com `props.item` (layout com `source` em `item.*`).
- Componente `schema_form`: campos montados a partir de um JSON Schema que uma ferramenta de leitura devolve
  (`props.schema_from: {tool, args}` -> `{"schema": {...}}`).
- `select` com `options_from: {tool, args}`: opções devolvidas por uma ferramenta própria de leitura
  (`{"options": [{value, label}]}`); cada valor de `args` é o `source` de outro campo da mesma tela ou formulário.
- `visible_if` com `in` (um de uma lista) e `not_empty`, além de `equals`.
- `<dominio>_validate` pode devolver `warnings` (problemas com `severity: "warning"`): o que ainda falta num item em
  montagem. O rascunho é gravado e mostra os avisos; publicar é recusado enquanto houver aviso.
- Checagem nova no laudo: `screen.flow` (37 checagens fixas).

## 1.1 (2026-12)

Acréscimo compatível: plugins 1.0 continuam aceitos.

- Protocolo do painel próprio (`custom_panel`) em `contract/panel.py`: mensagens `nexstudio:init`,
  `nexstudio:token`, `nexstudio:resize`, `nexstudio:navigate` e `nexstudio:save`, token de painel de 5 minutos.
- SDK 1.1: `verify_panel`, `PanelContext`, `@skill.panel_api` e a página do painel servida a partir de `path`.

## 1.0 (2026-12)

Primeira versão.

- Manifesto em `/.well-known/nexstudio-skill.json` com tipos de artefato, esquemas fechados, telas, documentos e
  cenários de aceite.
- Ferramentas `<dominio>_<acao>` com alcance `read`, `draft` ou `production`; obrigatórias `status`, `validate`,
  `execute` e `cancel`.
- Chamadas assinadas pelo nexStudio (Ed25519, chaves públicas em `/.well-known/nexstudio-skills-jwks.json`).
- Execução governada pelo nexStudio: estados `queued`, `running`, `succeeded`, `failed`, `cancelled`, `expired`;
  eventos numerados; erro com `code`, `what`, `why` e `fix`; arquivos pela API de hospedagem.
- Telas em árvore de linhas e colunas (grade de 12) com 20 componentes e painel próprio isolado.
- Laudo de instalação com 33 checagens fixas e uma por cenário de aceite.
