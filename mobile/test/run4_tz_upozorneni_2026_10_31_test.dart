/// ════════════════════════════════════════════════════════════════════════
/// RUN4-TZ (31. 10. 2026) — APPKA UPOZORNÍ NA ZMĚNU ČASOVÉHO PÁSMA
///
/// 🗣️ Majitel 30. 10. 2026 doslova: *„ok udelejme to tak ale at na to apka
/// upozorni -> ono hlavne je velka pravdepodobnost ze telo diky casovemu
/// posunu bude reagovat uplne jinak a nebude "spravne" zadne ICR... ale to
/// musi korigovat sam clovek"*.
///
/// DNES SPADNE: pásmo telefonu se do profilu posílalo (P-04, 23. 9.), ale
/// appka o změně ⛔ NIC neřekla — žádné `cekajiciZmena`, žádný dialog, žádný
/// text v cs / en / sk (soubor se ani nepřeloží).
/// PO OPRAVĚ PROJDE:
///   1. Praha → New York ⇒ čekající upozornění (odkud, kam, posun −6 h).
///   2. Beze změny / úplně první sync ⇒ ⛔ žádné upozornění.
///   3. „Rozumím" ⇒ upozornění zmizí a stejná změna se ⛔ neukáže znovu.
///   4. Návrat do původního pásma před potvrzením serverem ⇒ upozornění pryč.
///   5. Změna času (DST, 25. 10. / 28. 3., zmrazený `now`) ⛔ NENÍ změna pásma.
///   6. Posun hodin kolem změn času (Praha a NY je mají v jiné dny).
///   7. ⛔ Appka nemění žádný poměr: do profilu jde jen `timezone`.
///   8. Dialog: text o ICR / ISF + „Rozumím" (cs / en / sk).
///   9. `MainScaffold` dialog opravdu napojuje (zdrojový text).
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/timezone_sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/zmena_pasma_dialog.dart';

const praha = 'Europe/Prague';
const newYork = 'America/New_York';

class _Svet {
  String? zona = praha;
  bool sitPada = false;
  DateTime ted = DateTime.utc(2026, 11, 2, 12);
  final odeslano = <Map<String, dynamic>>[];

  TimezoneSyncService sluzba() => TimezoneSyncService(
        detect: () => zona,
        updateProfile: (fields) async {
          if (sitPada) throw const SocketException('bez sítě');
          odeslano.add(Map<String, dynamic>.from(fields));
          return <String, dynamic>{'timezone': fields['timezone']};
        },
        isAuthenticated: () async => true,
        now: () => ted,
        resumeCheckInterval: Duration.zero,
      );
}

