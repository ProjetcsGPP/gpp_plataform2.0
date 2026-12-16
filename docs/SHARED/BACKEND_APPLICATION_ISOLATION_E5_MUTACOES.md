# E5 — mutações, escopo e auditoria (01/12/2026)

**Último complemento:** 11/12/2026. Cada incremento registra o estado e a
evidência daquela rodada; lacunas históricas não substituem as correções
posteriores. O gate global continua parcial.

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

## Quinto incremento — cadastros e apresentação (02/12/2026)

Parte do checkpoint `175ca42`, com worktree limpo e sincronizado no início.
Segue `PUB-006`, `PUB-011`, `PUB-018`, `PUB-022` e `PUB-028`. Sem novos modelos,
migrações, permissões, perfis, rotas ou alterações no cliente/contrato IAM
compartilhado. O escopo é o adaptador administrativo de Publicações, não uma
extração arquitetural para `core`/`common` nem instrumentação do Monitor.

### Falhas reproduzidas

- Primeira rodada de cadastros: **59 aprovações e 13 falhas**. Seis casos
  confirmaram `503` após persistir (e callbacks de sucesso nos patriarcas);
  quatro confirmaram negação da própria ação tratada somente como botão oculto;
  dois mostraram `corrigir_cadastro` usando a permissão de situação; um mostrou
  a autoria de atualização antiga na vigência encerrada manualmente.
- A varredura dos demais contextos encontrou o mesmo risco em decisão de
  divergência, solicitação/reencaminhamento mensal e preferência GET/PATCH.
  O recorte inicial teve **15 falhas**: 14 comportamentais (incluindo envio
  Celery substituído e inicialização da preferência antes de `503`) e uma
  asserção arquitetural do ponto único de composição ainda não existente.
- No fechamento por implantação observada, um caso adicional reproduziu a
  autoria antiga; dois casos de rollback já passaram. Corrigida a mesma
  atualização de autoria também nessa origem, sem mudar datas ou precedência.
- Na prévia administrativa GET, a rodada adicional teve **uma falha e uma
  aprovação**: negação posterior da própria permissão ainda entregava conteúdo;
  negar uma ação auxiliar diferente já preservava a leitura autorizada. A
  composição passou a interromper também essa leitura em negação confirmada.

### Correções e matriz de efeitos

O `MixinPermissaoPorAcao` existente compõe a guarda específica
`CanPermissionPublicacoes` com as permissões de apresentação declaradas pelos
seis consumidores: Municípios, Patriarcas, Divergências, Coletas Mensais,
Preferências E-Flow e Publicações. As decisões ocorrem após autorização e antes
do handler, inclusive nas leituras que inicializam preferência. A resposta
reaproveita apenas a decisão da própria requisição; uma nova requisição é
reautorizada. Não se mantém transação de banco aberta para essas consultas.

Negação da própria operação, inclusive da prévia GET, interrompe com `403`;
negar direito auxiliar diferente apenas oculta a respectiva ação. `401`/`503` nas consultas auxiliares
não gravam dados/eventos de sucesso nem registram callbacks/enviam tarefa.
Isso não muda a regra de uma resposta perdida **após** um commit efetivo.

| Operação | Evidências novas |
| --- | --- |
| Município: criar | Autoria e justificativa, ausência de patriarca fictício; `409` para IBGE duplicado; falha de evento/SQL desfaz cadastro, vigência e evento. |
| Município: situação | Versão obrigatória; `409` para versão antiga ou competência sobreposta e `400` para competência inválida; encerra anterior em dezembro na virada do ano, abre nova e audita tudo atomicamente. |
| Município: cadastro | Correção com versão/ator; IBGE duplicado retorna `409` sem alteração; autoria inicial preservada; ação de tela corresponde a `change_municipioedocs`, independentemente da permissão de situação. |
| Patriarca: três PATCH legados | Autoria/justificativa, alteração parcial, incremento de versão e evento; `401/403/503` sem gravação; falha de auditoria desfaz inclusive município criado como efeito da associação IBGE; repetição do mesmo valor não duplica versão/evento/callback. |
| Implantação observada | Fecha vigência com o ator da coleta e preserva criador, gera evidência/auditoria, não exige confirmação humana; erro de auditoria/SQL desfaz fechamento e evidência; repetir resultado já observado não altera histórico. |
| Consumidores auxiliares | Mesma proteção em decisão de divergência, criação/reencaminhamento mensal e preferência GET/PATCH; sucesso não consulta IAM depois de gravar; falha não entrega tarefa nem inicializa preferência. |

Quatro disputas reais, com duas transações/conexões PostgreSQL: editar situação
na mesma versão, corrigir cadastro na mesma versão e cadastrar o mesmo IBGE
aceitam um vencedor e retornam conflito no outro. Repetir simultaneamente a
seleção legada `true` é idempotente: ambas as chamadas terminam, mas somente
uma incrementa a versão e registra evento. Isso não introduz um token de versão
obrigatório nos PATCH legados nem certifica todos os tipos de corrida.

Testes novos: [cadastros](../../apps/pub_institucional/tests/test_atomicidade_cadastros.py)
e [composição de apresentação](../../apps/pub_institucional/tests/test_permissoes_apresentacao.py).
IAM é simulado; handlers/serializers/serviços e PostgreSQL são reais. O envio
Celery desses casos usa assinatura substituída: comprova registro/ausência do
callback, não transporte real, broker ou execução de fonte externa. A prova
AST impede consultas avulsas de apresentação nos controladores atuais.

Após as correções, a primeira rodada ampla dirigida teve **420 aprovações e
uma falha do próprio teste**, que esperava `200` no reencaminhamento. Corrigida
a expectativa para o `202` já implementado, sem mudar o contrato. Com os casos
adicionais de implantação/conflito/permissão granular, a rodada dirigida passou
com **436 aprovações**. Após os dois casos da prévia, a reexecução dirigida
passou com **438 aprovações** (inclui 91 editoriais e 243 combinações IAM).
Não somar esses totais sobrepostos aos registros anteriores.

A regressão ampliada final passou com **800 testes em 188,84 s**, sem falhas
ou skips reportados. Inclui Publicações, Carga, a matriz IAM e a proteção de
limpeza do banco de testes. Comandos efetivamente executados nesta revisão:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests/test_atomicidade_cadastros.py \
  apps/pub_institucional/tests/test_permissoes_apresentacao.py \
  apps/pub_institucional/tests/test_atomicidade_publicacoes.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py --reuse-db --tb=line

.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests apps/carga_org_lot/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_limpeza_banco_teste.py --reuse-db --tb=line
```

Destino confirmado: PostgreSQL `test_gpp_plataform`, sem sessões concorrentes
de pytest. O recorte funcional é local, não uma execução integral do CI, um
teste remoto de IAM/PRODEST ou aceite de ativação operacional.

### Verificações complementares desta entrega

- Django `check`: sem problemas, com settings de testes e destino explícito
  `test_gpp_plataform` antes da inicialização do Django.
- `makemigrations pub_institucional --check --dry-run`: sem alterações.
  `migrate --check` também passou em `test_gpp_plataform`, sem pendências.
  Nenhuma migração operacional foi aplicada.
- OpenAPI via `spectacular --validate`: zero erros e nove avisos de nomes de
  enums já existentes. Arquivo gerado somente em `/tmp`.
- Flake8 7.5.0 nos seis arquivos Python afetados: sem apontamentos. Ferramenta
  instalada em diretório temporário; dependências e `.venv` não foram alterados.
- Pylint nos mesmos arquivos: **9,99/10**, com o aviso conhecido de tamanho
  de `serializadores.py`; sem novo apontamento de autorização/auditoria.
- Links locais nos oito documentos alterados: **74 verificados, nenhum
  inexistente**; `git diff --check` sem problemas.

## Sexto incremento — Carga e trilha de decisões IAM (02/12/2026)

Continuação após os 800 testes do quinto incremento, preservando todos os
arquivos abertos. Escopo: criação de Patriarca/processo, quatro transições de
conjunto de lotação e evidência dos resultados negativos no produtor IAM.
Não altera o escopo funcional por objeto, contratos JSON, cookies, permissões,
filas, integrações externas, modelos, migrações ou configurações operacionais.

### Falhas reproduzidas e correções

- **Patriarca/processo:** o serializer salvava o cadastro e depois chamava a
  criação de processo/histórico, sem transação externa. O helper de criação
  do processo também podia ser usado isoladamente sem auditoria atômica.
  Ambos passaram a possuir transação própria: falha no evento desfaz seus
  respectivos efeitos, inclusive em erro SQL real no PostgreSQL de testes.
  Não houve reparo retroativo de processos antigos ou atribuição de autoria
  histórica; o helper continua idempotente para processo já existente.
- **Homologação repetida:** o recálculo rebaixava um conjunto `HOMOLOGADO`
  para preparação e permitia outra homologação, alterando data/autoria e
  duplicando eventos. Duas chamadas concorrentes também podiam terminar com
  sucesso. O estado fechado é agora recusado sob o lock existente, antes do
  recálculo. Preservado o `400` já usado para transições inválidas, sem retry
  automático, nova política de versão ou novo estado.
- **Trilha IAM:** o evento `IAM_DECISAO` não identificava a ação; a falha
  `IAM_DECISAO_INDISPONIVEL` também não identificava a aplicação. O mesmo
  ocorria em atividades. Acrescentados `acao` (já validada) e contexto fixo
  da aplicação aos logs existentes. O mesmo produtor atende Carga,
  Publicações e Ações PNGI; atividades abrangem Carga/Publicações. Nenhum
  principal é inferido quando a sessão é inválida ou a decisão falha.

Após corrigir o próprio ensaio (exceções específicas do adaptador legado de
Carga, não as classes homônimas de `common`, e transações reais para testar
falha sem transação externa), a reprodução terminou com **34 aprovações e
seis falhas de domínio**. A primeira rodada havia registrado 22 aprovações,
18 falhas e dois erros de teardown; doze falhas eram do tipo de exceção
incorreto no teste, e os erros SQL abortavam a transação externa da fixture.
Não foram tratados como novas falhas de autorização do produto.

A reprodução dos logs teve **seis aprovações e 13 falhas**, relativas aos
metadados ausentes. Depois das correções, os 40 casos de Carga e 19 do
produtor passaram; com seis casos integrados adicionais, **65 testes
dirigidos aprovados**. Os resultados sobrepostos não devem ser somados.

### Inventário atual das mutações HTTP de Carga

Leitura do roteador DRF em 02/12: **58 combinações método/ação**, sem duplicar
sufixos de formato. PUT/PATCH contam separadamente. A matriz IAM dinâmica
continua exercitando negativas `401/403/503` em todas elas; isso não comprova
sucesso, auditoria, cascata ou isolamento por proprietário em cada endpoint.

| Grupo do roteador | Combinações | Prova de efeitos nesta sequência E5 | Ainda exige incremento próprio |
| --- | ---: | --- | --- |
| Patriarca | 4 | POST com ator IAM; nono incremento cobre exclusão lógica; décimo primeiro acrescenta trilha PUT/PATCH, rollback e disputa de UUID. | Unicidade global de sigla entre cadastros distintos, concorrência exaustiva e escritas fora do serializer; não confundir revisão cadastral com toda a auditoria do domínio. |
| Status de carga, status de progresso e tipo de carga | 12 | Guardas negativas; leitura do código, sem nova prova de efeito autorizado. | CRUD autorizado e trilha de manutenção; não presumir evento append-only por haver permissão técnica. |
| Cargo de referência, variação e mapeamento por patriarca | 12 | Guardas negativas; código inspecionado, sem nova prova de rollback nesta rodada. | CRUD/auditoria, integridade dos vínculos, exclusão/proteção e concorrência. |
| Importação | 7 | Testes funcionais anteriores de upload, validação e incorporação permanecem na regressão. | Nova matriz de efeitos/falhas para create/upload/inicial, PUT/PATCH, exclusão e incorporação; distinguir rejeição persistida e rollback. |
| Conjunto de lotação | 5 | POST, homologar, ativar e cancelar: autoria/justificativa, rollback, negativas e conflitos; substituição desfaz ambos os conjuntos; duas disputas reais. | POST de importação adicional, concorrência entre conjuntos distintos e cobertura de todos os estados/composições. |
| Item de organograma | 4 | Primeiro incremento E5 cobre POST/PATCH/DELETE e histórico de workflow; décimo incremento abaixo acrescenta PUT, subárvore/rollback e seis disputas PostgreSQL. | Não certifica todas as cascatas, escritores ORM, integração remota ou concorrência com incorporação/conjuntos/envios. |
| Resolução de caso de validação | 1 | Regressões funcionais e guardas negativas anteriores. | Falhas/auditoria de cada decisão, aprendizado de cargo e efeitos da incorporação. |
| Carga e histórico de carga legados | 8 | Guardas negativas; não declarados como histórico append-only. | CRUD autorizado e revisão de retenção/exclusão antes de afirmar trilha completa. |
| Envio PRODEST | 5 | Ensaios prévios de integração/revogação/reserva durável mantidos na regressão. | Matriz exaustiva de efeitos/falhas HTTP, sem usar mocks como prova de confirmação remota. |

Não foi criado filtro por autor: o acesso atual continua por permissão técnica
na aplicação e pelas validações de integridade/estado. Recusar organograma
de outro patriarca comprova integridade do vínculo, não escopo usuário–patriarca.
`acoes_disponiveis` de conjuntos exprime elegibilidade de negócio; não substitui
a guarda técnica do endpoint nem foi convertido em nova política nesta rodada.

### Alcance dos novos testes

- [Carga](../../apps/carga_org_lot/tests/test_atomicidade_cadastros_lotacao.py):
  handlers/serializers/serviços reais, ator IAM simulado e PostgreSQL real
  `test_gpp_plataform`; falha após evento, `SELECT 1 / 0`, controle de vínculo,
  ausência de objeto, comentário obrigatório, repetição e dois ensaios com
  duas conexões/transações. No rollback de ativação da substituta, o evento da
  anterior já foi criado: ambos e todas as transições são desfeitos.
- [Trilha IAM](../../apps/accounts/tests/test_trilha_decisoes_iam.py): sessões,
  revogação e negativa por ausência de role reais nos três produtores;
  credencial M2M inválida não produz decisão confiável. Confirma ID/correlação,
  ação/app, substituição de correlação inválida e ausência de credenciais,
  cookies e texto da exceção nos logs.
- Seis casos percorrem a entrada HTTP administrativa da app → cliente → produtor interno →
  guard, sem entrar na mutação de Carga/Publicações: `403` por negativa,
  `401` por sessão revogada e `503` por falha interna. Não limpam cookies nem
  revogam sessão por indisponibilidade. O transporte é substituído por
  `Client` no mesmo processo; **não** é novo teste de rede/proxy/TLS.
- Atividades distinguem revogação confirmada (`NEGADO`) de ausência de decisão
  (`503`), sem simular nova comunicação com broker/worker ou API PRODEST.

### Limite da trilha negativa

O log seguro de decisão é evidência técnica do IAM, não evento de sucesso da
aplicação nem histórico transacional consultável de todas as tentativas por
objeto. O contrato v1 recebe ação e credencial, não ID de Patriarca/importação;
não se atribui objeto ou identidade a partir de corpo não autorizado. Ainda
falta projetar retenção/consulta, correlação com a tentativa no domínio e
auditoria das negativas locais de estado/integridade e CSRF. Não declarar o
gate global de auditoria fechado, nem adicionar dependência do futuro Monitor.

### Validação final do sexto incremento

- **967 testes aprovados em 207,25 s**, sem falhas ou skips reportados, em
  `test_gpp_plataform`. Inclui os 65 casos novos e a regressão do incremento
  anterior; não somar contagens de rodadas sobrepostas.
- Flake8 nos seis Python desta entrega: sem apontamentos; Pylint **10/10**.
  Não representa nova nota de todos os arquivos abertos do incremento anterior.
- Django `check`: sem problemas. `makemigrations carga_org_lot accounts
  --check --dry-run`: sem alterações; `migrate --check`: sem pendências no
  banco de testes. Nenhuma migração foi aplicada pelo comando.
- OpenAPI `spectacular --validate`: **zero erros e nove avisos conhecidos de
  nomes de enums**, com destino explícito de testes antes do `django.setup()`
  e artefato gerado somente em `/tmp`.
- Cinco documentos desta entrega: **68 links locais verificados**, nenhum
  quebrado; `git diff --check` aprovado.
- Sem CI remoto, suíte completa do repositório, fonte externa real, worker,
  broker/proxy real, frontend, operação no banco principal ou ativação.
  Alterações anteriores preservadas, sem commit/push nesta entrega.

Comando da regressão ampliada efetivamente executada:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests apps/carga_org_lot/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/accounts/test_decisao_interna.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/core/tests/test_limpeza_banco_teste.py \
  --reuse-db --tb=line --show-capture=no
```

## Sétimo incremento — importações e garantias locais de revisão (02/12/2026)

**Maturidade confirmada pelo responsável nesta rodada:** lotação ainda não
está concluída e provavelmente precisará de ajustes. Somente a carga de
organograma foi testada **parcialmente** com a PRODEST. As referências a testes
de lotação, homologação e ativação acima são garantias do código local ou
ensaios simulados, nunca aceite funcional/operacional externo. Este incremento
não conclui lotação, não cria tarefas de envio/acompanhamento para ela nem
estabiliza suas regras antes da validação posterior com o responsável.

O foco principal foi a importação de organograma. A revisão de lotação foi
limitada a integridade de vínculos, rollback e coerência da auditoria, sem novo
estado, cálculo, perfil de acesso, fonte, modelo ou migração. Mantidas as
alterações abertas dos incrementos anteriores.

### Falhas reproduzidas

- Organograma: **16 aprovações e uma falha**. Um PUT sem o campo opcional
  `criar_unidades_espelho` recebia seu default `false` do DRF e o confundia com
  edição explícita proibida. A omissão agora preserva a opção inicial, sem
  liberar sua edição explícita nem a substituição do arquivo original.
