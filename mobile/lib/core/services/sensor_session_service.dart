import 'dart:async';
import 'dart:convert';

import 'package:dio/dio.dart' show DioException;
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/remote/sensor_sessions_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Sledování životnosti CGM senzoru — „kolik dní zbývá do konce senzoru".
///
/// Návrh: `docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md`.
///
/// PROČ: uživatel potřebuje před cestou vědět, jestli si má vzít náhradní
/// senzor, nebo to počká domů. Je to ručně udržovaný údaj (appka nemá spolehlivý
/// hák „uživatel právě nasadil senzor").
///
/// ⚠️ SERVEROVÁ ZÁLOHA: session se zrcadlí na `/api/v1/sensors/sessions`,
/// protože lokální úložiště se NEPŘENÁŠÍ na nový telefon (`allowBackup=false`
/// + Keystore per-zařízení). Konfliktní pravidlo je STEJNÉ jako u per
/// ([PenConfigSyncService]): **lokál je zdroj pravdy**, ze serveru se stahuje
/// jen do prázdna (nový telefon / reinstalace).
///
/// ⚠️ PRAVIDLO PŘETEČENÍ: když senzor běží déle než nastavená životnost, stav
/// NEZMIZÍ — vrací se [SensorState.overdue] a karta zežloutne s textem „možná
/// jste zapomněl(a) zaznamenat výměnu". Lepší přiznat nejistotu než tiše ukazovat
/// nesmysl (`docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`).
///
/// ⚠️ VÝJIMKA (8/2026): ta VÝZVA má smysl jen tehdy, když uživatel nemá jiný
/// ŽIVÝ senzor. Když jeden dojede a druhý měří, je to normální stav, ne
/// opomenutí — viz [isSupersededByLiveSensor]. Stav `overdue` se tím NEMĚNÍ,
/// mění se jen to, co se z něj řekne uživateli.
///
/// ⚠️ ZÁSOBY: tahle služba do zásob NIKDY nesahá. Odečet 1 senzoru ze skladu
/// se vždycky ptá v UI (viz `sensor_session_card.dart`) — fail-safe směr je
/// NEODEČÍST, aby si uživatel omylem neodečetl dvakrát.
///
/// Fail-open: offline / 401 / 5xx nesmí zablokovat zadání výměny — všechno
/// síťové je obalené try/catch a nikdy to nevyhazuje.
class SensorSessionService {
  SensorSessionService({
    SensorSessionsApiClient? api,
    AccountScope? accountScope,
  })  : _api = api,
        _accountScope = accountScope;

  final SensorSessionsApiClient? _api;

  /// P-01: sessions v SharedPreferences nejsou account-scoped. Bez guardu by
  /// po přepnutí účtu na sdíleném telefonu push nahrál senzor účtu A do účtu B.
  final AccountScope? _accountScope;

  /// SharedPreferences klíč se seznamem session (JSON pole).
  static const String storageKey = 'sensor_sessions_v1';

  /// Id účtu, kterému patří lokální seznam (P-01 guard).
  ///
  /// ⭐ RUN5-NAL N3 (31. 10. 2026): veřejné, ať ho úklid při přepnutí účtu
  /// (`AccountSwitchCleanup.prefsOsobni`) maže spolu s [storageKey].
  static const String ownerKey = 'sensor_sessions_owner_user_id';
  static const String _ownerKey = ownerKey;

  /// Kolik session držíme lokálně (historie výměn se hodí, ale nemá růst).
  static const int maxStoredSessions = 20;

  /// Throttle pro NEvynucené pushe (periodický reconcile ze sync cyklu).
  static const Duration _minPushInterval = Duration(minutes: 5);

  /// Backoff po „prázdném" pullu (server nic nemá) — ať sync nedělá GET
  /// každou minutu.
  static const Duration _emptyPullBackoff = Duration(hours: 6);

  /// Notifikace pro UI: karty se přihlásí a překreslí se po každé změně.
  static final ValueNotifier<int> revision = ValueNotifier<int>(0);

  /// HR05: předpona klíče seznamu čekajících serverových smazání (tombstony).
  /// Klíč je PER ÚČET (`…_<userId>`), ať se smazání účtu A nikdy neodešle pod
  /// účtem B a po návratu účtu A se dopošle.
  static const String tombstoneKeyPrefix = 'sensor_sessions_tombstones_v1';

  /// ⭐ N-4 (rozhodnutí majitele 3. 11. 2026 „6 → ano", varianta a): TRVALÝ
  /// příznak „lokální senzory mají změnu, kterou server ještě nepotvrdil".
  ///
  /// PROČ: záloha senzoru je fail-open a odložená (throttle 5 min). Senzor
  /// zadaný offline krátce před přepnutím účtu se dřív ztratil — úklid
  /// přepnutí (`AccountSwitchCleanup.prefsOsobni`) smazal [storageKey]
  /// a na serveru nebyl. Příznak teď počítá `AppDatabase.pocetNeodeslanych`
  /// (= `PocetNeodeslanych.prefSenzory`) ⇒ přepnutí účtu / serveru se
  /// ZABLOKUJE stejně jako u ostatních neodeslaných záznamů (DK11 věta).
  ///
  /// Hodnota = značka změny (µs). Smaže se jen po ÚSPĚŠNÉM PUT, a jen když se
  /// mezitím nezměnila (změna během letu PUT ⇒ zůstává, odejde příště).
  /// Vědomé zahození (`zahodNeodeslane`) ho maže taky.
  static const String unsentKey = 'sensor_sessions_unsent_v1';

  DateTime? _lastPush;
  DateTime? _lastEmptyPull;

  /// ❔→✅ RUN5-NAL-3 (3. 11. 2026): generace účtu ([AccountScope]), ve které
  /// server vrátil prázdný seznam. Přestávka [_emptyPullBackoff] platí ⛔ jen
  /// pro TENTÝŽ účet / session. Dřív přežila přepnutí účtu (úklid
  /// `AccountSwitchCleanup` maže jen prefs, ne paměť služby) ⇒ účet A bez
  /// senzorů a do 6 h přihlášený účet B (Jan) svůj běžící Libre neviděl.
  int? _lastEmptyPullGenerace;
  bool _pushInFlight = false;

  // ⭐ NEW-MOB-03 (audit 2026-09-27, rozhodnutí 28. 9. — Q3 A): JEDNA
  // sériová fronta pro zálohu (PUT) i smazání (DELETE) session. Dřív měly
  // nezávislé příznaky ⇒ senzor přidaný omylem a hned smazaný: DELETE
  // předběhl starší PUT a ten pak na serveru session OŽIVIL (`is_deleted =
  // False`) ⇒ obnova na novém telefonu ji vrátila a u Libre zmizela nabídka
  // „detekován nový senzor". Teď DELETE nikdy neodejde, dokud běží PUT
  // (a naopak).
  Future<void> _retez = Future<void>.value();

  /// Id session smazaných ([deleteSession]) během letu PUT (`null` = žádný
  /// PUT neletí). Po PUT dostanou znovu tombstone a DELETE (NEW-MOB-03).
  Set<String>? _smazanoBehemPut;

  /// Zařadí [prace] na konec sériové fronty. Chyba jedné práce ⛔ nezasekne
  /// frontu (další práce běží dál).
  Future<T> _serialne<T>(Future<T> Function() prace) {
    final vysledek = _retez.then((_) => prace());
    _retez = vysledek.then<void>(
      (_) {},
      onError: (Object e, StackTrace st) {},
    );
    return vysledek;
  }

