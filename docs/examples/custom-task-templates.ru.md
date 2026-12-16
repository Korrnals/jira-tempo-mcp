# 🗂️ Свои шаблоны задач

Написание своих YAML-шаблонов задач — повторяемые чек-листы «родитель плюс
подзадачи», которые `create_issue_from_template` разворачивает одним
вызовом.

Это разбор на примерах. Полный справочник формата (таблица правил
валидации, контекст Jinja2, контракты полей):
[task-templates.ru.md](../task-templates.ru.md). Шаблоны отчётов —
отдельная система, см.
[Свои шаблоны отчётов](custom-report-templates.ru.md).

> 📖 **English version:** [custom-task-templates.md](custom-task-templates.md)

---

## Случаи

### 1. Структура YAML: родитель + подзадачи

💬 **Request:**

> «Как на самом деле выглядит файл шаблона задач, поле за полем?»

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Шаблон — один YAML-файл, описывающий родительскую задачу и упорядоченный
  список `tasks:` из подзадач. Обязательные: `name` (слаг,
  `^[a-z0-9][a-z0-9_-]*$`), `title` (непустой) и хотя бы одна подзадача с
  непустым `summary`.
- Необязательные у родителя и подзадач: `description` (рендерится через
  jinja2), `tag` (однострочный префикс), `estimate_hours` (положительное;
  превращается в `originalEstimate`), `fields` (сырой проброс кастомных
  полей). Необязательные на уровне шаблона: `parent_issuetype` /
  `child_issuetype` (по умолчанию `Task` / `Sub-task`) и `child_link_type`
  (по умолчанию **пустой** — подзадачи не связываются, пока шаблон не
  назовёт тип связи).
- Комментарии держите вне блочных скаляров; дублирующиеся ключи маппинга в
  любой части файла ломают загрузку.

📄 **Template/source:** любой `*.yaml` в `JTM_TEMPLATES_DIR` или
встроенный реестр.

✅ **Result:** минимальный скелет для копирования:

```yaml
name: deploy-checklist          # обязательно, уникальный слаг
title: "Deploy {{ summary }}"   # обязательно, рендерится jinja2
child_link_type: ""             # необязательно; "" = без связей (по умолчанию)
tasks:                          # обязательно, упорядоченные подзадачи
  - tag: "[pre]"                # необязательный префикс
    summary: "Проверить бэкапы"   # обязательно
    estimate_hours: 2           # необязательно -> оценка "2h"
```

### 2. Встроенный реестр

💬 **Request:**

> «Что поставляется из коробки?»

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- В пакете один встроенный шаблон: `stand-preparation` — 15 упорядоченных
  подзадач подготовки нового стенда ландшафта (IaC, Ansible, CI, кластер,
  интеграции, стабилизация, smoke-тесты), каждая с оценкой, точной до
  бакета.
- Поставляемый шаблон задаёт `child_link_type: "Blocks"`, поэтому каждая
  созданная подзадача блокирует родителя.
- Поставляемый YAML **обезличен**: `fields: {}` с примерами-заглушками в
  комментариях (`customfield_XXXXX`) — реальные значения разворачиваются
  переопределением оператора, а не в публичном репозитории.

📄 **Template/source:** `src/jira_tempo_mcp/templates/tasks/stand-preparation.yaml`
— ставится вместе с пакетом.

✅ **Result:**

```text
Task templates (1):
- stand-preparation: title='{{ summary }}', children=15, parent_issuetype=Task, child_issuetype=Sub-task
```

### 3. Переопределить встроенный по имени

💬 **Request:**

> «Оставь стендовый чек-лист, но сократи до шести шагов, которые мы реально
> делаем, — под тем же именем шаблона».

🔧 **Tool call:**

Создайте `~/.config/jira-tempo-mcp/task-templates/stand-preparation.yaml`
(подойдёт любой каталог, если направить туда `JTM_TEMPLATES_DIR`):

```yaml
name: stand-preparation         # то же имя = переопределение
title: "{{ summary }}"
child_link_type: "Blocks"
tasks:
  - tag: "[terraform]"
    summary: "Подготовить IaC-манифесты для «{{ summary }}»"
    estimate_hours: 16
  - tag: "[ansible]"
    summary: "Отработать прогон Ansible на стенде"
    estimate_hours: 8
  # ... ещё четыре шага
```

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- `JTM_TEMPLATES_DIR` сканируется на `*.yaml` при сборке реестра;
  пользовательский файл, чей `name` совпадает со встроенным,
  **заменяет** его — остальные пользовательские файлы становятся
  дополнениями.
- Без переменной (или при указании пустого/несуществующего каталога)
  сервер отдаёт только встроенные шаблоны.
- Держите каталог вне репозитория — именно здесь живут ваши
  инстанс-специфичные id кастомных полей (см. правила безопасности в
  последнем случае).

📄 **Template/source:** пользовательское переопределение через
`JTM_TEMPLATES_DIR=~/.config/jira-tempo-mcp/task-templates`.

✅ **Result:** в списке `stand-preparation` показан ваш размер списка
подзадач — следующий вызов `create_issue_from_template` использует
переопределение.

### 4. Новый шаблон с нуля, пошагово

