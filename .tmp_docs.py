
def patch(path, pairs, optional=False):
    src = open(path, encoding='utf-8').read()
    for old, new in pairs:
        if old not in src:
            if optional: print('skip (no anchor):', path, repr(old[:50])); continue
            raise AssertionError(f'{path}: missing: {old[:70]!r}')
        src = src.replace(old, new)
    open(path, 'w', encoding='utf-8').write(src)
    print('patched', path)

# 1) attach children created in project_key (Design P3-3)
patch('docs/api.md', [(
  'With `parent_key` the children are attached to an existing issue',
  'With `parent_key` the children are attached to an existing issue (created in `project_key`, not in the parent\'s project — a mismatch fails the first child with a Jira 400)')], optional=True)
src = open('docs/api.md', encoding='utf-8').read()
if 'created in `project_key`' not in src:
    # fallback anchor search
    m = re.search(r'[^
]*parent_key[^
]*attach[^
]*', src)
    print('api.md fallback anchor:', m.group(0)[:120] if m else 'NOT FOUND')
