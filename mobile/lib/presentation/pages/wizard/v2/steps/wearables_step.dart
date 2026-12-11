import 'dart:async';
import 'dart:io' show Platform;

import 'package:flutter/material.dart';

import 'package:mobile/core/config/server_config.dart'; // K-RUN3-5
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/models/data_source.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';
import 'package:mobile/presentation/widgets/wearable_intent_gate.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// M-08 — „Máte hodinky nebo prsten?" (přidáno 2026-09-09, audit F2 týž den).
///
/// Uloží na server ZÁMĚR uživatele u wearable zdrojů
/// (`PUT /api/v1/data-sources`): zaškrtnuté ⇒ `use`, nezaškrtnuté ⇒
/// `dont_use`, „Nic z toho" ⇒ všechny `dont_use`. Vždy `set_by = "wizard"`.
/// Podle záměru pak přehled karty schová („nemám to" není věc k řešení) nebo
/// je nechá bez varování („dočasně nehlídat"). Viz `wearable_intent_gate.dart`.
///
/// ═════════════════════════════════════════════════════════════════════════
/// ⭐ CO SE POSÍLÁ — JEN ROZDÍL PROTI VÝCHOZÍMU STAVU (audit F2, nález W-3)
/// ═════════════════════════════════════════════════════════════════════════
/// Krok si při načtení zapamatuje VÝCHOZÍ STAV každého zdroje (co má server /
/// cache: `use` · `dont_use` · `pause` · `null` = „nevyjádřil se") a při
/// uložení pošle JEN klíče, jejichž cílová hodnota se od výchozího stavu liší.
/// Rozhodnutí dělá čistá funkce [WearablesStepLogic.changesToSend]:
///
///   • uživatel se ničeho nedotkl              ⇒ ⛔ NEPOSÍLÁ SE NIC
///     („nevyjádřil se" ≠ „nepoužívám"; server rozlišuje `null` od `dont_use`),
///   • „Nic z toho"                            ⇒ cíl `dont_use` u všech řádků,
///   • zaškrtnutý řádek                        ⇒ cíl `use`, ALE výchozí `pause`
///                                                zůstává `pause` (viz níž),
///   • nezaškrtnutý řádek (po dotyku formuláře) ⇒ cíl `dont_use`,
///   • pošle se jen `{klíč: cíl}` kde cíl ≠ výchozí; prázdný rozdíl ⇒ ⛔ nic.
///
/// 🪤 PROČ TAK OPATRNĚ: dřív se posílaly VŠECHNY tři klíče a „zaškrtnuto" bylo
/// jen `use`. Kdo si v Menu → Zdraví & wearables dal u Oury „Dočasně nehlídat"
/// (`pause`) a pak na novém telefonu prošel wizardem, tomu se `pause` jedním
/// klepnutím tiše přepsalo na `dont_use` — bez potvrzení, které má hub. Je to
/// stejná třída chyby jako M3-003 (starší APK poslalo celý blob nastavení a
/// resetovalo prahy alarmů), jen menší. ⭐ Pravidlo: posílej JEN to, co
/// uživatel opravdu změnil.
///
/// ⭐ `pause` SE ⛔ NEPŘEVÁDÍ NA `dont_use`: zdroj s `pause` se ukáže jako
/// ZAŠKRTNUTÝ (uživatel ho má — jen ho teď nechce hlídat). Když s ním nehne,
/// zůstane `pause`. Když ho odškrtne a zase zaškrtne, je to pořád „mám ho" ⇒
/// pořád `pause` (wizard `pause` → `use` neumí, to je práce hubu s dialogem).
/// Jediné, co `pause` přepíše, je VÝSLOVNÉ odškrtnutí nebo „Nic z toho".
///
/// ═════════════════════════════════════════════════════════════════════════
/// ⭐ SEZNAM ZDROJŮ PŘICHÁZÍ ZE SERVERU (audit F2, nález N-6)
/// ═════════════════════════════════════════════════════════════════════════
/// `GET /api/v1/data-sources` je registr: posílá `key` i `label` ve správném
/// pořadí, takže nový wearable přidaný na serveru se tu objeví BEZ nové verze
/// appky (stejně jako v hubu). Zadrátovaný seznam v
/// [WearablesStepLogic.fallbackRows] je JEN záloha pro případ, že GET selže
/// (offline, server dole) — ⛔ není to zdroj pravdy. Health Connect se nabízí
/// jen na Androidu; na iOS se za uživatele ⛔ netvrdí „nepoužívám".
///
/// ⚠️ RACE (audit F2, nález N-3): pomalý úvodní GET by mohl po rychlém PUT
/// přepsat lokální cache STARÝM stavem. Proto GET nejde přes
/// `DataSourcesApiClient.fetchDataSources` (ta cache plní vždy), ale přímo přes
/// Dio, a odpověď GETu, který odstartoval dřív než poslední PUT, se do cache
/// ani do výchozího stavu ⛔ nepromítne (čítač [_putSeq]).
///
/// 🔴 UMÍSTĚNÍ: krok je `optional` a stojí ZA hranicí „Dokončit teď".
/// ⭐ PROČ: wizard ⛔ nesmí zdržet první glykémii. Člověk, který si appku
/// instaluje, potřebuje nejdřív vidět cukr; „máte hodinky?" je pohodlí,
/// ⛔ ne bezpečnost. Kdyby se tenhle krok dostal mezi povinné, „Dokončit teď"
/// by se objevilo předčasně (viz komentář u registru v `wizard_v2_page.dart`).
///
/// 🔴 SELHÁNÍ ULOŽENÍ ⛔ NESMÍ ZABLOKOVAT DOKONČENÍ. Když PUT spadne (offline,
/// server dole), ukáže se `wizardWearablesSaveError` a uživatel jde dál.
/// ⭐ Je to fail-open ZÁMĚRNĚ: nastavení zdrojů je popisná informace,
/// ⛔ ne podmínka fungování appky. Nastavit se to dá kdykoli v
/// Menu → Zdraví & wearables (říká to i `wizardWearablesBody`).
///
/// 🔴 ⛔ Tenhle krok NESAHÁ na alarmy glykémie, IOB/bolus ani CGM sync —
/// jen na `/data-sources`.
class WearablesStep extends WizardStep {
  const WearablesStep();

