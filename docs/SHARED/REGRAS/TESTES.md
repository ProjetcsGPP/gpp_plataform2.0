# Orientações de validação do backend

## Escolher a prova adequada

- Usar o Python e as ferramentas do projeto, preferencialmente `.venv/bin/python`.
  Conferir disponibilidade e configuração efetiva de lint, schema e testes;
  informar ferramenta indisponível em vez de declarar uma validação não feita.
- Alteração apenas documental: verificar links locais, escopo e
  `git diff --check`. Não executar Django ou tocar banco só por editar Markdown.
- Alteração funcional: executar os testes proporcionais aos componentes e
  consumidores afetados, `manage.py check` e lint pertinente. Para mudança de
  contrato, validar OpenAPI e os cenários de autorização/erro correspondentes.
- Alteração de modelos: verificar migrações com `makemigrations --check
  --dry-run` e planejar aplicação/reversão conforme o gate autorizado. A geração
  de plano não substitui ensaio de backup, restauração e rollback.
- Usar fixtures/factories existentes; em IAM, preferir as factories que fazem
  a sincronização de permissões. Não materializar autorização por um atalho
  que o runtime não utiliza.

## Banco e dependências dos ensaios

- O destino permanente local da suíte é `test_gpp_plataform`, exclusivo para
  testes e sujeito à limpeza. Confirmar o destino efetivo antes de executar.
  Não derivar o banco de testes do banco operacional nem apontar a suíte a ele.
- Serializar sessões que compartilhem esse banco. Respeitar a trava de
  `conftest.py`; não a contornar para executar testes em paralelo.
- Fixtures autouse podem preparar o banco mesmo em testes de lógica/AST.
  Falha de socket/conexão antes das asserções não comprova falha de domínio;
  diagnosticar o executor e repetir com o acesso permitido, sem ocultar o erro.
- Integrações externas devem ser simuladas nos testes usuais. Para ensaios de
  Redis, Celery, ASGI e proxy, usar os runners e recursos descartáveis previstos
  nos pilotos, com guardas de banco/destino e limpeza dos processos próprios.
- Mocks de transporte não comprovam o comportamento do servidor real. Para
  concorrência, queda de worker, redelivery, revogação em voo e fechamento de
  WebSocket, usar o ensaio que efetivamente alcance essa fronteira.

## Comandos e relato

Exemplo de suíte parcial, sem avaliar a cobertura global:

```bash
.venv/bin/python -m pytest --no-cov --tb=line apps/core/tests/test_fronteiras_dominio.py
```

O `pytest.ini` já seleciona settings e reutilização do banco; inspecioná-lo
antes de mudar opções. Suíte completa/cobertura seguem a configuração do
projeto e o workflow, não o resultado de uma execução parcial.

Registrar comando, testes executados, skips, resultado, destino do ensaio e
limitações. Não afirmar CI remoto, ambiente real ou gate operacional aprovado
com base somente numa execução local. Resultados históricos não são revalidação.

Fontes: [estratégia de testes](../../TESTING.md),
[configuração pytest](../../../pytest.ini), [trava e fixtures](../../../conftest.py),
[CI efetivo](../../../.github/workflows/security.yml) e
[matriz de gates](../BACKEND_APPLICATION_ISOLATION_EXECUTION.md).
