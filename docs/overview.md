# Web Pilot

A habilidade **Web Pilot** cria, executa e guarda **rotinas** de navegação e coleta de dados em sites. Uma rotina
abre uma página, segue passos (clicar, preencher, esperar, rolar) e coleta textos, atributos, tabelas e listas que se
repetem (com paginação). O resultado é uma tabela de dados, as demais variáveis coletadas e os arquivos da execução.

## Para quem

Equipes que copiam dados de portais todos os dias: consultas de status, tabelas de preço, listas de produtos,
extratos e relatórios para baixar. A rotina é montada uma vez, publicada e executada pela tela, pelo Coach ou por
outros sistemas do nexNation.

## O que a pessoa monta: a Rotina

| Campo | O que é |
|---|---|
| Descrição | O que a rotina faz (o nome é o do item no nexStudio) |
| Motor | **Leve** (`http`): lê páginas sem JavaScript, rápido. **Navegador** (`browser`): abre um navegador de verdade para login, cliques e páginas dinâmicas |
| Endereço Inicial | Página aberta antes do primeiro passo; aceita `{{params.nome}}` |
| Parâmetros | Valores informados a cada execução (CPF, data, termo de busca) |
| Passos | A sequência de ações, em ordem |
| Opções | Tempo limite por passo, tabela principal, tamanho da janela, captura de tela no erro e Carregar Imagens |
| Modelo IA | Modelo de IA da rotina (captcha pela IA e sugestão de passos, no Estúdio e nas execuções): Padrão do nexStudio ou um Gemini da lista |

## Ações dos passos

| Ação | Motor | O que faz |
|---|---|---|
| Abrir Página (`goto`) | ambos | Abre um endereço |
| Clicar (`click`) | Navegador | Clica no elemento |
| Preencher (`fill`) | Navegador | Escreve num campo (login e senha vêm de parâmetros: `{{params.usuario}}`, `{{params.senha}}`) |
| Escolher Opção (`select`) | Navegador | Escolhe uma opção de lista pelo valor ou pelo texto |
| Apertar Tecla (`press`) | Navegador | Enter, Tab, Escape... |
| Esperar Elemento (`wait_for`) | Navegador | Espera o elemento aparecer, sumir ou existir |
| Aguardar (`wait`) | ambos | Espera um tempo fixo |
| Rolar Página (`scroll`) | Navegador | Rola a página (carrega listas infinitas) |
| Extrair Texto (`extract_text`) | ambos | Guarda o texto do elemento (ou de todos, com Todos) |
| Extrair Atributo (`extract_attribute`) | ambos | Guarda `href`, `src`, `value`... (endereços voltam completos) |
| Extrair Tabela (`extract_table`) | ambos | Guarda uma tabela como linhas, com o cabeçalho como colunas |
| Extrair Lista (`extract_list`) | ambos | Guarda um bloco que se repete como linhas; segue a Próxima Página até o limite |
| Capturar Tela (`screenshot`) | Navegador | Grava uma imagem PNG da página |
| Baixar Arquivo (`download`) | ambos | Baixa o arquivo do link (Leve) ou do clique (Navegador), até 20 MB |
| Resolver Captcha (`solve_captcha`) | Navegador | Lê o texto da imagem de captcha e guarda numa variável (veja Captcha) |
| Conferir Página (`assert`) | ambos | Para a rotina se o elemento ou o texto esperado não estiver na página |

Valores aceitam `{{params.nome}}` (entrada, inclusive usuário e senha do site) e `{{vars.nome}}` (o que um passo
anterior guardou). Parâmetro com nome de senha (`senha`, `password`, `token`, `chave`...) aparece como `••••••` no
histórico da execução. A extração usa seletores CSS; no Navegador,
as ações de clique e preenchimento aceitam também seletores como `text=Entrar`.

Um passo marcado como **Opcional** que falha fica registrado como pulado e a rotina segue.

## O que uma execução produz

- **Linhas:** a tabela principal (a variável de Tabela Principal, ou a última Extrair Lista/Tabela), com prévia de até
  200 linhas no resultado.
- **Variáveis:** as demais coisas coletadas.
- **Arquivos:** `<variável>.csv` para cada lista de linhas (separador `;`, abre direto na planilha), `dados.json` com
  tudo, as capturas de tela, os downloads e `erro.png` quando um passo falha no Navegador.
- **Registro dos passos:** situação, tempo e detalhe de cada passo, além da linha do tempo da execução.

## Segurança

