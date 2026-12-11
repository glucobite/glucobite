import 'package:flutter/material.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/app_version_gate.dart';

/// Blokující obrazovka „musíte aktualizovat" (force-update). Nejde zavřít
/// (PopScope canPop=false). Zobrazí se JEN když server řekne, že běžíme pod
/// minimální podporovanou verzí (viz [AppVersionGate], fail-open).
class ForceUpdatePage extends StatelessWidget {
  const ForceUpdatePage({required this.info, super.key});

  final AppUpdateInfo info;

  Future<void> _openUpdate() async {
    final url = info.updateUrl.trim();
    if (url.isEmpty) return;
    final uri = Uri.tryParse(url);
    if (uri == null) return;
    try {
      await launchUrl(uri, mode: LaunchMode.externalApplication);
    } catch (_) {
      // otevření odkazu selhalo — necháme uživatele zkusit znovu
    }
  }

  @override
  Widget build(BuildContext context) {
    final textTheme = Theme.of(context).textTheme;
    final hasUrl = info.updateUrl.trim().isNotEmpty;
    final msg = info.message.trim().isNotEmpty
        ? info.message.trim()
        : 'Je k dispozici nová, povinná verze aplikace. Pro pokračování ji '
            'prosím nainstalujte.';
    return PopScope(
      canPop: false,
      child: Scaffold(
        body: SafeArea(
          child: Center(
            child: SingleChildScrollView(
              padding: const EdgeInsets.all(28),
              child: Column(
                mainAxisAlignment: MainAxisAlignment.center,
                children: [
                  Icon(
                    Icons.system_update,
                    size: 72,
                    color: Theme.of(context).colorScheme.primary,
                  ),
                  const SizedBox(height: 20),
                  Text(
                    'Aktualizujte GlucoBite',
                    style: textTheme.headlineSmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 12),
                  Text(
                    msg,
                    style: textTheme.bodyMedium,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Vaše verze: ${AppVersionGate.currentVersion}',
                    style: textTheme.bodySmall,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 24),
                  if (hasUrl)
                    SizedBox(
                      width: double.infinity,
                      child: FilledButton.icon(
                        onPressed: _openUpdate,
                        icon: const Icon(Icons.download),
                        label: const Text('Aktualizovat'),
                      ),
                    )
                  else
                    Text(
                      'Novou verzi získáte od správce studie.',
                      style: textTheme.bodySmall,
                      textAlign: TextAlign.center,
                    ),
                ],
              ),
            ),
          ),
        ),
      ),
    );
  }
}
