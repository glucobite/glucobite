/// ════════════════════════════════════════════════════════════════════════
/// ⭐ UX 2026-10-02 (přání majitele po instalaci APK 1.23.0+31) — tlačítko
/// „Korekce" a rady ke korekci na Přehledu.
///
/// Dnes spadne: rady nemají křížek (`upozorneni_korekce_zavrit`,
/// `SkryteRadyKorekce`), editor Přehledu nemá vypínač rad, „+" nemá
/// Korekci a tlačítko Korekce je přes celou šířku pod kartou IOB (a se
/// skrytou kartou pod CGM).
///
/// ⛔ Jen zobrazení — výpočet dávky, IOB ani alarmy se nemění.
///
///     cd mobile && flutter test test/presentation/ux_korekce_prehled_2026_10_02_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/dashboard_layout_store.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/upozorneni_korekce.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_layout_editor_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart'
    show IobKartaRozlozeni, iobKartaRozlozeni;
import 'package:mobile/presentation/widgets/upozorneni_korekce_box.dart';

class _PametovyBackend implements DashboardLayoutBackend {
  String? layout;
  String? slots;

  @override
  Future<String?> readLayout() async => layout;

  @override
  Future<void> writeLayout(String value) async {
    layout = value;
  }

  @override
  Future<String?> readGarminSlots() async => slots;

  @override
  Future<void> writeGarminSlots(String value) async {
    slots = value;
  }
}

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: child),
    );

final _box = find.byKey(const Key('upozorneni_korekce_box'));
final _krizek = find.byKey(const Key('upozorneni_korekce_zavrit'));

