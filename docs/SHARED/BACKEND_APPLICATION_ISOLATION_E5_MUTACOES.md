# E5 — mutações, escopo e auditoria (01/12/2026)

## Escopo e referências

Primeiro incremento de efeitos **autorizados**, partindo de Carga e
Publicações. Complementa a matriz de 80 rotas mutáveis × `401/403/503`;
não substitui aquela prova nem declara concluída a auditoria de todos os
endpoints. Segue `PUB-011`/`PUB-023`, o
[plano de execução](BACKEND_APPLICATION_ISOLATION_EXECUTION.md) e o
[contrato administrativo](../PUBLICACOES/PUBLICACOES_ADMIN_API.md).

Não muda autorização funcional, perfil de gestor, topologia, filas, fontes
externas, modelos ou migrações. Não implementa o Monitor. API pública e
snapshots publicados não são reconstruídos por esta mudança.

## Falhas reproduzidas e correções

1. **Carga — inclusão/edição de item:** o item era salvo antes da transação
   interna do workflow. Falha na gravação do histórico podia deixar o item
   persistido sem a correspondente atualização/auditoria do processo.
   `perform_create` e `perform_update` agora incluem item, workflow e histórico
   na mesma transação. A exclusão já possuía transação externa e foi revalidada.
2. **Publicações — criação/edição de visão:** configuração, seleção M2M e
   autoria agora são gravadas na mesma transação. Falha ao vincular patriarca
   desfaz também nome, versão e autoria da configuração.
3. **Autoria de seleção retida:** atualizar a visão sobrescrevia o criador de
   todos os vínculos. Somente vínculos novos recebem o criador atual; vínculos
   retidos preservam inclusive autoria legada ausente, sem atribuição retroativa.
   Sua data de atualização acompanha a configuração; `QuerySet.update` não
   executa `auto_now`, por isso ela é definida explicitamente.
4. **Seleção personalizada vazia:** PATCH com `patriarcas_ids: []` usava a
   seleção anterior para validar e depois a removia. Agora retorna `400`, sem
   gravar; omitir o campo continua preservando os vínculos.

Identidade e nome vêm da decisão IAM, como chaves lógicas, não de campos
fornecidos pelo cliente nem de FK para usuário. Nenhuma nova política de
propriedade individual foi inventada para o acervo compartilhado de gestores.

## Evidência por operação deste incremento

| Operação | Evidência nova | Limite |
| --- | --- | --- |
| Carga `POST itens-organograma/` | Inclusão auditada; autoria IAM prevalece sobre payload; falha após criar histórico desfaz item/processo/importação/histórico. | Não prova todos os cadastros ou concorrência de edição. |
| Carga `PATCH itens-organograma/{id}/` | Snapshot antes/depois; criador preservado; rejeita pai de outra importação e movimentação para outra importação; rollback em falha de auditoria. | PUT usa o mesmo hook, mas não possui novo caso dedicado nesta rodada. |
| Carga `DELETE itens-organograma/{id}/` | Histórico sobrevive à exclusão bem-sucedida; falha após registrar histórico ou após excluir item desfaz dados e evento de sucesso. | Cascatas/subárvores possuem testes funcionais anteriores, não uma nova matriz de falhas por descendente. |
| Publicações `POST visoes-publicacao/` | Configuração/seleção/autoria atômicas; campos de autoria/versão do cliente não são aceitos; seleção personalizada vazia rejeitada. | Não acrescenta histórico append-only da configuração. |
| Publicações `PATCH visoes-publicacao/{id}/` | Preserva criador da configuração e dos vínculos retidos, identifica novos vínculos, incrementa versão; rollback em falha M2M; IDs inexistentes e seleção vazia não alteram objeto. | Não é prova de concorrência entre dois gestores nem de histórico de vínculos removidos. |

