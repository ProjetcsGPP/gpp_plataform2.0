# Prompt para o chat de criação da apresentação

Copiar o texto abaixo para o novo chat e anexar
[`GPP_APRESENTACAO_GERENCIAL.md`](GPP_APRESENTACAO_GERENCIAL.md).
Capturas da aplicação são opcionais e devem ser fornecidas sem credenciais
ou dados pessoais desnecessários. Não é necessário enviar código, dump,
`.env`, logs ou documentos operacionais com segredos.

---

Quero criar uma apresentação gerencial da Plataforma GPP para meu gerente,
em português do Brasil. O documento anexo é o briefing factual. Use-o como
fonte principal e preserve a diferença entre implementado, ensaiado e planejado.

O eixo principal deve ser **Publicações Institucionais**, tanto a aplicação
administrativa quanto a interface pública do Portal. Dedique pelo menos
metade dos slides e do tempo a essas duas partes. Carga Org/Lot, Ações PNGI
e IAM contextualizam a plataforma, mas não devem tomar o lugar de Publicações.

Objetivo da apresentação:

- Explicar o problema gerencial atendido: trabalho repetitivo de preparação
  mensal, informações dispersas e necessidade de divulgar números rastreáveis.
- Mostrar a aplicação administrativa: fontes, coleta, divergências, cálculos,
  visões, competência, prévia e decisão de publicar.
- Mostrar a interface pública: cartões, gráficos, mapas municipais, séries
  históricas e histórico de publicações com competência/versão identificadas.
- Destacar que a área pública não abre a administração: usa API própria,
  dados publicados congelados e apenas campos autorizados, sem sessão administrativa.
- Explicar a arquitetura em três camadas e a evolução incremental do backend
  para execução independente por aplicação.
- Traduzir padrões de desenho e segurança em benefícios gerenciais concretos,
  não em uma lista de siglas ou promessas genéricas.

Entregáveis desejados:

1. Apresentação editável de 12 slides, formato 16:9, para 12–15 minutos.
2. Arquivo PowerPoint `.pptx` quando a ferramenta permitir; alternativamente,
   conteúdo organizado para montar no Canva. Informe exatamente o que conseguiu
   gerar: não simule arquivo, link, publicação ou acesso ao Canva.
3. Notas de fala por slide e indicação do ponto de entrada na demonstração ao vivo.
4. Um apêndice curto de perguntas e respostas para a gerência.

Siga a estrutura de slides sugerida no briefing, ajustando a composição
visual sem mudar fatos. Estilo institucional sóbrio, legível em projetor,
com pouco texto por slide, azul/verde/cinza, diagramas simples e espaço para
capturas reais. Não invente brasão, logotipo, identidade oficial aprovada,
gráficos com números fictícios ou imagens que pareçam telas reais do sistema.
Se faltarem capturas, use esquemas claramente identificados como conceituais.

Pontos obrigatórios de precisão:

- E-Docs é coletado por API; E-Flow entra por CSV. O backend fornece cálculos
  canônicos e a interface apresenta, sem inventar ou recalcular os números.
- Coleta e publicação são independentes; publicar congela a versão divulgada.
- Indicadores ambientais/econômicos são estimativas metodológicas, não medições
  diretas ou economia orçamentária comprovada.
- E-Flow é estoque por snapshot, sem soma acumulada entre meses; sua base
  retroativa não prova observação histórica de todos os meses.
- Publicações permite o mesmo gestor preparar e publicar; não há dupla
  aprovação obrigatória na versão atual.
- IAM centraliza identidade/autorização; common/core são mecanismos de código
  compartilhados, não serviços HTTP universais.
- Os padrões incluem modularidade, serviços de aplicação, adaptadores,
  snapshots e extração gradual; isolamento de filas/processos é piloto.
- Não afirmar microsserviços integralmente implantados, Zero Trust certificado,
  conformidade LGPD/ISO/OWASP, alta disponibilidade 24×7, todos os métodos
  auditados ou proteção criptográfica ponta a ponta já operacionais.
- A referência de demonstração é v0.2.0 integrada à main, sem ativar perfis
  isolados. Avanços posteriores da branch não pertencem automaticamente à release.
- O ambiente é local; não há implantação institucional HML/PRD estabelecida.
- Carga tem validação externa parcial de organograma; lotação está em
  desenvolvimento. Ações PNGI é embrionária; o projeto Monitor é futuro.
- Citar testes apenas com data/escopo do briefing, sem somar rodadas ou
  apresentar auditoria histórica como garantia atual de ausência de vulnerabilidades.

Não altere código, configuração, dados, permissões, publicações ou repositórios.
A tarefa é produzir material de comunicação e roteiro, não implementar funcionalidades.

Comece com a narrativa executiva e a proposta dos slides; depois produza o
material no formato disponível. Se precisar de ferramenta/conta externa ou de
uma escolha visual indispensável, informe a necessidade sem bloquear o que
puder ser preparado com o briefing.