- Revisão local: **nove aprovações e dez falhas** mostraram autoria antiga nos
  efeitos, associação de alternativa de outra crítica na auditoria (exceto a
  sugestão, que já era protegida), correção com órgão de outro organograma e
  incorporação que confiava apenas no status, mesmo com crítica pendente.
- Três casos adicionais isolaram o snapshot posterior: `jsondepois` mantinha
  `COM_ERROS`, embora a linha terminasse `CORRIGIDO`. Agora a situação é
  recalculada na mesma transação antes de congelar esse snapshot; no descarte,
  preservam-se o fechamento das críticas relacionadas e seu recálculo final.

As correções atualizam o snapshot de autoria da importação e das linhas de
trabalho alteradas, preservando o criador. Na incorporação, o bulk update das
linhas também recebe ator/data. Uma alternativa só pode ser vinculada à sua
própria crítica, em qualquer decisão. Correção que informa órgão/unidade deve
respeitar o organograma de referência e a relação entre ambos. A incorporação
consulta as críticas pendentes, além do estado canônico já exigido. Tudo usa
os serviços/transações existentes; não cria autorização ou escopo por autor.

### Matriz adicional de prova e limite

| Operação | Evidência nova | Limite |
| --- | --- | --- |
| Organograma POST create/upload/inicial | XLSX processado pelo código real; hash/tamanho/arquivo, ator IAM e histórico; falha após evento `ORGANOGRAMA_IMPORTADO`, inclusive SQL real, desfaz arquivo, relatório, itens, processo e histórico. | IAM simulado; nenhuma chamada à PRODEST ou nova prova remota. |
| Organograma PUT/PATCH | Corrige referência com novo ator, preservando criador, binário e opção inicial; omissão do campo no PUT não o apaga. Campo inicial explícito e substituição do arquivo continuam `400`; falha após salvar desfaz edição. | Metadados conservam snapshots de autoria, não histórico append-only completo; política de alteração dos demais vínculos estruturais ainda exige revisão. |
| Planilha inválida | `400` pode preservar importação `REJEITADA`, relatório e histórico de rejeição para diagnóstico, sem itens incorporados. | Não interpretar todo `400` como rollback ou repetir upload automaticamente. Validação anterior à persistência é outra fronteira. |
| Exclusão de importação | Sucesso remove cascata e preserva processo/histórico anterior; falha depois do delete, inclusive SQL, desfaz a cascata; organograma referenciado por lotação é protegido com `400`. | Neste sétimo incremento ainda não havia evento da exclusão com seu ator; lacuna da API tratada no oitavo incremento abaixo, sem fechar retenção independente ou o gate geral. |
| Quatro decisões de crítica | Autoria/justificativa e snapshot posterior coerentes; falha após resolução, inclusive SQL, desfaz item, estados e auditoria. Alternativa de outra crítica e órgão de outro organograma retornam `400`, sem gravar. | Para a transação de aceitar aviso, uma fixture controla a severidade AVISO: não altera a classificação real de nome ausente nem prova que um ERRO possa ser aceito. Sem novo ensaio de concorrência. |
| Aprendizado de cargo | Nos escopos GLOBAL/PATRIARCA, falha da resolução desfaz também referências/mapeamentos criados na transação. | Garantia de rollback, não validação final do catálogo, das sugestões ou da política de aprendizado de lotação. |
| Incorporação local | Ator nos definitivos, importação e linhas de trabalho; criadores preservados; repetição e crítica pendente retornam `400`; falha terminal do histórico desfaz definitivos/estados/eventos. | Não é envio de lotação à PRODEST nem aceite funcional. Concorrência entre revisão, incorporação e fechamento de conjunto continua exigindo ensaio próprio. |

Fontes: [importações](../../apps/carga_org_lot/tests/test_atomicidade_importacoes.py)
e [revisão local](../../apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py).
O helper de estado compara os modelos de Carga no PostgreSQL exclusivo
`test_gpp_plataform`; arquivos são sintéticos, decisões IAM simuladas. Não há
nova prova de broker, worker, proxy, rede real ou integração externa.

### Validação dirigida

**52 testes aprovados** após os casos adicionais de PUT/PATCH e exclusão
protegida. Comando executado:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests/test_atomicidade_importacoes.py \
  apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py \
  --reuse-db --tb=line --show-capture=no
```

O levantamento do sexto incremento permanece como evidência daquele momento.
Este complemento acrescenta provas às sete ações de importação e à resolução
de críticas; não certifica todas as combinações de payload/estado, importação
adicional por conjunto, histórico de edição/exclusão ou escopo por proprietário.

### Regressão final do sétimo incremento

- **1.019 testes aprovados em 221,53 s**, sem falhas ou skips reportados, em
  `test_gpp_plataform`; sessões pytest serializadas. Mesmo comando amplo do
  sexto incremento, que descobre automaticamente os 52 novos casos nos dois
  módulos desta rodada. As contagens são sobrepostas, não cumulativas.
- Flake8 nos quatro Python desta entrega: sem apontamentos. Pylint
  **9,91/10**, aprovado pelo limiar de 7,5; permanecem apontamentos de tamanho
  e complexidade nos módulos de importação/revisão alterados. Não foram
  suprimidos nem resolvidos por uma refatoração ampla nesta entrega.
- Django `check` sem problemas; `makemigrations carga_org_lot --check
  --dry-run` sem alterações e `migrate --check` sem pendências em
  `test_gpp_plataform`. OpenAPI validado com zero erros e nove avisos de enums;
  conexão explicitamente de testes e artefato somente em `/tmp`.
- Quatro documentos: **69 links locais verificados**, nenhum quebrado;
  `git diff --check` sem problemas.
- Nenhuma suíte integral/CI remoto, fonte externa, worker/broker/proxy real,
  migração operacional, ativação de perfil, frontend, commit ou push nesta
  rodada. A lotação continua em desenvolvimento conforme a ressalva acima.

## Oitavo incremento — exclusão auditada de importações (02/12/2026)

A lacuna de exclusão descrita no sétimo incremento foi tratada para o DELETE
da API de importações de Carga. O evento `IMPORTACAO_EXCLUIDA` usa o
`HistoricoProcessoCargaInicial` existente, na mesma transação que remove a
importação e seus dependentes. Não foi criado modelo, migração ou endpoint;
`EventoIntegracaoProdest` continua exclusivo da integração, não da auditoria
de uma exclusão local. A maturidade de lotação permanece a descrita acima.

### Comportamento e dados preservados

- A importação é relida com bloqueio de linha antes da exclusão. Dois DELETEs
  que obtiveram o objeto antes de um deles terminar produzem um sucesso `204`
  e um `404`, com somente um evento de exclusão.
- Mantidas as proteções: importação vinculada a conjunto e importação
  referenciada por envio/lotação não passam a ser excluíveis. Nenhum histórico
  de sucesso é emitido quando a exclusão é recusada.
- O evento guarda o ator validado pela aplicação/IAM, data e snapshot mínimo:
  IDs da importação, Patriarca, tipo, processo e organograma de referência;
  hash SHA-256 válido, tamanho do arquivo e contagens por modelo retornadas
  pelo DELETE real do ORM. Não copia binário, nome de arquivo/aba, referência
  livre, conteúdo das linhas, CPF, cookie ou credencial.
- O processo original é preservado, mesmo inativo, sem reabrir fase/estado ou
  substituir sua autoria. Para importação legada sem vínculo de processo,
  reutiliza-se/cria-se o processo ativo pelo mecanismo existente, dentro da
  mesma transação; o snapshot mantém o vínculo original nulo.
- `jsondetalhes.versao = 1` identifica esse registro. `correlacao` aceita
  somente `[A-Za-z0-9._:-]{1,64}`; valor ausente/inválido recebe UUID hexadecimal.
  `importacao` contém os campos listados acima e `quantidades_excluidas`
  contém o mapa de contagens efetivas por modelo, inclusive cascatas/M2M.
- A leitura continua no histórico de
  `GET /api/carga-org-lot/processos-carga-inicial/{id}/`, sob a autorização já
  existente; não foi criado contrato público ou nova regra de proprietário.
- O log `CARGA_IMPORTACAO_EXCLUIDA` só sai após commit, com IDs, ator e
  correlação. Falha desse log não desfaz nem falseia a resposta de uma exclusão
  cuja auditoria já foi persistida. Falha da auditoria, inclusive SQL, desfaz
  arquivo, cascatas, eventual processo legado e evento; nenhum callback de
  sucesso é executado.

**Limite identificado nesta rodada, tratado no nono incremento abaixo:** esse
histórico sobrevivia à importação,
mas pertencia ao processo e podia desaparecer com a exclusão em cascata do
Patriarca. O teste que demonstrava essa situação registrava uma limitação, não
um aceite da política de retenção. Não se alterou a exclusão do Patriarca nem
se criou armazenamento independente de auditoria. O gate geral continua
parcial: exclusões diretas por ORM/admin, histórico completo de edição,
reconstituição do arquivo e preenchimento retroativo de exclusões antigas
não foram resolvidos por este incremento.

### Provas desta rodada

A reprodução inicial teve **sete falhas e quatro aprovações**: não havia
evento/callback, e falhas injetadas de auditoria não eram alcançadas. Após a
correção, **49 testes dirigidos passaram**: 23 novos casos de auditoria e os
26 casos de importação anteriores, com uma expectativa atualizada para o novo
evento. Fonte adicional:
[auditoria de exclusão](../../apps/carga_org_lot/tests/test_auditoria_exclusao_importacoes.py).

Os casos cobrem sucesso/ator confiável, falhas antes/depois do evento com erro
Python e SQL real, `401/403/503` sem gravar, legado sem processo, repetição,
correlação/hash inválidos, falha do log pós-commit, proteções existentes,
consulta do histórico, processo inativo, limite de retenção e dois DELETEs
concorrentes em conexões PostgreSQL distintas. Usam `test_gpp_plataform`,
XLSX sintético e decisão IAM simulada; não comprovam comunicação remota,
retenção operacional ou concorrência irrestrita com outros tipos de mutação.

### Verificação final do oitavo incremento

- Regressão ampliada: **1.042 testes aprovados em 228,41 s**, sem falhas ou
  skips reportados, no PostgreSQL `test_gpp_plataform`. Mesmo comando amplo
  registrado no sexto incremento, incluindo os três consumidores IAM e a
  suíte de Publicações/Carga; testes serializados. Essa contagem inclui os
  casos dirigidos acima, não deve ser somada a eles.
- Flake8 sem apontamentos e Pylint **10/10** nos cinco Python deste
  incremento: `views/base.py`, `views/importacoes.py`, `services/workflow.py`
  e os testes de atomicidade de importações/auditoria de exclusão.
- Django `check` sem problemas; `makemigrations carga_org_lot --check
  --dry-run` sem alterações; `migrate --check` sem pendências no banco de
  testes. Nenhuma migração foi aplicada por essas verificações.
- OpenAPI validado: zero erros e nove avisos de nomes de enums, já apontados
  no incremento anterior. Artefato somente em `/tmp`.
- Quatro documentos, **72 links locais válidos**; `git diff --check` aprovado.
  Sem suíte integral/CI remoto, broker/worker/proxy real, integração PRODEST,
  alterações operacionais, frontend, commit ou push nesta rodada.

## Nono incremento — exclusão somente lógica de Patriarca (02/12/2026)

**Decisão do responsável:** não deve existir exclusão física de Patriarca.
Este complemento trata o cadastro de **Carga**, ao qual pertencia a cascata
identificada acima. Não altera o catálogo E-Docs de Publicações nem o IAM.

### Contrato e preservação

- Mantidos `DELETE /api/carga-org-lot/patriarcas/{id}/`, permissão
  `delete_patriarca` e sucesso `204`. A operação marca `excluido_em`, campo
  novo, anulável e somente leitura; preserva criador, atualiza ator/data da
  alteração e grava `PATRIARCA_EXCLUIDO` no histórico do processo.
- Ator da API vem da identidade já validada, não do corpo enviado. Chamadas
  internas ao modelo podem fornecer ator; quando ausente, o evento não inventa
  usuário. Não há nova autorização por perfil ou mecanismo de sessão.
- Listagem, detalhe, edição e download pelo cadastro passam a considerar
  somente Patriarcas não excluídos. Após exclusão, acesso direto/repetição
  retorna `404`; não existe restauração implícita por PUT/PATCH. O campo
  `excluido_em` não pode ser forjado pelo cliente. A atualização relê o cadastro
  sob bloqueio na transação: formulário validado antes da exclusão retorna
  `404` ao salvar depois dela, em vez de reativar uma instância antiga.
- As cinco seleções de Patriarca nos serializers de importação/inicial,
  conjunto, mapeamento de cargo e consulta remota recusam cadastros excluídos.
  O resumo do dashboard conta somente os não excluídos. UUID/sigla continuam
  reservados; não liberar duplicação ou gerar outro cadastro para reutilizá-los.
- O manager ORM permanece **sem filtro implícito**, permitindo leitura dos
  vínculos/auditoria existentes. `Model.delete`, `QuerySet.delete` e exclusão
  via base manager são lógicos; lote é transacional e não remove cascatas.
  Não foi encontrado admin de Carga registrado nesta revisão; a proteção está
  no modelo/queryset, não apenas na view. SQL privilegiado e mecanismos
  internos do ORM podem contornar essas APIs: não constituem caminho suportado
  de operação. Somente a limpeza de testes usa remoção física explícita, com
  guarda de destino `test_gpp_plataform` e dependentes já eliminados.
- Processo original (inclusive encerrado), arquivos, itens, vínculos e eventos
  anteriores são preservados. Se não existe processo, cria-se o suporte para
  registrar o evento, atomicamente. Excluir o cadastro **não** homologa,
  conclui, cancela ou altera processos/envios anteriores e não afirma
  cancelamento remoto. Não há nova prova de maturidade da lotação.
- Falha Python/SQL da auditoria desfaz marcador, autoria e eventual processo
  criado. O log `CARGA_PATRIARCA_EXCLUIDO_LOGICAMENTE` só sai após commit;
  falha do log não falseia a resposta de uma operação já auditada.
- Duas requisições que leram o cadastro antes da exclusão são serializadas:
  ambas podem confirmar `204`, mas somente a primeira altera data/ator e cria
  o evento. Se a segunda leitura começa depois, retorna `404`. Não acrescentar
  retry genérico de mutações por causa dessa idempotência específica.

### Migração e limites de implantação

Criada `carga_org_lot.0022_patriarca_exclusao_logica`: coluna anulável/indexada
e opções dos managers, sem FK nova, backfill externo ou reescrita histórica.
Cadastros existentes permanecem não excluídos (`null`). A coluna precisa estar
aplicada **antes** do código novo consultar o modelo; não executar migração
pelo perfil de domínio, que continua bloqueado. Nesta rodada, aplicação
somente no banco de testes; migração do banco principal não foi autorizada
nem realizada.

Reverter a migração após uso descarta marcadores e faria cadastros reaparecerem;
voltar a binário antigo reabre seu DELETE físico. Portanto, rollback/coexistência
anteriores precisam de procedimento revisado e preservação dos marcadores
antes do gate E6. Não tratar reversibilidade estrutural como rollback funcional
seguro. Recuperação de Patriarcas apagados anteriormente não foi implementada.
Retenção independente dos próprios processos, exclusão física de importações
fora da API e histórico completo de edição continuam no gate de auditoria.

### Evidência dirigida

Primeira execução: **87 aprovados**, cobrindo os novos casos de exclusão lógica,
auditoria de importações e regressões das views de acesso/organograma.
Testes antigos que esperavam remoção física ou bloqueio por importação foram
atualizados para a decisão acima, não apresentados como falhas novas do produto.
Fonte: [exclusão lógica](../../apps/carga_org_lot/tests/test_exclusao_logica_patriarcas.py).
Casos adicionais cobrem log indisponível, timestamp forjado e processo encerrado.
Ensaios locais com PostgreSQL de testes e IAM simulado; nenhum acesso PRODEST.

Um caso adicional reproduziu edição já validada que ainda aceitava salvar após
a exclusão. Corrigida a releitura transacional no serializer; execução dirigida
final: **91 aprovados em 47,20 s**, incluindo esse caso. São 26 novos cenários
de exclusão lógica, 23 de auditoria de importações e 42 regressões das views.
A regressão ampliada anterior à última correção passou com **1.115 testes**;
não substituir a validação final pelo resultado dessa versão intermediária.

Regressão ampliada final: **1.119 aprovados em 235,49 s**, sem falhas ou skips
reportados, no banco permanente `test_gpp_plataform`. Inclui os 91 casos
dirigidos, os três consumidores IAM, Publicações/Carga, fronteiras de domínio,
histórico de migrações e bloqueios de migração dos perfis Carga/Publicações.
As contagens são sobrepostas, não cumulativas. Comando final:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests apps/carga_org_lot/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/accounts/test_decisao_interna.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/core/tests/test_limpeza_banco_teste.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py \
  apps/core/test_historico_migracoes_banco.py \
  apps/core/test_isolamento_piloto.py::test_migracoes_sao_bloqueadas_no_perfil_de_carga \
  apps/core/test_isolamento_publicacoes_piloto.py::test_filas_e_migracoes_exclusivas \
  --reuse-db --tb=line --show-capture=no
```

Flake8 sem apontamentos nos 15 Python do incremento. Pylint **9,97/10**,
aprovado pelo limiar de 7,5; permanecem apontamentos de tamanho/complexidade
em importações e quantidade de variáveis na fixture de limpeza, sem supressão
ampla. Cinco documentos e **82 links locais válidos**; diff sem problemas.
Nenhum CI remoto, ensaio com broker/proxy/worker ou API PRODEST nesta entrega.
Django `check` aprovado; `makemigrations --check --dry-run` global sem
alterações; `migrate --check` sem pendências somente em `test_gpp_plataform`.
OpenAPI validado com zero erros e os nove avisos de nomes de enums já
registrados; artefato em `/tmp`. Migração 0022 do banco principal permanece
pendente de execução autorizada antes de usar esse código.

## Décimo incremento — PUT, subárvores e concorrência do organograma (03/12/2026)

