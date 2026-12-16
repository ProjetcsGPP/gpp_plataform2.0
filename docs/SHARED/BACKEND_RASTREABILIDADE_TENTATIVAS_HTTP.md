# Rastreabilidade segura das tentativas HTTP rejeitadas

**Estado inicial em 11/12/2026:** incremento 26 de FEC-01, PUB-011/PUB-022.
Implementada trilha técnica no handler DRF compartilhado, com contexto mínimo
de operação e objeto já localizado. **Não** é nova tabela de auditoria,
armazenamento consultável de todas as tentativas ou conclusão do gate.
Complementa o [contrato IAM](BACKEND_IAM_DECISION_CONTRACT_V1.md), sem mudar
seu JSON v1 ou as respostas HTTP dos consumidores.

## Fronteira de confiança

Negação inicial da ação ocorre antes da busca do objeto. O backend não deve
consultar um objeto proibido só para enriquecer o log, nem transformar PK de
URL/corpo em identidade confirmada do objeto. Nessa etapa, registra aplicação,
view, método, ação, permissão e correlação; objeto/recurso ficam indisponíveis.
O tipo da view vem do código, não de cabeçalho fornecido pelo navegador.

`MixinRastreabilidadeObjeto` acompanha o hook normal `check_object_permissions`
do DRF: depois da busca/filtro já executados, antes da decisão por objeto.
Recebe o modelo carregado e projeta somente label e PK inteiro positivo/UUID.
Não faz outra consulta, não muda filtro, escopo ou permissão e não libera acesso.
**Objeto localizado não significa objeto autorizado.** Uma negativa posterior
pode registrar esse identificador; um 404 não produz identificação fictícia.
Instância nova não persistida e objetos que não são modelos não são identificados.

O mixin integra as bases administrativas de Carga, Publicações e Ações PNGI,
além da listagem autenticada de aplicações do Portal. Dashboard do Portal
identifica o contexto, mas não inventa objeto. A API pública de Publicações
não passa a usar esse mixin, cookie ou IAM.

## Trilha implementada

O logger existente `gpp.security` emite um registro com
`evento=API_TENTATIVA_REJEITADA`, preservando os prefixos técnicos 401/403:

| Campo | Origem e limite |
| --- | --- |
| `status` | Status da resposta efetiva, preservado. |
| `resultado` | `SESSAO_INVALIDA`, `ACESSO_NEGADO`, `CSRF_REJEITADO` ou `IAM_INDISPONIVEL`. Não chamar indisponibilidade de revogação. |
| `app` | Constante do código da view, limitada aos contextos conhecidos; nunca `X-App-Code` do navegador. |
| `visao`, `acao`, `permissao`, `metodo` | Metadados de código validados. Se a autenticação falhar antes de selecionar permissão, pode usar somente o mapa estático da view, sem chamar a guarda novamente. |
| `usuario_id` | Identidade HTTP já estabelecida pelo mecanismo existente; sessão inválida/CSRF não confirma ator. Não extrair ator do corpo. |
| `recurso`, `objeto_id` | Somente modelo já localizado no hook normal; caso contrário `indisponivel`. Sem nome, snapshot ou consulta de enriquecimento. |
| `correlacao` | Header válido de 1–64 caracteres ASCII permitidos ou UUID local. Único por request. |

Os três consumidores IAM passam a mesma correlação por request ao cliente e ao
handler, inclusive sem header ou com header inválido. Isso permite ligar a
negativa do consumidor a `IAM_DECISAO` quando o produtor foi alcançado. Não
prova transporte em rede real ou incorpora identidade de uma resposta negada
à sessão HTTP: o IAM pode conhecer o ator enquanto o consumidor ainda não o
estabeleceu; a correlação liga os registros sem inventá-lo.

O helper CSRF mantém as verificações e a mensagem da resposta; a exceção
específica distingue a causa no log sem procurar/copiar texto livre. Erro
não reconhecido pelo DRF permanece erro: não é convertido em sucesso/negação.
Não há retry, limpeza de cookie ou consulta adicional ao IAM/banco para logar.

## Redação e limites de captura

