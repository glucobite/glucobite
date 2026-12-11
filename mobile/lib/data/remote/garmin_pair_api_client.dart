// Widget v2 (2026-08): párování hodinek Garmin PÁROVACÍM KÓDEM.
//
// ⭐ SMĚR PÁROVÁNÍ SE OTOČIL (2026-08-27, migrace 0077)
// -----------------------------------------------------
// Dřív: appka vydala kód (`POST /garmin-ciq/pair-code`) a uživatel ho zadal
// v *App Settings* widgetu v Garmin Connect Mobile. To u **sideloadované**
// Connect IQ aplikace vůbec nejde — nepublikovaná appka se v Garmin Connect
// Mobile neobjeví, takže žádné App Settings nemá a kód není kam zadat.
//
// Teď (stejný model jako párování televize):
//   1. hodinky si vyžádají kód (`/pair-init`) a zobrazí ho na displeji,
//   2. uživatel ho opíše V TÉHLE APPCE,
//   3. appka se zeptá, S ČÍM se páruje (`/pair-lookup`) — ⛔ JEN ČTE,
//   4. uživatel v dialogu potvrdí model → appka párování dokončí
//      (`/pair-confirm`) — teprve tohle sváže hodinky s účtem,
//   5. hodinky si doptáváním vyzvednou device token (`/pair-poll`).
//
// ⭐ PROČ DVA KROKY A NE JEDEN (2026-08-27, druhá vlna) — `/pair-claim`
//    vracel model hodinek A ZÁROVEŇ kód rovnou svázal s účtem. Appka ale model
//    potřebuje právě k tomu, aby se zeptala, takže se ptala AŽ POTOM, co bylo
//    hotovo: „Zrušit" v dialogu neodvolalo nic a jediná obrana proti
//    podstrčenému kódu byla kosmetická. Server ten endpoint proto ZRUŠIL
//    (volání by skončilo 404).
//    ⛔ Slučovat [GarminPairApiClient.lookupPairCode] a
//    [GarminPairApiClient.confirmPairCode] zpátky do jednoho volání znamená
//    tuhle díru vrátit. Ne.
//
// ⛔ Párovací kód se NIKDY nesmí zalogovat ani poslat do telemetrie. Po dobu
//    své platnosti (5 minut) je to jednorázový přihlašovací údaj k účtu —
//    server ho proto drží jen jako SHA-256 hash. Totéž platí pro `pairing_id`
//    z lookupu: drží se JEN v paměti mezi lookupem a confirmem.
import 'package:dio/dio.dart';

/// Abeceda párovacího kódu.
///
/// ⛔ MUSÍ SEDĚT s `CODE_ALPHABET` v `backend/services/garmin_pair_service.py`.
/// Vypadlé jsou **oba** znaky z každé matoucí dvojice — `0`/`O` i `1`/`I`/`L`.
/// Zbývá 23 písmen + 8 číslic = 31 znaků.
///
/// ⚠️ DŮSLEDEK PRO OPRAVU PŘEKLEPŮ: protože v kódu nikdy není ANI `0`, ANI
/// `O` (a stejně tak ani `1`/`I`/`L`), nedá se „opravit `O` na `0`" — obojí
/// je mimo abecedu a není na co mapovat. Jediná bezpečná pomoc uživateli je
/// takový znak do pole vůbec nepustit (viz `GarminPairCodeInputFormatter`
/// v `garmin_pair_page.dart`), místo aby na něj obrazovka nadávala.
const String kGarminPairAlphabet = 'ABCDEFGHJKMNPQRSTUVWXYZ23456789';

/// Délka kódu bez oddělovače (`CODE_LENGTH` na serveru).
const int kGarminPairCodeLength = 8;

/// Po kolika znacích se do zobrazení vkládá pomlčka (`CODE_GROUP`).
const int kGarminPairCodeGroup = 4;

