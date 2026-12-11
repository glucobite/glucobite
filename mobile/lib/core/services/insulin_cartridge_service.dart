import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/log_redaction.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';

/// AUD7-013 (dokončení 2026-08): JAK dopadl odečet z náplně po NFC importu.
///
/// PROČ enum a ne `PenConfig?`: dřív se `null` vracelo pro TŘI různé věci —
/// „odečteno nebylo co", „pero nemá hlídání" a „pero se nenašlo". Volající
/// (pen_scan_helper) z toho nedokázal poznat, jestli se odečet OPRAVDU
/// provedl, a rušil „dluh" i v případě, kdy se nic neodečetlo → zbývající
/// inzulín v peru se NADHODNOTIL.
enum CartridgeDeductOutcome {
  /// Odečet proběhl a je uložený v [PenConfig].
  applied,

  /// Pero má hlídání náplně vypnuté → není co odečítat (dluh zaniká).
  trackingOff,

  /// Nebylo co odečíst (dávky jsou starší než poslední výměna náplně).
  nothingToDeduct,

  /// Pero se v konfiguraci nenašlo → NEVÍME, jestli se odečetlo (dluh drž).
  penNotFound,

  /// Odečet vyhodil výjimku (přechodná chyba úložiště) → dluh drž.
  failed,
}

/// Výsledek NFC odečtu z náplně (viz [CartridgeDeductOutcome]).
class NfcCartridgeDeductResult {
  const NfcCartridgeDeductResult(
    this.outcome, {
    this.pen,
    this.deductedUnits = 0,
  });

  final CartridgeDeductOutcome outcome;

  /// Aktualizovaná konfigurace pera — jen když se něco opravdu změnilo
  /// (vstup pro vyhodnocení prahu / limitu jehly). Jinak `null`.
  final PenConfig? pen;

  /// Kolik U se z náplně odečetlo (včetně doočteného dluhu).
  final double deductedUnits;

  /// Smí volající vynulovat „dluh"? JEN když je prokazatelně vyřízený.
  /// ⛔ Fail-safe: při [CartridgeDeductOutcome.penNotFound] a
  /// [CartridgeDeductOutcome.failed] dluh DRŽ — radši ho odečti příště,
  /// než abys ho zahodil a nadhodnotil zbývající inzulín.
  bool get debtSettled =>
      outcome == CartridgeDeductOutcome.applied ||
      outcome == CartridgeDeductOutcome.trackingOff ||
      outcome == CartridgeDeductOutcome.nothingToDeduct;
}

/// I11: Správa zbývajícího inzulínu v náplni pera (vše lokální v PenConfig).
///
/// - Odečítá U z náplně po každé zaznamenané dávce (i priming — fyzicky se
///   spotřebuje; volající u NFC zajistí, že jde jen o NOVÉ dávky po výměně).
/// - Počítá průměrnou denní spotřebu / průměrnou dávku → doporučení prahu.
/// - Výměna náplně = reset na plný objem. Ruční korekce zbývajícího.
///
/// Vyhodnocení prahu + notifikaci řeší [InsulinCartridgeReminderService]
/// (volá se z UI / po odečtu — viz fáze 4).
class InsulinCartridgeService {
  InsulinCartridgeService({
    required UserSettingsService settings,
    required InsulinDoseDao doseDao,
  })  : _settings = settings,
        _doseDao = doseDao;

  final UserSettingsService _settings;
  final InsulinDoseDao _doseDao;

  static const double defaultCartridgeU = 300.0; // Penfill
  static const double defaultThresholdU = 50.0; // než je průměr z DB

  /// AUD7-013: strop „dluhu" odečtu (U). Víc než jedna plná náplň nedluží ani
  /// v nejhorším případě — bez stropu by se z opakovaných chyb (nebo z pera
  /// smazaného z konfigurace) nasčítalo číslo, které by při prvním úspěšném
  /// skenu srazilo náplň na nulu.
  static const double maxPendingDeductU = defaultCartridgeU;
  static const int recommendReserveDays = 3;

  /// I15: výchozí limit vpichů na jehlu (doporučení výrobců „1 jehla = 1
  /// vpich", reálně diabetici mění méně často; 4 = bezpečný default).
  static const int defaultNeedleMaxInjections = 4;

