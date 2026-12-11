import 'package:flutter/material.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/widgets/prosty_markdown.dart';

/// Otevře „Dokumenty k darování" nad [api] (stránka darování
/// i průvodce u souhlasu).
Future<void> otevritDokumentyDarovani(
  BuildContext context,
  DonationApiClient api,
) =>
    Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => DarovaniDokumentyPage(nacti: api.getDocuments),
      ),
    );

/// F9-S — „Dokumenty k darování": právní texty ze serveru
/// (`GET /api/v1/donation/documents?lang=`, backend ≥ 1.47.0) v jazyce appky.
///
/// ⭐ RUN10 (13. 11. 2026): pruh „NÁVRH" odstraněn (majitel) — stav
/// [DonationDocuments.jeNavrh] se dál načítá, appka ho neukazuje.
/// ⭐ Funguje i při vypnutém darování (dokumenty mají být vidět).
/// Starší server (404) ⇒ věta „server to zatím neumí" (⛔ pád, DK11).
/// ⛔ Žádná vazba na alarmy, notifikace ani výpočet dávky.
class DarovaniDokumentyPage extends StatefulWidget {
  const DarovaniDokumentyPage({super.key, required this.nacti});

  /// Načtení dokumentů pro jazyk (`cs` | `en` | `sk`).
  final Future<DonationDocuments> Function(String jazyk) nacti;

  @override
  State<DarovaniDokumentyPage> createState() => _DarovaniDokumentyPageState();
}

class _DarovaniDokumentyPageState extends State<DarovaniDokumentyPage> {
  bool _nacita = true;
  DonationDocuments? _dokumenty;
  String? _chyba;
  String? _jazyk;

  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final jazyk = Localizations.localeOf(context).languageCode;
    if (jazyk != _jazyk) {
      _jazyk = jazyk;
      // ⚠️ Tady bez setState (běží před build) — stav se nastaví přímo.
      _nacita = true;
      _chyba = null;
      _stahni();
    }
  }

  void _nacist() {
    setState(() {
      _nacita = true;
      _chyba = null;
    });
    _stahni();
  }

  Future<void> _stahni() async {
    final jazyk = _jazyk ?? 'cs';
    try {
      final d = await widget.nacti(jazyk);
      if (!mounted) return;
      setState(() {
        _dokumenty = d;
        _nacita = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chyba = DonationApiChyba.z(e).kodDuvodu(noveRozhrani: true);
        _nacita = false;
      });
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final d = _dokumenty;
    // ⭐ RUN10 (13. 11. 2026, majitel): „smaz vsude to ze jsou to navrhy ->
    // proste jsou to texty" ⇒ pruh „NÁVRH – čeká na schválení advokátem"
    // pryč. Texty dokumentů ze serveru se zobrazují beze změny.
    return Scaffold(
      appBar: AppBar(title: Text(l10n.f9DokumentyTlacitko)),
      body: ListView(
        padding: const EdgeInsets.all(16),
        children: [
          if (_nacita) const LinearProgressIndicator(),
          if (!_nacita && _chyba != null) ...[
            Text(
              _chyba == kDonationServerUnsupported
                  ? l10n.f9DokumentyServerNeumi
                  : l10n.f9DokumentyChyba(textDuvodu(l10n, _chyba)),
              key: const Key('f9_dokumenty_chyba'),
            ),
            const SizedBox(height: 8),
            Align(
              alignment: Alignment.centerLeft,
              child: OutlinedButton(
                onPressed: _nacist,
                child: Text(l10n.f9ZkusitZnovu),
              ),
            ),
          ],
          if (!_nacita && _chyba == null && d != null) ...[
            if (d.version != null)
              Text(
                l10n.f9DokumentyVerze(d.version!),
                style: Theme.of(context).textTheme.bodySmall,
              ),
            if (d.documents.isEmpty)
              Text(
                l10n.f9DokumentyPrazdne,
                key: const Key('f9_dokumenty_prazdne'),
              ),
            for (final doc in d.documents)
              Card(
                child: ExpansionTile(
                  key: Key('f9_dokument_${doc.id}'),
                  title: Text(doc.title),
                  childrenPadding: const EdgeInsets.fromLTRB(16, 0, 16, 12),
                  expandedCrossAxisAlignment: CrossAxisAlignment.start,
                  children: [ProstyMarkdown(doc.bodyMarkdown)],
                ),
              ),
          ],
        ],
      ),
    );
  }
}
