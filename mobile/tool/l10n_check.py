#!/usr/bin/env python3
"""Kontrolní skript lokalizace (PA-P3a) — „kompilátor v hlavě" pro l10n bez flutteru.

Ověřuje (z `mobile/`):
  1. ARB cs/en/sk: validní JSON, stejná množina klíčů, `@klíč` metadata v cs / sk
     (pokud jsou — flutter je bere jen ze šablony en, RUN8 A11) stejná jako v en,
     každý `{placeholder}` ve zprávě má metadata v šabloně.
  2. Vygenerované `app_localizations*.dart` přesně odpovídají ARB (`l10n_gen.py --check`).
  3. Každé použití `<proměnná>.klíč` na instanci AppLocalizations v `lib/` a `test/`
     odkazuje na existující getter / metodu a volá ji se správným počtem argumentů
     (getter bez závorek, metoda se závorkami).
  4. Soubor, který používá `AppLocalizations` / `lookupAppLocalizations`, ho importuje;
     soubor, který import má, ho i používá (jinak `unused_import`).
  5. Heuristika `const`: lokalizovaný text uvnitř `const` výrazu (nezkompiluje se).
  6. Osiřelé klíče (ARB klíč, který nikdo v `lib/` ani `test/` nečte) — jen výpis.
  7. Počet zbývajících `TODO l10n` v `lib/`.
Exit 1 = chyba v bodech 1–5.
Přepínač `--with-batches`: klíče z rozpracovaných `tool/l10n_batches/*.json` se berou
jako existující (pro kontrolu Dartu před sloučením dávek do ARB).
"""
import collections
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.normpath(os.path.join(HERE, '..'))
L10N = os.path.join(ROOT, 'lib', 'l10n')
LOCALES = ['cs', 'en', 'sk']
IMPORT_RE = re.compile(r"import\s+'(package:mobile/l10n/app_localizations\.dart|[./]*l10n/app_localizations\.dart|app_localizations\.dart)'")
PH_RE = re.compile(r'\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*[,}]')

errors = []
warnings = []


def err(m):
    errors.append(m)


def load_arbs():
    arbs = {}
    for loc in LOCALES:
        p = os.path.join(L10N, f'app_{loc}.arb')
        try:
            with open(p, encoding='utf-8') as f:
                arbs[loc] = json.load(f, object_pairs_hook=collections.OrderedDict)
        except Exception as e:  # noqa
            err(f'app_{loc}.arb: nevalidní JSON: {e}')
    return arbs


def check_arbs(arbs):
    keys = {loc: [k for k in a if not k.startswith('@')] for loc, a in arbs.items()}
    base = set(keys['en'])
    for loc in LOCALES:
        if set(keys[loc]) != base:
            err(f'app_{loc}.arb: jiné klíče než en: chybí {sorted(base - set(keys[loc]))[:10]}, '
                f'navíc {sorted(set(keys[loc]) - base)[:10]}')
        if len(keys[loc]) != len(set(keys[loc])):
            err(f'app_{loc}.arb: duplicitní klíče')
    sig = {}
    for k in keys['en']:
        # ⭐ RUN8 A11 / RUN5-NAL-5 (5. 11. 2026): flutter gen-l10n bere metadata
        # JEN ze šablony (`app_en.arb`) ⇒ cs / sk je mít NEMUSÍ. Chyba je jen
        # tehdy, když je cs / sk MÁ a liší se (dřív i chybějící = „liší“ ⇒
        # 17 falešných chyb `korekce*` / `iob*`, stejně už před run5).
        sablona = json.dumps(arbs['en'].get('@' + k, {}).get('placeholders', {}),
                             sort_keys=True)
        for loc in LOCALES:
            if loc == 'en' or ('@' + k) not in arbs[loc]:
                continue
            meta = json.dumps(arbs[loc]['@' + k].get('placeholders', {}), sort_keys=True)
            if meta != sablona:
                err(f'{k}: placeholdery v metadatech se mezi ARB liší ({loc})')
        ph = arbs['en'].get('@' + k, {}).get('placeholders', {})
        for loc in LOCALES:
            used = set(PH_RE.findall(arbs[loc].get(k, '')))
            if used - set(ph):
                err(f'{k}/{loc}: placeholder {sorted(used - set(ph))} bez metadat')
        sig[k] = list(ph)
    return sig


def dart_files():
    for sub in ('lib', 'test'):
        for root, _, files in os.walk(os.path.join(ROOT, sub)):
            if os.path.normpath(root) == os.path.normpath(L10N):
                continue
            for f in files:
                if f.endswith('.dart'):
                    yield os.path.join(root, f)


