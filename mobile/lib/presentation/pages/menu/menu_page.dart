// V3 DESIGN: Menu (hub) — rozcestník dle V3 IA (viz screens.js scrMenu).
// Nahrazuje hamburger drawer jako primární navigaci k sekundárním stránkám.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/config/app_build_info.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/accent_palette.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/repositories/profile_repository.dart'; // N6
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/nastaveni_seznam.dart'
    show kPresahFabu; // NS-1 / N9
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/logout_confirm_dialog.dart';
import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/presentation/widgets/tab_back_handler.dart'
    show NavratNaZacatek, TabNavigace; // B7 (M3)

class MenuPage extends StatefulWidget {
  const MenuPage({super.key});

  @override
  State<MenuPage> createState() => _MenuPageState();
}

class _MenuPageState extends State<MenuPage> {
  /// ⭐ B7 (M3, 30. 9. 2026): 🗣️ tester — po návratu na záložku Menu
  /// zůstalo Menu odscrollované tam, kde byl naposled. Teď ho ťuknutí na
  /// Menu ve spodní liště vždy vrátí na začátek (`TabNavigace.naZacatek`).
  final ScrollController _scroll = ScrollController();
  late final NavratNaZacatek _navrat;

  @override
  void initState() {
    super.initState();
    _navrat = NavratNaZacatek(
      zalozka: TabNavigace.menuIndex,
      controller: _scroll,
    );
  }

