/// ═══════════════════════════════════════════════════════════════════════════
/// SYNC ČASOVÉ ZÓNY ZAŘÍZENÍ DO PROFILU NA SERVERU (P-04, 2026-07)
/// + NÁVRAT DO POPŘEDÍ (23. 9. 2026)
/// ═══════════════════════════════════════════════════════════════════════════
///
/// 🗣️ Rozhodnutí majitele 22. 9. 2026: *„zóna pacienta na VŠE — každý může
/// mít jiné časové pásmo a musí korespondovat s pacientem a jeho aktuální
/// polohou."* Server (`user_profiles.timezone`) podle ní láme den v reportu,
/// statistikách, denní agregaci Garminu i nočním okně dohledu.
///
/// PROČ TENHLE SOUBOR EXISTUJE
/// Do 23. 9. žila detekce zóny i sync v `main.dart` a běžely JEN PŘI STARTU
/// appky. Po přeletu do jiné zóny tak appka i server jely na staré zóně,
/// dokud uživatel appku nezabil a nepustil znovu — což nikdo nedělá.
/// ⇒ Logika je tu v testovatelné třídě a volá se i při **návratu appky do
/// popředí** (`MainScaffold.didChangeAppLifecycleState(resumed)`).
///
/// ⭐ BRZDA (⛔ netlouct na server při každém přepnutí appky):
///   * při návratu se zóna znovu DETEKUJE (lokální výpočet, ⛔ žádná síť),
///   * request jde JEN když se detekovaná zóna liší od naposledy serverem
///     POTVRZENÉ (`profile_timezone_synced` v SharedPreferences),
///   * a mezi dvěma kontrolami při návratu musí uplynout aspoň
///     [resumeCheckInterval] — přepínání mezi appkami každých pár sekund
///     nespustí ani detekci.
///
/// ⭐ FAIL-SAFE: detekce selže ⇒ do profilu se NIC neposílá ⇒ server zůstane
/// na výchozí Europe/Prague (bit-identické s dneškem). Chyba sítě ⇒ jen log,
/// ⛔ nikdy výjimka ven; příští návrat po intervalu to zkusí znovu.
///
/// ⛔ `flutter_timezone` v projektu NENÍ (KGP past) — zóna se určuje OTISKEM
/// OFFSETU zařízení proti databázi balíčku `timezone` (viz [detectIanaTimeZone]).
/// Sousední zóny se stejnými pravidly (Berlín/Vídeň) se detekují jako Praha —
/// pro výpočty ekvivalentní.
///
/// ⛔ Nesahá na alarmovou cestu glykémie ani na bolusovou matematiku.
library;

import 'package:flutter/foundation.dart';
import 'package:flutter/services.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';

/// Klíč v SharedPreferences: zóna naposledy POTVRZENÁ serverem
/// (týž klíč jako dřív v `main.dart` — existující instalace beze změny).
const String kProfileTimezoneSyncedKey = 'profile_timezone_synced';

/// RUN4-TZ (31. 10. 2026): čekající upozornění na změnu pásma — odkud.
const String kTzZmenaCekajiciZKey = 'tz_zmena_cekajici_z';

/// RUN4-TZ: čekající upozornění na změnu pásma — kam.
const String kTzZmenaCekajiciNaKey = 'tz_zmena_cekajici_na';

/// RUN4-TZ: pásmo, pro které uživatel upozornění naposledy potvrdil
/// („Rozumím"). Stejná změna se pak ⛔ neukazuje znovu při každém návratu.
const String kTzZmenaPotvrzenoNaKey = 'tz_zmena_potvrzeno_na';

/// ═══════════════════════════════════════════════════════════════════════
/// RUN4-TZ (31. 10. 2026) — UPOZORNĚNÍ NA ZMĚNU ČASOVÉHO PÁSMA
/// ═══════════════════════════════════════════════════════════════════════
///
/// 🗣️ Majitel 30. 10. 2026 doslova: *„ok udelejme to tak ale at na to apka
/// upozorni -> ono hlavne je velka pravdepodobnost ze telo diky casovemu
/// posunu bude reagovat uplne jinak a nebude "spravne" zadne ICR... ale to
/// musi korigovat sam clovek"*.
///
/// Když se pásmo telefonu liší od naposledy serverem POTVRZENÉHO (= toho,
/// podle kterého server dosud láme den a vybírá denní úsek ISF), appka to
/// řekne: den / noc / úseky dne se od teď počítají podle místního času a
/// ICR / ISF po přeletu nemusí sedět — upravit je musí člověk sám.
/// ⛔ Appka ŽÁDNÝ poměr nemění (žádný zápis do profilu kromě `timezone`).
/// ⛔ Nesahá na alarmovou cestu ani na výpočet dávky.
@immutable
class ZmenaPasma {
  const ZmenaPasma({required this.z, required this.na, this.posunMinut});

