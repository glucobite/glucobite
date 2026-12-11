import 'dart:async';

import 'package:flutter/material.dart';
import 'package:glucobite_alarm/glucobite_alarm.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/router/app_router.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/iob_parametry_service.dart'; // B7
import 'package:mobile/core/services/notification_center.dart';
import 'package:mobile/core/services/platnost_prihlaseni.dart'; // U9
import 'package:mobile/core/services/vynucene_odhlaseni.dart'; // U9
import 'package:mobile/core/services/timezone_sync_service.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/utils/pen_scan_helper.dart';
import 'package:mobile/presentation/widgets/fab_akce_definice.dart'; // U15
import 'package:mobile/presentation/widgets/fab_akce_poradi.dart'; // U10
import 'package:mobile/presentation/widgets/fab_akce_sheet.dart'; // U10
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart';
import 'package:mobile/presentation/widgets/notification_detail_dialog.dart';
import 'package:mobile/presentation/widgets/rescue_dialog.dart';
import 'package:mobile/presentation/widgets/tab_back_handler.dart';
import 'package:mobile/presentation/widgets/zmena_pasma_dialog.dart'; // RUN4-TZ
import 'package:mobile/core/theme/semantic_colors.dart';

/// V3 DESIGN: Main app scaffold — spodní lišta se 4 taby
/// (Přehled | Deník | Statistiky | Menu) + vyvýšený centrální FAB,
/// který otevírá akční sheet (Glykémie / Inzulín / Pero / Jídlo).
///
/// Dřívější 5-tabový model (M120/M128) nahrazen dle V3 IA.
class MainScaffold extends StatefulWidget {
  final StatefulNavigationShell navigationShell;

  /// ⭐ RUN10: `true` ⇒ bez plovoucího „+" (průvodce darováním — „+"
  /// zakrýval tlačítka). Počítá router přes [bezFabuNaCeste].
  final bool bezFabu;

  const MainScaffold({
    super.key,
    required this.navigationShell,
    this.bezFabu = false,
  });

  @override
  State<MainScaffold> createState() => _MainScaffoldState();
}

