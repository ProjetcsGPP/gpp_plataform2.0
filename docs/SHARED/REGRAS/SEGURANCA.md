# Orientações de segurança para desenvolvimento

**Escopo:** alterações no backend; os contratos compartilhados também orientam
os consumidores. Este documento encaminha para controles existentes, sem
declarar que todos os gates operacionais já foram concluídos.

## Regras de trabalho

- Não versionar nem imprimir senhas, tokens, cookies, arquivos de identidade,
  strings de conexão ou payloads restritos. Logs, exceções, auditoria e eventos
  devem preservar evidência útil sem copiar credenciais ou dados desnecessários.
  Erros do driver de banco podem conter segredos: manter saída redigida.
- Preservar CSRF nas operações inseguras autenticadas por cookie, inclusive
  login e logout seletivo. Validar o cookie completo da aplicação e seu contexto;
  reconhecer apenas o prefixo `gpp_session_` não autentica a requisição.
- Falha ou resposta inválida do autorizador não libera acesso. Consultar o
  contrato [IAM](IAM.md) para distinguir indisponibilidade de negação/revogação.
- Separar respostas públicas, administrativas e prévias. Projeções públicas
  usam allowlist e conteúdo publicado congelado; não expor evidências internas,
  rascunhos ou trilhas de auditoria como alternativa para falha pública.
- Ao alterar conectores ou uploads, consultar os contratos de origem, limites,
  validação de conteúdo, TLS e destinos permitidos. Não remover controles para
  fazer um ensaio passar nem chamar uma API externa real por padrão em testes.
- No piloto de mesmo host, HTTP interno é restrito a loopback. Antes de hosts
  distintos, tratar o canal interno protegido previsto no plano. TLS entre
  cliente e proxy não comprova cifragem das conexões internas.
- Preservar o provedor de segredos configurado e a separação de perfis externos
  HML/PRD. Não introduzir fallback silencioso nem rotação incidental em DEV.
  Sandbox local não comprova armazenamento institucional aprovado.

## Fontes por tipo de alteração

- Sessão, CSRF e contratos humanos: [API Accounts](../../API_CONTRACT.md).
- Fronteiras, classificação e controles de publicação:
  [Plano de segurança](../../PUBLICACOES/SECURITY_PLAN.md),
  [Threat model](../../PUBLICACOES/THREAT_MODEL.md) e
  [Contratos de controles](../../PUBLICACOES/SECURITY_CONTROL_CONTRACTS.md).
- Segredos CargaRH: [contrato e operação](../../PUBLICACOES/CARGA_ORG_LOT_SECRETS.md).
  Operação local do cofre: [guia OpenBao](../../PUBLICACOES/OPENBAO_DEV_GUIDE.md).
- CI e ferramentas: [pipeline de segurança](../../SECURITY_PIPELINE.md),
  conferindo também o [workflow efetivo](../../../.github/workflows/security.yml).

Planejamento de um controle não é evidência de sua implementação. Registrar
lacunas no contrato ou plano correspondente, sem mascará-las nestas instruções.
