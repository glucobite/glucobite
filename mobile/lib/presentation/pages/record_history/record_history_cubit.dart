import 'dart:async';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart' show Value;
import 'package:flutter/foundation.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:uuid/uuid.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/nutrition/nutrition_values.dart'; // T2-C
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/blood_pressure_dao.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/hba1c_dao.dart';
import 'package:mobile/data/local/dao/weight_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/meal_dao.dart';
import 'package:mobile/data/local/dao/meal_event_dao.dart';
import 'package:mobile/data/local/dao/rescue_event_dao.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';

/// M257: Record types for the combined feed.
///
/// ⭐ U3-1 (8. 10. 2026): [manualGlucose] = ručně zapsaná glykémie
/// (glukometr). Jen ZOBRAZENÍ — úprava / smazání zatím ⛔ (server na to
/// nemá endpoint); Deník po ťuknutí řekne proč (DK11).
enum RecordType {
  insulin,
  meal,
  rescue,
  bloodPressure,
  hba1c,
  weight,
  manualGlucose,
}

/// M257: A single feed item (union of insulin, meal, rescue).
class RecordItem {
  final DateTime timestamp;
  final RecordType type;
  final InsulinDoseRow? insulinDose;
  final MealEventRow? mealEvent;
  final RescueEventRow? rescueEvent; // M257b
  final BloodPressureRow? bloodPressure; // M295
  final Hba1cRow? hba1c; // PHASE 2
  final WeightRow? weight; // PHASE 2
  final GlucoseReadingRow? manualGlucose; // U3-1

  const RecordItem({
    required this.timestamp,
    required this.type,
    this.insulinDose,
    this.mealEvent,
    this.rescueEvent,
    this.bloodPressure,
    this.hba1c,
    this.weight,
    this.manualGlucose,
  });
}

/// M257: State for RecordHistoryPage.
class RecordHistoryState {
  final List<RecordItem> items;
  final bool isLoading;
  final String? error;
  // Filters
  final bool showInsulin;
  final bool showMeals;
  final bool showRescue;
  final bool showBloodPressure; // M295
  final bool showHba1c; // PHASE 2
  final bool showWeight; // PHASE 2
  final bool showManualGlucose; // U3-1
  // 5.3: atributový filtr — zobrazit jen záznamy s poznámkou. Poznámka
  // není samostatný typ záznamu, je to nullable pole na všech typech
  // (meal/insulin/rescue/TK), proto chip funguje napříč typy.
  final bool noteOnly;
  final DateTime dateFrom;
  final DateTime dateTo;
  final int presetDays;
  // H2: při aktivním hledání načítáme CELOU lokální historii (ignorujeme
  // preset), aby vyhledávání pokrylo i starší jídla, ne jen ~poslední měsíc.
  final bool isSearching;

  const RecordHistoryState({
    this.items = const [],
    this.isLoading = true,
    this.error,
    this.showInsulin = true,
    this.showMeals = true,
    this.showRescue = true,
    this.showBloodPressure = true,
    this.showHba1c = true,
    this.showWeight = true,
    this.showManualGlucose = true,
    this.noteOnly = false,
    required this.dateFrom,
    required this.dateTo,
    this.presetDays = 7,
    this.isSearching = false,
  });

  RecordHistoryState copyWith({
    List<RecordItem>? items,
    bool? isLoading,
    String? error,
    bool? showInsulin,
    bool? showMeals,
    bool? showRescue,
    bool? showBloodPressure,
    bool? showHba1c,
    bool? showWeight,
    bool? showManualGlucose,
    bool? noteOnly,
    DateTime? dateFrom,
    DateTime? dateTo,
    int? presetDays,
    bool? isSearching,
  }) {
    return RecordHistoryState(
      items: items ?? this.items,
      isLoading: isLoading ?? this.isLoading,
      error: error,
      showInsulin: showInsulin ?? this.showInsulin,
      showMeals: showMeals ?? this.showMeals,
      showRescue: showRescue ?? this.showRescue,
      showBloodPressure: showBloodPressure ?? this.showBloodPressure,
      showHba1c: showHba1c ?? this.showHba1c,
      showWeight: showWeight ?? this.showWeight,
      showManualGlucose: showManualGlucose ?? this.showManualGlucose,
      noteOnly: noteOnly ?? this.noteOnly,
      dateFrom: dateFrom ?? this.dateFrom,
      dateTo: dateTo ?? this.dateTo,
      presetDays: presetDays ?? this.presetDays,
      isSearching: isSearching ?? this.isSearching,
    );
  }
}

