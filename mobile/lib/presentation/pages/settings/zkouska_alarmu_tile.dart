import 'package:flutter/material.dart';

import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Odesílač zkoušky (v testech náhrada; v appce
/// [BackgroundCgmService.sendTestLowAlarm]). Vrací ID použitého kanálu.
typedef OdeslatZkouskuAlarmu = Future<String> Function({
  required String title,
  required String body,
});

/// 🧪 RUN9c (10. 11. 2026): „Vyzkoušet alarm nízké glykémie".
///
/// Na rozdíl od „Vyzkoušet notifikaci" (kanál `cgm_alarm_high`) jde zkouška
/// STEJNOU zobrazovací cestou jako skutečný hypo alarm — viz
/// [BackgroundCgmService.sendTestLowAlarm]. Titulek i text jsou označené
/// jako ZKOUŠKA. ⛔ Nic se nezapíše jako skutečný alarm.
///
/// ⛔ Nic nového nežádá (žádné oprávnění) — použije to, co má skutečný alarm.
class ZkouskaAlarmuTile extends StatelessWidget {
  const ZkouskaAlarmuTile({
    super.key,
    this.odeslat = BackgroundCgmService.sendTestLowAlarm,
  });

  final OdeslatZkouskuAlarmu odeslat;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return ListTile(
      key: const Key('settings_test_low_alarm_tile'),
      leading: const Icon(Icons.alarm),
      title: Text(l10n.settingsTestLowAlarmTitle),
      subtitle: Text(l10n.settingsTestLowAlarmSubtitle),
      onTap: () async {
        final messenger = ScaffoldMessenger.of(context);
        try {
          await odeslat(
            title: l10n.settingsTestLowAlarmNotifTitle,
            body: l10n.settingsTestLowAlarmNotifBody,
          );
          messenger.showSnackBar(
            SnackBar(content: Text(l10n.settingsTestLowAlarmSent)),
          );
        } catch (e) {
          // ⛔ Selhání zkoušky NESMÍ shodit obrazovku Nastavení.
          debugPrint('[Settings] zkouska alarmu nizke glykemie selhala: $e');
          messenger.showSnackBar(
            SnackBar(content: Text(l10n.settingsTestNotificationFailed('$e'))),
          );
        }
      },
    );
  }
}
