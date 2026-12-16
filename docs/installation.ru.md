# 📦 Установка

Способы установки `jira-tempo-mcp` — четыре пути: интерактивный установщик,
pip (PyPI) / npm, из исходников, Docker.

---

## 📦 Требования

| Требование | Версия | Примечания |
| --- | --- | --- |
| Python | 3.11+ | рекомендуется 3.12 |
| pip | последняя | входит в комплект Python |
| Jira | Server / Data Center | установлен Tempo Timesheets 4.x |
| Jira PAT | — | Personal Access Token (Профиль → Personal Access Tokens) |

---

## 🚀 Путь 1 — Интерактивный установщик (рекомендуется)

Установщик создаёт venv, записывает `.env`, регистрирует MCP-сервер в VS Code
и опционально проверяет связь с Jira:

```bash
cd jira-tempo-mcp
python install.py
```

Выполняемые шаги:

1. ✅ Проверка Python ≥ 3.11
2. ✅ Создание `.venv` и установка пакета (editable, с dev-зависимостями)
3. ✅ Запись `.env` — запросы Jira URL, имени пользователя, PAT (ввод скрыт через
   `getpass`, права файла `0600`)
4. ✅ Регистрация MCP-сервера в VS Code `mcp.json` — **добавляет** запись в
   существующий файл, не перезаписывает другие серверы. Сначала создаётся
   резервная копия `mcp.json.bak`.
5. ✅ Опциональная проверка связи с Jira (`/rest/api/2/myself`)

> 💡 **Совет:** Запускайте `python install.py` в любой момент, чтобы
> перегенерировать `.env` или перерегистрировать конфигурацию VS Code.
> Установщик идемпотентен.

---

## 🤖 Путь 1b — Non-interactive installation (CI / скрипты / агенты)

Если установщик запускается без TTY (CI, скрипт, агент), используйте флаг
`--non-interactive` (алиасы `--yes`, `-n`) и передавайте параметры через CLI-флаги
или переменные окружения. Интерактивный режим остаётся значением по умолчанию
(без флага работает как раньше).

### Минимальная регистрация (без venv/pip)

Для CI и автоматизации — только пишет `.env.local` и регистрирует MCP-сервер в
`~/.config/Code/User/mcp.json`, пропуская создание venv и `pip install`:

```bash
JIRA_BASE_URL=https://jira.example.com JIRA_USER=user JIRA_PAT=*** \
  python install.py --non-interactive --register-only
```

### Полный non-interactive режим (venv + pip + .env.local + регистрация)

```bash
python install.py --non-interactive \
  --jira-base-url https://jira.example.com \
  --jira-user user \
  --jira-pat "$JIRA_PAT" \
  --jira-timezone Europe/Moscow \
  --log-level INFO
```

### Доступные флаги и переменные

| Флаг | Переменная окружения | По умолчанию | Описание |
| --- | --- | --- | --- |
| `--non-interactive` / `--yes` / `-n` | — | `false` | Пропускает все интерактивные запросы |
| `--register-only` | — | `false` | Пропускает venv/pip, только `.env.local` + регистрация в `mcp.json` |
| `--skip-vscode` | — | `false` | Пропускает регистрацию в VS Code (только `.env.local`) |
| `--jira-base-url` | `JIRA_BASE_URL` | — | Base URL вашего Jira |
| `--jira-user` | `JIRA_USER` | — | Имя пользователя Jira |
| `--jira-pat` | `JIRA_PAT` | — | Personal Access Token (читается также из env, не логируется) |
| `--jira-timezone` | `JIRA_TIMEZONE` | `Europe/Moscow` | IANA timezone |
| `--log-level` | `LOG_LEVEL` | `INFO` | DEBUG/INFO/WARNING/ERROR |

### Поведение при отсутствии обязательных значений

В non-interactive режиме обязательные переменные (`JIRA_BASE_URL`, `JIRA_USER`,
`JIRA_PAT`) разрешаются в следующем порядке: CLI-флаг → переменная окружения →
существующий `~/.config/Code/User/.env.local` → существующий проектный `.env`.

> ⚠️ **Важно:** значения из `.env.example` **не используются** как реальное
> значение — это плейсхолдеры (`your-username`, `your_personal_access_token_here`)
> и они не маскируют отсутствие настоящих данных.

Если ни один источник не предоставляет обязательное значение, установщик
выводит понятную ошибку в stderr с перечнем отсутствующих переменных и
завершается с кодом 1 (не падает с `KeyError`). В этом случае значение из
`.env.example` также не считается «настоящим» — это плейсхолдеры.

