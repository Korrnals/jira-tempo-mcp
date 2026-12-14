src = open('README.ru.md', encoding='utf-8').read()
old = '- Операции записи в Jira (создание/обновление задач или журнала работ) — только чтение.'
new = '- Массовое управление задачами (батч-правки, перемещения, переводы статусов) — запись ограничена ворклогами и созданием задач из шаблонов или при декомпозиции.'
assert old in src, 'anchor missing'
open('README.ru.md', 'w', encoding='utf-8').write(src.replace(old, new))
print('fixed')