/// Očisti ručně opsaný kód na tvar, ze kterého se počítá hash na serveru.
///
/// Velká písmena + jen znaky z [kGarminPairAlphabet] + strop na
/// [kGarminPairCodeLength]. Pomlčky, mezery i cokoli jiného vypadne, takže
/// „k7m4-p2xq", „K7M4 P2XQ" i „K7M4P2XQ" dají totéž.
///
/// ⚠️ Zahazování znaků mimo abecedu je ZÁMĚRNĚ jinde než na serveru:
/// `normalize_code` v Pythonu je nechává být (aby dva různé kódy po očištění
/// nesplynuly). Tady jde o vstupní pole, kde uživatel takový znak nemůže
/// zadat správně — nikdy v kódu není. Na drát se posílá až výsledek téhle
/// funkce, takže se obě strany shodnou.
String sanitizeGarminPairCode(String raw) {
  final out = StringBuffer();
  for (final ch in raw.toUpperCase().split('')) {
    if (!kGarminPairAlphabet.contains(ch)) continue;
    out.write(ch);
    if (out.length >= kGarminPairCodeLength) break;
  }
  return out.toString();
}

/// `K7M4P2XQ` → `K7M4-P2XQ` (jen pro zobrazení).
///
/// Pomlčka se přidává až od pátého znaku — kdyby se lepila hned po čtvrtém,
/// backspace by ji smazal a formátovač by ji vrátil zpět, takže by se pole
/// nedalo mazat.
String formatGarminPairCode(String bare) {
  if (bare.length <= kGarminPairCodeGroup) return bare;
  return '${bare.substring(0, kGarminPairCodeGroup)}-'
      '${bare.substring(kGarminPairCodeGroup)}';
}

/// Čitelné názvy modelů hodinek podle Connect IQ product id.
///
/// ⚠️ REALITA: widget posílá `System.getDeviceSettings().partNumber` (např.
/// „006-B4115-00"), protože Connect IQ marketingové jméno („venusq2")
/// nevystavuje — viz `garmin-widget/.../GlucoBitePairing.mc`. Tahle mapa tedy
/// v praxi často NEsedne a ukáže se syrová hodnota. To je správně:
/// ⛔ nikdy nepsat „neznámé zařízení" — uživatel musí vidět přesně to, co mu
/// server vrátil, jinak nemá podle čeho poznat podstrčené cizí hodinky.
const Map<String, String> _kGarminModelLabels = {
  'venusq2': 'Venu Sq 2',
  'venusq2music': 'Venu Sq 2 Music',
  'venusq': 'Venu Sq',
  'venu2': 'Venu 2',
  'venu3': 'Venu 3',
  'fenix8': 'fēnix 8',
  'fenix7': 'fēnix 7',
  'fenix6': 'fēnix 6',
  'vivoactive5': 'vívoactive 5',
  'vivoactive4': 'vívoactive 4',
  'forerunner965': 'Forerunner 965',
  'forerunner265': 'Forerunner 265',
  // ── T1-25 (T2-A, 30. 9. 2026): ČÍSLA DÍLŮ (`partNumber`) → název ──
  // Tester viděl při párování „006-B…" místo názvu. Widget posílá
  // `System.getDeviceSettings().partNumber`. Čísla ⛔ NEJSOU odhad: jsou
  // z výstupu kompilátoru Connect IQ SDK pro 6 podporovaných produktů
  // (`garmin-widget/GlucoBiteWidget/bin/GlucoBiteWidget-<produkt>.prg.debug.xml`,
  // element `<deviceInfo partNumber=…>`, který SDK plní z `compiler.json`
  // zařízení; produkty viz `manifest.xml`).
  // ⚠️ Jiné varianty téhož modelu (např. asijské) mohou mít jiné číslo dílu
  // ⇒ ukáže se syrová hodnota (jako dřív, ⛔ nic se nevymýšlí).
  '006-b4115-00': 'Venu Sq 2', // venusq2
  '006-b4534-00': 'fēnix 8 43 mm', // fenix843mm
  '006-b4536-00': 'fēnix 8 47 mm', // fenix847mm
  '006-b4532-00': 'fēnix 8 47 mm Solar', // fenix8solar47mm
  '006-b4533-00': 'fēnix 8 51 mm Solar', // fenix8solar51mm
  '006-b4631-00': 'fēnix 8 Pro 47 mm', // fenix8pro47mm
};

