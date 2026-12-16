# FEC-04/05 — inspeção e operação mínima do piloto local

**Revisão:** 16/12/2026. Inspeção pontual local/HTTP e diagnóstico restrito de
fila/consumidor implementados. Preparação de supervisão local e prevenção
cooperativa de Beat acrescentadas; ativação, métricas/alertas e unicidade
operacional global continuam pendentes. PUB-022.
Não ativa perfis, configura alertas, envia e-mail ou implementa o Monitor.

Referências: [execução/gates](BACKEND_APPLICATION_ISOLATION_EXECUTION.md),
[launcher/preflight](BACKEND_APPLICATION_ISOLATION_E3_EXECUCAO.md),
[probes existentes](BACKEND_APPLICATION_ISOLATION_E2_READINESS.md) e
[limites do futuro Monitor](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md).

## 1. Ferramenta local, não instrumentação transversal

O launcher existente ganhou `--status` e, somente para API, a opção explícita
`--consultar-http`. A implementação fica na composição de processos em
`scripts`, junto ao manifesto/launcher, sem imports de domínio, ORM ou cliente
IAM. Não é biblioteca de negócio a ser chamada pelas apps, middleware,
gateway, agenda, daemon, serviço de monitoração ou novo contrato HTTP/JSON
do futuro Monitor. Nenhum método de negócio foi envolvido por decorators.

```bash
.venv/bin/python -m scripts.executar_servico_isolado iam api --status
.venv/bin/python -m scripts.executar_servico_isolado carga worker --status
.venv/bin/python -m scripts.executar_servico_isolado publicacoes worker --status
.venv/bin/python -m scripts.executar_servico_isolado iam beat --status

# Opt-in de rede: apenas health/ready, nas portas locais do manifesto.
.venv/bin/python -m scripts.executar_servico_isolado iam api --status --consultar-http
.venv/bin/python -m scripts.executar_servico_isolado carga api --status --consultar-http
.venv/bin/python -m scripts.executar_servico_isolado publicacoes api --status --consultar-http
.venv/bin/python -m scripts.executar_servico_isolado acoes api --status --consultar-http
```

Exemplos são leitura; não iniciam o serviço. Só consultar HTTP quando o
operador quiser acessar os processos da topologia local escolhida. A porta
8000 pode estar ocupada pelo monólito/demonstração: a identidade `service`
divergente é recusada, não tratada como IAM isolado saudável.

Sem `--consultar-http`, não abre rede ou carrega Django/settings/`.env`,
não altera `DJANGO_SETTINGS_MODULE`, cria pasta/lock ou executa comandos.
O modo continua útil com configuração incompleta ou perfil conflitante.
`--status`, `--executar` e `--verificar` são mutuamente exclusivos.

## 2. Reserva não equivale a vida/saúde

| `reserva_local` | Significado e ação segura |
| --- | --- |
| `ATIVA` | Há bloqueio exclusivo no arquivo local esperado. Não prova PID/identidade, resposta HTTP, registro do worker, consumo ou agendamento. Correlacionar com o processo/supervisor e sinais próprios. |
| `LIVRE` | Arquivo existe, mas não estava reservado no instante da leitura. Não apagar: o launcher pode reutilizá-lo após preflight. |
| `AUSENTE` | Diretório/arquivo não encontrado. Não conclui que não existe serviço iniciado por outro checkout/entrada. |
| `INSEGURA` | Objeto, permissões, proprietário ou acesso incompatíveis. Não corrige, remove ou contorna a proteção automaticamente. |

A inspeção abre em leitura, rejeita symlink no diretório/arquivo, hardlink,
FIFO/objeto não regular e modos/owner inadequados. Usa lock compartilhado
breve/não bloqueante: leitores não se confundem entre si e o descritor é
fechado ao terminar. Não é snapshot transacional da próxima partida; o estado
pode mudar imediatamente. Não persiste PID nem faz `kill` por nome.

Locks continuam limitados ao mesmo diretório/host; por padrão, ao checkout.
A opção posterior de diretório compartilhado e as unidades geradas ampliam
a proteção entre checkouts cooperantes do mesmo usuário, conforme o
[runbook de supervisão](BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md).
Reserva do Beat não comprova unicidade global; outro launcher pode ignorá-la.
Arquivo presente não é processo ativo, e reserva ativa não é tarefa concluída.

## 3. Consulta HTTP explícita e sinais independentes

