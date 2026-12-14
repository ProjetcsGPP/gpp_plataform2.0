# IAM — exclusão lógica auditada de usuários

**Revisão:** 11/12/2026. **Estado:** implementado no backend e validado no
banco exclusivo de testes; migração `accounts.0016_exclusao_logica_usuario`
aplicada ao principal em 11/12, após autorização específica. Referências: `PUB-011`,
`PUB-020`, `PUB-022` e [execução do isolamento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).

## Decisão e alcance

Usuários e seus perfis não podem ser removidos fisicamente. A exclusão
preserva a identidade e todos os vínculos existentes, evitando cascatas
provocadas pela remoção da conta. Não há anonimização, reaproveitamento de
username, restauração ou expurgo automático nesta entrega. Desativação simples
por `is_active=False` continua distinta de exclusão lógica.

O modelo de autenticação continua sendo o `auth.User` existente. Os metadados
ficam em `UserProfile` (`tblusuario`):

| Campo | Regra |
| --- | --- |
| `excluido` | Indica a exclusão lógica; padrão `false` |
| `data_exclusao` | Data/hora da primeira exclusão, com timezone |
| `excluido_por_id` | ID lógico do responsável, sem nova FK |
| `excluido_por_nome` | Nome preservado do responsável na exclusão |

A constraint `usuario_exclusao_com_auditoria` exige os três metadados na
exclusão e os mantém vazios quando `excluido=false`. Ela não substitui o
evento de auditoria nem constitui vínculo entre tabelas.

## Escritores suportados e autorização

- Serviço IAM: `excluir_usuario(usuario_id=..., ator=..., origem="SERVICO")`
  ou `excluir_usuarios(usuarios_ids=..., ator=..., origem="SERVICO")`, em
  `apps/accounts/services/exclusao_usuario.py`.
- Admin de Usuários: exclusão individual e ação em lote usam esse serviço,
  com origem `ADMIN_USUARIO`. A confirmação não anuncia cascatas fictícias.
- Admin de Perfis: exclusão física desabilitada; metadados somente leitura.
- API de perfis: os quatro campos são somente leitura; não há novo endpoint
  REST de exclusão nem de restauração. GET/PATCH existentes são preservados.

O serviço exige autor autenticado, ativo e com `auth.delete_user`, validado
novamente no banco. Não amplia o poder dos gestores de aplicação nem substitui
a política global por nomes de roles. Alvos e autor são bloqueados por ID em
ordem estável; lote é uma única transação. ID inexistente interrompe o lote.

Na primeira exclusão, a mesma transação:

1. Preenche estado, data/hora e responsável do perfil.
2. Define `auth.User.is_active=False`.
3. Revoga todas as `AccountsSession` ainda não revogadas, preservando as linhas.
4. Insere `EventoAuditoriaUsuario` com estado anterior/posterior e autoria.
5. Atualiza a versão de autorização; após commit, invalida cache e registra log
   correlacionado. Falha no cache não desfaz nem invalida a exclusão confirmada.

Falha antes do commit reverte estado, sessões e evento. Repetir a operação
para uma conta já excluída conserva a primeira data/autoria e não duplica o
evento. Relações de roles, permissões, atributos e dados de outras apps não
são apagadas ou reescritas por essa manutenção.

## Auditoria persistente

`EventoAuditoriaUsuario` usa a tabela `accounts_evento_auditoria_usuario`,
sem FK ao alvo ou autor. Registra:

- ID lógico do alvo, ação `EXCLUSAO_LOGICA` e origem;
- snapshots mínimos antes/depois: ID, `is_active` e metadados de exclusão;
- ID e nome do autor, timestamps e correlação UUID comum ao lote;
- quantidade de sessões revogadas, sem cookies, chaves de sessão ou tokens.

O log `IAM_USUARIO_EXCLUIDO` contém somente IDs/correlação. O evento no banco,
e não o log textual ou o histórico genérico do Admin, é a evidência canônica
da exclusão. Tentativas negadas/bloqueadas emitem log de segurança, mas não
criam um evento falso de exclusão concluída.

O Admin da auditoria é somente leitura. Instância/queryset recusam edição e
remoção; inserção não pode sobrescrever PK, ignorar conflitos ou fazer upsert.
Essas proteções são de aplicação/ORM: não equivalem a armazenamento WORM,
trigger, grants operacionais ou proteção contra SQL privilegiado.

## Efeito compartilhado e limites

Conta inativa não autentica nem recebe permissão pelo `AuthorizationService.can`.
A `UserPolicy` verifica identidade autenticada/ativa antes dos atalhos de
superusuário/administrador nos cinco métodos públicos de gestão de usuários,
também quando chamados via `AuthorizationService`. Cache de perfil não
substitui essa guarda. Políticas são locais ao ciclo da requisição; decisões
remotas e atividades continuam responsáveis por recarregar a identidade.
As sessões revogadas deixam de atender Portal autenticado, Carga, Publicações
e Ações PNGI. As decisões IAM remotas e revalidações de atividades de
Carga/Publicações negam a conta excluída. A API pública de Publicações segue
independente de identidade e sessão.

