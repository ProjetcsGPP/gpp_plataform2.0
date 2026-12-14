# FEC-01 — reconciliação atual das mutações e trilhas

**Revisão:** 14/12/2026. Complementa PUB-011/PUB-022 e o
[plano de encerramento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
Não ativa perfis, cria política de propriedade ou declara o gate concluído.

## 1. Universo atual e proteção contra omissão

Inspeção do router efetivo: **58 operações Carga e 23 Publicações = 81**
combinações método/ação. PUT/PATCH são distintos; sufixos de formato e HEAD
automático do DRF não duplicam a contagem. A indicação de 80 nos primeiros
registros E5 é histórica: o endpoint posterior de inclusão em lote integra
o inventário atual e já participa da matriz dinâmica de negativas.

O [inventário executável](../../apps/accounts/tests/test_inventario_mutacoes_dominios.py)
lista explicitamente métodos/ações por recurso, trilhas, arquivos de teste e
limites. Compara o conjunto com as rotas reais e exige revisão quando uma rota
for adicionada/removida. Também verifica a guarda IAM e a existência da permissão
técnica de cada ação, inclusive a preferência cuja permissão depende do método.
Essa consulta usa o banco de testes; não sincroniza nem concede permissões.

A guarda examina também APIViews fora dos routers administrativos e a API
pública: não há métodos HTTP inseguros suportados fora do inventário atual.
Publicações pública permanece sem autenticadores de sessão/IAM. Isso não
detecta automaticamente todo efeito colateral de um GET, de um serviço ou SQL.
Calibração sintética comprova reprovação de rota nova, rota removida e APIView
mutável não classificada; não adiciona essas rotas à aplicação.

## 2. Referências por grupo

`CRUD` abaixo significa POST/create, PUT/update, PATCH/partial_update e
DELETE/destroy. As ações extras são POST, salvo indicação explícita de PATCH.
O manifesto executável contém o conjunto exato; esta tabela agrupa a leitura.

As referências são fontes de evidência existentes, não garantia de que cada
asserção de auditoria/rollback cobre todas as transições, concorrências e
tentativas da operação. As provas datadas e seus limites continuam em
[E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

| Grupo | Recursos e operações | Quantidade | Trilha e prova de referência |
| --- | --- | ---: | --- |
| C01 | Patriarcas: CRUD | 4 | Histórico do processo, autoria e exclusão lógica; testes de cadastros, edição e exclusão lógica de patriarcas. |
| C02 | Status de carga/progresso, tipos de carga, cargos de referência, variações, mapeamentos, cargas e histórico de cargas: CRUD | 32 | EventoAuditoriaManutencao; matrizes de atomicidade dos catálogos/legados e de auditoria independente. |
| C03 | Importações: CRUD, upload, criar organograma inicial, incorporar lotação | 7 | Histórico do processo e Resolução de Validação; atomicidade de importação/revisão, exclusão auditada e trilha independente da observação/classificação de cargos e ocorrências. |
| C04 | Conjuntos: criar, adicionar importação, ativar, cancelar, homologar | 5 | HistoricoConjuntoLotacao; cadastros/transições e importação adicional atômica. |
| C05 | Itens de organograma: CRUD | 4 | Histórico do processo; atomicidade, subárvore e concorrência de edição. |
| C06 | Casos de validação: resolver | 1 | ResolucaoValidacao; aprendizado humano também registra EventoAuditoriaManutencao para mudanças do catálogo; revisão, auditoria e rollback testados. |
| C07 | Envio PRODEST: criar, testar conexão, consultar status, consultar relatório, encerrar monitoramento | 5 | Eventos de integração/workflow, preparação, despacho e revogação. Testar conexão tem contrato técnico distinto de criar um envio. |
| P01 | Municípios: criar, PATCH cadastro/situação | 3 | Auditoria municipal; matriz de cadastros, vigências e códigos IBGE. |
| P02 | Patriarcas: PATCH indicador sem uso, indicadores municipais e seleção | 3 | Auditoria municipal e de patriarcas; matrizes de cadastros/catálogo. |
| P03 | Coletas do catálogo: criar e incluir novos em lote | 2 | Auditoria de patriarcas; catálogo e inclusão em lote com decisões explícitas. |
| P04 | Coletas mensais: criar e reencaminhar | 2 | Auditoria da coleta; atomicidade, despacho recuperável e serviço mensal. |
| P05 | E-Flow: importar CSV | 1 | Auditoria E-Flow; arquivo preservado, início/conclusão/falha e resultados. |
| P06 | Preferência E-Flow: PATCH minha | 1 | Auditoria individual; E-Flow e composição de permissões antes da gravação. |
| P07 | Divergências: decidir | 1 | Auditoria de patriarcas; decisão explícita/justificativa e rollback. |
| P08 | Visões: criar e PATCH | 2 | Auditoria de visões; atomicidade, concorrência/congelamento e inicializador idempotente. |
| P09 | Publicações: criar, adicionar/remover seção, publicar, reabrir, recalcular, revogar, substituir | 8 | HistoricoPublicacao; matriz de workflow e congelamento editorial. |
| **Total** | **Carga + Publicações** | **81** | **Classificadas; não equivalem a 81 aceites operacionais.** |

### Escopo e casos fora da contagem HTTP insegura

- `GET preferencias-eflow/minha/` pode inicializar a preferência individual e
  seu evento. É explicitamente acompanhado pelo novo teste e pelas regressões
  existentes de E-Flow/apresentação de permissões; não é um GET sem efeito.
- GET de últimas cargas PRODEST associa IDs locais à resposta recebida, sem
  alterar o envio. Não confundir a associação de leitura com a operação POST
  de consultar status/relatório que persiste respostas externas.
- Cache de IBGE/tokens e logs técnicos são efeitos operacionais, não uma nova
  mutação de cadastro/publicação. Continuam sujeitos a seus controles próprios.
- Seed e comandos de manutenção não são endpoints. O inicializador de visões
  só cria ausentes, com auditoria; outros escritores devem ser classificados
  pelo seu próprio contrato, não liberados por esta guarda do router.
- Permissão de ação não é filtro por autor: os acervos de gestores continuam
  compartilhados onde definido. Integridade entre importações/patriarcas e
  preferência individual são regras específicas; não inventar propriedade.
- Ações PNGI/IAM/Portal autenticado mantêm suas matrizes próprias de identidade,
  sessão e consumidores. Esta reconciliação cobre os domínios piloto, não
  promete o mesmo inventário de efeitos para Ações PNGI embrionária.

## 3. Lacunas reais e critérios antes de fechar FEC-01

1. **Tentativas negadas:** incremento 26 registra contexto seguro no handler
   DRF de Carga/Publicações/Ações/Portal, distinguindo causa CSRF e mantendo a
   mesma correlação dos consumidores IAM. Só inclui objeto quando o backend
   já o localizou pelo hook normal; não consulta o alvo de uma ação negada.
   Incremento 27 implementa persistência JSON local independente em common,
   opt-in por app, interfaces síncrona/assíncrona e confirmação no disco.
   Continua desativada. Incremento 28 acrescenta inspeção/exportação local
   limitada por CLI somente leitura; não é tela/API de auditoria nem recuperação.
   Retenção, consulta HTTP, ativação e negativas anteriores ao DRF continuam
   pendentes. Ver [escopo](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md)
   e [journal/limites](BACKEND_JORNAL_LOCAL.md).
   Não inventar ator/objeto a partir de entrada não autorizada ou falso sucesso.
2. **Escritores automáticos/privilegiados:** aprendizado após decisão humana
   agora registra a trilha independente do catálogo, na transação da resolução
   (incremento 24); observação/classificação de cargos e ocorrências durante
   importações também foi instrumentada no 25. Escritas diretas ORM/admin/SQL
   não são automaticamente cobertas: classificar eventual caminho suportado
   por contrato próprio, sem criar signals universais ou mover regras de app.
3. **Falha contínua/queda:** importações síncronas podem preservar início
   confirmado sem conclusão após falha persistente/queda real. A recuperação
   desses casos e seus limites não se provam por rollback de uma exceção
   isolada. Preservar evidências e não criar retry cego ou sucesso fictício.
4. **Escopo das provas:** referências de arquivo e guarda de permissão não
   comprovam todas as transições/concorrências ou cada ramo de falha. Concluir
   a revisão dos casos concretos pendentes dos grupos, sem exigir a conclusão
   funcional de lotação ou inventar confirmação remota PRODEST.

Retenção/grants, restauração e rollback DDL continuam no gate de dados final.
Compatibilidade entre revisões, observabilidade mínima e procedimentos de
operação permanecem em FEC-03/04/05. Essa classificação não dispensa as
lacunas de segurança/funcionamento nem transfere silenciosamente seu aceite.

## 4. Validação desta reconciliação

Rodada dirigida inicial: **284 aprovados**, incluindo 41 guardas/calibrações
e 243 negativas (`81 × 401/403/503`). Banco `test_gpp_plataform`, sem chamar
API externa ou exercer manutenção de negócio no principal. Os cenários IAM
substituem o transporte: não são novo ensaio de indisponibilidade em rede.
Após a rodada, o teste do GET foi ajustado para aceitar o HEAD que o DRF
adiciona automaticamente ao callback. A revalidação final passou com
**414 testes**, incluindo inventário/negativas, trilha e produtores IAM,
consumidores Carga/Ações, preferência E-Flow e API pública. Contagens
sobrepostas, não somar. Comando e limites no
[incremento 23](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-terceiro-incremento--inventário-atual-e-guarda-de-mutações-11122026).

Pylint dirigido **10/10**, Flake8 de apps/common e `git diff --check`
aprovados. `check`, coerência dos modelos e `migrate --check` aprovados em
conexão somente leitura de `test_gpp_plataform`. Nenhuma nova migração ou
mudança de código funcional/autorização/API foi necessária para essa guarda.

Arquivos de referência são conferidos por existência e por conterem testes
coletáveis. Isso protege contra referência removida, não executa aquele
arquivo nem transforma sua presença em comprovação de comportamento.
Suíte global anterior (3.153 aprovados/90,17%) permanece datada: não foi
reexecutada só por acrescentar esta guarda de inventário.

Continuação funcional, incremento 24: **873 aprovações proporcionais**,
incluindo 27 novas provas do aprendizado humano de cargos, rollback e dois
ensaios concorrentes reais. A guarda de 81 operações/negativas foi reexecutada
nessa rodada; não surgiu novo endpoint. Não somar às 414 anteriores nem
promover a cobertura global anterior a medição do código alterado agora.
Ver [provas e limites](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-quarto-incremento--trilha-do-aprendizado-humano-de-cargos-11122026).

Incremento 25: **963 aprovações proporcionais**, incluindo os 46 dirigidos
das duas origens do catálogo (19 novos de observação). Reexecutados aprendizado,
importação/revisão/consulta de lotação, exclusão auditada, catálogos, fronteiras
entre apps e inventário/negativas IAM. Uma disputa real comprova observação
aguardando confirmação humana e preservando o vínculo confirmado. Sem novo
endpoint, migração ou teste externo PRODEST; limites e comando no
[incremento 25](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-quinto-incremento--auditoria-da-observação-de-cargos-na-importação-11122026).

Incremento 26: trilha técnica segura de tentativas rejeitadas, com **614 testes**
na regressão de segurança e **440** no complemento positivo/rollback, em
rodadas sobrepostas. Inclui 29 novos cenários; não somar os totais nem promover
a evidência a auditoria persistente/aceite operacional. Conferidos Django,
modelos/migrações, OpenAPI e lint, preservando avisos conhecidos de enums.
Ver [provas e limites](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-sexto-incremento--contexto-seguro-das-tentativas-rejeitadas-11122026).

Incremento 27: **666 aprovações proporcionais**, incluindo 48 testes novos de
journal e quatro de proteção do adaptador. Arquivos privados por app, rollback
SQL, concorrência multiprocesso real, SIGKILL durante escrita e interface async
com saturação/cancelamento exercitados em destinos descartáveis. Configuração
operacional continua vazia; não é aceite de retenção/disco real nem cobertura
global. Ver [provas e limites](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-sétimo-incremento--journal-json-local-por-aplicação-14122026).

Incremento 28: **950 aprovações proporcionais**, incluindo 35 novas de inspeção
local somente leitura. Serviço/CLI sem banco, limites de varredura/saída,
validação e preservação de pendentes/arquivos inválidos, inclusive com writer
desligado. Não substitui API/tela de auditoria, retenção, recuperação ou ativação.
Provas no [incremento 28](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-oitavo-incremento--inspeção-local-somente-leitura-do-journal-14122026).

Incremento 29: **997 aprovações proporcionais**, incluindo 47 novas de pesquisa
por data/hora local, atividade/tipo exatos e texto literal no JSON validado.
Aplicação obrigatória e combinação AND; limites e isolamento preservados, sem
regravar UTC ou consultar conteúdo inválido/pendente. Não somar aos 950 acima:
foram reexecutados. FEC-01 continua parcial, sem ativação ou consulta HTTP.
Provas no [incremento 29](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-nono-incremento--filtros-da-pesquisa-local-por-aplicação-14122026).
