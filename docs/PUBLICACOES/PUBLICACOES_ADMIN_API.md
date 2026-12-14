# API administrativa de Publicações Institucionais

**Base:** `/api/pub-institucional/`
**Autenticação:** sessão da aplicação `PUB_INSTITUCIONAL`
**Início da série histórica:** janeiro de 2024

## 1. Separação entre coleta e publicação

Coletas E-Docs e E-Flow são snapshots independentes e imutáveis. O indicador
`coletar_detalhes` controla apenas futuras chamadas detalhadas ao E-Docs. Cada
publicação escolhe suas visões, congela a lista de patriarcas, referencia as
coletas usadas e persiste o resultado calculado. Não existe flag `publicada`
na coleta porque um snapshot pode atender várias publicações e visões.

## 2. Recursos

| Método | Rota | Permissão | Finalidade |
|---|---|---|---|
| `GET/POST/PATCH` | `visoes-publicacao/` | `view_*` / `configurar_visao_publicacao` | Consulta e mantém filtros editoriais |
| `GET/POST` | `publicacoes/` | `view_publicacao` / `add_publicacao` | Lista ou cria rascunho |
| `GET` | `publicacoes/{uuid}/` | `view_publicacao` | Consulta versão e competência |
| `POST` | `publicacoes/{uuid}/secoes/` | `change_publicacao` | Associa visão e snapshot a um rascunho |
| `POST` | `publicacoes/{uuid}/recalcular/` | `calcular_publicacao` | Filtra, calcula e valida todas as seções |
| `POST` | `publicacoes/{uuid}/reabrir/` | `change_publicacao` | Retorna candidato validado ao rascunho |
| `POST` | `publicacoes/{uuid}/remover-secao/` | `change_publicacao` | Remove seção de um rascunho |
| `GET` | `publicacoes/{uuid}/previa/` | `visualizar_previa_publicacao` | Retorna o conteúdo exato com `private, no-store` |
| `POST` | `publicacoes/{uuid}/publicar/` | `publicar_publicacao` | Congela e publica com justificativa |
| `POST` | `publicacoes/{uuid}/substituir/` | `substituir_publicacao` | Abre uma nova versão em rascunho |
| `POST` | `publicacoes/{uuid}/revogar/` | `revogar_publicacao` | Revoga a vigente com justificativa |
| `GET` | `historico-publicacoes/` | `view_historicopublicacao` | Consulta auditoria append-only |

Listagem aceita `ano_referencia`, `mes_referencia`, `situacao`, `search` e
`ordering`. Toda representação de publicação devolve:

```json
{
  "ano_referencia": 2024,
  "mes_referencia": 1,
  "competencia": "2024-01",
  "versao": 1,
  "situacao": "RASCUNHO"
}
```

## 3. Visões iniciais

O seed cria:

- `MUNICIPIOS_EDOCS`: patriarcas ativos com código IBGE;
- `GERAL_EFLOW`: todas as definições do snapshot vigente;
- `MUNICIPIOS_EFLOW`: definições dos patriarcas com código IBGE.

O comando cria somente as visões ausentes, com evento de inclusão e origem
de sistema `INICIALIZACAO`, sem ID IAM fictício. As existentes são preservadas
integralmente, inclusive ativação, seleção, autoria, timestamps e versão.
Repetir o comando não é uma forma de manter/resetar visões nem gera auditoria
retroativa. A migração `0018` é pré-requisito da nova escrita auditada.

O escopo personalizado congela os IDs selecionados. No E-Flow, o filtro é
aplicado às linhas normalizadas antes do cálculo de totais, Top 5 e
percentuais. No E-Docs, a visão somente pode usar patriarcas presentes na
revisão bem-sucedida selecionada.

A manutenção de uma visão grava configuração, vínculos e autoria na mesma
transação. PATCH sem `patriarcas_ids` preserva a seleção; lista explicitamente
vazia em escopo `PERSONALIZADO` retorna `400` sem alteração. A autoria inicial
da configuração e dos vínculos retidos é preservada; vínculos novos recebem
o ator IAM atual. Campos de autoria e versão não são definidos pelo cliente.

No PATCH, a configuração é bloqueada no banco **antes** de carregar e validar
seus valores/seleções. Edições concorrentes da mesma visão são serializadas:
cada uma valida o estado confirmado pela anterior e incrementa a versão a
partir dele, preservando campos omitidos e a autoria dos vínculos retidos.
Não foi introduzido um token de versão obrigatório no pedido: se dois PATCHs
válidos alterarem o mesmo campo, prevalece o último executado sob esse lock.
Uma edição que encontrar a visão inativa continua sujeita à validação existente.

A transação de POST/PATCH também abrange a composição dos dados da resposta:
falha nessa etapa desfaz configuração, seleção, autoria e callbacks locais de
commit. Renderização posterior e entrega HTTP não fazem parte dessa garantia;
perder a resposta no transporte não permite presumir rollback ou repetir a
operação automaticamente. Leituras GET não adquirem o lock de edição.