```text
Missing required configuration in non-interactive mode.
Non-interactive mode requires the following variables but they are missing
(not set via CLI flag, env var, or existing .env.local):
  • JIRA_PAT
Provide them via flags (--jira-base-url, --jira-user, --jira-pat) or env vars
(JIRA_BASE_URL, JIRA_USER, JIRA_PAT), or run without --non-interactive for
interactive setup.
```

### Пропуск регистрации в VS Code

Если нужен только `.env.local` (например, для Docker-only окружения):

```bash
python install.py --non-interactive --skip-vscode \
  --jira-base-url https://jira.example.com \
  --jira-user user \
  --jira-pat "$JIRA_PAT"
```

### Совместимость с CLI диспетчером

Установщик также доступен через CLI-диспетчер пакета:

```bash
jira-tempo-mcp install --non-interactive --register-only   # эквивалент python install.py
```

> ⚠️ **Важно:** `jira-tempo-mcp install` требует git clone (editable-установку).
> `install.py` — это dev-setup скрипт: он создаёт venv, пишет `.env`, регистрирует MCP
> и копирует agent из `copilot-integration/`. Для этого нужен доступ к дереву репозитория
> (`.env.example`, `copilot-integration/`, `pyproject.toml`). При установке через wheel
> или Docker этих файлов нет — команда выведет понятную ошибку с инструкцией.
> Для Docker-использования установка не нужна: сервер запускается напрямую через
> `docker run` (см. [Путь 4](#-путь-4--docker)).

---

## 📥 Путь 2 — pip (PyPI) и npm

Установка из пакетного индекса — либо Python-пакет с PyPI, либо npm-обёртка
(она ставит Python-пакет под капотом и проксирует все подкоманды в тот же CLI):

```bash
pip install jira-tempo-mcp
# или npm-обёртка (ставит Python-пакет через pipx → pip)
npm i -g jira-tempo-mcp
```

> 💡 **Совет:** пакет опубликован на PyPI и npm — оба индекса являются
> основными каналами установки. Конкретную версию можно запиннить:
> `pip install jira-tempo-mcp==0.10.1`.

> ⚠️ **Поддерживаемый рантайм:** dedicated venv из `scripts/install.sh`
> (Путь 1) — единственный поддерживаемый рантайм. Установка Python-пакета
> через pipx или npm-обёртку НЕ входит в него — `jira-tempo-mcp doctor` и
> установщик пометят такие установки как чужие (foreign) и напечатают
> команды удаления.

Дальше запускайте что нужно:

```bash
jira-tempo-mcp serve              # запустить MCP-сервер (stdio)
jira-tempo-mcp update             # самообновление (pip upgrade)
jira-tempo-mcp install-specialist # установить skill специалиста в AI-оболочки
```

Конфигурация читается из переменных окружения или файла `.env` в рабочей
директории. См. [configuration.ru.md](configuration.ru.md).

> 💡 **Совет:** самообновление wheel-установки — одна команда:
> `jira-tempo-mcp update` (сама запускает `pip install --upgrade
> jira-tempo-mcp`). Editable-установка вместо этого получает
> `git pull --ff-only` с переустановкой; см. [`update`](cli.ru.md#-update).

### 🤖 Установка агента-специалиста (AI-оболочки)

Интеграционные артефакты поставляются **внутри wheel** (данные пакета
`jira_tempo_mcp.integration`), поэтому `install-specialist` работает с любой
pip/npm-установкой — git clone для него **не** нужен. Прежний интерактивный
`jira-tempo-mcp install` (настройка `.env`) по-прежнему требует git clone
(см. Путь 1 выше).

```bash
jira-tempo-mcp install-specialist                  # все поддерживаемые оболочки
jira-tempo-mcp install-specialist --harness copilot
jira-tempo-mcp install-specialist --list
jira-tempo-mcp install-specialist --remove
```

Статус поддержки по оболочкам — полный набор флагов и поведение в
[cli.ru.md](cli.ru.md#-install-specialist):

| Оболочка | Статус | Места установки |
| --- | --- | --- |
| `copilot` | ✅ поддерживается | `~/.copilot/agents/jtm-jira-tempo-reports.agent.md` + `~/.copilot/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`) |
| `zcode` | ✅ поддерживается | `~/.zcode/agents/jtm-jira-tempo-reports.md` (агент) + `~/.zcode/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`) |
| `claude` | ✅ поддерживается | `~/.claude/skills/jira-tempo-reports/` — только каталог skills, без файла агента (VS Code кросс-сканирует каталог агентов claude и показывает дублирующуюся запись в picker) |
| `pi` | ✅ поддерживается | `~/.pi/agent/skills/jira-tempo-reports/` (только skills: нет конвенции файлов агента) |
| `hermes` | ✅ поддерживается | `~/.hermes/skills/jira-tempo-reports/` (только skills: агенты — рантайм-профили) |
| `opencode` | ✅ поддерживается | `~/.config/opencode/skills/jira-tempo-reports/` (конвенция только skills) |
| `codex` | ⏭️ пропускается | нет конвенции файлов агента — `AGENTS.md` управляется системой |

---

## 🔧 Путь 3 — из исходников

```bash
git clone https://github.com/Korrnals/jira-tempo-mcp.git
cd jira-tempo-mcp
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
jira-tempo-mcp serve
```

> 💡 **Совет:** В Windows PowerShell замените `source .venv/bin/activate` на
> `.venv\Scripts\Activate.ps1`.

---

## 🐳 Путь 4 — Docker

Образ публикуется в GitHub Container Registry при каждом теге `v*`:

```bash
docker run -i --rm \
  --env-file .env \
  ghcr.io/korrnals/jira-tempo-mcp:latest
```

Контейнер запускает `jira-tempo-mcp serve` через stdio. Секреты **никогда**
не вшиваются в образ — передавайте их при запуске через `--env-file` или
Kubernetes Secret. См. [deployment.ru.md](deployment.ru.md).

---

## 🔁 Режимы установки

Пути 2–4 кладут на диск один и тот же пакет тремя разными способами —
разница проявляется при обновлении:

| Режим | Как поставили | Обновление до свежей версии |
| --- | --- | --- |
| **Wheel** (пакетный индекс) | `pip install jira-tempo-mcp` / `pipx` или npm-обёртка (она ставит тот же Python-пакет) | `jira-tempo-mcp update` (запускает `pip install --upgrade jira-tempo-mcp`) либо pip-команда напрямую |
| **Editable** (git-clone) | `pip install -e .` из склонированного репозитория | `jira-tempo-mcp update` определяет режим и выполняет `git pull --ff-only` в чекауте, затем `pip install -e .` для обновления метаданных — либо выполните оба шага вручную |
| **Docker-образ** | `ghcr.io/korrnals/jira-tempo-mcp`, теги `:X.Y.Z` и `:latest` | `docker pull` свежего тега и перезапуск контейнера |

> ⚠️ pipx/npm-путь установки Python-пакета (колонка «Wheel» выше) НЕ входит
> в поддерживаемый рантайм — `jira-tempo-mcp doctor` и `scripts/install.sh`
> пометят такие установки как foreign (dedicated venv — единственный
> поддерживаемый).

`update` классифицирует установку по pip'овскому `direct_url.json` на режимы
`wheel` и `editable` и печатает определённый режим первой строкой. Если
пакет вообще не установлен через pip (Docker-образ, запуск через голый
`PYTHONPATH`), команда не угадывает — печатает подсказку под ваш способ
установки и выходит, ничего не меняя. Полное поведение — в
[`update`](cli.ru.md#-update).

> 💡 **Совет: как понять, какой у вас режим.** `pip show jira-tempo-mcp`
> печатает строку `Editable project location` для editable-установки; для
> wheel-установки такой строки нет (маркер под капотом — pip'овский
> `direct_url.json`). Если вы запускаете `jira-tempo-mcp` прямо из чекаута
> репозитория — почти наверняка у вас editable.

---

## 🛠️ Создание venv вручную

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
```

Экстра `[dev]` устанавливает `ruff`, `mypy`, `pytest`, `pytest-asyncio`,
`types-pytz` и `pre-commit`.

---

## 🔍 Проверка установки

```bash
# Версия
jira-tempo-mcp --version

# Запуск сервера (stdio)
jira-tempo-mcp serve
```

Если сервер запускается и пишет в stderr `Starting jira-tempo-mcp for
<your-jira-url>`, установка корректна. Сервер работает через stdio — читает
JSON-RPC из stdin и пишет в stdout.

---

## ➡️ Дальнейшие шаги

- ⚙️ [configuration.ru.md](configuration.ru.md) — все переменные окружения
- 🔌 [mcp-integration.ru.md](mcp-integration.ru.md) — подключение сервера к VS Code
- 🖥️ [cli.ru.md](cli.ru.md) — справочник CLI-команд

---

> 🧭 [⬅ Индекс документации](README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [API](api.ru.md) · [Конфигурация](configuration.ru.md) · [Решение проблем](troubleshooting.ru.md) · [English version](installation.md)
