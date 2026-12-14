# Plataforma GPP — briefing para apresentação gerencial

**Preparado em:** 14/12/2026, para a apresentação solicitada para amanhã.
**Público:** gerência; foco em valor, Publicações Institucionais, arquitetura e segurança.
**Uso:** insumo para outro chat produzir slides em Canva ou PowerPoint.
**Natureza:** síntese explicativa, não novo contrato, aceite de produção ou autorização de implantação.

## 1. Mensagem central

A plataforma organiza aplicações de gestão em uma base tecnológica comum.
Seu caso mais maduro é Publicações Institucionais: transformar dados de fontes
externas em informações conferidas, calculadas e publicadas com histórico,
sem misturar trabalho administrativo com divulgação pública.

O ganho não está apenas nos gráficos. Está em tornar o caminho entre fonte,
cálculo, decisão e divulgação repetível e rastreável. A evolução arquitetural
busca permitir manutenção por aplicação sem interromper desnecessariamente
as outras, preservando uma autoridade comum de identidade e autorização.

**Frase sugerida:** “Automatizar a preparação da informação, preservar sua
origem e controlar o que pode ser divulgado.”

Ganhos esperados, ainda sem medição formal de horas ou retorno financeiro:

- Menos cópia manual e repetição mensal de planilhas e cálculos.
- Regras de cálculo centralizadas, reutilizáveis em gráficos, mapas e consultas.
- Histórico preservado e identificação da competência e versão divulgadas.
- Controle de acesso e trilha das operações instrumentadas.
- Base evolutiva para outras aplicações sem replicar mecanismos de segurança.

## 2. O ponto fixado para demonstrar