def strip_comments(src):
    # zjednodušeně: odstraní // komentáře mimo řetězce a /* */; řetězce nechá (kvůli pozicím
    # nahrazuje obsah komentářů mezerami)
    out = []
    i = 0
    n = len(src)
    while i < n:
        c = src[i]
        if src.startswith('//', i):
            j = src.find('\n', i)
            j = n if j < 0 else j
            out.append(' ' * (j - i))
            i = j
            continue
        if src.startswith('/*', i):
            j = src.find('*/', i + 2)
            j = n if j < 0 else j + 2
            out.append(re.sub(r'[^\n]', ' ', src[i:j]))
            i = j
            continue
        if c in ('"', "'"):
            q3 = src[i:i + 3]
            if q3 in ('"""', "'''"):
                j = src.find(q3, i + 3)
                j = n if j < 0 else j + 3
            else:
                j = i + 1
                while j < n and src[j] != c and src[j] != '\n':
                    if src[j] == '\\':
                        j += 1
                    j += 1
                j += 1
            out.append(src[i:j])
            i = j
            continue
        out.append(c)
        i += 1
    return ''.join(out)


def count_args(src, pos):
    """src[pos] == '(' → počet argumentů na nejvyšší úrovni."""
    depth = 0
    i = pos
    args = 0
    nonempty = False
    while i < len(src):
        c = src[i]
        if c in '([{':
            depth += 1
            if depth > 1:
                nonempty = True
        elif c in ')]}':
            depth -= 1
            if depth == 0:
                break
        elif c in '\'"':
            # přeskoč řetězec
            j = i + 1
            while j < len(src) and src[j] != c:
                if src[j] == '\\':
                    j += 1
                j += 1
            i = j
            nonempty = True
        elif c == ',' and depth == 1:
            args += 1
            nonempty = False
            i += 1
            continue
        elif not c.isspace() and depth >= 1:
            nonempty = True
        i += 1
    return args + (1 if nonempty else 0)


CONST_OPEN_RE = re.compile(r'const\s+(?:<[^>]*>\s*)?(?:[A-Z][\w.]*\s*(?:<[^>]*>)?\s*)?$')


def inside_const(src, pos):
    """Je pozice uvnitř `const X(…)` / `const [..]`? Projde uzavírající závorky zpět."""
    depth = 0
    i = pos - 1
    while i >= 0:
        c = src[i]
        if c in ')]}':
            depth += 1
        elif c in '([{':
            if depth == 0:
                if c == '{':
                    # tělo funkce / blok / mapa: dál nehledat, pokud nejde o `const {`
                    before = src[max(0, i - 40):i]
                    return bool(re.search(r'const\s*(?:<[^>]*>)?\s*$', before))
                before = src[max(0, i - 120):i]
                if CONST_OPEN_RE.search(before):
                    return True
            else:
                depth -= 1
        elif c == ';' and depth == 0:
            return False
        i -= 1
    return False


_L10N_VYRAZ_RE = re.compile(r'AppLocalizations|lookupAppLocalizations|_l10n\(')


def je_tear_off(src, pos):
    """⭐ RUN8 A11: `src[pos:]` začíná hned za jménem klíče bez závorky —
    je to metoda předaná jako HODNOTA (argument / prvek seznamu), tj. za ní
    následuje `,` nebo `)`? (`'${l10n.k}'` ani `= l10n.k;` tear-off nejsou.)"""
    i = pos
    while i < len(src) and src[i] in ' \t\r\n':
        i += 1
    return i < len(src) and src[i] in ',)'


def promenne_jinych_typu(src):
    """⭐ RUN8 A11: jména proměnných, která soubor deklaruje s hodnotou, jež
    NENÍ `AppLocalizations` (`final l = t.toLocal();`, `DateTime l = …`)."""
    jmena = set()
    for m in re.finditer(r'\b(?:final|var|const)\s+(\w+)\s*=\s*([^;]+);', src):
        if not _L10N_VYRAZ_RE.search(m.group(2)):
            jmena.add(m.group(1))
    for m in re.finditer(r'\b([A-Z]\w*)\??\s+(\w+)\s*=\s*([^;]+);', src):
        if m.group(1) != 'AppLocalizations' and not _L10N_VYRAZ_RE.search(m.group(3)):
            jmena.add(m.group(2))
    return jmena


