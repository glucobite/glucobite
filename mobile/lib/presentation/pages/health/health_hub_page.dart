// Health hub — jeden rozcestník pro všechny zdravotní/wearable integrace.
//
// Nahrazuje 3 samostatné řádky v sekci "Zdraví" menu (přehled dat, Garmin CIQ,
// nastavení Health Connect) a zároveň sem přidává připojení Oura Ringu.
// POZOR: pouze reorganizace navigace — NEZASAHUJE do datové pipeline Garmin CIQ
// (widget token / real-time readings). Cílové stránky zůstávají beze změny.
import 'dart:async' show unawaited;

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/data_source_contradiction_notifier.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/remote/data_sources_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/health/data_source_hint_l10n.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';
import 'package:mobile/presentation/widgets/oura_connection_tile.dart';

/// ⭐ U4 (11. 10. 2026): den posledních dat zdroje („data nechodí od …")
/// podle jazyka appky — cs / sk „6. 9.", en „6/9" (ARB
/// `sensorStatusDayMonth`, vzor U3-3). Chybějící čas ⇒ „—", ⛔ nikdy
/// smyšlené datum (DK11).
String textDneZdrojeDat(AppLocalizations l10n, DateTime? t) {
  if (t == null) return '—';
  return l10n.sensorStatusDayMonth(t.day, t.month);
}

/// Centrální hub pro zdraví & wearables: přehled dat + připojená zařízení
/// (Oura, Garmin Connect IQ, Health Connect).
/// ⭐ U12 / B15: „Používáte, ale není připojeno" jen u výslovného záměru
/// `use`; `null` (nic nezvoleno) / jiný záměr ⇒ neutrální „Nepřipojeno".
@visibleForTesting
bool nepripojenoUzivatelPouziva(DataSource s) =>
    s.intent == DataSourceIntent.use;

