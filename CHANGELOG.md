# Histórico de versões — Web Pilot

## 0.2.0 — 2026-12-23

Revisão de segurança, correção e eficiência:

- **Segurança (Navegador):** o bloqueio de endereços internos passa a valer também para redirecionamentos (cada
  requisição é buscada sem seguir o redirecionamento e o destino é conferido antes de chegar à página) e para
  WebSockets. Ainda é preciso uma regra de rede no servidor de navegador contra destinos internos (DNS resolvido do
  lado dele).
- **Motor Leve com sessão:** um cliente por site, com conexões reaproveitadas e cookies guardados durante a
  execução; sites que abrem a sessão na primeira página seguem funcionando na paginação.
- **Paginação no Navegador:** depois de Próxima Página, espera a lista realmente mudar; listas que trocam o conteúdo
  sem navegar não são lidas duas vezes. Paginação que volta a uma página já lida termina (Leve).
- **Eficiência:** uma conexão com o servidor de navegador por processo (um contexto isolado por execução); a página é
  analisada uma vez por estado, com `lxml`, fora do laço principal (sinais de vida e outras execuções não param);
  imagens, vídeos e fontes não são carregados no Navegador, salvo com a opção Carregar Imagens ou com Capturar Tela.
- **Avisos:** página cortada em 3 MB, paginação que parou e parâmetros enviados que a rotina não declara aparecem no
  histórico da execução; download acima do limite da hospedagem vira `CONTENT_TOO_LARGE`.
- Novo erro `TOO_MANY_SITES` (mais de 20 sites numa execução do motor Leve).
- `pytest` saiu das dependências de produção (`requirements-dev.txt`); o manifesto é gerado por
  `scripts/build_manifest.py`.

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