  @override
  String get id => 'wearables';

  /// Nepovinný — hodinky/prsten s během aplikace nesouvisí.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardWearablesTitle;

  @override
  Widget build(BuildContext context) => const _WearablesStepBody();
}

/// Jeden řádek nabídky: serverový klíč + popisek, jak přišel ze serveru
/// (nebo ze zálohy, když GET selhal).
@immutable
class WearableSourceRow {
  const WearableSourceRow({required this.key, required this.label});

  final String key;
  final String label;
}

/// ⭐ ČISTÁ rozhodovací logika kroku — bez widgetů, bez sítě, bez prefs.
/// Testuje se přímo (`test/presentation/wizard/wizard_v2_wearables_logic_test.dart`),
/// protože právě tady se rozhoduje, CO se pošle na server, a to je jediné
/// místo, kde tenhle krok může někomu něco tiše přepsat.
abstract final class WearablesStepLogic {
  /// 🪤 ZÁLOŽNÍ seznam zdrojů — ⛔ NENÍ ZDROJ PRAVDY.
  ///
  /// PROČ TU JE: krok se musí dát vyplnit i offline / se serverem dole (GET
  /// selže, ale uživatel má vidět aspoň známé zdroje a volba se dopošle při
  /// dalším klepnutí). Zdroj pravdy je registr na serveru
  /// (`GET /api/v1/data-sources`, viz [rowsFromServer]); jakmile odpoví, tenhle
  /// seznam se zahodí. Nový wearable se sem ⛔ NEPŘIDÁVÁ — objeví se sám,
  /// jakmile ho zná server.
  static List<WearableSourceRow> fallbackRows({required bool isAndroid}) =>
      <WearableSourceRow>[
        WearableSourceRow(
          key: WearableSourceIds.garmin,
          label: WearableSourceIds.label(WearableSourceIds.garmin),
        ),
        WearableSourceRow(
          key: WearableSourceIds.oura,
          label: WearableSourceIds.label(WearableSourceIds.oura),
        ),
        // ⚠️ Health Connect je Android-only; na iOS ho nenabízet a ⛔ ani za
        // uživatele netvrdit „nepoužívám".
        if (isAndroid)
          WearableSourceRow(
            key: WearableSourceIds.healthConnect,
            label: WearableSourceIds.label(WearableSourceIds.healthConnect),
          ),
      ];

