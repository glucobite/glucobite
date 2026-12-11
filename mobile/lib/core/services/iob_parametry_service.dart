import 'dart:async';
import 'dart:convert';

import 'package:flutter/foundation.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/iob_nastaveni_api_client.dart';
import 'package:mobile/utils/iob_calculator.dart';
import 'package:mobile/utils/iob_parametry.dart';

/// ⭐ B7 (medicínský audit 2026-10, B7.5 Mobil; 2. 10. 2026): parametry
/// aktivního inzulinu účtu — načtení ze serveru, lokální cache a předání do
/// [IobCalculator].
///
/// ## Co dělá
/// * **Start appky** ([nactiZCache]): přečte cache ze SharedPreferences a —
///   ⛔ JEN když patří aktivnímu účtu — nastaví [IobCalculator]. Bez sítě,
///   před prvním výpočtem IOB.
/// * **Obnova ze serveru** ([obnovKdyzTreba], [priNavratuDoPopredi],
///   [obnovZeServeru]): po přihlášení / startu, při návratu do popředí
///   (nejdřív po [minRozestupNavratu]) a když je poslední načtení starší
///   než [maxStari]. Úspěch ⇒ [IobCalculator.nastavParametry] + zápis cache.
/// * **Uložení** ([uloz]): PUT ⇒ odpověď serveru se hned použije.
/// * **Přepnutí účtu** ([smazCache] z `AccountSwitchCleanup`) a každá změna
///   generace účtu ⇒ [IobCalculator.resetNaNenactene]. ⛔ Cache jiného účtu
///   se nikdy nepoužije (nese `user_id`, porovnává se s aktivním účtem).
///
/// ## Nic potichu (DK11)
/// Selhání sítě / vadná odpověď ⇒ zůstane, co bylo (cache), a pokud
/// parametry účtu nikdy načtené nebyly, počítá se dnešní tabulkou a appka
/// to VIDITELNĚ říká (`IobParametryNenacteneNote`, karta IOB).
/// ⛔ Na alarmovou cestu nesahá; nikdy nevyhazuje (kromě [uloz]).
class IobParametryService {
  IobParametryService({
    IobNastaveniApiClient Function()? api,
    Future<SharedPreferences> Function()? prefs,
    DateTime Function()? now,
  })  : _api = api ??
            (() => IobNastaveniApiClient(
                  dio: GetIt.instance<ApiClient>().dio,
                )),
        _prefs = prefs ?? SharedPreferences.getInstance,
        _now = now ?? DateTime.now {
    AccountScope.generationListenable.addListener(_onZmenaUctu);
  }

  static IobParametryService? _instance;

  /// Sdílená instance (main, MainScaffold, nastavení, úklid účtu).
  static IobParametryService get instance =>
      _instance ??= IobParametryService();

  /// Jen pro testy: podstrčit instanci (null = zpět na produkční).
  @visibleForTesting
  static void overrideInstance(IobParametryService? value) {
    _instance?.dispose();
    _instance = value;
  }

  /// Klíč cache v SharedPreferences. ⚠️ Osobní údaj účtu ⇒ je v
  /// `AccountSwitchCleanup.prefsOsobni`.
  static const String prefKlic = 'iob_parametry_cache_v1';

  /// Cache starší než tohle ⇒ obnovit ze serveru.
  static const Duration maxStari = Duration(hours: 1);

  /// Brzda obnovy při návratu do popředí (přepínání appek).
  static const Duration minRozestupNavratu = Duration(minutes: 1);

  final IobNastaveniApiClient Function() _api;
  final Future<SharedPreferences> Function() _prefs;
  final DateTime Function() _now;

  DateTime? _nactenoV;
  DateTime? _posledniNavrat;
  Future<IobNastaveni?>? _bezici;
  IobNastaveni? _posledni;

  /// Poslední odpověď serveru v tomto běhu (pro obrazovku nastavení).
  IobNastaveni? get posledni => _posledni;

  /// Kdy se parametry naposledy načetly (server nebo cache ze serveru).
  DateTime? get nactenoV => _nactenoV;

  void dispose() {
    AccountScope.generationListenable.removeListener(_onZmenaUctu);
  }

  /// Každá změna účtu / session ⇒ parametry předchozího účtu pryč z paměti.
  /// ⚠️ Z cache se tu ZÁMĚRNĚ nenačítá (přihlášení účtu B může přijít dřív,
  /// než se uloží jeho id) — obnova přijde přes [obnovKdyzTreba].
  void _onZmenaUctu() {
    _posledni = null;
    _nactenoV = null;
    _bezici = null;
    IobCalculator.resetNaNenactene();
  }

  Future<int?> _aktivniUcet(SharedPreferences prefs) async {
    try {
      return prefs.getInt(AccountScope.prefKeyActiveAccountUserId);
    } catch (_) {
      return null;
    }
  }