  /// Dosavadní pásmo (naposledy potvrzené serverem).
  final String z;

  /// Nové pásmo telefonu.
  final String na;

  /// Rozdíl místních hodin `na − z` v minutách teď (např. Praha → New York
  /// v zimě = −360). Null = nejde spočítat (neznámý název) ⇒ v textu se
  /// řádek s posunem vynechá (⛔ nevymýšlet číslo).
  final int? posunMinut;

  @override
  bool operator ==(Object other) =>
      other is ZmenaPasma &&
      other.z == z &&
      other.na == na &&
      other.posunMinut == posunMinut;

  @override
  int get hashCode => Object.hash(z, na, posunMinut);

  @override
  String toString() => 'ZmenaPasma($z → $na, $posunMinut min)';
}

/// 🕐 K-R5V-1 (3. 11. 2026): databáze pásem balíčku `timezone` se načte
/// JEDNOU. `tzdata.initializeTimeZones()` při každém volání znovu
/// deserializuje celou databázi a ⛔ přepne `tz.local` na UTC (balíček
/// `initializeDatabase`: `_local = _UTC`) ⇒ po kontrole posunu pásma
/// (`posunPasemMinut`, `pasmaSeStejnymPosunem`) nebo detekci bez `setLocal`
/// zůstalo `tz.local` = UTC (diagnostika „tz=UTC", časy `zonedSchedule`).
/// Načtená databáze ⇒ nic (stejná kontrola jako `libre_link_up_glucose_parser`).
/// ⛔ Nehází (chyba ⇒ volající má vlastní `try`).
void zajistiDatabaziPasem() {
  if (tz.timeZoneDatabase.locations.isEmpty) {
    tzdata.initializeTimeZones();
  }
}

/// RUN4-TZ: rozdíl místních hodin `na − z` v minutách v okamžiku [ted].
/// Null, když některé pásmo databáze balíčku `timezone` nezná. ⛔ Nehází.
int? posunPasemMinut(String z, String na, DateTime ted) {
  try {
    zajistiDatabaziPasem();
    final utc = ted.toUtc();
    final odkud = tz.TZDateTime.from(utc, tz.getLocation(z)).timeZoneOffset;
    final kam = tz.TZDateTime.from(utc, tz.getLocation(na)).timeZoneOffset;
    return (kam - odkud).inMinutes;
  } catch (_) {
    return null;
  }
}

/// ⭐ RUN5-NAL N-1 (K-R5-5, majitel 31. 10. 2026 „udělat hned"): mají pásma
/// [z] a [na] stejný posun od UTC v okamžiku [ted] I v polovině ledna I
/// v polovině července (rok [ted], poledne UTC — mimo přechody času)?
/// Např. `Europe/Prague` × `Europe/Bratislava` = ano (jiný jen NÁZEV — po
/// přechodu na skutečné id z Androidu, TZ-N5). Pak se pásmo uloží a pošle
/// na server potichu, ⛔ bez falešného dialogu „pásmo se změnilo … 0 h".
/// Neznámý název / chyba ⇒ `false` (radši upozornit než mlčet). ⛔ Nehází.
bool pasmaSeStejnymPosunem(String z, String na, DateTime ted) {
  try {
    zajistiDatabaziPasem();
    final odkud = tz.getLocation(z);
    final kam = tz.getLocation(na);
    final utc = ted.toUtc();
    final okamziky = <DateTime>[
      utc,
      DateTime.utc(utc.year, 1, 15, 12),
      DateTime.utc(utc.year, 7, 15, 12),
    ];
    for (final o in okamziky) {
      final a = tz.TZDateTime.from(o, odkud).timeZoneOffset;
      final b = tz.TZDateTime.from(o, kam).timeZoneOffset;
      if (a != b) return false;
    }
    return true;
  } catch (_) {
    return false;
  }
}