Testes novos:
[Carga](../../apps/carga_org_lot/tests/test_atomicidade_organograma.py) e
[Publicações](../../apps/pub_institucional/tests/test_atomicidade_visoes.py).
Usam handlers, serializers e PostgreSQL reais com decisão IAM **simulada**;
não são novo ensaio de transporte HTTP/proxy ou IAM indisponível.

## Infraestrutura de teste corrigida

A execução ampliada revelou resíduos entre testes transacionais: a
introspecção padrão do Django considera o `search_path`, enquanto as tabelas
de domínio usam schemas explícitos. `TRUNCATE ... CASCADE` das tabelas visíveis
não alcançava Publicações sem relações com `public`, justamente após a remoção
dos acoplamentos. Dados de ensaios anteriores afetavam listagens/comparações.

O backend **exclusivo de testes** agora inclui no `flush` somente tabelas
existentes de modelos instalados, gerenciados e não proxy, com schema explícito,
quando o banco tem prefixo `test_`. Não altera engine/configuração operacional
nem cria dependência entre schemas. A guarda e a limpeza real estão em
[três regressões](../../apps/core/tests/test_limpeza_banco_teste.py).
O ensaio real exige exatamente `test_gpp_plataform`; seus dados são descartáveis.

Antes da correção, a suíte ampliada terminou com **10 falhas e 524 aprovações**,
todas as dez relacionadas aos resíduos do catálogo. Após a correção, a rodada
direcionada de atomicidade/limpeza passou com **18 testes**.

## Validação executada

- Regressão ampliada: **537 aprovados**, com um aviso Python 3.12 de `fork`
  em processo multithread no ensaio de revogação E-Docs já existente; sem
  travamento observado. Não é garantia de segurança desse executor.
- Após o ajuste final da data de auditoria dos vínculos retidos: **66 aprovados**
  nas regressões de atomicidade/limpeza e nos controles de fronteiras estáticas
  e dinâmicas. Há sobreposição com a regressão ampliada; não somar os totais.
- `manage.py check`: sem problemas; `git diff --check` e Flake8 dos sete
  arquivos Python alterados neste incremento: aprovados.
- Pylint: **9,98/10**, aprovado pelo limiar configurado de 7,5. Permanecem
  `C0302` no serializer extenso e dois `W0223` de métodos herdados do backend
  Django; não foram suprimidos nem provocaram mudança arquitetural incidental.
- OpenAPI `spectacular --validate`: **zero erros**, nove avisos de nomes de
  enums. Artefato gerado somente em `/tmp`, com conexão conferida explicitamente
  como `test_gpp_plataform`. A padronização dos nomes desses enums fica pendente.
- Links locais dos seis documentos atualizados nesta rodada: **51 verificados**,
  nenhum quebrado. Não houve CI remoto nem suíte completa do repositório.

Regressão ampliada:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests apps/pub_institucional/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_limpeza_banco_teste.py --reuse-db --tb=line
```

Revalidação final direcionada:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/core/tests/test_limpeza_banco_teste.py \
  apps/carga_org_lot/tests/test_atomicidade_organograma.py \
  apps/pub_institucional/tests/test_atomicidade_visoes.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py --reuse-db --tb=line
```

## Segundo incremento — coletas E-Docs e importação E-Flow (01/12/2026)

A revisão avançou para solicitação/reencaminhamento mensal, conclusão E-Docs,
upload E-Flow e reconciliação de perfis. Não mudou contratos IAM compartilhados,
permissões, nomes de tarefas, respostas públicas, modelos ou migrações.

### Falhas adicionais reproduzidas

- O início da importação E-Flow podia persistir o arquivo sem concluir o evento
  inicial. Agora ambos pertencem à mesma transação.
- Depois de falhar na conclusão, o rollback desfez SQL, mas os totais já
  calculados permaneciam no objeto Python. A gravação de erro reaproveitava
  esses atributos e podia salvar uma coleta `FALHOU` com totais/gráficos de
  linhas inexistentes. Agora o estado é recarregado com bloqueio antes de
  persistir a falha, e o serviço retorna esse objeto canônico.
