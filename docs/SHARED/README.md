# Documentos compartilhados entre aplicações

**Escopo:** decisões e contratos que afetam mais de uma aplicação ou
repositório
**Autoridade:** coordenação transversal; não substitui ADR, OpenAPI, contrato
de fonte ou documentação operacional detalhada
**Última revisão:** 2026-12-16

Esta pasta é a referência comum mantida no repositório backend. Chats e equipes
que trabalhem em qualquer aplicação afetada devem consultar estes documentos
antes de propor ou implementar mudanças e atualizá-los quando uma decisão,
contrato, fase, bloqueio ou critério de aceite transversal mudar.

## Documentos disponíveis

| Documento | Escopo |
|---|---|
| [Orientações de desenvolvimento do backend](../../AGENTS.md) | Entrada para regras gerais, instruções locais de cada app e leitura temática de segurança, IAM, domínios e testes; aponta para os contratos existentes sem substituir decisões ou evidências |
| [GPP_APRESENTACAO_GERENCIAL.md](./GPP_APRESENTACAO_GERENCIAL.md) | Briefing gerencial para demonstração: Publicações administrativa e interface pública como eixo, objetivos, três camadas, padrões, segurança, roteiro de slides/demonstração e limites entre base v0.2.0 e evolução do isolamento |
| [GPP_PROMPT_APRESENTACAO_GERENCIAL.md](./GPP_PROMPT_APRESENTACAO_GERENCIAL.md) | Texto para outro chat criar apresentação editável em PowerPoint ou conteúdo para Canva a partir do briefing, sem inventar entregas, métricas ou aceite operacional |
| [GPP_APRESENTACAO_CHECKPOINT.md](./GPP_APRESENTACAO_CHECKPOINT.md) | Congelamento do trabalho de isolamento para retomada, incompatibilidade do código v0.2.0 com colunas posteriores e escolha de preparar a versão histórica com banco separado, sem rollback na origem |
| [PUBLICACOES_INTEGRATION_MATRIX.md](./PUBLICACOES_INTEGRATION_MATRIX.md) | Matriz consolidada de decisões, responsáveis, contratos, fases, segurança e aceite de `PUBLICACOES`, Portal e integrações |
| [PUBLICACOES_CURRENT_STATE_ASSESSMENT.md](./PUBLICACOES_CURRENT_STATE_ASSESSMENT.md) | Reconfirmação arquitetural conjunta de backend/frontend, matriz de impacto, fases, riscos, testes, rollout e parecer de prontidão |
| [BACKEND_APPLICATION_ISOLATION_PLAN.md](./BACKEND_APPLICATION_ISOLATION_PLAN.md) | Plano em fases para implantar cada app independentemente, com IAM central, filas próprias e piloto em Carga; trata o banco local `_hml` como trilha de ensaio separada, sem autorizar cutover imediato |
| [BACKEND_APPLICATION_ISOLATION_EXECUTION.md](./BACKEND_APPLICATION_ISOLATION_EXECUTION.md) | Linha de base, entregas E0–E6 e lista finita de encerramento FEC-01–FEC-06, com provas, bloqueios e melhorias posteriores; banco e ativação por último |
| [BACKEND_APPLICATION_ISOLATION_FEC02_VALIDATION.md](./BACKEND_APPLICATION_ISOLATION_FEC02_VALIDATION.md) | Revalidação local após o checkpoint de 14/12: suíte/cobertura, checks, lint, correção de dependência vulnerável e distinção entre incremento, árvore e exposições históricas; não substitui CI ou aceite operacional |
| [BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md](./BACKEND_APPLICATION_ISOLATION_FEC03_VALIDATION.md) | Matriz atual do checkpoint versus fontes congeladas da candidata: HTTP, WebSocket, DTO público preenchido, retorno individual e mensagens Celery; distingue SHA de worktree de commit/release, schema comum e runtime corrigido de rollback operacional |
| [BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md](./BACKEND_APPLICATION_ISOLATION_FEC04_OPERACAO_MINIMA.md) | Inspeção pontual: reserva local sem settings/rede, probes opt-in e comando separado de prioridades Redis/consumidor exato; limites/redação, incidente corrigido do runner e resposta manual. Não prova conclusão/in-flight, Beat global, métricas/alertas ou protocolo do futuro Monitor |
| [BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md](./BACKEND_APPLICATION_ISOLATION_FEC05_SUPERVISAO.md) | Preparação de supervisão por componente: sete unidades apenas geradas/verificadas offline, diretório compartilhado opt-in de locks/agenda, inventário local de agendadores e Beat real vazio ensaiado; não instala unidades, ativa piloto ou comprova unicidade global/recuperação operacional |
| [BACKEND_V0_2_0_RELEASE_VALIDATION.md](./BACKEND_V0_2_0_RELEASE_VALIDATION.md) | Validações, limites e resultado da integração da v0.2.0; referência estável para a retomada do isolamento, sem declarar os gates operacionais concluídos |
| [BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md](./BACKEND_APPLICATION_ISOLATION_E1_INVENTORY.md) | Inventário operacional entre apps: Publicações mantém o catálogo E-Docs, Carga mantém seu cadastro de patriarcas e o IAM responde por autorização |
| [BACKEND_APPLICATION_ISOLATION_E2_READINESS.md](./BACKEND_APPLICATION_ISOLATION_E2_READINESS.md) | Contrato local de vivacidade e prontidão, tratamento de dependências e evidências do primeiro incremento E2 |
| [BACKEND_APPLICATION_ISOLATION_E3_EXECUCAO.md](./BACKEND_APPLICATION_ISOLATION_E3_EXECUCAO.md) | Manifesto/preflight dos quatro perfis e partida/parada/reinício em primeiro plano, com filas exclusivas e locks locais; sem ativação ou substituição de supervisão operacional |
| [BACKEND_APPLICATION_ISOLATION_E5_COMPATIBILIDADE.md](./BACKEND_APPLICATION_ISOLATION_E5_COMPATIBILIDADE.md) | Evidência histórica da matriz A/B de 01/12 por commits reais e mensagens Celery; limites de WebSocket/elegibilidade preservados, com ponte para a matriz atual FEC-03 |
| [BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md](./BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md) | Incrementos de efeitos autorizados em Carga/Publicações: organograma, visões, catálogo/inclusão em lote e coletas E-Docs, importação/reconciliação E-Flow, workflow editorial, cadastros/vigências e composição de permissões antes da gravação; inventário de 58 mutações Carga, matriz dos oito CRUDs auxiliares/legados e mecanismo atômico opt-in em common, processo/conjuntos, importações e sua resposta atômica/fechamento concorrente, exclusão auditada, exclusão lógica e trilha cadastral de Patriarca, PUT/subárvores/disputas de organograma, preparação atômica, despacho recuperável de Carga/coleta mensal e trilha negativa IAM; histórico completo e retenção independente continuam pendentes; garantias locais de revisão não constituem conclusão de lotação ou aceite PRODEST |
| [BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md](./BACKEND_APPLICATION_ISOLATION_FEC01_MATRIX.md) | Inventário de 81 operações (58 Carga/23 Publicações), sete comandos de manutenção e ausência de cadastro Admin nos pilotos; guardas de classificação, trilhas e ensaio real de interrupção E-Flow, sem confundir preservação/rollback com recuperação automática ou aceite operacional |
| [BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md](./BACKEND_MONITOR_OBSERVABILITY_REQUIREMENTS.md) | Objetivo do futuro Monitor: sinais de vida/saúde e cobertura dos métodos de negócio e IAM; questões de contrato e instrumentação ainda pendentes, sem construção do Monitor nesta etapa |
| [BACKEND_APPLICATION_ISOLATION_I0_INVENTORY.md](./BACKEND_APPLICATION_ISOLATION_I0_INVENTORY.md) | Inventário estático I0 de acoplamentos e contratos propostos para saúde e autorização entre serviços; registra pendências antes da extração de Carga |
| [BACKEND_IAM_DECISION_CONTRACT_V1.md](./BACKEND_IAM_DECISION_CONTRACT_V1.md) | Contrato interno v1 de decisão IAM para o piloto de Carga; endpoint inicialmente desativado, segurança M2M, respostas e gates antes do cutover |
| [BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md](./BACKEND_RASTREABILIDADE_TENTATIVAS_HTTP.md) | Trilha segura de negativas DRF e gates Django de sessão/autorização/CSRF: contexto estático, correlação, identidade mínima, preservação de respostas e journal opt-in; sem nova autorização/consulta; retenção, ativação, proxy e demais caminhos continuam pendentes |
| [BACKEND_JORNAL_LOCAL.md](./BACKEND_JORNAL_LOCAL.md) | Journal JSON em common por aplicação, desativado por padrão: gravação confirmada, cotas/concorrência e inspeção/exportação limitada por CLI somente leitura, com filtros de data/hora local, atividade, tipo e texto literal no JSON validado, inclusive com writer desligado; sem IAM/banco/broker, API pública ou substituição da auditoria transacional/Monitor |
| [BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md](./BACKEND_IAM_EXCLUSAO_LOGICA_USUARIO.md) | Exclusão lógica global no IAM: estado, data/responsável, retenção de vínculos, revogação de sessões, auditoria persistente, Admin e limites de implantação/reversão |
| [BACKEND_CARGA_CELERY_INVENTORY.md](./BACKEND_CARGA_CELERY_INVENTORY.md) | Inventário das tarefas de Carga, encerramento local por revogação e despacho pós-commit recuperável pelo mesmo ID, preservando a resposta da PRODEST e a reserva contra reenvio externo; aceite HTTP local não confirma entrega ao broker |
| [BACKEND_CARGA_AUDITORIA_MANUTENCAO.md](./BACKEND_CARGA_AUDITORIA_MANUTENCAO.md) | Trilha independente das manutenções HTTP auxiliares, aprendizado humano e observação/classificação de cargos na importação em Carga: ator, snapshots mínimos, ocorrências, correlação, redação, cascata, atomicidade e concorrência; imutabilidade ORM e migração aditiva existente, com limites de retenção/proteção operacional explícitos |
| [Auditoria das visões editoriais](../PUBLICACOES/AUDITORIA_VISOES_PUBLICACAO.md) | Trilha independente nos POST/PATCH e inclusões do inicializador: ator, antes/depois, seleção removida, redação, concorrência e guardas ORM; inicializador preserva existentes, migração 0018 validada em testes e aplicada no principal por autorização própria com backup/catalogação e conferências de integridade |
| [FRONTEND_IAM_INDISPONIBILIDADE.md](./FRONTEND_IAM_INDISPONIBILIDADE.md) | Contrato implementado de erro e orientação de interface para Carga, Publicações, WebSocket, tarefas e Portal público quando o IAM ou um serviço fica indisponível |

