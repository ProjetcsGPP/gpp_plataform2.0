# Orientações de IAM e autorização

## Autoridade e mecanismos

- IAM/`accounts` é responsável por identidade, sessão e política de acesso.
  Reutilizar as guardas e clientes existentes; não criar um autorizador por app.
- No IAM, a materialização das permissões pertence a `permission_sync.py`.
  O runtime consulta permissões efetivas, não recalcula acesso percorrendo
  grupos. Não popular `auth_user_groups` nem gravar permissões por um caminho
  paralelo. Preservar os gatilhos e a invalidação de autorização.
- Capabilities distribuem recursos funcionais; permissões técnicas autorizam
  operações. Menu visível, nome de role ou `acoes_disponiveis` não dispensam a
  validação efetiva no backend, inclusive escopo por objeto quando aplicável.
- Nos perfis remotos, usar o contrato de decisão da própria aplicação, seu
  cookie exato e sua identidade M2M. Probes de saúde não autorizam ações.
  Não usar cookie do Portal ou de outra app como fallback de autenticação.
- Uma mudança compartilhada deve verificar os consumidores de Carga,
  Publicações e Ações PNGI na mesma entrega; incluir Portal autenticado quando
  afetado. A API pública não deve adquirir dependência de IAM.
- A exclusão de usuário é lógica, transacional e auditada pelo serviço IAM;
  mantém vínculos e revoga sessões. Conta inativa não autoriza operações.
  Observar o [contrato de exclusão](../BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md),
  sem transformar desativação simples em exclusão nem criar exclusão física.

## Falhas e atividades em andamento

- Distinguir `401 session_invalid`, `403 permission_denied` e
  `503 servico_iam_indisponivel`. Indisponibilidade não confirma revogação e
  não deve apagar a sessão. CSRF também pode produzir `403`; preservar sua causa.
- Nos WebSockets remotos de Carga/Publicações, os códigos são `4401`, `4403`
  e `4413`, respectivamente. O antigo `1013` foi substituído porque o transporte
  instalado o rejeitou. Falha de handshake pode não expor código ao navegador.
- Revalidar atividades conforme o contrato de cada domínio. Não transportar
  cookies em tarefas Celery. Revogação confirmada encerra a atividade local;
  respostas externas já recebidas continuam sendo registradas.
- Uma resposta perdida em mutação não prova rollback. Não acrescentar retry
  genérico sem idempotência ou reconciliação definida.

## Fontes canônicas

- [Arquitetura de permissões](../../PERMISSIONS_ARCHITECTURE.md) e
  [API Accounts](../../API_CONTRACT.md).
- [Decisão IAM interna](../BACKEND_IAM_DECISION_CONTRACT_V1.md).
- [Falhas HTTP, WebSocket e tarefas para consumidores](../FRONTEND_IAM_INDISPONIBILIDADE.md).
- [Piloto Carga](../BACKEND_CARGA_ISOLAMENTO_PILOTO.md) e
  [piloto Publicações](../BACKEND_PUBLICACOES_ISOLAMENTO_PILOTO.md).

Os pilotos coexistem com o modo legado. Conferir flags e settings do perfil
afetado; estas instruções não ativam serviços nem removem compatibilidade.
