# Documentação obrigatória

O plugin serve a própria documentação em Markdown, nos caminhos declarados em `docs` do manifesto. O nexStudio mostra
esses documentos ao admin na instalação e ao Coach, que os lê para usar a habilidade direito. O instalador confere cada
um (veja as checagens `docs.*` em [VALIDACAO.md](VALIDACAO.md)).

| Chave | Para quem | O que precisa ter |
|---|---|---|
| `overview` | Admin e usuário | O que a habilidade faz, quando usar, limites (tamanho, tempo, custo). |
| `mcp_manual` | Desenvolvedores e Coach | Toda ferramenta pelo **nome exato**, com alcance, argumentos e resposta; o formato do artefato, da entrada e do resultado. |
| `coach_guide` | Coach | Quando oferecer a habilidade, como montar um artefato (perguntas ao usuário), como reagir a cada erro. |
| `errors` | Todos | Cada código de erro como título (`## CODIGO_DO_ERRO`) com uma linha **`Como corrigir:`**. |
| `changelog` | Admin | Uma entrada por versão (a `version` do manifesto precisa aparecer). |

Cada documento precisa ter conteúdo de verdade (mínimo de 200 caracteres). O SDK serve os arquivos a partir da pasta do
projeto; os caminhos são relativos ao endereço do plugin e não podem sair dele (`..`).

## Exemplo de erro bem documentado

```markdown
## DOCUMENT_UNREADABLE

O documento não pôde ser lido: o arquivo está corrompido ou protegido por senha.

Como corrigir: envie um PDF sem senha e que abra num leitor comum.
```

## Boas práticas

- Escreva para quem não conhece o seu sistema. Exemplos valem mais que descrições.
- Use os nomes que o usuário vê na tela, não os nomes internos do código.
- Mantenha o manual e as ferramentas juntos: ferramenta nova sem documentação reprova a instalação.
- Não cite nomes de tecnologia interna (lista em [TELAS.md](TELAS.md)) nos textos mostrados ao usuário.