  // ─────────────────────────────────────────────────────── čtení / zápis lokál
  /// Všechny lokálně známé session (nejnovější první).
  ///
  /// ⭐ RUN5-NAL N3 (31. 10. 2026): seznam, který patří JINÉMU účtu (vlastník
  /// ≠ přihlášený účet), se ⛔ nevrací ani nepřebírá — zahodí se
  /// ([_zahodCiziSeznam]) a účet B pak dostane své senzory ze serveru
  /// ([pullIfEmpty] vidí prázdno). Dřív ho účet B viděl na Přehledu a první
  /// přidání senzoru ho „přivlastnilo" (`_setOwner`) ⇒ push nahrál cizí
  /// senzor do účtu B. Cizí seznam je na serveru účtu A (P-01 push hlídal
  /// vlastníka), takže se zahozením nic neztratí.
  Future<List<SensorSession>> getAll() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      if (await _zahodCiziSeznam(prefs)) return const <SensorSession>[];
      final raw = prefs.getString(storageKey);
      return decodeList(raw);
    } catch (e) {
      debugPrint('[SensorSession] read error: $e');
      return const <SensorSession>[];
    }
  }

  /// VŠECHNY běžící session (bez `endedAt`), nejnovější první.
  ///
  /// ⚠️ SOUBĚŽNÉ SENZORY: od 8/2026 smí běžet víc senzorů zároveň (Libre +
  /// Dexcom vedle sebe). Karta na dashboardu, karta v hubu i připomínky proto
  /// pracují s tímhle SEZNAMEM — kdyby braly jen [getCurrent], druhý senzor by
  /// tiše zmizel a jeho výměnu by uživatel prošvihl.
  ///
  /// Vrací i session PO expiraci — přetečení se nesmí schovat (viz docstring).
  Future<List<SensorSession>> getActive() async {
    final all = await getAll(); // už seřazeno nejnovější první
    return all.where((s) => s.endedAt == null).toList();
  }

  /// Aktuálně běžící session (bez `endedAt`), nebo null když žádná není.
  ///
  /// ⚠️ Když běží víc senzorů, vrací **jen ten nejnovější**. Nové volající
  /// pište proti [getActive] — tahle metoda tu zůstává kvůli zpětné
  /// kompatibilitě a pro místa, kde opravdu stačí „nějaký běžící" (např.
  /// prefill dialogu).
  Future<SensorSession?> getCurrent() async {
    final active = await getActive();
    return active.isEmpty ? null : active.first;
  }

  /// Běžící session patřící ke ZDROJI [family] ('libre' | 'dexcom').
  ///
  /// Pořadí hledání (vyhrává první nález):
  ///   1. session, jejíž [familyOf] se shoduje,
  ///   2. session s NEURČENÝM typem (`sensorType == null` nebo neznámý) —
  ///      to jsou starší záznamy z doby, kdy se model senzoru neukládal, a
  ///      je to skoro jistě týž senzor.
  ///
  /// ⚠️ Bod 2 je pojistka zpětné kompatibility: bez něj by uživatel s jednou
  /// „netypovanou" session přestal být pro Libre detekci vidět a appka by mu
  /// založila DRUHÝ senzor místo výměny toho jednoho.
  ///
  /// null = běží jen senzory JINÉ známé rodiny (nebo nic).
  Future<SensorSession?> activeForFamily(String family) async {
    final active = await getActive();
    for (final s in active) {
      if (familyOf(s.sensorType) == family) return s;
    }
    for (final s in active) {
      if (familyOf(s.sensorType) == null) return s;
    }
    return null;
  }

  /// Zapiš celý seznam (ořízne na [maxStoredSessions], seřadí nejnovější první).
  ///
  /// [neodeslano] = změna od uživatele, kterou musí server teprve dostat
  /// (⭐ N-4: nastaví [unsentKey]). Obnova ze serveru ⇒ `false`.
  Future<void> _save(
    List<SensorSession> sessions, {
    bool neodeslano = false,
  }) async {
    final sorted = [...sessions]
      ..sort((a, b) => b.startedAt.compareTo(a.startedAt));
    final trimmed = sorted.length > maxStoredSessions
        ? _trimKeepingActive(sorted)
        : sorted;
    final prefs = await SharedPreferences.getInstance();
    await prefs.reload();
    // ⭐ N-4: příznak NEJDŘÍV (spadne-li zápis mezi, přepnutí se spíš
    // zablokuje zbytečně, ⛔ nikdy nepustí neodeslaný senzor do úklidu).
    if (neodeslano && _api != null) {
      await prefs.setString(
        unsentKey,
        DateTime.now().microsecondsSinceEpoch.toString(),
      );
    }
    await prefs.setString(
      storageKey,
      jsonEncode(trimmed.map((s) => s.toJson()).toList()),
    );
    await _setOwner();
    revision.value++;
  }

  /// ⭐ N-4: značka neodeslané změny ([unsentKey]); `null` = vše odesláno.
  Future<String?> _znackaNeodeslane() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      return prefs.getString(unsentKey);
    } catch (_) {
      return null;
    }
  }

  /// ⭐ N-4: smaže příznak, jen když je pořád [znacka] (⛔ změnu zadanou
  /// během letu PUT neodepsat jako odeslanou).
  Future<void> _odepisNeodeslane(String? znacka) async {
    if (znacka == null) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      if (prefs.getString(unsentKey) == znacka) {
        await prefs.remove(unsentKey);
      }
    } catch (e) {
      debugPrint('[SensorSession] priznak neodeslane nejde smazat: $e');
    }
  }

  /// ⭐ N-4: má telefon změnu senzoru, kterou server ještě nepotvrdil?
  /// (Pro testy a diagnostiku; přepnutí účtu počítá `pocetNeodeslanych`.)
  Future<bool> maNeodeslane() async => (await _znackaNeodeslane()) != null;

  /// Ořez historie, který NIKDY nezahodí běžící session.
  ///
  /// ⚠️ Naivní `sublist(0, 20)` (podle času nasazení) by u dvou souběžných
  /// senzorů uměl vyhodit ten druhý: přeteklý senzor nasazený před dvěma
  /// měsíci je „starý" a stačí 20 novějších záznamů, aby vypadl. Uživateli by
  /// pak zmizela karta i připomínka výměny — přesně to, co tahle funkce má
  /// znemožnit. Běžící mají absolutní přednost, zbytek místa dostane nejnovější
  /// historie.
  static List<SensorSession> _trimKeepingActive(List<SensorSession> sorted) {
    final active = sorted.where((s) => s.endedAt == null).toList();
    final ended = sorted.where((s) => s.endedAt != null).toList();
    final room = maxStoredSessions - active.length;
    final kept = <SensorSession>[
      ...active,
      if (room > 0) ...ended.take(room),
    ]..sort((a, b) => b.startedAt.compareTo(a.startedAt));
    return kept;
  }

  /// Zaznamenej výměnu senzoru: ukonči běžící session a založ novou.
  ///
  /// [startedAt] smí být i v minulosti — uživatel často klikne až později
  /// („jeden nikdy neví, kdy to budu chtít zadávat"). Vrací novou session.
  ///
  /// [replacesSessionId] = id senzoru, který se vyměňuje. **null = ukončí se
  /// VŠECHNY běžící** (přesně chování před souběžnými senzory — proto je to
  /// výchozí hodnota a starší volající se nemusí měnit). Když běží dva senzory,
  /// UI vždycky předá konkrétní id, aby výměna Libre neukončila Dexcom.
  ///
  /// ⚠️ Zásoby tahle metoda NEODEČÍTÁ. To dělá až UI po POTVRZENÍ uživatelem.
  Future<SensorSession> replaceSensor({
    required DateTime startedAt,
    required int durationDays,
    String? sensorType,
    String source = 'manual',
    String? sensorSerial,
    String? replacesSessionId,
  }) =>
      _start(
        startedAt: startedAt,
        durationDays: durationDays,
        sensorType: sensorType,
        source: source,
        sensorSerial: sensorSerial,
        endActive: true,
        replacesSessionId: replacesSessionId,
      );

  /// Přidej DALŠÍ souběžně běžící senzor — **nic neukončuje**.
  ///
  /// Pro případ „k běžícímu Libre si nasazuju ještě Dexcom". Každý senzor si
  /// pak žije vlastní životností, má vlastní odpočet i vlastní připomínku.
  ///
  /// ⚠️ Zásoby tahle metoda NEODEČÍTÁ (stejně jako [replaceSensor]).
  Future<SensorSession> addSensor({
    required DateTime startedAt,
    required int durationDays,
    String? sensorType,
    String source = 'manual',
    String? sensorSerial,
  }) =>
      _start(
        startedAt: startedAt,
        durationDays: durationDays,
        sensorType: sensorType,
        source: source,
        sensorSerial: sensorSerial,
        endActive: false,
        replacesSessionId: null,
      );

  Future<SensorSession> _start({
    required DateTime startedAt,
    required int durationDays,
    required String? sensorType,
    required String source,
    required String? sensorSerial,
    required bool endActive,
    required String? replacesSessionId,
  }) async {
    final all = await getAll();
    final rest = <SensorSession>[];
    for (final s in all) {
      final ends = endActive &&
          s.endedAt == null &&
          (replacesSessionId == null || s.id == replacesSessionId);
      if (ends) {
        // Předchozí senzor skončil nejpozději v okamžiku nasazení nového.
        // Když uživatel zadá výměnu zpětně PŘED start staré session (překlep),
        // použijeme start staré session, ať `endedAt` nikdy nepředchází startu.
        final end = startedAt.isBefore(s.startedAt) ? s.startedAt : startedAt;
        rest.add(s.copyWith(endedAt: end));
      } else {
        rest.add(s);
      }
    }
    final created = SensorSession(
      id: const Uuid().v4(),
      startedAt: startedAt,
      durationDays: clampDuration(durationDays),
      sensorType: sensorType,
      source: source == 'auto_llu' ? 'auto_llu' : 'manual',
      sensorSerial: sensorSerial,
    );
    await _save([created, ...rest], neodeslano: true); // N-4
    unawaited(push(force: true));
    return created;
  }

  /// Uprav existující session (čas nasazení / délka / typ). Nemění identitu.
  Future<SensorSession?> updateSession(
    String id, {
    DateTime? startedAt,
    int? durationDays,
    String? sensorType,
    bool? supplyDeducted,
    DateTime? endedAt,
  }) async {
    final all = await getAll();
    final idx = all.indexWhere((s) => s.id == id);
    if (idx < 0) return null;
    final updated = all[idx].copyWith(
      startedAt: startedAt,
      durationDays:
          durationDays == null ? null : clampDuration(durationDays),
      sensorType: sensorType,
      supplyDeducted: supplyDeducted,
      endedAt: endedAt,
    );
    all[idx] = updated;
    await _save(all, neodeslano: true); // N-4
    unawaited(push(force: true));
    return updated;
  }

  /// Smaž session (uživatel ji zadal omylem). Lokálně i na serveru (tombstone).
  ///
  /// HR05 (audit 2026-09-23): komentář sliboval tombstone, kód ho neměl —
  /// offline smazání poslední session se jen `debugPrint`-lo a příští
  /// [pullIfEmpty] (prázdný lokál!) ji ze serveru vrátil zpátky. Teď se id
  /// NEJDŘÍV zapíše do trvalého seznamu čekajících smazání, pak se smaže
  /// lokálně; DELETE se opakuje v každém syncu, dokud server nepotvrdí, a pull
  /// tombstonované session nikdy neobnoví.
  Future<void> deleteSession(String id) async {
    final all = await getAll();
    final rest = all.where((s) => s.id != id).toList();
    if (rest.length == all.length) return;
    if (_api != null && await _ownsLocalSessions()) {
      await _addTombstone(id);
      // NEW-MOB-03: smazáno během letu PUT ⇒ po PUT znovu tombstone + DELETE.
      _smazanoBehemPut?.add(id);
    }
    await _save(rest);
    unawaited(odeslatCekajiciSmazani());
  }

  // ─────────────────────────────────────────── HR05: čekající serverová smazání
  Future<String> _tombstoneKey() async {
    int? uid;
    try {
      uid = await _accountScope?.getStoredAccountUserId();
    } catch (_) {
      uid = null;
    }
    return '${tombstoneKeyPrefix}_${uid ?? 'nezname'}';
  }

  /// Id session smazaných lokálně, jejichž DELETE server ještě nepotvrdil
  /// (aktuální účet).
  Future<Set<String>> cekajiciSmazani() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final raw = prefs.getString(await _tombstoneKey());
      if (raw == null || raw.isEmpty) return <String>{};
      final decoded = jsonDecode(raw);
      if (decoded is! List) return <String>{};
      return decoded.whereType<String>().toSet();
    } catch (e) {
      debugPrint('[SensorSession] tombstone read error: $e');
      return <String>{};
    }
  }

  Future<void> _writeTombstones(Set<String> ids) async {
    final prefs = await SharedPreferences.getInstance();
    final key = await _tombstoneKey();
    if (ids.isEmpty) {
      await prefs.remove(key);
    } else {
      await prefs.setString(key, jsonEncode(ids.toList()..sort()));
    }
  }

  Future<void> _addTombstone(String id) async {
    try {
      final ids = await cekajiciSmazani();
      if (ids.add(id)) await _writeTombstones(ids);
    } catch (e) {
      debugPrint('[SensorSession] tombstone write error: $e');
    }
  }

  /// Pošli všechna čekající smazání. Potvrzené (2xx, i 404 = už není) se ze
  /// seznamu odeberou; výpadek je nechá na příští sync. Vrací počet
  /// potvrzených. Nikdy nevyhazuje.
  ///
  /// ⭐ NEW-MOB-03: běží v sériové frontě ZA případným rozběhnutým PUT
  /// (DELETE nikdy nepředběhne zálohu, která by session oživila).
  Future<int> odeslatCekajiciSmazani() {
    final api = _api;
    if (api == null) return Future<int>.value(0);
    return _serialne(() => _odeslatCekajiciSmazaniBezZamku(api));
  }

  /// Tělo [odeslatCekajiciSmazani] — ⛔ volat jen UVNITŘ sériové fronty
  /// (z [push] bez druhého zamčení, jinak by se fronta zablokovala sama
  /// na sebe).
  Future<int> _odeslatCekajiciSmazaniBezZamku(
    SensorSessionsApiClient api,
  ) async {
    var potvrzeno = 0;
    try {
      final ids = await cekajiciSmazani();
      if (ids.isEmpty) return 0;
      final hotovo = <String>{};
      for (final id in ids) {
        try {
          await api.delete(id);
          hotovo.add(id);
        } on DioException catch (e) {
          if (e.response?.statusCode == 404) {
            hotovo.add(id); // na serveru už není — cíl splněn
          } else {
            debugPrint('[SensorSession] delete $id odloženo: ${e.type}');
          }
        } catch (e) {
          debugPrint('[SensorSession] delete $id odloženo: $e');
        }
      }
      if (hotovo.isNotEmpty) {
        // Znovu načíst — mezitím mohlo přibýt další smazání.
        final zbyva = await cekajiciSmazani();
        zbyva.removeAll(hotovo);
        await _writeTombstones(zbyva);
        potvrzeno = hotovo.length;
      }
    } catch (e) {
      debugPrint('[SensorSession] tombstone flush error: $e');
    }
    return potvrzeno;
  }

  // ──────────────────────────────────────────────────────────────────── push
  /// Pošli lokální sadu session na server. [force] = ignoruj throttle.
  ///
  /// ⭐ NEW-MOB-03: celé tělo (čekající smazání + PUT + kontrola po PUT) běží
  /// v JEDNÉ sériové frontě s [odeslatCekajiciSmazani]. Už rozběhnutá /
  /// zařazená záloha ⇒ druhá se nezakládá (jako dřív), jen se ZA ni zařadí
  /// odeslání čekajících smazání.
  Future<void> push({bool force = false}) async {
    final api = _api;
    if (api == null) return;
    if (_pushInFlight) {
      // HR05: čekající smazání odejdou i teď — ale až PO běžící záloze.
      await odeslatCekajiciSmazani();
      return;
    }
    _pushInFlight = true;
    try {
      await _serialne(() => _pushBezZamku(api, force: force));
    } finally {
      _pushInFlight = false;
    }
  }

  /// Tělo [push] — ⛔ volat jen uvnitř sériové fronty.
  Future<void> _pushBezZamku(
    SensorSessionsApiClient api, {
    required bool force,
  }) async {
    // HR05: čekající smazání NEJDŘÍV a i při throttlu / prázdném seznamu —
    // typicky jde právě o smazání POSLEDNÍ session. (Uvnitř fronty ⇒ bez
    // druhého zamčení.)
    await _odeslatCekajiciSmazaniBezZamku(api);
    try {
      // ⭐ N-4: značka čtená PŘED seznamem — co přibude potom, zůstane
      // neodeslané. Neodeslaná změna ⇒ throttle se neuplatní (sync cyklus
      // ji dožene hned, ne až za 5 min — i „Nejdřív odeslat" v odhlášení).
      final znacka = await _znackaNeodeslane();
      if (!force &&
          znacka == null &&
          _lastPush != null &&
          DateTime.now().difference(_lastPush!) < _minPushInterval) {
        return;
      }
      final sessions = await getAll();
      if (sessions.isEmpty) {
        // Není co zálohovat (lokál prázdný / cizí seznam zahozen) ⇒ ani co
        // ztratit; příznak by jinak blokoval přepnutí navždy.
        await _odepisNeodeslane(znacka);
        return;
      }
      if (!await _ownsLocalSessions()) {
        debugPrint('[SensorSession] push přeskočen — patří jinému účtu');
        return;
      }
      final generace = AccountScope.currentGeneration;
      final smazanoBehemLetu = <String>{};
      _smazanoBehemPut = smazanoBehemLetu;
      try {
        await api.putAll(sessions.map(toWire).toList());
      } finally {
        _smazanoBehemPut = null;
      }
      _lastPush = DateTime.now();
      debugPrint('[SensorSession] push OK (${sessions.length})');
      // ⭐ N-4: server seznam potvrdil ⇒ příznak pryč (jen týž účet a jen
      // když se mezitím nic nezměnilo).
      if (AccountScope.isCurrent(generace)) {
        await _odepisNeodeslane(znacka);
      }
      // ⭐ NEW-MOB-03: session smazaná, zatímco PUT letěl — PUT ji na serveru
      // mohl oživit ⇒ znovu tombstone a DELETE (teď už PO PUT). Jen stejný
      // účet (⛔ tombstone jiného účtu).
      final odeslano = sessions.map((x) => x.id).toSet();
      final znovu = smazanoBehemLetu.intersection(odeslano);
      if (znovu.isNotEmpty &&
          AccountScope.isCurrent(generace) &&
          await _ownsLocalSessions()) {
        for (final id in znovu) {
          await _addTombstone(id);
        }
        await _odeslatCekajiciSmazaniBezZamku(api);
      }
    } catch (e) {
      // Fail-open — offline/401 nesmí ovlivnit UI; PUT je idempotentní upsert,
      // takže příští sync cyklus to dožene.
      debugPrint('[SensorSession] push error: $e');
    }
  }

  // ──────────────────────────────────────────────────────────────────── pull
  /// Obnova na novém telefonu: stáhni session ze serveru, ale **JEN když
  /// lokálně žádná není**. Vrací počet obnovených (0 = nic se nedělo).
  ///
  /// Lokál je zdroj pravdy (uživatel zadává výměnu i offline) → serverová
  /// kopie NIKDY nepřepíše existující lokální stav.
  Future<int> pullIfEmpty({bool force = false}) async {
    final api = _api;
    if (api == null) return 0;
    try {
      final local = await getAll();
      if (local.isNotEmpty) return 0;
      // HR05: nejdřív dopošli čekající smazání; co server ještě nepotvrdil,
      // se ze serverové kopie NEOBNOVÍ (jinak by se smazaný senzor vrátil).
      await odeslatCekajiciSmazani();
      final smazane = await cekajiciSmazani();
      final generace = AccountScope.currentGeneration;
      if (!force &&
          _lastEmptyPull != null &&
          _lastEmptyPullGenerace == generace &&
          DateTime.now().difference(_lastEmptyPull!) < _emptyPullBackoff) {
        return 0;
      }
      final rows = await api.list();
      if (rows.isEmpty) {
        _lastEmptyPull = DateTime.now();
        _lastEmptyPullGenerace = generace;
        return 0;
      }
      final restored = <SensorSession>[];
      for (final row in rows) {
        final s = fromWire(row);
        if (s != null && !smazane.contains(s.id)) restored.add(s);
      }
      if (restored.isEmpty) return 0;

      // Double-check: mezi čtením a zápisem mohl uživatel zadat výměnu ručně →
      // lokál vyhrává a NEPŘEPISUJEME.
      final recheck = await getAll();
      if (recheck.isNotEmpty) return 0;

      await _save(restored);
      debugPrint('[SensorSession] obnoveno ${restored.length} ze serveru');
      return restored.length;
    } catch (e) {
      debugPrint('[SensorSession] pull error: $e');
      return 0;
    }
  }

  /// Tolerance „tuhle aktivaci už mám zaznamenanou". Ruční zadání se nikdy
  /// netrefí na minutu přesně (uživatel klikne o pár hodin později), takže
  /// dedup automatické detekce musí být benevolentní. Musí odpovídat
  /// `_DETECT_MATCH_WINDOW` na serveru.
  static const Duration detectMatchWindow = Duration(hours: 12);

  /// Má už uživatel session pro tuhle aktivaci? (dedup automatické detekce)
  ///
  /// Shoda podle SÉRIA (spolehlivé), a když sérium chybí, podle blízkosti času.
  /// Fail-safe směr = raději „už mám" (neptáme se) než dvojitá session.
  ///
  /// [family] omezí shodu PODLE ČASU jen na senzory téhož zdroje (+ ty bez
  /// určeného typu). ⚠️ Bez toho by u souběžných senzorů stačilo nasadit
  /// Dexcom pár hodin před Librem a detekce Libre by se navždy odmlčela
  /// („to už mám") — sérium se přitom neshoduje. Sériové číslo shodu dělá
  /// vždycky, bez ohledu na [family].
  Future<bool> isActivationTracked({
    String? sensorSerial,
    required DateTime activatedAt,
    String? family,
  }) async {
    final all = await getAll();
    for (final s in all) {
      if (sensorSerial != null &&
          sensorSerial.isNotEmpty &&
          s.sensorSerial == sensorSerial) {
        return true;
      }
      if (family != null) {
        final f = familyOf(s.sensorType);
        if (f != null && f != family) continue; // jiný senzor, jiná session
      }
      final diff = s.startedAt.difference(activatedAt).abs();
      if (diff <= detectMatchWindow) return true;
    }
    return false;
  }

  /// NÁVRH automatické detekce z LibreLinkUp (server jen čte, co poller
  /// zapsal — nic nezakládá). Vrací null, když není co nabízet nebo když
  /// dotaz selhal (offline).
  Future<DetectedSensor?> fetchDetected() async {
    final api = _api;
    if (api == null) return null;
    try {
      final raw = await api.detected();
      if (raw == null) return null;
      if (raw['available'] != true) return null;
      final ts = raw['activated_at'];
      final activated = ts is String ? DateTime.tryParse(ts)?.toLocal() : null;
      if (activated == null) return null;
      return DetectedSensor(
        sensorSerial: raw['sensor_serial'] as String?,
        activatedAt: activated,
        alreadyTracked: raw['already_tracked'] == true,
        suggestedDurationDays:
            (raw['suggested_duration_days'] as num?)?.toInt() ??
                fallbackDurationDays,
      );
    } catch (e) {
      debugPrint('[SensorSession] detected error: $e');
      return null;
    }
  }

  // ───────────────────────────────────────────── P-01 guard (vlastník sessions)
  Future<bool> _ownsLocalSessions() async {
    try {
      final scope = _accountScope;
      if (scope == null) return true; // bez scope neřešíme (unit testy)
      final current = await scope.getStoredAccountUserId();
      if (current == null) return true; // id účtu neznámé → fail-open jako dřív
      final prefs = await SharedPreferences.getInstance();
      final owner = prefs.getInt(_ownerKey);
      if (owner == null) {
        await prefs.setInt(_ownerKey, current);
        return true;
      }
      return owner == current;
    } catch (e) {
      debugPrint('[SensorSession] owner check failed (fail-open): $e');
      return true;
    }
  }

  /// ⭐ RUN5-NAL N3: `true` = lokální seznam patřil JINÉMU účtu a byl právě
  /// zahozen (i s vlastníkem). Neznámý vlastník nebo neznámý přihlášený účet
  /// ⇒ `false` (beze změny — jediný účet / starší instalace, P-01 fail-open).
  /// ⛔ Nikdy nevyhazuje.
  Future<bool> _zahodCiziSeznam(SharedPreferences prefs) async {
    try {
      final scope = _accountScope;
      if (scope == null) return false;
      final owner = prefs.getInt(_ownerKey);
      if (owner == null) return false;
      final current = await scope.getStoredAccountUserId();
      if (current == null || current == owner) return false;
      await prefs.remove(storageKey);
      await prefs.remove(_ownerKey);
      // N-4: příznak patřil zahozenému cizímu seznamu (⛔ blokovat účet B).
      await prefs.remove(unsentKey);
      _lastEmptyPull = null; // ⇒ pullIfEmpty hned stáhne senzory účtu B
      debugPrint('[SensorSession] lokální senzory patřily jinému účtu '
          '($owner ≠ $current) ⇒ zahozeny, obnova ze serveru');
      revision.value++;
      return true;
    } catch (e) {
      debugPrint('[SensorSession] kontrola vlastníka (fail-open): $e');
      return false;
    }
  }

  Future<void> _setOwner() async {
    try {
      final current = await _accountScope?.getStoredAccountUserId();
      if (current == null) return;
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(_ownerKey, current);
    } catch (e) {
      debugPrint('[SensorSession] owner write failed: $e');
    }
  }


  // ═══════════════════════════════════════════════════════ ČISTÝ VÝPOČET
  // Dvojník serverového `backend/services/sensor_lifetime.py` — konstanty
  // i hranice MUSÍ zůstat identické (když měníš tady, měň i tam).

  /// Výchozí životnosti (dny). Editovatelné — výrobci to mění.
  static const Map<String, int> defaultDurationDays = <String, int>{
    'libre2plus': 15, // FreeStyle Libre 2 Plus
    'libre3': 14, // FreeStyle Libre 3
    'libre3plus': 15,
    'dexcom_one_plus': 10, // Dexcom ONE+
    'dexcom_g6': 10,
    'dexcom_g7': 10,
    // Hodnoty z wizardu (`sensor_type`) — volba ZDROJE, ne modelu.
    'libre2': 14,
    'dexcom': 10,
    // 🔌 Vlna Syai (S1, 27. 10. 2026): Syai Tag = 14 dní (runbook vlny §3.4).
    // ⚠️ Dvojník serverového `sensor_lifetime.py` doplňuje agent B.
    'syai_tag': 14,
    'syai': 14,
  };

  /// Lidské názvy modelů. ⚠️ JEDINÝ katalog názvů — bere z něj nabídka
  /// v dialogu (`kSensorPresets`), karta na dashboardu i text připomínky.
  /// Dokud názvy bydlely jen v UI, notifikace o nich nevěděla a u dvou
  /// souběžných senzorů by nešlo poznat, KTERÝ z nich končí.
  static const Map<String, String> modelLabels = <String, String>{
    'libre2plus': 'FreeStyle Libre 2 Plus',
    'libre3': 'FreeStyle Libre 3',
    'libre3plus': 'FreeStyle Libre 3 Plus',
    'dexcom_one_plus': 'Dexcom ONE+',
    'dexcom_g6': 'Dexcom G6',
    'dexcom_g7': 'Dexcom G7',
    // D-2 (auditor 24. 11., majitel 25. 11. „D-2 ano“): `libre2` = volba ZDROJE
    // v průvodci (jakýkoli Libre přes LibreLinkUp: 2, 2 Plus, 3, 3 Plus).
    'libre2': 'FreeStyle Libre',
    'dexcom': 'Dexcom',
    'syai_tag': 'Syai Tag',
    'syai': 'Syai',
  };

  /// Název modelu pro zobrazení; neznámý/null → obecné „Senzor"
  /// (ARB `sensorGenericLabel`; bez [l10n] česky).
  static String labelFor(String? sensorType, {AppLocalizations? l10n}) {
    final obecny = l10n?.sensorGenericLabel ?? 'Senzor';
    final key = sensorType?.trim().toLowerCase();
    if (key == null || key.isEmpty) return obecny;
    return modelLabels[key] ?? obecny;
  }

  /// ⭐ JEDINÝ SEZNAM RODIN CGM SENZORŮ. Klíč = rodina, hodnota = předpony,
  /// po kterých se pozná.
  ///
  /// Rozpoznává se z NĚJ obojí:
  ///   * MODEL senzoru (`sensor_type`: `libre2plus`, `dexcom_g7`) → [familyOf],
  ///   * ID ZDROJE glykémie (`CgmSourceRegistry.catalog`: `libre_linkup`,
  ///     `dexcom_share`) → [familyOfSourceId].
  ///
  /// ⚠️ PROČ JEDNA TABULKA: do 8/2026 tu byla DVĚ nezávislá prefixová pravidla
  /// (jedno v [familyOf], druhé v [familyOfSourceId]) a jejich shodu držela
  /// jen náhoda ve jménech. Rozejít se mohla tiše a v nejhorším směru: zdroj
  /// bez rodiny nepřispívá do „živých rodin", takže by se ztlumení připomínky
  /// výměny přestalo/začalo uplatňovat, aniž by se čehokoli všimlo.
  ///
  /// ⚠️ PŘIDÁVÁŠ CGM ZDROJ? Patří na DVĚ místa — obě hlídá test
  /// `test/core/services/cgm_source_liveness_test.dart`:
  ///   1. `CgmSourceRegistry.catalog` (banner „žádný živý zdroj" + priorita),
  ///   2. sem (+ životnost do [defaultDurationDays] a název do [modelLabels]).
  /// Zdroj, který se nejmenuje podle rodiny (Nightscout, Medtronic), si sem
  /// dopíše vlastní předponu — na shodu jmen se nespoléhá.
  ///
  /// ⚠️ Dvojník serverového `services/sensor_lifetime.family_of` — když měníš
  /// tady, měň i tam.
  static const Map<String, List<String>> familyPrefixes =
      <String, List<String>>{
    'libre': <String>['libre'],
    'dexcom': <String>['dexcom'],
    // 🔌 Vlna Syai (S1, 27. 10. 2026): ID zdroje `syai`, model `syai_tag`.
    'syai': <String>['syai'],
  };

  /// Všechny známé rodiny senzorů (pořadí = pořadí v [familyPrefixes]).
  static List<String> get knownFamilies =>
      familyPrefixes.keys.toList(growable: false);

  /// Společné jádro [familyOf] i [familyOfSourceId] — jedno pravidlo, jedna
  /// normalizace (trim + lowercase), jedna výjimka (`'none'` = „žádný senzor").
  static String? _familyForKey(String? raw) {
    final key = raw?.trim().toLowerCase();
    if (key == null || key.isEmpty || key == 'none') return null;
    for (final entry in familyPrefixes.entries) {
      for (final prefix in entry.value) {
        if (key.startsWith(prefix)) return entry.key;
      }
    }
    return null;
  }

  /// ZDROJ senzoru podle MODELU: 'libre' | 'dexcom' | null (neurčeno/neznámý).
  ///
  /// Souběžné senzory se rozlišují právě takhle — je to totéž dělení jako
  /// u zdrojů glykémie (`libre_api` vs `dexcom_share`), takže „vyměnil jsem
  /// Libre" umí ukončit jen Libre a Dexcomu se ani nedotkne.
  static String? familyOf(String? sensorType) => _familyForKey(sensorType);

  /// Rodina pro ID zdroje z `CgmSourceRegistry.catalog` (`'libre_linkup'`,
  /// `'dexcom_share'`) — most mezi ZAZNAMENANOU session a REÁLNĚ DORAZIVŠÍMI
  /// daty.
  ///
  /// Zůstává to samostatná funkce (jiný vstup, jiný význam), ale pravidlo
  /// sdílí s [familyOf] — viz [familyPrefixes].
  static String? familyOfSourceId(String? sourceId) => _familyForKey(sourceId);

  /// Jak dlouho po poslední hodnotě se zdroj ještě počítá za ŽIVÝ.
  ///
  /// ⚠️ ZÁMĚRNĚ DELŠÍ než 15min práh „stará data" (`kCgmSourceFreshness` a spol.).
  /// Tady se neptáme „je hodnota použitelná?", ale „používá tenhle senzor vůbec
  /// pořád?" — a to je otázka na dny, ne na minuty. S 15 minutami by běžný
  /// výpadek (telefon mimo dosah, restart, letadlo) prohlásil senzor za mrtvý a
  /// připomínka výměny by problikávala sem a tam. Přesně ten šum, kvůli kterému
  /// se tohle pravidlo zavádělo.
  ///
  /// ⛔ NEPOUŽÍVAT na čerstvost zobrazované glykémie ani na alarmy — pro ně
  /// platí 15 minut a jde to úplně jinudy (`cgm_source_priority.dart`).
  static const Duration liveDataMaxAge = Duration(hours: 3);

  /// Je připomínka „možná jste zapomněl(a) zaznamenat výměnu" u [session]
  /// BEZPŘEDMĚTNÁ, protože uživateli měří jiný senzor?
  ///
  /// ## Proč to vzniklo (provoz 8/2026)
  /// Majitel má zaznamenaný Libre i Dexcom. Libre přestal používat, jeho session
  /// přetekla — a dashboard ho vyzýval, ať zaznamená výměnu senzoru, který
  /// nemá. Hláška odváděla pozornost od Dexcomu, který mu doopravdy běží.
  ///
  /// ## Pravidlo
  /// Připomínka na zapomenutou výměnu dává smysl **jen tehdy, když uživatel
  /// nemá jiný živý senzor**. Když jeden dojede a druhý měří, je to normální
  /// stav, ne opomenutí.
  ///
  /// ## ⚖️ SYMETRIE — pravidlo NEZNÁ „Libre" ani „Dexcom"
  /// Konkrétní podnět byl „dojel Libre, měří Dexcom", ale ve výpočtu není ani
  /// jedno jméno: porovnává se rodina session ([familyOf]) proti množině
  /// [liveFamilies]. Funguje to tedy **oběma směry i pro N rodin** —
  /// dojel Dexcom a měří Libre, dojely dva a měří třetí, atd. Nový CGM zdroj
  /// spadne do stejné logiky, jakmile je v [familyPrefixes] (a v
  /// `CgmSourceRegistry.catalog`); dokud tam není, jeho data se za „živá"
  /// nepočítají — což je fail-safe směr: připomínka spíš zůstane, než aby
  /// zmizela.
  ///
  /// ## „Aktivní senzor" = POZITIVNÍ DETEKCE
  /// [liveFamilies] jsou rodiny, ze kterých REÁLNĚ DORAZILA nedávná hodnota
  /// (viz [liveDataMaxAge]) — ne „má nastavenou životnost a neuplynula".
  /// Zaznamenaná session je ručně udržovaný údaj: může existovat pro senzor,
  /// který dávno nikdo nenosí. Kdyby stačila evidence, ztlumili bychom
  /// připomínku na základě téhož papíru, o kterém se ptáme, jestli platí.
  /// (`docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`.)
  ///
  /// ## Kdy připomínka NAOPAK zůstane
  ///   * **Nic neměří** → uživatel nemá živý zdroj. Ztlumit připomínku právě
  ///     tady by bylo přesně naopak, než je správně; navíc na to má appka
  ///     samostatné ČERVENÉ varování (`CgmSourceRegistry` → banner + notifikace),
  ///     kterého se tenhle výpočet nedotýká.
  ///   * **Měří senzor TÉŽE rodiny** → Libre session přetekla, ale Libre data
  ///     pořád chodí = fyzicky se vyměnilo a jen se to nezaznamenalo. To je
  ///     učebnicový případ, na který ta věta je.
  ///
  /// Session s NEURČENÝM typem (`sensorType == null`, starší záznamy) rodinu
  /// nemá → vlastní rodinu potvrdit nejde a rozhoduje pravidlo „někdo jiný
  /// měří". Je to směr k méně šumu a nic bezpečnostního tím nemlčí.
  static bool isSupersededByLiveSensor(
    SensorSession session, {
    required Set<String> liveFamilies,
    DateTime? now,
  }) {
    if (!evaluate(session, now: now).isOverdue) return false;
    if (liveFamilies.isEmpty) return false; // nikdo neměří → připomínka platí
    final own = familyOf(session.sensorType);
    // Měří TENHLE senzor? Pak je „zapomněl jste zaznamenat výměnu" trefné.
    if (own != null && liveFamilies.contains(own)) return false;
    return true;
  }

  /// Životnost pro senzor, u kterého model NEZNÁME.
  ///
  /// ⚠️ ZNÁMÁ ZAUJATOST: 14 dní je Libre číslo. Pro nezaznamenaný Dexcom (10 d)
  /// tím appka slíbí o 4 dny víc, než senzor vydrží. Nesnižujeme to na 10
  /// schválně — opačný směr by Libre uživateli hlásil „po životnosti" o 4–5 dní
  /// dřív, tedy falešnou výzvu k zaznamenání výměny přesně toho druhu, kterou
  /// řeší [isSupersededByLiveSensor]. Skutečné řešení není lepší konstanta, ale
  /// aby model senzoru byl ZNÁMÝ: prefill v dialogu i ve wizardu ho dnes
  /// dotahuje z běžící session, z vyměňovaného senzoru i z nastavení, takže se
  /// na tenhle fallback padá jen tehdy, když o senzoru nevíme vůbec nic.
  static const int fallbackDurationDays = 14;
  static const int minDurationDays = 1;
  static const int maxDurationDays = 30;

  /// Od kolika zbývajících dní karta zoranžoví („blíží se konec").
  static const int warnDays = 2;

  /// Prahy notifikací s předstihem (dny PŘED koncem životnosti).
  static const List<int> notifyDaysBefore = <int>[2, 1];

  /// Pod kolik zbývajících dní ukazujeme odpočet i v HODINÁCH.
  ///
  /// ⚠️ TADY VZNIKAL ROZDÍL „o den". Odpočet počítá celé 24h bloky a
  /// zaokrouhluje DOLŮ, kdežto člověk si zbytek přepočítává podle KALENDÁŘE
  /// („dnes 14., končí 16. → dva dny"). Při zbývajících 1 d 22 h appka řekla
  /// „zbývá poslední den" a uživateli vycházely dva — obojí je „správně",
  /// jen se počítá jiná věc. V posledních dnech, kdy se podle toho reálně
  /// rozhoduje (vzít náhradní senzor? objednat?), proto říkáme dny I hodiny.
  static const int detailHoursBelowDays = 3;

  /// Grace period Dexcom ONE+/G7 po konci 10denní session (hodiny).
  ///
  /// ⚠️ ZÁMĚRNĚ SE NEPŘIČÍTÁ K ODPOČTU. Dexcom po vypršení session ještě
  /// zhruba půl dne měří, ale je to nouzová rezerva, ne čas, na který se dá
  /// plánovat výměna nebo objednávka. Kdybychom ji do odpočtu započítali,
  /// appka by slíbila o půl dne víc, než na kolik je spoleh — a to je právě ten
  /// směr chyby, po kterém člověk zůstane bez senzoru. Konstanta tu je proto,
  /// aby bylo dohledatelné, PROČ senzor po `overdue` ještě chvíli měří
  /// (jinak to vypadá jako chyba výpočtu).
  static const int dexcomGraceHours = 12;

  /// Výchozí délka pro [sensorType]; neznámý/null → [fallbackDurationDays].
  static int defaultDurationFor(String? sensorType) {
    if (sensorType == null || sensorType.trim().isEmpty) {
      return fallbackDurationDays;
    }
    return defaultDurationDays[sensorType.trim().toLowerCase()] ??
        fallbackDurationDays;
  }

  /// Uživatelský vstup → bezpečné číslo v <min, max>. Nikdy nevrátí 0
  /// (0 = „senzor skončil v okamžiku nasazení").
  static int clampDuration(int? days) {
    if (days == null) return fallbackDurationDays;
    if (days < minDurationDays) return minDurationDays;
    if (days > maxDurationDays) return maxDurationDays;
    return days;
  }

  /// Mapování `sensor_type` z wizardu ('libre2'|'dexcom'|'none') na
  /// předvybraný MODEL senzoru v dialogu výměny.
  ///
  /// ⚠️ Bere i KONKRÉTNÍ model (`dexcom_g7`, `libre2plus`, …). Wizard dnes
  /// ukládá jen volbu zdroje, ale stejná hodnota k nám chodí i z poslední
  /// session a ze serveru — a když jsme ji dřív neuměli přečíst, spadlo se na
  /// fallback 14 dní, tedy na LIBRE životnost pro DEXCOM uživatele.
  /// Neznámý/`none`/prázdný → null (volající nechá fallback).
  static String? presetForWizardSensorType(String? wizardType) {
    final key = wizardType?.trim().toLowerCase();
    if (key == null || key.isEmpty || key == 'none') return null;
    switch (key) {
      case 'libre':
      case 'libre2':
        return 'libre2plus';
      case 'dexcom':
        return 'dexcom_one_plus';
      case 'syai':
        return 'syai_tag';
    }
    // Konkrétní model pustíme dál jen tehdy, když ho katalog zná — jinak
    // bychom uložili typ, pro který neumíme spočítat životnost.
    return defaultDurationDays.containsKey(key) ? key : null;
  }

  /// Vyhodnoť stav senzoru. Zaokrouhlování je ZÁMĚRNĚ konzervativní:
  /// zbývající dny dolů (radši řekni „1 den" než „2"), překročení nahoru.
  ///
  /// ⚠️ ČAS SE POČÍTÁ ABSOLUTNĚ (N × 24 h), ne po kalendářních dnech.
  /// Senzor doopravdy umírá po odběhnutém počtu hodin, ne o půlnoci — takže
  /// `startedAt.add(Duration(days: n))` je fyzikálně správně. Důsledek na
  /// přechodu letního času: senzor nasazený 20. 10. v 00:30 SELČ skončí
  /// 29. 10. ve 23:30 SEČ, tedy o kalendářní den dřív, než vyjde „20 + 10".
  /// Nepřepisujeme to na kalendářní počítání schválně — to by na podzim
  /// slíbilo hodinu navíc, kterou senzor nemá. Proto se konec VŽDY ukazuje
  /// i s hodinou ([endsText]).
  static SensorLifetime evaluate(SensorSession session, {DateTime? now}) {
    final reference = now ?? DateTime.now();
    final days = clampDuration(session.durationDays);
    final endsAt = session.startedAt.add(Duration(days: days));
    final remaining = endsAt.difference(reference);
    if (remaining.inMicroseconds <= 0) {
      final overMicros = -remaining.inMicroseconds;
      const dayMicros = Duration.microsecondsPerDay;
      final overdueDays = (overMicros + dayMicros - 1) ~/ dayMicros; // ceil
      return SensorLifetime(
        endsAt: endsAt,
        remaining: remaining,
        remainingDays: 0,
        overdueDays: overdueDays,
        state: SensorState.overdue,
      );
    }
    return SensorLifetime(
      endsAt: endsAt,
      remaining: remaining,
      remainingDays: remaining.inDays, // floor
      overdueDays: 0,
      state: remaining.inMicroseconds <= warnDays * Duration.microsecondsPerDay
          ? SensorState.ending
          : SensorState.ok,
    );
  }

  // ─────────────────────────────────────────── texty odpočtu (JEDNO místo)
  // Formulace bydlí u výpočtu schválně: dřív žila v UI (`sensor_session_card`)
  // a druhá, nezávislá varianta v detailu Libre — dvě obrazovky pak o témž
  // senzoru tvrdily jiné číslo. Karta na dashboardu, karta v hubu i detail
  // senzoru teď volají tyhle dvě funkce a nic si nedopočítávají.

  /// Text odpočtu („kolik zbývá"). VŠECHNY karty používají tenhle.
  ///
  /// Nikdy neukáže záporný odpočet — přetečení přizná nejistotu
  /// (`docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`).
  ///
  /// [supersededByLiveSensor] = uživateli měří JINÝ senzor (viz
  /// [isSupersededByLiveSensor]). Pak se u přeteklé session vypíše jen KONSTATOVÁNÍ
  /// stavu — vyzývat k zaznamenání výměny senzoru, který člověk přestal používat,
  /// je výzva k akci, která nedává smysl. Na dashboardu se takový řádek rovnou
  /// neukazuje; tenhle text je pro obrazovku Senzory, kde s ním jde něco udělat.
  ///
  /// [l10n] = texty z ARB (`sensorSession…`). Volá se jen z UI s contextem
  /// (`sensorStatusText` v `sensor_session_card.dart`); notifikace ho nepoužívá.
  static String statusText(
    AppLocalizations l10n,
    SensorLifetime life, {
    bool supersededByLiveSensor = false,
  }) {
    if (life.isOverdue) {
      return supersededByLiveSensor
          ? l10n.sensorSessionOverdueSuperseded
          : l10n.sensorSessionOverdueForgot;
    }
    final totalHours = life.remaining.inHours; // celé hodiny, dolů
    if (totalHours < 1) return l10n.sensorSessionEndsWithinHour;
    if (totalHours < 24) return l10n.sensorSessionHoursLeft(totalHours);

    final days = life.remainingDays; // floor
    final hours = totalHours - days * 24; // 0..23

    // V posledních dnech dopočet v hodinách — viz [detailHoursBelowDays].
    if (days < detailHoursBelowDays) {
      if (hours == 0) return l10n.sensorSessionExactDaysLeft(days);
      return l10n.sensorSessionDaysHoursLeft(days, hours);
    }
    // Česká shoda (plural v ARB): 2–4 „zbývají … dny", 5+ „zbývá … dní".
    return l10n.sensorSessionDaysLeft(days);
  }

  /// Text s PŘESNÝM koncem životnosti („končí 16. 8. v 21:30").
  ///
  /// ⚠️ VŽDY VČETNĚ HODINY. Dokud karta ukazovala jen datum („končí 16. 8."),
  /// svádělo to k počítání po kalendářních dnech — a proti odpočtu v celých
  /// 24h blocích to vycházelo o den jinak. Datum + hodina obě čísla smíří:
  /// „zbývá 1 den a 22 h, končí 16. 8. v 21:30" už si neodporuje.
  ///
  /// [l10n] = texty z ARB (`sensorSessionEndedAt` / `sensorSessionEndsAt`).
  static String endsText(
    SensorLifetime life, {
    required AppLocalizations l10n,
  }) {
    final e = life.endsAt.toLocal();
    final hh = e.hour.toString().padLeft(2, '0');
    final mm = e.minute.toString().padLeft(2, '0');
    final time = '$hh:$mm';
    return life.isOverdue
        ? l10n.sensorSessionEndedAt(e.day, e.month, time)
        : l10n.sensorSessionEndsAt(e.day, e.month, time);
  }

  // ═════════════════════════════════════════════════════ (de)serializace
  @visibleForTesting
  static List<SensorSession> decodeList(String? raw) {
    if (raw == null || raw.isEmpty) return const <SensorSession>[];
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! List) return const <SensorSession>[];
      final out = <SensorSession>[];
      for (final e in decoded) {
        if (e is! Map) continue;
        final s = SensorSession.fromJson(Map<String, dynamic>.from(e));
        if (s != null) out.add(s);
      }
      out.sort((a, b) => b.startedAt.compareTo(a.startedAt));
      return out;
    } catch (e) {
      // Poškozený JSON nesmí shodit appku — chováme se jako „nic uloženo".
      debugPrint('[SensorSession] decode error: $e');
      return const <SensorSession>[];
    }
  }

  /// SensorSession → serverový snake_case tvar. Časy v **UTC** (naivní lokální
  /// ISO by se po přenosu rozjelo o offset).
  @visibleForTesting
  static Map<String, dynamic> toWire(SensorSession s) => <String, dynamic>{
        'client_session_id': s.id,
        'started_at': s.startedAt.toUtc().toIso8601String(),
        'expected_duration_days': clampDuration(s.durationDays),
        'sensor_type': s.sensorType,
        'source': s.source,
        'sensor_serial': s.sensorSerial,
        'ended_at': s.endedAt?.toUtc().toIso8601String(),
        'supply_deducted': s.supplyDeducted,
      };

  /// Serverový tvar → SensorSession. null = nepoužitelný řádek.
  @visibleForTesting
  static SensorSession? fromWire(Map<String, dynamic> j) {
    final id = (j['client_session_id'] as String?)?.trim() ?? '';
    if (id.isEmpty) return null;
    final startedRaw = j['started_at'];
    final started =
        startedRaw is String ? DateTime.tryParse(startedRaw)?.toLocal() : null;
    if (started == null) return null;
    DateTime? parseTs(Object? v) {
      if (v is! String || v.isEmpty) return null;
      return DateTime.tryParse(v)?.toLocal();
    }

    return SensorSession(
      id: id,
      startedAt: started,
      durationDays:
          clampDuration((j['expected_duration_days'] as num?)?.toInt()),
      sensorType: j['sensor_type'] as String?,
      source: (j['source'] as String?) == 'auto_llu' ? 'auto_llu' : 'manual',
      sensorSerial: j['sensor_serial'] as String?,
      endedAt: parseTs(j['ended_at']),
      supplyDeducted: (j['supply_deducted'] as bool?) ?? false,
    );
  }
}