Continuação do item aberto de edição de organograma da matriz acima
(`PUB-011`/`PUB-022`). Preservados a exclusão lógica de Patriarca, migração
0022 e demais incrementos ainda abertos no worktree. Não há nova migração,
alteração de IAM/contrato público, fila, configuração, frontend ou chamada
PRODEST. Lotação permanece em desenvolvimento e não ganha novo aceite
funcional ou operacional por estes testes.

### Reprodução e correção

Primeira execução dos novos casos: **dez aprovações e seis falhas**:

- Proteção de um descendente referenciado por lotação propagava `ProtectedError`
  em vez de retornar validação; transação existente já desfazia os efeitos.
- PATCHs simultâneos salvavam instâncias antigas, perdendo campos de outra
  edição e comprometendo a cadeia de snapshots antes/depois.
- Movimentos simultâneos A→B/B→A produziram um impasse real no PostgreSQL;
  não foi aceito como falha do executor nem ocultado com retry.
- Dois DELETEs de uma subárvore registravam dois sucessos, inclusive quando
  o segundo já não removia item algum.
- PUT que havia lido o item antes do DELETE conseguia recriá-lo pelo save de
  uma instância antiga.
- Inclusões simultâneas de uma mesma sigla chegavam à violação SQL de
  unicidade, sem resposta controlada de validação.

As mutações da API agora adquirem o bloqueio da **importação do organograma
antes** de validar/gravar a árvore, não somente no registro posterior do
workflow. A consulta do bloqueio não contém joins anuláveis. PUT/PATCH/DELETE
releem o objeto pelo queryset/permissão existentes depois de aguardar o
bloqueio: item excluído retorna `404`, não é recriado nem produz novo evento.
O POST resolve/valida a entrada, bloqueia sua importação e revalida o payload
com o serializer existente antes de persistir. Nenhuma decisão IAM é repetida
por essa releitura; cada requisição conserva uma decisão primária.

Com o bloqueio compartilhado pela árvore, a validação já existente de ciclos
e siglas passa a observar a edição anterior. Nos casos testados, movimentos
incompatíveis e duplicação retornam `400`; duas edições parciais compatíveis
preservam ambos os campos e os snapshots formam uma cadeia. DELETE usa o
`ProtectedDestroyMixin` já existente, traduzindo referências protegidas em
`400`, com rollback do workflow/histórico e sem sucesso falso.

Não se acrescentou versão otimista/If-Match nem se mudou a semântica de PUT:
requisições aceitas são serializadas por importação, não mescladas pelo
frontend. A prévia de impacto continua informativa; o DELETE recalcula o
impacto sob bloqueio e mantém a confirmação `confirmar_subarvore=true` e
o `409` existente quando faltam a confirmação e há descendentes.

### Provas e limites

**43 testes dirigidos aprovados em 20,39 s**: 27 casos novos e 16 regressões
de atomicidade/views. Fonte:
[edição concorrente](../../apps/carga_org_lot/tests/test_concorrencia_edicao_organograma.py).
Cobertura nova:

- PUT completo com autoria IAM, criador preservado e snapshots antes/depois;
  recusa de pai/importação estrangeiros e `401/403/503` sem gravação.
- Subárvore exige confirmação, preserva ramo irmão e registra os IDs afetados;
  erros Python/SQL antes/depois da auditoria e após a cascata restauram todos
  os modelos de Carga comparados no helper de estado.
- Descendente protegido mantém importação, itens e histórico sem novo evento.
  Lotação aqui é somente referência local de proteção, não fluxo aprovado.
- Seis disputas com threads/conexões PostgreSQL distintas: PATCHs de campos
  diferentes; movimentos recíprocos; DELETE repetido; PUT após DELETE;
  inclusão da mesma sigla no mesmo pai e em ramos diferentes do mesmo órgão.
  Cada par confirmou somente duas decisões IAM primárias, uma por requisição.

Comando dirigido executado:

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests/test_concorrencia_edicao_organograma.py \
  apps/carga_org_lot/tests/test_atomicidade_organograma.py \
  apps/carga_org_lot/tests/test_views_organograma.py \
  --reuse-db --tb=line --show-capture=no
```

Banco exclusivo `test_gpp_plataform`, arquivos/identidades sintéticos e IAM
simulado. Não é ensaio com serviço IAM remoto, worker/broker/proxy, PRODEST,
escritores ORM independentes ou todas as interações com revisão/incorporação,
conjuntos e envios. Não fechar esses gates pela nova contagem de regressão.
Não há nova regra de escopo usuário–Patriarca ou catálogo entre aplicações.

### Verificação final do décimo incremento

- Regressão ampliada: **1.146 aprovados em 251,17 s**, sem falhas ou skips
  reportados, em `test_gpp_plataform`. Mesmo comando amplo do nono incremento,
  que descobre os 27 novos casos no diretório de testes de Carga. Inclui
  Publicações, três consumidores IAM, fronteiras e histórico/bloqueios de
  migração; sessões de banco serializadas. As contagens incluem os dirigidos,
  não devem ser somadas.
- Flake8 sem apontamentos e Pylint **10/10** nos dois Python deste incremento:
  view de organograma e novo módulo de testes. Flake8 7.3.0 instalado somente
  em `/tmp`, pois não estava disponível na `.venv`; não foram modificadas
  dependências/configurações do projeto.
- Quatro documentos: **78 links locais válidos**; `git diff --check` aprovado.
- Django `check` sem problemas; `makemigrations --check --dry-run` global sem
  alterações; `migrate --check` sem pendências em `test_gpp_plataform`, sem
  aplicar migrações operacionais. OpenAPI validado com zero erros e os nove
  avisos de enums já registrados, artefato somente em `/tmp`.
- Sem suíte integral/CI remoto, fonte externa, migração operacional, mudança
  de perfil, frontend, commit ou push nesta rodada. Trabalho anterior preservado.

## Décimo primeiro incremento — trilha de edição cadastral de Patriarca (03/12/2026)

Continuação de `PUB-011`/`PUB-022`, sem novo modelo, migração ou campo de
entrada. A API já bloqueava/recarregava a linha antes de PUT/PATCH desde a
exclusão lógica, mas guardava somente criador/última alteração, sem revisão
cadastral append-only. Primeira prova: **15 falhas e seis aprovações** em 21
casos; a corrida de UUID também foi reproduzida isoladamente com as duas
validações sincronizadas, propagando `IntegrityError`.

### Contrato implementado

- PUT/PATCH aceitos registram `PATRIARCA_ALTERADO` no histórico existente do
  processo, com ator validado pela API/IAM e `jsondetalhes.versao = 1`.
  `antes`/`depois` contêm somente ID interno, UUID externo em texto, sigla,
  nome e ID de status de progresso. Não se copia o corpo da requisição,
  campos de sessão ou credenciais. Campos de auditoria enviados pelo cliente
  continuam somente leitura e não substituem a identidade da aplicação.
- Snapshots são obtidos da linha atual bloqueada, não da instância lida antes
  da espera. Atualizações parciais concorrentes preservam campos distintos e
  a cadeia de snapshots. Uma requisição aceita produz uma revisão mesmo se
  os valores cadastrais forem iguais: não foi criada deduplicação de edições.
- Processo ativo ou último encerrado é reutilizado sem mudar estado, autoria
  ou reabri-lo. Somente legado sem processo usa o helper existente de criação
  de suporte. A leitura permanece no histórico de
  `GET /api/carga-org-lot/processos-carga-inicial/{id}/`, sob `view_patriarca`.
- Edição, eventual processo criado e evento são atômicos; falha Python/SQL na
  auditoria desfaz tudo. O log `CARGA_PATRIARCA_ALTERADO` é pós-commit, com IDs
  e ator; falha de seu sink não falseia uma edição já auditada.
- A constraint existente de UUID continua garantindo unicidade. Corrida que
  passou pela validação inicial é isolada em savepoint e reconhecida somente
  se a violação de unicidade e o UUID duplicado forem confirmados. Nesse caso,
  retorna `400` no campo `idexternopatriarca`, sem evento/gravação do perdedor
  nem exposição do erro SQL. Outras falhas de integridade não são mascaradas.
- Exclusão lógica e proteção contra reativação por edição antiga permanecem.
  UUID/sigla de cadastro excluído continuam reservados na validação existente.
  Correção de UUID/status mantém a chave interna e registra os valores antigos;
  não há nova proibição funcional de campos antes editáveis.

**Limite separado:** o modelo não declara unicidade case-insensitive de sigla
no banco. Bloquear uma linha e validar `iexact` não serializa edições/criações
de cadastros distintos para a mesma sigla. Este incremento não fecha essa
corrida global nem presume constraints manuais do banco principal. Revisar
duplicidades reais e proteção canônica no gate de dados, antes de afirmar
unicidade irrestrita. Não foi acrescentado mutex genérico ou usado um catálogo
de outra aplicação como trava. Escritas diretas por ORM/admin fora do serializer
não ganham automaticamente esta trilha; retenção do próprio processo continua
em seu gate. Nenhuma regra final de lotação foi criada.

### Evidências desta rodada

**90 dirigidos aprovados em 19,51 s**: 24 novos casos, 26 de exclusão lógica e
40 de atomicidade cadastral/conjuntos. Fonte:
[auditoria de edição](../../apps/carga_org_lot/tests/test_auditoria_edicao_patriarcas.py).
Incluem PUT/PATCH com/sem processo, processo encerrado preservado, autoria e
normalização, oito falhas antes/depois da auditoria com Python/SQL, seis
negativas `401/403/503`, falha de log, mudança de UUID/status, sigla reservada,
erro de integridade não relacionado e duas disputas PostgreSQL (campos parciais
e UUID em cadastros diferentes). As contagens são sobrepostas, não cumulativas.

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests/test_auditoria_edicao_patriarcas.py \
  apps/carga_org_lot/tests/test_exclusao_logica_patriarcas.py \
  apps/carga_org_lot/tests/test_atomicidade_cadastros_lotacao.py \
  --reuse-db --tb=line --show-capture=no
```

Provas locais no PostgreSQL `test_gpp_plataform`, IAM simulado e sem chamada
PRODEST; não são aceite remoto ou operacional. Sem frontend, migração no
banco principal, configuração, commit ou push; mantido o trabalho aberto.

Regressão ampliada do décimo primeiro incremento: **1.170 aprovados em
253,81 s**, sem falhas/skips reportados, com o mesmo comando amplo do décimo
incremento e os 24 novos casos descobertos automaticamente. Flake8 aprovado e
Pylint **10/10** nos três Python desta rodada (serializer, serviço e novo teste).
Resultado obtido antes de prosseguir para a preparação de envio abaixo.

## Décimo segundo incremento — preparação atômica do envio de organograma (03/12/2026)

Após concluir a revisão cadastral, o responsável autorizou prosseguir. Este
incremento cobre somente a preparação local de envio, antes da execução
externa, dentro da matriz de mutações (`PUB-011`/`PUB-022`). Nenhuma chamada
real à PRODEST, novo worker/Beat, retentativa externa ou migração foi criada.

### Reprodução e correções

A preparação persistia envio/workflow em uma transação, mas os eventos
`SOLICITACAO_RECEBIDA` e `PAYLOAD_PREPARADO` eram gravados depois dela. Falha
nesses eventos deixava estado parcial mesmo sem resposta HTTP de sucesso.
Falha na serialização da resposta também deixava a solicitação persistida e
permitia despachar a tarefa. Não eram falhas do executor.

Na primeira prova, a injeção SQL fora de uma transação de serviço abortou a
transação externa da fixture, acrescentando oito erros de teardown. Refeito o
ensaio das falhas com `transaction=True`, sem esse envelope artificial:
**17 falhas e cinco aprovações**, sem erro de teardown. Dezesseis cenários
mostraram persistência parcial antes/depois dos dois eventos, com exceção
Python ou SQL, tanto pela API quanto pelo serviço; o outro mostrou despacho
apesar da falha de serialização HTTP.

- `prepare_organogram_submission` agora protege toda a preparação em uma
  transação, inclusive eventos, workflow e eventual vínculo com processo.
- O POST da view envolve preparação e serialização da resposta em outra
  fronteira atômica. Falha anterior à conclusão desfaz estado/eventos e elimina
  os callbacks de WebSocket/fila daquela operação. Os eventos usam o helper
  existente, que já publica WebSocket somente após commit.
- A tarefa continua registrada via `transaction.on_commit`, contendo somente
  o ID persistido, sem cookie, segredo ou payload do cliente. Execução remota
  continua fora da transação; reserva durável/revalidação IAM do worker não
  foram alteradas. Não foi implementado envio/acompanhamento de lotação.
- Corrigida a anotação OpenAPI de `201` para o **202 já retornado pelo código**.
  A mensagem inicial agora diz que a solicitação foi registrada para
  processamento assíncrono, não que o broker/PRODEST já a recebeu.

**Limite preservado:** commit no banco não é publicação atômica no broker.
Se o publish do callback falhar após commit, o registro durável pode existir
apesar de erro/ausência de resposta HTTP; não presumir rollback nem repetir
automaticamente o POST. O monitor existente reencontra `SOLICITANDO`, mas
tratamento HTTP/auditoria específica dessa falha de despacho e ensaio com
broker efetivo continuam pendentes. Este incremento não é implementação de
outbox nem prova de recuperação da topologia operacional. Preservar também
o bloqueio de reenvio após o marco externo, mesmo quando o estado continuar
`SOLICITANDO`. Não confundir retomar agendamento com repetir POST na PRODEST.

### Evidência dirigida

**41 testes aprovados em 45,09 s**: 22 novos casos e 19 regressões HTTP da
integração com cliente PRODEST simulado. Fonte:
[preparação local](../../apps/carga_org_lot/tests/test_atomicidade_preparacao_envio.py).
Cobrem as 16 falhas por ponto/entrada/tipo, falha de serialização com callbacks
desfeitos, sucesso `202`/ator IAM/despacho do ID após commit, relatório inválido
e `401/403/503` sem preparar nem enfileirar. Estado completo dos modelos de
Carga comparado no banco `test_gpp_plataform`; broker/tarefa e IAM simulados.

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests/test_atomicidade_preparacao_envio.py \
  apps/carga_org_lot/tests/test_views_prodest.py \
  --reuse-db --tb=line --show-capture=no
```

Flake8 aprovado e Pylint 10/10 nos três Python do incremento. Sem configuração
operacional, novas flags, alteração de banco principal ou frontend. A migração
0022 anterior segue pendente de aplicação autorizada; não foi executada aqui.

**Fechamento local dos dois incrementos:** regressão ampliada com **1.192
aprovados em 276,87 s**, sem falhas/skips reportados, usando o comando amplo
do décimo incremento e incluindo automaticamente os novos testes de Carga.
As contagens dirigidas e ampliadas se sobrepõem. Flake8 aprovado e Pylint
**10/10** na revalidação conjunta dos seis Python dos incrementos 11/12.

Com o destino explicitamente fixado em `test_gpp_plataform` antes do setup
Django, `check` passou, `makemigrations --check --dry-run` não detectou
alterações e `migrate --check` não encontrou migrações pendentes nesse banco.
Não foi executado `migrate` para aplicar/reverter alterações nem inspecionado
o estado do banco principal. OpenAPI gerado/validado: **zero erros e nove
avisos de nomes de enums**. Conferido no schema gerado o POST
`/api/carga-org-lot/envios-organograma-prodest/` com resposta `202`, sem `201`.
Quatro documentos/84 links locais válidos e `git diff --check` aprovado.
Essas provas não são suíte integral/CI remoto, broker operacional, execução
PRODEST nem aceite de lotação. O gate E5 continua parcial nos limites acima.

## Décimo terceiro incremento — despacho de organograma após commit (03/12/2026)

Continuação autorizada de E5, limitada à pendência deixada pelo incremento 12
(`PUB-011`/`PUB-022`). O callback de fila propagava erro depois de persistir a
solicitação, e o monitor abortava o restante dos IDs na primeira exceção.
Oito cenários novos falharam antes da correção (**8 falhas em 8,66 s**).

### Implementação e contrato

- O POST mantém `202` e o ID do registro, confirmando aceite **local**. Falha
  capturada ao publicar não transforma commit em rollback nem autoriza novo
  POST. OpenAPI agora explicita a distinção, sem mudar o DTO.
- O despachante de domínio é usado pelo callback e pelo monitor; invoca o
  publicador uma vez, sem nova retentativa inline criada aqui. Políticas
  internas anteriores de retry do Celery não foram alteradas.
- Evento técnico append-only `DESPACHO_FILA_NAO_CONFIRMADO` vincula envio,
  processo e patriarca, com ator sistema e metadados mínimos/origem. Log sem
  exceção/traceback ou URL do broker. Falha na própria auditoria é isolada e
  registrada em log redigido, sem apagar a solicitação. Falha do sink de log
  não impede tentar gravar a auditoria.
- O evento é de transporte, não uma falha externa: não altera estado, autoria
  original, lease, snapshot do workflow ou atividade já revogada/concluída.
  A composição de fases ignora esse código técnico; a trilha continua
  consultável, sem regressão indevida de um worker que já recebeu a mensagem.
- O monitor continua nos demais IDs e informa quantos despachos não puderam
  ser confirmados. O ciclo seguinte usa o mesmo ID; não cria uma tentativa
  nova. Revalidação IAM e reserva externa durável foram preservadas.

Fontes: [despachante](../../apps/carga_org_lot/services/despacho_organograma.py),
[regressões/ensaios](../../apps/carga_org_lot/tests/test_despacho_envio_organograma.py)
e [contrato Celery atualizado](BACKEND_CARGA_CELERY_INVENTORY.md).

### Evidências dirigidas e limites

**49 aprovados em 48,79 s** na primeira regressão dirigida: os oito cenários
novos já corrigidos mais 22 de preparação e 19 HTTP com PRODEST simulada.
Depois da ampliação e correção do próprio ensaio: **14 aprovados em 20,03 s**
no arquivo novo, incluindo dois cenários com Redis/worker reais descartáveis.
Contagens sobrepostas, não cumulativas.

Os casos cobrem `202`/ID/ator, exceção de transporte e inesperada, erro SQL ou
Python na auditoria, log indisponível, confirmação perdida com avanço/revogação,
monitor continuando para outro envio e retomando o ID, origem inválida sem
efeitos e ausência de segredos sintéticos nos logs/eventos/resposta.

Nos dois ensaios efetivos, a conexão falha antes da partida do Redis próprio;
a solicitação é mantida e, após a partida, o monitor publica na fila exclusiva
somente o ID. O worker real revalida através do substituto IAM e usa sua guarda
real de reserva: com marca externa anterior, não chama o cliente PRODEST;
sem marca, o cliente simulado registra uma chamada e lança falha, e a nova
entrega do mesmo ID é bloqueada. Não há API/IAM/PRODEST reais, aceite remoto,
teste de restauração AOF nesta rodada ou prova da topologia operacional.

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/carga_org_lot/tests/test_despacho_envio_organograma.py \
  --reuse-db --tb=line --show-capture=no
```

