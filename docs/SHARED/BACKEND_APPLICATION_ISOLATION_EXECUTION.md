# Execução do isolamento do backend — linha de base e próximos gates

**Revisão:** 2026-12-16. **Estado:** execução retomada na branch de isolamento,
a partir da versão estável `v0.2.0`, sem ativação dos perfis separados ou troca
de proxy. Aplicações pontuais autorizadas: migrações
de Carga `0022`/`0023`, Publicações `0016`/`0017`/`0018` e Accounts `0016` no banco principal, sem
encerrar o gate de dados. Este documento atualiza a sequência operacional do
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

## Retomada após a demonstração — 16/12/2026

Branch de desenvolvimento preservada em `feat/backend-isolamento-aplicacoes`,
com checkpoint `checkpoint/isolamento-2026-12-14` em `209ffbf`. Inspeção inicial
confirmou worktree limpo e um commit local ainda não publicado. Não é preciso
trocar a referência histórica nem alterar o ambiente da demonstração.

O próximo bloco é a revalidação FEC-02 do código posterior aos incrementos
28/29, conciliando as lacunas de FEC-01. Esta rodada corrigiu imports explícitos
nos settings, uma expectativa de teste anterior à correlação segura e o pin
de Django para `5.2.20`, validado apenas em candidata descartável. Suíte global:
**3.406 aprovados, dois skips opt-in, 20 avisos e cobertura 90,45%**; checks,
lint e auditoria da candidata aprovados, sem atualizar o runtime em uso.
Provas e limitações no
[registro de FEC-02](BACKEND_APPLICATION_ISOLATION_FEC02_VALIDATION.md).
Sem atualizar a `.venv` operacional, ativar perfis, migrar bancos ou publicar
Git; os gates de compatibilidade, operação e dados mantêm a ordem abaixo.

