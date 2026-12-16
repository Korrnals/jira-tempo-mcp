# 🎨 Свои шаблоны отчётов

Чтобы еженедельный отчёт рендерился так, как его читает ваша команда —
путь Jinja2 `.j2`, поставляемые примеры для быстрого старта, предпросмотр и
переменные окружения, управляющие обнаружением шаблонов.

Полный справочник автора (вся таблица контекста, Python-шаблоны, модель
безопасности): [templates.ru.md](../templates.ru.md).

> 📖 **English version:** [custom-report-templates.md](custom-report-templates.md)

---

## Случаи

### 1. Где живут шаблоны отчётов

💬 **Request:**

> «Где сервер ищет мои шаблоны отчётов и какие сейчас загружены?»

🔧 **Tool call:**

```json
{ "name": "list_report_templates", "arguments": {} }
```

⚙️ **How it works:**

- Свои шаблоны обнаруживаются в каталоге шаблонов — по умолчанию
  `~/.config/jira-tempo-mcp/templates/`, переопределяется переменной
  `REPORT_TEMPLATE_DIR`. Имя `.j2`-файла — это его основа имени
  (`standup.j2` → имя `standup`).
- Файлы, начинающиеся с `_`, и подкаталоги игнорируются; `.py`-файлы
  загружаются только при `REPORT_TEMPLATE_ALLOW_PY=1`.
- `health_check` тоже показывает активные пути: `template_dir` для шаблонов
  отчётов, `task_template_dir` для шаблонов задач — две отдельные системы,
  два отдельных каталога.

📄 **Template/source:** каталог шаблонов + встроенный реестр
(`default`, `weekly_summary`, `team_report`).

✅ **Result:**

```text
Report templates (4):
- default (builtin, Python): Canonical weekly report — ...
- my_custom (custom, Jinja2): My custom Jinja2 template
- team_report (builtin, Python): Team report: ...
- weekly_summary (builtin, Python): Compact weekly summary: ...
```

### 2. Быстрый старт из поставляемых примеров `.j2`

💬 **Request:**

> «Мне нужен компактный еженедельный итог в стиле стендапа — шаблон с нуля
> писать не хочу».

🔧 **Tool call:**

Скопируйте поставляемый пример в каталог шаблонов, затем:

```json
{ "name": "list_report_templates", "arguments": {} }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "template": "standup" } }
```

⚙️ **How it works:**

- В репозитории лежат два готовых Jinja2-шаблона в `examples/templates/`:
  `standup.j2` (итого + топ-3 задачи по времени) и `detailed.j2`
  (разбивка по задачам с комментариями, сортировка по времени).
- Скопируйте любой в `~/.config/jira-tempo-mcp/templates/` — без правок
  кода и без перезапуска, кроме перечитывания конфига MCP-сервера; имя
  шаблона станет основой имени файла.
- Оба файла документируют используемые переменные контекста в шапке —
  читайте их как введение в авторинг `.j2` на примерах.

📄 **Template/source:** `standup` / `detailed` — скопированы из
`examples/templates/` в пользовательский каталог шаблонов.

✅ **Result:** в списке появляется `standup (custom, Jinja2)`, а генерация
возвращает
`~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt` в формате
стендапа.

### 3. Предпросмотр шаблона перед генерацией

💬 **Request:**

> «Отрендери мой новый шаблон на тестовых данных, потом на реальных
> worklog'ах прошлой недели — пока ничего не сохраняй».