  /// Odečte [amountU] z náplně pera odpovídajícího dávce (pokud má hlídání).
  /// Vrací aktualizovaný [PenConfig] (pro vyhodnocení prahu), nebo null když
  /// se nic neodečetlo (pero bez hlídání / nenalezeno).
  Future<PenConfig?> onDoseRecorded({
    required String? penSerial,
    required double amountU,
    required String insulinType,
    // I15: true → tato dávka je 1. vpich novou jehlou (reset počítadla
    // PŘED inkrementem; výsledný count = 1).
    bool resetNeedle = false,
  }) async {
    if (amountU <= 0) return null;
    final pens = await _settings.getPenConfigs();
    if (pens.isEmpty) return null;

    PenConfig? target;
    if (penSerial != null && penSerial.isNotEmpty) {
      for (final p in pens) {
        if (p.penId == penSerial) {
          target = p;
          break;
        }
      }
    } else {
      // Ruční dávka bez séria → vyber pero daného typu se zapnutým hlídáním
      // (náplň NEBO jehla — I15).
      final cand = pens
          .where((p) =>
              (p.trackingEnabled || p.needleTrackingEnabled) &&
              p.insulinType == insulinType,)
          .toList();
      if (cand.length == 1) {
        target = cand.first;
      } else if (cand.length > 1) {
        final lastId = await _getLastPenForType(insulinType);
        target = cand.firstWhere(
          (p) => p.penId == lastId,
          orElse: () => cand.first,
        );
      }
    }

    if (target == null) return null;
    // Nic k hlídání (ani náplň, ani jehla) → konec.
    if (!target.trackingEnabled && !target.needleTrackingEnabled) return null;

    var updated = target;

    // I11: odečet z náplně (jen když má pero zapnuté hlídání náplně).
    if (target.trackingEnabled) {
      final cur = target.cartridgeRemainingU ??
          target.cartridgeFullU ??
          defaultCartridgeU;
      final next = (cur - amountU).clamp(0.0, double.infinity).toDouble();
      updated = updated.copyWith(cartridgeRemainingU: next);
      debugPrint('[Cartridge] ${updated.name}: $cur → $next U (−$amountU)');
    }

    // I15: inkrement počítadla jehly (vč. priming = 1 vpich). resetNeedle →
    // tato dávka je 1. vpich novou jehlou.
    if (target.needleTrackingEnabled) {
      final base = resetNeedle ? 0 : updated.needleInjectionCount;
      updated = updated.copyWith(
        needleInjectionCount: base + 1,
        needleChangedAt: resetNeedle ? DateTime.now() : updated.needleChangedAt,
      );
      debugPrint('[Needle] ${updated.name}: vpichů ${updated.needleInjectionCount}'
          '${resetNeedle ? ' (nová jehla)' : ''}');
    }

    await _replacePen(updated);
    if (penSerial == null || penSerial.isEmpty) {
      await _setLastPenForType(insulinType, updated.penId);
    }
    return updated;
  }

