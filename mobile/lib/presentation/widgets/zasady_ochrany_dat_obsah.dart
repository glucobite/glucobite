import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:intl/intl.dart';

import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/zasady_ochrany_dat_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Otevře dialog „Zásady ochrany osobních údajů" (Nastavení).
Future<void> ukazZasadyOchranyDat(BuildContext context) {
  final l10n = AppLocalizations.of(context)!;
  return showDialog<void>(
    context: context,
    builder: (ctx) => AlertDialog(
      title: Text(l10n.aboutPrivacyPolicy),
      content: const SingleChildScrollView(child: ZasadyOchranyDatObsah()),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(ctx),
          child: Text(MaterialLocalizations.of(ctx).closeButtonLabel),
        ),
      ],
    ),
  );
}

/// ⭐ Zásady ochrany dat ze serveru (`GET /api/v1/app/privacy?lang=`).
/// Načítání ⇒ indikátor; chyba / starší server ⇒ viditelná příčina (DK11)
/// + krátký obecný text `privacyPolicyText` + „Zkusit znovu".
class ZasadyOchranyDatObsah extends StatefulWidget {
  const ZasadyOchranyDatObsah({super.key, this.nacti});

  /// Pro testy; jinak [ZasadyOchranyDatApiClient] nad sdíleným Dio.
  final Future<ZasadyVysledek> Function(String languageCode)? nacti;

  @override
  State<ZasadyOchranyDatObsah> createState() => _ZasadyOchranyDatObsahState();
}

class _ZasadyOchranyDatObsahState extends State<ZasadyOchranyDatObsah> {
  ZasadyVysledek? _vysledek;
  bool _spusteno = false;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    if (!_spusteno) {
      _spusteno = true;
      _nacti();
    }
  }

  Future<void> _nacti() async {
    if (_vysledek != null) setState(() => _vysledek = null);
    final jazyk = Localizations.localeOf(context).languageCode;
    ZasadyVysledek v;
    try {
      final vlastni = widget.nacti;
      if (vlastni != null) {
        v = await vlastni(jazyk);
      } else if (GetIt.instance.isRegistered<ApiClient>()) {
        v = await ZasadyOchranyDatApiClient(
          dio: GetIt.instance<ApiClient>().dio,
        ).nacti(jazyk);
      } else {
        v = const ZasadyVysledek(ZasadyStav.nedostupne);
      }
    } catch (_) {
      v = const ZasadyVysledek(ZasadyStav.nedostupne);
    }
    if (mounted) setState(() => _vysledek = v);
  }

  String _datum(String surove, String localeName) {
    final d = DateTime.tryParse(surove);
    if (d == null) return surove;
    try {
      return DateFormat.yMMMd(localeName).format(d);
    } catch (_) {
      return surove;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final v = _vysledek;

    if (v == null) {
      return Row(
        key: const Key('zasady_nacitani'),
        children: [
          const SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
          const SizedBox(width: 12),
          Expanded(child: Text(l10n.privacyLoading)),
        ],
      );
    }

    final z = v.zasady;
    if (v.stav != ZasadyStav.nacteno || z == null) {
      return Column(
        key: const Key('zasady_zaloha'),
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: [
          Text(
            v.stav == ZasadyStav.serverNeposkytuje
                ? l10n.privacyErrorNotProvided
                : l10n.privacyErrorUnavailable,
            key: const Key('zasady_chyba'),
            style: theme.textTheme.bodyMedium?.copyWith(
              color: theme.colorScheme.error,
              fontWeight: FontWeight.w600,
            ),
          ),
          const SizedBox(height: 12),
          Text(l10n.privacyPolicyText),
          const SizedBox(height: 8),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              key: const Key('zasady_znovu'),
              onPressed: _nacti,
              icon: const Icon(Icons.refresh),
              label: Text(l10n.privacyRetry),
            ),
          ),
        ],
      );
    }

    return Column(
      key: const Key('zasady_nacteno'),
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Text(z.nazev, style: theme.textTheme.titleMedium),
        const SizedBox(height: 4),
        Text(
          l10n.privacyVersionUpdated(
            z.verze,
            _datum(z.aktualizovano, l10n.localeName),
          ),
          style: theme.textTheme.bodySmall,
        ),
        for (final s in z.sekce) ...[
          const SizedBox(height: 12),
          if (s.nadpis.isNotEmpty)
            Text(
              s.nadpis,
              style: theme.textTheme.bodyLarge
                  ?.copyWith(fontWeight: FontWeight.w600),
            ),
          if (s.text.isNotEmpty) Text(s.text),
        ],
        if (z.spravceJmeno != null || z.spravceEmail != null) ...[
          const SizedBox(height: 16),
          Text(
            l10n.privacyController,
            style: theme.textTheme.bodyLarge
                ?.copyWith(fontWeight: FontWeight.w600),
          ),
          if (z.spravceJmeno != null) SelectableText(z.spravceJmeno!),
          if (z.spravceEmail != null) SelectableText(z.spravceEmail!),
        ],
      ],
    );
  }
}
