# Web Pilot — plugin de habilidade do nexStudio

Cria, executa e guarda **rotinas** de navegação e coleta de dados em sites. Cada rotina tem passos declarativos:
abrir, clicar, preencher, extrair texto, tabela e lista com paginação, baixar, capturar tela e conferir. Ela roda
pelo motor **Leve** (sem navegador) ou pelo **Navegador** (servidor de navegador da plataforma). Detalhes em
[docs/overview.md](docs/overview.md).

Contrato do nexStudio **1.4**. O plugin roda hospedado pelo nexStudio a partir deste repositório público
([guides/](guides/) traz os guias do Kit Dev).

## Rodar e validar

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python -m pytest -q
.venv/bin/python -m nexstudio_skill.validate app:skill
```

Para subir localmente: `NEXSTUDIO_JWKS_URL=<nexStudio>/.well-known/nexstudio-skills-jwks.json python app.py`.

### Motor Navegador

O plugin não carrega navegador próprio: conecta no servidor indicado em `BROWSER_WS_ENDPOINT` (`ws://...`), declarado
em `nexstudio-hosting.json`. Na hospedagem, o operador cadastra
`SKILLS_PLUGIN_SECRET__<DONO>__SKILL_WEBPILOT__BROWSER_WS_ENDPOINT`. A versão do pacote `playwright` do plugin precisa
ser compatível com a do servidor de navegador.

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
| `webpilot_core/safe_http.py` | Conferência de endereço público (contra acesso a rede interna) |
| `webpilot_core/inspector.py`, `suggest.py` | Inspecionar página e Sugerir Passos (IA) |
| `nexstudio_skill/` | SDK e contrato copiados do Kit Dev (não editar) |
| `docs/` | Documentos servidos ao nexStudio (visão geral, MCP, Coach, erros) |
