# Direção de criação para o NotebookLM — apresentação gerencial GPP

## Como usar este documento

Adicionar ao notebook, como fontes, este arquivo e
[`GPP_APRESENTACAO_GERENCIAL.md`](GPP_APRESENTACAO_GERENCIAL.md). O briefing
factual é a fonte de verdade. Este documento define a narrativa e a composição
da apresentação; não substitui contratos do projeto.

Se forem usadas capturas da aplicação, adicionar somente imagens autorizadas,
sem credenciais, cookies, cabeçalhos, dados pessoais desnecessários ou
informações operacionais sensíveis.

## Comando de criação

Crie uma apresentação gerencial editável, em português do Brasil, sobre a
Plataforma GPP, destinada à gerência de um órgão do Governo do Estado do
Espírito Santo.

Use tom institucional contemporâneo: profissional, claro e objetivo, sem
excesso de formalismo e sem linguagem informal. Explique valor gerencial antes
de detalhes técnicos. Evite propaganda, superlativos e promessas que não estejam
comprovadas nas fontes.

Produza:

- 12 slides principais, formato 16:9, para 12 a 15 minutos;
- notas do apresentador em todos os slides;
- indicação explícita do ponto de entrada da demonstração ao vivo;
- 2 slides de apêndice com perguntas e respostas;
- 1 slide de apêndice com checklist da demonstração.

Dedique pelo menos metade dos slides principais e do tempo a Publicações
Institucionais, considerando a aplicação administrativa e a interface pública
do Portal. IAM, Carga Org/Lot, Ações PNGI e a evolução arquitetural devem
contextualizar a plataforma, sem tirar o protagonismo de Publicações.

## Mensagem central

> Automatizar a preparação da informação, preservar sua origem e controlar o
> que pode ser divulgado.

A solução organiza o caminho entre fonte, cálculo, decisão e divulgação. O
valor não está apenas nos gráficos: está em tornar o processo mensal repetível,
rastreável e historicamente identificável.

## Direção visual

- Usar fundo claro, azul institucional, verde, cinza e um dourado discreto.
- Priorizar títulos fortes, pouco texto e leitura confortável em projetor.
- Usar formas simples, cartões, fluxos e diagramas editáveis.
- Não inventar brasão, logotipo ou identidade visual oficial.
- Não criar imagens que pareçam capturas reais do sistema.
- Na ausência de captura autorizada, escrever claramente “esquema conceitual”.
- Não criar gráficos com números fictícios.
- Em cada slide, manter uma única mensagem gerencial principal.
- Colocar detalhes técnicos, códigos de resposta e ressalvas extensas nas notas.

## Estrutura obrigatória dos 12 slides

### 1. Plataforma GPP

**Mensagem:** informação confiável, gestão e divulgação.

**Conteúdo:** apresentar a frase central e identificar o contexto do Governo do
Estado do Espírito Santo, sem usar identidade oficial não fornecida.

**Visual:** capa sóbria, com três marcadores: gestão, rastreabilidade e
transparência.

### 2. O problema: esforço repetitivo e informação dispersa

**Mensagem:** o processo mensal depende de fontes diferentes, planilhas,
fórmulas repetidas e conferência manual.

**Visual:** antes/depois. Não inventar percentual de redução de tempo, custo ou
retorno financeiro.

### 3. Publicações: das fontes à informação conferida

**Mensagem:** cada fonte entra pelo canal correto e o backend preserva a origem
e produz cálculos canônicos.

**Visual:** E-Docs por API, E-Flow por CSV e IBGE/cadastro municipal convergindo
para coleta, conferência, snapshots e cálculos.

### 4. Aplicação administrativa: preparar com controle

**Mensagem:** o gestor trabalha por fonte, visão e competência, conferindo
catálogo, divergências, cálculos e evidências antes de divulgar.

**Visual:** captura autorizada ou esquema conceitual de tela. Incluir espaço
para substituir o esquema por captura real.

### 5. Da preparação à publicação

**Mensagem:** coletar não é publicar; a divulgação ocorre após preparação,
validação e prévia.

**Visual:** rascunho → recalcular → validar → prévia → publicar.

**Ressalva visível:** na versão atual, o mesmo gestor pode preparar e publicar;
não existe dupla aprovação obrigatória.

### 6. Portal público: resultado pronto para comunicar

**Mensagem:** o cidadão e a gestão consultam a versão efetivamente publicada,
com competência e versão identificadas.

**Visual:** cartões, série e histórico em esquema conceitual ou captura
autorizada.

**Demonstração:** marcar este slide como ponto de entrada. Começar pelo Portal
público sem login, mostrando competência, versão e uma publicação vigente.

### 7. Mapa, histórico e visões diferentes

**Mensagem:** a mesma base sustenta recortes distintos sem perder competência,
origem e metodologia.

**Visual:** mapa municipal conceitual, série e ranking.

**Ressalvas:** município sem informação não é zero; indicadores ambientais e
econômicos são estimativas metodológicas; E-Flow é estoque por snapshot e não
deve ser somado entre meses.

### 8. Duas áreas, uma fronteira clara de segurança

**Mensagem:** a administração prepara e controla; a área pública divulga apenas
uma projeção restrita da versão publicada.

