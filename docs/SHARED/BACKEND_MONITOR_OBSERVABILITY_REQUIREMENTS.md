# Observabilidade do backend e futuro Monitor — requisitos

**Revisão:** 01/12/2026. **Estado:** orientação funcional registrada; arquitetura,
protocolo e mecanismo de instrumentação ainda pendentes. Não é contrato de API
aprovado nem implementação do projeto Monitor.

Referências: [execução do isolamento](BACKEND_APPLICATION_ISOLATION_EXECUTION.md),
[saúde e prontidão existentes](BACKEND_APPLICATION_ISOLATION_E2_READINESS.md) e
`PUB-022` da [matriz compartilhada](PUBLICACOES_INTEGRATION_MATRIX.md).

## Diretriz do responsável

- Monitor será um projeto separado, a ser construído posteriormente.
- Serviços precisam emitir sinais de vida e de saúde. Disponibilidade de um
  processo não equivale ao sucesso das operações ou à saúde das dependências.
- Todos os métodos de negócio devem ser contemplados pela monitoração, além
  dos logs e da auditoria existentes. Autenticação e autorização também entram
  nesse escopo, incluindo falhas e negativas.
- É necessária uma diretriz de execução compartilhada. Seu mecanismo precisa
  ser projetado considerando o que o Monitor receberá, armazenará e exibirá,
  para não disseminar uma solução provisória por todas as aplicações.
- O isolamento pode continuar. O alinhamento não autoriza construir o Monitor
  agora nem bloqueia testes de compatibilidade, fronteiras e execução independente.

## Três necessidades distintas

1. **Vida do serviço:** identificar processo/instância presente e detectar
   ausência de sinais. Frequência e tolerância ainda serão definidas.
2. **Saúde e dependências:** distinguir degradação local, IAM, banco,
   broker/filas e integrações, sem chamar fontes externas em probes existentes
   nem transformar saúde em autorização.
3. **Execução:** acompanhar operações de negócio, autenticação/autorização,
   tarefas e chamadas a dependências. É preciso reconhecer início, término,
   falha, interrupção e execução sem término observado; o vocabulário final
   e o modelo de eventos ainda não foram definidos.

Logs, auditoria e monitoração são responsabilidades complementares. Monitor
não substitui a evidência auditável de domínio, não determina permissões e
não decide se um POST externo aconteceu. Preservar as autoridades existentes.

## Questões a fechar antes de instrumentação transversal

| Tema | Definição necessária |
| --- | --- |
| Responsabilidades | O que os serviços emitem e o que o Monitor calcula, consulta e alerta. |
| Identificação e correlação | Serviço, instância, versão, operação, execução/tentativa e relação entre HTTP, IAM, WebSocket e Celery. |
| Cobertura | Inventariar métodos de negócio e pontos IAM; decidir onde envolver a execução sem perder métodos internos nem contar uma operação várias vezes por engano. |
| Ciclo de execução | Eventos/estados, duração, timeouts, encerramento por revogação e detecção de execução órfã. |
| Entrega | Transporte, limites, duplicatas, ordem, retentativa, retenção local e comportamento se o Monitor estiver indisponível. |
| Segurança | Identidade do emissor, proteção do canal, acesso ao Monitor, redação e minimização dos dados. Não enviar cookies, tokens ou payloads restritos. |
| Armazenamento e custo | Retenção, volume, cardinalidade, agregações e o que pode ser amostrado sem deixar métodos sem cobertura definida. |
| Operação | Indicadores, visualizações, alertas, destinatários, limiares e recuperação. |
| Compatibilidade | Versão do contrato, consumidores/emissores antigos e implantação gradual. |

Esses itens são perguntas de projeto, não campos de JSON ou decisões de
transporte já aprovados. Por exemplo, cobrir todos os métodos não significa
enviar cada argumento, retorno ou log integral ao Monitor.

## Organização proposta — sujeita à definição do contrato

Separar instrumentação local da entrega ao Monitor, por uma interface estável
com adaptador substituível. Se o mecanismo for efetivamente genérico, sua
implementação compartilhada deverá respeitar a fronteira de `common`; regras
e dados de cada aplicação permanecem nela. Não criar um gateway universal,
dependência circular ou import direto do projeto Monitor pelas apps.

Antes de escolher decorators, context managers, middleware, biblioteca ou
transporte, fechar o contrato mínimo. Instrumentação HTTP isoladamente não
prova cobertura de métodos internos ou tarefas. A diretriz deverá definir
também preservação de exceções/resultados e política para falha da telemetria,
sem mudar silenciosamente a transação ou a autorização do negócio.

## Sequência e limite de aceite

1. Usar Carga e Publicações como referências dos fluxos maduros e inventariar
   o que já existe; Ações PNGI não será o modelo de auditoria/instrumentação.
2. Delimitar a primeira versão do Monitor e aprovar seu contrato com os serviços.
3. Definir o mecanismo comum e testar uma operação de negócio, um fluxo IAM
   e uma tarefa, antes de ampliar a cobertura.
4. Aplicar a diretriz ao inventário, com testes de cobertura, falha, correlação,
   ausência do Monitor e custo. Mudanças compartilhadas IAM devem contemplar
   todos os consumidores na mesma entrega.

Durante o isolamento, preservar saúde/prontidão, logs, auditoria e correlação
já implementados. Não substituí-los por instrumentação especulativa nem
considerar os gates de métricas/alertas concluídos. O mínimo exigido para
ativação precisa ser delimitado explicitamente nesse alinhamento; não se
presume nem a entrega integral do Monitor agora nem a dispensa desses gates.

## Inspeção pontual posterior — 16/12/2026

O primeiro incremento [FEC-04/05](BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md)
acrescenta leitura opt-in de reservas locais e dos health/ready já existentes
ao launcher. Não emite eventos, amostra métodos de negócio ou define o JSON,
transporte, heartbeat, retenção ou instrumentação transversal do Monitor.
Logs/auditoria/autorização e respostas HTTP existentes não foram substituídos.
O segundo incremento acrescenta comando separado de diagnóstico Redis/worker
exato, sem task de negócio, app/pool Celery global ou leitura de argumentos.
Ele não emite sinais ao Monitor: comprimentos de listas e resposta de
controle são amostras, não histórico/latência de fila, conclusão de tarefas ou
alerta. O registro inclui a correção do próprio isolamento do ensaio e não
aceita a rodada inicialmente desviada para o Redis local como prova válida.
In-flight, recuperação funcional, unicidade global do Beat, supervisão e
política de alerta continuam exigindo seu escopo mínimo antes de ativação.