/// ⭐ M36 (V4-B): začátek dne (00:00) dne [d].
DateTime zacatekDne(DateTime d) => DateTime(d.year, d.month, d.day);

/// ⭐ M36 (V4-B): úplný konec dne [d] (23:59:59.999). Dotazy v DAO mají
/// horní mez `<=`, takže konec dne = celý den včetně.
DateTime konecDne(DateTime d) =>
    DateTime(d.year, d.month, d.day, 23, 59, 59, 999);

/// ⭐ M36 (V4-B): rozsah čipu (1 = „Dnes", jinak „N dní") k okamžiku [now].
///
/// * „Dnes" = od **dnešní půlnoci** (dřív posledních 24 h ⇒ ukazoval i
///   včerejší večer, i když se jmenuje „Dnes"),
/// * „N dní" = posledních N×24 h jako dřív,
/// * konec vždy **na konci dnešního dne** — záznam uložený za pár minut po
///   otevření historie (nebo s časem o chvilku v budoucnu) z výpisu
///   nevypadne.
({DateTime od, DateTime doKdy}) rozsahPresetu(int days, DateTime now) => (
      od: days == 1 ? zacatekDne(now) : now.subtract(Duration(days: days)),
      doKdy: konecDne(now),
    );

/// ⭐ M36 (V4-B): vlastní rozsah z kalendáře. `showDateRangePicker` vrací
/// konec jako PŮLNOC posledního dne ⇒ výběr „20.–21. 9." dřív skončil
/// 21. 9. v 00:00 a celý 21. 9. chyběl. Teď od začátku prvního do konce
/// posledního dne (a obrácené pořadí se prohodí).
({DateTime od, DateTime doKdy}) rozsahVlastni(DateTime from, DateTime to) {
  var a = zacatekDne(from);
  var b = zacatekDne(to);
  if (a.isAfter(b)) {
    final x = a;
    a = b;
    b = x;
  }
  return (od: a, doKdy: konecDne(b));
}

/// M257/M257b: Cubit for RecordHistoryPage — manages filters, data loading,
/// and rescue event editing (offline-first via Drift).
class RecordHistoryCubit extends Cubit<RecordHistoryState> {
  final InsulinDoseDao _insulinDao;
  final MealEventDao _mealEventDao;

  /// ⭐ NEW-MOB-05: katalog jídel pro převod serverového `meal_id` na lokální
  /// (import z hledání). `null` ⇒ jídlo se uloží se zápornou značkou.
  final MealDao? _mealDao;
  final RescueEventDao _rescueDao;
  final BloodPressureDao _bpDao; // M295
  final Hba1cDao _hba1cDao; // PHASE 2
  final WeightDao _weightDao; // PHASE 2

  /// ⭐ U3-1: ruční glykémie. `null` (jen starší testy bez DAO) ⇒ typ se
  /// nenačte; aplikace ho dodává vždy (`RecordHistoryPage`).
  final GlucoseReadingDao? _glucoseDao;
  final SyncService _syncService;
  final ApiClient _apiClient; // H2: server-side meal search

  static const _uuid = Uuid();

  /// H2: debounce server search so each keystroke doesn't fire a request.
  Timer? _serverSearchDebounce;

  /// 🔒 M35 (V4-B): běžící serverové hledání — zruší se při zavření
  /// obrazovky a při změně účtu (generace `AccountScope`, V1-C).
  CancelToken? _hledaniToken;

  /// M35: posluchač změny generace účtu (zruší běžící hledání hned).
  /// (Metoda, ne proměnná s closure — lint
  /// `prefer_function_declarations_over_variables`; tear-off téže metody
  /// na téže instanci je `==`, takže `removeListener` ji najde.)
  void _priZmeneUctu() => _hledaniToken?.cancel();

  /// ⭐ M36 (V4-B): vlastní rozsah uživatele, který zapnutí hledání
  /// přepíše na „celou historii" — po vypnutí hledání se vrátí.
  ({DateTime od, DateTime doKdy})? _rozsahPredHledanim;

