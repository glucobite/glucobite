#!/usr/bin/env python3
"""Napodobenina `flutter gen-l10n` pro GlucoBite (balík PA-P3a, 28. 9. 2026).

Proč: v sandboxu se `flutter` nesmí pouštět, ale ARB (cs/en/sk) a vygenerované
`lib/l10n/app_localizations*.dart` musí zůstat v souladu (test parity klíčů,
kompilace). Skript z ARB **deterministicky přegeneruje** všechny čtyři soubory
ve stejném formátu, jaký dává `flutter gen-l10n` (+ `dart format`, krátký styl,
80 sloupců), aby pozdější skutečný `flutter gen-l10n` dal co nejmenší diff.

Umí jen to, co projekt používá: gettery bez parametrů, metody s placeholdery
typu String / int (bez `format`) a `plural` přes celou zprávu nebo s textem
okolo. Na cokoli jiného (select, num/double/DateTime, vnořené plural…) skript
**spadne** — ⛔ nic nehádá.

Použití (z adresáře `mobile/`):
    python3 tool/l10n_gen.py            # přegeneruje soubory
    python3 tool/l10n_gen.py --check    # jen ověří, že soubory odpovídají ARB (exit 1 = rozdíl)

Ověření věrnosti: na ARB před balíkem PA-P3a dal skript byte-shodné výstupy
se všemi čtyřmi soubory, které vyrobil skutečný `flutter gen-l10n`.
"""
import collections
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
L10N = os.path.normpath(os.path.join(HERE, '..', 'lib', 'l10n'))
TEMPLATE = 'en'
LOCALES = ['cs', 'en', 'sk']  # pořadí ze `supportedLocales` (abecedně)
LANG_NAMES = {'cs': 'Czech', 'en': 'English', 'sk': 'Slovak'}
WIDTH = 80


def load(loc):
    with open(os.path.join(L10N, f'app_{loc}.arb'), encoding='utf-8') as f:
        return json.load(f, object_pairs_hook=collections.OrderedDict)


# ---------------------------------------------------------------- escapování
def esc_plain(text):
    """Text mimo interpolaci do Dart řetězce v jednoduchých uvozovkách."""
    return (text.replace('\\', '\\\\').replace("'", "\\'")
            .replace('"', '\\"').replace('\n', '\\n').replace('$', '\\$'))


def esc_doc(text):
    """Text do doc komentáře `/// **'…'**` (gen-l10n: ', " a nový řádek)."""
    return (text.replace('\\', '\\\\').replace("'", "\\'")
            .replace('"', '\\"').replace('\n', '\\n'))


def dart_len(line):
    """Délka řádku tak, jak ji počítá dart format (UTF-16 jednotky)."""
    return len(line.encode('utf-16-le')) // 2


IDENT_CHAR = re.compile(r'[A-Za-z0-9_]')


# ---------------------------------------------------------------- parser ICU
def parse_message(msg, placeholders, key):
    """Vrátí seznam uzlů: ('text', s) | ('ph', name) | ('plural', name, [(case, nodes)])."""
    pos = 0
    nodes = []

    def parse_seq(end_on_brace):
        nonlocal pos
        out = []
        buf = []
        while pos < len(msg):
            c = msg[pos]
            if c == '{':
                if buf:
                    out.append(('text', ''.join(buf)))
                    buf = []
                out.append(parse_arg())
                continue
            if c == '}':
                if end_on_brace:
                    break
                raise SystemExit(f'{key}: nečekaná }} v "{msg}"')
            buf.append(c)
            pos += 1
        if buf:
            out.append(('text', ''.join(buf)))
        return out

    def parse_arg():
        nonlocal pos
        assert msg[pos] == '{'
        pos += 1
        m = re.match(r'\s*([A-Za-z_][A-Za-z0-9_]*)\s*', msg[pos:])
        if not m:
            raise SystemExit(f'{key}: neumím placeholder v "{msg}"')
        name = m.group(1)
        pos += m.end()
        if msg[pos] == '}':
            pos += 1
            if name not in placeholders:
                raise SystemExit(f'{key}: placeholder {{{name}}} nemá metadata')
            return ('ph', name)
        if msg[pos] != ',':
            raise SystemExit(f'{key}: neumím "{msg}"')
        pos += 1
        m = re.match(r'\s*(plural)\s*,\s*', msg[pos:])
        if not m:
            raise SystemExit(f'{key}: umím jen plural: "{msg}"')
        pos += m.end()
        cases = []
        while True:
            m = re.match(r'\s*', msg[pos:])
            pos += m.end()
            if msg[pos] == '}':
                pos += 1
                break
            m = re.match(r'(=0|=1|=2|zero|one|two|few|many|other)\s*\{', msg[pos:])
            if not m:
                raise SystemExit(f'{key}: neumím případ plural v "{msg}"')
            case = {'=0': 'zero', '=1': 'one', '=2': 'two'}.get(m.group(1), m.group(1))
            pos += m.end()
            inner = parse_seq(True)
            for n in inner:
                if n[0] == 'plural':
                    raise SystemExit(f'{key}: vnořený plural neumím')
            assert msg[pos] == '}'
            pos += 1
            cases.append((case, inner))
        return ('plural', name, cases)

    nodes = parse_seq(False)
    return nodes