/// Stav senzoru pro kartu na dashboardu.
enum SensorState {
  /// Běží normálně.
  ok,

  /// Blíží se konec (≤ [SensorSessionService.warnDays] dní).
  ending,

  /// PŘETEKLO — běží déle, než měl. Karta NEZMIZÍ, jen zežloutne.
  overdue,
}

/// Výsledek výpočtu životnosti.
@immutable
class SensorLifetime {
  const SensorLifetime({
    required this.endsAt,
    required this.remaining,
    required this.remainingDays,
    required this.overdueDays,
    required this.state,
  });

  final DateTime endsAt;

  /// Zbývající čas; ZÁPORNÝ = přeteklo.
  final Duration remaining;

  /// Zbývající celé dny (dolů). Přetečení → 0.
  final int remainingDays;

  /// O kolik dní senzor přetekl (nahoru). Dokud běží → 0.
  final int overdueDays;

  final SensorState state;

  bool get isOverdue => state == SensorState.overdue;

  /// Podíl ZBÝVAJÍCÍ životnosti 0..1 — **tohle patří do progress ukazatele.**
  ///
  /// 2026-08-26: ukazatel senzoru se dřív PLNIL, jak senzor stárnul, takže
  /// „plno" znamenalo „konec". Ukazatel náplně pera přitom ubývá, jak inzulínu
  /// ubývá — a to je ta správná intuice: **plno = mám hodně, prázdno = došlo.**
  /// Dvě nádrže vedle sebe na jednom dashboardu nesmí číst opačně; uživatel
  /// nemá při pohledu na baňku přemýšlet, která je která.
  ///
  /// [progress] (uplynulá část) zůstává — je to legitimní veličina a počítá
  /// s ní test. Do UI ale patří tenhle.
  double remainingFraction(int durationDays) =>
      1.0 - progress(durationDays);