- A gravação de `FALHOU` não era atômica com seu evento. Agora falha na auditoria
  desfaz essa transição; um início confirmado continua disponível para diagnóstico,
  sem falsa afirmação de que uma conclusão foi auditada.
- O reconciliador chamado por `gerar_resultados_eflow` não tinha transação
  própria: fora da importação, podia criar perfis sem a auditoria correspondente.
  Agora perfis novos e evento são atômicos, sem reescrever os já existentes.

### Matriz adicional de evidências

| Operação | Comprovado nesta rodada | Limite |
| --- | --- | --- |
| `POST coletas-mensais-edocs/` | `202`, ator IAM prevalece sobre payload, seleção/revisão congeladas, auditoria e envio só após commit; falha na auditoria desfaz competência/coleta e não envia; parâmetros inválidos não gravam. | Broker substituído no teste de callback; não é nova prova de entrega real. |
| `POST coletas-mensais-edocs/{id}/reencaminhar/` | Mesmo UUID/revisão/criador, novo ator auditado; rollback em falha de auditoria; `409` em `EXECUTANDO/SUCESSO/ERRO`; `404` para UUID ausente. | Não inventa isolamento por proprietário para acervo compartilhado de gestores. |
| Conclusão E-Docs no serviço | Falha após criar evento `SUCESSO` desfaz resultados, implantação e atualização municipal; preserva cinco fontes brutas e registra erro, sem evento falso de sucesso. | Cliente E-Docs simulado; não é ensaio novo de worker, IAM em voo ou API oficial. |
| `POST coletas-eflow/` | Upload multipart, CSV/SHA-256, ator IAM, linhas e dois perfis; `400` antes do snapshot e `201/FALHOU` após conteúdo reprovado; falhas inicial, de cálculo e terminal auditadas atomicamente. | Importação síncrona; sem concorrência ou queda de processo real nesta rodada. |
| Persistência E-Flow diante de erro SQL | Erro real `SELECT 1 / 0` na transação de conclusão não deixa totais/linhas/perfis e permite registrar erro em transação saudável. | PostgreSQL exclusivo de testes; não simula queda da conexão nem indisponibilidade contínua do servidor. |
| Reconciliação de perfis E-Flow | Falha de auditoria não deixa perfis novos; resultados existentes permanecem com os mesmos IDs, sem novo evento em repetição idempotente. | Serviço real usado pelo comando; nenhum comando foi executado sobre dados operacionais. |

Fonte: [regressões de coletas](../../apps/pub_institucional/tests/test_atomicidade_coletas.py).
As três primeiras falhas E-Flow apareceram como **3 falhas/10 aprovações** na
primeira rodada. Ampliando os casos, a lacuna do reconciliador apareceu como
**1 falha/19 aprovações** antes de sua correção. São evidências de reprodução,
não resultados finais aprovados nem contagens para somar.

### Limites preservados

Se a própria auditoria/armazenamento continuar falhando, a importação pode
retornar erro de servidor e preservar um início `EM_PROCESSAMENTO`, não uma
conclusão artificial. Falta definir reconciliação operacional desse caso;
não foi criado retry automático, novo estado, rota de recuperação ou migração.
Os testes não comprovam recuperação de uma queda real durante a importação.

Falha no envio Celery **após** commit continua sendo uma fronteira distinta:
os testes de callbacks provam ordenação/rollback anterior ao commit, não uma
transação distribuída nem a resposta HTTP na queda real do broker. O protocolo
persistente/Beat e seus ensaios anteriores não foram substituídos.

### Validação da segunda rodada

- **21 novos casos**, incluídos na regressão ampliada: **558 aprovados**, sem
  falhas ou skips. Essa execução não emitiu o aviso de `fork` da rodada anterior;
  o executor de revogação não foi alterado nem sua ressalva foi removida.
