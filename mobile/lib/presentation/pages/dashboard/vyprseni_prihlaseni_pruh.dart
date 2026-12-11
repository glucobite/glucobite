import 'dart:async';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/platnost_prihlaseni.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// 🔴 U9 (incident 16. 10. 2026): žlutý pruh na Přehledu
/// „Přihlášení k serveru vyprší za X dní — přihlaste se prosím znovu".
///
/// * ukáže se JEN když server datum poslal (backend 1.40.0+) a zbývá
///   < 14 dní ([PlatnostPrihlaseni.ukazatVarovani]); neznámé datum ⇒ nic;
/// * tlačítko vede rovnou na přihlášení ([kZnovuPrihlaseniRoute]), po něm
///   zpět sem — data zůstávají;
/// * po přihlášení zmizí sám (nové datum přes [PlatnostPrihlaseni.zmena]).
///
/// ⭐ Žlutá (warn), ⛔ ne červená: zatím nic nepřestalo fungovat — červená
/// patří stavům, kdy alarmy opravdu stojí.
class VyprseniPrihlaseniPruh extends StatefulWidget {
  const VyprseniPrihlaseniPruh({super.key, this.ted});

  /// Testovací šev („teď"); v produkci `DateTime.now()`.
  final DateTime Function()? ted;

  @override
  State<VyprseniPrihlaseniPruh> createState() => _VyprseniPrihlaseniPruhState();
}

class _VyprseniPrihlaseniPruhState extends State<VyprseniPrihlaseniPruh>
    with WidgetsBindingObserver {
  DateTime? _vyprsi;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    PlatnostPrihlaseni.zmena.addListener(_nacti);
    unawaited(_nacti());
  }

  @override
  void dispose() {
    PlatnostPrihlaseni.zmena.removeListener(_nacti);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Datum mohl posunout background isolát (jiný isolát ⇒ jiný notifier).
    if (state == AppLifecycleState.resumed) unawaited(_nacti());
  }

  Future<void> _nacti() async {
    DateTime? vyprsi;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      vyprsi = PlatnostPrihlaseni.vyprsi(prefs);
    } catch (_) {
      // ⛔ Nevíme ⇒ nic neukazovat (nevymýšlet).
      vyprsi = null;
    }
    if (mounted && vyprsi != _vyprsi) setState(() => _vyprsi = vyprsi);
  }

  @override
  Widget build(BuildContext context) {
    final ted = (widget.ted ?? DateTime.now)();
    if (!PlatnostPrihlaseni.ukazatVarovani(_vyprsi, ted)) {
      return const SizedBox.shrink();
    }
    final dny = PlatnostPrihlaseni.dnyDoVyprseni(_vyprsi, ted) ?? 0;
    final l10n = AppLocalizations.of(context)!;
    final text =
        dny <= 0 ? l10n.u9LoginExpiresToday : l10n.u9LoginExpiresInDays(dny);
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Container(
        key: const ValueKey('u9-vyprseni-prihlaseni'),
        width: double.infinity,
        padding: const EdgeInsets.fromLTRB(10, 7, 6, 7),
        decoration: BoxDecoration(
          color: context.gb.warn.withValues(alpha: 0.12),
          borderRadius: BorderRadius.circular(DT.rChip),
          border: Border.all(color: context.gb.warn.withValues(alpha: 0.6)),
        ),
        child: Row(
          children: [
            Icon(Icons.schedule_rounded, color: context.gb.warn, size: 15),
            const SizedBox(width: 6),
            Expanded(
              child: Text(
                text,
                style: DT.font(
                  fontSize: 11.5,
                  fontWeight: FontWeight.w700,
                  color: context.gb.warn,
                ),
              ),
            ),
            TextButton(
              key: const ValueKey('u9-vyprseni-prihlaseni-tlacitko'),
              onPressed: () => unawaited(_prihlasit(context)),
              child: Text(l10n.u9LoginExpiresButton),
            ),
          ],
        ),
      ),
    );
  }

  Future<void> _prihlasit(BuildContext context) async {
    await context.push(kZnovuPrihlaseniRoute);
    await _nacti();
  }
}
