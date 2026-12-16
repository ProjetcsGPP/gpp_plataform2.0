# Journal local independente por aplicação

**Decisão:** 14/12/2026, PUB-011/PUB-022, incremento 27 de FEC-01.
Escolhido **JSON UTF-8**, um evento por arquivo, em `common`. Implementação
opt-in; **nenhuma aplicação foi ativada**. Não substitui a auditoria de domínio,
o logger existente, backup institucional ou o futuro Monitor.

Ampliação de 16/12: o mesmo emissor atende negativas explícitas dos middlewares
de sessão/autorização e do hook CSRF Django, sem mudar o JSON versão 1 ou ativar
o writer. Ver [fronteiras e limites](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md#ampliação-pré-drf--incremento-30-16122026).

## 1. Revisão do existente e responsabilidade

- `common.services.rastreabilidade_acesso` já projeta negativas DRF sem corpo,
  sessão ou consultas de enriquecimento. O handler comum é o ponto de adesão.
- `LOGGING` usa logs diagnósticos rotativos; não confirma persistência de cada
  evento nem constitui journal independente consultável.
- Os eventos transacionais próprios de IAM, Carga e Publicações continuam nos
  domínios. Não copiar snapshots dessas tabelas para arquivos automaticamente.
- As bases `AuditableModel`/`ModeloAuditavel`, serializers e mixins de common
  já mantêm autoria/timestamps de entidades e foram preservados. Dependem de
  persistência ORM; não resolvem evidência independente durante falha do banco.
- Já há uso local de `O_NOFOLLOW`, arquivos privados e `fsync` nos mecanismos
  de segredos/locks. Não havia gravador genérico de journal.

`common` é biblioteca, não novo serviço. O contrato imutável `EventoJornal`,
a fachada de gravação e o adaptador `GravadorArquivosJson` têm responsabilidades
separadas, por composição. Não se cria hierarquia especulativa de backends,
modelo compartilhado ou relação entre schemas. `core` não recebe regra nova.
Nenhum domínio é importado pelo gravador; a aplicação e os metadados vêm do
código chamador, nunca são descobertos por ORM.

## 2. Formato e contrato

TXT exigiria convenções próprias para tipagem, escapes e evolução. JSON mantém
versão explícita e permite conferência posterior sem analisar mensagens livres.
Um arquivo por evento evita tratar uma linha parcialmente gravada de JSONL
como registro completo e permite publicação atômica sem substituir anteriores.
É adequado ao volume local atual; não é recomendação de filesystem para escala
ilimitada.

```json
{
  "versao": 1,
  "id": "00000000-0000-4000-8000-000000000001",
  "aplicacao": "PUB_INSTITUCIONAL",
  "evento": "API_TENTATIVA_REJEITADA",
  "correlacao": "correlacao-sintetica",
  "ocorrido_em": "2026-12-14T12:00:00+00:00",
  "dados": {
    "status": 403,
    "resultado": "ACESSO_NEGADO",
    "acao": "partial_update",
    "usuario_id": "indisponivel",
    "objeto_id": "indisponivel"
  }
}
```

Exemplo sintético. Ator e objeto seguem a
[fronteira de confiança HTTP](BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md).
Allowlist plana de `dados`: `resultado`, `acao`, `recurso`, `objeto_id`,
`usuario_id`, `visao`, `metodo`, `permissao`, `status`. Códigos têm limite ASCII;
IDs são inteiros positivos de até 64 bits, UUID de objeto ou `indisponivel`.
Sem texto livre, nome, caminho, query, payload, cookie, token ou causa bruta.
O contrato rejeita campos novos até revisão explícita; não é detector semântico
de um segredo indevidamente fornecido como código válido.

`EventoJornal` copia/congela os dados, gera UUID e timestamp UTC. Limite de
4 KiB por evento. Recibos são `DESABILITADO`, `GRAVADO` ou `FALHA`; este último
inclui motivo técnico fechado e ID quando conhecido. Não há recibo de sucesso
por simplesmente aceitar uma mensagem em memória.

## 3. Interfaces síncrona e assíncrona

```python
from common.services.jornal_local import registrar_evento, registrar_evento_assincrono

recibo = registrar_evento(evento)  # DRF/serviço síncrono
recibo = await registrar_evento_assincrono(evento)  # consumidor async
```

Ambas usam o mesmo adaptador. A interface async executa I/O em até dois threads,
com no máximo oito submissões pendentes por processo; excedentes recebem
`FALHA/FILA_LOCAL_CHEIA`, sem fila ilimitada. Não bloqueia o event loop com
filesystem. O executor é criado somente no primeiro uso async habilitado e é
reinicializado no filho após fork; não se cria pool por request.

**O chamador deve aguardar o recibo.** Não usar `create_task` solto ou Celery
como confirmação de auditoria: queda do processo/broker pode perder uma
mensagem ainda não persistida. Neste recorte, Celery/Redis, IAM e PostgreSQL
não são dependências da gravação.

Cancelar antes do início pode impedir a execução; após iniciada, a escrita
pode terminar mesmo que o await tenha sido cancelado. A vaga é liberada pela
conclusão/cancelamento do Future subjacente, não pelo cancelamento prematuro
do await. Sem recibo, não inferir ausência de arquivo nem reenviar cegamente.
Shutdown normal do executor aguarda trabalho; SIGKILL/queda do host não.

O handler DRF atual é síncrono e usa `registrar_evento`: pode esperar o disco,
pois sua resposta não deve anunciar evidência confirmada antes do `fsync`.
Não se converte o stack HTTP nem se usa `asyncio.run` por request. Async não
elimina a necessidade de aguardar a confirmação quando durabilidade importa.

## 4. Configuração por aplicação — desativada nesta entrega

`config.settings.base.GPP_JORNAL_LOCAL_APLICACOES = {}`. Adesão é explícita no
settings de cada perfil, sem fallback para app/ambiente diferente. Exemplo
**não aplicado**, sem credencial:

```python
GPP_JORNAL_LOCAL_APLICACOES = {
    "PUB_INSTITUCIONAL": {
        "habilitado": True,
        "diretorio": "/caminho/privado/jornal",
        "limite_registros": 10000,
        "limite_bytes": 52428800,
        "espera_trava": 0.2,
    },
}
```

Destino efetivo: `<diretorio>/PUB_INSTITUCIONAL/<uuid>.json`. Carga, Ações,
Portal/IAM e aplicações futuras podem aderir separadamente; não há necessidade
de instalar um serviço em cada projeto. A API pública de Publicações não
adquire dependência de IAM/sessão por isso e não passa a publicar o journal.

Na ativação autorizada, provisionar previamente diretório da aplicação com
modo `0700`, proprietário igual ao usuário do serviço; arquivos/lock `0600`.
O runtime não provisiona nem corrige permissões de diretórios. Todos os
componentes do caminho são abertos sem seguir symlink. Usar raiz controlada,
filesystem Linux/WSL local; não usar pasta pública, upload ou compartilhamento
Windows/NFS como se tivesse as mesmas garantias. Perfil desativado não abre
arquivos nem inicia executor. `var/jornal/` é ignorado pelo Git; outro destino
precisa ser protegido/ignorado pelo operador.

Limites padrão: 10.000 registros e 50 MiB de **conteúdo lógico** por aplicação;
não são reserva de espaço físico/inodes. Máximos aceitos: 100.000 e 1 GiB.
Tempo de espera por lock entre 0 e 1 segundo, padrão 0,2; isso **não** limita
o tempo de uma syscall de disco travada. Sem configuração válida, falha segura
e código fechado, sem imprimir caminho ou configuração.

## 5. Concorrência, persistência e falhas

1. Abrir diretório privado e lock regular, proprietário correto e sem hardlink.
2. Adquirir `flock` exclusivo com espera limitada, entre processos/threads.
3. Conferir cotas; pendentes e arquivos desconhecidos também contam. Arquivos
   de tipo/permissão/proprietário inesperados bloqueiam escrita, não são apagados.
4. Criar `.<uuid>.json.pendente` com `O_EXCL`, `O_NOFOLLOW`, modo `0600`.
5. Completar escritas parciais e sincronizar conteúdo com `fsync`.
6. Publicar via hardlink atômico sem sobrescrita; retirar nome temporário e
   sincronizar o diretório. Só então emitir `GRAVADO`.

O writer nunca atualiza/remove um JSON publicado. Repetir o mesmo ID não
sobrescreve nem constitui retry idempotente automático. O lock não é removido:
trocar seu inode quebraria a exclusão entre processos.

Queda antes da publicação pode deixar `.pendente` parcial. Queda entre link e
unlink pode deixar dois nomes para o mesmo inode; nova escrita bloqueia por
conteúdo inesperado até conferência. Falha no `fsync` final pode deixar JSON
completo e recibo `FALHA`: resultado indeterminado, não ausência de registro.
Preservar arquivos, IDs e recibos para reconciliação; não promover parcial,
limpar órfãos ou repetir automaticamente. Não há restauração automatizada.

Na negativa HTTP, falha do journal **não concede acesso**, muda `401/403/503`,
limpa sessão ou repete mutação. Emite `JORNAL_LOCAL_FALHA` no logger existente,
com app, ID e motivo fechado; sem exceção bruta/recursão. Se logger e disco
falharem, pode haver perda de evidência: limite explícito, nunca falso sucesso.
Outros consumidores devem tratar o recibo segundo seu contrato; registrar uma
negativa não significa gravar manutenção de domínio bem-sucedida.

O arquivo independe de rollback SQL. Isso não permite usá-lo como prova de
sucesso de negócio antes do commit. Nenhuma transação distribuída foi criada.

## 6. Operação e limites restantes

- Não há expurgo automático. Ao atingir cota, preservar anteriores, recusar
  novas gravações e sinalizar falha. Retenção institucional, arquivamento,
  capacidade e procedimento autorizado de liberação precisam de definição.
- Consulta/exportação técnica limitada por CLI foi acrescentada no incremento
  28, abaixo. API/tela de consulta, recuperação de pendentes e sinal/alerta
  operacional continuam pendentes. Não expor por static/media/servidor web.
- Não há assinatura, cadeia criptográfica ou proteção contra root/dono do
  arquivo; append-only é regra do writer, não WORM institucional. Usuários de
  sistema compartilhados não são fronteira forte entre aplicações.
- Cobre o recorte DRF e, desde o incremento 30, os gates Django explicitamente
  instrumentados. Não cobre proxy, todos os middlewares/ações locais, WS ou
  sinais de vida do futuro Monitor. Não reconstrói o passado.
- Ensaio em pasta descartável não prova disco/backup real, perda de energia,
  saturação contínua, políticas de retenção ou aceite de ativação.

Bases técnicas: [I/O em threads e cancelamento no Python](https://docs.python.org/3.12/library/asyncio-task.html),
[operações de arquivo/dir_fd](https://docs.python.org/3.12/library/os.html)
e [fsync de conteúdo e diretório](https://man7.org/linux/man-pages/man2/fsync.2.html).
FEC-01 continua parcial; observabilidade e dados/ativação permanecem em
FEC-04/FEC-06. Provas desta entrega no
[registro E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).

## 7. Inspeção local somente leitura — incremento 28, 14/12/2026

O comando `inspecionar_jornal_local` usa `common.services.consulta_jornal`, sem
ORM, IAM ou broker. Não executa checks/migrações de banco. Está disponível nos
perfis que já instalam `common`; não cria endpoint nem permissão HTTP nova.
A autorização técnica é a do usuário do sistema operacional e do settings,
com o mesmo proprietário/permissões privados usados pelo gravador.

Exemplos para uso **após configuração autorizada do destino**, não executados
no journal operacional nesta entrega:

```bash
.venv/bin/python manage.py inspecionar_jornal_local \
  --aplicacao PUB_INSTITUCIONAL --limite 100

.venv/bin/python manage.py inspecionar_jornal_local \
  --aplicacao PUB_INSTITUCIONAL --correlacao correlacao-sintetica --detalhar

.venv/bin/python manage.py inspecionar_jornal_local \
  --aplicacao PUB_INSTITUCIONAL \
  --evento-id 00000000-0000-4000-8000-000000000001 --detalhar
```

Sem `--detalhar`, retorna somente resumo JSON. Com a opção, inclui eventos
validados no mesmo JSON, como exportação técnica limitada para stdout. Quem
receber/redirecionar essa saída precisa preservar sua restrição de acesso;
IDs técnicos não são dados públicos. Não há arquivo de exportação criado
automaticamente, upload ou transporte externo.

Contrato do resultado:

- `versao`, `aplicacao` e `varredura_completa`;
- `requer_conferencia`: verdadeiro para pendentes, inválidos ou varredura
  interrompida pelo limite, não para o simples filtro sem correspondência;
- `contagem`: arquivos examinados, eventos válidos, correspondentes aos filtros,
  pendentes e inválidos;
- `motivos`: contagens por códigos fechados, sem nome de arquivo ou conteúdo
  bruto de um registro inválido;
- `registros_omitidos`: correspondentes encontrados, mas omitidos pelo limite
  de saída; não estima arquivos que ficaram fora da varredura;
- `registros`: só com `--detalhar` no comando, ordenados por instante do evento
  UTC e UUID, mais recentes primeiro. Não é competência de publicação.

Limite de saída entre 1 e 1.000, padrão 100. A varredura examina no máximo
`limite_registros` configurado; se houver mais, sinaliza explicitamente visão
parcial. A seleção dos mais recentes considera somente a varredura realizada.
Não é snapshot atômico: um writer pode publicar enquanto a inspeção ocorre;
repetir a consulta depois da gravação, sem confundir pendente com falha definitiva.

Pode ler app configurada com `habilitado=False`, desde que seu destino e limites
continuem definidos. Isso não ativa o escritor. App ausente retorna erro fechado
`NAO_CONFIGURADO`; não procura automaticamente outros destinos. Não segue links,
cria lock, muda permissões, remove arquivos ou promove pendentes. Leituras podem
atualizar atime do filesystem; conteúdo, mtime, inode e permissões são preservados.

Só lê arquivos regulares privados de até 4 KiB, com nome UUID canônico. Valida
UTF-8, versão, identidade app/arquivo, data com timezone, campos e valores do
mesmo `EventoJornal`. Campos extras/duplicados, outra aplicação/ID, versões
incompatíveis, encoding inválido e JSON parcial são resumidos sem exportar o
conteúdo. Pendentes/nomes desconhecidos não são abertos; hardlinks, symlinks,
FIFOs e arquivos com permissão inadequada não são tratados como eventos válidos.
O limite e o parser restrito seguem a cautela sobre dados não confiáveis da
[documentação JSON do Python](https://docs.python.org/3.12/library/json.html).

O comando emite `JORNAL_LOCAL_CONSULTA` no logger técnico existente, com app,
UID do processo no SO, opção de detalhe e contagens. Não registra filtros,
eventos ou suposto ator IAM. Isso não é nova auditoria durável do acesso ao
journal; falha do logger não gera recursão ou impede a inspeção. Falhas do
comando usam `JORNAL_LOCAL_CONSULTA_FALHOU motivo=<codigo>`, sem causa bruta.

Validação estrutural de um JSON **não** comprova `fsync` anterior, assinatura,
ausência de adulteração privilegiada ou completude histórica. Operação,
retenção/arquivamento, recuperação de pendentes e ativação continuam abertas.

## 8. Pesquisa por data, hora, atividade e texto — incremento 29, 14/12/2026

A aplicação continua obrigatória, uma por consulta. Os filtros são opcionais,
combinados por **AND**, inclusive com correlação e ID individual. São aplicados
somente após validar o evento; pendentes e arquivos inválidos não são fonte de
pesquisa nem têm seu conteúdo exportado.

| Opção CLI / campo de `FiltrosPesquisaJornal` | Semântica |
| --- | --- |
| `--data-inicial` / `data_inicial` | Data local inclusiva, `AAAA-MM-DD`. |
| `--data-final` / `data_final` | Data local inclusiva, `AAAA-MM-DD`. |
| `--hora-inicial` / `hora_inicial` | Hora local inclusiva, `HH:MM` ou `HH:MM:SS`, repetida a cada dia. |
| `--hora-final` / `hora_final` | Mesmo formato; inclui todo o último minuto ou segundo informado. |
| `--atividade` / `atividade` | Código exato, sensível a maiúsculas/minúsculas, de `dados.acao`. |
| `--tipo-evento` / `tipo_evento` | Código exato, sensível a maiúsculas/minúsculas, de `evento`. |
| `--texto` / `texto` | Contém texto literal no JSON canônico validado, sem distinguir maiúsculas/minúsculas. |

Datas e horas podem ser usadas separadamente, com somente início ou fim, ou
combinadas. De 01 a 14 de dezembro, entre 08:00 e 18:00, significa **essa janela
de horas em cada dia**, não um intervalo contínuo entre duas datas/horas.
Intervalos invertidos são recusados; 22:00–02:00 exige duas consultas. Não se
aceitam datas compactas, horas com offset ou frações de segundo como filtros.

O fuso de pesquisa é `America/Sao_Paulo`, usando as regras IANA para a data do
evento, inclusive mudanças históricas de horário de verão. Os timestamps UTC
persistidos não são regravados. A conversão usa
[zoneinfo](https://docs.python.org/3.12/library/zoneinfo.html) e
[datetime](https://docs.python.org/3.12/library/datetime.html), não offset fixo.
Ausência dos dados de fuso falha antes de iniciar a varredura.

Atividade e tipo aceitam códigos técnicos de até 100 caracteres ASCII
(`A-Z`, `a-z`, números, `_`, `.`, `:`, `-`), não descrições livres. Texto aceita
de 1 a 200 caracteres imprimíveis, remove espaços nas extremidades e usa
[casefold](https://docs.python.org/3.12/library/stdtypes.html#str.casefold).
A busca abrange chaves e valores da serialização JSON canônica, com chaves
ordenadas e sem espaços de formatação; não o arquivo bruto. `%`, `_` e símbolos
de regex são literais: não há SQL LIKE, expressão regular ou execução de texto.
Só é pesquisável o contexto técnico que o contrato do evento permite guardar,
não corpos de requisição, descrições de atividades ausentes ou segredos.

Exemplo técnico após configurar o destino por procedimento autorizado:

```bash
.venv/bin/python manage.py inspecionar_jornal_local \
  --aplicacao PUB_INSTITUCIONAL \
  --data-inicial 2026-12-01 --data-final 2026-12-14 \
  --hora-inicial 08:00 --hora-final 18:00 \
  --atividade partial_update --texto acesso_negado --detalhar
```

Uso compartilhado sem CLI:

```python
from common.services.consulta_jornal import inspecionar_jornal
from common.services.pesquisa_jornal import FiltrosPesquisaJornal

resultado = inspecionar_jornal(
    "PUB_INSTITUCIONAL",
    pesquisa=FiltrosPesquisaJornal(data_inicial="2026-12-01", texto="acesso_negado"),
)
```

O contrato de saída versão 1 não muda: `correspondentes` e
`registros_omitidos` consideram todos os filtros; `eventos_validos` conta todos
os eventos válidos examinados na aplicação. O limite de saída é aplicado após
filtrar. Permanecem os limites de varredura, indicação de visão parcial e
ausência de snapshot atômico da seção 7.

Filtros inválidos retornam `FILTRO_INVALIDO`; falta de dados IANA retorna
`FUSO_INDISPONIVEL`. Um extremo UTC dos anos suportados pelo Python cuja
conversão local ultrapasse esse intervalo retorna `DATA_FORA_INTERVALO`, sem
falso resultado completo. Termos não são repetidos na saída ou no log do
comando; eventos detalhados podem naturalmente conter o texto pesquisado.
Argumentos CLI podem aparecer no histórico do shell e na lista de processos:
não informar segredos como termos nem tratar essa interface como canal secreto.
Não se cria endpoint HTTP, autorização IAM, índice em banco ou ativação do
writer. Preservam-se as restrições de acesso/exportação da seção anterior.
