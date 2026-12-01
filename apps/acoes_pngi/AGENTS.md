# Ações PNGI

Leia as orientações gerais do [backend](../../AGENTS.md),
[domínios](../../docs/SHARED/REGRAS/DOMINIOS.md) e
[IAM](../../docs/SHARED/REGRAS/IAM.md) quando pertinente.

- Preservar modelos, DTOs e regras existentes de ações, vigências, eixos,
  prazos, destaques e anotações. O isolamento não autoriza uma reformulação
  funcional desta aplicação.
- Usar as permissões técnicas e o escopo já definidos. Não aplicar filtro de
  órgão/tenant genericamente: as ações não são recursos de tenant. Verificar
  as políticas aplicáveis e a relação com a ação pai nas rotas aninhadas.
- Em mutações aninhadas, o filho deve pertencer à ação da URL; o payload não
  pode criar ou mover o vínculo para outra ação por atalho.
- Preservar snapshots do autor com identidade validada pelo IAM. Não assumir
  auditoria completa de exclusão: a lacuna de cascatas e eventos transacionais
  está registrada no plano e exige incremento próprio.
- Após timeout ou `502` de mutação, não inferir rollback nem repetir o comando
  automaticamente. A resposta pode ter se perdido após a gravação.
- Mudanças compartilhadas do IAM devem incluir esta app mesmo quando não
  houver evolução funcional própria. Conferir o perfil isolado e suas rotas.

Referências: [documentação da app](../../docs/ACOES_PNGI.md),
[arquitetura de permissões](../../docs/PERMISSIONS_ARCHITECTURE.md) e
[evidências, auditoria e limites do isolamento](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md).

A documentação da app é histórica: sua menção a acesso exclusivamente por
roles antecede a materialização das permissões efetivas. Para autorização,
usar a arquitetura de permissões e o contrato IAM, conferindo as guardas atuais.