  /// I11 (NFC): odečte z náplně součet NOVĚ importovaných dávek pera.
  /// Volá se z NFC cest pouze pro dávky, kde `insertDose` proběhl
  /// (existing == null) → idempotentní. Navíc odečítá jen dávky s
  /// `timestamp >= cartridgeChangedAt` (neodečítat staré před výměnou).
  /// [doses] = seznam (amount, timestamp) nově vložených dávek.
  ///
  /// AUD7-013: vrací [NfcCartridgeDeductResult] — volající MUSÍ poznat rozdíl
  /// mezi „odečteno" a „nevím" (dřív obojí `null`). Pro účtování dluhu použij
  /// rovnou [applyNfcDeductWithDebt].
  Future<NfcCartridgeDeductResult> onNfcDosesImported({
    required String penSerial,
    required List<({double amount, DateTime timestamp})> doses,
    double carryUnits = 0,
  }) async {
    // AUD7-013: [carryUnits] = dlužný odečet z minulého (neúspěšného) skenu —
    // doočte se teď. Když nejsou nové dávky ANI dluh, není co dělat.
    if (penSerial.isEmpty) {
      return const NfcCartridgeDeductResult(CartridgeDeductOutcome.penNotFound);
    }
    if (doses.isEmpty && carryUnits <= 0) {
      return const NfcCartridgeDeductResult(
        CartridgeDeductOutcome.nothingToDeduct,
      );
    }
    final pens = await _settings.getPenConfigs();
    final idx = pens.indexWhere((p) => p.penId == penSerial);
    if (idx < 0) {
      return const NfcCartridgeDeductResult(CartridgeDeductOutcome.penNotFound);
    }
    final pen = pens[idx];
    // I15: NFC cesta hlídá náplň I jehlu — pokračuj, když je zapnuté aspoň
    // jedno z nich.
    if (!pen.trackingEnabled && !pen.needleTrackingEnabled) {
      return const NfcCartridgeDeductResult(CartridgeDeductOutcome.trackingOff);
    }

    var updated = pen;
    var changed = false;
    var deducted = 0.0;
    // Když je hlídání náplně vypnuté, cartridge-část se přeskočí → z pohledu
    // DLUHU je to „není co odečítat" (a dluh smí zaniknout).
    var outcome = CartridgeDeductOutcome.trackingOff;

    // I11: odečet z náplně za nové dávky po výměně náplně (+ AUD7-013 dluh).
    if (pen.trackingEnabled) {
      final changedAt = pen.cartridgeChangedAt;
      double sum = carryUnits > 0 ? carryUnits : 0;
      for (final d in doses) {
        if (d.amount <= 0) continue;
        if (changedAt != null && d.timestamp.isBefore(changedAt)) continue;
        sum += d.amount;
      }
      if (sum > 0) {
        final cur = pen.cartridgeRemainingU ??
            pen.cartridgeFullU ??
            defaultCartridgeU;
        final next = (cur - sum).clamp(0.0, double.infinity).toDouble();
        updated = updated.copyWith(cartridgeRemainingU: next);
        changed = true;
        deducted = sum;
        outcome = CartridgeDeductOutcome.applied;
        debugPrint('[Cartridge] ${updated.name} (NFC): $cur → $next U (−$sum)');
      } else {
        // Hlídání běží, ale odečíst není co (všechny dávky jsou před poslední
        // výměnou náplně) → dluh je vyřízený, ne ztracený.
        outcome = CartridgeDeductOutcome.nothingToDeduct;
      }
    }

    // I15: přičti počet NOVÝCH vpichů (dávky po výměně jehly). NEPTÁME se na
    // každou dávku — jen inkrementujeme počítadlo. Korekce přes „Vyměnil
    // jsem jehlu" v UI.
    if (pen.needleTrackingEnabled) {
      final needleChangedAt = pen.needleChangedAt;
      var newInjections = 0;
      for (final d in doses) {
        if (d.amount <= 0) continue;
        if (needleChangedAt != null && d.timestamp.isBefore(needleChangedAt)) {
          continue;
        }
        newInjections += 1;
      }
      if (newInjections > 0) {
        final nextCount = updated.needleInjectionCount + newInjections;
        updated = updated.copyWith(needleInjectionCount: nextCount);
        changed = true;
        debugPrint('[Needle] ${updated.name} (NFC): +$newInjections → '
            '$nextCount vpichů');
      }
    }

    if (!changed) return NfcCartridgeDeductResult(outcome);
    pens[idx] = updated;
    // Když tenhle zápis selže, výjimka propadne volajícímu → ten drží dluh
    // (fail-safe). Proto se výsledek NIKDY nevrací před uložením.
    await _settings.setPenConfigs(pens);
    return NfcCartridgeDeductResult(
      outcome,
      pen: updated,
      deductedUnits: deducted,
    );
  }

