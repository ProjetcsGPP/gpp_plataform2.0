# Carga Org/Lot

Leia as orientações gerais do [backend](../../AGENTS.md),
[domínios](../../docs/SHARED/REGRAS/DOMINIOS.md) e, ao alterar autorização,
[IAM](../../docs/SHARED/REGRAS/IAM.md).

- Esta app mantém o cadastro e workflow de carga, importações, validações,
  envios e acompanhamento PRODEST. Não consultar o catálogo de Publicações
  diretamente; eventual compartilhamento de patriarcas exige contrato próprio.
- Preservar estados canônicos, eventos de integração e auditoria. WebSocket
  notifica; não prova conclusão remota nem substitui a consulta HTTP do envio.
- Patriarcas têm exclusão somente lógica, preservando vínculos e histórico.
  Não recriar um caminho de exclusão física na API, modelo ou exclusão em lote.
- Registrar a resposta externa, inclusive quando uma revogação ocorrer durante
  a chamada. Encerrar o acompanhamento local não cancela uma carga aceita pela
  PRODEST e não autoriza afirmar que ela falhou ou foi desfeita.
- Preservar a reserva durável anterior ao envio: queda/timeout sem resposta
  local não autoriza outro POST. Não remover a proteção de reenvio para fazer
  recuperação de fila funcionar. A revisão do retry interno após `401` é uma
  pendência específica registrada no plano, não autorização para alterá-lo aqui.
- Distinguir perfil externo HML/PRD, provedor de credenciais, banco e perfil do
  processo. Não ativar flags ou modificar o `.env` compartilhado incidentalmente.
- Preservar fila própria, worker exclusivo, Beat único e bloqueio de migração
  do perfil isolado. As futuras tarefas de lotação exigem seu próprio contrato.

Fontes: [piloto de isolamento](../../docs/SHARED/BACKEND_CARGA_ISOLAMENTO_PILOTO.md),
[tarefas e revogação](../../docs/SHARED/BACKEND_CARGA_CELERY_INVENTORY.md),
[segredos CargaRH](../../docs/PUBLICACOES/CARGA_ORG_LOT_SECRETS.md) e
[execução e pendências](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
