// M-09 (2026-09-10): řádek „Zdroje dat" na stránce Notifikace.
//
// Stránka Notifikace o zdrojích dat (Garmin/Oura/Health Connect) dosud nic
// neříkala, přestože appka o jejich výpadcích posílá upozornění. Tenhle řádek
// říká, KDE se to nastavuje — a je to ⭐ JEN ODKAZ do Menu → Zdraví & wearables
// („Moje zdroje dat").
//
// 🔴 ⛔ NIKDY z toho nedělat druhý přepínač. Trvalá pravda o tom, které zdroje
//    se hlídají, je `intent` na SERVERU (`GET/PUT /api/v1/data-sources`).
//    Druhý přepínač tady = DVĚ PRAVDY — a přesně tím v tomhle projektu vznikl
//    reset prahů alarmů (M3-003: `app-settings` byl write-only a prahy se
//    tiše vrátily na výchozí). Hlídá to
//    `test/presentation/notifications/data_sources_link_tile_test.dart`.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/l10n/app_localizations.dart';

/// Odkaz na Health hub (`/health-hub`) — bez stavu, bez přepínače.
class DataSourcesLinkTile extends StatelessWidget {
  const DataSourcesLinkTile({super.key});

  /// Stejná routa, kterou používá Menu (`menu_page.dart`), ⛔ žádná nová.
  static const String route = '/health-hub';

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListTile(
      leading: const Icon(Icons.sensors),
      title: Text(l10n.notifSourcesTitle),
      subtitle: Text(
        l10n.notifSourcesSubtitle,
        style: Theme.of(context).textTheme.bodySmall,
      ),
      trailing: const Icon(Icons.chevron_right),
      onTap: () => context.push(route),
    );
  }
}
