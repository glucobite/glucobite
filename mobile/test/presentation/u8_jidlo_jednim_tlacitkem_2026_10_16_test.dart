/// ════════════════════════════════════════════════════════════════════════
/// 🍽️ U8 (16. 10. 2026) — jídlo jedním tlačítkem pod „+"
///
/// Modelová situace (majitel + tester): „+ → 🤖 Jídlo s AI" → „svíčková,
/// 4 knedlíky" → AI odhadne sacharidy → ⭐ POVINNÁ kontrola „Sacharidy
/// souhlasí → spočítat dávku" → dnešní karta dávky s řádkem „odhad AI,
/// potvrzeno vámi". Nebo „+ → Jídlo bez katalogu" → 45 g → karta dávky.
///
/// Hlídá se:
///  * karta dávky se BEZ potvrzení sacharidů NEOTEVŘE (a nic se nezapíše),
///  * do karty jde PŘESNĚ potvrzené číslo (kontrakt: `carbsGrams` =
///    součet na obrazovce), původ AI jako parametr karty (⛔ ne výpočet),
///  * čas jídla = začátek toku, ne okamžik odpovědi AI,
///  * offline / zpětně > 60 min ⇒ věta proč (DK11), karta se neotevře,
///  * bez ChatGPT ⇒ „Zadat sacharidy ručně",
///  * U8-2 nejdřív katalog ⇒ „Použít" ⇒ Quick Add s tím jídlem, AI se
///    neptá; U8-3 AI dostane názvy z katalogu, shoda se ověří,
///  * R2 katalog předvyplněný ANO (AI), U8-0 výchozí NE,
///  * pod „+" jsou dvě nové dlaždice.
///
/// Dnes (na 1db8bf46) padá: `KontrolaOdhaduAiPage`, `JidloBezKataloguPage`,
/// `JidloSAiPage`, `ZapisRychlehoJidla`, `MealInsightCard.sacharidyOdhadAi`
/// ani klíče `u8…` neexistují (kompilace); `main_scaffold.dart` nemá
/// dlaždice `fab_akce_jidlo_ai` / `fab_akce_jidlo_rucne`.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/services/zapis_rychleho_jidla.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/quick_add/bolus_calculator_cubit.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/jidlo_bez_katalogu_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/jidlo_s_ai_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/karta_davky_rychleho_jidla.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/kontrola_odhadu_ai_page.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

// ───────────────────────────────────────────────────────────── podvrhy ──

class _FakeZapis implements ZapisRychlehoJidla {
  final rucne = <(RychleJidlo, bool)>[];
  final zAi = <(RychleJidlo, PolozkaKatalogu?)>[];
  VysledekZapisuJidla vysledek = const VysledekZapisuJidla(
    mealEventLocalUuid: 'uuid-1',
    katalog: StavUlozeniKatalogu.neukladano,
  );

  @override
  Future<VysledekZapisuJidla> zapsatRucne(
    RychleJidlo jidlo, {
    required bool doKatalogu,
  }) async {
    rucne.add((jidlo, doKatalogu));
    return vysledek;
  }

