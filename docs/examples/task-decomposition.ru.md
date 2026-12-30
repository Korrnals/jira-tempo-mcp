# 🧩 Декомпозиция задач

Превращение одного описания задачи в родителя плюс упорядоченный набор
оценённых подзадач — с помощью YAML-шаблонов задач
([task-templates.ru.md](../task-templates.ru.md)).

Создание по шаблону **не идемпотентно**: повторный вызов создаёт родителя-
дубликат и подзадачи-дубликаты. Никогда не перезапускайте вызов, чтобы
«починить» частичный результат.

> 📖 **English version:** [task-decomposition.md](task-decomposition.md)

---

## Случаи

### 1. Посмотреть доступные шаблоны

💬 **Request:**

> «Какие у нас есть шаблоны задач?»

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Read-only: показывает реестр встроенных шаблонов плюс пользовательские
  переопределения из каталога `JTM_TEMPLATES_DIR`.
- Каждая запись содержит имя, шаблон заголовка родителя, число подзадач и
  типы родителя/подзадач — этого достаточно, чтобы выбрать шаблон, не
  открывая YAML.
- Пользовательский файл, чей `name` совпадает с именем встроенного,
  заменяет его в выдаче.

📄 **Template/source:** сам реестр — встроенные
`src/jira_tempo_mcp/templates/tasks/` плюс `JTM_TEMPLATES_DIR`.

✅ **Result:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

### 2. Разложить новую задачу по шаблону

💬 **Request:**

> «Нужен новый стенд ландшафта для пилота — заведи его в DEVOPS по
> обычному чек-листу подготовки».

🔧 **Tool call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "description": "пилотный стенд"
  }
}
```

⚙️ **How it works:**

- Сначала создаётся родитель, затем подзадачи создаются **последовательно
  в порядке шаблона**, каждая несёт свою оценку из шаблона.
- Встроенный шаблон связывает каждую подзадачу с родителем ссылкой
  `Blocks` (дочерняя блокирует родителя) — но только потому, что у него
  задан `child_link_type`; значение по умолчанию в схеме пустое, то есть
  без связей. `link_children: false` пропускает связывание на один вызов.
- Заголовки, описания и теги шаблона рендерятся в песочнице Jinja2
  (`summary`, `user_description`, `project_key`, `today`).

📄 **Template/source:** `stand-preparation` — встроенный (поставляемый YAML
обезличен; реальные значения кастомных полей оператор разворачивает через
переопределение).

✅ **Result:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (32h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

### 3. Привязать подзадачи к существующему родителю

💬 **Request:**

> «DEVOPS-100 уже есть в Jira — разложи его по чек-листу stand-preparation,
> нового родителя не создавай».

🔧 **Tool call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "parent_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- `parent_key` переключает в режим привязки: подзадачи цепляются к
  **существующему** родителю, родитель не создаётся — отчёт открывается
  явной строкой `Attaching children to existing parent DEVOPS-100.`
- Подзадачи создаются в `project_key`, а не автоматически в проекте
  родителя — несовпадение упадёт на первой подзадаче с Jira 400.
- Инструмента обновления родителя нет: поля родителя из шаблона вливаются
  в **каждую подзадачу** (поля подзадач и `extra_fields` побеждают при
  конфликте), и отчёт об этом говорит явно.

📄 **Template/source:** `stand-preparation` — встроенный, как выше.

✅ **Result:**

```text
Attaching children to existing parent DEVOPS-100.
(attach mode: parent-side fields applied to children only — the parent already exists and is not updated)
Created children (15/15):
  + DEVOPS-201 (32h, created)
  ...
All children created successfully.
```

### 4. Оценки и классификация подзадач из шаблона

💬 **Request:**

> «Разложи задачу по стенду и проследи, чтобы у каждой подзадачи была
> оценка и бакет сложности».

🔧 **Tool call:**

Оценки уже лежат в шаблоне; `extra_fields` на вызове добавляет общую
классификацию сверху:

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта",
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 hours)" } }
  }
}
```

⚙️ **How it works:**

- `estimate_hours` каждой подзадачи из шаблона превращается в её
  `timetracking.originalEstimate` (`32` → `32h`, `1.5` → `90m`); значение
  бакета в кастомном поле ходит в паре с оценкой — `estimate_hours` обязан
  равняться часам выбранного бакета.