- Comando da regressão: o mesmo da primeira rodada, abrangendo todas as suítes
  de Carga/Publicações, a matriz das mutações IAM e a limpeza do banco de teste.
  A descoberta automática inclui `test_atomicidade_coletas.py`.
- Flake8 e Pylint **10/10** nos dois Python desta rodada
  (`services/eflow.py` e `test_atomicidade_coletas.py`); `manage.py check`
  sem problemas e `git diff --check` aprovado. Isso não é uma nova nota de
  lint de todos os arquivos pendentes das entregas anteriores.
- OpenAPI `spectacular --validate`: **zero erros**, nove avisos de nomes de
  enums, como na rodada anterior. Destino conferido `test_gpp_plataform`;
  artefato somente em `/tmp`. Padronização dos enums continua pendente.
- **55 links locais** dos sete documentos desta rodada verificados, nenhum
  quebrado. Sem CI remoto, suíte completa do repositório, worker/broker real,
  APIs externas, banco operacional ou frontend nesta execução.

## Terceiro incremento — catálogo e inclusão em lote (01/12/2026)

A tarefa interrompida foi retomada antes de qualquer mudança adicional. O
worktree anterior foi preservado. A revisão de catálogo reproduziu quatro
falhas de teste (**4 falhas/21 aprovações**), correspondentes a início sem
auditoria atômica, contagens/hash reaproveitados após rollback (com exceção
sintética e erro SQL real) e transição de falha sem evento atômico. As três
fronteiras transacionais foram corrigidas, recarregando o estado antes de
registrar erro. A chamada externa continua fora da transação de início.

As decisões individuais `ADICIONAR`, `ATUALIZAR`, `DESATIVAR` e `MANTER`
foram verificadas pelo handler com identidade IAM simulada. A auditoria guarda
ator e comentário/justificativa; falhas desfazem cadastro, versão, decisão e
evento. Conflitos de decisão repetida, versão alterada e comparação mais recente
não sobrescrevem o cadastro. Três rotas manuais de patriarca também tiveram
sucesso/rollback auditados, inclusive criação municipal pela compatibilidade.

Por solicitação do responsável, foi implementada a ação administrativa
`POST coletas/{uuid}/incluir-novos/`, com a mesma permissão técnica da revisão
individual. O [contrato](../PUBLICACOES/EDOCS_ADMIN_API.md) define campos,
resposta e erros. A inclusão:

- é explícita e limitada a `NOVO/PENDENTE` da coleta concluída escolhida;
- preserva campos remotos obrigatórios e o comentário em cada decisão/evento;
- não aplica alterações/ausências nem desfaz `MANTER` anterior;
- é atômica para o lote inteiro, reutilizando as validações individuais;
- não consulta E-Docs novamente, cria IDs fictícios, atribui código IBGE ou
  obriga todos os novos patriarcas a participar das demais coletas;
- emite log resumido e avisos somente após commit, sem conteúdo da justificativa
  no log. Não há novo modelo, migração, perfil IAM ou integração entre apps.

Evidência direcionada: **283 aprovados**, sendo **25 casos de catálogo**,
**15 de inclusão em lote** e a matriz dinâmica ampliada para **81 rotas × 3
resultados IAM = 243 combinações**. Os números anteriores (80/240) são a linha
de base histórica, não a contagem atual. Os testes de lote incluem falha no
segundo item e obsolescência, provando rollback de itens anteriores e descarte
dos callbacks; também `400`, `404`, `409`, `401`, `403`, `503`, seleção opcional
e log posterior ao commit.

Fontes: [catálogo](../../apps/pub_institucional/tests/test_atomicidade_catalogo.py)
e [lote](../../apps/pub_institucional/tests/test_inclusao_lote_patriarcas.py).
IAM/E-Docs são simulados, PostgreSQL é `test_gpp_plataform`; não é novo ensaio
de proxy, worker ou revogação concorrente em processo real. Continuidade de
falha no armazenamento pode preservar início `EM_EXECUCAO`; reconciliação
operacional segue pendente. Nenhum lote foi aplicado no banco operacional.

