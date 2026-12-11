/// 🆘 P6 / F6 „Nahlásit problém" (RUN9b, 10. 11. 2026).
///
/// Majitel 10. 11. 2026 doslova: *„P6 -> o co jde? ze nejak v apce bude
/// moznost rovnou me hlasit problem? klidne ANO to je uzitecny prece"*.
/// Zadání F6: `docs/open-source-master-public-2026-10-16/A-opus/06-ISSUES-A-LOGY.md` §4.
///
/// ⭐ PRAVIDLA
///  * ⛔ **Appka sama nic neodesílá** a ⛔ žádné nové spojení na servery
///    projektu. Uživatel balíček **celý vidí** (náhled) a odešle ho sám —
///    svým e-mailem nebo systémovým sdílením.
///  * Obsah jen **technický**: verze appky, výrobce + model telefonu, verze
///    Androidu, anonymizované chybové řádky z logu. Verzi serveru appka
///    nezná (veřejné `version-info` ji záměrně neposílá — info-disclosure,
///    `backend/main.py` u `FastAPI(version=…)`) ⇒ balíček to přizná a ⛔ pro
///    ni nikam nevolá.
///  * ⛔ glykémie, dávky, jídla, jména, e-maily, tokeny, adresa serveru, IP.
///    Redakce ve vrstvách (06-ISSUES §4.3): 1) sdílená `redactTechnical`
///    (stejná jako export diagnostiky a telemetrie chyb), 2) adresa serveru,
///    odkazy, IP, dlouhé tokeny, 3) ⛔ řádek s jakoukoli zdravotní hodnotou
///    (`<phi>`) se **zahodí celý**.
///  * ⚠️ Redakce není zaručená ⇒ proto náhled (jako Home Assistant).
library;

import 'package:mobile/core/utils/log_redaction.dart' as redaction;

/// Jediný povolený kontakt projektu (majitel 4. 11. 2026, `tools/export/verejne-hodnoty.txt`).
const String kKontaktProjektu = 'lukas@glucobite.app';

/// Kolik posledních chybových řádků balíček nese.
const int kHlaseniMaxChyb = 40;

/// Strop délky jednoho řádku v balíčku.
const int kHlaseniMaxDelkaRadku = 300;

/// Vstup pro [sestavHlaseniProblemu] — všechno, co balíček smí obsahovat.
class HlaseniProblemuVstup {
  const HlaseniProblemuVstup({
    required this.verzeAplikace,
    this.sestaveni,
    this.vyrobce,
    this.model,
    this.android,
    this.logRadky = const <String>[],
    this.adresaServeru,
  });

  final String verzeAplikace;

  /// `release` / `debug`.
  final String? sestaveni;

  final String? vyrobce;
  final String? model;
  final String? android;

  /// Řádky logu (klidně syrové — redakce proběhne tady).
  final List<String> logRadky;

  /// Adresa serveru z nastavení — ⛔ do balíčku, jen k přesné náhradě `<server>`.
  final String? adresaServeru;
}

final RegExp _reChyba = RegExp(
  r'(error|exception|failed|failure|fatal|crash|chyba|selhal|selhání|nepodařilo|⛔|❌|\[E\]|E/)',
  caseSensitive: false,
);
final RegExp _reUrl =
    RegExp(r'\b[a-z][a-z0-9+.\-]*://[^\s<>"]+', caseSensitive: false);
final RegExp _reIpv4 = RegExp(r'\b\d{1,3}(?:\.\d{1,3}){3}(?::\d+)?\b');
final RegExp _reIpv6 = RegExp(
  r'\b(?:[0-9a-f]{1,4}:){3,7}[0-9a-f]{1,4}\b',
  caseSensitive: false,
);
final RegExp _reHost = RegExp(
  r'\b(?:[a-z0-9\-]+\.)+(?:cz|sk|com|net|org|app|dev|io|eu|de|at|info|local|lan|home|internal|ts\.net)\b',
  caseSensitive: false,
);
final RegExp _reDlouhyToken = RegExp(r'[A-Za-z0-9_\-]{32,}');

