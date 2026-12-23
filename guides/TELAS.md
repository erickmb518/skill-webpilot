# Telas da habilidade

O nexStudio desenha as telas da habilidade a partir de uma árvore JSON declarada no manifesto: **linhas → colunas →
componente**. Assim a habilidade aparece com a mesma aparência do resto do estúdio, sem você escrever tela nenhuma, e
instalar não exige nova versão do nexStudio. O formato exato está em `schemas/screen-layout.schema.json`.

Cada tipo de artefato tem três telas:

| Tela | Onde aparece | Lê e escreve |
|---|---|---|
| `editor` | Edição do artefato | lê e escreve `artifact.*` |
| `test_input` | Botão **Testar** do editor | lê e escreve `input.*` |
| `result` | Detalhe de uma execução | só lê `execution.result.*`, `execution.input.*`, `execution.files.*` e `execution.events` |

Lista, versões, publicação, histórico de execuções e aprovação são telas padrão do nexStudio, iguais para todas as
habilidades.

## Grade

```json
{"rows": [
  {"columns": [
    {"width": 8, "component": "text", "source": "artifact.name", "label": {"pt-BR": "Nome"}},
    {"width": 4, "component": "select", "source": "artifact.mode", "label": {"pt-BR": "Modo"},
     "props": {"options": [{"value": "full", "label": "Completo"}]},
     "visible_if": {"source": "artifact.advanced", "equals": true}}
  ]}
]}
```

- 12 colunas por linha; `width` de 1 a 12 e a soma de uma linha até 12. Em tela estreita as colunas empilham.
- Uma coluna pode ter `rows` no lugar de `component` (um nível de aninhamento, no máximo).
- `source` precisa existir no esquema correspondente (`schema`, `input_schema` ou `result_schema`).
- `visible_if` compara um campo de um jeito só: `{source, equals}`, `{source, in: [...]}` ou
  `{source, not_empty: true}` (os dois últimos a partir do contrato 1.2). Não há expressões: a tela não é linguagem
  de programação.
- `label` com `pt-BR`, no máximo 2 palavras, sem nomes de tecnologia interna.

## Componentes

| Componente | Tipo | `source` | `props` aceitas |
|---|---|---|---|
| `text` | entrada | obrigatório | `placeholder`, `max_length`, `help` |
| `textarea` | entrada | obrigatório | `placeholder`, `rows`, `help` |
| `number` | entrada | obrigatório | `min`, `max`, `step`, `help` |
| `select` | entrada | obrigatório | `options` ou `options_from` (1.2), `placeholder`, `help` |
| `toggle` | entrada | obrigatório | `help` |
| `list` | entrada | obrigatório | `placeholder`, `help` |
| `code` | entrada | obrigatório | `language`, `rows`, `help` |
| `file` | entrada | obrigatório | `accept`, `max_size_mb`, `help` |
| `table` | exibição | obrigatório | `columns`, `page_size` |
| `metric` | exibição | obrigatório | `unit`, `format` |
| `markdown` | exibição | opcional | `text` |
| `json` | exibição | obrigatório | — |
| `image`, `video`, `pdf` | exibição | obrigatório | `height` |
| `audio`, `download` | exibição | obrigatório | — |
| `timeline` | exibição | opcional | — |
| `button` | ação | nenhum | `tool` (ferramenta do plugin), `confirm` |
| `custom_panel` | painel | nenhum | `panel_id`, `height` |
| `flow` (1.2) | entrada | obrigatório (lista de nós) | `edges` (lista de ligações), `help` |
| `repeat` (1.2) | entrada | obrigatório (lista de objetos) | `item` (layout), `add_label`, `max_items`, `help` |
| `schema_form` (1.2) | entrada | obrigatório (objeto) | `schema_from`, `help` |

Componentes de entrada só aparecem em `editor` e `test_input`. O alcance da ferramenta de um `button` decide se o
nexStudio pede confirmação ou aprovação antes de chamar.

### Detalhes de alguns componentes

- **`flow`** (1.2): o diagrama do item, desenhado pelo nexStudio. Fica só na tela `editor`, sozinho numa linha de
  largura 12 (nome e descrição podem vir em linhas antes). `source` aponta para a lista de nós e `props.edges` para a
  de ligações. Nó: `{id, type, label?, position?, config}`; ligação: `{id, source, source_port?, target,
  target_port?}` (portas padrão `out` e `in`). O tipo de artefato declara `node_types` ([MANIFESTO.md](MANIFESTO.md)):
  a paleta, as portas e o formulário que abre na gaveta ao clicar no nó. Nó sem `position` (escrito pelo Coach) é
  posicionado sozinho e guarda o lugar no próximo salvamento da pessoa. Uma ligação cuja saída deixou de existir fica
  tracejada, nunca é apagada sem a pessoa. Problemas do `validate` com `path` `nodes[<id>]...` ou `edges[<id>]...`
  marcam o nó ou a ligação. Tudo vai para o salvamento automático da tela, com `expected_version`.
- **`repeat`** (1.2): uma lista de objetos (condições, casos). `props.item` é um layout com `source` em `item.*`,
  conferido contra os `items` da lista no esquema. Não entra dentro de outro `repeat`.
