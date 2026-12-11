import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

/// P-01 (Codex audit 2026-07): centrální „scope" aktivního účtu.
///
/// Drží SERVEROVÉ user_id přihlášeného účtu (JWT claim `sub`). Řeší kritický
/// nález, že lokální Drift DB nebyla izolovaná po účtech — na sdíleném telefonu
/// mohl po odhlášení účtu A a přihlášení účtu B vidět B lokální data A, a řada
/// zápisů měla user_id natvrdo `1`.
///
/// Dvě role:
///  1) [userId] — SYNCHRONNÍ getter, kterým se nahradil natvrdo zadaný
///     `userId: 1` ve všech lokálních zápisech (glukóza, inzulín, jídla, BP,
///     HbA1c, váha, rescue…). Dokud se id poprvé nenačte (nebo hned po
///     odhlášení, než se přihlásí další účet), vrací [_fallbackUserId] = 1 —
///     to zachovává 1:1 chování původního jediného uživatele (majitel, jehož
///     serverové id je 1). Reálný zápis pod fallbackem se nikdy nestane u
///     cizího účtu, protože appka bez přihlášení přesměruje na /login a žádné
///     zdravotní zápisy nepustí.
///  2) [getStoredAccountUserId] / [setActiveAccountUserId] — perzistence
///     posledního přihlášeného id pro detekci PŘEPNUTÍ účtu ve wipe-on-switch
///     (viz `AuthRepositoryImpl._reconcileAccount`).
///
/// Uloženo ve SharedPreferences (není to tajemství — jen číselné id), takže se
/// dá po [load] číst i synchronně z cache. ÚMYSLNĚ se NEMAŽE při odhlášení —
/// jinak by logout → přihlášení-jako-B nevidělo předchozí id (null) a wipe by
/// se přeskočil (leak). Hodnota se změní až úspěšným loginem dalšího účtu.
///
/// TODO(P-01 defense-in-depth): přidat do hlavních DAO read dotazů filtr
/// `WHERE user_id = [userId]`. Zatím VYNECHÁNO — primární ochrana je
/// wipe-on-switch (viz `AppDatabase.wipeAllHealthData` volaný z
/// `AuthRepositoryImpl._reconcileAccount`), takže lokálně jsou v jeden okamžik
/// vždy data jen JEDNOHO účtu → per-DAO filtr by byl rozsáhlý a bez reálného
/// přínosu, jen s rizikem regresí. Přidat, až bude appka reálně multi-user
/// a bude se udržovat víc účtů lokálně naráz.
class AccountScope {
  AccountScope();

  static const _key = 'active_account_user_id';

  /// Klíč SharedPreferences, pod kterým je uložené [activeAccountUserId].
  /// Veřejný jen pro čtení z míst, která nemají instanci (statické
  /// `AppSettingsSyncService.readStatus`). ⛔ Zapisovat jen přes
  /// [setActiveAccountUserId].
  static const String prefKeyActiveAccountUserId = _key;

  // ── ⭐ Generace účtu (M28/M42, audit 2026-09-25, V1-C) ──────────────────
  //
  // Čítač v PAMĚTI (⛔ neperzistuje se — po restartu appky žádný in-flight
  // požadavek nepřežije, takže začít od 0 je správně). Zvýší se při KAŽDÉ
  // změně účtu nebo session: přihlášení (`AuthRepositoryImpl.login`),
  // odhlášení / vynucené odhlášení / smazání účtu (`_forceCleanup`)
  // a změna aktivního id ([setActiveAccountUserId] s jiným id).
  //
  // ⭐ Vzor použití (async operace vázaná na účet):
  //   final g = AccountScope.currentGeneration;   // zachytit PŘED požadavkem
  //   final res = await dio.get(...);
  //   if (!AccountScope.isCurrent(g)) return;    // ⛔ účet se mezitím změnil
  //   ... zápis ...
  //
  // 🪤 Je to STATICKÝ stav (jeden na isolate), ⛔ ne per instance: v kódu
  // i testech vznikají i ad-hoc instance `AccountScope()` (např.
  // `DataSourcesApiClient`) a všechny musí vidět tutéž generaci.
  // ⚠️ Background isolate má vlastní čítač — generace chrání jen
  // operace v rámci jednoho isolate.
  static final ValueNotifier<int> _generation = ValueNotifier<int>(0);