  RecordHistoryCubit({
    required InsulinDoseDao insulinDao,
    required MealEventDao mealEventDao,
    required RescueEventDao rescueDao,
    required BloodPressureDao bpDao,
    required Hba1cDao hba1cDao,
    required WeightDao weightDao,
    required SyncService syncService,
    required ApiClient apiClient,
    MealDao? mealDao,
    GlucoseReadingDao? glucoseDao,
  })  : _insulinDao = insulinDao,
        _glucoseDao = glucoseDao,
        _mealDao = mealDao,
        _mealEventDao = mealEventDao,
        _rescueDao = rescueDao,
        _bpDao = bpDao,
        _hba1cDao = hba1cDao,
        _weightDao = weightDao,
        _syncService = syncService,
        _apiClient = apiClient,
        super(RecordHistoryState(
          dateFrom: rozsahPresetu(7, DateTime.now()).od,
          dateTo: rozsahPresetu(7, DateTime.now()).doKdy,
        ),) {
    AccountScope.generationListenable.addListener(_priZmeneUctu);
    loadData();
  }

  @override
  Future<void> close() {
    _serverSearchDebounce?.cancel();
    // 🔒 M35: rozběhnutý požadavek po zavření ⛔ nic nezapíše.
    _hledaniToken?.cancel();
    AccountScope.generationListenable.removeListener(_priZmeneUctu);
    return super.close();
  }

  /// Toggle filter for a record type.
  void toggleFilter(RecordType type) {
    switch (type) {
      case RecordType.insulin:
        emit(state.copyWith(showInsulin: !state.showInsulin));
      case RecordType.meal:
        emit(state.copyWith(showMeals: !state.showMeals));
      case RecordType.rescue:
        emit(state.copyWith(showRescue: !state.showRescue));
      case RecordType.bloodPressure:
        emit(state.copyWith(showBloodPressure: !state.showBloodPressure));
      case RecordType.hba1c:
        emit(state.copyWith(showHba1c: !state.showHba1c));
      case RecordType.weight:
        emit(state.copyWith(showWeight: !state.showWeight));
      case RecordType.manualGlucose:
        emit(state.copyWith(showManualGlucose: !state.showManualGlucose));
    }
    loadData();
  }

  /// 5.3: přepnout atributový filtr „jen záznamy s poznámkou".
  void toggleNoteOnly() {
    emit(state.copyWith(noteOnly: !state.noteOnly));
    loadData();
  }

  /// 5.3: má záznam neprázdnou poznámku? Pole `note` (nullable) mají
  /// všechny čtyři typy záznamů, proto filtr funguje napříč typy.
  static bool _hasNote(RecordItem item) {
    final note = switch (item.type) {
      RecordType.insulin => item.insulinDose?.note,
      RecordType.meal => item.mealEvent?.note,
      RecordType.rescue => item.rescueEvent?.note,
      RecordType.bloodPressure => item.bloodPressure?.note,
      RecordType.hba1c => item.hba1c?.note,
      RecordType.weight => item.weight?.note,
      // U3-1: ruční glykémie poznámku nemá (tabulka ji nemá) ⇒ při
      // filtru „jen s poznámkou" se nezobrazí.
      RecordType.manualGlucose => null,
    };
    return note != null && note.trim().isNotEmpty;
  }

  /// Set date range preset.
  void setPreset(int days) {
    final r = rozsahPresetu(days, DateTime.now());
    emit(state.copyWith(
      dateFrom: r.od,
      dateTo: r.doKdy,
      presetDays: days,
    ),);
    loadData();
  }

  /// Set custom date range.
  ///
  /// ⭐ M36: celé dny — od začátku [from] do KONCE dne [to] (viz
  /// [rozsahVlastni]).
  void setCustomRange(DateTime from, DateTime to) {
    final r = rozsahVlastni(from, to);
    emit(state.copyWith(dateFrom: r.od, dateTo: r.doKdy, presetDays: 0));
    loadData();
  }

