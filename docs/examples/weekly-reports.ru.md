# 📝 Еженедельные отчёты

Генерация еженедельного отчёта из worklog'ов Tempo — пятничный ритуал, его
форматы, шаблоны и проверка покрытия, которая не даёт каталогу отчётов
дырявиться.

Внутренности отчётов (маппинг секций, формат имён файлов, переменные
окружения): [reports.ru.md](../reports.ru.md). Авторинг шаблонов:
[templates.ru.md](../templates.ru.md).

> 📖 **English version:** [weekly-reports.md](weekly-reports.md)

---

## Случаи

### 1. Еженедельный отчёт по умолчанию

💬 **Request:**

> «Пятница — сгенерируй мой еженедельный отчёт за эту неделю».

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- `target_date` — любая дата внутри целевой недели: генератор сам
  вычисляет неделю и рендерит пн–пт; параметров `date_from` / `date_to`
  у этого инструмента нет.
- Сервер забирает worklog'и недели из Tempo, группирует их по задачам,
  отображает известные задачи в стабильные секции (`REPORT_SECTION_MAP`) и
  пишет файл; `format` по умолчанию — `txt`.
- Неизвестные параметры отклоняются с явной ошибкой — генераторы строго
  валидируют аргументы.

📄 **Template/source:** `default` — встроенный Python-шаблон, доступен
всегда.

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt`

### 2. Еженедельный отчёт со своим шаблоном

💬 **Request:**

> «Тот же отчёт, но в моём компактном стендап-формате».

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "template": "standup" } }
```

⚙️ **How it works:**

- Параметр `template` выбирает зарегистрированный шаблон по имени; сначала
  выполните `list_report_templates`, чтобы увидеть имена, и просмотрите
  рендер, как в следующем случае.
- Шаблон применяется только при `format="txt"`; у форматов `md` и `json`
  свои фиксированные рендереры, параметр `template` ими игнорируется.
