# 🌐 API — MCP-инструменты

Сервер открывает 33 инструмента через Model Context Protocol. Каждый
инструмент определён в `src/jira_tempo_mcp/server.py` и диспетчеризуется
через таблицу (`_TOOL_HANDLERS`).

---

## 🌐 Индекс инструментов

| Инструмент | Группа | Назначение |
| --- | --- | --- |
| [`list_worklogs`](#-list_worklogs) | Worklog'и | Список worklog'ов за период или один день |
| [`get_worklog`](#-get_worklog) | Worklog'и | Получить один worklog по Tempo ID |
| [`create_worklog`](#-create_worklog) | Worklog'и | Учесть время на задаче Jira |
| [`create_worklogs`](#-create_worklogs) | Worklog'и | Учесть время пакетно — до 20 worklog'ов за вызов, атрибуты на запись (запись) |
| [`delete_worklog`](#-delete_worklog) | Worklog'и | Удалить worklog по ID (с подтверждения владельца) |
| [`update_worklog`](#-update_worklog) | Worklog'и | Исправить время/коммент/дату/атрибуты worklog'а (с подтверждения) |
| [`list_work_attributes`](#-list_work_attributes) | Worklog'и | Discovery атрибутов Tempo: ключи, типы, обязательность, значения |
| [`get_issue`](#-get_issue) | Задачи | Получить метаданные задачи Jira (включая created/updated + оценку; кастомные поля — опционально) |
| [`create_issue`](#-create_issue) | Задачи | Создать новую задачу (в том числе подзадачу) с оценкой и кастомными полями |
| [`create_issue_link`](#-create_issue_link) | Задачи | Создать типизированную ссылку между двумя задачами (запись; по умолчанию `Blocks`) |
| [`list_jira_fields`](#-list_jira_fields) | Задачи | Список определений полей Jira с типом схемы (чтение) |
| [`list_field_options`](#-list_field_options) | Задачи | Допустимые значения select-поля для проекта/типа задачи |
| [`list_projects`](#-list_projects) | Задачи | Список проектов Jira, видимых владельцу токена |
| [`list_issue_types`](#-list_issue_types) | Задачи | Типы задач, которые предлагает проект |
| [`add_issue_comment`](#-add_issue_comment) | Задачи | Добавить комментарий к существующей задаче |
| [`list_issue_transitions`](#-list_issue_transitions) | Задачи | Показать переходы workflow, доступные задаче сейчас (чтение) |
| [`transition_issue`](#-transition_issue) | Задачи | Перевести задачу в другой статус — по id или имени, с комментарием и полями экрана (с подтверждения владельца) |
| [`update_issue`](#-update_issue) | Задачи | Редактировать поля существующей задачи: срок, описание, кастомные поля (с подтверждения) |
| [`list_issue_templates`](#-list_issue_templates) | Задачи | Список доступных шаблонов задач (встроенные + пользовательские) |
| [`create_issue_from_template`](#-create_issue_from_template) | Задачи | Создать родительскую задачу и дочерние подзадачи из шаблона (или привязать детей к существующему родителю) |
| [`list_favorite_issues`](#-list_favorite_issues) | Задачи | Список избранных задач текущего пользователя |
| [`list_issues_by_jql`](#-list_issues_by_jql) | Задачи | Поиск задач через JQL-запрос |
| [`get_current_user`](#-get_current_user) | Пользователи | Данные аутентифицированного пользователя |
| [`search_users`](#-search_users) | Пользователи | Поиск пользователей Jira по имени или email |
| [`list_user_tasks`](#-list_user_tasks) | Пользователи | Задачи, назначенные пользователю |
| [`generate_weekly_report`](#-generate_weekly_report) | Отчёты | Сгенерировать еженедельный отчёт (`txt`/`md`/`json`) |
| [`generate_team_report`](#-generate_team_report) | Отчёты | Сгенерировать командный отчёт для нескольких пользователей |
| [`generate_tasks_report`](#-generate_tasks_report) | Отчёты | Сгенерировать отчёт по задачам, сгруппированный по статусу |
| [`week_status`](#-week_status) | Отчёты | Статус недели: часы по дням, пустые дни, сверка с нормой (только чтение) |
| [`report_gaps`](#-report_gaps) | Отчёты | Детектор полноты отчётов: недели с worklog'ами против файлов отчётов (только чтение) |
| [`list_report_templates`](#-list_report_templates) | Отчёты | Показать доступные шаблоны отчётов |
| [`preview_report_template`](#-preview_report_template) | Отчёты | Предпросмотр шаблона на тестовых или реальных данных |
| [`health_check`](#-health_check) | Диагностика | Состояние сервера/конфига/доступности API (только presence, без секретов) |

---

## 📝 `list_worklogs`

Список worklog'ов Tempo за период (или один день). Возвращается только
фактически учтённое время — плановое исключается.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `date_from` | string | нет | Начальная дата (ISO `YYYY-MM-DD`). По умолч. сегодня. |
| `date_to` | string | нет | Конечная дата (ISO `YYYY-MM-DD`). По умолч. `date_from`. |
| `group_by` | string | нет | Группировка вывода: `none` (по умолч.), `issue` или `day`. По умолч. `none`. |
| `include_totals` | boolean | нет | Добавить к выводу суммарное учтённое время. По умолч. `false`. |

Вывод по умолчанию (по одной строке на worklog, без группировки и сумм) не
меняется — новые опции строго опциональны.

**Пример вызова:**

```json
{
  "name": "list_worklogs",
  "arguments": {
    "date_from": "2026-06-16",
    "date_to": "2026-06-20",
    "group_by": "issue",
    "include_totals": true
  }
}
```

**Возвращает:** по одной строке на worklog (рендер по умолчанию, без
изменений):

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- 2026-06-16 | PROJECT-100 | 1h 30m | id=12345 | Implemented login flow
- 2026-06-17 | PROJECT-101 | 2h | id=12346 | Code review
```

С `group_by` строки группируются — по задачам:

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- PROJECT-100: 4h 30m (3 entries)
- PROJECT-101: 2h (2 entries)
Total: 6h 30m
```

или по дням:

```text
Worklogs 2026-06-16 .. 2026-06-20 (5 entries):
- 2026-06-16: 3h (2 entries)
- 2026-06-17: 3h 30m (3 entries)
Total: 6h 30m
```

(`Total: …` появляется только при `include_totals: true`.)

---

## 🔍 `get_worklog`

Получить один worklog Tempo по его внутреннему ID.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `worklog_id` | string | да | ID worklog'а Tempo |

**Пример вызова:**

```json
{
  "name": "get_worklog",
  "arguments": { "worklog_id": "12345" }
}
```

**Возвращает:** строку-заголовок `Worklog <ID>:` и отступные строки меток —
время, задача, комментарий и дата начала всегда; `Status`, `Project`,
`Created`, `Updated`, `Worker` и `Location` появляются, если есть в ответе.
Атрибуты работ Tempo печатаются как `Name (_Internal_Name_): value` — ключ
записи в подчёркиваниях стоит рядом с отображаемым именем (issue #56):

```text
Worklog 12345:
  Time spent: 1h 30m (5400s)
  Issue: PROJECT-100 — Implement login flow
  Comment: Implemented login flow
  Started: 2026-06-16
  Attributes:
    Attribute A (_Attribute A_): Ops
```

---

## ⏱️ `create_worklog`

Учесть время на задаче Jira через Tempo. Worklog приписывается владельцу
токена, если не задан `author_account_id`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `PROJECT-100`) |
| `time_spent` | string | да | Длительность: `1h 30m`, `2h`, `45m`, `1d 2h` |
| `comment` | string | нет | Опциональный комментарий к worklog'у |
| `date_started` | string | нет | Дата в формате `YYYY-MM-DD` (напр. `2026-06-19`). Полные ISO datetime также принимаются и нормализуются до даты. По умолч. сегодня. |
| `author_account_id` | string | нет | Опциональный Tempo worker key. По умолч. владелец токена. |
| `attributes` | object | нет | Опциональные рабочие атрибуты Tempo (напр. `{"_Attribute A_": "Ops", "_Attribute B_": "Remote"}`). **Обязательны на некоторых инсталляциях** — при ошибке `VALIDATION_FAILED` укажите их. Ключи — внутренние имена в подчёркиваниях, НЕ отображаемые названия; допустимые ключи и значения — в [`list_work_attributes`](#-list_work_attributes) (issue #56). |

> 💡 **Совет:** Единицы длительности: `w` (неделя = 5d), `d` (день = 8h), `h` (час), `m` (минута).

**Пример вызова:**

```json
{
  "name": "create_worklog",
  "arguments": {
    "issue_key": "PROJECT-100",
    "time_spent": "1h 30m",
    "comment": "Implemented login flow",
    "date_started": "2026-06-19",
    "attributes": { "_Attribute A_": "Ops", "_Attribute B_": "Remote" }
  }
}
```

**Возвращает:** строку подтверждения плюс полные детали worklog'а:

```text
Tracked 1h 30m on PROJECT-100 at 2026-06-19. Worklog ID: 12345. Comment: Implemented login flow
---
Worklog details:
Worklog 12345:
  Time spent: 1h 30m (5400s)
  Issue: PROJECT-100 — Implemented login flow
  Comment: Implemented login flow
  Started: 2026-06-19
  Attributes:
    Attribute A (_Attribute A_): Ops
    Attribute B (_Attribute B_): Remote
```

---

## ⏱️ `create_worklogs`

Учесть время **пакетно**: до 20 worklog'ов за один вызов. Каждая запись
создаётся через Tempo с той же семантикой, что
[`create_worklog`](#-create_worklog), — записи приписываются владельцу
токена.

> ⚠️ **Операция записи — не идемпотентна.** Успешный вызов создаёт реальные
> worklog'и в Tempo. Повторный вызов с теми же аргументами создаст
> **дубли записей** — ни upsert, ни авто-ретраев здесь нет. Решение о
> (повторном) запуске — на стороне агента/пользователя: сначала проверьте
> целевую неделю (например, через [`list_worklogs`](#-list_worklogs)) и
> подтвердите запись.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `entries` | array<object> | да | 1–20 записей. Каждая запись: `issue_key` (string, обяз. — напр. `PROJECT-100`), `time_spent` (string, обяз. — напр. `1h 30m`), `comment` (string, опц.), `date_started` (string, опц. — `YYYY-MM-DD`, по умолч. сегодня), `attributes` (object, опц. — атрибуты работ Tempo, см. ниже). |

> 🔑 **Ключи атрибутов (issue #56).** На инстансах с **обязательными
> атрибутами работ Tempo** каждая запись обязана их нести — иначе API
> отклоняет запись. Ключи — **внутренние имена атрибутов, обёрнутые в
> подчёркивания** (`_Specialization_`, `_FormatOfWork_`), а не отображаемые
> имена: допустимые ключи и значения берите из
> [`list_work_attributes`](#-list_work_attributes); `get_worklog` печатает
> атрибут как `Name (_Internal_Name_)`.

**Семантика:**

- **Лимит:** не более 20 записей за вызов. Большой пакет отклоняется целиком —
  разбейте его на несколько вызовов.
- **Сначала валидация, потом запись:** *все* записи валидируются (формат
  ключа задачи, разбор длительности, количество записей, форма attributes)
  **до первой записи**. Любая невалидная запись приводит к ошибке всего
  вызова, и **ничего не записывается** — частичного пакета из некорректного
  входа не бывает.
- **Результат по каждой записи:** записи, прошедшие валидацию, пишутся по
  одной; в ответе по каждой — `ok`/`error`. Если одна запись падает на
  уровне API (например, Tempo её отклоняет), остальные **продолжают**
  записываться — авто-ретраев нет, упавшая запись остаётся незаписанной.
- **Подсказка об обязательных атрибутах:** если ошибки похожи на отсутствие
  обязательных атрибутов, ответ дополняется точными ключами и допустимыми
  значениями — повторяйте **только упавшие записи** (OK уже записаны).

**Пример вызова:**

```json
{
  "name": "create_worklogs",
  "arguments": {
    "entries": [
      {
        "issue_key": "PROJECT-100",
        "time_spent": "1h 30m",
        "comment": "Implemented login flow",
        "date_started": "2026-06-19",
        "attributes": {"_Attribute A_": "Ops", "_Attribute B_": "Remote"}
      },
      {
        "issue_key": "PROJECT-101",
        "time_spent": "45m",
        "comment": "Code review"
      }
    ]
  }
}
```

**Возвращает:** по строке на запись плюс итог:

```text
Batch result: 2 recorded, 0 failed (of 2 entries).
- [1] OK PROJECT-100 — 1h 30m on 2026-06-19 — Worklog ID: 12345
- [2] OK PROJECT-101 — 45m on 2026-06-19 — Worklog ID: 12346
```

При ошибке отдельной записи (остальные продолжаются):

```text
Batch result: 2 recorded, 1 failed (of 3 entries).
- [1] OK PROJECT-100 — 1h 30m on 2026-06-19 — Worklog ID: 12345
- [2] FAILED PROJECT-102 — 1h on 2026-06-19 — Jira/Tempo API error: ...
- [3] OK PROJECT-103 — 2h on 2026-06-19 — Worklog ID: 12347
```

---

## 🗑️ `delete_worklog`

Удалить worklog Tempo по его ID. Используется для отмены/исправления
неправильно учтённого времени. **Деструктивно** — в контуре JTM-агента
вызывается только после того, как владелец подтвердил конкретную запись
(id, задача, дата, длительность) в диалоге; когда запись нужно лишь
исправить, предпочтительнее [`update_worklog`](#-update_worklog).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `worklog_id` | string | да | ID worklog'а Tempo для удаления |

**Пример вызова:**

```json
{
  "name": "delete_worklog",
  "arguments": { "worklog_id": "12345" }
}
```

**Возвращает:**

```text
Deleted worklog 12345.
```

---

## ✏️ `update_worklog`

Исправить существующий worklog Tempo **без удаления** (issue #56):
изменить время, комментарий, дату и/или атрибуты. Обновление частичное —
меняются только переданные поля. Именно оно делает возможным
**перераспределение часов внутри дневного бюджета** (например, перенести
1ч с одной задачи на другую за тот же день) без обращения к UI.

> ⚠️ **Запись, только после подтверждения владельцем.** Покажите таблицу
> «до/после» и получите подтверждение до вызова. **Исполнителя и задачу
> перенести нельзя** — Tempo это отклоняет; чтобы переложить время на
> *другую* задачу, обновите существующую запись до новой длительности (или
> удалите её после подтверждения) и создайте недостающую через
> [`create_worklog`](#-create_worklog). При разделении или переносе времени
> всегда сначала применяйте сокращение к исходной записи и только после её
> успеха создавайте парную запись. Если парная не создалась, день остаётся
> с недобором часов — это поправимо; обратный порядок оставляет день с
> перебором часов — тот самый дефект из п. 4 issue #56, от которого этот
> порядок защищает. `update_worklog` записывает абсолютные значения, а не
> дельты: неудачное или неоднозначное обновление безопасно повторить с теми
> же значениями, как только текущее состояние подтверждено. Это
> контрастирует с пакетным созданием worklog'ов, которое нельзя повторять
> вслепую.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `worklog_id` | string | да | ID worklog'а Tempo для обновления |
| `time_spent` | string | нет | Новая суммарная длительность (`1h 30m`, `2h`, `45m`); больше нуля |
| `comment` | string | нет | Новый комментарий (пустая строка очищает) |
| `date_started` | string | нет | Новая дата — `YYYY-MM-DD` или полный ISO datetime |
| `attributes` | object | нет | Новые атрибуты, внутренние ключи `_Name_` (см. `list_work_attributes`) |

Хотя бы одно необязательное поле обязательно — пустой набор изменений
отклоняется до сетевого вызова.

**Пример вызова:**

```json
{
  "name": "update_worklog",
  "arguments": { "worklog_id": "12345", "time_spent": "1h" }
}
```

**Возвращает:**

```text
Updated worklog 12345: time → 1h
---
Worklog details:
Worklog 12345:
  Time spent: 1h (3600s)
  Issue: PROJECT-100 — Implement login flow
  Comment: Implemented login flow
  Started: 2026-06-16
  Attributes:
    Attribute A (_Attribute A_): Ops
```

---

## 🧾 `list_work_attributes`

Discovery **атрибутов работ** подключённого инстанса Tempo (read-only,
issue #56): точные ключи для `attributes` в `create_worklog` /
`create_worklogs` / `update_worklog`, обязательность, тип и допустимые
значения для списковых атрибутов. Вызывайте **перед записью worklog'ов на
незнакомом инстансе**.

**Параметры:** нет.

**Возвращает:** по строке на атрибут, с ограничением в 200 строк и
пометкой об усечении (итоговое число в шапке — истинное); допустимые
значения показаны инлайн, не более 20 на атрибут, с многоточием в конце:

```text
Tempo work attributes (2):
- _Attribute A_ — Attribute A [STATIC_LIST, required] values: [Ops, Support]
- _Attribute B_ — Attribute B [STATIC_LIST, optional] values: [Office, Remote]
Pass the listed keys verbatim in create_worklog / create_worklogs / update_worklog 'attributes' (they already carry the internal underscore form).
```

Если эндпоинт недоступен или атрибуты не настроены, ответ сообщает, что
`attributes` здесь не нужны.

---

## 📋 `get_issue`

Получить метаданные задачи Jira: summary, описание, статус, проект,
приоритет, исполнителя, срок, тип задачи, компоненты и — с issue #56 —
даты `Created:` / `Updated:`. Строка `Estimate:`
(`timetracking.originalEstimate`) появляется, когда оценка есть, в обоих
режимах. С `include_custom_fields=true` запрос убирает фильтр полей (Jira
отдаёт все поля), а ответ дополняется секцией `Custom fields:` с
непустыми значениями `customfield_*` — поверхность discovery для ключей
`extra_fields`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `PROJECT-100`) |
| `include_custom_fields` | boolean | нет | Вернуть также кастомные поля (`customfield_*`). По умолчанию `false` (компактный фиксированный набор полей). |

**Пример вызова:**

```json
{
  "name": "get_issue",
  "arguments": { "issue_key": "PROJECT-100", "include_custom_fields": true }
}
```

**Возвращает:**

```text
PROJECT-100: Implement login flow
Status: In Progress
Project: Web Platform
Priority: High
Assignee: John Doe
Due date: 2026-06-20
Issue type: Task
Created: 2026-06-01
Updated: 2026-06-18
Components: Backend, API
Description: Login fails for LDAP users after session timeout.
Estimate: 32h
Custom fields:
  customfield_XXXXX: L (32 hours)
  customfield_YYYYY: Example Service (portal, example.com)
```

Строки `Created:` / `Updated:` / `Estimate:` появляются, когда Jira
отдаёт эти поля (компактный запрос включает их с issue #56); пустые
значения кастомных
полей (`None`, `""`, `[]`, `{}`) пропускаются. Dict-значения
разворачиваются в их `value` или `name` (формы Jira для select-полей);
остальное рендерится компактным JSON.

---

## 🆕 `create_issue`

Создать новую задачу Jira в проекте. Опционально задаются тип задачи,
ключ родительской задачи (для подзадач или связи с эпиком), оценка
трудозатрат и сырые значения кастомных полей. Соответствует
`POST /rest/api/2/issue`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `project_key` | string | да | Ключ целевого проекта (напр. `DEVOPS`). |
| `summary` | string | да | Заголовок задачи. Непустой. |
| `description` | string | нет | Описание задачи. По умолчанию пустое. |
| `issuetype` | string | нет | Тип задачи (напр. `Task`, `Sub-task`). По умолчанию `Task`. |
| `parent_key` | string | нет | Ключ родительской задачи (напр. `DEVOPS-100`) для подзадач или связи с эпиком. Если задан, в payload добавляется поле `parent`. |
| `estimate_hours` | number | нет | Положительная оценка в часах для `timetracking.originalEstimate` (`4` → `4h`, `1.5` → `90m`). Отвергается на клиенте, если это не настоящее число (bool отвергается), не конечное, не > 0, меньше одной минуты (`hours × 60 ≥ 1`) или больше 1 000 000 часов. |
| `extra_fields` | object | нет | Сырые кастомные поля, вливаемые в payload `fields` последними (last-wins поверх базовых ключей). Ключи — id полей Jira по маске `^[a-zA-Z][a-zA-Z0-9_.]*$` (напр. `customfield_XXXXX`); значения — скаляры или плоские dict из скаляров (`{"value": ...}` / `{"name": ...}`). Identity-ключи `project` / `issuetype` / `parent` отвергаются — используйте отведённые им параметры (контентные ключи вроде `summary` остаются переопределяемыми). id открываются через [`list_jira_fields`](#-list_jira_fields). |

**Пример вызова:**

```json
{
  "name": "create_issue",
  "arguments": {
    "project_key": "DEVOPS",
    "summary": "Починить нестабильный интеграционный тест",
    "description": "Сьют случайно падает на CI.",
    "issuetype": "Task",
    "estimate_hours": 16,
    "extra_fields": { "customfield_XXXXX": { "value": "M (16 hours)" } }
  }
}
```

**Возвращает:**

```text
Created Task DEVOPS-200 in DEVOPS. Estimate: 16h.
Issue ID: 10001
```

С `parent_key`:

```text
Created Sub-task DEVOPS-201 in DEVOPS (parent DEVOPS-100).
Issue ID: 10002
```

---

## 🔗 `create_issue_link`

Создать типизированную ссылку между двумя существующими задачами.
Соответствует `POST /rest/api/2/issueLink`. Для `Blocks` (тип по умолчанию)
направление важно: задача **outward** — блокирующая («blocks …»), задача
**inward** — блокируемая («is blocked by …»).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `link_type` | string | нет | Имя типа ссылки точно как настроено в Jira. По умолчанию `Blocks`. |
| `inward_issue_key` | string | да | Сторона INWARD. Для `Blocks`: блокируемая задача (напр. родитель). |
| `outward_issue_key` | string | да | Сторона OUTWARD. Для `Blocks`: блокирующая задача (напр. дочерняя подзадача). |

Оба ключа валидируются как ключи задач Jira и приводятся к верхнему
регистру (та же нормализация, что у `parent_key`).

**Пример вызова:**

```json
{
  "name": "create_issue_link",
  "arguments": {
    "inward_issue_key": "DEVOPS-100",
    "outward_issue_key": "DEVOPS-201"
  }
}
```

**Возвращает:**

```text
Created Blocks link: DEVOPS-201 blocks DEVOPS-100.
```

Jira отвечает 201 с пустым телом, поэтому id ссылки в тексте ответа нет.
Запись НЕ ретраится и НЕ откатывается.

---

## 🧾 `list_jira_fields`

Список определений полей Jira (read-only discovery). Соответствует
`GET /rest/api/2/field`. Возвращает строки `<id> — <name> [type=<schema>]`,
отсортированные по имени — поверхность discovery для ключей `extra_fields`
перед созданием задач. С issue #56 каждая строка несёт тип схемы поля;
для полей с опциями (`type=option`, у мультивыбора — `type=array<option>`)
допустимые значения берутся из
[`list_field_options`](#-list_field_options).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `custom_only` | boolean | нет | Только кастомные поля (`customfield_*`). По умолчанию `true`. С `false` выводятся и системные, с пометкой `[system]`. |
| `search` | string | нет | Необязательный регистронезависимый подстрочный фильтр по id или имени поля (напр. `Complexity` или `customfield_101`). Применяется ДО сортировки и лимита в 400 строк — цель за лимитом всё равно находится. |

**Пример вызова:**

```json
{
  "name": "list_jira_fields",
  "arguments": { "custom_only": true, "search": "Complexity" }
}
```

**Возвращает:**

```text
Jira fields (1):
- customfield_XXXXX — Complexity [type=option]
```

Без `search` вывод покрывает все подходящие поля и ограничен 400 строками
с явной пометкой об усечении.

---

## 🧾 `list_field_options`

Список **допустимых значений** одного поля для одного проекта/типа задачи
(read-only, issue #56). Соответствует
`GET /rest/api/2/issue/create-meta?projects=…&issuetypes=…` — те же
`allowedValues`, которые принимает `create_issue(extra_fields=…)`, так что
классификационные поля (бакеты сложности, классификаторы сервисов)
фиксируются **из данных**, а не со скриншотов UI.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `field_id` | string | да | Id поля Jira (напр. `customfield_XXXXX`). |
| `project_key` | string | да | Ключ проекта, чей экран создания задаёт опции (регистронезависимо). |
| `issue_type` | string | да | Название типа задачи из `list_issue_types` (напр. `Task`). |

**Возвращает:** по строке на допустимое значение, с ограничением в 200
строк и пометкой об усечении (итоговое число в шапке — истинное):

```text
Options for customfield_XXXXX (PROJECT/Task) — 4 value(s):
- S (2 hours) (id=10001)
- M (8 hours) (id=10002)
- L (14 hours) (id=10003)
- XL (80 hours) (id=10004)
```

Пустой список объясняет вероятные причины (поле не опционное — проверьте
строку `[type=…]` в `list_jira_fields` — либо поля нет на экране создания
этого проекта/типа).

---

## 📦 `list_projects`

Список проектов Jira, видимых владельцу токена (read-only, issue #56).
Соответствует `GET /rest/api/2/project`. Проверяйте ключ проекта **до**
`create_issue` или project-scoped JQL — иначе неверный ключ виден только
как непрямой JQL-`400`.

**Параметры:** нет.

**Возвращает:** строки `- KEY: Name (projectTypeKey)`, отсортированные по
ключу, с ограничением в 200 строк и пометкой об усечении.

---

## 🏷️ `list_issue_types`

Типы задач, которые предлагает один проект (read-only, issue #56).
Соответствует `GET /rest/api/2/project/{key}/statuses` с дедупликацией.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `project_key` | string | да | Ключ проекта (напр. `PROJECT`). |

**Возвращает:** строки `- Name (id=N)`, с ограничением в 200 строк и
пометкой об усечении (итоговое число в шапке — истинное); неизвестный
ключ проекта отзывается штатным `404` Jira.

---

## 💬 `add_issue_comment`

Добавить комментарий к существующей задаче Jira. Соответствует
`POST /rest/api/2/issue/{key}/comment`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `DEVOPS-100`) |
| `comment` | string | да | Текст комментария. Непустой. |

**Пример вызова:**

```json
{
  "name": "add_issue_comment",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "comment": "Корневая причина найдена: устаревший кэш в слое авторизации."
  }
}
```

**Возвращает:**

```text
Added comment 10500 to DEVOPS-100.
```

---

## 🔄 `list_issue_transitions`

Показать переходы workflow, которые задача предлагает **сейчас**
(read-only, issue #63). Соответствует
`GET /rest/api/2/issue/{key}/transitions`. Это шаг discovery для
`transition_issue` — id переходов и имена статусов зависят от конкретного
workflow, их нельзя угадывать.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `DEVOPS-100`) |

**Возвращает:** строки `- id=N — <переход> → <статус> [<категория>]` с
ограничением в 200 строк и пометкой об усечении (итоговое число в шапке —
истинное), плюс футер со ссылкой на `transition_issue`:

```text
Transitions for DEVOPS-100 (3):
- id=11 — Start Progress → In Progress [In Progress]
- id=21 — Stop Progress → To Do [To Do]
- id=41 — Close Issue → Done [Done]
Execute one with transition_issue(issue_key, transition_id=<id> or status_name=<target>); add 'fields' when the transition carries a screen (e.g. resolution for a dated close).
```

Для задачи без доступных переходов (финальный статус либо выход не виден
этому пользователю) отдаётся явная строка-пояснение, а не ошибка.

---

## 🔄 `transition_issue`

Перевести задачу Jira в другой статус workflow — так задачи запускаются,
завершаются и **закрываются** (issue #63). Соответствует
`POST /rest/api/2/issue/{key}/transitions`.

> ⚠️ **Запись, с подтверждения владельца.** Вызывайте только после того,
> как владелец подтвердил конкретную задачу и целевой статус в этом диалоге
> (тот же policy class, что `create_worklog`). Сначала получите варианты
> через [`list_issue_transitions`](#-list_issue_transitions) — не угадывайте
> id и имена.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `DEVOPS-100`) |
| `transition_id` | string | нет | Точный id перехода из `list_issue_transitions`; имеет приоритет, заданы оба селектора |
| `status_name` | string | нет | Целевой статус или имя перехода, регистронезависимо ищется в полученном списке |
| `comment` | string | нет | Комментарий, публикуемый на задаче **после** успешного перехода (цепочкой через обычный вызов комментирования — не атомарно) |
| `fields` | object | нет | Поля экрана перехода верхним уровнем payload (напр. `resolution`, `resolutiondate`) — те же формы значений, что `extra_fields` у `create_issue` |

Хотя бы один из `transition_id` / `status_name` обязателен. Резолв по
`status_name` громкий: неизвестное имя ошибётся со списком доступных,
неоднозначное — с перечнем кандидатов и их **id** (оба списка ограничены 20
строками с пометкой об усечении); запись не выполняется, пока переход не
определён однозначно.

**Пример вызова:**

```json
{
  "name": "transition_issue",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "status_name": "Done",
    "comment": "executed",
    "fields": { "resolution": { "name": "Done" }, "resolutiondate": "2026-12-30" }
  }
}
```

`comment` намеренно **не** передаётся в теле перехода: форма Jira DC
`update.comment.body` не проверена на живом инстансе, поэтому сервер цепляет
проверенный `add_issue_comment` после успешного перехода. Разделение честное
в эхо: неудачный комментарий не переписывает и не откатывает результат
перехода — ответ называет оба факта отдельно.

**Возвращает:** эхо выполненного перехода плюс best-effort чтение нового
статуса; при отказе Jira (обязательное поле экрана не задан) в ответ
попадают замещённые по секретам строки `errorMessages`/`errors` — вместо
непрозрачной ошибки, провоцирующей повтор вызова:

```text
Transitioned DEVOPS-100: Close Issue → Done (id=41). Comment attached: executed. Screen fields: resolution, resolutiondate.
Status now: Done
```

---

## ✏️ `update_issue`

Редактировать поля существующей задачи Jira (issue #64): `duedate`,
`description`, кастомные поля — всё, что принимает edit-форма как raw
mapping. Соответствует `PUT /rest/api/2/issue/{key}` с телом
`{"fields": {...}}`.

> ⚠️ **Запись, с подтверждения владельца.** Вызывайте только после того,
> как владелец подтвердил конкретную задачу и набор изменений в этом
> диалоге (тот же policy class, что `create_worklog`).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `issue_key` | string | да | Ключ задачи Jira (напр. `DEVOPS-100`) |
| `fields` | object | да | Непустой mapping id поля Jira → новое значение. Ключи соответствуют `^[a-zA-Z][a-zA-Z0-9_.]*$`; значения — скаляры или плоские словари скаляров (`{"value": ...}` для selects). Ключи полей ищите через `list_jira_fields`. |

Валидация повторяет `extra_fields` из `create_issue`: identity-ключи
`project` / `issuetype` / `parent` отклоняются (проект, тип и родителя
задачи не редактируются), пустой mapping отклоняется до сетевого вызова.
**Workflow-поля правятся не здесь** — `status` / `resolution` меняются
через [`transition_issue`](#-transition_issue) (статус ставится на экране
перехода); если такие ключи попали в payload, ответ дополняется
соответствующей подсказкой.

**Пример вызова:**

```json
{
  "name": "update_issue",
  "arguments": {
    "issue_key": "DEVOPS-100",
    "fields": { "duedate": "2027-01-15", "customfield_XXXXX": { "value": "M" } }
  }
}
```

**Возвращает:**

```text
Updated DEVOPS-100: customfield_XXXXX, duedate.
```

При отказе Jira (`400`/`422`) ответ содержит строки `errorMessages`/`errors`
инстанса (замещённые по секретам, не более 20 строк на секцию), чтобы
вызывающий исправил payload, а не повторял вызов вслепую.

---

## 🧩 `list_issue_templates`

Показать доступные шаблоны задач (встроенные + пользовательские из
`JTM_TEMPLATES_DIR`). Каждая запись содержит имя шаблона, шаблон заголовка
родителя, количество дочерних задач и типы родительских/дочерних задач.

**Параметры:** нет.

**Пример вызова:**

```json
{
  "name": "list_issue_templates",
  "arguments": {}
}
```

**Возвращает:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

Формат файла шаблона — в [task-templates.ru.md](task-templates.ru.md).

---

## 🧩 `create_issue_from_template`

Создать родительскую задачу Jira и её дочерние подзадачи из шаблона задач.
Родитель создаётся первым; дочерние создаются **последовательно** в порядке
из шаблона; каждая связывается с родителем, только если в шаблоне задан
непустой `child_link_type` (по умолчанию в схеме пусто — без связей;
поставляемый `stand-preparation` задаёт `Blocks`: ребёнок блокирует
родителя). При первой ошибке дочерней задачи создание **останавливается**,
и отчёт перечисляет созданное на текущий момент — ранее созданные задачи
НЕ откатываются. Ошибка родителя прерывает весь вызов до первой дочерней
задачи. С `parent_key` дети привязываются к СУЩЕСТВУЮЩЕМУ родителю,
родительская задача НЕ создаётся; дети создаются в `project_key`
(не в проекте родителя — несовпадение проектов роняет первого ребёнка
с Jira 400); родительские поля (`fields` шаблона и
`extra_fields`) тогда вливаются КАЖДОМУ ребёнку (поля ребёнка и
`extra_fields` побеждают при конфликте) — родитель уже существует
и не обновляется (отчёт явно говорит об этом, когда такие поля есть).
Созданный без ключа Jira ребёнок печатается как
`+ ? «<summary>» (created, key missing (id=…) — not linked)` и не связывается.

Заголовки, описания и теги рендерятся через jinja2 с аргументами вызова
(подробнее — [task-templates.ru.md](task-templates.ru.md)). Блоки `fields`
шаблона (родитель и дети) — сырые кастомные поля без рендеринга: их
значения jinja2 не обрабатывает. Дети получают из шаблона `estimate_hours`
как оценку трудозатрат.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `template` | string | да | Имя шаблона задач (напр. `stand-preparation`). |
| `project_key` | string | да | Ключ целевого проекта (напр. `DEVOPS`). |
| `summary` | string | да | Описание задачи от вызывающего — рендерится в заголовок родителя (`{{ summary }}`) и доступно описаниям дочерних задач. |
| `description` | string | нет | Необязательный дополнительный контекст — доступен описаниям шаблона как `{{ user_description }}`. |
| `parent_key` | string | нет | Ключ существующей родительской задачи (напр. `DEVOPS-100`). Если задан — дети привязываются к ней, родитель НЕ создаётся. |
| `link_children` | boolean | нет | Связывать каждую созданную дочернюю задачу с родителем ссылкой `child_link_type` из шаблона (no-op, если `child_link_type` шаблона пуст — таков дефолт схемы). По умолчанию `true`. Неудачная ссылка печатается как `! link failed` и никогда не останавливает создание детей. |
| `extra_fields` | object | нет | Сырые кастомные поля, вливаемые ПОВЕРХ полей шаблона и для родителя, и для каждого ребёнка (last-wins). В режиме привязки (задан `parent_key`) они вливаются каждому ребёнку вместе с родительскими полями шаблона; в режиме создания родительские поля шаблона остаются на родителе — на детей они НЕ копируются. Контракт ключей/значений как у `extra_fields` в [`create_issue`](#-create_issue) (identity-ключи отвергаются). |

**Пример вызова:**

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

**Возвращает:**

```text
Created parent Task DEVOPS-200.
Created children (15/15):
  + DEVOPS-201 (32h, created)
  + DEVOPS-202 (16h, created)
  ...
All children created successfully.
```

Привязка к существующему родителю (когда есть родительские поля, печатается
пометка attach-режима):

```text
Attaching children to existing parent DEVOPS-100.
(attach mode: parent-side fields applied to children only — the parent already exists and is not updated)
Created children (15/15):
  + DEVOPS-201 (32h, created)
  ...
All children created successfully.
```

Ребёнок создан, но возвращён без ключа (защитный отчёт, без связи):

```text
  + ? «Второй ребёнок» (created, key missing (id=10042) — not linked)
```

При ошибке дочерней задачи:

```text
Created parent Task DEVOPS-200.
Created children (2/15):
  + DEVOPS-201 (created)
  + DEVOPS-202 (created)
  x Прогнать smoke-тесты на стенде (failed: Jira/Tempo API error: API error 400 from ...)
Creation stopped at the first failure — earlier children were created and are NOT rolled back.
```

При ошибке ссылки (дети продолжают создаваться):

```text
Created parent Task DEVOPS-200.
Created children (2/2):
  + DEVOPS-201 (created)
  ! link failed: Jira/Tempo API error: API error 400 ... (link type not found)
  + DEVOPS-202 (created)
  ! link failed: ...
All children created, but some links failed — see '! link failed' lines above; child creation was not stopped.
```

---

## ⭐ `list_favorite_issues`

Список избранных задач текущего пользователя Jira. Возвращает ключи и summary.

**Параметры:** нет.

**Пример вызова:**

```json
{
  "name": "list_favorite_issues",
  "arguments": {}
}
```

**Возвращает:**

```text
Favorite issues (3):
- PROJECT-100: Implement login flow
- PROJECT-101: Code review process
- PROJECT-102: Fix CI pipeline
```

---

## 📝 `generate_weekly_report`

Сгенерировать еженедельный отчёт из worklog'ов Tempo и сохранить его как
файл. Группирует worklog'и по задачам, отображает известные задачи в
стабильные секции и записывает `<prefix>_<YYYY-MM-DD>_<YYYY-MM-DD>.<fmt>` в
настроенную директорию. С версии v0.3.0 параметр `format` выбирает формат:
`txt` (по умолч.), `md` (Markdown) или `json`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `target_date` | string | нет | Любая дата целевой недели (ISO `YYYY-MM-DD`). По умолч. сегодня. |
| `output_dir` | string | нет | Директория вывода. По умолч. `REPORT_OUTPUT_DIR` или `~/.mcp/jira-tempo-mcp/reports/`. Должна быть внутри разрешённого корня. |
| `template` | string | нет | Имя шаблона (напр. `default`, `weekly_summary`). По умолч. `REPORT_TEMPLATE` или `default`. Используется только при `format='txt'`. |
| `format` | string | нет | Формат вывода: `txt` (текст, по умолч.), `md` (Markdown), `json` (структурированный JSON). Расширение файла соответствует формату. |
| `username` | string | нет | Опциональное имя пользователя Jira для отчёта (вместо настроенного `JIRA_USER`). Если указано, worklog'и фильтруются по этому пользователю. |
| `include_dropped` | boolean | нет | Включить в ответ инструмента строки, отсечённые движком маппинга секций: `txt` — секция `Dropped lines (N)`, `json` — поле `dropped`, `md` — конструкционно `Dropped lines (0)` (детали отсечения доступны только в каналах `txt`/`json`). В лог попадает только счётчик `Dropped %d lines`, без содержимого. По умолч. `false`; рендер по умолчанию не меняется. |

> 🛡️ **Строгая валидация аргументов.** Генераторы (`generate_weekly_report`,
> `generate_team_report`, `generate_tasks_report`) отклоняют неизвестные
> параметры явной ошибкой `Unknown parameter(s): '<name>'. Valid parameters
> for this tool: ...` с перечнем валидных имён — опечатки больше не
> игнорируются молча.

**Пример вызова:**

```json
{
  "name": "generate_weekly_report",
  "arguments": { "target_date": "2026-06-19", "format": "md" }
}
```

**Возвращает:**

```text
Weekly report generated: /home/user/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md
Reports directory: /home/user/.mcp/jira-tempo-mcp/reports
```

> 💡 **Совет:** Настройка отчёта (маппинг секций, стабильный порядок, не-задачные
> секции) — в [reports.ru.md](reports.ru.md).

---

## 👥 `generate_team_report`

Сгенерировать командный отчёт из worklog'ов Tempo для нескольких
пользователей Jira. Для каждого пользователя загружаются worklog'ы с
ограничением параллельности (защита от rate-limit), рендерятся секции по
пользователям и агрегированная сводка, файл
`team_<YYYY-MM-DD>_<YYYY-MM-DD>_<users_hash>.<fmt>` записывается в
настроенную директорию. С версии v0.3.0 параметр `format` выбирает формат:
`txt` (по умолч.), `md` или `json`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `users` | array<string> | нет | Имена пользователей Jira. Если не указаны, используется `REPORT_TEAM_USERS` или текущий пользователь. |
| `date_from` | string | нет | Начальная дата (ISO `YYYY-MM-DD`). По умолч. понедельник текущей недели. |
| `date_to` | string | нет | Конечная дата (ISO `YYYY-MM-DD`). По умолч. пятница текущей недели. |
| `section_map` | object | нет | Опциональная замена для `REPORT_SECTION_MAP` (ключ задачи → заголовок секции) |
| `template` | string | нет | Имя шаблона. По умолч. `team_report`. Используется только при `format='txt'`. |
| `output_dir` | string | нет | Директория вывода. По умолч. `REPORT_TEAM_OUTPUT_DIR` или `REPORT_OUTPUT_DIR`. Должна быть внутри разрешённого корня. |
| `format` | string | нет | Формат вывода: `txt` (текст, по умолч.), `md` (Markdown), `json` (структурированный JSON). Расширение файла соответствует формату. |
| `include_dropped` | boolean | нет | Тот же контракт, что в [`generate_weekly_report`](#-generate_weekly_report): `txt` — секция `Dropped lines (N)`, `json` — поле `dropped`, `md` — конструкционное `Dropped lines (0)`. По умолч. `false`. |

> 🛡️ **Ограничение скорости (rate-limiting):** параллельные запросы к Tempo
> ограничены `TEMPO_MAX_CONCURRENT_REQUESTS` (по умолч. 3). Между пакетами
> запросов вставляется задержка `TEMPO_REQUEST_DELAY_MS` (по умолч. 100 мс).
> При HTTP 429 клиент повторяет запрос с экспоненциальной задержкой до
> `TEMPO_MAX_RETRIES` (по умолч. 3) раз.

**Пример вызова:**

```json
{
  "name": "generate_team_report",
  "arguments": {
    "users": ["alice", "bob", "carol"],
    "date_from": "2026-06-15",
    "date_to": "2026-06-19",
    "format": "md"
  }
}
```

**Возвращает:**

```text
Team report: 3 users, 24h total. Written to /home/user/.mcp/jira-tempo-mcp/reports/team_2026-06-15_2026-06-19_a1b2c3.md
Reports directory: /home/user/.mcp/jira-tempo-mcp/reports
```

---

## 📊 `generate_tasks_report`

Сгенерировать отчёт по задачам пользователя, сгруппированный по статусу, и
сохранить его как файл. Для одного пользователя: все задачи с полными
деталями (summary, срок, приоритет, комментарии). Для нескольких
пользователей: только активные задачи (категория статуса «In Progress»),
сгруппированные сначала по пользователю, затем по статусу. С версии v0.3.0
параметр `format` выбирает формат: `md` (Markdown, по умолч.), `txt` или
`json`.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `users` | array<string> | нет | Имена пользователей Jira. Если не указаны, используется `REPORT_TEAM_USERS` или текущий пользователь. |
| `active_only` | boolean | нет | Только активные задачи. Принудительно `true` для нескольких пользователей. По умолч. `false`. |
| `output_dir` | string | нет | Директория вывода. По умолч. `REPORT_OUTPUT_DIR` или `~/.mcp/jira-tempo-mcp/reports/`. Должна быть внутри разрешённого корня. |
| `format` | string | нет | Формат вывода: `md` (Markdown, по умолч.), `txt` (текст), `json` (структурированный JSON). Расширение файла соответствует формату. |

**Пример вызова:**

```json
{
  "name": "generate_tasks_report",
  "arguments": { "users": ["jdoe"], "format": "md" }
}
```

**Возвращает:**

```text
Tasks report generated: /home/user/.mcp/jira-tempo-mcp/reports/tasks_jdoe_2026-06-19.md (6 tasks, fmt=md)
```

---

## 📈 `week_status`

Статус недели пользователя (только чтение): часы по дням, дни без записей и
сумма против ожидаемой нормы. Дополняет пятничный ритуал отчёта — запускайте
перед отправкой, чтобы поймать недозатреканные дни.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `username` | string | нет | Имя пользователя Jira (напр. `jdoe`). По умолчанию `JIRA_USER`. |
| `target_date` | string | нет | Любая дата целевой недели (ISO `YYYY-MM-DD`). По умолч. сегодня. |
| `expected_hours` | integer | нет | Ожидаемая недельная норма в часах. По умолч. `40`. |

**Семантика:**

- Окно данных — пн–вс; записи сб/вс учитываются в сумме, но помечаются как
  **вне окна рендера** (еженедельный отчёт рендерит только пн–пт).
- Рабочие дни — пн–пт; норма — параметр вызова (`expected_hours`, по умолч.
  `40`), а не серверная константа.
- Рабочий день с более чем 8 часами помечается как переработка.
- Только чтение: инструмент ничего не пишет и не вызывает write-API.

**Пример вызова:**

```json
{
  "name": "week_status",
  "arguments": { "username": "jdoe", "target_date": "2026-10-28" }
}
```

**Возвращает:**

```text
Week status for jdoe (2026-10-26 .. 2026-11-01):
- Mon 2026-10-26: 8h
- Tue 2026-10-27: 8h 30m (over 8h)
- Wed 2026-10-28: 7h
- Thu 2026-10-29: 8h
- Fri 2026-10-30: 8h
- Sat 2026-10-31: 0h
- Sun 2026-11-01: 0h
Total tracked: 39h 30m of 40h expected (short by 30m)
Days without entries (Mon-Fri): none
```

---

## 🔍 `report_gaps`

Детектор полноты отчётов (**только чтение**): сопоставляет недели, в которых
есть worklog'и, с файлами отчётов на диске. Для каждой недели с учтённым
временем начиная с `since` сообщает, существует ли файл отчёта
`*_<monday>_<friday>.*` (и сколько часов учтено), — сразу видно, за какие
недели отчёт ещё не создан.

Файлы отчётов ищутся в **корне `REPORT_OUTPUT_DIR`** (fallback
`~/.mcp/jira-tempo-mcp/reports/`), сканирование **рекурсивное** — файл
считается где бы он ни лежал в дереве, включая раскладку по конвенции дерева отчётов организации
(`<корень>/<год>/<месяц>/weekly/`). См.
[configuration.ru.md](configuration.ru.md#-сканирование-полноты-отчётов-report_gaps).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `username` | string | нет | Имя пользователя Jira для проверки полноты. По умолч. настроенный `JIRA_USER`. |
| `since` | string | нет | Начальная дата (ISO `YYYY-MM-DD`). По умолч. начало текущего года. Глубина сканирования ограничена 26 неделями назад. |

**Семантика:**

- Перечисляются только недели, в которых реально есть worklog'и, — пустые
  недели не считаются пробелами.
- `covered` — для недели существует хотя бы один файл
  `*_<monday>_<friday>.*`; `missing` — время учтено, но файла отчёта нет.
- Только чтение: инструмент ничего не пишет и не вызывает write-API.

**Пример вызова:**

```json
{
  "name": "report_gaps",
  "arguments": { "username": "jdoe", "since": "2026-09-01" }
}
```

**Возвращает:**

```text
Report coverage for jdoe since 2026-09-01 (weeks with worklogs):
- 2026-09-07 .. 2026-09-11: 32h — missing (no report file)
- 2026-09-14 .. 2026-09-18: 40h — covered (jdoe_2026-09-14_2026-09-18.md)
- 2026-09-21 .. 2026-09-25: 38h 30m — covered (jdoe_2026-09-21_2026-09-25.txt)
Coverage: 2 covered, 1 missing of 3 weeks with worklogs.
```

---

## 🎨 `list_report_templates`

Показать доступные шаблоны отчётов (встроенные + пользовательские). Возвращает имя
каждого шаблона, происхождение (`builtin` или `custom`), движок (`Jinja2`
или `Python`) и описание. Кастомные шаблоны обнаруживаются в
`REPORT_TEMPLATE_DIR`.

**Параметры:** нет.

**Пример вызова:**

```json
{
  "name": "list_report_templates",
  "arguments": {}
}
```

**Возвращает:**

```text
Report templates (4):
- default (builtin, Python): Canonical weekly report — [Author] Отчет работы за неделю, Mon–Fri, issue-grouped with stable sections
- my_custom (custom, Jinja2): My custom Jinja2 template
- team_report (builtin, Python): Team report: per-user sections with issue breakdown plus an aggregate summary (per-user totals, grand total, top 5 issues).
- weekly_summary (builtin, Python): Compact weekly summary: total hours, top 5 issues by time, no per-issue detail lines.
```

> 💡 **Совет:** См.
> [reports.ru.md#-пользовательские-шаблоны](reports.ru.md#-пользовательские-шаблоны) —
> как добавлять пользовательские шаблоны.

---

## 👁️ `preview_report_template`

Предпросмотр шаблона отчёта без записи файла — на встроенных **тестовых**
worklog'ах (по умолчанию) или на **реальных** worklog'ах Tempo за целевую
неделю (`live=true`). Полезно для изучения шаблонов перед генерацией отчёта
и как обязательный пре-чек перед любым ручным fallback.

> 🆕 **Новое в v0.4.0** (mock-режим); параметры `live` и `target_date`
> расширяют тот же инструмент — новой поверхности исполнения нет: кастомные
> `.py`-шаблоны и раньше исполнялись in-process, гейт —
> `REPORT_TEMPLATE_ALLOW_PY` (по умолч. `false`), см.
> [templates.ru.md](templates.ru.md#-безопасность-только-по-явному-включению).

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `template_name` | string | да | Имя шаблона (используйте `list_report_templates` для просмотра доступных) |
| `sample_data` | string | нет | Профиль тестовых данных (используется, когда `live` не задан): `default` (реалистичная неделя, несколько задач), `minimal` (один worklog), `empty` (без worklog'ов — проверяет рендер пустого состояния). По умолч. `default`. |
| `live` | boolean | нет | Рендерить **реальные** worklog'и целевой недели вместо тестовых. По умолч. `false` (mock). Текст возвращается в ответе инструмента; файл не пишется. |
| `target_date` | string | нет | Любая дата целевой недели (ISO `YYYY-MM-DD`). Выбирает реальную неделю для `live=true`; в mock-режиме игнорируется. |

**Пример вызова (mock, по умолчанию):**

```json
{
  "name": "preview_report_template",
  "arguments": { "template_name": "default", "sample_data": "minimal" }
}
```

**Пример вызова (live):**

```json
{
  "name": "preview_report_template",
  "arguments": { "template_name": "default", "live": true, "target_date": "2026-10-28" }
}
```

**Возвращает:** отрендеренный текст шаблона. Ниже — фактический mock-рендер
для `sample_data="minimal"` (снят с рантайма); `[Your Name]` — настроенный
автор (`REPORT_AUTHOR_NAME`, при отсутствии — `JIRA_USER`):

```text
[Your Name] Отчет работы за неделю (15.06.2026 - 19.06.2026):

1. [DEVOPS-101] - "Refactor Helm release workflow"
	+ Kicked off the refactor. — 1h
```

---

## 👤 `get_current_user`

Получить информацию об аутентифицированном пользователе (владельце PAT).
Возвращает имя пользователя, отображаемое имя, email, ключ и статус
активности. Полезно для проверки, под какой учётной записью работает сервер.

**Параметры:** нет.

**Пример вызова:**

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

---

## 🔎 `search_users`

Поиск пользователей Jira по имени, фамилии, имени пользователя или фрагменту
email. Возвращает список найденных пользователей с именем, ключом,
отображаемым именем, email и статусом активности.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `query` | string | да | Поисковый запрос — имя, фамилия или фрагмент имени пользователя |
| `max_results` | integer | нет | Максимальное количество пользователей. По умолч. `10`. |

**Пример вызова:**

```json
{
  "name": "search_users",
  "arguments": { "query": "jdoe", "max_results": 5 }
}
```

**Возвращает:**

```text
Users matching 'jdoe' (1):
- jdoe (jdoe): John Doe <i.jdoe@example.com> [active]
```

---

## 📋 `list_user_tasks`

Получить задачи, назначенные пользователю Jira. Возвращает до 100 задач,
отсортированных по последнему обновлению, — каждая со статусом, сроком,
summary, приоритетом, типом задачи, проектом и последними 2 комментариями.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `username` | string | да | Имя пользователя Jira (напр. `jdoe`) |
| `status_filter` | array<string> | нет | Опциональный список статусов для фильтрации |
| `max_results` | integer | нет | Максимальное количество задач. По умолч. `100`. |

**Пример вызова:**

```json
{
  "name": "list_user_tasks",
  "arguments": { "username": "jdoe", "status_filter": ["In Progress", "Open"] }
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

## 🔍 `list_issues_by_jql`

Поиск задач Jira через JQL-запрос (только чтение). Возвращает
отформатированный список задач с ключом, summary, статусом, приоритетом,
сроком и исполнителем. С issue #56 даты `created=` / `updated=` и пара
`spent=Xh/est=Yh` выбираются для каждой строки, но каждый из этих сегментов
печатается **только если задача реально несёт эти данные** — у свежей задачи
без оценки сегментов нет; так новую работу можно отличить от регулярной без
`get_issue`. Максимум 100 результатов.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `jql` | string | да | Строка JQL-запроса (напр. `project = DEVOPS AND assignee = jdoe ORDER BY updated DESC`) |
| `fields` | string | нет | Поля через запятую, добавляемые к запросу Jira. По умолч. `summary,status,priority,duedate,assignee,issuetype,project,created,updated`; сервер всегда добирает и тройку трудозатрат. Столбцы строк вывода — фиксированный поддерживаемый набор, описанный выше. |
| `max_results` | integer | нет | Максимальное количество результатов. По умолч. `50`. Ограничено `100`. |
| `include_description` | boolean | нет | Дополнительно вернуть описание каждой задачи. По умолч. `false` — чтобы списки оставались компактными. |

**Пример вызова:**

```json
{
  "name": "list_issues_by_jql",
  "arguments": {
    "jql": "project = DEVOPS AND assignee = jdoe ORDER BY updated DESC",
    "max_results": 5
  }
}
```

**Возвращает:**

```text
Issues matching JQL (2):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe | created=2026-06-01 | updated=2026-06-18 | spent=6h/est=16h
- [DEVOPS-102] Migrate Valkey chart | Open | priority=Medium | due=— | assignee=jdoe
```

(Вторая строка — свежая задача без штампов created/updated и без учёта
времени: дополнительные сегменты не печатаются.)

С `include_description: true` после каждой строки идёт отступ с описанием:

```text
Issues matching JQL (1):
- [DEVOPS-101] Refactor Helm release workflow | In Progress | priority=High | due=2026-06-20 | assignee=jdoe
    Description: Split the release workflow into reusable jobs.
```

---

## 🩺 `health_check`

Быстрая проверка «жив ли сервер» — рекомендуемый первый шаг, когда
MCP-клиент не видит инструменты (см.
[troubleshooting.ru.md](troubleshooting.ru.md#-диагностика-подключения)).
Сообщает версию сервера, версии Python и MCP SDK, пути конфига и наличие
учётных данных в **presence-схеме**: установлен ли секрет (`JIRA_PAT: set`)
— но никогда его значение. С `probe_apis=true` дополнительно проверяет
доступность API Jira/Tempo. Значения секретов исключены из ответа и из
логов на любом уровне логирования.

**Параметры:**

| Имя | Тип | Обяз. | Описание |
| --- | --- | --- | --- |
| `probe_apis` | boolean | нет | При `true` дополнительно проверяет API Jira и Tempo (read-only `get_myself` / `find_worker_key`) и сообщает по каждому `ok` / `FAILED (<ExceptionClass>)`. По умолч. `false`. Строгий boolean — без truthiness-приведения. |

**Пример вызова:**

```json
{
  "name": "health_check",
  "arguments": { "probe_apis": true }
}
```

**Возвращает:**

```text
Health check — jira-tempo-mcp <x.y.z>
Python: <python.version>
MCP SDK: <sdk.version>
Config: loaded (timezone=Europe/Moscow, log_level=INFO)
JIRA_BASE_URL: set
JIRA_USER: set
JIRA_PAT: set
TEMPO_API_TOKEN: not set (falls back to JIRA_PAT)
Paths:
  report_output_dir: (default ~/.mcp/jira-tempo-mcp/reports)
  team_output_dir: (default: report_output_dir)
  template_dir: /home/user/.config/jira-tempo-mcp/templates
  task_template_dir: (builtin only)
API probes:
  Jira (get_myself): ok
  Tempo (find_worker_key): ok
```

---

## ❌ Обработка ошибок

Все инструменты при сбое возвращают пользовательскую строку ошибки (не
сырой trace исключения). Частые шаблоны ошибок:

| Ошибка | Причина |
| --- | --- |
| `Invalid issue key '...'` | ключ не соответствует `^[A-Z][A-Z0-9]+-\d+$` |
| `Invalid date for ...` | дата не в ISO `YYYY-MM-DD` |
| `Could not parse duration: '...'` | в `time_spent` нет валидных токенов `w/d/h/m`, либо есть текст вне токенов «целое+единица» (`0.5h`, мусор в хвосте — дробные часы непредставимы) |
| `Jira/Tempo API error: 401 ...` | невалидный или истёкший PAT |
| `output_dir '...' resolves outside the allowed root` | попытка path traversal |
| `Could not identify your Tempo worker key` | несоответствие `JIRA_USER` или связь с Tempo |
| `Unknown parameter(s): '<name>'. Valid parameters for this tool: ...` | генератор получил ключ, которого нет в его схеме (строгая валидация) |
| `time_spent '...' parses to 0s — must be positive` | нулевая/отрицательная длительность создала бы пустой worklog |
| `Invalid input: ...` | клиентская/предполётная валидация отклонила аргументы (границы `estimate_hours`, форма и identity-ключи `extra_fields`, строгие булевы включая явный null, `link_type`/`parent_key`) — исправьте аргументы, не повторяйте вызов |

---

## ➡️ Дальнейшие шаги

- 📝 [reports.ru.md](reports.ru.md) — настройка еженедельного отчёта
- ⚙️ [configuration.ru.md](configuration.ru.md) — переменные окружения, влияющие на инструменты
- 🏗️ [architecture.ru.md](architecture.ru.md) — как диспетчеризуются инструменты

---

> 🧭 [⬅ Индекс документации](README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [Конфигурация](configuration.ru.md) · [Решение проблем](troubleshooting.ru.md) · [English version](api.md)
