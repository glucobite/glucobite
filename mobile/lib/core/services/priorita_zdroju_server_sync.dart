// ⭐ V4-OPRAVY (revize V4, 26. 9. 2026): čistá logika „volba priority
// zdrojů čeká na odeslání na server" (M33, V4-F2) přesunutá z obrazovek do
// `core`, aby ji mohl volat i sync (`AppSettingsSyncService.push`) —
// čekající volba se tak dopošle i MIMO obrazovku Senzorů / Zdrojů dat.
// Obrazovky třídy re-exportují (`export … show …`), takže dosavadní importy
// (dashboard, testy) fungují beze změny.
//
// ⛔ Alarmy: volba priority CGM řídí `selectForAlarm` (K2-1). Proto platí:
// lokální volba je AUTORITATIVNÍ, server ji nikdy nepřepíše, dokud čeká.
import 'dart:convert';

import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';

/// 🔴 M33: volba priority CGM ↔ server bez ztráty offline změny.
///
/// ⭐⭐ Pravidlo: *lokální volba je autoritativní pro chod appky (a alarmy);
/// server se převezme JEN tehdy, když na telefonu nečeká neodeslaná volba.*
///
/// Čistá logika nad [SharedPreferences] a dvěma funkcemi (načti profil /
/// pošli profil), aby šla otestovat bez GetIt a bez sítě. Používá ji
/// obrazovka Senzory (`CgmSourcePrioritySection`), výzva na hlavní obrazovce
/// a `AppSettingsSyncService.push` (dopošle čekající volbu při syncu);
/// ⭐ stejnou cestou má jít každé další místo, které prioritu mění.
/// V4-OPRAVY: přesunuto z `cgm_source_priority_section.dart` do `core`
/// (sync ho potřebuje bez importu obrazovky); obrazovka ho re-exportuje.
abstract final class CgmPriorityServerSync {
  /// Příznak „lokální volba čeká na odeslání". JSON
  /// `{"pref": {...}, "user": <id účtu | null>}`.
  /// ⚠️ Záměrně NENÍ v `PrefKeys` (ty klasifikuje `AccountSwitchCleanup`):
  /// příznak nese id účtu a pro jiný účet se sám zneplatní.
  static const String prefKeyPending = 'cgm_priority_pending_push_v1';

  /// Tělo `PUT /api/v1/profile` (server dělá mělký merge
  /// `data_source_preferences`, ostatní klíče zůstanou).
  static Map<String, dynamic> body(CgmSourcePreference pref) =>
      <String, dynamic>{
        'data_source_preferences': <String, dynamic>{'cgm': pref.toJson()},
      };

  /// Čeká na telefonu neodeslaná volba (pro tenhle účet)?
  static bool isPending(SharedPreferences prefs) =>
      _pendingProUcet(prefs) != null;

  /// Ulož volbu (lokálně = hned platí i pro alarmy), zapiš příznak „čeká"
  /// a zkus ji poslat na server. Vrací `true`, když server volbu přijal.
  /// ⛔ Při chybě NEHÁZÍ a příznak NECHÁ — příští [hydrate] to zkusí znovu.
  static Future<bool> saveAndPush(
    SharedPreferences prefs,
    CgmSourcePreference next, {
    required Future<void> Function(Map<String, dynamic> body) put,
  }) async {
    // ⭐ V4-OPRAVY (revize V4, nález 2): příznak „čeká" se zapíše PŘED
    // lokálním uložením (dřív až po `next.save()`, tedy po dvou awaitech).
    // Souběžný [hydrate], který mezitím dostal odpověď serveru, by příznak
    // neviděl a uložil STARŠÍ serverovou volbu přes právě zvolenou — a podle
    // ní jedou alarmy (K2-1). Zápis do mezipaměti prefs je synchronní hned
    // při volání, takže příznak vidí každý další krok v tomhle isolatu.
    // Zároveň chrání proti pádu / zabití appky uprostřed PUTu.
    await _zapisPending(prefs, next);
    await next.save(prefs);
    try {
      await put(body(next));
    } catch (_) {
      return false; // volba PLATÍ lokálně, jen čeká na odeslání
    }
    await _poOdeslani(prefs, next);
    return true;
  }

