/// AUD8-024 (2026-07-31): sdílené maskování citlivých identifikátorů v LOZÍCH.
///
/// PROČ samostatný soubor: používá to `DiagnosticsService` (redakce exportu),
/// `NovoPen6NfcDriver` i `pen_scan_helper`. Kdyby funkce bydlela
/// v `DiagnosticsService`, vznikl by importní kruh
/// (driver → diagnostics → user_settings → driver). Tenhle util nemá žádné
/// projektové závislosti, takže je použitelný odkudkoli včetně background
/// isolátu.
library;

import 'dart:convert' show utf8;

import 'package:crypto/crypto.dart' show sha256;

/// Sériové číslo zařízení (pero NovoPen, CGM senzor) → **stabilní
/// neidentifikující otisk** (`sn#a3f1c2d4`).
///
/// Stejné pero dá vždy stejný otisk (v logu se dá poznat „stejné / jiné pero"),
/// ale sérii z otisku nepřečteš. Sériová čísla jsou trvalá device ID a ve
/// zdravotním kontextu de facto PHI — a od chvíle, kdy je „Diagnostika"
/// dostupná i v release buildu, se dostávají do sdíleného exportu.
///
/// ⚠️ **Není to tajemství.** Je to hash krátkého řetězce, takže při známém
/// formátu série je teoreticky prohledatelný hrubou silou. Cílem je, aby se
/// série neválela v logu doslovně — ne kryptografická nevystopovatelnost.
String maskSerial(String? serial) {
  if (serial == null || serial.isEmpty) return 'sn#—';
  try {
    final digest = sha256.convert(utf8.encode(serial)).toString();
    return 'sn#${digest.substring(0, 8)}';
  } catch (_) {
    return 'sn#?';
  }
}

/// 🔒 MD-2 (29. 10. 2026): MAC adresa senzoru (Bluetooth) do LOGU jen
/// maskovaně — `XX:XX:XX:XX:XX:EF` (poslední bajt zůstane, ať jde v logu
/// poznat „stejný / jiný senzor"). Trvalé ID zařízení ⛔ doslova do
/// diagnostiky. Nerozpoznaný tvar ⇒ `mac#?` (⛔ vypsat syrově).
///
/// ⚠️ Samostatný pomocník (volá ho driver), ⛔ součást [redactTechnical]
/// — ta je zrcadlem serveru (`backend/utils/log_redaction.py`).
String maskMac(String? mac) {
  if (mac == null || mac.isEmpty) return 'mac#—';
  final m = RegExp(r'^(?:[0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$')
      .firstMatch(mac.trim());
  if (m == null) return 'mac#?';
  return 'XX:XX:XX:XX:XX:${m.group(1)!.toUpperCase()}';
}

// ─────────────────────────────────────────────────────────────────────────────
// Diagnostická telemetrie (2026-08): SDÍLENÁ redakční vrstva
// ─────────────────────────────────────────────────────────────────────────────
//
// PROČ TADY: redakci potřebují TŘI cesty a musí říkat totéž —
//   1) `DiagnosticsService` (ruční export logů uživatelem),
//   2) `ErrorTelemetry` (automatické odesílání chyb na server),
//   3) drivery (pero / senzor), které logují sériová čísla.
// Kdyby každá cesta měla vlastní pravidla, jedna z nich by dřív nebo později
// zaostala — přesně tak vznikl AUD8-024 (sériová čísla a CGM hodnoty
// v release logu). Tenhle soubor nemá žádné projektové závislosti, takže je
// použitelný i z BACKGROUND isolátu (žádný GetIt, žádný Drift).
//
// ⚠️ ZRCADLO SERVERU: pravidla odpovídají `backend/utils/log_redaction.py`.
// Když se mění tady, musí se změnit i tam (server je druhá obranná linie —
// klientovi se nevěří, protože na telefonu může běžet starý APK).
//
// CO SE **NEREDAGUJE** (a je to záměr): obecná čísla — `line 42`, `errno 104`,
// `1200 ms`, `HTTP 500`. Bez nich je stack trace bezcenný a celá telemetrie
// ztrácí smysl. Cílíme na jednoznačné vzory.

final RegExp _rePragmaKey =
    RegExp(r'''(pragma\s+(?:re)?key\s*=\s*)['"]?[^\s'";]+''',
        caseSensitive: false,);
