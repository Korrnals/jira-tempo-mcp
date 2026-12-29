# 🍳 Рецепты — сквозные сценарии

Сочетания нескольких инструментов в законченные рабочие ритуалы. Каждый
рецепт перечисляет вызовы по порядку вместе с логикой между ними;
одноинструментные детали живут в тематических страницах, на которые
ведут ссылки из шагов.

> 📖 **English version:** [recipes.md](recipes.md)

---

## Рецепты

### 1. Утренний ритуал — как идёт моя неделя?

💬 **Request:**

> «Утренняя проверка: как я двигаюсь на этой неделе, и не копятся ли
> отсутствующие отчёты?»

🔧 **Tool calls:**

```json
{ "name": "week_status", "arguments": { "target_date": "2026-06-17" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-06-01" } }
```

⚙️ **How it works:**

- `week_status` показывает учтённые часы по дням против нормы — дни без
  записей перечислены, и вы заранее знаете, что дозатрекать, пока это не
  стало пятничной проблемой.
- `report_gaps` сверяет недели с worklog'ами и сохранённые файлы отчётов —
  строки `missing` это долги прошлых недель.
- Оба инструмента read-only: весь ритуал — два чтения, безопасно запускать
  любое утро.

📄 **Template/source:** нет — read-only-проверки.

✅ **Result:** два блока в stdout: статус по дням плюс список покрытия
(`2 covered, 1 missing of 3 weeks with worklogs.`) — список дел на день
собирается сам.

### 2. Закрытие недели — сгенерировать и доказать полноту каталога

💬 **Request:**

> «Закрой неделю: отчёт за W24 и проверь, что за последний месяц нет
> пропусков в отчётах».

🔧 **Tool calls:**

```json
{ "name": "week_status", "arguments": { "target_date": "2026-06-15" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-15", "format": "md" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-05-18" } }
```

⚙️ **How it works:**

- Сначала `week_status` — недоучтённые дни надо объяснить (или доучесть
  пакетной записью) до того, как отчёт зафиксирует цифры.
- Генератор пишет канонический `jdoe_2026-06-15_2026-06-19.md`; повторный
  запуск позже перезаписывает его на месте.
- Финальный `report_gaps` — инструментально проверенная печать: если он
  вывел `0 missing`, каталог за месяц полон — никаких «всё готово» по
  памяти.

📄 **Template/source:** `default` (встроенный Python-шаблон).

✅ **Result:** путь к отчёту в ответе инструмента плюс строка покрытия,
заканчивающаяся на `0 missing of N weeks with worklogs.`

### 3. Подготовка к стендапу — что на доске и что я скажу

💬 **Request:**

> «Стендап через 10 минут: мои активные задачи со свежими комментариями и
> одностраничный снимок для командного канала».

🔧 **Tool calls:**

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "jdoe", "status_filter": ["In Progress", "Open"], "max_results": 20 }
}
```

```json
{ "name": "generate_tasks_report", "arguments": { "users": ["jdoe"], "active_only": true, "format": "md" } }
```

⚙️ **How it works:**

- `list_user_tasks` приносит в диалог два последних комментария каждой
  задачи — сырьё для вашего устного апдейта.
- `generate_tasks_report` с `active_only=true` рендерит тот же снимок,
  сгруппированный по статусам, в файл для отправки.
- Tempo здесь не участвует: отчёт по задачам — снимок Jira, поэтому он
  мгновенный, даже если Tempo тормозит.

📄 **Template/source:** без шаблона — фиксированный рендерер `md`.

✅ **Result:** список задач в stdout плюс
`~/.mcp/jira-tempo-mcp/reports/tasks_jdoe_2026-06-17.md`, готовый к
вставке в канал.

### 4. Спланировать фичу от и до — от JQL до первого worklog'а

💬 **Request:**

> «Делаем переписывание конфиг-сервиса. Проверь, что похожего нет в DEVOPS,
> заведи родительскую задачу, разверни по чек-листу stand-preparation,
> свяжи с задачей-последователем и учти мой первый час планирования».

🔧 **Tool calls:**

```json
{
  "name": "list_issues_by_jql",
  "arguments": { "jql": "project = DEVOPS AND text ~ \"config service\" ORDER BY updated DESC", "max_results": 10 }
}
```

```json
{
  "name": "create_issue",
  "arguments": { "project_key": "DEVOPS", "summary": "Config service rewrite", "description": "Replace the legacy config service." }
}
```

```json
{
  "name": "create_issue_from_template",
  "arguments": { "template": "stand-preparation", "project_key": "DEVOPS", "summary": "Config service rewrite", "parent_key": "DEVOPS-210" }
}
```

```json
{
  "name": "create_issue_link",
  "arguments": { "link_type": "Blocks", "outward_issue_key": "DEVOPS-211", "inward_issue_key": "DEVOPS-205" }
}
```

```json
{
  "name": "create_worklog",
  "arguments": { "issue_key": "DEVOPS-210", "time_spent": "1h", "comment": "Planned the config service decomposition", "date_started": "2026-06-17" }
}
```

⚙️ **How it works:**

- Чтение по JQL не даёт создать дубликат до первой записи; родитель
  создаётся обычным `create_issue`, затем шаблон запускается в **режиме
  привязки** (`parent_key`) — чек-лист ложится под него.
- Направление связи следует семантике `Blocks` — блокирующая сторона
  является outward-задачей; здесь подзадача декомпозиции блокирует старую
  задачу по конфигам.
- Worklog замыкает цикл: время на планирование учтено на том же родителе,
  где живёт план.
- Каждая запись в цепочке подтверждается с пользователем до выполнения —
  четыре записи подряд — ровно то место, где неподконтрольный агент
  уплывает.

📄 **Template/source:** `stand-preparation` (встроенный) в режиме привязки.

✅ **Result:** один родитель (`DEVOPS-210`), 15 привязанных подзадач, одна
связь `Blocks`, один учтённый час — и пять строк подтверждений в транскрипте.

### 5. Аудит и исправление дня

💬 **Request:**

> «Вторник в Tempo выглядит неправильно: часть времени ушла не на ту
> задачу, и в одной записи мусорный комментарий. Исправь день».

🔧 **Tool calls:**

```json
{ "name": "list_worklogs", "arguments": { "date_from": "2026-06-16", "date_to": "2026-06-16", "group_by": "issue", "include_totals": true } }
```

```json
{ "name": "get_worklog", "arguments": { "worklog_id": "12351" } }
```

```json
{ "name": "delete_worklog", "arguments": { "worklog_id": "12351" } }
```

```json
{ "name": "delete_worklog", "arguments": { "worklog_id": "12352" } }
```

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      { "issue_key": "DEVOPS-101", "time_spent": "2h", "comment": "Migrated the Valkey chart values", "date_started": "2026-06-16" },
      { "issue_key": "DEVOPS-101", "time_spent": "45m", "comment": "Reviewed the rollback runbook", "date_started": "2026-06-16" }
    ]
  }
}
```

