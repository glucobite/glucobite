import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_dokumenty_page.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/darovani_state.dart';
import 'package:mobile/presentation/pages/darovani/widgets/kategorie_prepinace.dart';
import 'package:mobile/presentation/pages/darovani/widgets/kontakt_volby.dart';

/// F9 — stránka „Darování dat" (Nastavení → Darovat data pro výzkum).
///
/// Stav (zapnuto / vypnuto / proč — DK11), pauza, poslední a další balíček,
/// seznam balíčků (stáhnout a sdílet, náhled, smazat), změna kategorií,
/// odvolání. ⛔ Nic z toho nesahá na alarmy ani výpočet dávky — darování
/// ⛔ nikdy za zámkem alarmu a alarm ⛔ nikdy za zámkem darování.
class DarovaniPage extends StatelessWidget {
  const DarovaniPage({super.key, this.vytvorCubit});

  /// Pro testy. `null` ⇒ cubit nad `getIt<DonationApiClient>()`.
  final DarovaniCubit Function()? vytvorCubit;

  /// Cesta průvodce (`app_router.dart`).
  static const String cestaPruvodce = '/donation/pruvodce';

  @override
  Widget build(BuildContext context) {
    return BlocProvider<DarovaniCubit>(
      create: (_) {
        final c = vytvorCubit?.call() ??
            DarovaniCubit(api: getIt<DonationApiClient>());
        c.nacti();
        return c;
      },
      child: const _DarovaniView(),
    );
  }
}

class _DarovaniView extends StatelessWidget {
  const _DarovaniView();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Scaffold(
      appBar: AppBar(
        title: Text(l10n.f9StavNadpis),
        actions: [
          // F9-S: návrhy dokumentů — vidět vždy (i při vypnutém darování
          // nebo chybě stavu).
          IconButton(
            key: const Key('f9_dokumenty'),
            tooltip: l10n.f9DokumentyTlacitko,
            icon: const Icon(Icons.description_outlined),
            onPressed: () => otevritDokumentyDarovani(
              context,
              context.read<DarovaniCubit>().api,
            ),
          ),
          IconButton(
            key: const Key('f9_obnovit'),
            tooltip: l10n.f9Obnovit,
            icon: const Icon(Icons.refresh),
            onPressed: () => context.read<DarovaniCubit>().nacti(),
          ),
        ],
      ),
      body: BlocBuilder<DarovaniCubit, DarovaniState>(
        builder: (context, state) {
          if (state.faze == DarovaniFaze.nacitani && state.status == null) {
            return const Center(child: CircularProgressIndicator());
          }
          if (state.faze == DarovaniFaze.chyba || state.status == null) {
            return _Chyba(kod: state.kodChyby);
          }
          return _Obsah(state: state, status: state.status!);
        },
      ),
    );
  }
}

class _Chyba extends StatelessWidget {
  const _Chyba({required this.kod});

  final String? kod;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(textDuvodu(l10n, kod), key: const Key('f9_stav_chyba')),
        const SizedBox(height: 16),
        OutlinedButton(
          onPressed: () => context.read<DarovaniCubit>().nacti(),
          child: Text(l10n.f9ZkusitZnovu),
        ),
      ],
    );
  }
}

class _Obsah extends StatelessWidget {
  const _Obsah({required this.state, required this.status});

  final DarovaniState state;
  final DonationStatus status;

  void _snack(BuildContext context, String text) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _otevritPruvodce(BuildContext context) async {
    final cubit = context.read<DarovaniCubit>();
    await context.push<bool>(DarovaniPage.cestaPruvodce);
    await cubit.nacti();
  }

