// ════════════════════════════════════════════════════════════════════════
// N5 / VINT-05 (audit 2026-09-27, rozhodnutí majitele 28. 9. — Q-C4 A) —
// tichá hláška „hlídám podle zálohy" jen při ČERSTVÉ záloze.
//
// ⭐ Modelová situace (noc, zamčený telefon): priorita Dexcom. Dexcom mlčí
// 30 min, Libre 20 min. Brána stáří prahového alarmu (AUD8-M2-001, práh
// „ztráta signálu po 15 min") podle Libre už nic nevyhodnotí — dřív ale
// přišla hláška „Dexcom neměří 15 min — hlídám podle Libre … alarmy teď
// běží podle Libre" = falešné uklidnění.
//
// Po opravě: hláška jen když je záloha čerstvá (stejný práh jako brána
// alarmu); zestárne-li i záloha, ukázaná hláška se stáhne (`reset`).
// ⛔ Žádný alarm se nemění — výběr zdroje pro alarm (selectAlarmSeries) je
// v testu ověřen beze změny.
//
//     cd mobile && flutter test test/core/services/zaloha_hlaska_cerstvost_2026_09_28_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';

const String libreApi = 'libre_api';
const String dexcomShare = 'dexcom_share';

const CgmSourcePreference preferDexcom = CgmSourcePreference(
  mode: CgmPriorityMode.prefer,
  preferredId: 'dexcom_share',
);

final DateTime now = DateTime.utc(2026, 9, 28, 3);

Map<String, dynamic> bod(String source, double value, int minutesAgo) {
  final ts = now.subtract(Duration(minutes: minutesAgo));
  return <String, dynamic>{
    'value': value,
    'timestamp': ts.toIso8601String(),
    'source': source,
    'idempotency_key': '${source}_${ts.millisecondsSinceEpoch ~/ 1000}',
  };
}

CgmAlarmSelection vyber(int dexcomMin, int libreMin) =>
    BackgroundCgmService.selectAlarmSeries(
      [bod(dexcomShare, 5.8, dexcomMin), bod(libreApi, 3.4, libreMin)],
      preference: preferDexcom,
      now: now,
    );

PreferredFallbackNoticeAction akce(
  CgmAlarmSelection sel, {
  required bool ukazano,
  int prah = PrefKeys.defaultSignalLossMinutes,
}) =>
    BackgroundCgmService.preferredFallbackNoticeAction(
      preference: preferDexcom,
      selection: sel,
      alreadyShown: ukazano,
      now: now,
      maxAgeMinutes: prah,
    );

void main() {
  test(
      '⭐ NOC: Dexcom 30 min + Libre 20 min ⇒ hláška „hlídám podle Libre" '
      '⛔ NEPŘIJDE', () {
    final sel = vyber(30, 20);
    // Výběr pro alarm beze změny (nic se neztišilo ani nepřidalo).
    expect(sel.sourceId, 'libre_linkup');
    expect(sel.fellBack, isTrue);
    // Dnes: `show` (čerstvost zálohy se nekontrolovala) ⇒ SPADNE.
    expect(akce(sel, ukazano: false), PreferredFallbackNoticeAction.none);
  });

  test('⭐ ukázaná hláška + zestárne i záloha ⇒ hláška se stáhne (reset)', () {
    // Dnes: `none` ⇒ hláška „alarmy běží podle Libre" visí dál ⇒ SPADNE.
    expect(
      akce(vyber(30, 20), ukazano: true),
      PreferredFallbackNoticeAction.reset,
    );
  });

  test('stráž: Dexcom 30 min + Libre 2 min ⇒ hláška přijde (beze změny)', () {
    expect(akce(vyber(30, 2), ukazano: false), PreferredFallbackNoticeAction.show);
    expect(akce(vyber(30, 2), ukazano: true), PreferredFallbackNoticeAction.none);
  });

  test('hranice = brána alarmu: 15 min ještě čerstvé, 16 min už ne', () {
    expect(akce(vyber(30, 15), ukazano: false), PreferredFallbackNoticeAction.show);
    expect(akce(vyber(30, 16), ukazano: false), PreferredFallbackNoticeAction.none);
  });

  test('nastavený práh ztráty signálu 30 min ⇒ Libre 20 min je čerstvé', () {
    expect(
      akce(vyber(40, 20), ukazano: false, prah: 30),
      PreferredFallbackNoticeAction.show,
    );
  });

  test('záloha se vrátí (znovu čerstvá) ⇒ po resetu hláška přijde znovu', () {
    expect(
      akce(vyber(30, 20), ukazano: true),
      PreferredFallbackNoticeAction.reset,
    );
    expect(akce(vyber(35, 1), ukazano: false), PreferredFallbackNoticeAction.show);
  });

  test('text: minuty z nastaveného prahu, nikdy víc než práh ústupu (15)', () {
    expect(BackgroundCgmService.minutyHlasky(10), 10);
    expect(BackgroundCgmService.minutyHlasky(15), 15);
    expect(
      BackgroundCgmService.minutyHlasky(30),
      kCgmPreferredStaleAfter.inMinutes,
      reason: 'ustupuje se po 15 min ⇒ „neměří 30 min" by mohla být lež',
    );
    final n = BackgroundCgmService.preferredFallbackNotice(
      preferredLabel: 'Dexcom',
      activeLabel: 'Libre',
      minuty: 10,
    );
    expect(n.title, 'Dexcom neměří 10 min — hlídám podle Libre');
    expect(n.body, contains('novější než 10 minut'));
  });
}