final RegExp _reBearer =
    RegExp(r'bearer\s+[A-Za-z0-9._\-]+', caseSensitive: false);
final RegExp _reJwt = RegExp(r'eyJ[A-Za-z0-9._\-]{10,}');
final RegExp _reSecretKv = RegExp(
  r'''\b(password|passwd|pwd|pin|token|secret|authorization|api[_-]?key|access[_-]?token|refresh[_-]?token|cipher[_-]?key|encryption[_-]?key|db[_-]?key)\b\s*[:=]\s*['"]?[^\s'",;}&]+''',
  caseSensitive: false,
);
final RegExp _reUrlSecret = RegExp(
  r'([?&](?:password|token|access_token|refresh_token|api_key|auth)=)[^&\s]+',
  caseSensitive: false,
);
final RegExp _reEmail = RegExp(
  r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}',
  caseSensitive: false,
);
final RegExp _reSerialKv = RegExp(
  r'''\b((?:pen[_ -]?|sensor[_ -]?|device[_ -]?)?serial(?:[_ -]?number)?|seriove[_ -]?cislo)\b\s*[:=]\s*['"]?([A-Za-z0-9][A-Za-z0-9\-]{3,})''',
  caseSensitive: false,
);
final RegExp _reBirthNumber = RegExp(r'\b\d{6}\s*/\s*\d{3,4}\b');
final RegExp _reLongDigits = RegExp(r'(?<![\w.])\d{9,}(?![\w.])');

/// PHI: `klíč = hodnota` s klinickým názvem klíče — ČÍSELNÉ / jednoslovné
/// hodnoty. Hodnota končí na mezeře, protože `glucose=3.2 iob=1.2` jsou dva
/// samostatné páry a nesmí se slít do jednoho.
final RegExp _rePhiKv = RegExp(
  r'''\b(glucose|glycemia|glykemie|bg|cgm|sgv|mmol|mgdl|carbs|sacharidy|sacharid|insulin|inzulin|bolus|basal|bazal|dose|davka|iob|cob|isf|icr|hba1c|weight|vaha|systolic|diastolic|tlak)\b\s*[:=]\s*['"]?[^\s'",;}\]&]+''',
  caseSensitive: false,
);

/// PHI: `klíč = hodnota` u klíčů s VOLNÝM TEXTEM (poznámka pacienta, název
/// jídla). Tyhle musí být zvlášť, protože hodnota obsahuje MEZERY.
///
/// 2026-08-04: oprava skutečného úniku. Dřív spadaly `note|notes|poznamka|
/// meal|jidlo` do `_rePhiKv` s koncovkou `[^\s...]+`, která hodnotu usekla na
/// PRVNÍ MEZEŘE → z „poznamka=cítím se blbě“ zmizelo jen „cítím“ a
/// **„se blbě“ zůstalo v logu**. U volného textu tak procházela skoro celá
/// věta. Chytil to test `error_telemetry_redaction_test.dart:44`, který ale
/// nikdo nespouštěl (mobilní sada je dlouhodobě červená kvůli zastaralým
/// mockům — viz TRACKER).
///
/// Hodnota se proto bere až po oddělovač, který mezera NENÍ: `; , } ] &`,
/// uvozovka, konec řádku, nebo začátek dalšího `klíč=`. Tím se z
/// „poznamka=cítím se blbě meal=Rizoto“ vyredigují OBĚ hodnoty zvlášť.
final RegExp _rePhiFreeTextKv = RegExp(
  r'''\b(note|notes|poznamka|poznámka|comment|komentar|komentář|meal|jidlo|jídlo|food|potravina|name|jmeno|jméno)\b\s*[:=]\s*['"]?'''
  r'''(?:(?!\s+\w+\s*[:=])[^'"\n,;}\]&])*''',
  caseSensitive: false,
);

/// PHI: číslo v TĚSNÉ blízkosti klinického slova (české skloňování v hláškách
/// ze serveru — „Glykémii 3.2 nelze uložit“, „dávka 4,5 je nad limitem“).
/// Mezera mezi slovem a číslem NESMÍ obsahovat `. : /` → tím se z pravidla
/// vyřadí stack trace `insulin_dose_repository.dart:120:5`.
final RegExp _rePhiNear = RegExp(
  r'\b(glyk\w*|glucose\w*|cukr\w*|sacharid\w*|carb\w*|davk\w*|bolus\w*|bazal\w*|basal\w*|inzul\w*|insulin\w*|hmotnost\w*|vah\w*|tlak\w*|cgm|sgv|iob|cob|hba1c)([^\d\n:./]{0,20})\d{1,4}([.,]\d{1,2})?\b',
  caseSensitive: false,
);

