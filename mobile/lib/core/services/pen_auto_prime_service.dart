/// ════════════════════════════════════════════════════════════════════════
/// 💉 PROSTŘIK-AUTO (29. 9. 2026) — automatické rozpoznání prostřiku pera.
///
/// PROČ: tester (NovoPen Echo Plus, Fiasp) před KAŽDOU dávkou prostřikuje
/// 2 U. Sken NFC načte prostřik jako dávku ⇒ IOB 3,6 U místo 1,5 U, dokud
/// ho ručně neoznačil v historii („Průtok pera (priming)").
///
/// PRAVIDLO (🗣️ majitel 29. 9.; ⛔ výchozí VYPNUTO, zapíná se u pera):
///   záznam pera X s množstvím ≤ [PenAutoPrimeSettings.maxPrimeU] (výchozí
///   2 U), po kterém do [PenAutoPrimeSettings.windowMinutes] (výchozí 5 min)
///   NÁSLEDUJE další záznam TÉHOŽ pera ⇒ ten první = prostřik (`isPrime`).
///
///   * jen dávky načtené skenem NFC z toho pera (`source == 'novopen6'`,
///     stejné sériové číslo) — ⛔ ruční zápisy ani jiné pero se nepočítají
///     (ani jako prostřik, ani jako „následující dávka"),
///   * ⛔ nikdy poslední záznam, za kterým zatím nic nenásleduje,
///   * dvojice v rámci jednoho skenu I vůči dřívějšímu záznamu téhož pera:
///     prostřik byl posledním záznamem skenu 1, dávka přijde ve skenu 2 ⇒
///     prostřik se označí až při skenu 2 („čekající" varianta),
///   * vyhodnocuje se jen dvojice, ve které je aspoň jeden záznam NOVÝ
///     (z tohoto skenu) ⇒ zapnutí pravidla nepřeznačí starou historii a
///     dávka, kterou uživatel „Vrátil" / ručně odznačil, se ⛔ už nikdy
///     znovu neoznačí ([PenAutoPrimeMark.reverted]),
///   * řetěz „prostřik, prostřik, dávka" (bublina ⇒ druhý prostřik) ⇒ oba
///     první záznamy jsou prostřik.
///
/// ⚖️ Bolus matematika ⛔ beze změny — mění se jen KLASIFIKACE vstupu (stejný
/// příznak `isPrime`, jaký dnes nastavuje ruční přepínač v historii).
/// Prostřik se dál odečítá ze zásoby pera (DK3 — jediná výjimka „prostřik
/// nikam"); odečet běží z řádků vložených skenem nezávisle na `isPrime`.
/// Existující hláška „Dva stejné záznamy během minuty…" (M09 / Q7 B) zůstává.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/foundation.dart';

import 'package:mobile/core/drivers/insulin_pen_driver.dart' show InsulinDose;
import 'package:mobile/core/services/pen_auto_prime_settings.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

/// Zdroj dávek načtených z pera NFC (`InsulinDosesTable.source`).
const String kPenScanSource = 'novopen6';

/// Jeden záznam pera pro čisté pravidlo [findAutoPrimeIds].
@immutable
class PenPrimeCandidate {
  const PenPrimeCandidate({
    required this.localId,
    required this.localUuid,
    required this.timestamp,
    required this.amount,
    required this.isPrime,
    required this.isNew,
  });

  final int localId;
  final String localUuid;
  final DateTime timestamp;
  final double amount;

  /// Už označený prostřik (ručně nebo dřív) — sám se znovu neoznačuje, ale
  /// jako „následující záznam" se počítá (řetěz prostřik → prostřik → dávka).
  final bool isPrime;

  /// Řádek vložený TÍMTO skenem.
  final bool isNew;
}

/// Dávka, kterou pravidlo po skenu označilo jako prostřik (pro hlášku
/// s „Vrátit").
@immutable
class AutoPrimeMarked {
  const AutoPrimeMarked({
    required this.localId,
    required this.localUuid,
    required this.idempotencyKey,
    required this.amount,
    required this.timestamp,
    required this.penSerial,
    required this.fromEarlierScan,
  });

  final int localId;
  final String localUuid;
  final String idempotencyKey;
  final double amount;
  final DateTime timestamp;
  final String penSerial;

