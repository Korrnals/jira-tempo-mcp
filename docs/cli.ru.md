# 🖥️ Справочник CLI

Консольный скрипт `jira-tempo-mcp` переключает между MCP-сервером,
интерактивным установщиком, деинсталлятором, командой самообновления,
установщиком специалиста и локальной диагностикой окружения.

---

## 🖥️ Команды

```text
jira-tempo-mcp                  # запустить MCP-сервер (по умолчанию = serve)
jira-tempo-mcp serve            # запустить MCP-сервер (stdio)
jira-tempo-mcp doctor           # локальная диагностика окружения (read-only)
jira-tempo-mcp install          # установщик (git-чекат: venv + .env; wheel: .env.local + mcp.json)
jira-tempo-mcp uninstall        # откатить установку
jira-tempo-mcp update           # самообновление установленного пакета
jira-tempo-mcp install-specialist  # установить skill специалиста в AI-оболочки
jira-tempo-mcp --version        # показать версию
jira-tempo-mcp --help           # показать справку
```

---

## 🚀 `serve`

Запускает MCP-сервер через stdio. Читает JSON-RPC из stdin, пишет в stdout,
логи в stderr. Это действие по умолчанию, если подкоманда не указана.

```bash
# внутри venv
jira-tempo-mcp serve

# или через модуль пакета
python -m jira_tempo_mcp.server
```

Сервер читает конфигурацию из переменных окружения / `.env` при запуске.
См. [configuration.ru.md](configuration.ru.md).

---

## 📦 `install`

Два режима, выбираются автоматически:

- **Git-чекат (editable-установка)** — запускает интерактивный установщик
  репозитория (`install.py`). Создаёт venv, записывает `.env`, регистрирует
  MCP-сервер в VS Code `mcp.json` и опционально проверяет связь с Jira.
- **Wheel / pip-установка** — запускает встроенный конфигуратор
  (`jira_tempo_mcp.installer`): пишет пользовательский `.env.local` VS Code
  (учётные данные, слияние с сохранением чужих ключей, chmod 600),
  регистрирует `jira-tempo` в пользовательском `mcp.json` (сначала резервная
  копия; `command` = текущий интерпретатор + `-m jira_tempo_mcp.server`,
  `envFile` = абсолютный путь к `.env.local`), устанавливает JTM-специалиста
  и выполняет read-only проверку связи (`/myself` — отказоустойчивая:
  недоступная Jira не проваливает установку). Git-чекат не нужен.

```bash
jira-tempo-mcp install
# в git-чекате эквивалентно:
python install.py
```

Приоритет значений (в обоих режимах): флаг CLI → env-переменная → значение из
существующего `.env.local` → интерактивный запрос с умолчанием. Секреты (PAT)
вводятся скрытым вводом и никогда не печатаются.

Полное описание — в [installation.ru.md](installation.ru.md).

### 🔧 Флаги установщика

Флаги, общие для обоих режимов (полезны в CI, headless-окружениях или при
перезапуске только части настройки):

| Флаг | Эффект |
| --- | --- |
| `-n` / `--non-interactive` / `--yes` | Запуск без запросов; значения берутся из флагов / env-переменных / умолчаний |
| `--no-agent` | Пропустить установку агента/специалиста (по умолчанию устанавливается) |
| `--skip-vscode` | Пропустить регистрацию в VS Code `mcp.json` (только записать `.env.local`) |
| `--jira-base-url` | Переопределить `JIRA_BASE_URL` (по умолч.: env-переменная) |
| `--jira-user` | Переопределить `JIRA_USER` (по умолч.: env-переменная) |
| `--jira-pat` | Переопределить `JIRA_PAT` (по умолч.: env-переменная) |
| `--jira-timezone` | Переопределить `JIRA_TIMEZONE` (по умолч.: `Europe/Moscow`) |
| `--log-level` | Переопределить `LOG_LEVEL` (по умолч.: `INFO`) |

Дополнительно в wheel-режиме:

| Флаг | Эффект |
| --- | --- |
| `--skip-check` | Пропустить read-only проверку связи с Jira (по умолчанию включена, отказоустойчивая) |

Флаги только `install.py` (editable-режим):

| Флаг | Эффект |
| --- | --- |
| `--register-only` | Пропустить venv/pip — только записать `.env.local` и зарегистрировать в `mcp.json` |
| `--uninstall-agent` | Удалить только агент Copilot Chat + skill + `JTM_AGENT.md`, затем выйти |

В неинтерактивном режиме отсутствие обязательной переменной (`JIRA_BASE_URL`,
`JIRA_USER`, `JIRA_PAT`) завершает установку с кодом `1` и понятным
сообщением — значения никогда не подменяются плейсхолдерами.

