# 🧪 Примеры работы с MCP-инструментами

Готовые к копированию примеры типовых вызовов инструментов `jira-tempo-mcp`.
Каждый вызов показан ровно в том виде, в каком MCP-клиент отправляет его по
JSON-RPC — в Copilot Chat к тому же результату приходит обычная просьба
человеческим языком («учти 1ч 30м на DEVOPS-100 за вчера»), а агент выполняет
показанный вызов.

Предпосылки: сервер установлен, зарегистрирован в `mcp.json` и виден в
MCP-панели — см. [installation.ru.md](installation.ru.md) и
[mcp-integration.ru.md](mcp-integration.ru.md).

> 📖 **English version:** [examples-mcp.md](examples-mcp.md)

Соглашения в этом документе:

| Заглушка | Значение |
| --- | --- |
| `DEVOPS`, `DEVOPS-100`… | Пример проекта и ключей задач — замените на свои |
| `jdoe` | Пример username в Jira |
| `customfield_XXXXX` | Идентификатор кастомного поля — реальные id ищутся через `list_jira_fields` |
| `2026-06-15 … 2026-06-19` | Пример недели (пн–пт) |

Полный справочник параметров каждого инструмента: [api.ru.md](api.ru.md).

---

## 1. Проверка связи — сервер жив, пользователь определён

Первый вызов после настройки. Оба инструмента read-only; `probe_apis`
дополнительно проверяет связность с Jira и Tempo.

```json
{
  "name": "get_current_user",
  "arguments": {}
}
```

**Возвращает:**

```text
Current user:
  Username: jdoe
  Display name: John Doe
  Email: i.jdoe@example.com
  Key: jdoe
  Active: True
```

```json
{
  "name": "health_check",
  "arguments": { "probe_apis": true }
}
```

**Возвращает (сокращённо):**

```text
Health check — jira-tempo-mcp <x.y.z>
Python: <python.version>
MCP SDK: <sdk.version>
Config: loaded (timezone=Europe/Moscow, log_level=INFO)
JIRA_BASE_URL: set
JIRA_USER: set
JIRA_PAT: set
...
```

Секреты в выводе не появляются — только флаги наличия.

---

## 2. Какие у меня задачи?

Задачи, назначенные пользователю, со статусом, приоритетом, сроком и двумя
последними комментариями:

```json
{
  "name": "list_user_tasks",
  "arguments": {
    "username": "jdoe",
    "status_filter": ["In Progress", "Open"]
  }
}
```

**Возвращает:**

```text
Tasks for jdoe (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | comments=2
    💬 tech-lead: Looks good, please add tests.
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | comments=0
```

---

## 3. Неделя учтена полностью?

Read-only-статус недели: часы по дням против нормы. Без ключей задач и
комментариев — только учтённое время:

```json
{
  "name": "week_status",
  "arguments": { "target_date": "2026-06-17" }
}
```

**Возвращает:**

```text
Week status for jdoe (2026-06-15 .. 2026-06-21):
- Mon 2026-06-15: 8h
- Tue 2026-06-16: 8h 30m (over 8h)
- Wed 2026-06-17: 7h
- Thu 2026-06-18: 8h
- Fri 2026-06-19: 8h
- Sat 2026-06-20: 0h
- Sun 2026-06-21: 0h
Total tracked: 39h 30m of 40h expected (short by 30m)
Days without entries (Mon-Fri): none
```

---

## 4. Учесть время — одна запись

Базовый вызов учёта времени:

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "DEVOPS-101",
    "time_spent": "1h 30m",
    "comment": "Refactored Helm values, added tests",
    "date_started": "2026-06-17"
  }
}
```

**Возвращает:**

```text
Tracked 1h 30m on DEVOPS-101 at 2026-06-17. Worklog ID: 12345. Comment: Refactored Helm values, added tests
```

> 💡 **Совет:** на некоторых инсталляциях Tempo требуется объект `attributes` —
> если вызов падает с `VALIDATION_FAILED`, добавьте его, как описано в
> [api.ru.md](api.ru.md#-create_worklog).

---

## 5. Учесть время — весь день одним пакетом

До 20 записей за вызов; все проверяются **до** первой записи:

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      {
        "issue_key": "DEVOPS-101",
        "time_spent": "3h",
        "comment": "Refactor Helm release workflow",
        "date_started": "2026-06-18"
      },
      {
        "issue_key": "DEVOPS-102",
        "time_spent": "2h",
        "comment": "Migrate Valkey chart",
        "date_started": "2026-06-18"
      },
      {
        "issue_key": "DEVOPS-101",
        "time_spent": "45m",
        "comment": "Code review",
        "date_started": "2026-06-18"
      }
    ]
  }
}
```

**Возвращает:**

