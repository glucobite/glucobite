import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

// ⭐ Q11 i) (V2b-M1, MU01): otázka „v telefonu X, na serveru Y — co platí?".
//
// PROČ: dřív detail jídla úpravu katalogu (knedlík 20 → 30 g) uložil jen
// v telefonu a pull ji přepsal serverovou. Nově jdou úpravy frontou — ale
// u STARÝCH položek nejde poznat, jestli v telefonu leží neodeslaná úprava,
// nebo se mezitím změnil server. Majitel rozhodl (Q11 i): jednou porovnat
// telefon × server a při rozdílu se ZEPTAT. ⛔ Nic se nerozhoduje potichu.
//
// Sync běží na pozadí, kde se není koho zeptat ⇒ rozdíl jen odloží
// (`SyncService.nacistRozdilyKatalogu`) a otázku položí tahle obrazovka.
// Zavření bez volby = „rozhodnu později" (rozdíl čeká, server ho
// nepřepíše).

/// Volba v dialogu.
enum VolbaRozdiluKatalogu { telefon, server }

/// Popisek pole katalogu.
String popisPoleKatalogu(String pole, AppLocalizations l10n) => switch (pole) {
      'name' => l10n.catalogDiffFieldName,
      'carbs_grams' => l10n.catalogDiffFieldCarbs,
      'default_portion_value' => l10n.mealsCatalogDefaultPortion,
      'default_portion_unit' => l10n.mealsCatalogUnit,
      'is_favorite' => l10n.favorites,
      _ => pole,
    };

/// Hodnota pole pro člověka.
String hodnotaPoleKatalogu(
  String pole,
  Object? hodnota,
  AppLocalizations l10n,
) {
  if (hodnota == null) {
    return pole == 'carbs_grams' ? l10n.catalogDiffUnknown : '—';
  }
  if (hodnota is bool) {
    return hodnota ? l10n.catalogDiffYes : l10n.catalogDiffNo;
  }
  if (hodnota is num) {
    final cislo = hodnota == hodnota.roundToDouble()
        ? hodnota.toStringAsFixed(0)
        : hodnota.toString().replaceAll('.', ',');
    return pole == 'carbs_grams' ? '$cislo g' : cislo;
  }
  return '$hodnota';
}

/// Řádky rozdílu: „Sacharidy: v telefonu 30 g, na serveru 20 g".
List<String> radkyRozdiluKatalogu(
  RozdilKatalogu rozdil,
  AppLocalizations l10n,
) =>
    [
      for (final pole in rozdil.lisiciSePole)
        l10n.catalogDiffRow(
          popisPoleKatalogu(pole, l10n),
          hodnotaPoleKatalogu(pole, rozdil.telefon[pole], l10n),
          hodnotaPoleKatalogu(pole, rozdil.server[pole], l10n),
        ),
    ];

bool _ptamSe = false;

/// Projde čekající rozdíly (volitelně jen položky [jenJidlo]) a u každého
/// se zeptá. Vrací `true`, když uživatel aspoň jeden rozhodl (volající si
/// pak znovu načte data). Dialogy se nestohují.
Future<bool> zeptatSeNaRozdilyKatalogu(
  BuildContext context, {
  AppDatabase? db,
  int? jenJidlo,
}) async {
  if (_ptamSe) return false;
  final databaze = db ?? GetIt.instance<AppDatabase>();
  _ptamSe = true;
  var rozhodnuto = false;
  var platiTelefon = false;
  try {
    final rozdily = await SyncService.nacistRozdilyKatalogu(
      databaze,
      jenJidlo: jenJidlo,
    );
    for (final rozdil in rozdily) {
      if (!context.mounted) break;
      final volba = await showDialog<VolbaRozdiluKatalogu>(
        context: context,
        builder: (ctx) => KatalogRozdilDialog(rozdil: rozdil),
      );
      if (volba == null) break; // rozhodnu později — nic se nemění
      await SyncService.vyresitRozdilKatalogu(
        databaze,
        rozdil,
        platiTelefon: volba == VolbaRozdiluKatalogu.telefon,
      );
      rozhodnuto = true;
      if (volba == VolbaRozdiluKatalogu.telefon) platiTelefon = true;
    }
  } finally {
    _ptamSe = false;
  }
  // „Platí telefon" ⇒ úprava je ve frontě; online ji hned odeslat.
  if (platiTelefon && GetIt.instance.isRegistered<SyncService>()) {
    unawaited(
      GetIt.instance<SyncService>().sync().then<void>(
            (_) {},
            onError: (Object e) => debugPrint('[Katalog] sync: $e'),
          ),
    );
  }
  return rozhodnuto;
}

/// Dialog jednoho rozdílu. Vrací [VolbaRozdiluKatalogu] nebo `null`
/// (= rozhodnu později).
class KatalogRozdilDialog extends StatelessWidget {
  const KatalogRozdilDialog({super.key, required this.rozdil});

  final RozdilKatalogu rozdil;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      key: const Key('katalog_rozdil_dialog'),
      title: Text(l10n.catalogDiffTitle(rozdil.nazev)),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.catalogDiffBody),
            const SizedBox(height: 12),
            for (final radek in radkyRozdiluKatalogu(rozdil, l10n))
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text(
                  radek,
                  style: const TextStyle(fontWeight: FontWeight.w600),
                ),
              ),
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(l10n.catalogDiffDecideLater),
        ),
        TextButton(
          key: const Key('katalog_rozdil_server'),
          onPressed: () => Navigator.pop(context, VolbaRozdiluKatalogu.server),
          child: Text(l10n.catalogDiffServerWins),
        ),
        FilledButton(
          key: const Key('katalog_rozdil_telefon'),
          onPressed: () =>
              Navigator.pop(context, VolbaRozdiluKatalogu.telefon),
          child: Text(l10n.catalogDiffPhoneWins),
        ),
      ],
    );
  }
}
