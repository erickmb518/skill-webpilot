# Dados e arquivos

O plugin **não tem banco nem armazenamento de arquivos próprios para o negócio**. Tudo que precisa durar fica no
nexStudio, que isola cada empresa e guarda o histórico. Isso mantém o plugin simples de operar e impede que um defeito
num plugin alcance dados de outra empresa.

## O que fica onde

| Dado | Onde | Como o plugin usa |
|---|---|---|
| Artefatos (o que o usuário monta) e suas versões | nexStudio | Recebe o conteúdo em `validate` e `execute`. Nunca guarda. |
| Execuções, estados e eventos | nexStudio | Relata pela API de hospedagem. |
| Resultado da execução | nexStudio | Devolve no `finish` (até 256 KB). |
| Arquivos gerados ou lidos na execução | nexStudio (armazenamento por empresa) | `run.save_file` e `run.host.read_file`. |
| Credenciais de serviços que o plugin usa | Variáveis do serviço do plugin | Configuradas na publicação do plugin, nunca no código. |
| Cache temporário | Memória do plugin | Pode sumir a qualquer momento; nada que precise durar. |

## Arquivos

- Até 25 MB por arquivo, enviados pela API de hospedagem durante a execução.
- O nexStudio guarda o arquivo separado por empresa, habilidade e execução, e mostra na tela de resultado
  (`execution.files.<nome>`) e no histórico.
- Um arquivo só pode ser lido pela execução que o gravou.

## Várias réplicas

Como o estado está no nexStudio, o plugin pode rodar com várias réplicas. O cancelamento chega a qualquer uma pelo
sinal de vida. O que existe só na memória de uma réplica (execuções em andamento) é perdido se ela cair; o nexStudio
encerra essas execuções como expiradas.