def interp(nodes):
    """Uzly (text/ph) → obsah Dart řetězce."""
    out = []
    for i, n in enumerate(nodes):
        if n[0] == 'text':
            out.append(esc_plain(n[1]))
        elif n[0] == 'ph':
            nxt = nodes[i + 1] if i + 1 < len(nodes) else None
            if nxt is not None and nxt[0] == 'text' and IDENT_CHAR.match(nxt[1][:1] or ' '):
                out.append('${' + n[1] + '}')
            elif nxt is not None and nxt[0] == 'plural_ref' and False:
                out.append('${' + n[1] + '}')
            else:
                out.append('$' + n[1])
        elif n[0] == 'plural_ref':
            nxt = nodes[i + 1] if i + 1 < len(nodes) else None
            if nxt is not None and nxt[0] == 'text' and IDENT_CHAR.match(nxt[1][:1] or ' '):
                out.append('${' + n[1] + '}')
            else:
                out.append('$' + n[1])
        else:
            raise AssertionError(n)
    return ''.join(out)


# ---------------------------------------------------------------- formát (dart format, krátký styl)
def signature_lines(name, params, tail):
    """`String name(params)` + tail (';' nebo ' {'), zalomeno jako dart format."""
    plist = ', '.join(f'{t} {n}' for n, t in params)
    one = f'  String {name}({plist}){tail}'
    if len(one) <= WIDTH:
        return [one]
    second = f'      {plist}){tail}'
    if len(second) <= WIDTH:
        return [f'  String {name}(', second]
    # plnění zleva (tak to dart format udělal u cgmSourceDisagreement)
    items = [f'{t} {n}' for n, t in params]
    lines = []
    cur = f'  String {name}('
    first = True
    for idx, it in enumerate(items):
        last = idx == len(items) - 1
        piece = it + ((')' + tail) if last else ',')
        cand = cur + ('' if first or cur.endswith('(') else ' ') + piece
        if len(cand) <= WIDTH or first and cur.endswith('('):
            if len(cand) > WIDTH and first:
                # ani první parametr se nevejde → na další řádek
                lines.append(cur)
                cur = '      ' + piece
            else:
                cur = cand
        else:
            lines.append(cur)
            cur = '      ' + piece
        first = False
    lines.append(cur)
    return lines


def placeholders_of(meta_entry):
    ph = collections.OrderedDict()
    for n, v in (meta_entry or {}).get('placeholders', {}).items():
        t = v.get('type', 'Object')
        if t not in ('String', 'int'):
            raise SystemExit(f'placeholder {n}: typ {t} skript neumí')
        if set(v) - {'type'}:
            raise SystemExit(f'placeholder {n}: {set(v) - {"type"}} skript neumí')
        ph[n] = t
    return ph


def gen_abstract(tmpl, header, footer):
    out = [header]
    for key, val in tmpl.items():
        if key.startswith('@'):
            continue
        meta = tmpl.get('@' + key)
        desc = (meta or {}).get('description')
        ph = placeholders_of(meta)
        out.append(f'  /// {desc if desc else "No description provided for @" + key + "."}\n')
        out.append('  ///\n')
        out.append(f'  /// In {TEMPLATE}, this message translates to:\n')
        out.append(f"  /// **'{esc_doc(val)}'**\n")
        if ph:
            out.extend(l + '\n' for l in signature_lines(key, list(ph.items()), ';'))
        else:
            out.append(f'  String get {key};\n')
        out.append('\n')
    # poslední prázdný řádek před `}` pryč
    if out[-1] == '\n':
        out.pop()
    out.append(footer)
    return ''.join(out)


