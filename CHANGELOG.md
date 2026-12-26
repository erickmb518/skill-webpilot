# Histórico de versões — Web Pilot

## 0.9.6 — 2026-12-26

- **Onde Roda** (`options.run_on`): `server` (padrão, como antes) ou `browser_extension`, para rotinas gravadas na
  extensão Navegação Auxiliada que precisam da sessão da pessoa. O servidor recusa essas rotinas antes de abrir o
  navegador (`RUNS_IN_EXTENSION`); a validação exige o motor Navegador (`EXTENSION_NEEDS_BROWSER`) e não aceita
  Resolver Captcha (`NOT_IN_EXTENSION`).
- `options.recorded_with`: quem gravou a rotina, só informativo.
- `docs/formato-rotina.md`: o formato da rotina passa a ser contrato. Mudança que quebre rotinas existentes só sai em
  versão nova, com aviso aqui.

## 0.9.5 — 2026-12-26

- Contrato 1.7: o Coach mostra três sugestões ao abrir nas telas do Web Pilot (Automatizar Rotina, Montar Login e
  Extrair Dados). Clicar envia o pedido como mensagem da pessoa. Precisa do nexStudio com o contrato 1.7.

## 0.9.4 — 2026-12-24

- **Captcha e proxy no editor da rotina:** campo Captcha (Da Habilidade, Empresa (Webhook), 2Captcha, Anti-Captcha,
  DeathByCaptcha, IA do nexStudio), Webhook (endereço, quando for o da empresa) e Proxy (endereço com o usuário), em
  `options.captcha_service`, `options.captcha_webhook` e `options.proxy_url`.
- **Segredos só com a parte secreta:** Chave do Captcha (a chave, `usuario:senha` do DeathByCaptcha ou o token do
  webhook) e Senha do Proxy. A chave Proxy da Empresa saiu (o endereço é da rotina). Uma linha completa antiga
  (`2captcha:CHAVE`) continua valendo em rotinas sem serviço escolhido; uma chave solta sem serviço é ignorada.
- Mensagens de erro de captcha e proxy apontam o campo do editor e o de Segredos.

## 0.9.3 — 2026-12-24

- **Nome só uma vez no editor:** o nexStudio já pede o nome do item; o campo Nome do plugin saiu do editor e o nome da
  rotina (`name`) ficou opcional.
- **Modelo de IA por rotina** (`options.ai_model`, campo Modelo de IA no editor): Padrão do nexStudio, Gemini 3.8 Flash,
  3.5 Flash, 3.5 Pro ou 4 Hydrogen. Vale no captcha pela IA e na sugestão de passos, no Estúdio (ao abrir) e nas
  execuções; o pedido à IA do nexStudio leva o modelo. Modelo fora da lista para com `AI_MODEL_UNKNOWN`.

## 0.9.2 — 2026-12-24

- **Playwright fixo em 1.65.1**, a versão do servidor de navegador do cluster (cliente e servidor precisam ser da mesma
  versão; com a 1.66 a conexão seria recusada). Instalado do GitHub, o plugin pede ao operador o segredo
  `BROWSER_WS_ENDPOINT` (no cluster: `ws://playwright-server.omnichat.svc.cluster.local:3000`), entregue ao nexStudio em
  `SKILLS_PLUGIN_SECRET__ERICKMB518__SKILL_WEBPILOT__BROWSER_WS_ENDPOINT`.

## 0.9.1 — 2026-12-24

- **IA do nexStudio também nas execuções e no Estúdio:** com o nexStudio que envia o token de IA nas execuções e nos
  pedidos do painel de habilidade hospedada, o captcha `ia` funciona nas rotinas e o Gravar Como Captcha no Estúdio.
  O painel guarda na sessão a IA do último pedido (`session_of`) e o Estúdio usa a da chamada do Coach quando houver
  (`model_of`). SDK com `PanelContext.model_url`/`model_token`. O console envia a IA simulada também ao painel.

## 0.9.0 — 2026-12-24

