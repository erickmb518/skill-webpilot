# -*- coding: utf-8 -*-
"""
scripts/build_manifest.py - Builds ``nexstudio-skill.json`` from the action catalog (run from the repository root).

The manifest is long and repetitive (one form column per step field); generating it keeps the step schema, the
forms and ``webpilot_core/actions.py`` in step. Run ``python scripts/build_manifest.py`` after changing actions,
schemas, screens or scenarios, then the tests and the validator.
"""
import base64, json, sys
sys.path.insert(0, ".")
from webpilot_core.actions import ACTIONS, STATES, MAX_PAGES, MAX_WAIT_MS

def L(pt, en=None):
    return {"pt-BR": pt, "en": en or pt}

def col(width, component, source=None, label=None, props=None, visible_if=None):
    c = {"width": width, "component": component}
    if source: c["source"] = source
    if label: c["label"] = L(label)
    if props: c["props"] = props
    if visible_if: c["visible_if"] = visible_if
    return c

def row(*cols): return {"columns": list(cols)}
def vin(*actions): return {"source": "item.action", "in": list(actions)} if len(actions) > 1 else {"source": "item.action", "equals": actions[0]}
def s(desc, **kw): return {"type": "string", "description": desc, **kw}

step_schema = {
    "type": "object", "additionalProperties": False, "required": ["action"],
    "properties": {
        "action": s("Ação do passo.", enum=list(ACTIONS)),
        "title": s("Nome curto do passo, mostrado no histórico.", maxLength=120),
        "selector": s("Seletor do elemento (CSS; no motor Navegador também text=...). Aceita {{params.*}}.", maxLength=500),
        "value": s("Valor a preencher ou escolher (aceita {{params.*}}, {{vars.*}} e {{secrets.SITE_USER}}/{{secrets.SITE_PASSWORD}}); em Conferir Página, a mensagem de erro.", maxLength=2000),
        "url": s("Endereço a abrir (aceita {{params.*}} e {{vars.*}}).", maxLength=2000),
        "key": s("Tecla a apertar: Enter, Tab, Escape, ArrowDown...", maxLength=40),
        "attribute": s("Atributo a extrair: href, src, value, title...", maxLength=64),
        "save_as": s("Nome da variável que guarda o resultado (minúsculas, números e _).", maxLength=32),
        "fields": {"type": "array", "maxItems": 30, "description": "Campos de cada item da lista: 'nome = seletor' ou 'nome = seletor @atributo' ('nome = @href' lê o próprio bloco).", "items": {"type": "string", "maxLength": 300}},
        "multiple": {"type": "boolean", "description": "Guardar todos os elementos encontrados (lista) em vez do primeiro."},
        "next_selector": s("Seletor do link ou botão de próxima página (vazio = uma página só).", maxLength=500),
        "max_pages": {"type": "integer", "minimum": 1, "maximum": MAX_PAGES, "description": "Máximo de páginas a percorrer."},
        "state": s("Estado esperado do elemento.", enum=list(STATES)),
        "ms": {"type": "integer", "minimum": 1, "maximum": MAX_WAIT_MS, "description": "Tempo de espera em milissegundos."},
        "amount": {"type": "integer", "minimum": -20000, "maximum": 20000, "description": "Quanto rolar, em pixels (negativo sobe)."},
        "contains": s("Texto que precisa aparecer na página (ou no elemento do seletor).", maxLength=500),
        "filename": s("Nome do arquivo gravado (captura ou download).", maxLength=150),
        "timeout_ms": {"type": "integer", "minimum": 1000, "maximum": 120000, "description": "Tempo limite deste passo, em ms (vazio = o da rotina)."},
        "optional": {"type": "boolean", "description": "Se falhar, registra e segue para o próximo passo."},
    },
}
param_schema = {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
    "name": s("Nome usado em {{params.nome}} (minúsculas, números e _).", maxLength=32, pattern="^[a-z][a-z0-9_]{0,31}$"),
    "label": s("Rótulo para quem executa.", maxLength=60),
    "required": {"type": "boolean", "description": "A execução precisa trazer este parâmetro."},
    "example": s("Exemplo de valor.", maxLength=200)}}
