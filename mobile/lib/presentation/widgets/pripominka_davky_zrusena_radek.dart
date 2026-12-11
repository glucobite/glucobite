import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/insulin_dose_reminder_service.dart';
import 'package:mobile/presentation/widgets/obnova_prehledu.dart';

/// ⭐ B11 (medicínský audit 2026-10, M-089; runbook B11 bod 3): řádek na
/// hlavní obrazovce „✔ Dávka {X} U zapsána v {HH:MM} — dnešní připomínka
/// ({HH:MM}) zrušena." — DK11, zrušená připomínka ⛔ nezmizí potichu.
///
/// * Ukazuje se do konce dne, kdy byla připomínka zrušena
///   ([InsulinDoseReminderService.dnesniZruseni]); jindy `SizedBox.shrink()`.
/// * Obnoví se po každém zrušení v hlavním isolatu
///   ([InsulinDoseReminderService.zmenaZruseni]) a při každém sestavení
///   přehledu (zrušení ze synchronizace na pozadí).
/// * 🔄 25. 10. 2026: ⭐ a po návratu appky z pozadí ([ObnovaPrehledu]).
///   🪤 Na Přehledu je řádek `const` ⇒ Flutter při přestavbě rodiče
///   `didUpdateWidget` VŮBEC nevolá (stejná instance widgetu) ⇒ zrušení
///   z pozadí ani přechod přes půlnoc se dřív neukázaly, dokud se appka
///   nezavřela.
/// * Texty cs / en / sk jsou přímo v
///   [InsulinDoseReminderService.textZruseni] — řádek se vykreslí i bez
///   lokalizací (⛔ `AppLocalizations.of(context)!`).
/// * ⛔ Do výpočtu dávky ani alarmů nevstupuje.
class PripominkaDavkyZrusenaRadek extends StatefulWidget {
  const PripominkaDavkyZrusenaRadek({
    super.key,
    this.margin = EdgeInsets.zero,
    this.nyni,
  });

  final EdgeInsetsGeometry margin;

  /// Testovací seam: „teď" (v produkci `null` = `DateTime.now()`).
  final DateTime Function()? nyni;

  @override
  State<PripominkaDavkyZrusenaRadek> createState() =>
      _PripominkaDavkyZrusenaRadekState();
}

class _PripominkaDavkyZrusenaRadekState
    extends State<PripominkaDavkyZrusenaRadek>
    with ObnovaPrehleduMixin<PripominkaDavkyZrusenaRadek> {
  ZruseniPripominky? _zruseni;
  DateTime? _naposledy;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ znovu přečíst úložiště a
  /// překreslit (i bez změny záznamu — po půlnoci řádek zmizí v `build`).
  @override
  void naObnovuPrehledu() {
    _nacti(vzdyPrekreslit: true);
  }

  DateTime _ted() => widget.nyni?.call() ?? DateTime.now();

  @override
  void initState() {
    super.initState();
    InsulinDoseReminderService.zmenaZruseni.addListener(_nacti);
    _nacti();
  }

  @override
  void didUpdateWidget(covariant PripominkaDavkyZrusenaRadek oldWidget) {
    super.didUpdateWidget(oldWidget);
    // Přehled se přestavuje často ⇒ úložiště číst nejvýš 1× za 30 s.
    final n = _naposledy;
    if (n == null || _ted().difference(n).abs() > const Duration(seconds: 30)) {
      _nacti();
    }
  }

  @override
  void dispose() {
    InsulinDoseReminderService.zmenaZruseni.removeListener(_nacti);
    super.dispose();
  }

  Future<void> _nacti({bool vzdyPrekreslit = false}) async {
    _naposledy = _ted();
    try {
      final prefs = await SharedPreferences.getInstance();
      try {
        await prefs.reload();
      } catch (_) {
        // jen cache v paměti
      }
      final z = InsulinDoseReminderService.dnesniZruseni(prefs, _ted());
      if (!mounted) return;
      if (vzdyPrekreslit || z?.doJson() != _zruseni?.doJson()) {
        setState(() => _zruseni = z);
      }
    } catch (_) {
      // úložiště nedostupné ⇒ řádek se neukáže
    }
  }

  @override
  Widget build(BuildContext context) {
    final z = _zruseni;
    if (z == null) return const SizedBox.shrink();
    // Po půlnoci už neplatí (do konce dne).
    if (z.den != InsulinDoseReminderService.dayKey(_ted())) {
      return const SizedBox.shrink();
    }
    final jazyk = Localizations.maybeLocaleOf(context)?.languageCode ?? 'cs';
    return Padding(
      padding: widget.margin,
      child: Text(
        InsulinDoseReminderService.textZruseni(z, jazyk: jazyk),
        key: const Key('b11_pripominka_zrusena_text'),
        style: Theme.of(context).textTheme.bodyMedium,
      ),
    );
  }
}