/// Název modelu pro uživatele, nebo `null`, když hodinky žádný neposlaly.
///
/// * známé product id → marketingový název („venusq2" → „Venu Sq 2"),
/// * cokoli jiného → **syrová hodnota beze změny**,
/// * prázdno / `null` → `null`. ⛔ Volající to NESMÍ přejít mlčky: znamená to,
///   že se nedá ověřit, čemu uživatel dává přístup, a musí to být v dialogu
///   výslovně napsané.
String? garminModelLabel(String? raw) {
  final value = (raw ?? '').trim();
  if (value.isEmpty) return null;
  return _kGarminModelLabels[value.toLowerCase()] ?? value;
}

/// Klient pro párování hodinek: dotaz + potvrzení kódu + správa zařízení.
///
/// Cesty na serveru (ověřeno v `backend/routers/garmin_ciq.py`):
///   * `POST   /api/v1/garmin-ciq/pair-lookup`    → `routers/garmin_ciq.py`
///   * `POST   /api/v1/garmin-ciq/pair-confirm`   → `routers/garmin_ciq.py`
///   * `GET    /api/v1/auth/device-tokens`        → `routers/auth.py`
///   * `DELETE /api/v1/auth/device-tokens/{id}`   → `routers/auth.py`
class GarminPairApiClient {
  GarminPairApiClient({required this.dio});

  final Dio dio;

  static const _pairBase = '/api/v1/garmin-ciq';
  static const _devicesBase = '/api/v1/auth/device-tokens';

  /// Zeptá se, S ČÍM se appka chystá spárovat. ⛔ Na serveru NIC NEMĚNÍ.
  ///
  /// Dokud se nezavolá [confirmPairCode], párování na serveru neexistuje
  /// a hodinky si přes `/pair-poll` nemají co vyzvednout — proto „Zrušit"
  /// v dialogu opravdu nic nezanechá.
  ///
  /// Posílá se **očištěný osmiznakový tvar** ([sanitizeGarminPairCode]) —
  /// server si sice pomlčku i malá písmena umí srovnat sám, ale posílat něco,
  /// co si musí upravovat, znamená dvě různá „správná" znění téhož kódu.
  ///
  /// Chyby, na které volající MUSÍ reagovat vlastní hláškou:
  ///   * `400 invalid_code` — neexistuje / prošlý / už potvrzený. Server je
  ///     ZÁMĚRNĚ nerozlišuje, ať nejde hádáním zjistit, který kód existuje.
  ///     ⚠️ V těle je strojové `{"detail": "invalid_code"}`, takže se NESMÍ
  ///     slepě ukázat uživateli.
  ///   * `429` — vyčerpaný rozpočet pokusů (5 / 15 min na IP; kbelík
  ///     10 / 15 min na uživatele SDÍLÍ s `/pair-confirm`, takže rozdělení
  ///     na dva kroky prostor pro hádání nezvětšilo).
  ///
  /// ⛔ Kód se nikde neloguje.
  Future<GarminPairLookup> lookupPairCode(String code) async {
    final r = await dio.post<Map<String, dynamic>>(
      '$_pairBase/pair-lookup',
      data: <String, dynamic>{'code': sanitizeGarminPairCode(code)},
    );
    return GarminPairLookup.fromJson(r.data ?? const <String, dynamic>{});
  }