- **`schema_form`** (1.2): campos montados a partir de um JSON Schema que a ferramenta de `props.schema_from`
  devolve como `{"schema": {...}}` (os argumentos de uma ferramenta escolhida, por exemplo). Texto, número, sim ou
  não, lista fechada (`enum`) e, para objeto e lista, JSON. Texto guarda expressões como `{{ trigger.id }}`.
- **`options_from` e `schema_from`** (1.2): `{tool, args}`. `tool` é ferramenta própria de **leitura**; cada valor de
  `args` é o `source` de outro campo da mesma tela ou formulário. Enquanto um desses campos estiver vazio, o nexStudio
  não chama. As respostas ficam em memória por combinação de argumentos; passado o prazo, o campo mostra o erro e
  oferece tentar de novo. Uma opção escolhida que some depois de mudar o campo de que ela depende é esvaziada.

- **`button`**: chama uma ferramenta própria do plugin (nunca `validate`, `execute`, `cancel` nem `status`). Cada
  parâmetro da ferramenta recebe o campo de mesmo nome dos dados da tela (`artifact` no editor, `input` no teste,
  `execution.result` no resultado); os parâmetros chamados `artifact`, `input` e `execution_id` recebem o item inteiro,
  a entrada inteira e o id da execução. Ferramenta `production` sempre pede confirmação; `props.confirm` (texto) pede
  confirmação também nas outras. Se a resposta tiver `message` (texto), ela aparece para a pessoa.
- **`file`**: nesta versão o arquivo vai dentro do item como endereço de dados (`data:<tipo>;base64,...`), até 350 KB
  (ou `max_size_mb`, se menor). Declare o campo como `string` no esquema. Arquivos maiores, gere na execução.
- **`image`, `audio`, `video`, `pdf`, `download`**: mostram um arquivo da execução (`execution.files.<nome>`) ou um
  endereço `https://` do resultado.
- **`markdown`**: o texto é mostrado sem HTML (aparece como texto) e só com links `http(s)`, `mailto` ou relativos.
- **`table`**: lista de objetos; `props.columns` escolhe e ordena as chaves (texto ou `{key, label}`).
- **`metric`**: `props.format` aceita `integer`, `decimal`, `percent` e `currency` (real).

## Painel próprio (`custom_panel`)

Para o que a biblioteca não cobre (um visualizador muito específico), declare o painel em `custom_panels` com `id`,
`path` e uma `justification` de verdade (mínimo de 20 caracteres): o instalador e o admin leem essa justificativa. O
painel roda isolado numa moldura sem acesso ao login do usuário e recebe um token próprio de 5 minutos. Prefira sempre
os componentes da biblioteca. A exibição vale a partir do contrato 1.1 (`contract/panel.py`).

Como funciona:

1. O nexStudio abre `<endereço do plugin>/<path>` numa moldura `sandbox="allow-scripts allow-forms"`, sem mesma
   origem: a página não lê cookies nem o login do nexStudio, não navega a aba principal e a origem dela é `null`.
   O navegador de quem usa a tela precisa alcançar o endereço do plugin (endereço público `https`).
2. Quando a página carrega, o nexStudio manda por `postMessage`:
   `{"type": "nexstudio:init", "token", "expires_in", "panel_id", "screen", "editable", "data"}`, em que `data` é uma
   cópia dos dados da tela (o item no `editor`, a entrada no `test_input`, a execução no `result`). A cada 4 minutos
   chega `{"type": "nexstudio:token", "token", "expires_in"}`. O token vai só para a primeira página carregada: se a
   moldura navegar para outro endereço, nada mais é enviado.
3. A página pode mandar ao nexStudio (`window.parent.postMessage(msg, "*")`):
   - `{"type": "nexstudio:resize", "height": 480}` (de 120 a 2000 px);
   - `{"type": "nexstudio:navigate", "path": "/skills/<id>/..."}` (só telas de habilidade);
   - `{"type": "nexstudio:save", "changes": {"campo": valor}}`, só no `editor` com edição liberada: muda campos do
     primeiro nível do item, que o nexStudio grava como qualquer edição (esquema e `<domain>_validate`).
   Qualquer outra mensagem é ignorada.
4. Para buscar dados no próprio plugin, a página chama as rotas declaradas com `@skill.panel_api("/panels/...")`
   mandando `Authorization: Bearer <token>`. O SDK confere o token (`purpose=skill_panel`, esta habilidade) e responde
   com CORS para a moldura. O token do painel não abre o MCP e o token de chamada não abre o painel.

```python
@skill.panel_api("/panels/preview/data", methods=["GET"])
async def preview_data(request, ctx):  # ctx: PanelContext(tenant_id, user, role, panel_id)
    return {"empresa": ctx.tenant_id}
```

A página do painel é o arquivo em `path` dentro do projeto (o SDK serve). Siga o visual do nexStudio: fundo
`#141211`, texto `#f5f5f4`, destaque `#f59e0b`, títulos e botões com até 2 palavras.

## Termos proibidos na tela

`Postgres`, `PostgreSQL`, `psycopg`, `pgvector`, `LiveKit`, `WebRTC`, `SFU`, `Silero`, `Krisp`, `Antigravity`, `ADK`,
`GenAI`, `Whisper`, `Faster-Whisper`, `Piper`, `Redis`, `MinIO`, `Docker`, `Portainer`, `Swarm`, `Traefik`, `K3s`.
Fale da função de negócio: "Base de Conhecimento", "Arquivos", "Transcrição", "Canal de Voz".