- Todo endereço passa por uma conferência antes de cada pedido e de cada redirecionamento: endereços internos, de
  rede privada ou da própria máquina são recusados (`URL_NOT_ALLOWED`). No Navegador, pedidos da página a endereços
  internos são cortados.
- No Navegador a conferência vale para cada requisição da página, inclusive redirecionamentos e WebSockets.
- O login do site (parâmetros com nome de senha) e os Segredos nunca aparecem no histórico, no registro dos passos nem no resultado.
- O texto das páginas é dado coletado, nunca instrução para o Coach ou para a IA.
- A habilidade não guarda nada: rotinas, execuções e arquivos ficam no nexStudio.

## Estúdio ao vivo

O painel **Estúdio**, na tela da rotina, abre a página num navegador ao vivo. A pessoa clica, digita e rola sobre a
imagem da página, e cada ação vira um passo (com o seletor do elemento). No modo **Extrair**, um clique sobre uma
tabela, um item de lista ou um texto propõe o passo de extração com a prévia das linhas; **Marcar Próxima** aponta o
botão de próxima página. **Enviar ao Editor** leva os passos para a rotina, que é gravada como qualquer edição.

- O valor digitado igual ao exemplo de um parâmetro de entrada vira `{{params.nome}}`. Senha só é gravada como
  parâmetro: em **Gravar Como Parâmetro** a pessoa escolhe qual (o estúdio digita o exemplo); senha digitada que não
  é exemplo de nenhum parâmetro não vira passo.
- O Coach conduz o mesmo navegador pela conversa (ferramentas `webpilot_studio_*`): a pessoa vê tudo no painel.
- Um estúdio por pessoa; fecha sozinho depois de 10 minutos sem uso. Precisa do motor Navegador da instalação.

Na tela, a rolagem e o clique aparecem na hora, e a imagem real da página chega logo depois, sempre a mais nova. Com a tela em foco você digita direto na
página. **Outra Janela** abre o navegador numa janela separada, e **Tela Cheia** usa toda a largura do painel.

## Ferramentas de apoio

- **Testar Endereço:** confere se o endereço é permitido, se responde e qual o título.
- **Inspecionar:** lista campos, botões, links, tabelas e blocos que se repetem, com o seletor sugerido de cada um.
- **Sugerir Passos:** propõe os passos a partir do Objetivo, com a IA do nexStudio (no Modelo IA da rotina).

## Desempenho

- **Leve:** uma sessão por execução, com conexão reaproveitada e cookies do site guardados de uma página para a
  outra (buscas e paginações que dependem de sessão funcionam).
- **Navegador:** imagens, vídeos e fontes não são carregados (a coleta fica mais rápida); ligue Carregar Imagens se o
  site depender deles. Rotinas com Capturar Tela carregam tudo sozinhas.
- Na paginação do Navegador, a rotina espera a lista mudar depois de Próxima Página; se não mudar em 15 segundos, a
  paginação termina ali, com aviso no histórico.
- Cada página é analisada uma vez; passos de extração seguidos na mesma página não repetem o trabalho.

## Motor Navegador

O Navegador usa o servidor de navegador da plataforma. Se a instalação ainda não tiver esse servidor configurado, as
rotinas com motor Navegador falham com `BROWSER_NOT_CONFIGURED`; as rotinas com motor Leve funcionam normalmente.

## Captcha

O passo **Resolver Captcha** recebe o seletor da imagem do captcha, lê o texto pelo serviço escolhido e guarda numa
variável; o passo seguinte preenche o campo com `{{vars.captcha}}`. No Estúdio, clique no campo do captcha e use
**Gravar Como Captcha** (escolhido sozinho quando o campo tem "captcha" no nome) e **Preencher**: o Estúdio acha a
imagem ao lado, lê o texto, preenche e grava os dois passos. Também dá para, no modo **Extrair**, clicar na imagem do
captcha para criar só o passo de leitura. Só captcha de texto em imagem: desafios como reCAPTCHA e
hCaptcha não são resolvidos.

Cada passo escolhe o serviço no campo `service`:

| Serviço | Como é configurado |
|---|---|
| `padrao` | O do campo Captcha da rotina (com a parte secreta em Segredos); sem ela, o que a habilidade definiu em `CAPTCHA_SERVICE` ou, sem ele, o primeiro configurado (empresa, 2Captcha, Anti-Captcha, DeathByCaptcha) |
| `webhook` | Serviço da empresa, como o do n8n: `CAPTCHA_WEBHOOK_URL` e `CAPTCHA_WEBHOOK_TOKEN`. Recebe `POST {"imagem_base64": ...}` com `Authorization: Bearer <token>` e devolve `{"texto": ...}` |
| `2captcha` | `TWOCAPTCHA_KEY` |
| `anticaptcha` | `ANTICAPTCHA_KEY` |
| `deathbycaptcha` | `DBC_USERNAME` e `DBC_PASSWORD` |
| `ia` | Nada a configurar: usa a IA do nexStudio, nas execuções, no Estúdio e pelo Coach |