Não implementa outbox: morte entre commit e callback e confirmação perdida
dependem do monitor e das guardas do worker. Falha simultânea de banco/log
pode perder evidência do publish, mas não desfaz o registro já aceito. Não
trata despacho das coletas de Publicações, novo protocolo de lotação, retry
HTTP/PRODEST, dados operacionais ou migração 0022. E5 segue parcial.

### Incidente no ensaio e contenção

A primeira versão do publicador de teste passou somente `broker=` ao Celery,
mas a variável de ambiente prevaleceu. Duas mensagens de ensaio, IDs de banco
de testes 59/60, chegaram à fila compartilhada antes da guarda ser acrescentada.
Isso é falha do ensaio, não prova de recuperação e não foi ocultado como
problema do executor. Outra falha da fixture era uma planilha PMVV usada com
outro patriarca: a validação correta de raiz retornou `400`; a planilha foi
adequada ao cadastro de teste, sem relaxar a regra do produto.

Consulta somente leitura encontrou as duas mensagens ainda pendentes na fila,
não reservadas. Foram identificadas por UUID, origem do processo e argumentos
e movidas atomicamente, sem publicação/consumo nem purge, para a lista
recuperável `gpp:quarentena:ensaio-despacho:20261203` no mesmo Redis:
`2fca8e74-b8f0-45c5-9989-ae82b27ba98d` e
`85c5e3d8-4cc8-4558-8575-4a4d307a8e8e`.
Não recolocar essas mensagens na fila: referenciam banco de testes. Nenhuma
mensagem de terceiros foi removida ou worker operacional interrompido.

A fixture final fixa, somente durante o teste, `CELERY_BROKER_URL`,
`CELERY_BROKER_READ_URL` e `CELERY_BROKER_WRITE_URL`; antes de publicar valida
URL exata, driver Redis, hostname loopback e porta descartável efetiva.
O worker reutiliza o runner com guardas de banco/fila e substitutos sem rede.
Essa quarentena é a intervenção de contenção em recurso compartilhado desta
rodada; não afirmar que todo o ensaio foi livre de efeitos no broker local.
Não houve alteração de `.env`, credenciais, banco principal ou frontend.

### Fechamento e revisão do checkpoint

Após autorização expressa para revisar o worktree, fazer commit e publicar a
branch, a regressão ampliada terminou com **1.206 aprovados em 290,31 s**, sem
falhas/skips reportados. Usa o comando amplo do incremento 10, descobrindo
também os 14 casos novos. Não é a suíte integral/cobertura global nem CI remoto.

Revisados os 50 arquivos pendentes (39 Python e 11 Markdown), todos pertinentes
ao E5 acumulado: composição de permissões/autoria em Publicações, trilha IAM,
integridade/atomicidade de Carga, exclusão lógica/auditoria de Patriarca,
migração aditiva 0022 e seus testes/documentação, além do despacho deste
incremento. Nenhuma mudança experimental ou de frontend foi incluída.

- Flake8 passou nos **39 Python**; Pylint conjunto **9,98/10**, acima do limiar
  7,5, com avisos de tamanho/complexidade em serializers, revisão de lotação e
  fixture. Não foram suprimidos nem motivaram refatoração incidental. Os cinco
  Python específicos do despacho obtiveram **10/10**.
- Django `check` sem problemas; `makemigrations --check --dry-run` sem
  alterações e `migrate --check` sem pendências **somente no banco de testes**,
  destino fixado antes do setup. Não se aplicou/reverteu migração operacional.
- OpenAPI validado: **zero erros/nove avisos de enums**, com `202` e distinção
  do aceite local conferidos no schema gerado somente em `/tmp`.
- Onze Markdown/114 links locais válidos e diff sem whitespace incorreto.
- Revisão de paths/acréscimos não encontrou arquivo de ambiente/chave local,
  chave privada ou padrões de tokens reais nos candidatos. Canários de falha
  e identidades dos testes são sintéticos. **Gitleaks não está disponível
  localmente**: a verificação direcionada não substitui essa ferramenta nem
  certifica todo o histórico. Nenhum manifesto de dependências foi modificado;
  não se repetiu auditoria de dependências nesta rodada.

O checkpoint não autoriza migração 0022 no banco principal, cutover, novo Beat,
PRODEST real ou uso de lotação como funcionalidade concluída. Quarentena do
incidente continua preservada, sem recolocar mensagens na fila operacional.

## Décimo quarto incremento — despacho da coleta mensal E-Docs (03/12/2026)

Continuação autorizada após o checkpoint `517aa49`, em `PUB-011`/`PUB-022`/
`PUB-028`. O catálogo de patriarcas é síncrono; o ponto Celery deste incremento
é a coleta mensal, seu reencaminhamento e recuperação. E-Flow continua
síncrono. Não se alteraram autenticação, política IAM, API pública ou tarefas
de Carga/lotação.

### Reprodução e contrato implementado

**16 falhas em 11,49 s** antes da correção: exceção na construção/publicação
da assinatura depois de persistir; monitor interrompido; confirmação perdida
após avanço de estado; falha na montagem da resposta com despacho já ocorrido.
Não eram falhas do executor. Serviço e auditoria de intenção já eram atômicos,
mas faltava a fronteira HTTP e o tratamento da falha do publicador pós-commit.

- POST de criação e de reencaminhamento agora incluem a serialização na
  transação: falha anterior ao commit desfaz a operação e seus callbacks.
- O despachante recebe somente o UUID em string e é chamado após commit. Uma
  exceção mantém `202`/ID/revisão persistidos e tenta registrar auditoria de
  sistema `DESPACHO_PENDENTE`, com origem `API`/`MONITOR`, sem segredo, texto da
  exceção, traceback ou URL. A exceção não comprova recusa pelo broker.
- O evento não altera situação, revisão, criador, seleção congelada, datas,
  resultados ou publicações. Pode ocorrer após o worker avançar. Não é estado
  novo, erro da execução ou notificação WebSocket de mudança de situação.
- Falha da auditoria tem transação própria e log redigido de contingência;
  falha do sink de log não impede tentar a auditoria. Sem banco e log pode
  faltar evidência de despacho; não se afirma que ela foi salva.
- O monitor continua nas demais revisões, preservando UUIDs e intervalos.
  `reencaminhadas` mantém o significado de intenção local registrada, não ACK
  do broker. Worker mantém a guarda IAM e o bloqueio PostgreSQL. Não há novo
  retry inline, reinício de execução ou alteração de política interna Celery.

Fonte: [despachante de Publicações](../../apps/pub_institucional/services/despacho_coleta_edocs.py)
e [testes de despacho](../../apps/pub_institucional/tests/test_despacho_coletas_edocs.py).
O enum de auditoria é ampliado pela migração `0017`, somente metadados de
choices; não muda o enum de situação, campo físico ou registros existentes.
Aplicação/rollback operacional e coexistência continuam em seus gates, sem
aplicar migrações no banco principal nesta rodada.

### Evidência dirigida

Na primeira regressão após a correção, **57 aprovações/uma falha**: um
substituto antigo `list.append` não aceitava o novo parâmetro interno de origem.
Corrigidos os três substitutos pertinentes, sem relaxar as asserções sobre
UUID/revisão/ator. A execução dirigida final dessa etapa concluiu com
**69 aprovados em 46,79 s**, incluindo 27 casos novos e 42 regressões. Não
somar essa contagem com a regressão ampliada.

Os casos novos cobrem criar/reencaminhar, construção ou publicação da
assinatura, exceção de transporte/inesperada, `202`/revisão/ator, rollback da
serialização, monitor continuando e preservando os IDs, confirmação perdida
com `EXECUTANDO/SUCESSO/ERRO`, auditoria SQL/Python, log indisponível, negativas
`401/403/503`, origem inválida e três guardas do runner.

Dois ensaios usam Redis e worker reais, com transporte IAM e cliente E-Docs
sintéticos. Broker inicialmente indisponível preserva a revisão; após a partida
do Redis próprio o monitor publica só o UUID na fila exclusiva e o worker
executa a lógica real: autorização positiva produz cinco fontes e uma conclusão;
autorização revogada encerra antes da primeira consulta E-Docs. Reentrega do
mesmo UUID não repete catálogo/fontes nem inicia outra execução. Não simula
aceite pela API oficial, queda em voo, AOF ou topologia operacional.

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/pub_institucional/tests/test_despacho_coletas_edocs.py \
  apps/pub_institucional/tests/test_atomicidade_coletas.py \
  apps/pub_institucional/tests/test_edocs_mensal.py \
  --reuse-db --tb=line --show-capture=no
```

### Isolamento e limites do ensaio

O [runner próprio](../../apps/pub_institucional/tests/despacho_ensaio_runner.py)
valida banco de testes, URLs de leitura/escrita exatas, transporte Redis,
hostname loopback e porta diferente de 6379 antes de publicar. Confere também
UUID e solicitante persistidos. A porta fica reservada por socket sem listen
durante a prova de falha de conexão; depois valida-se o processo Redis próprio
antes da publicação de recuperação. Publicador e worker rodam em subprocessos,
com cache/canais em memória, e-mail dummy e sem acesso a IAM/E-Docs reais.
Logs do runner final vão somente para o stderr capturado pelo ensaio, não
para os handlers de arquivo do perfil operacional.

### Fechamento da rodada

Regressão ampliada: **1.234 aprovados em 327,26 s**, sem falhas/skips reportados.
Executado o comando amplo do incremento 13, acrescido de
`apps/core/test_isolamento_publicacoes_piloto.py::test_plano_migracao_e_reversao_sem_alterar_banco_de_testes`;
os 27 casos novos são descobertos automaticamente. Isso inclui a versão final
do runner com logging isolado. Não é suíte integral/cobertura global ou CI
remoto, nem se somam as contagens dirigidas/ampliadas.

- Flake8 aprovado e Pylint **10/10** nos oito Python deste incremento.
- Django `check` aprovado; `makemigrations --check --dry-run` sem alterações;
  `migrate --check` sem pendências somente no `test_gpp_plataform`, com destino
  fixado antes do setup. A migração `0017` entrou na preparação desse banco
  exclusivo da suíte, sem aplicar migração operacional.
- SQL gerado de ida/volta da `0017` conferido: **sem DDL/DML**, somente
  metadados de choices. Não foi executado rollback; plano não substitui ensaio
  de implantação/retorno operacional ou compatibilidade A/B com novos eventos.
- OpenAPI gerado em `/tmp` e validado: **zero erros/nove avisos de enums**.
  Conferidos `202` nos dois POSTs, novo tipo no enum de auditoria e as mesmas
  quatro situações da coleta. O rótulo público canônico não foi alterado.
- Sete documentos/107 links locais válidos e `git diff --check` aprovado.

Não há novo acesso ao broker compartilhado ou à quarentena do incremento 13.
Não é outbox: morte entre commit e callback depende de varredura/infraestrutura.
Não fecha todos os endpoints E5, métricas/Monitor, versões mistas ou cutover.
Frontend, `.env`, credenciais e banco principal preservados; sem commit/push
ou ativação neste incremento.

## Décimo quinto incremento — fronteira das importações de Carga (04/12/2026)

Retomada de FEC-01 pela importação adicional de planilha em conjunto. O escopo
é integridade local dos fluxos existentes, **não** concluir lotação, criar
tarefas de envio de lotação ou ampliar o aceite junto à PRODEST.

### Falhas reproduzidas e correções

- A importação adicional persistia arquivo, itens e eventos antes de compor a
  resposta. Uma falha nessa composição deixava gravação apesar do erro HTTP.
  A mesma lacuna foi reproduzida em `create`, `upload` e
  `criar-organograma-inicial`, para organograma e lotação quando aplicável.
  Gravação, representação, cabeçalhos e construção da resposta de sucesso
  agora compartilham a transação local de cada entrada.
- A validação podia observar conjunto aberto; homologação/cancelamento em
  outra conexão durante a leitura não impediam a inclusão posterior. A criação
  agora recarrega e bloqueia processo e conjunto, nessa ordem já utilizada
  pelo workflow, e verifica novamente se aceita importações. O fechamento
  confirmado impede a gravação, sem desfazer o evento do outro gestor.
- Arquivo de lotação ilegível era marcado como rejeitado e depois tinha esse
  estado sobrescrito pela classificação de pendências, resultando em `201`.
  Leitura incompleta conserva `REJEITADA`; a resposta é `400`. Arquivo,
  diagnóstico e auditoria de recebimento permanecem intencionalmente guardados.
  Essa exceção funcional ocorre **fora** da transação já confirmada, diferente
  de uma falha técnica que deve desfazer a importação.

Nenhum campo, estado, migração ou contrato IAM foi criado. A autoria continua
vindo da decisão IAM, usando o mecanismo compartilhado de auditoria existente.

### Provas dirigidas

[32 casos novos](../../apps/carga_org_lot/tests/test_atomicidade_importacao_adicional.py)
aprovados em **11,95 s**, exclusivamente em `test_gpp_plataform`:

| Fronteira | Prova |
| --- | --- |
| Inclusão adicional | URI determina patriarca, organograma e conjunto, ignorando IDs e autoria forjados; arquivo/hash e evento `PLANILHA_IMPORTADA` com autoria IAM. |
| Negativas | `401/403/503` sem alteração nas tabelas de Carga. Decisão IAM simulada, não novo ensaio de transporte. |
| Conjunto fechado | Quatro estados fechados para inclusão recusam a planilha sem efeitos; duas disputas com conexão PostgreSQL distinta confirmam homologação/cancelamento após a validação e antes da gravação. |
| Auditoria | Falha sintética ou erro SQL real após inserir o evento desfaz arquivo, itens e histórico dessa inclusão. |
| Resposta | Falhas de representação/construção na inclusão adicional; representação/cabeçalhos/construção nas outras três entradas, cobrindo organograma e lotação quando aplicável. |
| Rejeição funcional | Inclusão adicional, criação comum e upload recusam arquivo ilegível com `400`, preservando evidência rejeitada. |

A comparação percorre as tabelas do domínio antes/depois; as disputas usam
transições reais em outra conexão, não mock de fechamento. As falhas de
resposta e decisão IAM são injetadas. Antes da correção, foram reproduzidos
persistência após erro, aceitação após fechamento e `201` de arquivo ilegível.
O ponto de injeção da construção de `Response` cobre também a implementação
herdada do DRF, não somente o alias importado na view.

### Validação final do incremento

**730 aprovados em 266,95 s**, sem falhas ou skips. Comando:

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db \
  --tb=line --show-capture=no --maxfail=5 \
  apps/carga_org_lot/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py \
  apps/core/tests/test_limpeza_banco_teste.py
```

Inclui os 32 casos novos, a regressão de Carga e a matriz negativa IAM de
Carga/Publicações. Execuções dirigidas e ampliadas não são somadas. A suíte
completa/cobertura global de 03/12 não foi repetida nem convertida em prova
de hoje. Foi utilizada a `.venv` original, sem atualização; o ambiente candidato
temporário de 03/12 já não estava disponível. A correção dos pins e os achados
de segurança continuam com os limites registrados em FEC-02.

- Flake8 aprovado nos quatro Python do incremento; Pylint **9,93/10**, com
  avisos de tamanho/complexidade no serializer existente. O perfil
  `config/settings/acoes_piloto.py` foi revalidado separadamente: Flake8 sem
  F405 e Pylint **10/10**, sem nova alteração.
- Django `check` aprovado; `makemigrations --check --dry-run` sem alterações;
  `migrate --check` sem pendências. Destino fixado antes do setup, conferido
  por `current_database()` e execução serializada somente em
  `test_gpp_plataform`; nenhuma migração aplicada por esses comandos.
- OpenAPI gerado em `/tmp` e validado: **zero erros/nove avisos de enums**.
- Quatro documentos/101 destinos locais conferidos sem link quebrado;
  `git diff --check` aprovado. Sem nova varredura global de segredos/auditoria
  de dependências ou execução de CI remoto nesta rodada.

**Limites:** construir `Response` dentro da transação não torna atômicos a
renderização posterior, o transporte HTTP ou a recepção pelo navegador. Não
autoriza repetir POST após perda da resposta. Não houve chamada externa,
acesso ao broker, migração operacional, ativação, alteração de `.env`/frontend
ou publicação Git. O estado global de segurança de FEC-02 permanece separado;
não foi removido log rastreado nem reescrito histórico nesta rodada.

## Décimo sexto incremento — CRUDs auxiliares e legados de Carga (04/12/2026)

FEC-01 continua pela matriz de **32 operações**: POST/PUT/PATCH/DELETE dos
três catálogos de status/tipo, cargo de referência, variação, mapeamento por
patriarca, carga legada e histórico legado. A contagem de 58 do inventário de
02/12 é preservada: não surgiram rotas, permissões ou tarefas novas.

### Reprodução e correção

1. A gravação/exclusão estava fora de uma transação que incluísse a operação
   e a composição da resposta. Falha após `save`/cascata ou ao representar/
   construir a resposta deixava efeitos confirmados. A matriz inicial teve
   **89 falhas, 39 aprovações e um erro de teardown em 18,60 s**: 88 falhas
   reproduzem essa fronteira; a outra e o teardown decorrem do limite de
   tamanho abaixo, que abortava a transação da fixture. Não são 90 falhas de
   domínio distintas.