  /// Načti volbu pro obrazovku a dorovnej ji se serverem.
  ///
  /// * čeká neodeslaná volba ⇒ server se ⛔ NEPŘEBÍRÁ, lokální volba se
  ///   znovu pošle (úspěch příznak smaže);
  /// * jinak ⇒ serverová volba se převezme (napříč zařízeními), jen pokud
  ///   se mezitím nezměnil účet ani nevznikla nová lokální volba.
  /// Nikdy nehází; při jakékoli chybě platí lokální volba.
  static Future<CgmSourcePreference> hydrate(
    SharedPreferences prefs, {
    required Future<Map<String, dynamic>?> Function() getProfile,
    required Future<void> Function(Map<String, dynamic> body) put,
  }) async {
    final local = await CgmSourcePreference.load(prefs);
    if (_pendingProUcet(prefs) != null) {
      try {
        await put(body(local));
        await _poOdeslani(prefs, local);
      } catch (_) {
        // Pořád offline ⇒ příznak zůstává, lokální volba platí dál.
      }
      return local;
    }
    // Příznak pro jiný účet / poškozený ⇒ pryč (po přepnutí účtu neplatí).
    await prefs.remove(prefKeyPending);

    final generace = AccountScope.currentGeneration;
    try {
      final profile = await getProfile();
      final raw = profile?['data_source_preferences'];
      if (raw is! Map || raw['cgm'] == null) return local;
      // ⛔ Během čekání na server se přepnul účet, nebo člověk mezitím
      // zvolil jinou prioritu ⇒ serverovou odpověď NEPŘEBÍRAT.
      if (!AccountScope.isCurrent(generace)) return local;
      // V4-OPRAVY: kontrola příznaku TĚSNĚ před zápisem (po awaitu na server).
      if (_pendingProUcet(prefs) != null) {
        return CgmSourcePreference.load(prefs);
      }
      final fromServer = CgmSourcePreference.fromJson(raw['cgm']);
      await fromServer.save(prefs);
      // ⭐ V4-OPRAVY: `save` má dva awaity — když člověk ťukl PRÁVĚ během
      // zápisu serverové hodnoty, mohla vzniknout směs (režim z jedné volby,
      // senzor z druhé) nebo serverová hodnota přes novou. Příznak už je
      // zapsaný (viz [saveAndPush]) ⇒ vrátit volbu z příznaku.
      final cekajici = _pendingProUcet(prefs);
      if (cekajici != null) {
        final lokalni = CgmSourcePreference.fromJson(cekajici['pref']);
        await lokalni.save(prefs);
        return lokalni;
      }
      return fromServer;
    } catch (_) {
      return local; // offline / server nedostupný → drž lokální volbu
    }
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 2): dopošli čekající volbu i MIMO
  /// obrazovku Senzorů (volá ji `AppSettingsSyncService.push` při každém
  /// syncu — po přihlášení, periodicky, po návratu sítě). Dřív se čekající
  /// volba poslala jen při otevření Senzorů, takže server mohl mít dlouho
  /// starou volbu a po přeinstalaci by se obnovila ta.
  /// Posílá se AKTUÁLNÍ lokální volba (ta platí pro alarmy). Nic nečeká ⇒
  /// žádná síť. Vrací `true`, když už nic nečeká. ⛔ Nikdy nehází.
  static Future<bool> flushPending(
    SharedPreferences prefs, {
    required Future<void> Function(Map<String, dynamic> body) put,
  }) async {
    try {
      if (_pendingProUcet(prefs) == null) {
        // Cizí / poškozený příznak (jiný účet) ⇒ pryč, nic neposílat.
        if (prefs.getString(prefKeyPending) != null) {
          await prefs.remove(prefKeyPending);
        }
        return true;
      }
      final local = await CgmSourcePreference.load(prefs);
      await put(body(local));
      await _poOdeslani(prefs, local);
      return _pendingProUcet(prefs) == null;
    } catch (_) {
      return false; // offline ⇒ příznak zůstává, zkusí se příště
    }
  }

  static Future<void> _zapisPending(
    SharedPreferences prefs,
    CgmSourcePreference pref,
  ) =>
      prefs.setString(
        prefKeyPending,
        jsonEncode(<String, dynamic>{
          'pref': pref.toJson(),
          'user': prefs.getInt(AccountScope.prefKeyActiveAccountUserId),
        }),
      );

  /// Server přijal [odeslano]. Příznak se smaže, jen když je to pořád
  /// aktuální lokální volba. ⭐ Když mezitím vznikla novější (dva rychlé
  /// ťuky, pořadí PUTů není zaručené), příznak se nastaví na ni, aby ji
  /// příští [hydrate] poslal znovu a starší PUT ji na serveru nepřebil.
  static Future<void> _poOdeslani(
    SharedPreferences prefs,
    CgmSourcePreference odeslano,
  ) async {
    final aktualni = await CgmSourcePreference.load(prefs);
    if (aktualni == odeslano) {
      await prefs.remove(prefKeyPending);
    } else {
      await _zapisPending(prefs, aktualni);
    }
  }

  /// Platný příznak pro PŘIHLÁŠENÝ účet, jinak `null`.
  static Map<String, dynamic>? _pendingProUcet(SharedPreferences prefs) {
    final raw = prefs.getString(prefKeyPending);
    if (raw == null) return null;
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map<String, dynamic>) return null;
      final ucet = prefs.getInt(AccountScope.prefKeyActiveAccountUserId);
      final ucetPriznaku = decoded['user'];
      if (ucetPriznaku != ucet) return null;
      return decoded;
    } catch (_) {
      return null; // poškozený příznak = jako by nebyl
    }
  }
}

