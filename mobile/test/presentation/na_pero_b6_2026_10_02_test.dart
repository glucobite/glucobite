/// ════════════════════════════════════════════════════════════════════════
/// ⭐ B6 (medicínský audit 2026-10, M-014) — karta dávky „Na pero"
///
/// Rozhodnutí majitele (NOC-OTAZKY 1. 10. 2026):
///   * A13: zaokrouhlení „na pero" JEN v zobrazení — ⛔ nikdy se jím
///     nepředvyplňuje dávka (`editedDose`), `suggested_dose` se nemění.
///   * B18: krok pera posílá mobil v `/suggest` (`pen_step_u`); výchozí
///     pero = naposledy použité rychlé, jinak první rychlé, jinak 1,0;
///     Echo Plus předvyplněno 0,5 (uživatel může změnit).
///   * Pravidlo 0.8: výpočet „na pero" je JEN na serveru
///     (`backend/services/na_pero.py`); telefon hodnotu jen zobrazí.
///
/// „Dnes spadne → po opravě projde": `NaPeroPole`, `PenConfig.doseStepU`,
/// `krokVychozihoPera`, `MealInsightCard.radekNaPero` ani
/// `InsulinDoseDao.getLastRapidPenSerial` před B6 neexistovaly.
///
///     cd mobile && flutter test test/presentation/na_pero_b6_2026_10_02_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

// 🪤 drift i flutter_test vyvážejí `isNull`/`isNotNull` — schovat driftovou.
import 'package:drift/drift.dart' hide isNull, isNotNull;
import 'package:drift/native.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/pen_config_sync_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

Map<String, dynamic> _radek(
  double celkem,
  double? davka, {
  String stav = 'davka',
  String text = 'Na pero: 6 U',
  String? poznamka,
}) =>
    <String, dynamic>{
      'celkem_u': celkem,
      'krok_u': 1.0,
      'stav': stav,
      'davka_u': davka,
      'dolu': poznamka != null,
      'duvody': <String>[],
      'text': text,
      'poznamka': poznamka,
    };

Map<String, dynamic> _odpoved({
  double suggested = 5.6,
  Map<String, dynamic>? naPero,
  Map<String, dynamic>? iobStrop,
  bool obeZalozky = true,
}) =>
    <String, dynamic>{
      'suggestion_id': 42,
      'suggested_dose': suggested,
      'confidence': 'high',
      'primary_source': 'midi',
      'midi_count': 5,
      'warnings': <String>[],
      'midi_suggestion': <String, dynamic>{'dose': suggested},
      if (obeZalozky)
        'icr_suggestion': <String, dynamic>{'dose': 4.3, 'icr': 10.0},
      'generated_at': '2026-10-02T10:00:00Z',
      'expires_at': '2026-10-02T10:15:00Z',
      if (iobStrop != null) 'iob_strop': iobStrop,
      'na_pero': naPero ??
          <String, dynamic>{
            'krok_u': 1.0,
            'navrh': _radek(suggested, 6),
            'z_historie': _radek(suggested, 6),
            'z_gramu': _radek(4.3, 4, text: 'Na pero: 4 U'),
          },
    };