Пример — только регистрация, неинтерактивно:

```bash
python install.py --non-interactive --register-only
```

Wheel-установка, неинтерактивно (CI / агенты):

```bash
jira-tempo-mcp install --non-interactive \
  --jira-base-url https://jira.example.com \
  --jira-user me --jira-pat "$JIRA_PAT"
```

---

## ⬆️ `update`

Самообновляет установленный пакет. Определяет способ установки (по
`direct_url.json` от pip) и выполняет соответствующую процедуру:

| Способ установки | Что выполняется |
| --- | --- |
| Wheel / пакетный индекс (PyPI, wheel-файл, локальная не-editable установка) | `pip install --upgrade jira-tempo-mcp` |
| Editable (`pip install -e .` из git-клона) | `git pull --ff-only` в клоне, затем `pip install -e .` для обновления метаданных |
| Не установлен через pip (Docker-образ, запуск через `PYTHONPATH`) | Не угадывает — печатает подсказку для каждого способа (например, `docker pull ghcr.io/korrnals/jira-tempo-mcp:latest`) и выходит с кодом `1` |

```bash
jira-tempo-mcp update
```

Пример вывода (wheel-установка):

```text
Install mode: wheel — installed from a package index (no direct_url.json)
--> pip install --upgrade jira-tempo-mcp: /path/to/python -m pip install --upgrade jira-tempo-mcp
Update complete.
Version: 0.6.2 -> 0.6.3
If an MCP server (jira-tempo-mcp serve) is running, restart it to pick up the new code.
[copilot] VS Code Copilot Chat (agents + skills)
  installed jtm-jira-tempo-reports.agent.md: /home/user/.copilot/agents/jtm-jira-tempo-reports.agent.md
  ...
specialist refreshed: 0.6.2 -> 0.6.3
```

Примечания:

- pip запускается через **текущий интерпретатор** (`sys.executable -m pip`) —
  обновление попадает в то же окружение/venv, из которого вызвали `update`.
- Ошибка любого шага прерывает обновление — больше ничего не меняется; код
  выхода `1`.
- **Автообновление специалиста** — после успешного обновления оболочки,
  записанные `install-specialist` в
  [файл состояния](#-файл-состояния-специалиста-автообновление-при-update), переустанавливаются из новых
  данных пакета (`specialist refreshed: <старая> -> <новая>`). Неизвестные
  имена игнорируются; ошибка по отдельной оболочке печатает предупреждение и
  не меняет код выхода. Без файла состояния печатается одна подсказка
  (`run install-specialist to enable specialist auto-refresh on update`).
- Не принимает флагов; неизвестный флаг завершается с кодом `2`.

---

## 🤖 `install-specialist`

Устанавливает специалиста **JTM: Jira Tempo Reports** в AI-оболочки —
набор устанавливаемых файлов зависит от оболочки (см. таблицу ниже).
Работает идемпотентно: повторная установка
перезаписывает файлы JTM, предварительно создавая резервную копию
(`~/.copilot/.backups/<name>.bak.YYYYMMDD-HHMMSS` — вне каталогов оболочки,
каталоги оболочки остаются чистыми); чужие файлы не затрагиваются.
Обратимо через `--remove`, который также вычищает остатки старых установок
(JTM-файлы в `~/.claude/agents/`, резервные копии `.bak.*` рядом с файлами
JTM). Успешная установка также записывает имена оболочек в файл состояния
(см. ниже), который `update` использует для автообновления специалиста;
успешный `--remove` удаляет его.

### 🔧 Флаги

| Флаг | Эффект |
| --- | --- |
| `--harness NAME` | Установить только в указанную оболочку; флаг повторяемый (`--harness copilot --harness claude`); по умолчанию: все поддерживаемые (неподдерживаемые пропускаются с явной причиной) |
| `--list` | Показать статус поддержки всех зарегистрированных оболочек и выйти |
| `--remove` | Удалить специалиста из выбранных оболочек (по умолчанию: из всех); удаляет только файлы JTM; если удалять нечего, печатает «nothing to remove — already clean»; также вычищает остатки старых установок (JTM-файлы в `~/.claude/agents/`, резервные копии `.bak.*`) и печатает их количество |

`--harness`, `--list` и `--remove` взаимоисключающие. Неизвестые имена
оболочек отклоняются до любой записи.

### 🧩 Поддержка оболочек

| Оболочка | Статус | Устанавливаемые файлы |
| --- | --- | --- |
| `copilot` | ✅ поддерживается | `~/.copilot/agents/jtm-jira-tempo-reports.agent.md`, `~/.copilot/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) |
| `zcode` | ✅ поддерживается | `~/.zcode/agents/jtm-jira-tempo-reports.md` (агент, frontmatter `name`/`description`/`tools`), `~/.zcode/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) |
| `claude` | ✅ поддерживается | `~/.claude/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) — только каталог skills, без файла агента (VS Code кросс-сканирует каталог агентов claude и показывает дублирующуюся запись в picker) |
| `pi` | ✅ поддерживается | `~/.pi/agent/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) — только каталог skills: у pi нет конвенции файлов агента |
| `hermes` | ✅ поддерживается | `~/.hermes/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) — только каталог skills: агенты hermes — рантайм-профили, а не md-файлы |
| `opencode` | ✅ поддерживается | `~/.config/opencode/skills/jira-tempo-reports/` (`SKILL.md` + `JTM_AGENT.md`; с 0.11.0 там же и `jira-tempo-tracking-profile/` с теми же двумя файлами) — только каталог skills |
| `codex` | ⏭️ пропускается | не поддерживается: нет конвенции файлов агента — `AGENTS.md` управляется системой, безопасная ручная установка не определена |

Фактический вывод `--list`:

```text
Supported harnesses:
  copilot    supported                                               VS Code Copilot Chat (agents + skills)
  zcode      supported                                               ZCode (agents + skills)
  claude     supported                                               Claude Code (skills directory)
  pi         supported                                               pi coding agent (skills directory)
  hermes     supported                                               Hermes agent (skills directory)
  opencode   supported                                               OpenCode (skills directory)
  codex      skipped — unsupported: no agent-file convention (AGENTS.md is machine-managed; safe manual placement is not defined) OpenAI Codex CLI