def main():
    arbs = load_arbs()
    if len(arbs) != 3:
        report()
        return
    sig = check_arbs(arbs)
    if '--with-batches' in sys.argv:
        # rozpracované dávky (tool/l10n_batches/*.json) ber jako existující klíče
        import glob
        for bp in sorted(glob.glob(os.path.join(HERE, 'l10n_batches', '*.json'))):
            try:
                with open(bp, encoding='utf-8') as f:
                    for it in json.load(f):
                        sig.setdefault(it['key'], list((it.get('placeholders') or {})))
            except Exception as e:  # noqa
                err(f'{os.path.basename(bp)}: nečitelná dávka: {e}')
    r = subprocess.run([sys.executable, os.path.join(HERE, 'l10n_gen.py'), '--check'],
                       capture_output=True, text=True)
    if r.returncode != 0:
        err('vygenerované Dart soubory neodpovídají ARB: ' + r.stdout.strip().replace('\n', ' | '))
    used_keys = collections.Counter()
    all_keys = set(sig)
    key_re = re.compile(r'\b(' + '|'.join(sorted(all_keys, key=len, reverse=True)) + r')\b')
    for p in dart_files():
        with open(p, encoding='utf-8') as f:
            raw = f.read()
        src = strip_comments(raw)
        rel = os.path.relpath(p, ROOT)
        uses_class = bool(re.search(r'\bAppLocalizations\b|\blookupAppLocalizations\b', src.replace(
            "import 'package:mobile/l10n/app_localizations.dart';", '')))
        has_import = bool(IMPORT_RE.search(raw))
        if uses_class and not has_import:
            err(f'{rel}: používá AppLocalizations bez importu')
        if has_import and not uses_class:
            err(f'{rel}: import app_localizations.dart je nepoužitý')
        # proměnné typu AppLocalizations
        vars_ = set(re.findall(r'\b(\w+)\s*=\s*(?:await\s+)?(?:AppLocalizations\.of\([^;]*?\)!?|lookupAppLocalizations\(|_l10n\()', src))
        vars_ |= set(re.findall(r'\bAppLocalizations\??\s+(\w+)\s*[,)=;]', src))
        vars_ |= set(re.findall(r'\bAppLocalizations\??\s+get\s+(\w+)', src))
        vars_.discard('of')
        accessors = [re.escape(v) for v in sorted(vars_)]
        accessors += [r'AppLocalizations\.of\([^()]*\)!', r'lookupAppLocalizations\([^;]*?\)\)']
        acc_re = re.compile(r'(?<![\w./])(?:' + '|'.join(accessors) + r')\s*\??\.\s*(\w+)(\s*\()?')
        # ⭐ RUN8 A11 / RUN5-NAL-5: jména, která soubor deklaruje i jako NĚCO
        # JINÉHO (`final l = t.toLocal();` ⇒ `l.hour` není klíč l10n).
        jine = promenne_jinych_typu(src)
        for m in acc_re.finditer(src):
            name = m.group(1)
            if name in ('localeName',):
                continue
            if name not in sig:
                # proměnná stejného jména může být i něco jiného (např. `l`) — hlásíme jen
                # u typických jmen
                if m.group(0).startswith(('l10n', 'AppLocalizations', 'lookup', 'loc.', 'l.')):
                    promenna = re.match(r'\w+', m.group(0)).group(0)
                    radek = src.count(chr(10), 0, m.start()) + 1
                    if promenna in jine:
                        warnings.append(f'{rel}:{radek}: `{promenna}.{name}` — `{promenna}` je '
                                        f'v souboru i jiného typu (ne l10n), přeskočeno')
                    else:
                        err(f'{rel}:{radek}: neznámý klíč `{name}`')
                continue
            used_keys[name] += 1
            is_call = bool(m.group(2))
            want = len(sig[name])
            if want == 0 and is_call:
                err(f'{rel}:{src.count(chr(10), 0, m.start()) + 1}: `{name}` je getter, ne metoda')
            elif want > 0:
                if not is_call and je_tear_off(src, m.end()):
                    # ⭐ RUN8 A11: metoda předaná jako HODNOTA (tear-off, např.
                    # `slovoStropAbs: l10n.korekceSlovoStropAbs,`) — typ hlídá analyze.
                    pass
                elif not is_call:
                    err(f'{rel}:{src.count(chr(10), 0, m.start()) + 1}: `{name}` potřebuje {want} arg.')
                else:
                    n = count_args(src, m.end() - 1)
                    if n != want:
                        err(f'{rel}:{src.count(chr(10), 0, m.start()) + 1}: `{name}` volán s {n} arg., má {want}')
            if inside_const(src, m.start()):
                err(f'{rel}:{src.count(chr(10), 0, m.start()) + 1}: `{name}` uvnitř const výrazu')
        # hrubé počítání použití klíčů i mimo rozpoznané proměnné (pro osiřelé)
        for m in key_re.finditer(src):
            used_keys[m.group(1)] += 0 if used_keys[m.group(1)] else 0
    # osiřelé: klíč, který se v lib/ ani test/ nevyskytuje jako `.klíč`
    textall = ''
    for p in dart_files():
        with open(p, encoding='utf-8') as f:
            textall += strip_comments(f.read())
    dotted = set(re.findall(r'\.\s*(\w+)', textall))
    orphans = sorted(k for k in all_keys if k not in dotted)
    todo = 0
    for root, _, files in os.walk(os.path.join(ROOT, 'lib')):
        for f in files:
            if f.endswith('.dart'):
                with open(os.path.join(root, f), encoding='utf-8') as fh:
                    todo += fh.read().count('TODO l10n')
    print(f'klíčů v ARB: {len(all_keys)}')
    print(f'zbývá `TODO l10n` v lib/: {todo}')
    print(f'osiřelé klíče ({len(orphans)}): {", ".join(orphans)}')
    report()


def report():
    for w in warnings:
        print('VAROVÁNÍ:', w)
    for e in errors:
        print('CHYBA:', e)
    print(f'chyb: {len(errors)}')
    sys.exit(1 if errors else 0)


if __name__ == '__main__':
    main()
