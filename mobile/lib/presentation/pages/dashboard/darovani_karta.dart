import 'dart:async';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// 🔬 Karta na Přehledu „Chcete pomoci výzkumu?" (majitel 13. 11. 2026:
/// *„udělej tu kartu na Přehledu presne jak pises"*).
///
/// Pravidla (⚖️ souhlas musí být dobrovolný ⇒ žádné dotírání):
/// * ukáže se nejdřív **24 h** po prvním zobrazení Přehledu;
/// * jen když server darování nabízí (`available`) a člověk ho nemá
///   (ani zapnuté, ani odvolatelné) — ⛔ jinak nic; chyba ⇒ nic;
/// * **Zjistit víc** otevře stránku darování a počítá se jako „Teď ne";
/// * **Teď ne** ⇒ znovu nejdřív za **30 dní**, podruhé už **nikdy**;
/// * **Už se neptat** ⇒ nikdy.
/// ⭐ Karta v appce, ⛔ ne systémová notifikace (ty patří alarmům).
class DarovaniKarta extends StatefulWidget {
  const DarovaniKarta({super.key, this.ted, this.nactiStav});

  /// Testovací šev („teď"); v produkci `DateTime.now()`.
  final DateTime Function()? ted;

  /// Testovací šev pro stav darování; v produkci [DonationApiClient.getStatus].
  final Future<DonationStatus> Function()? nactiStav;

  static const klicPrvni = 'darovani_karta_prvni_prehled';
  static const klicOdlozenoDo = 'darovani_karta_odlozeno_do';
  static const klicPocetOdlozeni = 'darovani_karta_pocet_odlozeni';
  static const klicNikdy = 'darovani_karta_nikdy';

  static const zpozdeni = Duration(hours: 24);
  static const odlozeni = Duration(days: 30);

  /// Čistá logika (bez serveru): smí se karta podle času a voleb ukázat?
  static bool smiUkazat({
    required DateTime ted,
    DateTime? prvni,
    DateTime? odlozenoDo,
    bool nikdy = false,
  }) {
    if (nikdy || prvni == null) return false;
    if (ted.difference(prvni) < zpozdeni) return false;
    if (odlozenoDo != null && ted.isBefore(odlozenoDo)) return false;
    return true;
  }

  @override
  State<DarovaniKarta> createState() => _DarovaniKartaState();
}

class _DarovaniKartaState extends State<DarovaniKarta> {
  bool _ukazat = false;

  DateTime _ted() => (widget.ted ?? DateTime.now)();

  @override
  void initState() {
    super.initState();
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    var ukazat = false;
    try {
      final prefs = await SharedPreferences.getInstance();
      final ted = _ted();
      final prvniMs = prefs.getInt(DarovaniKarta.klicPrvni);
      if (prvniMs == null) {
        // První Přehled ⇒ jen si zapamatovat, kartu ukázat nejdřív za 24 h.
        await prefs.setInt(DarovaniKarta.klicPrvni, ted.millisecondsSinceEpoch);
      } else {
        final odlozenoMs = prefs.getInt(DarovaniKarta.klicOdlozenoDo);
        final podleCasu = DarovaniKarta.smiUkazat(
          ted: ted,
          prvni: DateTime.fromMillisecondsSinceEpoch(prvniMs),
          odlozenoDo: odlozenoMs == null
              ? null
              : DateTime.fromMillisecondsSinceEpoch(odlozenoMs),
          nikdy: prefs.getBool(DarovaniKarta.klicNikdy) ?? false,
        );
        if (podleCasu) {
          final stav = await (widget.nactiStav ??
              () => getIt<DonationApiClient>().getStatus())();
          ukazat = stav.available && !stav.maDarovani;
        }
      }
    } catch (_) {
      // ⛔ Nevíme ⇒ nic neukazovat.
      ukazat = false;
    }
    if (mounted && ukazat != _ukazat) setState(() => _ukazat = ukazat);
  }

  Future<void> _tedNe() async {
    setState(() => _ukazat = false);
    try {
      final prefs = await SharedPreferences.getInstance();
      final pocet = (prefs.getInt(DarovaniKarta.klicPocetOdlozeni) ?? 0) + 1;
      await prefs.setInt(DarovaniKarta.klicPocetOdlozeni, pocet);
      if (pocet >= 2) {
        await prefs.setBool(DarovaniKarta.klicNikdy, true);
      } else {
        await prefs.setInt(
          DarovaniKarta.klicOdlozenoDo,
          _ted().add(DarovaniKarta.odlozeni).millisecondsSinceEpoch,
        );
      }
    } catch (_) {
      // Uložení selhalo ⇒ karta se příště ukáže znovu; nic horšího.
    }
  }

  Future<void> _nikdy() async {
    setState(() => _ukazat = false);
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(DarovaniKarta.klicNikdy, true);
    } catch (_) {}
  }

  Future<void> _zjistitVic(BuildContext context) async {
    await _tedNe();
    if (!context.mounted) return;
    unawaited(context.push('/donation'));
  }

  @override
  Widget build(BuildContext context) {
    if (!_ukazat) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final gb = context.gb;
    return Padding(
      padding: const EdgeInsets.only(top: 8),
      child: Container(
        key: const ValueKey('darovani-karta'),
        width: double.infinity,
        padding: const EdgeInsets.fromLTRB(12, 10, 8, 4),
        decoration: BoxDecoration(
          color: gb.infoBg,
          borderRadius: BorderRadius.circular(DT.rChip),
          border: Border.all(color: gb.infoLine),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              children: [
                Icon(Icons.volunteer_activism_outlined,
                    color: gb.infoText, size: 16,),
                const SizedBox(width: 6),
                Expanded(
                  child: Text(
                    l10n.darovaniKartaTitulek,
                    style: DT.font(
                      fontSize: 13,
                      fontWeight: FontWeight.w700,
                      color: gb.infoText,
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 4),
            Text(
              l10n.darovaniKartaText,
              style: DT.font(fontSize: 12, color: gb.text2),
            ),
            Wrap(
              alignment: WrapAlignment.end,
              children: [
                TextButton(
                  key: const ValueKey('darovani-karta-nikdy'),
                  onPressed: () => unawaited(_nikdy()),
                  child: Text(l10n.darovaniKartaNikdy),
                ),
                TextButton(
                  key: const ValueKey('darovani-karta-ted-ne'),
                  onPressed: () => unawaited(_tedNe()),
                  child: Text(l10n.darovaniKartaTedNe),
                ),
                TextButton(
                  key: const ValueKey('darovani-karta-zjistit'),
                  onPressed: () => unawaited(_zjistitVic(context)),
                  child: Text(l10n.darovaniKartaZjistit),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