**Visual:** comparação lado a lado entre área administrativa autenticada e
área pública sem sessão administrativa.

### 9. Arquitetura em três camadas

**Mensagem:** apresentação, aplicação/negócio e dados têm responsabilidades
claras.

**Visual:** diagrama com Portal e aplicações no topo; IAM, Publicações, Carga e
Ações PNGI no negócio; PostgreSQL, snapshots e trilhas na base.

**Ressalva:** `common` e `core` são mecanismos compartilhados de código, não
serviços HTTP universais.

### 10. Evoluir sem reescrever tudo

**Mensagem:** modularidade, serviços, adaptadores, snapshots e extração gradual
reduzem risco e efeito colateral.

**Visual:** linha de evolução: modo atual preservado → pilotos de perfis/filas →
gates operacionais → maior independência por aplicação.

**Ressalva:** não descrever a solução como microsserviços integralmente
implantados. O isolamento de filas e processos é piloto.

### 11. Segurança: controles concretos e limites conhecidos

**Mensagem:** identidade, autorização no backend, separação público/privado,
versionamento e auditoria atuam em camadas; segurança é contínua.

**Evidência datada:** v0.2.0, em 07/12/2026: CI da candidata e `main` aprovada,
3.032 testes, dois `skips` opt-in e cobertura de 89,99%.

**Ressalva:** esse é um marco histórico. Não afirmar ausência atual de
vulnerabilidades nem certificação LGPD, ISO ou OWASP.

### 12. Valor entregue e próximos passos responsáveis

**Mensagem:** Publicações e Portal já formam um recorte demonstrável; prontidão
funcional não é autorização de implantação institucional.

**Próximos passos:** concluir gates de isolamento/operação; definir HML/PRD
institucional; formalizar retenção, capacidade e responsabilidades; evoluir as
demais aplicações conforme sua maturidade.

**Fechamento sugerido:** preparar melhor a informação hoje e construir
independência operacional com responsabilidade.

## Apêndice

### Perguntas sobre produto e maturidade

- Já pode ser demonstrado? Sim, no recorte previamente definido e ensaiado;
  isso não equivale a implantação institucional.
- É só um dashboard? Não; há coleta, conferência, cálculo, decisão editorial,
  prévia, versionamento e divulgação.
- Se o cadastro mudar, o publicado muda? Não por simples atualização; exige
  substituição versionada ou revogação.
- São microsserviços? A descrição correta é backend modular em evolução para
  execução independente.
- Por que existem duas interfaces? Uma prepara e controla; a outra divulga uma
  projeção restrita da publicação.

### Perguntas sobre segurança e operação

- A segurança está concluída? Há controles e testes; segurança é contínua e há
  gates de operação, retenção e observabilidade.
- Se o IAM falhar? Operações protegidas não são liberadas sem decisão confiável;
  a API pública foi desenhada para não consultar IAM.
- Já existe HML/PRD institucional? Não; o ambiente de referência é local.
- A interface pública já está na internet? Não necessariamente. “Pública”
  descreve o contrato sem sessão administrativa, não uma publicação externa já
  autorizada.

### Checklist da demonstração

- Registrar o commit backend e a versão frontend efetivamente usados.
- Ensaiar o roteiro completo no mesmo navegador e ambiente da reunião.
- Conferir publicação vigente, histórico, competências, nomes, unidades e
  legendas.
- Manter capturas autorizadas como alternativa.
- Não atualizar dependências, migrar banco ou trocar de branch na véspera.
- Não publicar, substituir ou revogar conteúdo real apenas para demonstrar.
- Não exibir console, `.env`, cookies, cabeçalhos, credenciais ou logs brutos.
- Diante de falha, mostrar a indisponibilidade com honestidade e usar a
  alternativa previamente conferida.

## Regras de precisão que não podem ser alteradas

- E-Docs é coletado por API; E-Flow entra por CSV.
- O backend calcula indicadores canônicos; o frontend apresenta e formata.
- Coleta e publicação são independentes; publicar congela a versão divulgada.
- Indicadores ambientais/econômicos são estimativas, não medições diretas nem
  economia orçamentária comprovada.
- E-Flow é estoque por snapshot, sem soma acumulada entre meses.
- O mesmo gestor pode preparar e publicar na versão atual.
- IAM centraliza identidade e autorização.
- A referência estável da demonstração é v0.2.0 integrada à `main`; avanços da
  branch atual não pertencem automaticamente à release.
- O ambiente é local; não há implantação institucional HML/PRD estabelecida.
- Carga Org/Lot tem organograma parcialmente validado externamente e lotação em
  desenvolvimento. Ações PNGI é embrionária. Monitor é futuro.
- Não afirmar microsserviços completos, Zero Trust certificado, conformidade
  certificada, alta disponibilidade 24×7 ou auditoria universal.

## Critério de qualidade antes de finalizar

Revise cada slide e confirme:

1. A afirmação está sustentada pelo briefing?
2. Está claro se algo foi implementado, ensaiado ou apenas planejado?
3. O slide pode ser compreendido em poucos segundos no projetor?
4. Alguma imagem pode ser confundida com tela real ou identidade oficial?
5. Publicações permanece como o eixo principal da apresentação?