void main() {
  final jidlo = DateTime(2026, 10, 2, 12, 15);
  const n2 = <UpozorneniKorekce>[
    UpozorneniKorekce(UpozorneniKorekceKod.n2),
  ];
  final n2n1 = <UpozorneniKorekce>[
    const UpozorneniKorekce(UpozorneniKorekceKod.n2),
    UpozorneniKorekce(UpozorneniKorekceKod.n1, jidloV: jidlo),
  ];

  setUp(() {
    SkryteRadyKorekce.reset();
    UserSettingsService.upozorneniKorekceZapnuto.value = true;
  });
  tearDown(() => UserSettingsService.upozorneniKorekceZapnuto.value = true);

  group('křížek na radách (Přehled)', () {
    testWidgets('křížek skryje aktuální radu_2026_10_02', (tester) async {
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      expect(_box, findsOneWidget);
      await tester.tap(_krizek);
      await tester.pump();
      expect(_box, findsNothing);

      // Další obnovení dat se stejnou situací ⇒ dál skryto.
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      expect(_box, findsNothing);
    });

    testWidgets('nová rada (jídlo) se ukáže, skrytá ne_2026_10_02',
        (tester) async {
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      await tester.tap(_krizek);
      await tester.pump();
      await tester.pumpWidget(
        _app(UpozorneniKorekceBox(upozorneni: n2n1, zavritelny: true)),
      );
      expect(_box, findsOneWidget);
      expect(find.textContaining('12:15'), findsOneWidget);
      expect(find.textContaining('Glykémie klesá'), findsNothing);
    });

    testWidgets('situace skončí a vrátí se ⇒ rada je zase vidět_2026_10_02',
        (tester) async {
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      await tester.tap(_krizek);
      await tester.pump();
      // Pokles skončil (žádná rada) …
      await tester.pumpWidget(
        _app(
          const UpozorneniKorekceBox(
            upozorneni: <UpozorneniKorekce>[],
            zavritelny: true,
          ),
        ),
      );
      // … a glykémie zase klesá ⇒ nová situace.
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      expect(_box, findsOneWidget);
    });

    testWidgets('u návrhu dávky / Korekce bez křížku a vždy vidět_2026_10_02',
        (tester) async {
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2, zavritelny: true)),
      );
      await tester.tap(_krizek);
      await tester.pump();
      // Stejná rada na stránce Korekce / u návrhu (zavritelny: false).
      await tester.pumpWidget(
        _app(const UpozorneniKorekceBox(upozorneni: n2)),
      );
      expect(_box, findsOneWidget);
      expect(_krizek, findsNothing);
    });
  });

  testWidgets('editor Přehledu: vypínač rad natrvalo_2026_10_02',
      (tester) async {
    tester.view.physicalSize = const Size(1080, 3200);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    final store = DashboardLayoutStore(backend: _PametovyBackend());
    await tester.pumpWidget(
      MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: DashboardLayoutEditorPage(store: store),
      ),
    );
    await tester.pumpAndSettle();
    final vypinac =
        find.byKey(const ValueKey<String>('editor_upozorneni_korekce'));
    await tester.scrollUntilVisible(
      vypinac,
      200,
      scrollable: find.byType(Scrollable).first,
    );
    expect(vypinac, findsOneWidget);
    await tester.tap(vypinac);
    await tester.pump();
    expect(UserSettingsService.upozorneniKorekceZapnuto.value, isFalse);
  });

  group('rozložení karty IOB podle šířky', () {
    test('běžný telefon ⇒ ikona, text, hodnota a Korekce v řádku_2026_10_02',
        () {
      expect(iobKartaRozlozeni(380), IobKartaRozlozeni.sIkonou);
    });
    test('užší ⇒ bez ikony, Korekce dál vedle hodnoty_2026_10_02', () {
      expect(iobKartaRozlozeni(320), IobKartaRozlozeni.bezIkony);
      expect(iobKartaRozlozeni(296), IobKartaRozlozeni.bezIkony);
    });
    test('velmi úzko ⇒ až teď tlačítko pod hodnotu_2026_10_02', () {
      expect(iobKartaRozlozeni(250), IobKartaRozlozeni.tlacitkoPod);
    });
  });

  group('umístění tlačítka Korekce (zdrojový kód)', () {
    final dashboard =
        File('lib/presentation/pages/dashboard/dashboard_page.dart')
            .readAsStringSync();
    final scaffold =
        File('lib/presentation/widgets/main_scaffold.dart').readAsStringSync();

    test('tlačítko je jen v kartě IOB, ne pod CGM_2026_10_02', () {
      expect('KorekceTlacitko('.allMatches(dashboard).length, 1);
      final karta = dashboard.indexOf('class _IobCard');
      final tlacitko = dashboard.indexOf('KorekceTlacitko(');
      final dalsiTrida = dashboard.indexOf('class ', karta + 10);
      expect(
        tlacitko > karta && tlacitko < dalsiTrida,
        isTrue,
        reason: 'KorekceTlacitko patří do _IobCard',
      );
    });

    test('tlačítko je VEDLE hodnoty, pod ní jen v nouzi_2026_10_02', () {
      // Majitel 2. 10.: „chci to vedle sebe" — Přehled má být nízký.
      expect(
        RegExp(r'hodnota,\s*const SizedBox\(width: 8\),\s*tlacitko,')
            .hasMatch(dashboard),
        isTrue,
      );
    });

    test('Korekce je i pod prostředním „+"_2026_10_02', () {
      // U15 / K-U10-1 (19. 10. 2026): definice dlaždic jsou
      // v `fab_akce_definice.dart` (main_scaffold je jen volá).
      final definice =
          File('lib/presentation/widgets/fab_akce_definice.dart')
              .readAsStringSync();
      expect(scaffold, contains('fabAkceDefinice('));
      expect(definice, contains("Key('fab_akce_korekce')"));
      expect(definice, contains("korekce = '/korekce'"));
      expect(definice, contains('onTap: trasa(FabAkceCile.korekce)'));
    });

    test('rady na Přehledu mají křížek_2026_10_02', () {
      expect('zavritelny: true'.allMatches(dashboard).length, 2);
    });
  });
}
