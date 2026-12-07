# Portal

Leia as orientações gerais do [backend](../../AGENTS.md) e, quando afetados,
os contratos de [IAM](../../docs/SHARED/REGRAS/IAM.md) e
[segurança](../../docs/SHARED/REGRAS/SEGURANCA.md).

- Distinguir o hub autenticado da exposição pública de publicações. A API
  `/api/portal/` pertence à parte autenticada; a API pública versionada de
  Publicações pertence ao pacote público de `pub_institucional`.
- Preservar a vitrine pública independente de cookie/IAM. Não usar prévia
  administrativa, rascunho ou consulta operacional para contornar indisponibilidade.
- Na composição atual, o Portal autenticado consulta modelos de `accounts`.
  Isso não autoriza apps de negócio a fazer o mesmo. Se o Portal virar processo
  separado do IAM, definir DTO/contrato antes de remover a composição existente.
- Aplicações disponíveis, destinos e permissões devem seguir o contrato
  autoritativo do backend (`PUB-016`); não inferir disponibilidade por nome de
  role nem fabricar destino no cliente para preencher lacuna de contrato.
- Páginas futuras de administração IAM e gestão delegada são evolução própria,
  com validação por ação/objeto no serviço proprietário, não nesta instrução.

Fontes: [matriz integrada](../../docs/SHARED/PUBLICACOES_INTEGRATION_MATRIX.md),
[distribuição pública](../../docs/PUBLICACOES/PUBLIC_DISTRIBUTION_CONTRACT.md)
e [fronteiras atuais](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md).