O [corte de demonstração](BACKEND_APPLICATION_ISOLATION_EXECUTION.md#corte-para-demonstração--04122026)
preservou o modo de execução já conhecido, sem exigir a conclusão ou ativação
do isolamento. Posteriormente, esse trabalho foi integrado à `main` como
[versão estável v0.2.0](BACKEND_V0_2_0_RELEASE_VALIDATION.md#resultado-da-integração--07122026).

Conferência das referências locais em 14/12/2026:

| Referência | Situação |
| --- | --- |
| `main`, `origin/main` local e tag `v0.2.0` resolvida | Commit `a0467d68ac7cf8ebd07aaf7d9ff056136d2da06d`. Não houve atualização remota nesta conferência. |
| Versão anterior preservada | `v0.1.0` e `stable/v0.1`, commit `856b6696e9488eca5046849822d86bd8e055df1e`. |
| Branch atual de desenvolvimento | `feat/backend-isolamento-aplicacoes`, commit `aa2ea4e`, com avanços posteriores à v0.2.0. |
| Trabalho local posterior | Consulta e filtros do journal, além de documentação, ainda não commitados nesta conferência. Não pertencem à tag v0.2.0. |

**Escopo recomendado:** Publicações administrativa e Portal público, com dados
já preparados e fluxo conhecido. Carga pode aparecer como contexto e, se
previamente ensaiada, demonstração complementar; não como produto concluído.

Não trocar de branch com trabalho aberto, reverter migrações, atualizar
dependências ou ativar perfis separados na véspera apenas por esta orientação.
O banco evoluiu após a release; uma tag não restaura o banco nem comprova
compatibilidade automática de retorno. Se a apresentação usar a branch atual,
identificá-la como evolução da base estável e ensaiar exatamente esse conjunto.
Este documento não fez checkout, restart, migração ou ensaio visual.

## 3. Aplicações e responsabilidades

| Componente | O que faz | Maturidade a comunicar |
| --- | --- | --- |
| Publicações Institucionais — aplicação administrativa | Coleta/importação, conferência de divergências, cadastro municipal, cálculos, visões, preparação, prévia e publicação por competência. | Principal caso funcional da apresentação; funcionamento de Publicações/Portal já relatado pelo responsável. Aceite institucional e conclusão do isolamento são assuntos distintos. |
| Publicações Institucionais — distribuição e interface públicas | API exclusiva de conteúdo publicado e apresentação no Portal, com mapas, indicadores, séries e histórico. | Fronteira pública implementada; confirmar visualmente os dados e a versão do frontend que serão exibidos. |
| Carga Org/Lot | Preparação e integração de estruturas de organograma e lotação com a PRODEST, incluindo acompanhamento dos fluxos implementados. | Organograma parcialmente testado com a PRODEST; lotação ainda em desenvolvimento e sujeita a ajustes. |
| Ações PNGI | Aplicação em estágio inicial, preservada na plataforma e considerada nos mecanismos comuns de acesso. | Embrionária; não é modelo funcional para as demais. |
| IAM / accounts | Identidade, sessões, perfis, capabilities, permissões técnicas e decisões de autorização. | Autoridade compartilhada; administração atual usa os mecanismos existentes, incluindo Django Admin. Não prometer gestão completa dessas entidades por telas do Portal. |
| Portal autenticado | Entrada administrativa e acesso autorizado às aplicações. | Diferente da vitrine pública. `/portal/dashboard` requer sessão. |
| `common` e `core` | Reutilização de mecanismos genéricos e estruturais. | Bibliotecas/componentes do backend; não aplicações de negócio nem serviços HTTP obrigatórios. |

O Portal público fica em `/portal`; a aplicação administrativa de Publicações
fica em `/publicacoes`. Os caminhos são páginas do frontend, não páginas
servidas diretamente pelo Django em sua porta de API.

## 4. Publicações: do processo manual ao fluxo controlado

### 4.1 Problema atendido

A produção mensal exigia recuperar informações em sistemas distintos,
organizar planilhas, repetir fórmulas e montar a apresentação. A nova aplicação
organiza essas etapas sem afirmar que todas as fontes já foram automatizadas.

### 4.2 Fontes e coleta

- **E-Docs:** coleta por API oficial; catálogo de patriarcas e quantitativos
  por competência. Comparação com o cadastro, preservação das observações e
  decisão do gestor para inclusões/alterações do catálogo. Inclusão em lote
  existe, mas continua sendo uma decisão explícita, não aceite automático.
- **E-Flow:** importação do CSV exportado pelo administrador do sistema de
  origem. Não apresentar como coleta automatizada por API.
- **IBGE:** códigos e nomes oficiais para identificar municípios e associá-los
  ao mapa. O backend consulta e mantém cache; o frontend não precisa buscar
  esses dados diretamente na fonte externa.
- **Informação municipal manual:** permite representar implantação e interesse
  mesmo quando o município ainda não aparece na API do E-Docs, sem inventar
  identificador externo. O uso observado e suas regras temporais seguem o
  cadastro e o contrato municipal, com rastreabilidade.

“Patriarca” é um identificador da organização de referência no sistema de
origem; não é sinônimo universal de município. Essa distinção permite separar
visões municipais de conjuntos mais amplos, como o governo estadual.

### 4.3 Cálculos e histórico

Os dados coletados são preservados em snapshots/revisões. Coleta e publicação
são entidades distintas: a mesma fonte pode atender mais de uma visão, sem
recolher os dados somente para mudar o recorte editorial.

E-Docs permite totais mensais, anuais e históricos, gerais e por município,
além dos indicadores ambientais e econômicos calculados conforme fórmulas
canônicas. Esses indicadores são **estimativas derivadas**, não medições
diretas de água, árvores, emissões ou execução orçamentária. Não atribuir
economia financeira realizada ao órgão sem a qualificação metodológica.

O histórico foi desenhado a partir de janeiro de 2024; a presença efetiva de
dados depende das competências coletadas. Ausência de dado não é zero nem
prova universal de inexistência de atividade.

E-Flow representa um **estoque observado no CSV**, não fluxo mensal a somar.
O primeiro snapshot funciona como base retroativa desde 01/2024 por decisão
do projeto, não como evidência de que aquele estoque foi medido em todos
esses meses. Novos snapshots valem da competência indicada em diante.

Os perfis `COMPLETO_TECNICO` e `CONSOLIDADO_PUBLICACAO` explicitam diferenças
de agrupamento e denominador. A preferência do usuário não altera silenciosamente
o conteúdo de uma publicação já congelada. “Setores Ativos” no recorte atual
E-Flow significa setores distintos representados no CSV, não verificação
independente da situação cadastral de cada setor.

### 4.4 Preparação e decisão editorial

```text
Fontes → Coleta/importação → Conferência e cálculos
                              ↓
                    Visão e competência escolhidas
                              ↓
                Rascunho → Validação → Prévia → Publicação
                                                   ↓
                                         Projeção pública segura
```

O gestor escolhe visões, fontes e competência; prepara seções, recalcula e
confere a prévia. Publicar exige autorização e as validações do workflow.
Na primeira versão, o mesmo gestor pode preparar e publicar, conforme decisão
aprovada; **não existe dupla aprovação obrigatória**.

A publicação congela resultados, configurações e referências de origem.
Alterar uma coleta ou cadastro depois não reescreve o que foi divulgado.
Correções usam substituição versionada; revogação retira a representação de
circulação conforme o contrato, sem promover silenciosamente uma antiga a vigente.

## 5. Interface pública: divulgação sem abrir a administração

### 5.1 O que o público consulta

A vitrine pública oferece a publicação vigente e acesso ao histórico
disponível, com identificação de competência e versão. A apresentação inclui,
conforme as seções e fontes presentes:

- Cartões de indicadores de E-Docs e estimativas de economia.
- Páginas mensais, séries históricas e indicadores acumulados fornecidos pelo backend.
- Ranking municipal com nomes e códigos IBGE em campos separados.
- Mapa dos municípios do Espírito Santo, com situações, legenda e dados
  congelados na publicação; municípios sem informação mantêm indicação de ausência.
- Resultados E-Flow: fluxos, órgãos, setores, maiores participações e público-alvo.
- Navegação de apresentação, pausa, tela cheia e alternativas textuais/tabulares.

O código frontend desses componentes foi consultado em leitura nesta
preparação; não houve alteração, build, teste ou aceite visual do frontend
nesta rodada. Gravação de vídeo não integra o roteiro garantido desta apresentação.

### 5.2 A separação que deve aparecer nos slides

| Área administrativa | Área pública |
| --- | --- |
| Login, sessão própria e permissões por ação. | Consulta sem sessão administrativa. |
| Rascunhos, seleção, fontes, divergências e auditoria. | Somente os campos autorizados da publicação efetivamente divulgada. |
| Prévia privada com `no-store`. | Contrato público versionado, cache e revalidação próprios. |
| `/api/pub-institucional/` | `/api/public/v1/publicacoes-institucionais/` |
| Pode preparar e modificar conteúdo conforme workflow. | Somente consulta; não publica, aprova ou altera coletas. |

O navegador público não recebe credenciais das fontes, justificativas
administrativas, registros brutos de coleta ou eventos internos como parte
do DTO público. O backend fornece os cálculos; o frontend apresenta e formata,
sem reconstruir o resultado consultando cadastros atuais.

**Disponibilidade:** o contrato público não consulta IAM. No desenho com
processos separados, uma falha exclusiva do IAM não deve impedir essa leitura
se Publicações, seus dados e o frontend continuarem disponíveis. Na execução
monolítica da demonstração, parar todo o backend também para a API pública;
não prometer isolamento físico de falhas já ativado.

**Limite essencial:** ausência de login não significa acesso sem controles.
A superfície pública tem projeção restrita de campos, limite de requisições
e estados explícitos de ausência, revogação e indisponibilidade. Sua exposição
institucional depende de autorização de divulgação, infraestrutura e operação
próprias; “interface pública” não significa que o ambiente local já esteja
publicado na internet.

## 6. Arquitetura: três camadas, vários domínios

As três camadas lógicas continuam sendo apresentação, aplicação/negócio e
dados. Separar processos de backend não cria uma quarta camada de negócio.

```text
APRESENTAÇÃO
Portal público | Publicações administrativa | Demais aplicações
                          ↓ APIs
APLICAÇÃO / NEGÓCIO
IAM | Publicações | Carga Org/Lot | Ações PNGI
Mecanismos locais reutilizáveis: common / core
                          ↓ persistência
DADOS
PostgreSQL, snapshots e trilhas de auditoria dos respectivos domínios

Integrações de backend: E-Docs / IBGE / PRODEST; E-Flow por CSV
Execução auxiliar: Celery + broker; cache; provedor de segredos
```

- **Frontend:** interação, navegação e exposição. Não é a autoridade das
  permissões nem dos cálculos.
- **Backend:** autorização, regras de negócio, validações, transações,
  integração, cálculos e contratos das APIs.
- **Dados:** histórico e persistência sob propriedade dos domínios. Schemas
  separados não equivalem a servidores independentes ou grants já revisados.

`common` reúne mecanismos genéricos efetivamente reutilizáveis, como clientes
de integração, transporte IAM e utilidades. `core` reúne mecanismos estruturais.
Cada app mantém seus modelos e suas regras. Compartilhar uma biblioteca não
obriga fazer uma chamada HTTP; a decisão remota IAM tem contrato específico.

**Formulação fiel:** backend modular, em evolução incremental para execução
independente por aplicação. Não afirmar “microsserviços integralmente
implantados”, “Clean Architecture completa” ou “DDD integral”.

## 7. Padrões de desenho e seu benefício gerencial

Esta é uma leitura arquitetural do código/contratos, não certificação formal
de aderência a um catálogo. Há padrões de arquitetura, desenho e segurança;
não um único design pattern que explique toda a plataforma.

| Princípio/padrão | Aplicação no projeto | Benefício e estado |
| --- | --- | --- |
| Separação de responsabilidades e modularização por domínio | Publicações, Carga, IAM e Ações têm responsabilidades identificadas; common/core não devem absorver suas regras. | Reduz efeito colateral e duplicação. Há guardas de fronteira e exceções legadas documentadas; isolamento completo ainda em conclusão. |
| Service Layer — serviços de aplicação | Operações editoriais, coleta e integração coordenadas por serviços, com validação e transações locais. | Evita espalhar uma regra de cálculo/publicação entre telas. Aplicado em fluxos existentes; não implica uniformidade absoluta de todo o legado. |
| Adaptadores e contratos explícitos | Cliente compartilhado para decisão IAM e conectores de fontes; domínio recebe uma interface conhecida. | Permite evoluir integração sem transformar cada app em outro autorizador. Modo local e remoto coexistem no piloto. |
| Strangler Fig — evolução incremental | Preservação do modo atual e rotas, com perfis/proxy para extrair execução gradualmente. | Diminui risco de uma reescrita geral. Estratégia adotada; ativação operacional não concluída. |
| Bulkhead — compartimentação | Perfis e filas/workers próprios para impedir que uma app consuma tarefas de outra. | Busca limitar propagação de falhas. Implementado/ensaiado nos pilotos; banco/host compartilhados continuam limites. |
| Snapshots, versionamento e projeção pública | Fontes e resultado editorial preservados; leitura pública por allowlist, sem expor o modelo administrativo. | Explica de onde veio o número e impede que atualização operacional mude uma publicação anterior. Não equivale a event sourcing nem a CQRS completo. |
| Atomicidade local e controle de concorrência | Transações, locks e controles de versão nos fluxos instrumentados. | Evita publicação parcialmente gravada e mistura de versões. Não é transação distribuída com IAM/PRODEST. |

As associações Service Layer, Strangler Fig e Bulkhead seguem, respectivamente,
as descrições de [Fowler/Stafford](https://martinfowler.com/eaaCatalog/serviceLayer.html),
[Martin Fowler](https://martinfowler.com/bliki/StranglerFigApplication.html)
e [Microsoft](https://learn.microsoft.com/en-us/azure/architecture/patterns/bulkhead).
Os nomes não significam adoção de Azure, novo provedor ou infraestrutura em nuvem.
Não afirmar uso universal de circuit breaker, saga, outbox ou arquitetura
orientada a eventos: o plano avalia esses mecanismos conforme necessidade;
Celery sozinho não comprova tais padrões.

## 8. Segurança e governança explicadas para a gerência

### 8.1 Identidade não é permissão

Login identifica o usuário. IAM decide o que ele pode fazer naquele contexto.
Perfis agrupam permissões; capabilities organizam recursos; a permissão
técnica autoriza a operação no backend. Menu visível não concede acesso.
Publicações tem como perfil funcional inicial `GESTOR_PUBLICACOES`, preservando
o tratamento administrativo global previsto para o Portal.

### 8.2 Controles e limites

| Controle | Proteção oferecida | Limite a comunicar |
| --- | --- | --- |
| Sessão por aplicação e cookie exato | Evita usar uma sessão de outra app como autenticação da operação. | Não prometer autenticação multifator própria da plataforma; MFA da fonte externa não se transfere para o GPP. |
| Permissão por ação e escopo aplicável | Backend verifica o pedido; ocultar botão não é a segurança. | A matriz de cobertura de mutações ainda está sendo concluída. |
| CSRF em operações autenticadas por cookie | Protege operações inseguras contra pedidos forjados entre sites. | Não substitui autorização, validação ou TLS. |
| Decisão IAM remota com falha fechada | Sem decisão confiável, a operação protegida não é liberada. | Perfis remotos são opt-in; indisponibilidade não é revogação confirmada. |
| Separação público/administrativo | Evita divulgar rascunhos, auditoria e evidências internas na vitrine. | Não substitui aprovação institucional de divulgação/classificação dos dados. |
| Cálculos e publicação versionada | Backend fornece valores canônicos e congela o resultado divulgado. | Hash ajuda a verificar conteúdo; não é assinatura digital nem proteção contra administrador privilegiado. |
| Auditoria e correlação | Identifica ator, momento e efeitos nos fluxos instrumentados. | Não há cobertura universal de todos os métodos nem plataforma Monitor já implantada. |
| Credenciais por provedor configurado | Evita credenciais no frontend e permite uso de cofre como OpenBao. | O cofre local de DEV não é infraestrutura institucional de produção aprovada. |
| Testes e verificações de qualidade/segurança | Exercitam permissões, falhas, concorrência, schema e dependências conforme cada rodada. | Resultado datado não garante ausência futura de vulnerabilidade nem conformidade certificada. |

A negação por padrão e a validação do acesso no backend estão alinhadas às
recomendações da [OWASP sobre autorização](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html).
Esse alinhamento não significa certificação OWASP, LGPD, ISO ou garantia de
“segurança total”.

Nos perfis separados: `401` indica sessão inválida; `403`, permissão negada;
`503 servico_iam_indisponivel`, impossibilidade temporária de decidir. A queda
de um processo pode produzir `502` no proxy. Falha de transporte não autoriza
reenvio automático de mutação: a resposta pode ter sido perdida após o efeito.

Revogação confirmada impede novas ações locais protegidas nos pontos de
revalidação. Um envio já aceito pela PRODEST pode continuar lá; preservar a
resposta para auditoria não significa poder cancelar o processamento remoto.

### 8.3 Avanços posteriores à base estável, fora do roteiro obrigatório

Na branch de desenvolvimento foram acrescentadas exclusão lógica auditada de
usuários, ampliação de trilhas e journal local JSON opt-in. A consulta local
do journal permite filtros por app, data/hora, atividade e texto validado.
Não atribuir esses incrementos à v0.2.0: o journal continua desativado por
padrão, e consulta/filtros ainda estão locais no marco deste documento.
Não demonstrar exclusão de conta, revogação ou corrupção/queda de serviço em
dados de uso somente para provar um controle na apresentação.

## 9. Independência das aplicações: objetivo, ensaio e limite atual

**Objetivo concreto:** corrigir/reiniciar Carga sem reiniciar Publicações ou
IAM; a app em manutenção pode ficar indisponível, as outras não devem exigir
reinício por essa mudança de processo.

Existem perfis, rotas, filas e ensaios de execução separada. A ativação final,
a topologia operacional, os procedimentos e o isolamento de dados ainda
seguem os gates FEC-01 a FEC-06. Na demonstração, manter a forma de execução
existente. Não iniciar launcher monolítico e perfis piloto disputando rotas,
workers, escrita ou agendamento; deve haver um responsável pelo Beat.

O repositório pode continuar único. Hoje há uma instalação PostgreSQL local
e não foi estabelecida uma implantação institucional separada de HML/PRD.
Endpoint externo PRD, maturidade funcional da app e ambiente institucional de
produção são conceitos distintos.

TLS cliente→proxy foi ensaiado; conexões internas de loopback não comprovam
canal cifrado entre hosts. Essa expansão fica posterior, condicionada à
proteção interna. O futuro Monitor terá projeto/contrato próprios; probes e
logs existentes não equivalem a ele. Não prometer alta disponibilidade 24×7,
atualização sem qualquer parada ou bancos independentes já operacionais.

## 10. Evidências que podem ser citadas, com data e escopo

| Marco | Evidência registrada | Como explicar |
| --- | --- | --- |
| Release v0.2.0 — 07/12/2026 | PR #36 integrado; CI da candidata e main aprovados; 3.032 testes, dois skips opt-in, cobertura 89,99%. | Qualidade da base estável naquele marco; não aceite institucional ou validação do código posterior. |
| Branch após incremento 22 — 11/12/2026 | Suíte global: 3.153 aprovados, dois skips opt-in, cobertura 90,17%. | Evidência posterior à release, mas anterior aos incrementos seguintes. |
| Incremento 29 — 14/12/2026 | Regressão proporcional: 997 aprovados, incluindo 47 novos; checks/lint/schema proporcionais aprovados. | Valida o recorte atual de pesquisa e regressões; não substitui suíte global ou auditoria atualizada de vulnerabilidades. |

Não somar essas contagens, estimar percentual de conclusão por elas ou apresentar
“zero vulnerabilidades hoje” com base em auditoria de outra data. Os skips e
os gates não concluídos permanecem explicitados nas fontes.

## 11. Roteiro de demonstração sugerido — 8 a 10 minutos

1. **Portal público, sem login:** mostrar competência, versão, indicadores e
   navegação. Explicar que o público vê o resultado aprovado, não a coleta.
2. **Mapa e gráficos:** abrir um município com dados e um sem informação,
   apresentar uma série e ranking. Destacar período, unidade e estimativas.
3. **E-Flow:** apresentar estoque, maiores órgãos e público-alvo, sem somar
   competências nem alegar histórico observado onde ele não existe.
4. **Aplicação administrativa:** entrar em Publicações com o fluxo usual;
   mostrar catálogo municipal/patriarcas e uma coleta mensal já concluída.
5. **Rastreabilidade:** abrir resultados/origem e uma divergência ou evento
   já existente, sem exibir credenciais ou dados pessoais desnecessários.
6. **Gestão de publicações:** mostrar visão, competência, seção e prévia de
   rascunho previamente preparado. Explicar a decisão de publicação e a
   imutabilidade. Não publicar/substituir/revogar conteúdo real só para demonstrar.
7. **Fechamento:** voltar à vitrine e explicar que o que está publicado fica
   estável enquanto a administração prepara novas competências.

Se for essencial executar uma coleta, usar somente cenário/destino autorizado
e ensaiado; ter resultado anterior como alternativa claramente identificado,
não como resposta recém-coletada. Se houver falha, mostrar indisponibilidade
com honestidade; não alterar permissão ou contornar segurança ao vivo.

### Checklist antes da reunião

- [ ] Registrar commit backend e versão frontend efetivamente em uso.
- [ ] Abrir Portal e Publicações no navegador da apresentação e percorrer o roteiro.
- [ ] Conferir publicação vigente, histórico e competências escolhidas.
- [ ] Deixar coleta concluída, CSV e rascunho de demonstração preparados, se necessários.
- [ ] Conferir nome/unidade/legenda dos indicadores que serão explicados.
- [ ] Manter serviços/dependências pelo procedimento conhecido; evitar atualizações de última hora.
- [ ] Não abrir console, cofre, `.env`, cookies, headers de autenticação ou logs brutos no projetor.
- [ ] Preparar capturas autorizadas ou vídeo previamente conferido como alternativa ao ambiente ao vivo.

Não é necessária uma demonstração de queda/restart de serviços para explicar
a arquitetura. Os ensaios têm seus próprios registros; não derrubar componentes
no ambiente usado pela apresentação.

## 12. Estrutura sugerida para os slides — 12 slides / 12 a 15 minutos

Reservar pelo menos metade dos slides e do tempo para a aplicação Publicações
e sua interface pública. As outras apps contextualizam a plataforma.

| Slide | Título e mensagem | Visual sugerido |
| --- | --- | --- |
| 1 | Plataforma GPP: informação confiável, gestão e divulgação | Capa institucional sóbria, sem brasão/logo não fornecido. |
| 2 | O problema: trabalho mensal repetitivo e números dispersos | Antes/depois, sem inventar métricas de redução. |
| 3 | Publicações: das fontes à informação conferida | E-Docs API, E-Flow CSV e IBGE convergindo para coleta e validação. |
| 4 | Aplicação administrativa: preparar com controle | Captura autorizada ou esquema de catálogo, coleta, visão e competência. |
| 5 | Como uma publicação se torna oficial na aplicação | Fluxo rascunho→validação→prévia→publicação; mesmo gestor permitido. |
| 6 | Portal público: resultado pronto para comunicar | Captura da apresentação com cartões e série, competência legível. |
| 7 | Mapa, histórico e visões diferentes | Mapa municipal e ranking; exemplo real autorizado, sem números inventados. |
| 8 | Duas áreas, uma fronteira clara de segurança | Administrativo autenticado versus público restrito a conteúdo divulgado. |
| 9 | Arquitetura em três camadas e responsabilidades | Diagrama simples; IAM, Publicações e demais apps na camada de negócio. |
| 10 | Padrões: evoluir sem reescrever tudo | Modularidade, serviços/adaptadores e extração gradual; filas como compartimentos. |
| 11 | Segurança, evidências e limites conhecidos | Controle no backend, auditoria, publicação congelada; marco de testes datado. |
| 12 | O que já entrega valor e próximos passos | Demo funcional; concluir isolamento/operação; decisões institucionais pendentes. |

Detalhes como nomes de settings, códigos HTTP completos e contagens de cada
rodada pertencem às notas do apresentador/apêndice, não ao centro dos slides.

## 13. Perguntas prováveis da gerência

**Já pode ser demonstrado?** Sim, pelo recorte funcional previamente definido,
com ensaio do conjunto exato. Isso não é autorização automática de implantação
institucional, exposição na internet ou encerramento do isolamento.

**É só um dashboard?** Não. Há coleta, comparação, cadastro, cálculo, escolha
editorial, prévia, versionamento e divulgação. O dashboard é a última etapa.

**Por que a mesma informação aparece em duas interfaces?** A administrativa
prepara e controla; a pública divulga uma projeção restrita da versão publicada.
Elas não compartilham as mesmas permissões, payloads ou fronteiras de cache.

**Se o cadastro mudar, muda o número que já foi publicado?** Não por simples
atualização operacional. O conteúdo congelado exige fluxo de nova versão ou
revogação conforme as regras; não é reconstruído ao abrir a página pública.

**São microsserviços?** A descrição atual é backend modular com perfis e
contratos para isolamento progressivo. A independência operacional ainda
está sendo concluída; há infraestrutura compartilhada.

**O que muda para a equipe pequena?** Mecanismos comuns evitam duplicação;
coletas/cálculos reduzem tarefas repetidas; trilhas ajudam a investigar falhas.
Suporte, retenção, capacidade e responsabilidades continuam necessários.

**Se a PRODEST falhar?** Há estados/erros e evidência conforme o fluxo. Não se
inventa dado nem se repete envio de efeito externo de forma indiscriminada.
Resultado anterior só pode ser usado segundo o contrato da competência/fonte.

**A segurança está concluída?** Há controles e testes implementados; segurança
é contínua. Retenção, operação institucional, observabilidade mínima, dados e
ativação têm gates próprios, e o futuro Monitor não foi construído.

## 14. Fontes e limites desta preparação

Referências internas, que prevalecem para detalhes de execução:

- [Plano de execução e corte de demonstração](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
- [Resultado da v0.2.0](BACKEND_V0_2_0_RELEASE_VALIDATION.md).
- [Contrato administrativo editorial](../PUBLICACOES/PUBLICACOES_ADMIN_API.md).
- [Contrato público e separação de responsabilidades](../PUBLICACOES/PUBLIC_DISTRIBUTION_CONTRACT.md).
- [Coleta E-Docs](../PUBLICACOES/EDOCS_ADMIN_API.md) e [cálculos mensais](../PUBLICACOES/EDOCS_MONTHLY_COLLECTION.md).
- [E-Flow e perfis de cálculo](../PUBLICACOES/EFLOW_ADMIN_API.md).
- [IAM e indisponibilidade](FRONTEND_IAM_INDISPONIBILIDADE.md).
- [Fronteiras de domínio](REGRAS/DOMINIOS.md), [IAM](REGRAS/IAM.md) e [segurança](REGRAS/SEGURANCA.md).
- [Gates e evidências de mutações](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
- [Journal local e limites](BACKEND_JORNAL_LOCAL.md) e [futuro Monitor](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md).

Alguns cabeçalhos antigos dos contratos/matriz ainda indicam integração
frontend pendente. Para este briefing, foram considerados o relato explícito
do responsável de funcionamento Publicações/Portal, o marco da release e a
inspeção atual dos componentes públicos frontend, sem converter isso em nova
homologação E2E. A revisão de todos esses cabeçalhos não integra esta entrega.

Preparação somente documental, com leitura de contratos/código e referências
primárias de padrões/segurança. Nenhum teste funcional, check de banco,
alteração frontend, operação Git de escrita ou mudança de configuração foi
necessário/executado por este documento.
