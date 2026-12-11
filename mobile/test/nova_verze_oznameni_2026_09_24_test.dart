/// ════════════════════════════════════════════════════════════════════════
/// 📱 „Je k dispozici verze X — Stáhnout" (24. 9. 2026)
///
/// 🗣️ Majitel: *„pojďme vzít tu notifikaci o nové verzi"* — appka při
/// spuštění nevtíravě řekne, že je nová verze, a nabídne odkaz ke stažení
/// (`APP_UPDATE_URL` ze serveru), protože distribuce APK je ruční.
///
/// CO SE HLÍDÁ
///   A. `AppVersionGate.updateOffer`: novější + odkaz ⇒ nabídka · stejná ⇒
///      ticho · chybí / rozbitý odkaz ⇒ nabídka **bez odkazu** (`updateUrl`
///      `null`) · ⛔ NIKDY neblokuje.
///   B. `NewerVersionNoticeSnooze.shouldShow`: po zavření se táž verze
///      ⛔ nevrátí hned — nejdřív za 24 h; jiná verze hned.
///   C. Widget `NewerVersionNotice`: obsah appky je vidět VŽDY (i s proužkem,
///      i bez něj); zavření zmizí a zapamatuje se; Stáhnout otevře odkaz;
///      rozbité úložiště ⇒ ticho; ⛔ žádný dialog / MaterialBanner.
///   D. 🗣️ Majitel (24. 9. 2026, 2. rozhodnutí): *„zatím tam dej jen text
///      „odkaz k vyžádání u autora""* ⇒ bez odkazu (`APP_UPDATE_URL` prázdné)
///      proužek ukáže text **„Odkaz k vyžádání u autora"** a ⛔ ŽÁDNÉ tlačítko
///      Stáhnout (*tlačítko, které nikdy nic nepotvrdí, je horší než chybějící
///      tlačítko*). S odkazem je tlačítko jako dřív.
///
///     cd mobile && flutter test test/nova_verze_oznameni_2026_09_24_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/newer_version_notice.dart';
import 'package:mobile/presentation/widgets/newer_version_tile.dart';