Continuação autorizada, incremento 30: negativas de sessão/autorização e CSRF
Django reutilizam o emissor seguro/journal opt-in, sem mudar respostas ou
consultar identidade/objeto extra. **920 testes proporcionais aprovados**,
incluindo 54 novos e um ensaio real de quatro processos/proxy. Não são nova
suíte global/cobertura: os 3.406/90,45% acima precedem esse incremento.
Journal continua desligado, sem frontend, banco principal ou publicação Git.
Ver [provas e limites](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#trigésimo-incremento--negativas-django-antes-do-drf-16122026).

Incremento 31 classifica os sete comandos de Publicações e protege o
inventário contra novos comandos/Admin não revisados. O ensaio E-Flow mata
apenas o filho próprio em três fronteiras de commit e confirma arquivo/início
preservados, rollback do processamento e exclusão da seleção editorial.
Também reforça simulação/idempotência e rollback do lote municipal na falha de
auditoria. Sem mudança funcional, recuperação automática, estado novo, serviço
interrompido ou escrita no principal. Provas e limites na
[matriz FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md#5-escritores-de-manutenção-suportados--incremento-31-16122026).
Regressão final: **811 aprovados**, incluindo oito novos; não é suíte global
nem se soma aos resultados anteriores. Próximo bloco: artefatos elegíveis e
compatibilidade/retorno individual FEC-03, sem antecipar dados/ativação.

Continuação FEC-03 de 16/12: checkpoint `209ffbf` extraído do Git versus
candidata do worktree congelada por hash, sem criar commit. O ensaio usa as
quatro combinações IAM/consumidores, WebSocket, publicação pública preenchida
e retorno individual dos quatro serviços; mensagens Celery cruzam registros
reais sem executar domínio externo. Fontes/hashes, resultados e limites no
[registro FEC-03](BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md).
Não usa a revisão histórica com problema `1013`, não muda schema ou runtime
em uso e não transforma a candidata não publicada em release/implantação.
Regressão histórica/atual: 41 aprovados; após reforçar a igualdade integral
do DTO público, 17 cenários atuais reexecutados/aprovados, sem somar.
Próximo bloco sem dados: observabilidade mínima FEC-04 e operação FEC-05;
consolidação da candidata versionada permanece condição de ativação.

Primeiro incremento FEC-04/05 de 16/12: launcher ganhou `--status` sem
settings/rede e consulta HTTP explícita aos health/ready já existentes.
Separa reserva local, vivacidade e prontidão sem iniciar/encerrar processo,
consultar autorização ou instrumentar métodos para o Monitor. **526 testes
proporcionais aprovados**, incluindo 66 novos, quatro perfis ASGI reais e
ensaio do proxy TLS; sem nova cobertura global. Procedimento, limites e
próximo recorte de fila/consumidor em
[operação mínima](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md).
Segundo incremento na mesma data: diagnóstico opt-in separado
`scripts.inspecao_filas` lê o comprimento das prioridades Redis e consulta
`active_queues` do worker exato, sem argumentos ou tarefas de negócio. Os
63 testes dirigidos corrigidos passaram; após mais uma defesa de tipo JSON,
a regressão final somou **590 aprovados**, incluindo **64 novos** (não somar).
O registro detalha a fuga inicial
do runner para Redis local e invalida aquela evidência, em vez de ocultá-la.
Unicidade global do Beat, métricas/alertas e supervisão continuam pendentes;
reserva ativa ou resposta de controle não é conclusão de tarefa.

Terceiro incremento FEC-04/05: inventário local de agendadores, diretório de
locks/agenda compartilhado opt-in entre checkouts e gerador das sete unidades
de supervisão por componente, sem instalação/ativação. Beat real de agenda
vazia, lock herdado/duplicação recusada e parada graciosa ensaiados; unidades
verificadas offline. **646 testes proporcionais aprovados**, incluindo 56
novos; não somar as rodadas anteriores. Unicidade operacional, execução em
systemd de usuário, política de alerta e gates de ativação permanecem parciais.
Ver [runbook/limites](BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md).

## Retomada após a versão estável — 07/12/2026

O [PR #36](https://github.com/ProjetcsGPP/gpp_plataform2.0/pull/36) foi integrado
sem reescrever o histórico. A tag anotada
[`v0.2.0`](https://github.com/ProjetcsGPP/gpp_plataform2.0/releases/tag/v0.2.0)
aponta para `a0467d68ac7cf8ebd07aaf7d9ff056136d2da06d`. A branch
`feat/backend-isolamento-aplicacoes` foi avançada para esse commit e retomada
por autorização do responsável. `v0.1.0`/`stable/v0.1` continuam preservadas.

CI da [candidata](https://github.com/ProjetcsGPP/gpp_plataform2.0/actions/runs/47831720243)
e da [main integrada](https://github.com/ProjetcsGPP/gpp_plataform2.0/actions/runs/47836371295)
concluído com sucesso; ver o
[registro da versão](BACKEND_V0_2_0_RELEASE_VALIDATION.md). Essa evidência
substitui a pendência de CI **daquela candidata**, não a avaliação de novos
commits, o tratamento de segredos históricos ou os gates operacionais.

O primeiro incremento da retomada cobre a manutenção de visões editoriais:
lock antes da leitura/validação do PATCH e transação até a composição da
resposta de POST/PATCH. Foram reproduzidas sete falhas antes da correção;
depois, **22 testes dirigidos e 516 testes na regressão ampliada** passaram
em `test_gpp_plataform`. Os 22 estão incluídos nos 516, não são somados.
Detalhes e limites no
[décimo oitavo incremento E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#décimo-oitavo-incremento--concorrência-e-resposta-das-visões-editoriais-07122026).

O décimo nono incremento estende a proteção à associação de seção e ao
congelamento editorial: recarrega visões sob lock, ordena os bloqueios por UUID
e rejeita fonte divergente com `409`, sem apagar o resultado anterior. Foram
reproduzidas nove falhas no banco de testes antes da correção. A suíte dirigida
passou com **36 casos**, incluídos na regressão ampliada de **530 aprovações**;
ver
[provas e limites E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#décimo-nono-incremento--congelamento-coerente-das-visões-07122026).

O [desenho da trilha independente](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md)
foi inicialmente registrado como proposta em 07/12. Em 11/12, implementado o
recorte HTTP POST/PATCH: eventos com ator, antes/depois, versões e seleção
removida, sob a transação/lock já existentes. Regressão ampliada final com
826 aprovações, incluindo 118 dirigidos; corrigido também callback robusto
pós-commit no IAM/Publicações, sem alterar autorização. Check/schema/lint
aprovados, com os avisos de enums preservados. A nova `pub_institucional.0018`
foi aplicada somente no banco de testes e requer autorização distinta no
principal. Na conclusão daquele incremento, faltava adequar o inicializador;
essa lacuna foi tratada na entrega seguinte descrita abaixo. Ver o
[vigésimo primeiro incremento E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-primeiro-incremento--auditoria-http-das-visões-11122026).

O incremento 22 troca a sobrescrita das visões por inclusão somente das
ausentes, auditada na mesma transação com origem/ator de sistema explícitos.
Existentes preservam campos, seleção, versão, autoria e timestamps, sem
eventos históricos fictícios. O comando não foi executado no principal;
continua sendo inicializador legado de composição IAM, não uma nova API entre
domínios. Ver as
[provas e limites](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-segundo-incremento--inicializador-de-visões-sem-sobrescrita-11122026).
Revalidação global após esse ajuste: **3.153 aprovados, dois skips opt-in,
20 avisos de fork multithread e cobertura 90,17%**, em banco de testes. Essa
medição corresponde ao estado após o incremento 22, não aos incrementos
funcionais posteriores, sem agregar artefatos antigos; não constitui CI,
auditoria atualizada de vulnerabilidades/segredos ou aceite de operação.

Após autorização específica posterior, aplicada `pub_institucional.0018` no
principal com novo backup completo/catalogado, guarda de plano exato e trava
de migração. Plano global vazio, auditoria sem FKs e 27 tabelas anteriores
preservadas por contagem/hash. Inicializador não executado, sem restart ou
ativação; [registro da implantação](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md#9-aplicação-autorizada-da-0018--11122026).

Incremento 23 consolida a [matriz atual FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md):
81 operações (58 Carga/23 Publicações), com guarda explícita contra novas rotas
sem classificação, permissão técnica ausente ou APIView mutável fora do router.
414 testes proporcionais aprovados; não são nova suíte global/cobertura.
As referências por grupo não dispensam as lacunas de negativas por objeto,
escritores automáticos, falha contínua e concorrência descritas na matriz.
Incremento 24 acrescenta a trilha independente do aprendizado de cargos durante
resolução, preservando atomicidade e regras de lotação: referência, vínculo
global e mapeamento local, sem evento fictício quando não há mudança.
**873 testes proporcionais aprovados**, incluindo 27 novos cenários e dois
ensaios concorrentes reais no PostgreSQL. Sem nova migração ou ativação.
Incremento 25 cobre também observação/classificação automática de cargos e
ocorrências durante importações, com origem distinta na mesma tabela de
auditoria. Regressão proporcional: **963 aprovados**, incluindo os 46 dirigidos
das duas origens e espera real entre aprendizado humano e reanálise. Limites no
[registro E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-quinto-incremento--auditoria-da-observação-de-cargos-na-importação-11122026).
Isso não audita SQL/admin indiscriminadamente nem encerra os demais itens de FEC-01.

Incremento 26 acrescenta contexto técnico seguro às negativas DRF, incluindo
objeto somente quando já localizado pelo fluxo normal, sem consulta extra.
Corrigida cópia de caminho/texto livre pelo handler e unificada a correlação
por request dos consumidores Carga/Publicações/Ações; Portal autenticado
contemplado e API pública independente. **614 testes proporcionais aprovados**,
incluindo 29 novos; complemento positivo/rollback com 440 aprovações, sem somar
rodadas sobrepostas. Persistência independente, retenção e cobertura pré-DRF
continuam pendentes, não substituídas por logs; ver
[contrato de rastreabilidade](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md).

Incremento 27 implementa [journal JSON local em common](BACKEND_JORNAL_LOCAL.md),
opt-in por aplicação, sem ativação. Interfaces síncrona e assíncrona compartilham
gravação privada confirmada após `fsync`, com cotas, trava multiprocesso e sem
sobrescrever/expurgar registros. Integrado às negativas DRF sem depender de
IAM/banco/broker. Retenção, consulta, operação de pendentes e cobertura pré-DRF
continuam abertas; não se implementa Monitor nem se encerra FEC-01.

O acumulado até o incremento 27 foi registrado em `aa2ea4e` e publicado em
`origin/feat/backend-isolamento-aplicacoes` por autorização de 14/12; SHA remoto
confirmado e worktree limpo naquele marco, sem PR/merge/tag/release.
Incremento 28 acrescenta inspeção/exportação técnica limitada por CLI em
somente leitura, inclusive com writer desligado, sem ativar a configuração.
Pendentes/inválidos são preservados e sinalizados, não recuperados ou apagados.
Consulta HTTP, retenção, arquivamento e operação continuam fora desse recorte.

Incremento 29 amplia essa inspeção com filtros independentes de data e hora
local (`America/Sao_Paulo`), atividade/tipo exatos e texto literal no JSON
validado. Aplicação obrigatória, combinação AND e limites da varredura
preservados; sem nova API, ativação ou alteração dos timestamps UTC. Ver
[semântica e exemplos](BACKEND_JORNAL_LOCAL.md#8-pesquisa-por-data-hora-atividade-e-texto--incremento-29-14122026).

### Retomada da exclusão de usuários — 11/12/2026

A solicitação posterior de impedir remoção física de usuários foi retomada
após interrupção por limite. Serviço IAM e Admin agora fazem exclusão lógica
com estado, data/responsável, inativação e revogação de sessões, preservando
vínculos. Evento independente é persistido na mesma transação; conta inativa
é negada pelo autorizador compartilhado. Ver o
[contrato e limites](BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md) e o
[vigésimo incremento E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-incremento--exclusão-lógica-auditada-de-usuários-11122026).

Os 33 testes dirigidos foram reexecutados com sucesso no banco exclusivo de
testes. A suíte integral interrompida anteriormente não teve resultado
recuperável, portanto não foi declarada aprovada. A nova rodada global passou
com 3.093 testes e dois skips opt-in. Encontrada/corrigida durante a revisão a
guarda de identidade ativa dos cinco métodos de gestão da `UserPolicy`; após
esse ajuste, 975 testes passaram no complemento dos consumidores compartilhados,
incluindo os 53 dirigidos. Cobertura agregada 90,14%, com medição da política
recolhida após o ajuste. Não somar rodadas nem atribuir a global ao último
ajuste, revalidado proporcionalmente no complemento. Detalhes/avisos no E5.

A migração `accounts.0016` foi inicialmente exercitada somente em
`test_gpp_plataform`. Após autorização específica de continuidade, aplicada
em `gpp_plataform` em 11/12, com backup completo local, SQL/plano conferidos,
trava/timeouts e validação posterior somente de leitura. Plano global vazio;
quatro usuários, três perfis, 327 sessões e sete vínculos preservados. Sem
exclusão fictícia, restauração, ativação ou mudança de configuração. Ver o
[registro da aplicação](BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md#aplicação-autorizada-no-principal--11122026).

As seções de corte/ensaios datadas abaixo permanecem como evidência histórica,
não como descrição atual de worktree, commits ainda não publicados ou gates
automaticamente encerrados pela release.

## Corte para demonstração — 04/12/2026

O responsável definiu um ponto de corte para demonstrar a versão atual e
retomar a conclusão do isolamento **depois da demonstração**. Isso não declara
os gates FEC-01–FEC-06 encerrados. A candidata conserva a forma de execução
atual; ativar processos isolados, mudar proxy, separar bancos ou construir o
Monitor não são pré-requisitos desta apresentação nem ações autorizadas por
esse corte.

Escopo finito deste fechamento:

1. Conferir/aplicar migrações pendentes compatíveis no banco principal:
   **concluído**, somente Carga `0022`/`0023` e Publicações `0016`/`0017`.
2. Revalidar o conjunto congelado em ambiente temporário, no banco exclusivo
   de testes, com cobertura, lint, schema, dependências e segredos das fontes.
3. Retirar somente `logs/security.log.1` do rastreamento, por autorização
   explícita, preservando arquivo local, histórico e credenciais.
4. Registrar resultados/limitações e fazer o commit autorizado na branch
   atual. Push, PR, merge e ativação não foram executados por essa autorização.

Não abrir novos incrementos funcionais neste corte. Falha efetiva de
segurança, autorização, integridade ou execução encontrada na candidata deve
ser tratada ou impedir seu aceite. O roteiro visual e o ensaio com os serviços
em uso continuam distintos dos testes automatizados de backend; nenhum
resultado local prova funcionamento completo da demonstração no frontend.

### Resultado do corte

**Candidata de backend validada para o ensaio da demonstração**, sem declarar
o isolamento operacional concluído. A suíte integral foi executada em venv
temporária com os requisitos do projeto e destino exclusivo
`test_gpp_plataform`, mantendo a trava de `conftest.py`:

```bash
<python-da-candidata> -m pytest -q -o addopts='' --reuse-db --tb=line \
  --show-capture=no --maxfail=5 --cov=apps --cov=common \
  --cov-report=json:<relatorio-temporario> --cov-fail-under=80 \
  --junitxml=<resultado-temporario>
```

- **3.030 aprovados, zero falhas/erros, dois skips e 20 avisos em 1.186,56 s**;
  cobertura **89,99%**, acima dos 80% exigidos. XML confirmou 3.032 casos no
  total; execuções dirigidas não se somam a esse resultado.
- Skips: proxy Docker de porta fixa `58445` e backup/restauração/reversão em
  banco descartável; opt-ins não habilitados nesta rodada. Os 20 avisos são
  de `fork()` com processo multithread nos ensaios Python 3.12; sem ocultá-los
  ou afirmar que constituem ensaio de backup/restauração aprovado.
- Flake8 de `apps`, `common` e settings alterado aprovado; duas migrações
  novas também verificadas explicitamente. ShellCheck: 14 scripts aprovados.
  Pylint global de `apps`/`common` e settings alterado: **9,98/10**, acima do
  limiar 7,5, com apontamentos não bloqueantes preservados. A primeira chamada
  do Pylint falhou no bootstrap Django; reexecução com settings de teste
  explícito e cache temporário concluiu normalmente, sem mudar as regras.
- Django `check`, coerência modelos/migrações e `migrate --check` aprovados;
  OpenAPI gerado/validado: **zero erros/nove avisos de enums**. Conferências do
  schema usaram conexão somente de leitura no banco de testes. Aplicações no
  banco principal permanecem limitadas às quatro migrações autorizadas.
- Candidata temporária: `pip check` aprovado e auditoria de **120
  distribuições sem alertas conhecidos ou omissões**. A primeira auditoria
  detectou apenas o `pip` antigo fornecido pela criação da venv; ele foi
  atualizado somente nessa candidata antes da auditoria final, sem ignorar IDs.
- Depois da aprovação da suíte e da autorização específica, atualizados
  **somente** `certifi==2026.11.20`, `Twisted==26.10.0` e
  `virtualenv==21.14.13` na `.venv` local. `pip check` aprovado e auditoria
  dessa venv: **101 distribuições, zero alertas conhecidos, zero omissões**.
  Verificação dirigida na venv atualizada: **18 aprovados em 3,28 s**,
  abrangendo sessões das quatro apps, API pública e HTTP entre processos.
  Não houve reinício automático dos serviços.
- Gitleaks 8.30.1 com checksum oficial conferido e calibração sintética:
  diff preparado para commit sem achados com a configuração do projeto;
  **22 fontes funcionais alteradas sem achados com regras padrão**, sem
  exclusão de docs/testes aplicada a esse recorte. Não é varredura histórica
  nova nem garantia universal de ausência de segredos.
- `logs/security.log.1` retirado **somente do índice**, após autorização.
  Arquivo local e conteúdo preservados por comparação antes/depois; regra
  existente de ignore confirmada. Nenhuma rotação, reescrita de histórico ou
  exclusão física do log. A correção atual do logout/representação de sessão
  e suas regressões integram o commit; achados históricos seguem documentados.

Documentação, links locais e diff foram conferidos. Fontes, testes,
migrações, correções de dependências/segurança e este registro compõem o commit
local autorizado na branch `feat/backend-isolamento-aplicacoes`. Sem push,
PR, merge, alteração no frontend ou ativação dos perfis separados.

**Antes da apresentação:** iniciar/reiniciar os processos pelo procedimento
atual, por ação do operador, para carregar código e bibliotecas atualizados;
conferir o frontend compatível e percorrer o roteiro visual com os dados
existentes. Esse ensaio assistido ainda não foi executado nesta rodada. Não
usar os testes com integrações sintéticas como aceite externo PRODEST/E-Docs.
Após a demonstração, retomar FEC-01–FEC-06 a partir do estado abaixo, sem
reabrir funcionalidades neste corte nem marcar gates pendentes como concluídos.

## Lista finita de encerramento — 03/12/2026, atualizada em 14/12

Esta lista organiza o restante de E5/E6, sem substituir as evidências dos
incrementos nem declarar gates encerrados por contagem de testes. O objetivo
é independência dos processos existentes, não concluir todas as funcionalidades
das aplicações. Cada item só fecha com evidência identificada e seus limites;
uma lacuna não pode ser silenciosamente transferida para o futuro.

| ID | Bloco obrigatório | Critério de encerramento | Estado nesta revisão |
| --- | --- | --- | --- |
| FEC-01 | Mutações e autorização por objeto | Reconciliar todas as rotas mutáveis com testes de sucesso, validação, negativa IAM, integridade/escopo, auditoria e rollback aplicáveis; indicar explicitamente onde o legado não oferece trilha completa e decidir seu tratamento antes do aceite. | Parcial. Incrementos 18–22 cobrem edição/congelamento, exclusão lógica IAM e trilha HTTP/inicialização de visões; 23 reconcilia 81 operações. Os 24/25 auditam cargos/ocorrências; 26 acrescenta contexto seguro às negativas, 27 implementa journal JSON opt-in, 28/29 sua consulta/pesquisa técnica e 30 os gates Django de sessão/autorização/CSRF, com 920 aprovações proporcionais. Configuração permanece desligada. Os oito CRUDs auxiliares possuem trilha independente. accounts.0016 e pub_institucional.0018 aplicadas sob autorizações próprias. Retenção/consulta HTTP, ativação, proxy/demais caminhos, escritores privilegiados, falha contínua e limites das provas continuam na matriz; sem ativar perfis. |
| FEC-02 | Validação global e segurança | Executar a suíte completa com o limiar de cobertura do CI, checks Django, coerência de migrações, schema, lint configurado, verificação de segredos e auditoria das dependências; registrar falhas/avisos e separar execução local de CI remoto. | Revalidação local de 16/12: **3.406 aprovados, dois skips opt-in, 20 avisos e 90,45% de cobertura** na candidata Django 5.2.20. Checks/migrações em leitura, schema e lint aprovados; 101 distribuições auditadas sem vulnerabilidades ou omissões. Gitleaks sem achados novos no incremento/diff, com exposições históricas preservadas e distinguidas dos marcadores sintéticos. CI/CodeQL/Trivy remotos desta entrega e tratamento/aceite histórico continuam pendentes. Runtime operacional não atualizado; gate não encerrado por contagem. Ver [provas e limites](BACKEND_APPLICATION_ISOLATION_FEC02_VALIDATION.md). |
| FEC-03 | Compatibilidade e retorno de binário | Escolher revisões elegíveis com os perfis atuais e repetir a matriz entre produtor/consumidores, HTTP/WS, API pública preenchida e tarefas; comprovar retorno individual sem reiniciar os demais ou repetir efeito externo. | Ensaio atual em 16/12: checkpoint `209ffbf` versus candidata de worktree congelada por SHA, no runtime corrigido comum, sem mudar schema. Matriz HTTP/WS dos três consumidores e IAM/Portal, publicação pública preenchida, retorno individual dos quatro serviços e mensagens reais entre registros Celery. A revisão antiga `b2b556b` não é destino de retorno atual. Qualificação da candidata versionada/artefato de implantação, dependências distintas, efeito de negócio em voo e dados continuam limites próprios, sem aprovação operacional. Ver [provas FEC-03](BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md). |
| FEC-04 | Observabilidade mínima do isolamento | Delimitar sinais/limiares e procedimento de resposta para serviço/IAM indisponível, fila represada, falha/ausência de worker e Beat duplicado; exercitar detecção e recuperação sem depender do futuro Monitor. | Parcial: reserva/probes, LLEN de prioridades/consumidor exato e inventário de agendadores com incerteza preservada. Regressão final: 646 aprovados, incluindo 56 novos neste terceiro incremento, sem somar rodadas anteriores. Não mede conclusão/in-flight, unicidade global, métricas agregadas ou alerta ativo; limiares/destinatários e recuperação operacional continuam pendentes. Incidente anterior do runner preservado. Ver [operação mínima](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md). |
| FEC-05 | Procedimentos de operação por serviço | Consolidar partida, parada, atualização, retorno e recuperação de tarefas com perfis/rotas/filas exclusivos; confirmar cookies próprios, um Beat, um escritor, comportamento público sem IAM e proteção de `/interno/`; revisar diferenças entre launcher de ensaio e supervisão de uso. | Parcial. Sete unidades geradas/verificadas offline, lock/agenda compartilhados opt-in entre checkouts e Beat real vazio com parada graciosa ensaiados, além de launcher/inspeção anteriores. Sem restart/retry automático ou dependência de ciclo de vida entre apps. Execução no supervisor/topologia, unicidade operacional, alertas e recuperação funcional ainda exigem janela/aceite. Ver [supervisão](BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md). Não ativar como consequência desta lista. |
| FEC-06 | Dados e ativação — último bloco | Conferir constraints/grants/propriedade reais, migrações compatíveis, backup/restauração/rollback e neutralização de eventual clone; só depois, em janela autorizada, ativar por aplicação e observar as demais. | Continua por último. Carga 0022/0023 e Publicações 0016/0017 aplicadas em 04/12; Accounts 0016 e Publicações 0018 aplicadas em 11/12 sob autorizações próprias, com backups completos locais/catalogados e checks. Plano global vazio após a 0018, com auditoria sem FKs e conteúdo preexistente de Publicações preservado. Não houve ensaio de restauração, rollback DDL, grants, separação de dados ou cutover; os backups pontuais não fecham o gate. |

**Ordem prática:** iniciar a revalidação FEC-02 enquanto se fecha a matriz
FEC-01; corrigir falhas reproduzidas sem refatoração ampla. Com as fontes
consolidadas, fechar FEC-03; delimitar FEC-04 e consolidar FEC-05. FEC-06
continua por último. Publicação Git, provisionamento, troca de configuração e
ativação exigem autorização própria, não implícita no andamento dos testes.

### Fora do escopo de conclusão deste isolamento

- Construir o projeto Monitor e instrumentar universalmente todos os métodos:
  segue o [alinhamento próprio](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md).
  Isso não dispensa o mínimo de FEC-04.
- Concluir o negócio de lotação, suas futuras tarefas e aceite PRODEST:
  lotação segue em desenvolvimento; organograma tem apenas validação externa
  parcial. Os ensaios locais não mudam essa maturidade.
- Criar intercâmbio de cadastros de patriarcas entre Carga, Publicações e IAM,
  ampliar a gestão de IAM no Portal ou reformular Ações PNGI.
- Implantar hosts distintos/TLS interno agora. O piloto permanece no mesmo
  host/loopback; canal protegido interno é condição anterior a essa expansão.
- Reconciliar automaticamente toda resposta perdida da PRODEST ou rever o
  retry síncrono após `401`. Preservar a reserva durável e não repetir POST
  externo sem contrato; evolução específica permanece posterior.

Esses adiamentos já delimitados não incluem falhas novas de segurança,
autorização, perda de dados ou funcionamento encontradas nos gates: estas
devem ser diagnosticadas e resolvidas ou impedir o aceite correspondente.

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

### Incremento E5 — despacho da coleta mensal de Publicações (03/12/2026)

POST de criação/reencaminhamento mensal inclui a serialização antes do commit.
Depois dele, falha capturada do publicador mantém `202` e a mesma revisão, com
evento de auditoria `DESPACHO_PENDENTE` e log redigido. O evento registra falta
de confirmação no transporte, não estado/erro da execução; não regride o worker nem publica
mudança de situação no WebSocket. Monitor continua nas demais revisões e
contabiliza intenções locais, não ACKs. IAM, reserva PostgreSQL e API pública
permanecem preservados. Catálogo e importação E-Flow não usam esse despacho.

69 dirigidos aprovados (27 novos), incluindo dois ensaios com Redis/worker
reais e clientes IAM/E-Docs sintéticos: recuperação por UUID, conclusão única
ou revogação antes da fonte, e reentrega sem reinício. Runner final isola
broker de leitura/escrita, porta, banco, caches, canais e logs. Migração `0017`
registra apenas a nova choice de auditoria; não autoriza aplicação operacional.
Ver [evidências e limites E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
Não houve acesso ao broker compartilhado nesta rodada, novo retry remoto,
mudança em Carga, frontend ou commit/push. Banco/ativação continuam em E6.

Fechamento: **1.234 aprovados em 327,26 s**, sem falhas/skips na regressão
ampliada, incluindo o plano atualizado de migração/reversão. Flake8 aprovado
e Pylint **10/10** nos oito Python. Django/checks de migrações passaram só no
banco de testes; SQL direto/reverso da `0017` não contém DDL/DML. OpenAPI sem
erros, nove avisos de nomes de enums; novos eventos não mudam os quatro estados
da coleta. Sete documentos/107 links válidos e diff sem problemas. Sem suíte
integral/CI remoto, rollback real, migração no banco principal ou novo checkpoint.

## Rodada de fechamento — FEC-02 (03/12/2026)

A pedido do responsável, a lista FEC-01–FEC-06 acima delimita o encerramento,
sem converter melhorias futuras em requisitos novos nem dispensar os gates
aprovados. Worktree inicial preservado: incremento 14 de Publicações sobre
`517aa49`, ainda sem novo commit/push. Esta rodada não ativa perfis, não
altera `.env`, credenciais, frontend ou banco principal.

### Qualidade global e correções limitadas aos testes

- Flake8 de **todo `apps`** inicialmente encontrou 14 apontamentos em sete
  módulos de testes do isolamento: oito linhas extensas, duas importações de
  fixture consideradas não usadas e quatro colisões com os parâmetros das
  funções. Corrigidos formatação e exposição explícita da fixture reutilizada,
  sem mudar payload, asserção ou regra de autorização. Reexecução global:
  zero apontamentos.
- Pylint de **todo `apps`**, com settings de teste e `-j 1`: **9,98/10**,
  aprovado no limiar de 7,5; sem `E`/`F`. Persistem avisos de complexidade e
  ciclos internos de Carga, não uma nova dependência de Publicações em Carga.
  A atribuição do aviso ao último módulo visitado não identifica seu domínio;
  ler o caminho do ciclo antes de inferir acoplamento entre aplicações.
- ShellCheck **0.9.0**, pelos scripts do projeto: **14 scripts aprovados**.
  Radon `cc apps -nc -s` executado; classificações de complexidade são
  diagnóstico, não refatoração ampla nem um limiar bloqueante novo.
- Django `check` sem problemas. OpenAPI: **zero erros e nove avisos de nomes
  de enums** já registrados. Settings apontados explicitamente para
  `test_gpp_plataform`; artefato em `/tmp`, sem aplicação de migração.
- `pip check`: nenhuma dependência instalada incompatível. Isso verifica
  requisitos entre pacotes, não ausência de vulnerabilidades.

Ferramentas ausentes foram instaladas somente em `/tmp` (Flake8 reutilizado,
pip-audit/Radon), sem editar requirements nem atualizar a venv em uso. Pylint
exige `DJANGO_SETTINGS_MODULE=config.settings.test`; a primeira chamada sem
essa variável falhou no plugin antes de analisar os módulos e foi repetida
corretamente. Nenhuma dessas falhas do executor foi tratada como prova do
domínio ou ocultada por redução de limiar.

### Suíte completa, diagnóstico e revalidação

A tentativa inicial no executor sem acesso de rede local falhou na conexão
PostgreSQL antes das asserções (2.561 erros de preparação em cascata); não
houve diagnóstico de domínio a partir desse resultado. A sessão seguinte,
com acesso local permitido e a trava de exclusividade preservada, executou
toda a suíte configurada contra `test_gpp_plataform`:

```bash
.venv/bin/pytest -q -o addopts='' --reuse-db --tb=line --show-capture=no \
  --maxfail=10 --cov=apps --cov=common --cov-report=term \
  --cov-report=json:/tmp/gpp-isolamento-fechamento-20261203-cobertura.json \
  --cov-fail-under=80
```

Resultado: **2.558 aprovados, uma falha, um erro de teardown e três skips**,
em **1.059,80 s**. Cobertura de linhas/ramos segundo a configuração do
projeto: **89,34%**, acima do mínimo de 80%; cobertura aprovada não torna
uma execução com falha uma suíte aprovada. Os 20 avisos Python 3.12 são do
uso de `fork` com processo multithread nos ensaios; continuam uma ressalva
do executor, sem alegação de garantia operacional.

Problemas reproduzidos e corrigidos **nos testes**, sem alterar o produto:

1. O teardown de `envio_carga_pendente_ensaio` chamava o delete agora lógico
   de Patriarca e depois tentava excluir seu `StatusProgresso`, corretamente
   recusado por `PROTECT`. A fixture agora confirma o destino exclusivo de
   testes e remove fisicamente **somente seu PK**, após os dependentes, como
   já faz a limpeza controlada de Carga. Não cria caminho de exclusão física
   em API/modelo/admin, nem remove vínculos alheios.
2. O teste unitário de `sql_flush` usava `SimpleNamespace` sem cursor, embora
   a introspecção de schemas tenha sido acrescentada ao backend de testes.
   O mock agora delimita essa consulta; verifica que ela acontece no destino
   de teste e **não** acontece no destino não-teste, preservando os asserts
   de `CASCADE`. A prova com consulta PostgreSQL real continua nos três
   testes de `test_limpeza_banco_teste.py`, reexecutados nesta rodada.
3. Um dos skips não era opt-in operacional: o teste de criação em aplicação
   bloqueada não tinha Role de fixture e, mesmo se executado, omitia campos
   obrigatórios do payload. Passou a usar `make_role`, entrada completa e
   assert específico de `400` em `aplicacao_id`, sem usuário, perfil ou vínculo
   parcial. Nenhuma guarda ou materialização IAM foi substituída.

Após os ajustes: **146 testes aprovados, dois skips deliberados**, em
**42,32 s**, nos sete módulos corrigidos, regressão nova do Gitleaks, teste
unitário/integração do flush, ensaio real Beat/worker de recuperação e suíte
de exclusão lógica. Depois, **33 testes de usuários aprovados sem skips**,
em **5,33 s**. Os dois skips remanescentes são o proxy de portas fixas e
backup/restauração descartável, ambos opt-in: não ativados por essa rodada.

Reprodução da revalidação dirigida:

```bash
.venv/bin/pytest -q -o addopts='' --reuse-db --tb=line --show-capture=no \
  apps/accounts/test_decisao_interna.py \
  apps/accounts/tests/test_decisao_publicacoes_interna.py \
  apps/accounts/tests/test_isolamento_publicacoes_asgi_proxy.py \
  apps/accounts/tests/test_proxy_publicacoes_58445.py \
  apps/carga_org_lot/test_cliente_iam.py \
  apps/core/test_isolamento_publicacoes_piloto.py \
  apps/core/test_websocket_session_boundary.py \
  apps/core/tests/test_configuracao_gitleaks.py \
  common/tests/test_postgresql_test_backend.py \
  apps/core/tests/test_limpeza_banco_teste.py \
  apps/accounts/tests/test_celery_publicacoes_piloto.py::test_beat_recupera_envio_carga_sem_duplicar_post_apos_queda_prefork \
  apps/carga_org_lot/tests/test_exclusao_logica_patriarcas.py

.venv/bin/pytest -q -o addopts='' --reuse-db --tb=line --show-capture=no -rs \
  apps/accounts/tests/test_users.py
```

Flake8 global de `apps` e do teste Common alterado sem apontamentos; Pylint
**10/10** nos quatro módulos adicionais corrigidos/criados. Não houve nova
execução integral depois dessas correções; os 179 casos dirigidos não se
somam às aprovações globais nem substituem a revalidação integral final.
A verificação dos consumidores existentes e da exclusão lógica foi mantida,
sem novas chamadas a PRODEST/E-Docs ou ativação de perfis.

### Segurança — resultado e bloqueio explícito

Gitleaks **8.30.1**, binário oficial com SHA-256 conferido, executado com
redação integral. **A primeira varredura sem achados foi invalidada:** a
configuração local só declarava exclusões e não herdava as regras padrão.
Um token sintético de calibração não era detectado com essa configuração,
mas era detectado com as regras padrão. Acrescentado `[extend] useDefault =
true`, sem ampliar exclusões; nova calibração detectou exatamente o marcador.
A regressão `test_configuracao_gitleaks.py` verifica a herança das regras.

Repetição no histórico de **412 commits** encontrou **1.663 ocorrências**:
1.594 em `logs/security.log.1`, 62 em `pytest_output.txt`, seis em dois módulos
legados de testes e uma em `keys/private.pem`. Isso é contagem de ocorrências
em diffs históricos, não de credenciais distintas/ativas. Não imprimir seus
valores, apagá-las da história, rotacionar credenciais ou ampliar allowlists
por consequência desta descoberta. Os seis marcadores de testes têm origem
sintética nos módulos IAM; logs/chave históricos exigem triagem/remediação
própria antes do aceite de segurança. O diff atual passou sem achados.

A varredura adicional da árvore rastreada atual encontrou **1.597
ocorrências**: 1.594 ainda em `logs/security.log.1` e três marcadores
sintéticos nos dois módulos de teste. Em 1.593 ocorrências do log o trecho
detectado contém `session_key`; não expor seus valores nem inferir que ainda
são válidos. O log rotacionado permanece rastreado apesar de `logs/` já estar
no `.gitignore`: ignorar não remove um arquivo anteriormente adicionado ao
Git. Não houve exclusão do arquivo nem alteração do índice. A chave privada
aparece no histórico, não na lista atual de chaves rastreadas. O tratamento
precisa separar remoção futura do rastreamento, preservação da evidência,
avaliação das identidades afetadas e eventual remediação histórica autorizada;
nenhuma dessas ações é substituída por permitir o alerta no scanner.

A configuração mantém exclusões amplas preexistentes para docs/testes; a
varredura não certifica ausência irrestrita de segredos. Fontes novas foram
copiadas para pasta descartável e verificadas com regras padrão (cinco
Python, incluindo a regressão nova, sem achados). Nenhum
arquivo `.env`, chave privada ou configuração local apareceu na verificação
de arquivos rastreados por nome. Relatórios redigidos permanecem em `/tmp`,
sem versioná-los nem copiar seu conteúdo sensível para documentação. Não
houve rotação, provisionamento ou reescrita de histórico.

pip-audit **2.10.1** consultou a base pública PyPI para **101 distribuições
instaladas**, sem enviar código, credencial ou conteúdo de `.env`. Resultado:
**11 ocorrências em três pacotes**, equivalentes a dez pares pacote/ID
distintos, pois o alerta de certifi foi retornado duas vezes:

| Pacote instalado | Achado | Candidata estável conferida somente em `/tmp` |
| --- | --- | --- |
| certifi `2026.7.22` | `PYSEC-2026-4320` / `GHSA-6q48-6c7w-9gw2` (duplicado no relatório). | `2026.11.20` |
| Twisted `26.4.0` | Oito IDs, incluindo `GHSA-vpp8-g58w-m8mp` para HTTP/2; não presumir que todos os protocolos Twisted são servidos pelo backend. | `26.10.0` |
| virtualenv `21.14.10` | `PYSEC-2026-4402` / `CVE-2026-115586`. | `21.14.13` |

Fontes de conferência: releases oficiais no PyPI de
[certifi](https://pypi.org/project/certifi/2026.11.20/),
[Twisted](https://pypi.org/project/Twisted/26.10.0/) e
[virtualenv](https://pypi.org/project/virtualenv/21.14.13/), e
[aviso HTTP/2 do mantenedor](https://github.com/twisted/twisted/security/advisories/GHSA-vpp8-g58w-m8mp).
O alerta IMAP de Twisted informa ausência de versão corrigida no aviso;
não inferir sua resolução apenas por ser uma versão mais recente.

A segunda auditoria, restrita às **três candidatas**, não encontrou
vulnerabilidades conhecidas. Isso **não atualiza o ambiente instalado**, não
audita todas as transitivas de uma instalação nova e não prova compatibilidade
funcional. **FEC-02 permanece bloqueado na segurança** até reproduzir a
instalação candidata, validar seus consumidores e registrar o tratamento dos
achados. Não usar `--ignore-vuln`, atualizar a venv operacional, escolher uma
pré-release ou ampliar allowlists para obter aprovação artificial. Trivy,
CodeQL e CI remoto não foram executados nesta rodada.

### Fechamento deste incremento e próxima ação

- Após as revalidações dirigidas, Django `check`, `makemigrations --check
  --dry-run` e `migrate --check` passaram em `test_gpp_plataform`, com consulta
  explícita a `current_database()` antes dos comandos. Nenhuma migração foi
  aplicada por esses checks, nem houve acesso ao banco principal.
- Três documentos de coordenação: **69 links locais válidos**;
  `git diff --check` aprovado. Diff rastreado final sem achados no Gitleaks
  corrigido; isso não cancela os achados da árvore/histórico já descritos.
- Worktree mantém o incremento 14 e as correções desta rodada, sem descarte,
  commit, push ou ativação. Os artefatos de cobertura paralela foram combinados
  pelo próprio pytest; não ficaram novas fontes/relatórios de ensaio para
  versionar além da regressão explicitamente criada.

A próxima ação de FEC-02 é preparar e validar **uma instalação candidata
isolada** das dependências corretivas, sem atualizar a venv em uso. Em
paralelo documental, delimitar a remediação do log rastreado e dos achados
históricos, preservando evidência e a decisão de não rotacionar agora. Não
reescrever histórico, remover o arquivo/index ou alterar identidades sem
autorização específica. Depois da consolidação, repetir a suíte integral
com cobertura; os testes dirigidos desta rodada não substituem esse aceite.
FEC-01 e FEC-03–FEC-06 continuam com o estado da lista, sem expansão de escopo.

## FEC-02 — instalação candidata das dependências (03/12/2026)

**Estado desta subseção: validação local consolidada concluída; gate de
segurança/ativação ainda parcial.** Continuação autorizada
após o fechamento acima, sem ativação de perfil nem atualização da venv em
uso. IDs de coordenação: `PUB-020` e `PUB-022`.

Criada venv Python **3.12.3** nova em diretório privado de `/tmp`, sem
`--system-site-packages` nem cópia de bibliotecas instaladas. A instalação
parte de `requirements.txt` e `requirements-dev.txt`, com uma cópia candidata
que altera somente estes três requisitos:

- acrescenta `certifi==2026.11.20`;
- acrescenta `Twisted==26.10.0`;
- substitui `virtualenv==21.14.10` por `virtualenv==21.14.13`.

O pip registra o relatório completo de resolução/downloads no diretório
descartável. Isso exercita instalação nova com transitivas, não apenas o
overlay das três bibliotecas usado na rodada anterior. As revisões estáveis
foram reconferidas nas páginas oficiais PyPI já referenciadas acima; não
foram escolhidas pré-releases ou ignorados alertas.

A nova regressão `apps/core/tests/test_dependencias_seguranca.py` reproduziu
**três falhas** nos requirements anteriores: ausência de pin global para
certifi/Twisted e virtualenv abaixo do limite corretivo. O teste não declara
qualquer versão futura livre de vulnerabilidades; mantém os limites
conhecidos, pin estável explícito e necessidade de auditoria atualizada.

Antes da instalação, a venv original tinha **101 distribuições**. Resumo
SHA-256 da lista ordenada de nomes/versões:
`94498f17f567d89a7644884913c2c3dab30ad83f578141e29c94e3cbc2a5735a`.
A conferência ao final comprovou que esse ambiente não foi atualizado.
Não transportar `.env`, credenciais, banco ou histórico Git para a candidata.
Testes podem consultar exclusivamente `test_gpp_plataform`, serializados pela
trava existente. Auditoria externa recebe somente nomes/versões dos pacotes.

### Instalação, auditoria e primeiras provas

- Instalação nova concluída: **101 distribuições**. O `pip` que o venv padrão
  criou era `24.0`; atualizado **somente na candidata** para `26.2.1`, versão
  já usada na venv original. Não acrescentado como dependência da aplicação.
- `pip check`: nenhuma dependência incompatível. Auditoria de toda a
  instalação: **101 pacotes auditados, zero alertas conhecidos, zero pacotes
  não auditados**. Não foi usado `--ignore-vuln` ou atualização automática.
- Confirmada a origem dos imports de certifi, Twisted, virtualenv, Celery e
  Kombu sob a venv temporária, não na venv original. Um probe local de
  `wildcardToRegexp` confirma escape dos metacaracteres e preservação de `*`;
  não abre servidor IMAP, não usa payload de custo crescente nem prova todos
  os avisos upstream. Complementa a auditoria, não a substitui.
- Embora só três **pins** mudem, uma instalação nova resolve também as
  transitivas não fixadas. **18 distribuições** diferem da venv original;
  incluem Kombu `5.7.0`, Autobahn `26.11.2`, cryptography `51.0.0` e pyOpenSSL
  `26.5.1`. Não é um ensaio no qual somente três bibliotecas foram trocadas;
  a suíte completa deve validar esse conjunto efetivamente instalado.
- Três falhas esperadas da regressão de requirements foram corrigidas pelos
  pins, após confirmar resolução e auditoria da instalação. A cópia candidata
  e `requirements.txt` do projeto são idênticos; `requirements-dev.txt` não
  mudou. Isso prepara instalações futuras, não atualiza os serviços em uso.
- **Nove testes dirigidos aprovados em 15,31 s**, incluindo os três limites
  de dependências, três guardas de broker, Beat/worker reais de recuperação
  com PRODEST sintética, proxy TLS com IAM parado/API pública independente
  e política de flush. PostgreSQL exclusivamente `test_gpp_plataform`.

Antes de executar todos os ensaios, o runner Celery comum de testes recebeu
as mesmas garantias de destino já usadas no dispatcher: recusa URI com
userinfo/query/fragment e canais de leitura/escrita divergentes; reaplica os
três canais validados depois do `read_env`, somente no processo filho; confere
os objetos de conexão de leitura/escrita sem abrir rede nessa conferência.
Porta 6379 e banco não-teste continuam proibidos. O teste negativo existente
foi parametrizado pelos três canais (duas combinações por canal), com destino
divergente em porta **0**, nunca no broker compartilhado. **Três casos
aprovados em 0,90 s** na venv original antes dos ensaios candidatos. Não
altera cliente, tarefa, retry ou configuração do produto.

Os requisitos da candidata têm SHA-256
`610e9b3aeebe43e295f3a0052ca40b613033a43fa328d1901e5836a9fcf5e524`;
a lista ordenada de nomes/versões tem SHA-256
`176bb37e806fffda3f42f75936b13e37a290d6095e7ec6ca412c355329b78133`.
Relatórios completos de instalação/auditoria/cobertura permanecem no diretório
privado em `/tmp`, sem serem versionados. Não é um lockfile global aprovado.

Conferências independentes da suíte em andamento:

- Flake8 global sem apontamentos; Pylint global **9,98/10**, acima do limiar
  configurado; ShellCheck dos **14 scripts** aprovado. Radon executado como
  diagnóstico, sem estabelecer um limiar novo ou refatorar o domínio.
- Gitleaks padrão, com redação integral e sem usar a allowlist do projeto,
  examinou o patch completo e os **seis arquivos novos**: **zero achados**.
  Isso cobre as mudanças desta entrega; não limpa os achados do histórico
  e do log ainda rastreado, registrados na rodada anterior.
- A venv original continua com **101 distribuições** e o mesmo SHA-256 de
  nomes/versões registrado antes da instalação candidata. Não foi atualizada.

Ao abrir esta rodada ainda faltavam suíte completa e checks na candidata;
os resultados consolidados estão abaixo. Achados de log/chave históricos e
demais gates continuam separados; auditoria candidata sem alertas não libera
sozinha FEC-02 nem autoriza ativação operacional.

### Primeira suíte candidata e correção do ensaio Celery

A primeira suíte completa na instalação nova terminou com **2.565 aprovações,
uma falha, dois skips opt-in e 20 avisos**, em **1.039,49 s**; cobertura
**89,78%**. Não foi declarada aprovada. A única falha era a comparação literal
do banner no teste `test_beat_e_worker_publicacoes_usam_fila_exclusiva`.
A tarefa já havia sido consumida, mas Kombu **5.7.0** passou a mostrar a
máscara `:**@` na URI do banner mesmo sem credenciais. Conferidos o log do
processo descartável e `Connection.as_uri` da biblioteca efetivamente usada.

O teste agora decompõe a URI e exige esquema, host, porta e banco exatos,
sem query/fragment; aceita somente ausência de userinfo ou a máscara vazia
de usuário/senha do banner. A guarda do runner continua conferindo os
**objetos reais** de leitura/escrita sem usuário/senha: não foi relaxada para
aceitar credenciais na conexão. As asserções de fila exclusiva, tarefa
consumida, fila de Carga intacta e recuperação continuam presentes.

Reexecução da regressão: **uma aprovação em 9,00 s** na candidata. O mesmo
ensaio e três guardas de canais passaram também na venv original: **quatro
aprovações em 9,58 s**, sem trocar suas dependências. Lint dirigido após
ajuste: Flake8 sem apontamentos; Pylint **10/10**.

Checks subsequentes na candidata, com trava e confirmação SQL explícita de
`test_gpp_plataform`: Django `check` sem problemas, `makemigrations --check
--dry-run` sem alterações, `migrate --check` aprovado e OpenAPI validado com
**zero erros e nove avisos de enums**. Nenhuma migração aplicada pelos checks.

### Remover a fonte atual de vazamento de sessão

A triagem do log rastreado também encontrou duas saídas inseguras **no código
atual**, não apenas achados históricos: `LogoutView` registrava `session_key`
integral e `AccountsSession.__str__` a incluía no texto (e, por consequência,
em `repr`/mensagens que usam essa representação). Não considerar a simples
correção das dependências como remediação desse problema.

- O logout genérico preserva exatamente sua revogação e resposta, mas registra
  `LOGOUT user_id=<id> sessoes_revogadas=<n>`, sem ler a chave para logging.
- A representação da sessão passa a usar PK interno, ID do usuário e contexto,
  nunca a chave. Nenhum campo, cookie, endpoint ou migração mudou.
- Oito regressões novas reproduziram as falhas antes da mudança, cobrindo
  `str`/`repr` e login/logout reais de **Portal, Carga, Publicações e Ações**.
  Após correção, **126 testes aprovados em 13,87 s** nos cinco módulos de
  sessão, constraints, views, segurança de autenticação e redação de sessão.
  Testes legados que exigiam a chave em `str` foram corrigidos para exigir
  o ID interno e proibir a exposição; autorização não foi simulada.

Uma segunda execução integral foi interrompida voluntariamente com SIGINT
para incluir esta correção antes do aceite: **377 aprovações em 59,89 s**,
sem conclusão de suíte; a cobertura parcial **39,95%** ficou abaixo de 80%
como esperado numa interrupção, não como evidência de regressão de cobertura.
Runners fizeram seu teardown; não foi desligado serviço operacional.
A terceira execução integral validou o conjunto consolidado, conforme abaixo.

Essa correção não apaga evidência anterior, não prova validade/expiração das
chaves históricas, não altera o admin de sessões nem constitui revisão formal
de todas as saídas possíveis. Remoção do log do índice, tratamento do histórico,
eventual rotação e atualização da venv em uso continuam exigindo ação própria
autorizada. Não houve exclusão, rotação, reescrita Git ou mudança operacional.

### Resultado consolidado desta instalação candidata

```bash
COVERAGE_FILE=/tmp/gpp-isolamento-venv-20261203-998KJt/cobertura-consolidada \
  /tmp/gpp-isolamento-venv-20261203-998KJt/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --show-capture=no --maxfail=10 \
  --cov=apps --cov=common --cov-fail-under=80 \
  --cov-report=json:/tmp/gpp-isolamento-venv-20261203-998KJt/cobertura-consolidada.json \
  --junitxml=/tmp/gpp-isolamento-venv-20261203-998KJt/resultado-suite-consolidada.xml \
  --durations=10
```

**2.574 testes aprovados, zero falhas/erros, dois skips e 20 avisos em
1.043,39 s**. Cobertura **89,77%**, acima dos 80% configurados. O XML
confirma 2.576 casos coletados; os skips são somente o ensaio Docker/proxy de
porta fixa e backup/restauração em banco descartável, ambos opt-in não
ativados nesta rodada. Os 20 avisos são de `fork` em processo multithread
nos ensaios Python 3.12; permanecem ressalva do executor, não foram suprimidos.

Depois da suíte, oito regressões de redação também passaram na **venv
original**, em **2,33 s**, sem atualizar bibliotecas. Django `check`,
`makemigrations --check --dry-run`, `migrate --check` e OpenAPI foram repetidos
na candidata após as mudanças IAM, com trava e destino SQL confirmado em
`test_gpp_plataform`: sem problemas de sistema ou migração pendente nesse
banco, schema com zero erros e os nove avisos de enums já conhecidos.
Não foi aplicada migração no banco principal.

Qualidade consolidada: Flake8 de todo `apps` e do teste alterado em `common`
sem apontamentos; Pylint global **9,98/10**, sem `E`/`F`; ShellCheck dos
**14 scripts** aprovado; Radon global executado como diagnóstico. Varredura
Gitleaks padrão do patch e dos **sete arquivos novos**, com redação integral
e sem a allowlist do projeto: **zero achados novos**. Não substitui a triagem
dos achados já conhecidos na árvore/histórico.
Conferência documental final: **110 links locais válidos em sete documentos**;
`git diff --check` aprovado e SHA-256 dos 101 pacotes da venv original
idêntico ao registrado antes da instalação candidata.

Esse resultado substitui as tentativas anteriores **para a validação local
do conjunto consolidado**, sem apagar suas falhas e correções registradas.
Não é coexistência A/B de instalações, aceite PRODEST/E-Docs real, CI remoto,
atualização da venv original, aprovação de histórico Git ou cutover. O
worktree anterior foi preservado, sem commit/push, frontend ou credenciais
alterados; FEC-01 e FEC-03–FEC-06 mantêm seus estados próprios.

### Encaminhamento dos achados que dependem de autorização

Plano, **não executado** nesta rodada:

1. Preservar o log rastreado em evidência privada, com integridade conferida;
   depois, mediante autorização, retirar apenas esse arquivo do índice Git,
   mantendo o arquivo local e a política de ignore já existente. Não basta
   acrescentar outro ignore e isso não remove cópias dos commits anteriores.
2. Classificar separadamente chaves de sessão históricas, chave privada apenas
   no histórico e marcadores sintéticos dos testes. Ausência de referência
   atual e data antiga não comprovam expiração/inatividade; registrar a decisão
   do responsável sem testar credenciais contra serviços reais nesta rodada.
3. Repetir a varredura de árvore, histórico e novos diffs com escopos separados.
   Não ampliar allowlists/baselines para esconder um achado real. Nenhuma
   reescrita/force push está incluída neste plano; eventual tratamento de
   histórico exige discussão própria, preservação e coordenação.
4. Tratar a atualização da venv dos serviços em uma ação operacional explícita,
   após as provas consolidadas. Os pins no projeto não substituem os pacotes
   ainda instalados na venv original nem encerram esse risco operacional.

## Retomada — FEC-01, fronteira de importações (04/12/2026)

O [incremento 15 e suas evidências](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#décimo-quinto-incremento--fronteira-das-importações-de-carga-04122026)
fecha a prova local da importação adicional por conjunto: autoria/escopo,
negativas IAM, auditoria, rollback e fechamento concorrente. Falhas reproduzidas
exigiram também tornar atômica a composição da resposta nas outras entradas
de importação e preservar o estado de arquivo ilegível como rejeitado.

Regressão proporcional final: **730 aprovados em 266,95 s**, incluindo os
32 casos novos, sem falhas/skips. Django check, coerência de migrações,
OpenAPI (zero erros/nove avisos), Flake8 e Pylint dos arquivos afetados,
links e diff aprovados. Banco exclusivo `test_gpp_plataform`, sem migração
operacional ou chamadas PRODEST/E-Docs. O perfil de Ações PNGI foi revalidado
sem F405 e com Pylint 10/10. Não equivale a aceite funcional de lotação.

Usada a `.venv` original; a candidata temporária de 03/12 já não estava
disponível. Não houve nova suíte global/cobertura, auditoria de dependências
ou varredura de segredos: a evidência anterior permanece datada de 03/12.
Segurança continua pendente de autorização/triagem conforme seção anterior;
nenhum log foi retirado do Git, nenhum segredo foi rotacionado e a venv dos
serviços não foi atualizada. Worktree anterior preservado, sem commit/push.

FEC-01 segue parcial pelos catálogos/legados, classificação dos efeitos
restantes e retenção independente. FEC-03–FEC-05 ainda precisam de seus
ensaios/consolidação; FEC-06 continua por último, sem ativação implícita.

## Continuação FEC-01 — catálogos e legados (04/12/2026)

O [incremento 16](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#décimo-sexto-incremento--cruds-auxiliares-e-legados-de-carga-04122026)
cobre as 32 operações dos oito CRUDs auxiliares/legados com 192 provas
dirigidas. Acrescentado mecanismo transacional genérico opt-in em `common`,
adotado somente nesses CRUDs, sem alterar IAM ou outros consumidores.
Corrigidos efeitos persistidos após falha, tamanho não validado de campo
write-only e reendereçamento de chave primária dos três catálogos.

Regressão final desta entrega: **971 aprovados em 315,07 s**, sem falhas/skips,
incluindo Carga, testes de `common`, negativas IAM Carga/Publicações e controles
de fronteira. Flake8/Pylint 10/10 nos sete Python, Django check, coerência de
migrações e OpenAPI (zero erros/nove avisos) aprovados. Banco confirmado e
serializado: `test_gpp_plataform`, sem aplicar migração nesses checks.

O inventário de 02/12 foi conciliado com as provas posteriores: catálogos,
cargos/mapeamentos e cargas/histórico agora têm efeitos/rollback verificados.
Isso **não** fornece histórico append-only: três catálogos nem possuem campos
de autoria; os demais guardam criador/última edição, e exclusões legadas ainda
podem remover registros e detalhes. FEC-01 continua parcial pela trilha de
manutenção, retenção independente e efeitos/combinações restantes.

Sem nova validação global/cobertura, auditoria de dependências/segredos,
provisionamento, retirada de log do Git ou atualização da venv original.
Frontend, banco principal, flags e serviços em uso preservados, sem commit/push.
FEC-02–FEC-06 continuam com seus critérios próprios; dados/ativação por último.

## Continuação FEC-01 — trilha das manutenções (04/12/2026)

O incremento 17 implementa o
[contrato local de auditoria de manutenção](BACKEND_CARGA_AUDITORIA_MANUTENCAO.md)
de Carga: eventos sem FK para objetos/usuários, ator lógico, antes/depois por
allowlist, correlação, cascata auditada, logs pós-commit e proteção nas operações
ORM suportadas. Não copia token nem mensagem livre. A validação concorrente
observa lock real antes de liberar o primeiro escritor e conserva a cadeia
antes/depois dos dois gestores.

Regressão proporcional final: **1.203 aprovados em 376,84 s**, sem falhas/skips,
incluindo **232 casos novos**. Flake8/Pylint 10/10 nos nove Python do incremento,
Flake8 da migração, Django check e coerência de migrações aprovados. OpenAPI
validado com zero erros/nove avisos. Banco confirmado e serializado:
`test_gpp_plataform`; tabela nova sem FKs no catálogo de testes, não no principal.

A migração aditiva **0023** foi preparada/aplicada pela suíte somente no banco
de testes. **Não executar este código contra o banco operacional antes de
aplicá-la pelo processo autorizado.** Retorno de binário conserva a tabela;
o guard impede removê-la com eventos. Gerar/conferir SQL e testar o guard não
comprova backup/restauração/rollback DDL ou grants operacionais: FEC-06 permanece
por último, sem migração principal/ativação nesta rodada.

O recorte das 32 manutenções HTTP tem trilha independente nova, sem backfill
fictício. FEC-01 continua parcial para visões de Publicações, tentativas negadas,
outros escritores e históricos anteriores; não há endpoint/menu novo ou
garantia contra SQL privilegiado. FEC-02–FEC-05 mantêm seus critérios; sem nova
suíte global, auditoria de dependências/segredos, retirada de log do Git,
atualização operacional da venv ou provisionamento. Worktree anterior,
frontend, flags, credenciais e serviços preservados, sem commit/push.

## Aplicação pontual autorizada — Carga 0022/0023 (04/12/2026)

Após a rodada acima, o responsável autorizou aplicar a migração de auditoria.
O preflight identificou a predecessora `0022` ainda pendente e interrompeu a
operação antes de gravar. Com autorização adicional explícita para as duas,
o processo de plataforma (`config.settings.development`) confirmou o banco
`gpp_plataform` e aplicou exclusivamente `carga_org_lot.0022` e `0023`.

Histórico consistente e plano vazio até `0023`; coluna/indexação de
`tblpatriarca.excluido_em` conferidas. A tabela de auditoria contém 14 colunas,
quatro índices, zero FKs e zero eventos. Consultas ORM e Django `check`
aprovados. A primeira conferência posterior usou nome de tabela incorreto;
foi corrigida e repetida somente por leitura, sem reaplicar a migração.
Detalhes no [registro de implantação](BACKEND_CARGA_AUDITORIA_MANUTENCAO.md#aplicação-autorizada-em-04122026).

Continuam pendentes `pub_institucional.0016` e `0017`; não houve migração
irrestrita, ativação, restart, acesso a APIs/broker externos ou publicação Git.
Nenhum teste funcional foi executado contra o banco principal. A aplicação
aditiva não comprova backup/restauração/rollback nem fecha FEC-06; os demais
gates e o trabalho aberto foram preservados.

## Aplicação autorizada — Publicações 0016/0017 (04/12/2026)

Com autorização para conferir e aplicar as migrações pendentes compatíveis,
o processo de plataforma confirmou `gpp_plataform`, histórico consistente e
plano contendo exclusivamente `pub_institucional.0016` e `0017`. Cada uma
altera somente as choices de `EventoAuditoriaColetaMensalEdocs.tipo_evento`,
mantendo o campo com 20 caracteres. SQL gerado antes da execução confirmou
ausência de DDL de tabelas e de alteração de dados de negócio.

Executado `call_command("migrate", "pub_institucional", ...)`, equivalente a:

```bash
.venv/bin/python manage.py migrate pub_institucional 0017_evento_despacho_coleta_edocs --noinput
```

`check` e `makemigrations --check --dry-run` aprovados antes da aplicação.
Após a execução, conferidos os dois registros novos no histórico, ausência de
reversão/remoção de registros anteriores e **plano global vazio**. Django
`check` e `migrate --check` aprovados no banco principal. Mantidos os limites
de lock de 5 s e comando de 120 s; sem desabilitar as guardas dos perfis
isolados, usar `--fake`, iniciar worker/Beat ou acessar E-Docs/PRODEST.

Essa aplicação sucede a evidência anterior em que Publicações ainda estava
pendente. Não constitui ensaio funcional no banco principal, restauração,
rollback, separação física de dados ou ativação dos processos isolados.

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
