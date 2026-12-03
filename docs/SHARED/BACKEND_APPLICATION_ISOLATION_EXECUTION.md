# Execução do isolamento do backend — linha de base e próximos gates

**Revisão:** 2026-12-03. **Estado:** plano de execução iniciado; sem ativação dos
perfis separados, troca de proxy ou alteração de banco nesta etapa. Este
documento atualiza a sequência operacional do
[plano I0–I5](./BACKEND_APPLICATION_ISOLATION_PLAN.md) sem apagar seu histórico.
Os resultados dos ensaios continuam nos contratos dos pilotos de
[Carga](./BACKEND_CARGA_ISOLAMENTO_PILOTO.md) e
[Publicações](./BACKEND_PUBLICACOES_ISOLAMENTO_PILOTO.md).

## Objetivo e ordem

Cada aplicação deve poder ser reiniciada, publicada e revertida sem reiniciar
as demais. IAM/Portal autenticado continua autoridade de identidade e
autorização; a API pública de Publicações continua independente de sessão e
IAM. `common` é biblioteca compartilhada, não serviço de rede. Uma verificação
de saúde nunca substitui a decisão de autorização de uma operação protegida.

O trabalho restante será feito em entregas pequenas, na ordem abaixo. Mudanças
de banco, clone `_hml`, separação física de dados e cutover ficam **por último**.
O banco atual é compartilhado pelos perfis piloto e não há implantação
institucional separada de produção/homologação. Nenhum teste ou perfil opt-in
constitui autorização para ativação operacional.

### Fronteira de comunicação proposta para E1

O princípio proposto pelo responsável é que uma app de negócio não importe
modelos, serviços ou regras de outra app
de negócio, nem ler ou escrever suas tabelas. Ela conhece **contratos**:
decisão IAM para operação protegida, API versionada quando precisa de uma
resposta de outro domínio, ou evento assíncrono quando o fluxo tolera atraso.
O produtor e o consumidor não compartilham ORM ou transação entre domínios.

O gateway aqui é uma **interface/adaptador por capacidade**, não um serviço
central que repassa toda chamada. O transporte genérico, validação de contrato
e correlação podem residir em `common`; IAM/`accounts` continua dono da
política e dos dados de identidade. `core` retém mecanismos profundos de
composição, sem regras de Carga/Publicações/Ações. Funções puras de `common`
continuam chamadas locais: transformá-las em HTTP só aumentaria latência e
disponibilidade exigida. Também não inserir `ping` antes de cada método: a
decisão IAM da própria operação é a verificação autoritativa, com timeout e
falha fechada. A API pública de Publicações não passa pelo IAM.

Quando surgir comunicação entre domínios de negócio, escolher contrato
direto entre proprietário e consumidor, possivelmente por trás de um cliente
compartilhado, ou evento com entrega/idempotência definidos. Não fazer
`core`/`common` depender de uma app específica nem construir um gateway
universal sem caso concreto. Mais mensagens exigem orçamento de timeout,
retry, observabilidade e comportamento quando a dependência está fora; esse
custo deve ser explícito no contrato.

| Entrega | Trabalho | Evidência para fechar | Limite |
| --- | --- | --- | --- |
| E0 — linha de base | Reconciliar plano I0–I5, inventário I0, pilotos e worktree; registrar comprovado, opt-in e pendente. | Matriz abaixo revisada contra código e ensaios. | Não converter resultado sintético em aceite operacional. |
| E1 — fronteiras | Matriz de propriedade de rotas, tarefas, configurações, modelos e dados; inventariar imports e escritas entre apps; estabelecer verificação automatizada apenas após aprovar exceções. | Nenhuma regra de domínio nova em `core`/`common` ou outra app; teste de dependências permitidas e revisão das exceções. | Não mover módulos nem separar banco nesta entrega. |
| E2 — contrato operacional | Definir vivacidade, prontidão e estado de dependências por serviço, timeouts e respostas `401/403/503/502`; manter API pública sem dependência IAM. | Testes de IAM parado, serviço parado, proxy e WebSocket; não transformar `503` em logout nem repetir mutação automaticamente. | `/api/health/` permanece vivacidade até existir contrato distinto. |
| E3 — execução independente | Perfis reproduzíveis de IAM, Carga, Publicações e Ações PNGI; filas/workers próprios quando houver tarefas, Beat único, segredos/cache e scripts de start/stop/restart por serviço. | Reinício individual e inspeção de rotas, tarefas, Beat, filas e migrações; nenhuma tarefa executada no processo errado. | Criar perfil de Ações sem alterar sua regra de negócio; não trocar launcher/proxy em uso. |
| E4 — ensaio ponta a ponta | Repetir via proxy protegido HTTP, WS, CSRF/cookies próprios, `/interno/` bloqueado, indisponibilidade, revogação, concorrência, retomada e rollback de processo. | Registros antes/durante/depois para IAM, Carga, Publicações, Portal público e Ações; auditoria e mensagens em voo preservadas. | Somente processos, broker e credenciais descartáveis até autorização de janela. |
| E5 — gate pré-ativação | Suíte, OpenAPI, lint, segredo/dependências, compatibilidade A/B, métricas/alertas por serviço/fila e runbooks de supervisão e rollback. | Critérios verificáveis no CI e ensaios de alerta/disparo/recuperação; dois artefatos do piloto coexistem sem decisão permissiva. | Não chamar `v0.1.0` de versão anterior compatível com perfis que não continha. |
| E6 — dados e ativação | Por último: política de clone/neutralização, migração/rollback real, propriedade de schemas, rota e fila operacional, um escritor e um Beat. | Backup/restauração, janela aprovada e cutover reversível por app; observar demais serviços durante cada intervenção. | Sem banco ou cutover antes dos gates anteriores. |

## Linha de base em 26/11/2026

| Área | Comprovado em código/ensaio | Opt-in ou ainda pendente |
| --- | --- | --- |
| Processos e rotas | Existem perfis ASGI/URL de IAM, Carga e Publicações. Proxy TLS alternativo foi ensaiado, inclusive reinício individual. | Perfis e proxy em uso não foram trocados; IAM piloto ainda serve Ações PNGI. Falta perfil próprio e ensaio de Ações. |
| IAM e API pública | Decisão IAM v1 e consumidor remoto de Carga/Publicações foram ensaiados. `401`, `403` e `503` falham fechados; API pública de Publicações seguiu disponível com IAM parado. | Flags dos consumidores são opt-in; canal e credenciais reais, compatibilidade de binários e monitoramento operacional não estão aprovados para corte. |
| Tarefas | Filas de Carga/Publicações e Beat único foram ensaiados. Em 30/11, a interrupção do worker `solo` deixou mensagens não confirmadas e ambas foram reentregues após reinício. Em ensaio distinto com `prefork`, a morte apenas do filho que executava a tarefa **não** reentregou a mensagem de Carga nem a de Publicações; o processo principal permaneceu ativo. Os quatro casos usaram Redis descartável e interceptaram tarefas reais registradas antes da lógica de domínio. Revogação em tarefas de domínio tem testes. | A recuperação por estado persistido precisa ser validada com worker/Beat da topologia final. Os ensaios não cobrem efeito externo, idempotência após gravação parcial, mensagens operacionais em voo nem métricas/alertas de fila. A recuperação de revisão E-Docs órfã está atrás de flag desligada até atualização coordenada de workers. |
| Mutações e auditoria | Matriz dinâmica cobriu 80 rotas mutáveis com `401/403/503` antes do handler; testes representativos confirmaram ausência de gravação quando IAM caiu. | Falta verificar efeito e auditoria de cada mutação autorizada e negação, com escopo por objeto quando aplicável. |
| Migração | Ambos os perfis de domínio bloqueiam migração. Backup, restauração e reversão 0016/0015 foram ensaiados em banco descartável. | Plano operacional de migração única, compatibilidade A/B, rollback do binário e restauração da implantação real ficam para E5/E6. |
| Saúde e observabilidade | `/api/health/` é vivacidade; `/api/ready/` verifica o banco local nos perfis piloto e monólito. Prontidão individual e falha `502` foram ensaiadas no proxy TLS alternativo. ID de correlação chegou do proxy TLS ao log IAM em ensaio anterior. | Queda real do banco, prontidão na topologia operacional futura, métricas por serviço/fila, limiares e alertas de dependências ainda faltam. Ver [E2](./BACKEND_APPLICATION_ISOLATION_E2_READINESS.md). |