class HealthHubPage extends StatelessWidget {
  const HealthHubPage({super.key});

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final bottomInset = MediaQuery.of(context).padding.bottom;

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text(l10n.healthHubTitle, style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(18, 4, 18, 24 + bottomInset),
        children: [
          // ---- Moje zdroje dat (2026-09) ----
          // ⭐ Samostatná, POPISNÁ vrstva nad zbytkem hubu: co uživatel od
          // kterého wearablu chce (používám / pauza / nepoužívám) + stav ze
          // serveru. Když její GET selže, ukáže se jen chyba v TÉHLE kartě —
          // Oura dlaždice, párování Garmin i Health Connect níže musí fungovat
          // dál (nemají na ní žádnou závislost).
          const _DataSourcesSection(),

          // ---- Přehled ----
          SectionLabel(l10n.healthHubSectionOverview),
          _menuCard(context, [
            MenuRow(
              icon: Icons.monitor_heart_outlined,
              title: l10n.healthHubDataOverview,
              sub: l10n.healthHubDataOverviewSub,
              onTap: () => context.push('/garmin-dashboard'),
            ),
          ]),
          const SizedBox(height: 10),
          // U3 (2026-07): „Zdroje dat – priorita" jako VLASTNÍ položka hned za
          // „Přehled dat" — přesunuto z Health Connect stránky
          // (garmin_setup_page), kde bylo schované dole.
          // 2026-08: už NE rozbalovací dlaždice, ale vlastní obrazovka —
          // rodin metrik je osm a u každé musí být napsáno, proč je výchozí
          // pořadí takové; inline se to nedalo přečíst.
          _menuCard(context, [
            MenuRow(
              icon: Icons.tune,
              title: l10n.healthHubSourcePriority,
              sub: l10n.healthHubSourcePrioritySub,
              onTap: () => context.push('/wearable-source-priority'),
            ),
          ]),

          // ---- Připojená zařízení ----
          SectionLabel(l10n.healthHubSectionDevices),
          // U1 (2026-07): Oura sjednocena do STEJNÉHO vzoru jako Garmin/Health
          // Connect — sbalená položka, která se po rozkliknutí rozbalí do
          // connect/login karty UVNITŘ (dřív to byla vždy rozbalená karta, co
          // vypadala jinak než ostatní zařízení).
          _ExpandableMenuTile(
            icon: Icons.radio_button_unchecked,
            title: 'Oura Ring', // vlastní jméno produktu — nepřekládá se
            sub: l10n.healthHubOuraSub,
            child: const OuraConnectionTile(),
          ),
          const SizedBox(height: 10),
          // Dexcom přesunut do Senzor → Dexcom (patří k CGM, ne k wearables).
          _menuCard(context, [
            // Widget v2 (2026-08): hlavní cesta k připojení hodinek — párovací
            // kód místo ručního vkládání tokenu do zdrojáku widgetu (M146).
            //
            // ⭐ 2026-08-27: směr párování se OTOČIL. Kód nevydává appka, ale
            // hodinky (u sideloadované Connect IQ aplikace se kód nemá kam
            // zadat — v Garmin Connect Mobile se neobjeví). Popisek proto říká
            // OPSAT, ne „zobrazit" — jinak by uživatel na obrazovce marně
            // hledal tlačítko na vygenerování kódu.
            MenuRow(
              icon: Icons.watch_outlined,
              title: l10n.healthHubGarminPair,
              sub: l10n.healthHubGarminPairSub,
              onTap: () => context.push('/garmin-pair'),
            ),
            // ⛔ ODEBRÁNO 2026-09-04: řádek „Garmin — starý widget (token)"
            // (→ routa `/garmin-ciq`, `GarminCIQSettingsPage`).
            //
            // PROČ: byla to nejhorší past v celé appce — selhávala TIŠE a
            // navíc LŽIVĚ ZELENĚ. Tlačítko „Vygenerovat token" opravdu
            // funguje (`POST /api/v1/auth/device-token`), obrazovka pak
            // hlásí „Platny jeste 365 dni" — ale řádek ve widgetu, kam se
            // ten token vkládal, je zakomentovaný
            // (`garmin-widget/.../GlucoBiteWidgetApp.mc:35`) a návod na
            // obrazovce posílá uživatele na PC zkompilovat si widget.
            // Vedlejší efekt: každé kliknutí založilo nepoužitý 365denní
            // device token v DB.
            //
            // ⭐ Routa `/garmin-ciq` v `app_router.dart` ZŮSTÁVÁ jako zadní
            // vrátka pro hodinky se starým buildem — jen se na ni nedá
            // kliknout. ⛔ Nic v DB se nemazalo.
            //
            // Správná (a jediná) cesta je řádek „Připojit hodinky Garmin"
            // výše → párovací kód z displeje hodinek.
            MenuRow(
              icon: Icons.health_and_safety_outlined,
              title: 'Health Connect', // vlastní jméno produktu — nepřekládá se
              // U3: „priorita zdroje" se přesunula do vlastní položky výše.
              sub: l10n.healthHubHealthConnectSub,
              onTap: () => context.push('/garmin-setup'),
            ),
          ]),
          const SizedBox(height: 10),
          // Placeholder pro budoucí zařízení — vypnutý / zašedlý.
          _menuCard(context, [
            MenuRow(
              icon: Icons.more_horiz,
              title: l10n.healthHubMoreDevices,
              sub: l10n.comingSoon,
              iconColor: context.gb.text3,
              titleColor: context.gb.text3,
              trailing: const SizedBox.shrink(),
            ),
          ]),
        ],
      ),
    );
  }

  /// Karta s menu řádky oddělenými 1px linkou (stejný vzor jako MenuPage).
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
}

/// Sbalená / rozbalovací dlaždice pro Health hub: hlavička ve stylu [MenuRow]
/// (ikona + titul/sub + rotující chevron) a po rozkliknutí odhalí [child] uvnitř
/// stejné karty. U1/U3: sjednocuje Oura a „Zdroje dat – priorita" do vzoru
/// sbalených položek konzistentního se zbytkem hubu.
class _ExpandableMenuTile extends StatefulWidget {
  const _ExpandableMenuTile({
    required this.icon,
    required this.title,
    required this.child,
    this.sub,
  });

  final IconData icon;
  final String title;
  final String? sub;
  final Widget child;

  @override
  State<_ExpandableMenuTile> createState() => _ExpandableMenuTileState();
}

class _ExpandableMenuTileState extends State<_ExpandableMenuTile> {
  bool _expanded = false;