Somente `GET /api/health/` e `GET /api/ready/`, em `127.0.0.1` e porta fixa
do manifesto. Não aceita URL externa ou endpoint fornecido pelo usuário.
Valida `service` e combinações de status/código HTTP. Não segue redirect,
usa proxy/`.netrc`, reaproveita cookies entre probes, envia autorização,
revela corpo/headers/exceção ou repete a requisição.

Timeouts de conexão/leitura de 1/2 segundos; resposta de até 4 KiB, sem
descompressão. Prazo do corpo de cinco segundos verificado entre bytes,
além do timeout de leitura: não é garantia hard-real-time nem alteração do
timeout de banco do servidor. Uma duração maior não dispara recuperação.
`duracao_ms` é medição desta chamada, não percentil/SLA ou latência de negócio.

| Sinal | Interpretação |
| --- | --- |
| Vivacidade `VIVO` | Processo respondeu `200`, `status=ok` e serviço esperado. |
| Prontidão `PRONTO` | Probe local respondeu `200`, `status=pronto`. Contrato existente testa banco, não IAM/broker/fontes. |
| Prontidão `INDISPONIVEL` | `503/status=indisponivel` do serviço correto. Não inferir a exceção ou senha do banco. |
| `SEM_RESPOSTA` | Não se obteve status HTTP. Pode ser processo parado, timeout/transporte; não prova queda específica de banco/IAM. |
| `RESPOSTA_INVALIDA` | Código, identidade, formato, tamanho, codificação ou leitura incompatíveis. Não inferir sucesso nem projetar detalhe recebido. |

Exit code **0** sem HTTP significa somente reserva ativa. Com HTTP, exige
também `VIVO` e `PRONTO`. **1** significa condição não confirmada/degradada/
insegura; **2**, uso inválido do CLI. API saudável sem reserva continua
identificada separadamente e recebe 1 por não confirmar o launcher esperado.
Esses códigos não são política de restart/alerta automático.

IAM indisponível não deve derrubar a prontidão de Publicações: a vitrine
pública permanece independente. Decisões protegidas continuam no contrato
IAM, com `401/403/503`; este status nunca substitui autorização ou revoga
sessão. O protocolo/retenção/entrega ao futuro Monitor permanecem indefinidos.

## 4. Procedimento de resposta, sem automação de recuperação

1. Guardar horário, serviço/componente, saída sanitizada e correlação da
   operação afetada em evidência protegida. Não copiar credenciais, body de
   tarefa, cookie ou string de conexão. A ferramenta não arquiva as amostras.
2. Comparar reserva, processo do supervisor/terminal e probes; separar IAM
   ausente, processo local sem resposta, prontidão local e proxy `502`.
   Não usar o health check como autorização nem limpar a sessão por `503`.
3. Antes de iniciar/reiniciar, conferir perfil/preflight, processo anterior,
   fila, escritor e Beat único. Usar somente a entrada/componente próprios na
   janela autorizada. Não apagar lock/pidfile, purgar fila, matar por nome ou
   reiniciar o conjunto inteiro para corrigir um serviço.
4. Em worker, aguardar encerramento gracioso e preservar solicitações. Uma
   reserva durável PRODEST ou importação sem conclusão exige diagnóstico,
   não retry do POST/coleta. Resposta externa recebida mantém sua auditoria.
5. Após ação manual, repetir a observação e conferir HTTP/WS, fila/consumidor,
   operação protegida e vitrine pelos procedimentos de cada fluxo. Reserva
   readquirida não basta para declarar recuperação funcional.

Não se decidiu limiar institucional, escala de plantão, destinatário ou SLA.
Um erro pontual exige diagnóstico; a ausência desta definição não autoriza
inventar restart, retry ou envio de alerta em produção.

## 5. O que falta no mínimo FEC-04/05

- A leitura pontual de fila/consumidor da seção 7 não mede duração do acúmulo,
  reservadas/em execução, ETA ou conclusão de negócio. Definir sinais/limiares
  antes de chamar uma fila de represada ou automatizar qualquer resposta.
- Consolidar os ensaios de recuperação funcional e de Beat para a topologia
  escolhida. O retorno manual do worker sintético foi ensaiado; não comprova
  recuperação de tarefa real interrompida ou retomada de efeito PRODEST.
- Ativar e ensaiar supervisão na topologia autorizada: o terceiro incremento
  prepara sete unidades, inventário local e lock compartilhado, mas não instala
  serviços ou comprova unicidade entre usuários/namespaces/entradas legadas.
- Consolidar política mínima de amostragem/limiares, destinatários e resposta
  operacional. Telemetria universal e Monitor completo não entram neste corte.