  /// Řádky z odpovědi serveru — pořadí i popisky se přebírají tak, jak přišly
  /// (server je registr). Duplicitní klíče se zahodí; Health Connect se na
  /// jiné platformě než Android ⛔ nenabízí (stejné pravidlo jako u zálohy).
  static List<WearableSourceRow> rowsFromServer(
    List<DataSource> sources, {
    required bool isAndroid,
  }) {
    final out = <WearableSourceRow>[];
    final seen = <String>{};
    for (final s in sources) {
      if (s.key.isEmpty || !seen.add(s.key)) continue;
      if (!isAndroid && s.key == WearableSourceIds.healthConnect) continue;
      out.add(WearableSourceRow(key: s.key, label: s.label));
    }
    return out;
  }

  /// ℹ️ K-RUN3-5 (3. 11. 2026): ukázat u řádku [key] větu „Oura na tomto
  /// serveru není nastavená"? Jen Oura a jen když server modul `oura`
  /// výslovně hlásí `false` (starší server `null` ⇒ beze změny).
  static bool ouraNenastavenaUradku({
    required String key,
    required VersionInfoModuly moduly,
  }) =>
      key == WearableSourceIds.oura && moduly.oura == false;

  /// Má být řádek se záměrem [intent] ZAŠKRTNUTÝ?
  /// ⭐ `use` I `pause` = „mám to" ⇒ zaškrtnuto. `pause` ⛔ není „nemám".
  static bool isChecked(String? intent) =>
      intent == WearableIntent.use || intent == WearableIntent.pause;

  /// Cílový záměr JEDNOHO řádku podle toho, co uživatel vidí a naklikal.
  ///
  /// [baseline] = výchozí stav ze serveru/cache (`null` = nevyjádřil se).
  /// ⭐ Zaškrtnutý řádek s výchozím `pause` zůstává `pause` — wizard ho
  /// ⛔ nepovyšuje na `use` (uživatel „ho má", nic víc tu neřekl).
  static String desiredIntent({
    required String? baseline,
    required bool checked,
    required bool none,
  }) {
    if (none || !checked) return WearableIntent.dontUse;
    return baseline == WearableIntent.pause
        ? WearableIntent.pause
        : WearableIntent.use;
  }

  /// 🔴 JEDINÉ místo, které rozhoduje, co jde na server.
  ///
  /// Vrací `{klíč: cíl}` JEN pro řádky, kde se cíl liší od [baseline].
  /// [touched] = uživatel se v tomhle kroku něčeho dotkl (zdroj nebo „Nic
  /// z toho"); bez dotyku se ⛔ neposílá nic — prázdná zaškrtávátka bez
  /// dotyku nejsou výrok, a už vůbec ne výrok „nic nepoužívám".
  ///
  /// ⭐ WST02 (audit 2026-09-23, V4-C): [baselineKnown] = výchozí stav už
  /// opravdu přišel (cache nebo server). Dokud NEpřišel (nový telefon,
  /// pomalý nebo spadlý GET), prázdné zaškrtávátko ⛔ není výrok „nemám to" —
  /// uživatel skutečný stav ještě neviděl. Pošle se jen řádek, na který sám
  /// klepl ([touchedKeys]), nebo výslovné „Nic z toho".
  /// 🪤 Dřív: zaškrtl jen Garmin dřív, než doběhl GET ⇒ Oura i Health
  /// Connect odešly potichu jako `dont_use`.
  /// Výchozí `true` = chování jako dřív (výchozí stav známe).
  static Map<String, String> changesToSend({
    required Iterable<String> keys,
    required Map<String, String?> baseline,
    required Set<String> checked,
    required bool none,
    required bool touched,
    bool baselineKnown = true,
    Set<String> touchedKeys = const <String>{},
  }) {
    if (!touched) return const <String, String>{};
    final out = <String, String>{};
    for (final k in keys) {
      if (!baselineKnown && !none && !touchedKeys.contains(k)) continue;
      final before = baseline[k];
      final after = desiredIntent(
        baseline: before,
        checked: checked.contains(k),
        none: none,
      );
      if (after != before) out[k] = after;
    }
    return out;
  }
}