  @override
  Widget build(BuildContext context) {
    return AppCard(
      padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 2),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          InkWell(
            onTap: () => setState(() => _expanded = !_expanded),
            child: Padding(
              padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 15),
              child: Row(
                children: [
                  Icon(widget.icon, size: 23, color: context.gb.copper.accent),
                  const SizedBox(width: 15),
                  Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          widget.title,
                          overflow: TextOverflow.ellipsis,
                          style: DT.font(
                            color: context.gb.text, fontSize: 15.5,
                            fontWeight: FontWeight.w600,
                          ),
                        ),
                        if (widget.sub != null) ...[
                          const SizedBox(height: 2),
                          Text(
                            widget.sub!,
                            overflow: TextOverflow.ellipsis,
                            style: DT.font(fontSize: 13, color: context.gb.text2),
                          ),
                        ],
                      ],
                    ),
                  ),
                  AnimatedRotation(
                    turns: _expanded ? 0.25 : 0.0,
                    duration: const Duration(milliseconds: 180),
                    child: Icon(
                      Icons.chevron_right,
                      size: 20,
                      color: context.gb.text3,
                    ),
                  ),
                ],
              ),
            ),
          ),
          if (_expanded) ...[
            Divider(height: 1, color: context.gb.border),
            Padding(
              padding: const EdgeInsets.fromLTRB(4, 12, 4, 14),
              child: widget.child,
            ),
          ],
        ],
      ),
    );
  }
}

// ═══════════════════════════════════════════════════════════════════════════
// „Moje zdroje dat" (2026-09)
// ═══════════════════════════════════════════════════════════════════════════
//
// ⭐ MOBIL NEMÁ VLASTNÍ SEZNAM ZDROJŮ. Pořadí, klíče i popisky přicházejí ze
//    serveru (`GET /api/v1/data-sources`). Když přibude nový wearable, appka ho
//    ukáže BEZ nové verze — proto se tu podle klíče volí jen IKONA (s
//    fallbackem), nic jiného.
//
// ⛔ POPISNÁ / DOHLEDOVÁ VRSTVA. `intent` NIKDY neovlivňuje alarmy glykémie,
//    CGM sync ani výpočty. Volba „Nepoužívám" NEMAŽE token — odpojení je jiná
//    akce (Oura „Odpojit", Garmin odvolání zařízení) a uživatel si je nesmí
//    splést; proto je u připojeného zdroje potvrzovací dialog.
//
// Vzor stavu: `StatefulWidget` + `setState` jako `OuraConnectionTile`
// (žádný nový přístup). Optimistický zápis s vrácením jako consent toggle
// v `wizard/v2/steps/summary_step.dart`.

class _DataSourcesSection extends StatefulWidget {
  const _DataSourcesSection();

  @override
  State<_DataSourcesSection> createState() => _DataSourcesSectionState();
}

class _DataSourcesSectionState extends State<_DataSourcesSection> {
  /// `null` = ještě nikdy nenačteno (liší se od prázdného seznamu).
  List<DataSource>? _sources;

  bool _loading = true;

  /// GET selhal → karta ukáže chybu + „Zkusit znovu". ⛔ Nikdy nekonečný
  /// spinner: Dio má connect/receive timeout (`ApiConstants`), takže každý
  /// pokus skončí buď daty, nebo tady.
  bool _loadFailed = false;

  /// Rozbalený text nápovědy (tlačítko „?" v hlavičce sekce).
  bool _helpOpen = false;

  /// Klíče zdrojů, u kterých právě běží PUT — blokuje druhou změnu téhož
  /// řádku, dokud se první neuloží nebo nevrátí.
  final Set<String> _saving = <String>{};