  Future<void> _zobrazitKod(BuildContext context, AppLocalizations l10n) async {
    final kod = await context.read<DarovaniCubit>().kodZTelefonu();
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.f9KodNadpis),
        content: SelectableText(
          kod ?? l10n.f9KodNacistChyba,
          key: const Key('f9_kod_z_telefonu'),
          style: const TextStyle(fontFamily: 'monospace', fontSize: 18),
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

  Future<void> _pozastavit(BuildContext context, AppLocalizations l10n) async {
    final v = await context.read<DarovaniCubit>().pozastavit();
    if (!v.jeOk && context.mounted) {
      _snack(context, l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby)));
    }
  }

  Future<void> _vytvoritTed(BuildContext context, AppLocalizations l10n) async {
    final v = await context.read<DarovaniCubit>().vytvoritTed();
    if (!context.mounted) return;
    _snack(
      context,
      v.jeOk
          ? l10n.f9VytvoritTedSpusteno
          : l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby)),
    );
  }

  Future<void> _odvolat(BuildContext context, AppLocalizations l10n) async {
    final cubit = context.read<DarovaniCubit>();
    final ano = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.f9OdvolatDialogNadpis),
        content: SingleChildScrollView(child: Text(l10n.f9OdvolatDialogText)),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.f9Zrusit),
          ),
          FilledButton(
            key: const Key('f9_odvolat_potvrdit'),
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.f9OdvolatPotvrdit),
          ),
        ],
      ),
    );
    if (ano != true) return;
    // Schránku si zapamatovat PŘED odvoláním (stav se po něm načte znovu).
    final schranka = status.dropboxConfigured ?? false;
    final v = await cubit.odvolat();
    if (!context.mounted) return;
    final r = v.hodnota;
    if (!v.jeOk || r == null) {
      _snack(context, l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby)));
      return;
    }
    await showDialog<void>(
      context: context,
      builder: (ctx) =>
          _OdvolanoDialog(vysledek: r, cubit: cubit, schranka: schranka),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final jazyk = Localizations.localeOf(context).languageCode;
    final scheme = Theme.of(context).colorScheme;
    final busy = state.pracuje;
    final posledni =
        status.lastPackage?.createdAt ?? status.settings.lastPackageAt;
    final dalsi = status.nextDueAt ?? status.settings.nextDueAt;
    final kod = status.reasonCode;
    final ukazDuvod = !status.available || (kod != null && kod != 'ok');
    final lzeOdvolat = status.enabled ||
        (status.identityExists ?? false) ||
        (status.consentGranted ?? false);

    final String nadpisStavu;
    final IconData ikona;
    if (!status.available) {
      nadpisStavu = l10n.f9StavNedostupne;
      ikona = Icons.hourglass_empty;
    } else if (status.enabled) {
      nadpisStavu = l10n.f9StavZapnuto;
      ikona = Icons.volunteer_activism;
    } else {
      nadpisStavu = l10n.f9StavVypnuto;
      ikona = Icons.volunteer_activism_outlined;
    }

    return RefreshIndicator(
      onRefresh: () => context.read<DarovaniCubit>().nacti(),
      child: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Card(
            key: const Key('f9_karta_stavu'),
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(ikona, color: scheme.primary),
                      const SizedBox(width: 8),
                      Expanded(
                        child: Text(
                          nadpisStavu,
                          key: const Key('f9_stav_nadpis'),
                          style: Theme.of(context).textTheme.titleMedium,
                        ),
                      ),
                    ],
                  ),
                  if (ukazDuvod) ...[
                    const SizedBox(height: 8),
                    Text(
                      l10n.f9StavDuvod(textDuvodu(l10n, kod)),
                      key: const Key('f9_stav_duvod'),
                    ),
                  ],
                  if (status.recipientsOverriddenByEnv) ...[
                    const SizedBox(height: 8),
                    Text(
                      l10n.f9PrijemcePrepsan,
                      style: TextStyle(color: scheme.error),
                    ),
                  ],
                  const SizedBox(height: 8),
                  Text(
                    posledni != null
                        ? l10n.f9PosledniBalicek(formatDatum(posledni, jazyk))
                        : l10n.f9PosledniBalicekZadny,
                  ),
                  if (status.enabled)
                    Text(
                      dalsi != null
                          ? l10n.f9DalsiBalicek(formatDatum(dalsi, jazyk))
                          : l10n.f9DalsiBalicekNevime,
                    ),
                  // F9-S: přijímací schránka (DK11 — vždy říct, jak to je).
                  if (status.odesilaAutomaticky) ...[
                    const SizedBox(height: 8),
                    Text(
                      l10n.f9SchrankaAutomaticky,
                      key: const Key('f9_schranka_auto'),
                    ),
                    Text(
                      status.lastSentAt != null
                          ? l10n.f9PosledniOdeslani(
                              formatDatum(status.lastSentAt!, jazyk),
                            )
                          : l10n.f9ZatimNeodeslano,
                      key: const Key('f9_posledni_odeslani'),
                    ),
                  ] else if (status.dropboxConfigured == false) ...[
                    const SizedBox(height: 8),
                    Text(
                      l10n.f9SchrankaNenastavena,
                      key: const Key('f9_schranka_nenastavena'),
                    ),
                  ] else if (status.dropboxConfigured == null &&
                      state.balicky.any((p) => p.jePripraven)) ...[
                    const SizedBox(height: 8),
                    Text(
                      l10n.f9SchrankaServerNeumi,
                      key: const Key('f9_schranka_neumi'),
                    ),
                  ],
                  // F9-S doplněk: volitelné „neanonymní" volby — vidět,
                  // když jsou zapnuté (změna přes „Změnit kategorie").
                  if (status.settings.contactOptIn == true)
                    Text(
                      l10n.f9KontaktStav(status.settings.contactEmail ?? '?'),
                      key: const Key('f9_kontakt_stav'),
                    ),
                  if (status.settings.shareHousehold == true)
                    Text(
                      l10n.f9DomacnostStav,
                      key: const Key('f9_domacnost_stav'),
                    ),
                  if (state.kodVTelefonu) ...[
                    Text(l10n.f9KodVTelefonu),
                    Align(
                      alignment: Alignment.centerLeft,
                      child: TextButton.icon(
                        key: const Key('f9_kod_zobrazit'),
                        onPressed: () => _zobrazitKod(context, l10n),
                        icon: const Icon(Icons.visibility_outlined),
                        label: Text(l10n.f9KodZobrazit),
                      ),
                    ),
                  ],
                ],
              ),
            ),
          ),
          const SizedBox(height: 8),
          if (status.enabled)
            SwitchListTile(
              key: const Key('f9_pauza'),
              value: true,
              title: Text(l10n.f9PauzaPrepinac),
              subtitle: Text(l10n.f9PauzaPopis),
              onChanged: busy ? null : (_) => _pozastavit(context, l10n),
            )
          else
            FilledButton.icon(
              key: const Key('f9_zapnout_darovani'),
              // ⭐ Nedostupné ⇒ šedé tlačítko; důvod je v kartě nad ním.
              onPressed: status.available && !busy
                  ? () => _otevritPruvodce(context)
                  : null,
              icon: const Icon(Icons.volunteer_activism_outlined),
              label: Text(l10n.f9TlacitkoZapnout),
            ),
          if (status.enabled) ...[
            const SizedBox(height: 8),
            OutlinedButton.icon(
              key: const Key('f9_vytvorit_ted'),
              onPressed: status.available && !busy
                  ? () => _vytvoritTed(context, l10n)
                  : null,
              icon: const Icon(Icons.inventory_2_outlined),
              label: Text(l10n.f9VytvoritTed),
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              key: const Key('f9_zmenit_kategorie'),
              onPressed: busy
                  ? null
                  : () => Navigator.of(context).push<void>(
                        MaterialPageRoute<void>(
                          builder: (_) => BlocProvider.value(
                            value: context.read<DarovaniCubit>(),
                            child: _ZmenaNastaveniPage(status: status),
                          ),
                        ),
                      ),
              icon: const Icon(Icons.tune),
              label: Text(l10n.f9ZmenitKategorie),
            ),
          ],
          const SizedBox(height: 16),
          Text(
            l10n.f9BalickySeznamNadpis,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 4),
          if (state.balicky.isEmpty) Text(l10n.f9BalickyZadne),
          for (final p in state.balicky)
            _BalicekKarta(
              balicek: p,
              busy: busy,
              jazyk: jazyk,
              schranka: status.dropboxConfigured ?? false,
            ),
          if (lzeOdvolat) ...[
            const SizedBox(height: 24),
            OutlinedButton.icon(
              key: const Key('f9_odvolat'),
              style: OutlinedButton.styleFrom(foregroundColor: scheme.error),
              onPressed: busy ? null : () => _odvolat(context, l10n),
              icon: const Icon(Icons.undo),
              label: Text(l10n.f9OdvolatTlacitko),
            ),
          ],
        ],
      ),
    );
  }
}