### Validação final da terceira rodada

- **605 testes aprovados**, sem falhas/skips, na mesma regressão ampliada de
  Carga/Publicações, mutações IAM e limpeza. Inclui **25 novos casos de catálogo**
  e **19 de lote**, sendo três de cookie incorreto e um do contrato OpenAPI.
  Os totais históricos das rodadas não devem ser somados.
- A primeira execução ampliada teve **600 aprovações/1 falha**: a asserção
  antiga do mapa de permissões enumerava somente as ações anteriores. Foi
  atualizada para exigir `incluir_novos: revisar_patriarcas_edocs`, sem relaxar
  a autorização. Depois disso e dos quatro casos adicionais, a regressão
  completa do escopo passou com o total acima.
- Flake8 passou nos seis Python da rodada; Pylint **9,99/10** (limiar 7,5),
  com `R0912` na manutenção manual legada e `C0302` no serializer extenso.
  Não houve refatoração ampla nem supressão desses avisos.
- `manage.py check` e `git diff --check` aprovados. OpenAPI final validou com
  **zero erros e nove avisos de enums**. A nova ação documenta exclusivamente
  `publicacoesAuth`; a guarda rejeita cookie de outra app ou prefixo incompleto.
  Artefato gerado em `/tmp`, com destino conferido `test_gpp_plataform`.
- **58 links locais** dos seis documentos desta rodada verificados, nenhum
  quebrado. Sem CI remoto ou suíte completa de todas as aplicações do repositório.
- Sem migração, execução de lote operacional, alteração no frontend, commit,
  push ou ativação dos perfis isolados. O worktree anterior foi preservado.

## Quarto incremento — workflow editorial (01/12/2026)

Segue `PUB-006`, `PUB-009`, `PUB-010`, `PUB-018` e `PUB-023`, sem criar perfil
funcional ou autorização por proprietário para o acervo compartilhado.
O [contrato administrativo](../PUBLICACOES/PUBLICACOES_ADMIN_API.md) permanece
a referência das transições e da obrigatoriedade da versão ao publicar.

### Falhas reproduzidas e correções

- Incluir seção atualizava conteúdo/versão sem evento no histórico. Agora
  grava `ALTERADA` com seção, visão, fonte, coleta e ordem, na mesma transação.
- A API aceitava publicar sem `versao_registro` e usava a versão atual do
  servidor, contrariando o contrato e anulando a proteção nesse caso. O
  serializer específico exige a versão do cliente; ausência retorna `400`,
  enquanto versão antiga continua `409`. Revogação não muda seu contrato.
- Repetir ordem de seção ou abrir uma segunda substituta escapava como
  `UniqueViolation`. As verificações sob o lock existente do agregado devolvem
  conflitos de domínio `ORDEM_SECAO_OCUPADA`/`SUBSTITUICAO_JA_INICIADA`.
  A projeção de ações também deixa de oferecer a segunda substituição.
- Marcar a anterior como substituída não atualizava seu ator nem a versão do
  registro. Agora ambos acompanham a transição, preservando criador,
  publicador, hashes e conteúdo congelado.
- Uma falha IAM nas consultas adicionais de `acoes_disponiveis`, já durante
  a serialização, devolvia `503` **depois** de gravar a mutação. Os oito casos
  adicionais reproduziram esse efeito. Agora essas permissões são resolvidas
  após a guarda e antes do handler de POST, reaproveitadas somente na mesma
  requisição. Não se cria cache de sessão, autorização nova nem transação
  distribuída. Há testes de sucesso sem consulta IAM depois da gravação e
  de nova requisição negada sem reutilizar decisão anterior.
