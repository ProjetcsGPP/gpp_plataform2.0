# E5 — compatibilidade A/B e retorno de revisão por serviço

**Revisão:** 01/12/2026. **Estado:** ensaio local de duas revisões reais
concluído no escopo abaixo; gate operacional ainda parcial. Não autoriza
deploy, rollback em uso, migração, push, tag ou release.

Referência: [execução e gates](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
A instrumentação do futuro [Monitor](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md)
não foi iniciada como consequência destes testes.

**Atualização de 16/12:** esta página preserva a evidência histórica. A
[matriz atual FEC-03](BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md)
seleciona o checkpoint de 14/12 e uma candidata congelada por hash, incluindo
WebSocket e publicação pública preenchida. Não promove A desta página a
destino operacional nem apresenta a candidata de worktree como commit/release.

## Baselines e integridade

O commit local B foi autorizado pelo responsável antes do ensaio. Sua base
passou por 202 testes, um skip e os checks registrados no plano; não houve push.

| Artefato | Commit completo | SHA-256 do manifesto de fontes |
| --- | --- | --- |
| A — piloto anterior | `b2b556b7cbb842bc7056ccc9b0b9ffba50161799` | `825640c02475b558f4bfcc19f08a8047f3567050b6ea62d3b9c1eaab6e0eb6df` |
| B — incremento consolidado | `67df8294cf1c24f0244e6addea27e4681b9d6817` | `d70a20ead625d91732fddad00e035974ca88f0f2f50a85068ad4a086466afaca` |

As cópias são extraídas por `git archive`, sem checkout, worktree Git
adicional, alteração do índice ou cópia dos arquivos pendentes. A allowlist
inclui fontes Python de `apps`, `common`, `config`, `scripts` e os dois
requirements: 443 arquivos em A e 448 em B. Não são imagens de contêiner nem
instalações de dependências independentes. Não copiar `.env`, credenciais,
certificados, chaves, logs ou diretórios de runtime. Cada fonte é conferida
por hash antes da partida; fonte adicional/modificada é recusada.

O manifesto registra Python e versões principais efetivamente usadas:
Python 3.12.3, Django 5.2.19, Celery 5.6.3, Channels 4.3.2, Daphne 4.2.3
e DRF 3.18.2. Ambas usam o mesmo ambiente virtual; o ensaio **não** comprova
atualização/downgrade de bibliotecas ou imagem base.

## Configuração e transporte do ensaio

- Runner neutro fora das cópias seleciona imports pela raiz do artefato.
  Para HTTP, executa o runner ASGI arquivado de cada revisão. Para Celery,
  carrega o registro real e verifica a origem da função da tarefa.
- Suprime `environ.Env.read_env` somente no processo descartável. Isso impede
  o `ENV_PATH` absoluto das revisões de ler a configuração operacional.
  Não altera os loaders nem as regras de configuração do código de produção.
- Banco permitido: exclusivamente `test_gpp_plataform`. O nome inicial é
  inerte, substituído pelo runner antes da inicialização Django. Credenciais
  de conexão são passadas em ambiente privado, não argv/manifesto/saída.
- IAM usa credenciais sintéticas; caches são locais ao processo e e-mail é
  dummy. Cada cópia recebe um diretório privado de logs, pois esse estado de
  execução não vem do Git. Não reutiliza logs operacionais.
- APIs usam Nginx/TLS descartável; o canal interno permanece HTTP loopback
  no mesmo host, não TLS entre hosts. Redis usa porta efêmera, nunca 6379.
  Processos/contêineres próprios são encerrados ao terminar o cenário.

O controle é a topologia de teste dos runners, não uma implantação dos
settings sem configuração. A revisão A ainda usa seus opt-ins explícitos
no runner; B verifica os perfis explícitos introduzidos no incremento E3.

## Matriz executada

| Cenário | Comprovado |
| --- | --- |
| IAM A / domínios A | Controle HTTP da revisão anterior. |
| IAM A / domínios B | Carga, Publicações e Ações consomem o contrato v1 do IAM anterior. |
| IAM B / domínios A | Consumidores anteriores operam com o IAM consolidado. |
| IAM B / domínios B | Controle HTTP da revisão consolidada. |
| Autorização em cada combinação | `200` com cookie próprio; `401` sem sessão ou com cookie do Portal; revogação de Publicações produz `403` sem impedir Carga. Portal autenticado responde normalmente. |
| Rollback de cada API B → A | IAM, Carga, Publicações e Ações são parados individualmente e substituídos pela revisão A na mesma porta. PIDs dos demais não mudam; acesso volta após a substituição. |
| Janela sem IAM no rollback | Domínios continuam vivos, mas respondem `503 servico_iam_indisponivel`; a API pública de Publicações permanece acessível. |
| Janela sem domínio | Proxy responde `502` para aquele domínio; os outros continuam atendendo. |
| Mensagem Carga A → B e B → A | Nome real `carga_org_lot.processar_envio_organograma`, argumento inteiro e fila exclusiva preservados. |
| Mensagem Publicações A → B e B → A | Nome real `pub_institucional.processar_coleta_mensal_edocs`, identificador textual e fila exclusiva preservados. |
| Guardas do executor | Recusa banco sem configuração de teste, fonte modificada, caminhos privados/externos; não imprime senha sintética. |

Nas mensagens, o produtor usa `apply_async` da tarefa real registrada e
valida sua assinatura; o worker de outra revisão recebe via Redis/Celery
real, mas substitui `run` antes do negócio. Verifica argumento, origem,
commit e ausência de cookie no envelope. Não chama IAM/E-Docs/PRODEST para
executar o negócio e não comprova idempotência ou persistência desse efeito.

A disponibilidade pública foi exercitada com `200`/`404` admitidos conforme
os dados existentes. Não é prova de equivalência de todo DTO de publicação
preenchido nem da apresentação frontend entre revisões.

## Reprodução e qualidade

```bash
.venv/bin/pytest -q -o addopts='' \
  apps/accounts/tests/test_compatibilidade_artefatos.py \
  --reuse-db --tb=line
```

Resultado final: **24 testes aprovados em 74,60 s**. Flake8 dos três Python
novos passou; Pylint 10/10; `manage.py check` e `git diff --check` passaram.
Não houve suíte completa ou CI remoto nesta rodada.

O job de testes passa a buscar histórico Git completo (`fetch-depth: 0`),
necessário para resolver os dois commits. Há regressão que verifica essa
configuração. Isso não comprova execução remota nem provisiona por si só
Redis/Nginx: o executor precisa das dependências dos ensaios existentes.

## Limites e decisão de rollback

**A não é recomendação de destino operacional.** Ela antecede, por exemplo,
a correção do WebSocket `1013` → `4413`; o transporte instalado rejeita
`1013`. A compatibilidade HTTP/JSON aprovada nos testes não torna a revisão
inteira segura para retorno. Não houve rollback real de serviço em uso.

Permanecem antes do aceite correspondente:

- definir artefatos operacionais elegíveis, configurações e runbook de retorno;
- validar protocolos WebSocket e tarefas/dependências alteradas numa evolução
  futura, inclusive interrupção de worker durante mudança de versão;
- testar efeitos persistentes e integrações em voo quando o contrato mudar;
- consolidar compatibilidade de migração/rollback de dados no gate E6, sem
  reverter schema compartilhado por consequência do retorno de um processo;
- completar os demais gates de auditoria, observabilidade/Monitor, segredos,
  dependências, executor CI e janela de ativação.

Os testes de IAM v2 incompatível anteriores continuam sendo evidência própria:
esta matriz usa **contrato IAM v1 em duas versões de código**, não afirma
interoperabilidade v1/v2 nem introduz versão nova de payload Celery.