  DataSourcesApiClient? get _api {
    final getIt = GetIt.instance;
    // Testy/starší injekce bez klienta → sekce se ukáže jako chyba načtení,
    // ne pád celé stránky.
    if (!getIt.isRegistered<DataSourcesApiClient>()) return null;
    return getIt<DataSourcesApiClient>();
  }

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    final api = _api;
    if (api == null) {
      setState(() {
        _loading = false;
        _loadFailed = true;
      });
      return;
    }
    // První volání jde z initState, kde už `_loading == true` → bez setState
    // (stejně jako `OuraConnectionTile._loadStatus`). „Zkusit znovu" ho potřebuje.
    if (!_loading || _loadFailed) {
      setState(() {
        _loading = true;
        _loadFailed = false;
      });
    }
    try {
      final list = await api.fetchDataSources();
      if (!mounted) return;
      setState(() {
        _sources = list;
        _loading = false;
      });
      // Rozpor „data chodí, ale máte je vypnuté" (2026-09): uživatel ho
      // TEĎ vidí jako řádek (`_ReceivingAnywayNotice`) ⇒ tichá notifikace
      // pro tuhle epizodu už nemá co říct — označí se jako oznámená.
      // ⭐ Bez notifikace, fire-and-forget, uvnitř try/catch (fail-open).
      unawaited(DataSourceContradictionNotifier.acknowledgeSeen(list));
    } catch (e) {
      // Chyba se ukáže JEN v téhle kartě — zbytek hubu na ní nezávisí.
      debugPrint('[DataSources] načtení selhalo: $e');
      if (!mounted) return;
      setState(() {
        _loading = false;
        _loadFailed = true;
      });
    }
  }

  /// Nahradí jeden řádek v lokálním seznamu (optimistický zápis / vrácení).
  void _replaceIntent(String key, DataSourceIntent? intent) {
    final cur = _sources;
    if (cur == null) return;
    _sources = [
      for (final s in cur) s.key == key ? s.copyWithIntent(intent) : s,
    ];
  }

  /// ⭐ OPTIMISTICKÝ ZÁPIS SE VRÁCENÍM: UI se změní hned, pošle se PUT jen
  /// s TÍMHLE klíčem, a při chybě se vrátí původní hodnota + ukáže chyba.
  /// ⛔ UI nesmí tvrdit něco, co se neuložilo.
  Future<void> _changeIntent(DataSource src, DataSourceIntent next) async {
    if (next == src.intent || _saving.contains(src.key)) return;
    final api = _api;
    if (api == null) return;
    final l10n = AppLocalizations.of(context)!;

    // 🔴 „Nepoužívám" u PŘIPOJENÉHO zdroje ⇒ potvrzovací dialog. Brána je
    // `connected != false`: `null` = NEVÍME (Health Connect), a když nevíme,
    // je bezpečnější se zeptat než mlčky přepnout. Jen u prokazatelně
    // nepřipojeného zdroje není co plést s odpojením.
    if (next == DataSourceIntent.dontUse && src.connected != false) {
      final ok = await _confirmDontUse(src);
      if (ok != true || !mounted) return;
    }

    final previous = src.intent;
    setState(() {
      _saving.add(src.key);
      _replaceIntent(src.key, next);
    });
    try {
      // ⭐ ČÁSTEČNÝ ZÁPIS — jen změněný klíč (viz DataSourcesApiClient).
      final list = await api.setIntents(<String, String>{src.key: next.wire});
      if (!mounted) return;
      setState(() {
        // Server po PUT vrací celý seznam = pravda (mohl přepočítat `state`).
        // Prázdná odpověď by po úspěšném zápisu byla podezřelá → nechme
        // optimistický stav, ať karta nezmizí kvůli nečekanému tvaru.
        // ⭐ HUB02 (audit 2026-09-23, V4-C): z odpovědi se bere JEN tenhle
        // řádek. 🪤 Dřív celý seznam: rychle „Garmin → pauza" a „Oura →
        // pauza", pomalejší odpověď Garminu (Oura v ní ještě `use`) dorazila
        // poslední a vrátila Ouře starý stav, i když server měl správně oba.
        if (list.isNotEmpty) {
          _sources = DataSourcesApiClient.mergeResponseForKeys(
            _sources ?? const <DataSource>[],
            list,
            <String>{src.key},
          );
        }
      });
      // Po PUT server vrací i `receiving_anyway` (např. po „Zapnout" spadne
      // na false ⇒ epizoda končí). Viz `_load`.
      if (list.isNotEmpty) {
        unawaited(DataSourceContradictionNotifier.acknowledgeSeen(list));
      }
    } catch (e) {
      debugPrint('[DataSources] uložení záměru selhalo: $e');
      if (!mounted) return;
      setState(() => _replaceIntent(src.key, previous));
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.dataSourcesSaveError)),
      );
    } finally {
      if (mounted) setState(() => _saving.remove(src.key));
    }
  }

  Future<bool?> _confirmDontUse(DataSource src) {
    final l10n = AppLocalizations.of(context)!;
    return showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.dataSourceDontUseConfirmTitle(src.label)),
        content: Text(l10n.dataSourceDontUseConfirmBody),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(false),
            child: Text(l10n.dataSourceDontUseConfirmCancel),
          ),
          FilledButton(
            onPressed: () => Navigator.of(ctx).pop(true),
            child: Text(l10n.dataSourceDontUseConfirmOk),
          ),
        ],
      ),
    );
  }

  /// „Co s tím?" — rada ze serveru. Ukazuje se JEN když `hint` přišel.
  ///
  /// 🌐 (2026-09-10) Text se PŘEKLÁDÁ TADY: server posílá klíč `hint_key`
  /// + českou větu `hint`; appka preferuje klíč (cs/en/sk z ARB) a věta je
  /// fallback pro klíč, který nezná, nebo pro starší server — viz
  /// `data_source_hint_l10n.dart`. ⛔ Nikdy prázdný dialog.
  void _showHint(DataSource src) {
    final hint = effectiveDataSourceHint(AppLocalizations.of(context)!, src);
    if (hint == null) return;
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(src.label),
        content: Text(hint),
        actions: [
          TextButton(
            onPressed: () => Navigator.of(ctx).pop(),
            // Standardní „Zavřít" z Flutteru — sekce nemá vlastní ARB klíč
            // pro zavření nápovědy a vymýšlet nový nesmí.
            child: Text(MaterialLocalizations.of(ctx).closeButtonLabel),
          ),
        ],
      ),
    );
  }

  /// Kam vede „Připojit" pro prokazatelně nepřipojený zdroj (`connected ==
  /// false`). Oura tu chybí ZÁMĚRNĚ: její connect karta je rozbalovací
  /// dlaždice na TÉHLE obrazovce o kus níž, žádná samostatná routa není.
  /// Neznámý (nový) zdroj → žádné tlačítko; appka neví, kam by vedlo.
  static String? _connectRoute(String key) {
    switch (key) {
      case 'garmin':
        return '/garmin-pair';
      case 'health_connect':
        return '/garmin-setup';
      default:
        return null;
    }
  }

  /// Ikona podle klíče — jen kosmetika s fallbackem, ⛔ žádný pevný výčet
  /// zdrojů (viz hlavička sekce).
  static IconData _iconFor(String key) {
    switch (key) {
      case 'garmin':
        return Icons.watch_outlined;
      case 'oura':
        return Icons.radio_button_unchecked;
      case 'health_connect':
        return Icons.health_and_safety_outlined;
      default:
        return Icons.devices_other;
    }
  }

  static String _intentLabel(AppLocalizations l10n, DataSourceIntent i) {
    switch (i) {
      case DataSourceIntent.use:
        return l10n.dataSourceIntentUse;
      case DataSourceIntent.pause:
        return l10n.dataSourceIntentPause;
      case DataSourceIntent.dontUse:
        return l10n.dataSourceIntentDontUse;
    }
  }

  /// Relativní stáří „3 min" / „2 h" / „5 d"; ARB šablona `dataSourceStateOk`
  /// ho jen obalí závorkou („data chodí (3 min)"). Chybějící kotva → „—",
  /// ⛔ nikdy smyšlený čas.
  static String _agoText(DateTime? t) {
    if (t == null) return '—';
    final diff = DateTime.now().difference(t);
    if (diff.isNegative || diff.inMinutes < 1) return '<1 min';
    if (diff.inMinutes < 60) return '${diff.inMinutes} min';
    if (diff.inHours < 24) return '${diff.inHours} h';
    return '${diff.inDays} d';
  }

  /// „6. 9." (cs / sk) / „6/9" (en) — tvar podle jazyka appky z ARB
  /// (vzor U3-3 `sensorStatusDayMonth`). ⭐ U4 (11. 10. 2026): dřív
  /// natvrdo `DateFormat('d. M.')` ⇒ český tvar i v EN.
  static String _dateText(AppLocalizations l10n, DateTime? t) =>
      textDneZdrojeDat(l10n, t);

  static int _daysSince(DateTime? t) {
    if (t == null) return 0;
    final d = DateTime.now().difference(t).inDays;
    return d < 0 ? 0 : d;
  }

  /// Stavový řádek podle `state` ze serveru → (text, barva, ikona).
  /// ⭐ `unknown` (fail-safe z modelu) se ukáže jako „neznámý", NE jako OK.
  ///
  /// ⭐ W-4 (audit 2026-09) — KTERÁ KOTVA KAM PATŘÍ:
  ///   • `ok` / `stale`  → [DataSource.lastDataAt] (kdy naposledy dorazila
  ///     data). ⛔ NE `since` — to je vznik tokenu („od kdy to mám"), a právě
  ///     jeho dosazení sem vyrábělo „data chodí (před 200 d)" / „data
  ///     nechodí od {datum připojení}" — zdánlivou závadu tam, kde žádná není.
  ///   • `pending` / `never_arrived` → `since` je správně („připojeno X dní,
  ///     nic nedorazilo" se počítá od připojení).
  /// Když `lastDataAt` chybí (starší server pole ještě neposílá), ukáže se
  /// stav s „—" místo času — ⛔ nikdy náhradně `since`. (Hezčí varianta bez
  /// závorky by chtěla nový ARB klíč; ARB tahle změna záměrně nesahá.)
  static (String, Color, IconData) _statusFor(
    BuildContext context, AppLocalizations l10n,
    DataSource s,
  ) {
    switch (s.state) {
      case DataSourceState.ok:
        return (
          l10n.dataSourceStateOk(_agoText(s.lastDataAt)),
          context.gb.good,
          Icons.check_circle,
        );
      case DataSourceState.stale:
        return (
          l10n.dataSourceStateStale(_dateText(l10n, s.lastDataAt)),
          context.gb.bad,
          Icons.error,
        );
      case DataSourceState.neverArrived:
        return (
          l10n.dataSourceStateNeverArrived(_daysSince(s.since)),
          context.gb.warn,
          Icons.hourglass_empty,
        );
      case DataSourceState.pending:
        return (l10n.dataSourceStatePending, context.gb.info, Icons.schedule);
      case DataSourceState.notConnected:
        // ⭐ U12 / B15 (zkušebna U11): server tím říká jen FAKT „není
        // připojeno". „Používáte, ale…" smí zaznít jen u výslovného záměru
        // „používám" — kdo nic nezvolil, dostane neutrální „Nepřipojeno"
        // (⛔ nic se nedomýšlí, viz [DataSourceIntent.fromWire]).
        return nepripojenoUzivatelPouziva(s)
            ? (l10n.dataSourceStateNotConnected, context.gb.warn, Icons.link_off)
            : (
                l10n.u12DataSourceStateNotConnectedNoIntent,
                context.gb.text3,
                Icons.link_off,
              );
      case DataSourceState.notUsed:
        return (
          l10n.dataSourceStateNotUsed,
          context.gb.text3,
          Icons.radio_button_unchecked,
        );
      case DataSourceState.paused:
        return (l10n.dataSourceStatePaused, context.gb.text3, Icons.pause_circle);
      case DataSourceState.unknown:
        return (l10n.dataSourceStateUnknown, context.gb.text3, Icons.help_outline);
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Row(
          crossAxisAlignment: CrossAxisAlignment.end,
          children: [
            Expanded(child: SectionLabel(l10n.dataSourcesTitle)),
            Padding(
              padding: const EdgeInsets.only(bottom: 4),
              child: IconButton(
                onPressed: () => setState(() => _helpOpen = !_helpOpen),
                icon: Icon(
                  _helpOpen ? Icons.help : Icons.help_outline,
                  size: 20,
                  color: context.gb.text2,
                ),
                padding: EdgeInsets.zero,
                constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
                tooltip: l10n.dataSourcesTitle,
              ),
            ),
          ],
        ),
        AppCard(
          padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 4),
          child: _buildBody(l10n),
        ),
        if (_helpOpen) ...[
          const SizedBox(height: 8),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 4),
            child: Text(
              l10n.dataSourcesHelp,
              style: DT.font(fontSize: 12.5, color: context.gb.text2, height: 1.35),
            ),
          ),
        ],
        const SizedBox(height: 10),
      ],
    );
  }

  Widget _buildBody(AppLocalizations l10n) {
    if (_loading) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 14),
        child: Center(
          child: SizedBox(
            width: 18,
            height: 18,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    }

    if (_loadFailed) {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(Icons.cloud_off, size: 18, color: context.gb.warn),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.dataSourcesLoadError,
                    style: DT.font(fontSize: 13, color: context.gb.text2, height: 1.3),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 8),
            OutlinedButton.icon(
              onPressed: _load,
              icon: const Icon(Icons.refresh, size: 16),
              label: Text(l10n.dataSourcesRetry),
            ),
          ],
        ),
      );
    }

    final sources = _sources ?? const <DataSource>[];
    if (sources.isEmpty) {
      // Prázdno = server odpověděl, ale nemá žádný zdroj. Bez vlastního ARB
      // klíče pro „prázdno" se ukáže nápověda sekce — vysvětluje, co tu bude.
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 12),
        child: Text(
          l10n.dataSourcesHelp,
          style: DT.font(fontSize: 13, color: context.gb.text2, height: 1.3),
        ),
      );
    }

    final children = <Widget>[];
    for (var i = 0; i < sources.length; i++) {
      if (i > 0) children.add(Divider(height: 1, color: context.gb.border));
      children.add(_buildRow(l10n, sources[i]));
    }
    return Column(children: children);
  }

  Widget _buildRow(AppLocalizations l10n, DataSource src) {
    final (statusText, statusColor, statusIcon) = _statusFor(context, l10n, src);
    final saving = _saving.contains(src.key);
    final connectRoute = src.connected == false ? _connectRoute(src.key) : null;

    return Padding(
      padding: const EdgeInsets.symmetric(horizontal: 4, vertical: 12),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Padding(
            padding: const EdgeInsets.only(top: 1),
            child: Icon(_iconFor(src.key), size: 23, color: context.gb.copper.accent),
          ),
          const SizedBox(width: 15),
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                // ⭐ Popisek přichází ze serveru — appka ho nepřekládá.
                Text(
                  src.label,
                  overflow: TextOverflow.ellipsis,
                  style: DT.font(color: context.gb.text, fontSize: 15.5, fontWeight: FontWeight.w600),
                ),
                const SizedBox(height: 4),
                Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Padding(
                      padding: const EdgeInsets.only(top: 1.5),
                      child: Icon(statusIcon, size: 14, color: statusColor),
                    ),
                    const SizedBox(width: 5),
                    Expanded(
                      child: Text(
                        statusText,
                        style: DT.font(
                          fontSize: 13,
                          color: statusColor,
                          height: 1.3,
                        ),
                      ),
                    ),
                  ],
                ),
                // ⭐ „Paradox" (2026-09): zdroj je vypnutý / na pauze, ale data
                // z něj chodí. Blok patří K TOMUHLE řádku (⛔ ne nahoru přes
                // celou sekci) a kreslí se JEN když to server výslovně řekl.
                if (src.receivingNotice != DataSourceReceivingNotice.none) ...[
                  const SizedBox(height: 8),
                  _ReceivingAnywayNotice(
                    source: src,
                    enabled: !saving,
                    // ⭐ STEJNÁ cesta jako rozbalovátko (optimistický zápis +
                    // vrácení + převzetí serverové odpovědi). Bez dialogu —
                    // zapnutí je bezpečná, snadno vratná akce; dialog má jen
                    // opačný směr („Nepoužívám"). Po úspěchu server vrátí
                    // `receiving_anyway=false` (intent je `use`) a blok zmizí.
                    onTurnOn: () => _changeIntent(src, DataSourceIntent.use),
                    agoText: _agoText,
                  ),
                ],
                const SizedBox(height: 8),
                Wrap(
                  spacing: 8,
                  runSpacing: 4,
                  crossAxisAlignment: WrapCrossAlignment.center,
                  children: [
                    _IntentDropdown(
                      value: src.intent,
                      enabled: !saving,
                      labelOf: (i) => _intentLabel(l10n, i),
                      onChanged: (i) => _changeIntent(src, i),
                    ),
                    if (saving)
                      const SizedBox(
                        width: 14,
                        height: 14,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      ),
                    if (connectRoute != null)
                      TextButton(
                        onPressed: () => context.push(connectRoute),
                        child: Text(l10n.dataSourceConnectCta),
                      ),
                    // Rada „co s tím" — JEN když ji server poslal (věta
                    // NEBO známý klíč; obojí řeší `effectiveDataSourceHint`).
                    if (effectiveDataSourceHint(l10n, src) != null)
                      TextButton.icon(
                        onPressed: () => _showHint(src),
                        icon: const Icon(Icons.lightbulb_outline, size: 16),
                        label: Text(l10n.dataSourceHintCta),
                      ),
                  ],
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

/// „Chodí data z Garminu, ale máte vypnuté jejich používání."
///
/// Nenápadný, INFORMATIVNÍ blok pod stavovým řádkem jednoho zdroje, když
/// server poslal `receiving_anyway=true` (viz [DataSource.receivingAnyway]).
///
/// 🔴 ⛔ NENÍ to poplach. V tomhle projektu platí: varování nad stavem, který
///    uživatele netrápí, je trénink ignorovat varování. Proto:
///    • ⛔ žádná červená ani `DT.warn` — červená tu patří glykémii; použit
///      `DT.infoTint` / `DT.info`, stejně jako jiné informativní hlášky
///      (návrh senzoru z LibreLinkUp v `sensor_session_card.dart`,
///      `StatusBadgeKind.info`);
///    • ⛔ žádná ikona výstrahy — jen `info_outline`;
///    • text podle záměru: `dont_use` ⇒ „…máte ho nastavený jako nepoužívaný",
///      `pause` ⇒ „{label} zase posílá data" — výběr dělá čistá funkce
///      [DataSourceReceivingNotice.forSource] (testovaná bez SDK);
///    • „Poslední data: …" JEN když `last_data_at` přišlo — ⛔ nic se
///      nedosazuje (ani `since`, to je vznik tokenu — chyba W-4).
class _ReceivingAnywayNotice extends StatelessWidget {
  const _ReceivingAnywayNotice({
    required this.source,
    required this.enabled,
    required this.onTurnOn,
    required this.agoText,
  });

  final DataSource source;

  /// `false` během běžícího PUT téhož řádku — stejná brána jako rozbalovátko.
  final bool enabled;

  /// „Zapnout" ⇒ `intent = use` stejnou cestou jako rozbalovátko.
  final VoidCallback onTurnOn;

  /// Relativní stáří („3 min" / „2 h") — sdílené se stavovým řádkem, aby
  /// obě místa říkala čas stejně.
  final String Function(DateTime?) agoText;

  /// Text podle záměru; `null` = nekreslit (volající to už filtruje, ale
  /// widget se na to nespoléhá).
  static String? _textFor(AppLocalizations l10n, DataSource s) {
    switch (s.receivingNotice) {
      case DataSourceReceivingNotice.whileNotUsed:
        return l10n.dataSourceReceivingWhileNotUsed;
      case DataSourceReceivingNotice.whilePaused:
        return l10n.dataSourceReceivingWhilePaused(s.label);
      case DataSourceReceivingNotice.none:
        return null;
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final text = _textFor(l10n, source);
    if (text == null) return const SizedBox.shrink();
    final lastDataAt = source.lastDataAt;

    return Container(
      padding: const EdgeInsets.fromLTRB(10, 8, 6, 4),
      decoration: BoxDecoration(
        color: context.gb.infoTint,
        borderRadius: BorderRadius.circular(DT.rChip),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Padding(
                padding: const EdgeInsets.only(top: 1.5),
                child: Icon(Icons.info_outline, size: 14, color: context.gb.info),
              ),
              const SizedBox(width: 6),
              Expanded(
                child: Text(
                  text,
                  style: DT.font(fontSize: 13, color: context.gb.text, height: 1.3),
                ),
              ),
            ],
          ),
          Row(
            crossAxisAlignment: CrossAxisAlignment.center,
            children: [
              Expanded(
                child: lastDataAt == null
                    ? const SizedBox.shrink()
                    : Padding(
                        padding: const EdgeInsets.only(left: 20, top: 2),
                        child: Text(
                          l10n.dataSourceReceivingSince(agoText(lastDataAt)),
                          style: DT.font(fontSize: 12.5, color: context.gb.text2),
                        ),
                      ),
              ),
              TextButton.icon(
                onPressed: enabled ? onTurnOn : null,
                icon: const Icon(Icons.sync, size: 16),
                label: Text(l10n.dataSourceReceivingCta),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

/// Rozbalovátko záměru: Používám / Pauza / Nepoužívám.
///
/// `value == null` (uživatel se nevyjádřil, nebo novější server poslal
/// neznámou hodnotu) se ukáže jako „—" — ⛔ nikdy se nepředstírá „Používám".
class _IntentDropdown extends StatelessWidget {
  const _IntentDropdown({
    required this.value,
    required this.enabled,
    required this.labelOf,
    required this.onChanged,
  });

  final DataSourceIntent? value;
  final bool enabled;
  final String Function(DataSourceIntent) labelOf;
  final ValueChanged<DataSourceIntent> onChanged;

  /// Pořadí voleb v UI (od „nejvíc" po „nejmíň").
  static const _order = <DataSourceIntent>[
    DataSourceIntent.use,
    DataSourceIntent.pause,
    DataSourceIntent.dontUse,
  ];

  @override
  Widget build(BuildContext context) {
    final textStyle = DT.font(color: context.gb.text, fontSize: 13.5, fontWeight: FontWeight.w600);
    return Container(
      padding: const EdgeInsets.symmetric(horizontal: 10),
      decoration: BoxDecoration(
        color: context.gb.surface2,
        borderRadius: BorderRadius.circular(DT.rChip),
        border: Border.all(color: context.gb.border2),
      ),
      child: DropdownButtonHideUnderline(
        child: DropdownButton<DataSourceIntent>(
          value: value,
          hint: Text('—', style: textStyle.copyWith(color: context.gb.text3)),
          isDense: true,
          dropdownColor: context.gb.surface2,
          iconEnabledColor: context.gb.text2,
          iconDisabledColor: context.gb.text3,
          style: textStyle,
          borderRadius: BorderRadius.circular(DT.rChip),
          items: [
            for (final i in _order)
              DropdownMenuItem<DataSourceIntent>(
                value: i,
                child: Text(labelOf(i)),
              ),
          ],
          onChanged: enabled
              ? (i) {
                  if (i != null) onChanged(i);
                }
              : null,
        ),
      ),
    );
  }
}