def gen_impl(loc, arb, tmpl):
    cls = 'AppLocalizations' + loc[0].upper() + loc[1:]
    out = [
        "// ignore: unused_import\n",
        "import 'package:intl/intl.dart' as intl;\n",
        "import 'app_localizations.dart';\n",
        "\n",
        "// ignore_for_file: type=lint\n",
        "\n",
        f"/// The translations for {LANG_NAMES[loc]} (`{loc}`).\n",
        f"class {cls} extends AppLocalizations {{\n",
        f"  {cls}([String locale = '{loc}']) : super(locale);\n",
    ]
    for key, _ in tmpl.items():
        if key.startswith('@'):
            continue
        if key not in arb:
            raise SystemExit(f'{loc}: chybí klíč {key}')
        msg = arb[key]
        ph = placeholders_of(tmpl.get('@' + key))
        nodes = parse_message(msg, ph, key)
        out.append('\n  @override\n')
        if not ph:
            if any(n[0] != 'text' for n in nodes):
                raise SystemExit(f'{loc}/{key}: placeholder bez metadat')
            s = f"'{interp(nodes)}'"
            line = f'  String get {key} => {s};'
            if len(line) <= WIDTH:
                out.append(line + '\n')
            else:
                out.append(f'  String get {key} =>\n      {s};\n')
            continue
        out.extend(l + '\n' for l in signature_lines(key, list(ph.items()), ' {'))
        plurals = [n for n in nodes if n[0] == 'plural']
        top = []
        for i, n in enumerate(plurals):
            var = f'_temp{i}'
            pname = n[1]
            if pname not in ph:
                raise SystemExit(f'{loc}/{key}: plural nad neznámým {pname}')
            out.append(f'    String {var} = intl.Intl.pluralLogic(\n')
            out.append(f'      {pname},\n')
            out.append('      locale: localeName,\n')
            for case, inner in reversed(n[2]):
                line = f"      {case}: '{interp(inner)}',"
                if dart_len(line) <= WIDTH:
                    out.append(line + '\n')
                else:
                    # U15 / K-U14-3 (19. 10. 2026): dart format dlouhou větev
                    # pluralu zalomí za dvojtečku (odsazení +4). Dřív ji skript
                    # nechal na jednom řádku ⇒ `--check` hlásil 3 rozdíly
                    # a build soubory přeformátoval.
                    out.append(f"      {case}:\n          '{interp(inner)}',\n")
            out.append('    );\n')
        pi = 0
        for n in nodes:
            if n[0] == 'plural':
                top.append(('plural_ref', f'_temp{pi}'))
                pi += 1
            else:
                top.append(n)
        out.append(f"    return '{interp(top)}';\n")
        out.append('  }\n')
    out.append('}\n')
    return ''.join(out)


def main():
    check = '--check' in sys.argv
    arbs = {loc: load(loc) for loc in LOCALES}
    tmpl = arbs[TEMPLATE]
    keys = [k for k in tmpl if not k.startswith('@')]
    for loc, arb in arbs.items():
        k2 = [k for k in arb if not k.startswith('@')]
        if set(k2) != set(keys):
            raise SystemExit(f'app_{loc}.arb: jiná množina klíčů: '
                             f'chybí {sorted(set(keys) - set(k2))}, navíc {sorted(set(k2) - set(keys))}')
    apath = os.path.join(L10N, 'app_localizations.dart')
    with open(apath, encoding='utf-8') as f:
        cur = f.read()
    i = cur.index('  /// ', cur.index('static const List<Locale> supportedLocales'))
    header = cur[:i]
    j = cur.index('}\n\nclass _AppLocalizationsDelegate')
    footer = cur[j:]
    files = {apath: gen_abstract(tmpl, header, footer)}
    for loc in LOCALES:
        files[os.path.join(L10N, f'app_localizations_{loc}.dart')] = gen_impl(loc, arbs[loc], tmpl)
    bad = 0
    for p, content in files.items():
        with open(p, encoding='utf-8') as f:
            old = f.read()
        if old != content:
            bad += 1
            if check:
                print('ROZDÍL:', os.path.relpath(p, L10N))
            else:
                with open(p, 'w', encoding='utf-8', newline='\n') as f:
                    f.write(content)
                print('zapsáno:', os.path.relpath(p, L10N))
    print(f'klíčů: {len(keys)}; souborů s rozdílem: {bad}')
    if check and bad:
        sys.exit(1)


if __name__ == '__main__':
    main()
