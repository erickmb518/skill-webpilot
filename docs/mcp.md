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
chave Gemini de quem chamou (`GOOGLE_API_KEY` em Minha Chave; sem ela: `AI_NOT_CONFIGURED`). Devolve `steps` (já no
formato da rotina e só com ações do catálogo), `issues` (o que a validação apontou), `usage` e `message`. Não grava
nada: aplique os passos à rotina com o salvamento do nexStudio.

## Formato de um passo

```json
{"action": "extract_list", "title": "Coletar produtos", "selector": "div.produto", "save_as": "produtos",
 "fields": ["nome = .nome", "preco = .preco", "link = a @href"], "next_selector": "a.proxima", "max_pages": 5}
```

Campos: `action`, `title`, `selector`, `value`, `url`, `key`, `attribute`, `save_as`, `fields`, `multiple`,
`next_selector`, `max_pages`, `state`, `ms`, `amount`, `contains`, `filename`, `timeout_ms`, `optional`. A tabela
de ações e o motor de cada uma estão na visão geral.
