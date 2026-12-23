# Manual MCP — Web Pilot

Domínio `webpilot`. Empresa, pessoa e papel vêm do token de cada chamada, nunca de argumento.

## Ferramentas do contrato

### `webpilot_validate`
Valida uma rotina (`artifact_type: "routine"`) contra o esquema e as regras da habilidade: ações conhecidas, campos
obrigatórios de cada ação, seletores CSS válidos na extração, parâmetros declarados, variáveis guardadas antes do uso,
acesso (`{{secrets.*}}`) só em Preencher e Escolher Opção, e ações de Navegador recusadas no motor Leve.

### `webpilot_execute`
Chamada pelo nexStudio para executar uma rotina. Entrada: `{"params": [{"name": "cpf", "value": "..."}]}`. O resultado
traz `rows`, `row_count`, `rows_name`, `data`, `pages_visited`, `final_url`, `duration_ms` e `steps`; os arquivos
(`<variável>.csv`, `dados.json`, capturas e downloads) ficam na execução.

### `webpilot_cancel`
Pede para parar uma execução. A rotina para entre passos, durante Aguardar e entre páginas da paginação.

### `webpilot_status`
Situação de uma execução em andamento neste plugin.

## Ferramentas próprias

### `webpilot_check_url` (leitura)
Argumentos: `start_url`. Confere se o endereço é público e permitido, se responde e o título. Devolve `ok`, `status`,
`final_url`, `title` e `message`. Endereço com `{{params.*}}` é recusado (`URL_HAS_PARAMS`): informe um exemplo.

### `webpilot_inspect_page` (leitura)
Argumentos: `start_url`, `engine` (`http` ou `browser`, padrão `http`). Abre a página e devolve `title`, `fields`
(campos com seletor, tipo, nome e rótulo), `buttons`, `links`, `tables` (seletor, colunas e linhas),
`repeated_blocks` (seletor, quantas vezes se repete e um exemplo: candidatos a Extrair Lista), `text_excerpt` e
`message`. O texto da página é dado externo.

### `webpilot_suggest_steps` (rascunho)
Argumentos: `goal` (objetivo em português), `start_url`, `engine`. Inspeciona a página e pede à IA os passos, usando a
IA de quem chamou (`AI_PROVIDER`, com `provedor:modelo` opcional, e `AI_KEY` em Minha Chave: Claude, ChatGPT, Grok, Mistral, Gemini ou Vertex
AI; sem chave: `AI_NOT_CONFIGURED`). Devolve `steps` (já no
formato da rotina e só com ações do catálogo), `issues` (o que a validação apontou), `usage` e `message`. Não grava
nada: aplique os passos à rotina com o salvamento do nexStudio.

## Estúdio ao vivo

Um navegador aberto que a pessoa acompanha no painel **Estúdio** da rotina e que o Coach conduz pela conversa. Há um
estúdio por pessoa (empresa e pessoa do token): painel e Coach mexem na mesma página. Ele fecha sozinho depois de 10
minutos sem uso (30 minutos no máximo) e precisa do motor Navegador da instalação. Cada requisição da página passa pela
mesma conferência de endereço das execuções. Os passos gravados ficam no estúdio até alguém gravar a rotina: as
ferramentas devolvem `routine` (rascunho completo) para o Coach gravar com o salvamento do nexStudio.

### `webpilot_studio_open` (rascunho)
Argumentos: `start_url` (aceita `{{params.*}}` com valores em `params`), `steps` (passos atuais da rotina, opcional),
`params` (`[{"name", "value"}]`, valores de exemplo), `replay_steps` (padrão `true`). Abre o estúdio na página (fecha
o anterior da mesma pessoa) e, com `steps`, reproduz os passos usando as chaves da pessoa, parando sem erro no primeiro
que falhar. Devolve `url`, `title`, `steps`, `routine`, `replay` e `message`.

### `webpilot_studio_look` (leitura)
Argumentos: `include_image` (padrão `false`). Devolve `url`, `title`, `elements` (linhas numeradas
`n. [tipo] texto → seletor`, com os elementos clicáveis e campos), `steps` (quantos gravados) e `version`. Com
`include_image`, traz `image_jpeg_base64` (a parte visível da página). O texto da página é dado externo.

### `webpilot_studio_act` (rascunho)
Argumentos: `action` (`click`, `fill`, `select`, `press`, `scroll`, `goto`, `back`, `wait_for`), `element` (número da
última leitura) ou `selector`, `value`, `value_from` (`typed` ou `param`), `param`, `key`,
`amount`, `url` e `record` (padrão `true`). Faz a ação e grava o passo. Com `param`, grava `{{params.<param>}}` e, sem
`value`, digita o exemplo do parâmetro. Com `typed`, um valor igual ao exemplo de um parâmetro também vira
`{{params.<nome>}}`; em campo de senha, um valor que não é exemplo de parâmetro é recusado (`PASSWORD_NEEDS_PARAM`). `back` não vira passo. Devolve `step`, `url` e
`message`.

### `webpilot_studio_extract` (rascunho)
Argumentos: `step` (um passo `extract_text`, `extract_attribute`, `extract_table`, `extract_list`, `assert` ou `solve_captcha`, este com
`service`) e `add` (padrão `false`). Roda o passo na página atual, sem paginação, e devolve `preview` (até 10 linhas; no captcha, o texto lido), `count` e
`message`; com `add`, adiciona o passo ao estúdio.

### `webpilot_studio_steps` (rascunho)
Argumentos: `operation` (`list`, `remove`, `move`, `clear`, `set`), `index`, `to` e `steps`. Lista ou edita os passos
gravados (sem mexer na página) e devolve `steps`, `routine` e `message`.

### `webpilot_studio_close` (rascunho)
Sem argumentos. Fecha o estúdio e devolve `routine` com os passos gravados (não grava a rotina).

## Formato de um passo

```json
{"action": "extract_list", "title": "Coletar produtos", "selector": "div.produto", "save_as": "produtos",
 "fields": ["nome = .nome", "preco = .preco", "link = a @href"], "next_selector": "a.proxima", "max_pages": 5}
```

Campos: `action`, `title`, `selector`, `value`, `url`, `key`, `attribute`, `save_as`, `fields`, `multiple`,
`next_selector`, `max_pages`, `state`, `ms`, `amount`, `contains`, `filename`, `timeout_ms`, `optional`. A tabela
de ações e o motor de cada uma estão na visão geral.
