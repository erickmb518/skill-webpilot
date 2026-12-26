# Formato da rotina (contrato)

Este documento é o contrato do formato da **Rotina** do Web Pilot (`artifact_types[routine]` no manifesto). Quem
grava ou executa rotinas fora do plugin, como a extensão Navegação Auxiliada, segue este texto. O esquema JSON
completo fica no manifesto (`nexstudio-skill.json`); a validação além do esquema fica em
`webpilot_core/validation.py`.

**Combinado de versões:** mudança que quebre rotinas existentes (ação removida, campo renomeado, significado novo de um
campo) só sai em versão nova do plugin, com aviso no `CHANGELOG.md` e neste documento. Acréscimo compatível (ação
nova, campo opcional novo) também entra aqui e no CHANGELOG.

## Rotina

| Campo | O que é |
|---|---|
| `name` | Opcional. A tela usa o nome do item. |
| `description` | O que a rotina faz e para quem. |
| `engine` | `http` (leve, páginas sem JavaScript) ou `browser` (navegador). Padrão `http`. |
| `start_url` | Aberto antes do primeiro passo. Aceita `{{params.*}}`. Precisa ser endereço público. |
| `goal` | Objetivo em português, usado na sugestão de passos por IA. |
| `params` | Até 20 `{name, label, required, example}`. `name`: `^[a-z][a-z0-9_]{0,31}$`, sem repetir. |
| `steps` | Até 100 passos, executados em ordem. |
| `options` | Opções da execução (abaixo). |

### `options`