- **IA do nexStudio:** a habilidade usa a IA que o nexStudio já tem configurada (contrato 1.5, `platform_model`); as
  chaves `AI_PROVIDER` e `AI_KEY` saíram de Minha Chave e o custo fica na empresa, registrado pelo nexStudio. A IA vem
  nas ações pela tela e pelo Coach (Sugerir Passos, conversa, captcha `ia`); nas execuções e no painel do Estúdio ela
  não vem, e o captcha `ia` pede outro serviço (`CAPTCHA_IA_NOT_AVAILABLE`). Erros novos: `AI_NOT_AVAILABLE`,
  `AI_TOKEN_EXPIRED`, `AI_NOT_ENABLED`, `AI_TOO_BIG`. O console simula a IA do nexStudio com uma chave do Google AI
  Studio que fica só na memória dele.

## 0.8.0 — 2026-12-23

- **Estúdio, sinais visuais:** Testar e Adicionar marcam na tela, por alguns segundos, os elementos que o passo leu
  (moldura laranja com a contagem); os botões mostram que estão trabalhando e um ✓ quando terminam; a mensagem pisca a
  cada resposta; o passo novo pisca em Passos Gravados; Marcar Próxima fica aceso enquanto espera o clique (clicar de
  novo cancela).

- **Estúdio:** em Gravar Como Parâmetro, o parâmetro é escolhido numa lista com os Parâmetros de Entrada da rotina
  (ou Novo Parâmetro…); vazio, o valor digitado é o exemplo do parâmetro. Corrige a lista de sugestões que não
  aparecia.

- **Estúdio:** Ctrl+V na tela cola o texto copiado no campo da página; campo com máscara (CPF, telefone, data) que
  recusa o valor de uma vez recebe tecla por tecla, também nas execuções.

- **Gravar Como Captcha:** no cartão do campo do Estúdio (escolhido sozinho quando o campo tem "captcha" no nome), lê a
  imagem ao lado pelo serviço da pessoa ou da habilidade, preenche e grava Resolver Captcha + Preencher. O script do
  painel saiu para `panels/studio.js`.

- **Captcha de cada pessoa:** chave nova `CAPTCHA` em Minha Chave (`webhook:https://...|token`, `2captcha:CHAVE`,
  `anticaptcha:CHAVE`, `deathbycaptcha:USUARIO:SENHA` ou `ia`); sem ela vale o serviço configurado na habilidade.
  Webhook de pessoa só em endereço público. No console, Serviço de Captcha com os campos do serviço escolhido.
- **Modelo junto do provedor:** a chave `AI_MODEL` saiu; outro modelo vai em Provedor de IA como `provedor:modelo`
  (`claude:claude-sonnet-5-5`). Quem tinha `AI_MODEL` volta ao modelo padrão até preencher o novo formato.

## 0.7.0 — 2026-12-23

- **Resolver Captcha:** passo novo (`solve_captcha`) que lê o texto da imagem de captcha e guarda numa variável. Cada
  passo escolhe o serviço: o da empresa (webhook no formato do n8n), 2Captcha, Anti-Captcha, DeathByCaptcha ou a IA
  de quem executa; `padrao` usa o configurado na habilidade. Serviços configurados por variáveis de ambiente de quem
  hospeda. No Estúdio, um clique na imagem do captcha (modo Extrair) propõe o passo e mostra o texto lido. Erros:
  `CAPTCHA_NOT_CONFIGURED`, `CAPTCHA_FAILED`, `CAPTCHA_SERVICE_UNKNOWN`.

## 0.6.0 — 2026-12-23

- **Login pelos parâmetros:** usuário e senha do site saíram de Minha Chave (`SITE_USER`, `SITE_PASSWORD`) e passam a
  vir dos Parâmetros de Entrada, como qualquer outro valor (`{{params.usuario}}`, `{{params.senha}}`). No Estúdio, um
  valor igual ao exemplo de um parâmetro vira o parâmetro, e Gravar Como Parâmetro digita o exemplo; senha que não é
  parâmetro não é gravada (`PASSWORD_NEEDS_PARAM`). Parâmetro com nome de senha aparece como `••••••` no histórico.
  Rotina antiga com `{{secrets.*}}` para com `LOGIN_KEYS_REMOVED`, dizendo como trocar.
- **Outras IAs:** Sugerir Passos e o chat de teste usam a IA escolhida pela pessoa: Claude, ChatGPT, Grok, Mistral,
  Gemini ou Vertex AI (chaves `AI_PROVIDER`, `AI_KEY` e `AI_MODEL`, no lugar de `GOOGLE_API_KEY`). Erros novos:
  `AI_PROVIDER_UNKNOWN`, `AI_MODEL_NOT_FOUND`, `AI_RATE_LIMITED`, `AI_REFUSED`.