/// PHI: samostatné `bg` jen když číslo následuje těsně (`bg_3.2`, `bg=5,1`).
/// Volnější pravidlo by rozbilo provozní klíče background smyčky
/// (`bg_consecutive_failures 3`), které v logu potřebujeme číst.
final RegExp _rePhiBg =
    RegExp(r'\bbg[ _\-=:]?\d{1,3}([.,]\d{1,2})?\b', caseSensitive: false);

/// PHI: hodnota s jednotkou — `5.4 mmol/L`, `97 mg/dl`, `45 g sacharidů`,
/// `3,5 IU`, `12 j.`.
final RegExp _reGlucoseUnit = RegExp(
  r'\b\d{1,3}([.,]\d{1,2})?\s*(mmol\s*/?\s*l|mmol|mg\s*/?\s*dl)\b',
  caseSensitive: false,
);
final RegExp _reCarbsUnit =
    RegExp(r'\b\d{1,4}\s*g\s*(sacharid\w*|carb\w*)', caseSensitive: false);
final RegExp _reInsulinUnit =
    RegExp(r'\b\d{1,3}([.,]\d{1,2})?\s*(IU|U\b|j\.|jednotek|jednotky)');

const String _phi = '<phi>';

/// Zredaguj tajemství, identifikátory a PHI z technického textu.
///
/// Používá to `DiagnosticsService` (export logů) i `ErrorTelemetry`
/// (automatické odesílání chyb). Nikdy nevyhazuje výjimku — redakce se nesmí
/// stát důvodem, proč se chyba ztratí, ani proč appka spadne.
String redactTechnical(String input) {
  if (input.isEmpty) return input;
  try {
    var s = input;

    // 1) tajemství (PŘED obecnými pravidly)
    s = s.replaceAllMapped(_rePragmaKey, (m) => '${m.group(1)}<redacted>');
    s = s.replaceAll(_reBearer, 'Bearer <redacted>');
    s = s.replaceAll(_reJwt, '<redacted-jwt>');
    s = s.replaceAllMapped(_reSecretKv, (m) => '${m.group(1)}=<redacted>');
    s = s.replaceAllMapped(_reUrlSecret, (m) => '${m.group(1)}<redacted>');

    // 2) identifikátory
    s = s.replaceAll(_reEmail, '<redacted-email>');
    s = s.replaceAllMapped(
      _reSerialKv,
      (m) => '${m.group(1)}=${maskSerial(m.group(2))}',
    );
    s = s.replaceAll(_reBirthNumber, '<redacted-id>');

    // 3) PHI — klinické klíče PŘED jednotkami
    // Volný text PRVNÍ: jeho hodnota může obsahovat slova, která by jinak
    // rozsekal _rePhiKv (např. „poznamka=davka byla velka“).
    s = s.replaceAllMapped(_rePhiFreeTextKv, (m) => '${m.group(1)}=$_phi');
    s = s.replaceAllMapped(_rePhiKv, (m) => '${m.group(1)}=$_phi');
    s = s.replaceAllMapped(
      _rePhiNear,
      (m) => '${m.group(1)}${m.group(2)}$_phi',
    );
    s = s.replaceAll(_rePhiBg, 'bg$_phi');
    s = s.replaceAll(_reGlucoseUnit, _phi);
    s = s.replaceAll(_reCarbsUnit, _phi);
    s = s.replaceAll(_reInsulinUnit, _phi);

    // 2b) dlouhé číselné řady až nakonec
    s = s.replaceAll(_reLongDigits, '<redacted-num>');
    return s;
  } catch (_) {
    return '<redaction-failed>';
  }
}

/// [redactTechnical] + tvrdý strop délky. Prázdný výsledek → `null`.
String? sanitizeForTelemetry(String? input, int maxLen) {
  if (input == null) return null;
  final red = redactTechnical(input).trim();
  if (red.isEmpty) return null;
  return red.length <= maxLen ? red : red.substring(0, maxLen);
}
