# FEC-04/05 — Beat e supervisão local por componente

**Revisão:** 16/12/2026. PUB-022. Preparação implementada e ensaiada;
**nenhuma unidade instalada/habilitada ou piloto ativado**. Topologia gerenciada
de um host Linux/WSL, mesmo usuário, mesmo namespace de processos e uma agenda
GPP. Não é eleição distribuída, aceite institucional ou implementação do Monitor.

Referências: [operação/inspeção](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md),
[manifesto/preflight](BACKEND_APPLICATION_ISOLATION_E3_EXECUCAO.md),
[gates](BACKEND_APPLICATION_ISOLATION_EXECUTION.md) e
[Monitor futuro](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md).

## 1. Inventário de agendadores, não autorização nem kill

```bash
# Leitura local explícita, sem Django/settings, broker ou rede.
.venv/bin/python -m scripts.inspecao_agendadores
# Para preflight anterior à partida de uma agenda GPP.
.venv/bin/python -m scripts.inspecao_agendadores --exigir-ausencia
```

Lê somente cmdlines limitadas dos processos visíveis do UID atual em `/proc`,
sem acessar `environ`, seguir symlinks de cmdline ou projetar comandos/URLs/
credenciais. Reconhece entradas Celery conhecidas (`celery beat`, Python
`-m celery`, entrypoint de console e worker com `-B/--beat`) e título de Beat
reescrito pelo Celery. Um título de worker que perdeu os argumentos originais
ou entrada Celery desconhecida fica indeterminado; não inferir que não usa Beat.

Projeção: escopo `UID_E_NAMESPACE_ATUAIS`, leitura completa/incompleta,
quantidade de agendadores observados, lista de PID/tipo e
`unicidade_global=NAO_COMPROVADA`. O inventário não revela a qual broker,
agenda ou projeto cada comando se liga. Por segurança, outro Beat legítimo
do mesmo UID também bloqueia o preflight; revisar a topologia, não contornar
a checagem ou apagar arquivos de lock.

Sem flag, exit 0 exige exatamente um agendador observado e leitura completa;
com `--exigir-ausencia`, exige zero. Demais estados retornam 1; erro de uso, 2.
Zero não prova saúde/publicação de tarefas, nem ausência em outros usuários,
namespaces, containers ou hosts. Wrappers/títulos customizados que ocultam
Celery e partidas depois da amostra não são cobertos. Processos encerrados
durante a leitura podem desaparecer; a amostra não é snapshot atômico.

Limites: até 4.096 entradas numéricas e 16 KiB por cmdline. Permissão/formato/
tamanho não confirmados ou assinatura ambígua impedem o aceite da leitura.
Não há leitura de mensagens, chamada de API, sinal ou encerramento de PID.

## 2. Locks e agenda compartilhados entre checkouts cooperantes

O launcher preserva o padrão anterior por checkout. A opção nova
`--diretorio-execucao /caminho/absoluto` permite indicar um diretório comum
para locks, agenda e pidfile. Plano/status não criam arquivos; só a partida
autorizada usa a reserva já existente (0700/0600, owner, regular/nlink e
`O_NOFOLLOW`, lock herdável pelo exec). Caminho relativo/com `..` é recusado.

As unidades geradas usam **o mesmo** `StateDirectory=gpp-isolamento` do
gerenciador de usuário e `%S/gpp-isolamento` no launcher. Assim, instâncias
cooperantes de checkouts distintos disputam o mesmo inode de `iam-beat.lock`.
O estado não é removido na parada: protege contra recriação de lock enquanto
outro componente ainda o mantém aberto e conserva a agenda entre reinícios.
Não apagar locks, agenda ou pidfile para liberar uma partida.

Dois usuários, namespaces, state homes diferentes ou um launcher que ignora
esse diretório não participam dessa exclusão mútua. Na janela real é preciso
conferir/parar agendas legadas, inclusive worker com Beat embutido. O preflight
de processos **antes** da reserva não elimina a corrida com uma entrada legada
que inicia depois. Não se implementou lease Redis, fencing ou descoberta de
todos os hosts. Unicidade global continua condicionada à topologia/entrada única.

## 3. Unidade por componente, somente geração

`scripts.unidades_servicos` imprime uma unidade por vez, sem gravar arquivo,
executar `systemctl`, instalar, habilitar ou iniciar nada:

```bash
.venv/bin/python -m scripts.unidades_servicos publicacoes api \
  --raiz /srv/gpp/artefatos/REVISAO_FIXA \
  --python /srv/gpp/ambientes/RUNTIME_FIXO/bin/python
```

Os caminhos acima são exemplos, não instalações existentes. Exige caminhos
absolutos sem espaços/expansões (`%`, `$`, newline). O operador deve revisar
o artefato/configuração e salvar a saída apenas numa janela própria.

| Nome canônico a usar | Serviço/componente | Superfície do manifesto |
| --- | --- | --- |
| `gpp-iam-api.service` | `iam api` | IAM/Portal, 8000 |
| `gpp-iam-beat.service` | `iam beat` | Agenda única GPP, não worker |
| `gpp-carga-api.service` | `carga api` | Carga, 8001 |
| `gpp-carga-worker.service` | `carga worker` | Fila `carga_org_lot` |
| `gpp-publicacoes-api.service` | `publicacoes api` | Admin e API pública, 8002 |
| `gpp-publicacoes-worker.service` | `publicacoes worker` | Fila `pub_institucional` |
| `gpp-acoes-api.service` | `acoes api` | Ações PNGI, 8003 |

Características intencionais:

- `Type=exec`, processo em primeiro plano com PID preservado pelo launcher;
  isso não é health/readiness nem confirmação de configuração aceita.
- `Restart=no`: falhas ficam visíveis; não criamos loop de restart ou retry de
  negócio. Operador decide o retorno após diagnóstico.
- `After=gpp-iam-api.service` é só ordenação quando ambas as unidades estão
  na transação. Não usa `Requires/BindsTo/PartOf` entre apps, nem liga IAM por
  consequência de iniciar uma app. Não aguarda prontidão/autorização. Sem IAM,
  permanece o contrato `401/403/503` e a vitrine pública independente.
- `ExecStartPre` só no Beat exige ausência observada de agendadores; o launcher
  depois repete seu preflight de configuração e adquire o lock compartilhado.
  APIs/workers não são bloqueados pela inspeção do Beat.
- `KillMode=mixed`, `SIGTERM`, `SendSIGKILL=no` e espera de parada sem limite:
  parada graciosa do processo principal, sem matar automaticamente tarefa em
  voo ou grupo inteiro ao expirar um prazo. Uma operação travada pode deixar
  a unidade em parada; exige diagnóstico/decisão humana, não encerramento remoto
  PRODEST ou promessa de reversão do efeito já aceito.
- `StateDirectoryMode=0700`, `UMask=0077` e stdout/stderr no journal. Logs de
  arquivo do Django existentes permanecem; não se decidiu retenção do journal,
  acesso institucional ou coleta pelo futuro Monitor.

Unidades podem fixar raízes/Pythons diferentes por aplicação. Não atualizar
checkout compartilhado em uso ou symlink global para simular deploy individual.
Requalificar dependências/contratos antes da troca. O carregamento legado de
`.env` e arquivos protegidos deve ser conferido no artefato escolhido: o gerador
não provisiona segredos nem resolve segregação de configuração/dados (FEC-06).

## 4. Runbook para a futura janela, não executado nesta entrega

1. Confirmar usuário/namespace único, artefatos, configuração, logs, estado
   persistente, filas e migrações compatíveis. Garantir que a porta 8000 não
   esteja ocupada pelo monólito/demonstração. Não pará-los por nome.
2. Inventariar agendas/launchers legados e escolher a única entrada autorizada.
   Gerar/verificar unidades offline; instalação e habilitação precisam de
   autorização específica. Não habilitar autostart/linger incidentalmente.
3. Na partida manual, avaliar estado do supervisor e sinais próprios:

   ```bash
   systemctl --user show gpp-publicacoes-api.service \
     -p ActiveState -p SubState -p MainPID -p ExecMainStatus -p NRestarts
   ```

   Não usar `show Environment` ou copiar configuração/args sensíveis. Consultar
   reserva usando o mesmo diretório de estado, HTTP e fila/consumidor pelos
   diagnósticos existentes; `active` ou reserva ativa não bastam.
