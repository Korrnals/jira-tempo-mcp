
def patch(path, pairs):
    src = open(path, encoding='utf-8').read()
    for old, new in pairs:
        assert old in src, f'{path}: missing: {old[:70]!r}'
        src = src.replace(old, new)
    open(path, 'w', encoding='utf-8').write(src)
    print('patched', path)

patch('src/jira_tempo_mcp/server.py', [
    # dead branch: both arms identical
    ('        title = tpl.title if "{{" not in tpl.title else tpl.title',
     '        title = tpl.title'),
    # link_children param description caveat (mirror docs/api.md)
    ('        "link_children")',
     '        "link_children")'),
])
print('checks:')
src = open('src/jira_tempo_mcp/server.py', encoding='utf-8').read()
print('dead branch gone:', 'if "{{" not in tpl.title' not in src)
import re
m = re.search(r'"link_children"[^}]{0,400}?description"[^}]{0,300}?,\s*"boolean"', src)
print('link_children desc region found:', bool(m))
