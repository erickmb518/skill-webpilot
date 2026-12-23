# Proposta ao nexStudio: webhook por rotina e Resposta Completa

Situação: proposta, nada mudou no `estudio-ia`. O console local do plugin (`dev/console.py`, `dev/routines.py`) já
faz os dois itens do jeito proposto, para testar a experiência.

## Por que precisa do nexStudio

- O nexStudio cria e governa as execuções (registro, custo, auditoria, chaves pessoais). Hoje ele executa um item de
  habilidade só para uma pessoa logada: tela, Coach ou o token do nexID dela
  (`POST /api/skills/{skill_id}/artifacts/{artifact_id}/executions`). Um sistema externo não tem como disparar uma
  rotina, e o plugin não pode criar a execução por conta própria.
- A tela de resultado do contrato só lê campos de `execution.result.*`. Quando o plugin declara a tela, o detalhe da
  execução deixa de mostrar o JSON inteiro (`SkillExecutionDetailView.vue` usa o `ViewJson` só sem tela).

## 1. Webhook por item publicado

**Para quem usa:** na tela do item, o botão Webhook mostra o endereço e gera a chave (exibida uma vez, com Nova
Chave). Um sistema externo chama:

```http
POST /api/skills/webhooks/{webhook_id}
X-Webhook-Key: <chave>
Content-Type: application/json

{"cpf_servidor": "281.844.708-94"}
```

O nexStudio cria a execução do conteúdo **publicado** (`trigger = "api"`, `run_version = "published"`), com
`input = {"params": [{"name", "value"}]}` montado a partir do corpo. A resposta é `202 {execution_id, status_url}`;
com `?esperar=60`, espera até 60 s e devolve `{status, result, error}`.

**Regras propostas:**

- **Tabela `skill_webhooks`:** `id`, `tenant_id`, `installation_id`, `artifact_id`, `key_hash` (só o hash da chave),
  `created_by` (`sub` da pessoa), `active`, `created_at`, `last_used_at`. Tem RLS como as demais.
- **Item não publicado (Desativar = despublicar):** o webhook responde `409`. Item apagado apaga o webhook. Chave
  errada responde `401`, sem dizer se o webhook existe.
- **Em nome de quem:** a execução roda em nome de quem criou o webhook, com as chaves pessoais dessa pessoa. A
  auditoria registra `actor_type = "integration"` e `on_behalf_of = created_by`. Se a pessoa perder a permissão
  `habilidades.executar` ou a conta for desativada, o webhook para de funcionar.
- **Parâmetros:** os declarados no item (`params[].required`). Faltando algum, a resposta é `422` com o que, por que
  e como corrigir.
- **Proteções:** limite de chamadas por webhook, corpo de até 64 KB e rota declarada em `libs/acesso/rotas.py` como
  `servico` com credencial própria.

**Ponto a decidir com o SRE e o nexID:** a chave do webhook é uma credencial que não é de uma pessoa, e o C14 está
descontinuando esse tipo (`CREDENCIAL_SEM_PESSOA`). A proposta amarra o webhook a uma pessoa (`created_by`) e audita
em nome dela. Se mesmo assim não for aceito, a alternativa é o sistema externo chamar a rota de execução com um
token do nexID de um ator de integração.

## 2. Resposta Completa na tela de resultado

Permitir `source: "execution.result"` (o resultado inteiro) no componente `json` das telas de resultado, ou mostrar
o JSON inteiro abaixo da tela do plugin no detalhe da execução. Seria uma mudança pequena no contrato (1.5) e no
renderizador.

O plugin hoje mostra Valores (`values`), Dados (`rows`) e as Variáveis (`data`). Com a mudança, troca as Variáveis
pela Resposta Completa.

## O que já existe e não muda

- **Lista de rotinas, Editar, Desativar e Excluir:** são a lista de itens do nexStudio, que já sabe abrir o editor,
  publicar, despublicar e apagar.
- **Editor sem código:** o plugin já não mostra passos nem opções (versão 0.5.0). Os passos vêm do Estúdio ou do Coach.
