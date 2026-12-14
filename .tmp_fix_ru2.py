lines = open('README.ru.md', encoding='utf-8').read().split('\n')
# find the line starting the not-do bullet after the header
for i, l in enumerate(lines):
    if 'Операции записи' in l and 'только чтение' in l:
        lines[i] = '- Массовое управление задачами (батч-правки, перемещения, переводы статусов) — запись ограничена ворклогами и созданием задач из шаблонов или при декомпозиции.'
        print('replaced line', i+1)
        break
else:
    raise SystemExit('line not found')
open('README.ru.md', 'w', encoding='utf-8').write('\n'.join(lines))