O resultado `prefork` não é autorização para configurar reentrega automática
de tarefas que podem fazer `POST` externo: a fila não conhece se o efeito
remoto aconteceu. Em Carga, o Beat reencontra envios pendentes, mas a marca
durável `ENVIO_EXTERNO_INICIADO` bloqueia um segundo envio da mesma tentativa;
uma resposta perdida exige reconciliação. Em Publicações, o Beat reencaminha
coletas ainda `SOLICITADA`; uma revisão `EXECUTANDO` interrompida só é
encerrada como erro após o limite configurado se
`GPP_EDOCS_ORPHAN_RECOVERY_ENABLED` estiver ativo. Essa flag permanece
desligada por padrão até que todos os workers adotem o bloqueio de execução.
Esses fluxos de recuperação precisam de ensaio ponta a ponta separado antes
do corte, inclusive verificação de auditoria e apresentação ao usuário.

Em 30/11, um ensaio com Beat e worker reais do piloto, Redis descartável e
`test_gpp_plataform` comprovou que uma revisão E-Docs `SOLICITADA` antiga é
reencaminhada na **mesma revisão**, gera um evento `REENCAMINHADA` e entrega a
tarefa de processamento à fila de Publicações. O processamento foi
interceptado antes de acessar E-Docs. Outro ensaio deixou uma revisão
`EXECUTANDO` antiga sem alteração com a recuperação de órfãs desligada; ao
ligar a flag somente no ambiente descartável e reiniciar worker/Beat, a
revisão passou a `ERRO` com código `ExecucaoInterrompida` e um evento de
auditoria. Nenhum destes ensaios autoriza ativar a flag operacionalmente:
coexistência de versões, fonte externa em voo e apresentação no frontend
continuam pendentes.

No ensaio equivalente de Carga, um worker `prefork` real foi interrompido
no filho **depois** de persistir `ENVIO_EXTERNO_INICIADO` e imediatamente
antes da resposta externa simulada. O Beat real reencontrou o envio após
antecipar somente `datproximaconsulta` no banco de testes; a segunda execução
gravou `REENVIO_AUTOMATICO_BLOQUEADO`, manteve `idexternocarga` vazio e não
fez segundo `POST` simulado. O ensaio usou `test_gpp_plataform`, Redis
descartável e cliente PRODEST substituído no worker. Isso comprova o
bloqueio local do reenvio, **não** o estado remoto nem a conciliação de uma
resposta perdida. A tentativa permanece exigindo verificação humana/fluxo
próprio; não é seguro inferir que a PRODEST recebeu ou rejeitou o envio.

### Regra de paridade IAM para E3 em diante

Qualquer alteração no contrato ou na implementação **compartilhada** do IAM
deve ser revista e testada na mesma entrega para Carga, Publicações e Ações
PNGI; incluir Portal autenticado quando a alteração afetar sessão, login,
roles, permissões ou menus. Não declarar a entrega concluída com apenas um
consumidor adaptado. A matriz mínima é: cookie exato da aplicação, decisão
por permissão e escopo, credencial M2M exclusiva, revogação, CSRF, respostas
`401`/`403`/`503`, auditoria/correlação, tarefas em curso quando existirem,
rotas/proxy e testes de regressão de cada consumidor. Uma regra específica
de domínio só será compartilhada após confirmar que o contrato é realmente
comum, não por semelhança de implementação.

O incremento de E3 adicionou o **produtor IAM opt-in** de Ações PNGI em
`/interno/iam/v1/decisoes-acoes/` e o consumidor HTTP opt-in, preservando o
modo monolítico. O validador de unicidade das credenciais M2M cobre Carga,
Publicações e Ações, inclusive decisões de atividades de Carga/Publicações.
O consumidor aceita apenas `gpp_session_ACOES_PNGI`, decide cada permissão
no IAM, mantém CSRF e responde `401`/`403`/`503` sem autorizar por cache local.
O teste ponta a ponta usa o endpoint produtor e o cliente HTTP real, mas
substitui a rede por `Client`; não é ensaio de canal operacional.

Há dois novos perfis **opt-in**: `acoes_piloto` serve só as rotas de Ações,
vivacidade e prontidão; `plataforma_quatro_piloto` serve IAM/Portal sem as
rotas de Ações. O primeiro bloqueia migrações e não registra tarefas nem
Beat; o segundo mantém o Beat único. O piloto de três processos, proxy e
launcher em uso não foram alterados. A credencial M2M exclusiva de Ações
**não foi provisionada**; o produtor retorna `404` sem ela e o consumidor
falha fechado. Não subir os novos perfis simultaneamente ao perfil IAM de
três processos, que ainda oferece as rotas de Ações.

Nesta rodada, 186 testes conjuntos de IAM, Portal, Carga, Publicações e
Ações passaram em `test_gpp_plataform`; os perfis novos passaram no
`manage.py check`, seus ASGI importaram com settings corretos e os dois
schemas OpenAPI validaram. A suíte completa de Ações e o teste estático de
fronteiras passaram (195 testes). O proxy alternativo de quatro processos
(`infra/publicacoes-dev/compose-isolamento-quatro.yaml`) e um ensaio TLS
descartável foram adicionados sem alterar o proxy em uso. O ensaio usa
credenciais sintéticas e `test_gpp_plataform`; verificou encaminhamento,
cookie próprio, revogação e parada individual de Ações sem derrubar os demais
processos. Outro ensaio parou o IAM e confirmou `503` sem gravação em Ações,
mantendo a API pública de Publicações acessível. A inspeção das mutações
aninhadas de Ações identificou e corrigiu a possibilidade de criar ou mover
um filho para uma Ação diferente da URL; as três rotas agora recusam o
vínculo divergente. A suíte de Ações passou com 199 testes. Para fechar E3,
ainda faltam credencial/canal operacional do piloto, ensaio de reinício
individual com tráfego em voo, inspeção das demais mutações e efeitos de
auditoria (especialmente exclusões) e observabilidade. A
migração/ativação real permanece no gate E6. Nenhuma senha do PostgreSQL
será trocada nesta etapa.

Em 30/11/2026, um ensaio adicional no proxy TLS descartável reiniciou
**individualmente** Carga, Publicações e Ações PNGI na mesma porta. Durante
cada parada, a rota de saúde do processo parado respondeu `502`; IAM e
as rotas protegidas dos outros dois domínios continuaram atendendo. Após o
reinício, o domínio
voltou a responder `200` sem reiniciar o IAM. A vitrine pública permaneceu
disponível quando Carga ou Ações pararam; durante a parada de Publicações,
ela respondeu `502` e voltou depois. Esse teste não cobre mensagens de fila
em voo.

