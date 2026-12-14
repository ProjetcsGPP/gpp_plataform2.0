# IAM / Accounts

Leia as orientações gerais do [backend](../../AGENTS.md) e, para mudanças de
identidade/autorização, [IAM](../../docs/SHARED/REGRAS/IAM.md) e
[segurança](../../docs/SHARED/REGRAS/SEGURANCA.md).

- Esta app é a autoridade de usuários, sessões, aplicações, roles, capabilities,
  menus e permissões; não absorve cadastros de negócio das outras apps.
- Preservar a materialização central em `services/permission_sync.py`, seus
  gatilhos e a invalidação de autorização. Não criar escrita alternativa em
  permissões efetivas ou popular `auth_user_groups`.
- Toda decisão entre processos deve validar identidade M2M, contexto fixo da
  aplicação, usuário/sessão e ação. Uma resposta malformada não concede acesso.
- Alterações de contrato compartilhado devem verificar Carga, Publicações e
  Ações PNGI na mesma entrega; incluir Portal autenticado quando afetado.
  Verificar negações, indisponibilidade, cookies próprios, escopo e auditoria.
- Rotinas de seed são inicialização/manutenção explícita, não sincronização
  automática de negócio. Não executar provisionamento por efeito de uma consulta.
- Não presumir gestão delegada completa por páginas: distinguir APIs existentes
  da evolução prevista para o Portal e os gestores das aplicações.
- Usuários e perfis não são excluídos fisicamente. Usar o serviço de
  [exclusão lógica auditada](../../docs/SHARED/BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md),
  preservando vínculos, autoria e sessões revogadas; não contornar as guardas
  com operações em lote ou SQL.

Fontes: [arquitetura de permissões](../../docs/PERMISSIONS_ARCHITECTURE.md),
[API Accounts](../../docs/API_CONTRACT.md),
[decisão interna](../../docs/SHARED/BACKEND_IAM_DECISION_CONTRACT_V1.md) e
[execução do isolamento](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