  /// H2: zapnout/vypnout režim hledání. Při zapnutí načteme CELOU lokální
  /// historii (od r. 2000 do teď), aby klientské hledání pokrylo i starší
  /// záznamy. Při vypnutí se vrátíme k aktuálnímu presetu (nebo vlastnímu
  /// rozsahu). Voláno z UI při přechodu prázdné↔neprázdné pole hledání.
  void setSearching(bool active) {
    if (active == state.isSearching) return;
    if (active) {
      // ⭐ M36: zapamatuj si vlastní rozsah — hledání ho přepíše.
      _rozsahPredHledanim = (od: state.dateFrom, doKdy: state.dateTo);
      emit(state.copyWith(
        isSearching: true,
        dateFrom: DateTime(2000),
        dateTo: konecDne(DateTime.now()),
      ),);
    } else {
      // Obnov rozsah dle aktuálního presetu; vlastní rozsah (presetDays==0)
      // se vrátí přesně na to, co si uživatel vybral.
      // ⭐ M36: dřív tu zůstal rozsah hledání (od r. 2000) — vlastní
      // rozsah se ztratil a kalendář pak otevřel rozsah mimo své meze.
      final predtim = _rozsahPredHledanim;
      _rozsahPredHledanim = null;
      if (state.presetDays > 0) {
        final r = rozsahPresetu(state.presetDays, DateTime.now());
        emit(state.copyWith(
          isSearching: false,
          dateFrom: r.od,
          dateTo: r.doKdy,
        ),);
      } else if (predtim != null) {
        emit(state.copyWith(
          isSearching: false,
          dateFrom: predtim.od,
          dateTo: predtim.doKdy,
        ),);
      } else {
        emit(state.copyWith(isSearching: false));
      }
    }
    loadData();
  }

  /// H2: SERVER-side meal search (debounced). Local search stays primary and
  /// instant (UI filters state.items on every keystroke); this fills in older
  /// meals that were never pulled into the local DB. Found events are upserted
  /// into Drift (dedup by serverId) so they merge seamlessly into the list and
  /// the existing client-side filter picks them up. Best-effort — failures are
  /// silent (offline / server down → local results still show).
  void searchServerDebounced(String query) {
    _serverSearchDebounce?.cancel();
    final q = query.trim();
    if (q.length < 2) return; // backend requires min 2 chars
    _serverSearchDebounce = Timer(
      const Duration(milliseconds: 400),
      () => _searchServer(q),
    );
  }

  /// 🔒 M35 (V4-B): nic se nezapíše, když se mezitím zavřela obrazovka
  /// nebo změnil účet (zachycená generace `AccountScope`, V1-C). Dřív
  /// odpověď hledání účtu A, která dorazila až po přepnutí, vložila jeho
  /// jídla do Deníku účtu B (`user_id ?? 1`, `synced`).
  @visibleForTesting
  Future<void> searchServerForTest(String q) => _searchServer(q);

  Future<void> _searchServer(String q) async {
    if (isClosed) return;
    final g = AccountScope.currentGeneration;
    _hledaniToken?.cancel();
    final token = CancelToken();
    _hledaniToken = token;
    try {
      final response = await _apiClient.dio.get<dynamic>(
        '${ApiConstants.mealEventsPath}search',
        queryParameters: {'q': q, 'limit': 100},
        cancelToken: token,
      );
      if (isClosed || !AccountScope.isCurrent(g)) return;
      if (response.statusCode != 200) return;
      final data = response.data;
      final List<dynamic> items = data is List
          ? data
          : (data is Map<String, dynamic>
              ? (data['results'] as List<dynamic>? ??
                  data['items'] as List<dynamic>? ??
                  const <dynamic>[])
              : const <dynamic>[]);
      if (items.isEmpty) return;

      var newRows = 0;
      for (final item in items) {
        // 🔒 M35: kontrola před KAŽDÝM zápisem (mezi nimi je await).
        if (isClosed || !AccountScope.isCurrent(g)) return;
        if (item is! Map<String, dynamic>) continue;
        if (await _upsertSearchResult(item, g)) newRows++;
      }
      // Only refresh the list if we actually added/changed something — avoids
      // a needless rebuild (and keeps scroll position) when all hits were
      // already local.
      if (newRows > 0 && !isClosed) await loadData();
    } on DioException catch (e) {
      debugPrint('[RecordHistory] server search failed: '
          '${e.type} ${e.response?.statusCode}');
    } catch (e) {
      debugPrint('[RecordHistory] server search error: $e');
    } finally {
      if (identical(_hledaniToken, token)) _hledaniToken = null;
    }
  }

