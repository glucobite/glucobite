// 🔐 POJISTKA: minimální délka hesla v mobilu musí sedět se SERVEREM.
//
// 🔴 SKUTEČNÁ CHYBA, nalezená 11. 9. 2026 při revizi backlogu proti kódu:
//
//   `register_page.dart`       → `if (v.length < 8)`   ✅
//   `reset_password_page.dart` → `if (v.length < 6)`   ⛔
//
// ⭐ AUTORITA JE SERVER. `backend/utils/password_policy.py` má
// `MIN_PASSWORD_LENGTH = 8` a vynucuje ji na **všech třech** cestách
// (registrace, reset hesla, změna hesla). Jeho vlastní docstring dokonce říká:
// *„dřív nejednotné: reset 6, change 8"* — ⇒ ⭐ **server se sjednotil
// a mobil zůstal pozadu**.
//
// ⚠️ CO TO DĚLALO UŽIVATELI: heslo o 6–7 znacích prošlo kontrolou v appce,
// odeslalo se — a server ho odmítl (422). ⇒ ⛔ Formulář, který řekne „v pořádku"
// něčemu, co v pořádku není. Nejhorší možný okamžik: člověk si **resetuje
// heslo**, protože se nemůže dostat do appky.
//
// ⭐⭐ PRAVIDLO: *Když pravidlo vynucuje server, klient ho smí jen ZOPAKOVAT —
// ⛔ nikdy si ho nesmí vymyslet mírnější.* Mírnější kontrola na klientovi
// ⛔ nic nepovoluje, jen **odkládá odmítnutí** na horší chvíli.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ nehlídá blocklist („heslo123",
// „password"…). Ten je na serveru **schválně** — klient nemá důvod ho znát
// a 422 s důvodem je na to správná odpověď. ⭐ Hlídá se **jen to jedno číslo**,
// které se rozešlo.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Přečte `MIN_PASSWORD_LENGTH` ze **serverového** zdroje pravdy.
///
/// ⭐ Schválně se to ⛔ nepíše do testu jako konstanta: kdyby server minimum
/// zvedl, test musí spadnout **sám**, ⛔ ne čekat, až si toho někdo všimne.
int _serverMinimum() {
  final f = File('../backend/utils/password_policy.py');
  expect(
    f.existsSync(),
    isTrue,
    reason: '⛔ Nenašel jsem `backend/utils/password_policy.py`. '
        '`flutter test` se spouští z `mobile/`, server je o adresář výš. '
        'Kdyby se soubor přesunul, tenhle test přestane hlídat — ⭐ a proto '
        'raději spadne, než aby mlčel.',
  );
  final m = RegExp(r'^MIN_PASSWORD_LENGTH\s*=\s*(\d+)', multiLine: true)
      .firstMatch(f.readAsStringSync());
  expect(
    m,
    isNotNull,
    reason: '⛔ V `password_policy.py` se nenašlo `MIN_PASSWORD_LENGTH = <číslo>`.',
  );
  return int.parse(m!.group(1)!);
}

/// Všechny kontroly délky hesla v přihlašovacích obrazovkách mobilu.
List<({String soubor, int cislo})> _kontrolyVMobilu() {
  final nalezy = <({String soubor, int cislo})>[];
  final dir = Directory('lib/presentation/pages/auth');
  expect(dir.existsSync(), isTrue, reason: '⛔ Chybí `lib/presentation/pages/auth`.');

  // ⭐ Hledá se `v.length < N` **v těsném sousedství** `PasswordMinLength`,
  // ⛔ ne každé `length < N` v souboru — jinak by test chytal kontroly
  // e-mailu nebo kódu a hlásil nesmysly.
  final vzor = RegExp(r'\.length\s*<\s*(\d+)\)\s*return\s+l10n\.\w*PasswordMinLength');
  for (final ent in dir.listSync(recursive: true)) {
    if (ent is! File || !ent.path.endsWith('.dart')) continue;
    for (final m in vzor.allMatches(ent.readAsStringSync())) {
      nalezy.add((soubor: ent.path, cislo: int.parse(m.group(1)!)));
    }
  }
  return nalezy;
}

void main() {
  group('minimální délka hesla', () {
    test('⭐ mobil vůbec nějakou kontrolu má', () {
      // 🪤 Bez tohohle by test níž prošel nad prázdným seznamem a **mlčel**,
      // kdyby se změnil zápis validátoru nebo název klíče v l10n.
      final k = _kontrolyVMobilu();
      expect(
        k,
        isNotEmpty,
        reason: '⛔ Nenašel jsem ani jednu kontrolu `…length < N) return '
            'l10n.…PasswordMinLength`. Buď zmizely, nebo se změnil zápis — '
            '⛔ v obou případech tenhle test přestal cokoli hlídat.',
      );
      expect(
        k.length,
        greaterThanOrEqualTo(2),
        reason: '⛔ Čekaly se aspoň dvě (registrace + reset hesla), '
            'našla se jen ${k.length}: $k',
      );
    });

    test('⛔ žádná obrazovka nepovoluje kratší heslo, než vyžaduje server', () {
      final minimum = _serverMinimum();
      final mirnejsi = _kontrolyVMobilu().where((k) => k.cislo < minimum).toList();
      expect(
        mirnejsi,
        isEmpty,
        reason: '🔴 Mobil povoluje kratší heslo než server ($minimum znaků):\n'
            '${mirnejsi.map((k) => '   ${k.soubor} → < ${k.cislo}').join('\n')}\n\n'
            '⭐ Heslo takové délky projde v appce, odešle se — a server ho '
            'odmítne 422. ⇒ Formulář řekne „v pořádku" něčemu, co v pořádku '
            'není.\n'
            '✅ Oprava: srovnej číslo v appce na $minimum **a zároveň text** '
            'v `lib/l10n/app_{cs,en,sk}.arb` (klíče `*PasswordMinLength`).\n'
            '⛔ Neopravuj to snížením `MIN_PASSWORD_LENGTH` na serveru — '
            'autorita je server.',
      );
    });

    test('⭐ a hlášky uživateli neříkají jiné číslo, než kolik se kontroluje', () {
      // 🪤 Číslo bývá na DVOU místech: v kódu (`< 8`) a v textu („alespoň 8
      // znaků"). ⛔ Když se rozejdou, appka odmítne heslo a **zdůvodní to
      // špatně** — a to je matoucí víc než tichý neúspěch.
      final minimum = _serverMinimum();
      final spatne = <String>[];
      for (final jazyk in ['cs', 'en', 'sk']) {
        final f = File('lib/l10n/app_$jazyk.arb');
        if (!f.existsSync()) continue;
        final vzor = RegExp('"(\\w*PasswordMinLength)"\\s*:\\s*"([^"]*)"');
        for (final m in vzor.allMatches(f.readAsStringSync())) {
          final text = m.group(2)!;
          final cisla = RegExp(r'\d+').allMatches(text).map((x) => x.group(0)!);
          if (cisla.isNotEmpty && !cisla.contains('$minimum')) {
            spatne.add('app_$jazyk.arb → ${m.group(1)}: "$text"');
          }
        }
      }
      expect(
        spatne,
        isEmpty,
        reason: '⛔ Text hlášky říká jiné číslo než $minimum:\n'
            '${spatne.join('\n')}\n'
            '⭐ Oprav `.arb` **i** vygenerované `lib/l10n/app_localizations_*.dart` '
            '(build je sice přegeneruje, ale v repu mají sedět).',
      );
    });
  });
}
