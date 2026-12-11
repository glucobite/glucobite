/// ════════════════════════════════════════════════════════════════════════
/// 📱 Pole „Server" — logika změny serveru (vlna „Tvůj server", 27. 10. 2026,
/// VV-B1 + pojistka Q3 / K-VLNA-2). Čistá, testovatelná bez widgetů.
///
/// Pořadí kroků je ZÁMĚRNÉ:
///   1. normalizace adresy (⛔ cesta, ⛔ lomítko na konci);
///   2. release smí jen `https://` (⛔ zkušební adresy, N2);
///   3. ⭐ POJISTKA Q3: neodeslané záznamy ⇒ změna ODMÍTNUTA, nic se
///      nezapíše ani nesmaže — PŘED jakýmkoli síťovým voláním;
///   4. ověření `GET /api/v1/version-info` (⇒ „neběží tu GlucoBite");
///   5. teprve pak uložení (`ServerConfig.ulozOrigin` + zrcadlo izolátu).
/// Úklid „jako čerstvý telefon" proběhne při PŘIHLÁŠENÍ k novému serveru
/// (`AuthRepositoryImpl._reconcileAccount`, identita = server + id).
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/data/local/app_database.dart';

/// Jak dopadl pokus o změnu serveru.
enum StavZmenyServeru {
  /// Uloženo (nový server ověřen).
  ok,

  /// Stejná adresa jako teď — nic se nemění.
  bezeZmeny,

  /// Vstup není adresa serveru.
  neplatna,

  /// Adresa není povolená (release smí jen https).
  nepovolena,

  /// ⭐ Q3: v telefonu leží neodeslané záznamy ⇒ odmítnuto, nic smazáno.
  neodeslane,

  /// Na adrese neběží GlucoBite server.
  neniGlucoBite,

  /// Server neodpověděl (síť, certifikát).
  nedostupny,
}

/// Výsledek [zmenServer].
@immutable
class VysledekZmenyServeru {
  const VysledekZmenyServeru(this.stav, {this.origin, this.pocet});

  final StavZmenyServeru stav;

  /// Normalizovaná cílová adresa (když šla normalizovat).
  final String? origin;

  /// Neodeslané záznamy (jen u [StavZmenyServeru.neodeslane]).
  final PocetNeodeslanych? pocet;
}

/// Ověření adresy (v produkci [ServerConfig.overServer]).
typedef OverServer = Future<({OvereniServeru stav, VersionInfoModuly moduly})>
    Function(String origin);

/// ⭐ Změň server — jen když je appka ODHLÁŠENÁ (pole je jen na
/// přihlašovací obrazovce). [pocitej] = `AppDatabase.pocetNeodeslanych`.
Future<VysledekZmenyServeru> zmenServer(
  String vstup, {
  required Future<PocetNeodeslanych> Function() pocitej,
  OverServer? over,
  SharedPreferences? prefs,
  bool ladici = kDebugMode,
}) async {
  final origin = normalizujOrigin(vstup);
  if (origin == null) {
    return const VysledekZmenyServeru(StavZmenyServeru.neplatna);
  }
  if (!jePovolenyUzivatelskyOrigin(origin, ladici: ladici)) {
    return VysledekZmenyServeru(StavZmenyServeru.nepovolena, origin: origin);
  }
  if (origin == ServerConfig.origin) {
    return VysledekZmenyServeru(StavZmenyServeru.bezeZmeny, origin: origin);
  }
  // ⭐ Q3 — PŘED sítí i zápisem. Chyba počítání ⇒ radši odmítnout (DK11).
  PocetNeodeslanych pocet;
  try {
    pocet = await pocitej();
  } catch (e) {
    debugPrint('[ServerPole] pocet neodeslanych selhal: $e');
    pocet = const PocetNeodeslanych(
      podleDruhu: <String, int>{},
      fronta: <String, int>{'?': 1},
      fotky: 0,
      telemetrie: 0,
    );
  }
  if (pocet.blokuje) {
    return VysledekZmenyServeru(
      StavZmenyServeru.neodeslane,
      origin: origin,
      pocet: pocet,
    );
  }
  final overeni = await (over ?? ServerConfig.overServer)(origin);
  switch (overeni.stav) {
    case OvereniServeru.neniGlucoBite:
      return VysledekZmenyServeru(
        StavZmenyServeru.neniGlucoBite,
        origin: origin,
      );
    case OvereniServeru.nedostupny:
      return VysledekZmenyServeru(StavZmenyServeru.nedostupny, origin: origin);
    case OvereniServeru.ok:
      break;
  }
  await ServerConfig.ulozOrigin(origin, prefs: prefs);
  ServerConfig.moduly.value = overeni.moduly;
  debugPrint('[ServerPole] server zmenen (otisk ${otiskOriginu(origin)})');
  return VysledekZmenyServeru(StavZmenyServeru.ok, origin: origin);
}