- Откуда берётся `standup` и как написать свой — см.
  [Свои шаблоны отчётов](custom-report-templates.ru.md#2-быстрый-старт-из-поставляемых-примеров-j2).

📄 **Template/source:** `standup` — ваш файл `.j2` в каталоге шаблонов
(по умолчанию `~/.config/jira-tempo-mcp/templates/`, переопределяется
переменной `REPORT_TEMPLATE_DIR`).

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.txt`
(канонический путь тот же — шаблон меняет содержимое, а не имя файла).

### 3. Предпросмотр перед генерацией

💬 **Request:**

> «Покажи, что получится из шаблона default, прежде чем писать файлы —
> сначала на тестовых данных, потом на моей реальной неделе».

🔧 **Tool call:**

```json
{ "name": "preview_report_template", "arguments": { "template_name": "default", "sample_data": "default" } }
```

```json
{ "name": "preview_report_template", "arguments": { "template_name": "default", "live": true, "target_date": "2026-06-17" } }
```

⚙️ **How it works:**

- Mock-режим (по умолчанию) рендерит встроенные профили тестовых worklog'ов:
  `default` (реалистичная неделя, несколько задач), `minimal` (один worklog),
  `empty` (пустое состояние) — без вызова Jira и без записи файла.
- `live=true` рендерит реальные worklog'и Tempo за неделю из `target_date` —
  файл по-прежнему не пишется; это же обязательная проверка перед любым
  ручным фолбэком отчёта.
- В live-режиме `sample_data` игнорируется; свои `.py`-шаблоны в любом
  режиме исполняются только при `REPORT_TEMPLATE_ALLOW_PY=1`.

📄 **Template/source:** любой зарегистрированный шаблон — предпросмотр
рендерит его в памяти.

✅ **Result:** отрендеренный текст отчёта в ответе инструмента, например
mock-рендер `minimal`:

```text
[Your Name] Отчет работы за неделю (15.06.2026 - 19.06.2026):

1. [DEVOPS-101] - "Refactor Helm release workflow"
	+ Kicked off the refactor. — 1h
```

### 4. Одна неделя, три формата

💬 **Request:**

> «Мне отчёт за эту неделю в трёх видах: текст для архива, Markdown для
> вики и JSON для скрипта дашборда».

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "txt" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "md" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-17", "format": "json", "include_dropped": true } }
```

⚙️ **How it works:**

- Параметр `format` выбирает рендерер и расширение файла: `txt`
  (по умолчанию), `md` или `json`.
- `txt` — канал с поддержкой шаблонов; `md` и `json` рендерятся по
  фиксированным правилам.
- `include_dropped=true` добавляет диагностику маппинга секций: секцию
  `Dropped lines (N)` в `txt`, поле `dropped` в `json` (`md` всегда
  рендерит структурную константу `Dropped lines (0)`).

📄 **Template/source:** `default` для вызова `txt`; фиксированные рендереры
для `md`/`json`.

✅ **Result:**
`jdoe_2026-06-15_2026-06-19.txt`, `jdoe_2026-06-15_2026-06-19.md`,
`jdoe_2026-06-15_2026-06-19.json` в каталоге отчётов.

### 5. Перегенерировать старую неделю

💬 **Request:**

> «Отчёт за 24-ю неделю устарел — позже я добавил ещё записи времени.
> Перегенерируй».

🔧 **Tool call:**

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-06-15", "format": "md" } }
```

⚙️ **How it works:**

- Передайте любую дату старой недели — здесь понедельник W24 — и генератор
  пересоберёт отчёт по актуальным данным Tempo, включая записи, сделанные
  после первого запуска.
- Имена файлов канонические (`<prefix>_<monday>_<friday>.<fmt>`), поэтому
  новый файл перезаписывает старый — дубликаты не накапливаются.
- Префикс берётся из `REPORT_FILENAME_PREFIX` (по умолчанию `JIRA_USER`);
  шапка с автором — из `REPORT_AUTHOR_NAME`.

📄 **Template/source:** `default` (встроенный), если не передан свой
`template`.

✅ **Result:** `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-06-15_2026-06-19.md`
— перезаписан на месте.

### 6. Закрыть пробелы — перегенерировать недели без отчётов

💬 **Request:**

> «За 7–11 сентября есть часы, но нет отчёта. Исправь и докажи, что каталог
> полный».

🔧 **Tool call:**

```json
{ "name": "report_gaps", "arguments": { "since": "2026-09-01" } }
```

```json
{ "name": "generate_weekly_report", "arguments": { "target_date": "2026-09-09" } }
```

```json
{ "name": "report_gaps", "arguments": { "since": "2026-09-01" } }
```

⚙️ **How it works:**

- Первый `report_gaps` находит неделю со статусом `missing`; вызов
  генератора использует любую дату внутри неё (здесь среда `2026-09-09`);
  второй `report_gaps` доказывает, что неделя перешла в `covered` —
  проверка каталога делается инструментом, а не по памяти.
- Повторите пару для каждой строки `missing`; глубина сканирования — до 26
  недель назад.
- Read-only плюс одна запись на неделю — поток не трогает остальные недели.

📄 **Template/source:** `default` (встроенный) для дозаполняемого отчёта.

✅ **Result:** повторный запуск заканчивается строкой
`Coverage: 2 covered, 0 missing of 2 weeks with worklogs.`, на диске лежит
новый файл `~/.mcp/jira-tempo-mcp/reports/jdoe_2026-09-07_2026-09-11.txt`.

---

> 🧭 [⭐ Примеры — оглавление](README.ru.md) · [Возможности](../features.ru.md) · [API](../api.ru.md) · [Шаблоны задач](../task-templates.ru.md) · [English version](weekly-reports.md)
>
> ⬅ Назад: [Учёт времени](time-tracking.ru.md) · ➡ Далее: [Командные отчёты](team-reports.ru.md)