```text
Batch worklogs: 3 entries.
- DEVOPS-101 2026-06-18: ok (id=12350)
- DEVOPS-102 2026-06-18: ok (id=12351)
- DEVOPS-101 2026-06-18: ok (id=12352)
Created 3 of 3 worklogs.
```

Ошибка одной записи не останавливает остальные — итоговая строка показывает,
сколько записей прошло. Вызов не идемпотентен: повторный запуск задублирует
часы.

Чтобы отменить ошибочно учтённую запись, найдите её id через `list_worklogs`
и вызовите `delete_worklog(worklog_id="12352")` — в ответ придёт
`Deleted worklog 12352.`

---

## 6. Сгенерировать еженедельный отчёт

Один вызов создаёт файл отчёта и возвращает путь к нему:

```json
{
  "name": "generate_weekly_report",
  "arguments": {
    "target_date": "2026-06-17",
    "format": "md"
  }
}
```

**Возвращает:**

```text
Weekly report generated: /home/user/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md
Reports directory: /home/user/.mcp/jira-tempo-mcp/reports
```

`target_date` — любая дата внутри целевой недели; `format` выбирает `txt`
(по умолчанию), `md` или `json`. Чтобы выбрать свой шаблон, сначала выполните
`list_report_templates`, посмотрите рендер на тестовых данных через
`preview_report_template`, затем передайте `template="standup"` — рабочий
процесс описан в [mcp-integration.ru.md](mcp-integration.ru.md#-инструменты-шаблонов).

---

## 7. Найти недели с worklog'ами без отчёта

Read-only-проверка покрытия по сохранённым файлам отчётов — полезно перед
еженедельным разбором отчётов:

```json
{
  "name": "report_gaps",
  "arguments": { "since": "2026-06-01" }
}
```

**Возвращает:**

```text
Report coverage for jdoe since 2026-06-01 (weeks with worklogs):
- 2026-06-08 .. 2026-06-12: 32h — missing (no report file)
- 2026-06-15 .. 2026-06-19: 39h 30m — covered (jdoe_2026-06-15_2026-06-19.md)
Coverage: 1 covered, 1 missing of 2 weeks with worklogs.
```

Глубина взгляда назад ограничена 26 неделями; `since` по умолчанию — 1 января
текущего года.

---

## 8. Разложить задачу на подзадачи по шаблону

Два шага: посмотреть доступные шаблоны, затем создать родителя и
упорядоченные дочерние подзадачи:

```json
{
  "name": "list_issue_templates",
  "arguments": {}
}
```

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Deploy a demo stand for the client workshop",
    "description": "Needed for the Q3 demo",
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 часов)" } }
  }
}
```

**Возвращает:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (16h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

Примечания:

- Встроенный шаблон `stand-preparation` связывает каждую подзадачу с
  родителем ссылкой `Blocks` (дочерняя блокирует родителя).
- Значение бакета (`S/M/L/XL` с часами) кладётся в кастомное поле —
  замените `customfield_XXXXX` на id, найденный через `list_jira_fields`;
  шпаргалка по бакетам — в [task-templates.ru.md](task-templates.ru.md).
- С `parent_key` подзадачи привязываются к **существующему** родителю, и
  родитель не создаётся — удобно для декомпозиции задачи, которая уже есть
  в Jira.

---

## 9. Найти задачи через JQL

Read-only-поиск, до 100 результатов:

```json
{
  "name": "list_issues_by_jql",
  "arguments": {
    "jql": "project = DEVOPS AND assignee = jdoe ORDER BY updated DESC",
    "max_results": 20
  }
}
```

**Возвращает:**

```text
Issues matching JQL (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | assignee=jdoe
```

---

## 10. Связать две задачи

Типизированная ссылка между двумя существующими задачами; для `Blocks`
OUTWARD-задача — блокирующая сторона. Здесь подзадача блокирует родителя:

```json
{
  "name": "create_issue_link",
  "arguments": {
    "link_type": "Blocks",
    "outward_issue_key": "DEVOPS-201",
    "inward_issue_key": "DEVOPS-200"
  }
}
```

**Возвращает:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-200.
```

---

## ➡️ Дальнейшие шаги

- 🌐 [api.ru.md](api.ru.md) — полный справочник инструментов (все 25, каждый параметр)
- 📝 [reports.ru.md](reports.ru.md) — форматы отчётов и настройка
- 🧩 [task-templates.ru.md](task-templates.ru.md) — шаблоны задач и шпаргалка по бакетам
- 🤖 `../copilot-integration/JTM_AGENT.md` — агент отчётов JTM: матрица 7 типов отчётов и сценарии работы

---

*Источники: имена, параметры и форматы ответов инструментов взяты из
`src/jira_tempo_mcp/server.py` (список `TOOLS`) и [api.ru.md](api.ru.md);
шаблон задач и словарь бакетов — из
`src/jira_tempo_mcp/templates/tasks/stand-preparation.yaml` и
[task-templates.ru.md](task-templates.ru.md).*