POST/PATCH passam a registrar `EventoAuditoriaVisaoPublicacao` na mesma
transação: ator IAM, antes/depois, versões, delta e seleções incluídas/removidas.
A descrição é resumida por tamanho UTF-8/SHA-256, sem texto livre integral.
Falha no evento também reverte a manutenção; log técnico só é emitido após
commit. A migração aditiva `0018` deve preceder o uso desse código.

O DTO e as permissões existentes não mudam, e não há endpoint novo de
consulta desses eventos. A trilha começa na manutenção real, sem inventar
histórico legado. As inclusões atuais do inicializador também são auditadas,
sem alterar existentes; ORM/SQL privilegiado não recebe cobertura implícita. Ver o
[contrato da auditoria independente](AUDITORIA_VISOES_PUBLICACAO.md) e as
[evidências e pendências E5](../SHARED/BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

## 4. Escolha temporal das fontes

- E-Docs: revisão bem-sucedida de maior número da própria competência;
- E-Flow: snapshot concluído com maior competência inicial de vigência que não
  seja posterior à publicação;
- primeiro snapshot E-Flow: base retroativa vigente desde `01/2024`;
- snapshot novo: atende a competência informada e as seguintes até que outro
  snapshot passe a vigorar.

## 5. Workflow e concorrência

```text
RASCUNHO -> EM_VALIDACAO -> AGUARDANDO_PUBLICACAO -> PUBLICADA
PUBLICADA -> SUBSTITUIDA | REVOGADA
```

O cálculo congela configuração, patriarcas, perfil, resultado e hash de cada
seção. Publicar exige justificativa e `versao_registro`; valor desatualizado
retorna conflito. Uma versão publicada não aceita recálculo. A substituição
cria novo rascunho na mesma série e somente marca a anterior como substituída
quando a nova versão é efetivamente publicada.

Associação de seção recarrega e bloqueia a visão antes de validar sua ativação,
fonte e perfil; não confia na instância lida antes de aguardar a publicação.
O recálculo bloqueia a publicação e todas as visões usadas, ordenadas por UUID,
antes de consultar suas seleções. Assim, edição e congelamento não misturam
campos de uma versão com patriarcas de outra. A ordem dos bloqueios independe
da ordem visual das seções e evita ciclos entre recálculos que compartilham visões.
Locks são mantidos até o fim da transação, inclusive em rollback. Essa proteção
é local aos escritores participantes, não uma transação com IAM/fontes externas.

Se a fonte atual da visão não corresponder à fonte/snapshot já associado à
seção, `recalcular` retorna `409`, com `errors.codigo` igual a
`FONTE_VISAO_DIVERGENTE`, no envelope de erro existente. Nenhuma seção, hash,
versão ou histórico desse recálculo é persistido. O gestor deve reabrir o
candidato quando necessário, remover a seção e associar uma visão compatível;
o servidor não troca E-Docs por E-Flow implicitamente. O perfil já associado à
seção é preservado. Publicações publicadas permanecem imutáveis; editar a visão
não altera seus resultados ou hashes.

O `POST publicacoes/{uuid}/publicar/` exige os dois campos:

```json
{
  "justificativa": "Competência conferida e aprovada.",
  "versao_registro": 4
}
```

O cliente envia a versão obtida na última leitura; o servidor não a preenche
automaticamente. Campo ausente/inválido ou justificativa vazia retorna `400`;
versão desatualizada retorna `409` com `CONCORRENCIA_PUBLICACAO`, sem gravação.
Na revogação, a justificativa continua obrigatória e `versao_registro` não é
obrigatório nem passa a ser usado como controle de concorrência.

Repetir a inclusão de seção com a mesma ordem retorna `409`, código
`ORDEM_SECAO_OCUPADA`. Repetir a abertura de substituição retorna `409`, código
`SUBSTITUICAO_JA_INICIADA`; utilizar o rascunho substituto já criado.
`acoes_disponiveis` deixa de oferecer `substituir` nesse caso. Essas validações
são feitas sob lock da publicação, inclusive entre transações concorrentes,
sem transformar uma violação de unicidade em erro interno de banco.

Inclusão de seção registra evento `ALTERADA`, com ID da seção, visão, fonte,
coleta e ordem. Todas as oito mutações editoriais mantêm dados e histórico na
mesma transação. Falha de cálculo/auditoria desfaz a operação inteira, incluindo
seções já calculadas e a troca entre versão vigente/substituta. Ao concluir a
substituição, o registro anterior recebe autoria/data de atualização e incremento
de `versao_registro`; conteúdo e hashes congelados não são alterados. Criador e
publicador originais permanecem preservados.

Nas mutações editoriais, as consultas adicionais de permissão que compõem
`acoes_disponiveis` são resolvidas antes de qualquer gravação. Se o IAM falhar
nessa etapa, a resposta é `503` sem alteração local; não há consulta IAM extra
após o commit apenas para montar essas ações. O resultado vale somente para
aquela requisição e não substitui a guarda que autoriza a operação. Nova
requisição sempre consulta novamente a autorização.
Se uma dessas consultas confirmar negação da própria ação que seria executada,
a operação para com `403`, sem gravar ou entregar a prévia; não basta ocultar
seu botão. Negar uma ação auxiliar diferente apenas a retira da lista, sem exigir permissões extras
para a operação já autorizada.

A composição local de apresentação também atende Municípios, Patriarcas,
divergências, coletas mensais e preferência E-Flow. Não cria novo autorizador
ou altera o contrato IAM compartilhado; a autorização principal continua
obrigatória antes das decisões auxiliares. Ver os cenários e limites em
[E5](../SHARED/BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

Essas garantias não tornam a comunicação HTTP uma transação: em resposta
perdida, consultar o estado antes de uma nova mutação. A matriz de evidências
e os limites estão no [incremento editorial E5](../SHARED/BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

## 6. Mapa municipal congelado no resultado E-Docs

Uma seção E-Docs municipal calculada contém `resultado.mapas` com o mapa
`IMPLANTACAO_EDOCS` na competência da publicação. A regra `V2` possui cinco
categorias:

- `IMPLANTADO_COM_USO_EDOCS`: a primeira atividade positiva observada na API
  oficial ocorreu até a competência; essa evidência prevalece;
- `IMPLANTADO_SEM_USO_EDOCS`: não há atividade observada até a competência e
  a situação manual já estava vigente;
- `EM_IMPLANTACAO`: processo de implantação informado pelo gestor estava
  vigente na competência;
- `MANIFESTOU_INTERESSE`: manifestação de interesse informada pelo gestor
  estava vigente na competência;
- `SEM_DADOS`: nenhuma das evidências anteriores está disponível.

O município é cadastrado separadamente do patriarca e não recebe ID externo
fictício. Código IBGE e nome são obrigatórios. As situações manuais possuem
vigência mensal e auditoria; quando existir uso observado pela API oficial,
essa evidência prevalece e atualiza automaticamente o cadastro municipal, sem
decisão adicional do usuário. O resultado congela código IBGE, nome, categoria,
legenda, cores, texto alternativo e proveniência. Municípios ausentes do
cadastro também são incluídos no DTO, a partir do catálogo do IBGE, com a
categoria `SEM_DADOS`. Assim, o frontend recebe todos os municípios de uma só
vez e usa o GeoJSON apenas para associar a geometria pelo `codigo_ibge`.

Esse mapa faz parte do snapshot administrativo imutável. A API pública projeta
uma allowlist desse conteúdo em `conteudo.mapas`, conforme o contrato versionado
de `PUB-017` descrito em `PUBLIC_DISTRIBUTION_CONTRACT.md`. A apresentação em
slides e os demais componentes visuais permanecem sob responsabilidade do
frontend e não alteram o snapshot canônico.

No schema `1.1` do mapa, `unidade de valor` é `R$` e não existe mais `valor`
em `municipios[]`. Cada município contém `edocs.mes` quando há resultado na
competência e `edocs.acumulado` quando há resultado em alguma competência até
ela. O acumulado inclui `competencias_consideradas` e segue a precedência das
séries históricas. Se a publicação tiver seção E-Flow, `eflow` contém o estoque
do snapshot selecionado, calculado por código IBGE e segundo o perfil da seção.
Municípios sem dados de uma fonte simplesmente não recebem o respectivo bloco;
zero só é enviado quando consta de um resultado coletado.

## 7. Séries históricas congeladas

Cada seção calculada contém `resultado.series_historicas`. O contrato é neutro
quanto ao componente visual: informa código, título, periodicidade, natureza,
unidade, precisão, completude e pontos mensais. Cabe ao frontend escolher
gráfico, cartão, tabela, slide e composição sem recalcular os valores.

Cada ponto anterior à competência da publicação usa, nesta ordem, o resultado
congelado de uma publicação válida da mesma visão ou a última coleta
bem-sucedida. A competência da própria publicação usa a seção que está sendo
calculada. Ausência de fonte gera valor nulo e origem `SEM_DADOS`, nunca zero
inferido.

No E-Docs, `valor_acumulado` é calculado pelo backend. No E-Flow, os valores
representam o estoque do snapshot vigente e não são acumulados entre meses. A
primeira base E-Flow continua retroativa a janeiro de 2024 e cada nova leitura
vale de sua competência inicial em diante.

Seções E-Docs também contêm
`resultado.consolidados_historicos_patriarcas`, com todos os patriarcas da visão
ordenados pela economia total acumulada. Cada item informa posição, município,
`codigo_municipio`, `nome_municipio`, quantidade de competências e os mesmos
indicadores canônicos acumulados. O nome é obtido do catálogo oficial do IBGE
congelado durante o recálculo, e não do nome organizacional do patriarca. Esse
resultado permite ao frontend escolher quantos municípios exibir no ranking
sem refazer somas. A referência visual analisada não fixa quantidade, cores ou
tipo de gráfico no backend.

As séries permanecem dentro do snapshot editorial e da prévia administrativa.
Sua distribuição sem autenticação é feita somente pela API separada descrita
em [`PUBLIC_DISTRIBUTION_CONTRACT.md`](./PUBLIC_DISTRIBUTION_CONTRACT.md), nunca
por esta API administrativa.
