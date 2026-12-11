// ⭐ Web 10. kolo (25. 11. 2026, majitel R2 „ano“): klepnutí na odznak
// synchronizace vpravo nahoře na Přehledu otevře panel „Synchronizace“ — kdy
// naposled, co v telefonu čeká na odeslání a „Zkusit odeslat znovu“.
//
// Počty bere z JEDINÉHO místa počítání [AppDatabase.pocetNeodeslanych]
// (stejné jako dialog odhlášení) ⇒ „Vše odesláno“ nikdy netvrdí víc, než ví
// (nečitelné fronty počítá jako čekající — DK11).
// ⛔ Jen čte + spouští stávající synchronizaci. ⛔ Nic nemaže, nic nemění ve frontě.
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Otevře panel „Synchronizace“ (spodní list).
Future<void> otevriSyncPanel(BuildContext context) => showModalBottomSheet<void>(
      context: context,
      showDragHandle: true,
      builder: (_) => const SyncPanel(),
    );

/// Text stáří poslední synchronizace (stejný jako odznak na Přehledu).
@visibleForTesting
String casSynchronizace(AppLocalizations l10n, DateTime? posledni, DateTime ted) {
  if (posledni == null) return l10n.lastSyncNever;
  final ago = ted.difference(posledni);
  if (ago.inMinutes < 1) return '< 1 min';
  if (ago.inMinutes < 60) return l10n.cgmAgo(ago.inMinutes);
  if (ago.inHours < 24) return l10n.u12AgoHours(ago.inHours);
  return l10n.u12AgoDays(ago.inDays);
}

class SyncPanel extends StatefulWidget {
  const SyncPanel({
    super.key,
    this.nactiPocet,
    this.syncService,
  });

  /// Pro testy; jinak `AppDatabase.pocetNeodeslanych()`.
  final Future<PocetNeodeslanych> Function()? nactiPocet;

  /// Pro testy; jinak `getIt<SyncService>()`.
  final SyncService? syncService;

  @override
  State<SyncPanel> createState() => _SyncPanelState();
}

class _SyncPanelState extends State<SyncPanel> {
  late final SyncService _sync = widget.syncService ?? getIt<SyncService>();
  StreamSubscription<bool>? _syncingSub;
  bool _synchronizuje = false;
  PocetNeodeslanych? _pocet;
  bool _chybaCteni = false;

  @override
  void initState() {
    super.initState();
    _synchronizuje = _sync.isSyncing;
    _syncingSub = _sync.syncingStream.listen((s) {
      if (!mounted) return;
      setState(() => _synchronizuje = s);
      if (!s) unawaited(_nacti()); // po doběhnutí synchronizace přepočítat
    });
    unawaited(_nacti());
  }

  Future<void> _nacti() async {
    try {
      final p = await (widget.nactiPocet ??
          () => getIt<AppDatabase>().pocetNeodeslanych())();
      if (mounted) {
        setState(() {
          _pocet = p;
          _chybaCteni = false;
        });
      }
    } catch (_) {
      // ⛔ Nevíme ⇒ netvrdit „Vše odesláno“.
      if (mounted) setState(() => _chybaCteni = true);
    }
  }

  @override
  void dispose() {
    _syncingSub?.cancel();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final pocet = _pocet;
    final String stav;
    final IconData ikona;
    final Color barva;
    if (_chybaCteni) {
      stav = l10n.syncPanelNevime;
      ikona = Icons.help_outline;
      barva = theme.colorScheme.error;
    } else if (pocet == null) {
      stav = l10n.syncPanelZjistuji;
      ikona = Icons.hourglass_empty;
      barva = theme.colorScheme.onSurfaceVariant;
    } else if (!pocet.blokuje) {
      stav = l10n.syncPanelVseOdeslano;
      ikona = Icons.check_circle_outline;
      barva = theme.colorScheme.primary;
    } else {
      stav = l10n.syncPanelCeka(pocet.popisCs());
      ikona = Icons.cloud_upload_outlined;
      barva = theme.colorScheme.tertiary;
    }

    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(20, 0, 20, 20),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(l10n.syncPanelTitle, style: theme.textTheme.titleMedium),
            const SizedBox(height: 12),
            StreamBuilder<DateTime?>(
              stream: _sync.lastSyncStream,
              builder: (context, snap) => Text(
                l10n.syncPanelPosledni(
                  casSynchronizace(
                    l10n,
                    snap.data ?? _sync.lastSyncTime,
                    DateTime.now(),
                  ),
                ),
                key: const ValueKey<String>('sync_panel_posledni'),
              ),
            ),
            const SizedBox(height: 12),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(ikona, color: barva, size: 20),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    stav,
                    key: const ValueKey<String>('sync_panel_stav'),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 16),
            SizedBox(
              width: double.infinity,
              child: FilledButton.icon(
                key: const ValueKey<String>('sync_panel_odeslat'),
                onPressed: _synchronizuje ? null : () => unawaited(_sync.sync()),
                icon: _synchronizuje
                    ? const SizedBox(
                        width: 16,
                        height: 16,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Icon(Icons.sync),
                label: Text(
                  _synchronizuje
                      ? l10n.syncPanelProbiha
                      : l10n.pendingSyncRetrySend,
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }
}