/// RUN4-TZ: posun pro text upozornění — „+6 h", „-6 h", „+5:30 h", „0 h".
String formatujPosunPasma(int minut) {
  final znamenko = minut > 0 ? '+' : (minut < 0 ? '-' : '');
  final a = minut.abs();
  final h = a ~/ 60;
  final m = a % 60;
  return m == 0
      ? '$znamenko$h h'
      : '$znamenko$h:${m.toString().padLeft(2, '0')} h';
}

/// Výsledek jednoho pokusu o sync — hlavně pro testy a diagnostický log.
enum TimezoneSyncOutcome {
  /// Zóna odeslána a serverem potvrzena.
  sent,

  /// Zóna se od naposledy potvrzené neliší → ⛔ žádný request.
  unchanged,

  /// Návrat do popředí příliš brzy po předchozí kontrole → ⛔ ani detekce.
  throttled,

  /// Detekce zóny selhala → ⛔ neposílá se nic (server = Europe/Prague).
  detectionFailed,

  /// Uživatel není přihlášen → ⛔ request by skončil 401.
  notAuthenticated,

  /// Server odpověděl, ale hodnotu nepotvrdil (starý backend) → zkusí se příště.
  notConfirmed,

  /// Síť / server selhaly → jen log, zkusí se příště.
  failed,
}

/// N7 fix (2026-06-17) + P-04 (2026-07): IANA zóna zařízení podle OTISKU
/// OFFSETU. Porovná offset OS a kandidátní zóny ve 3 okamžicích (teď +
/// polovina ledna + polovina července v poledne — bezpečně mimo všechny DST
/// přechody kdekoli na světě). Tím se odliší zóny se stejným zimním, ale
/// jiným letním časem. Preferuje Europe/Prague (CZ uživatel): pro pražského
/// uživatele otisk sedí a NIC se nemění.
///
/// `setLocal`: nastavit i `tz.local` (pro `zonedSchedule` připomínek —
/// denní dávka, tlak, náplň, pizza vystřelí ve správný „nástěnný" čas).
/// Vrací null, když nic nesedí (a při `setLocal` nastaví UTC — definovaný
/// stav místo výjimky z `tz.local`). ⛔ Nikdy nevyhazuje.
/// ⭐ RUN5-NAL TZ-N5 (31. 10. 2026): [nativni] = pásmo, které hlásí Android
/// (`TimeZone.getDefault()`, kanál `com.glucobite/util` → `timeZoneId`).
/// Je-li v databázi `timezone` a sedí-li s otiskem offsetu NEBO s offsetem,
/// který Android hlásí, použije se ONO — dřív otisk vrátil první zónu se
/// stejnými pravidly (New York ⇒ `America/Detroit`). Bez něj (testy, iOS,
/// starší build) beze změny otisk. Výchozí = naposledy načtené
/// [posledniNativniPasmo].
String? detectIanaTimeZone({
  DateTime? now,
  bool setLocal = true,
  NativniPasmo? nativni,
}) {
  try {
    zajistiDatabaziPasem();
    final t = now ?? DateTime.now();
    final hlasene = nativni ?? posledniNativniPasmo;
    final probes = <DateTime>[
      t,
      DateTime(t.year, 1, 15, 12),
      DateTime(t.year, 7, 15, 12),
    ];
    final deviceOffsets =
        probes.map((p) => p.timeZoneOffset).toList(growable: false);

    bool matchesDevice(tz.Location loc) {
      for (var i = 0; i < probes.length; i++) {
        final p = probes[i];
        // Stejný „nástěnný" okamžik v kandidátní zóně → offset platný tehdy.
        final candidate = tz.TZDateTime(loc, p.year, p.month, p.day, p.hour);
        if (candidate.timeZoneOffset != deviceOffsets[i]) return false;
      }
      return true;
    }

    // ⭐ TZ-N5 / TZ-N6: skutečné IANA id z Androidu. Druhá podmínka
    // (offset hlášený Androidem) platí i tehdy, když Dart po změně pásma za
    // běhu drží starý posun procesu (TZ-N6) — Android ho zná hned.
    if (hlasene != null && hlasene.id.isNotEmpty) {
      try {
        final loc = tz.getLocation(hlasene.id);
        final offsetZony =
            tz.TZDateTime.from(t.toUtc(), loc).timeZoneOffset.inMinutes;
        if (matchesDevice(loc) || offsetZony == hlasene.offsetMinut) {
          if (setLocal) tz.setLocalLocation(loc);
          return loc.name;
        }
      } catch (_) {
        // neznámé id (starší databáze) ⇒ otisk níž
      }
    }
    // Preferované zóny (CZ/SK uživatel) — když otisk sedí, použij rovnou.
    for (final name in const ['Europe/Prague', 'Europe/Bratislava']) {
      try {
        final loc = tz.getLocation(name);
        if (matchesDevice(loc)) {
          if (setLocal) tz.setLocalLocation(loc);
          return name;
        }
      } catch (_) {
        // zóna nenalezena — zkus další
      }
    }
    // Jinak PRVNÍ zóna se shodným otiskem (zóny se shodnými pravidly —
    // např. Berlin/Vienna — jsou pro výpočty ekvivalentní).
    for (final loc in tz.timeZoneDatabase.locations.values) {
      try {
        if (matchesDevice(loc)) {
          if (setLocal) tz.setLocalLocation(loc);
          return loc.name;
        }
      } catch (_) {
        // ignoruj a pokračuj
      }
    }
    if (setLocal) tz.setLocalLocation(tz.UTC);
    debugPrint('[tz] offset nenalezen, fallback UTC');
    return null;
  } catch (e) {
    debugPrint('[tz] detekce zóny selhala: $e');
    return null;
  }
}