  /// true = záznam z DŘÍVĚJŠÍHO skenu (prostřik byl posledním záznamem
  /// minulého skenu, dávka přišla až teď).
  final bool fromEarlierScan;
}

/// Tolerance porovnání množství (půljednotky jsou v `double` přesné, ale
/// ať 2,0000001 z parseru není „nad 2 U").
const double _kEpsU = 1e-6;

/// ⭐ Čisté pravidlo (bez DB) — vrací `localId` záznamů, které se mají označit
/// jako prostřik. [doses] = záznamy JEDNOHO pera (nesmazané, jen ze skenu).
/// Viz blokový komentář souboru.
Set<int> findAutoPrimeIds({
  required List<PenPrimeCandidate> doses,
  required PenAutoPrimeSettings settings,
  Set<String> revertedUuids = const <String>{},
}) {
  if (!settings.enabled) return const <int>{};
  final s = settings.normalized();
  final sorted = [...doses]..sort((a, b) => a.timestamp.compareTo(b.timestamp));
  final vysledek = <int>{};
  for (var i = 0; i < sorted.length; i++) {
    final a = sorted[i];
    if (a.isPrime) continue;
    if (a.amount <= 0 || a.amount > s.maxPrimeU + _kEpsU) continue;
    if (revertedUuids.contains(a.localUuid)) continue;
    // Nejbližší POZDĚJŠÍ záznam téhož pera (stejný čas se nepočítá — není
    // jasné, který je „první").
    PenPrimeCandidate? dalsi;
    for (var j = i + 1; j < sorted.length; j++) {
      if (sorted[j].timestamp.isAfter(a.timestamp)) {
        dalsi = sorted[j];
        break;
      }
    }
    // ⛔ Poslední záznam — zatím nic nenásleduje ⇒ nechat jako dávku.
    if (dalsi == null) continue;
    if (dalsi.timestamp.difference(a.timestamp) > s.window) continue;
    // Starou dvojici (oba z dřívějších skenů) už pravidlo jednou vyhodnotilo
    // (nebo tehdy nebylo zapnuté) ⇒ nepřeznačovat historii.
    if (!a.isNew && !dalsi.isNew) continue;
    vysledek.add(a.localId);
  }
  return vysledek;
}

/// Použij pravidlo na záznamy pera [penSerial] kolem právě vložených řádků
/// ([newIdempotencyKeys] = klíče, pod kterými je sken skutečně uložil) a
/// označ prostřiky v DB ([InsulinDoseDao.setIsPrimeByPenRule]).
Future<List<AutoPrimeMarked>> applyPenAutoPrime({
  required InsulinDoseDao dao,
  required String penSerial,
  required PenAutoPrimeSettings settings,
  required Set<String> newIdempotencyKeys,
  Set<String> revertedUuids = const <String>{},
}) async {
  if (!settings.enabled || penSerial.isEmpty || newIdempotencyKeys.isEmpty) {
    return const <AutoPrimeMarked>[];
  }
  final s = settings.normalized();

  // Časový rozsah nových řádků (± okno) — tam leží všechny možné dvojice.
  DateTime? od;
  DateTime? doCasu;
  for (final key in newIdempotencyKeys) {
    final row = await dao.findByIdempotencyKey(key);
    if (row == null) continue;
    if (od == null || row.timestamp.isBefore(od)) od = row.timestamp;
    if (doCasu == null || row.timestamp.isAfter(doCasu)) {
      doCasu = row.timestamp;
    }
  }
  if (od == null || doCasu == null) return const <AutoPrimeMarked>[];

  final rows = await dao.getByTimeRange(
    from: od.subtract(s.window),
    to: doCasu.add(s.window),
  );
  final pera = <InsulinDoseRow>[
    for (final r in rows)
      if (!r.isDeleted &&
          r.penSerial == penSerial &&
          r.source == kPenScanSource)
        r,
  ];
  final ids = findAutoPrimeIds(
    doses: [
      for (final r in pera)
        PenPrimeCandidate(
          localId: r.localId,
          localUuid: r.localUuid,
          timestamp: r.timestamp,
          amount: r.amount,
          isPrime: r.isPrime,
          isNew: newIdempotencyKeys.contains(r.idempotencyKey),
        ),
    ],
    settings: s,
    revertedUuids: revertedUuids,
  );
  if (ids.isEmpty) return const <AutoPrimeMarked>[];

  final oznaceno = <AutoPrimeMarked>[];
  for (final r in pera) {
    if (!ids.contains(r.localId)) continue;
    final n = await dao.setIsPrimeByPenRule(localId: r.localId, isPrime: true);
    if (n == 0) continue;
    oznaceno.add(
      AutoPrimeMarked(
        localId: r.localId,
        localUuid: r.localUuid,
        idempotencyKey: r.idempotencyKey,
        amount: r.amount,
        timestamp: r.timestamp,
        penSerial: penSerial,
        fromEarlierScan: !newIdempotencyKeys.contains(r.idempotencyKey),
      ),
    );
  }
  oznaceno.sort((a, b) => a.timestamp.compareTo(b.timestamp));
  return oznaceno;
}

