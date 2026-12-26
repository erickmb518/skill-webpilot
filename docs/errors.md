# Catálogo de Erros — Web Pilot

Toda falha segue o formato estruturado do nexStudio (`code`, `what`, `why`, `fix`). Quando um passo falha, a mensagem
começa com o número e o nome do passo.

## Erros de execução

## URL_NOT_ALLOWED
O endereço é interno, de rede privada, da própria máquina, tem usuário e senha embutidos ou não é http/https.
Como corrigir: use um endereço público da internet (`https://...`).

## INVALID_PROXY

O campo Proxy da rotina não tem o formato de um proxy: só `http://` e `https://`, com porta entre 1 e 65535 e sem
caminho. A mensagem nunca repete o valor, porque ele pode ter a senha.

Também acontece com Senha do Proxy sem o endereço, ou sem o usuário no endereço.

Como corrigir: no campo Proxy do editor escreva `http://usuario@proxy.suaempresa.com.br:3128` (usuário só se o proxy
pedir) e a senha em Segredos > Senha do Proxy, como você digita; ou apague o campo e a senha para navegar sem proxy.

## PROXY_NOT_ALLOWED

O proxy aponta para um endereço interno (rede local, `localhost`, nuvem interna). O Web Pilot não usa endereços
internos, nem como proxy.

Como corrigir: use o endereço público do proxy da empresa, o mesmo que funcionaria fora da rede interna.

## PROXY_FAILED

A navegação não passou pelo proxy: ele não respondeu, recusou a conexão ou recusou o usuário e a senha (erro 407).
O Web Pilot nunca acessa o site direto quando o proxy falha.

Como corrigir: confira se o proxy está no ar e se o usuário no endereço e a Senha do Proxy estão certos. Para navegar
sem proxy, apague a chave.

## SITE_REFUSED

O site respondeu 401, 403 ou 429 ao navegador do Web Pilot: ele bloqueia acessos automatizados ou vindos da rede
do servidor (proteções como Akamai e Cloudflare fazem isso com endereços de datacenter). No seu navegador a página
pode abrir normalmente. O Web Pilot não contorna esses bloqueios.

Como corrigir: se o site aceita a rede da sua empresa, preencha o campo Proxy da rotina com o proxy da empresa;
senão, peça ao responsável pelo site que libere o acesso automatizado a partir do servidor do plugin.

## SITE_UNREACHABLE
O site não foi encontrado, não respondeu, respondeu com erro (4xx/5xx) ou redirecionou demais.
Como corrigir: confira o endereço no navegador e se o site está no ar; aumente o Tempo Limite se o site for lento.

## CONTENT_TOO_LARGE
A página (acima de 3 MB é cortada, com aviso no histórico), a página de teste `data:` (512 KB) ou o arquivo baixado (20 MB) passou do limite.
Como corrigir: use uma página menor, divida a coleta em páginas ou filtre a exportação no site.

## NOT_A_PAGE
Abrir Página recebeu um arquivo (PDF, planilha, imagem) em vez de uma página.
Como corrigir: para guardar arquivos use Baixar Arquivo a partir do link.

## NO_PAGE_OPEN
Um passo de extração rodou antes de alguma página ser aberta.
Como corrigir: preencha o Endereço Inicial ou ponha um passo Abrir Página antes.

## SELECTOR_NOT_FOUND
O seletor do passo não encontrou nenhum elemento na página aberta (ou o elemento não pôde ser usado a tempo).
Como corrigir: use Inspecionar para ver os seletores, confira o seletor ou acrescente Esperar Elemento antes do passo.

## INVALID_SELECTOR
O seletor não é um seletor CSS válido.
Como corrigir: use um seletor CSS como `div.produto`, `#preco` ou `table.lista`.

## ATTRIBUTE_NOT_FOUND
O elemento existe, mas não tem o atributo pedido em Extrair Atributo.
Como corrigir: confira o nome do atributo com Inspecionar (`href` em links, `src` em imagens, `value` em campos).

## ASSERTION_FAILED
Conferir Página não achou o elemento ou o texto esperado: login recusado, busca sem resultado ou o site mudou.
Como corrigir: abra a página no navegador e confira; ajuste o passo Conferir Página se o site mudou.

## PARAM_REQUIRED
A execução chegou sem o valor de um parâmetro obrigatório.
Como corrigir: informe o parâmetro na entrada da execução, com o mesmo nome declarado na rotina.

## UNKNOWN_VARIABLE
Um passo usa `{{vars.nome}}` antes de algum passo guardar essa variável.
Como corrigir: ponha antes o passo de extração com Guardar Como igual ao nome usado.

## LOGIN_KEYS_REMOVED
A rotina ainda usa `{{secrets.SITE_USER}}` ou `{{secrets.SITE_PASSWORD}}`, que saíram na versão 0.6.0: o login do
site agora vem dos Parâmetros de Entrada.
Como corrigir: crie os parâmetros (ex.: `usuario` e `senha`) e troque o valor do passo por `{{params.usuario}}` ou
`{{params.senha}}`; no Estúdio, preencha o campo de novo escolhendo Gravar Como Parâmetro.