  @override
  void dispose() {
    _navrat.dispose();
    _scroll.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).padding.bottom;

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.menuTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
        automaticallyImplyLeading: false,
        // ⭐ Menu pod „+" (29. 10. 2026, majitel „klidne"): řádek „Nastavení"
        // ve výchozí poloze leží pod plovoucím „+" (FAB centerDocked) ⇒
        // klepnutí otevřelo Rychlou akci. Nastavení je teď i tady nahoře;
        // ⛔ z menu se nic neubírá.
        actions: [
          IconButton(
            key: const ValueKey<String>('menu_appbar_settings'),
            icon: const Icon(Icons.settings_outlined),
            tooltip: l10n.settingsTitle,
            onPressed: () => context.push('/settings'),
          ),
        ],
      ),
      // ⭐ RUN5-NAL N9 (31. 10. 2026): seznam KONČÍ nad přesahem „+"
      // (viewport, ⛔ ne jen odsazení obsahu). Dřív šel obsah odscrollovat,
      // ale v klidové poloze ležel pod „+" vždy nějaký řádek (podle výšky
      // telefonu „Katalog jídel") a ťuknutí na něj otevřelo Rychlou akci.
      // Teď pod „+" žádný řádek neleží nikdy. ⛔ Z menu se nic neubírá.
      body: Padding(
        key: const ValueKey<String>('menu_nad_fab'),
        padding: const EdgeInsets.only(bottom: kPresahFabu),
        child: ListView(
          controller: _scroll, // B7 (M3)
          padding: EdgeInsets.fromLTRB(
            18,
            4,
            18,
            16 + bottomInset,
          ),
          children: [
            // ---- Profil header ----
            const _ProfileHeaderCard(),

            // ---- Zdraví ----
            SectionLabel(l10n.menuSectionHealth),
            _menuCard(context, [
              MenuRow(
                icon: Icons.person_outline,
                title: l10n.menuPatientProfile,
                sub: l10n.menuPatientProfileSub,
                onTap: () => context.push('/profile'),
              ),
              MenuRow(
                icon: Icons.sensors,
                title: l10n.drawerSensor,
                sub: 'Libre · Dexcom · Syai', // vlna Syai S1
                onTap: () => context.push('/sensor'),
              ),
              MenuRow(
                icon: Icons.edit_outlined,
                title: l10n.drawerInsulinPens,
                sub: 'NovoPen 6 · NFC',
                onTap: () => context.push('/insulin-pens'),
              ),
              MenuRow(
                icon: Icons.inventory_2_outlined,
                title: l10n.suppliesTitle,
                sub: l10n.supplyMenuSubtitle,
                onTap: () => context.push('/supplies'),
              ),
              // Katalog „Čím léčím hypoglykémii" — gramy + typ cukru.
              // Edukace („proč hroznový cukr") patří sem, do klidného momentu;
              // při samotné léčbě se nepoučuje.
              MenuRow(
                icon: Icons.healing_outlined,
                title: l10n.rescueItemsTitle,
                sub: l10n.rescueItemsMenuSub,
                onTap: () => context.push('/rescue-items'),
              ),
              MenuRow(
                icon: Icons.science_outlined,
                title: l10n.menuPatientCard,
                sub: l10n.menuPatientCardSub,
                onTap: () => context.push('/labs'),
              ),
              MenuRow(
                icon: Icons.monitor_heart_outlined,
                title: l10n.menuHealthWearables,
                sub: 'Oura · Garmin · Health Connect',
                onTap: () => context.push('/health-hub'),
              ),
            ]),

            // ---- Záznamy & data ----
            SectionLabel(l10n.menuSectionRecords),
            _menuCard(context, [
              MenuRow(
                icon: Icons.restaurant_menu,
                title: l10n.mealsCatalogTitle,
                sub: l10n.menuMealsCatalogSub,
                onTap: () => context.push('/meals-catalog'),
              ),
              MenuRow(
                icon: Icons.notifications_outlined,
                title: l10n.notificationsTitle,
                sub: l10n.menuNotificationsSub,
                onTap: () => context.push('/notifications'),
              ),
              // N-READ (2026-08): archiv notifikací (plný text i po smazání
              // z notifikační lišty).
              MenuRow(
                icon: Icons.history,
                title: l10n.notifHistoryTitle,
                sub: l10n.menuNotifHistorySub,
                onTap: () => context.push('/notification-history'),
              ),
              MenuRow(
                icon: Icons.upload_file_outlined,
                title: l10n.menuExport,
                sub: l10n.menuExportSub,
                onTap: () => context.push('/export'),
              ),
              // ⭐ RUN10 (13. 11. 2026, majitel): „darovani dat dal z nastaveni
              // dolu do Menu at je rychleji a snadneji nalezitelne". Odkaz
              // v Nastavení › Soukromí zůstává. ⛔ Nic z alarmové cesty.
              MenuRow(
                key: const ValueKey<String>('menu_donation'),
                icon: Icons.volunteer_activism_outlined,
                title: l10n.f9DlazdiceNazev,
                sub: l10n.f9DlazdicePodtitul,
                onTap: () => context.push('/donation'),
              ),
            ]),

            // ---- Aplikace ----
            SectionLabel(l10n.menuSectionApp),
            _menuCard(context, [
              MenuRow(
                icon: Icons.settings_outlined,
                title: l10n.settingsTitle,
                sub: l10n.menuSettingsSub,
                onTap: () => context.push('/settings'),
              ),
              MenuRow(
                icon: Icons.logout,
                iconColor: context.gb.bad,
                titleColor: context.gb.bad,
                title: l10n.logoutButton,
                trailing: const SizedBox.shrink(),
                onTap: () => _logout(context),
              ),
            ]),

            // ⭐ 2026-09-08: bylo tu natvrdo „GlucoBite · V3".
            //
            // 🪤 `V3` bylo označení DESIGNU (tmavý motiv, nové rozvržení),
            // ⛔ ne verze aplikace — jenže na patičce pod menu to nikdo jinak
            // než jako verzi nepřečte. ⇒ Uživatel viděl „V3", zatímco appka
            // byla `1.1.0+3`, dohled hlásil `1.1.0+3` a hlášení o pádu taky.
            // ⛔ Čtvrté číslo, které se tvářilo jako verze a bylo jediné
            // špatně.
            //
            // ⭐ Teď je to `AppBuildInfo.display` — ⛔ TÝŽ zdroj jako
            // v Nastavení, v dohledu i v hlášení o pádu. Hlídá ho test proti
            // `pubspec.yaml`, takže se nemůže tiše rozejít.
            // ⛔ Nevracej sem konstantu; verze v repu žije na JEDNOM místě.
            Padding(
              padding: const EdgeInsets.symmetric(vertical: 20),
              child: Center(
                child: Text(
                  'GlucoBite · ${AppBuildInfo.display}',
                  style: DT.font(fontSize: 12, color: context.gb.text3),
                ),
              ),
            ),
          ],
        ),
      ),
    );
  }

  /// Karta s menu řádky oddělenými 1px linkou (CSS `.mrow + .mrow`).
  static Widget _menuCard(BuildContext context, List<Widget> rows) {
    final children = <Widget>[];
    for (var i = 0; i < rows.length; i++) {
      if (i > 0) {
        children.add(Divider(height: 1, color: context.gb.border));
      }
      children.add(rows[i]);
    }
    return AppCard(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
      child: Column(children: children),
    );
  }

  static Future<void> _logout(BuildContext context) async {
    // 2026-08-26: odhlášení zastaví alarmy na hypo/hyper → nikdy bez potvrzení.
    // Logika odhlášení níže je beze změny, jen se jí předřadil dialog.
    if (!await showLogoutConfirmDialog(context)) return;
    if (!context.mounted) return;
    await getIt<UserSettingsService>().setWasLoggedIn(true);
    await getIt<AuthRepository>().logout();
    if (context.mounted) context.go('/login');
  }
}

