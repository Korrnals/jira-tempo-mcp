# ✨ Возможности — что умеет jira-tempo-mcp

`jira-tempo-mcp` — один пакет с тремя лицами: **MCP-сервер** с 33
инструментами поверх самохостинг-инстанса Jira (Server / Data Center) +
Tempo Timesheets 4, **CLI** (`jira-tempo-mcp`) для установки, обновления и
управления специалистом, и **standalone AI-агент-специалист**, который
дергает генераторы отчётов сервера из Copilot Chat и других оболочек.

Эта страница — карта возможностей. Полный справочник инструментов с
параметрами и примерами живёт в [api.ru.md](api.ru.md).

---

## 🗺️ В двух словах

| Группа возможностей | Инструменты | Подробнее |
| --- | --- | --- |
| 🔍 [Чтение Jira и Tempo](#-чтение-jira-и-tempo) | 8 | [api.ru.md](api.ru.md) |
| ⏱️ [Учёт времени](#-учёт-времени) | 3 | [api.ru.md](api.ru.md) |
| 🧩 [Создание задач и декомпозиция по шаблонам](#-создание-задач-и-декомпозиция-по-шаблонам) | 6 | [task-templates.ru.md](task-templates.ru.md) |
| 📊 [Отчёты](#-отчёты) | 7 | [reports.ru.md](reports.ru.md), [templates.ru.md](templates.ru.md) |
| 🩺 [Диагностика](#-диагностика) | 1 | [api.ru.md](api.ru.md) |
| 🖥️ [CLI и операции](#-cli-и-операции) | 6 команд | [cli.ru.md](cli.ru.md) |
| 🤖 [AI-агент-специалист](#-ai-агент-специалист) | — | [README §Агент JTM](../README.ru.md#-агент-jtm-standalone-агент-для-copilot-chat) |

---

## 🔍 Чтение Jira и Tempo

Инструменты только для чтения — фундамент, на котором строятся все отчёты.

| Инструмент | Что делает |
| --- | --- |
| [`get_issue`](api.ru.md#-get_issue) | Метаданные задачи: summary, статус, проект |
| [`list_issues_by_jql`](api.ru.md#-list_issues_by_jql) | Поиск задач по JQL (только чтение, до 100 результатов) |
| [`list_worklogs`](api.ru.md#-list_worklogs) | Worklog'и Tempo за период или один день |
| [`get_worklog`](api.ru.md#-get_worklog) | Один worklog по Tempo ID |
| [`list_favorite_issues`](api.ru.md#-list_favorite_issues) | Избранные задачи текущего пользователя |
| [`list_user_tasks`](api.ru.md#-list_user_tasks) | Задачи пользователя со статусом, приоритетом, комментариями |
| [`search_users`](api.ru.md#-search_users) | Поиск пользователей Jira по имени, фамилии или username |
| [`get_current_user`](api.ru.md#-get_current_user) | Информация об аутентифицированном пользователе (владельце PAT) |

---

## ⏱️ Учёт времени

| Инструмент | Что делает |
| --- | --- |
| [`create_worklog`](api.ru.md#-create_worklog) | Учесть время на задаче Jira, с комментарием |
| [`create_worklogs`](api.ru.md#-create_worklogs) | Учесть время пакетно — до 20 worklog'ов за вызов, атрибуты и результат на запись (запись, не идемпотентно) |
| [`update_worklog`](api.ru.md#-update_worklog) | Исправить время/коммент/дату/атрибуты worklog'а без удаления (с подтверждения владельца) |
| [`delete_worklog`](api.ru.md#-delete_worklog) | Удалить worklog (отмена неправильно учтённого времени; с подтверждения владельца) |
| [`list_work_attributes`](api.ru.md#-list_work_attributes) | Discovery атрибутов Tempo: ключи, типы, обязательность, допустимые значения |

---

## 🧩 Создание задач и декомпозиция по шаблонам

| Инструмент | Что делает |
| --- | --- |
| [`create_issue`](api.ru.md#-create_issue) | Создать задачу Jira — в том числе подзадачу через ключ родителя, с оценкой (`estimate_hours`) и сырыми кастомными полями (`extra_fields`) |
| [`create_issue_link`](api.ru.md#-create_issue_link) | Связать две существующие задачи типизированной ссылкой (по умолчанию `Blocks`: outward блокирует inward) |
| [`list_jira_fields`](api.ru.md#-list_jira_fields) | Список определений полей Jira с типом схемы — поверхность discovery для ключей `extra_fields` |
| [`list_field_options`](api.ru.md#-list_field_options) | Допустимые значения select-поля для проекта/типа задачи (create-meta) |
| [`list_projects`](api.ru.md#-list_projects) | Список видимых проектов Jira — проверить ключ перед созданием |
| [`list_issue_types`](api.ru.md#-list_issue_types) | Типы задач, которые предлагает проект |
| [`add_issue_comment`](api.ru.md#-add_issue_comment) | Добавить комментарий к существующей задаче |
| [`list_issue_transitions`](api.ru.md#-list_issue_transitions) | Показать переходы workflow, доступные задаче сейчас — discovery для `transition_issue` |
| [`transition_issue`](api.ru.md#-transition_issue) | Перевести задачу в другой статус по `transition_id` или `status_name`, с полями экрана и опциональным комментарием цепочкой (закрытие с датой выразимо) |
| [`update_issue`](api.ru.md#-update_issue) | Редактировать поля существующей задачи (`duedate`, `description`, кастомные поля) — валидация как у `extra_fields` в `create_issue` |
| [`list_issue_templates`](api.ru.md#-list_issue_templates) | Показать доступные шаблоны задач (встроенные + пользовательские) |
| [`create_issue_from_template`](api.ru.md#-create_issue_from_template) | Создать одну родительскую задачу и упорядоченный список дочерних подзадач из YAML-шаблона — или привязать детей к существующему родителю через `parent_key` |

**Шаблон задач** разворачивается в родительскую задачу и упорядоченный
список дочерних подзадач — повторяемый чеклист одним вызовом. В пакет
встроен шаблон `stand-preparation` (15 дочерних задач с оценками по
бакетам «Complexity»; поставляемый YAML обезличен — боевые значения
кастомных полей разворачиваются операторским override); свои YAML-файлы
переопределяют встроенные или добавляют новые через переменную окружения
`JTM_TEMPLATES_DIR`. Текстовые поля шаблона рендерятся в песочнице Jinja2
с контекстом (`summary`, `user_description`, `project_key`, `today`);
блоки `fields` (значения кастомных полей) и `estimate_hours` проходят как
есть, а дети связываются с родителем, только если шаблон задаёт непустой
`child_link_type` (поставляемый шаблон использует `Blocks`; дефолт схемы —
пусто, без связей).

Формат, правила валидации и пример: [task-templates.ru.md](task-templates.ru.md).

---

## 📊 Отчёты

Три генератора, каждый умеет `txt`, `md` и `json`:

| Инструмент | Что делает |
| --- | --- |
| [`generate_weekly_report`](api.ru.md#-generate_weekly_report) | Еженедельный отчёт из worklog'ов Tempo |
| [`generate_team_report`](api.ru.md#-generate_team_report) | Командный отчёт по нескольким пользователям Jira |
| [`generate_tasks_report`](api.ru.md#-generate_tasks_report) | Отчёт по задачам с группировкой по статусам — по одному пользователю (индивидуальный режим) или по нескольким (групповой режим, только активные задачи — определяется по не зависящему от языка `statusCategory`) |
| [`week_status`](api.ru.md#-week_status) | Статус недели: часы по дням, пустые дни, сверка с нормой (только чтение) |
| [`report_gaps`](api.ru.md#-report_gaps) | Детектор полноты отчётов: недели с worklog'ами против файлов отчётов на диске (только чтение) |

Шаблоны и обвязка вокруг них:

| Инструмент | Что делает |
| --- | --- |
| [`list_report_templates`](api.ru.md#-list_report_templates) | Показать доступные шаблоны отчётов (встроенные + пользовательские) |
| [`preview_report_template`](api.ru.md#-preview_report_template) | Отрисовать шаблон на образцовых данных — без вызова Jira, без записи файла |

**Пользовательские шаблоны отчётов**: положите файл `.j2` или `.py` в
каталог шаблонов — и он становится доступным по имени. Jinja2 работает в
песочнице; Python-шаблоны включаются явно (`REPORT_TEMPLATE_ALLOW_PY=1`).

Форматы отчётов и маппинг секций: [reports.ru.md](reports.ru.md).
Справочник для авторов шаблонов: [templates.ru.md](templates.ru.md).

---

## 🩺 Диагностика

| Инструмент | Что делает |
| --- | --- |
| [`health_check`](api.ru.md#-health_check) | Состояние сервера/конфига/доступности API — только presence, без секретов |

---

## 🖥️ CLI и операции

Консольный скрипт `jira-tempo-mcp` диспетчеризует шесть подкоманд (плюс
`--version` / `--help`):

| Команда | Что делает |
| --- | --- |
| `serve` | Запустить MCP-сервер через stdio (по умолчанию) |
| `doctor` | Локальная диагностика окружения — только чтение, без сети и записей |
| `install` | Интерактивный установщик (venv + `.env` + VS Code) |
| `uninstall` | Откатить установку |
| `update` | Самообновление; определяет режим установки (wheel / editable); автообновляет установленного специалиста |
| `install-specialist` | Установить AI-специалиста в AI-оболочки |

`install-specialist` знает реестр оболочек: `copilot`, `zcode`, `claude`,
`pi`, `hermes` и `opencode` поддерживаются, `codex` пропускается (нет
конвенции файлов агента). Оболочки «только skills» (`claude`, `pi`,
`hermes`, `opencode`) не получают файла агента — VS Code кросс-сканирует
каталог агентов claude, и файл агента JTM там породил бы дублирующуюся
запись в picker'е. Каждая установка записывает имена оболочек в файл
состояния; `update` после успешного обновления пакета переустанавливает
специалиста из новых данных.

Справочник команд: [cli.ru.md](cli.ru.md). Способы установки: [installation.ru.md](installation.ru.md).

---

## 🤖 AI-агент-специалист

Standalone-агент — **JTM: Jira Tempo Reports** — который предсказуемо строит
отчёты по Jira/Tempo, вызывая генераторы сервера. Работает в Copilot Chat
(графический пикер, недельный отчёт в один клик), ZCode, Claude Code, pi,
Hermes, OpenCode и других оболочках с поддержкой MCP. Поставляется внутри
wheel: переустановить его в любой момент можно командой `install-specialist`,
git clone не нужен.

С агентом ставятся два домен-skill: `jira-tempo-reports` (интерактивный
picker-флоу) и, с issue #57, `jira-tempo-tracking-profile` — **профиль стиля
трекинга**, который агент строит один раз по пользователю (только чтение),
сохраняет как `profile-<username>.md` в корне отчётов и переиспользует, чтобы
писать worklog'и в собственном стиле комментариев пользователя, держать нормы
8ч/40ч и потолок плана на задачу, гейтить каждую запись подтверждённой
по-дневной таблицей и сверять затраченное время с бакетами сложности из
Scenario 7.

Подробности: [README §Агент JTM](../README.ru.md#-агент-jtm-standalone-агент-для-copilot-chat),
таблица оболочек в [cli.ru.md](cli.ru.md#-install-specialist).

---

## ⚠️ Ограничения

- **E2E против реального Jira — только чтение, по политике.** Инструменты
  записи (`create_worklog`, `create_worklogs`, `update_worklog`,
  `delete_worklog`, `create_issue`, `create_issue_link`, `add_issue_comment`,
  `transition_issue`, `update_issue`, `create_issue_from_template`) существуют и покрыты unit-тестами на
  mock-транспорте; live-проверку записи на реальном инстансе сознательно не
  выполняем — вне сессии исправления, подтверждённой владельцем.
- **JQL-поиск ограничен 100 результатами** на один вызов `list_issues_by_jql`.

---

## ➡️ Дальнейшие шаги

- 🌐 [api.ru.md](api.ru.md) — полный справочник инструментов; эта страница —
  карта, а не справочник
- 📦 [installation.ru.md](installation.ru.md) — режимы установки и walkthrough
- ⚙️ [configuration.ru.md](configuration.ru.md) — переменные окружения

---

> 🧭 [⬅ Индекс документации](README.ru.md) · [⭐ Примеры](examples/README.ru.md) · [API](api.ru.md) · [Конфигурация](configuration.ru.md) · [Решение проблем](troubleshooting.ru.md) · [English version](features.md)