artifact_schema = {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
    "name": s("Nome da rotina.", minLength=1, maxLength=120),
    "description": s("O que a rotina faz e para quem.", maxLength=1000),
    "engine": s("Motor: http (leve, páginas sem JavaScript) ou browser (navegador, para login, cliques e páginas dinâmicas).", enum=["http", "browser"], default="http"),
    "start_url": s("Endereço aberto antes do primeiro passo (aceita {{params.*}}).", maxLength=2000),
    "goal": s("Objetivo em português, usado para sugerir passos com IA.", maxLength=2000),
    "params": {"type": "array", "maxItems": 20, "description": "Parâmetros que cada execução informa.", "items": param_schema},
    "steps": {"type": "array", "maxItems": 100, "description": "Passos executados em ordem.", "items": step_schema},
    "options": {"type": "object", "additionalProperties": False, "description": "Opções da execução.", "properties": {
        "timeout_ms": {"type": "integer", "minimum": 1000, "maximum": 120000, "default": 15000, "description": "Tempo limite de cada passo, em ms."},
        "screenshot_on_error": {"type": "boolean", "default": True, "description": "No Navegador, gravar a tela (erro.png) quando um passo falhar."},
        "load_images": {"type": "boolean", "default": False, "description": "No Navegador, carregar imagens, vídeos e fontes (mais lento; ligado sozinho quando há Capturar Tela)."},
        "viewport": s("Tamanho da janela do Navegador.", enum=["desktop", "mobile"], default="desktop"),
        "rows_from": s("Variável de Extrair Lista/Tabela mostrada como tabela principal (vazio = a última).", maxLength=32)}}}}
input_schema = {"type": "object", "additionalProperties": False, "properties": {
    "params": {"type": "array", "maxItems": 20, "description": "Valores dos parâmetros da rotina.", "items": {
        "type": "object", "additionalProperties": False, "required": ["name"], "properties": {
            "name": s("Nome do parâmetro.", maxLength=32),
            "value": s("Valor do parâmetro.", maxLength=2000)}}}}}
result_schema = {"type": "object", "additionalProperties": False,
    "required": ["rows_name", "row_count", "rows", "data", "pages_visited", "final_url", "duration_ms", "steps"],
    "properties": {
        "rows_name": s("Variável da tabela principal."),
        "row_count": {"type": "integer", "description": "Total de linhas coletadas na tabela principal."},
        "rows": {"type": "array", "description": "Prévia das linhas (até 200; todas no arquivo CSV).", "items": {"type": "object", "additionalProperties": {"type": ["string", "null"]}}},
        "data": {"type": "object", "description": "Demais variáveis coletadas (prévia; tudo em dados.json)."},
        "pages_visited": {"type": "integer", "description": "Páginas abertas."},
        "final_url": s("Endereço da última página."),
        "duration_ms": {"type": "integer", "description": "Duração em milissegundos."},
        "steps": {"type": "array", "description": "Registro de cada passo.", "items": {"type": "object", "additionalProperties": False,
            "properties": {"index": {"type": "integer"}, "action": {"type": "string"}, "title": {"type": "string"},
                           "status": {"type": "string", "enum": ["ok", "skipped", "failed"]}, "ms": {"type": "integer"}, "detail": {"type": "string"}}}}}}

