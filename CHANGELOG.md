# Histórico de versões — Web Pilot

## 0.1.0 — 2026-12-23

Primeira versão, a partir do robô web (WebPilot) que saiu do nexStudio:

- Tipo de artefato **Rotina** (`routine`) com endereço inicial, parâmetros, passos declarativos e opções.
- 15 ações: abrir página, clicar, preencher, escolher opção, apertar tecla, esperar elemento, aguardar, rolar,
  extrair texto, atributo, tabela e lista (com paginação), capturar tela, baixar arquivo e conferir página.
- Dois motores: **Leve** (páginas sem JavaScript, sem navegador) e **Navegador** (servidor de navegador da
  plataforma, em `BROWSER_WS_ENDPOINT`).
- Conferência de endereço público em todo pedido e redirecionamento; no Navegador, pedidos a endereços internos são
  cortados.
- Arquivos da execução: CSV de cada lista, `dados.json`, capturas, downloads e `erro.png`.
- Ferramentas `webpilot_check_url`, `webpilot_inspect_page` e `webpilot_suggest_steps`.
- Chaves de cada pessoa (contrato 1.4): login do site (`SITE_USER`, `SITE_PASSWORD`) e chave Gemini, todas opcionais.
- Hospedado pelo nexStudio a partir do GitHub (`nexstudio-hosting.json`).
