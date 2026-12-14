# Auditoria independente das visões editoriais — V1

**Revisão em 11/12/2026:** recorte HTTP POST/PATCH e inclusões do inicializador
implementados, com migração aditiva `0018` validada em testes e aplicada no
principal sob autorização específica; ver o registro da seção 9.
Não cria endpoint nem muda permissões das manutenções existentes. O desenho
original de 07/12 está preservado nos limites e pendências abaixo. Complementa
PUB-011/PUB-022/PUB-023 e o
[plano de isolamento](../SHARED/BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
A autoria legada e os testes antigos de atomicidade não equivalem a esta trilha.

## 1. Problema e limites

`ConfiguracaoVisaoPublicacao` e `PatriarcaVisaoPublicacao` possuem criador e
última atualização. Remover uma seleção pelo PATCH apaga o vínculo M2M;
essas bases não guardam todas as versões ou o vínculo removido. Uma visão
também pode existir sem qualquer publicação.

`HistoricoPublicacao` pertence à publicação: não deve receber um registro
ligado a uma publicação arbitrária para representar a manutenção de uma
visão global. Tampouco usar IAM, Carga ou uma fila externa como armazenamento
da trilha de Publicações. Log técnico não substitui o registro persistido.

## 2. Registro de domínio implementado

Implementado `EventoAuditoriaVisaoPublicacao`, no schema `publicacoes`,
reutilizando `ModeloAuditavel` para ator lógico e timestamps. Sem FK para
usuário, IAM, publicação, visão ou seleção: a evidência não desaparece nem
depende de consulta ao cadastro atual para identificar o objeto original.

| Campo V1 | Conteúdo |
| --- | --- |
| `id` | Identificador próprio do evento. |
| `configuracao_id` | UUID lógico da visão, sem relação ORM. |
| `acao` | Inclusão ou alteração; inativação/reativação identificadas no delta de `ativa`. Não habilita exclusão física. |
| `versao_anterior`, `versao_nova` | Versões observadas sob o lock; anterior nula na inclusão. |
| `antes`, `depois` | Projeções por allowlist da configuração e seleção, anterior nula na inclusão. |
| `campos_alterados` | Nomes dos campos diferentes, incluindo seleção e ativação. |
| `patriarcas_incluidos`, `patriarcas_removidos` | IDs lógicos/externos dos vínculos alterados, preservados após sua remoção. |
| `origem` | Operação administrativa ou comando de inicialização explicitamente identificado. |
| `correlacao` | Correlação validada pelo mecanismo existente; UUID local se ausente/inválida. |
| Campos de `ModeloAuditavel` | Identidade/nome do ator autorizado e instante real do registro, sem FK. |

Projeção implementada: código, nome, fonte, escopo, perfil, ativa, versão e seleção
ordenada de IDs lógicos/externos. Descrição livre terá apenas tamanho UTF-8 e
SHA-256 (`descricao.bytes_utf8` e `descricao.sha256`), não seu conteúdo. Não copiar request inteiro, cookie, token, exceção,
arquivo de coleta, resultados mensais ou documentos externos para a trilha.
Código/nome são metadados administrativos, não um detector universal de
segredos inseridos indevidamente em texto.

Criada unicidade por `(configuracao_id, versao_nova)` e índice para consulta
cronológica da visão. PATCH aceito continua incrementando versão mesmo sem
diferença funcional; nesse caso registrar o evento com delta funcional vazio,
sem ocultar a manutenção nem inventar mudança de seleção.

## 3. Transação e concorrência

POST/PATCH devem executar configuração, M2M, autoria, evento e composição
da resposta na mesma transação local. No PATCH, obter o estado `antes` após
o lock, aplicar a mutação e obter `depois` antes do commit. Remoções precisam
ser capturadas antes de descartar os vínculos; não reconstruí-las depois.

O encadeamento deve comprovar `evento_2.antes == evento_1.depois` em duas
edições concorrentes, com a projeção e respectivas versões. Falha na seleção,
na gravação do evento ou na representação da resposta desfaz todos os efeitos.
Negativa IAM não produz evento de manutenção bem-sucedida nem identidade
presumida; tentativas negadas permanecem em seu mecanismo de segurança.

O log técnico será emitido após commit, apenas com evento, configuração,
ação, ator, versões e correlação; sem snapshots. Falha do logger não apaga o
evento canônico confirmado. Não introduzir envio ao futuro Monitor nem uma
transação distribuída para tornar a auditoria disponível.

## 4. Escritores identificados

| Escritor atual | Tratamento e alcance |
| --- | --- |
| POST/PATCH `visoes-publicacao/` | Implementado um evento por manutenção aceita, preservando permissão e acervo compartilhado de gestores. Origem HTTP_ADMIN; ator identificado pelo IAM, sem campos novos no payload/DTO. |
| `semear_publicacoes` / inicialização de recursos | Adequado no incremento 22: get_or_create cria somente as ausentes e registra INCLUSAO/INICIALIZACAO na mesma transação do comando. Ator de sistema explícito, sem ID IAM fictício. Existentes preservam todos os campos, timestamps, seleção, autoria e versão; não criar evento retroativo. O comando continua reconciliante para seus recursos IAM legados, não é manutenção editorial nem escritor permitido no perfil isolado. Execução nesta rodada somente em testes. |
| ORM/SQL/admin futuros | Não declarar cobertura implícita por signals. Restringir escritores suportados ao serviço auditado; SQL privilegiado continua fora da proteção ORM. Não foi localizada inscrição atual desses modelos no Django Admin desta app. |

As proteções ORM de Carga são referência de comportamento, não uma classe
de negócio que Publicações pode importar. Se houver abstração realmente
reutilizável, estudar sua extração para `common` em entrega própria com os
consumidores, sem mover módulos incidentalmente para fechar este incremento.

## 5. Imutabilidade, implantação e retenção

- Proteger eventos nas operações ORM suportadas: `save`, `update`, `delete`,
  atualização em lote, upsert e inserção com PK existente. Não anunciar proteção
  contra SQL privilegiado ou alteração física do banco.
- Migração `pub_institucional.0018` aditiva, sem modificar o histórico de migrações nem criar
  relações entre schemas. Aplicação no banco principal exige autorização
  própria; perfis isolados de domínio continuam sem permissão para migrar.
- Código consumidor só pode ser ativado depois da migração correspondente.
  Não manter fallback silencioso que aceite manutenção sem auditoria.
- Não inventar eventos anteriores à implantação. Uma eventual linha de base
  é observação na data real, não reconstrução de mudanças/atores desconhecidos.
- Reversão não deve apagar tabela preenchida. Retorno a binário anterior que
  não registra eventos exige bloqueio operacional das manutenções de visão
  nessa janela, preservando a trilha; não declarar rollback contínuo sem lacuna.
- Prazo institucional, acesso, backup, restauração, grants e expurgo ainda
  dependem do gate de dados/segurança e de definição responsável. Não fixar
  quantidade de anos nem ativar eliminação automática nesta proposta.
- Consulta administrativa poderá reutilizar permissão de auditoria apropriada
  após definir seu contrato. Não expor eventos pela API pública nem criar
  perfil funcional adicional ou endpoint por inferência.

## 6. Critérios de aceite e pendências

1. Inclusão, edição, ativação e seleção removida preservam ator, antes/depois
   e versões; tentativa de forjar autoria no payload não altera o ator IAM.
2. Negativas `401/403/503`, erro de seleção/objeto e exceção Python/SQL não
   gravam manutenção nem evento de sucesso; callbacks de commit são desfeitos.
3. Concorrência real mantém a cadeia de eventos e não mistura snapshots do
   recálculo com versões novas da visão.
4. Todos os caminhos ORM suportados recusam alteração/remoção de evento;
   preservar limitações contra acesso privilegiado.
5. Comando de inicialização não sobrescreve silenciosamente configurações
   mantidas por gestores nem inventa eventos históricos.
6. Gerar/conferir migração, SQL e plano reverso no ensaio autorizado, sem
   aplicar no banco principal; reversão com dados preserva a evidência.
7. Validar que o DTO público e publicações já congeladas não receberam campos
   de auditoria nem dependência de sessão/IAM.

Os recortes HTTP e inicializador não fecham FEC-01/FEC-06: demais escritores,
implantação autorizada e retenção operacional continuam explícitos.
Consulta administrativa de eventos não foi criada; a tabela não é exposta
na API pública nem usada para reconstruir publicações congeladas.

## 7. Validação de 11/12/2026

Primeira rodada dirigida: 62 aprovações e uma falha no teste de logger.
Reproduzido que `on_commit(..., robust=True)` tenta acessar `__qualname__`
ao relatar erro do callback; `functools.partial` não fornece esse atributo.
Substituído por callback nomeado em Publicações e função com captura por valor
na exclusão de usuários do IAM. Isso preserva o evento confirmado mesmo se
o log falhar, sem introduzir fallback que aceite gravação sem auditoria.

Rodada intermediária: 118 aprovações. Na regressão ampliada seguinte, 824
aprovações e duas falhas de asserção: o teste de logger contava também o INFO
da invalidação de cache, emitido pelo mesmo `gpp.security`. Corrigido o teste
para conferir especificamente a emissão da exclusão e cada ID do lote.

Regressão ampliada final: **826 testes aprovados em 104,50 s**, sem skips,
incluindo os **118 dirigidos**: 63 de auditoria/atomicidade/congelamento de
visões e 55 de exclusão lógica IAM. Não somar contagens. Comandos finais:

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/pub_institucional/tests apps/accounts/tests/test_exclusao_usuario.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py apps/core/tests common/tests
```

Destino confirmado: `test_gpp_plataform`, com a trava de serialização da
suíte respeitada. Os testes de fontes externas usam seus substitutos sintéticos;
a concorrência exerce dois escritores HTTP com conexões PostgreSQL reais,
não um aceite de rede externo. Rollback Python/SQL, `401/403/503`, objeto
inexistente, resposta com falha, descrição redigida, no-op, legado, seleção
removida, guardas ORM e ausência da entidade no OpenAPI foram comprovados.

Django `check`, `makemigrations --check --dry-run` e `migrate --check`
aprovados no banco de testes em conexão somente leitura. SQL aditivo/reverso
gerado sem FK e plano reverso até `0017` conferido. A guarda de reversão com
eventos foi testada como função; não houve downgrade DDL ou restauração.
OpenAPI validado sem erros, com os nove avisos já conhecidos de enums.
Flake8 de `apps common` aprovado; Pylint dirigido 10,00/10.

Esta rodada não reexecutou a suíte integral, cobertura global, auditoria de
dependências ou CI remoto. A medição global anterior de 90,14% é histórica,
não cobertura deste incremento. Sem testes funcionais em dados de negócio
do principal. A `accounts.0016` já foi aplicada por autorização própria;
Ao concluir aquele incremento, `pub_institucional.0018` aguardava autorização
distinta. A aplicação posterior autorizada consta na seção 9.

## 8. Inicializador sem sobrescrita — incremento 22, 11/12/2026

O teste anterior à correção reproduziu alteração indevida de nome, descrição,
escopo, ativação e timestamp de uma visão legada. O comando agora cria apenas
os códigos iniciais ausentes e informa as quantidades criadas/preservadas.
Não redefine configuração do gestor, não incrementa versões de existentes e
não inventa uma linha de base para registros anteriores à trilha.

Cada visão efetivamente criada recebe versão 1 e evento com origem
`INICIALIZACAO`, nome `Sistema: semear_publicacoes` e ID de usuário nulo,
também preservados na autoria da configuração. A correlação local é única por
execução da inicialização de visões; a auditoria e o log usam o mecanismo já
implementado, sem novo modelo/migração ou usuário de sistema artificial.
Edição posterior pela API continua exigindo ator IAM identificado e encadeia
seu estado anterior ao evento inicial. A API não pode escolher origem/ator de
sistema pelo payload.

Configuração e evento são atômicos com os recursos do comando legado: falha
Python/SQL na auditoria reverte também as inclusões anteriores e callbacks
da transação. A unicidade do código serializa duas inclusões concorrentes;
somente a vencedora registra o evento. Não foi criada transação entre
serviços nem ampliada a exceção legada de imports IAM do inicializador.

Validações e limites desta entrega constam no
[incremento 22](../SHARED/BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-segundo-incremento--inicializador-de-visões-sem-sobrescrita-11122026).
Regressão proporcional: 837 aprovações, incluindo 75 dirigidos; suíte global
posterior: **3.153 aprovados, dois skips opt-in e cobertura 90,17%**. Não somar
contagens. Vinte avisos de fork multithread mantidos; checks Django/migrações,
OpenAPI, Flake8 e Pylint aprovados, com os limites detalhados naquela evidência.
No incremento 22, a migração `0018` e o próprio comando não foram executados
no principal. A implantação posterior autorizada está registrada abaixo.

## 9. Aplicação autorizada da 0018 — 11/12/2026

Após o responsável autorizar a migração e continuidade, preflight somente
leitura em `config.settings.development` confirmou `gpp_plataform`, PostgreSQL
18.1, histórico consistente e apenas `pub_institucional.0018` pendente.
Django `check`, coerência dos modelos e SQL aditivo foram conferidos antes
da aplicação. Não houve dependência pendente de outra aplicação.

Backup completo custom por cliente PostgreSQL 18 já instalado no Windows,
com loopback confirmado como a mesma instância pelo banco, versão e instante
preciso de início do postmaster:

`var/backups/publicacoes-0018-3fovldr6/gpp_plataform-antes-publicacoes0018.dump`

- **1.339.617 bytes**, arquivo `0600`, diretório próprio `0700`, ignorado no Git.
- SHA-256: `969a592efc75df986487d8206600d80c65618658477e1ef3706644f0bbc484e4`.
- Catálogo validado com `pg_restore --list`; restauração não executada.
- Cópia local restrita, não criptografada; não substitui política institucional,
  retenção nem ensaio de restauração do gate FEC-06.

Aplicado exclusivamente o equivalente a:

```bash
.venv/bin/python manage.py migrate pub_institucional \
  0018_evento_auditoria_visao_publicacao --noinput
```

Trava consultiva do migrador, `lock_timeout=5s` e `statement_timeout=120s`;
guardas dos perfis de domínio preservadas. Plano exato e checksum do backup
reconferidos imediatamente antes da execução transacional.

Pós-aplicação: histórico consistente/plano global vazio, `check` e
`migrate --check` aprovados. Tabela de eventos vazia, sem FKs; índice
cronológico e unicidade por visão/versão confirmados. Contagens e hashes
de conteúdo das **27 tabelas preexistentes de Publicações** preservados.
Nenhuma publicação, visão ou evento de negócio foi criado para ensaio no
principal; o inicializador não foi executado.

Sem restart, ativação de perfis, alteração de credenciais/configuração,
frontend ou publicação Git. A migração pontual não fecha restauração,
rollback DDL, grants, separação de dados nem cutover.
