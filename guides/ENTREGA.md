# Entrega: do repositório à habilidade ativa

Este guia cobre o caminho depois que o laudo passa na sua máquina: publicar o serviço, instalar no nexStudio, liberar
para as pessoas da empresa, atualizar e tirar de uso.

## 1. Antes de publicar

- `python -m pytest -q` e `python -m nexstudio_skill.validate app:skill` passando (o CI do modelo já roda os dois).
- O manifesto `nexstudio-skill.json` está no repositório. Se o seu `.gitignore` ignora `*.json`, abra uma exceção
  para ele: sem o manifesto a imagem sobe, mas o instalador recusa o endereço.
- `version` do manifesto subiu e o `CHANGELOG.md` tem a entrada dessa versão.
- Nenhum segredo no código, no manifesto ou nos documentos.

## 2. Publicar o serviço

O plugin é um serviço comum (o modelo traz um `Dockerfile`). Ele precisa de:

| Requisito | Por quê |
|---|---|
| Endereço `https` público, ou endereço interno do cluster que o operador acrescente em `SKILLS_ALLOWED_HOSTS` do nexStudio | O nexStudio recusa `http` em endereço público e endereço interno fora da lista |
| `NEXSTUDIO_JWKS_URL` = `<nexStudio>/.well-known/nexstudio-skills-jwks.json` (em produção, `https://estudio.cbrpromotora.com/.well-known/nexstudio-skills-jwks.json`) | Sem ela o serviço não sobe: é assim que ele confere o token de cada chamada |
| Saída de rede até o nexStudio (o endereço chega em `X-Host-Url`) | Eventos, sinal de vida, fim e arquivos da execução vão pela API de hospedagem |
| **Com painel próprio (`custom_panels`):** endereço `https` público | A página do painel é aberta no navegador de quem usa a habilidade, não pelo servidor do nexStudio. Endereço interno do cluster serve para o MCP, mas o painel não carrega |

No ecossistema nexNation, a publicação do serviço segue o caminho do SRE do seu projeto (repositório, imagem, pedido
de publicação). Dúvidas de rede, endereço, certificado ou da lista `SKILLS_ALLOWED_HOSTS` vão ao operador.

## 3. Instalar no nexStudio

Quem instala precisa da permissão **Instalar Habilidades** (`estudio-ia:habilidades.instalar`). Ela vem no modelo de
papel **Gestor**; no login antigo, é o papel `admin` da empresa. Sem ela a pessoa vê só a aba Kit Dev.

Em **Sistema > Habilidades > Instalar**:

1. Informe o endereço base do plugin, sem `/mcp`.
2. O nexStudio lê o manifesto e roda o laudo completo: manifesto, conexão e tokens, MCP, documentação, telas,
   execução e os cenários de aceite como execuções reais. Cada falha traz o detalhe, o como corrigir e o link para a
   seção de [VALIDACAO.md](VALIDACAO.md).
3. A instalação fica **Pendente** até o laudo dar 100 %. Corrigiu o plugin? Use **Validar** de novo sobre a mesma
   instalação.
4. Com 100 %, **Ativar** fixa o contrato instalado (manifesto e ferramentas com esquema e impressão digital) e põe a
   habilidade no menu lateral da empresa, no grupo Habilidades.

Ao ativar, o nexStudio também confere os itens que a empresa já tinha dessa habilidade (de uma instalação anterior)
com o `validate` do plugin; item que não passa impede a ativação, com o motivo.

## 4. Liberar para as pessoas

Depois de ativa, o que cada pessoa da empresa pode fazer depende das permissões dela no nexID:

| Permissão | Libera | Gestor | Usuário |
|---|---|---|---|
| Ver Habilidades (`habilidades.ler`) | Menu da habilidade, itens, histórico, execuções e o Kit Dev | sim | sim |
| Editar Habilidades (`habilidades.editar`) | Criar, alterar e apagar itens em rascunho | sim | sim |
| Publicar Habilidades (`habilidades.publicar`) | Publicar, despublicar e voltar versões | sim | sim |
| Executar Habilidades (`habilidades.executar`) | Testar e executar, cancelar, botões das telas e painel próprio | sim | sim |
| Instalar Habilidades (`habilidades.instalar`) | Instalar, ativar, atualizar, suspender e desativar | sim | não |

O **Coach** também usa a habilidade ativa: lê o seu guia (`docs.coach_guide`), grava rascunhos e, com aprovação de
quem conversa, publica, executa, cancela e chama ferramentas que não são de leitura. Escreva o guia do Coach pensando
nisso ([DOCUMENTACAO.md](DOCUMENTACAO.md)).

## 5. Atualizar uma versão

Publique a nova versão do serviço e use **Atualizar** na instalação. O nexStudio roda o laudo de novo e revalida todos
os itens existentes com o `validate` da versão nova; se algo não passar, a atualização não é aplicada e o contrato
anterior continua valendo.

Mudou o plugin sem usar **Atualizar**? Antes da próxima publicação de item o nexStudio compara o plugin com o contrato
fixado. Manifesto ou ferramenta diferente deixa a instalação **Suspensa**,
com o que mudou e como corrigir; ela volta com **Validar** e **Ativar**.

## 6. Suspender e desativar

- **Suspender** (pede o motivo): a habilidade para de aceitar gravações e execuções; itens, histórico e execuções
  continuam visíveis. Volta com **Validar** e **Ativar**.
- **Desativar** (pede confirmação): tira a habilidade da empresa, preservando itens e histórico para auditoria. Eles
  voltam se o mesmo plugin for instalado de novo.

## 7. Conferir depois de instalar

- A habilidade aparece no menu lateral para quem tem **Ver Habilidades**.
- Criar um item, **Testar** (roda o rascunho), **Publicar** e ver a execução com a linha do tempo.
- Com painel próprio: o painel abre dentro da tela do item. Se ficar em branco, confira o endereço `https` público e
  o CORS do SDK ([TELAS.md](TELAS.md#painel-próprio-custom_panel)).