A rotina escolhe o serviço no campo **Captcha** do editor (Da Habilidade, Empresa (Webhook), 2Captcha, Anti-Captcha,
DeathByCaptcha ou IA do nexStudio) e, no webhook, o endereço no campo **Webhook**. A parte secreta nunca fica na
rotina: cada pessoa a escreve em **Segredos > Chave do Captcha** (a chave do 2Captcha ou Anti-Captcha,
`usuario:senha` do DeathByCaptcha ou o token do webhook, opcional). Com o serviço escolhido, `padrao` usa esse serviço,
e um passo que nomeia esse serviço usa a parte secreta da pessoa; endereço de webhook informado na rotina precisa ser
público. Rotinas sem serviço escolhido ainda aceitam em Segredos uma linha completa antiga (`2captcha:CHAVE`). Sem
serviço na rotina, valem os serviços
configurados por quem hospeda a habilidade, em variáveis de ambiente (nunca em arquivo do repositório), para todas as
pessoas. Serviço não configurado ou que falha é erro (`CAPTCHA_NOT_CONFIGURED`,
`CAPTCHA_FAILED`): nenhum outro serviço é tentado no lugar. Para tentar de novo quando o site troca a imagem, marque o
passo de login como opcional e repita o bloco, ou rode a rotina de novo.

No console local, exporte as variáveis antes de subir:

```bash
export CAPTCHA_WEBHOOK_URL=https://wf.exemplo.com/webhook/resolver-captcha CAPTCHA_WEBHOOK_TOKEN=...
bash dev/rodar_local.sh
```

## Proxy da empresa

Alguns sites só aceitam acessos vindos da rede da empresa. Com o campo **Proxy** do editor da rotina
(`options.proxy_url`, por exemplo `http://proxy.empresa.com.br:3128`), a navegação da rotina passa por esse proxy:
execuções e Estúdio, nos dois motores. Sem o campo, nada muda. Se o proxy pede login, ponha o usuário no endereço
(`http://joao.silva@proxy.empresa.com.br:3128`) e a senha em **Segredos > Senha do Proxy** (`WEB_PROXY_PASSWORD`),
como você digita, sem códigos. A senha nunca fica na rotina.

- O proxy precisa ser um endereço público, e usuário e senha nunca aparecem em mensagens, histórico ou resultado.
- Se o proxy falhar, a execução para com o erro `PROXY_FAILED`. O Web Pilot não tenta o acesso direto.
- O navegador abre túnel (`CONNECT`) para todo site, inclusive os `http://`. Proxies corporativos costumam liberar
  túnel só para a porta 443; um site `http://` pode precisar de liberação no proxy.
- Com proxy, o navegador usa as próprias conexões e o cache (sem buscar cada recurso à parte), e até `localhost`
  passa pelo proxy. Os redirecionamentos são decididos pelo proxy.
- Os destinos continuam conferidos, mas pelo proxy quem resolve o nome no fim é ele. O proxy da empresa deve recusar
  destinos internos do lado dele.
- É roteamento por uma rede que a empresa controla, não um jeito de passar por proteções de sites: não há rodízio de
  endereços nem disfarce do navegador.

### Testar pela internet do seu computador (só no ambiente de teste)

`dev/proxy_local.py` é um proxy pequeno para rodar no seu computador (só Python, nada a instalar). Ele escuta só em
`127.0.0.1`, pede senha, recusa destinos internos (a sua rede) e só abre túnel para as portas 443 e 80. O túnel
reverso do `coder ssh` o leva até o espaço de trabalho:

```bash
python3 proxy_local.py
coder ssh dev1 -R 3128:127.0.0.1:3128
```

Endereços internos continuam proibidos como proxy. O operador libera um `host:porta` exato só para teste com a
variável de ambiente `WEBPILOT_DEV_PROXY=127.0.0.1:3128` no processo do plugin. Em produção ela não existe.

### Rodar o console no seu computador

Sem túnel nem proxy, o site vê a sua internet direto e a tela responde na hora. Num Linux com Python 3.10 ou mais
novo:

```bash
bash dev/rodar_local.sh
```

A primeira vez instala tudo em `.venv`, incluindo o navegador; depois é só abrir `http://127.0.0.1:8791`.
