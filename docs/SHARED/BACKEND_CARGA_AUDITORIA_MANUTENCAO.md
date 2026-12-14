# Carga — auditoria das manutenções auxiliares (V1)

**Estado em 04/12/2026:** implementado no worktree e validado no banco de
testes. Após autorização específica, migrações de Carga `0022` e `0023`
aplicadas e conferidas no banco principal `gpp_plataform`. Sem ativação dos
perfis isolados, push ou merge. O corte para demonstração possui commit local
autorizado e validação consolidada no plano de execução.
Complementa FEC-01/PUB-011/PUB-022 do
[plano de encerramento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md) e as
[provas E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

## Escopo e propriedade

Os oito CRUDs auxiliares de Carga passam a registrar cada manutenção HTTP
bem-sucedida: status de carga, status de progresso, tipo de carga, cargo de
referência, variação, mapeamento por patriarca, carga legada e histórico legado.
São as mesmas 32 operações POST/PUT/PATCH/DELETE, com as permissões existentes.

`EventoAuditoriaManutencao` pertence ao schema `carga_org_lot`. Não tem FK
para objeto, processo, conjunto, patriarca, IAM ou usuário. A exclusão do objeto
não remove o registro. Não é correto vincular a manutenção global de status/
cargos ao processo de um patriarca arbitrário apenas para reutilizar sua tabela.

Reutiliza `ModeloAuditavel`, `AuditActor`, `MutacaoAtomicaMixin`, o logger
`gpp.security` e callbacks após commit. Não cria autenticação, autorização,
transporte ou serviço de auditoria central paralelo.

## Conteúdo do registro

- Recurso e identificador lógico, ação, data e snapshot do ator autorizado.
- `antes` e `depois` por allowlist; um deles é nulo na inclusão/exclusão.
- `campos_alterados`: nomes dos campos cujos valores diferem, sem credenciais.
- Correlação válida recebida em `X-Correlation-ID`; valor ausente/inválido
  recebe UUID local. Não copiar cookie, corpo da requisição ou exceção.
- Ações: `INCLUSAO`, `ALTERACAO`, `EXCLUSAO` e `EXCLUSAO_CASCATA`.

| Recurso | Projeção mínima |
| --- | --- |
| Status/tipo | Identificador, descrição e flag de sucesso quando existente. |
| Cargo de referência | Identificador, nome/chave, descrição, status, origem e flag ativo. |
| Variação | Identificador, descrição/chave, status e ID lógico do cargo; contadores automáticos não são reproduzidos como manutenção manual. |
| Mapeamento | Identificador e IDs lógicos de patriarca, variação e cargo, mais flag ativo. |
| Ocorrência de cargo (importação) | Identificador e IDs lógicos de patriarca, variação e importação; quantidade e localizações (aba/linha), sem dados da pessoa. |
| Carga legada | Identificador e IDs de tipo/status, mais `possui_token`; nunca valor/hash do token. Alteração de credencial registra somente o nome `strtoken` em `campos_alterados`. |
| Histórico legado | Identificador e IDs de carga/status; mensagem livre é substituída por tamanho UTF-8 e SHA-256, não seu texto. |

Descrições estruturais e identidade do ator são dados administrativos, não
conteúdo público. O resumo não é detector universal de segredos arbitrários
colados em campos de descrição. Mensagem livre e credencial têm tratamento
restritivo explícito; nenhuma delas é incluída no log técnico.

## Atomicidade, concorrência e exclusões

Mutação e registro compartilham a transação do CRUD. Falha ao registrar evento
ou compor resposta desfaz ambos. O log `CARGA_MANUTENCAO_AUDITADA` só é emitido
após commit, com IDs, recurso, ação, ator lógico e correlação, sem snapshots.
Falha do logger não apaga o registro canônico já confirmado.

PUT/PATCH/DELETE bloqueiam e recarregam o recurso antes da validação/gravação.
O bloqueio não usa `OF` com nome qualificado por schema e não inclui os joins
anuláveis de `select_related`. Duas edições devem formar uma cadeia coerente
`evento_2.antes == evento_1.depois`, com seus respectivos atores.

Excluir carga legada continua removendo seus detalhes conforme a cascata já
existente. Cada detalhe removido tem evento independente `EXCLUSAO_CASCATA`,
além do evento da carga, e seus IDs de origem permanecem no snapshot. Não
transformar essa cascata em cancelamento de envio PRODEST. A exclusão somente
lógica de Patriarca não foi alterada.

Atualização/exclusão de eventos é recusada nas operações ORM suportadas:
`save`, `update`, `delete`, atualização em lote e upsert/ignore de conflitos.
Instância nova com PK existente força INSERT e não pode sobrescrever a linha.
Isso **não** é proteção contra SQL privilegiado, métodos internos de baixo
nível ou administração física: grants, backup e retenção operacional são E6.

## Implantação e retorno

A migração aditiva `carga_org_lot.0023_evento_auditoria_manutencao` cria a tabela
e seus índices. Precisa ser aplicada pelo processo autorizado de migração
**antes de executar esse código contra o banco operacional**. Os perfis
isolados de domínio continuam proibidos de migrar. Testes em
`test_gpp_plataform` não autorizam aplicação no banco principal.

### Aplicação autorizada em 04/12/2026

A conferência inicial encontrou também a predecessora `0022` pendente. A
execução foi interrompida antes de gravar, e o responsável autorizou
explicitamente **somente `0022` e `0023` de Carga**. O processo confirmou
`current_database() = gpp_plataform`, perfil `config.settings.development`,
bloqueios de migração dos perfis isolados desligados e plano contendo apenas
essas duas migrações, sem reversão. Foi executado `call_command("migrate", ...)`,
equivalente a:

```bash
.venv/bin/python manage.py migrate carga_org_lot 0023_evento_auditoria_manutencao --noinput
```

O comando foi precedido por `check`, com `lock_timeout` de 5 s e
`statement_timeout` de 120 s na conexão. As migrações mantiveram suas
transações padrão. Uma trava consultiva coordenou esta execução, sem constituir
proteção contra outros migradores que não adotem a mesma trava.

Conferências posteriores somente de leitura:

- As duas migrações constam no histórico consistente; plano até `0023` vazio.
- `carga_org_lot.tblpatriarca.excluido_em` existe, anulável, com tipo
  `timestamp with time zone` e índice. Consulta ORM encontrou um patriarca,
  sem exclusão lógica.
- `carga_org_lot.evento_auditoria_manutencao` possui 14 colunas, quatro
  índices (incluindo `ix_carga_auditoria_objeto`), zero FKs e zero eventos.
  Nenhuma manutenção fictícia foi criada para testar o banco principal.
- Django `check` aprovado antes e depois. Nessa conferência, estavam pendentes
  exclusivamente `pub_institucional.0016` e `0017`, fora da autorização de Carga.
  Uma autorização posterior permitiu sua aplicação, registrada no
  [plano de execução](BACKEND_APPLICATION_ISOLATION_EXECUTION.md#aplicação-autorizada--publicações-00160017-04122026).

A primeira checagem posterior procurou a coluna na tabela `patriarca`, em vez
da tabela real `tblpatriarca`, e falhou. A consulta de conferência foi corrigida
e reexecutada em modo somente leitura; as migrações não foram reaplicadas.
Não houve mudança no código funcional, configuração, segredos, serviços ou
frontend. Não foram executados testes funcionais, backup, restauração ou
reversão DDL no banco principal; esta aplicação pontual não encerra FEC-06.

Retorno de binário deve conservar a tabela aditiva. O guard de reversão da
migração impede removê-la se houver eventos; uma tabela vazia pode ser
revertida. Não executar SQL de DROP nem contornar o guard para conseguir
rollback. Preservação/exportação e qualquer remoção excepcional precisam de
procedimento e autorização próprios; não existe expurgo automático.

## Ampliação em 11/12/2026 — aprendizado de cargos

O incremento 24 amplia a trilha existente para `learn_position_resolution`,
chamado pela resolução humana de uma crítica de cargo. Não altera os critérios
de sugestão, confirmação, memorização ou precedência local/global de lotação.

- Inclusão de referência/mapeamento: ação `APRENDIZADO_INCLUSAO`.
- Confirmação da referência, vínculo global da variação e reassociação/reativação
  do mapeamento local: `APRENDIZADO_ALTERACAO`, somente quando a projeção muda.
- Mesma allowlist, identidade autorizada e tabela independente dos CRUDs,
  sem copiar CPF, nome de servidor, justificativa ou payload integral da linha.
- Correlação HTTP é encaminhada ao serviço; ausente/inválida gera um UUID
  local único para os eventos desse aprendizado. Não presume propagação remota.
- A resolução continua em `ResolucaoValidacao`, vinculada ao caso e às linhas.
  Uma decisão sem mudança no catálogo não inventa evento de manutenção, mas
  conserva esse registro de resolução. Criador original não é sobrescrito.
- Referência e variações são recarregadas sob lock; variações seguem ordem de
  PK, sem joins anuláveis. Mapeamento existente também é bloqueado. O serviço
  tem transação própria aninhável: falha de auditoria desfaz aprendizado e,
  no fluxo normal, também a resolução. Logs só saem após commit.

Prova proporcional: **873 testes aprovados**, incluindo **27 novos** cenários
e duas disputas reais entre chamadas do serviço (global e por patriarca), com
espera observada em `pg_stat_activity` e cadeia `segundo.antes == primeiro.depois`.
Não é prova de toda concorrência entre importação, CRUD e resolução HTTP.
Banco exclusivo `test_gpp_plataform`, IAM/transporte externo substituído;
sem chamada PRODEST ou conclusão funcional de lotação. Comando e limites no
[incremento 24](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-quarto-incremento--trilha-do-aprendizado-humano-de-cargos-11122026).
Sem novo modelo/migração, evento retroativo, endpoint, permissão ou flag.

## Ampliação em 11/12/2026 — observação automática de cargos

O incremento 25 cobre o escritor `analyze_imported_positions`: criação de
variação/referência observada, classificação e vínculo efetivo da variação,
inclusão/alteração de ocorrência por importação. Reutiliza a mesma tabela,
com `IMPORTACAO_INCLUSAO`/`IMPORTACAO_ALTERACAO`, distinguindo observação de
aprovação humana. Não confirma um cargo novo apenas porque foi observado.

- Uma variação tem snapshot anterior e final da análise; não são criados
  eventos para cada estado transitório interno da mesma transação.
- Contadores agregados continuam derivados das ocorrências. Cada ocorrência
  preserva quantidade e localizações na trilha, mesmo que seja removida do ORM.
  Não são copiados CPF, nome de servidor, arquivo ou linha integral.
- Projeção inalterada não gera manutenção fictícia: nova importação pode
  acrescentar somente ocorrência, sem repetir eventos de referência/variação.
- Autoria vem dos campos auditáveis validados pelo fluxo de importação;
  correlação do request é encaminhada pelo serializer. Chamada interna sem
  correlação válida recebe UUID local compartilhado pelos eventos da análise.
- Análise é transacional e continua dentro da transação do upload/adição.
  Falha de evento ou de resposta HTTP desfaz efeitos e eventos; logs somente
  após commit. Reanálise não altera o criador original.
- Importação e aprendizado humano bloqueiam variações existentes por PK
  antes das referências; chaves novas da análise seguem ordem estável.
  Isso reduz inversão entre esses escritores, não promete ausência universal
  de deadlock com SQL privilegiado ou todos os CRUDs concorrentes.

A regressão proporcional passou com **963 testes**, incluindo **46 dirigidos**
das duas origens, com 19 cenários
novos de observação e uma disputa real entre confirmação humana e reanálise:
a segunda conexão aguarda `Lock` no PostgreSQL e não rebaixa a confirmação.
Regressão ampliada e verificações finais registradas no
[incremento 25](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-quinto-incremento--auditoria-da-observação-de-cargos-na-importação-11122026).
Sem novo modelo/migração, evento retroativo, rota ou permissão.

## Limites ainda abertos

- Não inventar eventos retroativos a partir de criador/última edição legados.
  A trilha começa na implantação desta versão; não recria o passado.
- Não há endpoint novo, CRUD de eventos, menu, seed IAM ou acesso público.
  Consulta/exibição futura requer contrato e permissão técnica próprios.
- Escritas diretas em ORM/admin/SQL e fluxos fora dos serviços classificados
  não recebem estes eventos por um signal global. Os dois escritores de cargos
  acima estão cobertos no recorte explícito; contadores derivados não viram
  manutenções manuais e não há reconstrução de eventos de importações antigas.
- Históricos preexistentes de processo/conjunto conservam seus vínculos e
  não foram migrados para esta tabela. A independência aqui é dos novos
  registros das 32 manutenções, não de toda a auditoria da plataforma.
- Negativas IAM/CSRF/validação não são falsos eventos de sucesso. Seus logs e
  o contrato de auditoria de tentativas permanecem nos gates existentes.
- Retenção institucional, grants efetivos, consulta/exportação, restauração,
  versões mistas e rollback operacional ainda não estão aprovados. A aplicação
  de `0022`/`0023` não constitui aprovação dos demais gates de dados/ativação.
  Não depende da construção do futuro Monitor.