🔧 **Tool call:**

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "sample_data": "default" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "sample_data": "empty" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "standup", "live": true, "target_date": "2026-06-11" } }
```

⚙️ **How it works:**

- Mock-режим вообще не требует доступа к Jira; `sample_data` выбирает
  профиль: `default` (реалистичная неделя), `minimal` (один worklog),
  `empty` (пустое состояние — то, что ваш шаблон выдаст в тихую неделю).
- `live=true, target_date=…` рендерит реальную неделю; ответ несёт
  отрендеренный текст, и **в обоих режимах файл не пишется**.
- Предпросмотр пустого состояния пропускают и потом жалеют: именно его
  шаблон показывает в отпускную неделю.

📄 **Template/source:** `standup` — свой `.j2` в каталоге шаблонов.

✅ **Result:** отрендеренный текст в ответе инструмента; файлы на диске
не меняются.

### 4. Проверить, что зарегистрировано

💬 **Request:**

> «Мой шаблон загрузился? и что именно выдаёт каждый встроенный?»

🔧 **Tool call:**

```json
{ "name": "list_report_templates", "arguments": {} }
```

⚙️ **How it works:**

- Список показывает каждый шаблон с происхождением (`builtin` или
  `custom`) и движком (`Jinja2` или `Python`) — сломанный файл, не
  прошедший загрузку, просто не появится.
- Описания встроенных — часть публичного контракта: `default` (по задачам
  со стабильными секциями), `weekly_summary` (итого + топ-5),
  `team_report` (секции по людям + сводка).
- Свой `.py`-шаблон попадает в этот список только при
  `REPORT_TEMPLATE_ALLOW_PY=1`.

📄 **Template/source:** реестр — встроенные + свои.

✅ **Result:** список `Report templates (N):`; строка вашего шаблона
доказывает обнаружение до того, как вы потратите генерацию.

### 5. Написать минимальный шаблон

💬 **Request:**

> «Сделай мне двухстрочный недельный итог: всего часов и число worklog'ов».

🔧 **Tool call:**

Создайте `~/.config/jira-tempo-mcp/templates/simple.j2`:

```jinja2
{# Минимальный недельный итог — worklogs, monday/friday, format_seconds, format_date #}
Week {{ format_date(monday) }} – {{ format_date(friday) }}
Total: {{ format_seconds(worklogs | map(attribute='timeSpentSeconds') | sum) }}
Worklogs: {{ worklogs | length }}
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "simple", "sample_data": "minimal" } }
```

⚙️ **How it works:**

- Гарантированный контекст: `worklogs` (сырые словари Tempo —
  `timeSpentSeconds`, `issueKey`, `comment`, `started`), даты
  `monday`/`friday`, `issue_titles`, `config` и два помощника
  `format_seconds` / `format_date`.
- Стандартные фильтры Jinja2 работают в песочнице: `length`, `sum`,
  `groupby`, `sort`, `default`; обращение к атрибутам, убегающее из
  песочницы, по дизайну поднимает `SecurityError`.
- Перед первой настоящей генерацией просмотрите профили `minimal` и
  `empty` — цикл такой: написал → посмотрел список → предпросмотр →
  сгенерировал.

📄 **Template/source:** `simple` — ваш `.j2` в каталоге шаблонов.

✅ **Result:** предпросмотр выдаёт строки вида `Total: 1h` /
`Worklogs: 1`; затем `generate_weekly_report(template="simple")` пишет
`jdoe_…_….txt`.

### 6. Переопределение каталога и включение Python

💬 **Request:**

> «Мы держим шаблоны в общем репозитории dotfiles — направь сервер туда.
> И у нас есть один легаси-шаблон `.py`».

🔧 **Tool call:**

```bash
export REPORT_TEMPLATE_DIR=/home/user/dotfiles/jtm-templates
export REPORT_TEMPLATE_ALLOW_PY=1
```

```json
{ "name": "health_check", "arguments": {} }
```

⚙️ **How it works:**

- `REPORT_TEMPLATE_DIR` переносит точку обнаружения; цепочка выбора при
  генерации: `REPORT_TEMPLATE_PATH` (явный файл, высший приоритет) →
  `REPORT_TEMPLATE` / параметр `template` (имя) → встроенный `default`.
- `.py`-шаблоны исполняют произвольный код внутри процесса сервера — флаг
  это явное решение о доверии, а не удобство; без него каждый `.py`-файл
  пропускается с предупреждением.
- `health_check` подтверждает новый `template_dir` до первой генерации —
  дешёвое доказательство, что переопределение вступило в силу.

📄 **Template/source:** ваш общий каталог; `simple.j2` остаётся Jinja2,
легаси-`.py` загружается только под флагом.

✅ **Result:** `health_check` печатает
`template_dir: /home/user/dotfiles/jtm-templates`, а список показывает
шаблоны из репозитория рядом со встроенными.

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](custom-report-templates.md)
>
> ⬅ Назад: [Декомпозиция задач](task-decomposition.ru.md) · ➡ Далее: [Свои шаблоны задач](custom-task-templates.ru.md)
