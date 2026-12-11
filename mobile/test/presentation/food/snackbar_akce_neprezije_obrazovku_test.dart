// ⚠️ POJISTKA: akce v SnackBaru nesmí sáhnout na `context` bez `mounted`.
//
// 🔴 SKUTEČNÝ PÁD, 10. 9. 2026 (`app_error_log` #330, APK 1.3.1+6,
// samsung SM-S948B, Android 16, obrazovka `quick-add`, severity `fatal`):
//
//   _TypeError: Null check operator used on a null value
//     #0  State.context (package:flutter/src/widgets/framework.dart:959)
//     #1  _BarcodeScannerPageState._onDetect.<anonymous closure>
//         (barcode_scanner_page.dart:113)
//     #2  _SnackBarActionState._handlePressed
//
// ⭐ PROČ TO PADÁ: **SnackBar přežije obrazovku, která ho ukázala.** Když
// uživatel mezitím odejde (Zpět / `Navigator.pop` výš), je `State` už
// *disposed* — a getter `State.context` je uvnitř `_element!`. ⇒ Spadne to
// DŘÍV, než se vůbec dojde k tomu, co ta akce měla udělat.
//
// 🪤 PROČ TO NECHYTIL ŽÁDNÝ TEST: v celé aplikaci jsou `SnackBarAction`
// **dvě**. ⛔ Vzácný prvek se testuje nejhůř — a přitom právě u něj je
// „přežije obrazovku" výchozí chování, ⛔ ne výjimka.
//
// ⭐⭐ PRAVIDLO: *callback, který přežije widget, se ⛔ nesmí ptát widgetu
// na `context`.* Buď se `context` (resp. `ScaffoldMessengerState` /
// `NavigatorState`) zachytí PŘEDEM do proměnné, nebo se callback zeptá
// na `mounted` a když je `false`, ⛔ **neudělá nic**.
//
// ⛔ CO TENHLE TEST ZÁMĚRNĚ NEDĚLÁ: ⛔ nekontroluje všechny asynchronní
// callbacky v aplikaci (`Future.delayed`, `Timer`, `then`). Hlídá
// **jmenovitě** `SnackBarAction`, protože přesně tam ten pád nastal
// a je to uzavřená, spočitatelná množina. ⭐ Test, který chce hlídat
// všechno, nehlídá nic.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

/// Vrátí `lib/` jako adresář — ⛔ ať test netvrdí nic nad prázdnem.
Directory _lib() {
  final dir = Directory('lib');
  expect(
    dir.existsSync(),
    isTrue,
    reason: '⛔ Nenašel jsem adresář `lib/`. `flutter test` se spouští '
        'z `mobile/` — jinak tenhle test hlídá prázdno.',
  );
  return dir;
}

/// Všechny bloky `SnackBarAction( … )` ve zdrojácích, s cestou a řádkem.
List<({String soubor, int radek, String blok})> _snackBarAkce() {
  final vysledek = <({String soubor, int radek, String blok})>[];
  for (final ent in _lib().listSync(recursive: true)) {
    if (ent is! File || !ent.path.endsWith('.dart')) continue;
    final text = ent.readAsStringSync();
    var od = 0;
    while (true) {
      final i = text.indexOf('SnackBarAction(', od);
      if (i < 0) break;
      // ⭐ Závorková rovnováha, ⛔ ne pevný počet znaků: jinak by delší
      // callback utekl z okna a test by ho „neviděl" — tichá díra.
      var hloubka = 0;
      var j = text.indexOf('(', i);
      final zacatek = j;
      while (j < text.length) {
        if (text[j] == '(') hloubka++;
        if (text[j] == ')') {
          hloubka--;
          if (hloubka == 0) break;
        }
        j++;
      }
      final blok = text.substring(zacatek, j < text.length ? j + 1 : text.length);
      vysledek.add((
        soubor: ent.path,
        radek: '\n'.allMatches(text.substring(0, i)).length + 1,
        blok: blok,
      ),);
      od = i + 1;
    }
  }
  return vysledek;
}

void main() {
  group('SnackBarAction × zaniklá obrazovka', () {
    test('⭐ nějaké SnackBarAction v aplikaci vůbec existují', () {
      // 🪤 Kdyby se `SnackBarAction` přejmenovalo nebo zmizelo, test níž by
      // prošel nad prázdným seznamem a ⛔ mlčel by. Tohle je ta pojistka.
      expect(
        _snackBarAkce(),
        isNotEmpty,
        reason: '⛔ Nenašel jsem ani jeden `SnackBarAction`. Buď se změnil '
            'způsob zápisu, nebo se smazaly — v obou případech přestal '
            'test níž cokoli hlídat.',
      );
    });

    test('⛔ žádná akce nesahá na `context` bez `mounted`', () {
      final hrisnici = <String>[];
      for (final n in _snackBarAkce()) {
        // 🪤🪤 KOMENTÁŘE SE MUSÍ ODSTRANIT — a stálo to málem tichou díru.
        // Když jsem k opravě `barcode_scanner_page.dart` připsal vysvětlující
        // komentář, byla v něm věta „nesmí sáhnout na `context` bez `mounted`".
        // ⇒ Test by pak zezelenal i nad kódem, KDE STRÁŽCE NENÍ — stačilo by
        // o něm napsat. ⭐ Pojistka, kterou uspokojí komentář, ⛔ neměří kód.
        final kod = _bezKomentaru(n.blok);
        if (!kod.contains('context')) continue; // ⭐ nesahá — v pořádku
        if (kod.contains('mounted')) continue; // ⭐ ptá se — v pořádku
        hrisnici.add('${n.soubor}:${n.radek}\n    ${_jednaRadka(kod)}');
      }
      expect(
        hrisnici,
        isEmpty,
        reason: '🔴 Akce v SnackBaru sahá na `context`, ale neptá se na '
            '`mounted`:\n\n${hrisnici.join('\n\n')}\n\n'
            '⭐ SnackBar PŘEŽIJE obrazovku, která ho ukázala. Když uživatel '
            'mezitím odejde, je `State` disposed a `State.context` spadne na '
            '`Null check operator used on a null value` — DŘÍV, než se stihne '
            'udělat to, co ta akce měla.\n'
            '✅ Oprava (jedna ze dvou):\n'
            '   a) `onPressed: () { if (!mounted) return; … }`\n'
            '   b) zachyť si `ScaffoldMessenger.of(context)` / '
            '`Navigator.of(context)` do proměnné PŘED zobrazením SnackBaru '
            'a v callbacku už `context` vůbec nepoužívej.\n'
            '⛔ Neopravuj to smazáním testu — tenhle pád se stal doopravdy '
            '(app_error_log #330, 10. 9. 2026).',
      );
    });
  });
}

/// Odstraní `// …` a `/* … */` — ⭐ hlídá se KÓD, ⛔ ne to, co je o něm napsáno.
String _bezKomentaru(String s) => s
    .replaceAll(RegExp(r'/\*.*?\*/', dotAll: true), ' ')
    .replaceAll(RegExp(r'//[^\n]*'), ' ');

String _jednaRadka(String s) {
  final bezZalomeni = s.replaceAll(RegExp(r'\s+'), ' ').trim();
  return bezZalomeni.length > 160
      ? '${bezZalomeni.substring(0, 160)}…'
      : bezZalomeni;
}