  /// Dokončí párování — teprve tohle sváže hodinky s účtem.
  ///
  /// ⛔ SMÍ SE ZAVOLAT AŽ POTÉ, co uživatel v potvrzovacím dialogu viděl model
  /// hodinek z [lookupPairCode] a schválil ho. Je to jediná obrana proti
  /// útoku podstrčeným kódem (viz `garmin_pair_page.dart`).
  ///
  /// [pairingId] je **neprůhledná spojka z lookupu téhož kódu** — server ji
  /// vyžaduje právě proto, aby párování nešlo dokončit „zkratkou" bez toho,
  /// aby appka model dostala. Appka ji jen přenese beze změny:
  /// ⛔ NEUKLÁDAT, NELOGOVAT, NEUKAZOVAT.
  ///
  /// Chyby:
  ///   * `400 invalid_code` — jedna hláška pro všechny důvody: neexistuje /
  ///     prošlý (**i když vypršel až mezi lookupem a confirmem — okno je jen
  ///     5 minut a uživatel mezitím čte dialog**) / už potvrzený / `pairing_id`
  ///     chybí nebo nesedí.
  ///   * `429` — vyčerpaný rozpočet pokusů.
  Future<GarminPairConfirmation> confirmPairCode(
    String code,
    String pairingId,
  ) async {
    final r = await dio.post<Map<String, dynamic>>(
      '$_pairBase/pair-confirm',
      data: <String, dynamic>{
        'code': sanitizeGarminPairCode(code),
        'pairing_id': pairingId,
      },
    );
    return GarminPairConfirmation.fromJson(
      r.data ?? const <String, dynamic>{},
    );
  }

  /// Seznam vydaných device tokenů (spárovaná zařízení).
  ///
  /// ⚠️ Obsahuje i odvolané — server je vrací záměrně, ať je vidět historie.
  /// Filtrování na „aktivní" je věc UI ([GarminDevice.isActive]).
  Future<List<GarminDevice>> listDevices() async {
    final r = await dio.get<List<dynamic>>(_devicesBase);
    final rows = r.data ?? const <dynamic>[];
    return rows
        .whereType<Map<dynamic, dynamic>>()
        .map((e) => GarminDevice.fromJson(e.cast<String, dynamic>()))
        .toList();
  }

  /// Odvolá device token → hodinky dostanou 401 a přestanou posílat data.
  Future<void> revokeDevice(int tokenId) async {
    await dio.delete<dynamic>('$_devicesBase/$tokenId');
  }
}

/// „Model hodinek se dá přečíst z odpovědi." Sdílí ho lookup i confirm — obě
/// odpovědi ho vrací a obě ho čtou stejně (prázdný řetězec ⇒ `null`).
String? _deviceModelFromJson(Map<String, dynamic> json) {
  final raw = json['device_model'];
  final value = raw is String ? raw.trim() : '';
  return value.isEmpty ? null : value;
}

/// Odpověď na `POST /garmin-ciq/pair-lookup` — ⛔ na serveru se NIC nezměnilo.
class GarminPairLookup {
  const GarminPairLookup({
    this.deviceModel,
    this.expiresInSeconds = 0,
    this.pairingId = '',
  });

  /// Model hodinek, které o kód požádaly — tak, jak ho poslaly ony.
  ///
  /// ⛔ TOHLE JE JEDINÁ OBRANA proti podstrčenému kódu a appka to MUSÍ
  /// uživateli ukázat, než párování dokončí (viz `garmin_pair_page.dart`).
  /// `null` = hodinky model neposlaly (starší build widgetu).
  final String? deviceModel;

  /// ZBÝVAJÍCÍ platnost kódu, ne celé TTL. Kód může vypršet mezi lookupem
  /// a confirmem — okno je 5 minut a uživatel mezitím čte dialog.
  final int expiresInSeconds;

  /// Neprůhledná spojka pro `/pair-confirm`.
  ///
  /// ⛔ NEUKLÁDAT (ani do Drift/preferencí), NELOGOVAT, NEUKAZOVAT. Drží se
  /// JEN v paměti mezi lookupem a potvrzením dialogu.
  final String pairingId;