/// Období balíčku: server posílá ISO čas (posunutý kvůli soukromí) ⇒
/// ukázat jen datum; nečitelné ⇒ původní text, chybějící ⇒ „?".
String _datumObdobi(String? iso, String jazyk) {
  if (iso == null) return '?';
  final d = DateTime.tryParse(iso);
  return d == null ? iso : formatDatum(d, jazyk);
}

class _BalicekKarta extends StatelessWidget {
  const _BalicekKarta({
    required this.balicek,
    required this.busy,
    required this.jazyk,
    this.schranka = false,
  });

  final DonationPackage balicek;
  final bool busy;
  final String jazyk;

  /// F9-S: server má nastavenou přijímací schránku (`dropbox_configured`).
  /// `false` i u staršího serveru ⇒ tlačítko „Odeslat teď" se neukáže.
  final bool schranka;

  Future<void> _odeslat(BuildContext context, AppLocalizations l10n) async {
    final cubit = context.read<DarovaniCubit>();
    final messenger = ScaffoldMessenger.of(context);
    if (!balicek.jeOdvolani) {
      final ano = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          key: const Key('f9_odeslat_dialog'),
          title: Text(l10n.f9SchrankaDialogNadpis),
          content:
              SingleChildScrollView(child: Text(l10n.f9SchrankaDialogText)),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.f9Zrusit),
            ),
            FilledButton(
              key: const Key('f9_odeslat_potvrdit'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.f9SchrankaDialogPotvrdit),
            ),
          ],
        ),
      );
      if (ano != true) return;
    }
    final String text;
    if (balicek.jeOdvolani) {
      final v = await cubit.odeslatOdvolani();
      final r = v.hodnota;
      text = v.jeOk && r != null
          ? textOdeslaniOdvolani(l10n, r)
          : l10n.f9OdvolaniOdeslaniChyba(textDuvodu(l10n, v.kodChyby));
    } else {
      final v = await cubit.odeslatBalicek(balicek);
      final r = v.hodnota;
      text = v.jeOk && r != null
          ? textOdeslani(l10n, r)
          : l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby));
    }
    messenger.showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _sdilet(BuildContext context, AppLocalizations l10n) async {
    final v = await context.read<DarovaniCubit>().stahnoutASdilet(balicek);
    if (!v.jeOk && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby))),
        ),
      );
    }
  }

  Future<void> _nahled(BuildContext context, AppLocalizations l10n) async {
    final v = await context.read<DarovaniCubit>().nahledBalicku(balicek);
    if (!context.mounted) return;
    await showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.f9BalicekNahled),
        content: SingleChildScrollView(
          child: SelectableText(
            v.jeOk
                ? (v.hodnota ?? '')
                : l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby)),
            style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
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

  Future<void> _smazat(BuildContext context, AppLocalizations l10n) async {
    final cubit = context.read<DarovaniCubit>();
    final ano = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        content: Text(l10n.f9BalicekSmazatPotvrzeni),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.f9Zrusit),
          ),
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.f9BalicekSmazat),
          ),
        ],
      ),
    );
    if (ano != true) return;
    final v = await cubit.smazatBalicek(balicek);
    if (!v.jeOk && context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby))),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final p = balicek;
    final radky = <String>[
      textStavuBalicku(l10n, p.status),
      if (p.createdAt != null)
        l10n.f9BalicekVytvoren(formatDatum(p.createdAt!, jazyk)),
      if (p.periodFrom != null || p.periodTo != null)
        l10n.f9BalicekObdobi(
          _datumObdobi(p.periodFrom, jazyk),
          _datumObdobi(p.periodTo, jazyk),
        ),
      if (p.sizeBytes != null)
        l10n.f9BalicekVelikost(formatVelikost(p.sizeBytes!, jazyk)),
      if (p.downloadedAt != null)
        l10n.f9BalicekStazen(formatDatum(p.downloadedAt!, jazyk)),
      if (p.sentAt != null)
        l10n.f9BalicekOdeslan(formatDatum(p.sentAt!, jazyk)),
      // Majitel 13. 11. 2026: po odeslání je balíček jen ve schránce výzkumu
      // (server ho smazal) ⇒ říct to, místo tlačítek, která nemůžou fungovat.
      if (p.status == 'sent' && !p.jeOdvolani)
        l10n.f9BalicekOdeslanNaServeruNeni,
      // ⭐ DK11: nepovedené odeslání do schránky říká proč.
      if (p.sentAt == null && p.sendError != null)
        l10n.f9BalicekOdeslaniChyba(textDuvodu(l10n, p.sendError)),
      // ⭐ DK11: nepovedený / smazaný balíček říká proč.
      if (p.status == 'failed' ||
          p.status == 'deleted' ||
          (p.reasonCode != null && p.reasonCode != 'ok'))
        l10n.f9StavDuvod(textDuvodu(l10n, p.reasonCode)),
    ];
    final aktivni =
        p.status == 'ready' || p.status == 'sent' || p.status == 'failed';
    return Card(
      key: Key('f9_balicek_${p.id}'),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              p.jeOdvolani
                  ? l10n.f9BalicekDruhOdvolani
                  : l10n.f9BalicekDruhData,
              style: Theme.of(context).textTheme.titleSmall,
            ),
            for (final r in radky) Text(r),
            if (aktivni)
              Wrap(
                spacing: 4,
                children: [
                  if (p.jeKeStazeni)
                    TextButton.icon(
                      onPressed: busy ? null : () => _sdilet(context, l10n),
                      icon: const Icon(Icons.share),
                      label: Text(l10n.f9BalicekSdilet),
                    ),
                  if (p.jeKeStazeni && !p.jeOdvolani)
                    TextButton(
                      onPressed: busy ? null : () => _nahled(context, l10n),
                      child: Text(l10n.f9BalicekNahled),
                    ),
                  // F9-S: vedlejší „Odeslat teď" / znovu po chybě — jen
                  // u připraveného, ještě neodeslaného balíčku a jen když
                  // server schránku má (⛔ starší server ⇒ nic).
                  if (schranka && p.jePripraven && !p.jeOdeslan)
                    TextButton.icon(
                      key: Key('f9_odeslat_${p.id}'),
                      onPressed: busy ? null : () => _odeslat(context, l10n),
                      icon: const Icon(Icons.outbox_outlined),
                      label: Text(
                        p.jeOdvolani
                            ? l10n.f9OdvolaniOdeslatDoSchranky
                            : l10n.f9SchrankaOdeslat,
                      ),
                    ),
                  // Odeslaný balíček na serveru už není ⇒ „Smazat" by nic
                  // nesmazalo (data ze schránky maže jen odvolání).
                  if (p.status != 'sent')
                    TextButton(
                      onPressed: busy ? null : () => _smazat(context, l10n),
                      child: Text(l10n.f9BalicekSmazat),
                    ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}

/// Po odvolání: sdílet `.gbrevoke`, nebo (bez příjemců) ukázat údaje
/// k ručnímu odeslání. ⭐ DK11 — vždy říct, co se stalo.
class _OdvolanoDialog extends StatelessWidget {
  const _OdvolanoDialog({
    required this.vysledek,
    required this.cubit,
    this.schranka = false,
  });

  final DonationRevokeResult vysledek;
  final DarovaniCubit cubit;

  /// F9-S: server má přijímací schránku ⇒ nabídnout „Odeslat odvolání do
  /// schránky" (jinak dál jen sdílení souboru).
  final bool schranka;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final balicek = vysledek.revocationPackage;
    final pocet = vysledek.deletedPackages;
    final lzeSdilet = balicek != null && balicek.jePripraven;
    return AlertDialog(
      key: const Key('f9_odvolano_dialog'),
      title: Text(l10n.f9OdvolatTlacitko),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              pocet != null
                  ? l10n.f9OdvolanoHotovo(pocet)
                  : l10n.f9OdvolanoHotovoBezPoctu,
            ),
            if (!lzeSdilet) ...[
              const SizedBox(height: 12),
              Text(l10n.f9OdvolaniRucne, key: const Key('f9_odvolani_rucne')),
              if (balicek == null)
                Text(
                  l10n.f9StavDuvod(
                    textDuvodu(l10n, vysledek.reasonCodeIfNull),
                  ),
                ),
              const SizedBox(height: 8),
              SelectableText(
                l10n.f9OdvolaniDonorId(vysledek.donorId ?? '?'),
                style: const TextStyle(fontFamily: 'monospace'),
              ),
              SelectableText(
                l10n.f9OdvolaniKod(vysledek.revocationCode ?? '?'),
                key: const Key('f9_odvolani_kod'),
                style: const TextStyle(fontFamily: 'monospace'),
              ),
            ],
          ],
        ),
      ),
      actions: [
        if (lzeSdilet && schranka)
          FilledButton.icon(
            key: const Key('f9_odvolani_do_schranky'),
            onPressed: () async {
              final v = await cubit.odeslatOdvolani();
              if (!context.mounted) return;
              final r = v.hodnota;
              ScaffoldMessenger.of(context).showSnackBar(
                SnackBar(
                  content: Text(
                    v.jeOk && r != null
                        ? textOdeslaniOdvolani(l10n, r)
                        : l10n.f9OdvolaniOdeslaniChyba(
                            textDuvodu(l10n, v.kodChyby),
                          ),
                  ),
                ),
              );
            },
            icon: const Icon(Icons.outbox_outlined),
            label: Text(l10n.f9OdvolaniOdeslatDoSchranky),
          ),
        if (lzeSdilet)
          FilledButton.icon(
            key: const Key('f9_odvolani_sdilet'),
            onPressed: () async {
              final v = await cubit.stahnoutASdilet(balicek);
              if (!context.mounted) return;
              if (!v.jeOk) {
                ScaffoldMessenger.of(context).showSnackBar(
                  SnackBar(
                    content:
                        Text(l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby))),
                  ),
                );
              }
            },
            icon: const Icon(Icons.share),
            label: Text(l10n.f9OdvolaniSdiletZpravu),
          ),
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.f9Zavrit),
        ),
      ],
    );
  }
}

