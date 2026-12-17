from pathlib import Path
import json
root=Path(__file__).parent / 'node_modules'
lock=json.loads((Path(__file__).parent/'package-lock.json').read_text(encoding='utf-8'))
out=Path(__file__).parent.parent / 'mywellife/static/frontend/THIRD-PARTY-LICENSES.txt'
parts=['Third-party software notices. Versions are pinned in frontend/package-lock.json.\nSystem fonts are used; no Vibe template or font files are redistributed.\n']
fallbacks={'@arco-design/web-vue':'arco-design-web-vue-2.57.0.txt',
           '@vue/devtools-api':'vue-devtools-api-6.6.4.txt',
           'number-precision':'number-precision-1.6.0.txt'}
for name,record in sorted(lock['packages'].items()):
    if not name or record.get('dev'):
        continue
    p=Path(__file__).parent/name/'package.json'
    try: data=json.loads(p.read_text(encoding='utf-8'))
    except (ValueError,UnicodeError):continue
    licenses=[q for q in p.parent.iterdir() if q.is_file() and q.name.lower().startswith(('license','licence','copying'))]
    licenses=sorted(licenses)
    if not licenses and data.get('name') in fallbacks:
        licenses=[Path(__file__).parent/'licenses'/fallbacks[data['name']]]
    if not licenses:
        raise RuntimeError('Missing distribution license: '+str(data.get('name')))
    if licenses:
        parts.append('\n=== '+str(data.get('name'))+' '+str(data.get('version'))+' ('+str(data.get('license','see notice'))+') ===\n')
        for q in licenses:parts.append(q.read_text(encoding='utf-8',errors='replace'))
out.write_text('\n'.join(parts),encoding='utf-8',newline='\n')
