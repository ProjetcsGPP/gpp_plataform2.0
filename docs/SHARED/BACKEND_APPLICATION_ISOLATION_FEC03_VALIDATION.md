# FEC-03 — compatibilidade atual e retorno individual

**Revisão:** 16/12/2026. Ensaio de fontes congeladas em recursos descartáveis,
não implantação ou aprovação de rollback operacional. PUB-011/PUB-022;
complementa a [execução do isolamento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md)
e preserva o [ensaio histórico de 01/12](BACKEND_APPLICATION_ISOLATION_E5_COMPATIBILIDADE.md).

## 1. Seleção das fontes

- **A:** checkpoint `209ffbf470ef1f20225948c13fe4bb461d371c17`, extraído por
  `git archive`, sem checkout ou alteração de referência.
- **B:** cópia das fontes atuais rastreadas/não ignoradas e dos Python novos
  permitidos pela allowlist. É identificada por SHA-256 e `origem=worktree`;
  o campo `commit` identifica somente sua base, **não um novo commit**.
- Não usar `b2b556b` como destino atual: seu problema conhecido de fechamento
  WebSocket limita o ensaio anterior. Não executar a `v0.2.0` contra o schema
  atual nem reutilizar o banco histórico da demonstração.
- Mesma candidata de dependências corrigidas/Django 5.2.20 para A/B, sem
  instalação ou downgrade da `.venv` em uso. O requirements arquivado de A
  continua histórico: este ensaio não comprova reinstalação literal dele,
  equivalência de imagens ou retorno das bibliotecas vulneráveis anteriores.

Os manifestos registram origem, commit/base, hashes de todas as fontes,
Python e versões principais efetivamente usadas. A allowlist não copia `.env`,
chaves, logs, runtime ou JSON operacional. A cópia atual recusa symlink de
fonte, caminho externo e arquivo não regular; fonte modificada é recusada
antes de iniciar o processo. A lista de migrações/hashes deve ser idêntica
entre A/B nesta seleção: mudança exige revisar elegibilidade, não aplicar DDL
por consequência do teste.

## 2. Matriz e fronteiras verificadas

Fontes congeladas para a execução final:

| Fonte | Origem | SHA-256 do manifesto de fontes |
| --- | --- | --- |
| A | Commit `209ffbf470ef1f20225948c13fe4bb461d371c17` | `38f05f126b8874dd9fc3a878184188a28e2beeeed7693c22a201b87776c963e9` |
| B | Worktree baseado no mesmo commit, sem novo commit | `d3063d42a7aaa7383eda9e46d8765984c03ae9f99a6721df6a12fc809e9f7d23` |

Runtime efetivo de ambas: Python 3.12.3, Django 5.2.20, Celery 5.6.3,
Channels 4.3.2, Daphne 4.2.3 e DRF 3.18.2. Resumos locais privados em
`/tmp/gpp-fec03-final-Zw9tIMvx/pytest/compatibilidade-atual0/resumos.json`;
diretórios temporários não são artefatos distribuídos ou backup permanente.
A contém 509 fontes permitidas; B, 515. Conferência dos hashes de B contra
os mesmos arquivos do worktree após o congelamento: nenhuma divergência.

O [teste atual](../../apps/accounts/tests/test_compatibilidade_atual.py) usa
os mesmos mecanismos de artefato/runner do teste histórico; não cria um novo
transporte HTTP, proxy de produção ou autorizador.

| Cenário | Asserções exigidas |
| --- | --- |
| IAM A / domínios A; A/B; B/A; B/B | Carga, Publicações e Ações: `200` com cookie próprio, `401` sem sessão ou com cookie do Portal. IAM/Portal autenticado seguem acessíveis. |
| Revogação com WebSocket aberto, em cada combinação | Retirada do vínculo do gestor de teste produz HTTP `403 permission_denied` e fechamento `4403` de Publicações, sem impedir Carga ou alterar a publicação pública. |
| Publicação preenchida | Vigente, histórico, detalhe e séries retornam `200` e DTO completo igual à projeção canônica da massa sintética; mapa/séries/ranking e allowlist preservados, sem autoria sigilosa/campo interno ou `Set-Cookie`. `ETag` com consulta condicional produz `304`. |
| Retorno B → A de IAM, Carga, Publicações e Ações, um por vez | Substituição do processo na mesma porta; PIDs dos demais permanecem. HTTP e handshake WebSocket voltam após o retorno, sem nova autenticação. |
| Janela sem IAM | Três domínios respondem `503 servico_iam_indisponivel`, sem apagar cookie; WebSockets abertos de Carga/Publicações fecham `4413`; DTO/ETag público permanecem iguais. |
| Janela sem domínio | Proxy retorna `502` somente para o domínio parado; demais continuam com `200`. A vitrine é preservada quando seu serviço Publicações continua no ar; não se promete vitrine disponível quando esse próprio processo é parado. |
| Carga/Publicações: A → B e B → A | Publicador real `apply_async`, Redis e worker da outra fonte recebem a mensagem com nome/argumentos/fila corretos, sem cookie no envelope. Recepção identifica também o SHA das fontes, não somente o commit/base. |
| Guardas do snapshot | Diferencia origem/identidade, não copia configuração privada/removida e recusa fonte não regular ou alterada. |

