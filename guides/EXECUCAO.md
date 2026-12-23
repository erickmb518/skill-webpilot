# Execução

O nexStudio cria toda execução e é dono do estado dela. O plugin recebe o pedido, responde na hora e relata o andamento
pela **API de hospedagem**. Assim toda habilidade tem o mesmo histórico, com os mesmos estados, eventos e erros, e
nenhuma execução pode ser forjada.

## O caminho de uma execução

1. O nexStudio cria a execução (`queued`), fixa a versão do artefato que vai rodar (rascunho ou publicado) e chama
   `<dominio>_execute` com `X-Host-Url` e `X-Host-Token`.
2. O plugin responde `{accepted: true}` em menos de 5 segundos e segue o trabalho em segundo plano.
3. O primeiro sinal de vida (ou o primeiro evento) leva a execução a `running`.
4. O plugin envia eventos e sinais de vida enquanto trabalha.
5. O plugin termina com `finish`: `succeeded` (com `result`), `failed` (com `error`) ou `cancelled`.

O SDK faz os passos 2 a 5. Você escreve só o executor.

## Execução disparada por evento (contrato 1.3)

Um tipo de artefato com `trigger_tool` roda sozinho quando um sistema do ecossistema publica um evento no Hub BDI.

1. Ao publicar, despublicar ou apagar um item desse tipo (e de hora em hora), o nexStudio chama a `trigger_tool` com
   `{artifact_type, artifact}` (o conteúdo **publicado**). O plugin responde `{triggers: [{system, topic}]}`: os
   eventos que iniciam aquele item (`system` como `sre_eventos` o nomeia, por exemplo `chat`).
2. O nexStudio mantém no Hub **uma subscrição por empresa, sistema e tópico** que algum item escuta (vínculo
   `skill_trigger` em `bdi_event_subscriptions`, entregue em `on_skill_event`). Quando ninguém mais escuta, cancela.
   Se um plugin não responde, as subscrições existentes ficam como estão até a próxima rodada.
3. Quando o evento chega, o nexStudio cria uma execução (`trigger = "event"`, conteúdo publicado) para cada item que o
   escuta, com a entrada `{"event": {id, event, occurred_at, data, system}}`, em nome de quem publicou o item. O mesmo
   evento não roda o mesmo item duas vezes (chave no Redis por 7 dias).

A resposta da `trigger_tool` fica guardada enquanto a versão publicada do item e a versão do plugin não mudam.

## Estados

`queued → running → succeeded | failed | cancelled | expired` (e `queued → cancelled | expired | failed`). Estados
finais não mudam mais. O nexStudio encerra como `expired` a execução que passa de `max_duration_seconds` ou fica 3
vezes `heartbeat_seconds` sem sinal de vida.

## O executor

```python
@skill.executor("counter")
async def run_counter(run: Run) -> dict:
    if not run.input.get("text", "").strip():
        raise SkillFailure("EMPTY_TEXT", what="Não há texto para contar.",
                           why="A entrada 'text' veio vazia.", fix="Envie o texto em 'text'.")
    async with run.step("count", "contando palavras"):
        result = count(run.input["text"])
        await run.log(f"{result['total_words']} palavras")
    await run.save_file("contagem.csv", csv_bytes, "text/csv")
    return result
```

| Recurso | O que faz |
|---|---|
| `run.artifact`, `run.input`, `run.run_version` | Conteúdo do artefato na versão fixada, entrada e se é rascunho ou publicado. |
| `run.call` | Empresa, usuário e papel de quem pediu a execução. |
| `async with run.step(nome)` | Evento `step_started` antes e `step_finished` depois (só se a etapa terminar bem). |
| `await run.log(msg, level=, data=)` | Evento `message` na etapa atual. |
| `await run.save_file(nome, bytes, tipo)` | Grava um arquivo da execução e registra `file_created`. |
| `run.add_usage(modelo, entrada, saída, custo)` | Uso de IA, enviado no fim e somado ao custo da plataforma. |
| `await run.sleep(s)`, `run.check_cancelled()` | Esperas e pontos de parada que respeitam o cancelamento. |
| `raise SkillFailure(code, what, why, fix)` | Falha estruturada. O código precisa estar em `docs/errors.md`. |

Qualquer outra exceção vira a falha `UNEXPECTED_ERROR`, com o detalhe no log do plugin.

## Cancelamento

O nexStudio avisa de dois jeitos: chama `<dominio>_cancel` e responde `cancel_requested: true` no sinal de vida (que
chega a qualquer réplica do plugin). O SDK acorda `run.sleep` com `Cancelled` e marca `run.cancelled`; termine o mais
rápido possível. Trabalho longo sem `run.sleep` precisa chamar `run.check_cancelled()` entre as partes.

## Eventos

| Campo | Regra |
|---|---|
| `seq` | Começa em 1, sem pular. Reenviar um `seq` já gravado é ignorado; pular é recusado. |
| `timestamp` | ISO-8601 em UTC. |
| `level` | `info`, `warning` ou `error`. |
| `step` | Etapa (até 64 caracteres). |
| `type` | `step_started`, `step_finished`, `message`, `tool_call`, `file_created` ou `cost`. |
| `message` | Até 2000 caracteres. |
| `data` | Objeto de até 16 KB. Campos com nome de segredo (`password`, `token`, `api_key`...) são mascarados. |

Até 5000 eventos por execução e 100 por envio. O resultado tem até 256 KB e precisa seguir o `result_schema`.
Conteúdo maior vai como arquivo.

## API de hospedagem

Base: `<X-Host-Url>/api/skills/host/v1/executions/{execution_id}`, sempre com `Authorization: Bearer <X-Host-Token>`.

| Rota | Corpo | Resposta |
|---|---|---|
| `POST /events` | `{events: [...]}` | `{accepted, duplicates, last_seq}` |
| `POST /heartbeat` | — | `{status, cancel_requested, host_token}` (token novo perto de vencer) |
| `POST /finish` | `{status, result?, error?, usage?}` | `{status}` |
| `POST /files?filename=&mime_type=` | bytes do arquivo (até 25 MB) | arquivo gravado (`id`, `size_bytes`...) |
| `GET /files/{file_id}` | — | bytes do arquivo |

Toda chamada recusada (fora de ordem, depois do fim, fora do esquema) volta com o motivo e como corrigir, e fica
registrada na execução: o laudo do instalador falha se houver alguma. Os formatos exatos estão em `schemas/`.
