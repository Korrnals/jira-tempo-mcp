# jira-tempo-mcp — Документация

![banner](assets/banner.svg)

MCP-сервер для **самохостинг-инстанса Jira (Server / Data Center) + Tempo Timesheets 4**.
Учитывайте время, просматривайте worklog'и и создавайте еженедельные отчёты
из вашего AI-агента (Copilot, Claude и др.) через Model Context Protocol.

---

## 📚 Быстрые ссылки

| Тема | Документ | Что вы узнаете |
| --- | --- | --- |
| ⭐ Примеры | [examples/README.ru.md](examples/README.ru.md) (EN: [examples/README.md](examples/README.md)) | готовые кейсы для каждой функции — с точными запросами для вашего AI-агента |
| ✨ Возможности | [features.ru.md](features.ru.md) | карта возможностей — 25 MCP-инструментов по группам, CLI, AI-агент-специалист |
| 📦 Установка | [installation.ru.md](installation.ru.md) | `python install.py`, pip, Docker, venv |
| ⚙️ Настройка | [configuration.ru.md](configuration.ru.md) | переменные окружения, `.env.local`, `.env`, примеры |
| 🔌 MCP-интеграция | [mcp-integration.ru.md](mcp-integration.ru.md) | VS Code `mcp.json`, `envFile`, workspace-конфиг |
| 🖥️ CLI | [cli.ru.md](cli.ru.md) | `serve`, `doctor`, `install`, `uninstall`, `update`, `install-specialist`, `--version` |
| 🌐 API (MCP-инструменты) | [api.ru.md](api.ru.md) | `list_worklogs`, `create_worklog`, `generate_weekly_report`, … |
| 🏗️ Архитектура | [architecture.ru.md](architecture.ru.md) | слои, поток данных, модель безопасности |
| 📝 Отчёты | [reports.ru.md](reports.ru.md) | еженедельный отчёт, section mapping, стабильный порядок |
| 🎨 Шаблоны | [templates.ru.md](templates.ru.md) | свои шаблоны отчётов (Jinja2 + Python), справочник по контексту |
| 🐳 Развёртывание | [deployment.ru.md](deployment.ru.md) | Docker, CI-гейты, релизы |
| 🐛 Решение проблем | [troubleshooting.ru.md](troubleshooting.ru.md) | частые ошибки и их исправление |
| 📝 NOTES | [../NOTES.md](../NOTES.md) | заметки сопровождающего и контрибьютора — quality-гейты, флаги установщика, правила документации |

---

## 🧭 С чего начать

- **Впервые?** → [installation.ru.md](installation.ru.md) → [configuration.ru.md](configuration.ru.md) → [mcp-integration.ru.md](mcp-integration.ru.md)
- **Нужны примеры?** → [examples/README.ru.md](examples/README.ru.md) — готовые кейсы, по странице на функцию:
  - [Учёт времени](examples/time-tracking.ru.md) — создать, пакетно создать и удалить worklog'и
  - [Еженедельные отчёты](examples/weekly-reports.ru.md) — личные отчёты за неделю в txt / md / json
  - [Командные отчёты](examples/team-reports.ru.md) — агрегация по нескольким пользователям
  - [Отчёты по задачам](examples/tasks-reports.ru.md) — отчёты с группировкой по статусам
  - [Создание задач](examples/issue-creation.ru.md) — задачи, подзадачи, связи, комментарии
  - [Декомпозиция задач](examples/task-decomposition.ru.md) — родительская задача + упорядоченные подзадачи из шаблонов
  - [Свои шаблоны отчётов](examples/custom-report-templates.ru.md) — собственные шаблоны `.j2` / `.py`
  - [Свои шаблоны задач](examples/custom-task-templates.ru.md) — собственные YAML-шаблоны задач
  - [Рецепты](examples/recipes.ru.md) — комбинированные повседневные сценарии
- **Уже установлено?** → [api.ru.md](api.ru.md) — полный справочник инструментов
- **Что-то сломалось?** → [troubleshooting.ru.md](troubleshooting.ru.md)

---

## 🌍 Язык

Русская версия — зеркальная. Основная (английская) документация: [README.md](README.md).

---

## 📄 Лицензия

MIT — см. корневой [README.ru.md](../README.ru.md#лицензия).

---

> 🧭 [⬅ Корневой README](../README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [NOTES](../NOTES.md) · [CHANGELOG](../CHANGELOG.md) · [English version](README.md)
