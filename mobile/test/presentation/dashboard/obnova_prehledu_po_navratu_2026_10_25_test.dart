import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart' show PenConfig;
import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/data/remote/pizza_label_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart'
    show CartridgeStatusCard;
import 'package:mobile/presentation/widgets/obnova_prehledu.dart';
import 'package:mobile/presentation/widgets/pizza_davka_dotaz_karta.dart';
import 'package:mobile/presentation/widgets/pripominka_davky_zrusena_radek.dart';

/// 🔄 Bug majitele 25. 10. 2026: hlavní obrazovka se po návratu z pozadí
/// obnovovala jen z části (CGM, graf, IOB). Oura, zásoby, náplň pera,
/// řádek „dnešní připomínka zrušena" a další karty visely se starými daty,
/// dokud se appka úplně nezavřela.
///
/// „Dnes spadne → po opravě projde": `ObnovaPrehledu` dnes neexistuje
/// (import selže) a karty si data načítají jen v `initState`.
///
/// ⛔ Nic tu nepočítá dávku ani nesahá na alarmy — karty jen zobrazují.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  var ted = DateTime(2026, 10, 25, 8, 0);

  setUp(() {
    ted = DateTime(2026, 10, 25, 8, 0);
    ObnovaPrehledu.instance.nastavProTest(hodiny: () => ted);
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
  });

  tearDown(() {
    ObnovaPrehledu.instance.nastavProTest();
  });

  /// Skutečná zpráva na `flutter/lifecycle` (proběhnou i mezistavy).
  /// `handleAppLifecycleStateChanged` je `@protected` — viz
  /// `wizard_v2_dnd_test.dart`.
  Future<void> zivotniCyklus(WidgetTester tester, List<String> stavy) async {
    for (final s in stavy) {
      await tester.binding.defaultBinaryMessenger.handlePlatformMessage(
        'flutter/lifecycle',
        const StringCodec().encodeMessage(s),
        (_) {},
      );
    }
    // ⛔ pumpAndSettle ne (spinnery) — dvě pumpy na dokončení Future.
    await tester.pump();
    await tester.pump();
  }

  /// Uživatel appku „shodí" (domů / přepínač aplikací) a po [pauza] se vrátí.
  Future<void> navratZPozadi(
    WidgetTester tester, {
    Duration pauza = const Duration(minutes: 5),
  }) async {
    ted = ted.add(pauza);
    await zivotniCyklus(tester, const <String>[
      'AppLifecycleState.paused',
      'AppLifecycleState.resumed',
    ]);
  }

  Widget app(Widget child) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      );

  group('ObnovaPrehledu — brzda a životní cyklus (25. 10. 2026)', () {
    test('test_brzda_60_s_od_posledniho_nacteni_2026_10_25', () {
      var t = DateTime(2026, 10, 25, 8, 0);
      final o = ObnovaPrehledu(hodiny: () => t);
      var signaly = 0;
      o.signal.addListener(() => signaly++);

      o.zaznamenejNacteni();
      t = t.add(const Duration(seconds: 10));
      expect(o.obnovPoNavratu(), isFalse, reason: 'brzda 60 s');
      t = t.add(const Duration(seconds: 51));
      expect(o.obnovPoNavratu(), isTrue);
      t = t.add(const Duration(seconds: 5));
      expect(o.obnovPoNavratu(), isFalse, reason: 'brzda i po obnově');
      expect(signaly, 1);
    });

    test('test_hodiny_dozadu_brzdu_rusi_2026_10_25', () {
      var t = DateTime(2026, 10, 25, 8, 0);
      final o = ObnovaPrehledu(hodiny: () => t)..zaznamenejNacteni();
      t = t.subtract(const Duration(hours: 1));
      expect(o.obnovPoNavratu(), isTrue);
    });

    test('test_jen_inactive_resumed_neobnovuje_2026_10_25', () {
      var t = DateTime(2026, 10, 25, 8, 0);
      final o = ObnovaPrehledu(hodiny: () => t);
      var signaly = 0;
      o.signal.addListener(() => signaly++);

      // Systémový dialog (oprávnění, NFC) ⇒ jen inactive → resumed.
      t = t.add(const Duration(minutes: 5));
      o
        ..didChangeAppLifecycleState(AppLifecycleState.inactive)
        ..didChangeAppLifecycleState(AppLifecycleState.resumed);
      expect(signaly, 0, reason: '⛔ žádná síťová smršť po dialogu');

      // Skutečně na pozadí ⇒ obnova.
      o
        ..didChangeAppLifecycleState(AppLifecycleState.inactive)
        ..didChangeAppLifecycleState(AppLifecycleState.hidden)
        ..didChangeAppLifecycleState(AppLifecycleState.paused)
        ..didChangeAppLifecycleState(AppLifecycleState.resumed);
      expect(signaly, 1);
    });

    test('test_detached_resumed_obnovi_2026_10_25', () {
      // Android zruší Activity, engine žije (služba na pozadí) ⇒ strom
      // widgetů zůstane a po otevření přijde detached → resumed.
      final o = ObnovaPrehledu(hodiny: () => DateTime(2026, 10, 25, 9, 0));
      var signaly = 0;
      o.signal.addListener(() => signaly++);
      o
        ..didChangeAppLifecycleState(AppLifecycleState.detached)
        ..didChangeAppLifecycleState(AppLifecycleState.resumed);
      expect(signaly, 1);
    });
  });

  group('Karty Přehledu po návratu z pozadí (25. 10. 2026)', () {
    testWidgets('test_naplne_pera_se_po_navratu_prenactou_2026_10_25',
        (tester) async {
      var zbyva = 200.0;
      var volani = 0;
      await tester.pumpWidget(
        app(
          CartridgeStatusCard(
            loadPens: () async {
              volani++;
              return <PenConfig>[_pero(zbyva)];
            },
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      expect(volani, 1);
      expect(find.text('200 U'), findsOneWidget);

      // Mezitím se zapsala dávka (z pozadí / jiné obrazovky).
      zbyva = 188;
      await navratZPozadi(tester);

      expect(volani, 2, reason: 'karta se po návratu znovu načte');
      expect(find.text('188 U'), findsOneWidget);
      expect(find.text('200 U'), findsNothing);
    });

    testWidgets('test_brzda_rychly_navrat_nenacita_znovu_2026_10_25',
        (tester) async {
      var volani = 0;
      await tester.pumpWidget(
        app(
          CartridgeStatusCard(
            loadPens: () async {
              volani++;
              return <PenConfig>[_pero(200)];
            },
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      await navratZPozadi(tester, pauza: const Duration(seconds: 20));
      expect(volani, 1, reason: 'návrat do 60 s ⇒ ⛔ žádný nový dotaz');

      await navratZPozadi(tester, pauza: const Duration(minutes: 2));
      expect(volani, 2);
    });

    testWidgets('test_dialog_bez_pozadi_nenacita_znovu_2026_10_25',
        (tester) async {
      var volani = 0;
      await tester.pumpWidget(
        app(
          CartridgeStatusCard(
            loadPens: () async {
              volani++;
              return <PenConfig>[_pero(200)];
            },
          ),
        ),
      );
      await tester.pump();
      await tester.pump();

      ted = ted.add(const Duration(minutes: 5));
      await zivotniCyklus(tester, const <String>[
        'AppLifecycleState.inactive',
        'AppLifecycleState.resumed',
      ]);
      expect(volani, 1);
    });

    testWidgets('test_chyba_pri_obnove_nemaze_stara_data_DK11_2026_10_25',
        (tester) async {
      var chyba = false;
      await tester.pumpWidget(
        app(
          CartridgeStatusCard(
            loadPens: () async {
              if (chyba) throw Exception('úložiště nedostupné');
              return <PenConfig>[_pero(150)];
            },
          ),
        ),
      );
      await tester.pump();
      await tester.pump();
      expect(find.text('150 U'), findsOneWidget);

      chyba = true;
      await navratZPozadi(tester);
      expect(
        find.text('150 U'),
        findsOneWidget,
        reason: 'DK11: neúspěšná obnova ⛔ nesmí kartu potichu vymazat',
      );
    });

    testWidgets('test_zruseni_pripominky_z_pozadi_se_po_navratu_ukaze_2026_10_25',
        (tester) async {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(InsulinDoseReminderService.kHour, 22);
      await prefs.setInt(InsulinDoseReminderService.kMinute, 0);
      await prefs.setString(InsulinDoseReminderService.kType, 'long');

      ted = DateTime(2026, 10, 25, 21, 0);
      // Na Přehledu je řádek `const` ⇒ přestavba rodiče ho neobnoví.
      await tester.pumpWidget(
        app(PripominkaDavkyZrusenaRadek(nyni: () => ted)),
      );
      await tester.pump();
      await tester.pump();
      expect(
        find.byKey(const Key('b11_pripominka_zrusena_text')),
        findsNothing,
      );

      // Dávka zapsaná synchronizací na pozadí zrušila dnešní připomínku.
      await prefs.setString(
        InsulinDoseReminderService.kZrusenoDnes,
        ZruseniPripominky(
          den: InsulinDoseReminderService.dayKey(DateTime(2026, 10, 25)),
          casDavky: DateTime(2026, 10, 25, 21, 30),
          jednotky: 10,
          hodina: 22,
          minuta: 0,
          typ: 'long',
        ).doJson(),
      );
      await navratZPozadi(tester, pauza: const Duration(minutes: 45));
      expect(
        find.text(
          '✔ Dávka 10 U zapsána v 21:30 — dnešní připomínka (22:00) zrušena.',
        ),
        findsOneWidget,
      );

      // Přes noc na pozadí ⇒ ráno řádek zmizí (platí jen do konce dne).
      await navratZPozadi(tester, pauza: const Duration(hours: 10));
      expect(
        find.byKey(const Key('b11_pripominka_zrusena_text')),
        findsNothing,
        reason: 'včerejší „připomínka zrušena" nesmí viset do rána',
      );
    });

    testWidgets('test_pizza_dotaz_se_po_navratu_dotahne_2026_10_25',
        (tester) async {
      final client = _FakePizzaClient();
      PizzaDavkaDotazKarta.clientOverride = client;
      addTearDown(() => PizzaDavkaDotazKarta.clientOverride = null);

      await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
      await tester.pump();
      await tester.pump();
      expect(client.dotazu, 1);
      expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsNothing);

      client.polozky = <PizzaDotaz>[
        PizzaDotaz(
          doseId: 901,
          amount: 4.0,
          timestamp: DateTime(2026, 10, 25, 8, 40),
          mealEventId: 12,
          mealName: 'Pizza',
          mealTimestamp: DateTime(2026, 10, 25, 7, 50),
        ),
      ];
      await navratZPozadi(tester);
      expect(client.dotazu, 2);
      expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsOneWidget);
    });

    testWidgets('test_odhlaseni_karet_po_zavreni_obrazovky_2026_10_25',
        (tester) async {
      await tester.pumpWidget(
        app(
          CartridgeStatusCard(
            loadPens: () async => <PenConfig>[_pero(200)],
          ),
        ),
      );
      await tester.pump();
      expect(ObnovaPrehledu.instance.pocetOdberatelu, 1);

      await tester.pumpWidget(app(const SizedBox()));
      expect(
        ObnovaPrehledu.instance.pocetOdberatelu,
        0,
        reason: 'žádný únik posluchače po zavření Přehledu',
      );
    });
  });

  group('Napojení všech karet + hranice (25. 10. 2026)', () {
    String zdroj(String cesta) => File(cesta).readAsStringSync();

    /// Deklarace třídy stavu (od `class X` po první `{`) musí obsahovat mixin.
    void maMixin(String src, String trida) {
      // `class X` může pokračovat mezerou i novým řádkem (dart format zalomí
      // dlouhou hlavičku) ⇒ hledat jméno třídy jako celé slovo.
      final i = src.indexOf(RegExp('class $trida\\b'));
      expect(i, isNonNegative, reason: 'třída $trida nenalezena');
      final hlavicka = src.substring(i, src.indexOf('{', i));
      expect(
        hlavicka,
        contains('ObnovaPrehleduMixin'),
        reason: '$trida se po návratu z pozadí neobnoví',
      );
    }

    test('test_vsechny_samonacitaci_karty_prehledu_maji_obnovu_2026_10_25', () {
      final dash = zdroj('lib/presentation/pages/dashboard/dashboard_page.dart');
      for (final t in <String>[
        '_OuraReadinessBadgeState',
        '_SickDayBannerState',
        '_MorningStrainBadgeState',
        '_IobHiddenWarningSlotState',
        '_CombinedRecentFeedState',
        '_CartridgeStatusCardState',
        '_SupplyStatusCardState',
      ]) {
        maMixin(dash, t);
      }
      maMixin(
        zdroj('lib/presentation/pages/dashboard/sensor_status_card.dart'),
        '_SensorStatusCardState',
      );
      maMixin(
        zdroj('lib/presentation/widgets/pizza_davka_dotaz_karta.dart'),
        '_PizzaDavkaDotazKartaState',
      );
      maMixin(
        zdroj('lib/presentation/widgets/pripominka_davky_zrusena_radek.dart'),
        '_PripominkaDavkyZrusenaRadekState',
      );
      maMixin(
        zdroj('lib/presentation/widgets/pen_unknown_iob_warning.dart'),
        '_PenUnknownIobWarningState',
      );
    });

    test('test_alarmova_cesta_a_vypocet_davky_obnovu_neznaji_2026_10_25', () {
      for (final cesta in <String>[
        'lib/core/services/background_cgm_service.dart',
        'lib/core/services/insulin_dose_reminder_service.dart',
      ]) {
        expect(
          zdroj(cesta),
          isNot(contains('obnova_prehledu')),
          reason: '⛔ $cesta: obnova Přehledu je jen popředí / zobrazení',
        );
      }
    });
  });
}

PenConfig _pero(double zbyva) => PenConfig(
      penId: 'SN-1',
      name: 'Rychlé',
      insulinType: 'rapid',
      trackingEnabled: true,
      cartridgeFullU: 300,
      cartridgeRemainingU: zbyva,
      lowThresholdU: 20,
    );

class _FakePizzaClient extends PizzaLabelApiClient {
  _FakePizzaClient() : super(dio: Dio());

  List<PizzaDotaz> polozky = const <PizzaDotaz>[];
  int dotazu = 0;

  @override
  Future<List<PizzaDotaz>> dotazy({Duration? timeout}) async {
    dotazu++;
    return polozky;
  }

  @override
  Future<String?> label(int serverDoseId) async => null;

  @override
  Future<void> nastav(int serverDoseId, String? label) async {}
}
