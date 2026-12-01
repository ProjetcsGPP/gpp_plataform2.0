# Core

Leia as orientações gerais do [backend](../../AGENTS.md) e as
[fronteiras de domínio](../../docs/SHARED/REGRAS/DOMINIOS.md).

- Reservar esta app para mecanismos estruturais: contexto de aplicação,
  composição de autenticação/autorização, middleware e proteção de migrações.
- Não colocar aqui clientes de fontes externas, cálculos, modelos ou workflows
  de Carga/Publicações/Ações. Mecanismos reutilizáveis ordinários pertencem a
  `common`; regra específica permanece na aplicação proprietária.
- Preservar a distinção entre modo monolítico e perfis remotos. A alteração de
  middleware deve conferir todos os consumidores e as rotas públicas isentas.
- Ao alterar a fronteira IAM, ler também [IAM](../../docs/SHARED/REGRAS/IAM.md).
  Saúde/prontidão nunca substituem autorização por operação.
- Os testes de fronteira podem conhecer os domínios para verificá-los; isso
  não permite imports de negócio no código de produção de `core`.

Referências: [inventário E1](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md),
[gates de execução](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md)
e [testes de fronteira](tests/test_fronteiras_dominio.py).
