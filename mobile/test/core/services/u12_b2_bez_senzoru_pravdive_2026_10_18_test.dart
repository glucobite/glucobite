// ════════════════════════════════════════════════════════════════════════
// U12 / B2 (zkušebna U11, 18. 10. 2026): pruh a notifikace „Není přihlášený
// žádný senzor — nefungují hodnoty v reálném čase ani alarmy".
//
// DNES (před U12): text se ukázal VŽDY, když v telefonu nebyl přihlášený
// Libre ani Dexcom — i když hodnoty chodily ze serveru a alarmy z nich
// chodily taky (zkušebna B1: „Nízká glykémie 4.0" ve 21:33). Tvrzení
// „alarmy nefungují" bylo nepravdivé (DK11).
//
// PO U12: „nefungují … ani alarmy" jen tehdy, když za posledních 30 min
// nepřišla žádná hodnota CGM. Jinak pravdivý (a žlutý) text „hodnoty chodí
// jen ze serveru se zpožděním a alarmy se počítají z nich".
// ⛔ Alarmová logika (prahy, ztráta signálu, kanály) se nemění.
//
// DNES SPADNE: `cgm_bez_senzoru.dart` neexistuje a `cgmDisconnectNotice`
// parametr `posledniMereniMs` nezná (kompilace); pruh skládá text natvrdo.
//
//     cd mobile && flutter test test/core/services/u12_b2_bez_senzoru_pravdive_2026_10_18_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_bez_senzoru.dart';

void main() {
  final ted = DateTime(2026, 10, 17, 21, 40);
  int pred(Duration d) => ted.subtract(d).millisecondsSinceEpoch;

  group('U12 B2 — kdy chodí hodnoty CGM (18. 10. 2026)', () {
    test('test_hodnota_pred_5_min_znamena_ze_data_chodi_2026_10_18', () {
      expect(
        maNedavnaCgmData(
          posledniMereniMs: pred(const Duration(minutes: 5)),
          ted: ted,
        ),
        isTrue,
      );
      // WorkManager à 15 min + rezerva ⇒ 29 min pořád „chodí".
      expect(
        maNedavnaCgmData(
          posledniMereniMs: pred(const Duration(minutes: 29)),
          ted: ted,
        ),
        isTrue,
      );
    });

    test('test_bez_hodnot_nebo_stare_hodnoty_data_nechodi_2026_10_18', () {
      expect(maNedavnaCgmData(posledniMereniMs: null, ted: ted), isFalse);
      expect(maNedavnaCgmData(posledniMereniMs: 0, ted: ted), isFalse);
      expect(
        maNedavnaCgmData(
          posledniMereniMs: pred(const Duration(minutes: 31)),
          ted: ted,
        ),
        isFalse,
      );
      // Měření hodinu „z budoucnosti" = nesmysl ⇒ nevěřit (poplašný text).
      expect(
        maNedavnaCgmData(
          posledniMereniMs: ted.add(const Duration(hours: 1)).millisecondsSinceEpoch,
          ted: ted,
        ),
        isFalse,
      );
    });

    test('test_novejsi_ze_dvou_mereni_2026_10_18', () {
      expect(novejsiMereniMs(null, null), isNull);
      expect(novejsiMereniMs(5, null), 5);
      expect(novejsiMereniMs(null, 7), 7);
      expect(novejsiMereniMs(5, 7), 7);
      expect(novejsiMereniMs(0, -1), isNull);
    });
  });

  group('U12 B2 — pruh na Přehledu (18. 10. 2026)', () {
    test('test_pruh_s_hodnotami_ze_serveru_netvrdi_ze_alarmy_nefunguji_2026_10_18',
        () {
      final t = textPruhuBezSenzoru(zdroje: 'Libre ani Dexcom', nedavnaData: true);
      expect(t, isNot(contains('nefungují')));
      expect(t, contains('jen ze serveru'));
      expect(t, contains('alarmy se počítají z nich'));
      expect(t, contains('Menu → Senzor'));
      expect(jePruhBezSenzoruInformativni(t), isTrue);
    });

    test('test_pruh_bez_hodnot_dal_varuje_ze_nefunguji_ani_alarmy_2026_10_18',
        () {
      final t =
          textPruhuBezSenzoru(zdroje: 'Libre ani Dexcom', nedavnaData: false);
      // Původní text beze změny (bezpečný směr).
      expect(
        t,
        'Není přihlášený žádný senzor (Libre ani Dexcom) — nefungují '
        'hodnoty v reálném čase ani alarmy. Přihlaste se: '
        'Menu → Senzor',
      );
      expect(jePruhBezSenzoruInformativni(t), isFalse);
    });

    test('test_pruh_v_blocu_neni_natvrdo_2026_10_18', () {
      final src = File('lib/presentation/pages/dashboard/dashboard_bloc.dart')
          .readAsStringSync();
      expect(src, contains('textPruhuBezSenzoru('));
      expect(src, contains('maNedavnaCgmData('));
      expect(src, contains('BackgroundCgmService.prefLastReadingTsKey'));
      // ⛔ Starý natvrdo zapsaný poplašný text v blocu už není.
      expect(src, isNot(contains("— nefungují '\n")));
    });
  });

  group('U12 B2 — notifikace id 41 (18. 10. 2026)', () {
    test('test_notifikace_s_hodnotami_ze_serveru_netvrdi_ze_alarmy_nefunguji_2026_10_18',
        () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: null,
        tokenFaultCode: null,
        posledniMereniMs: pred(const Duration(minutes: 4)),
        ted: ted,
      );
      expect(n.title, 'Senzor není připojený k této aplikaci');
      expect(n.body, isNot(contains('nefungují')));
      expect(n.body, contains('jen ze serveru'));
    });

    test('test_notifikace_bez_hodnot_dal_varuje_2026_10_18', () {
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: null,
        tokenFaultCode: null,
        posledniMereniMs: pred(const Duration(hours: 3)),
        ted: ted,
      );
      // 🔌 Vlna Syai (fáze 2, 27. 10. 2026): zdroje z registru — třetí Syai.
      expect(
        n.body,
        'Není přihlášený žádný senzor (Libre, Dexcom ani Syai) — nefungují '
        'hodnoty v reálném čase ani alarmy. '
        'Přihlaste se: Menu → Senzor.',
      );
    });

    test('test_token_ma_dal_prednost_i_s_hodnotami_2026_10_18', () {
      // ⛔ Bez backend tokenu se nestahuje NIC ⇒ „alarmy se nevyhodnocují"
      // platí dál, i když dřív nějaká hodnota přišla.
      final n = BackgroundCgmService.cgmDisconnectNotice(
        resetAt: null,
        loginFailedAt: null,
        tokenUnavailableAt: 1,
        tokenFaultCode: 'no_backend_token',
        posledniMereniMs: pred(const Duration(minutes: 1)),
        ted: ted,
      );
      expect(n.title, 'Alarmy se nevyhodnocují — otevřete GlucoBite');
      expect(n.body, contains('NEFUNGUJÍ'));
    });

    test('test_alarmova_cesta_cte_jen_cas_mereni_2026_10_18', () {
      // ⛔ Změna jen v textu: kontrola ztráty signálu ani prahy se nemění.
      final src = File('lib/core/services/background_cgm_service.dart')
          .readAsStringSync();
      expect(
        src,
        contains(
          'posledniMereniMs: prefs.getInt(_prefKeyLastReadingTimestamp),',
        ),
      );
      expect(
        src,
        contains('channelId: _signalLostChannelId,\n      title: notice.title,'),
      );
    });
  });
}