## 3. Isolamento e limitações

Banco exclusivo: `test_gpp_plataform`, com guardas de destino e trava da suíte.
Quatro APIs ASGI em loopback, Nginx/TLS e Redis em portas descartáveis;
credenciais IAM sintéticas, caches locais e e-mail dummy. Leitura do `.env`
operacional suprimida somente nos filhos de ensaio. Processos/contêineres
próprios são encerrados pelos context managers, sem tocar a demonstração.
TLS cobre cliente → proxy; canais internos continuam HTTP loopback no mesmo
host. Não é aprovação de comunicação sem TLS entre hosts distintos.

Fonte pública é massa sintética do teste de contrato, já marcada publicada
no banco exclusivo; não coleta API externa, executa workflow editorial real
ou prova renderização do frontend. A projeção completa é comparada com o
contrato implementado, não com cada publicação institucional histórica.

Nas mensagens, somente `run` é interceptado antes do domínio. Essa fronteira
comprova transporte/registro/assinatura entre fontes, não execução de coleta,
POST PRODEST, autorização em voo, persistência de efeito, idempotência,
interrupção de worker durante efeito externo ou recuperação de tarefa real.
Os ensaios próprios desses riscos permanecem evidências separadas. Não há
novo protocolo IAM v2, payload Celery ou compatibilidade DDL demonstrados.

B não é release/commit publicado. A é elegível **para este retorno de código
em teste**, com schema atual e runtime corrigido, não recomendação de instalar
seu requirements antigo. Qualificar a candidata versionada e seu artefato de
implantação é requisito antes de ativação. FEC-03 não fecha os gates de
observabilidade/operação/dados nem autoriza mudança do proxy, flags, segredos,
supervisão, migrações, branches, tags ou ambiente em uso.

## 4. Reprodução

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no \
  apps/accounts/tests/test_compatibilidade_atual.py \
  apps/accounts/tests/test_compatibilidade_artefatos.py
```

O caminho `/tmp` identifica o runtime local desta rodada; em outro executor,
preparar ambiente equivalente a partir dos requisitos corrigidos. Não usar
isso como launcher de operação ou instrução para alterar a demonstração.
Contagens/resultados datados são registrados somente após a execução final;
inventário coletável não equivale a aprovação.

## 5. Resultados de 16/12/2026

- Primeira regressão: **41 aprovados em 312,01 s**, incluindo 17 cenários
  atuais e os 24 do ensaio histórico. O primeiro controle isolado B/B também
  passou, mas não é somado à regressão.
- Depois de reforçar `_publico` para comparar o DTO inteiro com a projeção
  canônica, e não apenas status/ausência de segredos/ETag, execução final dos
  **17 atuais: todos aprovados em 238,04 s**, zero erros/falhas/skips.
  As fontes da execução final são as identificadas na seção 2. Os 24
  históricos não foram alterados por esse reforço; não somar as execuções
  nem chamar os 41 anteriores de medição posterior à mudança da asserção.
- Os 17 são cinco guardas de artefato, quatro combinações HTTP/WS, quatro
  retornos individuais e quatro casos de mensagens Carga/Publicações.
- Pylint dos quatro arquivos Python **10/10**; Flake8 e `git diff --check`
  aprovados. Gitleaks 8.24.3 verificou seu conteúdo integral, incluindo o
  arquivo ainda não rastreado, sem achados. Não é nova varredura histórica
  universal ou prova de CI remoto.
- `check`, `makemigrations --check --dry-run`, `migrate --check` e schema
  aprovados em conexão somente leitura ao banco de testes. OpenAPI: zero
  erros/nove avisos conhecidos de enums.
- Demo histórica: worktree limpo e não alterado. Sem teste ou migração no
  banco operacional/histórico, frontend, ajuste de segredo, `.env`, runtime,
  proxy em uso, commit, push ou ativação. Trabalho anterior preservado.

Reprodução final, com diretório privado de temporários separado:

```bash
/tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  -q -o addopts='' --reuse-db --tb=line --no-cov --show-capture=no --maxfail=3 \
  --basetemp=/tmp/gpp-fec03-final-Zw9tIMvx/pytest \
  --junitxml=/tmp/gpp-fec02-20261216-oUGGkS/compatibilidade-atual-final.xml \
  apps/accounts/tests/test_compatibilidade_atual.py
```

Para nova execução, criar outro diretório temporário próprio: pytest limpa
seu `--basetemp`. Não apontar essa opção para workspace ou diretório de dados.
Logs locais da regressão e da final em
`/tmp/gpp-fec02-20261216-oUGGkS/compatibilidade-atual.log` e
`compatibilidade-atual-final.log`. A cobertura global anterior a estes
incrementos não foi medida novamente. Próximo bloco do isolamento: mínimo
de observabilidade FEC-04 e procedimentos FEC-05, sem implementar o Monitor
completo nem antecipar dados/ativação FEC-06. A consolidação da candidata
versionada/implantável continua condição antes de uso operacional.

**Incremento posterior FEC-04/05:** a inspeção do launcher acrescenta fontes e
altera esse script depois da captura destes hashes. As provas A/B acima são
datadas; não atribuir os 17 casos ou SHA da candidata desta página ao estado
posterior inteiro, nem declarar novo congelamento/release por consequência.