  /// AUD7-013 (dokončení 2026-08): NFC odečet Z NÁPLNĚ VČETNĚ účtování „dluhu".
  ///
  /// Jediné místo, kde se o dluhu rozhoduje — volající (pen_scan_helper) už
  /// jen předá nově vložené dávky a případně zareaguje na `result.pen`
  /// (připomínky). Pravidla:
  ///   • ÚSPĚCH / „není co odečítat" / „hlídání vypnuté" → dluh se vynuluje;
  ///   • pero nenalezeno / výjimka → dluh se DRŽÍ a přičtou se k němu
  ///     jednotky z tohoto skenu (ty už se do DB uložily, takže při dalším
  ///     skenu budou duplikáty a do odečtu by se jinak NIKDY nedostaly).
  ///
  /// ⛔ Dvojí odečet: dluh se přičítá výhradně tady a jen v neúspěšné větvi;
  /// úspěšná větev ho zase jen nuluje. Připomínky (a jejich případné chyby)
  /// jsou ZÁMĚRNĚ mimo — spadlá notifikace nesmí vyrobit fiktivní dluh.
  Future<NfcCartridgeDeductResult> applyNfcDeductWithDebt({
    required String penSerial,
    required List<({double amount, DateTime timestamp})> insertedDoses,
  }) async {
    if (penSerial.isEmpty) {
      return const NfcCartridgeDeductResult(CartridgeDeductOutcome.penNotFound);
    }

    double owed = 0;
    try {
      owed = await _settings.getPenPendingDeduct(penSerial);
    } catch (e) {
      // Nepřečtený dluh = necháváme ho ležet (nenulujeme ho níž, protože
      // `owed` zůstane 0) → doočte se při dalším skenu.
      debugPrint('[Cartridge] čtení dluhu selhalo '
          '(${maskSerial(penSerial)}): $e');
    }

    final sumInserted = insertedDoses.fold<double>(
      0,
      (a, d) => a + (d.amount > 0 ? d.amount : 0),
    );
    if (insertedDoses.isEmpty && owed <= 0) {
      return const NfcCartridgeDeductResult(
        CartridgeDeductOutcome.nothingToDeduct,
      );
    }

    // ⭐ M55 (V2a-M4 25. 9. 2026): NEJDŘÍV vynulovat dluh, PAK odečíst
    // zůstatek. Dřív opačně: odečet (včetně dluhu) se uložil do PenConfig a
    // když pak selhalo nulování dluhu, další sken odečetl tentýž dluh ZNOVU.
    // Teď: dluh se do odečtu vezme JEN když je prokazatelně vynulovaný;
    // jinak zůstane ležet a doočte se příště (jednou).
    var carried = 0.0;
    if (owed > 0) {
      try {
        await _settings.setPenPendingDeduct(penSerial, 0);
        carried = owed;
      } catch (e) {
        debugPrint('[Cartridge] nulování dluhu před odečtem selhalo '
            '(${maskSerial(penSerial)}): $e');
      }
    }

    NfcCartridgeDeductResult result;
    try {
      result = await onNfcDosesImported(
        penSerial: penSerial,
        doses: insertedDoses,
        carryUnits: carried,
      );
    } catch (e) {
      debugPrint('[Cartridge] NFC odečet selhal '
          '(${maskSerial(penSerial)}): $e');
      result = const NfcCartridgeDeductResult(CartridgeDeductOutcome.failed);
    }

    if (!result.debtSettled) {
      try {
        // Fail-safe: dluh podrž a přičti k němu tenhle sken. Strop
        // [maxPendingDeductU] brání tomu, aby se z opakovaných chyb (nebo z
        // pera smazaného z konfigurace) nasčítal nesmyslný dluh, který by při
        // příštím úspěchu vynuloval náplň. `owed` = celý původní dluh (ať už
        // se ho podařilo vynulovat, nebo pořád leží).
        final next =
            (owed + sumInserted).clamp(0.0, maxPendingDeductU).toDouble();
        if (next > 0) await _settings.setPenPendingDeduct(penSerial, next);
      } catch (e) {
        debugPrint('[Cartridge] zápis dluhu selhal '
            '(${maskSerial(penSerial)}): $e');
      }
    }

    return result;
  }

  /// Výměna náplně — reset na [fullU] (default 300). Zapne hlídání.
  Future<PenConfig?> changeCartridge(String penId, {double? fullU}) async {
    final pens = await _settings.getPenConfigs();
    final idx = pens.indexWhere((p) => p.penId == penId);
    if (idx < 0) return null;
    final vol = fullU ?? pens[idx].cartridgeFullU ?? defaultCartridgeU;
    final updated = pens[idx].copyWith(
      cartridgeFullU: vol,
      cartridgeRemainingU: vol,
      cartridgeChangedAt: DateTime.now(),
      trackingEnabled: true,
    );
    pens[idx] = updated;
    await _settings.setPenConfigs(pens);
    // AUD7-013: dluh patřil STARÉ náplni — po výměně se nesmí doočíst z nové
    // (jinak by nová náplň hned „chyběla" o dlužné jednotky). Doočtení dávek
    // před `cartridgeChangedAt` už filtruje `onNfcDosesImported`; `carryUnits`
    // ale ten filtr obchází, takže se dluh musí zahodit tady.
    try {
      await _settings.setPenPendingDeduct(penId, 0);
    } catch (e) {
      debugPrint('[Cartridge] nulování dluhu po výměně selhalo: $e');
    }
    return updated;
  }