## INVALID_ROUTINE
A rotina não passou na validação (o primeiro problema vem na mensagem) ou não tem passos.
Como corrigir: abra a rotina no editor, corrija os campos apontados e salve de novo.

## RUNS_IN_EXTENSION
A rotina está com Onde Roda em Navegador da Pessoa: ela usa a sessão da pessoa (logins dela) e roda pela extensão
Navegação Auxiliada. O servidor recusa antes de abrir qualquer página.
Como corrigir: rode pela extensão, no navegador da pessoa, ou mude Onde Roda para Servidor se o site abrir sem a
sessão dela.

## EXTENSION_NEEDS_BROWSER
Validação: rotina com Onde Roda em Navegador da Pessoa e motor http.
Como corrigir: escolha o motor Navegador ou mude Onde Roda para Servidor.

## NOT_IN_EXTENSION
Validação: rotina com Onde Roda em Navegador da Pessoa e um passo Resolver Captcha. A parte secreta do captcha fica em
Segredos e só chega ao plugin, nunca à extensão.
Como corrigir: tire o passo e deixe a pessoa digitar o código, ou mude Onde Roda para Servidor.

## STEP_NEEDS_BROWSER
O passo (clicar, preencher, capturar tela...) só funciona com o motor Navegador.
Como corrigir: troque o Motor da rotina para Navegador ou remova o passo.

## UNKNOWN_ACTION
O passo traz uma ação fora do catálogo.
Como corrigir: escolha uma das ações da lista do editor.

## BROWSER_NOT_CONFIGURED
O motor Navegador não está disponível: o servidor de navegador da habilidade não foi configurado nesta instalação.
Como corrigir: use o motor Leve para páginas sem login, ou peça ao administrador para configurar o servidor de navegador.

## BROWSER_UNAVAILABLE
O servidor de navegador não aceitou a conexão ou não respondeu.
Como corrigir: tente de novo em instantes; se persistir, avise o administrador da habilidade.

## TOO_MANY_SITES
A rotina no motor Leve abriu mais de 20 sites diferentes numa execução.
Como corrigir: divida a coleta em rotinas menores, uma por site.

## UNEXPECTED_ERROR
A execução parou com um erro que o plugin não tratou.
Como corrigir: anote o id da execução e avise quem mantém o plugin.

## Erros das ferramentas de apoio

## URL_HAS_PARAMS
Testar Endereço, Inspecionar ou Sugerir Passos recebeu um endereço com `{{params.*}}`.
Como corrigir: informe um endereço de exemplo, com os parâmetros já preenchidos.

## AI_NOT_AVAILABLE
Uma função com IA (Sugerir Passos, conversa, captcha `ia`) rodou sem a IA do nexStudio: o nexStudio ainda não tem a IA
da plataforma, ou o painel do Estúdio é de uma habilidade que não foi instalada do GitHub (só esses painéis a recebem).
Como corrigir: peça ao administrador para atualizar o nexStudio e a habilidade e configurar a IA em Sistema; enquanto
isso, use a função pelo Coach.

## AI_TOKEN_EXPIRED
A autorização de IA da ação (5 minutos) venceu antes de a IA responder.
Como corrigir: repita a ação; cada ação nova traz uma autorização nova.

## AI_NOT_ENABLED
O nexStudio recusou a IA para esta habilidade: ela não está ativa na empresa ou a versão instalada não declara a IA
da plataforma.
Como corrigir: peça ao administrador para ativar e atualizar a habilidade em Habilidades.

## AI_RATE_LIMITED
A ação passou do limite de chamadas de IA (40 por ação).
Como corrigir: repita a ação para ter um limite novo, ou peça algo menor de cada vez.

## AI_TOO_BIG
A conversa enviada à IA passou do tamanho aceito pelo nexStudio.
Como corrigir: comece uma conversa nova ou peça com menos páginas de uma vez.

## AI_REFUSED
A IA recusou o pedido.
Como corrigir: reescreva o objetivo dizendo só o que abrir, preencher e coletar.

## AI_UNAVAILABLE
A IA do nexStudio não respondeu (falha de rede ou do modelo).
Como corrigir: tente de novo em instantes; se continuar, avise o administrador (IA em Sistema).

## CAPTCHA_IA_NOT_AVAILABLE
O passo Resolver Captcha usa o serviço `ia`, mas a IA do nexStudio não veio neste pedido (mesmos casos de
`AI_NOT_AVAILABLE`).
Como corrigir: atualize o nexStudio e a habilidade, ou escolha no passo outro serviço (o da empresa, 2Captcha,
Anti-Captcha ou DeathByCaptcha).

## AI_EMPTY_ANSWER
A IA não devolveu passos aproveitáveis.
Como corrigir: escreva o objetivo com mais detalhes (o que abrir, o que preencher, o que coletar).

## Erros do Estúdio

## CAPTCHA_NOT_CONFIGURED
O passo Resolver Captcha usa um serviço que nem a rotina nem a habilidade configuraram, ou falta a parte secreta
(Segredos > Chave do Captcha) ou o endereço do webhook.
Como corrigir: escolha o serviço no campo Captcha do editor e escreva a parte secreta em Segredos > Chave do Captcha
(por exemplo a chave do 2Captcha), peça a quem hospeda a habilidade para configurá-lo (docs/overview.md, Captcha) ou
escolha IA do nexStudio.

