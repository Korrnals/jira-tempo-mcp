# 🆕 Создание задач

Создание задач Jira из диалога — обычные задачи, подзадачи под родителем,
оценки и кастомные поля, комментарии и типизированные связи между задачами.

Все write-инструменты ниже отображаются на REST API Jira v2
(`POST /rest/api/2/issue`, `…/issueLink`, `…/issue/{key}/comment`) и не
идемпотентны — повторный вызов создаёт задачу-дубликат.

> 📖 **English version:** [issue-creation.md](issue-creation.md)

---

## Случаи

### 1. Создать простую задачу

💬 **Request:**

> «Создай задачу в DEVOPS: "Починить падающий интеграционный тестовый
> набор" — он случайно падает на CI».

🔧 **Tool call:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Fix flaky integration test suite",
    "description": "The suite fails randomly on CI; needs investigation and a fix."
  }
}
```

⚙️ **How it works:**

- Один write-вызов к `POST /rest/api/2/issue`; `issuetype` по умолчанию
  `Task`, поэтому для обычной задачи лишних параметров не нужно.
- У `project_key` нет безопасного значения по умолчанию — если запрос не
  называет проект, агент переспросит.
- Вызов не идемпотентен: повторный запуск создаст вторую, идентичную задачу.

✅ **Result:**

```text
Created Task DEVOPS-200 in DEVOPS.
Issue ID: 10001
```

### 2. Создать подзадачу под родителя

💬 **Request:**

> «Добавь подзадачу к DEVOPS-100: написать runbook отката для миграции».

🔧 **Tool call:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Write the rollback runbook",
    "description": "Document the rollback steps for the DEVOPS-100 migration.",
    "issuetype": "Sub-task",
    "parent_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- `parent_key` кладёт поле `parent` в payload создания — вместе с
  `issuetype: "Sub-task"` это настоящая подзадача в Jira.
- Подзадачи создаются в названном вами проекте, а не автоматически в
  проекте родителя — несовпадение упадёт с Jira 400.
- Для целого дерева подзадач из шаблона не стройте ручной цикл — используйте
  [`create_issue_from_template`](task-decomposition.ru.md#2-разложить-новую-задачу-по-шаблону).

✅ **Result:**

```text
Created Sub-task DEVOPS-201 in DEVOPS (parent DEVOPS-100).
Issue ID: 10002
```

### 3. С оценкой и кастомными полями

💬 **Request:**

> «Создай в DEVOPS задачу "Миграция Valkey-чарта" на 16 часов, бакет M, и
> проставь наше поле сложности».

🔧 **Tool call:**

Сначала найдите реальный id поля, затем создавайте:

```json
{ "name": "list_jira_fields", "arguments": { "custom_only": true, "search": "Complexity" } }
```

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Migrate Valkey chart",
    "issuetype": "Task",
    "estimate_hours": 16,
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 hours)" } }
  }
}
```

⚙️ **How it works:**

- `estimate_hours` превращается в временную оценку задачи
  (`originalEstimate`): `16` → `16h`, `1.5` → `90m`; значение проверяется
  на клиенте (положительное, конечное, ≥ 1 минуты).
- `extra_fields` вливаются в payload последними; поля-селекты принимают
  сырую форму Jira `{"value": …}`. Id обнаруживаются через
  `list_jira_fields` — заглушка `customfield_XXXXX` здесь означает id,
  который реально используется на вашем инстансе.
- Ключи-идентичности (`project`, `issuetype`, `parent`) в `extra_fields`
  отклоняются — ими владеют отдельные параметры.

📄 **Template/source:** без шаблона — сырой `create_issue` с явными полями.

✅ **Result:**

```text
Created Task DEVOPS-202 in DEVOPS. Estimate: 16h.
Issue ID: 10003
```

### 4. Комментарий к задаче

💬 **Request:**

> «Запиши в DEVOPS-100: причина найдена — протухший кэш в слое аутентификации».

🔧 **Tool call:**

```json
{
  "name": "add_issue_comment",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "comment": "Root cause found: stale cache in the auth layer. Fix drafted in DEVOPS-202."
  }
}
```

⚙️ **How it works:**

- Отображается на `POST /rest/api/2/issue/{key}/comment`; текст комментария
  сохраняется как есть (простой текст), непустое значение обязательно.
- Если комментарий должен опираться на реальные детали, сначала прочтите
  задачу — `get_issue` вернёт компактный фиксированный набор полей, а
  `include_custom_fields=true` добавит кастомные поля.

✅ **Result:**

```text
Added comment 10500 to DEVOPS-100.
```

### 5. Связать две задачи

💬 **Request:**

> «Отметь, что DEVOPS-201 блокирует DEVOPS-100».

🔧 **Tool call:**

```json
{
  "name": "create_issue_link",
  "arguments": {
    "link_type": "Blocks",
    "outward_issue_key": "DEVOPS-201",
    "inward_issue_key": "DEVOPS-100"
  }
}
```

⚙️ **How it works:**

- Отображается на `POST /rest/api/2/issueLink`; для `Blocks` направление
  важно — **outward**-задача блокирует, **inward**-задача блокируется.
  Здесь подзадача блокирует родителя.
- `link_type` — название ровно в той конфигурации, как оно заведено в
  Jira; по умолчанию `Blocks`. Оба ключа приводятся к верхнему регистру
  до вызова.
- Запись не повторяется и не откатывается; Jira отвечает 201 с пустым
  телом, поэтому id связи в ответе нет.

✅ **Result:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-100.
```

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](issue-creation.md)
>
> ⬅ Назад: [Отчёты по задачам](tasks-reports.ru.md) · ➡ Далее: [Декомпозиция задач](task-decomposition.ru.md)
