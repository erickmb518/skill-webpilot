# Comece aqui: criar uma habilidade para o nexStudio

Uma **habilidade** (skill) é um serviço separado, feito no seu projeto, que o nexStudio instala, valida e governa. O
nexStudio cuida de tudo que é governança: telas de montagem, versões, publicação, aprovação, histórico de execução,
banco de dados e arquivos. O seu serviço só faz duas coisas: **valida** o que o usuário monta e **executa**.

```
 nexStudio                                         Seu plugin (serviço separado)
 ┌─────────────────────────────────┐               ┌─────────────────────────────┐
 │ telas, versões, publicação      │── validate ──▶│ <dominio>_validate           │
 │ execuções, histórico, arquivos  │── execute ───▶│ <dominio>_execute            │
 │ API de hospedagem   ◀───────────│── eventos ────│ (relata o andamento)         │
 │ chave pública (JWKS)◀───────────│── confere ────│ token de cada chamada        │
 └─────────────────────────────────┘               └─────────────────────────────┘
```

## Os passos

1. **Baixe o Kit Dev** em Sistema > Habilidades > Kit Dev (precisa da permissão Ver Habilidades). O zip traz um
   plugin completo (o *Contador Texto*), o SDK `nexstudio_skill`, estes guias e os esquemas JSON do contrato.
2. **Rode o modelo** e veja o laudo passar:
   ```bash
   python -m venv .venv && .venv/bin/pip install -r requirements.txt
   .venv/bin/python -m nexstudio_skill.validate app:skill
   ```
3. **Troque a identidade** no manifesto (`nexstudio-skill.json`): `id`, `name`, `description`, `mcp.domain`,
   `publisher`. Veja [MANIFESTO.md](MANIFESTO.md).
4. **Descreva o que o usuário monta**: os tipos de artefato, com o esquema do artefato, da entrada e do resultado.
5. **Desenhe as telas** (editor, entrada de teste, resultado) como uma árvore de linhas e colunas. Veja
   [TELAS.md](TELAS.md).
6. **Escreva o executor** de cada tipo em `app.py`. Veja [EXECUCAO.md](EXECUCAO.md).
7. **Acrescente as ferramentas do seu domínio** com `@skill.tool(scope=...)`. Veja [MCP.md](MCP.md).
8. **Documente** (visão geral, manual do MCP, guia do Coach, erros, histórico). Veja [DOCUMENTACAO.md](DOCUMENTACAO.md).
9. **Escreva os cenários de aceite** no manifesto: pelo menos um sucesso e uma falha por tipo.
10. **Valide até passar tudo** (o CI do modelo já roda o laudo). Veja [VALIDACAO.md](VALIDACAO.md).
11. **Publique e instale**: o serviço sobe pelo caminho do seu projeto e quem tem a permissão Instalar Habilidades
    (modelo Gestor) instala na empresa. Veja [ENTREGA.md](ENTREGA.md).

## O que o plugin nunca faz

- Guardar estado próprio de negócio: banco e arquivos são do nexStudio ([PERSISTENCIA.md](PERSISTENCIA.md)).
- Receber empresa, usuário ou papel como argumento: isso vem no token assinado de cada chamada.
- Decidir se algo vai para produção: o alcance das ferramentas diz ao nexStudio quando pedir aprovação.
- Mostrar nomes de tecnologia interna para o usuário.

## Idioma

Código, nomes de ferramentas, chaves JSON, códigos de erro e contratos em **inglês**. Textos para pessoas (rótulos,
mensagens, documentação) em **português** (`pt-BR` é obrigatório nos rótulos; outros idiomas são opcionais).

## Onde está cada coisa no SDK

| Você quer | Use |
|---|---|
| Criar o serviço | `Skill("nexstudio-skill.json", instructions=...)` |
| Executar um tipo de artefato | `@skill.executor("tipo")` com `async def run(run: Run) -> dict` |
| Regras além do esquema | `@skill.validator("tipo")` devolvendo `list[ValidationIssue]` |
| Ferramenta do domínio | `@skill.tool(scope="read" / "draft" / "production")` |
| Falhar com erro estruturado | `raise SkillFailure(code, what, why, fix)` |
| Saber quem chamou | `current_call()` (empresa, pessoa do nexID em `user`, `email`, `perms` e o papel antigo) |
| Validar como o instalador | `python -m nexstudio_skill.validate app:skill` |