## CAPTCHA_IMAGE_NOT_FOUND
Em Gravar Como Captcha, o Estúdio não achou a imagem do captcha perto do campo (procura uma imagem com "captcha" no
nome ou ao lado do campo, no mesmo formulário).
Como corrigir: no modo Extrair, clique na imagem do captcha para criar o passo Resolver Captcha e depois preencha o
campo com `{{vars.captcha}}`.

## CAPTCHA_FAILED
O serviço de captcha não devolveu o texto: recusou a chave, ficou sem saldo, demorou demais ou a imagem não é um
captcha (o seletor aponta outro elemento).
Como corrigir: confira se o seletor aponta a imagem do captcha e tente de novo; se repetir, confira a chave e o saldo
do serviço.

## CAPTCHA_SERVICE_UNKNOWN
O passo traz um serviço de captcha fora da lista.
Como corrigir: no passo, use `padrao`, `webhook`, `2captcha`, `anticaptcha`, `deathbycaptcha` ou `ia`; na chave
Captcha, comece por um desses nomes (`2captcha:SUACHAVE`).

## PASSWORD_NEEDS_PARAM
Senha digitada no Estúdio só é gravada como parâmetro de entrada, nunca como texto no passo.
Como corrigir: crie um parâmetro (ex.: `senha`) com o exemplo igual à senha e escolha Gravar Como Parâmetro.

## PARAM_WITHOUT_EXAMPLE
O Estúdio ia digitar o exemplo do parâmetro, mas ele está vazio.
Como corrigir: preencha o exemplo do parâmetro na rotina ou digite o valor no campo.

## STUDIO_NOT_OPEN
Nenhum estúdio está aberto para a pessoa (fecha sozinho depois de 10 minutos sem uso).
Como corrigir: abra o estúdio de novo com o endereço inicial.

## STUDIO_BUSY
A instalação já tem o máximo de estúdios abertos ao mesmo tempo.
Como corrigir: tente de novo em alguns minutos; estúdios parados fecham sozinhos.

## STUDIO_NO_PERSON
O pedido não traz empresa e pessoa.
Como corrigir: abra o estúdio pela tela do nexStudio, com login.

## STUDIO_ACTION_FAILED
A página mudou ou fechou durante a ação.
Como corrigir: espere a página carregar e tente de novo; se persistir, reabra o estúdio.

## STEP_NOT_RECORDED
A ação foi feita na página, mas o passo não passou na validação e não foi gravado.
Como corrigir: ajuste o passo à mão no editor ou repita a ação em outro elemento.

## TOO_MANY_STEPS
O estúdio chegou a 100 passos.
Como corrigir: envie os passos ao editor e divida a tarefa em rotinas menores.

## NOTHING_THERE
O clique no painel caiu num ponto sem elemento.
Como corrigir: clique sobre um botão, link, campo ou dado.

## ELEMENT_UNKNOWN
O número do elemento não está na última leitura da tela.
Como corrigir: leia a tela de novo e use um número da lista nova.

## MISSING_TARGET
A ação precisa de um elemento e nenhum veio.
Como corrigir: informe o seletor CSS ou o número do elemento.

## NOT_AN_EXTRACTION
Só passos de extração ou conferência podem ser testados no estúdio.
Como corrigir: use as ações do estúdio para interagir com a página.

## INVALID_STEP
O passo de extração testado tem um problema de validação.
Como corrigir: corrija o campo apontado e teste de novo.

## STEP_INDEX
O número do passo não existe na lista do estúdio.
Como corrigir: liste os passos e use um número da lista (a partir de 0).

## INVALID_REQUEST
O pedido do painel veio incompleto.
Como corrigir: recarregue o painel e tente de novo.

## Problemas da validação (editor)

## MISSING_FIELD
A ação do passo precisa de um campo que está vazio.
Como corrigir: preencha o campo apontado no passo.

## INVALID_FIELD
Um campo está fora do formato (campo de Extrair Lista, páginas, tempo ou estado).
Como corrigir: siga o formato indicado na mensagem (ex.: `nome = seletor @atributo`).

## INVALID_NAME
Nome de parâmetro ou de variável fora do padrão.
Como corrigir: use letras minúsculas, números e `_`, começando por letra.

## DUPLICATE_PARAM
Dois parâmetros com o mesmo nome.
Como corrigir: deixe um nome só por parâmetro.

## UNKNOWN_PARAM
O passo usa `{{params.nome}}` de um parâmetro não declarado.
Como corrigir: declare o parâmetro em Parâmetros ou corrija o nome.

## INVALID_PLACEHOLDER
Um valor entre `{{ }}` não é `params` nem `vars`.
Como corrigir: use `{{params.nome}}` ou `{{vars.nome}}`.

## NO_STEPS
A rotina ainda não tem passos (aviso: o rascunho grava, a publicação espera).
Como corrigir: acrescente ao menos um passo.
