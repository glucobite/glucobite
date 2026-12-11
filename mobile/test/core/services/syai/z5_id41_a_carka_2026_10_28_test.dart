// 🔌 Zkušebna Z5 (emulátor, APK 1.38.0+52, 28. 10. 2026):
//   1. Falešná notifikace id 41 „Syai neposílá hodnoty“ — když se Syai po
//      mlčení ozvalo, první cyklus pozadí rozhodl o id 41 ještě PŘED
//      přečtením nové hodnoty (podle příznaku `cgm_no_live_source_at`
//      z minula) a notifikace pak visela i po návratu dat.
//   2. Desetinná čárka chyběla na kartách dávky a v notifikaci predikce hypo.
//
// „Dnes spadne → po opravě projde":
//   * kontrola id 41 stála v `_bgSyncCGM` NAD krokem Syai / ZK-7,
//   * `id41Krok` / zrušení id 41 neexistovalo,
//   * „Aktuálně: 10.0 mmol/L", „Korekce (10.0 → korekční cíl 7.0)".
// ⛔ Text, kanál ani id notifikace se nemění; alarmy id 2/3 beze změny.
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/hypo_prediction_alert.dart';
import 'package:mobile/core/services/syai/syai_klice.dart';
import 'package:mobile/core/services/syai/syai_krok_pozadi.dart';
import 'package:mobile/core/utils/mmol_text.dart';
import 'package:mobile/presentation/widgets/meal_insight_card.dart';

final String _bg =
    File('lib/core/services/background_cgm_service.dart').readAsStringSync();

String _telo(String nazev) {
  final i = _bg.indexOf('static Future<void> $nazev(');
  expect(i, greaterThanOrEqualTo(0), reason: '$nazev nenalezena');
  final konec = _bg.indexOf('\n  static ', i + 10);
  return _bg.substring(i, konec < 0 ? _bg.length : konec);
}

/// Totéž, co dělá blok ZK-7 v `_bgSyncCGM` (bez Libre, Dexcom prokazatelně
/// ne): zapíše / smaže příznak „žádný živý zdroj" podle kroku Syai.
Future<void> _zk7(SharedPreferences p, SyaiKrokPozadi krok, DateTime ted) async {
  final zadny = zadnyZivyZdrojZPozadi(
    syaiZapnuto: true,
    syaiZive: syaiZiveVKroku(prefs: p, krok: krok, ted: ted),
    libreZive: false,
    dexcomZrcadlo: false,
  );
  if (zadny == true) {
    if (p.getInt(PrefKeys.cgmNoLiveSourceAt) == null) {
      await p.setInt(PrefKeys.cgmNoLiveSourceAt, ted.millisecondsSinceEpoch);
    }
  } else if (zadny == false) {
    await p.remove(PrefKeys.cgmNoLiveSourceAt);
  }
}