action_options = [{"value": k, "label": v.label} for k, v in ACTIONS.items()]
SEL = ["click", "fill", "select", "press", "wait_for", "extract_text", "extract_attribute", "extract_table", "extract_list", "download", "assert"]
step_item = {"rows": [
    row(col(4, "select", "item.action", "Ação", {"options": action_options}), col(8, "text", "item.title", "Nome", {"placeholder": "Ex.: Abrir resultados"})),
    row(col(12, "text", "item.url", "Endereço", {"placeholder": "https://..."}, vin("goto"))),
    row(col(8, "text", "item.selector", "Seletor", {"placeholder": "Ex.: div.produto"}, vin(*SEL)),
        col(4, "text", "item.value", "Valor", None, vin("fill", "select"))),
    row(col(4, "text", "item.key", "Tecla", {"placeholder": "Enter"}, vin("press")),
        col(4, "text", "item.attribute", "Atributo", {"placeholder": "href"}, vin("extract_attribute")),
        col(4, "select", "item.state", "Estado", {"options": [{"value": "visible", "label": "Visível"}, {"value": "hidden", "label": "Oculto"}, {"value": "attached", "label": "Na Página"}]}, vin("wait_for"))),
    row(col(12, "list", "item.fields", "Campos", {"placeholder": "nome = .titulo", "help": "Um campo por linha: nome = seletor, ou nome = seletor @atributo."}, vin("extract_list"))),
    row(col(8, "text", "item.next_selector", "Próxima Página", {"placeholder": "a.proxima"}, vin("extract_list")),
        col(4, "number", "item.max_pages", "Páginas", {"min": 1, "max": MAX_PAGES}, vin("extract_list"))),
    row(col(6, "text", "item.contains", "Texto Esperado", None, vin("assert")),
        col(6, "text", "item.value", "Mensagem", {"placeholder": "Login recusado"}, vin("assert"))),
    row(col(4, "number", "item.ms", "Milissegundos", {"min": 1, "max": MAX_WAIT_MS, "step": 500}, vin("wait")),
        col(4, "number", "item.amount", "Pixels", {"step": 100}, vin("scroll")),
        col(4, "text", "item.filename", "Arquivo", None, vin("screenshot", "download"))),
    row(col(4, "text", "item.save_as", "Guardar Como", {"placeholder": "produtos"}, vin("extract_text", "extract_attribute", "extract_table", "extract_list", "download")),
        col(2, "toggle", "item.multiple", "Todos", None, vin("extract_text", "extract_attribute")),
        col(3, "number", "item.timeout_ms", "Tempo Limite", {"min": 1000, "max": 120000, "step": 1000}),
        col(3, "toggle", "item.optional", "Opcional")),
]}
param_item = {"rows": [row(col(3, "text", "item.name", "Nome", {"placeholder": "cpf"}), col(4, "text", "item.label", "Rótulo"),
                           col(3, "text", "item.example", "Exemplo"), col(2, "toggle", "item.required", "Obrigatório"))]}
browser_only = {"source": "artifact.engine", "equals": "browser"}
editor = {"rows": [
    row(col(8, "text", "artifact.name", "Nome", {"max_length": 120}),
        col(4, "select", "artifact.engine", "Motor", {"options": [{"value": "http", "label": "Leve"}, {"value": "browser", "label": "Navegador"}],
                                                       "help": "Leve lê páginas sem JavaScript; Navegador clica, preenche e faz login."})),
    row(col(12, "textarea", "artifact.description", "Descrição", {"rows": 2})),
    row(col(6, "text", "artifact.start_url", "Endereço Inicial", {"placeholder": "https://..."}),
        col(3, "button", label="Testar Endereço", props={"tool": "webpilot_check_url"}),
        col(3, "button", label="Inspecionar", props={"tool": "webpilot_inspect_page"})),
    row(col(9, "textarea", "artifact.goal", "Objetivo", {"rows": 2, "placeholder": "Ex.: buscar o CPF e coletar a tabela de contratos"}),
        col(3, "button", label="Sugerir Passos", props={"tool": "webpilot_suggest_steps"})),
    row(col(12, "custom_panel", props={"panel_id": "estudio", "height": 860})),
    row(col(12, "repeat", "artifact.params", "Parâmetros", {"item": param_item, "add_label": "Novo Parâmetro", "max_items": 20})),
    row(col(12, "repeat", "artifact.steps", "Passos", {"item": step_item, "add_label": "Novo Passo", "max_items": 100})),
    row(col(3, "number", "artifact.options.timeout_ms", "Tempo Limite", {"min": 1000, "max": 120000, "step": 1000}),
        col(3, "text", "artifact.options.rows_from", "Tabela Principal", {"placeholder": "produtos"}),
        col(2, "select", "artifact.options.viewport", "Tela", {"options": [{"value": "desktop", "label": "Computador"}, {"value": "mobile", "label": "Celular"}]}, browser_only),
        col(2, "toggle", "artifact.options.screenshot_on_error", "Capturar Erro", None, browser_only),
        col(2, "toggle", "artifact.options.load_images", "Carregar Imagens", {"help": "Imagens, vídeos e fontes deixam a coleta mais lenta; ficam desligados, salvo com Capturar Tela."}, browser_only)),
]}
test_input = {"rows": [
    row(col(12, "markdown", props={"text": "Informe o valor de cada parâmetro declarado na rotina (nome igual ao do parâmetro)."})),
    row(col(12, "repeat", "input.params", "Parâmetros", {"item": {"rows": [row(col(4, "text", "item.name", "Nome"), col(8, "text", "item.value", "Valor"))]}, "add_label": "Novo Valor", "max_items": 20})),
]}
result = {"rows": [
    row(col(3, "metric", "execution.result.row_count", "Linhas", {"format": "integer"}),
        col(3, "metric", "execution.result.pages_visited", "Páginas", {"format": "integer"}),
        col(3, "metric", "execution.result.duration_ms", "Duração", {"unit": "ms", "format": "integer"}),
        col(3, "markdown", "execution.result.final_url", "Página Final")),
    row(col(12, "table", "execution.result.rows", "Dados", {"page_size": 20})),
    row(col(8, "table", "execution.result.steps", "Passos", {"columns": [{"key": "index", "label": "Nº"}, {"key": "title", "label": "Passo"}, {"key": "status", "label": "Situação"}, {"key": "ms", "label": "Tempo"}, {"key": "detail", "label": "Detalhe"}], "page_size": 20}),
        col(4, "timeline", "execution.events", "Andamento")),
    row(col(12, "json", "execution.result.data", "Variáveis")),
]}