2. O campo explícito de entrada `strtoken`, embora write-only, não validava o
   máximo de 200 caracteres da coluna. Entrada maior alcançava o PostgreSQL
   e causava `DataError`. O serializer agora recusa com `400` antes de gravar;
   o campo continua fora da resposta, sem registrar seu conteúdo em log.
3. PUT/PATCH dos três catálogos permitiam reendereçar a chave primária.
   **Seis reproduções retornaram `200` indevidamente**. Agora o identificador
   continua obrigatório/informável na criação, mas é imutável na edição;
   enviar o mesmo valor continua permitido. A recusa vale também quando a
   chave de destino já pertence a outro registro.

O mecanismo genérico opt-in
[`MutacaoAtomicaMixin`](../../common/mixins.py) fica em `common`, sem consultar
modelos de negócio ou IAM. Foi aplicado explicitamente somente aos oito CRUDs
auxiliares de Carga. PATCH utiliza a mesma fronteira de `update` do DRF.
Autorização continua no guard anterior à mutação; não se mantém transação de
gravação aberta para chamar o IAM. Outros consumidores existentes de `common`
não foram alterados automaticamente; não houve mudança de contrato IAM.

**Não aplicar indistintamente a importações:** rejeições funcionais que guardam
arquivo/diagnóstico precisam do commit delimitado pelo domínio, conforme o
incremento 15. Renderização posterior, entrega HTTP e serviços externos não
participam desta transação, e perda da resposta não autoriza retry de POST.

### Provas por fronteira

[192 casos dirigidos](../../apps/carga_org_lot/tests/test_atomicidade_catalogos_legados.py)
aprovados em **39,15 s**, somente em `test_gpp_plataform`:

| Prova | Casos | Alcance |
| --- | ---: | --- |
| Efeito autorizado | 32 | Operações reais dos oito CRUDs; cinco modelos preservam criador e recebem autor IAM, ignorando autoria forjada; três catálogos não possuem esses campos. O token legado não sai na resposta. |
| Rollback | 88 | 32 falhas após gravação/exclusão, 32 ao construir resposta e 24 na representação; comparação das tabelas de Carga antes/depois, inclusive cascata do histórico ligado à carga. |
| Validação de entrada | 24 | POST/PUT/PATCH recusam dado inválido e preservam o banco; erros no envelope canônico `errors`, inclusive limite do campo write-only. |
| Identificador imutável | 12 | PUT/PATCH dos três catálogos recusam outra chave, existente ou não, preservando ambos os registros. |
| Integridade de vínculo | 12 | POST/PUT/PATCH de variação, mapeamento, carga e histórico recusam referência inexistente sem efeito. Não é prova de escopo usuário–patriarca. |
| Exclusão/proteção | 8 | Cinco recursos em uso retornam `400` sem alteração; exclusão de mapeamento/histórico preserva pais; exclusão da carga mantém a cascata legada sobre seus detalhes. |
| Transação/callback | 16 | Nos POSTs com transações PostgreSQL reais, IAM simulado é chamado fora do bloco atômico; gravação ocorre dentro dele; callback roda após commit ou é descartado se a composição da resposta falhar. |

Uma execução intermediária após ampliar as asserções parou com quatro falhas
porque o teste procurava o campo de validação na raiz, em vez de `errors`.
Corrigida a asserção para o envelope existente, sem modificar o handler ou
atribuir essa divergência do teste a uma nova falha do produto.

**Conciliação com o inventário do incremento 6:** as linhas de catálogos
(12 operações), cargos/mapeamento (12) e carga/histórico legado (8) passam
a ter as provas de efeito e rollback descritas aqui. A antiga coluna de
pendências de 02/12 não é prova do estado atual dessas 32 operações.
Importações e resolução/incorporação já receberam provas nos incrementos
7/8, complementadas pelo 15 para inclusão adicional/resposta. Isso não elimina
as ressalvas de histórico, retenção, concorrência exaustiva ou efeitos externos.

### Fechamento da rodada

Regressão ampliada: **971 aprovados em 315,07 s**, sem falhas ou skips:

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db \
  --tb=line --show-capture=no --maxfail=5 \
  apps/carga_org_lot/tests common/tests \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py \
  apps/core/tests/test_limpeza_banco_teste.py
```

Inclui os 192 casos novos e não deve ser somada à contagem dirigida.
Handlers/serializers/ORM são reais; IAM e falhas técnicas são simulados.
Os casos de commit/callback usam transações PostgreSQL reais. A suíte inclui
os consumidores já testados de `common`, sem converter isso em ensaio remoto
de todas as apps ou em nova validação global/cobertura.

- Flake8 aprovado e Pylint **10/10** nos sete Python do incremento.
- Django `check` aprovado; `makemigrations --check --dry-run` sem alterações;
  `migrate --check` sem pendências apenas no banco de testes. Destino fixado
  antes do setup, conferido por `current_database()` e uso serializado.
- OpenAPI gerado em `/tmp` e validado: **zero erros/nove avisos de enums**;
  conferidos `maxLength: 200` e `writeOnly` no campo legado. Não há nova rota
  nem migração para esse limite, já existente na coluna.
- Links locais dos quatro documentos e `git diff --check` aprovados.
  Sem nova auditoria global de dependências/segredos ou CI remoto. Utilizada
  a `.venv` original, sem atualizar o ambiente operacional; FEC-02 permanece
  com os bloqueios e evidências datadas do plano.

### Limites de auditoria e escopo

- A proteção transacional **não cria histórico append-only**. Os três catálogos
  de status/tipo ainda não têm campos de autoria; os demais guardam criador e
  última edição. DELETE legado continua físico/cascata onde já era assim;
  não foi convertido em retenção auditável por simplesmente passar no teste.
- A regra de exclusão somente lógica de **Patriarca** não foi alterada.
  Retenção independente, trilha de manutenção/negativas e decisões de remoção
  das entidades auxiliares continuam necessárias antes do aceite global.
- Não há prova exaustiva de concorrência/unicidade dos catálogos, escrita
  direta por ORM/admin, rollback distribuído ou confirmação PRODEST.
- Nenhum modelo, migração, perfil, flag, segredo, `.env`, frontend ou serviço
  operacional foi alterado. Sem acesso a APIs/broker externos ou publicação
  Git. Segurança FEC-02 e gates de versões/operação continuam separados.

## Décimo sétimo incremento — trilha de manutenção independente (04/12/2026)

Implementado o [contrato local de auditoria](BACKEND_CARGA_AUDITORIA_MANUTENCAO.md)
dos oito CRUDs do incremento 16. O registro pertence a Carga e reutiliza a
base auditável comum, ator existente e transações do domínio. Não há FK para
objeto/usuário/processo e nenhuma gravação no IAM ou em outra app.

Cada inclusão, PUT/PATCH e exclusão bem-sucedida registra ator, correlação,
recurso/ID e snapshots mínimos. A cascata legada de carga também registra
cada detalhe removido. Token nunca é copiado ou transformado em hash; texto
livre de mensagem vira tamanho/digest. Log técnico é pós-commit e sem payload.
Eventos recusam edição/exclusão pelas operações ORM suportadas; não equivale
a proteção contra SQL privilegiado ou a política institucional de retenção.

A migração aditiva **0023** foi aplicada somente pela preparação da suíte em
`test_gpp_plataform`. A aplicação operacional é pré-requisito para executar
esse código no banco principal e continua no gate final. Retorno de binário
conserva a tabela; o guard de reversão impede apagar uma trilha preenchida.
Não foi executada reversão DDL/backup/restauração operacional nesta rodada.

### Provas dirigidas

[232 testes novos](../../apps/carga_org_lot/tests/test_auditoria_manutencao.py)
aprovados em **50,41 s**:

- 32 operações com autoria IAM e snapshots, inclusive nos três catálogos que
  não possuem campos de autor no próprio registro.
- 64 injeções de falha após inserir o evento, por exceção sintética/SQL real;
  mutação, evento e cascata são desfeitos na mesma transação.
- Sobrevivência após excluir objeto; bloqueio ORM de edição/exclusão/lote/
  upsert/ignore e de instância nova tentando sobrescrever PK antiga.
- Allowlist, token fora da trilha, resumo de mensagem e evento por detalhe
  excluído; correlação validada e campos de autoria/snapshot forjados ignorados.
- Oito disputas reais entre dois gestores/conexões. O ensaio observa
  `wait_event_type = Lock` no PostgreSQL antes de liberar o primeiro escritor;
  ambos concluem com atores distintos e cadeia antes/depois preservada.
- Log técnico somente após commit; falha de composição de resposta não deixa
  log de sucesso nem evento; guard de reversão testado com trilha vazia/cheia,
  sem executar DROP ou afirmar ensaio completo de rollback.

Na primeira execução, uma asserção serializava datas sem conversão e o lock
`OF self` gerava SQL inválido para `db_table` qualificado por schema. A asserção
foi corrigida; a consulta do domínio agora elimina `select_related` antes de
aplicar o lock, sem alterar o backend PostgreSQL global. A rodada inicial
teve três falhas, não aprovadas silenciosamente. Não se infere correção
global de todas as combinações de joins/concorrência a partir desses casos.

### Validação final

Regressão ampliada: **1.203 aprovados em 376,84 s**, sem falhas ou skips,
usando o comando do incremento 16 (Carga, `common`, negativas IAM e controles
de fronteira). Inclui os 232 casos novos e os 192 do incremento anterior;
não somar as execuções dirigidas. Não é suíte completa/cobertura global nem
novo ensaio de transporte IAM/proxy/broker/PRODEST reais.

- Flake8 aprovado e Pylint **10/10** nos nove Python funcionais/de testes
  alterados; Flake8 explícito também aprovado na migração 0023.
- Django `check` aprovado; `makemigrations --check --dry-run` sem alterações;
  `migrate --check` sem pendências somente em `test_gpp_plataform`.
- Checks serializados, destino fixado antes do setup e confirmado por
  `current_database()`. Consulta ao catálogo físico da tabela **de testes**
  confirmou zero FKs. Não é conferência do catálogo/grants operacional.
- SQL de ida da 0023 gerado/conferido, sem executá-lo: criação aditiva,
  sem FK/DROP. Guard de reversão exercitado sem DDL; backup/restauração e
  reversão real continuam no gate final.
- OpenAPI gerado em `/tmp` e validado: **zero erros/nove avisos de enums**.
  Não foi criado contrato HTTP novo para consultar a trilha.
- Links locais e `git diff --check` aprovados. Sem nova auditoria global de
  dependências/segredos ou CI remoto; utilizada a `.venv` original, preservada.

### Alcance e pendências

Não há backfill inventado, endpoint/capability nova ou alteração no frontend.
Escritas ORM/admin/aprendizado automático e históricos antigos não ganham
esta trilha por signal; auditoria de tentativas negadas, visões de Publicações,
retenção histórica e proteção operacional continuam pendentes. Isso fecha
a lacuna de trilha das **32 manutenções HTTP** neste recorte, não FEC-01 global.
Nenhuma flag, credencial, `.env`, API/broker externo ou serviço em uso foi
alterado. Segurança FEC-02 continua separada, sem rotação/expurgo ou retirada
de log do Git. Sem commit/push nesta rodada.

## Décimo oitavo incremento — concorrência e resposta das visões editoriais (07/12/2026)

Retomada de FEC-01 na branch `feat/backend-isolamento-aplicacoes`, a partir de
`v0.2.0` (`a0467d68ac7cf8ebd07aaf7d9ff056136d2da06d`). A revisão do primeiro
incremento distinguiu sua atomicidade de `perform_create`/`perform_update`
da leitura/validação anterior e da composição posterior da resposta.

### Reprodução e correção

Antes da correção, sete casos novos falharam em PostgreSQL real:

- Quatro casos de falha na representação da resposta de POST/PATCH: exceção
  comum deixava a mutação persistida; erro SQL fora da transação interna
  também impedia consultar normalmente a transação do teste após a falha.
- Três casos de PATCH concorrente: o segundo escritor não aguardava lock
  antes de validar campos, situação ativa ou escopo/seleção. O teste mantém
  a primeira validação aberta e consulta a espera do segundo PID em
  `pg_stat_activity`, sem usar apenas atraso como prova de serialização.

`VisaoConfiguracaoVisaoPublicacao` agora reutiliza o `MutacaoAtomicaMixin`
de `common`, mantendo o handler de POST/PATCH até a composição dos dados da
resposta na transação. O queryset de PATCH aplica `select_for_update()` antes
de carregar a instância e suas seleções; a validação e o incremento da versão
partem do estado confirmado pelo escritor anterior. GET continua sem esse lock.

Não há novo campo obrigatório, token de versão de entrada, endpoint,
capability, modelo ou migração. Edições válidas do mesmo campo continuam com
semântica de último escritor; a serialização não é rejeição otimista de uma
tela antiga. A negativa IAM acontece antes do handler transacional, pelo
mecanismo existente. Não houve alteração no IAM compartilhado ou na API pública.

### Evidência por operação

| Recorte | Resultado comprovado | Limite |
| --- | --- | --- |
| POST/PATCH e resposta | Exceções Python/SQL após montar a representação desfazem configuração, seleção, autoria e callbacks de commit. | Não abrange renderização posterior ou entrega HTTP; não autoriza retry automático. |
| Negativas IAM | `401/403/503` nas duas mutações preservam configuração e vínculos, inclusive autoria. | Decisão IAM simulada, não novo ensaio de transporte/proxy nem trilha independente de tentativa. |
| Objeto inexistente | PATCH autorizado retorna `404` sem alterar outros registros. | Acervo compartilhado de gestores preservado; não cria propriedade individual por usuário. |
| Edições de campos distintos | Duas conexões reais, espera `Lock` observada, versões 2/3 e preservação dos campos e da autoria retida. | Escritores HTTP da mesma visão, não ORM/admin/SQL privilegiado. |
| Inativação e escopo concorrentes | PATCH posterior revalida o estado confirmado e retorna `400`, sem reativar implicitamente nem esvaziar seleção personalizada. | Não cobre todas as combinações de criação simultânea, recálculo ou escritores externos ao handler. |

### Validações desta rodada

Banco efetivo confirmado: **`test_gpp_plataform`**, respeitando a trava de
`conftest.py`. Integrações IAM/E-Docs/IBGE/PRODEST permanecem sintéticas nos
testes pertinentes; o domínio e as duas conexões dos casos de concorrência
são reais. Não houve escrita no banco principal ou chamada externa de negócio.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov \
  apps/pub_institucional/tests/test_atomicidade_visoes.py

.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov apps/pub_institucional/tests common/tests \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

- Dirigida: **22 aprovados em 3,13 s**; ampliada: **516 aprovados em 68,58 s**,
  sem skips/avisos. Os 22 integram os 516; não há nova cobertura global medida.
- Django `check`, `makemigrations --check --dry-run` e `migrate --check`
  executados com destino explícito de testes e conexão somente de leitura.
- OpenAPI gerado/validado; **zero erros/nove avisos preexistentes de enums**.
- Flake8 nos dois arquivos Python alterados aprovado após corrigir duas
  indentações do teste; Pylint com settings de teste: **10,00/10**.

### Próximos limites de FEC-01

A autoria continua sendo a base existente de criador/última alteração: não
foi criada trilha independente de alterações/remoções de seleção. Seu desenho
e retenção são o próximo recorte, sem antecipar migração nesta rodada.

O recálculo lê a configuração e consulta suas seleções em passos distintos.
A edição concorrente com esse congelamento ainda exige ensaio e proteção
próprios: o lock entre os handlers PATCH não comprova consistência dessa
leitura editorial. Publicações já congeladas não são recalculadas por editar
a visão. FEC-01 permanece parcial; as demais pendências abaixo não foram
encerradas pelo total da regressão.

Sem alteração de frontend, `.env`, credenciais, perfis, broker, serviços em uso
ou migrações. Sem commit/push/tag/release nesta retomada. A validação remota
da `v0.2.0` é da linha de base, não destes arquivos ainda no worktree.

## Décimo nono incremento — congelamento coerente das visões (07/12/2026)

Continuação de FEC-01/PUB-011/PUB-022/PUB-023, preservando o trabalho anterior
no worktree. O incremento dezoito protege escritores HTTP; este verifica
as leituras editoriais que precisam da mesma versão de campos e seleções.

### Falhas reproduzidas

Nove testes novos falharam antes da correção, em `test_gpp_plataform`:

- E-Docs e E-Flow: edição durante recálculo misturava campos/versão antigos
  com a seleção nova; na ordem inversa, o cálculo não aguardava uma edição
  ainda não confirmada e congelava a versão anterior.
- Associação de seção usava uma instância antiga: aceitava visão inativada
  ou escolhia E-Docs depois de a visão já ter mudado para E-Flow.
- Fonte alterada depois da associação permitia validar snapshot com fonte
  da visão diferente da seção; reproduzido nas duas direções.
- Dois recálculos com visões compartilhadas e ordens de seção inversas não
  serializavam suas leituras. Esse caso também evita implementar o bloqueio
  ingênuo por ordem visual, que permitiria ciclos entre escritores.

### Correção e limites

Associação recarrega a visão sob lock depois de bloquear a publicação. O
recálculo bloqueia a publicação e depois todas as visões em ordem de UUID;
não bloqueia joins anuláveis das coletas. Os objetos recarregados substituem
as instâncias antigas antes de validar e ler seleções. O lock existente no
PATCH participa da mesma fronteira e só prossegue após commit/rollback.

Fonte divergente retorna `409`, `errors.codigo=FONTE_VISAO_DIVERGENTE`, usando
o envelope e tratamento de conflito existentes. Não altera seções, resultados,
hashes, versão ou eventos do cálculo rejeitado. O gestor deve ajustar a seção
no candidato editável; não há troca implícita de origem. O perfil já associado
à seção é preservado, sem modificar preferências E-Flow.

Não existe novo campo obrigatório ou endpoint. OpenAPI de `recalcular`
documenta o `409` e seu envelope; uma regressão confere que o método continua
sem corpo obrigatório. A API pública mantém somente conteúdo congelado,
independente de IAM, e não reconstrói resultados ao editar a visão.

### Provas desta rodada

Arquivo novo:
[test_concorrencia_congelamento_visoes.py](../../apps/pub_institucional/tests/test_concorrencia_congelamento_visoes.py).

- Quatorze casos: duas ordens de edição/recálculo em ambas as fontes;
  associação com instância obsoleta; conflito de fonte em ambas as direções;
  publicações publicadas preservadas em ambas as fontes; rollback Python/SQL
  liberando a visão para edição; contrato OpenAPI; visões compartilhadas em
  ordem inversa sem deadlock no ensaio.
- Concorrência usa duas conexões PostgreSQL e observa `wait_event_type=Lock`,
  com timeout e liberação em `finally`. IAM e catálogo IBGE sintéticos; cálculo,
  persistência, histórico e hash reais. Não é novo ensaio HTTP entre processos.
- A primeira revalidação detectou um erro no teste: esperava código no topo
  da resposta, em vez de `errors.codigo`. Corrigido somente o teste, mantendo
  o handler central e o contrato normalizado do projeto.
- Suíte dirigida, incluindo os escritores do incremento anterior:
  **36 aprovados em 10,93 s**, sem skips/avisos.
- Regressão final de Publicações, `common` e fronteiras de domínio:
  **530 aprovados em 75,22 s**, sem skips/avisos. Os 36 estão incluídos nos
  530; não foi medida novamente a cobertura global.
- Flake8 dos três arquivos Python deste incremento aprovado. Pylint com o
  limiar do CI (`--fail-under=7.5`): **9,98/10**, aprovado. Permanecem somente
  dois apontamentos do serviço editorial: módulo extenso e 36 variáveis
  locais no mapa; ambos reconferidos também no conteúdo de HEAD, sem supressão
  ou refatoração ampla nesta entrega.
- Django `check`, `makemigrations --check --dry-run` e `migrate --check`
  aprovados, com destino `test_gpp_plataform` e conexão somente de leitura.
  OpenAPI gerado/validado: **zero erros/nove avisos preexistentes de enums**.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov \
  apps/pub_institucional/tests/test_concorrencia_congelamento_visoes.py \
  apps/pub_institucional/tests/test_atomicidade_visoes.py

.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov apps/pub_institucional/tests common/tests \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

Foi registrado o
[desenho de auditoria independente](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md):
registro de domínio sem FK, ator/versão, antes/depois, seleções removidas,
redação, escritores suportados, rollback e retenção. É **proposta para o
próximo incremento**, não entidade/migração ou endpoint implementado. O comando
de inicialização foi apenas inventariado, não executado ou ampliado como
dependência de IAM de runtime.

O recorte protege escritores que respeitam o lock da visão. Não torna
cadastros municipais/IBGE, coletas, IAM e fontes externas uma transação
distribuída ou snapshot global; ORM/SQL privilegiado e todas as combinações
possíveis não receberam esse aceite. Sem migração, frontend, `.env`, serviço,
API externa de negócio, commit ou push nesta rodada. FEC-01 segue parcial.

## Vigésimo incremento — exclusão lógica auditada de usuários (11/12/2026)

Retomada da solicitação interrompida: usuários e perfis não podem ser
fisicamente excluídos. O serviço IAM mantém a identidade/vínculos, preenche
estado, data/hora e responsável, inativa a conta, revoga sessões e insere
`EventoAuditoriaUsuario` na mesma transação. Operações individual/em lote no
Admin usam o serviço, autorizado por `auth.delete_user`; não foi criada API
REST de exclusão nem política de gestão delegada. O contrato está em
[exclusão lógica auditada](BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md).

A trilha independente usa IDs/nomes lógicos, snapshots mínimos e correlação;
não armazena cookies/tokens nem depende de FK ao usuário. As guardas ORM e o
Admin recusam sua alteração/remoção, sem alegar proteção contra SQL
privilegiado. A exclusão é idempotente e o lote atômico; reativação normal e
remoção física de conta/perfil são recusadas.

O autorizador compartilhado nega usuário inativo. **33 testes dirigidos
passaram novamente em 11/12**, incluindo as quatro aplicações, decisões IAM
remotas, atividades Carga/Publicações, HTTP Admin, disputa concorrente,
idempotência e falhas com rollback. A execução integral anterior ficou sem
resultado recuperável e não é evidência de aprovação.

A nova rodada global terminou com **3.093 aprovados, dois skips opt-in e 20
avisos de fork**. Durante essa execução, a revisão reproduziu um desvio nos
cinco métodos de gestão da `UserPolicy`: atalhos administrativos autorizavam
identidade inativa. Corrigida a guarda antes dos atalhos, inclusive com cache
aquecido; acrescentados 20 testes. A revalidação posterior passou com **975
casos**, incluindo os **53 dirigidos** e os consumidores compartilhados de
IAM. Não somar as contagens nem atribuir a rodada global anterior à guarda
final: o complemento é proporcional à fronteira alterada.

Cobertura agregada **90,14%**, com cobertura antiga da `UserPolicy` descartada
e recolhida do zero no complemento. Django check, coerência de migrações e
`migrate --check` aprovados em conexão de teste somente leitura. OpenAPI sem
erros e com nove avisos já documentados de enums; o modo `--fail-on-warn` os
rejeita, sem supressão. Flake8 de `apps common` aprovado; Pylint dirigido
10,00/10 e de `apps` 9,98/10. Os dois skips são backup/restauração/reversão e
proxy alternativo 58445; não constituem aceite. Artefatos e escopo dos testes
estão no contrato de exclusão, sem nova execução de CI/auditoria de dependências.

A migração aditiva `accounts.0016_exclusao_logica_usuario` foi aplicada apenas
no banco exclusivo de testes. Sua reversão recusa apagar estado/evidências;
o teste dessa função não é ensaio de downgrade DDL. Aplicação no banco
principal depende de autorização própria. Sem frontend, ativação de serviços,
alteração de credenciais ou publicação Git. Isso não implementa a auditoria
das visões editoriais: seu desenho continua proposta e FEC-01 segue parcial.

## Vigésimo primeiro incremento — auditoria HTTP das visões (11/12/2026)

Após autorização, aplicada `accounts.0016` ao principal, com cópia completa
local compatível, verificação de catálogo, trava/timeouts e conferência de
integridade. Nenhum usuário ou vínculo foi removido; detalhes no
[registro IAM](BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md#aplicação-autorizada-no-principal--11122026).
Esse marco substitui apenas a pendência de implantação do vigésimo incremento,
não o histórico dos ensaios nem os gates operacionais.

Implementado `EventoAuditoriaVisaoPublicacao` no domínio Publicações, sem FK,
único por visão/versão e com índice cronológico. POST/PATCH persistem ator IAM,
origem HTTP_ADMIN, antes/depois, delta funcional e IDs internos/externos das
seleções incluídas/removidas na mesma transação até a composição da resposta.
Descrição livre é resumida por tamanho UTF-8/SHA-256; correlação segue o
limite/alfabeto vigente do transporte IAM ou recebe UUID local. PATCH sem delta
continua versionado e auditado. Sem endpoint novo, mudança de DTO público,
permissão de manutenção ou perfil funcional. Log técnico só após commit.

O teste de falha do logger reproduziu a tentativa de acessar `__qualname__`
em `functools.partial` no tratamento robusto do Django. Callback substituído
em Publicações e no serviço IAM de exclusão, com captura correta de cada item
do lote. Duas asserções da regressão foram corrigidas para não confundir o
INFO de cache com a emissão de exclusão do mesmo logger; falha de log não
invalida a operação já confirmada nem sua evidência persistente.

**826 testes aprovados** na regressão final, incluindo **118 dirigidos**,
em `test_gpp_plataform`; não somar. A prova cobre concorrência real das visões,
rollback de evento/resposta/SQL, negações IAM, ator forjado, seleção removida,
no-op, legado, hash da descrição, correlação inválida, log pós-commit e
imutabilidade ORM. Fonte externa simulada não se torna aceite operacional.
Check, coerência/migrações e OpenAPI aprovados em leitura do banco de testes;
SQL/plano reverso conferidos, sem execução de downgrade. OpenAPI mantém nove
avisos de enums, sem erros. Flake8 de apps/common aprovado; sem revalidação
global de cobertura, dependências ou CI neste incremento. Pylint dos arquivos
envolvidos: 10,00/10.

Migração aditiva `pub_institucional.0018` aplicada somente em testes;
aplicação no principal depende de autorização específica, solicitada à parte.
Sem fallback silencioso para manutenção sem evento. O inicializador continua
fora desta fronteira e pode sobrescrever visões existentes; não usá-lo após a
ativação da trilha antes da adequação própria. Código do comando não alterado,
execução somente pelos testes existentes, não no principal. Consulta de eventos,
escritores privilegiados e retenção operacional continuam pendentes. Ver o
[contrato e evidências](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md).

## Vigésimo segundo incremento — inicializador de visões sem sobrescrita (11/12/2026)

O teste inicial reproduziu o risco do `update_or_create`: uma visão do gestor
inativa e personalizada teve nome, descrição, escopo, ativação e timestamp
substituídos pelos padrões do seed. Corrigida apenas a inicialização editorial,
sem refatorar ou ampliar o caminho legado de composição dos recursos IAM.

`get_or_create` preserva integralmente visões existentes, inclusive seleção,
autoria e versão. Cada ausente efetivamente criada recebe evento de inclusão
na mesma transação, origem `INICIALIZACAO`, nome explícito
`Sistema: semear_publicacoes` e ID de usuário nulo, sem criar usuário fictício.
Log técnico pós-commit reutiliza o mecanismo anterior e identifica a origem.
A saída do comando informa criadas/preservadas; não há opção de resetar a
configuração do gestor, criar eventos retroativos ou usar ator de sistema via
API. Edição HTTP posterior encadeia normalmente as versões auditadas.

**837 testes aprovados em 106,09 s** na regressão ampliada, incluindo
**75 dirigidos** de inicialização/auditoria/atomicidade/congelamento. Destes,
12 pertencem à matriz do inicializador. Não somar contagens. Comando:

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

Banco exclusivo `test_gpp_plataform`, trava da suíte respeitada. A primeira
tentativa no executor restrito falhou na conexão, antes das asserções; a
repetição com acesso autorizado ao banco reproduziu o defeito e validou a
correção. Duas conexões concorrentes reais foram usadas para a inicialização,
confirmando a espera da segunda pela primeira com `pg_blocking_pids`, seguida
de três visões/três eventos, sem duplicação. Falha Python/SQL após o segundo
evento desfez também recursos IAM e callbacks da transação; falha do log não
removeu eventos confirmados. Registros legados não receberam história fictícia.

Django `check`, coerência de modelos e `migrate --check` aprovados em conexão
somente leitura ao banco de testes; nenhuma migração adicional gerada.
OpenAPI aprovado, com os nove avisos conhecidos de enums e zero erros.
Flake8 de apps/common aprovado; Pylint dos quatro arquivos envolvidos 10,00/10.
O recorte HTTP permanece sujeito à identidade IAM e aos controles anteriores.

### Revalidação global após o incremento 22

Suíte completa: **3.153 aprovados, dois skips opt-in e 20 avisos em
1.202,94 s**. Cobertura de linhas/ramos **90,17%**, acima dos 80% do CI.
Os avisos são `DeprecationWarning` de `fork()` em processo multithread
nos ensaios existentes; não foram suprimidos nem tratados como falhas de
domínio. Essa execução inclui a regressão proporcional acima, não se soma a
ela e substitui apenas a medição local do código atual, não os gates operacionais.

```bash
COVERAGE_FILE=/tmp/gpp-inicializador-20261211-final.coverage \
  .venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --cov=apps --cov=common \
  --cov-report=term:skip-covered --cov-fail-under=80 --maxfail=3
