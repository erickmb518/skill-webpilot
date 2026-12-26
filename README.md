# Web Pilot — plugin de habilidade do nexStudio

Cria, executa e guarda **rotinas** de navegação e coleta de dados em sites. Cada rotina tem passos declarativos:
abrir, clicar, preencher, extrair texto, tabela e lista com paginação, baixar, capturar tela e conferir. Ela roda
pelo motor **Leve** (sem navegador) ou pelo **Navegador** (servidor de navegador da plataforma). Detalhes em
[docs/overview.md](docs/overview.md).

Contrato do nexStudio **1.4**. O plugin roda hospedado pelo nexStudio a partir deste repositório público
([guides/](guides/) traz os guias do Kit Dev).

## Rodar e validar

```bash
python -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m nexstudio_skill.validate app:skill
```

Para subir localmente: `NEXSTUDIO_JWKS_URL=<nexStudio>/.well-known/nexstudio-skills-jwks.json python app.py`.

### Console de teste

Uma tela local que faz o papel do nexStudio (tokens, API de execuções e lista de itens) para gerenciar e executar
rotinas salvas. Começa sem nenhuma rotina; as criadas ficam em `dev/.rotinas.json`, que não é versionado:

```bash
.venv/bin/python dev/console.py                                            # só o motor Leve
BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ .venv/bin/python dev/console.py   # com o servidor de navegador abaixo
```

Abra `http://127.0.0.1:8790`. A tela tem: seleção da rotina, Nova Rotina, parâmetros de entrada (nome e exemplo),
webhook (`POST /webhook/{id}` com `X-Webhook-Key`, só rotina ativa), Executar (com os exemplos), Editar, Desativar,
Excluir, Dados formatados e Resposta Completa. O código da rotina não chega à página. No nexStudio, o webhook e a
Resposta Completa dependem de uma mudança nele (`docs/proposta-webhook.md`). As chaves digitadas ficam só na memória
do console. Embaixo ficam o painel **Estúdio**
(a mesma página que o nexStudio mostra, servida pelo plugin e alimentada pelo console como o nexStudio faria) e um
**chat de teste** que faz o papel do Coach com as ferramentas `webpilot_studio_*` (no nexStudio usa a IA da plataforma; no console, que a simula, cole uma chave do Google AI Studio em IA da Plataforma).

### Motor Navegador

O plugin não carrega navegador próprio: conecta no servidor indicado em `BROWSER_WS_ENDPOINT` (`ws://...`), declarado
em `nexstudio-hosting.json`. Na hospedagem, o operador cadastra
`SKILLS_PLUGIN_SECRET__<DONO>__SKILL_WEBPILOT__BROWSER_WS_ENDPOINT`. A versão do pacote `playwright` do plugin precisa
ser compatível com a do servidor de navegador. O servidor de navegador também precisa de uma regra de rede que
proíba destinos internos: o plugin confere cada endereço, mas o navegador resolve os nomes do lado dele.

Teste ao vivo, com um servidor local:

```bash
.venv/bin/playwright install chromium-headless-shell
.venv/bin/playwright run-server --port 3999
BROWSER_WS_ENDPOINT=ws://127.0.0.1:3999/ .venv/bin/python -m pytest -q tests/test_browser_live.py
```

## Estrutura

| Caminho | O que é |
|---|---|
| `app.py` | `Skill`, validador, executor e as ferramentas `webpilot_*` |
| `webpilot_core/actions.py` | Catálogo das ações dos passos |
| `webpilot_core/validation.py` | Regras da rotina além do esquema |
| `webpilot_core/runner.py`, `step_actions.py`, `result.py` | Execução, passos e resultado |
| `webpilot_core/engines/` | Motores Leve (`http_engine.py`) e Navegador (`browser_engine.py`) |
| `webpilot_core/safe_http.py`, `http_session.py` | Conferência de endereço público e sessão HTTP (cookies, conexões) |
| `webpilot_core/engines/browser_guard.py`, `browser_shared.py` | Bloqueio no Navegador e conexão compartilhada |
| `webpilot_core/proxy.py` | Proxy da empresa (campo Proxy da rotina, senha em Segredos), conferido e sem expor a senha |
| `docs/formato-rotina.md` | Formato da rotina como contrato (ações, seletores, `{{ }}`, Onde Roda) |
| `webpilot_core/routine_settings.py` | Junta o captcha e o proxy da rotina com a parte secreta de Segredos |
| `webpilot_core/studio/` | Estúdio ao vivo: sessão por pessoa, ações gravadas, ferramentas do Coach e rotas do painel |
| `panels/studio.html` | Página do painel Estúdio (`custom_panel`) |
| `dev/` | Console local e chat de teste |
| `scripts/build_manifest.py` | Gera o `nexstudio-skill.json` (rode depois de mudar ações, telas ou cenários) |
| `webpilot_core/inspector.py`, `suggest.py` | Inspecionar página e Sugerir Passos (IA) |
| `nexstudio_skill/` | SDK e contrato copiados do Kit Dev (não editar) |
| `docs/` | Documentos servidos ao nexStudio (visão geral, MCP, Coach, erros) |
