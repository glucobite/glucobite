// RUN9-APP-ID varianta D (majitel 9. 11. 2026): Nastavení › O aplikaci ukáže
// ID aplikace a otisk podpisu.
//
// PROČ: veřejné sestavení má ID odvozené z otisku vlastního klíče
// (app.glucobite.k<12 hex>) a instalace serveru stejný otisk potřebuje do
// assetlinks.json. Člověk ho musí umět z appky opsat / zkopírovat.
//
// Modelové situace:
//   • kanál vrátí ID + otisk ⇒ ID, otisk ve tvaru AA:BB:… (jako keytool),
//     klepnutí zkopíruje obojí;
//   • kanál chybí / selže / vrátí nesmysl ⇒ „nevíme" (DK11), nic se nehádá;
//   • řádek je opravdu na stránce Nastavení (sekce O aplikaci).
//
//     .\scripts\gb.ps1 test   (celá sada)
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/identita_aplikace.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/id_aplikace_tile.dart';

// Vymyšlený otisk (žádný skutečný klíč).
const _otisk =
    '0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef';
const _id = 'app.glucobite.k0123456789ab';

Widget _app(Widget child, {Locale locale = const Locale('cs')}) => MaterialApp(
      locale: locale,
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: ListView(children: [child])),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('IdentitaAplikace', () {
    test('otisk s dvojtečkami jako keytool', () {
      const i = IdentitaAplikace(id: _id, otisk: _otisk);
      expect(i.otiskSDvojteckami, startsWith('01:23:45:67:89:AB:CD:EF:'));
      expect(i.otiskSDvojteckami!.split(':'), hasLength(32));
    });

    test('neplatný / chybějící otisk ⇒ null (nic se nehádá)', () {
      expect(const IdentitaAplikace(otisk: 'abc').otiskSDvojteckami, isNull);
      expect(IdentitaAplikace.nezjisteno.otiskSDvojteckami, isNull);
      expect(
        const IdentitaAplikace(otisk: '${_otisk}00').otiskSDvojteckami,
        isNull,
      );
    });

    test('ID odvozené z otisku = app.glucobite.k + prvních 12 hex', () {
      // Stejná definice jako gb-application-id.gradle.kts a deploy/glucobite.py.
      expect(_id, 'app.glucobite.k${_otisk.substring(0, 12)}');
    });

    test('kanál chybí (testy / jiná platforma) ⇒ nezjištěno, nevyhodí',
        () async {
      final i = await IdentitaAplikaceService.nacti();
      expect(i.id, isNull);
      expect(i.otisk, isNull);
    });

    test('kanál vrátí data ⇒ přečtou se (otisk malými písmeny)', () async {
      final messenger =
          TestDefaultBinaryMessengerBinding.instance.defaultBinaryMessenger;
      messenger.setMockMethodCallHandler(IdentitaAplikaceService.kanal,
          (call) async {
        expect(call.method, 'identita');
        return {'id': _id, 'otisk': _otisk.toUpperCase()};
      });
      addTearDown(
        () => messenger.setMockMethodCallHandler(
          IdentitaAplikaceService.kanal,
          null,
        ),
      );
      final i = await IdentitaAplikaceService.nacti();
      expect(i.id, _id);
      expect(i.otisk, _otisk);
    });
  });

  group('IdAplikaceTile', () {
    testWidgets('ukáže ID a otisk, klepnutí zkopíruje obojí', (tester) async {
      String? schranka;
      tester.binding.defaultBinaryMessenger
          .setMockMethodCallHandler(SystemChannels.platform, (call) async {
        if (call.method == 'Clipboard.setData') {
          schranka = (call.arguments as Map)['text'] as String;
        }
        return null;
      });
      await tester.pumpWidget(
        _app(
          IdAplikaceTile(
            nacitac: () async => const IdentitaAplikace(id: _id, otisk: _otisk),
          ),
        ),
      );
      await tester.pumpAndSettle();
      final text = tester
          .widget<Text>(find.byKey(const Key('settings_id_aplikace_text')))
          .data!;
      expect(text, contains('ID aplikace: $_id'));
      expect(text, contains('Otisk podpisu (SHA-256): 01:23:45:67'));
      expect(text, isNot(contains('nevíme')));
      await tester.tap(find.byKey(const Key('settings_id_aplikace_tile')));
      await tester.pumpAndSettle();
      expect(schranka, contains(_id));
      expect(schranka, contains('01:23:45:67:89:AB:CD:EF'));
      expect(find.text('ID aplikace a otisk zkopírovány'), findsOneWidget);
    });

    testWidgets('nezjištěno ⇒ „nevíme", klepnutí nic nekopíruje',
        (tester) async {
      await tester.pumpWidget(
        _app(
          IdAplikaceTile(
            nacitac: () async => IdentitaAplikace.nezjisteno,
          ),
        ),
      );
      await tester.pumpAndSettle();
      final text = tester
          .widget<Text>(find.byKey(const Key('settings_id_aplikace_text')))
          .data!;
      expect('nevíme'.allMatches(text), hasLength(2));
      final tile = tester.widget<ListTile>(
        find.byKey(const Key('settings_id_aplikace_tile')),
      );
      expect(tile.onTap, isNull);
    });

    testWidgets('načítač selže ⇒ „nevíme" (nespadne)', (tester) async {
      await tester.pumpWidget(
        _app(
          IdAplikaceTile(
            nacitac: () => Future<IdentitaAplikace>.error(StateError('x')),
          ),
        ),
      );
      await tester.pumpAndSettle();
      expect(
        tester
            .widget<Text>(find.byKey(const Key('settings_id_aplikace_text')))
            .data,
        contains('nevíme'),
      );
    });

    testWidgets('angličtina', (tester) async {
      await tester.pumpWidget(
        _app(
          IdAplikaceTile(
            nacitac: () async => const IdentitaAplikace(id: _id, otisk: _otisk),
          ),
          locale: const Locale('en'),
        ),
      );
      await tester.pumpAndSettle();
      expect(find.text('App ID and signing fingerprint'), findsOneWidget);
    });
  });

  test('řádek je v Nastavení v sekci O aplikaci (za verzí)', () {
    final src = File('lib/presentation/pages/settings/settings_page.dart')
        .readAsStringSync();
    final verze = src.indexOf('subtitle: const Text(AppBuildInfo.display)');
    final tile = src.indexOf('const IdAplikaceTile()');
    expect(verze, greaterThan(0));
    expect(tile, greaterThan(verze));
    expect(
      src.indexOf('_SectionHeader(title: l10n.aboutSection)'),
      lessThan(verze),
    );
  });

  test('nativní kanál je registrovaný v obou MainActivity (soukromé i veřejné)',
      () {
    for (final p in [
      'android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt',
      '../public-root/core-nahrady/mobile/android/app/src/main/kotlin/com/glucobite/mobile/MainActivity.kt',
    ]) {
      final f = File(p);
      if (!f.existsSync()) continue; // veřejný export náhradu nemá vedle sebe
      expect(
        f.readAsStringSync(),
        contains('flutterEngine.plugins.add(IdentitaAplikacePlugin())'),
        reason: p,
      );
    }
    final plugin = File(
      'android/app/src/main/kotlin/com/glucobite/mobile/IdentitaAplikacePlugin.kt',
    ).readAsStringSync();
    expect(plugin, contains('"com.glucobite/identita_aplikace"'));
    expect(plugin, contains('GET_SIGNING_CERTIFICATES'));
  });
}
