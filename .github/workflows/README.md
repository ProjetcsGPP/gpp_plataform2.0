# 🚀 Security & Quality Pipeline

Este diretório contém o workflow de CI/CD responsável por garantir **segurança, qualidade e confiabilidade** do projeto.

---

# 🧩 Visão Geral

O pipeline executa automaticamente em:

* `push` na branch `main`
* `pull_request`

Ele é dividido em dois grandes blocos:

1. 🔐 Segurança
2. 🧪 Testes + Qualidade de Código

---

# 🔐 Segurança (Security Scan)

Executado com estratégia em paralelo (matrix).

## Ferramentas utilizadas

### 🔍 CodeQL

Análise estática de segurança (SAST).

Detecta:

* injection (SQL, command, etc.)
* falhas de autenticação/autorização
* uso inseguro de cookies
* problemas de fluxo de dados

---

### 🔑 Gitleaks

Detecta vazamento de segredos.

Exemplos:

* tokens
* passwords
* chaves de API

O job `security` recebe `pull-requests: write` para que o Gitleaks possa
publicar comentários no PR, além de `contents: read` e `security-events: write`
usados pelos scanners existentes. A permissão adicional fica nesse job;
o job de testes mantém a configuração de leitura de PR do workflow.

Isso corrige a falha `Resource not accessible by integration` na publicação
de comentários. Não desabilita a varredura, não ignora achados, não aumenta
allowlists e não usa PAT ou `pull_request_target`. A condição existente que
restringe o job a PRs do próprio repositório foi preservada. Falha do scanner
continua sendo impeditiva para o merge, mesmo que o comentário seja publicado.

Referências: [uso do token pela ação Gitleaks v2](https://github.com/gitleaks/gitleaks-action/blob/v2/README.md#environment-variables)
e [permissões por job no GitHub Actions](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#jobsjob_idpermissions).

---

### 📦 Trivy

Análise de vulnerabilidades em dependências (SCA).

Detecta:

* CVEs em bibliotecas Python
* vulnerabilidades conhecidas no ambiente

---

# 🧪 Testes e Qualidade

Executado com banco PostgreSQL isolado para garantir consistência.

---

## 🔍 Code Quality (antes dos testes)

### Flake8

* Verificação de estilo e erros simples
* Falha o build em problemas relevantes

---

### Pylint

* Análise de code smells
* Detecta:

  * funções complexas
  * má organização
  * duplicação
  * problemas de design

**Regra atual:**

```
pylint apps --fail-under=7.5
```

---

### Radon

* Mede complexidade ciclomática
* Avalia manutenibilidade

**Modo atual:**

* Apenas reporta (não bloqueia o build)

### ShellCheck

* Analisa todos os scripts `.sh` rastreados pelo Git
* Detecta erros de sintaxe, expansão, aspas e fluxos frágeis
* Executa `./scripts/check_shell.sh`
* Bloqueia o pipeline quando encontra problemas

---

## 🧪 Testes

Executa a suíte completa:

```
pytest --cov=apps --cov=common --cov-report=term-missing --cov-fail-under=80
```

### Cobertura mínima:

* **80% (obrigatório)**

---

# 🧠 Estratégia do Pipeline

Ordem de execução:

1. Segurança (paralelo)
2. Qualidade de scripts com ShellCheck
3. Qualidade do código Python
4. Testes

Isso garante:

* código inseguro é identificado cedo
* code smells são detectados antes dos testes
* apenas código de qualidade segue para validação completa

---

# 📈 Possíveis Melhorias Futuras

## 🔥 Aumentar rigor do Pylint

Atual:

```
--fail-under=7.5
```

Futuro:

```
--fail-under=8.5
```

---

## 🔥 Tornar Radon bloqueante

Atual:

```
radon cc apps -nc -s
```

Futuro:

```
radon cc apps -nb --fail-under B
```

---

## 🔥 Executar pipeline também em Pull Requests

Atual:

```
if: github.event_name == 'push'
```

Melhoria:

```
if: github.event_name == 'push' || github.event_name == 'pull_request'
```

---

## 🔥 Paralelismo com pytest-xdist

Melhoria de performance:

```
pytest -n auto
```

---

## 🔥 Badge de qualidade e cobertura

Adicionar ao README principal:

* coverage badge
* qualidade do código
* status do pipeline

---

## 🔥 Configuração dedicada de lint

Criar arquivos:

### `.pylintrc`

* regras customizadas para Django
* ajuste de falsos positivos

### `.flake8`

* padronização de estilo
* definição de limites (linha, imports, etc.)

---

## 🔥 Integração com análise contínua

Possíveis ferramentas:

* SonarQube
* CodeFactor

---

# ⚠️ Boas Práticas

* Não ignorar alertas de segurança sem justificativa
* Sempre documentar dismiss de CodeQL
* Validar inputs críticos (ex: autenticação, cookies)
* Manter coverage ≥ 80%
* Evitar crescimento de complexidade (Radon)
* Revisar warnings de Pylint regularmente

---

# 🧾 Observações

* O pipeline está preparado para ambiente de produção
* Segue boas práticas modernas de segurança e qualidade
* Pode ser evoluído gradualmente conforme maturidade do projeto

---

# 🚀 Conclusão

Este pipeline garante:

* 🔐 Segurança do código
* 📦 Segurança das dependências
* 🔑 Proteção contra vazamento de segredos
* 🧪 Confiabilidade via testes
* 🧠 Qualidade e manutenibilidade

---