Outro ensaio de 30/11/2026 segurou, por bloqueio transacional **apenas no
`test_gpp_plataform`**, a leitura de Eixos de Ações PNGI. A sondagem de
`pg_stat_activity` confirmou a requisição em espera por lock antes de parar
o processo. O proxy devolveu `502` à leitura interrompida, enquanto IAM,
Carga, Publicações e a vitrine pública continuaram atendendo. Após liberar
o lock e reiniciar Ações na mesma porta, a leitura voltou a `200`. A prova
vale para **leitura em voo**, não para mutação parcialmente executada,
resposta de fonte externa ou tarefa Celery já iniciada; estes permanecem
como ensaios separados antes do cutover.

O ensaio de **mutação em voo** de Ações PNGI trouxe um limite distinto: um
`POST` autorizado para criar uma vigência já esperava um lock no PostgreSQL
de testes quando o processo foi parado. O proxy devolveu `502`; após o lock
ser liberado, a gravação pôde ser confirmada no banco, com o autor auditado,
mesmo sem reiniciar Ações. O reinício não repetiu a operação. Logo, `502` ou
perda de conexão **não prova rollback** de comando já enviado ao banco.
Uma nova tentativa automática poderia duplicar a vigência. Este resultado
não contradiz a garantia anterior de `503` **antes do handler** quando o IAM
está fora: são momentos diferentes do fluxo. Para operações críticas, o
próximo contrato precisa definir chave de idempotência ou reconciliação
por identificador/estado canônico antes de permitir retry. Não adicionar
retry genérico no proxy nem no cliente. Este ensaio cobre um `INSERT`
isolado, não transação com várias escritas ou efeito externo.

### WebSocket já estabelecido sob queda do IAM (01/12/2026)

O ensaio TLS de Carga e Publicações aceitou as duas conexões com o IAM ativo,
parou somente o IAM e observou o fechamento ocioso de ambas com `4413`.
A API pública de Publicações continuou acessível. Foram usados processos
descartáveis, `test_gpp_plataform` e intervalo de revalidação de 30 s somente
no runner. Os testes dos dois consumidores junto ao ensaio real passaram
com **31 aprovados**. Os 13 testes do piloto Celery também passaram na
execução anterior desta rodada; essa execução tinha falhado apenas no novo
ensaio WebSocket, antes da correção abaixo.

Daphne/Autobahn rejeitou `1013` ao enviar o frame de fechamento. O contrato
anterior estava coberto por mocks de `close`, que não exercitavam o
transporte. Os consumidores de Carga e Publicações passaram conjuntamente
a usar `4413` (indisponibilidade temporária), com atualização dos testes e
do contrato para o frontend. Sessão inválida (`4401`), negação (`4403`) e
HTTP (`503 servico_iam_indisponivel`) permanecem iguais. O frontend deve
reconhecer `4413` e preservar contexto/sessão; nenhum arquivo frontend foi
alterado nesta entrega. Esse teste não fecha os gates de observabilidade,
compatibilidade de binários ou ativação operacional.

### Pendência de inicialização sem ordem fixa (27/11/2026)

Os serviços de Carga, Publicações e Ações PNGI não devem depender de o IAM
ser o primeiro processo a subir. Se uma aplicação iniciar antes dele, deverá
permanecer operacionalmente recuperável, aguardar a disponibilidade do IAM
para operações protegidas e passar a atendê-las quando o IAM estiver pronto,
sem reinício manual. Durante a indisponibilidade, essas operações devem
continuar falhando fechadas com o contrato `503 servico_iam_indisponivel`,
sem executar mutações nem interpretar a falha como sessão revogada. A API
pública de Publicações permanece independente do IAM.

O comportamento mínimo de **recuperação por operação** foi comprovado em
30/11/2026 no piloto TLS descartável: os três consumidores iniciaram antes
do IAM, responderam `503` nas rotas protegidas, passaram a autorizar após
o IAM subir sem reinício e voltaram a `503` quando ele parou. A API pública
de Publicações permaneceu acessível. Isso funciona porque a decisão IAM é
consultada novamente a cada operação, sem cache de indisponibilidade.

**Não há espera bloqueante no startup nem prontidão de autorização
implementadas.** `/api/health/` comprova somente vivacidade e `/api/ready/`
verifica o banco local; ambos podem responder `200` no domínio enquanto o
IAM está fora. Esse desenho preserva a API pública de Publicações, mas não
fornece um sinal único para um supervisor só liberar tráfego administrativo
quando a autorização estiver pronta. Em etapa posterior, definir supervisão,
estado de dependência/alerta e ensaio de todas as ordens de subida e de
recuperação, sem transformar o probe em autorização permissiva nem
introduzir retry automático de mutações.

Um serviço de monitoramento separado foi indicado como evolução futura.
Ele poderá receber sinais operacionais de cada serviço (estado, volume de
requisições, travamentos e timeouts, inclusive de banco), mas **não** integra
esta etapa nem substitui os contratos locais de saúde, autorização e falha
fechada. O protocolo, o armazenamento e os alertas serão definidos antes de
sua implementação, sem torná-lo dependência síncrona de cada requisição.

### Lacuna de auditoria em Ações PNGI (30/11/2026)

Os sete `ModelViewSet` de Ações PNGI oferecem exclusão. `AuditableMixin`
grava snapshots do autor em criação e atualização, mas não implementa
`perform_destroy`; não há evento de exclusão persistido na app. Excluir
uma Ação também pode eliminar por cascata seus prazos, destaques,
anotações e relações com responsáveis. Assim, a trilha atual não permite
reconstruir com segurança quem excluiu o conjunto e quais objetos foram
atingidos. **Não classificar a auditoria de mutações como concluída.**

Antes de ativar o perfil isolado, definir evento transacional de exclusão
com identidade IAM validada, ID de correlação, recurso, IDs e snapshot
mínimo dos objetos atingidos (sem dados pessoais desnecessários). Ensaiar
sucesso, negação, `503` do IAM, falha de banco/rollback e cascata; nenhum
evento de sucesso pode sobreviver à reversão da transação. O desenho e a
migração desta auditoria ficam para incremento próprio, sem mudança de
modelo neste ensaio de inicialização.

Os números de testes acima são evidência **histórica** dos documentos dos
pilotos; não são resultado de uma execução feita por este plano. Antes de
usar qualquer evidência como gate, repetir a suíte relevante no checkout e
topologia da entrega correspondente.

## Primeiro incremento: E0 → E1

1. Publicar este registro e apontar o plano e o inventário antigos para a
   linha de base atual, preservando os detalhes históricos.
2. Catalogar dependências de produção e escritas por app. Distinguir
   dependência aceita de IAM/`core`/`common`, compartilhamento legado e import
   de regra de negócio entre domínios. O catálogo será a entrada para a regra
   automatizada, não uma proibição inferida de nomes de arquivo.
3. Em seguida, pactuar exceções e implementar teste estático no CI, sem
   reestruturar módulos nem alterar comportamento. Encerrar E1 apenas após
   checar os casos de Carga, Publicações, Ações PNGI e Portal público.

### Inventário inicial de imports de produção (E1 em andamento)

Leitura estática de arquivos Python das quatro apps, excluindo testes e
migrações, em 26/11. Isto **não** cobre acesso dinâmico por `apps.get_model`,
configuração Django, consultas SQL, relacionamentos de modelo nem escrita
cruzada; essas verificações são o próximo item de E1.