/// ⭐ RUN5-NAL TZ-N5 / TZ-N6: pásmo, jak ho hlásí Android.
@immutable
class NativniPasmo {
  const NativniPasmo({required this.id, required this.offsetMinut});

  /// IANA id (`America/New_York`).
  final String id;

  /// Aktuální posun od UTC v minutách (podle Androidu).
  final int offsetMinut;
}

/// Naposledy načtené pásmo z Androidu (null = nenačteno / není k dispozici).
NativniPasmo? posledniNativniPasmo;

/// Načte pásmo z Androidu a uloží ho do [posledniNativniPasmo].
/// ⛔ Nikdy nehází (test / iOS / starší build bez metody ⇒ null).
Future<NativniPasmo?> nactiNativniPasmo() async {
  try {
    final raw = await const MethodChannel('com.glucobite/util')
        .invokeMapMethod<String, Object?>('timeZoneId');
    final id = raw?['id'];
    final offsetMs = raw?['offsetMs'];
    if (id is! String || id.isEmpty || offsetMs is! num) return null;
    final p = NativniPasmo(id: id, offsetMinut: offsetMs.toInt() ~/ 60000);
    posledniNativniPasmo = p;
    return p;
  } catch (e) {
    debugPrint('[tz] pásmo z Androidu nenačteno: $e');
    return null;
  }
}

/// ⭐ TZ-N6: Dart drží posun pásma z doby spuštění procesu — po změně pásma
/// za běhu ukazuje appka časy ve STARÉM pásmu, dokud se nespustí znovu.
/// `true` = Android hlásí jiný posun než Dart ⇒ dialog poradí restart.
bool hodinyAplikaceVeStaremPasmu({DateTime? now}) {
  final p = posledniNativniPasmo;
  if (p == null) return false;
  return p.offsetMinut != (now ?? DateTime.now()).timeZoneOffset.inMinutes;
}

class TimezoneSyncService {
  /// Produkční instance (závislosti z DI, skutečná detekce, skutečný čas).
  TimezoneSyncService.production()
      : this(
          detect: () => detectIanaTimeZone(),
          nactiNativni: nactiNativniPasmo,
          updateProfile: (fields) =>
              GetIt.instance<ProfileRepository>().updateProfile(fields),
          isAuthenticated: () =>
              GetIt.instance<AuthRepository>().isAuthenticated,
        );

  /// Testovatelný konstruktor — všechno, co sahá na svět, jde dovnitř.
  TimezoneSyncService({
    required String? Function() detect,
    required Future<Map<String, dynamic>> Function(Map<String, dynamic> fields)
        updateProfile,
    required Future<bool> Function() isAuthenticated,
    DateTime Function()? now,
    this.resumeCheckInterval = const Duration(minutes: 5),
    Future<NativniPasmo?> Function()? nactiNativni,
  })  : _detect = detect,
        _nactiNativni = nactiNativni,
        _updateProfile = updateProfile,
        _isAuthenticated = isAuthenticated,
        _now = now ?? DateTime.now;