| Campo | O que é |
|---|---|
| `run_on` | Onde a rotina roda: `server` (padrão) ou `browser_extension`. Veja [Onde a rotina roda](#onde-a-rotina-roda). |
| `recorded_with` | Informativo, até 40 caracteres: quem gravou (`nex-navigator` para a extensão). Não muda a execução. |
| `timeout_ms` | Tempo limite padrão de cada passo, de 1.000 a 120.000 ms. Padrão 15.000. |
| `screenshot_on_error` | No navegador, grava `erro.png` quando um passo falha. Padrão `true`. |
| `load_images` | No navegador, carrega imagens, vídeos e fontes. Padrão `false` (ligado sozinho com Capturar Tela). |
| `viewport` | `desktop` (padrão) ou `mobile`. |
| `rows_from` | Variável de Extrair Lista ou Extrair Tabela mostrada como tabela principal do resultado (vazio = a última). |
| `captcha_service`, `captcha_webhook` | Serviço de captcha da rotina; a parte secreta fica em Segredos. Só no servidor. |
| `proxy_url` | Proxy da empresa (a senha fica em Segredos). Só no servidor. |
| `ai_model` | Modelo de IA da rotina (captcha pela IA e sugestão de passos). Só no servidor. |

## Onde a rotina roda

- **`server`:** o Web Pilot abre o site no servidor. A rotina pode ser programada, chamada pelo Coach ou por outros
  sistemas.
- **`browser_extension`:** a rotina precisa da sessão da pessoa (WhatsApp Web, banco, portal com login que o servidor
  não tem) e roda na aba dela, pela extensão Navegação Auxiliada.
  - O servidor recusa a execução antes de abrir qualquer página, com `RUNS_IN_EXTENSION`.
  - Exige `engine: "browser"` (validação `EXTENSION_NEEDS_BROWSER`).
  - Não aceita `solve_captcha` (validação `NOT_IN_EXTENSION`): a parte secreta do captcha fica em Segredos e nunca
    chega à extensão.
  - `proxy_url`, `captcha_*` e `ai_model` não se aplicam: a extensão usa a rede e o navegador da pessoa.
  - Limites que a extensão também segue: download de até 20 MB e resultado de até 200 KB.

## Passo

Todo passo tem `action` (obrigatório) e pode ter:

- `title`: nome curto, mostrado no histórico.
- `optional`: se o passo falhar, ele fica `skipped` no histórico e a rotina segue. Sem ele, a falha para a rotina.
- `timeout_ms`: tempo limite deste passo (1.000 a 120.000 ms). Vence o `options.timeout_ms`.

| Ação | Campos obrigatórios | Motor | O que faz |
|---|---|---|---|
| `goto` | `url` | ambos | Abre o endereço (público). |
| `click` | `selector` | navegador | Clica no primeiro elemento do seletor. |
| `fill` | `selector`, `value` | navegador | Escreve o valor no campo (troca o que havia). |
| `select` | `selector`, `value` | navegador | Escolhe a opção pelo valor; se não houver, pelo texto visível. |
| `press` | `key` | navegador | Aperta a tecla (`Enter`, `Tab`, `Escape`, `ArrowDown`...) no elemento do `selector`, ou na página sem ele. |
| `wait_for` | `selector` | navegador | Espera o elemento ficar no `state`: `visible` (padrão), `hidden` ou `attached` (no DOM, visível ou não). |
| `wait` | `ms` | ambos | Espera um tempo fixo (até 600.000 ms). |
| `scroll` | — | navegador | Rola `amount` pixels (padrão 800; negativo sobe). |
| `extract_text` | `selector`, `save_as` | ambos | Guarda o texto do primeiro elemento, ou de todos com `multiple: true` (lista). |
| `extract_attribute` | `selector`, `attribute`, `save_as` | ambos | Guarda um atributo (`href`, `src`...); endereços relativos viram absolutos. `multiple` como acima. |
| `extract_table` | `save_as` | ambos | Guarda a tabela do `selector` (padrão `table`) como linhas, com o cabeçalho como nomes de coluna. |
| `extract_list` | `selector`, `fields`, `save_as` | ambos | Guarda cada bloco repetido do seletor como uma linha. `fields`: `nome = seletor`, `nome = seletor @atributo` ou `nome = @atributo` (do próprio bloco). Com `next_selector`, segue a paginação até `max_pages` (até 50). |
| `solve_captcha` | `selector`, `save_as` | navegador | Lê a imagem do captcha pelo serviço (`service`) e guarda o texto. Só no servidor. |
| `screenshot` | — | navegador | Grava a página em PNG (`filename`, padrão `captura.png`). |
| `download` | `selector` | navegador | Clica no link ou botão e grava o arquivo baixado (`filename` opcional, até 20 MB); `save_as` guarda o nome. |
| `assert` | — | ambos | Para a rotina (`ASSERTION_FAILED`) se o elemento do `selector` não existir ou se o texto `contains` não aparecer nele (ou na página). `value` é a mensagem de erro. |

## Seletores

- **Ações que agem na página** (`click`, `fill`, `select`, `press`, `wait_for`, `solve_captcha`, `screenshot`,
  `download`): o seletor vai direto para o Playwright, a biblioteca do navegador. Valem:
  - CSS (padrão);
  - `text=Entrar`: texto visível, sem diferenciar maiúsculas, com espaços normalizados, aceitando trecho do texto;
  - `text="Entrar"` (com aspas): texto exato, diferenciando maiúsculas, inteiro;
  - `xpath=...` e `//...`.
  O Estúdio grava só CSS e `text=`; uma extensão pode aceitar só esses dois.
- **Ações que leem a página** (`extract_*`, `assert` e os `fields` de `extract_list`): só CSS, lido do HTML da
  página, inclusive no navegador. `text=` não vale aqui (`INVALID_SELECTOR`).
- Seletor com vários resultados: as ações que agem usam o primeiro; as de extração usam o primeiro ou todos, conforme
  `multiple`.

## Valores com `{{ }}`

- `{{params.nome}}`: valor do parâmetro informado na execução. Os parâmetros são conferidos no início
  (`PARAM_REQUIRED` para um obrigatório vazio) e substituídos em cada passo. Precisa estar declarado em `params`.
- `{{vars.nome}}`: valor guardado por um passo anterior (`save_as`), substituído na hora do passo. Uma lista vira
  texto separado por vírgula. Usar uma variável antes de algum passo guardá-la é erro (`UNKNOWN_VARIABLE`), na
  validação e na execução.
- Aceito em `url`, `start_url`, `selector`, `value`, `contains` e `filename`.
- Senha nunca é valor fixo: entra por parâmetro. Parâmetro com nome de senha aparece mascarado no histórico.
- `{{secrets.*}}` não existe mais (`LOGIN_KEYS_REMOVED`).

## Resultado

O resultado segue o `result_schema` do manifesto: as variáveis guardadas, a tabela principal (`rows_from`), o histórico
dos passos (com `ok`, `skipped` ou `failed`) e os arquivos gravados. Uma execução fora do plugin que se registra no
nexStudio devolve o mesmo formato.