| Consumidor | Dependência entre apps identificada | Tratamento a avaliar |
| --- | --- | --- |
| Carga | `consumers.py` usa `core.services.autorizacao_iam_local`; `permissoes_iam.py` herda `core.permissions.CanPermission`. | Confirmar que o piloto remoto não depende da política local ao ativar; manter modo legado até corte. |
| Publicações | `permissoes_iam.py` importa `accounts.services.authorization_service` e `core.permissions`. | Substituir a dependência local de autorização pelo contrato remoto no corte, preservando o modo legado até lá. |
| Ações PNGI | `views.py` importa `core.permissions.CanPermission`. | Definir seu perfil e contrato IAM; não assumir que o guard atual já é remoto. |
| Portal autenticado | `views.py` e `serializers.py` consultam modelos de `accounts`. | É parte da fronteira IAM/Portal, não da API pública de Publicações. |
| `common` | `common/permissions.py` reexporta `core.permissions` por compatibilidade. | Inversão conhecida: não transportar o reexport para uma biblioteca independente sem contrato. |

Não foram encontrados imports Python diretos de produção entre os três
domínios Carga, Publicações e Ações PNGI nessa varredura. A constatação é
limitada a imports literais e não valida propriedade de tabelas ou efeitos.

A introspecção dos modelos carregados encontrou 25 modelos de Carga no schema
`carga_org_lot`, 27 de Publicações em `publicacoes` e 10 de Ações PNGI em
`acoes_pngi`, sem relação ORM **ativa** entre essas apps. Isso não valida o
catálogo do banco nem migrações antigas: migrações iniciais de Carga e Ações
referenciam `AUTH_USER_MODEL`, e a antiga FK de preferência E-Flow em
Publicações só foi removida pela migração 0015. Não executar migração isolada
ou clonar banco com base apenas no estado atual dos modelos.

**Gestão futura:** o Portal deverá abrigar inicialmente as páginas de
administração de usuários, perfis, capabilities e demais recursos IAM.
O gestor do Portal terá escopo global; posteriormente, gestores das
aplicações poderão usar páginas equivalentes, limitadas aos recursos da
própria aplicação. Essas páginas deverão consumir contratos do serviço IAM,
com autorização e escopo por objeto validados no backend. As APIs atuais
oferecem apenas parte dessas operações; a gestão delegada completa ainda
não está implementada.

O eventual compartilhamento de patriarcas confirmados entre Publicações e
Carga permanece aberto para discussão posterior. Não é requisito deste
incremento de isolamento; o IAM autoriza ações, mas não é proprietário do
cadastro de patriarcas.

**Após concluir o isolamento:** revisar a repetição automática de `POST` à
PRODEST após `401` e classificar cada futura operação síncrona de escrita
(inclusive lotações) quanto a idempotência, consulta de reconciliação e
resultado remoto indeterminado. O cliente atual renova o token e repete uma
vez qualquer método após `401`; a proteção durável da tentativa impede
reenvio por outra task, mas não impede essa repetição dentro da mesma
chamada. Não alterar esse fluxo durante E2–E5 nem afirmar que uma falha
de rede prova rejeição pela PRODEST. Antes de mudar o `POST`, confirmar o
contrato remoto e acrescentar testes da resposta `401`, timeout após aceite
e queda entre aceite remoto e persistência local.

Na retomada de 26/11, as quatro verificações de fronteira E1 passaram por
execução direta sem banco e pelo `pytest -q --no-cov --tb=line` no banco
permanente `test_gpp_plataform` (4 aprovados); `manage.py check` passou.
A primeira tentativa no executor restrito não alcançou as asserções por
falta de conexão ao PostgreSQL; a repetição com acesso resolveu a limitação.
A inspeção de rotas confirmou os perfis piloto separados, mas Ações PNGI
ainda está no perfil IAM. A próxima frente funcional é E2 (prontidão e
dependências), sem antecipar o cutover ou a discussão de patriarcas.

**Leituras e exceções atuais:** Publicações ainda importa
`AuthorizationService` de `accounts` no caminho local legado; Carga,
Publicações e Ações usam `core.permissions` no modo atual. O Portal
autenticado consulta `Aplicacao` e `UserRole` por estar composto no serviço
IAM/Portal; se virar processo próprio, precisará de DTO IAM em vez de ORM.
`common/permissions.py` reexporta `core.permissions` por compatibilidade.
Esses caminhos não são autorização para criar novos imports. Os pilotos IAM
remotos são opt-in e não eliminam imediatamente o modo monolítico.

O primeiro controle automatizado está em
`apps/core/tests/test_fronteiras_dominio.py`: proíbe imports literais entre
apps de negócio, relações ORM ativas entre elas, imports de domínios em
`core`/`common` e novos imports diretos do IAM nas apps de negócio. Duas
exceções legadas de Publicações são congeladas por caminho exato, não
aprovadas como destino. A revisão estática de acessos dinâmicos e SQL foi
acrescentada em 01/12/2026, conforme o incremento abaixo. URLs e jobs/Beat
continuam sujeitos aos testes próprios dos perfis, e o catálogo físico do
banco permanece no gate E6. O modo legado precisa de alternativa pronta
antes de remover suas exceções.

### Incremento E1 — acessos dinâmicos e SQL (01/12/2026)

A varredura de **146 arquivos Python de produção** cobriu Carga (57),
Publicações (45), Ações PNGI (7), `core` (18) e `common` (19), excluindo
testes e migrações. Não encontrou chamadas de `get_model`, importadores
dinâmicos ou consultas SQL que leiam/escrevam tabelas de outro domínio.
As duas exceções de imports literais IAM de Publicações continuam
explícitas; esta verificação não as remove nem aprova novos usos.

| Caminho revisado | SQL direto permitido | Finalidade |
| --- | --- | --- |
| `common/health.py` | `SELECT 1` | Prontidão do banco do processo. |
| `apps/pub_institucional/services/bloqueio_coleta_edocs.py` | `SELECT pg_try_advisory_lock(%s)` e `SELECT pg_advisory_unlock(%s)` | Bloqueio de sessão da execução E-Docs; não consulta cadastro de outra app. |

O analisador em `apps/core/tests/analise_fronteiras.py` exige revisão para
novos acessos SQL, mesmo no arquivo já permitido: congela as três
instruções acima, com caminho exato. Detecta `cursor`, `execute`,
`executemany`, `callproc`, `raw`, `extra` e `RawSQL`, inclusive alias de
import declarado no arquivo. Imports dinâmicos (`import_module`,
`__import__` e `import_string`) e `get_model` não podem alcançar outro
domínio ou abrir novo acesso direto do domínio ao IAM. Destinos não
literais/relativos exigem revisão; importar apenas o namespace `apps`
também é recusado, pois pode ocultar o destino no `fromlist`.

O teste de relações ativas foi ampliado para qualquer app externa ao
domínio, incluindo IAM/auth; outro teste verifica o schema declarado no
`db_table` de cada modelo. Ambos passaram. **São metadados Django, não uma
nova consulta às constraints do PostgreSQL**, nem prova de permissões
efetivas no banco. Nenhum modelo ou migração foi alterado.

Os módulos `test_fronteiras_dominio.py` e `test_fronteiras_dinamicas.py`
passaram com **48 testes** usando as fixtures em `test_gpp_plataform`.
Incluem regressões com aliases, argumentos nomeados, destinos dinâmicos,
SQL interpolado e tentativa de ampliar uma exceção pelo mesmo arquivo.
Flake8 passou, Pylint ficou em 10/10, `manage.py check` e
`git diff --check` passaram. O pipeline existente executa esses módulos
pela descoberta da suíte completa; não houve execução remota de CI nesta
rodada.