- Se a projeção confirmar negação da própria ação, interromper com `403` antes
  da mutação, em vez de apenas ocultar o botão. Sete casos cobrem as ações
  cuja permissão também aparece na projeção. Um caso adicional confirma que
  negar somente permissões auxiliares não exige novos direitos para criar.

A primeira execução dos testes novos teve **48 aprovações e nove falhas**.
Oito falhas eram manifestações dessas lacunas, inclusive na disputa de duas
substituições. Uma era do próprio teste: tentava recalcular diretamente uma
publicação aguardando aprovação; foi corrigido para reabrir antes de recalcular,
preservando a regra de domínio. Após as correções, os **57 casos iniciais**
passaram; a expansão posterior acrescentou cenários abaixo.

### Evidências por mutação

| Ação | Evidência nesta rodada |
| --- | --- |
| Criar | `201`, competência e autoria IAM lógica; `CRIADA`; falha após evento desfaz agregado/histórico. |
| Adicionar seção | Associação à visão/coleta, `ALTERADA` completo; rollback; `409` por ordem repetida ou fonte de outra competência. |
| Recalcular | Cálculo real E-Docs/E-Flow; `RECALCULADA`/`VALIDADA`; falha na segunda seção desfaz a primeira, estados, hashes e eventos. |
| Reabrir | Retorno autorizado ao rascunho com versão/autoria/evento; falha após histórico desfaz transição. |
| Remover seção | Histórico e incremento de versão; falha restaura a seção; ID de seção de outra publicação retorna `409` sem alterar ambas. |
| Publicar | Justificativa e versão obrigatórias; autoria do publicador; candidato antigo rejeitado; falha após evento desfaz publicação. |
| Iniciar substituição | Copia referências para rascunho da mesma série, sem copiar resultados; anterior continua pública; repetição retorna `409`; falha desfaz nova versão e seções. |
| Revogar | Justificativa, versão/autoria e evento; rollback em falha; detalhe público revogado passa a `410` e ponteiro não recua para a versão substituída. |

Cada uma das oito ações também foi exercitada com `401`, `403` e `503`,
confirmando ausência de alterações no agregado, nas seções e no histórico.
Isso prova falha fechada e ausência de evento de sucesso falso, **não** uma
trilha completa de cada negativa no IAM/domínio.

A primeira regressão ampliada passou com **678 testes**, antes dos dez casos
extras de projeção/permissão. A reprodução isolada posterior teve **oito
falhas**, confirmando gravação seguida de `503` em todas as mutações. Após a
correção, a rodada editorial/matriz IAM passou com **324 testes**, antes dos
dois casos finais de ordem das consultas e isolamento entre requisições.
Essas contagens são históricas e sobrepostas, não devem ser somadas.

### Concorrência, SQL e fronteira pública

- Três disputas reais, com duas conexões/transações PostgreSQL e barreira de
  partida: publicar a mesma versão, abrir substituição da mesma publicação e
  incluir seção na mesma ordem. Cada disputa aceita um vencedor e rejeita o
  outro por conflito de domínio, sem duplicar evento de sucesso.
- Erro SQL real `SELECT 1 / 0` somente no banco de testes, após primeiro
  resultado e na publicação substituta após alterar a anterior. Rollback
  restaura ambos os lados; exceções do driver não são tratadas como sucesso.
- Workflow administrativo real seguido de consulta pelo cliente HTTP Django
  à API pública: abrir rascunho não retira a vigente; publicar a substituta
  muda ponteiro/ETag; anterior continua no histórico; revogar a nova responde
  `410` mesmo com ETag anterior, `no-store`, e deixa vigente em `404`.
  Consultas públicas não chamam o IAM. Não é novo ensaio de proxy/rede real.
- OpenAPI verifica `versao_registro` obrigatório somente em publicar.

