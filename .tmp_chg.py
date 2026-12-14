src = open('CHANGELOG.md', encoding='utf-8').read()
anchor = '- `create_issue` rejects the identity keys'
assert anchor in src, 'anchor missing'
add = ('- Task-template YAML loader rejects duplicate mapping keys (top-level or nested) '
       'with a `ValueError` instead of silently keeping the last one; a duplicated file '
       'is skipped from the registry with a warning.')
src = src.replace(anchor, add + '\n' + anchor)
open('CHANGELOG.md', 'w', encoding='utf-8').write(src)
print('changelog bullet added')
