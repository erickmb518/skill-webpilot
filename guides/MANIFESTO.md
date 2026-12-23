# Manifesto da habilidade

O manifesto é o documento que apresenta o plugin ao nexStudio. Ele é servido em
`GET <endereço do plugin>/.well-known/nexstudio-skill.json` (o SDK faz isso a partir do arquivo
`nexstudio-skill.json`). O formato exato está em `schemas/manifest.schema.json` do Kit Dev; configure o seu editor
para validar o arquivo com ele.

## Campos

| Campo | Regra |
|---|---|
| `contract_version` | Versão do contrato que o plugin segue (`1.0`). Mesmo número maior que o do nexStudio. |
| `id` | Identificador único da habilidade: `^[a-z][a-z0-9-]{2,31}$` (ex.: `invoice-reader`). Não muda depois de instalado. |
| `version` | Versão do plugin em semver (`0.1.0`). Toda versão precisa de entrada no `CHANGELOG.md`. |
| `name`, `description` | Textos por idioma, `pt-BR` obrigatório. `name` com no máximo 2 palavras. |
| `icon` | Nome de um PrimeIcon (`pi-file`, `pi-sort-amount-down`...). |
| `publisher` | `name` e `contact` de quem mantém o plugin. |
| `mcp.path` | Caminho do servidor MCP (padrão `/mcp`). |
| `mcp.domain` | Prefixo das ferramentas: `^[a-z][a-z0-9]{2,15}$`, sem hífen (ex.: `invoice` → `invoice_execute`). |
| `artifact_types` | De 1 a 20 tipos de artefato (o que o usuário monta e guarda). |
| `docs` | Caminhos (relativos ao endereço do plugin) dos documentos obrigatórios. |
| `acceptance` | Cenários de aceite que o instalador roda de verdade. |
| `custom_panels` | Painéis próprios (opcional, exceção; veja [TELAS.md](TELAS.md)). |

Nenhum campo desconhecido é aceito, em nenhum nível.

## Tipo de artefato

Um **artefato** é o que o usuário monta e versiona no nexStudio (um leitor, um roteiro, um contador). O plugin nunca
guarda artefatos: recebe o conteúdo em cada chamada.

| Campo | Regra |
|---|---|
| `type` | `^[a-z][a-z0-9_]{1,31}$`, único no manifesto. |
| `label` | Rótulo por idioma, até 2 palavras. |
| `schema` | JSON Schema do artefato. Raiz `object`, **fechada** (`additionalProperties: false`). |
| `input_schema` | JSON Schema da entrada de uma execução. Fechado. |
| `result_schema` | JSON Schema do resultado. O nexStudio recusa um resultado fora dele. |
| `list_fields` | Até 6 campos do artefato mostrados na lista. |
| `execution` | `max_duration_seconds` (até 3600), `heartbeat_seconds` (5 a 300), `cancellable`. |
| `screens` | Telas `editor`, `test_input` e `result` ([TELAS.md](TELAS.md)). |
| `node_types` | (1.2) Tipos de nó do diagrama `flow`; obrigatório quando o editor tem um `flow`. Veja abaixo. |
| `node_test_tool` | (1.2) Ferramenta própria de leitura ou rascunho que roda um nó só, chamada com `{node}`. |
| `trigger_tool` | (1.3) Ferramenta própria de leitura que diz quais eventos do Hub iniciam um item publicado: `{artifact_type, artifact}` → `{triggers: [{system, topic}]}`. Veja [EXECUCAO.md](EXECUCAO.md#execução-disparada-por-evento-contrato-13). |

Escreva `description` em cada propriedade dos esquemas: o Coach usa esses textos para montar artefatos.

### Tipos de nó (`node_types`, contrato 1.2)

| Campo | Regra |
|---|---|
| `type` | `^[a-z][a-z0-9_]{1,31}$`, único no tipo de artefato; é o `type` gravado no nó. |
| `label`, `description` | Rótulo (até 2 palavras) e frase de ajuda da paleta. |
| `icon` | Nome de ícone Lucide (`zap`, `git-branch`, `send`, `code`...); desconhecido vira um círculo. |
| `category` | `trigger`, `logic`, `action` ou `code`: agrupa a paleta e dá a cor do nó. Gatilho não tem entrada. |
| `inputs`, `outputs` | Portas `{name, label?, max_edges?}`. Padrão: uma entrada `in` e uma saída `out`. |
| `outputs_when` | `{source: "node.config.<campo>", cases: {"<valor>": [portas]}}`: troca as saídas pelo valor do campo. |
| `dynamic_outputs` | `{source: "node.config.<lista>", key, when?: {source, equals}}`: uma saída por item, nome em `key`. |
| `max_instances` | Quantos nós deste tipo o item pode ter (ex.: 1 gatilho). |
| `config_schema` | JSON Schema de `config`; os `default` do primeiro nível preenchem o nó novo. |
| `form` | Layout da gaveta do nó, com `source` em `node.label`, `node.type` ou `node.config.*`. |

## Cenários de aceite

O instalador roda cada cenário como uma execução real e confere o desfecho. Regras:

- Pelo menos um cenário `succeeded` e um `failed` por tipo de artefato.
- `id` em `^[a-z][a-z0-9-]{1,47}$`, único.
- Cenário de cancelamento: `expect.status = "cancelled"` com `cancel_after_seconds` (e só ele usa esse campo). O
  nexStudio pede o cancelamento depois desse tempo; o plugin precisa parar e terminar como cancelado.
- `expect` aceita `status`, `error_code` (para falhas), `result_contains` (subconjunto do resultado) e
  `event_types` (tipos de evento que precisam aparecer).

```json
{"id": "fails-empty", "artifact_type": "counter", "artifact": {"name": "Padrão"},
 "input": {"text": "   "}, "expect": {"status": "failed", "error_code": "EMPTY_TEXT"}}
```

Os cenários não podem depender de serviços externos instáveis: o laudo precisa dar o mesmo resultado sempre.
