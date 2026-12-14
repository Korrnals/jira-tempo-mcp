
import re
for path, wk, hc, anchor in [
    ('README.md',
     '| `week_status` | Show the current week status: days tracked, logged hours vs an 8h day (read-only) |',
     '| `health_check` | Run connectivity and API probes (read-only diagnostics) |',
     '| `report_gaps` |'),
    ('README.ru.md',
     '| `week_status` | Статус текущей недели: отслеженные дни, часы против 8-часового дня (read-only) |',
     '| `health_check` | Проверка связности и API-проб (read-only-диагностика) |',
     '| `report_gaps` |'),
]:
    src = open(path, encoding='utf-8').read()
    idx = src.index(anchor)
    line_end = src.index('\n', idx)
    ins = wk + '\n' + hc + '\n'
    src = src[:line_end+1] + ins + src[line_end+1:]
    open(path, 'w', encoding='utf-8').write(src)
    print(path, 'rows added')
for path, old, new in [
    ('README.md',
     '- Jira write operations (create/update issues or worklogs) — read-only.',
     '- Bulk issue management (batch edit, move, transition) — write flows are scoped to worklogs and issue creation from templates or task decomposition.'),
    ('README.ru.md',
     '- Операции записи в Jira (создание/обновление задач и ворклогов) — только чтение.',
     '- Массовое управление задачами (батч-правки, перемещения, переводы статусов) — запись ограничена ворклогами и созданием задач из шаблонов или при декомпозиции.'),
]:
    src = open(path, encoding='utf-8').read()
    assert old in src, path + ': anchor missing'
    src = src.replace(old, new)
    open(path, 'w', encoding='utf-8').write(src)
    print(path, 'not-do fixed')