```

### 💡 Примеры

```bash
# Установить во все поддерживаемые оболочки (по умолчанию)
jira-tempo-mcp install-specialist

# Только конкретные оболочки
jira-tempo-mcp install-specialist --harness copilot --harness claude

# Показать статус поддержки
jira-tempo-mcp install-specialist --list

# Удалить (из всех, либо выбранных через --harness)
jira-tempo-mcp install-specialist --remove
```

Неизвестное имя оболочки (usage-блок опущен):

```text
jira-tempo-mcp install-specialist: error: unknown harness(es): nonexistent.
Known: claude, codex, copilot, hermes, opencode, pi, zcode. Use --list to show support status.
```

### 📄 Файл состояния специалиста (автообновление при update)

Каждая успешная установка записывает имена установленных оболочек в файл
состояния — `$XDG_STATE_HOME/jira-tempo-mcp/specialist-state.json`, если
задан `XDG_STATE_HOME`, иначе
`~/.local/state/jira-tempo-mcp/specialist-state.json`:

```json
{
  "harnesses": ["copilot", "zcode", "claude"],
  "specialist_version": "0.6.2",
  "updated_at": "2026-10-02T18:00:00.000000+00:00"
}
```

- Повторная установка (полная или через `--harness`) перезаписывает файл на
  месте — набор записей только пополняется, дубликатов нет.
- Успешный `--remove` удаляет файл.
- `jira-tempo-mcp update` после успешного обновления читает файл и
  переустанавливает специалиста из новых данных пакета в каждую записанную
  оболочку — см. [`update`](#️-update).

Работает при установке **из wheel** — интеграционные файлы поставляются внутри
wheel (`jira_tempo_mcp.integration`), git clone не нужен. Прежний интерактивный
`jira-tempo-mcp install` (настройка `.env`) по-прежнему требует git clone;
см. [installation.ru.md](installation.ru.md).

---

## 🗑️ `uninstall`

Два режима, зеркальные `install`:

- **Git-чекат (editable)** — откатывает полную установку в 4 шага:
  1. ✅ Удалить `jira-tempo` из VS Code `mcp.json` (сначала резервная копия
     `mcp.json.bak`; другие серверы сохраняются).
  2. ⚠️ Удалить `.env` — опционально, **по умолчанию: Нет**. Необратимо; требует
     явного подтверждения. Значение PAT не выводится.
  3. ⚠️ Удалить pip-пакет из venv — опционально, **по умолчанию: Нет**. Сама
     директория `.venv` сохраняется.
  4. ✅ Вывести сводку с дальнейшими шагами.
- **Wheel / pip-установка** — запускает встроенный деинсталлятор: удаляет
  запись `jira-tempo` из пользовательского `mcp.json` (сначала резервная
  копия), удаляет JTM-специалиста из AI-оболочек и спрашивает (по умолчанию:
  да), удалять ли управляемые ключи `JIRA_*` из `.env.local` (чужие ключи
  сохраняются). Сам pip-пакет **никогда** не удаляется автоматически — в
  сводке печатается подсказка `pip uninstall jira-tempo-mcp`.

```bash
jira-tempo-mcp uninstall
```

---

## 🩺 `doctor`

Локальная диагностика окружения — только чтение: без сети и без записей.
Печатает компактный отчёт и финальный вердикт. Код выхода `0`, если всё в
порядке (замечания WARN допустимы), `1` — если найдена хотя бы одна
проблема PROBLEM. Прогон только с INFO-замечаниями остаётся exit `0` и
рендерится как «Вердикт: OK (замечаний INFO: N)».

```bash
jira-tempo-mcp doctor
```

Секции:

| Секция | Что проверяется |
| --- | --- |
| Runtime | версия Python против `requires-python`, путь executable, venv или нет, версия пакета (из pip-метаданных), editable/wheel + расположение `dist-info`, распознавание типа установки (официальный каталог инсталлера / editable repo checkout / pip `--user` / неопознанное) |
| SDK | установленная версия `mcp` против поддерживаемого диапазона (константа диапазона синхронизирована с `pyproject.toml` guard-тестом). mcp 1.x → PROBLEM «сломан: старый SDK, AttributeError list_tools; pip install 'mcp>=2,<3'»; mcp 3.x+ → неподдерживаемый мажор |
| Креды | `JIRA_PAT` / `JIRA_BASE_URL` / `JIRA_USER` — источник (env или dotenv-файл) и безопасный отпечаток (`len` + последние 4 символа; короткие значения ≤ 8 символов — только `len`); значения никогда не печатаются. Дивергенция env-vs-file (протухшее env-значение перебивает свежий файл через `load_dotenv(override=False)`) — PROBLEM с советом `unset JIRA_PAT JIRA_BASE_URL JIRA_USER` |
| Чужие установки | venv под pipx, user-site pip, `~/.venvs/jira-tempo-mcp`, дубликаты консольного скрипта по PATH — каждая находка с командой удаления. Dedicated venv из `scripts/install.sh` — единственный поддерживаемый рантайм |
| Легаси-контуры | легаси `~/.config/Code/User/mcp.json` с упоминанием `jira-tempo` (info — целевой контур: `~/.copilot/mcp-config.json` + плагинный носитель; doctor только читает) и пометка дистробокс-окружения (установки вне `$HOME` невидимы для лаунчеров) |

Метки секций выводятся по-русски — в едином стиле с ремедиациями продукта
(см. `config.py`). Пример вывода (сокращён):

```text
== Runtime ==
python 3.12.3 (requires-python >=3.11): OK
executable: /home/user/.local/share/jira-tempo-mcp/.venv/bin/python (venv)
package: jira-tempo-mcp 0.11.1 (editable repo checkout)
origin: file:///home/user/src/jira-tempo-mcp
расположение: официальная установка инсталлера (dedicated venv)