Limites: a análise não resolve reflexão arbitrária, aliases construídos
por atribuição, código gerado, bibliotecas externas que consultem modelos
ou permissões físicas. Os imports dinâmicos de `config/asgi*.py` são
composição de processo e continuam nos testes de rotas/perfis, fora desta
varredura de domínio. E1 permanece condicionado à revisão dessas
fronteiras e às exceções legadas; não declarar todo o isolamento concluído.

### Incremento E3 — entrada reproduzível e operação individual (01/12/2026)

O [procedimento E3](BACKEND_APPLICATION_ISOLATION_E3_EXECUCAO.md) e a entrada
`scripts/executar_servico_isolado.py` fixam APIs, filas e componentes permitidos.
Sem flag apenas apresentam argv; `--verificar` inspeciona configuração sem
rede/setup Django; `--executar` exige preflight e lock antes de `execv` em
primeiro plano, sem autoreload. Apenas IAM oferece Beat; apenas Carga e
Publicações oferecem worker. Locks são locais ao checkout, não detectam
launchers antigos e não substituem a coordenação de Beat único na janela.

Corrigidas duas divergências: Carga herdava flags remotas desligadas do modo
monolítico e a plataforma de quatro não fixava seu produtor de decisões de
Carga. Agora esses settings **opt-in** são explícitos, sem alterar `.env` ou
`development`. Outro problema encontrado no comando novo foi corrigido:
importar `config` cedo demais materializava o settings monolítico via Celery.
O manifesto fica em `scripts`, sem esse efeito, e a escolha precede o import.
Há regressão em subprocesso novo, não somente settings já carregados no pytest.

Passaram **93 testes**, incluindo preflight/composição e todos os sete ensaios
reais do módulo de quatro ASGI/proxy TLS, com `test_gpp_plataform`. O runner
usa o novo preflight e não mascara as flags reais desses perfis. Um teste
que exige opt-in para criar banco descartável permaneceu pulado, coerente
com deixar banco por último. O lock foi testado também atravessando `exec`
real e encerramento por `SIGTERM`. Flake8 passou, Pylint 10/10,
`manage.py check` e `git diff --check` passaram. Não é prova da suíte completa
ou de workers/Beat operacionais iniciados pela ferramenta.

A revalidação Celery identificou uma dependência no ensaio de recuperação
Carga: criava envio sem autor e tentava desligar a guarda por ambiente.
Com o perfil explícito, o runtime corretamente não enviou. Corrigidos apenas
fixture/runner: ator persistido, guarda mantida ativa e decisão sintética
validando usuário, ação/correlação e contabilizando revalidações. Não há
backfill de autoria nem bypass na aplicação. Registros legados sem solicitante
devem ser inspecionados na janela antes do corte.

Após corrigir o ensaio, passaram **13 testes Celery** em Redis descartável e
**18 de revogação de atividades de Carga**, com `test_gpp_plataform`: 31
adicionais, totalizando **124 aprovados e um pulado** nas duas execuções
finais deste incremento. O cenário de queda/reagendamento preservou um
único POST sintético à PRODEST, com pelo menos duas revalidações de atividade.
Flake8 e Pylint 10/10 passaram também nos arquivos Celery alterados;
`manage.py check` passou nos quatro perfis. Nenhuma chamada externa operacional
foi feita e não se trata da suíte completa ou de execução remota de CI.

O preflight local passou em Publicações, mas detectou token exclusivo
ausente/inválido de Carga e Ações (também exigidos pelo IAM de quatro).
Não foram provisionados/exibidos/rotacionados segredos. Nenhum serviço ou
proxy em uso foi alterado, nenhum comando `--executar` foi usado fora dos
testes sintéticos, e não houve migração ou alteração do banco operacional.

Próximos gates sem banco: compatibilidade real A/B e rollback de binário,
revisão das mutações/auditoria a partir de Carga e Publicações e projeto do
contrato de observabilidade alinhado ao Monitor. As ressalvas abaixo ajustam
o sequenciamento, sem apagar lacunas conhecidas. Provisionamento M2M e inspeção
de consumidores legados pertencem à janela autorizada. E3 continua parcial;
banco/cutover permanecem em E6.

### Ajuste de referências e observabilidade (01/12/2026)

**Ações PNGI está em estágio embrionário**, conforme esclarecimento do
responsável. Não será o modelo para auditoria, regras ou instrumentação das
demais aplicações. A revisão de fluxos maduros parte de Carga e Publicações.
Ações continua nas verificações compartilhadas de IAM, fronteiras, rotas e
reinício independente. Sua lacuna de auditoria de exclusões permanece
registrada separadamente; não foi corrigida nem dispensada. Bloqueios reais
de segurança/funcionamento continuam exigindo tratamento, sem promover uma
reformulação funcional da aplicação como pré-condição genérica do isolamento.

O futuro Monitor não é apenas uma tela de disponibilidade: deve receber
sinais de vida/saúde e permitir monitorar **todos os métodos de negócio**,
além de autenticação e autorização, complementando logs e auditoria. Projetar
o que o Monitor recebe/faz antes de espalhar um mecanismo por todas as apps.
O objetivo e as questões ainda não decididas estão nos
[requisitos de observabilidade e Monitor](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md),
vinculados a `PUB-022`. Não há protocolo/API/biblioteca aprovada nesta revisão.

Pode-se continuar o isolamento e seus ensaios sem criar o Monitor agora.
Preservar os probes, logs e correlação existentes. Métricas/alertas continuam
pendentes, mas sua implementação transversal deve seguir o contrato a definir,
não uma solução descartável por app. Delimitar explicitamente o mínimo de
observabilidade para ativação; nem dispensar o gate nem exigir automaticamente
o Monitor completo nesta fase. Banco e ativação continuam por último.

### Incremento E5 — duas revisões reais (01/12/2026)

Após autorização, o incremento anterior foi registrado no commit **local**
`67df829`, sem push/tag/release. O novo ensaio compara esse commit B com o
piloto A `b2b556b`; nenhum usa `v0.1.0` como revisão isolada anterior.
Ver [matriz, manifests e limites](BACKEND_APPLICATION_ISOLATION_E5_COMPATIBILIDADE.md).

Passaram **24 testes**: combinações IAM/domínios A/A, A/B, B/A, B/B;
cookies próprios e revogação; retorno B → A de cada uma das quatro APIs
sem reiniciar os demais processos; contrato de mensagens de processamento
de Carga/Publicações nos dois sentidos, em Redis e workers reais, com `run`
interceptado antes do negócio. Artefatos são fontes Python/requirements por
commit com hashes verificados, usando o mesmo ambiente virtual. O executor
não lê `.env` operacional, não copia segredos e só usa `test_gpp_plataform`.
Flake8 passou, Pylint 10/10 e `manage.py check` passou. O CI de testes passa
a buscar histórico completo, mas não foi executado remotamente.

**Gate continua parcial:** A tem limitações conhecidas, inclusive o fechamento
WebSocket `1013` incompatível com o transporte instalado. O retorno HTTP do
ensaio não aprova A como rollback operacional. Não houve execução real do
negócio nas tarefas, mudança de dependências, migração, troca de proxy em uso
ou validação completa de DTO público preenchido. Elegibilidade das versões,
contratos afetados por mudanças futuras e dados continuam exigindo aceite
próprio. A diretriz de Monitor permanece a definida acima, sem instrumentação
transversal antecipada.