```

O arquivo de cobertura separado evita agregar os artefatos antigos do
worktree. Pylint global de `apps`: **9,98/10**, com os apontamentos de
complexidade/imports já existentes; quatro arquivos deste recorte: **10/10**.
Flake8 de `apps common`, `pip check`, 156 links locais e `git diff --check`
aprovados. A verificação dos nomes dos arquivos abertos não encontrou `.env`,
backup, chave ou log entre eles; não equivale a uma nova varredura de conteúdo
ou histórico com scanner de segredos. Auditoria de vulnerabilidades e scanners
de segurança/CI remoto não foram reexecutados nesta entrega.

Sem execução do seed ou aplicação da `0018` no principal, nova rota/payload,
mudança de frontend, segredo, configuração operacional, ativação ou publicação
Git. A migração pendente e os demais gates não são encerrados por esta prova.
Ver o [contrato atualizado](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md).

## Implantação autorizada da auditoria de visões — 11/12/2026

Autorizada e aplicada exclusivamente `pub_institucional.0018` em
`gpp_plataform`, com backup completo custom de 1.339.617 bytes, catálogo
validado e checksum reconferido. Mesma instância PostgreSQL 18.1 confirmada
entre os clientes WSL/Windows, sem alterar rede ou `pg_hba.conf`.
Trava/timeouts/plano exato preservaram a fronteira da operação autorizada.

Plano global vazio, `check`/`migrate --check` aprovados; tabela de auditoria
vazia, sem FKs, com os índices esperados. Contagens/hashes das 27 tabelas
anteriores de Publicações preservados. Sem teste de negócio/seed no principal,
restart, ativação de perfil, restauração ou rollback DDL. Este registro
substitui apenas a pendência de implantação dos incrementos 21/22, sem apagar
as evidências históricas; [detalhes e backup](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md#9-aplicação-autorizada-da-0018--11122026).

## Vigésimo terceiro incremento — inventário atual e guarda de mutações (11/12/2026)

Reconciliado o universo do router: **81 combinações método/ação**, sendo
58 Carga e 23 Publicações. As 80 do registro inicial são históricas; a inclusão
em lote foi adicionada depois e já participava da matriz dinâmica de negativas.
Não foi descoberta uma rota sem guarda IAM: a divergência era do inventário
documental, não uma prova de autorização omitida no código.

Criado [inventário executável de testes](../../apps/accounts/tests/test_inventario_mutacoes_dominios.py)
com 16 grupos e métodos/ações explícitos, referências de teste, trilhas e
limites. Testa igualdade com as rotas reais, guarda IAM e permissão técnica
existente de cada operação. Detecta novas APIViews mutáveis fora do router;
protege também a superfície pública contra mutação HTTP e dependência IAM.
Não introduz acesso entre apps no runtime nem um novo autorizador.

Calibrado com adição/remoção sintética e APIView POST não classificada: as
três situações são reprovadas pela guarda. GET que inicializa preferência é
exceção conhecida, explicitamente acompanhado; HEAD automático do DRF é
normalizado para que uma leitura anterior não faça o teste depender da ordem.
Referência de arquivo é conferida por existência/testes coletáveis, não aceita
como prova suficiente de comportamento por simples presença.

Rodada inicial **284 aprovações** (41 guardas/calibrações + 243 negativas).
Revalidação final **414 aprovações em 28,68 s**, incluindo a inicial e
produtores/trilha IAM, consumidores Carga/Ações, E-Flow/apresentação e API
pública. Não somar. Banco exclusivo `test_gpp_plataform`, sob a trava da suíte;
transporte e fontes externas substituídos, sem novo ensaio de rede/PRODEST.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/pub_institucional/tests/test_api_publica.py \
  apps/pub_institucional/tests/test_permissoes_apresentacao.py \
  apps/pub_institucional/tests/test_eflow.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py
```

Pylint do novo teste **10/10**; Flake8 de apps/common, `git diff --check`
e checks Django/modelos/migrações aprovados em leitura do banco de testes.
Links locais dos seis documentos desta rodada: **164 verificados**, nenhum inexistente.
Sem nova migração, alteração de fonte funcional, DTO ou regra de autorização.
A suíte global anterior de 3.153/90,17% não foi reexecutada após essa adição
de testes e não é promovida a nova medição de cobertura.

A [matriz atual FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md) separa
referências consolidadas das lacunas reais: correlação/auditoria de negativas
por objeto, escritores automáticos/privilegiados, início sem conclusão após
falha contínua/queda e limites específicos de transições/concorrência. O
aprendizado de cargos já é atômico com a resolução; sua trilha independente
é o próximo escritor concreto a revisar, sem confundir isso com concluir lotação.
Não se fecha FEC-01 por haver uma linha para cada rota.

Aplicação da `0018` no principal pertence à autorização/registro anteriores;
este incremento de testes não executou seed, manutenção de negócio, restart,
ativação, provisionamento, frontend, commit ou push.

## Vigésimo quarto incremento — trilha do aprendizado humano de cargos (11/12/2026)

**PUB-011/PUB-022; FEC-01 parcial.** Revisado o escritor concreto
`learn_position_resolution`, chamado pela resolução humana de críticas.
Dois testes HTTP reproduziram a lacuna antes da correção: a resolução retornava
200, mas nenhum evento independente descrevia as alterações no catálogo.

Reutilizada a tabela de manutenção de Carga, sem novo modelo/migração ou
signal: inclusão/confirmação de referência, vínculo global da variação e
inclusão/reassociação/reativação de mapeamento por patriarca. Ações específicas
`APRENDIZADO_INCLUSAO`/`APRENDIZADO_ALTERACAO` distinguem o escritor dos CRUDs.
Snapshots seguem a allowlist existente, com ator autorizado e correlação HTTP
validada; ausência/valor inválido gera um UUID compartilhado pelos eventos do
mesmo aprendizado. Não copiar CPF, nome de servidor, cookie ou payload da linha.

Referências/variações são recarregadas sob lock, com variações ordenadas por PK;
mapeamentos existentes são bloqueados. Serviço possui transação aninhável,
preservando a transação da resolução e rollback também na chamada direta.
Falha de evento desfaz os efeitos locais; log técnico somente após commit.
Criador original é preservado. Projeção inalterada não inventa manutenção;
`ResolucaoValidacao` continua registrando a decisão e o estado das linhas.
Critérios funcionais de memorização/sugestão e precedência global/local não
foram alterados, nem foi concluída a funcionalidade de lotação.

