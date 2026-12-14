# Roteiro do apresentador — Plataforma GPP

**Duração do deck:** 12 a 15 minutos, sem a demonstração completa.

**Demonstração curta integrada:** 4 a 5 minutos, entre os slides 6 e 8.

**Demonstração completa:** 8 a 10 minutos adicionais, conforme o briefing.

## Narrativa executiva

A Plataforma GPP organiza aplicações de gestão sobre mecanismos comuns de
identidade, autorização e infraestrutura. Publicações Institucionais é o caso
mais maduro: reúne fontes diferentes, preserva a origem, centraliza cálculos,
apoia a decisão editorial e distribui uma versão pública congelada e
identificada.

O fio condutor da apresentação é:

> fonte → conferência → cálculo → decisão → publicação → consulta pública.

## Notas por slide

### 1. Plataforma GPP — 45 segundos

“A proposta da Plataforma GPP é organizar informação de gestão em uma base
comum. Hoje vamos olhar principalmente Publicações Institucionais, que mostra
como transformar dados de origem em informação conferida e divulgada com
histórico.”

Não apresentar a composição visual como identidade oficial do Governo.

### 2. O problema — 1 minuto

“O trabalho mensal começa em fontes diferentes, passa por planilhas e fórmulas
repetidas e termina em uma apresentação que ainda precisa ser conferida. A
plataforma organiza esse caminho. Esperamos reduzir repetição e melhorar a
rastreabilidade, mas ainda não medimos formalmente horas ou retorno financeiro.”

### 3. Das fontes à informação — 1 minuto e 15 segundos

“E-Docs entra por API. E-Flow entra pelo CSV exportado do sistema de origem. O
IBGE sustenta a identificação oficial dos municípios. O backend preserva os
snapshots e fornece os cálculos canônicos; a interface não inventa nem
recalcula os resultados.”

Se necessário, explicar que “patriarca” é uma organização de referência do
sistema de origem, não sinônimo universal de município.

### 4. Aplicação administrativa — 1 minuto

“Aqui o gestor trabalha por fonte, visão e competência. Ele confere catálogo,
divergências, resultados e evidências antes de preparar uma publicação. É esse
processo de trabalho que diferencia a solução de um painel apenas visual.”

Se houver captura real, conferir antes da reunião se não há credenciais ou
dados pessoais desnecessários.

### 5. Da preparação à publicação — 1 minuto e 15 segundos

“Coleta e publicação são decisões diferentes. O gestor prepara o rascunho,
recalcula, valida e confere uma prévia. Ao publicar, a solução congela o
resultado, a configuração e as referências de origem. Uma alteração futura no
cadastro não reescreve o que já foi divulgado.”

Precisão obrigatória: na versão atual, o mesmo gestor pode preparar e publicar;
não há dupla aprovação obrigatória.

### 6. Portal público — 45 segundos antes da demonstração

“Agora saímos da área de trabalho do gestor e entramos no resultado pronto para
comunicar. O Portal mostra somente a publicação divulgada, com competência e
versão identificadas.”

**Entrar na demonstração ao vivo neste ponto.**

Roteiro curto:

1. Abrir `/portal` sem login administrativo.
2. Mostrar competência, versão e cartões da publicação vigente.
3. Abrir uma série ou histórico.
4. Avançar para o mapa e o ranking do slide seguinte.

### 7. Mapa, histórico e visões — 1 minuto

“A mesma base pode sustentar visões mensais, anuais, históricas, gerais e
municipais sem perder a competência. Município sem informação não é zero. Os
indicadores ambientais e econômicos são estimativas metodológicas. E-Flow é um
estoque por snapshot e não deve ser somado de um mês para outro.”

Na demonstração, mostrar um município com dados e outro sem informação.

### 8. Fronteira de segurança — 1 minuto

“As duas áreas têm objetivos e contratos diferentes. A administrativa tem
sessão, permissões, rascunhos e evidências. A pública consulta somente os
campos autorizados da versão publicada. Ausência de login administrativo não
significa ausência de controle.”

Encerrar a demonstração curta voltando ao Portal público. Não prometer que o
isolamento físico de falhas já está ativado na execução da demonstração.

### 9. Arquitetura — 1 minuto e 15 segundos

“A arquitetura mantém três camadas: apresentação, aplicação e negócio, e dados.
O frontend apresenta; o backend autoriza, valida, calcula e integra; a camada
de dados preserva histórico. IAM centraliza identidade e autorização. common e
core são mecanismos compartilhados de código, não novos serviços universais.”

Usar a formulação: “backend modular, em evolução incremental para execução
independente por aplicação”.

### 10. Evolução incremental — 1 minuto

“A estratégia evita uma reescrita geral. Modularidade reduz efeitos colaterais;
serviços concentram regras; adaptadores isolam integrações; snapshots preservam
origem. Perfis, rotas e filas separados foram implementados e ensaiados em
pilotos, mas a ativação operacional ainda depende dos gates.”

Não chamar de microsserviços integralmente implantados.

### 11. Segurança e evidências — 1 minuto e 15 segundos

“A segurança combina sessão, autorização no backend, separação entre público e
administrativo, versionamento e auditoria nos fluxos instrumentados. O marco
estável v0.2.0 registrou, em 7 de dezembro de 2026, CI aprovada, 3.032 testes,
dois skips opt-in e cobertura de 89,99%. É evidência daquela entrega, não uma
garantia permanente.”

Não afirmar certificação LGPD, ISO ou OWASP, ausência atual de vulnerabilidades
ou alta disponibilidade 24×7.

### 12. Fechamento — 1 minuto

“Publicações e Portal já formam um recorte funcional demonstrável. O próximo
passo é concluir as condições de isolamento e operação, definir a implantação
institucional e evoluir as demais aplicações conforme sua maturidade. O valor
de hoje é preparar melhor a informação; o compromisso de evolução é construir
independência operacional com responsabilidade.”

Fechar pedindo validação gerencial do valor do fluxo de Publicações e orientação
sobre as condições institucionais dos próximos passos.

## Respostas curtas para perguntas

**Já pode ser demonstrado?** Sim, no recorte definido e ensaiado. Isso não é
autorização automática para implantação institucional ou exposição externa.

**É só um dashboard?** Não. Há coleta, comparação, cálculo, decisão editorial,
prévia, versionamento e divulgação.

**Se o cadastro mudar, muda o publicado?** Não por simples atualização. A
correção exige uma nova versão ou revogação conforme o contrato.

**São microsserviços?** A descrição correta é backend modular com evolução
incremental para execução independente. O isolamento operacional não está
concluído.

**A segurança está concluída?** Há controles e testes implementados; segurança
é contínua e os gates de operação, retenção e observabilidade permanecem.

**A interface pública já está na internet?** Não. “Pública” descreve uma API e
uma interface sem sessão administrativa; a exposição institucional depende de
autorização, infraestrutura e operação próprias.

## Cuidados na demonstração

- Não publicar, substituir ou revogar conteúdo real apenas para demonstrar.
- Não executar coleta externa sem cenário e destino previamente autorizados.
- Não abrir console, cofre, `.env`, cookies, headers ou logs brutos no projetor.
- Não trocar de branch, atualizar dependências ou executar migração na véspera.
- Ter capturas autorizadas ou resultado anterior como alternativa identificada.
- Em caso de falha, explicar a indisponibilidade; não contornar permissões.