### Incremento E5 — efeitos autorizados e auditoria (01/12/2026)

Revisão dos fluxos maduros começou pelos itens de organograma de Carga e
pelas visões editoriais de Publicações. Foram reproduzidas e corrigidas
gravações parciais diante de falha de auditoria/M2M, sobrescrita do criador
de vínculos retidos e aceitação indevida de seleção personalizada vazia.
O [relatório por operação](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md)
separa as evidências das lacunas de histórico, concorrência e demais endpoints.

A suíte ampliada também expôs contaminação do banco de testes: `CASCADE`
não limpava tabelas em schemas independentes fora do `search_path`. O backend
exclusivo de testes passou a incluí-las no flush, com guarda e três regressões.
Não há mudança de engine operacional, modelo, migração ou ativação de perfil.
Monitor e banco/cutover permanecem nas etapas acordadas.

Validação: **537 testes aprovados** na regressão ampliada (um aviso conhecido
de `fork` no ensaio de revogação); após ajuste final de data de auditoria,
**66 aprovados** nos testes direcionados e fronteiras, sem somar os totais.
`manage.py check`, Flake8 e diff passaram; Pylint 9,98/10 supera o limiar do
projeto com avisos explicitados no relatório. OpenAPI validou sem erros e
com nove avisos de nomes de enums. Não houve suíte completa ou CI remoto.

### Incremento E5 — coletas e reconciliação E-Flow (01/12/2026)

Segunda rodada de efeitos autorizados: solicitação e reencaminhamento E-Docs,
conclusão de coleta mensal, upload E-Flow e reconciliador dos dois perfis.
Os testes reproduziram e motivaram quatro correções em E-Flow: início com
auditoria atômica, recarga do estado após rollback (sem salvar totais derivados
de linhas desfeitas), transição de erro auditada atomicamente e transação
própria na reconciliação de perfis, inclusive quando usada pelo comando.

Não houve modificação em guardas/contratos IAM compartilhados, nomes de tarefa,
DTO público, modelos ou migrações. A
[matriz por operação](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md)
distingue handlers/serviços com PostgreSQL real de transporte IAM/Redis
simulado e preserva o gate parcial. Queda persistente de auditoria pode deixar
um início E-Flow `EM_PROCESSAMENTO`; sua reconciliação operacional ainda precisa
de contrato. Não foi criado retry automático ou recuperação silenciosa.

Regressão ampliada: **558 testes aprovados**, incluindo **21 novos casos**
de coletas. Flake8, Pylint 10/10 nos dois Python da rodada, check Django,
diff e 55 links locais passaram. OpenAPI validou sem erros, com nove avisos
de nomes de enums. Os totais anteriores são históricos e sobrepostos,
não números para somar. Nenhum comando de importação/reconciliação foi
executado na base operacional; não houve suíte completa ou CI remoto.

### Incremento E5 — catálogo e inclusão em lote (01/12/2026)

Retomada a revisão interrompida do catálogo: início e transição de falha
agora são atômicos com auditoria, e contagens/hash desfeitos por rollback
não são reaproveitados no registro de erro. Decisões individuais e manutenção
manual tiveram efeitos/autoria/rollback verificados, sem aplicação silenciosa
de dados remotos ao cadastro definitivo.

