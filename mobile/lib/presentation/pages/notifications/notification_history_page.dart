// N-READ (2026-08): Historie notifikací.
//
// Zpětná vazba pacienta: „notifikace se v centru nezobrazí celá a když ji
// smažu, nemám kde si ji přečíst." Tahle obrazovka je archiv posledních
// [NotificationCenter.maxEntries] notifikací (čas, typ, titulek); po klepnutí
// se otevře dialog s PLNÝM textem.
//
// Zdroj dat = LOKÁLNÍ historie ve SharedPreferences ([NotificationCenter]),
// kterou plní obě cesty (popředí i background isolate). Serverový
// `notification_log` se NEPOUŽÍVÁ — ukládá jen typ + metriky (cgm/trend/
// threshold), NE titulek ani tělo, takže by se z něj plný text nedal
// zrekonstruovat (viz poznámka k backendu v předávacím reportu).
import 'package:flutter/material.dart';

import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/notification_detail_dialog.dart';

class NotificationHistoryPage extends StatefulWidget {
  const NotificationHistoryPage({super.key});

  @override
  State<NotificationHistoryPage> createState() =>
      _NotificationHistoryPageState();
}

class _NotificationHistoryPageState extends State<NotificationHistoryPage> {
  List<NotifHistoryEntry>? _entries;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final list = await NotificationCenter.load();
    if (!mounted) return;
    setState(() => _entries = list);
  }

  Future<void> _confirmClear() async {
    final l10n = AppLocalizations.of(context)!;
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: context.gb.surface,
        title: Text(
          l10n.notifHistoryClearTitle,
          style: DT.title(color: context.gb.text, fontSize: 17),
        ),
        content: Text(
          l10n.notifHistoryClearBody,
          style: DT.font(fontSize: 14, color: context.gb.text2),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text(l10n.cancel, style: DT.font(color: context.gb.text2)),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(
              l10n.notifHistoryClearConfirm,
              style: DT.font(fontWeight: FontWeight.w700, color: context.gb.bad),
            ),
          ),
        ],
      ),
    );
    if (ok != true) return;
    await NotificationCenter.clear();
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final entries = _entries;
    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(
          l10n.notifHistoryTitle,
          style: DT.title(color: context.gb.text, fontSize: 19),
        ),
        actions: [
          if (entries != null && entries.isNotEmpty)
            IconButton(
              tooltip: l10n.notifHistoryClearTooltip,
              icon: Icon(Icons.delete_outline, color: context.gb.text2),
              onPressed: _confirmClear,
            ),
        ],
      ),
      body: entries == null
          ? Center(child: CircularProgressIndicator(color: context.gb.copper.accent))
          : entries.isEmpty
              ? _empty(l10n)
              : RefreshIndicator(
                  color: context.gb.copper.accent,
                  backgroundColor: context.gb.surface,
                  onRefresh: _load,
                  child: ListView.separated(
                    padding: const EdgeInsets.fromLTRB(18, 8, 18, 32),
                    itemCount: entries.length + 1,
                    separatorBuilder: (_, i) => i == 0
                        ? const SizedBox.shrink()
                        : Divider(height: 1, color: context.gb.border),
                    itemBuilder: (context, i) {
                      if (i == 0) return _header(l10n, entries.length);
                      return _row(entries[i - 1]);
                    },
                  ),
                ),
    );
  }

  Widget _header(AppLocalizations l10n, int count) {
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Text(
        l10n.notifHistoryHeader(count),
        style: DT.font(fontSize: 12.5, color: context.gb.text3),
      ),
    );
  }

  Widget _row(NotifHistoryEntry e) {
    final color = notificationColorForType(e.type, barvy: context.gb);
    return InkWell(
      onTap: () => NotificationDetailDialog.show(
        context,
        e,
        showHistoryLink: false,
      ),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 13),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 38,
              height: 38,
              decoration: BoxDecoration(
                color: context.gb.surface2,
                borderRadius: BorderRadius.circular(DT.rChip),
              ),
              child: Icon(
                notificationIconForType(e.type),
                size: 19,
                color: color,
              ),
            ),
            const SizedBox(width: 13),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Expanded(
                        child: Text(
                          NotificationCenter.labelForType(e.type),
                          overflow: TextOverflow.ellipsis,
                          style: DT.font(
                            fontSize: 11.5,
                            fontWeight: FontWeight.w700,
                            color: color,
                            letterSpacing: 0.3,
                          ),
                        ),
                      ),
                      const SizedBox(width: 8),
                      Text(
                        formatNotificationTime(e.firedAt),
                        style: DT.font(fontSize: 12, color: context.gb.text3),
                      ),
                    ],
                  ),
                  const SizedBox(height: 3),
                  Text(
                    e.title,
                    maxLines: 2,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(
                      color: context.gb.text, fontSize: 14.5,
                      fontWeight: FontWeight.w600,
                      height: 1.25,
                    ),
                  ),
                  if (e.body.isNotEmpty) ...[
                    const SizedBox(height: 2),
                    Text(
                      e.body.replaceAll('\n', ' '),
                      maxLines: 1,
                      overflow: TextOverflow.ellipsis,
                      style: DT.font(fontSize: 12.5, color: context.gb.text2),
                    ),
                  ],
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _empty(AppLocalizations l10n) {
    return Center(
      child: Padding(
        padding: const EdgeInsets.symmetric(horizontal: 40),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Icon(
              Icons.notifications_none,
              size: 44,
              color: context.gb.text3,
            ),
            const SizedBox(height: 14),
            Text(
              l10n.notifHistoryEmptyTitle,
              style: DT.title(color: context.gb.text, fontSize: 16),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 6),
            Text(
              l10n.notifHistoryEmptyBody,
              style: DT.font(fontSize: 13, color: context.gb.text2, height: 1.4),
              textAlign: TextAlign.center,
            ),
          ],
        ),
      ),
    );
  }
}