== SDK ==
mcp SDK 2.3.0 — в поддерживаемом диапазоне >=2.0,<3

== Креды ==
JIRA_PAT: env — len=40 last4=a1b2

Вердикт: OK
```

---

## ℹ️ `--version` / `--help`

```bash
jira-tempo-mcp --version
# jira-tempo-mcp 0.6.2

jira-tempo-mcp --help
# выводит блок использования, показанный выше
```

---

## 🔧 Прямой вызов модуля

Если консольный скрипт не в `PATH` (например, запуск вне venv), вызовите
модуль напрямую:

```bash
python -m jira_tempo_mcp.server        # serve
python -m jira_tempo_mcp               # __main__ диспетчеризует на serve
python -m jira_tempo_mcp.cli --version # версия через диспетчер
python -m jira_tempo_mcp.cli doctor    # диагностика окружения
python -m jira_tempo_mcp.cli update    # самообновление
python -m jira_tempo_mcp.cli install-specialist --list
python install.py                      # install
python install.py uninstall            # uninstall
```

---

## 📊 Коды выхода

| Код | Значение |
| --- | --- |
| `0` | ✅ успех (для `doctor`: нет проблем PROBLEM; WARN допустим) |
| `1` | ❌ ошибка подкоманды (установщик/деинсталлятор, `update`, `install-specialist`); для `doctor`: найдена хотя бы одна проблема PROBLEM |
| `2` | ❌ неизвестная подкоманда, флаг или имя оболочки |

---

## ➡️ Дальнейшие шаги

- 🌐 [api.ru.md](api.ru.md) — MCP-инструменты, которые открывает `serve`
- 📦 [installation.ru.md](installation.ru.md) — пошаговое описание установщика
- ⚙️ [configuration.ru.md](configuration.ru.md) — переменные окружения при запуске

---

> 🧭 [⬅ Индекс документации](README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [API](api.ru.md) · [Конфигурация](configuration.ru.md) · [Решение проблем](troubleshooting.ru.md) · [English version](cli.md)
