import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

/// F9-S / K-F9-1 (25. 10. 2026) — před nevratným výmazem účtu nabídnout
/// odvolání darování.
///
/// Proč: po smazání účtu server zapomene `donor_id` i odvolací kód. Data, která
/// už dostal správce výzkumu, se smažou jen po odvolání (návrh textu
/// `F9-PRAVNI-NAVRHY-2026-10-25/03-ODVOLANI-A-PRAVA.md` §2).
///
/// ⛔ Výmaz se tím NESMÍ zablokovat ani rozbít: cokoli selže (starší server
/// 404, bez sítě, timeout, výjimka) ⇒ `true` = pokračovat ve výmazu jako
/// dřív. `false` vrací JEN vědomá volba „Zpět".
/// ⛔ Žádná vazba na alarmy, notifikace ani výpočet dávky.

/// Co se o darování zjistilo před výmazem.
class ZjisteniOdvolani {
  const ZjisteniOdvolani({required this.schranka, this.odvolaciBalicek});

  /// Server má přijímací schránku (`dropbox_configured == true`).
  final bool schranka;

  /// Už odvolané, ale odvolací zpráva ještě neodešla ani se nestáhla.
  /// `null` = darování je aktivní (odvolání se teprve vytvoří).
  final DonationPackage? odvolaciBalicek;
}

/// `null` = není co nabízet (žádné darování / vše odesláno).
/// Výjimky (404, síť, timeout) propadnou volajícímu — ten je spolkne.
Future<ZjisteniOdvolani?> zjistitOdvolaniPredVymazem(
  DonationApiClient api, {
  Duration limit = const Duration(seconds: 5),
}) async {
  final status = await api.getStatus().timeout(limit);
  final schranka = status.dropboxConfigured ?? false;
  if (status.maDarovani) return ZjisteniOdvolani(schranka: schranka);
  final balicky = await api.listPackages().timeout(limit);
  for (final p in balicky) {
    if (p.jeOdvolani &&
        p.jePripraven &&
        p.sentAt == null &&
        p.downloadedAt == null) {
      return ZjisteniOdvolani(schranka: schranka, odvolaciBalicek: p);
    }
  }
  return null;
}

enum _Volba { schranka, sdilet, bez, zpet }

/// Ukáže nabídku „Nejdřív odeslat odvolání?" a provede volbu.
/// `true` = pokračovat ve výmazu, `false` = člověk dal „Zpět".
Future<bool> nabidnoutOdvolaniPredVymazem(
  BuildContext context, {
  required DonationApiClient api,
  OdvolaciKodUloziste? uloziste,
  SdileniSouboru? sdilej,
  Future<Directory> Function()? adresar,
  Duration limit = const Duration(seconds: 5),
}) async {
  final ZjisteniOdvolani? z;
  try {
    z = await zjistitOdvolaniPredVymazem(api, limit: limit);
  } catch (e) {
    debugPrint('[Darovani] stav pred vymazem nejde zjistit: ${e.runtimeType}');
    return true;
  }
  if (z == null || !context.mounted) return true;

  final cubit = DarovaniCubit(
    api: api,
    uloziste: uloziste,
    sdilej: sdilej,
    adresar: adresar,
  );
  final prubeh = _Prubeh(z.odvolaciBalicek);
  final schranka = z.schranka;
  try {
    while (true) {
      if (!context.mounted) return true;
      final volba = await showDialog<_Volba>(
        context: context,
        builder: (_) => _NabidkaDialog(schranka: schranka),
      );
      if (!context.mounted) return true;
      switch (volba) {
        case null:
        case _Volba.zpet:
          return false;
        case _Volba.bez:
          return true;
        case _Volba.schranka:
          if (await _odeslat(context, cubit, prubeh)) return true;
        case _Volba.sdilet:
          if (await _sdilet(context, cubit, prubeh)) return true;
      }
    }
  } catch (e) {
    debugPrint('[Darovani] nabidka pred vymazem selhala: ${e.runtimeType}');
    return true;
  } finally {
    unawaited(cubit.close());
  }
}

/// Co už se v nabídce stalo (⛔ odvolat dvakrát — podruhé by server už
/// identitu neměl a odvolací zprávu by nepřipravil).
class _Prubeh {
  _Prubeh(this.balicek);

  DonationPackage? balicek;
  DonationRevokeResult? odvolano;
}

/// Zajistí odvolací balíček. `null` + ukázané ruční údaje, když nejde.
/// Vrací (balíček, pokračovat?) — `pokracovat=true` = ruční údaje ukázané,
/// dál nemá smysl nic zkoušet.
Future<(DonationPackage?, bool)> _zajistiBalicek(
  BuildContext context,
  DarovaniCubit cubit,
  _Prubeh prubeh,
) async {
  final l10n = AppLocalizations.of(context)!;
  if (prubeh.balicek != null) return (prubeh.balicek, false);
  if (prubeh.odvolano == null) {
    final v = await cubit.odvolat();
    if (!context.mounted) return (null, true);
    if (!v.jeOk || v.hodnota == null) {
      await _chybaDialog(
        context,
        l10n.f9OdvolaniOdeslaniChyba(textDuvodu(l10n, v.kodChyby)),
        null,
      );
      return (null, false);
    }
    prubeh.odvolano = v.hodnota;
    prubeh.balicek = v.hodnota!.revocationPackage;
  }
  final b = prubeh.balicek;
  if (b == null || !b.jePripraven) {
    // Bez příjemců / nečitelné tajemství ⇒ ruční údaje (DK11).
    await _chybaDialog(
      context,
      l10n.f9OdvolaniRucne,
      prubeh.odvolano,
    );
    return (null, true);
  }
  return (b, false);
}

