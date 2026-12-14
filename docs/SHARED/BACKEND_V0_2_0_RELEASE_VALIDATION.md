# Backend v0.2.0 — candidata e critérios de integração

## Escopo autorizado em 07/12/2026

Preservar o backend anterior em `v0.1.0` e `stable/v0.1`, ambos apontando para
`856b6696e9488eca5046849822d86bd8e055df1e`. Integrar a candidata de isolamento
à `main` pelo [PR #36](https://github.com/ProjetcsGPP/gpp_plataform2.0/pull/36)
somente depois de validar os checks; publicar uma nova referência `v0.2.0`.
Não reescrever histórico, não alterar frontend e não ativar os perfis isolados.
Tag/branch preservam código, não constituem backup nem rollback do banco.

A entrega inclui o estado integrado de IAM/Portal, Carga Org/Lot, Publicações
Institucionais e Ações PNGI. O último é embrionário; lotação e integrações
externas não recebem aceite completo por esta versão. O funcionamento manual
de Publicações/Portal foi informado pelo responsável; isso não comprova todos
os fluxos de Carga nem implantação institucional de produção.

## Correção do CI

O primeiro ensaio remoto da candidata apresentou 2.987 testes aprovados,
43 falhas e dois skips. A análise dos testes falhos encontrou `redis-server`
ausente e cache de imagens nginx vazio. O runner anterior não declarava essas
dependências dos ensaios que já existiam e haviam passado localmente.

O workflow agora instala o binário Redis e prepara `nginx:stable-alpine` antes
da suíte. Cada ensaio continua responsável por seus processos, portas e
contêineres descartáveis; nenhum serviço operacional é iniciado ou substituído.
Não foram suprimidos testes, reduzida cobertura ou relaxadas guardas de banco.

O Gitleaks também falhou ao comentar no PR e encontrou três literais sintéticos
do contrato M2M. A permissão de comentário foi limitada ao job de segurança.
Após autorização específica, somente os três fingerprints históricos foram
classificados em `.gitleaksignore`; nenhum segredo emitido foi incluído nessa
lista. A configuração preexistente de exclusões de `.gitleaks.toml` permanece
inalterada e não permite declarar uma auditoria universal de todas as fontes.

Calibração local com a mesma versão do scanner remoto, **8.24.3**, obtida com
checksum oficial conferido:

- Sem o arquivo de exceções: três achados, exatamente os fingerprints listados.
- Com o arquivo de exceções: zero achados no intervalo `origin/main..HEAD`.
- Um marcador sintético novo, fora dessas exceções, continua sendo bloqueado.
- Duas regressões da configuração aprovadas em `test_gpp_plataform`.

Os scanners da matriz agora terminam independentemente (`fail-fast: false`).
CodeQL não ignora erro da análise; Trivy bloqueia achados altos/críticos com
correção disponível. A ausência de rotação/remediação dos segredos históricos
já registrada no plano não foi transformada em aprovação de segurança.

A auditoria atualizada desta rodada identificou avisos novos para
`filelock==4.2.1`, além do `pip==24.0` fornecido ao criar a venv temporária.
O requisito foi corrigido para `filelock==4.3.0`, conforme os
[avisos oficiais](https://github.com/tox-dev/filelock/releases/tag/4.3.0), com
regressão de versão mínima. O bootstrap pip é atualizado apenas no ambiente
de validação. O CI também passa a auditar todas as distribuições instaladas
com `pip-audit`, sem omitir IDs. Nenhum serviço em uso foi reiniciado.

Revalidação local da candidata temporária em 07/12:

- `pip check` aprovado; auditoria após correção: **122 distribuições, zero
  vulnerabilidades conhecidas e zero omissões**.
- `check`, `makemigrations --check --dry-run` e `migrate --check` aprovados,
  com destino SQL `test_gpp_plataform` e somente leitura confirmados.
- OpenAPI gerado e validado: zero erros, nove avisos preexistentes de enums.
- Flake8 em `apps`, `common` e settings Ações; Pylint `apps`/`common`:
  **9,98/10**. ShellCheck: 14 scripts. Sem reduzir os limites configurados.
- As regressões do scanner e dos requisitos continuam obrigatórias; a suíte
  integral remota é o gate do commit final, não substituída por estes checks.

A consulta dos alertas CodeQL do PR, além do status dos jobs, encontrou dois
apontamentos `py/insecure-protocol` nos clientes WebSocket dos ensaios. Ambos
passam a declarar `minimum_version = TLSv1_2`, mantendo validação de cadeia e
hostname, e conferem que a conexão real negociou TLS 1.2 ou 1.3. Não foi
desabilitada regra nem dispensado alerta. A correção segue a
[recomendação oficial do CodeQL](https://codeql.github.com/codeql-query-help/python/py-insecure-protocol/).

## Gate desta candidata

Este registro antecede o resultado remoto das correções. O histórico do PR e
a futura release são a evidência final dos checks e do commit efetivamente
integrado. Antes de integrar, conferir:

- Suíte completa com PostgreSQL e cobertura mínima de 80%, sem falhas.
- ShellCheck, Flake8, Pylint e relatórios de complexidade configurados.
- Gitleaks, CodeQL e Trivy concluídos, sem contornar falhas.
- `check`, coerência/aplicação das migrações e OpenAPI; auditoria de dependências.
- Worktree, ausência de conflitos, referências remotas e conteúdo versionado.

## Limites arquiteturais preservados

O plano de execução [FEC-01–FEC-06](BACKEND_APPLICATION_ISOLATION_EXECUTION.md)
continua com seus gates próprios, retomados após a demonstração. Esta release
não declara isolamento operacional concluído. Compartilhamento físico de
repositório/banco e dependências estruturais de IAM/common/core permanecem;
a API pública de Publicações não pode depender de sessão ou disponibilidade IAM.

Canal interno cifrado entre hosts, separação operacional de bancos/grants,
retenção/auditoria independente, Monitor e aceite externo de lotação/PRODEST
continuam sendo trabalhos posteriores, sem migração arquitetural incidental.
Nenhum segredo foi rotacionado e o histórico Git foi preservado.

## Resultado da integração — 07/12/2026

O [PR #36](https://github.com/ProjetcsGPP/gpp_plataform2.0/pull/36) foi integrado
às 13:58:05 UTC no commit
`a0467d68ac7cf8ebd07aaf7d9ff056136d2da06d`. A tag anotada e a
[GitHub Release estável v0.2.0](https://github.com/ProjetcsGPP/gpp_plataform2.0/releases/tag/v0.2.0)
foram publicadas, sem marcação de draft/pre-release. A referência anterior
`v0.1.0`/`stable/v0.1` foi preservada.

- [CI da candidata 7ae29cf](https://github.com/ProjetcsGPP/gpp_plataform2.0/actions/runs/47831720243):
  sucesso, incluindo qualidade e os scanners do PR.
- [CI da main integrada](https://github.com/ProjetcsGPP/gpp_plataform2.0/actions/runs/47836371295):
  sucesso. A condição do workflow limita os scanners ao PR; o push da main
  não representa uma segunda execução desses scanners.
- Suíte integral: **3.032 aprovados, dois skips opt-in, 20 avisos e 89,99% de
  cobertura**. Os skips e avisos dos ensaios não foram convertidos em aceite
  de backup/restauração, reversão de dados ou operação institucional.

Status, SHAs e release reconferidos no GitHub durante a retomada. A branch
`feat/backend-isolamento-aplicacoes` foi mantida e avançada para essa main;
trabalho posterior segue nela, sem alterar a tag ou atribuir os checks da
release aos novos incrementos. Os gates FEC permanecem no
[plano de execução](BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
