import 'package:flutter/material.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// F9-S druhá vlna (25. 10. 2026) — samostatný výslovný souhlas pro
/// kategorii `cycle` (těhotenství a menstruační cyklus), účel
/// `data_donation_cycle`.
///
/// ⭐ Text je ze serveru (to, co člověk opravdu viděl). Nenačte se ⇒ věta
/// proč a tlačítko zašedlé (DK11) ⇒ kategorie zůstane vypnutá.
/// Vrací `true` jen po zaškrtnutí a potvrzení; jinak `false` / `null`.
/// ⛔ Žádná vazba na alarmy, notifikace ani výpočet dávky.
class SouhlasCyklusPage extends StatefulWidget {
  const SouhlasCyklusPage({super.key, required this.text});

  final ConsentTextEntry? text;

  @override
  State<SouhlasCyklusPage> createState() => _SouhlasCyklusPageState();
}

class _SouhlasCyklusPageState extends State<SouhlasCyklusPage> {
  bool _chk = false;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final t = widget.text;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.f9CyklusSouhlasNadpis)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (t == null)
            Text(
              l10n.f9CyklusSouhlasChybi,
              key: const Key('f9_cyklus_souhlas_chybi'),
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            )
          else ...[
            Text(t.title, style: Theme.of(context).textTheme.titleMedium),
            const SizedBox(height: 8),
            Text(t.body, key: const Key('f9_cyklus_souhlas_text')),
            const SizedBox(height: 8),
            CheckboxListTile(
              key: const Key('f9_cyklus_chk'),
              value: _chk,
              onChanged: (v) => setState(() => _chk = v ?? false),
              title: Text(l10n.f9CyklusSouhlasCheck),
              controlAffinity: ListTileControlAffinity.leading,
            ),
          ],
        ],
      ),
      bottomNavigationBar: SafeArea(
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
          child: Row(
            children: [
              TextButton(
                key: const Key('f9_cyklus_zpet'),
                onPressed: () => Navigator.of(context).pop(false),
                child: Text(l10n.f9Zpet),
              ),
              const Spacer(),
              FilledButton(
                key: const Key('f9_cyklus_souhlasim'),
                onPressed: t != null && _chk
                    ? () => Navigator.of(context).pop(true)
                    : null,
                child: Text(l10n.f9CyklusSouhlasPotvrdit),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
