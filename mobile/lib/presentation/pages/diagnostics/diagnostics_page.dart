import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:path_provider/path_provider.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/services/diagnostics_service.dart';

/// Diagnostika / Export logů (2026-07).
///
/// Zobrazí posledních N řádků zachyceného logu (redigovaně) a umožní:
///  • **Exportovat diagnostiku** → zapíše kompletní report do temp souboru a
///    otevře systémové sdílení (`Share.shareXFiles`).
///  • **Kopírovat** → celý report do schránky.
///
/// Vstup je v developer/debug menu; sem naviguje route `/diagnostics`.
class DiagnosticsPage extends StatefulWidget {
  const DiagnosticsPage({super.key});

  @override
  State<DiagnosticsPage> createState() => _DiagnosticsPageState();
}

class _DiagnosticsPageState extends State<DiagnosticsPage> {
  /// Kolik posledních řádků ukázat na obrazovce (export nese vše).
  static const int _displayLimit = 500;

  List<String> _lines = const <String>[];
  int _totalLines = 0;
  bool _busy = false;

  @override
  void initState() {
    super.initState();
    _refresh();
  }

  void _refresh() {
    final svc = DiagnosticsService.instance;
    setState(() {
      _lines = svc.recentRedactedLines(limit: _displayLimit);
      _totalLines = svc.bufferedLineCount;
    });
  }

  Future<void> _export() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final report = await DiagnosticsService.instance.gatherReport();
      // Kompaktní timestamp (sekundová přesnost) do názvu souboru.
      final ts = DateTime.now()
          .toUtc()
          .toIso8601String()
          .replaceAll(':', '')
          .substring(0, 17);
      final dir = await getTemporaryDirectory();
      final file = File('${dir.path}/glucobite-diagnostika-$ts.txt');
      await file.writeAsString(report);
      await Share.shareXFiles(
        [XFile(file.path)],
        subject: 'GlucoBite diagnostika',
      );
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Export selhal: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  Future<void> _copy() async {
    if (_busy) return;
    setState(() => _busy = true);
    try {
      final report = await DiagnosticsService.instance.gatherReport();
      await Clipboard.setData(ClipboardData(text: report));
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          const SnackBar(content: Text('Diagnostika zkopírována do schránky')),
        );
      }
    } catch (e) {
      if (mounted) {
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text('Kopírování selhalo: $e')),
        );
      }
    } finally {
      if (mounted) setState(() => _busy = false);
    }
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(
        title: const Text('Diagnostika / Export logů'),
        actions: [
          IconButton(
            tooltip: 'Obnovit',
            icon: const Icon(Icons.refresh),
            onPressed: _busy ? null : _refresh,
          ),
        ],
      ),
      body: SafeArea(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 12, 16, 4),
              child: Row(
                children: [
                  Expanded(
                    child: FilledButton.icon(
                      onPressed: _busy ? null : _export,
                      icon: _busy
                          ? const SizedBox(
                              width: 18,
                              height: 18,
                              child: CircularProgressIndicator(strokeWidth: 2),
                            )
                          : const Icon(Icons.upload_file, size: 18),
                      label: const Text('Exportovat diagnostiku'),
                    ),
                  ),
                  const SizedBox(width: 8),
                  OutlinedButton.icon(
                    onPressed: _busy ? null : _copy,
                    icon: const Icon(Icons.copy, size: 18),
                    label: const Text('Kopírovat'),
                  ),
                ],
              ),
            ),
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16),
              child: Text(
                'Zobrazeno posledních ${_lines.length} z $_totalLines řádků. '
                'Citlivé údaje (tokeny, hesla, e-maily, klíče) jsou skryté.',
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurfaceVariant,
                ),
              ),
            ),
            const Divider(height: 16),
            Expanded(
              child: _lines.isEmpty
                  ? const Center(
                      child: Text('Zatím žádné zachycené logy.'),
                    )
                  : SelectionArea(
                      child: ListView.builder(
                        padding: const EdgeInsets.fromLTRB(12, 0, 12, 16),
                        itemCount: _lines.length,
                        itemBuilder: (context, i) => Text(
                          _lines[i],
                          style: const TextStyle(
                            fontFamily: 'monospace',
                            fontSize: 11,
                          ),
                        ),
                      ),
                    ),
            ),
          ],
        ),
      ),
    );
  }
}