/// Prefix lokálních klíčů. Serverový klíč = klíč bez prefixu
/// (`health_data_source_hr` → `hr`), shodně s `PREF_KEY_MAP`.
const String kDataSourcePrefix = 'health_data_source_';

/// 🔴 M33: neodeslané volby zdrojů wearables (per serverový klíč).
///
/// Stejné pravidlo jako u priority CGM (`CgmPriorityServerSync`): klíč, který
/// čeká na odeslání, se ze serveru ⛔ NEPŘEBÍRÁ a při dalším otevření se
/// pošle znovu. Příznak nese id účtu — pro jiný účet neplatí.
/// ⛔ Alarmů ani dávky se tyhle volby netýkají (jen přehledy).
abstract final class WearablePriorityServerSync {
  /// JSON `{"user": <id | null>, "keys": ["hr", "steps", …]}` — serverové
  /// klíče (bez prefixu [kDataSourcePrefix]), jejichž lokální hodnota čeká.
  /// ⚠️ Záměrně NENÍ v `PrefKeys` (viz `CgmPriorityServerSync`).
  static const String prefKeyPending = 'health_data_source_pending_push_v1';

  /// Serverové klíče, které čekají na odeslání (pro přihlášený účet).
  static Set<String> pendingKeys(SharedPreferences prefs) {
    final raw = prefs.getString(prefKeyPending);
    if (raw == null) return <String>{};
    try {
      final decoded = jsonDecode(raw);
      if (decoded is! Map<String, dynamic>) return <String>{};
      final ucet = prefs.getInt(AccountScope.prefKeyActiveAccountUserId);
      if (decoded['user'] != ucet) return <String>{};
      final keys = decoded['keys'];
      if (keys is! List) return <String>{};
      return <String>{
        for (final k in keys)
          if (k is String && k.isNotEmpty) k,
      };
    } catch (_) {
      return <String>{}; // poškozený příznak = jako by nebyl
    }
  }

  /// ⭐ V4-OPRAVY (revize V4, nález 2 — „totéž pro wearables"): označ klíče
  /// jako čekající DŘÍV, než se zapíše lokální hodnota. Souběžné dorovnání
  /// se serverem (`_hydrate` obrazovky) pak lokální volbu nepřepíše.
  static Future<void> oznacitCekajici(
    SharedPreferences prefs,
    Iterable<String> keys,
  ) =>
      _zapis(prefs, <String>{...pendingKeys(prefs), ...keys});

  static Future<void> _zapis(SharedPreferences prefs, Set<String> keys) async {
    if (keys.isEmpty) {
      await prefs.remove(prefKeyPending);
      return;
    }
    await prefs.setString(
      prefKeyPending,
      jsonEncode(<String, dynamic>{
        'user': prefs.getInt(AccountScope.prefKeyActiveAccountUserId),
        'keys': keys.toList()..sort(),
      }),
    );
  }

  /// Lokální hodnoty už zapsané ⇒ označ [payload] jako čekající, pošli ho
  /// a po úspěchu značku sundej (jen u klíčů, jejichž lokální hodnota se
  /// mezitím nezměnila). Vrací `true`, když server změnu přijal.
  /// ⛔ Nikdy nehází.
  static Future<bool> push(
    SharedPreferences prefs,
    Map<String, String> payload, {
    required Future<void> Function(Map<String, dynamic> body) put,
  }) async {
    if (payload.isEmpty) return true;
    try {
      await _zapis(prefs, <String>{...pendingKeys(prefs), ...payload.keys});
      await put(<String, dynamic>{'data_source_preferences': payload});
    } catch (_) {
      return false; // volba PLATÍ lokálně, jen čeká na odeslání
    }
    try {
      final zbyva = pendingKeys(prefs)
        ..removeWhere(
          (k) => prefs.getString('$kDataSourcePrefix$k') == payload[k],
        );
      await _zapis(prefs, zbyva);
    } catch (_) {
      // Značka zůstane ⇒ příště se pošle znovu (neškodné).
    }
    return true;
  }

  /// Znovu pošli všechny čekající klíče s jejich AKTUÁLNÍ lokální hodnotou.
  /// Vrací klíče, které po pokusu pořád čekají. ⛔ Nikdy nehází.
  /// V4-OPRAVY: volá ji i `AppSettingsSyncService.push` (mimo obrazovku).
  static Future<Set<String>> flushPending(
    SharedPreferences prefs, {
    required Future<void> Function(Map<String, dynamic> body) put,
  }) async {
    final cekajici = pendingKeys(prefs);
    if (cekajici.isEmpty) {
      await prefs.remove(prefKeyPending); // i cizí/poškozený příznak pryč
      return cekajici;
    }
    final payload = <String, String>{
      for (final k in cekajici)
        if (prefs.getString('$kDataSourcePrefix$k') != null)
          k: prefs.getString('$kDataSourcePrefix$k')!,
    };
    if (payload.isEmpty) {
      await prefs.remove(prefKeyPending);
      return <String>{};
    }
    await push(prefs, payload, put: put);
    return pendingKeys(prefs);
  }
}