  /// Podíl UPLYNULÉ životnosti 0..1.
  ///
  /// ⚠️ Do progress ukazatele NE — viz [remainingFraction].
  double progress(int durationDays) {
    final total = Duration(days: SensorSessionService.clampDuration(durationDays))
        .inMicroseconds;
    if (total <= 0) return 1;
    final used = total - remaining.inMicroseconds;
    final ratio = used / total;
    if (ratio.isNaN) return 1;
    return ratio.clamp(0.0, 1.0);
  }
}

/// Jedna session senzoru (nasazení → výměna).
@immutable
class SensorSession {
  const SensorSession({
    required this.id,
    required this.startedAt,
    required this.durationDays,
    this.sensorType,
    this.source = 'manual',
    this.sensorSerial,
    this.endedAt,
    this.supplyDeducted = false,
  });

  /// UUID generované mobilem = identita řádku i na serveru (`client_session_id`).
  final String id;

  /// Kdy byl senzor nasazen (lokální čas). Smí být i v minulosti.
  final DateTime startedAt;

  /// Nastavená životnost ve dnech.
  final int durationDays;

  /// 'libre2plus' | 'libre3' | 'dexcom_one_plus' | … (null = neuvedeno).
  final String? sensorType;

  /// 'manual' = uživatel klikl „Vyměněn teď";
  /// 'auto_llu' = návrh z LibreLinkUp, který uživatel POTVRDIL.
  final String source;

