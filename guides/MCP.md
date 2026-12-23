# Ferramentas MCP do plugin

Cada plugin tem o seu servidor MCP (Streamable HTTP, sem sessão), no caminho `mcp.path` do manifesto. O nexStudio
chama esse servidor para validar, executar, cancelar e usar as ferramentas do seu domínio, e o Coach do nexStudio
também as usa pelos mesmos caminhos.

## Autenticação de cada chamada

Toda chamada traz:

| Cabeçalho | Conteúdo |
|---|---|
| `Authorization: Bearer <token>` | Token curto (até 5 min) assinado pelo nexStudio com Ed25519: `iss=nexstudio`, `aud=<id da habilidade>`, `purpose=skill_call`, `tenant_id`, `sub` (usuário), `role`. |
| `X-Tenant-Id` | Empresa da chamada; precisa ser igual à do token. |
| `X-Correlation-Id` | Id para cruzar logs do nexStudio e do plugin. |
| `X-Host-Url` | Endereço da API de hospedagem do nexStudio. |
| `X-Host-Token` | Só em `<dominio>_execute`: token da execução para a API de hospedagem. |

As chaves públicas ficam em `<nexStudio>/.well-known/nexstudio-skills-jwks.json`. O SDK confere tudo (assinatura,
destinatário, validade, finalidade e empresa) e responde 401 a qualquer chamada fora disso; configure
`NEXSTUDIO_JWKS_URL`. Dentro de uma ferramenta, `current_call()` devolve empresa, usuário, papel e o id de correlação.
Desde a regra C14 do nexID o token leva a pessoa e não o papel local: `sub` (em `user`) é o id da pessoa no nexID
(`usr_...`; o e-mail para quem ainda entra por senha), `email` e `perms` (as permissões `estudio-ia:habilidades.*` dela).
Decida por `perms`; o `role` segue só por compatibilidade, derivado delas (`admin` com `habilidades.instalar`). Cada
plugin pode virar uma funcionalidade do nexID (`estudio-ia:plugin_<id>`, `scripts/manifesto_plugin.py`): declarada, a
empresa só usa o plugin com ela ligada.

## Regras de toda ferramenta

- Nome `<dominio>_<acao>` em snake_case minúsculo, até 64 caracteres.
- Exatamente um alcance em `_meta["nexstudio/scope"]` (o SDK põe pelo `scope=`):
  - `read`: só lê, sem efeito. O Coach usa sem pedir licença.
  - `draft`: prepara algo sem afetar o que está em produção. O botão da tela chama direto; o Coach pede aprovação.
  - `production`: afeta o mundo real (envia, grava fora, cobra). O nexStudio pede aprovação antes.
- Descrição da ferramenta (docstring) e de cada parâmetro (`Field(description=...)`).
- Esquema de entrada fechado (`additionalProperties: false`; o SDK gera assim).
- Nenhum parâmetro de identidade (`tenant`, `tenant_id`, `company`, `empresa`, `user`, `user_id`, `role`, `papel`...).
- As `instructions` do servidor só citam ferramentas que existem.

## As quatro ferramentas obrigatórias (o SDK implementa)

| Ferramenta | Entrada | Saída | Alcance |
|---|---|---|---|
| `<dominio>_status` | — | `{ok, version, contract_version}` | read |
| `<dominio>_validate` | `{artifact_type, artifact}` | `{valid, errors: [{path, code, message, fix}], warnings: [...]}` (`warnings` a partir do 1.2: o que falta; grava o rascunho, impede publicar) | read |
| `<dominio>_execute` | `{execution_id, artifact_type, artifact, input, run_version}` | `{accepted: true}` em menos de 5 s | production |
| `<dominio>_cancel` | `{execution_id}` | `{cancelling: bool}` | production |

`validate` confere o esquema do tipo e depois as regras que você registrar com `@skill.validator("tipo")`. Ele é
chamado a cada gravação de rascunho e antes de publicar; responda rápido (menos de 10 s).

`status.ok` fica falso enquanto algum tipo de artefato não tiver executor registrado.

## Ferramentas do domínio

```python
@skill.tool(scope="read")
def invoice_preview(
    document_url: Annotated[str, Field(description="Endereço do documento.")],
) -> dict:
    """Mostra os campos que seriam lidos, sem criar execução."""
    ...
```

Toda ferramenta precisa aparecer pelo nome exato no manual do MCP (`docs.mcp_manual`). Prefira poucas ferramentas,
cada uma com um propósito claro; o resultado deve ser um objeto JSON pequeno.

## Eventos de tela

O resultado de uma ferramenta pode trazer `_meta["nexstudio/events"]` com `artifact_saved` ou `screen_navigate`
para a tela do nexStudio recarregar ou navegar. Use só quando a ferramenta mudou algo que a tela mostra. O campo já
faz parte do contrato 1.0; o nexStudio passa a repassá-lo à tela junto com as ferramentas da habilidade no Coach.
