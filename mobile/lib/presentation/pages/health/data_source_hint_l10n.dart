// 🌐 Překlad rady „Co s tím?" u zdroje dat (2026-09-10).
//
// PROČ TENHLE SOUBOR EXISTUJE
// ───────────────────────────
// Server posílá v `GET /api/v1/data-sources` radu `hint` jako větu natvrdo
// ČESKY (registr wearables ji nepřekládá — serverová i18n umí jen cs/en a
// slovenštinu profil vůbec nezná). Od backendu 1.12.2 chodí vedle ní stabilní
// klíč `hint_key` (např. `oura_open_app`) a překlad je NA MOBILU: jazyk
// uživatele zná jen appka a texty cs/en/sk už v ARB stejně má.
//
// ⭐ PRAVIDLO: klíč se preferuje, věta je fallback. Uživateli se ⛔ NIKDY
// neukáže prázdný text ani samotný klíč:
//   * `hint_key` známý            → přeložený text z ARB,
//   * `hint_key` neznámý (nový wearable v registru, který tahle verze appky
//     ještě neumí přeložit) → serverová věta `hint`,
//   * `hint_key` chybí (starší server) → serverová věta `hint`,
//   * obojí chybí → `null` = tlačítko „Co s tím?" se nekreslí.
//
// ⛔ Přidání nového klíče = (1) `reconnect_hint_key` v
// `backend/services/wearable_source_registry.py`, (2) `dataSourceHint<CamelCase>`
// do `app_{cs,en,sk}.arb`, (3) větev sem. Backend test
// `test_data_sources_hint_i18n_2026_09_10.py` hlídá (2) i (3) proti registru.
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Přeložená rada pro [hintKey], nebo `null`, když klíč neznáme.
///
/// Čistá funkce — testovatelná bez widgetů (`AppLocalizationsSk()` apod.).
/// ⛔ Žádný default „něco" — neznámý klíč MUSÍ vrátit `null`, ať volající
/// spadne na serverovou větu a ne na text jiného zdroje.
String? localizedDataSourceHint(AppLocalizations l10n, String? hintKey) {
  switch (hintKey) {
    case 'oura_open_app':
      return l10n.dataSourceHintOuraOpenApp;
    case 'garmin_check_widget':
      return l10n.dataSourceHintGarminCheckWidget;
    case 'health_connect_pull_refresh':
      return l10n.dataSourceHintHealthConnectPullRefresh;
    default:
      return null;
  }
}

/// Text, který se uživateli OPRAVDU ukáže: přeložený klíč, jinak serverová
/// věta, jinak `null` (nic nekreslit). Viz hlavička souboru.
String? effectiveDataSourceHint(AppLocalizations l10n, DataSource src) {
  final translated = localizedDataSourceHint(l10n, src.hintKey);
  if (translated != null && translated.trim().isNotEmpty) return translated;
  return src.hint;
}