  /// Sériové číslo z LLU (dedup automatické detekce).
  final String? sensorSerial;

  /// Konec session (nasazen další senzor). null = běží.
  final DateTime? endedAt;

  /// Odečetl uživatel u téhle výměny 1 senzor ze zásob? (aby se neptalo 2×)
  final bool supplyDeducted;

  bool get isActive => endedAt == null;

  SensorSession copyWith({
    DateTime? startedAt,
    int? durationDays,
    String? sensorType,
    String? source,
    String? sensorSerial,
    DateTime? endedAt,
    bool? supplyDeducted,
  }) =>
      SensorSession(
        id: id,
        startedAt: startedAt ?? this.startedAt,
        durationDays: durationDays ?? this.durationDays,
        sensorType: sensorType ?? this.sensorType,
        source: source ?? this.source,
        sensorSerial: sensorSerial ?? this.sensorSerial,
        endedAt: endedAt ?? this.endedAt,
        supplyDeducted: supplyDeducted ?? this.supplyDeducted,
      );

  // 🟡 RUN5-NAL N21 (31. 10. 2026): časy se ukládají jako OKAMŽIK (UTC
  // s „Z") a čtou zpět do místního času. Dřív místní čas BEZ posunu ⇒ po
  // změně pásma telefonu (cesta) se čas „zamrazil" jako hodiny na zdi
  // a konec životnosti senzoru se posunul o rozdíl pásem. Starší uložené
  // hodnoty (bez posunu) se čtou stejně jako dřív (místní čas).
  Map<String, dynamic> toJson() => <String, dynamic>{
        'id': id,
        'startedAt': startedAt.toUtc().toIso8601String(),
        'durationDays': durationDays,
        'sensorType': sensorType,
        'source': source,
        'sensorSerial': sensorSerial,
        'endedAt': endedAt?.toUtc().toIso8601String(),
        'supplyDeducted': supplyDeducted,
      };

