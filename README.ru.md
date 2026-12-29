# jira-tempo-mcp

![banner](docs/assets/banner.svg)

[![Python 3.11+](https://img.shields.io/badge/python-3.11+-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](#лицензия)
[![Docker](https://img.shields.io/badge/docker-ghcr.io-blue.svg)](https://github.com/Korrnals/jira-tempo-mcp/pkgs/container/jira-tempo-mcp)

MCP-сервер для **самохостинг-инстанса Jira (Server / Data Center) + Tempo Timesheets 4**.
Учитывайте время, просматривайте worklog'и и создавайте еженедельные отчёты —
всё из вашего AI-агента (Copilot, Claude и др.) через Model Context Protocol.

> [!TIP]
> 📚 **Ищете примеры?** В [разделе примеров](docs/examples/README.ru.md) — готовые к копированию кейсы для каждой функции: учёт времени, отчёты, декомпозиция задач, шаблоны — с точными запросами для вашего AI-агента.

> 📖 **English version:** [README.md](README.md)

## 📚 Документация

| Документ | Описание |
|----------|---------|
| ⭐ **[Примеры](docs/examples/README.ru.md)** | **Готовые кейсы для каждой функции — учёт времени, отчёты, декомпозиция задач, шаблоны (EN: [docs/examples/README.md](docs/examples/README.md))** |
| [Быстрый старт](#-быстрый-старт) | Установка и первый отчёт меньше чем за минуту (ниже в этом README) |
| [Установка](docs/installation.ru.md) | Установка и настройка |
| [API-справочник](docs/api.ru.md) | Полное описание MCP-инструментов с параметрами и примерами |
| [Документация агента (JTM_AGENT.md)](copilot-integration/JTM_AGENT.md) | Агент отчётов JTM: матрица 7 типов отчётов, сценарии, правила |
| [Развёртывание](docs/deployment.ru.md) | Docker и варианты развёртывания |
| [Возможности](docs/features.ru.md) | Карта возможностей — что делают 30 MCP-инструментов, CLI и агент |
| [NOTES](NOTES.md) | Заметки сопровождающего и контрибьютора — quality-гейты, флаги установщика, правила документации |
| [Конфигурация](docs/configuration.ru.md) | Переменные окружения |
| [Отчёты](docs/reports.ru.md) | Форматы отчётов (txt, md, json) и шаблоны |
| [Шаблоны](docs/templates.ru.md) | Справочник по своим шаблонам отчётов (Jinja2 + Python) |
| [Шаблоны задач](docs/task-templates.ru.md) | Справочник по шаблонам задач (родительская задача + дочерние из YAML) |
| [Архитектура](docs/architecture.ru.md) | Архитектура проекта и проектные решения |
| [CLI](docs/cli.ru.md) | Командная строка |
| [Решение проблем](docs/troubleshooting.ru.md) | Частые проблемы и решения |
| [MCP-интеграция](docs/mcp-integration.ru.md) | Интеграция с MCP-клиентами (VS Code и др.) |
| [CHANGELOG](CHANGELOG.md) | История изменений |

---

## 📋 Возможности

Один пакет, три лица: **MCP-сервер** с **30 инструментами**, **CLI**
(`jira-tempo-mcp`) и standalone **AI-агент отчётов** (JTM).

| Группа | Инструментов | Что делает |
| --- | --- | --- |
| 🔍 Чтение и осмотр | 12 | метаданные задач, поиск по JQL, просмотр worklog'ов, избранные задачи, задачи пользователя, поиск пользователей, атрибуты Tempo, опции полей, проекты и типы задач |
| ⏱️ Учёт времени | 4 | создать worklog (одиночно / пакетно, атрибуты на запись), исправить или удалить worklog (с подтверждения владельца) |
| 🧩 Задачи, шаблоны и декомпозиция | 6 | создать и связать задачи, обнаружение полей, комментарии, шаблоны задач → родительская задача + упорядоченные подзадачи |
| 📊 Отчёты | 7 | еженедельный / командный / отчёт по задачам в `txt` / `md` / `json`, статус недели, поиск пропусков, список и предпросмотр шаблонов |
| 🩺 Диагностика | 1 | проверка связности и API (read-only) |

Карта возможностей: [docs/features.ru.md](docs/features.ru.md) ·
Полный справочник инструментов: [docs/api.ru.md](docs/api.ru.md).

---

## 🚀 Быстрый старт

**Установка одной командой:**

```bash
curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash
```

Или из пакетных индексов:

```bash
pip install jira-tempo-mcp      # PyPI
npm i -g jira-tempo-mcp         # npm-обёртка (ставит Python-пакет)
```

Затем настройте учётные данные + VS Code и установите агента отчётов
(работает и для wheel/pip-установки — git-клон не нужен):

```bash
jira-tempo-mcp install             # пишет .env.local, регистрирует MCP-сервер в mcp.json
jira-tempo-mcp install-specialist  # ставит JTM-агента в AI-оболочки
```

> 💡 **Совет:** установщик идемпотентен, не требует `sudo` и по умолчанию
> ставит standalone-агента **JTM: Jira Tempo Reports** (`--no-agent` пропускает
> его — см. [§Агент JTM](#-агент-jtm-standalone-агент-для-copilot-chat)).
> Неинтерактивный режим: `--non-interactive --jira-base-url ... --jira-user ... --jira-pat ...`.

**Обновление / удаление:**

```bash
jira-tempo-mcp update    # pip upgrade (wheel) — или git pull + переустановка (editable)
```

Полное удаление (MCP-сервер + агент Copilot Chat + skill):
`curl -fsSL https://raw.githubusercontent.com/Korrnals/jira-tempo-mcp/main/scripts/install.sh | bash -- --uninstall`
или `python install.py uninstall` из клона. Только агент (MCP-сервер
остаётся): `python install.py --uninstall-agent`.

**Docker:**

```bash
cp .env.example .env  # впишите JIRA_BASE_URL, JIRA_USER, JIRA_PAT (chmod 600, в .gitignore)
docker run -i --rm --env-file .env ghcr.io/korrnals/jira-tempo-mcp:0.11.0
# или docker compose (docker-compose.yml в корне репо): docker compose up -d
```

> **Примечание (контейнеры):** канал ghcr активен — **0.11.0** и **latest**
> публикуются релизным пайплайном мейнтейнера после тегирования; основные
> каналы остаются PyPI и npm. Пиньте `:0.11.0` для воспроизводимости;
> `:latest` отслеживает новейший релиз.

---

## ⚙️ Настройка

Вся конфигурация — через переменные окружения. Обязательные:

| Переменная | Описание |
| --- | --- |
| `JIRA_BASE_URL` | Базовый URL Jira без слэша на конце |
| `JIRA_USER` | Имя пользователя Jira (логин) |
| `JIRA_PAT` | Personal Access Token — 🔑 **никогда не коммитьте** |

Опциональные: `JIRA_TIMEZONE`, `TEMPO_API_TOKEN`, `LOG_LEVEL`,
`JIRA_HTTP_TIMEOUT`, переменные отчётов (`REPORT_*`) и переопределения
шаблонов задач (`JTM_TEMPLATES_DIR`).

Полный справочник: [docs/configuration.ru.md](docs/configuration.ru.md).

## 🔌 MCP-интеграция

Сервер работает через **stdio** и регистрируется в VS Code `mcp.json`:

```json
{
  "servers": {
    "jira-tempo": {
      "command": "${workspaceFolder}/.venv/bin/python",
      "args": ["-m", "jira_tempo_mcp.server"],
      "envFile": "/home/your-username/.config/Code/User/.env.local",
      "env": {
        "JIRA_BASE_URL": "https://jira.example.com",
        "JIRA_USER": "your-username",
        "PYTHONPATH": "${workspaceFolder}/src"
      }
    }
  }
}
```

> 💡 **Совет:** используйте **абсолютные пути** для `envFile` — `~` не работает
> в sandbox-окружениях (distrobox, snap, контейнеры). На wheel/pip-установке
> указывайте `command` на консольную команду `jira-tempo-mcp`
> (`args: ["serve"]`, без `PYTHONPATH`). `jira-tempo-mcp install` пишет запись сам.

Полное руководство, включая не-VS Code оболочки:
[docs/mcp-integration.ru.md](docs/mcp-integration.ru.md).

<details>
<summary><b>🖥️ CLI</b></summary>

```text
jira-tempo-mcp                  # запустить MCP-сервер (по умолчанию)
jira-tempo-mcp doctor           # локальная диагностика окружения (read-only)
jira-tempo-mcp install          # интерактивный установщик
jira-tempo-mcp update           # самообновление (pip upgrade / git pull)
jira-tempo-mcp install-specialist  # установить JTM-агента в AI-оболочки
```

Полный справочник: [docs/cli.ru.md](docs/cli.ru.md).

</details>

<details>
<summary><b>🔒 Безопасность</b></summary>

- **🔑 Токены не покидают локальный процесс** — `JIRA_PAT` отправляется только
  на инстанс Jira через HTTPS.
- **🛡️ TLS-верификация всегда включена**, **HTTP-редиректы отключены**
  (`follow_redirects=False`) — предотвращает утечку PAT через редирект.
- **👁️ Токены замаскированы в логах** — `Config.__repr__` заменяет `JIRA_PAT` на `***`.
- **✅ Валидация ввода** — ключи задач, даты и `output_dir` (защита от path
  traversal) проверяются перед любым вызовом API.
- **🐳 Docker** — многостадийная сборка, non-root пользователь, секреты никогда
  не вшиваются в образ.

Полная модель: [docs/architecture.ru.md#безопасность](docs/architecture.ru.md#-безопасность).

</details>

<details>
<summary><b>🛠️ Разработка</b></summary>

Канонический quality-гейт — `make ci` (линтер + тайпчекер + тесты + сборка) —
GitHub Actions в этом репозитории отключены, поэтому сигнал к мержу — зелёный
`make ci`. Стратегия venv/worktree, флаги установщика и правила документации: [NOTES.md](NOTES.md).

</details>

## 🤖 Агент JTM (standalone-агент для Copilot Chat)

Standalone AI-агент, который предсказуемо строит отчёты по журналу работ
Jira/Tempo, вызывая генераторы MCP-сервера `jira-tempo`. IDE-agnostic знания
([copilot-integration/JTM_AGENT.md](copilot-integration/JTM_AGENT.md) —
матрица из 7 типов отчётов, сценарии, правила), поверх — тонкая обёртка
для VS Code Copilot Chat. Вместе с агентом ставятся два skill: picker-флоу
отчётов и **профиль стиля трекинга** (issue #57) — агент учится, как именно
вы трекаете время (только чтение), сохраняет переиспользуемый
`profile-<username>.md`, задаёт обязательные первые вопросы и пишет
worklog'и в вашем стиле за гейтом подтверждения по-дневно.

**Один клик:** откройте Copilot Chat → выберите агента **JTM: Jira Tempo
Reports** → нажмите **📊 Недельный отчёт (по умолчанию)** (basic + txt +
текущая неделя + текущий пользователь). Неоднозначности разрешаются
графическим пикером (`vscode_askQuestions`).

**Переустановка в любую поддерживаемую оболочку** (Copilot Chat, ZCode,
Claude Code, pi, Hermes, OpenCode; `codex` не поддерживается — оболочки
«только skills» не получают файла агента, VS Code показал бы дублирующуюся
запись в пикере):

```bash
jira-tempo-mcp install-specialist            # все поддерживаемые оболочки
jira-tempo-mcp install-specialist --remove   # удаление
```

<details>
<summary><b>Что куда устанавливается</b></summary>

`python install.py` по умолчанию устанавливает агента:

- `~/.copilot/agents/jtm-jira-tempo-reports.agent.md` — агент для VS Code Copilot Chat.
- `~/.copilot/skills/jira-tempo-reports/SKILL.md` — VS Code-специфичный skill (интерактивный picker-флоу).
- `~/.copilot/skills/jira-tempo-tracking-profile/SKILL.md` — skill профиля стиля трекинга (issue #57).
- `~/.copilot/skills/…/JTM_AGENT.md` — универсальный документ знаний (копия лежит рядом с каждым skill).

Полная таблица оболочек и флаги: [docs/cli.ru.md](docs/cli.ru.md#-install-specialist).
Пропустить агента: `--no-agent`; удалить только агента: `--uninstall-agent`.

</details>

<details>
<summary><b>Другие harness-ы (Cursor, Claude Code, Continue, Aider)</b></summary>

| Harness | MCP-инструменты | Документ знаний |
|---|---|---|
| VS Code Copilot Chat | авто-регистрация через `install.py` | авто-установка в `~/.copilot/skills/` |
| Cursor | добавить `jira-tempo` в `.cursor/mcp.json` | указать в Cursor rules на `JTM_AGENT.md` |
| Claude Code | добавить `jira-tempo` в `~/.claude/mcp.json` | ссылка на `JTM_AGENT.md` в `CLAUDE.md` |
| Continue | добавить `jira-tempo` в секцию MCP `~/.continue/config.json` | ссылка на `JTM_AGENT.md` в конфиге |
| Aider / прочие MCP-клиенты | конфиг MCP для конкретного клиента | передать `JTM_AGENT.md` как файл контекста |

Запись MCP-сервера для не-VS Code harness-ов: скопируйте запись `mcp.json`,
которую пишет установщик (см. [§MCP-интеграция](#-mcp-интеграция)).

</details>

**Что агент НЕ делает:**

- Массовое управление задачами (батч-правки, перемещения, переводы статусов) — запись ограничена ворклогами и созданием задач из шаблонов или при декомпозиции.
- Аналитика за пределами агрегации сырого журнала работ (тренды, прогнозирование).
- Авторинг пользовательских шаблонов (написание файлов шаблонов `.py`/`.j2`).

---

## 🎨 Пользовательские шаблоны

Начиная с v0.2.0 `jira-tempo-mcp` поддерживает **пользовательские шаблоны
отчётов**: положите файл `.j2` в директорию — и он становится доступным по
имени, без изменения кода и без перезапуска (достаточно перезагрузить
конфигурацию MCP-сервера).

**Быстрый старт (3 шага):**

1. Создайте директорию шаблонов: `mkdir -p ~/.config/jira-tempo-mcp/templates/`
2. Добавьте шаблон `.j2` — скопируйте готовый пример из репозитория:
   `cp examples/templates/standup.j2 ~/.config/jira-tempo-mcp/templates/`
3. Сгенерируйте отчёт: `list_report_templates` — показать доступные, затем
   `generate_weekly_report(template="standup")`.

**Предпросмотр перед генерацией:** `preview_report_template(template_name="standup",
sample_data="default")` рендерит на встроенных **тестовых worklog'ах** — без
вызова Jira/Tempo, без создания файла. Профили: `default`, `minimal`, `empty`.

<details>
<summary><b>Где хранятся шаблоны и детали движков</b></summary>

Директория шаблонов одна на всех ОС: `~/.config/jira-tempo-mcp/templates/`
(переопределяется переменной `REPORT_TEMPLATE_DIR`). Два движка:

- **Jinja2** (`.j2`) — рекомендуется; запускается в `SandboxedEnvironment`
  (опасные конструкции вроде `{{ config.__class__ }}` блокируются).
- **Python** (`.py`) — **только по явному включению** через
  `REPORT_TEMPLATE_ALLOW_PY=1`; выполняет произвольный код — загружайте
  только доверенные файлы.

</details>

📖 **Полный справочник для авторов** (переменные контекста, поля worklog,
фильтры Jinja2, протокол Python, модель безопасности):
[docs/templates.ru.md](docs/templates.ru.md). Примеры встроенных шаблонов и
галерея вывода — в [docs/reports.ru.md](docs/reports.ru.md#-пользовательские-шаблоны).

---

##  Лицензия

MIT

---

> 🧭 [Индекс документации](docs/README.ru.md) · [⭐ Примеры](docs/examples/README.ru.md) · [NOTES](NOTES.md) · [CHANGELOG](CHANGELOG.md) · [English version](README.md)