  /// Upsert a single server meal event into Drift. Returns true if a row was
  /// inserted or updated (i.e. the visible list may need a refresh). Mirrors
  /// SyncService._upsertMealEventFromServer (server wins) but lives here so the
  /// search path doesn't depend on the sync engine's private helpers.
  Future<bool> _upsertSearchResult(
    Map<String, dynamic> serverData,
    int generace,
  ) async {
    final serverId = serverData['id'] as int?;
    if (serverId == null) return false;
    final isDeleted = serverData['is_deleted'] as bool? ?? false;

    // 🔒 M35: řádek CIZÍHO účtu (server `user_id` ≠ aktivní účet) se
    // ⛔ nevloží. Neznámé id (starší server / první běh) ⇒ jako dřív.
    final aktivni = _aktivniUcet();
    final vlastnik = serverData['user_id'] as int?;
    if (aktivni != null && vlastnik != null && vlastnik != aktivni) {
      return false;
    }

    final existing = await _mealEventDao.findByServerId(serverId);
    if (existing != null) {
      // Already local — leave it untouched (sync owns reconciliation). Treat
      // as "no change" so we don't trigger a list rebuild on every search.
      return false;
    }
    if (isDeleted) return false; // don't materialise deleted events
    // ⭐ NEW-MOB-05 (audit 2026-09-27, Q5 A): serverové `meal_id` ⛔ není
    // lokální PK. Dřív se uložilo syrové serverové číslo ⇒ záznam (typicky
    // starší než 180 dní) se přiřadil JINÉMU jídlu z katalogu: nabídka
    // druhé (pizza) dávky pro jiné jídlo, cizí „výskyty" a fotka. Teď
    // stejný převod jako sync: jídlo v katalogu ⇒ jeho lokální PK, jinak
    // záporná značka (sync ji po stažení katalogu srovná). Už uložené
    // řádky se ⛔ nehádají.
    final lokalniMealId = await SyncService.lokalniMealIdZeServeru(
      _mealDao,
      serverData['meal_id'] as int?,
    );
    // 🔒 M35: i dotazy výš jsou await — účet se mohl změnit právě teď.
    if (isClosed || !AccountScope.isCurrent(generace)) return false;

    await _mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: _uuid.v4(),
        serverId: Value(serverId),
        // M35: bez `user_id` ze serveru ⇒ AKTIVNÍ účet (dřív natvrdo 1).
        userId: vlastnik ?? aktivni ?? 1,
        mealId: lokalniMealId ?? 0,
        mealNameSnapshot:
            serverData['meal_name_snapshot'] as String? ?? 'Unknown',
        categorySnapshot: Value(serverData['category_snapshot'] as String?),
        portionValue:
            (serverData['portion_value'] as num?)?.toDouble() ?? 1.0,
        portionUnit: serverData['portion_unit'] as String? ?? 'ks',
        // Backend field is 'timestamp' (M124).
        eventTime: serverData['timestamp'] != null
            ? DateTime.parse(serverData['timestamp'] as String)
            : DateTime.now(),
        note: Value(serverData['note'] as String?),
        syncStatus: const Value('synced'),
        createdAtLocal: DateTime.now(),
        updatedAtLocal: DateTime.now(),
        // T2-C (O4b A): snímek výživy, když ho server posílá (jinak nevím).
        nutritionCarbsG: Value(platneCislo(serverData['nutrition_carbs_g'])),
        nutritionKcal: Value(platneCislo(serverData['nutrition_kcal'])),
        nutritionProteinG:
            Value(platneCislo(serverData['nutrition_protein_g'])),
        nutritionFatG: Value(platneCislo(serverData['nutrition_fat_g'])),
        nutritionFiberG: Value(platneCislo(serverData['nutrition_fiber_g'])),
      ),
    );
    return true;
  }

  /// M35: id aktivního účtu (`AccountScope` z DI), `null` = neznámé.
  int? _aktivniUcet() {
    try {
      final gi = GetIt.instance;
      if (!gi.isRegistered<AccountScope>()) return null;
      return gi<AccountScope>().activeAccountUserId;
    } catch (_) {
      return null;
    }
  }

  /// Load data from Drift (offline-first).
  Future<void> loadData() async {
    emit(state.copyWith(isLoading: true, error: null));
    try {
      final items = <RecordItem>[];
      final from = state.dateFrom;
      final to = state.dateTo;

      // Insulin doses (Drift)
      if (state.showInsulin) {
        final doses = await _insulinDao.getByTimeRange(from: from, to: to);
        for (final d in doses) {
          items.add(RecordItem(
            timestamp: d.timestamp,
            type: RecordType.insulin,
            insulinDose: d,
          ),);
        }
      }

      // Meal events (Drift)
      if (state.showMeals) {
        // H2: při hledání pokrýváme celou historii → vyšší limit, ať se
        // starší jídla nezahodí (500 by stačilo jen na ~1,5 roku denního
        // logování). 5000 je bezpečný strop pro osobní použití.
        final meals = await _mealEventDao.getByDateRange(
          from: from,
          to: to,
          limit: state.isSearching ? 5000 : 500,
        );
        for (final m in meals) {
          items.add(RecordItem(
            timestamp: m.eventTime,
            type: RecordType.meal,
            mealEvent: m,
          ),);
        }
      }

      // M257b: Rescue events (Drift — offline-first)
      if (state.showRescue) {
        final rescues = await _rescueDao.getByTimeRange(from: from, to: to);
        for (final r in rescues) {
          items.add(RecordItem(
            timestamp: r.timestamp,
            type: RecordType.rescue,
            rescueEvent: r,
          ),);
        }
      }

      // M295: Blood pressure readings (Drift)
      if (state.showBloodPressure) {
        final bps = await _bpDao.getByTimeRange(from: from, to: to);
        for (final bp in bps) {
          items.add(RecordItem(
            timestamp: bp.timestamp,
            type: RecordType.bloodPressure,
            bloodPressure: bp,
          ),);
        }
      }

      // PHASE 2: HbA1c readings (Drift)
      if (state.showHba1c) {
        final rows = await _hba1cDao.getByTimeRange(from: from, to: to);
        for (final r in rows) {
          items.add(RecordItem(
            timestamp: r.measuredAt,
            type: RecordType.hba1c,
            hba1c: r,
          ),);
        }
      }

      // PHASE 2: Weight readings (Drift)
      if (state.showWeight) {
        final rows = await _weightDao.getByTimeRange(from: from, to: to);
        for (final r in rows) {
          items.add(RecordItem(
            timestamp: r.measuredAt,
            type: RecordType.weight,
            weight: r,
          ),);
        }
      }

      // ⭐ U3-1: ruční glykémie (glukometr) — ⛔ bez CGM, smazaných
      // a kalibrací (viz `getManualByTimeRange`).
      final glucoseDao = _glucoseDao;
      if (state.showManualGlucose && glucoseDao != null) {
        final rows =
            await glucoseDao.getManualByTimeRange(from: from, to: to);
        for (final r in rows) {
          items.add(RecordItem(
            timestamp: r.timestamp,
            type: RecordType.manualGlucose,
            manualGlucose: r,
          ),);
        }
      }

      // Sort descending by timestamp
      items.sort((a, b) => b.timestamp.compareTo(a.timestamp));

      // 5.3: atributový filtr „jen s poznámkou" — aplikuje se až po
      // načtení, napříč všemi zapnutými typy záznamů.
      final visible =
          state.noteOnly ? items.where(_hasNote).toList() : items;

      emit(state.copyWith(items: visible, isLoading: false));
    } catch (e) {
      emit(state.copyWith(isLoading: false, error: e.toString()));
    }
  }

  // ─── M257b: Rescue editing ──────────────────────────────────────

  /// Update a rescue event locally → trigger sync.
  Future<void> updateRescue({
    required int localId,
    DateTime? timestamp,
    String? unitType,
    double? amount,
    String? note,
  }) async {
    // 2026-08-06: dřív se tu nastavovalo 'pending_update' NASLEPO. Řádek, který
    // se ještě nestihl odeslat (`serverId == null`), tím ale vypadl ze VŠECH
    // větví `_pushRescueEvents` (PATCH se posílá jen se serverId) a uvízl ve
    // frontě navždy — tiše, bez chyby. Stejný vzor, jaký už mají tlak/HbA1c/váha.
    final row = await _rescueDao.findByLocalId(localId);
    await _rescueDao.updateByLocalId(
      localId,
      RescueEventsTableCompanion(
        timestamp: timestamp != null ? Value(timestamp) : const Value.absent(),
        unitType: Value(unitType),
        amount: Value(amount),
        note: Value(note),
        syncStatus:
            Value(row?.serverId != null ? 'pending_update' : 'pending'),
        updatedAtLocal: Value(DateTime.now()),
      ),
    );
    await loadData();
    // Fire-and-forget sync
    unawaited(_syncService.sync().then(
      (_) {},
      onError: (e) => debugPrint('[RecordHistory] Sync after rescue update: $e'),
    ),);
  }

  /// Delete a rescue event locally → trigger sync.
  Future<void> deleteRescue(int localId) async {
    await _rescueDao.markDeleted(localId);
    await loadData();
    unawaited(_syncService.sync().then(
      (_) {},
      onError: (e) => debugPrint('[RecordHistory] Sync after rescue delete: $e'),
    ),);
  }
}