- Revalidar candidata versionada/artefato e configuração a ativar. Os hashes
  do FEC-03 anterior são evidência datada: este incremento posterior altera o
  launcher e acrescenta fontes, sem nova aprovação de release/cutover.

Dados/grants/backup/restauração/ativação continuam por último (FEC-06). Esse
diagnóstico não executa migração nem substitui as autorizações desses passos.

## 6. Evidências da primeira entrega — 16/12/2026

Regressão final: **526 aprovados em 48,49 s**, incluindo **66 novos** de
inspeção, os 61 anteriores de manifesto/preflight/launcher, Core/Common,
probes existentes e um ensaio real de quatro serviços/proxy TLS. Os 126
dirigidos da rodada anterior estão incluídos; não somar. Não houve skip/falha
nessa execução, nova medição global de cobertura ou CI remoto.

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=5 \
  --junitxml=/tmp/gpp-fec02-20261216-oUGGkS/inspecao-servicos-final.xml \
  apps/core/tests common/tests common/test_health.py \
  apps/accounts/tests/test_isolamento_quatro_asgi_proxy.py::test_quatro_processos_falham_fechado_sem_iam_e_preservam_vitrine
```

Banco exclusivo `test_gpp_plataform`, candidata Django 5.2.20, sem atualizar
a `.venv` em uso. Provas novas:

- Arquivos ausentes não são criados; arquivos livres preservam conteúdo,
  inode/modo e podem ser reservados na próxima partida. Recusa symlinks,
  hardlink, modo inseguro, diretório como arquivo e FIFO sem bloquear.
- Processo próprio com lock herdado por `exec` aparece `ATIVA`; após seu
  `SIGTERM`, aparece `LIVRE` sem apagar o arquivo. Leitores compartilhados
  não são confundidos com componente ativo.
- Os sete componentes válidos podem ser inspecionados sem carregar settings,
  iniciar processo, rede ou criar pasta. Um filho novo comprova ausência de
  imports `config`, `django.conf` e `environ`, mesmo com settings conflitante.
- HTTP sintético real verifica os quatro nomes de serviço, identidade errada,
  readiness degradado, JSON inválido/maior que o limite, codificação recusada,
  prazo do corpo e ausência de retry. Proxy/`.netrc`, cookie e redirect não
  são usados, e a saída não contém corpo/header/exceção com dado sensível.
- Servidor de teste encerrado é percebido como sem resposta mesmo com a
  reserva mantida: não se confunde retenção do lock com saúde do processo.
- Quatro ASGI reais no banco de testes: o mesmo leitor confirma health/ready
  em IAM/Carga/Publicações/Ações. Consumidores não precisam de IAM ativo
  para esses probes. Não é ensaio de indisponibilidade real do PostgreSQL.

Pylint dos três Python **10/10**, Flake8 e `git diff --check` aprovados.
Checks Django, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
aprovados em conexão somente leitura de testes: zero erros/nove avisos de
enums conhecidos. Não foi criado endpoint, emissor Monitor ou alerta ativo;
sem broker operacional, frontend, migração, banco principal/histórico,
segredo/configuração, commit/push, ativação ou alteração da demonstração.
Gitleaks 8.24.3 examinou o conteúdo integral dos três Python desta rodada,
incluindo os não rastreados, sem achados. Isso não é nova varredura universal
ou saneamento da exposição histórica.

## 7. Segundo incremento — broker e consumidor exato

Ferramenta separada do status sem rede, no mesmo módulo de composição local:

```bash
# Substituir pelo nome EXATO mostrado pelo worker do launcher isolado.
.venv/bin/python -m scripts.inspecao_filas carga --worker gpp-carga@NOME_DO_HOST
.venv/bin/python -m scripts.inspecao_filas publicacoes --worker gpp-publicacoes@NOME_DO_HOST
```

O comando é um opt-in de rede; não executar contra a demonstração para
validar um piloto ainda inativo. Não encontra workers por broadcast aberto,
não aceita URL/fila/comando arbitrário e não inicia worker ou Beat. Ações e
IAM não têm fila consumidora nesse manifesto. O nome deve ser concreto, sem
`%h`, curinga ou prefixo de outra aplicação.

Um filho carrega somente o perfil fixo do serviço, sem `django.setup()`, ORM
ou importação de tasks de domínio. A leitura usa o broker configurado, não
um endereço recebido por CLI. Perfis conflitantes, brokers read/write
divergentes, exchange de controle customizada e formatos não suportados
falham sem declarar fila vazia. O carregamento pode ler `.env`/segredo local
já existente do perfil, mas não provisiona nem rotaciona nenhum valor.

O recorte aceita Redis em `127.0.0.1`/`::1`, porta explícita e banco numérico,
sem query/fragmento. Hostnames, Redis remoto, Sentinel, AMQP, TLS externo e
opções de transporte além das três abaixo exigem avaliação específica; não
há fallback silencioso. A limitação é do diagnóstico, não uma alteração dos
brokers suportados pelas aplicações.

- Redis: `PING` e `LLEN` nas listas da fila própria. Soma prioridades padrão
  `[0, 3, 6, 9]` ou lista ordenada/única de 0 a 9 iniciada em zero; suporta
  `global_keyprefix` limitado e separador padrão Kombu. Não lê conteúdo de
  mensagens, outras filas ou hash global `unacked`, nem enumera chaves.
- Consumidor: conexão Kombu explícita e protocolo Celery `active_queues`,
  destinado somente ao nome informado. Não usa app/pool global que possa
  escolher outro broker pelas variáveis de ambiente. Aceita somente JSON e
  projeta classificação, sem devolver exchanges, argumentos ou resposta bruta.
- O controle **publica mensagem administrativa temporária** e recebe resposta;
  por isso o diagnóstico completo não é estritamente read-only no Redis e
  exige permissões adequadas. Não publica/retira tarefas de negócio, muda
  consumidores, consulta `active/reserved/scheduled`, revoga ou purga filas.
  O protocolo pode criar metadados de controle; não há limpeza manual de
  chaves nem promessa de TTL universal no transporte Redis.
- Redis usa timeouts de conexão/leitura de 1/2 s e sem retry no leitor LLEN.
  Controle espera resposta por 2 s; bibliotecas podem tentar reconexão interna.
  O supervisor limita o filho inteiro a **12 s**, incluindo settings/conexões,
  e o encerra ao expirar. Não é timeout/cancelamento de tarefa ou restart de
  serviço. Uma configuração inválida/timeout não expõe exceção ou URL.

Exemplo de projeção da ferramenta (não é novo contrato HTTP do Monitor):

```json
{
  "servico": "publicacoes",
  "fila": "pub_institucional",
  "worker": "gpp-publicacoes@NOME_DO_HOST",
  "broker": "DISPONIVEL",
  "aguardando": 0,
  "consumidor": "CONSUMIDOR_CONFIRMADO",
  "em_execucao": "NAO_AVALIADO"
}
```

| Campo/situação | Interpretação restrita |
| --- | --- |
| `broker=DISPONIVEL` | PING e leitura das listas próprias concluíram; não prova persistência, saúde do banco, IAM ou fonte externa. |
| `broker=NAO_CONFIRMADO`, `aguardando=null` | Perfil/configuração, conexão, layout, resposta ou prazo não permitiram confirmar. Não usar zero como substituto nem inferir uma causa específica. |
| `aguardando=0` ou positivo | Comprimentos observados das listas de prioridades; amostra não transacional. Positivo não prova represamento; zero não exclui tarefas reservadas/ETA/em execução. |
| `CONSUMIDOR_CONFIRMADO` | Worker com nome exato respondeu e anunciou somente a fila esperada. Não prova consumo/conclusão de negócio, unicidade de nome ou ausência de consumidores legados. |
| `FILA_DIVERGENTE` | Worker respondeu anunciando outra fila/conjunto. Não muda a configuração automaticamente nem revela nomes alheios. |
| `SEM_RESPOSTA` | Não houve resposta de controle válida no prazo. Pode estar ocupado (`solo`), sem remote control, parado ou com falha de transporte; não concluir automaticamente que morreu. |
| `RESPOSTA_INVALIDA` / `NAO_CONSULTADO` | Formato/identidade incompatível ou broker não confirmado antes da consulta. |

Exit **0** confirma broker e resposta do consumidor exclusivo; **1** indica
confirmação incompleta/divergência; **2**, CLI inválido. Esses códigos são
independentes da reserva/HTTP do launcher: combinar os sinais, sem transformar
nenhum deles em autorização ou ação automática. Unicidade global de Beat
ou de hostname e in-flight exigem outra prova.

## 8. Evidências e correção do isolamento do próprio ensaio

A primeira rodada dirigida produziu 48 testes aparentemente aprovados, mas
**não é aceita como evidência de isolamento**. O fixup automático Django do
Celery recarregava `.env` com override: workers sintéticos e o antigo cliente
baseado em app/pool global acabaram usando o Redis local em 6379. A rodada
seguinte, já com conexão explícita no leitor, revelou o erro: **582 aprovados
e dois ensaios de worker falhando**. Não declarar essas execuções como aceite.

Os logs da primeira rodada registram **seis mensagens sintéticas antigas
`ensaio.publicacoes.longa` recebidas como não registradas e descartadas** pelo
worker sintético de Publicações. Não há nesses logs evidência de consumo de
tarefa de negócio; isso não equivale a um inventário histórico do broker.
Os processos próprios foram encerrados pelo contexto do teste. Conferência
pontual posterior, sem ler mensagens: listas base de Carga/Publicações,
`ensaio_divergente` e fila da demonstração com comprimento zero; nenhum vínculo
de pidbox desses dois nomes sintéticos naquele instante. Essa amostra não
prova o estado anterior/prioridades ou ausência universal de metadados.
Não houve purga, restauração/republicação dessas mensagens ou limpeza de
chaves para esconder o incidente.

Correções: runner sem fixup Django, guardas de URL de ensaio e broker efetivo
read/write antes de iniciar worker, recusa da porta 6379 e configuração
divergente; leitor sem app/pool Celery global, usando Connection explícita.
Utilitários de versão Django importados pelo Celery são distintos de carregar
`django.conf`/settings ou inicializar o projeto. O runner recusa estes últimos.
Os ensaios conferem também a porta efetiva nos logs de cada worker.
A iteração intermediária com guarda excessivamente ampla teve 43 aprovados
e duas falhas antes da partida do worker; foi corrigida sem aceitar aqueles
dois casos como aprovados nem liberar acesso ao Redis operacional.

Após correção: **63 testes dirigidos aprovados em 35,98 s**, sem skips.
Após acrescentar mais uma defesa/teste para tipo JSON inválido, a regressão
ampliada final teve **590 aprovados em 84,73 s**, incluindo **64 novos**
casos, a inspeção local/HTTP anterior, Core/Common e o ensaio real de quatro
serviços/proxy TLS, sem skips/falhas. Os dirigidos estão incluídos, não somar.
Não é nova execução da suíte global/cobertura nem CI remoto.
Esses testes cobrem prioridades/prefixo com Redis real, preservação dos bytes
sintéticos e de fila alheia/unacked (controle simulado nesse caso), consumidor
correto/divergente, parada/retorno manual e consumo exclusivamente sintético
com workers reais. Também conferem recusa de broker operacional, destino
cruzado, formato/configuração conflitante, projeção/redação e timeout externo.
O diagnóstico nunca publica a tarefa sintética: quem a publica é o teste.

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=3 \
  --junitxml=/tmp/gpp-fec02-20261216-oUGGkS/inspecao-filas-final.xml \
  apps/core/tests common/tests common/test_health.py \
  apps/accounts/tests/test_isolamento_quatro_asgi_proxy.py::test_quatro_processos_falham_fechado_sem_iam_e_preservam_vitrine
```

