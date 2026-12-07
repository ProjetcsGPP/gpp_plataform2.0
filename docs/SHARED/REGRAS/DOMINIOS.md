# Orientações de fronteiras e propriedade

## Distribuição de responsabilidades

- Aplicações de negócio mantêm seus modelos, regras, cálculos, tarefas e
  contratos. Não importar, consultar ou escrever diretamente em outra app de
  negócio, nem criar relações ORM entre seus schemas ou com IAM/auth.
- `common` é biblioteca compartilhada para mecanismos efetivamente reutilizáveis,
  não um serviço HTTP nem um gateway universal. Pode acessar mecanismos de
  `core` quando necessário; não deve conhecer regras de apps específicas.
- `core` contém mecanismos estruturais da plataforma, não clientes externos ou
  regras de negócio que apenas parecem compartilhados.
- IAM é dono de autorização, não dos cadastros de patriarcas de Carga ou
  Publicações. O eventual compartilhamento desses cadastros segue discussão
  própria; não implementá-lo como consequência do isolamento.
- Quando houver necessidade real de comunicação entre domínios, definir API
  versionada ou evento, propriedade, timeout, idempotência e reconciliação.
  Não compartilhar ORM ou transação entre produtores e consumidores.
- Registros de domínio guardam identidade lógica/snapshot do ator usando as
  bases auditáveis existentes, preservando rastreabilidade sem FK para usuário.
- Exceções legadas documentadas não autorizam novos acoplamentos. Não remover
  caminhos do monólito sem alternativa e verificação dos consumidores.

## Processos, dados e integrações

- Preservar propriedade das URLs, WebSockets e filas por perfil e o Beat único.
  Não descobrir automaticamente tarefas de outra app num worker exclusivo.
- Mudanças de perfis precisam de ensaio de reinício independente, falha fechada,
  API pública e retorno ao artefato/configuração anterior.
- Separar ambiente externo HML/PRD de banco, perfil de execução e maturidade da
  aplicação. Uma escolha de endpoint externo não cria ambiente institucional.
- Na execução do isolamento, banco físico e ativação ficam no gate final.
  `db_table` e ausência de FK nos modelos não comprovam constraints/grants do
  banco. Não migrar pelo processo de domínio que possui bloqueio de migração.
- Manter cálculos canônicos no backend e representações publicadas imutáveis.
  Preservar ausência de informação como tal; não inventar zero ou identificador.

## Referências e controles

- [Plano de execução e gates](../BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
- [Inventário de propriedade](../BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md).
- [Controle de imports e modelos](../../../apps/core/tests/test_fronteiras_dominio.py)
  e [controle de acessos dinâmicos/SQL](../../../apps/core/tests/test_fronteiras_dinamicas.py).
- Para comunicação backend/frontend de Publicações:
  [matriz integrada](../PUBLICACOES_INTEGRATION_MATRIX.md).

Configurações de composição podem conhecer os domínios que montam. Essa
composição não autoriza acesso cruzado a dados. Migrações históricas exigem
análise própria; não reescrever seu histórico para satisfazer um teste estático.