⚙️ **How it works:**

- `list_worklogs` за один день с итогами показывает форму ошибки;
  `get_worklog` подтверждает каждый подозрительный id перед удалением.
- Удаления — жёсткие: рецепт удаляет две неверные записи и одной пачкой
  пересоздаёт исправленную пару, так что итоги дня восстанавливаются за
  один проход.
- Пакетный вызов работает по схеме «валидация до записи», и действует
  дисциплина подтверждения: агент сначала показывает замещающие записи.

📄 **Template/source:** нет — хирургия worklog'ов.

✅ **Result:** два `Deleted worklog …`, затем `Created 2 of 2 worklogs.` —
повторный `week_status` показывает вторник снова на ожидаемом итоге.

---

### 6. Перераспределить часы внутри дня (без UI)

💬 **Запрос:**

> «Во вторник я записал 2ч на DEVOPS-101, но 1ч из них относится к DEVOPS-140 —
> оставь в дне 8ч.»

🔧 **Последовательность вызовов:**

```json
{ "name": "list_worklogs", "arguments": { "date_from": "2026-06-16", "date_to": "2026-06-16", "group_by": "issue" } }
```

```json
{ "name": "get_worklog", "arguments": { "worklog_id": "12351" } }
```

Затем, после того как владелец подтвердил таблицу «до/после», исправляем
исходную запись на месте и добавляем вторую:

```json
{ "name": "update_worklog", "arguments": { "worklog_id": "12351", "time_spent": "1h" } }
```

```json
{ "name": "create_worklog", "arguments": { "issue_key": "DEVOPS-140", "time_spent": "1h", "comment": "...", "date_started": "2026-06-16" } }
```

⚙️ **Как это работает:**

- `update_worklog` уменьшает ошибочно записанную запись с 2ч до 1ч **без
  удаления** (комментарий/дата/атрибуты правятся так же). Меняются только
  переданные поля.
- День остаётся 8ч автоматически (−1ч на DEVOPS-101, +1ч на DEVOPS-140) —
  аддитивная правка так не умеет: у Tempo нет отрицательных длительностей,
  поэтому `create_worklog` на −1ч невозможен, а добавочная правка раздула бы
  вторник до 9ч.
- Исполнителя и задачу обновлением **перенести нельзя** (лимит Tempo);
  перенос времени на другую задачу — это «обновить длительность» + 
  `create_worklog` на цель, ровно поток выше.
- Подтверждение — это гейт: покажите id/задачу/дату/длительность до/после и
  получите явное «да» перед записью.

📄 **Template/source:** нет — правка под гейтом подтверждения.

✅ **Result:** `Updated worklog 12351: time → 1h` и `Tracked 1h on
DEVOPS-140 …` — `week_status` по-прежнему показывает вторник на 8ч.

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](recipes.md)
>
> ⬅ Назад: [Свои шаблоны задач](custom-task-templates.ru.md)