/// ⭐ RUN5-NAL N6 (31. 10. 2026): jméno a iniciály hlavičky Menu.
/// Vyplněné „Jméno a příjmení" (profil, U4) má přednost; jinak se jméno
/// poskládá z části e-mailu před „@" (dřívější chování); nic ⇒ `null`
/// (hlavička ukáže ikonu osoby).
@visibleForTesting
({String jmeno, String inicialy})? jmenoHlavickyMenu({
  String? jmeno,
  String? prijmeni,
  String? email,
}) {
  final casti = <String>[
    for (final c in <String?>[jmeno, prijmeni])
      if (c != null && c.trim().isNotEmpty) c.trim(),
  ];
  if (casti.isNotEmpty) {
    return (
      jmeno: casti.join(' '),
      inicialy: casti.take(2).map((p) => p[0].toUpperCase()).join(),
    );
  }
  if (email == null || email.isEmpty) return null;
  final parts = email
      .split('@')
      .first
      .split(RegExp(r'[._\-]+'))
      .where((p) => p.isNotEmpty)
      .toList();
  if (parts.isEmpty) return null;
  return (
    jmeno: parts.map((p) => '${p[0].toUpperCase()}${p.substring(1)}').join(' '),
    inicialy: parts.take(2).map((p) => p[0].toUpperCase()).join(),
  );
}

/// V3 DESIGN: Hlavička s avatarem a identitou uživatele.
/// Jméno/iniciály z profilu (N6), záloha z přihlašovacího e-mailu —
/// žádné hardcoded iniciály; fallback je ikona osoby.
class _ProfileHeaderCard extends StatefulWidget {
  const _ProfileHeaderCard();

  @override
  State<_ProfileHeaderCard> createState() => _ProfileHeaderCardState();
}

class _ProfileHeaderCardState extends State<_ProfileHeaderCard> {
  String? _displayName;
  String? _initials;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    // ⭐ RUN5-NAL N6 (31. 10. 2026): NEJDŘÍV „Jméno a příjmení" z profilu
    // (Účet a identita). Jméno poskládané z e-mailu („Navod Novy") je jen
    // záloha, když jméno vyplněné není / profil se nenačte (offline).
    String? jmeno;
    String? prijmeni;
    try {
      if (getIt.isRegistered<ProfileRepository>()) {
        final profil = await getIt<ProfileRepository>()
            .getProfile()
            .timeout(const Duration(seconds: 8));
        jmeno = profil?['first_name']?.toString();
        prijmeni = profil?['last_name']?.toString();
      }
    } catch (_) {
      // Offline / chyba ⇒ záloha z e-mailu.
    }
    String? email;
    try {
      final creds =
          await getIt<UserSettingsService>().getBiometricCredentials();
      email = creds?.email;
    } catch (_) {
      // Bez uložených údajů — zůstává fallback.
    }
    final vysledek = jmenoHlavickyMenu(
      jmeno: jmeno,
      prijmeni: prijmeni,
      email: email,
    );
    if (vysledek == null || !mounted) return;
    setState(() {
      _displayName = vysledek.jmeno;
      _initials = vysledek.inicialy;
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AppCard(
      // U4 (2026-07): jméno nahoře → ÚČET/IDENTITA (jméno, příjmení, adresa,
      // email, změna hesla). Klinický profil (ICR/ISF/cíle…) je 1. položka
      // menu níže → /profile.
      onTap: () => context.push('/account'),
      child: Row(
        children: [
          Container(
            width: 52,
            height: 52,
            // 🎨 T2-A (PŘEDAT T1-F): akcent z tématu (výchozí měděná).
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              gradient: LinearGradient(
                begin: Alignment.topLeft,
                end: Alignment.bottomRight,
                colors: [
                  AccentPalette.of(context).accentStrong,
                  AccentPalette.of(context).accentPress,
                ],
              ),
            ),
            alignment: Alignment.center,
            child: _initials != null
                ? Text(
                    _initials!,
                    style: DT.font(
                      fontSize: 19,
                      fontWeight: FontWeight.w800,
                      color: SemanticColors.naMediAvatar,
                    ),
                  )
                : const Icon(Icons.person, size: 26, color: SemanticColors.naMediAvatar),
          ),
          const SizedBox(width: 14),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  _displayName ?? l10n.menuMyProfile,
                  overflow: TextOverflow.ellipsis,
                  style: DT.font(color: context.gb.text, fontSize: 17, fontWeight: FontWeight.w800),
                ),
                const SizedBox(height: 2),
                Text(
                  // U4: hlavička nově vede na účet/identitu.
                  l10n.menuAccountSub,
                  style: DT.font(fontSize: 13, color: context.gb.text2),
                ),
              ],
            ),
          ),
          Icon(Icons.chevron_right, size: 20, color: context.gb.text3),
        ],
      ),
    );
  }
}