void main() {
  final gate = AppVersionGate.instance;

  setUp(() {
    AppVersionGate.currentVersion = '1.12.0';
    AppVersionGate.currentBuild = '20';
    gate.newerAvailable.value = null;
    gate.updateOffer.value = null;
    gate.updateRequired.value = null;
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  tearDown(() {
    AppVersionGate.currentVersion = '';
    AppVersionGate.currentBuild = '';
    gate.newerAvailable.value = null;
    gate.updateOffer.value = null;
    gate.updateRequired.value = null;
  });

  // ═══════════════════════════════════════════════════════════════════════
  // A) BRÁNA
  // ═══════════════════════════════════════════════════════════════════════
  group('AppVersionGate.updateOffer', () {
    test('je novější a server poslal odkaz ⇒ nabídka, ⛔ žádná blokace', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '1.14.0',
        'update_url': 'https://example.invalid/GlucoBite-1.14.0.apk',
        'message': '',
      });

      expect(
        gate.updateOffer.value,
        equals(const AppUpdateOffer(
          latestVersion: '1.14.0',
          updateUrl: 'https://example.invalid/GlucoBite-1.14.0.apk',
        ),),
      );
      expect(gate.newerAvailable.value, equals('1.14.0'));
      expect(gate.updateRequired.value, isNull); // ⛔⛔ NIKDY
    });

    test('stejná verze ⇒ ticho', () {
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '1.12.0',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateOffer.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('build číslo se nepočítá (1.12.0+20 vs 1.12.0+99) ⇒ ticho', () {
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '1.12.0+99',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateOffer.value, isNull);
    });

    test('chybí odkaz (APP_UPDATE_URL prázdné) ⇒ nabídka BEZ odkazu', () {
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '1.14.0',
        'update_url': '',
      });
      expect(
        gate.updateOffer.value,
        equals(const AppUpdateOffer(latestVersion: '1.14.0', updateUrl: null)),
      );
      expect(gate.updateOffer.value!.hasDownloadUrl, isFalse);
      expect(gate.newerAvailable.value, equals('1.14.0'));
      expect(gate.updateRequired.value, isNull);
    });

    test('odkaz úplně chybí v odpovědi ⇒ nabídka BEZ odkazu', () {
      gate.applyVersionInfo(<String, dynamic>{'latest_version': '1.14.0'});
      expect(gate.updateOffer.value, isNotNull);
      expect(gate.updateOffer.value!.updateUrl, isNull);
    });

    for (final spatny in <Object?>[
      42,
      '   ',
      'not a url',
      'ftp://example.invalid/apk',
      'javascript:alert(1)',
      'file:///sdcard/x.apk',
      'https://',
    ]) {
      test('⛔ rozbitý odkaz $spatny ⇒ nabídka BEZ odkazu, nespadne', () {
        gate.applyVersionInfo(<String, dynamic>{
          'latest_version': '1.14.0',
          'update_url': spatny,
        });
        expect(gate.updateOffer.value, isNotNull);
        expect(gate.updateOffer.value!.updateUrl, isNull);
        expect(gate.updateRequired.value, isNull);
      });
    }

    test('vlastní verzi neznáme ⇒ ⛔ netvrdit nic', () {
      AppVersionGate.currentVersion = '';
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '9.9.9',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateOffer.value, isNull);
    });

    test('opakovaná kontrola nabídku zase sundá, když už není novější', () {
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '1.14.0',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateOffer.value, isNotNull);
      gate.applyVersionInfo(<String, dynamic>{
        'latest_version': '1.12.0',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateOffer.value, isNull);
    });

    test('prázdná odpověď serveru ⇒ ticho, ⛔ žádná blokace', () {
      gate.applyVersionInfo(<String, dynamic>{});
      expect(gate.updateOffer.value, isNull);
      expect(gate.updateRequired.value, isNull);
    });

    test('⛔ REGRESE: blokující větev se nabídkou nezměnila', () {
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '2.0.0',
        'latest_version': '2.0.0',
        'update_url': 'https://example.invalid/apk',
      });
      // Pod minimem se pořád blokuje přesně jako dřív (tohle není naše věc)…
      expect(gate.updateRequired.value, isNotNull);
      // …a nad minimem nikdy:
      gate.updateRequired.value = null;
      gate.applyVersionInfo(<String, dynamic>{
        'min_supported_version': '1.0.0',
        'latest_version': '5.0.0',
        'update_url': 'https://example.invalid/apk',
      });
      expect(gate.updateRequired.value, isNull);
      expect(gate.updateOffer.value, isNotNull);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // B) ODSTUP PO ZAVŘENÍ
  // ═══════════════════════════════════════════════════════════════════════
  group('NewerVersionNoticeSnooze.shouldShow', () {
    final ted = DateTime(2026, 9, 24, 8, 0);

    test('nikdy nezavřeno ⇒ ukázat', () {
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.14.0',
          dismissedVersion: null,
          dismissedAtMs: null,
          now: ted,
        ),
        isTrue,
      );
    });

    test('zavřeno před chvílí ⇒ ⛔ neukázat', () {
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.14.0',
          dismissedVersion: '1.14.0',
          dismissedAtMs:
              ted.subtract(const Duration(minutes: 5)).millisecondsSinceEpoch,
          now: ted,
        ),
        isFalse,
      );
    });

    test('zavřeno před 23 h ⇒ ještě ⛔ ne; před 24 h ⇒ ano', () {
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.14.0',
          dismissedVersion: '1.14.0',
          dismissedAtMs:
              ted.subtract(const Duration(hours: 23)).millisecondsSinceEpoch,
          now: ted,
        ),
        isFalse,
      );
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.14.0',
          dismissedVersion: '1.14.0',
          dismissedAtMs:
              ted.subtract(const Duration(hours: 24)).millisecondsSinceEpoch,
          now: ted,
        ),
        isTrue,
      );
    });

    test('zavřeno u JINÉ verze ⇒ nová verze se ukáže hned', () {
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.15.0',
          dismissedVersion: '1.14.0',
          dismissedAtMs:
              ted.subtract(const Duration(minutes: 1)).millisecondsSinceEpoch,
          now: ted,
        ),
        isTrue,
      );
    });

    test('razítko z budoucnosti (hodiny skočily) ⇒ radši mlčet', () {
      expect(
        NewerVersionNoticeSnooze.shouldShow(
          latestVersion: '1.14.0',
          dismissedVersion: '1.14.0',
          dismissedAtMs: ted.add(const Duration(days: 3)).millisecondsSinceEpoch,
          now: ted,
        ),
        isFalse,
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // C) WIDGET
  // ═══════════════════════════════════════════════════════════════════════
  group('NewerVersionNotice (proužek při spuštění)', () {
    const nabidka = AppUpdateOffer(
      latestVersion: '1.14.0',
      updateUrl: 'https://example.invalid/GlucoBite-1.14.0.apk',
    );
    final obsah = find.text('OBSAH APPKY');
    final prouzek = find.byKey(const Key('newer_version_notice'));

    Widget wrap({
      DateTime Function()? now,
      Future<SharedPreferences> Function()? prefs,
      Future<void> Function(Uri)? openUrl,
    }) =>
        MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: NewerVersionNotice(
            now: now,
            prefs: prefs,
            openUrl: openUrl,
            child: const Scaffold(body: Center(child: Text('OBSAH APPKY'))),
          ),
        );

    testWidgets('bez nabídky = jen obsah, nic navíc', (tester) async {
      gate.updateOffer.value = null;
      await tester.pumpWidget(wrap());
      await tester.pump();

      expect(obsah, findsOneWidget);
      expect(prouzek, findsNothing);
    });

    testWidgets('je novější ⇒ proužek s verzí a Stáhnout; obsah je pořád vidět',
        (tester) async {
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(wrap());
      await tester.pump();
      await tester.pump();

      expect(prouzek, findsOneWidget);
      expect(find.text('Je k dispozici verze 1.14.0'), findsOneWidget);
      expect(find.text('Stáhnout'), findsOneWidget);
      // ⛔⛔ NIKDY NEBLOKUJE: obsah appky je vidět a interaktivní.
      expect(obsah, findsOneWidget);
      expect(find.byType(Dialog), findsNothing);
      expect(find.byType(AlertDialog), findsNothing);
      expect(find.byType(MaterialBanner), findsNothing);
      expect(gate.updateRequired.value, isNull);
    });

    testWidgets('nabídka přijde až po startu (dotaz na server) ⇒ proužek se objeví',
        (tester) async {
      gate.updateOffer.value = null;
      await tester.pumpWidget(wrap());
      await tester.pump();
      expect(prouzek, findsNothing);

      gate.updateOffer.value = nabidka; // odpověď serveru dorazila
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsOneWidget);
      expect(obsah, findsOneWidget);
    });

    testWidgets('zavření ⇒ zmizí, zapamatuje se, a hned se ⛔ nevrátí',
        (tester) async {
      final ted = DateTime(2026, 9, 24, 8, 0);
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(wrap(now: () => ted));
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsOneWidget);

      await tester.tap(find.byKey(const Key('newer_version_notice_dismiss')));
      await tester.pumpAndSettle();
      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);

      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString(NewerVersionNoticeSnooze.keyDismissedVersion),
        equals('1.14.0'),
      );
      expect(
        prefs.getInt(NewerVersionNoticeSnooze.keyDismissedAtMs),
        equals(ted.millisecondsSinceEpoch),
      );

      // „Další spuštění" o hodinu později — táž nabídka ⇒ ticho.
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(
        wrap(now: () => ted.add(const Duration(hours: 1))),
      );
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);

      // Spuštění o den později ⇒ zase se připomene.
      await tester.pumpWidget(const SizedBox.shrink());
      await tester.pumpWidget(
        wrap(now: () => ted.add(const Duration(hours: 25))),
      );
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsOneWidget);
    });

    testWidgets('Stáhnout ⇒ otevře odkaz ze serveru a proužek schová',
        (tester) async {
      final otevreno = <Uri>[];
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(wrap(openUrl: (uri) async => otevreno.add(uri)));
      await tester.pump();
      await tester.pump();

      await tester.tap(find.byKey(const Key('newer_version_notice_download')));
      await tester.pumpAndSettle();

      // ⭐ `updateUrl` je od 24. 9. 2026 nullable (prázdný APP_UPDATE_URL ⇒ null).
      // ⭐ Tahle nabídka odkaz MÁ — ale netvrdíme to `!`, ať test řekne PROČ spadl,
      // ⛔ ne aby padl na tvrzení o null uvnitř Uri.parse.
      expect(nabidka.updateUrl, isNotNull);
      expect(otevreno, equals([Uri.parse(nabidka.updateUrl!)]));
      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);
    });

    testWidgets('otevření odkazu selže ⇒ appka jede dál', (tester) async {
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(
        wrap(openUrl: (uri) async => throw StateError('žádný prohlížeč')),
      );
      await tester.pump();
      await tester.pump();

      await tester.tap(find.byKey(const Key('newer_version_notice_download')));
      await tester.pumpAndSettle();

      expect(obsah, findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('⭐ fail-open: rozbité úložiště ⇒ ticho, obsah beze změny',
        (tester) async {
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(
        wrap(prefs: () async => throw StateError('disk plný')),
      );
      await tester.pump();
      await tester.pump();

      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);
      expect(tester.takeException(), isNull);
    });

    testWidgets('nabídka zmizí (server už novější nehlásí) ⇒ proužek zmizí',
        (tester) async {
      gate.updateOffer.value = nabidka;
      await tester.pumpWidget(wrap());
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsOneWidget);

      gate.updateOffer.value = null;
      await tester.pump();
      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);
    });
  });

  // ═══════════════════════════════════════════════════════════════════════
  // D) BEZ ODKAZU ⇒ TEXT „Odkaz k vyžádání u autora", ⛔ ŽÁDNÉ TLAČÍTKO
  // ═══════════════════════════════════════════════════════════════════════
  group('NewerVersionNotice bez odkazu (APP_UPDATE_URL prázdné)', () {
    const bezOdkazu = AppUpdateOffer(latestVersion: '1.14.0', updateUrl: null);
    const sOdkazem = AppUpdateOffer(
      latestVersion: '1.14.0',
      updateUrl: 'https://example.invalid/GlucoBite-1.14.0.apk',
    );
    final obsah = find.text('OBSAH APPKY');
    final prouzek = find.byKey(const Key('newer_version_notice'));
    final tlacitko = find.byKey(const Key('newer_version_notice_download'));
    final text = find.byKey(const Key('newer_version_notice_ask_author'));

    Widget wrap({Future<void> Function(Uri)? openUrl}) => MaterialApp(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: NewerVersionNotice(
            openUrl: openUrl,
            child: const Scaffold(body: Center(child: Text('OBSAH APPKY'))),
          ),
        );

    testWidgets('bez odkazu ⇒ proužek s verzí + přesný text, ⛔ žádné Stáhnout',
        (tester) async {
      final otevreno = <Uri>[];
      gate.updateOffer.value = bezOdkazu;
      await tester.pumpWidget(wrap(openUrl: (uri) async => otevreno.add(uri)));
      await tester.pump();
      await tester.pump();

      expect(prouzek, findsOneWidget);
      expect(find.text('Je k dispozici verze 1.14.0'), findsOneWidget);
      // ⭐ Přesná formulace majitele.
      expect(text, findsOneWidget);
      expect(find.text('Odkaz k vyžádání u správce serveru') /* VV-B7 27. 10. 2026 */, findsOneWidget);
      // ⛔⛔ Tlačítko do prázdna NESMÍ existovat.
      expect(tlacitko, findsNothing);
      expect(find.text('Stáhnout'), findsNothing);
      expect(find.byIcon(Icons.download), findsNothing);
      expect(otevreno, isEmpty);
      // Obsah je pořád vidět, nic neblokuje.
      expect(obsah, findsOneWidget);
      expect(find.byType(Dialog), findsNothing);
      expect(find.byType(MaterialBanner), findsNothing);
      expect(gate.updateRequired.value, isNull);
    });

    testWidgets('bez odkazu jde proužek zavřít a zapamatuje se', (tester) async {
      gate.updateOffer.value = bezOdkazu;
      await tester.pumpWidget(wrap());
      await tester.pump();
      await tester.pump();
      expect(prouzek, findsOneWidget);

      await tester.tap(find.byKey(const Key('newer_version_notice_dismiss')));
      await tester.pumpAndSettle();
      expect(prouzek, findsNothing);
      expect(obsah, findsOneWidget);

      final prefs = await SharedPreferences.getInstance();
      expect(
        prefs.getString(NewerVersionNoticeSnooze.keyDismissedVersion),
        equals('1.14.0'),
      );
    });

    testWidgets('⛔ REGRESE: s odkazem je tlačítko Stáhnout a ⛔ žádný text',
        (tester) async {
      gate.updateOffer.value = sOdkazem;
      await tester.pumpWidget(wrap());
      await tester.pump();
      await tester.pump();

      expect(prouzek, findsOneWidget);
      expect(tlacitko, findsOneWidget);
      expect(find.text('Stáhnout'), findsOneWidget);
      expect(text, findsNothing);
      expect(find.text('Odkaz k vyžádání u správce serveru') /* VV-B7 27. 10. 2026 */, findsNothing);
    });

    testWidgets('majitel doplní odkaz na serveru ⇒ text se změní na tlačítko',
        (tester) async {
      gate.updateOffer.value = bezOdkazu;
      await tester.pumpWidget(wrap());
      await tester.pump();
      await tester.pump();
      expect(text, findsOneWidget);
      expect(tlacitko, findsNothing);

      gate.updateOffer.value = sOdkazem; // další kontrola už odkaz má
      await tester.pump();
      await tester.pump();
      expect(tlacitko, findsOneWidget);
      expect(text, findsNothing);
      expect(obsah, findsOneWidget);
    });

    test('AppUpdateOffer.hasDownloadUrl', () {
      expect(bezOdkazu.hasDownloadUrl, isFalse);
      expect(sOdkazem.hasDownloadUrl, isTrue);
      expect(bezOdkazu, isNot(equals(sOdkazem)));
    });
  });

  group('řádek v Nastavení', () {
    Widget wrap() => const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(body: NewerVersionTile()),
        );

    testWidgets('s odkazem ze serveru nabídne Stáhnout', (tester) async {
      gate.newerAvailable.value = '1.14.0';
      gate.updateOffer.value = const AppUpdateOffer(
        latestVersion: '1.14.0',
        updateUrl: 'https://example.invalid/apk',
      );
      await tester.pumpWidget(wrap());
      await tester.pump();

      expect(find.byKey(const Key('settings_newer_version_tile')), findsOneWidget);
      expect(
        find.byKey(const Key('settings_newer_version_download')),
        findsOneWidget,
      );
    });

    testWidgets('bez odkazu je řádek přesně jako dřív (bez tlačítka)',
        (tester) async {
      gate.newerAvailable.value = '1.14.0';
      gate.updateOffer.value = null;
      await tester.pumpWidget(wrap());
      await tester.pump();

      expect(find.byKey(const Key('settings_newer_version_tile')), findsOneWidget);
      expect(
        find.byKey(const Key('settings_newer_version_download')),
        findsNothing,
      );
    });

    testWidgets('nabídka BEZ odkazu (APP_UPDATE_URL prázdné) ⇒ ⛔ bez tlačítka',
        (tester) async {
      gate.newerAvailable.value = '1.14.0';
      gate.updateOffer.value =
          const AppUpdateOffer(latestVersion: '1.14.0', updateUrl: null);
      await tester.pumpWidget(wrap());
      await tester.pump();

      expect(find.byKey(const Key('settings_newer_version_tile')), findsOneWidget);
      expect(
        find.byKey(const Key('settings_newer_version_download')),
        findsNothing,
      );
      expect(find.byIcon(Icons.download), findsNothing);
    });
  });
}