💬 **Request:**

> «Каждый релизный деплой идёт по одним и тем же трём шагам — сделай из
> этого шаблон deploy-checklist».

🔧 **Tool call:**

Создайте `~/.config/jira-tempo-mcp/task-templates/deploy-checklist.yaml`:

```yaml
name: deploy-checklist
title: "Deploy {{ summary }}"
description: "Deployment run for {{ summary }} on {{ today }}. {{ user_description }}"
tasks:
  - tag: "[pre]"
    summary: "Verify backups and free disk space"
  - tag: "[deploy]"
    summary: "Run the deployment pipeline"
    description: "Trigger the pipeline for {{ summary }} and watch the first stage."
  - tag: "[post]"
    summary: "Smoke-check the public endpoint"
```

```json
{ "name": "list_issue_templates", "arguments": {} }
```

```json
{
  "name": "create_issue_from_template",
  "arguments": { "template": "deploy-checklist", "project_key": "DEVOPS", "summary": "release 1.4 to staging" }
}
```

⚙️ **How it works:**

- `{{ summary }}`, `{{ user_description }}`, `{{ project_key }}` и
  `{{ today }}` — четыре переменные шаблона; заполняются из аргументов
  вызова в момент создания.
- Подзадачи создаются в порядке шаблона как `Sub-task`; при пустом
  `child_link_type` (как здесь) они не связываются — добавьте
  `child_link_type: "Blocks"`, если должны блокировать родителя.
- Подзадача без `description` дублирует свой отрендеренный `summary` —
  пишите описания там, где одного summary мало.

📄 **Template/source:** ваш `deploy-checklist.yaml` в `JTM_TEMPLATES_DIR`.

✅ **Result:** родитель `Task DEVOPS-200` ("Deploy release 1.4 to staging")
плюс три подзадачи в порядке шаблона, в отчёте
`Created children (3/3) … All children created successfully.`

### 5. Проверить перед использованием

💬 **Request:**

> «Я только что написал свой первый шаблон — как проверить его, прежде чем
> создавать им задачи?»

🔧 **Tool call:**

```json
{ "name": "list_issue_templates", "arguments": {} }
```

⚙️ **How it works:**

- Валидация происходит **при загрузке** (pydantic): плохие формы — пустой
  `title`, ноль подзадач, отрицательный `estimate_hours`, списки в
  `fields`, ключи-идентичности вроде `project` — ломают загрузку с внятной
  ошибкой.
- **Инструмента предпросмотра для шаблонов задач нет** (в отличие от
  `preview_report_template` на стороне отчётов). Ваши проверки: файл
  появился в `list_issue_templates` с правильным числом подзадач и типами,
  и в логах загрузчика нет предупреждений о пропуске.
- Сломанный пользовательский файл пропускается с предупреждением и никогда
  не валит сервер — но он и молча исчезает из реестра, поэтому всегда
  подтверждайте наличие шаблона в списке до первого настоящего вызова.

📄 **Template/source:** ваш файл в `JTM_TEMPLATES_DIR`.

✅ **Result:** строка вашего шаблона в списке с ожидаемым `children=N` —
или её отсутствие плюс предупреждение загрузчика в логе сервера, если
что-то не так.

### 6. Правила безопасности: реальные значения не попадают в репозиторий

💬 **Request:**

> «Нашему стендовому шаблону нужны реальный id поля сложности и значения
> сервисов — можно просто вписать их в поставляемый YAML?»

🔧 **Tool call:**

```bash
# Реальные значения кладутся в ПОЛЬЗОВАТЕЛЬСКОЕ переопределение, вне любого репозитория:
mkdir -p ~/.config/jira-tempo-mcp/task-templates
# правьте ~/.config/jira-tempo-mcp/task-templates/stand-preparation.yaml
export JTM_TEMPLATES_DIR=~/.config/jira-tempo-mcp/task-templates
```

⚙️ **How it works:**

- Поставляемые шаблоны никогда не содержат реальных данных инстанса: ни
  реальных id кастомных полей, ни значений организации, ни названий
  реальных сервисов — в публичном репозитории только заглушки
  (`customfield_XXXXX`) и пустые `fields: {}`.
- Реальные значения живут в **каталоге пользовательских переопределений**
  (`JTM_TEMPLATES_DIR`, например `~/.config/jira-tempo-mcp/task-templates/`)
  — вне любого репозитория — именно чтобы они не попадали в публичное
  дерево через коммиты, примеры или документацию.
- Для данных на вызов действует та же охрана: передавайте
  инстанс-специфичные значения через `extra_fields` в вызове
  `create_issue_from_template`, а не запекайте их в файл шаблона.

📄 **Template/source:** поставляемые файлы — обезличены;
переопределения — вне репозитория.

✅ **Result:** публичный репозиторий остаётся чистым (поиск по
`customfield_[0-9]{4,}` или названиям организации не находит ничего), а
ваш сервер подставляет реальные значения из переопределения на момент
вызова.

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](custom-task-templates.md)
>
> ⬅ Назад: [Свои шаблоны отчётов](custom-report-templates.ru.md) · ➡ Далее: [Рецепты](recipes.ru.md)