/// ⭐ WST03 (audit 2026-09-23, V4-C): ukládání PO JEDNOM, s dopočtem po
/// každém potvrzení.
///
/// 🪤 Dřív: odškrtnout Garmin ⇒ PUT `dont_use` čeká na síť ⇒ zase zaškrtnout
/// ⇒ rozdíl proti STARÉMU výchozímu stavu (`use`) je prázdný, nic neodejde
/// ⇒ odpověď prvního PUT nastaví výchozí stav `dont_use`. Appka ukazuje
/// zaškrtnuto, server si pamatuje „nepoužívám".
///
/// Teď: souběžné [run] se nespustí (běžící smyčka změnu stejně uvidí) a po
/// KAŽDÉM úspěšném odeslání se rozdíl spočítá znovu; co zbývá, odejde další
/// PUT. Pojistky proti smyčce: stejný rozdíl dvakrát po sobě (server změnu
/// nepřijal) ⇒ konec; nejvýš [maxRounds] odeslání za jedno [run]; neúspěch
/// ⇒ konec (další klepnutí pošle totéž znovu, jako dřív).
class WearablesSaveSerializer {
  WearablesSaveSerializer({
    required this.computeChanges,
    required this.send,
    this.maxRounds = 5,
  });

  /// Aktuální rozdíl proti výchozímu stavu (viz
  /// [WearablesStepLogic.changesToSend]).
  final Map<String, String> Function() computeChanges;

  /// Odešle změny; `true` = server potvrdil (a volající už posunul výchozí
  /// stav).
  final Future<bool> Function(Map<String, String> changes) send;

  final int maxRounds;

  bool _running = false;

  /// Běží právě ukládání?
  bool get isRunning => _running;

  Future<void> run() async {
    if (_running) return;
    _running = true;
    try {
      Map<String, String>? lastSent;
      for (var round = 0; round < maxRounds; round++) {
        final changes = computeChanges();
        if (changes.isEmpty) break;
        if (lastSent != null && _sameChanges(changes, lastSent)) break;
        final ok = await send(changes);
        if (!ok) break;
        lastSent = changes;
      }
    } finally {
      _running = false;
    }
  }

  static bool _sameChanges(Map<String, String> a, Map<String, String> b) {
    if (a.length != b.length) return false;
    for (final e in a.entries) {
      if (b[e.key] != e.value) return false;
    }
    return true;
  }
}

class _WearablesStepBody extends StatefulWidget {
  const _WearablesStepBody();

  @override
  State<_WearablesStepBody> createState() => _WearablesStepBodyState();
}

class _WearablesStepBodyState extends State<_WearablesStepBody> {
  static const String _path = '/api/v1/data-sources';

  /// Nabízené řádky. Začíná se zálohou (viz [WearablesStepLogic.fallbackRows]),
  /// po úspěšném GET se nahradí serverovým registrem.
  List<WearableSourceRow> _rows =
      WearablesStepLogic.fallbackRows(isAndroid: Platform.isAndroid);

  /// ⭐ VÝCHOZÍ STAV (`klíč → use/dont_use/pause/null`) = co má server, resp.
  /// cache. Proti němu se počítá rozdíl; po úspěšném PUT se přepíše tím, co
  /// server vrátil. Chybějící klíč = `null` = „nevyjádřil se".
  Map<String, String?> _baseline = const <String, String?>{};

