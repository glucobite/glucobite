import 'package:flutter/material.dart';
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

import 'package:mobile/core/router/app_router.dart';
import 'package:mobile/core/theme/app_theme.dart';
import 'package:mobile/presentation/pages/force_update_page.dart';
import 'package:mobile/presentation/widgets/newer_version_notice.dart';

class GlucoBiteApp extends StatelessWidget {
  const GlucoBiteApp({super.key});

  @override
  Widget build(BuildContext context) {
    final notifier = getIt<AppSettingsNotifier>();

    return ListenableBuilder(
      listenable: notifier,
      builder: (context, _) {
        // Force-update: když je nastavená výzva k aktualizaci, ukaž blokující
        // obrazovku MÍSTO routeru (nejde ji obejít). Jinak normální appka.
        return ValueListenableBuilder<AppUpdateInfo?>(
          valueListenable: AppVersionGate.instance.updateRequired,
          builder: (context, update, __) {
            if (update != null) {
              return MaterialApp(
                title: 'GlucoBite',
                debugShowCheckedModeBanner: false,
                theme: AppTheme.light(accent: notifier.accent.palette),
                darkTheme: AppTheme.dark(accent: notifier.accent.palette),
                themeMode: notifier.themeMode,
                locale: notifier.locale,
                localizationsDelegates:
                    AppLocalizations.localizationsDelegates,
                supportedLocales: AppLocalizations.supportedLocales,
                home: ForceUpdatePage(info: update),
              );
            }
            return MaterialApp.router(
              title: 'GlucoBite',
              debugShowCheckedModeBanner: false,
              // 🎨 T1-F: akcent z Nastavení → Vzhled (výchozí měděná = dnešek).
              // 🌗 RUN8 B9: režim z Nastavení → „Tmavý / světlý režim"
              // (výchozí tmavý, `AppSettingsNotifier.appearance`).
              theme: AppTheme.light(accent: notifier.accent.palette),
              darkTheme: AppTheme.dark(accent: notifier.accent.palette),
              themeMode: notifier.themeMode,
              locale: notifier.locale,
              localizationsDelegates: AppLocalizations.localizationsDelegates,
              supportedLocales: AppLocalizations.supportedLocales,
              routerConfig: AppRouter.router,
              // 📱 24. 9. 2026: nevtíravý proužek „je k dispozici verze X —
              // Stáhnout" POD obsahem appky. ⛔ Nikdy neblokuje, fail-open
              // (bez odpovědi serveru vrátí jen `child`). Bez odkazu ze
              // serveru (`APP_UPDATE_URL` prázdné) ukáže místo tlačítka text
              // „Odkaz k vyžádání u autora" — ⛔ nikdy tlačítko do prázdna.
              builder: (context, child) =>
                  NewerVersionNotice(child: child ?? const SizedBox.shrink()),
            );
          },
        );
      },
    );
  }
}
