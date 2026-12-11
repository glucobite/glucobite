import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Potvrzení PŘED odhlášením (rozhodnutí 2026-08-26).
///
/// ## Proč to existuje
///
/// Odhlašování zůstává (uživatel může mít víc účtů), ale odhlášení má
/// v GlucoBite dopad, který jinde nemá: **zastaví alarmy na hypo/hyper**.
/// `AuthRepositoryImpl._forceCleanup()` volá `_stopAllAccountPollers()`, což
/// vypne `BackgroundCgmService` (foreground service + 60s/5min timery +
/// WorkManager pojistku) i foreground pollery LLU/Dexcom. Dokud se uživatel
/// znovu nepřihlásí, nepřijde ŽÁDNÉ upozornění na nízkou ani vysokou glykémii —
/// to je jediný dopad, který může někoho ohrozit, proto je v dialogu první
/// a vizuálně odlišený.
///
/// ## Co dialog tvrdí (vše ověřeno v kódu, nic „pro jistotu")
///
///  * alarmy + monitoring na pozadí se zastaví
///    (`AuthRepositoryImpl._stopAllAccountPollers`),
///  * monitoring se po dalším přihlášení zapne sám
///    (`BackgroundCgmService.reenableIfWasEnabled()` v `login()`),
///  * lokální katalogové fotky jídel se smažou
///    (`AuthRepositoryImpl._clearLocalPhotos` → `FoodPhotoService.clearAll`);
///    od backendu 1.28.0 (nasazen 23. 9. 2026) se fotky katalogu nahrávají na server
///    (`MealCatalogPhotoSyncService`) a při pullu se stáhnou zpět — ⚠️ fotka
///    pořízená offline, která se ještě nestihla nahrát, se odhlášením ZTRATÍ
///    (`clearAll` vyprázdní i frontu). Dialog ⛔ netvrdí „vše se zálohuje";
///    fotky meal_eventů se stahují ze serveru znovu, ty se neřeší),
///  * záznamy v Drift DB ZŮSTANOU — `wipeAllHealthData()` běží výhradně na
///    switch cestě (`_reconcileAccount`), ne na logoutu,
///  * CGM přihlašovací údaje zůstanou (#190, záměrně — same-user logout→login
///    má napojení zachovat),
///  * k přihlášení je potřeba server (i biometrické přihlášení volá
///    `AuthRepository.login()` → HTTP),
///  * přihlášení JINÝM účtem lokální data smaže (`_reconcileAccount` → wipe).
///
/// ⚠️ ZÁMĚRNĚ SE NEZMIŇUJÍ naplánované připomínky (dávka, tlak, konec senzoru).
/// Jedou „opasek i kšandy": přesný OS budík ([ExactAlarmScheduler]) + smyčka
/// v background službě jako pojistka. Logout ruší jen tu smyčku, budíky nikdo
/// neodvolává — chování po odhlášení tedy není jednoznačné a do varování se
/// tvrzení, kterým si nejsme jistí, nedává.
///
/// ## Pravidla UI
///
/// Odhlásit NENÍ výchozí volba: „Zrušit" je vpravo (Material konvence =
/// potvrzovací pozice), je `FilledButton` a má `autofocus`. Destruktivní
/// „Odhlásit se" je vlevo jako `TextButton` v barvě chyby. Klepnutí mimo dialog
/// / systémové Zpět vrací `null` → čte se jako NEodhlásit.
///
/// Vrací `true`, jen když uživatel odhlášení výslovně potvrdil.
///
/// ⭐ Vlna „Tvůj server" (§3.7 a, 27. 10. 2026): leží-li v telefonu
/// neodeslané záznamy, dialog to řekne s počtem podle druhu a nabídne
/// **„Nejdřív odeslat"** (s ještě platným přihlášením). Odhlášení samo
/// dál NIC nemaže.
Future<bool> showLogoutConfirmDialog(BuildContext context) async {
  final db = GetIt.instance.isRegistered<AppDatabase>()
      ? GetIt.instance<AppDatabase>()
      : null;
  PocetNeodeslanych? pocet;
  try {
    pocet = await db?.pocetNeodeslanych();
  } catch (_) {
    pocet = null;
  }
  if (!context.mounted) return false;
  final confirmed = await showDialog<bool>(
    context: context,
    builder: (ctx) => LogoutConfirmDialog(
      neodeslane: pocet,
      odeslat: db == null || !GetIt.instance.isRegistered<SyncService>()
          ? null
          : () async {
              final r = await GetIt.instance<SyncService>().sync();
              final znovu = await db.pocetNeodeslanych();
              return (pocet: znovu, chyba: r.error);
            },
    ),
  );
  return confirmed ?? false;
}

/// Odeslání neodeslaných z dialogu: nový počet + důvod selhání (`null` = OK).
typedef OdeslatNeodeslane = Future<({PocetNeodeslanych pocet, String? chyba})>
    Function();

/// Obsah potvrzovacího dialogu — vydělený kvůli testovatelnosti.
class LogoutConfirmDialog extends StatefulWidget {
  const LogoutConfirmDialog({super.key, this.neodeslane, this.odeslat});

  /// Neodeslané záznamy (`null` = nevíme / nezjišťovalo se ⇒ jako dřív).
  final PocetNeodeslanych? neodeslane;

