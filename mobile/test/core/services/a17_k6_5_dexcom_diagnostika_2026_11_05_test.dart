// ════════════════════════════════════════════════════════════════════════
// 🔎 RUN8 A17 / K6-5 (KONTROLA-RUN6-PRED-NASAZENIM, M6-2/-3/-4) — jen
// DIAGNOSTIKA Dexcomu přímo z telefonu. ⛔ Prahy, texty alarmů, výběr
// alarmové řady ani pořadí cesty se NEMĚNÍ (hlídá to i tenhle test).
//
//   1. Dexcom jako 2. SENZOR (Libre přes LLU zdravá): jeho selhání ⛔ nesmí
//      přepsat diagnostiku zdravé Libre cesty (poslední chyba cyklu,
//      počítadlo selhání, „push OK“ bez zhasnutí chyby).
//   2. Plán cesty jako ČISTÁ funkce (`planCestyCgm`) + kontrola, že smyčka
//      volá kroky v tomtéž pořadí.
//   3. HTTP 429 (příliš mnoho dotazů) ⛔ není „Dexcom není přihlášen“
//      (banner + notifikace id 41) — jen odklad a vlastní kód.
//
// „Dnes spadne“: `planCestyCgm`, `KrokCestyCgm`, `kodPrilisCasto`,
// `zapsatSelhaniDexcomuDoDiagnostiky` neexistují; 429 ⇒ `kodZamek`.
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/dexcom_pozadi.dart';
import 'package:mobile/presentation/pages/settings/settings_page.dart'
    show bgMonitorErrorLabel;

String _src() =>
    File('lib/core/services/background_cgm_service.dart').readAsStringSync();

void main() {
  group('3 — 429 ⛔ „není přihlášen“', () {
    test('a17_429_ma_vlastni_kod_a_neni_odmitnuti_2026_11_05', () {
      expect(DexcomPozadiKlient.klasifikujOdmitnuti(429, ''),
          DexcomPozadiKlient.kodPrilisCasto,);
      const v = DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodPrilisCasto);
      expect(v.odmitnuto, isFalse);
      // Zámek účtu a špatné heslo zůstávají odmítnutím (beze změny).
      expect(
        const DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodZamek).odmitnuto,
        isTrue,
      );
    });

    test('a17_429_spusti_odklad_jako_drive_2026_11_05', () {
      expect(DexcomPozadiKlient.spustitOdklad(DexcomPozadiKlient.kodPrilisCasto),
          isTrue,);
      expect(DexcomPozadiKlient.spustitOdklad(DexcomPozadiKlient.kodZamek),
          isTrue,);
      expect(DexcomPozadiKlient.spustitOdklad(DexcomPozadiKlient.kodOdmitnuto),
          isTrue,);
      expect(DexcomPozadiKlient.spustitOdklad(DexcomPozadiKlient.kodSit),
          isFalse, reason: 'Z-5: síť odklad ⛔',);
      expect(DexcomPozadiKlient.spustitOdklad(null), isFalse);
    });

    test('a17_429_nerozsviti_dexcom_neni_prihlasen_2026_11_05', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      final prefs = await SharedPreferences.getInstance();
      await BackgroundCgmService.zapisStavDexcomuPrimo(
        prefs,
        const DexcomPozadiVysledek.chyba(DexcomPozadiKlient.kodPrilisCasto),
        ted: DateTime(2026, 11, 5, 3),
      );
      expect(prefs.getInt(PrefKeys.dexcomLoginFailedAt), isNull);
    });

    test('a17_429_ma_lidsky_popis_2026_11_05', () {
      final t = bgMonitorErrorLabel(DexcomPozadiKlient.kodPrilisCasto);
      expect(t, isNot(DexcomPozadiKlient.kodPrilisCasto));
      expect(t.toLowerCase(), contains('dexcom'));
      expect(t.toLowerCase(), isNot(contains('heslo')));
    });
  });

  group('1 — Dexcom jako 2. senzor', () {
    test('a17_selhani_druheho_senzoru_neprepise_diagnostiku_2026_11_05', () {
      expect(
        BackgroundCgmService.zapsatSelhaniDexcomuDoDiagnostiky(
          druhySenzor: true,
        ),
        isFalse,
      );
      expect(
        BackgroundCgmService.zapsatSelhaniDexcomuDoDiagnostiky(
          druhySenzor: false,
        ),
        isTrue,
        reason: 'Dexcom jako HLAVNÍ cesta: chyba dál viditelná (DK11)',
      );
    });

    test('a17_smycka_vola_druhy_senzor_s_priznakem_2026_11_05', () {
      final s = _src();
      expect(s.contains('nactiDexcomPrimo(alarmExtra, druhySenzor: true)'),
          isTrue,);
      expect(s.contains('zapsatSelhaniDexcomuDoDiagnostiky('), isTrue);
    });
  });

  group('2 — plán cesty (čistá funkce)', () {
    test('a17_plan_bez_libre_v_telefonu_2026_11_05', () {
      expect(
        BackgroundCgmService.planCestyCgm(
          maLlu: false,
          maDexcomPrimo: true,
          maServer: true,
        ),
        <KrokCestyCgm>[KrokCestyCgm.dexcomPrimo, KrokCestyCgm.server],
      );
      expect(
        BackgroundCgmService.planCestyCgm(
          maLlu: false,
          maDexcomPrimo: false,
          maServer: true,
        ),
        <KrokCestyCgm>[KrokCestyCgm.server],
      );
      expect(
        BackgroundCgmService.planCestyCgm(
          maLlu: false,
          maDexcomPrimo: true,
          maServer: false,
        ),
        <KrokCestyCgm>[KrokCestyCgm.dexcomPrimo],
      );
    });

    test('a17_plan_s_libre_v_telefonu_2026_11_05', () {
      expect(
        BackgroundCgmService.planCestyCgm(
          maLlu: true,
          maDexcomPrimo: true,
          maServer: true,
        ),
        <KrokCestyCgm>[
          KrokCestyCgm.llu,
          KrokCestyCgm.server,
          KrokCestyCgm.dexcomPrimo,
        ],
      );
      expect(
        BackgroundCgmService.planCestyCgm(
          maLlu: true,
          maDexcomPrimo: false,
          maServer: false,
        ),
        <KrokCestyCgm>[KrokCestyCgm.llu],
      );
    });

    test('a17_smycka_dodrzuje_poradi_planu_2026_11_05', () {
      final s = _src();
      // Bez Libre: Dexcom přímo PŘED serverem.
      final bezLlu = s.indexOf('if (!hasLlu) {');
      expect(bezLlu, greaterThan(0));
      final dex1 = s.indexOf('nactiDexcomPrimo(readings)', bezLlu);
      final srv1 = s.indexOf('await pullFromServer()', bezLlu);
      expect(dex1, greaterThan(bezLlu));
      expect(srv1, greaterThan(dex1));
      // S Libre: LLU ⇒ server (záloha) ⇒ Dexcom přímo.
      final llu = s.indexOf('await guardLluFetch(');
      final srv2 = s.indexOf('fallbackToServer(lluFailure)', llu);
      final dex2 = s.indexOf('nactiDexcomPrimo(readings)', srv2);
      expect(llu, greaterThan(0));
      expect(srv2, greaterThan(llu));
      expect(dex2, greaterThan(srv2));
    });
  });
}
