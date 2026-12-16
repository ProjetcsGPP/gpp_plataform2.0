# API administrativa da coleta E-Flow

**Base:** `/api/pub-institucional/`
**Autenticação:** sessão da aplicação `PUB_INSTITUCIONAL`
**Fonte:** exportação CSV manual do E-Flow Admin

## 1. Decisão de persistência

Cada envio cria um snapshot independente. O backend preserva o CSV original,
seu SHA-256, as linhas normalizadas, o resultado da validação, os indicadores e
a trilha de auditoria. Uma nova importação não sobrescreve a anterior e nenhuma
coleta cria ou modifica publicação automaticamente.

O arquivo deve ser UTF-8, usar `;` e possuir exatamente as colunas `ID`, `Nome`,
`Versão`, `Público-alvo`, `Patriarca`, `Órgão` e `Setor`. O limite padrão é 10 MB
e 100.000 registros, configurável por `GPP_EFLOW_CSV_MAX_BYTES` e
`GPP_EFLOW_CSV_MAX_ROWS`.

## 2. Endpoints

| Método | Rota | Permissão | Finalidade |
|---|---|---|---|
| `POST` | `coletas-eflow/` | `importar_coleta_eflow` | Envia o arquivo e a competência inicial de vigência |
| `GET` | `coletas-eflow/` | `view_coletaeflow` | Lista coletas e indicadores congelados |
| `GET` | `coletas-eflow/{uuid}/` | `view_coletaeflow` | Consulta uma coleta |
| `GET` | `definicoes-eflow/` | `view_definicaofluxoeflow` | Lista linhas normalizadas |
| `GET` | `definicoes-eflow/{id}/` | `view_definicaofluxoeflow` | Consulta uma linha |
| `GET` | `resultados-eflow/` | `view_resultadocalculoeflow` | Lista resultados por coleta e perfil |
| `GET` | `resultados-eflow/{id}/` | `view_resultadocalculoeflow` | Consulta um resultado calculado |
| `GET` | `preferencias-eflow/minha/` | `view_preferenciaexibicaoeflow` | Consulta ou inicializa a preferência do usuário |
| `PATCH` | `preferencias-eflow/minha/` | `alterar_preferencia_exibicao_eflow` | Altera a preferência sem justificativa |
| `GET` | `auditoria-preferencias-eflow/` | `view_eventoauditoriapreferenciaeflow` | Consulta a própria trilha de preferência |
| `GET` | `auditoria-eflow/` | `view_eventoauditoriaeflow` | Lista eventos imutáveis |

O `POST` retorna `201` com `situacao=CONCLUIDA` quando o conteúdo é aceito. Uma
falha descoberta após a preservação do arquivo também retorna a coleta criada,
com `situacao=FALHOU`, `codigo_erro` e `mensagem_erro`. Erros de transporte,
extensão ou tamanho que impedem criar o snapshot retornam `400`.

O arquivo e o evento de início são gravados juntos. Normalização, dois perfis,
totais e evento de conclusão também são atômicos. Se o processamento falhar,
o arquivo e o início permanecem preservados, mas não ficam linhas, resultados
ou totais de uma transação desfeita. O estado `FALHOU` e seu evento são gravados
juntos, a partir do estado recarregado do banco, não de atributos Python que
tenham sido modificados antes do rollback.

Se o próprio armazenamento/auditoria estiver indisponível, a importação pode
retornar erro de servidor em vez de um snapshot terminal. Não inferir sucesso,
rollback completo ou autorização para retry automático desse erro. Um início
já confirmado pode permanecer `EM_PROCESSAMENTO`; sua reconciliação operacional
continua pendente, sem novo procedimento automático nesta etapa.

O multipart deve conter `arquivo`, `ano_vigencia_inicio` e
`mes_vigencia_inicio`; `vigencia_retroativa` é opcional. O primeiro snapshot
conhecido usa `2024`, `1` e `vigencia_retroativa=true`. Uma
nova importação passa a atender publicações a partir da competência informada;
snapshots e publicações anteriores não são reescritos. Se houver mais de uma
leitura para a mesma competência inicial, a concluída mais recentemente será a
vigente para novas publicações; as anteriores permanecem preservadas.

A vigência retroativa do primeiro arquivo representa a melhor informação
disponível para a série, não evidência de que aquela mesma fotografia existia
em janeiro de 2024. Essa proveniência deverá permanecer visível na publicação.

## 3. Filtros e ordenação

- coletas: `situacao` e `ordering` por `iniciada_em`, `concluida_em` ou
  `situacao`;
- definições: `coleta_id`, `patriarca_id`, `publico_alvo`, `search` e
  `ordering` por `nome`, `orgao`, `setor` ou `publico_alvo`;
- resultados: `coleta_id`, `perfil` e `ordering` por `calculado_em` ou
  `perfil`;
- auditoria: `coleta_id`, `tipo_evento` e `ordering` por `criado_em` ou
  `tipo_evento`.

Listas usam a paginação comum da plataforma. Filtros inválidos recebem `400`.

## 3.1 Preferência individual de exibição

Cada usuário possui uma preferência independente. No primeiro acesso ela é
inicializada como `CONSOLIDADO_PUBLICACAO`. A alteração aceita somente:

```json
{
  "perfil_preferido": "COMPLETO_TECNICO"
}
```