  /// ⭐ WST02: přišel výchozí stav opravdu (cache / GET / potvrzený PUT)?
  /// Dokud ne, posílají se jen řádky, na které uživatel sám klepl.
  bool _baselineKnown = false;

  /// Zaškrtnuté řádky (uživatelem nebo předvyplněním z výchozího stavu).
  final Set<String> _selected = <String>{};

  /// Řádky, na které uživatel v tomhle kroku SÁM klepl. Ty už předvyplnění
  /// ze serveru ⛔ nepřepisuje (jeho volba je novější než serverová).
  final Set<String> _touchedKeys = <String>{};

  bool _none = false;
  bool _noneTouched = false;
  bool _loading = true;
  bool _saving = false;
  bool _saveFailed = false;

  /// Dotkl se uživatel formuláře? Bez dotyku se ⛔ nic neposílá.
  bool get _touched => _noneTouched || _touchedKeys.isNotEmpty;

  /// ⚠️ N-3: čítač odeslaných PUTů. GET, který odstartoval s nižší hodnotou,
  /// nese STARŠÍ stav než poslední PUT a jeho odpověď se do cache ani do
  /// výchozího stavu nepromítá.
  int _putSeq = 0;

  /// Debounce, ať série klepnutí neudělá sérii PUTů.
  Timer? _debounce;

  /// ⚠️ `mounted` je během `dispose()` ještě `true`, ale `setState` už by
  /// spadl („setState() called after dispose()"). PUT dopílený z `dispose`
  /// proto překresluje jen přes [_safeSetState].
  bool _disposed = false;

  @override
  void initState() {
    super.initState();
    unawaited(_prefill());
  }

  @override
  void dispose() {
    _disposed = true;
    // Odchod z kroku („Další" / „Dokončit teď") = poslední změna se dopošle,
    // aby se volba neztratila jen proto, že uživatel klepl dřív než debounce.
    if (_debounce?.isActive ?? false) {
      _debounce!.cancel();
      unawaited(_save());
    }
    _debounce = null;
    super.dispose();
  }

  void _safeSetState(VoidCallback fn) {
    if (_disposed || !mounted) return;
    setState(fn);
  }

  /// Předvyplnění: nejdřív lokální cache (okamžitě), pak server (pravda —
  /// nový telefon nemá cache, ale záměr už na serveru být může). Obojí
  /// fail-open: offline = prázdná zaškrtávátka + záložní seznam, ne rozbitý krok.
  Future<void> _prefill() async {
    final cache = WearableIntentCache.instance;
    try {
      await cache.reload(force: true);
    } catch (_) {}
    if (_disposed) return;
    if (cache.hasCache) {
      _baseline = <String, String?>{
        for (final r in _rows) r.key: cache.intentFor(r.key),
      };
      _baselineKnown = true;
      _applyBaselineToSelection();
    }
    _safeSetState(() => _loading = false);
    await _fetchFromServer();
  }

