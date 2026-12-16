# E3 — execução local reproduzível dos serviços

**Revisão:** 01/12/2026. **Estado:** ferramenta opt-in e ensaios, não aceite
de cutover. Referência: [plano e gates](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).

Procedimento para quatro processos no **mesmo host Linux/WSL**. Não substitui
o launcher/proxy em uso nem separa fisicamente o banco. Banco e ativação
continuam no gate E6. Exemplos de ativação exigem uma janela autorizada.

## Componentes fixos

| Serviço | Settings `config.settings.*` | API loopback | Worker | Beat |
| --- | --- | --- | --- | --- |
| IAM e Portal autenticado | `plataforma_quatro_piloto` | `127.0.0.1:8000` | Não | Único, em processo próprio |
| Carga | `carga_piloto` | `127.0.0.1:8001` | Somente `-Q carga_org_lot` | Não |
| Publicações, inclusive API pública | `publicacoes_piloto` | `127.0.0.1:8002` | Somente `-Q pub_institucional` | Não |
| Ações PNGI | `acoes_piloto` | `127.0.0.1:8003` | Não há tarefas próprias | Não |

O [manifesto](../../scripts/perfis_execucao.py) fixa módulos, portas, filas e
combinações permitidas. Não aceita comando/módulo/fila arbitrários. APIs usam
Daphne sem autoreload; workers não usam `-B`. O Python é o da própria entrada.

Os perfis opt-in habilitam suas decisões IAM remotas. Carga inclui HTTP,
WebSocket e atividades; o IAM de quatro processos habilita os três produtores.
`development` e o `.env` compartilhado não foram alterados. Sem token válido,
o preflight impede partida pela nova entrada; as guardas continuam falhando
fechadas se chamadas por outro caminho.

URLs padrão IAM apontam a loopback:8000. Valores explícitos devem respeitar
o endpoint exato e loopback. HTTP não é aprovado para hosts distintos; essa
evolução exige canal protegido próprio. Consumidores usam seus cookies completos.

## Inspeção sem iniciar serviços

Executar da raiz do backend. Sem flag, mostra settings e argv: **não carrega
settings, não cria locks e não testa dependências**.

```bash
.venv/bin/python -m scripts.executar_servico_isolado carga worker
.venv/bin/python -m scripts.executar_servico_isolado iam beat
```

`--verificar` carrega configuração efetiva, sem `django.setup()`, rede,
migrações ou tarefas. Mostra nomes de pendências, nunca tokens, senhas,
URLs de broker/banco ou exceções brutas.

```bash
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado iam api --verificar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado carga api --verificar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado publicacoes api --verificar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado acoes api --verificar
```

Um settings explícito incompatível é recusado. `env -u` remove apenas essa
variável do comando, sem editar terminal ou `.env`. A entrada escolhe o perfil
antes de importar `config`: seu `__init__` inicializa Celery e pode materializar
o monólito prematuramente. Também recusa sobrescrita pelo arquivo de ambiente.

São conferidos composição HTTP/ASGI, flags, token exclusivo, URL IAM, bloqueio
de migração dos domínios, pacotes Celery, ausência de imports extras/eager,
roteamento e agenda exclusiva. O IAM exige as três credenciais; o domínio
exige a sua, sem provisionar nenhuma. Carga/Ações usam a configuração existente;
Publicações preserva seu carregador de ambiente/arquivo protegido.

**Configuração coerente não prova prontidão operacional.** Não verifica que
tokens coincidem entre processos, dependências disponíveis, proxy correto ou
ausência de consumidores legados. Esses pontos exigem ensaio/inspeção da janela.

Na verificação local de 01/12, Publicações passou; Carga e Ações apontaram
token exclusivo ausente/inválido. O IAM apontou essas mesmas duas pendências.
Nenhuma credencial foi exibida, criada ou rotacionada. É diagnóstico local,
não configuração de ambiente institucional.

## Partida, parada e reinício individuais

**Inspeção acrescentada em 16/12:** o mesmo launcher aceita `--status`
(reserva local, sem settings/rede) e, para API, `--consultar-http` explícito
(health/ready do manifesto). Não inicia/encerra componentes nem substitui
inspeção do worker/fila/Beat. O comando separado `scripts.inspecao_filas`
acrescenta leitura opt-in das prioridades e `active_queues` do consumidor
exato, sem app/pool Celery global ou tarefa de negócio. Não prova conclusão,
in-flight, unicidade de consumidor/Beat ou recuperação funcional.
Significados, códigos de saída, exemplos, incidente do ensaio e limites em
[FEC-04/05](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md).
O procedimento de partida abaixo permanece sujeito à janela autorizada.

**Supervisão preparada, não ativada:** o launcher aceita ainda
`--diretorio-execucao /absoluto`, mantendo o padrão anterior quando ausente.
O [runbook FEC-05](BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md) define
geração das sete unidades de usuário com estado/locks comuns entre checkouts
cooperantes, inspeção de agendadores e parada graciosa. Não instala serviços,
troca a entrada da demonstração ou declara unicidade global do Beat.