  /// Aktuální generace účtu (instance getter — pro kód, který má
  /// `AccountScope` z DI). Stejná hodnota jako [currentGeneration].
  int get generation => _generation.value;

  /// Aktuální generace účtu bez instance.
  static int get currentGeneration => _generation.value;

  /// `true`, když se od zachycení [captured] účet/session NEZMĚNIL.
  static bool isCurrent(int captured) => captured == _generation.value;

  /// Instanční varianta [isCurrent] (pro kód s `AccountScope` z DI).
  bool isCurrentGeneration(int captured) => isCurrent(captured);

  /// Posluchač změny generace — např. pro zrušení běžícího požadavku
  /// (`CancelToken.cancel`) hned ve chvíli přepnutí účtu. Notifikuje
  /// synchronně uvnitř [bumpGeneration].
  static ValueListenable<int> get generationListenable => _generation;

  /// Zvýší generaci a vrátí NOVOU hodnotu. [reason] je jen do logu
  /// (`login`, `logout`, `account_id_changed` …) — ⛔ žádná osobní data.
  static int bumpGeneration(String reason) {
    _generation.value = _generation.value + 1;
    debugPrint('[AccountScope] generation := ${_generation.value} ($reason)');
    return _generation.value;
  }

  /// Fallback dokud není známé serverové id — původní jediný uživatel (id 1).
  static const int _fallbackUserId = 1;

  int? _cached;

  /// Synchronní id aktivního účtu pro LOKÁLNÍ zápisy. Fallback [_fallbackUserId].
  int get userId => _cached ?? _fallbackUserId;

  /// Aktuální id z cache (null = zatím neznámé). Nezaměňovat s [userId], který
  /// nikdy nevrací null.
  int? get activeAccountUserId => _cached;

  /// Načti uložené id z perzistence do in-memory cache. Volá se jednou při
  /// startu v `configureDependencies()`, aby [userId] fungoval synchronně.
  Future<void> load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      _cached = prefs.getInt(_key);
      debugPrint('[AccountScope] loaded active_account_user_id=$_cached');
    } catch (e) {
      debugPrint('[AccountScope] load failed: $e');
    }
  }

  /// Přečti ULOŽENÉ id přímo z perzistence (ne z cache) — pro spolehlivé
  /// porovnání ve wipe-on-switch i v případě, že cache ještě nebyla načtená.
  /// Vrací null = tahle featura ještě nikdy neuložila id (první běh).
  Future<int?> getStoredAccountUserId() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      return prefs.getInt(_key);
    } catch (e) {
      debugPrint('[AccountScope] read failed: $e');
      return _cached;
    }
  }

  /// Ulož id aktivního účtu (po úspěšném loginu/auto-loginu) + aktualizuj cache.
  ///
  /// ⭐ V1-C: když se id LIŠÍ od předchozího (cache, jinak uložené), zvýší
  /// [generation] — cokoli rozběhnutého pro předchozí účet je od té chvíle
  /// „cizí". Stejné id generaci NEMĚNÍ (auto-login téhož účtu nesmí rušit
  /// jeho vlastní běžící stahování).
  Future<void> setActiveAccountUserId(int id) async {
    final predtim = _cached;
    _cached = id;
    if (predtim != null && predtim != id) {
      bumpGeneration('account_id_changed');
    }
    try {
      final prefs = await SharedPreferences.getInstance();
      final ulozene = prefs.getInt(_key);
      if (predtim == null && ulozene != id) {
        // Cache nebyla načtená (ad-hoc instance / první běh) ⇒ porovnej
        // s perzistencí. `null` uložené = první běh: efektivní id se mění
        // z fallbacku, bereme to jako změnu (opatrně — zrušit rozběhnuté
        // je levnější než zapsat cizí).
        bumpGeneration('account_id_changed');
      }
      await prefs.setInt(_key, id);
      debugPrint('[AccountScope] active_account_user_id := $id');
    } catch (e) {
      debugPrint('[AccountScope] write failed: $e');
    }
  }
}