  /// GET registru: řádky (klíč + popisek) i výchozí stav záměrů.
  ///
  /// ⚠️ Schválně NE přes `DataSourcesApiClient.fetchDataSources` — ta po
  /// úspěchu VŽDY přepíše cache, a to je přesně race N-3. Tady se cache plní
  /// jen tehdy, když mezitím neodešel žádný PUT.
  Future<void> _fetchFromServer() async {
    if (!getIt.isRegistered<ApiClient>()) return;
    final seqAtStart = _putSeq;
    // ⭐ WST04: komu ta odpověď patří — zachytit PŘED požadavkem.
    final cacheGen = WearableIntentCache.instance.generation;
    final accountGen = AccountScope.currentGeneration;
    try {
      final resp =
          await getIt<ApiClient>().dio.get<Map<String, dynamic>>(_path);
      if (_disposed || !mounted) return;
      if (!AccountScope.isCurrent(accountGen)) {
        debugPrint('[WizardWearables] účet se změnil — odpověď GET zahazuji');
        return;
      }
      final body = resp.data;
      final sources = DataSource.listFromResponse(body);

      if (_putSeq != seqAtStart) {
        // ⚠️ N-3: mezitím odešel PUT → tahle odpověď je STARŠÍ než serverová
        // pravda. Registr (klíče + popisky) na záměrech nezávisí, ten se
        // převzít smí; záměry ⛔ ne (cache i výchozí stav nastaví PUT).
        debugPrint('[WizardWearables] GET předběhnutý PUTem, záměry ignoruji');
        _safeSetState(() => _adoptRows(sources));
        return;
      }

      // Cache se plní ve stejném tvaru jako `DataSourcesApiClient.cacheIntents`
      // (parser i zapisovač jsou v `wearable_intent_gate.dart`).
      if (body != null) {
        final zapsano = await WearableIntentCache.instance
            .applyResponse(body, generation: cacheGen);
        // Cache se mezitím vyčistila (odhlášení) ⇒ odpověď je cizí.
        if (!zapsano && cacheGen != WearableIntentCache.instance.generation) {
          return;
        }
      }
      if (_disposed || !mounted) return;
      _safeSetState(() {
        _adoptRows(sources);
        _baseline = <String, String?>{
          for (final s in sources) s.key: s.intent?.wire,
        };
        // Prázdný registr = anomálie, ne „vše nevyjádřeno" (viz _adoptRows).
        if (sources.isNotEmpty) _baselineKnown = true;
        _applyBaselineToSelection();
      });
    } catch (e) {
      // Fail-open: zůstává záložní seznam a stav z cache (nebo prázdno).
      debugPrint('[WizardWearables] prefill ze serveru selhal: $e');
    }
  }

  /// Převezme řádky ze serveru. Prázdná odpověď = anomálie registru, ne
  /// „žádné zdroje" → záloha zůstává (jinak by krok nabízel jen „Nic z toho").
  void _adoptRows(List<DataSource> sources) {
    final rows = WearablesStepLogic.rowsFromServer(
      sources,
      isAndroid: Platform.isAndroid,
    );
    if (rows.isEmpty) return;
    _rows = rows;
    // Klíč, který server už nezná, by v PUT skončil 422 → z výběru pryč.
    _selected.removeWhere((k) => !rows.any((r) => r.key == k));
  }

  /// Promítne výchozí stav do zaškrtávátek — ale ⛔ jen u řádků, na které
  /// uživatel sám neklepl, a ⛔ ne přes výslovné „Nic z toho".
  ///
  /// ⭐ Bez tohohle by pozdní GET (nový telefon bez cache) nechal `pause`
  /// zdroj NEzaškrtnutý, zatímco uživatel už klikal jinde → při uložení by
  /// odešel jako `dont_use` = přesně W-3, jen v závodním okně.
  void _applyBaselineToSelection() {
    if (_none) return;
    for (final r in _rows) {
      if (_touchedKeys.contains(r.key)) continue;
      if (WearablesStepLogic.isChecked(_baseline[r.key])) {
        _selected.add(r.key);
      } else {
        _selected.remove(r.key);
      }
    }
    if (!_touched) {
      _none = _selected.isEmpty &&
          _rows.isNotEmpty &&
          _rows.every((r) => _baseline[r.key] == WearableIntent.dontUse);
    }
  }

  void _toggleSource(String key, bool? value) {
    setState(() {
      _touchedKeys.add(key);
      if (value ?? false) {
        _selected.add(key);
        _none = false; // „Nic z toho" a konkrétní zdroj se vylučují
      } else {
        _selected.remove(key);
      }
    });
    _scheduleSave();
  }

  void _toggleNone(bool? value) {
    setState(() {
      _noneTouched = true;
      _none = value ?? false;
      if (_none) _selected.clear();
    });
    _scheduleSave();
  }

  void _scheduleSave() {
    _debounce?.cancel();
    if (!_touched) return;
    _debounce = Timer(const Duration(milliseconds: 500), () {
      unawaited(_save());
    });
  }