Antes da ativação: validar gates, inspecionar consumidores/filas e parar
launcher monolítico e Beat/worker antigos que possam disputar tarefas.
**Não purgar filas, matar processos por nome ou iniciar dois Beats.** Conferir
DB, endpoints externos HML/PRD, cache de tokens, Redis/WebSocket e credenciais
pelos procedimentos existentes, sem imprimir valores sensíveis.
Inspecionar solicitações legadas sem `created_by_id`: ausência de solicitante
não autoriza desligar a guarda IAM nem inventar autoria para executar a tarefa.

Somente na janela autorizada, cada linha abaixo é um **processo em primeiro
plano**, em terminal próprio ou sob um supervisor do operador:

```bash
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado iam api --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado carga api --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado publicacoes api --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado acoes api --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado carga worker --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado publicacoes worker --executar
env -u DJANGO_SETTINGS_MODULE .venv/bin/python -m scripts.executar_servico_isolado iam beat --executar
```

Preflight e lock precedem `execv`, preservando PID/sinais, sem daemon oculto.
Para parar, enviar **um** `SIGTERM` ao PID anunciado ou usar Ctrl+C naquele
terminal. Esperar o término; no worker, respeitar o encerramento gracioso.
Reiniciar repetindo **somente** seu comando após confirmar término anterior.
Não há retry automático de partida ou mutação.

O lock é exclusivo por componente em
`infra/publicacoes-dev/runtime/processos-isolados/`, fora do Git: diretório
0700, arquivos 0600, sem symlinks/arquivos inseguros. Persiste pelo `exec` e
o SO libera quando terminam os processos que o mantêm. **Não apagar lock para
forçar reinício:** existência do arquivo não significa processo ativo.
Beat usa schedule/pidfile próprios; pidfile residual exige inspeção, não
exclusão cega.

**Limite:** lock protege esta entrada no mesmo checkout/diretório de estado.
Não detecta outro checkout, supervisor, host ou Beat direto/`localhost_dev.sh`.
Unicidade operacional ainda exige coordenação. Desde 16/12 existe a consulta
pontual de reserva/probes descrita acima, não saúde funcional do worker/Beat.
A ferramenta não oferece supervisão, restart automático, rolling update ou
monitor central.

API IAM e Beat são independentes: parar uma não para o outro. Domínios podem
iniciar antes do IAM, mas operações protegidas respondem `503` até decisão
válida e recuperam nas próximas requisições sem novo login/reinício. Saúde
não autoriza. API pública não depende do IAM; se Publicações parar, o proxy
poderá responder `502`.

## Evidências e limites

Em 01/12 passaram **93 testes** de manifesto/preflight, composição dos perfis
e quatro ASGI reais pelo proxy TLS descartável, com fixtures em
`test_gpp_plataform`. Um teste de criação de PostgreSQL descartável foi
**pulado** por exigir opt-in específico: a trilha de banco continua por último.

O lock atravessou `exec` real, impediu concorrência e liberou após `SIGTERM`;
não foi iniciado Beat operacional. O runner ASGI usa o mesmo preflight com
credenciais sintéticas e não força mais as flags dos quatro perfis. Os ensaios
incluem IAM indisponível, consumidores antes do IAM, reinício independente,
WebSocket `4413` e requisições em voo; preservam os limites de mutações já
descritos no plano. Flake8 passou, Pylint 10/10 e `manage.py check` passou.

Não fecha compatibilidade A/B/rollback de binário, auditoria de exclusões de
Ações, métricas/alertas, inspeção operacional ou banco/backup/restauração/grants.
Recuperação Celery e revisão futura do retry PRODEST conservam seus limites.
Os settings ainda instalam as apps do mesmo repositório: exclusividade de
rotas/filas não comprova separação física de dependências/dados.

Na revalidação Celery, o ensaio de recuperação Carga revelou uma dependência
do antigo opt-in: tentava desligar a guarda por ambiente e criava envio sem
solicitante. O perfil explícito o bloqueou corretamente antes da chamada externa.
O ensaio foi corrigido com ator persistido e decisão sintética que confere
usuário, ação e correlação; a guarda continua ativa. Não enfraquece o runtime
nem prova transporte IAM real nesse ensaio de broker. A inspeção de registros
operacionais sem autoria permanece na janela, sem backfill automático.

Após a correção, passaram os **13 testes Celery** com Redis descartável e os
**18 testes de revogação de atividades de Carga**, em `test_gpp_plataform`
(31 nesta execução; **124 aprovados e um pulado** somando as duas execuções
finais deste incremento). Flake8 e Pylint 10/10 cobriram também runner e teste
Celery alterados. `manage.py check` passou nos quatro perfis. Não houve suíte
completa, CI remota ou chamadas a IAM/PRODEST operacionais nesses ensaios.