  /// „Nejdřív odeslat" (`null` = tlačítko se neukáže).
  final OdeslatNeodeslane? odeslat;

  @override
  State<LogoutConfirmDialog> createState() => _LogoutConfirmDialogState();
}

class _LogoutConfirmDialogState extends State<LogoutConfirmDialog> {
  PocetNeodeslanych? _pocet;
  bool _odesilam = false;
  String? _zprava;

  @override
  void initState() {
    super.initState();
    _pocet = widget.neodeslane;
  }

  Future<void> _odeslat() async {
    final f = widget.odeslat;
    if (f == null) return;
    final l10n = AppLocalizations.of(context)!;
    setState(() {
      _odesilam = true;
      _zprava = null;
    });
    String zprava;
    PocetNeodeslanych? novy = _pocet;
    try {
      final v = await f();
      novy = v.pocet;
      zprava = !v.pocet.blokuje
          ? l10n.vsOdhlaseniOdeslano
          : l10n.vsOdhlaseniOdeslatSelhalo(v.chyba ?? v.pocet.popisCs());
    } catch (e) {
      zprava = l10n.vsOdhlaseniOdeslatSelhalo('$e');
    }
    if (!mounted) return;
    setState(() {
      _odesilam = false;
      _pocet = novy;
      _zprava = zprava;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final pocet = _pocet;
    final theme = Theme.of(context);
    final error = theme.colorScheme.error;

    return AlertDialog(
      icon: const Icon(Icons.logout),
      title: Text(l10n.logoutConfirmTitle),
      content: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            // ⚠️ Nejdůležitější věta: alarmy. První a vizuálně odlišená —
            // ostatní dopady jsou nepříjemné, tenhle jediný je rizikový.
            Container(
              padding: const EdgeInsets.all(12),
              decoration: BoxDecoration(
                color: error.withValues(alpha: 0.10),
                borderRadius: BorderRadius.circular(10),
                border: Border.all(color: error.withValues(alpha: 0.45)),
              ),
              child: Row(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Icon(Icons.notifications_off_outlined, size: 22, color: error),
                  const SizedBox(width: 10),
                  Expanded(
                    child: Text(
                      l10n.logoutConfirmAlarms,
                      style: theme.textTheme.bodyMedium?.copyWith(
                        fontWeight: FontWeight.w700,
                        color: error,
                      ),
                    ),
                  ),
                ],
              ),
            ),
            const SizedBox(height: 18),
            Text(
              l10n.logoutConfirmListIntro,
              style: theme.textTheme.labelLarge,
            ),
            const SizedBox(height: 8),
            _Bullet(icon: Icons.sensors_off, text: l10n.logoutConfirmBgOff),
            _Bullet(
              icon: Icons.photo_camera_back_outlined,
              text: l10n.logoutConfirmPhotos,
            ),
            _Bullet(
              icon: Icons.check_circle_outline,
              text: l10n.logoutConfirmDataStays,
            ),
            _Bullet(
              icon: Icons.link,
              text: l10n.logoutConfirmCgmStays,
            ),
            _Bullet(
              icon: Icons.wifi_outlined,
              text: l10n.logoutConfirmNeedsInternet,
            ),
            _Bullet(
              icon: Icons.switch_account_outlined,
              text: l10n.logoutConfirmOtherAccount,
            ),
            // ⭐ §3.7 (a): neodeslané záznamy — počet a cesta ven (DK11).
            if (pocet != null && pocet.blokuje) ...[
              const SizedBox(height: 6),
              _Bullet(
                key: const ValueKey('logout-neodeslane'),
                icon: Icons.cloud_upload_outlined,
                text: l10n.vsOdhlaseniNeodeslane(pocet.popisCs()),
              ),
              if (widget.odeslat != null)
                Align(
                  alignment: Alignment.centerLeft,
                  child: OutlinedButton.icon(
                    key: const ValueKey('logout-nejdriv-odeslat'),
                    onPressed: _odesilam ? null : _odeslat,
                    icon: _odesilam
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.cloud_upload_outlined),
                    label: Text(l10n.vsOdhlaseniNejdrivOdeslat),
                  ),
                ),
            ],
            if (_zprava != null) ...[
              const SizedBox(height: 8),
              Text(
                _zprava!,
                key: const ValueKey('logout-odeslani-zprava'),
                style: theme.textTheme.bodyMedium,
              ),
            ],
          ],
        ),
      ),
      // Destruktivní volba vlevo a nenápadná, bezpečná vpravo + autofocus.
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context, true),
          style: TextButton.styleFrom(foregroundColor: error),
          child: Text(l10n.logoutButton),
        ),
        FilledButton(
          autofocus: true,
          onPressed: () => Navigator.pop(context, false),
          child: Text(l10n.cancel),
        ),
      ],
    );
  }
}

/// Řádek výčtu — ikona + text, aby se dopady četly na první pohled.
class _Bullet extends StatelessWidget {
  const _Bullet({super.key, required this.icon, required this.text});

  final IconData icon;
  final String text;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    return Padding(
      padding: const EdgeInsets.only(bottom: 10),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(
            icon,
            size: 18,
            color: theme.textTheme.bodySmall?.color,
          ),
          const SizedBox(width: 10),
          Expanded(
            child: Text(text, style: theme.textTheme.bodyMedium),
          ),
        ],
      ),
    );
  }
}