  /// Co se pošle — viz [WearablesStepLogic.changesToSend].
  Map<String, String> _pendingChanges() => WearablesStepLogic.changesToSend(
        keys: _rows.map((r) => r.key),
        baseline: _baseline,
        checked: _selected,
        none: _none,
        touched: _touched,
        baselineKnown: _baselineKnown,
        touchedKeys: _touchedKeys,
      );

  /// ⭐ WST03: ukládá se po jednom; po každém potvrzení se rozdíl dopočítá
  /// znovu (viz [WearablesSaveSerializer]).
  late final WearablesSaveSerializer _saver = WearablesSaveSerializer(
    computeChanges: _pendingChanges,
    send: _put,
  );

  /// ⭐ Nic se nezměnilo ⇒ ⛔ žádný request (ani „potvrzovací" PUT stejných
  /// hodnot — server by u nich přepsal `set_by`/`updated_at`). Řeší
  /// [WearablesSaveSerializer.run] (prázdný rozdíl ⇒ konec).
  Future<void> _save() => _saver.run();

  /// Jeden PUT. `true` = server potvrdil a výchozí stav je posunutý.
  Future<bool> _put(Map<String, String> changes) async {
    // ⚠️ N-3: od teď je každý dřív odstartovaný GET zastaralý.
    _putSeq++;
    // ⭐ WST04: komu ta odpověď patří — zachytit PŘED požadavkem.
    final cacheGen = WearableIntentCache.instance.generation;
    final accountGen = AccountScope.currentGeneration;
    // ⭐ ČÁSTEČNÝ ZÁPIS: jen změněné klíče (server slučuje po klíčích),
    // ⛔ nikdy celý seznam jako blob (🪤 M3-003).
    final sources = <Map<String, String>>[
      for (final e in changes.entries)
        <String, String>{
          'key': e.key,
          'intent': e.value,
          'set_by': 'wizard',
        },
    ];
    _safeSetState(() => _saving = true);
    try {
      if (!getIt.isRegistered<ApiClient>()) {
        throw StateError('ApiClient není registrován');
      }
      final resp = await getIt<ApiClient>().dio.put<Map<String, dynamic>>(
        _path,
        data: <String, dynamic>{'sources': sources},
      );
      // PUT vrací stejný tvar jako GET → rovnou do cache, ať přehled
      // po dokončení wizardu už respektuje záměr bez dalšího dotazu.
      final body = resp.data;
      // ⭐ WST04: mezitím odhlášení / přepnutí účtu ⇒ odpověď patří
      // předchozímu účtu ⇒ ⛔ do cache ani do výchozího stavu.
      if (!AccountScope.isCurrent(accountGen) ||
          cacheGen != WearableIntentCache.instance.generation) {
        debugPrint('[WizardWearables] účet se změnil — odpověď PUT zahazuji');
        return false;
      }
      Map<String, String?>? confirmed;
      if (body != null) {
        await WearableIntentCache.instance
            .applyResponse(body, generation: cacheGen);
        confirmed = WearableIntentCache.parseIntents(body);
      }
      // ⭐ Nový výchozí stav = serverová pravda po zápisu (odeslané změny
      // jako minimum, kdyby server vrátil jen část). Další uložení tak pošle
      // zase jen to, co se od TEĎ změní — a opakované klepnutí sem a tam
      // neposílá nic.
      _baseline = <String, String?>{
        ..._baseline,
        ...changes,
        ...?confirmed,
      };
      // Server vrátil celý seznam ⇒ výchozí stav teď známe u všech řádků.
      if (confirmed != null && confirmed.isNotEmpty) _baselineKnown = true;
      _safeSetState(() => _saveFailed = false);
      return true;
    } catch (e) {
      // 🔴 Fail-open: řekni to, ale ⛔ neblokuj. Výchozí stav zůstává starý,
      // takže další klepnutí pošle tytéž změny znovu; jinak Menu → Zdraví &
      // wearables.
      debugPrint('[WizardWearables] PUT /data-sources selhal: $e');
      _safeSetState(() => _saveFailed = true);
      return false;
    } finally {
      _safeSetState(() => _saving = false);
    }
  }

