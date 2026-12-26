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
from webpilot_core.ai import MODELS  # noqa: E402
from webpilot_core.routine_settings import CAPTCHA_SERVICES as ROUTINE_CAPTCHA, RUN_ON  # noqa: E402
from webpilot_core.captcha import SERVICES as CAPTCHA_SERVICES  # noqa: E402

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
        "value": s("Valor a preencher ou escolher (aceita {{params.*}} e {{vars.*}}; login e senha vêm de parâmetros); em Conferir Página, a mensagem de erro.", maxLength=2000),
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
        "service": s("Resolver Captcha: serviço que lê a imagem (padrao = o configurado na habilidade; ia = a IA do nexStudio).", enum=list(CAPTCHA_SERVICES), default="padrao"),
    },
}
param_schema = {"type": "object", "additionalProperties": False, "required": ["name"], "properties": {
    "name": s("Nome usado em {{params.nome}} (minúsculas, números e _).", maxLength=32, pattern="^[a-z][a-z0-9_]{0,31}$"),
    "label": s("Rótulo para quem executa.", maxLength=60),
    "required": {"type": "boolean", "description": "A execução precisa trazer este parâmetro."},
    "example": s("Exemplo de valor.", maxLength=200)}}
artifact_schema = {"type": "object", "additionalProperties": False, "properties": {
    "name": s("Nome da rotina (opcional: a tela usa o nome do item).", maxLength=120),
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
        "rows_from": s("Variável de Extrair Lista/Tabela mostrada como tabela principal (vazio = a última).", maxLength=32),
        "captcha_service": s("Serviço de captcha da rotina (a parte secreta fica em Segredos > Chave do Captcha); vazio = o da habilidade.",
                             enum=list(ROUTINE_CAPTCHA), default=""),
        "captcha_webhook": s("Endereço público do webhook de captcha da empresa (o token, se houver, fica em Segredos).", maxLength=500),
        "proxy_url": s("Proxy da empresa, com o usuário se ele pedir (http://usuario@proxy:3128); a senha fica em Segredos > Senha do Proxy.", maxLength=500),
        "run_on": s("Onde a rotina roda: server (no servidor do Web Pilot) ou browser_extension (no navegador da pessoa, pela extensão Navegação Auxiliada, para sites que precisam da sessão dela).",
                    enum=list(RUN_ON), default="server"),
        "recorded_with": s("Quem gravou a rotina (informativo; ex.: nex-navigator para a extensão).", maxLength=40),
        "ai_model": s("Modelo de IA usado pela rotina (captcha pela IA e sugestão de passos); vazio = o padrão do nexStudio.",
                      enum=list(MODELS), default="")}}}}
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
        "values": {"type": "array", "maxItems": 100, "description": "Valores soltos coletados, um por linha (para as telas).",
                   "items": {"type": "object", "additionalProperties": False, "required": ["name", "value"],
                             "properties": {"name": {"type": "string"}, "value": {"type": "string"}}}},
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
param_item = {"rows": [row(col(4, "text", "item.name", "Nome", {"placeholder": "cpf_servidor", "help": "Letras minúsculas, números e _. Nos passos vira {{params.nome}}."}),
                           col(8, "text", "item.example", "Exemplo", {"placeholder": "Ex.: 281.844.708-94", "help": "Um valor de exemplo do que será enviado."}))]}