/// Pravidlo pro CELÝ sken: [inserted] = dávky vložené skenem
/// (`PenScanImportResult.inserted`). Pro každé pero se zapnutým pravidlem
/// označí prostřiky a zapíše značku [PenAutoPrimeMark.auto] (pro historii).
///
/// ⛔ Nikdy nevyhazuje: chyba ⇒ nic se neoznačí (= chování před touto
/// funkcí; ručně to jde dál v historii).
Future<List<AutoPrimeMarked>> applyAutoPrimeAfterScan({
  required InsulinDoseDao dao,
  required UserSettingsService settings,
  required List<InsulinDose> inserted,
}) async {
  final klicePodlePera = <String, Set<String>>{};
  for (final d in inserted) {
    final ser = d.penSerial;
    if (ser == null || ser.isEmpty || d.source != kPenScanSource) continue;
    (klicePodlePera[ser] ??= <String>{}).add(d.idempotencyKey);
  }
  final vysledek = <AutoPrimeMarked>[];
  for (final entry in klicePodlePera.entries) {
    try {
      final nastaveni = await settings.getPenAutoPrimeSettings(entry.key);
      if (!nastaveni.enabled) continue;
      final znacky = await settings.getPenAutoPrimeMarks();
      final vracene = <String>{
        for (final z in znacky.entries)
          if (z.value == PenAutoPrimeMark.reverted) z.key,
      };
      final oznaceno = await applyPenAutoPrime(
        dao: dao,
        penSerial: entry.key,
        settings: nastaveni,
        newIdempotencyKeys: entry.value,
        revertedUuids: vracene,
      );
      for (final m in oznaceno) {
        try {
          await settings.setPenAutoPrimeMark(m.localUuid, PenAutoPrimeMark.auto);
        } catch (e) {
          // Jen popisek „(automaticky)" v historii — dávka je označená.
          debugPrint('[AutoPrime] značka se neuložila: $e');
        }
      }
      vysledek.addAll(oznaceno);
    } catch (e) {
      debugPrint('[AutoPrime] pravidlo prostřiku selhalo: $e');
    }
  }
  vysledek.sort((a, b) => a.timestamp.compareTo(b.timestamp));
  return vysledek;
}

/// „Vrátit": dávka se znovu počítá jako dávka (do IOB) a pravidlo ji ⛔ už
/// nikdy znovu neoznačí. Vrací `true`, když se řádek změnil.
Future<bool> undoAutoPrime({
  required InsulinDoseDao dao,
  required UserSettingsService settings,
  required AutoPrimeMarked mark,
}) async {
  final n = await dao.setIsPrimeByPenRule(localId: mark.localId, isPrime: false);
  try {
    await settings.setPenAutoPrimeMark(mark.localUuid, PenAutoPrimeMark.reverted);
  } catch (e) {
    debugPrint('[AutoPrime] značka „vráceno" se neuložila: $e');
  }
  return n > 0;
}

/// Ruční změna prostřiku v historii: odznačení ⇒ [PenAutoPrimeMark.reverted]
/// (pravidlo ji už neoznačí), ruční označení ⇒ značka pryč (není to
/// „automaticky"). Nic nevyhazuje.
Future<void> recordManualPrimeChange({
  required UserSettingsService settings,
  required String localUuid,
  required bool wasPrime,
  required bool isPrime,
}) async {
  if (wasPrime == isPrime) return;
  try {
    await settings.setPenAutoPrimeMark(
      localUuid,
      isPrime ? null : PenAutoPrimeMark.reverted,
    );
  } catch (e) {
    debugPrint('[AutoPrime] ruční změna se nezapsala: $e');
  }
}