  /// Start appky: cache aktivního účtu ⇒ [IobCalculator]. Nikdy nevyhazuje.
  /// Vrací `true`, když se parametry z cache použily.
  Future<bool> nactiZCache() async {
    try {
      final prefs = await _prefs();
      final raw = prefs.getString(prefKlic);
      if (raw == null || raw.isEmpty) return false;
      final data = jsonDecode(raw);
      if (data is! Map) return false;
      final ucet = await _aktivniUcet(prefs);
      final ucetCache = data['user_id'];
      if (ucet == null || ucetCache is! int || ucetCache != ucet) {
        // ⛔ Cizí / neznámý účet ⇒ nepoužít a uklidit.
        await prefs.remove(prefKlic);
        debugPrint('[IobParametry] cache jineho uctu -> zahozena');
        return false;
      }
      final verze = data['verze'];
      final tabulka = iobTabulkaZJson(data['parametry']);
      if (verze is! String || tabulka == null) return false;
      IobCalculator.nastavParametry(tabulka, verze: verze);
      final kdy = data['nacteno_v'];
      _nactenoV = kdy is String ? DateTime.tryParse(kdy) : null;
      debugPrint('[IobParametry] z cache (verze $verze)');
      return true;
    } catch (e) {
      debugPrint('[IobParametry] cache nejde precist: $e');
      return false;
    }
  }

  /// Obnoví ze serveru, když parametry nejsou načtené nebo jsou starší než
  /// [maxStari]. Bez sítě a bez načtených parametrů zkusí cache. Nevyhazuje.
  Future<void> obnovKdyzTreba() async {
    final kdy = _nactenoV;
    final cerstve = IobCalculator.parametryNactene &&
        kdy != null &&
        _now().difference(kdy) < maxStari;
    if (cerstve) return;
    final n = await obnovZeServeru();
    if (n == null && !IobCalculator.parametryNactene) {
      await nactiZCache();
    }
  }

  /// Návrat do popředí: obnova ze serveru (nejdřív po [minRozestupNavratu]).
  Future<void> priNavratuDoPopredi() async {
    final ted = _now();
    final minule = _posledniNavrat;
    if (minule != null && ted.difference(minule) < minRozestupNavratu) {
      return;
    }
    _posledniNavrat = ted;
    final n = await obnovZeServeru();
    if (n == null && !IobCalculator.parametryNactene) {
      await nactiZCache();
    }
  }

  /// `GET /iob/nastaveni` ⇒ použít + uložit do cache. Chyba ⇒ `null`
  /// (nic se nemění). Souběžná volání sdílí jeden požadavek.
  Future<IobNastaveni?> obnovZeServeru() {
    return _bezici ??= _obnov().whenComplete(() => _bezici = null);
  }

  Future<IobNastaveni?> _obnov() async {
    final g = AccountScope.currentGeneration;
    try {
      final n = await _api().nacti(timeout: const Duration(seconds: 15));
      if (!AccountScope.isCurrent(g)) return null; // ⛔ účet se změnil
      await _pouzij(n);
      return n;
    } catch (e) {
      debugPrint('[IobParametry] server nedostupny / vadna odpoved: $e');
      return null;
    }
  }

  /// `PUT /iob/nastaveni` ⇒ odpověď serveru se hned použije a uloží.
  /// ⛔ Výjimky PROPOUŠTÍ (obrazovka musí říct, proč se neuložilo):
  /// [IobNastaveniOdmitnuto] (422), síťové chyby (`DioException`).
  Future<IobNastaveni> uloz({
    required List<IobPolozkaUlozit> polozky,
    required String predvolba,
    String? poznamka,
  }) async {
    final g = AccountScope.currentGeneration;
    final n = await _api().uloz(
      polozky: polozky,
      predvolba: predvolba,
      poznamka: poznamka,
    );
    if (AccountScope.isCurrent(g)) await _pouzij(n);
    return n;
  }

  Future<void> _pouzij(IobNastaveni n) async {
    IobCalculator.nastavParametry(n.parametry, verze: n.verze);
    _posledni = n;
    final ted = _now();
    _nactenoV = ted;
    try {
      final prefs = await _prefs();
      final ucet = await _aktivniUcet(prefs);
      if (ucet == null) return; // bez známého účtu ⛔ do cache nezapisovat
      await prefs.setString(
        prefKlic,
        jsonEncode(<String, Object?>{
          'verze': n.verze,
          'user_id': ucet,
          'parametry': iobTabulkaDoJson(n.parametry),
          'nacteno_v': ted.toUtc().toIso8601String(),
        }),
      );
    } catch (e) {
      debugPrint('[IobParametry] cache nejde zapsat: $e');
    }
  }

  /// Přepnutí účtu / odhlášení: smaže cache a vrátí výpočet do stavu
  /// „nenačteno". Nikdy nevyhazuje.
  Future<void> smazCache({SharedPreferences? prefs}) async {
    _onZmenaUctu();
    try {
      final p = prefs ?? await _prefs();
      await p.remove(prefKlic);
    } catch (e) {
      debugPrint('[IobParametry] smazani cache selhalo: $e');
    }
  }
}
