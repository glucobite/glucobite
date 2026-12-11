// ⭐ NEW11 / K5-2 (V2c-M, audit 2026-09-25): „hej kámo, ručně jsi mi zadal
// tolik, ale mně z historie vychází tolik → co s tím?"
//
// Když se ruční ISF a vypočtený celodenní ISF liší o víc než 25 %, server
// v odpovědi `suggest` pošle `isf_evidence.isf_manual_nesouhlas` se
// `zobrazit_dialog: true`. Appka pak JEDNOU ukáže dialog se třemi volbami:
//   • „Smazat ruční"  ⇒ PUT /profile {"isf_manual": null}
//   • „Upravit"       ⇒ otevřít pacientský profil
//   • „Nechat"        ⇒ PUT /profile {"data_source_preferences":
//                        {"isf_nesouhlas_nechat": {"rucni": X, "vypocteny": Y}}}
//                       (server pak dialog neukáže, dokud se ruční nezmění
//                        nebo se vypočtený nepohne o další > 25 %).
//
// ⛔ Jen zobrazení a volba. Výpočet dávky je celý na serveru (V2c-B); dávku
// ani vstupy tenhle soubor nemění.
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/data/remote/bolus_calculator_api_client.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/profile/profile_page.dart';

/// Volba uživatele v dialogu NEW11.
enum IsfNesouhlasVolba { smazat, upravit, nechat }

/// Uložení změny profilu (výchozí `ProfileRepository.updateProfile`).
typedef UlozProfil = Future<void> Function(Map<String, dynamic> pole);

/// „Tahle dvojice (ruční, vypočtený) už se v tomhle běhu appky ukázala."
///
/// „Jednou" (K5-2): dialog se neukazuje při každém překreslení karty ani při
/// každém dalším jídle v tomtéž běhu appky. Trvale ho vypne jen volba
/// „Nechat" (pamatuje si ji server). Jiná dvojice (nový ruční nebo vypočtený
/// posunutý tak, že server `zobrazit_dialog` pošle znovu) ⇒ jiný klíč ⇒
/// dialog se ukáže znovu.
class IsfNesouhlasRegistr {
  IsfNesouhlasRegistr._();

  static final Set<String> _ukazano = <String>{};

  static String klic(IsfManualNesouhlas n) =>
      '${n.rucni.toStringAsFixed(2)}|${n.vypocteny.toStringAsFixed(2)}';

  /// Má se dialog pro [n] ukázat? (server chce a v tomhle běhu ještě nebyl)
  static bool smiUkazat(IsfManualNesouhlas? n) =>
      n != null && n.zobrazitDialog && !_ukazano.contains(klic(n));

  static void oznacit(IsfManualNesouhlas n) => _ukazano.add(klic(n));

  /// Volba se neuložila ⇒ při dalším návrhu se zeptat znovu.
  static void odznacit(IsfManualNesouhlas n) => _ukazano.remove(klic(n));

  /// Jen pro testy.
  @visibleForTesting
  static void vymazat() => _ukazano.clear();
}

/// Tělo `PUT /profile` pro volbu (⛔ `upravit` nic neposílá ⇒ `null`).
Map<String, dynamic>? isfNesouhlasPayload(
  IsfNesouhlasVolba volba,
  IsfManualNesouhlas n,
) {
  switch (volba) {
    case IsfNesouhlasVolba.smazat:
      return <String, dynamic>{'isf_manual': null};
    case IsfNesouhlasVolba.nechat:
      return <String, dynamic>{
        'data_source_preferences': <String, dynamic>{
          n.nechatKlic: <String, dynamic>{
            'rucni': n.rucni,
            'vypocteny': n.vypocteny,
          },
        },
      };
    case IsfNesouhlasVolba.upravit:
      return null;
  }
}