A operação não promete matar instantaneamente uma requisição já em voo nem
cancelar uma operação externa aceita pela PRODEST. As atividades continuam
sujeitas aos pontos de revalidação de seus contratos; preservar respostas já
recebidas e auditoria. Não há novo protocolo distribuído de cancelamento.

Signals bloqueiam `delete()` de usuário/perfil, inclusive queryset/cascata
ORM, e recusam reativação normal ou reescrita dos metadados de exclusão.
Chamadas diretas de `QuerySet.update`, `bulk_update`, `_raw_delete`, SQL e
ferramentas privilegiadas podem contornar signals e não são escritores
suportados. A proteção de todos esses caminhos no banco exige gate próprio;
não declarar impossibilidade universal de exclusão ou adulteração.

## Migração e implantação

`accounts.0016` adiciona quatro colunas, constraint e tabela independente.
Não cria nova FK entre domínios nem inventa histórico de exclusões anteriores.
Os testes aplicam a migração somente em `test_gpp_plataform`; a aplicação
autorizada no principal está registrada abaixo.

Antes de usar o novo código no ambiente principal, é necessário autorizar e
aplicar essa migração pelo procedimento operacional existente. A autorização
posterior permitiu aplicá-la, sem alterar `.env`, serviços, segredos ou flags.

A reversão é bloqueada se existirem perfis excluídos **ou** eventos: não
remover o marcador nem apagar evidências para permitir downgrade. Antes de
reverter binário/schema, avaliar compatibilidade e preservar backup. Testar a
função de guarda não comprova restauração ou rollback DDL operacional.

## Evidências desta retomada

Na primeira revalidação de 11/12/2026, **33 testes dirigidos passaram** em
`test_gpp_plataform`:

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/accounts/tests/test_exclusao_usuario.py
```

Cobrem Admin individual/lote por HTTP, serviço, idempotência, retenção,
autoria/tempo, auditoria sem segredos, negações, bloqueio de remoção física,
rollback inclusive em lote, disputa concorrente por duas conexões, sessões e
login das quatro aplicações, IAM remoto, atividades e guarda de reversão.
O teste da guarda não executa downgrade DDL; a concorrência comprovada é local.

Na revisão final, foi reproduzido sem acesso ao banco um desvio nos cinco
métodos de gestão: superusuário inativo recebia `True` antes da checagem de
estado. A sessão HTTP já recusava essa identidade, mas a política podia ser
usada diretamente. A guarda foi corrigida na própria `UserPolicy`, sem novo
autorizador, e foram adicionados 20 casos para superusuário/administrador
excluído com cache aquecido e identidades anônimas/ausentes.

Verificações estáticas executadas nesta retomada:

- Django `check`: sem problemas; `makemigrations --check --dry-run`: sem mudanças.
- `migrate --check`: aprovado em `test_gpp_plataform`, com conexão somente
  leitura e `accounts.0016` confirmada; não confere o banco principal.
- OpenAPI gerado e validado: zero erros e nove avisos de nomes de enums, já
  registrados na v0.2.0. O modo adicional `--fail-on-warn` recusa esses avisos;
  não foi registrado como aprovado nem foram suprimidos warnings.
- Flake8 em `apps common`: aprovado, usando ferramenta em venv temporária,
  sem instalação na `.venv` do projeto.
- Pylint dos arquivos da exclusão: 10,00/10; Pylint de `apps`: 9,98/10,
  aprovado no limite configurado de 7,5, com avisos não bloqueantes.

A suíte integral iniciada na sessão anterior ficou sem resultado recuperável;
não foi contada como aprovação. Nesta retomada, as rodadas terminaram:

| Rodada em `test_gpp_plataform` | Resultado e alcance |
| --- | --- |
| Global, iniciada antes do ajuste final da `UserPolicy` | 3.093 aprovados, dois skips opt-in e 20 avisos de `fork` em processo multithread; 1.275,62 s. Não é, isoladamente, revalidação do ajuste final |
| Complemento após a guarda final | 975 aprovados, sem skips/falhas; 230,02 s. Inclui os 53 testes de exclusão lógica e os consumidores compartilhados |
| Cobertura agregada das duas rodadas | 90,14%, acima dos 80% configurados. A cobertura anterior da `UserPolicy` foi descartada e recolhida novamente no complemento, preservando os módulos inalterados |

Não somar as contagens: há testes repetidos. O complemento cobre as políticas,
autorizador, criação/edição de usuários, permissões e decisões IAM de Accounts,
Ações PNGI, Core/Common e guardas IAM de Carga/Publicações. A suíte global não
foi executada integralmente outra vez após a última guarda; sua fronteira foi
revalidada pelo complemento proporcional, sem alteração posterior de código.

Comandos das duas rodadas, com o diretório de artefatos abreviado para
`$tarefa_cobertura_dir`:

```bash
COVERAGE_FILE="$tarefa_cobertura_dir/.coverage" .venv/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --show-capture=no --maxfail=5 \
  --cov=apps --cov=common --cov-report="json:$tarefa_cobertura_dir/coverage.json" \
  --cov-fail-under=80 --junitxml="$tarefa_cobertura_dir/resultados.xml"