void main() {
  group('B6 odpověď /suggest — pole na_pero', () {
    test('A13: suggested_dose zůstává přesný, na_pero je vedle', () {
      final s = BolusSuggestionResponse.fromJson(_odpoved());
      expect(s.suggestedDose, 5.6);
      expect(s.naPero, isNotNull);
      expect(s.naPero!.navrh!.davkaU, 6.0);
      expect(s.naPero!.navrh!.text, 'Na pero: 6 U');
      expect(s.naPero!.proZalozku('icr')!.davkaU, 4.0);
      expect(s.naPero!.proZalozku('midi')!.davkaU, 6.0);
    });

    test('starý server bez pole / jiný tvar ⇒ null (řádek se neukáže)', () {
      final bez = Map<String, dynamic>.of(_odpoved())..remove('na_pero');
      expect(BolusSuggestionResponse.fromJson(bez).naPero, isNull);
      final spatne = Map<String, dynamic>.of(_odpoved())..['na_pero'] = 'x';
      expect(BolusSuggestionResponse.fromJson(spatne).naPero, isNull);
      expect(NaPero.fromJson(<String, dynamic>{'text': 'bez čísla'}), isNull);
      expect(NaPero.fromJson(null), isNull);
    });

    test('„méně než krok": číslo na pero chybí, text ano', () {
      final r = NaPero.fromJson(
        _radek(
          0.7,
          null,
          stav: 'mene_nez_krok',
          text: 'Méně než 1 U — pero dá nejméně 1 U. Rozhodni sám (klidně 0).',
        ),
      )!;
      expect(r.davkaU, isNull);
      expect(r.stav, 'mene_nez_krok');
      expect(r.patriK(0.7), isTrue);
    });
  });

  group('B6 karta — kdy se řádek „Na pero" ukáže', () {
    test('patří k zobrazené dávce aktivní záložky', () {
      final s = BolusSuggestionResponse.fromJson(_odpoved());
      expect(MealInsightCard.radekNaPero(s, 'midi', 5.6)!.davkaU, 6.0);
      expect(MealInsightCard.radekNaPero(s, 'icr', 4.3)!.davkaU, 4.0);
    });

    test('A13: po ruční úpravě dávky řádek zmizí (mluvil by o jiném čísle)',
        () {
      final s = BolusSuggestionResponse.fromJson(_odpoved());
      expect(MealInsightCard.radekNaPero(s, 'midi', 6.0), isNull);
      expect(MealInsightCard.radekNaPero(s, 'midi', 5.0), isNull);
    });

    test('přesná nula a „0 U na stropu" ⇒ bez řádku (vysvětlí je číslo)', () {
      final nula = BolusSuggestionResponse.fromJson(
        _odpoved(
          suggested: 0.0,
          naPero: <String, dynamic>{
            'krok_u': 1.0,
            'navrh': _radek(0.0, 0, stav: 'nula', text: 'Na pero: 0 U'),
          },
          obeZalozky: false,
        ),
      );
      expect(MealInsightCard.radekNaPero(nula, 'midi', 0.0), isNull);
      final strop = BolusSuggestionResponse.fromJson(
        _odpoved(iobStrop: <String, dynamic>{'na_strope': true}),
      );
      expect(MealInsightCard.radekNaPero(strop, 'midi', 5.6), isNull);
    });

    test('jediná záložka ⇒ řádek hlavního návrhu', () {
      final s = BolusSuggestionResponse.fromJson(
        _odpoved(
          obeZalozky: false,
          naPero: <String, dynamic>{
            'krok_u': 0.5,
            'navrh': _radek(5.6, 5.5, text: 'Na pero: 5,5 U'),
          },
        ),
      );
      expect(MealInsightCard.radekNaPero(s, 'midi', 5.6)!.text,
          'Na pero: 5,5 U',);
    });

    test('poznámka „zaokrouhleno dolů" se přenese beze změny', () {
      final s = BolusSuggestionResponse.fromJson(
        _odpoved(
          naPero: <String, dynamic>{
            'krok_u': 1.0,
            'navrh': _radek(
              5.6,
              5,
              text: 'Na pero: 5 U',
              poznamka: 'zaokrouhleno dolů — glykémie klesá',
            ),
          },
          obeZalozky: false,
        ),
      );
      final r = MealInsightCard.radekNaPero(s, 'midi', 5.6)!;
      expect(r.dolu, isTrue);
      expect(r.poznamka, 'zaokrouhleno dolů — glykémie klesá');
    });
  });

  group('B18 krok výchozího pera', () {
    const rapid1 = PenConfig(penId: 'R1', name: 'Rychlé 1', insulinType: 'rapid');
    const echo = PenConfig(
      penId: 'E1',
      name: 'Echo',
      insulinType: 'rapid',
      model: PenModel.echoPlus,
    );
    const bazal = PenConfig(
      penId: 'L1',
      name: 'Bazál',
      insulinType: 'long',
      doseStepU: 0.5,
    );

    test('Echo Plus předvyplněno 0,5; jinak 1,0; ruční krok má přednost', () {
      expect(rapid1.krokPeraU, 1.0);
      expect(echo.krokPeraU, 0.5);
      expect(echo.copyWith(doseStepU: 1.0).krokPeraU, 1.0);
      expect(rapid1.copyWith(doseStepU: 0.5).krokPeraU, 0.5);
    });

    test('naposledy použité rychlé pero, jinak první rychlé, jinak 1,0', () {
      expect(krokVychozihoPera(const [rapid1, echo], 'E1'), 0.5);
      expect(krokVychozihoPera(const [rapid1, echo], null), 1.0);
      expect(krokVychozihoPera(const [echo, rapid1], 'neznámé'), 0.5);
      // bazál se nepočítá, ani když byl použitý naposledy
      expect(krokVychozihoPera(const [bazal], 'L1'), 1.0);
      expect(krokVychozihoPera(const [], null), 1.0);
    });

    test('krok přežije uložení i serverovou zálohu', () {
      final p = echo.copyWith(doseStepU: 1.0);
      expect(PenConfig.fromJson(p.toJson()).doseStepU, 1.0);
      expect(PenConfig.fromJson(echo.toJson()).doseStepU, isNull);
      final wire = PenConfigSyncService.toWire(p);
      expect(wire['dose_step_u'], 1.0);
      expect(PenConfigSyncService.fromWire(wire)!.doseStepU, 1.0);
      // nenastavený krok se na server neposílá (záloha se nepřepíše)
      expect(PenConfigSyncService.toWire(echo).containsKey('dose_step_u'),
          isFalse,);
    });
  });

  group('B18 poslední rychlé pero z deníku dávek', () {
    late AppDatabase db;

    setUp(() => db = AppDatabase.forTesting(NativeDatabase.memory()));
    tearDown(() async => db.close());

    Future<void> davka(
      String klic,
      String typ,
      String? serial,
      DateTime ts,
    ) async {
      final now = DateTime.now();
      await db.insulinDoseDao.insertDose(
        InsulinDosesTableCompanion.insert(
          localUuid: 'uuid-$klic',
          userId: 1,
          amount: 4,
          insulinType: typ,
          insulinName: 'NovoRapid',
          timestamp: ts,
          source: serial == null ? 'manual' : 'nfc',
          idempotencyKey: klic,
          penSerial: Value(serial),
          createdAtLocal: now,
          updatedAtLocal: now,
        ),
      );
    }

    test('nejnovější rychlá dávka z pera; bazál a ruční zápis se přeskočí',
        () async {
      expect(await db.insulinDoseDao.getLastRapidPenSerial(), isNull);
      final t = DateTime.utc(2026, 10, 2, 8);
      await davka('a', 'rapid', 'R1', t);
      await davka('b', 'rapid', 'E1', t.add(const Duration(hours: 1)));
      await davka('c', 'long', 'L1', t.add(const Duration(hours: 2)));
      await davka('d', 'rapid', null, t.add(const Duration(hours: 3)));
      expect(await db.insulinDoseDao.getLastRapidPenSerial(), 'E1');
    });
  });
}