/// Rozhodnutí o id 41 z prefs (stejné vstupy jako `_checkCgmSourceDisconnected`).
/// R-1 (29. 10. 2026): + hystereze (čas příznaku, „živé od").
Id41Krok _rozhodni(SharedPreferences p, DateTime ted, {int? ziveOdMs}) =>
    BackgroundCgmService.id41Krok(
      jinyPriznak: p.getInt(PrefKeys.secureStorageResetAt) != null ||
          p.getInt(PrefKeys.dexcomLoginFailedAt) != null ||
          p.getInt(PrefKeys.bgBackendTokenUnavailableAt) != null,
      bezZivehoZdrojeOdMs: p.getInt(PrefKeys.cgmNoLiveSourceAt),
      oznamenoAtMs: p.getInt(PrefKeys.cgmSourceDisconnectedNotifiedAt),
      ziveOdMs: ziveOdMs,
      nowMs: ted.millisecondsSinceEpoch,
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('Z5-1: id 41 až po kroku Syai, po návratu dat zrušit', () {
    test('kontrola_id41_az_za_krokem_syai_pred_navraty_2026_10_28', () {
      final i = _bg.indexOf('static Future<void> _bgSyncCGM(');
      final t = _bg.substring(i);
      final krok = t.indexOf('nactiKrokSyai(prefs: prefs, ted: DateTime.now())');
      final zk7 = t.indexOf('zadnyZivyZdrojZPozadi(');
      final kontrola = t.indexOf('await _checkCgmSourceDisconnected(prefs);');
      final r1 = t.indexOf('if (!smi || !maLokalniZdroj) return;');
      expect(krok, greaterThan(0));
      expect(zk7, greaterThan(krok));
      // Dnes: kontrola stála NAD krokem Syai ⇒ příznak z minula.
      expect(kontrola, greaterThan(zk7), reason: 'id 41 až po kroku Syai');
      expect(r1, greaterThan(kontrola), reason: 'tichá noc = předčasný návrat');
      // Jen jedno volání (žádná druhá kontrola nahoře).
      expect(
        'await _checkCgmSourceDisconnected(prefs);'.allMatches(_bg).length,
        1,
      );
    });

    test('cyklus_mlceni_pak_nova_hodnota_bez_nove_id41_a_zruseni_2026_10_28',
        () async {
      final t0 = DateTime(2026, 10, 27, 23, 30);
      SharedPreferences.setMockInitialValues(<String, Object>{
        SyaiKlice.prefZapnuto: true,
        SyaiKlice.prefZapnutoOd:
            t0.subtract(const Duration(days: 1)).millisecondsSinceEpoch,
        SyaiKlice.prefPosledniHodnotaTs:
            t0.subtract(const Duration(hours: 1)).millisecondsSinceEpoch,
      });
      final p = await SharedPreferences.getInstance();

      // Cyklus 1: Syai mlčí ⇒ příznak ⇒ id 41 se zobrazí (správně).
      // R-1 (29. 10. 2026): až příznak trvá ≥ 10 min.
      await _zk7(p, const SyaiKrokPozadi(zapnuto: true), t0);
      expect(p.getInt(PrefKeys.cgmNoLiveSourceAt), isNotNull);
      expect(_rozhodni(p, t0), Id41Krok.nic);
      final t0b = t0.add(const Duration(minutes: 10));
      await _zk7(p, const SyaiKrokPozadi(zapnuto: true), t0b);
      expect(_rozhodni(p, t0b), Id41Krok.zobrazit);
      await p.setInt(
        PrefKeys.cgmSourceDisconnectedNotifiedAt,
        t0b.millisecondsSinceEpoch,
      );

      // Cyklus 2 (Z5: hodnota 23:56:41, cyklus 23:57): krok Syai přečte
      // novou hodnotu ⇒ příznak pryč ⇒ ⛔ žádná nová id 41, stará se zruší.
      final t1 = DateTime(2026, 10, 27, 23, 57, 38);
      await _zk7(
        p,
        SyaiKrokPozadi(
          zapnuto: true,
          nejnovejsiMereniMs: DateTime(2026, 10, 27, 23, 56, 41)
              .millisecondsSinceEpoch,
        ),
        t1,
      );
      expect(p.getInt(PrefKeys.cgmNoLiveSourceAt), isNull);
      // R-1 (29. 10. 2026): zrušit až po 10 min souvislé živosti.
      final ziveOd = t1.millisecondsSinceEpoch;
      expect(_rozhodni(p, t1, ziveOdMs: ziveOd), Id41Krok.nic);
      expect(
        _rozhodni(p, t1.add(const Duration(minutes: 10)), ziveOdMs: ziveOd),
        Id41Krok.zrusit,
      );
    });

    test('id41krok_pravdivostni_tabulka_2026_10_28', () {
      const h = 60 * 60 * 1000;
      // R-1 (29. 10. 2026): nová signatura (hystereze); smysl tabulky stejný.
      Id41Krok k({
        bool jiny = false,
        int? bezZivehoOd,
        int? oznameno,
        int? ziveOd,
      }) =>
          BackgroundCgmService.id41Krok(
            jinyPriznak: jiny,
            bezZivehoZdrojeOdMs: bezZivehoOd,
            oznamenoAtMs: oznameno,
            ziveOdMs: ziveOd,
            nowMs: 100 * h,
          );
      expect(k(), Id41Krok.nic);
      // Zrušit až po 10 min živosti (R-1).
      expect(k(oznameno: 99 * h, ziveOd: 99 * h), Id41Krok.zrusit);
      // 12h cooldown beze změny.
      expect(k(jiny: true, oznameno: 90 * h), Id41Krok.nic);
      expect(k(jiny: true, oznameno: 80 * h), Id41Krok.zobrazit);
      expect(k(jiny: true), Id41Krok.zobrazit);
      expect(k(bezZivehoOd: 99 * h), Id41Krok.zobrazit);
    });

    test('zruseni_jen_id41_text_kanal_beze_zmeny_2026_10_28', () {
      final t = _telo('_checkCgmSourceDisconnected');
      expect(t, contains('await _notifications.cancel(41);'));
      expect(t, isNot(contains('cancel(2)')));
      expect(t, isNot(contains('cancel(3)')));
      expect(_bg, contains('id: 41,\n      channelId: _signalLostChannelId,'));
    });
  });

  group('Z5-2: desetinná čárka (jen zobrazení)', () {
    test('notifikace_predikce_hypo_carkou_2026_10_28', () {
      final a = HypoPredictionAlert.build(
        current: 10,
        ratePerMin: -0.33,
        iob: 2,
        hypoThreshold: 3.9,
        carbsAdviceMaxMmol: 6.5,
      );
      expect(a, isNotNull);
      expect(a!.body, contains('Aktuálně: 10,0 mmol/L'));
      expect(a.body, contains('IOB: 2,0 U'));
      expect(a.body, isNot(contains('10.0')));
    });

    test('karta_davky_carkou_v_cs_tecka_v_en_2026_10_28', () {
      expect(
        korekceRadekText(10.0, 7.0, jazyk: 'cs'),
        'Korekce (10,0 → korekční cíl 7,0)',
      );
      expect(korekceRadekText(10.0, 7.0), 'Korekce (10.0 → korekční cíl 7.0)');
      expect(
        MealInsightCard.textHodnotyRadkuRozpisu(-0.8, jazyk: 'cs'),
        '-0,8',
      );
      expect(MealInsightCard.textHodnotyRadkuRozpisu(-0.0, jazyk: 'cs'), '0,0');
      expect(MealInsightCard.textHodnotyRadkuRozpisu(1.7, jazyk: 'cs'), '+1,7');
      expect(
        MealInsightCard.textZaporneHistorie(-1.0, jazyk: 'cs'),
        contains('-1,0 U'),
      );
    });

    test('rozpad_korekce_carkou_jen_v_textu_2026_10_28', () {
      expect(
        desetinnaCarkaVTextu('korekce 2.2 − aktivní 1.5 = 0.7 U', 'cs'),
        'korekce 2,2 − aktivní 1,5 = 0,7 U',
      );
      expect(
        desetinnaCarkaVTextu('korekce 2.2 − aktivní 1.5 = 0.7 U', 'en'),
        'korekce 2.2 − aktivní 1.5 = 0.7 U',
      );
      // Tečka za větou se nemění.
      expect(desetinnaCarkaVTextu('strop 30 U. Konec.', 'cs'), 'strop 30 U. Konec.');
    });
  });
}