COVERAGE_FILE="$tarefa_cobertura_dir/.coverage" .venv/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --show-capture=no --maxfail=5 \
  --cov=apps --cov=common --cov-append --cov-fail-under=80 \
  --cov-report="json:$tarefa_cobertura_dir/coverage-final.json" \
  --junitxml="$tarefa_cobertura_dir/revalidacao-final.xml" \
  apps/accounts/tests/test_exclusao_usuario.py apps/accounts/tests/policies \
  apps/accounts/tests/test_authorization_service.py \
  apps/accounts/tests/test_authorization_service_coverage.py \
  apps/accounts/tests/test_users.py apps/accounts/tests/test_views_coverage.py \
  apps/accounts/tests/test_permissions_suite.py \
  apps/accounts/tests/test_authz_versioning.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/acoes_pngi/tests apps/core/tests common/tests \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/pub_institucional/tests/test_permissoes_iam.py
```

Entre as rodadas, foi removida somente a medição antiga do arquivo da
`UserPolicy` via `CoverageData.purge_files`, antes de executar o complemento.
Não se reutilizou cobertura desatualizada da política modificada. Para uma
nova validação integral, usar diretório novo e o primeiro comando no código
final; a medição combinada acima descreve esta entrega, não um único run.

Os skips são o ensaio de backup/restauração/reversão em banco descartável e o
proxy alternativo `58445`, ambos com opt-in explícito. Não foram executados
nem dispensados como gates operacionais. Os avisos de `fork` permanecem
explícitos, sem supressão. Não houve nova auditoria de dependências ou CI remoto
nesta retomada; as evidências de release anteriores não são novos checks.

JUnit e cobertura desta execução ficaram em
`/tmp/gpp-exclusao-retomada-4LWUuS` (artefatos locais temporários, não
versionados). Detalhes também no
[vigésimo incremento E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-incremento--exclusão-lógica-auditada-de-usuários-11122026).

## Aplicação autorizada no principal — 11/12/2026

Após a validação, o responsável autorizou a migração e continuidade. Preflight
em `config.settings.development` confirmou `gpp_plataform`, PostgreSQL 18.1,
histórico consistente e somente `accounts.0016` pendente. `check` e
`makemigrations --check --dry-run` aprovados; SQL aditivo conferido.

O `pg_dump` padrão do WSL era 16, incompatível com o servidor 18. Foi usado
o cliente 18.1 já instalado no Windows. A primeira conexão pelo endereço WSL
foi recusada pelo `pg_hba.conf`; não se alterou a regra. O loopback Windows
foi confirmado como a mesma instância pelo instante preciso de início do
postmaster, banco e versão. Backup completo custom gerado em:

`var/backups/accounts-0016-1trlt129/gpp_plataform-antes-accounts0016.dump`

- 1.336.129 bytes; arquivo `0600`, diretório próprio `0700`, ignorado no Git.
- SHA-256: `4aa49d2615cf42b12b9217047f26870e0727e886c42a687373c429b6fc2f2492`.
- Catálogo validado por `pg_restore --list`; restauração não executada.
- Backup local contém dados restritos e não é criptografado. Não substitui
  política institucional, retenção ou ensaio de restauração do gate FEC-06.

Executado o equivalente a:

```bash
.venv/bin/python manage.py migrate accounts 0016_exclusao_logica_usuario --noinput
```

A execução usou trava consultiva de migrador, `lock_timeout=5s` e
`statement_timeout=120s`; guardas dos perfis de domínio permaneceram intactas.
Conferências pós-aplicação somente de leitura:

- Plano global vazio, histórico consistente, Django `check` e `migrate --check`
  aprovados.
- Preservados quatro usuários, três perfis, 327 sessões e sete vínculos de role.
- Constraint de exclusão presente; nova auditoria sem FKs e sem eventos.
- Nenhuma conta foi excluída, revogada ou criada para teste no principal.

Não houve restauração, reversão, ativação de perfil, reinício de serviço,
alteração de credenciais, frontend, commit ou push. A migração pontual não
fecha FEC-06 nem autoriza aplicar futuras migrações de outros incrementos.

### Complemento pós-commit — 11/12/2026

O incremento de auditoria das visões reproduziu um problema no uso de
`functools.partial` como callback robusto: ao relatar uma falha de log, Django
acessa `__qualname__`, que partial não possui. A exclusão de usuários também
usava esse padrão; substituído por função com captura por valor de usuário,
evento e correlação para cada item do lote. Não foi necessária migração nova
de Accounts nem mudança de autorização.

Dois testes adicionais exercitam falha real de INFO após commit e verificam
os IDs de cada exclusão, a auditoria e o estado já confirmado. A suíte dirigida
passou a 55 casos, incluídos nos 826 testes da regressão ampliada desta rodada.
Isso complementa, sem substituir ou somar, as provas anteriores; ver o
[vigésimo primeiro incremento E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-primeiro-incremento--auditoria-http-das-visões-11122026).
