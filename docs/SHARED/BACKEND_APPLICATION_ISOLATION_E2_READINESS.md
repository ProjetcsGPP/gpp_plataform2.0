# E2 — Vivacidade, prontidão e dependências

**Revisão:** 2026-12-01. **Estado:** primeiro incremento implementado nos
perfis piloto e no monólito; não autoriza trocar o proxy ou ativar os perfis.

## Contrato HTTP local

| Rota | Significado | Resposta |
| --- | --- | --- |
| `GET /api/health/` | Vivacidade do processo HTTP; não consulta banco, IAM ou fonte externa. | `200`, `status: "ok"` e `service` existente. |
| `GET /api/ready/` | Prontidão local: executa `SELECT 1` no banco configurado para o processo. | `200`, `status: "pronto"`, ou `503`, `status: "indisponivel"`; sempre inclui `service`. |

Ambas as respostas usam `Cache-Control: no-store` e dispensam sessão. A nova
rota aceita apenas GET/HEAD, não publica exceção ou detalhes de conexão e
registra falha com identificador do serviço e da dependência, sem `conninfo`.
Os perfis piloto retornam `service` igual a `plataforma`, `carga_org_lot` ou
`pub_institucional`; o monólito mantém `gpp_plataform2`. No proxy TLS
**alternativo** de três processos, `/api/ready/` chega ao IAM/plataforma,
`/api/carga-org-lot/ready/` chega à Carga e
`/api/pub-institucional/ready/` chega a Publicações. O proxy em uso não foi
alterado.

O IAM **não** é critério da prontidão global de Carga ou Publicações: em
Publicações, isso retiraria a API pública do ar quando apenas a autorização
administrativa estivesse indisponível. Prontidão não é autorização e não
deve ser consultada antes de cada ação. O cliente de domínio continua a
consultar a decisão IAM da operação protegida, com timeout de conexão/leitura
de 1/2 segundos, sem retry automático e com falha fechada. `401` e `403`
dependem de decisão confirmada; falha de IAM retorna `503
servico_iam_indisponivel`, preservando sessão e contexto. Se o processo de
destino estiver parado, o proxy pode retornar `502` sem JSON. A API pública
de Publicações não chama o IAM. O contrato detalhado para a interface está em
[FRONTEND_IAM_INDISPONIBILIDADE.md](./FRONTEND_IAM_INDISPONIBILIDADE.md).

## Dependências ainda não cobertas pelo sinal de prontidão

**Diretriz de 01/12/2026:** a instrumentação transversal deve ser projetada
com o futuro Monitor, incluindo vida/saúde dos serviços, métodos de negócio,
autenticação e autorização. Ver [requisitos e definições pendentes](BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md).
Não alterar estes probes nem implantar emissores provisórios em todos os
métodos antes do contrato. Métricas/alertas e seu mínimo para ativação seguem
pendentes; esse alinhamento não interrompe os demais trabalhos de isolamento.

- Broker/filas: uma indisponibilidade pode impedir tarefas novas sem impedir
  leituras HTTP; necessita métrica e alerta próprios, não derrubar todas as
  rotas pelo mesmo sinal.
- IAM: observar disponibilidade e latência por serviço consumidor, sem usar
  o ping como substituto da decisão de autorização.
- E-Docs, PRODEST, E-Flow e demais fontes: o status pertence à operação e à
  auditoria correspondente; não realizar chamadas externas em probes HTTP.
- Prazo máximo de conexão do banco para o probe e exposição individual pelo
  proxy: ainda precisam de limite e ensaio operacional antes do cutover.

## Evidência e próximos gates

Em 30/11/2026, o ensaio TLS opt-in de quatro processos iniciou Carga,
Publicações e Ações antes do IAM. Os três responderam `503
servico_iam_indisponivel` em rotas protegidas; após iniciar o IAM, essas
mesmas rotas passaram a `200` sem reiniciar consumidores. Com nova parada
do IAM, retornaram a `503`. A API pública de Publicações permaneceu
acessível. Os três `/api/ready/` de domínio continuaram `200` durante a
ausência do IAM, conforme seu contrato de prontidão **local**. O ensaio
não comprova ordenação por supervisor nem prontidão administrativa.

Em 01/12/2026, o ensaio de WebSocket já estabelecido foi concluído para
Carga e Publicações pelo proxy TLS descartável, usando `test_gpp_plataform`.
Ambas as conexões foram aceitas com o IAM ativo; após parar somente o IAM,
o ciclo ocioso as fechou com `4413`, mantendo a API pública acessível.
O runner usou 30 segundos (menor intervalo operacional permitido), sem
alterar a configuração dos serviços em uso. A execução dos testes dos dois
consumidores mais o ensaio TLS terminou com **31 testes aprovados**.

O ensaio revelou que Daphne/Autobahn rejeita `1013` ao enviar o fechamento;
os testes que simulavam `close` não detectavam essa limitação. Os dois
consumidores e os contratos passaram a usar `4413` para indisponibilidade
temporária. `4401`, `4403` e o HTTP `503` conservam seus significados. O
cliente de teste também responde aos pings para não confundir timeout de
transporte com encerramento por autorização. A evidência cobre conexão
ociosa e indisponibilidade; entrega de eventos e revogação continuam com
testes próprios, sem comprovação operacional nesta rodada.

Em 27/11/2026, 57 testes de saúde, prontidão e autorização IAM de Carga e
Publicações passaram em `test_gpp_plataform`. Além deles, dois ensaios do
proxy TLS temporário passaram: falha fechada com IAM parado, preservando a
API pública e a prontidão de Publicações, e reinício individual com `502`
apenas para a aplicação parada. Os testes de prontidão cobrem
os cinco URLConfs, banco disponível e indisponível, ausência de resolução do
cadastro IAM, cookie inválido, GET/HEAD, resposta sem detalhe sensível e
rejeição de POST. `manage.py check` passou no monólito e nos perfis piloto
de Carga, Publicações e plataforma separada. Pylint dos arquivos
novos/alterados passou com 10/10. Ainda faltam queda real do banco,
prontidão na topologia operacional futura e métricas/alertas de dependências.
Os ensaios anteriores não são reclassificados como evidência nova.

## Saída segura dos testes

O `pytest.ini` agora usa traceback de uma linha por padrão: um traceback
completo do driver PostgreSQL pode imprimir a senha embutida no `conninfo`.
Um ensaio de falha de conexão com senha **sintética** confirmou que o valor
não aparece na saída. A alteração não apaga a saída histórica já produzida
nem substitui política de segredos. Por decisão do responsável, não haverá
troca da senha do banco nesta etapa.
