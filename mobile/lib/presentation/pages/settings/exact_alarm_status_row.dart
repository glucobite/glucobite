/// ─── T4 (2026-09-21): „přesné budíky" — pozitivní kontrola stavu ─────────
///
/// 🔴 PROČ VZNIKLO: připomínky dávky, pizza efekt i pojistka mrtvého muže
/// jedou přes PŘESNÉ budíky (`AlarmManager` + `SCHEDULE_EXACT_ALARM` /
/// `USE_EXACT_ALARM`). Android 12+ umí tohle oprávnění uživateli (nebo
/// OEM „uspávač") odebrat — a appka se to do té doby dozvěděla jen do
/// provozního tepu (`mh_perm_exact_alarms`), ⛔ uživateli to neřekla nikde.
/// Budík, který se nenasadí, nevystřelí; smyčka na pozadí ho sice dožene,
/// ale v Doze klidně o desítky minut později.
///
/// Stejný vzor jako řádky „notifikace“ a „baterie“ nad tímhle v Nastavení:
/// když je vše v pořádku, řádek se ⛔ NEZOBRAZÍ (žádná zelená za nic).
/// Když oprávnění chybí, ukáže se červený řádek s tlačítkem „Povolit“, které
/// otevře systémový dialog / nastavení (`Permission.scheduleExactAlarm
/// .request()` → `ACTION_REQUEST_SCHEDULE_EXACT_ALARM`).
///
/// ⚠️ Rozhodnutí „zobrazit / nezobrazit“ je v [ExactAlarmStatusRow.needsAttention]
/// — čistá funkce, aby šla otestovat bez pluginu.
library;

import 'package:flutter/material.dart';
import 'package:permission_handler/permission_handler.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';

class ExactAlarmStatusRow extends StatefulWidget {
  const ExactAlarmStatusRow({super.key});

  /// Má se řádek ukázat? ⛔ Jen když oprávnění PROKAZATELNĚ chybí.
  ///
  /// `null` (plugin neodpověděl, iOS, starý Android) ⇒ ⛔ neukazovat: bez
  /// důkazu bychom uživatele posílali opravovat něco, co možná nechybí —
  /// a naučili ho varování ignorovat. Falešný poplach v Nastavení je levnější
  /// než falešná zelená, ⛔ ale pořád je to poplach bez důkazu.
  @visibleForTesting
  static bool needsAttention(PermissionStatus? status) =>
      status != null && !status.isGranted;

  @override
  State<ExactAlarmStatusRow> createState() => _ExactAlarmStatusRowState();
}

class _ExactAlarmStatusRowState extends State<ExactAlarmStatusRow>
    with WidgetsBindingObserver {
  PermissionStatus? _status;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    _load();
  }

  @override
  void dispose() {
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Oprávnění se uděluje v SYSTÉMOVÉM nastavení → projeví se až po návratu.
    if (state == AppLifecycleState.resumed) _load();
  }

  Future<void> _load() async {
    PermissionStatus? s;
    try {
      s = await Permission.scheduleExactAlarm.status;
    } catch (_) {
      s = null; // plugin neodpověděl → „nevím“ → řádek se neukáže
    }
    if (mounted) setState(() => _status = s);
  }

  Future<void> _request() async {
    try {
      await Permission.scheduleExactAlarm.request();
    } catch (_) {
      // Bez pluginu / bez systémové obrazovky — nic dalšího nejde udělat.
    }
    // Ať se nový stav dostane i do provozního tepu, ne až při příštím
    // startu appky. Best-effort.
    await BackgroundCgmService.refreshPermissionCacheForHeartbeat();
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    if (!ExactAlarmStatusRow.needsAttention(_status)) {
      return const SizedBox.shrink();
    }
    final l10n = AppLocalizations.of(context)!;
    return Padding(
      key: const Key('settings_exact_alarm_row'),
      padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
      child: Row(
        children: [
          const Icon(
            Icons.alarm_off,
            size: 14,
            color: SemanticColors.alarmRisk,
          ),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              l10n.exactAlarmDenied,
              style: const TextStyle(
                fontSize: 11,
                color: SemanticColors.alarmRisk,
              ),
            ),
          ),
          TextButton(
            key: const Key('settings_exact_alarm_fix'),
            onPressed: _request,
            child: Text(
              l10n.settingsAllow,
              style: const TextStyle(
                fontSize: 11,
                color: SemanticColors.exactAlarmPovolit,
              ),
            ),
          ),
        ],
      ),
    );
  }
}