## Protocolo obrigatório para chats e equipes

1. No início de trabalho relacionado ao escopo, ler este índice, a matriz
   compartilhada e os documentos locais da aplicação envolvida.
2. Citar o ID estável da matriz em planos, ADRs, contratos, issues e PRs que
   tratem de uma linha existente.
3. Não converter exemplo, hipótese ou conversa em decisão. Registrar como
   `INSUMO`, `PROPOSTA` ou `PENDENTE` até a validação do responsável indicado.
4. Quando houver uma decisão aprovada, atualizar na mesma entrega:
   a linha da matriz, o contrato ou ADR especializado afetado e o histórico de
   alterações da matriz.
5. Não alterar unilateralmente uma decisão cujo responsável pertença a outra
   área. Registrar o novo insumo e solicitar a validação indicada.
6. Se documentos divergirem, interromper a implementação do ponto conflitante,
   registrar o conflito na matriz e resolvê-lo com os responsáveis. A matriz
   determina o estado de coordenação; o contrato especializado aprovado
   determina os detalhes executáveis.
7. Nunca registrar segredos, tokens, credenciais ou dados pessoais nestes
   documentos.

Uma leitura sem mudança material não exige edição. Atualizações devem preservar
o histórico: decisões substituídas não são apagadas e devem apontar para a linha
ou documento sucessor.

## Orientações por assunto

Os documentos abaixo organizam a leitura das fontes canônicas durante o
desenvolvimento. Não são uma nova versão dos contratos nem comprovam ativação
dos pilotos. O [AGENTS.md do backend](../../AGENTS.md) encaminha para eles
conforme a alteração; arquivos temáticos não dependem de descoberta automática.

- [Segurança](./REGRAS/SEGURANCA.md): dados, credenciais, CSRF, fontes e fronteira pública.
- [IAM](./REGRAS/IAM.md): autoridade de autorização, consumidores e falhas.
- [Domínios](./REGRAS/DOMINIOS.md): propriedade, dependências e execução independente.
- [Testes](./REGRAS/TESTES.md): seleção de verificações, banco de testes e evidências.

Essas orientações têm escopo backend. O frontend pode reutilizar os contratos
transversais referenciados, mas deve manter suas próprias instruções locais e
comandos de validação. Estado de implementação, pendências e resultados de
rodadas continuam nos documentos especializados e no plano de execução.