  static TimezoneSyncService? _instance;

  /// Sdílená instance pro `main.dart` a `MainScaffold`.
  static TimezoneSyncService get instance =>
      _instance ??= TimezoneSyncService.production();

  /// Jen pro testy: podstrčit instanci (null = zpět na produkční).
  @visibleForTesting
  static void overrideInstance(TimezoneSyncService? value) =>
      _instance = value;

  final String? Function() _detect;

  /// ⭐ TZ-N5 / TZ-N6: načtení pásma z Androidu (null = jen otisk).
  final Future<NativniPasmo?> Function()? _nactiNativni;

  /// Id pásma z Androidu při poslední kontrole (TZ-N6: změna ⇒ bez brzdy).
  String? _posledniNativniId;

  /// ⛔ Nikdy nehází. Vrací id z Androidu (nebo null).
  Future<String?> _obnovNativni() async {
    final f = _nactiNativni;
    if (f == null) return null;
    try {
      return (await f())?.id;
    } catch (e) {
      debugPrint('[tz] pásmo z Androidu (fail-open): $e');
      return null;
    }
  }

  final Future<Map<String, dynamic>> Function(Map<String, dynamic>)
      _updateProfile;
  final Future<bool> Function() _isAuthenticated;
  final DateTime Function() _now;

  /// ⭐ Brzda: minimální rozestup mezi dvěma kontrolami při návratu do
  /// popředí. Přepínání appek každých pár sekund ⇒ ani detekce, ⛔ natož síť.
  final Duration resumeCheckInterval;

  /// Naposledy DETEKOVANÁ zóna (start nebo poslední návrat). Null = detekce
  /// selhala / ještě neběžela.
  String? get detectedTimeZone => _detected;
  String? _detected;

  DateTime? _lastResumeCheck;

  /// RUN4-TZ: čekající upozornění na změnu pásma (null = nic). Poslouchá
  /// `MainScaffold` a ukáže dialog. Statické jako
  /// `NotificationCenter.pendingOpenSignal` — přežije výměnu instance v testu.
  static final ValueNotifier<ZmenaPasma?> cekajiciZmena =
      ValueNotifier<ZmenaPasma?>(null);