  factory GarminPairLookup.fromJson(Map<String, dynamic> json) {
    final pairing = json['pairing_id'];
    return GarminPairLookup(
      deviceModel: _deviceModelFromJson(json),
      expiresInSeconds: (json['expires_in_seconds'] as num?)?.toInt() ?? 0,
      // Prázdno by na `/pair-confirm` skončilo 422 (server má min_length=1),
      // ne pádem tady — obrazovka to ukáže jako běžnou chybu párování.
      pairingId: pairing is String ? pairing : '',
    );
  }

  /// Název pro uživatele, nebo `null`, když hodinky model neposlaly.
  String? get modelLabel => garminModelLabel(deviceModel);
}

/// Odpověď na `POST /garmin-ciq/pair-confirm` — hodinky jsou svázané s účtem.
class GarminPairConfirmation {
  const GarminPairConfirmation({this.deviceModel});

  /// Model hodinek, se kterými se účet právě svázal.
  ///
  /// Server ho vrací znovu (i když ho appka zná z lookupu) schválně: dá se
  /// tak ověřit, že se potvrdilo TOTÉŽ, co uživatel schválil.
  final String? deviceModel;

  factory GarminPairConfirmation.fromJson(Map<String, dynamic> json) =>
      GarminPairConfirmation(deviceModel: _deviceModelFromJson(json));

  /// Název pro uživatele, nebo `null`, když hodinky model neposlaly.
  String? get modelLabel => garminModelLabel(deviceModel);
}

/// Jedno spárované zařízení (řádek `device_tokens`).
class GarminDevice {
  const GarminDevice({
    required this.id,
    required this.deviceType,
    this.deviceModel,
    this.deviceId,
    this.createdAt,
    this.lastSeenAt,
    this.revokedAt,
    this.expiresAt,
  });

  final int id;

  /// „garmin_ciq" — do budoucna i jiné typy zařízení.
  final String deviceType;

  /// Model hodinek („venusq2"). Jen popisek, může chybět.
  final String? deviceModel;

  /// Náhodné ID instalace z hodinek — ⛔ NENÍ to sériové číslo (kontrakt v2).
  final String? deviceId;

  final DateTime? createdAt;
  final DateTime? lastSeenAt;
  final DateTime? revokedAt;
  final DateTime? expiresAt;

  factory GarminDevice.fromJson(Map<String, dynamic> json) => GarminDevice(
        id: (json['id'] as num?)?.toInt() ?? 0,
        deviceType: (json['device_type'] as String?) ?? 'garmin_ciq',
        deviceModel: json['device_model'] as String?,
        deviceId: json['device_id'] as String?,
        createdAt: _parse(json['created_at']),
        lastSeenAt: _parse(json['last_seen_at']),
        revokedAt: _parse(json['revoked_at']),
        expiresAt: _parse(json['expires_at']),
      );

  /// Server posílá ISO 8601 v UTC; do UI patří místní čas.
  static DateTime? _parse(dynamic value) {
    if (value is! String || value.trim().isEmpty) return null;
    return DateTime.tryParse(value)?.toLocal();
  }

  /// Platné a neodvolané zařízení.
  bool isActive([DateTime? now]) {
    if (revokedAt != null) return false;
    final exp = expiresAt;
    if (exp == null) return true;
    return exp.isAfter(now ?? DateTime.now());
  }

  /// Popisek pro seznam („Garmin Venu Sq 2" / „Hodinky Garmin").
  ///
  /// Používá stejnou mapu jako potvrzovací dialog — kdyby se lišily, uživatel
  /// by v seznamu nepoznal zařízení, které před chvílí schválil.
  String get title {
    final label = garminModelLabel(deviceModel);
    if (label != null) return 'Garmin $label';
    return 'Hodinky Garmin';
  }
}