  /// ⭐ M55 (DK3, V2a-M4 25. 9. 2026): výměna náplně z OBRAZOVKY per.
  ///
  /// Dialog pera ukládá celý [PenConfig] sám (nová náplň, `cartridgeChangedAt`)
  /// — [changeCartridge] (jediné místo, kde se dluh nuloval) volala jen
  /// notifikační akce. Dluh STARÉ náplně (`pen_pending_deduct`) tak přežil
  /// výměnu a první další sken ho odečetl z NOVÉ náplně: dluh 8 U, výměna
  /// na 300 U, sken bez nových dávek ⇒ 292 U místo 300 U.
  /// Volá se AŽ po úspěšném uložení pera. Vrací `true`, když je dluh pryč.
  Future<bool> onCartridgeReplacedInUi(String penId) async {
    try {
      await _settings.setPenPendingDeduct(penId, 0);
      return true;
    } catch (e) {
      debugPrint('[Cartridge] nulování dluhu po výměně z UI selhalo '
          '(${maskSerial(penId)}): $e');
      return false;
    }
  }

  /// I15: Výměna jehly — reset počítadla na 0, datum = teď, zapne hlídání.
  /// Vrací aktualizovaný [PenConfig] (volající zruší pending notifikaci jehly
  /// přes [InsulinCartridgeReminderService.resetNeedleForPen]).
  Future<PenConfig?> changeNeedle(String penId) async {
    final pens = await _settings.getPenConfigs();
    final idx = pens.indexWhere((p) => p.penId == penId);
    if (idx < 0) return null;
    final updated = pens[idx].copyWith(
      needleInjectionCount: 0,
      needleChangedAt: DateTime.now(),
      needleTrackingEnabled: true,
    );
    pens[idx] = updated;
    await _settings.setPenConfigs(pens);
    return updated;
  }

  /// Ruční korekce zbývajícího (nemění datum výměny).
  Future<PenConfig?> correctRemaining(String penId, double remainingU) async {
    final pens = await _settings.getPenConfigs();
    final idx = pens.indexWhere((p) => p.penId == penId);
    if (idx < 0) return null;
    final updated = pens[idx].copyWith(
      cartridgeRemainingU: remainingU.clamp(0.0, double.infinity).toDouble(),
    );
    pens[idx] = updated;
    await _settings.setPenConfigs(pens);
    return updated;
  }

  /// Průměrná denní spotřeba [type] (rapid|long) za posledních 30 dní.
  /// 0 = málo dat (→ „Doporučit" práh zůstává nedostupné).
  Future<double> averageDailyU(String type) async {
    final now = DateTime.now();
    final rows = await _doseDao.getForStatistics(
      from: now.subtract(const Duration(days: 30)),
      to: now,
    );
    final typed = rows.where((r) => r.insulinType == type).toList();
    if (typed.isEmpty) return 0;
    final total = typed.fold<double>(0, (s, r) => s + r.amount);
    final first = typed
        .map((r) => r.timestamp)
        .reduce((a, b) => a.isBefore(b) ? a : b);
    final days = now
        .difference(DateTime(first.year, first.month, first.day))
        .inDays;
    return total / (days < 1 ? 1 : days);
  }

  /// Průměrná velikost jedné dávky [type] (pro projekci „počet dávek").
  Future<double> averageDoseU(String type) async {
    final now = DateTime.now();
    final rows = await _doseDao.getForStatistics(
      from: now.subtract(const Duration(days: 30)),
      to: now,
    );
    final typed = rows.where((r) => r.insulinType == type).toList();
    if (typed.isEmpty) return 0;
    final total = typed.fold<double>(0, (s, r) => s + r.amount);
    return total / typed.length;
  }

  /// Doporučený práh v U = prům. denní spotřeba × rezerva dnů.
  /// Vrací 0 když nelze spočítat (málo dat) → tlačítko „Doporučit" je disabled.
  Future<double> recommendThresholdU(String type) async {
    final avg = await averageDailyU(type);
    if (avg <= 0) return 0;
    return (avg * recommendReserveDays).roundToDouble();
  }

  // ── interní ──────────────────────────────────────────────────────────
  Future<void> _replacePen(PenConfig updated) async {
    final pens = await _settings.getPenConfigs();
    final idx = pens.indexWhere((p) => p.penId == updated.penId);
    if (idx < 0) return;
    pens[idx] = updated;
    await _settings.setPenConfigs(pens);
  }

  Future<String?> _getLastPenForType(String type) async {
    final prefs = await SharedPreferences.getInstance();
    return prefs.getString('last_pen_for_$type');
  }

  Future<void> _setLastPenForType(String type, String penId) async {
    final prefs = await SharedPreferences.getInstance();
    await prefs.setString('last_pen_for_$type', penId);
  }
}