def data_url(html): return "data:text/html;charset=utf-8;base64," + base64.b64encode(html.encode("utf-8")).decode()
LIST_PAGE = data_url("<html><head><title>Loja Exemplo</title></head><body><h1>Produtos</h1>"
    "<div class='produto'><h2 class='nome'>Caneta</h2><span class='preco'>R$ 2,50</span><a href='https://loja.exemplo.com/caneta'>ver</a></div>"
    "<div class='produto'><h2 class='nome'>Caderno</h2><span class='preco'>R$ 18,90</span><a href='https://loja.exemplo.com/caderno'>ver</a></div>"
    "<div class='produto'><h2 class='nome'>Lápis</h2><span class='preco'>R$ 1,20</span><a href='https://loja.exemplo.com/lapis'>ver</a></div>"
    "</body></html>")
TABLE_PAGE = data_url("<html><body><h1>Tabela de Preços</h1><table id='precos'><tr><th>Produto</th><th>Preço</th></tr>"
    "<tr><td>Caneta</td><td>2,50</td></tr><tr><td>Caderno</td><td>18,90</td></tr></table></body></html>")
list_routine = {"name": "Produtos da Loja", "engine": "http", "start_url": LIST_PAGE, "steps": [
    {"action": "extract_list", "title": "Coletar produtos", "selector": "div.produto", "save_as": "produtos",
     "fields": ["nome = .nome", "preco = .preco", "link = a @href"]}]}
param_routine = {"name": "Conferir Produto", "engine": "http", "start_url": LIST_PAGE,
    "params": [{"name": "produto", "label": "Produto", "required": True, "example": "Caderno"}],
    "steps": [{"action": "assert", "title": "Produto na página", "contains": "{{params.produto}}", "value": "Produto não encontrado"},
              {"action": "extract_text", "title": "Título", "selector": "h1", "save_as": "titulo"}]}
acceptance = [
    {"id": "extracts-list", "artifact_type": "routine", "artifact": list_routine, "input": {},
     "expect": {"status": "succeeded", "result_contains": {"rows_name": "produtos", "row_count": 3, "pages_visited": 1},
                "event_types": ["step_started", "step_finished", "file_created"]}},
    {"id": "extracts-table", "artifact_type": "routine", "input": {},
     "artifact": {"name": "Tabela de Preços", "engine": "http", "start_url": TABLE_PAGE, "steps": [
         {"action": "extract_text", "title": "Título", "selector": "h1", "save_as": "titulo"},
         {"action": "extract_table", "title": "Preços", "selector": "#precos", "save_as": "precos"}]},
     "expect": {"status": "succeeded", "result_contains": {"rows_name": "precos", "row_count": 2, "data": {"titulo": "Tabela de Preços"}}}},
    {"id": "checks-param", "artifact_type": "routine", "artifact": param_routine,
     "input": {"params": [{"name": "produto", "value": "Caderno"}]},
     "expect": {"status": "succeeded", "result_contains": {"data": {"titulo": "Produtos"}}}},
    {"id": "fails-missing-param", "artifact_type": "routine", "artifact": param_routine, "input": {},
     "expect": {"status": "failed", "error_code": "PARAM_REQUIRED"}},
    {"id": "fails-selector", "artifact_type": "routine", "input": {},
     "artifact": {"name": "Seletor Errado", "engine": "http", "start_url": LIST_PAGE, "steps": [
         {"action": "extract_text", "title": "Elemento ausente", "selector": ".nao-existe", "save_as": "nada"}]},
     "expect": {"status": "failed", "error_code": "SELECTOR_NOT_FOUND"}},
    {"id": "fails-blocked-host", "artifact_type": "routine", "input": {},
     "artifact": {"name": "Endereço Interno", "engine": "http", "start_url": "http://127.0.0.1/", "steps": [
         {"action": "extract_text", "title": "Título", "selector": "h1", "save_as": "titulo"}]},
     "expect": {"status": "failed", "error_code": "URL_NOT_ALLOWED"}},
    {"id": "cancels-wait", "artifact_type": "routine", "input": {}, "cancel_after_seconds": 2,
     "artifact": {"name": "Espera Longa", "engine": "http", "start_url": LIST_PAGE, "steps": [
         {"action": "wait", "title": "Aguardar", "ms": 60000}]},
     "expect": {"status": "cancelled"}},
]

