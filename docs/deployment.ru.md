# 🐳 Развёртывание

Сборка Docker и варианты развёртывания, CI-гейты, заметки о релизах.

---

## 🐳 Docker

### 🔧 Локальная сборка образа

```bash
docker build -t jira-tempo-mcp .
```

`Dockerfile` — **многостадийная сборка**:

| Стадия | Базовый образ | Что происходит |
| --- | --- | --- |
| `builder` | `python:3.12-slim` | Сборка wheel, установка в чистый venv (без dev-зависимостей) |
| `runtime` | `python:3.12-slim` | Копируется только venv, запуск от non-root `appuser` (UID 1001) |

> 💡 **Совет:** Окружение runtime: `PYTHONDONTWRITEBYTECODE=1`, `PYTHONUNBUFFERED=1`.
> `HEALTHCHECK` проверяет импортируемость пакета
> (`python -c "import jira_tempo_mcp"`). HTTP-порта нет — сервер работает
> через stdio.

### 🚀 Запуск контейнера

```bash
# режим stdio — прокидывайте JSON-RPC в/из
docker run -i --rm \
  --env-file .env \
  jira-tempo-mcp

# или опубликованный образ
docker run -i --rm \
  --env-file .env \
  ghcr.io/korrnals/jira-tempo-mcp:latest
```

### 🔑 Обязательные переменные окружения

Передавайте через `--env-file` (gitignored `.env`) или Kubernetes Secret:

| Переменная | Обяз. | Описание |
| --- | --- | --- |
| `JIRA_BASE_URL` | да | Базовый URL Jira без слэша |
| `JIRA_USER` | да | Имя пользователя Jira |
| `JIRA_PAT` | да | Personal Access Token |
| `JIRA_TIMEZONE` | нет | Часовой пояс IANA (по умолч. `Europe/Moscow`) |
| `TEMPO_API_TOKEN` | нет | Отдельный токен Tempo (берётся `JIRA_PAT`) |
| `LOG_LEVEL` | нет | `DEBUG` / `INFO` / `WARNING` / `ERROR` |
| `JIRA_HTTP_TIMEOUT` | нет | HTTP-таймаут в секундах (по умолч. `30.0`) |
| `REPORT_OUTPUT_DIR` | нет | Базовая директория отчётов (по умолч. `./reports`) |
| `REPORT_AUTHOR_NAME` | нет | Имя автора в заголовке (по умолч. `JIRA_USER`) |
| `REPORT_SECTION_MAP` | нет | JSON-словарь: ключ задачи → секция |
| `REPORT_SECTION_MAP_FILE` | нет | Путь к JSON-файлу с маппингом секций |
| `REPORT_FILENAME_PREFIX` | нет | Префикс имён файлов (по умолч. `JIRA_USER`) |
| `REPORT_STABLE_ORDER` | нет | JSON-список ключей в стабильном порядке |
| `REPORT_NON_ISSUE_SECTIONS` | нет | JSON-список не-задачных секций |

> ⚠️ **Внимание:** **Никогда** не вшивайте `JIRA_PAT` в образ. `.dockerignore`
> исключает `.env`, `.venv/`, `.history/` и артефакты сборки из контекста.

Полный справочник переменных — в [configuration.ru.md](configuration.ru.md).

---

## 🔄 CI/CD

Workflow-файлы GitHub Actions в репозитории есть (`.github/workflows/ci.yml`,
`release.yml`), но **намеренно отключены** (`if: false`) — они не запускаются
ни при push, ни по тегу `v*`.

**Канонический CI-гейт — локальный `make ci`**: линтер, тайпчекер, тесты и
сборка одной командой. Сигнал к мержу — зелёный `make ci`:

```mermaid
flowchart LR
    A[make ci] --> B[ruff check]
    A --> C[ruff format --check]
    A --> D[mypy src/]
    A --> E[pytest -q]
    A --> F[python -m build]
```

SDK-минимум проверяется отдельно через `make ci-sdk-floor` — полный прогон
против `mcp==2.0` в одноразовом venv. Заметки для контрибьюторов о гейтах:
[../NOTES.md](../NOTES.md).

---

## 🏷️ Релизы

Релиз = поднятие версии в `pyproject.toml` + запись в CHANGELOG + git-тег.
Сам выпуск — публикация wheel в PyPI, npm-обёртки и образов контейнеров в
ghcr — выполняется приватным конвейером сопровождающего и здесь не
описывается.

### 🏷️ Теги опубликованных образов

Опубликованные образы в ghcr несут ровно два вида тегов: полную версию
релиза `X.Y.Z` и `latest`. Коротких rolling-тегов (`X.Y`, `X`) реестр не
публикует.

| Релиз | Теги образа в ghcr |
| --- | --- |
| `0.11.1` | `0.11.1`, `latest` |
| `0.11.0-rc.1` (pre-release) | только `0.11.0-rc.1` — без `latest` |

Пиньте полный тег версии для воспроизводимости; `:latest` отслеживает
новейший стабильный релиз.

---

## 🪝 Pre-commit хуки

В проекте есть `.pre-commit-config.yaml`, запускающий линтер и
типизацию перед каждым коммитом:

```bash
pip install -e ".[dev]"
pre-commit install
```

| Хук | Что делает |
| --- | --- |
| `ruff check --fix` | Линт + автофикс |
| `ruff format --check` | Проверка форматирования |
| `mypy src/` | Строгая проверка типов по `src/` |
| `trailing-whitespace` / `end-of-file-fixer` / `check-yaml` / `check-added-large-files` | Стандартная гигиена |

> ⚠️ **Внимание:** Обход в экстренной ситуации: `git commit --no-verify` (используйте редко).

---

## ➡️ Дальнейшие шаги

- 📦 [installation.ru.md](installation.ru.md) — способы локальной установки
- 🏗️ [architecture.ru.md](architecture.ru.md#-безопасность-сборки-docker) — модель безопасности Docker
- ⚙️ [configuration.ru.md](configuration.ru.md) — переменные окружения для контейнера

---

> 🧭 [⬅ Индекс документации](README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [API](api.ru.md) · [Конфигурация](configuration.ru.md) · [Решение проблем](troubleshooting.ru.md) · [English version](deployment.md)
