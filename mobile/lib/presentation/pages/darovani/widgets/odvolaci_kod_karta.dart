import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';

/// F9 — karta s odvolacím kódem (zobrazí se v průvodci jen 1×).
///
/// Tlačítka Kopírovat / Sdílet. ⭐ Do zabezpečeného úložiště telefonu se kód
/// ukládá AUTOMATICKY hned po zapnutí (majitel 23. 10. 2026) — karta jen
/// řekne, jestli se to povedlo; „Uložit do telefonu" se ukáže jen jako
/// nový pokus po neúspěchu. ⛔ Kód se nikam neloguje.
class OdvolaciKodKarta extends StatefulWidget {
  const OdvolaciKodKarta({
    super.key,
    required this.kod,
    required this.uloziste,
    this.uzUlozeno = false,
    this.sdilejText,
  });

  final String kod;
  final OdvolaciKodUloziste uloziste;

  /// Výsledek automatického uložení po zapnutí.
  final bool uzUlozeno;

  /// Sdílení textu (v testech podvrh). `null` ⇒ systémové sdílení.
  final Future<void> Function(String text, String predmet)? sdilejText;

  @override
  State<OdvolaciKodKarta> createState() => _OdvolaciKodKartaState();
}

class _OdvolaciKodKartaState extends State<OdvolaciKodKarta> {
  late bool _ulozeno = widget.uzUlozeno;

  void _snack(String text) {
    ScaffoldMessenger.of(context).showSnackBar(SnackBar(content: Text(text)));
  }

  Future<void> _kopirovat(AppLocalizations l10n) async {
    await Clipboard.setData(ClipboardData(text: widget.kod));
    if (mounted) _snack(l10n.f9KodZkopirovan);
  }

  Future<void> _sdilet(AppLocalizations l10n) async {
    final f = widget.sdilejText;
    if (f != null) {
      await f(widget.kod, l10n.f9KodSdiletPredmet);
    } else {
      await Share.share(widget.kod, subject: l10n.f9KodSdiletPredmet);
    }
  }

  Future<void> _ulozit(AppLocalizations l10n) async {
    final ok = await widget.uloziste.uloz(widget.kod);
    if (!mounted) return;
    setState(() => _ulozeno = ok);
    _snack(ok ? l10n.f9KodUlozen : l10n.f9KodUlozitChyba);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final scheme = Theme.of(context).colorScheme;
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            SelectableText(
              widget.kod,
              key: const Key('f9_odvolaci_kod'),
              textAlign: TextAlign.center,
              style: TextStyle(
                fontFamily: 'monospace',
                fontSize: 18,
                fontWeight: FontWeight.w600,
                color: scheme.primary,
              ),
            ),
            const SizedBox(height: 12),
            Wrap(
              alignment: WrapAlignment.center,
              spacing: 8,
              runSpacing: 8,
              children: [
                OutlinedButton.icon(
                  key: const Key('f9_kod_kopirovat'),
                  onPressed: () => _kopirovat(l10n),
                  icon: const Icon(Icons.copy),
                  label: Text(l10n.f9KodKopirovat),
                ),
                OutlinedButton.icon(
                  key: const Key('f9_kod_sdilet'),
                  onPressed: () => _sdilet(l10n),
                  icon: const Icon(Icons.share),
                  label: Text(l10n.f9KodSdilet),
                ),
                if (!_ulozeno)
                  OutlinedButton.icon(
                    key: const Key('f9_kod_ulozit'),
                    onPressed: () => _ulozit(l10n),
                    icon: const Icon(Icons.lock_outline),
                    label: Text(l10n.f9KodUlozit),
                  ),
              ],
            ),
            const SizedBox(height: 8),
            Row(
              key: const Key('f9_kod_stav_ulozeni'),
              children: [
                Icon(
                  _ulozeno ? Icons.check_circle_outline : Icons.error_outline,
                  color: _ulozeno ? scheme.primary : scheme.error,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    _ulozeno ? l10n.f9KodUlozen : l10n.f9KodUlozitChyba,
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}
