# Checkpoint de retomada e preparação da demonstração — 14/12/2026

## Trabalho a preservar

Solicitado congelar o desenvolvimento antes dos testes da apresentação.
A branch de origem é `feat/backend-isolamento-aplicacoes`, anteriormente em
`aa2ea4e`. O checkpoint local `checkpoint/isolamento-2026-12-14` será criado
no commit que inclui este registro, a consulta/pesquisa do journal e os
documentos/PowerPoint gerenciais presentes no worktree. Não é nova release
estável, integração à main, publicação remota ou backup de banco.

As referências anteriores `v0.2.0`, `main` e `stable/v0.1` não devem ser
reescritas. Configurações locais, credenciais, `.env`, banco e caches não
compõem este checkpoint. O journal permanece desativado por padrão.

## Constatação antes da troca de versão

O marco histórico de demonstração é a `v0.2.0` (`a0467d6`), mas o banco
operacional evoluiu depois dele. Conferência SQL **somente leitura** confirmou:

- `accounts.0016_exclusao_logica_usuario` aplicada;
- `pub_institucional.0018_evento_auditoria_visao_publicacao` aplicada;
- `public.tblusuario.excluido` e `excluido_por_nome` são `NOT NULL`, sem
  default no banco.

O modelo `UserProfile` da v0.2.0 não conhece esses campos: inserir perfil
com aquele código pode violar as novas constraints. Além disso, a versão
antiga não contém as proteções posteriores da exclusão lógica auditada.
Isso impede considerar o retorno literal ao código antigo automaticamente
seguro com o banco atual. Não foi feito INSERT de teste no banco operacional,
rollback, exclusão de dados ou troca de branch para provocar a falha.

Recomendação apresentada: testar o marco atual congelado, preservando as
correções e o modo monolítico conhecido, sem ativar os perfis separados.
O responsável escolheu explicitamente a **v0.2.0 histórica, com preparação de
banco compatível separado**. A preparação deve preservar o banco atual e
conferir o estado de migrações do backup antes da restauração. Não autoriza
rollback na origem nem repetição automática de tarefas/integrações copiadas.

Antes deste commit, o recorte de journal/sessão/API pública foi reexecutado
em `test_gpp_plataform`: **182 aprovados em 4,37 s**. Não é teste da candidata
histórica nem substitui o ensaio a realizar no banco separado.

## Material de apresentação preservado

- [Briefing gerencial](GPP_APRESENTACAO_GERENCIAL.md).
- [Prompt de criação](GPP_PROMPT_APRESENTACAO_GERENCIAL.md).
- [Direção NotebookLM](GPP_NOTEBOOKLM_APRESENTACAO_GERENCIAL.md).
- [Roteiro](GPP_ROTEIRO_APRESENTACAO_GERENCIAL.md).
- [PowerPoint](GPP_APRESENTACAO_GERENCIAL.pptx).

Os três últimos artefatos já estavam presentes ao iniciar este congelamento;
foram preservados, não recriados. O PPTX passou na integridade do ZIP,
contém 15 slides, sem macros ou relacionamentos externos detectados. Isso
não equivale a revisão visual ou certificação de todo o conteúdo.

## Como retomar após a apresentação

Conferir sempre o worktree antes de mudar de branch; preservar novos ajustes
da demonstração em commit próprio antes de retornar:

```bash
git status --short --branch
git log -1 --oneline checkpoint/isolamento-2026-12-14
git switch feat/backend-isolamento-aplicacoes
```

A branch de desenvolvimento conterá o commit de congelamento. O checkpoint
é uma segunda referência local para encontrá-lo se a branch avançar. Não é
preciso fazer reset, apagar branches ou usar force push para retomar.

Próximo trabalho técnico planejado: FEC-02 (revalidação global), conciliando
as lacunas restantes de FEC-01; depois compatibilidade, observabilidade mínima
e operação. Dados e ativação continuam por último, conforme o
[plano de execução](BACKEND_APPLICATION_ISOLATION_EXECUTION.md#lista-finita-de-encerramento--03122026-atualizada-em-1412).
O futuro Monitor e a evolução funcional de lotação não entram incidentalmente
na preparação da demonstração.