- **Estúdio:** o que você digita na tela aparece ao mesmo tempo no cartão do campo selecionado.

## 0.5.0 — 2026-12-23

- **Sem código na tela:** o editor no nexStudio tem só Nome, Descrição, Parâmetros (nome e exemplo do valor) e o
  Estúdio. Os passos são gravados pelo Estúdio ou pelo Coach, e não há mais campos de passo, motor, endereço ou opções
  na tela.
- **Resultado formatado:** novo campo `values` no resultado (valores soltos como `{name, value}`). A tela de
  resultado mostra Valores, Dados (tabela principal) e as Variáveis.
- **Console local refeito:** seleção das rotinas salvas, Nova Rotina, parâmetros de entrada (nome e exemplo),
  Executar (com os exemplos), Editar (Estúdio), Ativar/Desativar, Excluir, Dados formatados e Resposta Completa. O
  código da rotina não chega à página. Webhook por rotina (`POST /webhook/{id}` com `X-Webhook-Key`), só para
  rotinas ativas.
- O console começa sem rotinas (saíram os exemplos prontos, `dev/exemplos.json`).
- Proposta ao nexStudio do webhook e da Resposta Completa na tela de resultado: `docs/proposta-webhook.md`.

## 0.4.4 — 2026-12-23

- **Enviar ao Editor com retorno visível:** o resultado (quantos passos foram enviados, nenhum passo ou o erro)
  aparece logo embaixo do botão, e não só no topo do painel. Falha inesperada do painel agora vira mensagem, em vez
  de nada acontecer.
- Console: depois do envio, a página rola até a rotina e a destaca.

## Sem versão — 2026-12-23

- `dev/rodar_local.sh`: instala e sobe o console com o navegador no computador da pessoa (só para testes).

## 0.4.3 — 2026-12-23

- **Navegação pelo proxy mais rápida:** com proxy, o navegador usa as próprias conexões e o próprio cache, em vez
  de o filtro buscar cada recurso numa conexão nova. Pelo túnel de teste, o Portal do Consignado abriu em 5,6 s na
  primeira visita e em 3,3 s nas seguintes (antes, 9,7 s e 7,8 s).
- Com proxy, até `localhost` passa pelo proxy (`bypass="<-loopback>"`), e quem decide os redirecionamentos é ele.
  O primeiro endereço de cada pedido continua conferido.

## 0.4.2 — 2026-12-23

- **Proxy no seu computador, para testes:** `dev/proxy_local.py` (só 127.0.0.1, com senha, recusa destinos
  internos, túnel só para 443 e 80), levado ao espaço de trabalho por `coder ssh -R`.
- `WEBPILOT_DEV_PROXY`: o operador libera um `host:porta` interno exato como proxy, só no ambiente de teste.

## 0.4.1 — 2026-12-23

- **Senha do proxy em campo próprio:** Senha do Proxy (`WEB_PROXY_PASSWORD`), digitada como é, sem códigos para
  caracteres especiais; vale mais que uma senha escrita no endereço. O usuário vai no endereço
  (`http://joao.silva@proxy:porta`; `@` no usuário funciona). O contrato aceita até cinco chaves pessoais.

## 0.4.0 — 2026-12-23

- **Proxy da empresa:** nova chave pessoal opcional `WEB_PROXY` (Proxy da Empresa). Execuções, Estúdio e ferramentas
  de inspeção passam por ele, nos dois motores, para sites que só aceitam a rede da empresa.
- O proxy precisa ser endereço público. Usuário e senha não aparecem em mensagens, logs nem resultados; a execução
  registra só `host:porta`.
- Proxy fora do ar ou senha recusada viram `PROXY_FAILED`, e nunca acesso direto. Formato errado vira `INVALID_PROXY`.
- Pelo proxy, o motor HTTP pede o site pelo nome (o túnel exige o nome no TLS), depois de conferir que o nome aponta
  para endereço público.
- **Console:** campo Proxy da Empresa, e as chaves da página vão junto dos pedidos do painel, como o nexStudio faz.

## 0.3.6 — 2026-12-23

- **Erro ao abrir o Estúdio aparece na tela:** a tela de início não mostrava a mensagem de erro (o botão parecia não
  fazer nada).
