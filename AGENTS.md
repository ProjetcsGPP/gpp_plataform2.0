# Orientações para trabalhar no backend GPP

Este arquivo orienta desenvolvimento e manutenção neste repositório. Os
contratos e ADRs existentes continuam sendo as fontes das regras funcionais.

## Antes de alterar

- Confira branch, worktree e diferenças existentes; preserve o trabalho aberto.
- Leia o `AGENTS.md` de cada aplicação ou componente que será alterado, mesmo
  quando a sessão tiver começado na raiz. Use o índice abaixo para localizá-lo.
- Consulte apenas os assuntos pertinentes na tabela. Uma correção documental
  não exige carregar todos os contratos nem executar a suíte funcional.
- Diferencie decisão aprovada, implementação, evidência histórica e pendência.
  Datas, contagens de testes e cabeçalhos antigos não comprovam o estado atual.
  Confronte o contrato específico com o código e a evidência da entrega; se
  houver conflito material, registre-o e resolva o ponto antes de implementá-lo.

## Orientação de leitura por assunto

| Mudança | Consultar |
| --- | --- |
| Sessão, autorização, capabilities, menus, revogação ou comunicação IAM | [IAM](docs/SHARED/REGRAS/IAM.md) e [Segurança](docs/SHARED/REGRAS/SEGURANCA.md) |
| Modelos, consultas, dependências, integrações ou processos separados | [Domínios](docs/SHARED/REGRAS/DOMINIOS.md) |
| Testes, verificação de API, worker, proxy, migração ou release | [Testes](docs/SHARED/REGRAS/TESTES.md) |
| Contrato que afeta backend/frontend ou várias apps | [Protocolo compartilhado](docs/SHARED/README.md) e o contrato especializado afetado |
| Continuação do isolamento | [Plano de execução e evidências](docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md) |

## Responsabilidades e convenções gerais

- Cada app mantém suas regras e dados. `common` reúne mecanismos reutilizáveis;
  `core` contém mecanismos estruturais. Não criar acesso direto entre domínios.
- Novos nomes de entidades, campos e métodos do projeto devem ser em português.
  Preserve nomes legados, identificadores externos e contratos públicos; não
  renomeie interfaces ou migrações apenas para adequar o idioma.
- Reutilize autenticação, autorização, paginação, auditoria e padrões de API
  existentes. Não substituir mecanismos compartilhados por soluções paralelas.
- O backend calcula indicadores canônicos e valida autorização por ação e
  objeto. A interface apresenta os resultados e as ações autorizadas.
- Mudanças compartilhadas de IAM devem considerar, na mesma entrega, Carga,
  Publicações e Ações PNGI, além do Portal autenticado quando pertinente.
  A API pública de Publicações deve continuar independente de sessão/IAM.
- Registre somente verificações efetivamente executadas, com seu alcance.
  Não transformar teste com mocks ou ensaio descartável em aceite operacional.
- Alterar configuração operacional, executar migração no banco principal,
  provisionar/rotacionar segredos, publicar Git ou ativar um piloto exige que
  essa ação esteja no pedido autorizado; um plano ou exemplo não a autoriza.

## Instruções locais

- [IAM / accounts](apps/accounts/AGENTS.md)
- [Core](apps/core/AGENTS.md)
- [Common](common/AGENTS.md)
- [Carga Org/Lot](apps/carga_org_lot/AGENTS.md)
- [Publicações Institucionais](apps/pub_institucional/AGENTS.md)
- [Ações PNGI](apps/acoes_pngi/AGENTS.md)
- [Portal](apps/portal/AGENTS.md)

As instruções locais detalham este arquivo. Não duplicar contratos completos
nelas: apontar para a fonte e atualizar a referência quando uma decisão mudar.
Pendências e resultados de rodadas pertencem aos planos e registros de
evidência, não a estas regras permanentes. Este trabalho não autoriza alterações
no repositório frontend; suas equipes podem consultar os contratos de `SHARED`.