editor = {"rows": [
    row(col(12, "textarea", "artifact.description", "Descrição", {"rows": 2})),
    row(col(6, "select", "artifact.options.ai_model", "Modelo IA",
            {"options": [{"value": k, "label": v} for k, v in MODELS.items()],
             "help": "Usado no captcha pela IA e na sugestão de passos, no Estúdio e nas execuções. Padrão do nexStudio "
                     "segue o modelo escolhido em Sistema."}),
        col(6, "select", "artifact.options.captcha_service", "Captcha",
            {"options": [{"value": k, "label": v} for k, v in ROUTINE_CAPTCHA.items()],
             "help": "Serviço que lê as imagens de captcha. A parte secreta (chave do 2Captcha ou Anti-Captcha, "
                     "usuario:senha do DeathByCaptcha, token do webhook) vai em Segredos > Chave do Captcha, nunca aqui."})),
    row(col(12, "text", "artifact.options.captcha_webhook", "Webhook",
            {"placeholder": "https://n8n.suaempresa.com.br/webhook/captcha",
             "help": "Endereço público do serviço de captcha da empresa. O token, se houver, vai em Segredos > Chave do Captcha."},
            {"source": "artifact.options.captcha_service", "equals": "webhook"})),
    row(col(6, "select", "artifact.options.run_on", "Onde Roda",
            {"options": [{"value": k, "label": v} for k, v in RUN_ON.items()],
             "help": "Servidor: o Web Pilot abre o site, e a rotina pode ser programada ou chamada pelo Coach. Navegador "
                     "da Pessoa: a extensão Navegação Auxiliada roda os passos na sua aba, com os seus logins (WhatsApp "
                     "Web, banco, portal com login); nesse caso o motor precisa ser o navegador e não há Resolver Captcha."})),
    row(col(12, "text", "artifact.options.proxy_url", "Proxy",
            {"placeholder": "http://joao.silva@proxy.suaempresa.com.br:3128",
             "help": "Opcional. Proxy da rede da empresa, com o seu usuário se ele pedir, para sites que só aceitam essa "
                     "rede. A senha vai em Segredos > Senha do Proxy, nunca aqui."})),
    row(col(12, "repeat", "artifact.params", "Parâmetros", {"item": param_item, "add_label": "Novo Parâmetro", "max_items": 20})),
    row(col(12, "custom_panel", props={"panel_id": "estudio", "height": 860})),
]}
test_input = {"rows": [
    row(col(12, "markdown", props={"text": "Informe o valor de cada parâmetro de entrada (o nome é o mesmo do editor; o exemplo está lá)."})),
    row(col(12, "repeat", "input.params", "Parâmetros", {"item": {"rows": [row(col(4, "text", "item.name", "Nome"), col(8, "text", "item.value", "Valor"))]}, "add_label": "Novo Valor", "max_items": 20})),
]}
result = {"rows": [
    row(col(12, "table", "execution.result.values", "Valores", {"columns": [{"key": "name", "label": "Campo"}, {"key": "value", "label": "Valor"}], "page_size": 20})),
    row(col(12, "table", "execution.result.rows", "Dados", {"page_size": 20})),
    row(col(12, "json", "execution.result.data", "Variáveis")),  # whole result: needs nexStudio (docs/proposta-webhook.md)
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
    "contract_version": "1.7", "id": "web-pilot", "version": "0.9.6",
    "platform_model": True,
    "name": L("Web Pilot"),
    "description": L("Rotinas de navegação e coleta de dados em sites: abrir páginas, preencher, clicar e extrair textos, tabelas e listas.",
                     "Web navigation and data collection routines: open pages, fill, click and extract texts, tables and lists."),
    "icon": "pi-globe",
    "publisher": {"name": "Equipe nexNation", "contact": "dev@nexnation.ai"},
    "mcp": {"path": "/mcp", "domain": "webpilot"},
    "docs": {"overview": "docs/overview.md", "mcp_manual": "docs/mcp.md", "coach_guide": "docs/coach.md",
             "errors": "docs/errors.md", "changelog": "CHANGELOG.md"},
    "user_secrets": [
        secret("CAPTCHA", "Chave do Captcha", "Captcha Key", "Opcional. Só a parte secreta do captcha escolhido no editor da rotina: a chave do 2Captcha ou do Anti-Captcha, usuario:senha do DeathByCaptcha ou o token do webhook da empresa. O serviço e o endereço ficam no campo Captcha do editor. Nunca aparece no histórico nem no resultado.", "Optional. Only the secret part of the captcha chosen in the routine editor: the 2Captcha or Anti-Captcha key, DeathByCaptcha user:password or the company webhook token."),
        secret("WEB_PROXY_PASSWORD", "Senha do Proxy", "Proxy Password", "Opcional. Sua senha no proxy da empresa, como você digita (sem códigos). O endereço e o usuário ficam no campo Proxy do editor da rotina. Nunca aparece no histórico nem no resultado.", "Optional. Your company proxy password, as typed; the address and user go in the Proxy field of the routine editor."),
    ],
    "coach_suggestions": [
        {"label": L("Automatizar Rotina", "Automate Routine"),
         "prompt": L("Me ajude a automatizar a navegação desta rotina no Estúdio: abra a página inicial, grave os passos comigo e salve no editor.",
                     "Help me automate this routine's navigation in the Studio: open the start page, record the steps with me and save them to the editor.")},
        {"label": L("Montar Login", "Build Login"),
         "prompt": L("Monte o login do site desta rotina usando os parâmetros de usuário e senha e o captcha escolhido no editor, sem pedir dados pessoais na conversa.",
                     "Build this routine's site login using the user and password parameters and the captcha chosen in the editor, without asking for personal data in the chat.")},
        {"label": L("Extrair Dados", "Extract Data"),
         "prompt": L("Abra a página desta rotina no Estúdio e me ajude a escolher e extrair os dados de que preciso: uma tabela, uma lista ou um texto.",
                     "Open this routine's page in the Studio and help me pick and extract the data I need: a table, a list or a text.")},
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