**Validação final: 873 aprovados em 186,23 s**, incluindo os **27 novos**
cenários. Banco exclusivo `test_gpp_plataform`, respeitando a trava da suíte.
Cobertura dirigida: três decisões humanas nos dois escopos, inclusão de
referência, confirmação/reassociação/reativação, preservação de criador,
correlação válida/inválida, objeto desatualizado, ausência de memorização e
ausência de alteração efetiva, falhas Python/SQL após cada tipo de evento,
rollback da resolução, chamada direta atômica e log pós-commit com redação.
Duas disputas entre chamadas do serviço usam conexões PostgreSQL reais:
segundo escritor observado aguardando `Lock` em `pg_stat_activity`; cadeia
`segundo.antes == primeiro.depois` e autoria de ambos preservadas.
Não equivalem a toda disputa entre CRUD, importação e resolução HTTP.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/carga_org_lot/tests/test_auditoria_aprendizado_cargos.py \
  apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py \
  apps/carga_org_lot/tests/test_cargos.py \
  apps/carga_org_lot/tests/test_auditoria_manutencao.py \
  apps/carga_org_lot/tests/test_atomicidade_catalogos_legados.py \
  apps/carga_org_lot/tests/test_atomicidade_importacoes.py \
  apps/carga_org_lot/tests/test_views_importacao_lotacao.py \
  apps/carga_org_lot/tests/test_views_importacao_lotacao_validacao.py \
  apps/carga_org_lot/tests/test_views_importacao_validacao.py \
  apps/carga_org_lot/tests/test_views_consultas_lotacao.py \
  apps/carga_org_lot/tests/test_atomicidade_cadastros_lotacao.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py
```

Na preparação, a injeção inicial da falha de auditoria na chamada direta
interceptava `objects.create`, mas a gravação usa `using(...).create`.
Corrigido o teste para interceptar o `save` efetivo, sem enfraquecer asserções.
Uma tentativa de comando usou nome inexistente de arquivo de revisão e não
executou testes; o comando acima é a rodada final efetivamente concluída.

`check`, `makemigrations --check --dry-run` e `migrate --check` aprovados em
conexão **somente leitura** ao banco de testes. OpenAPI validado: zero erros,
nove avisos conhecidos de enums. Pylint dos arquivos alterados, exceto o
resolvedor legado, **10/10**; incluindo `lotacao_review.py`, **9,97/10**, com
três avisos de complexidade nesse resolvedor (locais/ramos/instruções), sem
erros ou avisos novos no serviço de cargos/testes. Flake8 de apps/common,
`pip check` e `git diff --check` aprovados. Links locais dos seis documentos
revisados: **170 conferidos, nenhum inexistente**. Não houve nova medição
global de cobertura nem auditoria atualizada de vulnerabilidades.

IAM/transporte externo são substituídos nessa regressão; não houve chamada
PRODEST, manutenção no banco principal, nova migração, provisionamento,
reinício, ativação, frontend, commit ou push. Escritores de observação e
classificação automática durante importação, ORM/admin/SQL, tentativas negadas
por objeto e falha contínua mantêm os limites da
[matriz FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md).

## Vigésimo quinto incremento — auditoria da observação de cargos na importação (11/12/2026)

**PUB-011/PUB-022; FEC-01 parcial.** Classificado o escritor automático
`analyze_imported_positions`: cria variações/referências observadas, registra
ocorrências por importação, deriva contadores e classifica o vínculo/status.
Os primeiros dois cenários HTTP reproduziram a ausência de eventos independentes
antes da correção (zero eventos, em vez dos três esperados).

Reutilizada a tabela de manutenção, sem migração ou nova relação entre schemas.
Projeção de ocorrência acrescentada à allowlist: IDs lógicos, quantidade e
localizações de aba/linha. Ações `IMPORTACAO_INCLUSAO`/`IMPORTACAO_ALTERACAO`
distinguem observação de aprendizado humano, que mantém suas próprias ações.
Referência observada nova continua `NOVO`; a trilha não a aprova automaticamente.
Variação recebe snapshot anterior e final da análise, sem estados transitórios
ou evento fictício quando a projeção não muda. Contadores continuam derivados
das ocorrências, não são tratados como manutenção manual do catálogo.

Análise tem transação aninhável e participa da transação já existente de upload/
adição. Falha em qualquer evento desfaz arquivo, itens, catálogo e ocorrências;
falha de resposta HTTP também foi exercitada. Autor vem dos dados auditáveis
validados, nunca dos IDs de autor enviados pelo navegador. Correlação HTTP é
encaminhada pelo serializer, com UUID local único por análise se inválida/ausente.
Sem CPF, nome de servidor, cookie, arquivo ou linha integral nos snapshots/logs.
Reanálise preserva criador e não duplica eventos quando não há mudança.

Variações existentes são bloqueadas por PK e chaves novas processadas em ordem
estável; aprendizado humano agora bloqueia variações antes de referências,
compatibilizando a ordem desses escritores. Uma disputa real entre confirmação
e reanálise comprova espera em `pg_stat_activity`, confirmação preservada e
ausência de alteração automática fictícia. Não é prova universal contra deadlock
com SQL privilegiado, todos os CRUDs ou toda combinação de imports concorrentes.

Rodada dirigida: **46 aprovados em 16,62 s**, incluindo **19 novos** cenários.
Inclui as 27 provas do aprendizado humano, agora filtrando seus eventos por
origem, sem apagar/ignorar a evidência automática produzida pelas fixtures.
Teste de retenção confirma evento sobrevivendo à remoção ORM da ocorrência;
a API continua recusando DELETE de importação vinculada a conjunto com 400.
O teste inicial de exclusão foi corrigido para preservar essa regra histórica,
não para liberar uma exclusão de lotação.

Regressão ampliada concluída: **963 aprovados em 214,61 s**, incluindo os 46
dirigidos e as matrizes de importação/revisão, exclusão auditada, catálogos,
fronteiras estáticas/dinâmicas entre domínios e inventário/negativas IAM dos
dois domínios. Não somar às rodadas anteriores; não é nova cobertura global.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/carga_org_lot/tests/test_auditoria_observacao_cargos.py \
  apps/carga_org_lot/tests/test_auditoria_aprendizado_cargos.py \
  apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py \
  apps/carga_org_lot/tests/test_cargos.py \
  apps/carga_org_lot/tests/test_auditoria_manutencao.py \
  apps/carga_org_lot/tests/test_atomicidade_catalogos_legados.py \
  apps/carga_org_lot/tests/test_atomicidade_importacoes.py \
  apps/carga_org_lot/tests/test_views_importacao_lotacao.py \
  apps/carga_org_lot/tests/test_views_importacao_lotacao_validacao.py \
  apps/carga_org_lot/tests/test_views_importacao_validacao.py \
  apps/carga_org_lot/tests/test_views_consultas_lotacao.py \
  apps/carga_org_lot/tests/test_atomicidade_cadastros_lotacao.py \
  apps/carga_org_lot/tests/test_auditoria_exclusao_importacoes.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

Banco exclusivo `test_gpp_plataform`; IAM e fontes externas substituídos.
Checks finais em conexão somente leitura de testes: Django `check`, coerência
dos modelos e `migrate --check` aprovados; OpenAPI com zero erros e nove avisos
conhecidos de enums. Pylint de serviços/testes alterados **10/10**; incluindo o
serializer legado de importações, **9,96/10**, com cinco avisos de tamanho/
complexidade nesse módulo, sem erro. Flake8 apps/common, `pip check` e
`git diff --check` aprovados; **176 links locais conferidos**, nenhum inexistente.
Sem nova auditoria de vulnerabilidades/segredos, CI remoto ou cobertura global.
Nenhuma operação de negócio no principal, chamada PRODEST, nova migração,
provisionamento, reinício, ativação, frontend, commit ou push.
Tentativas por objeto, falha contínua e gates operacionais conservam os limites
da [matriz FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md).

## Vigésimo sexto incremento — contexto seguro das tentativas rejeitadas (11/12/2026)

**PUB-011/PUB-022; FEC-01 parcial.** A revisão encontrou no handler DRF
compartilhado a cópia de `request.path` e do texto livre de `PermissionDenied`.
Dois testes reproduziram a exposição de valores sintéticos no log antes da
correção. O handler agora emite contexto mínimo por allowlist, sem caminho,
query, corpo, cookie, nome de pessoa ou texto da exceção.

Mecanismo em `common` não importa modelos/serviços das apps e não consulta
IAM ou banco para enriquecer uma negativa. Integração na mesma entrega em
Carga, Publicações, Ações PNGI e Portal autenticado; API pública permanece
sem sessão/IAM. Hook de objeto acompanha a busca/filtro normal do DRF:
label/PK somente de modelo já carregado, antes da permissão por objeto.
Objeto localizado **não** significa autorizado. Negação inicial mantém alvo
indisponível, sem confirmar PK informado em corpo/URL nem fabricar usuário.

Os três consumidores usam uma correlação validada por request, inclusive
sem header, encaminhada ao IAM e reaproveitada no handler. Não muda o JSON
interno v1, política, escopo, permissão, resposta pública ou envelope de erro.
Mantidos os prefixos técnicos 401/403; `evento=API_TENTATIVA_REJEITADA` distingue
sessão, acesso negado, CSRF e IAM indisponível. Exceção CSRF específica conserva
a mensagem e o status HTTP, sem copiar sua causa livre ao log.

**29 novos testes** cobrem redação, causa, ausência de identidade, correlação
por request, metadados desconhecidos, zero consultas de enriquecimento,
objeto negado localizado no ORM, projeção UUID, instância não persistida,
falha de logger sem alterar a negativa e guardas/CSRF reais dos três domínios.
Teste sintético de objeto não define nova política de propriedade para apps.
Transporte IAM é substituído; não é um novo ensaio de falha em rede.

Regressão principal: **614 aprovados em 36,96 s**, incluindo os 29 novos.
Banco exclusivo `test_gpp_plataform`, sob a trava da suíte. Contém trilha IAM,
81 mutações × negativas, consumidores, sessões/CSRF local, Portal, Ações PNGI,
API pública e fronteiras entre apps; não equivale a cobertura global nova.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  common/tests/test_rastreabilidade_negativas.py \
  common/tests/test_cliente_iam.py common/tests/test_mixins_coverage.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_auth_security.py \
  apps/accounts/tests/test_auth_session.py \
  apps/accounts/tests/test_auth_aplicacoes.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/acoes_pngi/tests/test_views_coverage.py \
  apps/portal/tests/test_views.py \
  apps/pub_institucional/tests/test_api_publica.py \
  apps/pub_institucional/tests/test_permissoes_apresentacao.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

Complemento positivo/rollback: **440 aprovados em 80,52 s**. Não somar às 614
aprovações, pois há sobreposição (inclusive os 29 novos testes).

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  apps/carga_org_lot/tests/test_auditoria_manutencao.py \
  apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py \
  apps/carga_org_lot/tests/test_auditoria_aprendizado_cargos.py \
  apps/pub_institucional/tests/test_auditoria_visoes.py \
  apps/pub_institucional/tests/test_atomicidade_publicacoes.py \
  apps/pub_institucional/tests/test_publicacoes.py \
  common/tests/test_rastreabilidade_negativas.py
```

Não cria tabela/migração nem transforma log técnico em auditoria independente
de todas as tentativas.
Checks finais: Django `check`, `makemigrations --check --dry-run` e
`migrate --check` aprovados em conexão somente leitura ao banco de testes.
OpenAPI validado com zero erros e nove avisos conhecidos de enums. Pylint
dos arquivos de código/testes envolvidos: **10/10**; Flake8 apps/common,
`pip check` e `git diff --check` aprovados. **184 links locais conferidos**
nos sete documentos desta rodada, nenhum inexistente. Sem nova suíte global,
cobertura, auditoria de vulnerabilidades/segredos ou CI remoto.
Persistência fora do rollback, retenção/consulta, perda de logs e cobertura
pré-DRF continuam explícitas no
[contrato e limites](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md).
Sem manutenção no banco principal, chamada PRODEST, flags, credenciais,
frontend, reinício/ativação, commit ou push.

## Vigésimo sétimo incremento — journal JSON local por aplicação (14/12/2026)

PUB-011/PUB-022, FEC-01. Revisados logger rotativo, projeção de negativas,
auditorias transacionais e mecanismos locais de arquivos/locks antes de criar
o [journal em common](BACKEND_JORNAL_LOCAL.md). JSON foi escolhido em vez de
TXT/JSONL: um evento versionado por arquivo, publicação sem sobrescrita,
diretórios privados por app e nenhuma dependência de ORM/IAM/Redis/Celery.
Não houve movimento de regras para core ou mudança de autorização.

O handler DRF usa o gravador síncrono; a interface async compartilha o mesmo
adaptador e confirma após sincronização de conteúdo/diretório, com até dois
threads e oito submissões pendentes por processo. Não há fire-and-forget ou
sucesso por entrada na fila em RAM. Configuração vazia, sem ativação ou criação
de diretório operacional. Falhas não mudam a negativa nem repetem mutação.

Provas proporcionais finais: **666 aprovados em 40,61 s**, incluindo 48 novos testes
de journal e quatro novos casos de integração/falha do adaptador, além dos
testes existentes ampliados das três guardas reais. As 52 inclusões não são
somadas às 666; não é nova suíte global/cobertura.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  common/tests/test_jornal_local.py \
  common/tests/test_rastreabilidade_negativas.py \
  common/tests/test_cliente_iam.py common/tests/test_mixins_coverage.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_auth_security.py \
  apps/accounts/tests/test_auth_session.py \
  apps/accounts/tests/test_auth_aplicacoes.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/acoes_pngi/tests/test_views_coverage.py \
  apps/portal/tests/test_views.py \
  apps/pub_institucional/tests/test_api_publica.py \
  apps/pub_institucional/tests/test_permissoes_apresentacao.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

Banco exclusivo `test_gpp_plataform`; filesystem descartável das fixtures.
Cobertos: gravação sem consultas, sobrevivência a rollback SQL real, formatos
e campos restritos, cópia imutável, permissões/symlinks, cotas incluindo órfãos,
lock ocupado, escrita parcial/zero, falha de disco/logger/fsync e ausência de
sobrescrita. Quatro processos independentes gravaram 32 JSONs completos.
Um subprocesso interrompido por SIGKILL deixou somente pendente parcial;
gravação seguinte preservou a evidência e funcionou. Não é ensaio de falta de
energia no disco operacional ou de todos os pontos possíveis de interrupção.

Executor async exercitado com saturação, loop responsivo, cancelamento em voo
e confirmação após escrita. Não prova shutdown de todos os servidores ou
broker; o mecanismo deliberadamente não usa broker. Guardas reais de Carga,
Publicações e Ações conservaram `401/403/503` e correlação nos JSONs, usando
transporte IAM simulado, não indisponibilidade de rede real. API pública e
Portal participaram da regressão, sem nova dependência de autenticação pública.

A primeira execução confinada não alcançou PostgreSQL; repetida com permissão
de rede do executor. Depois corrigida marca de banco no teste de zero consultas;
rodada dirigida passou com 73 casos antes da ampliação. A guarda dos checks
também recusou conexão sem readonly efetivo: `PGOPTIONS` não prevalecia sobre
`OPTIONS.options` do projeto. Repetidos com readonly explícito somente na
configuração em memória do processo de verificação, nunca no settings salvo.

Checks Django, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
aprovados em conexão somente leitura de `test_gpp_plataform`; zero erros e
nove avisos conhecidos de enums no schema. Pylint dos cinco arquivos de
código/testes envolvidos: **10/10**. Flake8 apps/common e base settings,
`pip check` e `git diff --check` aprovados. **190 links locais conferidos** nos
sete documentos afetados, nenhum inexistente. Flake8 ausente na .venv foi usado
em ambiente temporário isolado, sem mudar dependências do projeto.

Sem migração nova, manutenção no principal, credencial/.env, chamada PRODEST,
frontend, flags ativas, restart, commit/push ou Monitor. Retenção, consulta,
procedimento de recuperação/alerta, ativação e captura pré-DRF permanecem
pendentes; arquivos locais não são WORM, backup institucional ou gate concluído.

### Revalidação antes da publicação Git autorizada — 14/12/2026

Revisados os 64 arquivos acumulados dos incrementos: exclusão lógica IAM,
visões/auditoria, cargos/importações, rastreabilidade e journal, sem artefatos
de runtime, `.env`, logs, backups ou arquivos do frontend. Branch remota
confirmada ancestral da local por fetch; sem reescrita de histórico.

Regressão proporcional ampliada: **915 aprovados em 96,38 s**, incluindo as
suítes do incremento 27 e de exclusão lógica, aprendizado/observação de cargos,
atomicidade de importação/revisão e visões, concorrência editorial,
inicialização e coleta mensal. Não somar às 666 anteriores; não substitui
suíte global/cobertura, CI, integração externa ou aceite operacional.

Checks/modelos/plano de migração e OpenAPI repetidos em conexão somente leitura
de `test_gpp_plataform`, aprovados com os nove avisos conhecidos de enums.
Flake8 apps/common/base settings aprovado; Pylint das 47 fontes alteradas/novas
com **9,99/10**, atendendo ao limiar configurado, com dez avisos de
complexidade/tamanho nos módulos legados. `git diff --check` aprovado.

Scanner local detect-secrets 1.5.0, sem verificação em rede, examinou os 64
arquivos completos: três candidatos classificados como senha de fixture,
descrição textual OpenAPI preexistente e exemplo de senha da documentação.
Sem segredo operacional novo identificado; isso não é varredura de todo o
histórico, Gitleaks/CI ou auditoria de vulnerabilidades. Scanner/ferramentas
foram usados em ambiente temporário, sem alterar dependências do projeto.

Publicação autorizada somente da branch de trabalho, sem PR/merge/tag/release,
ativação, frontend, migração adicional ou manutenção no principal.

## Vigésimo oitavo incremento — inspeção local somente leitura do journal (14/12/2026)

PUB-011/PUB-022, FEC-01. Após publicação autorizada do acumulado em
`aa2ea4eeb3b926abe5beed0e611afdd3b2fe4af0`, confirmado no remoto e com worktree
limpo naquele marco, retomada a consulta técnica do journal. Esse commit não
inclui este incremento posterior. Não houve PR, merge, tag ou release.