4. Para atualizar Carga, tratar sua API e worker separadamente conforme o
   fluxo afetado: suspender entrada de novas operações quando necessário,
   aguardar parada graciosa, preservar IDs/auditoria e trocar só suas unidades.
   Não reiniciar IAM/Publicações/Ações por conveniência. O Beat central tem
   agenda compartilhada: sua atualização exige coordenação das duas apps.
5. Validar proteção IAM/objetos, sessão própria, filas, WebSocket e vitrine;
   em falha, retornar somente o artefato/unidade afetado se compatível com
   dados/configuração, sem reenvio de efeito externo ou replay de POST.

`Type=exec` e `After` não resolvem ordem/prontidão de negócio: continuam os
checks/contratos existentes. Não incluímos espera universal por IAM, watchdog,
restart automático, blue-green, election ou protocolo de Monitor nesta etapa.

## 5. Fontes e alcance das provas

O princípio de uma única agenda segue a
[documentação Celery 5.6](https://docs.celeryq.dev/en/v5.6.0/userguide/periodic-tasks.html#introduction).
Os significados usados nas unidades foram conferidos nos manuais oficiais
systemd 255: [serviço](https://www.freedesktop.org/software/systemd/man/255/systemd.service.html),
[estado/execução](https://www.freedesktop.org/software/systemd/man/255/systemd.exec.html)
e [parada](https://www.freedesktop.org/software/systemd/man/255/systemd.kill.html).
Não depende das novas APIs de saúde de versões posteriores do Celery.

Primeira rodada dirigida: **109 aprovados em 7,78 s** (48 novos + 61 de
manifesto/launcher). Depois foram reforçados parser, guards e CLI. As sete
unidades foram verificadas offline com `systemd-analyze verify --man=no`.
O ensaio de Beat real usa agenda vazia, `result_expires=0`, sem Django,
broker efetivo fora de 6379, **sem servidor Redis ou publicação de tarefas**.
Confere reconhecimento no `/proc` desse PID, lock herdado por exec, recusa de
segunda partida em outro diretório, parada graciosa, estado preservado e locks
dos demais componentes inalterados. Os demais locks do ensaio não representam
APIs/workers funcionando: a prova de HTTP/WS independente é a suíte anterior.

A verificação de unidades é de sintaxe/dependências offline, não aceite de
execução no gerenciador de usuário, cgroups, journal, boot/logout ou ambiente
institucional. O inventário global de processos da estação não foi executado;
usam-se árvores `/proc` sintéticas e o PID do próprio Beat. Não foram lidos
cmdlines/ambientes dos serviços operacionais ou mensagens do Redis local.

Regressão final: **646 aprovados em 85,72 s**, incluindo **56 novos** neste
incremento e toda a regressão proporcional anterior (590). Sem skips/falhas;
não somar os dirigidos. Abrange Core/Common, launchers/inspeção e o ensaio de
quatro serviços/proxy TLS no banco exclusivo `test_gpp_plataform`, candidata
Django 5.2.20. Não é nova suíte global/cobertura nem CI remoto.

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=3 \
  --junitxml=/tmp/gpp-fec02-20261216-oUGGkS/supervisao-final.xml \
  apps/core/tests common/tests common/test_health.py \
  apps/accounts/tests/test_isolamento_quatro_asgi_proxy.py::test_quatro_processos_falham_fechado_sem_iam_e_preservam_vitrine
```

O pipeline passa a declarar `systemd` nas ferramentas de integração e registra
a versão de `systemd-analyze`; isso não inicia/habilita unidades GPP nem prova
que o workflow remoto já executou. No ensaio local foi usado systemd 255.

Verificações finais: Flake8 aprovado e Pylint **10/10** nos cinco Python
afetados; `git diff --check` e YAML do workflow válidos. Conferidos **173 links
locais** dos seis documentos desta entrega, sem caminhos quebrados (não é
validação de destinos externos/âncoras). Gitleaks 8.24.3 no conteúdo integral
dos cinco Python e workflow, inclusive não rastreados, sem achados; não é
nova auditoria universal de histórico/dependências.

`check`, `makemigrations --check --dry-run`, `migrate --check` e OpenAPI
passaram em conexão somente leitura ao banco de testes: zero erros/nove
avisos de enums conhecidos. O worktree da demonstração foi conferido limpo;
seus processos/banco não foram iniciados, parados ou alterados.

Sem migração, frontend, instalação/ativação, rotação, mudança na `.venv`,
alteração da demonstração, commit ou push.