- **Site que recusa o acesso:** respostas 401, 403 e 429 do navegador viram `SITE_REFUSED`, que explica que o site
  bloqueia acessos automatizados vindos do servidor e que o Web Pilot não contorna bloqueios.

## 0.3.5 — 2026-12-23

- **Tela nunca toda branca:** a rolagem prevista que não se confirma em 1,5 s é descartada, todo pedido do painel tem
  prazo (um pedido parado no caminho não congela mais a tela), e sem mapa da página a previsão deixa sempre metade da
  imagem real à vista, com a cor da borda da página no resto em vez de branco.
- **Mapa sem página em branco:** o mapa espera a página terminar de carregar, fora da trava, então os cliques não esperam.

## 0.3.4 — 2026-12-23

- **Painel sem barra de rolagem:** a moldura do Estúdio passa a ter a altura do que está na tela (tela do navegador,
  passos, cartões) e acompanha quando isso muda.
- **Console:** o proxy do plugin não repassava a consulta (`?after=N`), então a tela era baixada de novo a cada
  0,3 s mesmo sem mudança. Isso enchia a conexão e causava a demora e a faixa branca. No nexStudio, que não usa
  esse proxy, isso não acontecia.

## 0.3.3 — 2026-12-23

- **Rolagem dentro da página:** cada imagem traz a posição da rolagem e a altura da página, e a resposta imediata para no
  começo e no fim. Rolar além do fim não mostra mais área branca.
- **Área nova sem espera:** depois de cada navegação o painel recebe uma imagem pequena da página inteira
  (`/panels/studio/map`, uns 30 a 50 KB) e desenha com ela a parte que a rolagem revela, até a imagem real chegar.
  A captura volta a rolagem ao lugar e não aparece na tela.

## 0.3.2 — 2026-12-23

- **Resposta imediata:** a tela do Estúdio reage no seu navegador antes de a página responder. A imagem desliza na hora
  com a rolagem, e o clique aparece como um círculo onde você clicou. A imagem real da página corrige o que for preciso
  quando chega.
- **Sem fila de imagens:** o painel pede sempre a imagem mais nova (`/panels/studio/live`), uma por vez, e as
  intermediárias são puladas. Numa conexão lenta a tela não fica mais atrás da página. As imagens ficaram menores (até
  960 px de largura).
- **Nenhum clique perdido:** cliques, rolagens e teclas entram numa fila e vão na ordem. O clique não espera mais a
  próxima página carregar; quem espera é a leitura do Coach (`webpilot_studio_look`).
- **Digitação gravada na ordem:** o campo digitado vira passo antes de um clique, Tab ou Enter que saia dele.

## 0.3.1 — 2026-12-23

- **Tela fluida:** o navegador manda uma imagem a cada mudança da tela, em vez de o painel pedir uma a cada 600 ms.
- **Rolagem sem espera:** rolar não espera mais quase um segundo por passo, e rolagens seguidas viram um passo só.
- **Digitar na tela:** com a tela em foco, o que você digita vai direto para a página. Ao parar de digitar ou apertar
  Enter, o campo vira um passo. Um login digitado à mão vira a chave (`{{secrets.*}}`), e um campo que contém o login não
  é gravado.
- **Outra Janela e Tela Cheia:** o navegador pode abrir numa janela separada, com os passos ao lado, e o painel avisa que
  ele está lá. Quando a moldura do nexStudio não permite abrir janela, o painel usa a Tela Cheia.

## 0.3.0 — 2026-12-23

- **Estúdio ao vivo:** painel próprio na tela da rotina com o navegador em tempo real. Clicar, digitar, escolher e
  rolar sobre a imagem grava passos com seletor estável; o modo Extrair propõe e testa o passo de extração (tabela,
  lista com campos e link, ou texto) e marca a próxima página; Enviar ao Editor leva os passos para a rotina.
- **Coach no estúdio:** ferramentas `webpilot_studio_open`, `_look`, `_act`, `_extract`, `_steps` e `_close` conduzem
  o mesmo navegador que a pessoa vê, para montar a rotina conversando.
- Login nunca fica no passo: campo de senha vira `{{secrets.SITE_PASSWORD}}`, e Gravar Como escolhe usuário, senha
  ou parâmetro.
- Abrir com os passos atuais reproduz a rotina até onde ela para, para continuar dali.
- Console local com o painel Estúdio e um chat de teste com IA (`dev/`).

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