Implementados serviço em common e comando `inspecionar_jornal_local`, com
resumo JSON e detalhe/exportação explícitos para stdout, filtros por app,
correlação e UUID, limites de saída/varredura e ordenação por instante UTC/ID.
Consulta app configurada com writer desligado sem reativá-lo. Não usa banco,
IAM/broker ou checks de migração; não cria endpoint de auditoria nem privilégio
HTTP novo. O UID técnico do processo e contagens ficam no logger existente,
sem eventos/filtros, sem alegar identidade IAM ou trilha durável desse acesso.

Leitura privada, sem criar lock ou alterar/remover/promover arquivos. Valida
encoding UTF-8, versão, identidade arquivo/app, data e allowlist do mesmo DTO;
rejeita chaves duplicadas e JSON inválido/profundo, tipos especiais, links e
permissões inadequadas. Pendentes e nomes desconhecidos não são abertos.
Saída inválida nunca inclui conteúdo bruto. Quota interrompendo a varredura,
pendentes e inválidos tornam `requer_conferencia` verdadeiro; inspeção não é
snapshot atômico, comprovante de fsync anterior ou garantia contra adulteração.

**950 testes aprovados em 96,14 s**, incluindo **35 novos** de consulta;
os novos não são somados ao total. Regressão anterior deste incremento passou
com 948, antes dos dois casos adicionais de encoding/profundidade. Esses totais
se sobrepõem aos 915 da preparação do commit e às rodadas anteriores.

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  common/tests/test_consulta_jornal.py common/tests/test_jornal_local.py \
  common/tests/test_rastreabilidade_negativas.py \
  common/tests/test_cliente_iam.py common/tests/test_mixins_coverage.py \
  apps/accounts/tests/test_trilha_decisoes_iam.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_auth_security.py \
  apps/accounts/tests/test_auth_session.py \
  apps/accounts/tests/test_auth_aplicacoes.py \
  apps/accounts/tests/test_exclusao_usuario.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/carga_org_lot/tests/test_auditoria_aprendizado_cargos.py \
  apps/carga_org_lot/tests/test_auditoria_observacao_cargos.py \
  apps/carga_org_lot/tests/test_atomicidade_importacoes.py \
  apps/carga_org_lot/tests/test_atomicidade_revisao_lotacao.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/acoes_pngi/tests/test_views_coverage.py apps/portal/tests/test_views.py \
  apps/pub_institucional/tests/test_api_publica.py \
  apps/pub_institucional/tests/test_permissoes_apresentacao.py \
  apps/pub_institucional/tests/test_auditoria_visoes.py \
  apps/pub_institucional/tests/test_atomicidade_visoes.py \
  apps/pub_institucional/tests/test_concorrencia_congelamento_visoes.py \
  apps/pub_institucional/tests/test_recursos_funcionais.py \
  apps/pub_institucional/tests/test_edocs_mensal.py \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py
```

Banco exclusivo `test_gpp_plataform`; diretórios/arquivos sintéticos de fixtures.
Zero consultas no serviço de leitura, sem escrita explícita, preservando hashes,
mtime, inode e permissões dos artefatos. Cobertos modo desligado/vazio, filtros,
ordenação/limites, JSON/campos/identidade inválidos, pendentes, symlink, FIFO,
hardlink, permissões e comando de resumo/detalhe/erro redigido. Não houve
consulta do journal operacional nem aceite de recuperação/backup/disco real.

Checks Django, coerência dos modelos/migrações e OpenAPI aprovados em conexão
somente leitura do banco de testes, com zero erros e nove avisos conhecidos
de enums. Pylint dos cinco arquivos envolvidos **10/10**, Flake8 apps/common
e base settings, `pip check` e `git diff --check` aprovados. Sem suíte global,
medição de cobertura, auditoria de vulnerabilidades ou CI remoto desta versão.

Conferidos **194 links locais** nos sete documentos compartilhados afetados,
nenhum inexistente. Scanner detect-secrets local, sem verificação em rede,
examinou os **14 arquivos** da continuação, sem candidatos. Não é varredura
do histórico, Gitleaks ou scanner completo do repositório.

O novo código permanece local após o commit/push anterior. Configuração vazia,
sem ativação, alteração de `.env`, migração, principal, frontend, PRODEST ou
Monitor. Não há expurgo/recuperação automática ou prazo de retenção escolhido;
consulta HTTP e governança de acesso/arquivamento seguem seus gates próprios.
Contrato, exemplos e limites em [journal local](BACKEND_JORNAL_LOCAL.md#7-inspeção-local-somente-leitura--incremento-28-14122026).

## Vigésimo nono incremento — filtros da pesquisa local por aplicação (14/12/2026)

PUB-011/PUB-022, FEC-01. Autorizada a ampliação da inspeção local do incremento
28: aplicação obrigatória, datas e horas independentes, atividade/tipo exatos
e busca literal no JSON validado. Implementado `FiltrosPesquisaJornal` em
common e integrado ao serviço/CLI existentes, sem acesso entre domínios,
ORM, IAM ou broker. Não cria API/tela, configuração operacional ou ativação.

Filtros combinados por AND, inclusive com correlação e UUID. Datas ISO e horas
locais inclusivas usam `America/Sao_Paulo` com regras IANA; o intervalo de
horas repete em cada dia, sem regravar timestamps UTC. Limite final em minuto
ou segundo inclui toda a unidade informada. Intervalos invertidos e janela
noturna atravessando meia-noite são recusados, não reinterpretados.
Atividade/tipo são códigos exatos; texto usa contém/casefold sobre chaves e
valores canônicos, até 200 caracteres imprimíveis, sem regex/SQL/wildcards.
Filtros não são copiados ao log/recibo. Segredos não devem ser argumentos CLI.

**997 testes aprovados em 94,02 s**, incluindo **47 novos** de pesquisa.
Executado o mesmo comando de regressão do incremento 28, acrescentando
`common/tests/test_pesquisa_jornal.py`. Os 950 anteriores não são somados:
foram reexecutados junto aos novos, em `test_gpp_plataform`. Abrange IAM,
Carga, Publicações, Ações PNGI, Portal, fronteiras e os mecanismos comuns.
Não é suíte global, medição de cobertura, CI remoto ou ensaio operacional.

Recorte dirigido: **163 aprovados em 3,09 s**, sobreposto à regressão acima:

```bash
.venv/bin/python -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --no-cov --maxfail=3 \
  common/tests/test_pesquisa_jornal.py common/tests/test_consulta_jornal.py \
  common/tests/test_jornal_local.py common/tests/test_rastreabilidade_negativas.py
```

Casos novos comprovam limites de dia UTC/local, hora repetida entre dias,
precisão inclusiva, limites abertos, combinação AND/UUID, isolamento entre duas
apps, ordenação/limite após filtrar, texto literal sem diferenciação de caixa,
impossibilidade de pesquisar/exportar conteúdo inválido/pendente, rejeição de
filtros malformados e preservação dos bytes persistidos. Horário de verão
histórico demonstra uso de IANA, não UTC−3 fixo. Ausência de fuso falha antes
da varredura; extremo de data irrepresentável falha explicitamente, sem falso
resultado completo. Comando exercitado com opções combinadas e erro redigido.
Dados e diretórios sintéticos; journal operacional não foi consultado.

`check`, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
aprovados, com guarda de banco `test_gpp_plataform` e transação somente leitura.
Schema: zero erros e nove avisos conhecidos de nomes de enums, sem novo
contrato HTTP. Pylint dos quatro arquivos desta ampliação **10/10**;
Flake8 apps/common/base settings, `pip check` e `git diff --check` aprovados.
Links locais dos documentos compartilhados conferidos sem inexistentes.
Detect-secrets local examinou os **16 arquivos** da continuação com
`--no-verify`, sem candidatos; não é auditoria de dependências vulneráveis,
varredura de histórico ou certificação completa do repositório.

Mantidos os limites de varredura/saída, conferência de pendentes/inválidos,
acesso pelo usuário SO/settings e falta de snapshot atômico/WORM. FEC-01
continua parcial; retenção, governança, consulta HTTP, recuperação de pendentes
e ativação seguem separados. Sem alteração de `.env`, banco principal,
frontend, migração, PRODEST, Monitor ou nova publicação Git. Semântica e
exemplos no [contrato de pesquisa](BACKEND_JORNAL_LOCAL.md#8-pesquisa-por-data-hora-atividade-e-texto--incremento-29-14122026).

## Trigésimo incremento — negativas Django antes do DRF (16/12/2026)

Continuação autorizada após a revalidação local FEC-02. Trabalho anterior
preservado no worktree; não houve commit/push, ativação ou alteração da demo.
Reproduzidas **três falhas** antes dos hooks: cookie dedicado inválido retornava
401, mas não havia evento no journal opt-in de Carga/Publicações/Ações.

Implementada a fachada pré-DRF no mesmo emissor de `common` usado pelo handler.
Sessão inválida, falta de autenticação/perfil, falta de guarda remota e CSRF
Django emitem contexto seguro sem nova consulta, payload ou objeto presumido.
Propriedade vem de constante/prefixo estático, não header/contexto não validado.
Somente negativa de autorização recebe ator já estabelecido; nos outros casos
fica indisponível. A view padrão CSRF/HTML é preservada pelo hook público do
Django; DRF mantém seu caminho, sem evento duplicado. Falta de guarda conserva
severidade ERROR. Ver o
[contrato e códigos](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md#ampliação-pré-drf--incremento-30-16122026).

**920 testes aprovados em 65,56 s**, incluindo os **54 novos** de
`apps/core/tests/test_rastreabilidade_pre_drf.py`. Destino `test_gpp_plataform`,
journal somente em pastas privadas descartáveis; sem API E-Docs/PRODEST real.
Comando na candidata Django 5.2.20, sem avaliar cobertura global:

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=5 \
  apps/core/tests common/tests \
  apps/accounts/tests/test_multi_cookie.py \
  apps/accounts/tests/test_auth_security.py \
  apps/accounts/tests/test_auth_session.py \
  apps/accounts/tests/test_auth_aplicacoes.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_decisao_interna_banco.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_decisao_acoes_interna.py \
  apps/carga_org_lot/test_identidade_http_iam.py \
  apps/carga_org_lot/test_permissoes_iam.py \
  apps/pub_institucional/tests/test_permissoes_iam.py \
  apps/pub_institucional/tests/test_api_publica.py \
  apps/acoes_pngi/tests/test_iam_remoto.py \
  apps/accounts/tests/test_isolamento_quatro_asgi_proxy.py::test_quatro_processos_falham_fechado_sem_iam_e_preservam_vitrine
```

Os 95 casos dirigidos anteriores estão incluídos nessa regressão, não somar.
As provas novas exercitam gates sem consultas adicionais, header/objeto/ator
forjados ignorados, limites de prefixo e correlação, mesmo JSON/cookie e HTML
CSRF, pipeline Django real, DRF real sem duplicação e API pública independente.
Logger quebrado ainda permite journal; falhas de disco/adaptador, inclusive
com logger quebrado, preservam a negativa e não executam a view. Configuração
desligada não inicia o gravador. O ensaio de quatro processos/proxy é real e
descartável; o transporte IAM dos testes unitários permanece simulado.

Django `check`, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
aprovados na candidata, com conexão de testes somente leitura verificada.
Schema: zero erros/nove avisos conhecidos. Pylint dos seis arquivos **10/10**;
Flake8 apps/common/settings/fronteira e `git diff --check` aprovados. Gitleaks
8.24.3 verificou o conteúdo integral dos seis Python, incluindo não rastreados,
sem achados e sem excluir pelo caminho de testes; limites históricos de
FEC-02 permanecem, sem nova auditoria universal ou CI remoto.

Suíte global de 3.406/90,45% pertence ao estado **anterior** a este incremento;
não foi reexecutada nem combinada com estes resultados proporcionais. Sem nova
migração, banco principal/histórico, atualização da `.venv`, frontend, Monitor,
ativação do journal ou mudança de contrato público. FEC-01 segue parcial por
proxy/demais caminhos, escritores privilegiados, falha contínua, operação e
retenção; não se afirma saneamento de todos os loggers do Django.

## Trigésimo primeiro incremento — manutenção e queda real do E-Flow (16/12/2026)

PUB-011/PUB-022; revisão dos escritores privilegiados suportados e da perda
do processo após início confirmado. Não altera lógica funcional, autorização,
schema ou API. A
[matriz FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md#5-escritores-de-manutenção-suportados--incremento-31-16122026)
classifica os sete comandos de Publicações e distingue o exportador legado,
manutenção auditada, bootstrap explícito e importação de snapshots. Não há
registro de modelos Carga/Publicações no Admin. Duas guardas exigem revisão
se comandos ou escritores Admin forem acrescentados aos domínios piloto;
não auditam SQL arbitrário ou os administradores IAM.

### Evidências executadas

- **Três testes novos com SIGKILL real**, em subprocessos próprios e banco
  `test_gpp_plataform`, antes do primeiro commit, após ele e antes do commit
  final. O serviço real é executado; hooks de teste só sinalizam a barreira.
  O pai observa o banco por outra conexão depois da morte do filho. Não
  interrompe serviços do usuário ou o servidor PostgreSQL.
- Início não confirmado não deixa snapshot. Início confirmado preserva CSV,
  tamanho, SHA-256 e auditoria/autoria, sem terminar a coleta artificialmente.
  Mesmo com linhas/perfis/evento final já escritos, o processamento não
  confirmado é desfeito. A seleção editorial ignora o snapshot incompleto e
  o comando de perfis não o recupera nem muda seu estado/eventos.
- **Três testes novos do comando municipal**: simulação sem qualquer mudança
  do cadastro/eventos; catálogo incompleto bloqueia o lote; falha na auditoria
  do segundo município desfaz inclusive a correção/evento do primeiro.
  Teste existente ampliado para repetir a aplicação sem mudar versão,
  timestamp ou criar evento artificial.
- **Duas novas guardas de inventário**: conjunto exato de comandos e ausência
  de cadastro Admin direto nos pilotos. São guardas de classificação, não
  provas funcionais de todo escritor privilegiado.

Regressão final: **811 aprovados em 95,37 s**, incluindo esses oito novos
casos, toda a suíte Publicações, fronteiras entre domínios e inventário/
negativas das 81 operações Carga/Publicações. Os 68 casos dirigidos anteriores
estão incluídos, não somar. Comando na candidata Django 5.2.20:

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=5 \
  apps/pub_institucional/tests \
  apps/core/tests/test_fronteiras_dominio.py \
  apps/core/tests/test_fronteiras_dinamicas.py \
  apps/accounts/tests/test_inventario_mutacoes_dominios.py \
  apps/accounts/tests/test_mutacoes_dominios_iam.py
```

Pylint dos quatro Python **10/10**, Flake8 e `git diff --check` aprovados.
Django `check`, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
aprovados com conexão somente leitura ao banco de testes: zero erros e os
nove avisos conhecidos de enums do schema. Gitleaks 8.24.3 examinou o conteúdo
integral dos quatro Python desta rodada, incluindo os não rastreados, sem
achados; não é nova varredura universal/histórica ou CI remoto.
Sem migração nova, banco principal/histórico, manutenção real IBGE/E-Docs,
frontend, alteração da `.venv`, ativação, commit ou push. Suíte global de
3.406/90,45% continua anterior aos incrementos 30/31, sem nova medição global.

### Limites e próximo gate

Não se demonstrou falha persistente do servidor PostgreSQL, recuperação
automática, reentrega Celery ou repetição segura de efeito PRODEST. Tempo
decorrido e ausência de evento final não bastam para distinguir requisição
lenta de importador morto. O contrato E-Flow ganhou inspeção pelos GETs
existentes, não um comando de encerramento/retry ou uma mudança silenciosa
do estado. FEC-01 permanece parcial nos recortes explicitados na matriz.
O próximo bloco planejado é qualificar artefatos reais para FEC-03 e sua
matriz de compatibilidade/retorno individual, mantendo dados/ativação no final.

## Pendências e interpretação

- Percorrer os demais endpoints mutáveis, classificando sucesso, validação,
  auditoria, negativa IAM, escopo de objeto e rollback; não inferir cobertura
  total pelo número de testes de regressão.
- Os incrementos acima registram efeitos/rollback de catálogos/coletas, workflow
  e dos seis endpoints de cadastro municipal/legado. O risco auxiliar apontado
  em 01/12 foi reproduzido/corrigido em 02/12 nos consumidores atuais de
  Publicações, sem modificar o autorizador/contrato IAM compartilhado. Isso
  não certifica todas as mutações de Carga ou cobertura irrestrita dos domínios;
  completar a matriz dos demais recursos, sem promover testes antigos a nova prova.
- Em visões editoriais, os incrementos 21/22 implementam a trilha de
  POST/PATCH e a inclusão inicial auditada, sem sobrescrever existentes.
  Não recriam versões anteriores, não cobrem SQL privilegiado e não resolvem
  retenção institucional. Implantação e escritores restantes
  precisam do tratamento próprio antes de fechar FEC-01/FEC-06.
- O sexto incremento acrescenta evidência de negativa/sessão inválida/falha no
  produtor IAM e do mapeamento HTTP de Carga/Publicações. Isso não completa a
  trilha de cada tentativa por objeto nem as negativas locais/CSRF. Preservar
  essa distinção e não registrar autorização inexistente como se fosse válida.
- Atomicidade é local: não torna IAM, banco e PRODEST uma transação distribuída,
  não permite repetir mutações após `502`, nem confirma cancelamento remoto.
- Concorrência editorial e dos cadastros foi exercitada nos casos descritos;
  não comprova todas as combinações de edição/revogação ou outras apps. Métricas/alertas e
  contrato de Monitor continuam nos gates próprios. Ações PNGI permanece
  coberta por regras compartilhadas, sem ser usada como modelo; sua lacuna
  de exclusões não foi resolvida aqui.

Neste incremento 22, banco operacional, credenciais, `.env`, frontend e
serviços em uso permaneceram inalterados. A aplicação autorizada de Accounts
no incremento 21 está registrada acima e não é anulada por esse limite.
Não houve ativação, push, tag ou release nesta entrega.
