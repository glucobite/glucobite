/// ════════════════════════════════════════════════════════════════════════
/// 🚪📷 Hláška při odhlášení o fotkách katalogu ⛔ už nesmí lhát (24. 9. 2026)
///
/// PROČ TENHLE TEST EXISTUJE
/// `logoutConfirmPhotos` říkal „fotky … jsou uložené jen tady" (v telefonu).
/// Od backendu 1.28.0 (nasazen 23. 9. 2026, migrace 0087) se fotky položek
/// katalogu nahrávají na server (`MealCatalogPhotoSyncService`) a po
/// přihlášení se při pullu stáhnou zpět ⇒ věta byla NEPRAVDIVÁ a strašila
/// zbytečně. Zároveň ⛔ nesmíme slíbit víc, než appka umí: fotka pořízená
/// offline, která se ještě nestihla nahrát, se odhlášením opravdu ztratí
/// (`AuthRepositoryImpl._clearLocalPhotos` maže soubory I frontu uploadu).
///
/// CO SE HLÍDÁ
///   A. ⛔ Ve všech třech jazycích zmizelo tvrzení „jen tady / only here".
///   B. ⭐ Věta říká obojí: nahrané fotky se po přihlášení VRÁTÍ
///      + nenahraná (offline) fotka se ZTRATÍ. Jedno bez druhého = lež
///      nebo zbytečné strašení.
///   C. ⛔ Neslibuje „všechno se zálohuje" (další slib, který appka nedrží).
///   D. 🪤 Generované `app_localizations_*.dart` jsou v repu a upravují se
///      ručně ⇒ hlídá se, že ARB a Dart říkají TOTÉŽ (jinak by na telefonu
///      byl starý text, i když ARB vypadá opraveně).
///   E. Dialog tu větu opravdu ukazuje (klíč není sirotek).
///
/// MUTACE, kterými se test ověřoval (každá ho zčervená):
///   * vrácení původní věty do `app_cs.arb` → A (+ D, protože Dart už je nový)
///   * vynechání části o offline fotce → B
///   * „Všechny fotky se zálohují na server." → C
///
///     cd mobile && flutter test test/odhlaseni_hlaska_fotky_2026_09_24_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/logout_confirm_dialog.dart';

const _jazyky = ['cs', 'en', 'sk'];

/// Co MUSÍ zaznít (návrat po přihlášení) a co MUSÍ zaznít (ztráta nenahrané).
// 🚤 `RegExp` v Dartu ⛔ NENI const konstruktor ⇒ `const` tu
// ⛔ nejde. `final` na top-levelu se stejne vyhodnoti jednou.
final _musiObsahovat = <String, List<RegExp>>{
  'cs': [RegExp(r'na server'), RegExp(r'po přihlášení'), RegExp(r'zpět'),
         RegExp(r'offline'), RegExp(r'nenahran'), RegExp(r'ztratí'),],
  'en': [RegExp(r'server'), RegExp(r'log in'), RegExp(r'come back'),
         RegExp(r'offline'), RegExp(r'not been uploaded'), RegExp(r'lost'),],
  'sk': [RegExp(r'na server'), RegExp(r'po prihlásení'), RegExp(r'späť'),
         RegExp(r'offline'), RegExp(r'nenahran'), RegExp(r'stratí'),],
};

/// Co ⛔ NESMÍ zaznít: stará lež („jen tady") a nový přeslib („všechno").
// 🚤 `RegExp` v Dartu ⛔ NENI const konstruktor ⇒ `const` tu
// ⛔ nejde. `final` na top-levelu se stejne vyhodnoti jednou.
final _nesmiObsahovat = <String, List<RegExp>>{
  'cs': [RegExp(r'jen tady'), RegExp(r'uložené jen'), RegExp(r'všechn', caseSensitive: false),
         RegExp(r'zálohuj', caseSensitive: false),],
  'en': [RegExp(r'only here'), RegExp(r'stored only'), RegExp(r'\ball\b', caseSensitive: false),
         RegExp(r'backed up', caseSensitive: false), RegExp(r'backup', caseSensitive: false),],
  'sk': [RegExp(r'len tu'), RegExp(r'uložené len'), RegExp(r'všetk', caseSensitive: false),
         RegExp(r'zálohuj', caseSensitive: false),],
};

void main() {
  group('A + B + C — text hlášky', () {
    for (final kod in _jazyky) {
      test('$kod — nelže, říká obojí, neslibuje zálohu všeho', () {
        final text = lookupAppLocalizations(Locale(kod)).logoutConfirmPhotos;

        for (final re in _nesmiObsahovat[kod]!) {
          expect(text, isNot(matches(re)),
              reason: '$kod: „${re.pattern}" — buď stará lež (jen tady), '
                  'nebo přeslib (všechno / záloha)',);
        }
        for (final re in _musiObsahovat[kod]!) {
          expect(text, matches(re),
              reason: '$kod: chybí „${re.pattern}" — věta musí říct, že '
                  'nahrané se vrátí A nenahraná offline se ztratí',);
        }
      });
    }

    test('en a sk nejsou zkopírovaná čeština', () {
      final cs = lookupAppLocalizations(const Locale('cs')).logoutConfirmPhotos;
      final en = lookupAppLocalizations(const Locale('en')).logoutConfirmPhotos;
      final sk = lookupAppLocalizations(const Locale('sk')).logoutConfirmPhotos;
      expect(en, isNot(cs));
      expect(sk, isNot(cs));
      expect(en, isNot(matches(RegExp('[ěščřžýáíéůúňťď]'))));
    });
  });

  group('D — 🪤 ARB a ručně upravený generovaný Dart říkají totéž', () {
    for (final kod in _jazyky) {
      test(kod, () {
        // Test běží z `mobile/` (flutter test) — cesta relativně k němu.
        final soubor = File('lib/l10n/app_$kod.arb');
        expect(soubor.existsSync(), isTrue, reason: 'chybí ${soubor.path}');
        final arb = jsonDecode(soubor.readAsStringSync()) as Map<String, dynamic>;
        final zArb = arb['logoutConfirmPhotos'] as String;
        final zDart = lookupAppLocalizations(Locale(kod)).logoutConfirmPhotos;
        expect(zDart, zArb,
            reason: '$kod: `app_localizations_$kod.dart` ⛔ neodpovídá ARB — '
                'na telefonu by byl starý text',);
      });
    }
  });

  group('E — dialog větu ukazuje', () {
    testWidgets('cs: bullet s fotkami je v dialogu', (tester) async {
      await tester.pumpWidget(
        const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: LogoutConfirmDialog()),
        ),
      );
      await tester.pumpAndSettle();
      final cs = lookupAppLocalizations(const Locale('cs'));
      expect(find.text(cs.logoutConfirmPhotos), findsOneWidget);
      expect(find.textContaining('jen tady'), findsNothing);
    });
  });
}