  @override
  Future<VysledekZapisuJidla> zapsatZAi(
    RychleJidlo jidlo, {
    PolozkaKatalogu? polozkaKatalogu,
  }) async {
    zAi.add((jidlo, polozkaKatalogu));
    return vysledek;
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeSiwc implements SiwcSluzba {
  _FakeSiwc(this.stavHodnota);

  final SiwcStav stavHodnota;

  @override
  Future<SiwcStav> stav() async => stavHodnota;

  @override
  Future<SiwcNastaveniAsistenta?> nastaveniAsistenta() async =>
      const SiwcNastaveniAsistenta(webSearch: 'ano', uvitaniZobrazeno: true);

  @override
  Future<void> ulozitNastaveniAsistenta({
    String? model,
    bool smazatModel = false,
    String? webSearch,
    bool? uvitaniZobrazeno,
  }) async {}

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _FakeAsistent implements AsistentKatalogu {
  _FakeAsistent(this.odpoved);

  AsistentOdpoved odpoved;
  final dotazy = <String>[];
  final nazvy = <List<String>>[];
  int katalogovych = 0;

  @override
  Future<AsistentOdpoved> zeptatSeSNazvyKatalogu(
    String text, {
    required List<String> nazvyKatalogu,
    AsistentFotka? fotka,
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) async {
    dotazy.add(text);
    nazvy.add(nazvyKatalogu);
    return odpoved;
  }

  @override
  Future<AsistentOdpoved> zeptatSe(
    String text, {
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) async {
    katalogovych++;
    return odpoved;
  }

  @override
  Future<int> zbyvaDotazu() async => AsistentKonstanty.maxDotazu;

  @override
  Future<Duration?> casDoDalsihoDotazu() async => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

class _MockBolusApi extends Mock implements BolusCalculatorApiClient {}

// ───────────────────────────────────────────────────────────── pomocné ──

final DateTime _start = DateTime(2026, 10, 16, 12, 0);

Map<String, Object?> _obalka(List<Map<String, Object?>> items) => {
      'format': kFormatKatalogu,
      'version': kVerzeKatalogu,
      'items': items,
    };

AsistentNavrh _navrh(List<Map<String, Object?>> items) => AsistentNavrh(
      dokument: _obalka(items),
      pocetCelkem: items.length,
      pocetPlatnych: items.length,
    );

final _dvePolozky = <Map<String, Object?>>[
  {'name': 'Svíčková omáčka', 'portion': 1, 'unit': 'porce', 'carbs_g': 15},
  {'name': 'Knedlík', 'portion': 4, 'unit': 'ks', 'carbs_g': 48},
];

MealEntity _jidlo(int id, String nazev) => MealEntity(
      id: id,
      serverId: id + 100,
      name: nazev,
      defaultPortionUnit: 'porce',
      defaultPortionValue: 1,
      isFavorite: false,
      carbsGrams: 60,
    );

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

AppLocalizations _cs() => lookupAppLocalizations(const Locale('cs'));

/// ⚠️ NE `pumpAndSettle` (spinnery plánují snímky donekonečna).
Future<void> _pumpPar(WidgetTester tester, [int n = 6]) async {
  for (var i = 0; i < n; i++) {
    await tester.pump(const Duration(milliseconds: 60));
  }
}

Future<void> _klepnout(WidgetTester tester, Key key) async {
  await tester.ensureVisible(find.byKey(key));
  await tester.pump();
  await tester.tap(find.byKey(key));
  await _pumpPar(tester);
}

class _Karty {
  final otevrene = <VstupKartyRychlehoJidla>[];

  Future<void> otevrit(BuildContext c, VstupKartyRychlehoJidla v) async =>
      otevrene.add(v);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  // ─────────────────────────────────────────────── U8-1 kontrola ──
  group('U8-1 kontrola odhadu AI', () {
    Future<(_FakeZapis, _Karty)> pumpKontrola(
      WidgetTester tester, {
      List<Map<String, Object?>>? items,
      bool online = true,
      DateTime? ted,
      ZamerFotky? zamer,
    }) async {
      final zapis = _FakeZapis();
      final karty = _Karty();
      await tester.pumpWidget(
        _wrap(
          KontrolaOdhaduAiPage(
            navrh: _navrh(items ?? _dvePolozky),
            cas: _start,
            zamer: zamer,
            zapis: zapis,
            jeOnline: () => online,
            hodiny: () => ted ?? _start.add(const Duration(minutes: 2)),
            otevritKartu: karty.otevrit,
          ),
        ),
      );
      await _pumpPar(tester);
      return (zapis, karty);
    }

    testWidgets('karta_se_bez_potvrzeni_neotevre_2026_10_16', (tester) async {
      final (zapis, karty) = await pumpKontrola(tester);
      expect(find.text(_cs().u8ReviewTitle), findsOneWidget);
      // Součet je vidět velkým číslem, ale ⛔ nic se nezapsalo ani nespočítalo.
      expect(find.text('63 g'), findsOneWidget);
      expect(karty.otevrene, isEmpty);
      expect(zapis.zAi, isEmpty);

      await _klepnout(tester, const Key('u8_souhlasi'));

      expect(karty.otevrene, hasLength(1));
      expect(zapis.zAi, hasLength(1));
    });

    testWidgets('kontrakt_potvrzene_cislo_jde_do_karty_beze_zmeny_2026_10_16',
        (tester) async {
      final (zapis, karty) = await pumpKontrola(tester);
      // 3 knedlíky místo 4 ⇒ 15 + 36 = 51 g.
      await tester.enterText(
        find.byKey(const Key('u8_polozka_porce_1')),
        '3',
      );
      await _pumpPar(tester);
      expect(find.text('51 g'), findsOneWidget);
      await _klepnout(tester, const Key('u8_souhlasi'));

      final v = karty.otevrene.single;
      expect(v.sacharidyG, 51); // ⭐ PŘESNĚ číslo z obrazovky
      expect(v.sacharidyOdhadAi, isTrue); // R3 jako parametr karty
      expect(v.cas, _start); // ⏰ čas = začátek toku
      expect(v.mealEventLocalUuid, 'uuid-1');
      expect(v.nazev, 'Svíčková omáčka + Knedlík');
      final (jidlo, katalog) = zapis.zAi.single;
      expect(jidlo.sacharidyG, 51);
      expect(jidlo.cas, _start);
      // ⭐ R2: do katalogu předvyplněno ANO — jedna položka za celé jídlo.
      expect(katalog, isNotNull);
      expect(katalog!.sacharidy, 51);
    });

    testWidgets('katalog_odskrtnut_nic_do_katalogu_2026_10_16', (tester) async {
      final (zapis, _) = await pumpKontrola(tester);
      final cb = tester.widget<CheckboxListTile>(
        find.byKey(const Key('u8_kontrola_katalog')),
      );
      expect(cb.value, isTrue); // R2: předvyplněno ANO
      await _klepnout(tester, const Key('u8_kontrola_katalog'));
      await _klepnout(tester, const Key('u8_souhlasi'));
      expect(zapis.zAi.single.$2, isNull);
    });

    testWidgets('nezname_sacharidy_tlacitko_zasedle_s_duvodem_2026_10_16',
        (tester) async {
      final (zapis, karty) = await pumpKontrola(
        tester,
        items: [
          {'name': 'Pivo', 'portion': 500, 'unit': 'ml', 'carbs_g': null},
          {'name': 'Rohlík', 'portion': 1, 'unit': 'ks', 'carbs_g': 26},
        ],
      );
      final b = tester.widget<FilledButton>(
        find.byKey(const Key('u8_souhlasi')),
      );
      expect(b.onPressed, isNull);
      expect(find.text(_cs().u8ErrUnknownItems), findsOneWidget);
      // Odškrtnout pivo ⇒ jde potvrdit 26 g.
      await _klepnout(tester, const Key('u8_polozka_zahrnout_0'));
      expect(find.text('26 g'), findsOneWidget);
      await _klepnout(tester, const Key('u8_souhlasi'));
      expect(karty.otevrene.single.sacharidyG, 26);
      expect(zapis.zAi, hasLength(1));
    });

    testWidgets('porce_nad_mez_zablokuje_potvrzeni_2026_10_16',
        (tester) async {
      final (zapis, karty) = await pumpKontrola(tester);
      await tester.enterText(
        find.byKey(const Key('u8_polozka_porce_1')),
        '3000',
      );
      await _pumpPar(tester);
      final b = tester.widget<FilledButton>(
        find.byKey(const Key('u8_souhlasi')),
      );
      expect(b.onPressed, isNull);
      expect(zapis.zAi, isEmpty);
      expect(karty.otevrene, isEmpty);
    });

    testWidgets('fotka_talire_ukaze_odhad_2026_10_16', (tester) async {
      await pumpKontrola(tester, zamer: ZamerFotky.talir);
      expect(find.byKey(const Key('u8_kontrola_odhad')), findsOneWidget);
      expect(find.text('63 g (odhad)'), findsOneWidget);
    });

    testWidgets('offline_karta_neotevrena_veta_proc_2026_10_16',
        (tester) async {
      final (zapis, karty) = await pumpKontrola(tester, online: false);
      await _klepnout(tester, const Key('u8_souhlasi'));
      expect(zapis.zAi, hasLength(1)); // jídlo se uložilo (offline-first)
      expect(karty.otevrene, isEmpty);
      expect(find.text(_cs().bolusOfferNotOfferedOffline), findsOneWidget);
    });

    testWidgets('zpetne_vic_nez_hodina_karta_neotevrena_2026_10_16',
        (tester) async {
      final (_, karty) = await pumpKontrola(
        tester,
        ted: _start.add(const Duration(minutes: 61)),
      );
      await _klepnout(tester, const Key('u8_souhlasi'));
      expect(karty.otevrene, isEmpty);
      expect(find.text(_cs().bolusOfferNotOfferedTooOld), findsOneWidget);
    });

    testWidgets('neplatna_polozka_zustane_videt_2026_10_16', (tester) async {
      await pumpKontrola(
        tester,
        items: [
          {'name': 'X', 'portion': 1, 'unit': 'ks', 'carbs_g': 10},
          {'name': 'Banán', 'portion': 1, 'unit': 'ks', 'carbs_g': 23},
        ],
      );
      expect(find.byKey(const Key('u8_polozka_neplatna_0')), findsOneWidget);
      expect(find.text(_cs().u8ReviewItemInvalid), findsOneWidget);
      expect(find.text('23 g'), findsOneWidget);
    });
  });

  // ──────────────────────────────────────────── U8-0 bez katalogu ──
  group('U8-0 jídlo bez katalogu', () {
    Future<(_FakeZapis, _Karty)> pumpRucne(WidgetTester tester) async {
      final zapis = _FakeZapis();
      final karty = _Karty();
      await tester.pumpWidget(
        _wrap(
          JidloBezKataloguPage(
            cas: DateTime(2026, 10, 16, 12, 30),
            zapis: zapis,
            jeOnline: () => true,
            hodiny: () => DateTime(2026, 10, 16, 12, 31),
            otevritKartu: karty.otevrit,
          ),
        ),
      );
      await _pumpPar(tester);
      return (zapis, karty);
    }

    testWidgets('bez_sacharidu_nic_se_neulozi_2026_10_16', (tester) async {
      final (zapis, karty) = await pumpRucne(tester);
      await _klepnout(tester, const Key('u8_rucne_ulozit'));
      expect(find.text(_cs().u8ErrCarbsMissing), findsOneWidget);
      expect(zapis.rucne, isEmpty);
      expect(karty.otevrene, isEmpty);

      await tester.enterText(find.byKey(const Key('u8_rucne_sacharidy')), '600');
      await _klepnout(tester, const Key('u8_rucne_ulozit'));
      expect(find.text(_cs().u8ErrCarbsRange), findsOneWidget);
      expect(zapis.rucne, isEmpty);
    });

    testWidgets('sacharidy_45_vychozi_nazev_a_karta_2026_10_16',
        (tester) async {
      final (zapis, karty) = await pumpRucne(tester);
      await tester.enterText(
        find.byKey(const Key('u8_rucne_sacharidy')),
        '45,5',
      );
      await _klepnout(tester, const Key('u8_rucne_ulozit'));
      final (jidlo, doKatalogu) = zapis.rucne.single;
      expect(jidlo.sacharidyG, 45.5);
      expect(jidlo.nazev, 'Jídlo 12:30');
      expect(jidlo.porce, 1);
      expect(jidlo.jednotka, 'porce');
      expect(doKatalogu, isFalse); // ❓ U8-0: výchozí NE
      final v = karty.otevrene.single;
      expect(v.sacharidyG, 45.5);
      expect(v.sacharidyOdhadAi, isFalse);
      expect(v.cas, DateTime(2026, 10, 16, 12, 30));
    });

    testWidgets('porce_nad_mez_serveru_2000_hlaska_2026_10_16',
        (tester) async {
      final (zapis, _) = await pumpRucne(tester);
      await tester.enterText(find.byKey(const Key('u8_rucne_sacharidy')), '30');
      await tester.enterText(find.byKey(const Key('u8_rucne_porce')), '2500');
      await _klepnout(tester, const Key('u8_rucne_ulozit'));
      expect(zapis.rucne, isEmpty); // ⛔ server by záznam odmítl (422)
    });

    testWidgets('neplatny_nazev_hlaska_2026_10_16', (tester) async {
      final (zapis, _) = await pumpRucne(tester);
      await tester.enterText(find.byKey(const Key('u8_rucne_nazev')), 'a<b>');
      await tester.enterText(find.byKey(const Key('u8_rucne_sacharidy')), '30');
      await _klepnout(tester, const Key('u8_rucne_ulozit'));
      expect(find.text(_cs().u8ErrName), findsOneWidget);
      expect(zapis.rucne, isEmpty);
    });
  });

  // ───────────────────────────────────────── U8-1/2/3 tok s AI ──
  group('U8 tok „Jídlo s AI"', () {
    late List<Widget> otevreno;
    Object? vratit;
    // ⏰ hodiny testu: po otevření toku se posunou o 3 h — tok si čas musí
    // zachytit HNED při otevření (⛔ ne líně až po odpovědi AI).
    var ted = _start;

    Future<Object?> otevrit(BuildContext c, WidgetBuilder b) async {
      otevreno.add(b(c));
      return vratit;
    }

    setUp(() {
      otevreno = <Widget>[];
      vratit = null;
      ted = _start;
    });

    Future<_FakeAsistent> pumpAi(
      WidgetTester tester, {
      SiwcStav stav = const SiwcPrihlaseno(asistentPovolen: true),
      List<MealEntity> katalog = const <MealEntity>[],
      AsistentOdpoved? odpoved,
    }) async {
      final asistent = _FakeAsistent(
        odpoved ??
            AsistentOdpoved(model: 'gpt-test', navrh: _navrh(_dvePolozky)),
      );
      await tester.pumpWidget(
        _wrap(
          JidloSAiPage(
            asistent: asistent,
            siwc: _FakeSiwc(stav),
            katalog: () async => katalog,
            poctyZaznamu: () async => const <int, int>{},
            otevrit: otevrit,
            hodiny: () => ted,
          ),
        ),
      );
      await _pumpPar(tester);
      ted = _start.add(const Duration(hours: 3));
      return asistent;
    }

    Future<void> napsatAOdeslat(WidgetTester tester, String text) async {
      await tester.enterText(find.byKey(const Key('u5_asistent_pole')), text);
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester, 10);
    }

    testWidgets('bez_chatgpt_nabidne_rucni_zadani_2026_10_16', (tester) async {
      await pumpAi(tester, stav: const SiwcNeprihlaseno());
      expect(
        find.byKey(const Key('u8_zadat_rucne_bez_prihlaseni')),
        findsOneWidget,
      );
      await _klepnout(tester, const Key('u8_zadat_rucne_bez_prihlaseni'));
      final w = otevreno.single as JidloBezKataloguPage;
      expect(w.cas, _start);
    });

    testWidgets('odpoved_ai_vede_na_kontrolu_s_casem_startu_2026_10_16',
        (tester) async {
      final a = await pumpAi(
        tester,
        katalog: [_jidlo(1, 'Guláš')],
      );
      expect(find.byKey(const Key('u8_zadat_rucne')), findsOneWidget);
      await napsatAOdeslat(tester, 'svíčková, 4 knedlíky');
      expect(a.dotazy, ['svíčková, 4 knedlíky']);
      expect(a.katalogovych, 0);
      // 🔎 U8-3: AI dostala JEN názvy z katalogu.
      expect(a.nazvy.single, ['Guláš']);
      final k = otevreno.single as KontrolaOdhaduAiPage;
      expect(k.cas, _start); // ⏰ ⛔ ne čas odpovědi
    });

    testWidgets('nejdriv_katalog_pouzit_vede_na_quick_add_bez_ai_2026_10_16',
        (tester) async {
      final a = await pumpAi(
        tester,
        katalog: [_jidlo(1, 'Svíčková'), _jidlo(2, 'Guláš')],
      );
      await napsatAOdeslat(tester, 'svíčková s knedlíkem');
      expect(find.byKey(const Key('u8_katalog_nabidka')), findsOneWidget);
      await _klepnout(tester, const Key('u8_katalog_pouzit_0'));
      expect(a.dotazy, isEmpty); // ⛔ AI se neptala
      final q = otevreno.single as QuickAddPage;
      expect(q.predvybraneJidlo?.id, 1);
      expect(q.casJidla, _start);
    });

    testWidgets('nejdriv_katalog_ne_zeptat_se_ai_2026_10_16', (tester) async {
      final a = await pumpAi(tester, katalog: [_jidlo(1, 'Svíčková')]);
      await napsatAOdeslat(tester, 'svíčková');
      await _klepnout(tester, const Key('u8_katalog_zeptat_ai'));
      await _pumpPar(tester, 10);
      expect(a.dotazy, ['svíčková']);
      expect(otevreno.single, isA<KontrolaOdhaduAiPage>());
    });

    testWidgets('shoda_ai_s_katalogem_overena_a_nabidnuta_2026_10_16',
        (tester) async {
      await pumpAi(
        tester,
        katalog: [_jidlo(7, 'Rajská omáčka')],
        odpoved: AsistentOdpoved(
          model: 'gpt-test',
          navrh: _navrh(_dvePolozky),
          shodaKatalogu: 'rajská omáčka',
        ),
      );
      await napsatAOdeslat(tester, 'omáčka z rajčat s knedlíkem');
      expect(find.byKey(const Key('u8_ai_shoda')), findsOneWidget);
      await _klepnout(tester, const Key('u8_ai_shoda_pouzit'));
      final q = otevreno.single as QuickAddPage;
      expect(q.predvybraneJidlo?.id, 7);
    });

    testWidgets('vymyslena_shoda_ai_se_ignoruje_2026_10_16', (tester) async {
      await pumpAi(
        tester,
        katalog: [_jidlo(7, 'Rajská omáčka')],
        odpoved: AsistentOdpoved(
          model: 'gpt-test',
          navrh: _navrh(_dvePolozky),
          shodaKatalogu: 'Svíčková', // v katalogu není ⇒ ⛔ nevěřit
        ),
      );
      await napsatAOdeslat(tester, 'něco úplně jiného');
      expect(find.byKey(const Key('u8_ai_shoda')), findsNothing);
      expect(otevreno.single, isA<KontrolaOdhaduAiPage>());
    });
  });

  // ─────────────────────────────────────────────── R3 karta dávky ──
  group('R3 řádek na kartě dávky', () {
    Future<void> pumpKarta(WidgetTester tester, {required bool ai}) async {
      final db = AppDatabase.forTesting(NativeDatabase.memory());
      addTearDown(db.close);
      final cubit = BolusCalculatorCubit(
        api: _MockBolusApi(),
        glucoseDao: db.glucoseReadingDao,
        insulinDao: db.insulinDoseDao,
      );
      addTearDown(cubit.close);
      await tester.pumpWidget(
        _wrap(
          Scaffold(
            body: BlocProvider<BolusCalculatorCubit>.value(
              value: cubit,
              child: MealInsightCard(
                mealId: 0,
                mealName: 'Svíčková',
                portions: 1,
                onConfirm: (_) {},
                onCancel: () {},
                sacharidyOdhadAi: ai,
              ),
            ),
          ),
        ),
      );
      await tester.pump();
    }

    testWidgets('odhad_ai_ukaze_radek_potvrzeno_vami_2026_10_16',
        (tester) async {
      await pumpKarta(tester, ai: true);
      expect(find.byKey(const Key('bolus_sacharidy_odhad_ai')), findsOneWidget);
      expect(find.text(_cs().u8CarbsAiConfirmed), findsOneWidget);
    });

    testWidgets('jidlo_z_katalogu_radek_nema_u5_2026_10_16', (tester) async {
      await pumpKarta(tester, ai: false);
      expect(find.byKey(const Key('bolus_sacharidy_odhad_ai')), findsNothing);
    });
  });

  // ─────────────────────────────────────────────── „+" dlaždice ──
  test('pod_plus_jsou_dve_nove_dlazdice_a_cesty_2026_10_16', () {
    // U15 / K-U10-1 (19. 10. 2026): definice dlaždic jsou
    // v `fab_akce_definice.dart` (main_scaffold je jen volá).
    final scaffold = File('lib/presentation/widgets/fab_akce_definice.dart')
        .readAsStringSync();
    expect(scaffold, contains("Key('fab_akce_jidlo_ai')"));
    expect(scaffold, contains("Key('fab_akce_jidlo_rucne')"));
    expect(scaffold, contains('jidloAi = kJidloSAiRoute'));
    expect(scaffold, contains('jidloRucne = kJidloBezKataloguRoute'));
    expect(scaffold, contains('onTap: trasa(FabAkceCile.jidloAi)'));
    expect(scaffold, contains('onTap: trasa(FabAkceCile.jidloRucne)'));
    final router =
        File('lib/core/router/app_router.dart').readAsStringSync();
    expect(router, contains('const JidloSAiPage()'));
    expect(router, contains('const JidloBezKataloguPage()'));
  });

  // ─────────────────────────────── ⛔ kalkulačka dostane jen gramy ──
  test('karta_davky_dostava_jedno_cislo_sacharidu_mealid_0_2026_10_16', () {
    // Kontrakt výchozí cesty: `MealInsightCard.show(mealId: 0, carbsGrams:
    // v.sacharidyG, …)` — stejně jako cesta z databáze potravin; původ AI
    // jen jako `sacharidyOdhadAi` (⛔ ne do výpočtu).
    final zdroj = File(
      'lib/presentation/pages/rychle_jidlo/karta_davky_rychleho_jidla.dart',
    ).readAsStringSync();
    expect(zdroj, contains('mealId: 0,'));
    expect(zdroj, contains('carbsGrams: v.sacharidyG,'));
    expect(zdroj, contains('sacharidyOdhadAi: v.sacharidyOdhadAi,'));
    final cubit = File(
      'lib/presentation/pages/quick_add/bolus_calculator_cubit.dart',
    ).readAsStringSync();
    expect(cubit.contains('sacharidyOdhadAi'), isFalse);
    expect(cubit.contains('odhadAi'), isFalse);
  });
}
