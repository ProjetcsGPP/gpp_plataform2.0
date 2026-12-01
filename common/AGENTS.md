# Common

Leia as orientações gerais do [backend](../AGENTS.md) e as
[fronteiras de domínio](../docs/SHARED/REGRAS/DOMINIOS.md).

- Manter aqui mecanismos que realmente beneficiem outras aplicações:
  transporte genérico, contratos de cliente, cofre, catálogo IBGE, paginação,
  bases auditáveis e tratamento comum de erros, conforme os padrões existentes.
- Não importar modelos, serviços ou regras de apps de negócio. Um novo helper
  deve receber os dados necessários sem descobrir a aplicação chamadora por ORM.
- `common` pode utilizar mecanismos estruturais de `core` quando necessário.
  Não transformar a biblioteca em serviço HTTP nem gateway obrigatório de toda
  comunicação. Preservar as exceções de compatibilidade documentadas sem ampliá-las.
- Um cliente reutilizável não torna pública sua API. A app consumidora continua
  responsável por exposição, sessão, permissão, escopo e auditoria de domínio.
- Alterações de transporte, identidade ou exceções exigem verificar consumidores,
  isolamento de cache, redação de segredos e contrato de indisponibilidade.
  Ler [IAM](../docs/SHARED/REGRAS/IAM.md) quando houver autorização envolvida.

Referências: [inventário E1](../docs/SHARED/BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md),
[prontidão local](../docs/SHARED/BACKEND_APPLICATION_ISOLATION_E2_READINESS.md)
e [contrato de erros dos consumidores](../docs/SHARED/FRONTEND_IAM_INDISPONIBILIDADE.md).