Testes em [test_atomicidade_publicacoes.py](../../apps/pub_institucional/tests/test_atomicidade_publicacoes.py).
A decisão IAM e o catálogo externo são simulados; handlers, serializers,
cálculos e persistência são reais. As disputas concorrentes usam o serviço
de domínio diretamente, não duas sessões IAM remotas reais.

### Validação final da quarta rodada

- **696 testes aprovados**, sem falhas/skips/avisos, na regressão ampliada
  abaixo. Inclui **91 casos novos editoriais** e a matriz de **81 rotas /
  243 combinações IAM**. Não é a suíte completa do repositório nem CI remoto.
- Antes da regressão final, **334 aprovados** no recorte editorial/matriz IAM;
  as contagens são sobrepostas. As execuções históricas acima não se somam.
- Flake8 aprovado nos quatro Python da rodada, executado como módulo com
  Flake8 7.5.0 em diretório temporário, sem alterar dependências versionadas.
- Pylint **9,98/10**, limiar 7,5, com `-j 1`, settings de teste e cache em
  `/tmp`. Permanecem `C0302` dos módulos extensos e `R0914` do construtor de
  mapa já existente; não foram suprimidos nem motivaram refatoração ampla.
- `manage.py check` sem problemas e `makemigrations pub_institucional
  --check --dry-run` sem alterações. OpenAPI: **zero erros e nove avisos de
  nomes de enums**. Nenhuma migração foi criada ou aplicada nesta rodada.
- `git diff --check` aprovado; **66 links locais** em seis documentos sem
  destino ausente. Sem alterações no frontend, `.env`, credenciais,
  processos operacionais ou banco principal; sem commit/push/ativação.

Comando da regressão (settings de teste fixam `test_gpp_plataform`):

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests apps/carga_org_lot/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_limpeza_banco_teste.py --reuse-db --tb=line
```

## Pendências e interpretação

- Percorrer os demais endpoints mutáveis, classificando sucesso, validação,
  auditoria, negativa IAM, escopo de objeto e rollback; não inferir cobertura
  total pelo número de testes de regressão.
- Os incrementos acima registram efeitos/rollback de catálogos/coletas e das
  oito mutações editoriais. Isso não certifica todos os endpoints municipais,
  preferências ou cadastros de Carga; a matriz deve ser completada para os
  demais recursos, sem converter testes funcionais antigos em nova evidência.
  Conferir também nesses recursos se consultas IAM auxiliares de apresentação
  podem ocorrer após commit. A correção desta rodada é do workflow editorial;
  não altera o autorizador/contrato IAM compartilhado.
  A inspeção estática localizou esse padrão em `VisaoMunicipioEdocs` e
  `VisaoPatriarcaEdocs`: prioridade do próximo incremento é reproduzir e tratar
  a falha nas respostas desses cadastros, junto à matriz de efeitos/auditoria.
  Esta observação não equivale a um ensaio executado desses cenários.
- Em visões editoriais, a base auditável guarda criador/última alteração, não
  um histórico completo append-only de cada mudança/remoção de seleção. Projetar
  essa retenção em incremento próprio, sem antecipar migração no gate atual.
- Distinguir decisão negada registrada no IAM, tentativa observada no domínio
  e ausência de decisão por indisponibilidade. Ainda falta evidência de trilha
  de cada negativa; não registrar autorização inexistente como se fosse válida.
- Atomicidade é local: não torna IAM, banco e PRODEST uma transação distribuída,
  não permite repetir mutações após `502`, nem confirma cancelamento remoto.
- Concorrência editorial foi exercitada nos três casos descritos; não comprova
  todas as combinações de edição/revogação ou outras apps. Métricas/alertas e
  contrato de Monitor continuam nos gates próprios. Ações PNGI permanece
  coberta por regras compartilhadas, sem ser usada como modelo; sua lacuna
  de exclusões não foi resolvida aqui.

Banco operacional, credenciais, `.env`, frontend e serviços em uso permanecem
inalterados. Não houve ativação, push, tag ou release neste incremento.