Dois testes reproduziram no handler anterior a cópia de caminho bruto e texto
livre da exceção. Esse handler não os registra mais, nem inclui query, corpo,
cookies, token, nome do usuário ou texto de causa CSRF no novo evento.
Mensagens HTTP mantêm o contrato existente; a correção é da cópia ao log.
Isso **não** é redação universal de toda resposta/middleware/logger do projeto
nem detector semântico de segredo indevidamente colado em correlação válida.

Falha do logger não modifica a negativa, não autoriza nem repete a operação.
Consequentemente, perda de log continua sendo limite operacional explícito.
O hook não cobre objetos resolvidos manualmente fora do mecanismo DRF nem
requisições rejeitadas antes dele pelo proxy, middleware Django ou proteção
CSRF de views não DRF. Não é prova de todos os ramos de escopo das aplicações.

## Persistência e retenção — evolução após o incremento 26

Em **14/12/2026**, aprovado JSON local em `common`, opt-in por app, com
interfaces síncrona/assíncrona e recibo após sincronização do arquivo/diretório.
O handler DRF usa o adaptador síncrono sobre os mesmos campos seguros, mesmo
se o logger falhar. Carga/Publicações/Ações/Portal compartilham essa integração;
o consumidor público não adquire sessão/IAM. Configuração permanece vazia,
sem ativação, provisionamento ou mudança de banco.
Ver [contrato do journal](BACKEND_JORNAL_LOCAL.md) para cotas, concorrência,
cancelamento, falha de disco, limites e operação ainda pendente.

Incremento 28 acrescenta consulta/exportação técnica limitada por comando local,
somente leitura, sem ativar o writer. Não é API/tela HTTP nem recuperação de
pendentes; esses itens e retenção institucional continuam separados.