Future<bool> _odeslat(
  BuildContext context,
  DarovaniCubit cubit,
  _Prubeh prubeh,
) async {
  final l10n = AppLocalizations.of(context)!;
  final messenger = ScaffoldMessenger.maybeOf(context);
  final (balicek, konec) = await _zajistiBalicek(context, cubit, prubeh);
  if (balicek == null) return konec;
  final v = await cubit.odeslatOdvolani();
  if (!context.mounted) return true;
  final r = v.hodnota;
  // ⭐ 200 s `revocation: null` = zpráva NEODEŠLA ⇒ stejně jako chyba
  // (důvod + ruční údaje, nabídka znovu) — ⛔ tiché „hotovo".
  if (v.jeOk && r != null && r.odeslano) {
    messenger?.showSnackBar(
      SnackBar(content: Text(textOdeslaniOdvolani(l10n, r))),
    );
    return true;
  }
  await _chybaDialog(
    context,
    r != null
        ? textOdeslaniOdvolani(l10n, r)
        : l10n.f9OdvolaniOdeslaniChyba(textDuvodu(l10n, v.kodChyby)),
    prubeh.odvolano,
  );
  return false;
}

Future<bool> _sdilet(
  BuildContext context,
  DarovaniCubit cubit,
  _Prubeh prubeh,
) async {
  final l10n = AppLocalizations.of(context)!;
  final (balicek, konec) = await _zajistiBalicek(context, cubit, prubeh);
  if (balicek == null) return konec;
  final v = await cubit.stahnoutASdilet(balicek);
  if (!context.mounted) return true;
  if (v.jeOk) return true;
  await _chybaDialog(
    context,
    l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby)),
    prubeh.odvolano,
  );
  return false;
}

/// Chyba / ruční cesta: věta + (když je máme) označení dárce a kód.
Future<void> _chybaDialog(
  BuildContext context,
  String text,
  DonationRevokeResult? odvolano,
) {
  final l10n = AppLocalizations.of(context)!;
  return showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      key: const Key('f9_vymaz_chyba_dialog'),
      title: Text(l10n.f9VymazNadpis),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(text, key: const Key('f9_vymaz_chyba_text')),
            if (odvolano != null &&
                odvolano.revocationPackage == null &&
                odvolano.reasonCodeIfNull != null)
              Text(
                l10n.f9StavDuvod(textDuvodu(l10n, odvolano.reasonCodeIfNull)),
              ),
            if (odvolano != null) ...[
              const SizedBox(height: 8),
              SelectableText(
                l10n.f9OdvolaniDonorId(odvolano.donorId ?? '?'),
                style: const TextStyle(fontFamily: 'monospace'),
              ),
              SelectableText(
                l10n.f9OdvolaniKod(odvolano.revocationCode ?? '?'),
                key: const Key('f9_vymaz_kod'),
                style: const TextStyle(fontFamily: 'monospace'),
              ),
            ],
          ],
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(ctx).pop(),
          child: Text(l10n.f9Zavrit),
        ),
      ],
    ),
  );
}

class _NabidkaDialog extends StatelessWidget {
  const _NabidkaDialog({required this.schranka});

  final bool schranka;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    return AlertDialog(
      key: const Key('f9_vymaz_odvolani_dialog'),
      title: Text(l10n.f9VymazNadpis),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.f9VymazText),
            const SizedBox(height: 8),
            Text(l10n.f9VymazPokracovatBezPozn, style: theme.textTheme.bodySmall),
            // ⭐ RUN10 (13. 11. 2026, majitel): poznámka „Text je NÁVRH –
            // čeká na schválení advokátem" odstraněna.
          ],
        ),
      ),
      actions: [
        if (schranka)
          FilledButton(
            key: const Key('f9_vymaz_do_schranky'),
            onPressed: () => Navigator.of(context).pop(_Volba.schranka),
            child: Text(l10n.f9OdvolaniOdeslatDoSchranky),
          ),
        TextButton(
          key: const Key('f9_vymaz_sdilet'),
          onPressed: () => Navigator.of(context).pop(_Volba.sdilet),
          child: Text(l10n.f9VymazSdiletSoubor),
        ),
        TextButton(
          key: const Key('f9_vymaz_bez'),
          onPressed: () => Navigator.of(context).pop(_Volba.bez),
          child: Text(l10n.f9VymazPokracovatBez),
        ),
        TextButton(
          key: const Key('f9_vymaz_zpet'),
          onPressed: () => Navigator.of(context).pop(_Volba.zpet),
          child: Text(l10n.f9Zpet),
        ),
      ],
    );
  }
}