  /// RUN4-TZ: načte čekající upozornění z SharedPreferences (appka mohla být
  /// mezi zjištěním změny a zobrazením zabitá). ⛔ Nikdy nehází.
  Future<ZmenaPasma?> nactiCekajiciZmenu() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final z = prefs.getString(kTzZmenaCekajiciZKey);
      final na = prefs.getString(kTzZmenaCekajiciNaKey);
      if (z == null || z.isEmpty || na == null || na.isEmpty) return null;
      // ⭐ N-1 (K-R5-5): uložené „upozornění" na pásmo se stejným posunem
      // (Praha → Bratislava) je falešný poplach ⇒ smazat, ⛔ neukazovat.
      if (pasmaSeStejnymPosunem(z, na, _now())) {
        await _zrusCekajici(prefs);
        return null;
      }
      final zmena =
          ZmenaPasma(z: z, na: na, posunMinut: posunPasemMinut(z, na, _now()));
      cekajiciZmena.value = zmena;
      return zmena;
    } catch (e) {
      debugPrint('[tz] ⚠️ načtení upozornění na pásmo selhalo: $e');
      return null;
    }
  }

  /// RUN4-TZ: uživatel upozornění potvrdil („Rozumím") ⇒ smazat čekající a
  /// zapamatovat si, pro které pásmo (stejná změna se ⛔ neukáže znovu).
  /// ⛔ Nikdy nehází; ⛔ nemění žádný poměr ani nastavení dávky.
  Future<void> potvrdUpozorneni() async {
    final na = cekajiciZmena.value?.na;
    cekajiciZmena.value = null;
    try {
      final prefs = await SharedPreferences.getInstance();
      final ulozeneNa = prefs.getString(kTzZmenaCekajiciNaKey);
      final potvrzeno = na ?? ulozeneNa;
      if (potvrzeno != null && potvrzeno.isNotEmpty) {
        await prefs.setString(kTzZmenaPotvrzenoNaKey, potvrzeno);
      }
      await prefs.remove(kTzZmenaCekajiciZKey);
      await prefs.remove(kTzZmenaCekajiciNaKey);
    } catch (e) {
      debugPrint('[tz] ⚠️ potvrzení upozornění na pásmo selhalo: $e');
    }
  }

  /// ⭐ N-1 (K-R5-5): smaž čekající upozornění (pásmo telefonu počítá stejně
  /// jako pásmo serveru). ⛔ Nikdy nehází.
  Future<void> _zrusCekajici(SharedPreferences prefs) async {
    try {
      if (prefs.getString(kTzZmenaCekajiciNaKey) != null ||
          prefs.getString(kTzZmenaCekajiciZKey) != null) {
        await prefs.remove(kTzZmenaCekajiciZKey);
        await prefs.remove(kTzZmenaCekajiciNaKey);
      }
      cekajiciZmena.value = null;
    } catch (e) {
      debugPrint('[tz] ⚠️ zrušení upozornění na pásmo selhalo: $e');
    }
  }

  /// RUN4-TZ: zapiš čekající upozornění „pásmo [z] → [na]". Přeskočí, když
  /// uživatel přesně tuhle změnu už potvrdil, nebo když už čeká stejná.
  Future<void> _zaznamenejZmenu(
    SharedPreferences prefs,
    String z,
    String na,
  ) async {
    try {
      if (prefs.getString(kTzZmenaPotvrzenoNaKey) == na &&
          prefs.getString(kTzZmenaCekajiciNaKey) == null) {
        return; // tuhle změnu už člověk viděl a potvrdil
      }
      final dosavadniZ = prefs.getString(kTzZmenaCekajiciZKey);
      // Čeká-li ještě nepotvrzená změna (Praha → NY) a přijde další
      // (NY → Londýn) dřív, než server NY potvrdil, „odkud" zůstává to,
      // podle čeho server pořád počítá (= potvrzené [z]).
      if (dosavadniZ == z && prefs.getString(kTzZmenaCekajiciNaKey) == na) {
        cekajiciZmena.value ??=
            ZmenaPasma(z: z, na: na, posunMinut: posunPasemMinut(z, na, _now()));
        return;
      }
      await prefs.setString(kTzZmenaCekajiciZKey, z);
      await prefs.setString(kTzZmenaCekajiciNaKey, na);
      cekajiciZmena.value =
          ZmenaPasma(z: z, na: na, posunMinut: posunPasemMinut(z, na, _now()));
      debugPrint('[tz] upozornění na změnu pásma: $z → $na');
    } catch (e) {
      debugPrint('[tz] ⚠️ zápis upozornění na pásmo selhal: $e');
    }
  }

  /// Start appky: detekuj (a nastav `tz.local`), nic neposílej — auth ještě
  /// není. Volá se z `main()` PŘED čímkoli, co plánuje notifikace.
  void initAtStartup() {
    _detected = _detect();
  }

  /// Po přihlášení při startu: pošli zónu, pokud se liší od naposledy
  /// potvrzené. Chování z `main.dart` beze změny.
  ///
  /// ⭐ TZ-N5: nejdřív pásmo z Androidu (skutečné město), pak znovu detekce.
  Future<TimezoneSyncOutcome> syncAtStartup() async {
    final nativni = await _obnovNativni();
    if (nativni != null) {
      _posledniNativniId = nativni;
      _detected = _detect() ?? _detected;
    }
    return _sync(_detected);
  }

  /// Návrat appky do popředí: znovu detekuj a pošli JEN při skutečné změně,
  /// nejdřív po [resumeCheckInterval] od poslední kontroly.
  Future<TimezoneSyncOutcome> syncOnResume() async {
    try {
      final now = _now();
      final last = _lastResumeCheck;
      // ⭐ TZ-N6 (31. 10. 2026): Android hlásí jiné pásmo než při minulé
      // kontrole ⇒ ⛔ žádná brzda (změna pásma za běhu se dřív projevila až
      // po novém spuštění appky). Dotaz na Android je lokální, bez sítě.
      final nativni = await _obnovNativni();
      final zmenaNativni = nativni != null &&
          _posledniNativniId != null &&
          nativni != _posledniNativniId;
      if (nativni != null) _posledniNativniId = nativni;
      if (!zmenaNativni &&
          last != null &&
          now.difference(last) < resumeCheckInterval) {
        return TimezoneSyncOutcome.throttled;
      }
      _lastResumeCheck = now;
      final fresh = _detect();
      if (fresh != null && fresh != _detected) {
        debugPrint('[tz] zóna zařízení se změnila: $_detected → $fresh');
      }
      _detected = fresh;
      return await _sync(fresh);
    } catch (e) {
      // ⛔ Návrat do popředí nesmí kvůli zóně nikdy spadnout.
      debugPrint('[tz] ⚠️ sync při návratu selhal (non-critical): $e');
      return TimezoneSyncOutcome.failed;
    }
  }

  Future<TimezoneSyncOutcome> _sync(String? tzName) async {
    try {
      if (tzName == null || tzName.isEmpty) {
        return TimezoneSyncOutcome.detectionFailed; // → server = Praha
      }
      final prefs = await SharedPreferences.getInstance();
      final alreadySynced = prefs.getString(kProfileTimezoneSyncedKey);
      // AUD8-006: kanonická zóna pro NAIVNÍ Abbott timestampy = ta, kterou má
      // SERVER (počítá s ní `libre_link_up_poller._user_tz`). Zapisujeme JEN
      // hodnotu potvrzenou serverem — nikdy jen „co si myslí telefon" — aby
      // obě strany vyrobily týž epoch, a tím týž `idempotency_key`.
      if (alreadySynced != null && alreadySynced.isNotEmpty) {
        await prefs.setString(PrefKeys.cgmLibreTimezone, alreadySynced);
      }
      if (alreadySynced == tzName) {
        // RUN4-TZ: telefon je zpátky v pásmu, podle kterého server počítá,
        // dřív než se změna stihla potvrdit ⇒ čekající upozornění už neplatí.
        final cekaNa = prefs.getString(kTzZmenaCekajiciNaKey);
        if (cekaNa != null && cekaNa != tzName) {
          await prefs.remove(kTzZmenaCekajiciZKey);
          await prefs.remove(kTzZmenaCekajiciNaKey);
          cekajiciZmena.value = null;
        }
        return TimezoneSyncOutcome.unchanged; // ⛔ žádný request navíc
      }
      // RUN4-TZ: pásmo telefonu ≠ pásmo, podle kterého server dosud počítal
      // ⇒ upozornit (i když je uživatel zrovna offline / nepřihlášený — tělo
      // se posunulo tak jako tak). Úplně první sync (nic potvrzeného) ⛔ není
      // „změna" — registrace už posílá pásmo telefonu.
      if (alreadySynced != null && alreadySynced.isNotEmpty) {
        if (pasmaSeStejnymPosunem(alreadySynced, tzName, _now())) {
          // ⭐ N-1 (K-R5-5): jiný jen název, posun stejný teď, v lednu i
          // v červenci (Praha → Bratislava) ⇒ potichu, ⛔ žádný dialog.
          // Čekající upozornění už neplatí — telefon počítá stejně jako
          // server (obdoba návratu do pásma serveru výše).
          await _zrusCekajici(prefs);
        } else {
          await _zaznamenejZmenu(prefs, alreadySynced, tzName);
        }
      }
      if (!await _isAuthenticated()) {
        return TimezoneSyncOutcome.notAuthenticated;
      }
      final updated = await _updateProfile({'timezone': tzName});
      // Server vrací uloženou hodnotu v poli `timezone` — potvrzení zápisu.
      // (Starší backend bez P-04 pole ignoruje → nepotvrdí se → retry příště.)
      final serverTz = updated['timezone'] as String?;
      if (serverTz != null && serverTz.isNotEmpty) {
        // I když se server rozhodl jinak (jiná/normalizovaná hodnota), řídíme
        // se JEHO pravdou — jinak by se klíče zase rozešly.
        await prefs.setString(PrefKeys.cgmLibreTimezone, serverTz);
      }
      if (serverTz == tzName) {
        await prefs.setString(kProfileTimezoneSyncedKey, tzName);
        debugPrint('[tz] profile timezone synced: $tzName');
        return TimezoneSyncOutcome.sent;
      }
      return TimezoneSyncOutcome.notConfirmed;
    } catch (e) {
      debugPrint('[tz] ⚠️ profile timezone sync failed (non-critical): $e');
      return TimezoneSyncOutcome.failed;
    }
  }
}