  /// „Přeskočit" = ⛔ nic se nezapisuje, jen další krok.
  void _skip() {
    _debounce?.cancel();
    final controller = WizardScope.maybeOf(context);
    if (controller == null) return;
    if (controller.isLast) return; // shell tu ukazuje „Hotovo", ne nás
    unawaited(controller.next());
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final textTheme = theme.textTheme;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardWearablesTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        // ⭐ Text říká i to, že se to dá nastavit kdykoli v Menu → Zdraví &
        // wearables — proto smí být krok nepovinný s klidným svědomím.
        WizardHowItWorksCard(text: l10n.wizardWearablesBody),
        const SizedBox(height: 16),
        if (_loading)
          const Padding(
            padding: EdgeInsets.symmetric(vertical: 16),
            child: LinearProgressIndicator(),
          )
        else ...[
          Card(
            elevation: 0,
            color: theme.colorScheme.surfaceContainerHighest,
            child: Column(
              children: [
                // ⛔ Během PUT se NEZAMYKÁ: pomalá síť nesmí držet uživatele
                // v čekání na popisnou informaci. Poslední snímek vyhrává.
                for (final row in _rows)
                  CheckboxListTile(
                    key: ValueKey<String>('wizard_wearable_${row.key}'),
                    value: _selected.contains(row.key),
                    onChanged: (v) => _toggleSource(row.key, v),
                    title: Text(row.label),
                    // ℹ️ K-RUN3-5 (3. 11. 2026): Oura na TOMTO serveru není
                    // nastavená (modul `oura` = false, VV-S7) ⇒ průvodce to
                    // řekne u řádku (DK11), jako dlaždice Oura. ⛔ Řádek se
                    // neschovává ani nezamyká (záměr „mám Ouru" platí dál).
                    subtitle: WearablesStepLogic.ouraNenastavenaUradku(
                      key: row.key,
                      moduly: ServerConfig.moduly.value,
                    )
                        ? Text(
                            l10n.ouraNotConfiguredOnServer,
                            key: const ValueKey<String>(
                              'wizard_wearable_oura_nenastavena',
                            ),
                            style: textTheme.bodySmall?.copyWith(
                              color: SemanticColors.pruvodceNenastaveno,
                            ),
                          )
                        : null,
                    secondary: Icon(_iconFor(row.key)),
                    controlAffinity: ListTileControlAffinity.leading,
                  ),
                const Divider(height: 1),
                CheckboxListTile(
                  value: _none,
                  onChanged: _toggleNone,
                  title: Text(l10n.wizardWearablesNone),
                  secondary: const Icon(Icons.do_not_disturb_alt_outlined),
                  controlAffinity: ListTileControlAffinity.leading,
                ),
              ],
            ),
          ),
          if (_saving) ...[
            const SizedBox(height: 6),
            const LinearProgressIndicator(minHeight: 2),
          ],
          if (_saveFailed) ...[
            const SizedBox(height: 10),
            Row(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Icon(
                  Icons.cloud_off_outlined,
                  size: 18,
                  color: theme.colorScheme.error,
                ),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    l10n.wizardWearablesSaveError,
                    style: textTheme.bodySmall
                        ?.copyWith(color: theme.colorScheme.error),
                  ),
                ),
              ],
            ),
          ],
          const SizedBox(height: 8),
          Align(
            alignment: Alignment.centerRight,
            child: TextButton(
              onPressed: _skip,
              child: Text(l10n.wizardWearablesSkip),
            ),
          ),
        ],
      ],
    );
  }

  /// Ikona podle klíče; neznámý zdroj (server je novější než appka) dostane
  /// obecnou ikonu — ⛔ nikdy se nezamlčí.
  IconData _iconFor(String key) {
    switch (key) {
      case WearableSourceIds.garmin:
        return Icons.watch_outlined;
      case WearableSourceIds.oura:
        return Icons.radio_button_unchecked;
      case WearableSourceIds.healthConnect:
        return Icons.health_and_safety_outlined;
      default:
        return Icons.devices_other;
    }
  }
}
