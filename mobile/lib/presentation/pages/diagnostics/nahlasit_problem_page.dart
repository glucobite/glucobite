import 'package:flutter/material.dart';
import 'package:share_plus/share_plus.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/config/app_config.dart';
import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/core/services/device_context.dart';
import 'package:mobile/core/services/diagnostics_service.dart';
import 'package:mobile/core/services/hlaseni_problemu.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// 🆘 P6 / F6 „Nahlásit problém" (RUN9b, 10. 11. 2026) — Nastavení › Podpora.
///
/// 1. appka sestaví **technický** balíček (`hlaseni_problemu.dart`),
/// 2. uživatel vidí **celý obsah** (náhled),
/// 3. zaškrtne „prohlédl(a) jsem náhled",
/// 4. odešle ho **sám**: svým e-mailem na kontakt projektu, nebo systémovým
///    sdílením. ⛔ Appka sama nic neodesílá, ⛔ žádné spojení na servery
///    projektu, ⛔ data v URL (kromě těla e-mailu, které uživatel vidí v
///    poštovní aplikaci ještě před odesláním).
class NahlasitProblemPage extends StatefulWidget {
  const NahlasitProblemPage({
    super.key,
    this.sestav,
    this.otevritEmail,
    this.sdilet,
  });

  /// Pro testy: vlastní sestavení balíčku.
  final Future<String> Function()? sestav;

  /// Pro testy: místo `launchUrl` (vrací, zda se poštovní aplikace otevřela).
  final Future<bool> Function(Uri uri)? otevritEmail;

  /// Pro testy: místo systémového sdílení.
  final Future<void> Function(String text, String predmet)? sdilet;

  @override
  State<NahlasitProblemPage> createState() => _NahlasitProblemPageState();
}

/// Sestaví balíček ze skutečných zdrojů appky (verze, zařízení, log).
Future<String> sestavHlaseniZAplikace() async {
  Map<String, Object?>? zarizeni;
  try {
    zarizeni = await DeviceContext.instance.resolve();
  } catch (_) {
    zarizeni = null;
  }
  String? s(String k) {
    final v = zarizeni?[k];
    return v is String ? v : null;
  }

  return sestavHlaseniProblemu(
    HlaseniProblemuVstup(
      verzeAplikace: AppBuildInfo.display,
      sestaveni: AppConfig.isDebugMode ? 'debug' : 'release',
      vyrobce: s('device_manufacturer'),
      model: s('device_model'),
      android: s('os_version'),
      logRadky: DiagnosticsService.instance.recentRedactedLines(limit: 2000),
      adresaServeru: ServerConfig.origin,
    ),
  );
}

class _NahlasitProblemPageState extends State<NahlasitProblemPage> {
  String? _obsah;
  bool _prohlednuto = false;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    String text;
    try {
      text = await (widget.sestav ?? sestavHlaseniZAplikace)();
    } catch (_) {
      text = '(nepodařilo se sestavit / could not be built)';
    }
    if (mounted) setState(() => _obsah = text);
  }

  String _telo(AppLocalizations l10n) =>
      '${l10n.p6EmailUvod}\n\n\n\n${_obsah ?? ''}';

  Future<void> _sdilet(AppLocalizations l10n) async {
    final f = widget.sdilet ??
        (String t, String p) async {
          await Share.share(t, subject: p);
        };
    await f(_telo(l10n), l10n.p6Predmet);
  }

  Future<void> _email() async {
    final l10n = AppLocalizations.of(context)!;
    if (_busy || _obsah == null) return;
    setState(() => _busy = true);
    try {
      final uri = Uri(
        scheme: 'mailto',
        path: kKontaktProjektu,
        query: _zakodujDotaz({
          'subject': l10n.p6Predmet,
          'body': _telo(l10n),
        }),
      );
      final otevrit = widget.otevritEmail ?? (Uri u) => launchUrl(u);
      var ok = false;
      try {
        ok = await otevrit(uri);
      } catch (_) {
        ok = false;
      }
      if (!ok && mounted) {
        // Bez poštovní aplikace ⇒ systémové sdílení (uživatel zvolí sám).
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.p6EmailNejde(kKontaktProjektu))),
        );
        await _sdilet(l10n);
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  /// `Uri(queryParameters:)` kóduje mezery jako `+`, což poštovní aplikace
  /// v `mailto:` nečtou ⇒ ruční `%20` (RFC 6068).
  static String _zakodujDotaz(Map<String, String> p) => p.entries
      .map((e) => '${e.key}=${Uri.encodeComponent(e.value)}')
      .join('&');

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final obsah = _obsah;
    final lzeOdeslat = obsah != null && _prohlednuto && !_busy;

    return Scaffold(
      appBar: AppBar(title: Text(l10n.p6Titulek)),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.all(16),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(l10n.p6Uvod, style: theme.textTheme.bodyMedium),
              const SizedBox(height: 8),
              Text(
                l10n.p6CoNeobsahuje,
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
              const SizedBox(height: 16),
              Text(l10n.p6Nahled, style: theme.textTheme.titleSmall),
              const SizedBox(height: 8),
              Card(
                key: const Key('p6_nahled'),
                child: Padding(
                  padding: const EdgeInsets.all(12),
                  child: obsah == null
                      ? const Center(child: CircularProgressIndicator())
                      // Náhled ve vlastním posuvném okně ⇒ tlačítka pod ním
                      // zůstanou dosažitelná i u dlouhého balíčku.
                      : ConstrainedBox(
                          constraints: const BoxConstraints(maxHeight: 360),
                          child: SingleChildScrollView(
                            child: SelectableText(
                              obsah,
                              style: const TextStyle(
                                fontFamily: 'monospace',
                                fontSize: 11,
                              ),
                            ),
                          ),
                        ),
                ),
              ),
              const SizedBox(height: 8),
              CheckboxListTile(
                key: const Key('p6_prohlednuto'),
                value: _prohlednuto,
                onChanged: obsah == null
                    ? null
                    : (v) => setState(() => _prohlednuto = v ?? false),
                title: Text(l10n.p6Prohlednuto),
                controlAffinity: ListTileControlAffinity.leading,
                contentPadding: EdgeInsets.zero,
              ),
              const SizedBox(height: 8),
              FilledButton.icon(
                key: const Key('p6_email'),
                onPressed: lzeOdeslat ? _email : null,
                icon: const Icon(Icons.email_outlined),
                label: Text(l10n.p6OdeslatEmailem(kKontaktProjektu)),
              ),
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('p6_sdilet'),
                onPressed: lzeOdeslat ? () => _sdilet(l10n) : null,
                icon: const Icon(Icons.share_outlined),
                label: Text(l10n.p6Sdilet),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