- Точная строка опции специфична для инстанса: перед записью значения
  бакета (например `"M (16 hours)"` выше) берите допустимые строки из
  `list_field_options(field_id, project_key, issue_type)` — живой
  createmeta первичен, таблицы в документации — лишь иллюстрация.
- Блоки `fields` шаблона — **сырой проброс**: значения никогда не
  рендерятся через jinja2. В обычном режиме создания поля родителя остаются
  на родителе; подзадачи получают только то, что шаблон назначил им, плюс
  `extra_fields` (они применяются к родителю **и** каждой подзадаче,
  последний побеждает).
- **Исполнители в схеме шаблона не участвуют** — подзадачи создаются без
  исполнителя; назначьте их в Jira (или автоматикой проекта) после создания
  дерева.

📄 **Template/source:** `stand-preparation` (встроенный) с переопределением
`extra_fields` на вызове.

✅ **Result:** подзадачи с оценками
(`+ DEVOPS-201 (32h, created)`, `+ DEVOPS-202 (16h, created)`, …) и
значениями `extra_fields` на родителе и каждой подзадаче.

### 5. Когда подзадача падает посреди дерева

💬 **Request:**

> «Запусти декомпозицию» — и Jira отклоняет третью подзадачу.

🔧 **Tool call:**

```json
{
  "name": "create_issue_from_template",
  "arguments": {
    "template": "stand-preparation",
    "project_key": "DEVOPS",
    "summary": "Новый стенд ландшафта"
  }
}
```

⚙️ **How it works:**

- На первой упавшей подзадаче создание **останавливается**; отчёт
  перечисляет уже созданное (`Created children (2/15)`), и предыдущие
  подзадачи **не откатываются**.
- Правильная реакция агента: честно доложить частичное состояние и оставить
  решение об очистке за пользователем — **никогда не перезапускать весь
  вызов**, это задублирует родителя и первые подзадачи.
- Упавшая **связь** — другое дело: она докладывается как `! link failed` и
  никогда не останавливает создание подзадач. Падение родителя прерывает
  весь вызов до первой попытки подзадачи.

📄 **Template/source:** `stand-preparation` (встроенный).

✅ **Result:**

```text
Created parent Task DEVOPS-200.
Created children (2/15):
  + DEVOPS-201 (created)
  + DEVOPS-202 (created)
  x Run the deployment pipeline (failed: Jira/Tempo API error: API error 400 from ...)
Creation stopped at the first failure — earlier children were created and are NOT rolled back.
```

### 6. Откуда берутся шаблоны — и как добавить свой

💬 **Request:**

> «Встроенный чек-лист для нас избыточен. Можно более компактный под тем же
> именем?»

🔧 **Tool call:**

Создайте `~/.mcp/jira-tempo-mcp/task-templates/stand-preparation.yaml` с
коротким списком `tasks:` и **тем же** `name:`, затем проверьте:

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Шаблоны берутся из двух мест: **встроенного реестра**, поставляемого с
  пакетом, и каталога из переменной `JTM_TEMPLATES_DIR`, сканируемого на
  `*.yaml`.
- Пользовательский файл с `name`, совпадающим со встроенным,
  **переопределяет** его (остальные файлы — дополнения); файлы с `_` в
  начале имени и сломанные файлы пропускаются с предупреждением в лог —
  плохой шаблон никогда не валит сервер.
- Полный формат YAML, правила валидации и контекст Jinja2:
  [task-templates.ru.md](../task-templates.ru.md); пример создания с нуля:
  [Свои шаблоны задач](custom-task-templates.ru.md#4-новый-шаблон-с-нуля-пошагово).

📄 **Template/source:** каталог пользовательских переопределений через
`JTM_TEMPLATES_DIR=~/.mcp/jira-tempo-mcp/task-templates` — вне репозитория,
поэтому инстанс-специфичные значения не попадают в публичное дерево.

✅ **Result:** в выдаче у `stand-preparation` теперь компактное число
подзадач — переопределение действует со следующего вызова.

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](task-decomposition.md)
>
> ⬅ Назад: [Создание задач](issue-creation.ru.md) · ➡ Далее: [Свои шаблоны отчётов](custom-report-templates.ru.md)
