# FEC-02 — revalidação após o checkpoint de 14/12

**Rodada:** 16/12/2026. Retomada na branch
`feat/backend-isolamento-aplicacoes`, a partir de `209ffbf`. O checkpoint
`checkpoint/isolamento-2026-12-14` e a demonstração histórica `v0.2.0` são
preservados. Não há cutover, publicação Git ou alteração do frontend.

Complementa o [plano finito de encerramento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md#lista-finita-de-encerramento--03122026-atualizada-em-1412).
Os resultados abaixo são locais; não substituem CI remoto, tratamento de
exposições históricas, aceite operacional ou os demais gates FEC.

## 1. Ponto de retomada e correções

Os incrementos 28/29 já implementaram inspeção e pesquisa do journal, incluindo
aplicação obrigatória, data/hora local, atividade/tipo e texto literal.
O writer permanece desativado. O próximo bloco registrado era FEC-02,
conciliando as [lacunas reais de FEC-01](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md#3-lacunas-reais-e-critérios-antes-de-fechar-fec-01).

Foram tratados nesta rodada:

- Seis avisos Flake8 F405 nos settings `development`, `publicacoes_piloto`
  e `plataforma_separada_piloto`: imports explícitos dos mesmos objetos que
  já vinham de `import *`. Sem alteração de flags, valores, rotas ou filas.
- Teste HTTP legado de Carga ainda esperava `correlacao=None`, embora o
  incremento 26 tenha estabelecido correlação segura por requisição.
  Preservado o comportamento de produção. A regressão agora confere a mesma
  correlação no autorizador e no domínio, UUID v4 quando ausente/inválida,
  preservação de cabeçalho válido e ausência de consulta ao IAM local.
- Requisito Django elevado de `5.2.19` para `5.2.20`, com regressão da versão
  mínima. A auditoria inicial apontou sete CVEs, todos corrigidos nesse patch:
  `CVE-2026-115868`, `CVE-2026-119642`, `CVE-2026-124827`,
  `CVE-2026-125673`, `CVE-2026-127929`, `CVE-2026-132092` e
  `CVE-2026-132809`. Ver as
  [notas oficiais](https://docs.djangoproject.com/en/5.2/releases/5.2.20/).
  Isso não afirma que todos os vetores eram exploráveis nesta aplicação.

O Django corrigido foi instalado apenas em candidata descartável em `/tmp`.
Não se atualizou a `.venv` operacional/da demonstração nem se reiniciou serviço.
Uma futura implantação do patch deve considerar a orientação oficial de
invalidar caches potencialmente afetados; nenhum cache compartilhado foi
limpo por consequência desta validação.

## 2. Alcance das execuções

Destino exclusivo da suíte: `test_gpp_plataform`, definido pelo settings de
testes e protegido pela trava de `conftest.py`. As sessões foram serializadas.
Banco operacional e banco histórico da demonstração não receberam migrações,
restauração ou testes de escrita. Integrações de negócio externas foram
substituídas pelos adaptadores de ensaio existentes.

A rodada inicial com a `.venv` anterior reproduziu a expectativa obsoleta de
correlação. Foi interrompida graciosamente para concentrar a reexecução na
candidata corrigida: **2.284 aprovados, uma falha, um skip, interrupção em
405,08 s**. A cobertura parcial de 66,55% **não é cobertura global nem aceite**.
Essa execução não é somada à candidata, que usa arquivo de cobertura próprio.

Comando da reexecução integral, com o Python da candidata e as opções padrão
de `pytest.ini` (sem desabilitar cobertura ou testes):

```bash
COVERAGE_FILE=/tmp/gpp-fec02-20261216-oUGGkS/.coverage-candidata \
  /tmp/gpp-fec02-20261216-oUGGkS/candidata/bin/python -m pytest \
  --cov-fail-under=80 \
  --junitxml=/tmp/gpp-fec02-20261216-oUGGkS/candidata-pytest.xml
```

Saída capturada localmente em `candidata-pytest.log` no mesmo diretório privado.
O destino de cobertura é novo: não foram combinados arquivos de rodadas antigas.

As ferramentas ausentes foram instaladas em outro ambiente descartável;
nenhum requisito de desenvolvimento foi acrescentado ao runtime apenas para
executar scanners. Os 79 requisitos explícitos de ambos os arquivos foram
conferidos contra as versões instaladas na candidata, sem divergência.

| Verificação | Resultado desta rodada |
| --- | --- |
| Suíte integral da candidata, cobertura mínima de 80% | **3.406 aprovados, dois skips opt-in, 20 avisos, 90,45% de cobertura em 1.150,04 s (19 min 10 s)**. JUnit: 3.408 casos, zero falhas e zero erros. |
| `pip check` | Aprovado no ambiente original e na candidata. |
| `pip-audit` da candidata | 101 distribuições, zero vulnerabilidades conhecidas, zero omissões; consulta PyPI, sem ignorar IDs. |
| Flake8 `apps common config/settings` | Aprovado após corrigir os seis F405. |
| Pylint `apps common --jobs=2 --fail-under=7.5` | 9,98/10 na candidata; avisos remanescentes preservados, sem desabilitar regras. |
| Radon `cc apps -nc -s` | Relatório gerado; o workflow não estabelece limiar de reprovação. Não equivale a ausência de complexidade. |
| ShellCheck | 14 scripts aprovados, versão 0.9.0. |
| `check`, `makemigrations --check --dry-run`, `migrate --check` | Aprovados com destino `test_gpp_plataform` e `transaction_read_only=on` conferidos por SQL; nenhum novo modelo/migração. |
| OpenAPI `spectacular --validate` | Zero erros e nove avisos conhecidos de nomes de enums; não houve alteração de DTO ou rota. |

Pylint foi executado com `DJANGO_SETTINGS_MODULE=config.settings.test`, como
o job de CI já define. Sem o contexto explícito, o plugin local tentou
configurar Django novamente e terminou com `Settings already configured`;
não se usou esse erro como diagnóstico de domínio. Cache da ferramenta
redirecionado a `/tmp`, sem alterar a configuração da aplicação.

Os 20 avisos da suíte são `DeprecationWarning` do Python 3.12 sobre `fork`
em processo com threads; não foram suprimidos nem convertidos em aceite
institucional. Os dois skips são exclusivamente:

- `test_backup_restaura_e_reverte_migracao_em_banco_descartavel`: exige opt-in
  para criar banco, mantendo essa trilha no gate final de dados.
- `test_proxy_alternativo_58445_sem_corte`: exige opt-in para usar o proxy
  alternativo em porta fixa. Os demais ensaios TLS/proxy descartáveis da
  suíte foram executados; não houve alteração do proxy em uso.

Essa global inclui as três regressões de correlação corrigidas, as negativas
das 81 operações inventariadas, journal/consulta/pesquisa, domínio/auditoria,
API pública, revogação, processos HTTP/ASGI/WebSocket, Redis/workers/Beat e
compatibilidade das revisões dos runners existentes. Não somar às rodadas
parciais anteriores nem converter esses ensaios em seleção de artefato para
rollback operacional, aceite da lotação/PRODEST ou implantação institucional.

`git diff --check`, links locais dos documentos afetados e Flake8 foram
reconferidos ao final. Nenhum arquivo de configuração local/credencial entrou
no diff. Alterações da rodada continuam sem commit/push.

## 3. Segredos: incremento, árvore e histórico são provas distintas

Gitleaks **8.24.3**, mesma referência da validação da v0.2.0, obtido do projeto
oficial e conferido contra seu checksum publicado. Redação integral ativada;
configuração e exceções preexistentes preservadas, sem ampliar allowlists.

- `git v0.2.0..HEAD`: zero achados nos commits posteriores à release.
- Diff não commitado desta rodada: zero achados na conferência inicial.
- Árvore rastreada de `209ffbf`, extraída via `git archive`: três marcadores
  nos dois módulos legados de teste já classificados como sintéticos. As
  exceções históricas por fingerprint/commit não ocultam automaticamente a
  mesma string na inspeção de diretório.
- Histórico de todas as referências locais: **1.660 ocorrências em diffs**,
  não 1.660 credenciais distintas/ativas: 1.594 em `logs/security.log.1`,
  62 em `pytest_output.txt`, uma em `keys/private.pem` e três nos módulos
  sintéticos legados. Os três primeiros arquivos não estão rastreados no
  HEAD atual; suas versões anteriores continuam no histórico.
- Calibração com marcador novo gerado somente em memória: um achado,
  confirmando que as regras padrão continuam funcionando.

As exclusões amplas preexistentes de docs/testes permanecem uma limitação
explícita: zero no incremento não é certificação irrestrita do repositório.
Não se imprimiram valores dos achados. Nenhuma chave/token foi rotacionada,
credencial provisionada, arquivo histórico removido ou commit reescrito.
Relatórios redigidos ficaram no diretório temporário privado da rodada.

## 4. Estado do gate e continuidade

O recorte de suíte/cobertura, checks, lint e auditoria de dependências local
foi concluído. **FEC-02 continua parcial**: CI/CodeQL/Trivy remotos não foram
executados para estas alterações e as exposições históricas continuam
exigindo tratamento/aceite próprio. Não há aprovação institucional de
segurança por resultado local de `pip-audit`.

Incremento planejado ao concluir esta rodada: negativas anteriores ao handler DRF, preservando o mesmo
contrato de correlação/journal opt-in e as fronteiras Carga/Publicações/Ações,
Portal autenticado e API pública. Não criar automaticamente tela/API de consulta
do journal, ativar o writer ou inventar identidade a partir do cookie/corpo.
Conciliar depois os escritores privilegiados suportados e a falha contínua
descritos na matriz FEC-01; só então qualificar os artefatos de FEC-03.
Observabilidade mínima/operação
seguem FEC-04/05; Monitor completo, evolução funcional de lotação, bancos e
ativação não foram antecipados por esta rodada.

**Atualização posterior em 16/12:** esse recorte pré-DRF foi implementado no
[incremento 30](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#trigésimo-incremento--negativas-django-antes-do-drf-16122026),
com 920 testes proporcionais. A medição global/cobertura desta página não
inclui aquela alteração posterior; não a declarar revalidada por soma.

O incremento 31 posterior acrescenta inventário de comandos/Admin, ensaios
de interrupção real de E-Flow e testes de manutenção municipal, sem mudança
funcional. Sua regressão proporcional também não atualiza a cobertura global
registrada acima. Ver a
[matriz de manutenção/queda](BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md#5-escritores-de-manutenção-suportados--incremento-31-16122026).

O [ensaio FEC-03 posterior](BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md)
acrescenta a matriz atual HTTP/WS/pública e retorno individual. Seus 41
aprovados iniciais e os 17 atuais revalidados com DTO completo são execuções
proporcionais sobrepostas, não atualização desta cobertura global.

O primeiro [incremento FEC-04/05](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md)
posterior modifica o launcher e acrescenta inspeção/testes. Sua regressão de
526 aprovações proporcionais também não é nova medição global/cobertura do
estado completo do worktree.