Não há justificativa. Inicialização e mudança efetiva geram log operacional e
evento append-only com perfil anterior, perfil atual, ator e horário. Repetir o
mesmo valor é idempotente e não cria evento artificial.

A preferência define apenas qual resultado a interface abre primeiro. Os dois
resultados continuam disponíveis e não são recalculados, removidos ou
sobrescritos. Ela também não seleciona conteúdo de uma publicação futura.

A permissão auxiliar que alimenta `acoes_disponiveis` é resolvida antes de
inicializar/alterar a preferência, inclusive no `GET minha/`. Falha IAM retorna
`503` sem criar preferência ou evento; negar a própria alteração no `PATCH`
retorna `403` antes da gravação. Um leitor autorizado ainda pode consultar/
inicializar a preferência sem direito de alteração, recebendo ações vazias.
Não há cache dessas decisões entre requisições. Ver o
[incremento E5 de cadastros/apresentação](../SHARED/BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

## 4. Perfis e indicadores canônicos

Cada coleta concluída possui exatamente dois resultados fechados:

- `COMPLETO_TECNICO`: órgãos por `Patriarca + Órgão`, setores por
  `Patriarca + Órgão + Setor`, cinco maiores com `Outros`, todos os
  públicos-alvo e percentuais sobre o total de fluxos;
- `CONSOLIDADO_PUBLICACAO`: órgãos e setores por nome global, somente os cinco
  maiores sem `Outros`, percentuais sobre os cinco exibidos e distribuição
  restrita a Cidadão, Órgão e Patriarca, com denominador sobre essas categorias.

Não existe edição campo a campo dessas regras nesta versão. Se as regras forem
aprimoradas futuramente, resultados históricos não deverão ser reescritos.

A resposta da coleta contém:

- `quantidade_fluxos`;
- `quantidade_orgaos_participantes`;
- `quantidade_setores_ativos`;
- `orgaos_maior_quantidade_fluxos`, com os cinco maiores e a fatia `Outros`;
- `distribuicao_publico_alvo`.

Os campos diretos da coleta preservam a compatibilidade e correspondem a
`COMPLETO_TECNICO`. O campo `resultados_calculo` contém os dois perfis. O mesmo
conteúdo pode ser consultado de forma paginada em `resultados-eflow/`.

Percentuais são calculados no backend, arredondados para duas casas e enviados
como texto decimal com ponto. O frontend apenas os apresenta. A expressão
“Setores Ativos” significa, neste recorte, setores distintos representados no
CSV, pois a fonte não fornece um campo de situação do setor.

## 5. Reconciliação com patriarcas

A sigla inicial da coluna `Patriarca` deve identificar exatamente um registro
em `patriarca_edocs`. Sigla ausente ou ambígua reprova todo o snapshot; não há
vínculo parcial nem criação automática de patriarca. A forma textual recebida é
preservada junto com a referência normalizada.

## 6. Operação por linha de comando

Após aplicar as migrações e reconciliar o seed:

```bash
.venv/bin/python manage.py importar_eflow_csv /caminho/exportacao.csv \
  --ano-vigencia 2024 \
  --mes-vigencia 1 \
  --vigencia-retroativa
.venv/bin/python manage.py gerar_resultados_eflow
```

O comando usa o mesmo serviço da API e registra o ator técnico
`comando:importar_eflow_csv`.

`gerar_resultados_eflow` cria somente perfis ausentes para snapshots antigos;
resultados existentes não são recalculados nem sobrescritos.
Cada reconciliação de uma coleta grava os perfis ausentes e seu evento na mesma
transação; falha de auditoria desfaz somente essa tentativa. Repetir a operação
quando os perfis já existem não cria novos resultados ou eventos artificiais.

### 6.1 Inspeção de importação sem conclusão

Após perda do processo, um início confirmado pode continuar
`EM_PROCESSAMENTO`. O ensaio real de SIGKILL do incremento 31 comprovou essa
situação e o rollback de linhas/perfis/totais ainda não confirmados. Não há
novo estado nem recuperação automática. `gerar_resultados_eflow` **não** é
reprocessamento de CSV: rejeita essa coleta e não a encerra.

Inspeção pelos endpoints autenticados existentes, com suas permissões normais:

1. `GET coletas-eflow/?situacao=EM_PROCESSAMENTO&ordering=iniciada_em`.
2. `GET coletas-eflow/{uuid}/` para início, competência de vigência, autoria e
   metadados disponíveis; o CSV não precisa ser exposto na resposta HTTP.
3. `GET auditoria-eflow/?coleta_id={uuid}&ordering=criado_em` para conferir a
   existência do início e a ausência de um evento terminal.
4. Verificar nos processos/logs operacionais se a requisição ainda executa.
   Ausência de conclusão ou idade da coleta **não comprova** que parou.

Não editar o estado por SQL, fabricar evento terminal ou tentar novamente
automaticamente. Uma nova importação manual, após diagnóstico do operador,
cria outro UUID/snapshot e não termina o anterior; esse é o comportamento
atual, não uma rotina de deduplicação ou reparo. Somente coletas concluídas
podem ser selecionadas para publicação. A reconciliação formal do registro
interrompido continua pendente de procedimento próprio, sem usar o comando de
perfis como atalho. Detalhes e limites na
[matriz FEC-01](../SHARED/BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md#6-queda-real-do-importador-e-flow--incremento-31).