/// ⭐ §3.7 (c4): smí se zahodit? Jen po přesném opsání slova (bez ohledu na
/// mezery okolo a velikost písmen). Vzor smazání účtu.
const String kSlovoZahodit = 'ZAHODIT';

bool slovoZahoditOpsano(String vstup) =>
    vstup.trim().toUpperCase() == kSlovoZahodit;

/// VV-B11: ukázat odkaz „Vytvořit účet"? Build flag A server (modul
/// `registration`). Starší server bez `modules` (`null`) ⇒ jako dnes.
/// ⭐ VV-R1 B (29. 10. 2026): server s pozvánkami domácnosti
/// (`household_invites`) registraci s kódem pustí vždy (a první účet na
/// prázdném serveru je správce) ⇒ odkaz ukázat, i když je `registration`
/// vypnutá — jinak by pozvaný neměl kam kód zadat.
bool ukazatRegistraci({
  required bool flagBuildu,
  required bool? registraceNaServeru,
  bool? pozvankyNaServeru,
}) =>
    flagBuildu &&
    (registraceNaServeru != false || pozvankyNaServeru == true);

// ─── 📷 RUN8 A19 / VV-B12 (5. 11. 2026): QR párování serveru ─────────────

/// Výsledek čtení QR kódu s adresou serveru ([adresaServeruZQr]).
enum StavQrServeru {
  /// Platná adresa serveru (jen `https://host[:port]`).
  ok,

  /// V QR není adresa serveru (text, EAN, jiné schéma, víc řádků…).
  neniAdresa,

  /// Adresa nese cestu, parametry, kotvu nebo jméno a heslo ⇒ ⛔ (v QR
  /// nesmí být žádné tajemství; appka si nic „navíc“ nevezme).
  tajemstviNeboCesta,

  /// Adresa, kterou appka nepovolí (release jen `https://`, N2).
  nepovolena,
}

/// Nejdelší text QR, který se bere jako adresa (ochrana proti nesmyslům).
const int kMaxDelkaQrServeru = 253;

/// ⭐ VV-B12: z textu naskenovaného QR kódu udělá adresu serveru — nebo
/// řekne, proč ne. ⛔ Nic neukládá (o uložení rozhodne člověk potvrzením
/// a pak běžné „Uložit“ přes [zmenServer] — ověření serveru i pojistka
/// neodeslaných záznamů beze změny).
({StavQrServeru stav, String? origin}) adresaServeruZQr(
  String? text, {
  bool ladici = kDebugMode,
}) {
  final t = text?.trim() ?? '';
  if (t.isEmpty ||
      t.length > kMaxDelkaQrServeru ||
      t.contains(RegExp(r'\s'))) {
    return (stav: StavQrServeru.neniAdresa, origin: null);
  }
  final Uri uri;
  try {
    uri = Uri.parse(t);
  } catch (_) {
    return (stav: StavQrServeru.neniAdresa, origin: null);
  }
  final schema = uri.scheme.toLowerCase();
  if ((schema != 'https' && schema != 'http') || uri.host.isEmpty) {
    return (stav: StavQrServeru.neniAdresa, origin: null);
  }
  if (uri.userInfo.isNotEmpty ||
      uri.hasQuery ||
      uri.hasFragment ||
      (uri.path.isNotEmpty && uri.path != '/')) {
    return (stav: StavQrServeru.tajemstviNeboCesta, origin: null);
  }
  final origin = normalizujOrigin(t);
  if (origin == null) {
    return (stav: StavQrServeru.neniAdresa, origin: null);
  }
  if (!jePovolenyUzivatelskyOrigin(origin, ladici: ladici)) {
    return (stav: StavQrServeru.nepovolena, origin: null);
  }
  return (stav: StavQrServeru.ok, origin: origin);
}