Future<SharedPreferences> _prefs(String? potvrzeno) async {
  SharedPreferences.setMockInitialValues(
    potvrzeno == null ? {} : {kProfileTimezoneSyncedKey: potvrzeno},
  );
  SharedPreferences.resetStatic();
  return SharedPreferences.getInstance();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() => TimezoneSyncService.cekajiciZmena.value = null);

  group('upozornění na změnu pásma', () {
    test('1. Praha → New York ⇒ čekající upozornění s posunem -6 h', () async {
      final prefs = await _prefs(praha);
      final svet = _Svet();
      final s = svet.sluzba()..initAtStartup();

      svet.zona = newYork;
      svet.ted = svet.ted.add(const Duration(hours: 9));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);

      final z = TimezoneSyncService.cekajiciZmena.value;
      expect(z, isNotNull);
      expect(z!.z, praha);
      expect(z.na, newYork);
      expect(z.posunMinut, -360); // 2. 11.: CET (+1) vs. EST (-5)
      expect(prefs.getString(kTzZmenaCekajiciZKey), praha);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), newYork);
      // Po restartu appky se upozornění načte z SharedPreferences.
      TimezoneSyncService.cekajiciZmena.value = null;
      final poRestartu = await svet.sluzba().nactiCekajiciZmenu();
      expect(poRestartu?.na, newYork);
    });

    test('2a. beze změny pásma ⇒ ⛔ žádné upozornění', () async {
      await _prefs(praha);
      final svet = _Svet();
      final s = svet.sluzba()..initAtStartup();
      expect(await s.syncOnResume(), TimezoneSyncOutcome.unchanged);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
    });

    test('2b. úplně první sync (nic potvrzeného) ⛔ není změna', () async {
      final prefs = await _prefs(null);
      final svet = _Svet()..zona = newYork;
      final s = svet.sluzba()..initAtStartup();
      expect(await s.syncAtStartup(), TimezoneSyncOutcome.sent);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
    });

    test('3. „Rozumím" ⇒ zmizí a stejná změna se ⛔ neukáže znovu', () async {
      final prefs = await _prefs(praha);
      final svet = _Svet()..sitPada = true; // server NY nepotvrdí
      final s = svet.sluzba()..initAtStartup();

      svet.zona = newYork;
      expect(await s.syncOnResume(), TimezoneSyncOutcome.failed);
      expect(TimezoneSyncService.cekajiciZmena.value?.na, newYork,
          reason: 'tělo se posunulo i bez sítě — upozornit hned',);

      await s.potvrdUpozorneni();
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
      expect(prefs.getString(kTzZmenaPotvrzenoNaKey), newYork);

      // další návrat: pořád NY, server pořád nepotvrdil ⇒ ⛔ znovu neukazovat
      svet.ted = svet.ted.add(const Duration(minutes: 10));
      await s.syncOnResume();
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);

      // a cesta zpátky do Prahy (po potvrzení NY serverem) se ukáže zase
      svet.sitPada = false;
      svet.ted = svet.ted.add(const Duration(minutes: 10));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      svet.zona = praha;
      svet.ted = svet.ted.add(const Duration(days: 7));
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      final zpet = TimezoneSyncService.cekajiciZmena.value;
      expect(zpet?.z, newYork);
      expect(zpet?.na, praha);
    });

    test('4. návrat do pásma serveru před potvrzením ⇒ upozornění pryč',
        () async {
      final prefs = await _prefs(praha);
      final svet = _Svet()..sitPada = true;
      final s = svet.sluzba()..initAtStartup();

      svet.zona = newYork;
      await s.syncOnResume();
      expect(TimezoneSyncService.cekajiciZmena.value, isNotNull);

      svet.zona = praha;
      expect(await s.syncOnResume(), TimezoneSyncOutcome.unchanged);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
    });

    test('5. změna času (DST) se zmrazeným now ⛔ NENÍ změna pásma', () async {
      await _prefs(praha);
      final svet = _Svet()
        ..ted = DateTime.utc(2026, 10, 25, 0, 30); // 02:30 CEST v Praze
      final s = svet.sluzba()..initAtStartup();
      expect(await s.syncOnResume(), TimezoneSyncOutcome.unchanged);
      svet.ted = DateTime.utc(2026, 10, 25, 1, 30); // 02:30 CET (o hodinu zpět)
      expect(await s.syncOnResume(), TimezoneSyncOutcome.unchanged);
      svet.ted = DateTime.utc(2027, 3, 28, 1, 30); // 03:30 CEST (skok vpřed)
      expect(await s.syncOnResume(), TimezoneSyncOutcome.unchanged);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
    });
  });

  group('posun hodin', () {
    test('6. Praha → NY kolem změn času (jiné dny v Evropě a v USA)', () {
      // 24. 10. 2026: CEST (+2) vs. EDT (-4)
      expect(posunPasemMinut(praha, newYork, DateTime.utc(2026, 10, 24, 12)),
          -360,);
      // 26. 10. 2026: Praha už CET (+1), NY ještě EDT (-4) ⇒ jen -5 h
      expect(posunPasemMinut(praha, newYork, DateTime.utc(2026, 10, 26, 12)),
          -300,);
      // 2. 11. 2026: CET (+1) vs. EST (-5)
      expect(posunPasemMinut(praha, newYork, DateTime.utc(2026, 11, 2, 12)),
          -360,);
      // 20. 3. 2027: NY už EDT (-4), Praha ještě CET (+1) ⇒ -5 h
      expect(posunPasemMinut(praha, newYork, DateTime.utc(2027, 3, 20, 12)),
          -300,);
      expect(posunPasemMinut(newYork, praha, DateTime.utc(2027, 3, 29, 12)),
          360,);
      expect(posunPasemMinut('Mars/Olympus', praha, DateTime.utc(2026)),
          isNull, reason: 'neznámé pásmo ⇒ ⛔ vymyšlené číslo',);
    });

    test('formát posunu', () {
      expect(formatujPosunPasma(-360), '-6 h');
      expect(formatujPosunPasma(360), '+6 h');
      expect(formatujPosunPasma(330), '+5:30 h');
      expect(formatujPosunPasma(0), '0 h');
    });
  });

  test('7. ⛔ appka nemění žádný poměr: do profilu jde jen timezone', () async {
    await _prefs(praha);
    final svet = _Svet();
    final s = svet.sluzba()..initAtStartup();
    svet.zona = newYork;
    await s.syncOnResume();
    await s.potvrdUpozorneni();
    expect(svet.odeslano, isNotEmpty);
    for (final pole in svet.odeslano) {
      expect(pole.keys.toList(), ['timezone']);
    }
    final zdroj = File('lib/core/services/timezone_sync_service.dart')
        .readAsStringSync();
    for (final zakazane in ['icr', 'isf_manual', "'isf'", 'carb_ratio']) {
      expect(zdroj.contains(zakazane), isFalse, reason: zakazane);
    }
  });

  group('8. dialog', () {
    Future<void> pust(WidgetTester tester, String jazyk,
        {required Future<void> Function() potvrd,}) async {
      await tester.pumpWidget(
        MaterialApp(
          locale: Locale(jazyk),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () => ukazUpozorneniNaZmenuPasma(
                  context,
                  const ZmenaPasma(z: praha, na: newYork, posunMinut: -360),
                  potvrd: potvrd,
                ),
                child: const Text('otevřít'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('otevřít'));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
    }

    testWidgets('cs: odkud, kam, posun, ICR / ISF a „Rozumím" potvrdí',
        (tester) async {
      var potvrzeno = 0;
      await pust(tester, 'cs', potvrd: () async => potvrzeno++);

      final dialog = find.byKey(const Key('tzZmenaDialog'));
      expect(dialog, findsOneWidget);
      expect(find.descendant(of: dialog, matching: find.text(
          'Změnilo se časové pásmo',),), findsOneWidget,);
      expect(find.descendant(of: dialog, matching: find.textContaining(
          'America/New_York (dřív Europe/Prague)',),), findsOneWidget,);
      expect(find.descendant(of: dialog, matching: find.text(
          'Posun hodin: -6 h',),), findsOneWidget,);
      expect(find.descendant(of: dialog, matching: find.textContaining(
          'ICR, ISF',),), findsOneWidget,);
      expect(find.descendant(of: dialog, matching: find.textContaining(
          'Aplikace žádné poměry sama nemění',),), findsOneWidget,);

      await tester.tap(find.byKey(const Key('tzZmenaRozumim')));
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(potvrzeno, 1);
      expect(dialog, findsNothing);
    });

    testWidgets('Zpět (zavření mimo tlačítko) ⛔ nepotvrdí', (tester) async {
      var potvrzeno = 0;
      await pust(tester, 'cs', potvrd: () async => potvrzeno++);
      final nav = tester.state<NavigatorState>(find.byType(Navigator).first);
      nav.pop();
      await tester.pump();
      await tester.pump(const Duration(milliseconds: 300));
      expect(potvrzeno, 0);
    });

    test('en / sk: stejné sdělení o ICR / ISF', () {
      for (final jazyk in ['cs', 'en', 'sk']) {
        final l10n = lookupAppLocalizations(Locale(jazyk));
        expect(l10n.tzZmenaPomery, contains('ICR, ISF'), reason: jazyk);
        expect(l10n.tzZmenaPasma(praha, newYork), contains(newYork));
        expect(l10n.tzZmenaPosun('-6 h'), contains('-6 h'));
        expect(l10n.tzZmenaTitulek, isNotEmpty);
        expect(l10n.tzZmenaRozumim, isNotEmpty);
        expect(l10n.tzZmenaDenniUseky, isNotEmpty);
      }
    });
  });

  test('9. MainScaffold dialog napojuje (start i návrat do popředí)', () {
    final zdroj = File('lib/presentation/widgets/main_scaffold.dart')
        .readAsStringSync();
    expect(zdroj, contains('TimezoneSyncService.cekajiciZmena.addListener'));
    expect(zdroj, contains('nactiCekajiciZmenu()'));
    expect(zdroj, contains('ukazUpozorneniNaZmenuPasma('));
    expect(zdroj, contains('potvrdUpozorneni'));
  });
}
