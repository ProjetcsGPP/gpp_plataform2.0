# Journal local independente por aplicação

**Decisão:** 14/12/2026, PUB-011/PUB-022, incremento 27 de FEC-01.
Escolhido **JSON UTF-8**, um evento por arquivo, em `common`. Implementação
opt-in; **nenhuma aplicação foi ativada**. Não substitui a auditoria de domínio,
o logger existente, backup institucional ou o futuro Monitor.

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
- Leitura técnica restrita dos JSONs é possível, mas API/tela de consulta,
  exportação, recuperação de pendentes e sinal/alerta operacional ainda não
  estão implementados. Não expor diretório por static/media/servidor web.
- Não há assinatura, cadeia criptográfica ou proteção contra root/dono do
  arquivo; append-only é regra do writer, não WORM institucional. Usuários de
  sistema compartilhados não são fronteira forte entre aplicações.
- Só cobre o recorte DRF já instrumentado, não middleware/proxy, todas as ações
  locais, WS ou sinais de vida do futuro Monitor. Não reconstrói o passado.
- Ensaio em pasta descartável não prova disco/backup real, perda de energia,
  saturação contínua, políticas de retenção ou aceite de ativação.

Bases técnicas: [I/O em threads e cancelamento no Python](https://docs.python.org/3.12/library/asyncio-task.html),
[operações de arquivo/dir_fd](https://docs.python.org/3.12/library/os.html)
e [fsync de conteúdo e diretório](https://man7.org/linux/man-pages/man2/fsync.2.html).
FEC-01 continua parcial; observabilidade e dados/ativação permanecem em
FEC-04/FEC-06. Provas desta entrega no
[registro E5](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md).