/// Změna kategorií a intervalu (darování zapnuté). ⛔ Volitelné kategorie
/// se nezapínají samy — výchozí výběr = uložený stav.
class _ZmenaNastaveniPage extends StatefulWidget {
  const _ZmenaNastaveniPage({required this.status});

  final DonationStatus status;

  @override
  State<_ZmenaNastaveniPage> createState() => _ZmenaNastaveniPageState();
}

class _ZmenaNastaveniPageState extends State<_ZmenaNastaveniPage> {
  late Map<String, bool> _vyber = widget.status.vychoziVyber();
  late int _interval = widget.status.vychoziInterval;
  bool _ukladam = false;

  // F9-S doplněk: volitelný kontakt a domácnost (`null` = server neumí).
  late final bool _ukazKontakt = widget.status.settings.contactOptIn != null;
  late final bool _ukazDomacnost =
      widget.status.settings.shareHousehold != null;
  late bool _kontakt = widget.status.settings.contactOptIn ?? false;
  late String _email = widget.status.settings.contactEmail ?? '';
  late bool _domacnost = widget.status.settings.shareHousehold ?? false;

  Future<void> _ulozit(AppLocalizations l10n) async {
    setState(() => _ukladam = true);
    final v = await context.read<DarovaniCubit>().ulozitNastaveni(
          kategorie: _vyber,
          interval: _interval,
          kontakt: _ukazKontakt ? _kontakt : null,
          email: _email,
          domacnost: _ukazDomacnost ? _domacnost : null,
        );
    if (!mounted) return;
    setState(() => _ukladam = false);
    final messenger = ScaffoldMessenger.of(context);
    if (v.jeOk) {
      messenger.showSnackBar(SnackBar(content: Text(l10n.f9NastaveniUlozeno)));
      Navigator.of(context).pop();
    } else {
      messenger.showSnackBar(
        SnackBar(
          content: Text(l10n.f9ChybaAkce(textDuvodu(l10n, v.kodChyby))),
        ),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final nejaka = _vyber.values.any((v) => v) &&
        KontaktVolby.emailOk(kontakt: _kontakt && _ukazKontakt, email: _email);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.f9ZmenitKategorie)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(l10n.f9KategorieUvod),
          KategoriePrepinace(
            // F9-S: `cycle` potřebuje vlastní souhlas (jen v průvodci) ⇒
            // tady jen když už je zapnutá (aby šla vypnout).
            katalog: [
              for (final c in widget.status.catalog)
                if (c.key != kDonationCycleCategory ||
                    (widget.status.settings
                            .categories[kDonationCycleCategory] ??
                        false))
                  c,
            ],
            vyber: _vyber,
            povoleno: !_ukladam,
            onZmena: (k, v) => setState(() => _vyber = {..._vyber, k: v}),
          ),
          if (!_vyber.values.any((v) => v))
            Text(
              l10n.f9KategorieAsponJedna,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          KontaktVolby(
            ukazKontakt: _ukazKontakt,
            ukazDomacnost: _ukazDomacnost,
            kontakt: _kontakt,
            email: _email,
            domacnost: _domacnost,
            povoleno: !_ukladam,
            onKontakt: (v) => setState(() => _kontakt = v),
            onEmail: (v) => setState(() => _email = v),
            onDomacnost: (v) => setState(() => _domacnost = v),
          ),
          const SizedBox(height: 16),
          Text(
            l10n.f9IntervalNadpis,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          Wrap(
            spacing: 8,
            children: [
              for (final d in kDonationIntervals)
                ChoiceChip(
                  label: Text(textIntervalu(l10n, d)),
                  selected: _interval == d,
                  onSelected:
                      _ukladam ? null : (_) => setState(() => _interval = d),
                ),
            ],
          ),
          const SizedBox(height: 16),
          FilledButton(
            onPressed: _ukladam || !nejaka ? null : () => _ulozit(l10n),
            child: Text(l10n.f9UlozitNastaveni),
          ),
        ],
      ),
    );
  }
}