  static SensorSession? fromJson(Map<String, dynamic> j) {
    final id = (j['id'] as String?)?.trim() ?? '';
    final startedRaw = j['startedAt'];
    final started =
        startedRaw is String ? DateTime.tryParse(startedRaw)?.toLocal() : null;
    if (id.isEmpty || started == null) return null;
    DateTime? parseTs(Object? v) {
      if (v is! String || v.isEmpty) return null;
      return DateTime.tryParse(v)?.toLocal();
    }

    return SensorSession(
      id: id,
      startedAt: started,
      durationDays: SensorSessionService.clampDuration(
        (j['durationDays'] as num?)?.toInt(),
      ),
      sensorType: j['sensorType'] as String?,
      source: (j['source'] as String?) == 'auto_llu' ? 'auto_llu' : 'manual',
      sensorSerial: j['sensorSerial'] as String?,
      endedAt: parseTs(j['endedAt']),
      supplyDeducted: (j['supplyDeducted'] as bool?) ?? false,
    );
  }
}

/// Návrh automatické detekce z LibreLinkUp.
@immutable
class DetectedSensor {
  const DetectedSensor({
    required this.activatedAt,
    this.sensorSerial,
    this.alreadyTracked = false,
    this.suggestedDurationDays = SensorSessionService.fallbackDurationDays,
  });

  final DateTime activatedAt;
  final String? sensorSerial;

  /// True = tuhle aktivaci už máme zaznamenanou → neptat se znovu.
  final bool alreadyTracked;
  final int suggestedDurationDays;
}