class _MainScaffoldState extends State<MainScaffold>
    with WidgetsBindingObserver {
  /// T1-04 / O1 A (29. 9. 2026): Menu z jiné záložky ⇒ vždy kořen Menu;
  /// opětovné ťuknutí na aktivní záložku ⇒ její začátek. ⛔ Rozpracovaný
  /// formulář se nezahodí (pak jako dřív). Celá logika + test:
  /// [TabNavigace] (`tab_back_handler.dart`). Dřív tu bylo jen
  /// `goBranch(index)` ⇒ Menu obnovilo poslední podstránku a opětovné
  /// ťuknutí nedělalo nic.
  void _onTabTapped(int index) {
    TabNavigace.onTabTapped(
      shell: widget.navigationShell,
      index: index,
      branchNavigatorKeys: AppRouter.branchNavigatorKeys,
    );
  }

  // ── N-READ (2026-08): dialog s plným textem po klepnutí na notifikaci ──
  //
  // Klepnutí na TĚLO notifikace dosud jen otevřelo appku a text se ztratil.
  // Globální handler ([NotificationCenter.markPendingOpen]) teď zapíše
  // `histId` do SharedPreferences (funguje i z background isolatu) a tady ho
  // vyzvedneme. Tři spouštěče pokrývají všechny tři stavy appky:
  //   1) COLD START (appka byla zabitá)   → initState + getNotificationApp-
  //      LaunchDetails ([NotificationCenter.captureLaunchDetails]),
  //   2) POZADÍ (appka běžela)            → lifecycle `resumed`,
  //   3) POPŘEDÍ (appka byla vidět)       → [pendingOpenSignal] (bez `resumed`).
  //
  // MainScaffold je shell VŠECH 4 tabů, takže je při klepnutí prakticky vždy
  // namountovaný. Dialog se ukáže přes rootNavigator → nezasahuje do
  // BackButtonListeneru ani do navigačního stacku větví.
  /// Re-entrance guard. Nastavuje se SYNCHRONNĚ na začátku (Dart isolate je
  /// jednovláknový), takže `resumed` + `pendingOpenSignal` ve stejném tiku
  /// nikdy neotevřou dialog dvakrát.
  bool _notifBusy = false;

  /// ⭐ B7: hlídání stáří parametrů aktivního inzulinu (obnova, když je
  /// poslední načtení starší než `IobParametryService.maxStari`).
  Timer? _iobParametryTimer;

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    // ⭐ B7 (medicínský audit 2026-10): po přihlášení / startu načíst
    // parametry aktivního inzulinu účtu ze serveru (MainScaffold se mountne
    // až po přihlášení). Fire-and-forget, nikdy nehází, ⛔ nesahá na alarmy.
    unawaited(IobParametryService.instance.obnovKdyzTreba());
    _iobParametryTimer = Timer.periodic(
      const Duration(minutes: 15),
      (_) => unawaited(IobParametryService.instance.obnovKdyzTreba()),
    );
    NotificationCenter.pendingOpenSignal.addListener(_onPendingSignal);
    // RUN4-TZ: upozornění na změnu časového pásma (ICR / ISF po přeletu
    // upravuje člověk sám). Fire-and-forget, ⛔ nesahá na alarmy ani dávku.
    TimezoneSyncService.cekajiciZmena.addListener(_onZmenaPasma);
    WidgetsBinding.instance.addPostFrameCallback((_) async {
      await NotificationCenter.captureLaunchDetails();
      await _showPendingNotification();
      await TimezoneSyncService.instance.nactiCekajiciZmenu();
      _onZmenaPasma();
    });
  }

  /// RUN4-TZ: dialog „Změnilo se časové pásmo" je právě otevřený.
  bool _tzDialogOtevreny = false;

  /// RUN4-TZ: ukaž čekající upozornění na změnu pásma (nejvýš jeden dialog).
  /// ⛔ Nikdy nehází; ⛔ žádný poměr ani nastavení dávky se nemění.
  void _onZmenaPasma() {
    final zmena = TimezoneSyncService.cekajiciZmena.value;
    if (zmena == null || _tzDialogOtevreny || !mounted) return;
    _tzDialogOtevreny = true;
    unawaited(() async {
      try {
        await ukazUpozorneniNaZmenuPasma(
          context,
          zmena,
          potvrd: TimezoneSyncService.instance.potvrdUpozorneni,
        );
      } catch (e) {
        debugPrint('[tz] ⚠️ dialog změny pásma selhal: $e');
      } finally {
        _tzDialogOtevreny = false;
      }
    }());
  }

  @override
  void dispose() {
    _iobParametryTimer?.cancel(); // B7
    NotificationCenter.pendingOpenSignal.removeListener(_onPendingSignal);
    TimezoneSyncService.cekajiciZmena.removeListener(_onZmenaPasma);
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  void _onPendingSignal() {
    unawaited(_showPendingNotification());
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) {
      // ⭐ 1.50.0: aplikace v popředí = uživatel o alarmu ví ⇒ vlastní
      // přehrávač „dokola“ ztichne (upozornění v liště zůstane). Nikdy nehází.
      // KD-1 (KONTROLA-KOD-1.50.0): až když hraje aspoň 5 s — obrazovka, která
      // se sama rozsvítí přímo do appky, ho hned nevypne.
      unawaited(GlucobiteAlarm.stopPoNavratu());
      unawaited(_showPendingNotification());
      // 2026-09-21: oprávnění (notifikace / baterie / přesné budíky) se mění
      // v SYSTÉMOVÉM nastavení, tedy vždycky mimo appku. Cache pro provozní
      // tep se do té doby plnila jen při startu appky → dohled dostával
      // hodnotu klidně dny starou. Návrat do popředí je jediné místo, o
      // kterém VÍME, že po takové změně proběhne. MainScaffold je shell
      // všech 4 tabů — je namountovaný, ať se uživatel vrací kamkoli.
      // Fire-and-forget, nikdy nehází, ⛔ nesahá na alarmovou cestu.
      unawaited(BackgroundCgmService.refreshPermissionCacheForHeartbeat());
      // 23. 9. 2026 („zóna pacienta na VŠE"): po přeletu se zóna zařízení
      // změní vždycky MIMO appku. Do té doby se do profilu posílala jen při
      // startu → server (report, agregace Garminu, noční okno dohledu) jel
      // na staré zóně, dokud uživatel appku nezabil. Brzda je uvnitř služby:
      // znovu se DETEKUJE (lokálně), request jde JEN při skutečné změně a
      // nejdřív po 5 minutách od poslední kontroly. Fire-and-forget, nikdy
      // nehází, ⛔ nesahá na alarmovou cestu glykémie.
      unawaited(TimezoneSyncService.instance.syncOnResume());
      // RUN4-TZ: nepotvrzené upozornění (zavřené tlačítkem Zpět) znovu.
      _onZmenaPasma();
      // ⭐ B7: parametry aktivního inzulinu — změnit je mohl i správce na
      // žádost uživatele nebo jiný telefon. Brzda (1 min) je ve službě.
      // Fire-and-forget, nikdy nehází, ⛔ nesahá na alarmovou cestu.
      unawaited(IobParametryService.instance.priNavratuDoPopredi());
    }
  }

  Future<void> _showPendingNotification() async {
    if (_notifBusy) return;
    _notifBusy = true;
    try {
      final tap = await NotificationCenter.consumePendingTap();
      if (tap == null || !mounted) return;
      // ⭐ K3-4 / NEW19 (V4-A): notifikace bez tlačítek ⇒ klepnutí vede na
      // PŘÍSLUŠNÉ MÍSTO (připomínka dávky → zápis dávky / NFC sken; náplň
      // a jehla → obrazovka per; ⭐ O105 → B (V4-20): pizza „klikněte pro
      // záznam dávky" → zápis dávky, nic se samo neuloží). Ostatní (alarmy,
      // po jídle…) beze změny: dialog s plným textem.
      final target = tap.target;
      if (target != null) {
        _otevritMistoZNotifikace(target);
        return;
      }
      final entry = tap.entry;
      if (entry == null) return;
      await NotificationDetailDialog.show(context, entry);
    } catch (e) {
      debugPrint('[MainScaffold] notif dialog error: $e');
    } finally {
      _notifBusy = false;
    }
  }

  /// ⭐ K3-4: „ať mě prostě notifikace pošle do appky … na příslušné
  /// relevantní místo, kde akce mohu provést".
  /// Nečeká se na zavření stránky (jinak by `_notifBusy` blokoval další
  /// klepnutí, dokud je uživatel na zápisu dávky).
  void _otevritMistoZNotifikace(NotifTapTarget target) {
    switch (target) {
      case NotifTapTarget.zapisDavky:
        unawaited(context.push('/insulin-entry'));
      case NotifTapTarget.nfcSken:
        unawaited(showPenScanSheet(context));
      case NotifTapTarget.peroNaplin:
      case NotifTapTarget.peroJehla:
        // Dialog pera: „Vyměnil jsem náplň" / „Vyměnil jsem jehlu".
        unawaited(context.push('/insulin-pens'));
      case NotifTapTarget.prihlaseni:
        // 🔴 U9: „odhlášeno od serveru" (z pozadí) ⇒ rovnou přihlášení.
        unawaited(_otevritPrihlaseniZNotifikace());
    }
  }

  /// 🔴 U9: klepnutí na „odhlášeno od serveru" ⇒ přihlášení. ⛔ Jen pokud
  /// odhlášení pořád trvá — klepnutí doručené až PO přihlášení (čekající
  /// klepnutí žije 10 min) ⛔ nesmí otevřít přihlášení podruhé.
  Future<void> _otevritPrihlaseniZNotifikace() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      if (!VynuceneOdhlaseni.cekaNaPrihlaseni(prefs) || !mounted) return;
      unawaited(context.push(kZnovuPrihlaseniRoute));
    } catch (e) {
      debugPrint('[MainScaffold] prihlaseni z notifikace: $e');
    }
  }

  // AUDIT-FIX 2026-06 v6: systémové Zpět přes BackButtonListener (níže v build).
  //
  // PROČ ne PopScope: go_router 13.x na KOŘENI taby PopScope větve nekonzultuje
  // (pop řeší svou logikou a propadne do systému → appka se zavřela). v5
  // (per-branch PopScope) z toho důvodu nefungovalo. BackButtonListener se ale
  // napojí přímo na BackButtonDispatcher (stejný kanál, kterým Zpět prokazatelně
  // dorazí — pushnuté stránky se popnou správně), takže stisk zachytíme DŘÍV,
  // než go_router rozhodne o ukončení.
  static DateTime? _lastBackPress;

  /// Vrať `true` = stisk jsme zpracovali (nepropaguj dál), `false` = nech
  /// go_router/systém pokračovat (popne detail / ukončí appku).
  Future<bool> _handleBack() async {
    final shell = widget.navigationShell;

    // 1) Je něco nad kořenem záložky?
    //    🟠 RUN5-K9: nejdřív list / dialog / stránka na KOŘENOVÉM navigátoru
    //    (karta výpočtu dávky N8, dialog notifikace, Profil) — ty se zavřou
    //    první. Dřív se vracelo `false` a go_router popnul větev POD listem.
    //    Pak detail ve větvi → go_router ho popne jako dřív („Zpět = o krok").
    final branchNav =
        AppRouter.branchNavigatorKeys[shell.currentIndex].currentState;
    final rootNav = Navigator.maybeOf(context, rootNavigator: true);
    final nadKorenem = await TabNavigace.zpetNadKorenemZalozky(
      rootNav: rootNav,
      branchNav: branchNav,
    );
    if (nadKorenem != null) return nadKorenem;
    if (!mounted) return true;

    // 2) Jsme na kořeni taby:
    if (shell.currentIndex != 0) {
      // 💉 B7 (M1): přepnutí záložky = „opuštění obrazovky" (Deník znovu
      // schová dočasně ukázané prostřiky).
      TabNavigace.oznamitZmenuZalozky();
      shell.goBranch(0); // jiná taba → na Přehled
      return true;
    }

    // 3) Na Přehledu: dvojí stisk do 2 s ukončí appku.
    final now = DateTime.now();
    if (_lastBackPress != null &&
        now.difference(_lastBackPress!) < const Duration(seconds: 2)) {
      return false; // propadne dál → appka se ukončí
    }
    _lastBackPress = now;
    final l10n = AppLocalizations.of(context)!;
    ScaffoldMessenger.of(context)
      ..hideCurrentSnackBar()
      ..showSnackBar(
        SnackBar(
          content: Text(l10n.navBackAgainToExit),
          duration: const Duration(seconds: 2),
          behavior: SnackBarBehavior.floating,
        ),
      );
    return true;
  }

  // ---------------------------------------------------------------------
  // V3 DESIGN: Akční sheet (FAB) — Glykémie / Inzulín / Pero / Jídlo.
  // 🧩 U10 (16. 10. 2026): dlaždice v uživatelově pořadí, skrývání
  // (🔴 Hypo nikdy), režim úprav podržením — vše v `fab_akce_sheet.dart`.
  // ⛔ Akce dlaždic (co dělají) jsou TADY a beze změny proti 1.31.1 (U10).
  // ---------------------------------------------------------------------
  Future<void> _openActionSheet() async {
    // Pořadí + tip. ⛔ Cokoli selže ⇒ výchozí pořadí, list se otevře vždy
    // (Hypo pod „+" nesmí záviset na úložišti).
    var rozvrzeni = FabAkceRozvrzeni.vychozi;
    var ukazTip = false;
    SharedPreferences? prefs;
    try {
      prefs = await SharedPreferences.getInstance();
      rozvrzeni = FabAkceUloziste.nacti(prefs);
      ukazTip = await FabAkceUloziste.tipPoprve(prefs);
    } catch (e) {
      debugPrint('[MainScaffold] poradi dlazdic pod +: $e');
    }
    if (!mounted) return;
    final l10n = AppLocalizations.of(context)!;
    await showModalBottomSheet<void>(
      context: context,
      // 2026-06-18: isScrollControlled = sheet se přizpůsobí výšce obsahu
      // (6 dlaždic) a SafeArea níže odsadí spodní android lištu, takže
      // Pero/Jídlo už nelezou pod navigační lištu.
      isScrollControlled: true,
      // ⭐ U12 / B12 (zkušebna U11): při písmu 200 % list vyrostl pod
      // stavový řádek telefonu a nadpis „Rychlá akce" byl schovaný pod ním.
      useSafeArea: true,
      backgroundColor: context.gb.surface,
      shape: RoundedRectangleBorder(
        borderRadius: const BorderRadius.vertical(top: Radius.circular(26)),
        side: BorderSide(color: context.gb.border2),
      ),
      builder: (ctx) {
        // 🧩 U15 / K-U10-1: definice na jednom místě (`fab_akce_definice.dart`),
        // volá je i test (tabulka ID ⇒ cíl). ⛔ Akce beze změny proti U10.
        final definice = fabAkceDefinice(
          l10n: l10n,
          accent: AccentPalette.of(ctx),
          zavriList: () => Navigator.pop(ctx),
          otevriHypo: () => RescueDialog.show(context, cgmValue: null),
          // Reuse existující pen scan helper (M128/M129).
          otevriPero: () => showPenScanSheet(context),
          otevriTrasu: (trasa) => unawaited(context.push(trasa)),
          barvy: ctx.gb,
        );
        return SafeArea(
          child: FabAkceSheet(
            definice: definice,
            rozvrzeni: rozvrzeni,
            ukazTip: ukazTip,
            // Ukládá se hned po každé změně (i zavření přejetím dolů nic
            // neztratí).
            onZmena: (r) {
              final p = prefs;
              if (p != null) unawaited(FabAkceUloziste.uloz(p, r));
            },
          ),
        );
      },
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    // AUDIT-FIX 2026-06 v6: BackButtonListener zachytí systémové Zpět dřív, než
    // go_router rozhodne o ukončení (viz _handleBack). Funguje i na kořeni taby,
    // kde PopScope větve go_router obcházel.
    return BackButtonListener(
      onBackButtonPressed: _handleBack,
      child: Scaffold(
        body: widget.navigationShell,
        // V3 DESIGN: vyvýšený centrální FAB (62px, copper gradient).
        // 🔴 U6-1: s otevřenou klávesnicí se FAB schová (dřív vyjel nad
        // klávesnici doprostřed obsahu). Viz `nad_spodni_listou.dart`.
        // ⭐ RUN10: na obrazovkách darování dat bez „+" (zakrýval tlačítka
        // průvodce) — `bezFabuNaCeste` v `nad_spodni_listou.dart`.
        floatingActionButton: widget.bezFabu
            ? null
            : fabMimoKlavesnici(context, _Fab(onPressed: _openActionSheet)),
        floatingActionButtonLocation: FloatingActionButtonLocation.centerDocked,
        bottomNavigationBar: V3NavBar(
          currentIndex: widget.navigationShell.currentIndex,
          onTap: _onTabTapped,
          labels: [
            l10n.navOverview, // Přehled
            l10n.navDiary, // Deník
            l10n.navStatistics, // Statistiky
            l10n.navMenu, // Menu
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// V3 DESIGN: Spodní lišta — 4 položky + mezera pro FAB uprostřed.
// ---------------------------------------------------------------------------
///
/// 🎨 T2-A (PŘEDAT T1-F): aktivní záložka má barvu AKCENTU z tématu
/// (`AccentPalette.of`, výchozí měděná = dnešní barva). Veřejná kvůli
/// testu `t2a_akcent_zalozka_2026_09_30_test.dart`.
class V3NavBar extends StatelessWidget {
  const V3NavBar({
    super.key,
    required this.currentIndex,
    required this.onTap,
    required this.labels,
  });

  final int currentIndex;
  final ValueChanged<int> onTap;
  final List<String> labels;

  static const _icons = [
    Icons.grid_view_outlined,
    Icons.menu_book_outlined,
    Icons.bar_chart_outlined,
    Icons.menu,
  ];
  static const _activeIcons = [
    Icons.grid_view_rounded,
    Icons.menu_book,
    Icons.bar_chart,
    Icons.menu,
  ];

  @override
  Widget build(BuildContext context) {
    return Container(
      decoration: BoxDecoration(
        color: context.gb.bg,
        border: Border(top: BorderSide(color: context.gb.border)),
      ),
      child: SafeArea(
        top: false,
        child: SizedBox(
          height: 64,
          child: Row(
            children: [
              _item(context, 0),
              _item(context, 1),
              // Mezera pro centrální FAB.
              const SizedBox(width: 76),
              _item(context, 2),
              _item(context, 3),
            ],
          ),
        ),
      ),
    );
  }

  Widget _item(BuildContext context, int index) {
    final active = index == currentIndex;
    final color = active ? AccentPalette.of(context).accent : context.gb.text3;
    return Expanded(
      child: InkWell(
        onTap: () => onTap(index),
        child: Column(
          mainAxisAlignment: MainAxisAlignment.center,
          children: [
            Icon(
              active ? _activeIcons[index] : _icons[index],
              size: 23,
              color: color,
            ),
            const SizedBox(height: 4),
            Text(
              labels[index],
              maxLines: 1,
              overflow: TextOverflow.ellipsis,
              style: DT.font(
                fontSize: 11,
                fontWeight: FontWeight.w600,
                color: color,
              ),
            ),
          ],
        ),
      ),
    );
  }
}

// ---------------------------------------------------------------------------
// V3 DESIGN: FAB — 62px kruh, copper gradient, 4px border v barvě pozadí.
// ---------------------------------------------------------------------------
class _Fab extends StatelessWidget {
  const _Fab({required this.onPressed});

  final VoidCallback onPressed;

  @override
  Widget build(BuildContext context) {
    // 🎨 T2-A (PŘEDAT T1-F): FAB v akcentu z tématu (výchozí měděná).
    final accent = AccentPalette.of(context);
    return Container(
      width: 62,
      height: 62,
      decoration: BoxDecoration(
        shape: BoxShape.circle,
        gradient: LinearGradient(
          begin: Alignment.topLeft,
          end: Alignment.bottomRight,
          colors: [accent.accentStrong, accent.accentPress],
        ),
        border: Border.all(color: context.gb.bg, width: 4),
        boxShadow: [
          BoxShadow(
            color: accent.accent.withValues(alpha: 0.36),
            blurRadius: 22,
            offset: const Offset(0, 8),
          ),
          BoxShadow(
            color: SemanticColors.stin.withValues(alpha: 0.4),
            blurRadius: 6,
            offset: const Offset(0, 2),
          ),
        ],
      ),
      child: Material(
        color: Colors.transparent,
        shape: const CircleBorder(),
        child: InkWell(
          onTap: onPressed,
          customBorder: const CircleBorder(),
          // Pod výchozí měděnou 1:1 dnešní barva, jinak `onAccent` akcentu.
          child: Icon(
            Icons.add,
            size: 30,
            color: accent == AccentPalette.copper
                ? SemanticColors.naMediFab
                : accent.onAccent,
          ),
        ),
      ),
    );
  }
}