/// Vrstva 2 + 3 nad [redaction.redactTechnical]. `null` = řádek se zahodí.
String? anonymizujRadekHlaseni(String radek, {String? adresaServeru}) {
  var s = redaction.redactTechnical(radek);
  if (s == '<redaction-failed>') return null;
  final adresa = adresaServeru?.trim();
  if (adresa != null && adresa.isNotEmpty) {
    s = s.replaceAll(adresa, '<server>');
    final host = Uri.tryParse(adresa)?.host;
    if (host != null && host.isNotEmpty) s = s.replaceAll(host, '<server>');
  }
  s = s.replaceAll(_reUrl, '<odkaz>');
  s = s.replaceAll(_reIpv4, '<ip>');
  s = s.replaceAll(_reIpv6, '<ip>');
  s = s.replaceAll(_reHost, '<host>');
  s = s.replaceAll(_reDlouhyToken, '<redacted>');
  // ⛔ Zdravotní hodnota ⇒ celý řádek pryč (pravidlo 7: do provozních kanálů nepatří).
  if (s.contains('<phi>')) return null;
  s = s.trim();
  if (s.isEmpty) return null;
  return s.length <= kHlaseniMaxDelkaRadku
      ? s
      : '${s.substring(0, kHlaseniMaxDelkaRadku)}…';
}

/// Vybere chybové řádky logu a anonymizuje je (posledních [kHlaseniMaxChyb]).
List<String> chybyProHlaseni(List<String> logRadky, {String? adresaServeru}) {
  final out = <String>[];
  for (final r in logRadky) {
    if (!_reChyba.hasMatch(r)) continue;
    final a = anonymizujRadekHlaseni(r, adresaServeru: adresaServeru);
    if (a != null) out.add(a);
  }
  return out.length <= kHlaseniMaxChyb
      ? out
      : out.sublist(out.length - kHlaseniMaxChyb);
}

String _hodnota(String? v) {
  if (v == null || v.trim().isEmpty) return 'nezjištěno / unknown';
  final a = anonymizujRadekHlaseni(v);
  return a ?? 'nezjištěno / unknown';
}

/// Sestaví text balíčku. ⭐ Allowlist: obsah je jen z pojmenovaných polí
/// [HlaseniProblemuVstup], nic se „nepřimotá".
String sestavHlaseniProblemu(HlaseniProblemuVstup v, {DateTime? ted}) {
  final chyby = chybyProHlaseni(v.logRadky, adresaServeru: v.adresaServeru);
  final vytvoreno = (ted ?? DateTime.now()).toUtc().toIso8601String();
  final telefon = [v.vyrobce, v.model].whereType<String>().join(' ');
  final buf = StringBuffer()
    ..writeln('=== GlucoBite – hlášení problému / problem report ===')
    ..writeln('created_utc: $vytvoreno')
    ..writeln('app_version: ${_hodnota(v.verzeAplikace)}')
    ..writeln('app_build: ${_hodnota(v.sestaveni)}')
    ..writeln(
      'server_version: appka ji nezná / not known to the app '
      '(správce: dohled › Systém)',
    )
    ..writeln('phone: ${_hodnota(telefon)}')
    ..writeln('android: ${_hodnota(v.android)}')
    ..writeln('')
    ..writeln('--- errors (anonymized, last ${chyby.length}) ---');
  if (chyby.isEmpty) buf.writeln('(žádné / none)');
  for (final c in chyby) {
    buf.writeln(c);
  }
  buf
    ..writeln('--- end ---')
    ..writeln(
      'Bez zdravotních hodnot, jmen, e-mailů, adresy serveru a tokenů. '
      '/ No health values, names, emails, server address or tokens.',
    );
  return buf.toString();
}