Foi atendido o pedido de inclusão em lote dos patriarcas novos de uma coleta,
mantendo justificativa/comentário obrigatório, permissão técnica existente e
auditoria individual. Conflito ou falha em um item desfaz o lote inteiro.
Ver [contrato](../PUBLICACOES/EDOCS_ADMIN_API.md) e
[matriz de evidências](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

A matriz dinâmica passa a **81 rotas mutáveis / 243 combinações IAM**; com
25 casos novos de catálogo e 15 de lote, a rodada direcionada teve **283
aprovações**. Valores 80/240 acima permanecem históricos. Não há modelo,
migração, alteração IAM compartilhada, ativação, frontend ou escrita no banco
operacional. Concorrência real e observabilidade permanecem nos gates próprios.

Validação final: **605 aprovados**, incluindo 25 novos casos de catálogo e
19 de lote; a matriz IAM mantém 81/243. A asserção antiga do mapa de permissões
foi atualizada para exigir a nova ação com a permissão já existente. Flake8,
check, diff e 58 links passaram; Pylint 9,99/10 com avisos legados explicitados.
OpenAPI validou sem erros, com nove avisos de enums e cookie próprio na ação
nova. Não se trata da suíte completa do repositório, CI remoto ou aprovação
do gate operacional.

### Incremento E5 — workflow editorial (01/12/2026)

As oito mutações editoriais passaram a ter matriz explícita de efeitos,
autoria, negativas IAM e rollback. Corrigidos evento ausente ao adicionar
seção, ausência de versão obrigatória ao publicar, erros de unicidade na
repetição de ordem/substituição e metadados de atualização da versão
substituída. Não altera decisão funcional, modelos, migrações ou IAM
compartilhado. `acoes_disponiveis` não oferece segunda substituição.
Suas consultas IAM são resolvidas antes da gravação: foi reproduzido e corrigido
um `503` tardio, que antes podia ocorrer depois de persistir a mutação. Decisões
não são reutilizadas entre requisições; demais recursos ainda exigem revisão
desse mesmo padrão, sem mudança do contrato IAM compartilhado.

Três disputas usam duas transações reais no PostgreSQL de testes; falhas
de auditoria/cálculo e erro SQL restauram o agregado. A fronteira pública foi
exercitada após substituição/revogação real, sem consultar IAM nem recuperar
versão revogada como vigente. Ver escopo, evidências e limitações na
[matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

Municípios e demais mutações ainda exigem revisão própria. Histórico completo
de visões, recuperação de estados órfãos em falha persistente de auditoria,
Monitor e ativação permanecem pendentes; banco operacional fica em E6.

Validação final desta rodada: **696 aprovados**, incluindo **91 novos casos
editoriais**; rodada direcionada editorial/matriz IAM: **334 aprovados**.
As contagens se sobrepõem. Flake8 aprovado; Pylint 9,98/10 com avisos legados
de extensão/complexidade; check Django sem problemas, sem novas migrações no
dry-run; OpenAPI zero erros/nove avisos de enums; diff e 66 links locais
validados. Sem suíte completa do repositório, CI remoto ou aceite operacional.

### Incremento E5 — cadastros e composição de apresentação (02/12/2026)

Retomado após `175ca42`, com worktree inicialmente limpo. Reproduzido o risco
IAM após gravação em Municípios/Patriarcas e, na mesma varredura, em decisões
de divergência, coleta mensal e preferência E-Flow (inclusive GET inicial).
O adaptador administrativo existente de Publicações agora resolve as decisões
auxiliares antes do handler e as reaproveita somente na própria requisição.
Guarda, cookie exato e cliente IAM não mudam; API pública continua independente.

Corrigida a permissão de `corrigir_cadastro` na lista de ações e a autoria de
encerramento das vigências, tanto manual quanto pela implantação observada.
Novos testes exercitam seis mutações, rollback/SQL, negações, callbacks, quatro
disputas concorrentes e os demais consumidores de apresentação. A rodada
dirigida final passou com **438 testes**, incluindo a regressão editorial
anterior e dois casos de prévia GET (negação própria versus ação auxiliar).
Regressão ampliada final: **800 aprovados**, incluindo Carga, Publicações,
matriz IAM e proteção da limpeza, em `test_gpp_plataform`. Django check,
dry-run de migrações, OpenAPI (zero erros/nove avisos de enum), Flake8 e Pylint
também executados; não equivalem a teste remoto de transporte/ativação.
Ver a [matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md) para limites.

Sem novos modelos/migrações, frontend, dados operacionais ou ativação. Faltam
os demais endpoints de Carga, trilha das negativas, história completa das
visões, observabilidade/Monitor e procedimentos finais; banco permanece em E6.

### Incremento E5 — Carga e trilha negativa IAM (02/12/2026)

Preservado o quinto incremento aberto. A leitura do roteador de Carga encontrou
58 combinações mutáveis; a [matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md)
agora distingue guardas negativas, efeitos comprovados e lacunas por grupo.
Corrigidas criação parcial de Patriarca/processo sem histórico atômico e
repetição concorrente de homologação que reabria estado já confirmado.
Acrescentados rollback SQL, ativação/substituição dos dois conjuntos e duas
disputas PostgreSQL; não alterado o escopo por proprietário.

Nos logs existentes do produtor IAM, ação técnica validada e aplicação fixa
passam a acompanhar resultado/indisponibilidade. Testes contemplam os três
consumidores e atividades de Carga/Publicações; seis casos percorrem o HTTP
da app até a decisão interna e comprovam `401/403/503` sem entrar na mutação.
65 testes dirigidos passaram; transporte in-process não comprova rede real.
Regressão ampliada final: **967 aprovados**, sem falhas/skips reportados,
incluindo contratos/guardas dos três consumidores, em `test_gpp_plataform`.
Nenhum contrato JSON, configuração, modelo ou migração alterado. Retenção de
tentativas por objeto e negativas locais continuam pendentes; banco em E6.

### Incremento E5 — importações e maturidade de lotação (02/12/2026)

O responsável reafirmou que lotação ainda está em desenvolvimento; somente o
organograma foi testado parcialmente com a PRODEST. Ensaios de lotação desta
sequência são locais/simulados e não a tornam concluída, homologada ou pronta
para uso externo. Preservar essa distinção nas próximas entregas e na release.

Novos testes priorizam upload/inicial/PUT/PATCH/DELETE de organograma. Corrigida
a omissão de opção inicial no PUT, sem permitir editar arquivo/opção imutáveis.
Na revisão local de lotação, corrigidos snapshot posterior/autoria, vínculo de
alternativa/organograma e verificação de pendências antes da incorporação.
Falhas SQL e de auditoria cobrem rollback inclusive de aprendizado de cargos.
52 testes dirigidos passaram; fontes e limites na
[matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
Regressão ampliada final: **1.019 aprovados** em `test_gpp_plataform`, incluindo
os contratos/guardas IAM anteriores e as novas provas locais. Sem CI remoto
ou ensaio de integração externa nesta rodada.

Na conclusão desse incremento ainda não havia evento de exclusão de importação
nem histórico completo de edição dos seus metadados. O incremento seguinte
trata o DELETE da API, sem fechar retenção independente ou histórico de edição;
não usar a preservação do histórico antigo como prova da exclusão.
Concorrência completa de lotação e suas regras funcionais continuam pendentes,
sem alterar integrações, filas, configurações operacionais ou modelo/banco.

### Incremento E5 — auditoria da exclusão de importações (02/12/2026)

Complemento ao sétimo incremento: o DELETE de importação agora registra
`IMPORTACAO_EXCLUIDA` no histórico existente do processo, com ator, metadados
mínimos e contagens reais da cascata. Exclusão e evento são atômicos; bloqueio
de linha impede dois eventos de sucesso para DELETEs concorrentes. Proteções
de conjunto/referências permanecem. O log de sucesso é posterior ao commit;
não se usa evento PRODEST para essa operação local.

23 novos casos de auditoria e 26 de importação passaram na execução dirigida.
Fontes e limites na [matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
A lacuna anterior fica resolvida somente para esse caminho da API: o histórico
ainda pode ser removido pela cascata do Patriarca. Retenção independente,
exclusões diretas ORM/admin e histórico completo de edição seguem pendentes.
Sem nova migração, integração externa, mudança operacional ou conclusão da
lotação; banco/separação física permanecem em E6.

Regressão final ampliada: **1.042 aprovados em 228,41 s** no banco exclusivo
`test_gpp_plataform`, sem falhas/skips reportados. Flake8 aprovado, Pylint
10/10 nos cinco Python do incremento, Django check e migrações sem pendências;
OpenAPI com zero erros/nove avisos de enums. Quatro documentos/72 links locais
válidos e diff sem problemas. Não equivale a CI remoto ou aceite PRODEST.

### Incremento E5 — exclusão lógica de Patriarca (02/12/2026)

Por decisão do responsável, Patriarca de Carga não deve ser removido
fisicamente. API, modelo e QuerySet passam a marcar `excluido_em` e auditar
`PATRIARCA_EXCLUIDO`, sem apagar processos, vínculos ou eventos anteriores.
Listagem, novas seleções e contador do dashboard excluem o cadastro marcado;
relações históricas continuam legíveis. Permissão/rota de DELETE preservadas,
sem restauração automática ou cancelamento de atividade externa.

Migração aditiva `0022_patriarca_exclusao_logica` aplicada somente em
`test_gpp_plataform`; banco principal permanece sem alteração nesta entrega.
Antes de ativação, aplicar pelo perfil autorizado e revisar rollback/coexistência:
o binário antigo ainda permite exclusão física e remover a coluna perde os
marcadores. Banco/separação física permanecem por último em E6. Retenção do
próprio processo e demais mutações não estão automaticamente concluídas.
Fontes, testes e ressalvas na [matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

Reproduzida/corrigida também a gravação de um formulário validado antes da
exclusão: atualização relê/bloqueia o cadastro e retorna `404` se já excluído.
Regressão final: **1.119 aprovados em 235,49 s** em `test_gpp_plataform`,
incluindo 91 dirigidos, fronteiras e histórico/bloqueios de migração. Flake8
aprovado e Pylint 9,97/10; avisos remanescentes de complexidade/tamanho/fixture
registrados na matriz. Sem ativação operacional ou validação externa.
Django check e verificações globais de migrações aprovados no banco de testes;
OpenAPI com zero erros/nove avisos de enums. A aplicação da 0022 no banco
principal permanece pendente e deve anteceder o uso do código novo.

### Incremento E5 — edição concorrente de organograma (03/12/2026)

Tratado o próximo item de mutações: PUT dedicado, exclusão de subárvore e
disputas de edição/inclusão/exclusão. Seis falhas reproduzidas incluíram
impasse real no PostgreSQL, perda de campos, recriação após DELETE, auditoria
duplicada e erros não controlados de proteção/unicidade. Corrigida a ordem de
bloqueio da importação antes da validação/escrita; objeto/payload são relidos
sob bloqueio. Proteção de descendente usa a tradução `400` existente.

43 dirigidos passaram, incluindo 27 novos casos e seis disputas em conexões
reais do banco de testes. [Matriz e limites E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
IAM continua simulado nesta prova; nada foi enviado à PRODEST. Lotação não
está concluída e foi usada somente como referência local de proteção.
Não há nova migração/configuração. A 0022 ainda precisa de aplicação
autorizada no banco principal antes do código da exclusão lógica ser usado;
banco físico/ativação permanecem por último, em E6. Os demais escritores e
mutações não ficam automaticamente certificados pelo bloqueio desta API.

Regressão ampliada final: **1.146 aprovados em 251,17 s** no banco de testes,
sem falhas/skips reportados. Flake8 aprovado, Pylint 10/10 nos dois Python do
incremento, quatro documentos/78 links válidos e diff sem problemas. Sem
suíte integral/CI remoto, commit ou push; alterações anteriores preservadas.
Django check e verificações globais de migrações passaram exclusivamente no
banco de testes. OpenAPI validado: zero erros e nove avisos de nomes de enums.

### Incremento E5 — revisão cadastral PUT/PATCH de Patriarca (03/12/2026)

Implementada a trilha `PATRIARCA_ALTERADO` no histórico existente: ator IAM,
allowlist cadastral antes/depois e log pós-commit. Edição e evento são atômicos;
processo encerrado não é reaberto. Corrida de UUID único agora retorna `400`
controlado, sem mascarar erro SQL não relacionado. Sem nova migração/campo
obrigatório, mudança de permissão, IAM compartilhado ou regra de lotação.

90 dirigidos passaram, incluindo 24 novos casos e duas disputas PostgreSQL.
[Evidências e limites E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
Unicidade global case-insensitive de sigla entre registros distintos ainda
exige revisão de dados/proteção canônica: bloqueio de uma linha não a garante.
Escritas externas ao serializer e retenção independente não estão certificadas.
A 0022 anterior permanece pendente no banco principal; dados/ativação seguem
por último em E6, sem ação operacional nesta rodada.

Regressão ampliada desse incremento: **1.170 aprovados em 253,81 s**, sem
falhas/skips reportados. Flake8 aprovado e Pylint 10/10 nos três Python;
sequência prossegue na preparação local do envio de organograma.

### Incremento E5 — atomicidade da preparação do envio (03/12/2026)

Prosseguindo após o incremento cadastral por autorização do responsável,
reproduzidas gravações parciais quando falhava evento operacional ou
serialização da resposta de envio. Serviço de preparação e POST agora
envolvem seus efeitos locais em transações; callbacks são descartados no
rollback e a tarefa continua recebendo só o ID após commit. Não há transação
aberta atravessando a execução externa, nova tarefa de lotação ou retry remoto.
OpenAPI passa a documentar o `202` que a API já retornava.

41 dirigidos aprovados (22 novos/19 regressões com PRODEST simulado);
[fontes e limites na matriz E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
Falha de publicação no broker **após commit** é outra fronteira, ainda
pendente de tratamento HTTP/auditoria e ensaio representativo: registro pode
existir apesar de erro de resposta, sem autorizar repetir POST automaticamente.
Monitor existente não equivale a outbox nem a garantia de operação real.
Banco principal, migração 0022, configuração e ativação permanecem fora desta
entrega. Não conclui lotação, integração remota ou gate geral de mutações.

Fechamento conjunto dos incrementos cadastral/preparação: **1.192 aprovados
em 276,87 s**, sem falhas/skips reportados, na regressão ampliada do banco de
testes; não é suíte integral ou CI remoto. Flake8 aprovado e Pylint **10/10**
nos seis Python. Django check e verificações de migrações passaram somente
em `test_gpp_plataform`, sem aplicar/reverter migração. OpenAPI validado com
zero erros/nove avisos de enums e resposta `202` conferida no POST de envio.
Quatro documentos/84 links válidos e diff sem problemas. Sem frontend,
serviço ativado, ensaio externo, commit ou push; trabalho anterior preservado.

### Incremento E5 — despacho pós-commit e recuperação de fila (03/12/2026)

O POST de organograma conserva `202`/ID quando o publicador falha após commit,
com evento técnico e log redigidos. O monitor não aborta os demais envios;
retoma os mesmos IDs sem alterar guarda IAM/reserva externa. O evento não
regride o estado/fluxo de um worker que já recebeu a mensagem. Não é outbox,
novo estado, envio de lotação ou aceite remoto. Contrato detalhado no
[inventário Celery](BACKEND_CARGA_CELERY_INVENTORY.md).

14 novos casos dirigidos aprovados, incluindo dois com Redis e worker reais
descartáveis, IAM/PRODEST substituídos e banco `test_gpp_plataform`. A primeira
versão do ensaio reutilizou o broker do ambiente; duas mensagens próprias
foram encontradas pendentes e movidas atomicamente para quarentena recuperável,
sem purge ou consumo. A fixture agora fixa/valida URLs de leitura/escrita e
porta efetiva antes de publicar. O
[relatório E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md) registra IDs,
contenção, reexecução e limites, sem declarar ausência de efeito no broker
compartilhado. Sem alteração de configuração, banco principal, frontend ou
migração operacional; despacho de Publicações permanece em incremento próprio.

Revalidação ampliada: **1.206 aprovados em 290,31 s**, sem falhas/skips,
incluindo os 14 novos casos. Antes do checkpoint solicitado pelo responsável,
revisados os 50 arquivos E5 pendentes; sem alteração fora de escopo. Flake8
aprovado nos 39 Python; Pylint conjunto **9,98/10**, com avisos de tamanho e
complexidade preservados (cinco Python do despacho: **10/10**). Django check,
verificações de migrações no banco de testes e OpenAPI passaram; permanecem
nove avisos de nomes de enums. Onze Markdown/114 links válidos e diff limpo.
Configuração local/credenciais não integram o checkpoint; verificação de
segredos foi direcionada, pois Gitleaks não está instalado localmente. Sem
auditoria nova de dependências, suíte integral ou CI remoto. Publicação é da
branch de trabalho, não merge na main, release ou autorização operacional.

## Gates transversais e parada segura

**Revalidação consolidada antes do baseline de compatibilidade (01/12):**
202 testes aprovados, um pulado (PostgreSQL descartável opt-in), incluindo
fronteiras, perfis, proxy TLS de quatro ASGI, Celery, revogação e consumidores
WebSocket. Cinco avisos Python 3.12 sobre `fork` em processo multithread
vieram dos ensaios concorrentes de revogação; não houve travamento nesta
execução, mas a adequação desse executor continua uma ressalva de testes,
não uma garantia operacional. Flake8 dos Python pendentes, Pylint 10/10,
`manage.py check`, 139 links locais e `git diff --check` passaram. Não houve
suíte completa ou CI remoto. Esse estado foi registrado no commit local
`67df829`, base B do ensaio acima; a tag monolítica `v0.1.0` não foi usada.

- Qualquer mudança de contrato exige teste consumidor/provedor e da API
  pública, inclusive no caso de IAM indisponível.
- Mutações precisam provar decisão autorizada, escopo e auditoria; `401`,
  `403` e `503` não podem deixar gravação parcial.
- Mensagens em voo não podem ser perdidas nem executadas por worker de outra
  app; reiniciar um worker não pode duplicar efeitos externos já aceitos.
- Não ativar dois escritores ou dois Beats; não migrar schema pela app de
  domínio. Artefato e configuração anteriores devem permanecer recuperáveis.
- Parar antes do cutover se faltar evidência de compatibilidade, restauração,
  proteção do canal ou observabilidade, ou se houver divergência no worktree
  que não pertença à entrega.

**Relação com as fases antigas:** E0/E1 refinam I0/I3; E2 corresponde a
I2/I3; E3/E4 ensaiam I4/I5 sem ativação; E5 prepara os gates I3–I5; E6
retoma I1 e a ativação I4/I5 somente depois das demais evidências. Os gates
antigos continuam válidos; a ordem foi ajustada à decisão de deixar banco
por último.