/// Ukáže dialog NEW11 a vrátí volbu (`null` = zavřeno bez volby).
Future<IsfNesouhlasVolba?> ukazIsfNesouhlasDialog(
  BuildContext context,
  IsfManualNesouhlas n,
) {
  final l10n = AppLocalizations.of(context)!;
  return showDialog<IsfNesouhlasVolba>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('isf_nesouhlas_dialog'),
      title: Text(l10n.isfDisagreeTitle),
      content: Text(n.popis),
      actions: [
        TextButton(
          key: const Key('isf_nesouhlas_smazat'),
          onPressed: () => Navigator.pop(ctx, IsfNesouhlasVolba.smazat),
          child: Text(l10n.isfDisagreeDeleteManual),
        ),
        TextButton(
          key: const Key('isf_nesouhlas_upravit'),
          onPressed: () => Navigator.pop(ctx, IsfNesouhlasVolba.upravit),
          child: Text(l10n.isfDisagreeEdit),
        ),
        FilledButton(
          key: const Key('isf_nesouhlas_nechat'),
          onPressed: () => Navigator.pop(ctx, IsfNesouhlasVolba.nechat),
          child: Text(l10n.isfDisagreeKeep),
        ),
      ],
    ),
  );
}

/// Hlídač na kartě návrhu: když server chce dialog NEW11 a v tomhle běhu se
/// pro tu dvojici ještě neukázal, ukáže ho (po vykreslení) a provede volbu.
class IsfNesouhlasHlidac extends StatefulWidget {
  const IsfNesouhlasHlidac({
    super.key,
    required this.nesouhlas,
    required this.child,
    this.ulozProfil,
    this.otevritProfil,
    this.poUprave,
  });

  /// `isf_evidence.isf_manual_nesouhlas` z návrhu (`null` = nic).
  final IsfManualNesouhlas? nesouhlas;
  final Widget child;

  /// Uložení profilu (testy; výchozí `ProfileRepository.updateProfile`).
  final UlozProfil? ulozProfil;

  /// Otevření profilu (testy; výchozí `ProfilePage` nad kartou).
  final Future<void> Function(BuildContext context)? otevritProfil;

  /// Po návratu z profilu (karta přepočítá návrh s novými hodnotami).
  final VoidCallback? poUprave;

  @override
  State<IsfNesouhlasHlidac> createState() => _IsfNesouhlasHlidacState();
}

class _IsfNesouhlasHlidacState extends State<IsfNesouhlasHlidac> {
  @override
  void initState() {
    super.initState();
    _naplanovat();
  }

  @override
  void didUpdateWidget(covariant IsfNesouhlasHlidac oldWidget) {
    super.didUpdateWidget(oldWidget);
    _naplanovat();
  }

  void _naplanovat() {
    final n = widget.nesouhlas;
    if (!IsfNesouhlasRegistr.smiUkazat(n)) return;
    // Označit HNED (ne až po zavření) — další překreslení karty v témže
    // snímku nesmí naplánovat druhý dialog.
    IsfNesouhlasRegistr.oznacit(n!);
    WidgetsBinding.instance.addPostFrameCallback((_) => _ukazat(n));
  }

  Future<void> _ukazat(IsfManualNesouhlas n) async {
    if (!mounted) return;
    final volba = await ukazIsfNesouhlasDialog(context, n);
    if (volba == null || !mounted) return;
    if (volba == IsfNesouhlasVolba.upravit) {
      final otevrit = widget.otevritProfil ?? _otevritProfil;
      await otevrit(context);
      if (!mounted) return;
      widget.poUprave?.call();
      return;
    }
    final payload = isfNesouhlasPayload(volba, n);
    if (payload == null) return;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final l10n = AppLocalizations.of(context)!;
    try {
      await (widget.ulozProfil ?? _ulozProfil)(payload);
      messenger?.showSnackBar(
        SnackBar(
          content: Text(
            volba == IsfNesouhlasVolba.smazat
                ? l10n.isfDisagreeDeleted
                : l10n.isfDisagreeKept,
          ),
        ),
      );
    } catch (e) {
      debugPrint('[IsfNesouhlas] uložení profilu selhalo: $e');
      IsfNesouhlasRegistr.odznacit(n);
      messenger?.showSnackBar(
        SnackBar(
          content: Text(l10n.isfDisagreeSaveFailed),
        ),
      );
    }
  }

  static Future<void> _ulozProfil(Map<String, dynamic> pole) async {
    await GetIt.instance<ProfileRepository>().updateProfile(pole);
  }

  static Future<void> _otevritProfil(BuildContext context) {
    // Nad kartu (stejný navigátor jako spodní list) — po návratu je karta
    // pořád otevřená a jídlo rozepsané.
    return Navigator.of(context).push<void>(
      MaterialPageRoute<void>(builder: (_) => const ProfilePage()),
    );
  }

  @override
  Widget build(BuildContext context) => widget.child;
}
