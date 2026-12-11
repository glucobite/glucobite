#!/usr/bin/env python3
"""Najde existující ARB klíče podle textu (PA-P3a). Z `mobile/`:
    python3 tool/l10n_find.py "Zrušit"          # přesná shoda cs textu
    python3 tool/l10n_find.py -s "senzor"       # podřetězec (bez ohledu na velikost)
Prohledá ARB i rozpracované dávky `tool/l10n_batches/*.json`.
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
L10N = os.path.normpath(os.path.join(HERE, '..', 'lib', 'l10n'))
args = sys.argv[1:]
sub = False
if args and args[0] == '-s':
    sub = True
    args = args[1:]
q = ' '.join(args)
cs = json.load(open(os.path.join(L10N, 'app_cs.arb'), encoding='utf-8'))
en = json.load(open(os.path.join(L10N, 'app_en.arb'), encoding='utf-8'))
rows = [(k, v, en.get(k), 'ARB') for k, v in cs.items() if not k.startswith('@')]
for p in sorted(glob.glob(os.path.join(HERE, 'l10n_batches', '*.json'))):
    try:
        for it in json.load(open(p, encoding='utf-8')):
            rows.append((it['key'], it.get('cs'), it.get('en'), os.path.basename(p)))
    except Exception as e:  # noqa
        print(f'(nečitelná dávka {p}: {e})')
for k, v, e, src in rows:
    if not isinstance(v, str):
        continue
    hit = (q.lower() in v.lower() or q.lower() in k.lower()) if sub else v == q
    if hit:
        print(f'{k} [{src}]\n   cs: {v}\n   en: {e}')