Banco exclusivo `test_gpp_plataform` e candidata Django 5.2.20. A `.venv`
original, banco principal/histórico, frontend, demonstração e configurações
operacionais não foram alterados. O acesso indevido ao Redis local está
explicitado acima: não confundir preservação dos bancos com ausência desse
incidente. Sem migração, nova API, ativação, commit ou push nesta entrega.

Flake8 e Pylint dos três Python aprovados (**10/10**). `git diff --check`
aprovado; Gitleaks 8.24.3 no conteúdo integral desses arquivos, incluindo os
não rastreados, sem achados. Checks Django, `makemigrations --check --dry-run`,
`migrate --check` e OpenAPI passaram em conexão somente leitura de testes:
zero erros/nove avisos de enums conhecidos. Não é nova auditoria universal
de dependências/histórico ou medição de cobertura. Worktree histórico da
demonstração conferido limpo, sem iniciar/parar seus componentes.

## 9. Terceiro incremento — Beat e supervisão por componente

O [runbook específico](BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md)
registra inventário de agendadores com projeção segura, diretório compartilhado
opt-in no launcher, sete unidades de usuário geradas sem instalação e ensaio
com Beat real de agenda vazia, sem Redis/tarefas de negócio. Regressão final:
646 aprovados, incluindo 56 novos (não somar a rodada anterior). Nenhuma
unidade ativada; execução no supervisor, agenda operacional, limiares e demais
gates continuam próprios. A reserva não se tornou eleição distribuída.
