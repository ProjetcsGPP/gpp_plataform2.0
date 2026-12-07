# Publicações Institucionais

Leia as orientações gerais do [backend](../../AGENTS.md) e o contrato específico
do recurso alterado. O código IAM é `PUB_INSTITUCIONAL`; `PUBLICACOES` é o
contexto documental. Não criar perfis funcionais adicionais por inferência;
o perfil de negócio definido é o gestor, com permissões técnicas granulares.

## Catálogos e coletas

- A coleta do catálogo E-Docs preserva observações, compara registros e gera
  divergências/auditoria. Não altera silenciosamente o patriarca definitivo:
  sua manutenção segue a decisão explícita descrita no contrato administrativo.
- Município é cadastro independente por código/nome IBGE, sem UUID externo
  fictício. A primeira atividade positiva da API pode atualizar sua situação
  automaticamente e produzir auditoria. Não confundir esse fluxo com a
  aprovação de divergências do catálogo de patriarcas.
- Coletas mensais/snapshots são independentes de publicação. Seleção para
  coleta futura não modifica retroativamente fontes ou versões publicadas.
- No E-Flow, preservar os dois perfis de cálculo, a preferência individual e a
  vigência do snapshot. Preferência de tela não escolhe conteúdo editorial.

## Publicação e distribuição

- Calcular no backend e congelar competência, visão, fontes, resultados,
  proveniência, séries e mapas. Não recalcular publicação aprovada na leitura.
- Preservar workflow, concorrência e auditoria, inclusive para `PORTAL_ADMIN`.
  Autoridade administrativa não permite ignorar transições ou imutabilidade.
- Para históricos, seguir a precedência publicada no contrato; ausência não é
  zero. E-Docs é fluxo mensal; E-Flow é estoque, sem soma entre competências.
- Manter API pública separada de routers/serializers administrativos. Não
  usar prévia autenticada como fallback público nem completar mapa congelado
  consultando o cadastro atual. Enviar nomes/códigos e dados canônicos completos.
- A apresentação visual pertence ao frontend. Não alterar cálculos ou snapshot
  para reproduzir um componente sem rever o contrato.

Fontes: [catálogo e API E-Docs](../../docs/PUBLICACOES/EDOCS_ADMIN_API.md),
[coleta mensal](../../docs/PUBLICACOES/EDOCS_MONTHLY_COLLECTION.md),
[E-Flow](../../docs/PUBLICACOES/EFLOW_ADMIN_API.md),
[publicação administrativa](../../docs/PUBLICACOES/PUBLICACOES_ADMIN_API.md),
[distribuição pública](../../docs/PUBLICACOES/PUBLIC_DISTRIBUTION_CONTRACT.md)
e [matriz compartilhada](../../docs/SHARED/PUBLICACOES_INTEGRATION_MATRIX.md).
Para processos separados, consultar o [piloto](../../docs/SHARED/BACKEND_PUBLICACOES_ISOLAMENTO_PILOTO.md)
e o [plano de execução](../../docs/SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