def secret(name, pt, en, dpt, den, url=None):
    item = {"name": name, "label": L(pt, en), "description": L(dpt, den), "required": False}
    if url: item["help_url"] = url
    return item

manifest = {
    "contract_version": "1.4", "id": "web-pilot", "version": "0.4.3",
    "name": L("Web Pilot"),
    "description": L("Rotinas de navegação e coleta de dados em sites: abrir páginas, preencher, clicar e extrair textos, tabelas e listas.",
                     "Web navigation and data collection routines: open pages, fill, click and extract texts, tables and lists."),
    "icon": "pi-globe",
    "publisher": {"name": "Equipe nexNation", "contact": "dev@nexnation.ai"},
    "mcp": {"path": "/mcp", "domain": "webpilot"},
    "docs": {"overview": "docs/overview.md", "mcp_manual": "docs/mcp.md", "coach_guide": "docs/coach.md",
             "errors": "docs/errors.md", "changelog": "CHANGELOG.md"},
    "user_secrets": [
        secret("SITE_USER", "Usuário do Site", "Site User", "Seu usuário no site que a rotina acessa. Vai só no passo Preencher, como {{secrets.SITE_USER}}.", "Your user on the site the routine opens."),
        secret("SITE_PASSWORD", "Senha do Site", "Site Password", "Sua senha no site que a rotina acessa. Nunca aparece no histórico nem no resultado.", "Your password on the site; never shown in history or results."),
        secret("WEB_PROXY", "Proxy da Empresa", "Company Proxy", "Opcional. Endereço do proxy da rede da sua empresa, com o seu usuário se ele pedir (http://joao.silva@proxy.empresa.com.br:3128), para sites que só aceitam essa rede.", "Optional. Your company network proxy (with your user if it asks), for sites that accept only that network."),
        secret("WEB_PROXY_PASSWORD", "Senha do Proxy", "Proxy Password", "Opcional. Sua senha no proxy da empresa, como você digita (sem códigos). Nunca aparece no histórico nem no resultado.", "Optional. Your company proxy password, as typed; never shown."),
        secret("GOOGLE_API_KEY", "Chave Gemini", "Gemini Key", "Sua chave do Google AI Studio, usada só em Sugerir Passos. O consumo fica na sua conta.", "Your Google AI Studio key, used only to suggest steps.", "https://aistudio.google.com/apikey"),
    ],
    "custom_panels": [{
        "id": "estudio", "path": "panels/studio.html",
        "justification": "Estúdio ao vivo: mostra o navegador da rotina em tempo real para a pessoa clicar, digitar e "
                         "escolher dados na própria página, gravando cada ação como passo. A biblioteca de componentes "
                         "não tem tela de navegador ao vivo nem clique sobre uma imagem."}],
    "artifact_types": [{
        "type": "routine", "label": L("Rotina", "Routine"),
        "schema": artifact_schema, "input_schema": input_schema, "result_schema": result_schema,
        "list_fields": ["name", "engine", "start_url"],
        "execution": {"max_duration_seconds": 900, "heartbeat_seconds": 10, "cancellable": True},
        "screens": {"editor": editor, "test_input": test_input, "result": result},
    }],
    "acceptance": acceptance,
}
with open("nexstudio-skill.json", "w", encoding="utf-8") as fh:
    json.dump(manifest, fh, ensure_ascii=False, indent=2)
    fh.write("\n")
print("ok")
