#!/usr/bin/env python3
"""Připíše nové klíče do `lib/l10n/app_{cs,en,sk}.arb` a přegeneruje Dart (PA-P3a).

Vstup: jeden nebo víc JSON souborů se seznamem položek
    {"key": "sensorCardTitle", "cs": "…", "en": "…", "sk": "…",
     "placeholders": {"name": "String", "count": "int"}}   # placeholders volitelné

Klíče se připisují na KONEC všech tří ARB (textově — existující formátování
souborů zůstane beze změny), s metadaty `@klíč` ve všech třech jako zbytek projektu.
Pak se pustí `l10n_gen.py`. Klíč, který už existuje se STEJNÝMI texty, se přeskočí
(opakované spuštění je bezpečné); existující klíč s JINÝM textem = chyba.

Použití (z `mobile/`):  python3 tool/l10n_add.py tool/l10n_batches/*.json
              jen kontrola:  python3 tool/l10n_add.py --validate tool/l10n_batches/X.json
"""
import collections
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
L10N = os.path.normpath(os.path.join(HERE, '..', 'lib', 'l10n'))
LOCALES = ['cs', 'en', 'sk']
KEY_RE = re.compile(r'^[a-z][A-Za-z0-9]*$')
PH_RE = re.compile(r'\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]')


def main(paths):
    validate_only = '--validate' in paths
    paths = [p for p in paths if p != '--validate']
    items = []
    for p in paths:
        with open(p, encoding='utf-8') as f:
            items.extend(json.load(f))
    arbs = {}
    texts = {}
    for loc in LOCALES:
        path = os.path.join(L10N, f'app_{loc}.arb')
        with open(path, encoding='utf-8') as f:
            texts[loc] = f.read()
        arbs[loc] = json.loads(texts[loc], object_pairs_hook=collections.OrderedDict)
    seen = set()
    new = []
    errors = []
    for it in items:
        k = it['key']
        if k in seen:
            errors.append(f'{k}: duplicitní v dávkách')
            continue
        seen.add(k)
        if not KEY_RE.match(k):
            errors.append(f'{k}: není camelCase')
        ph = it.get('placeholders') or {}
        for n, t in ph.items():
            if t not in ('String', 'int'):
                errors.append(f'{k}: placeholder {n} typ {t} (povoleno String/int)')
        for loc in LOCALES:
            msg = it.get(loc)
            if not isinstance(msg, str) or not msg.strip():
                errors.append(f'{k}: chybí text {loc}')
                continue
            used = set(PH_RE.findall(msg))
            unknown = used - set(ph)
            if unknown:
                errors.append(f'{k}/{loc}: placeholdery bez metadat {sorted(unknown)}')
            if loc == 'cs' and set(ph) - used:
                errors.append(f'{k}/cs: nepoužité placeholdery {sorted(set(ph) - used)}')
        if k in arbs['en']:
            same = all(arbs[loc].get(k) == it.get(loc) for loc in LOCALES)
            if not same:
                errors.append(f'{k}: klíč už existuje s jiným textem')
            continue
        new.append(it)
    if errors:
        print('\n'.join(errors))
        sys.exit(1)
    if validate_only:
        print(f'OK: {len(new)} nových klíčů, {len(items) - len(new)} už v ARB (nic nezapsáno)')
        return
    for loc in LOCALES:
        t = texts[loc].rstrip()
        assert t.endswith('}'), loc
        body = t[:-1].rstrip()
        chunks = []
        for it in new:
            chunks.append(f'  {json.dumps(it["key"])}: {json.dumps(it[loc], ensure_ascii=False)}')
            ph = it.get('placeholders') or {}
            if ph:
                lines = [f'  "@{it["key"]}": {{', '    "placeholders": {']
                pl = []
                for n, ty in ph.items():
                    pl.append(f'      {json.dumps(n)}: {{\n        "type": {json.dumps(ty)}\n      }}')
                lines.append(',\n'.join(pl))
                lines.append('    }')
                lines.append('  }')
                chunks.append('\n'.join(lines))
        if chunks:
            body = body + ',\n' + ',\n'.join(chunks)
        out = body + '\n}\n'
        json.loads(out)  # musí být validní JSON
        with open(os.path.join(L10N, f'app_{loc}.arb'), 'w', encoding='utf-8', newline='\n') as f:
            f.write(out)
    print(f'přidáno klíčů: {len(new)} (přeskočeno již existujících: {len(items) - len(new)})')
    subprocess.check_call([sys.executable, os.path.join(HERE, 'l10n_gen.py')])


if __name__ == '__main__':
    main(sys.argv[1:])