Incremento 29 permite filtrar essa inspeção por data/hora local, atividade,
tipo e texto literal, sempre dentro de uma aplicação e somente sobre eventos
validados. Não amplia o contexto capturado pelo handler nem cria consulta HTTP;
ver [contrato de pesquisa](BACKEND_JORNAL_LOCAL.md#8-pesquisa-por-data-hora-atividade-e-texto--incremento-29-14122026).

A seção abaixo registra os critérios abertos no incremento 26; persistência
local está implementada no recorte acima, mas retenção/consulta HTTP, ativação e
cobertura anterior ao DRF continuam pendentes.

A trilha técnica não deve ser gravada como manutenção de domínio bem-sucedida,
nem assumir que o banco do domínio estará disponível em uma falha de serviço.
O contrato próprio não cria modelos/migrações nem altera o significado de
"nenhuma escrita de negócio"; os critérios de avaliação são:

- proprietário e destino do registro, sem importar modelos de outra app;
  biblioteca comum recebe metadados, não descobre domínio por ORM;
- durabilidade fora do rollback da mutação e comportamento quando o próprio
  coletor/armazenamento estiver indisponível, sem conceder acesso;
- retenção, volume/abuso, acesso técnico, consulta/exportação e alertas;
- abrangência de negativas anteriores ao DRF, ações locais e objetos
  resolvidos por caminhos específicos;
- não inventar usuário/objeto que o fluxo não validou, nem reconstruir passado.

Não se implementa o futuro Monitor como requisito incidental. FEC-01 mantém
essa lacuna e FEC-04/FEC-06 continuam responsáveis pelos controles operacionais.
Provas e verificações da entrega no
[incremento 26](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#vigésimo-sexto-incremento--contexto-seguro-das-tentativas-rejeitadas-11122026).

## Ampliação pré-DRF — incremento 30, 16/12/2026

Os limites anteriores descrevem o incremento 26. Esta ampliação cobre os
gates Django abaixo, não todo o tráfego anterior ao DRF:

| Ponto de rejeição | Status/resultado | Ação técnica registrada |
| --- | --- | --- |
| Cookie dedicado inválido em `AppContextMiddleware` | `401 / SESSAO_INVALIDA` | `SESSAO_INVALIDA_MIDDLEWARE` |
| Não autenticado em `AuthorizationMiddleware` | `401 / SESSAO_INVALIDA` | `AUTENTICACAO_OBRIGATORIA` |
| Sem perfil local | `403 / ACESSO_NEGADO` | `PERFIL_AUSENTE` |
| Sem perfil requerido pelo caminho | `403 / ACESSO_NEGADO` | `PERFIL_OBRIGATORIO` |
| Rota remota sem guarda IAM | `503 / IAM_INDISPONIVEL` | `DOMINIO_IAM_VIEW_SEM_GUARD` |
| CSRF Django de view não DRF | `403 / CSRF_REJEITADO` | `CSRF_DJANGO_REJEITADO` |

A fachada `common.services.rastreabilidade_acesso.registrar_tentativa_pre_drf`
recebe metadados do gate e reutiliza o emissor DRF: logger `gpp.security` e
journal opt-in, evento `API_TENTATIVA_REJEITADA`, sem nova versão/tabela.
`visao` contém a etapa (`AppContextMiddleware`, `AuthorizationMiddleware` ou
`CsrfViewMiddleware`); `acao` é o código acima. Método/códigos/IDs são
validados. Permissão, recurso e objeto ainda não estabelecidos ficam
`indisponivel`; não se resolve view, objeto ou identidade para enriquecer log.

### Propriedade e identidade

- No cookie dedicado, a aplicação vem da constante já escolhida pelo middleware.
- Nos outros gates, `config.iam_boundary.aplicacao_http_auditoria` usa somente
  prefixos estáticos delimitados das três apps, `/api/portal/` como `PORTAL`
  e `/api/accounts/`, `/admin/`, `/interno/iam/` como `IAM`. Não consulta ORM.
- Header `X-Application-Code`, Host, cookie, corpo e `request.app_context` não
  substituem essa propriedade. Caminho desconhecido não herda app: pode haver
  diagnóstico `app=indisponivel`, mas não journal de aplicação presumida.
- Somente `403` de autorização pode receber o ID já estabelecido pelo fluxo.
  Sessão inválida, CSRF e falta de guarda registram ator indisponível. O hook
  CSRF não avalia usuário lazy nem faz consulta adicional.
- A API pública de Publicações não é mapeada, não herda sessão/IAM/journal e
  não gera evento de negativa simplesmente por receber cookie ou header.

### Respostas e falhas

JSONs, `401/403/503` e cookies permanecem como antes. O cookie dedicado inválido
continua removido; indisponibilidade não remove sessão ou repete operação.
Não mudou política, fallback legado ou materialização de permissões.

`CSRF_FAILURE_VIEW` aponta para `apps.core.csrf.falha_csrf`, que delega à view
padrão Django e preserva HTML, headers e status. Não reimplementa validação.
`CSRFCheck`/`FalhaCsrf` do DRF continuam no handler existente, com um único
evento; não passam pelo hook HTML. Os outros gates retornam antes da view.
Não se cria middleware que classifique qualquer resposta 403/503 pela aparência.

O autorizador não copia mais caminho/listas de perfis em suas negativas.
Preservados os prefixos `401_UNAUTHORIZED`, `403_FORBIDDEN`,
`403_FORBIDDEN_ROLE`; falta de guarda mantém ERROR e o código técnico anterior.
Falha de logger não impede journal. Falha de disco/construção/adaptador,
inclusive junto com logger, não muda a negativa nem confirma evidência falsa.

### Limites restantes

Não cobre rejeições no proxy, transporte, todo `400/404/405/429/5xx`, todos os
logins/decisões IAM, ações locais ou escritores privilegiados. Não é redação
universal: o logger diagnóstico `django.security.csrf` mantém o comportamento
padrão Django, inclusive motivo/caminho; o **novo evento seguro** não os copia
para log/journal. Demais logs existentes precisam de avaliação própria.

Journal continua desativado, sem retenção/expurgo, recuperação de pendentes,
consulta HTTP, frontend ou Monitor. Provas e demais lacunas no
[incremento 30](BACKEND_APPLICATION_ISOLATION_E5_MUTACOES.md#trigésimo-incremento--negativas-django-antes-do-drf-16122026).
