// Export pro lékaře: volba „zahrnout / vynechat" data ze zařízení, která
// uživatel označil jako nepoužívaná (intent `dont_use` / `pause`), ale
// v exportovaném období z nich přesto jsou data.
//
// PROČ TENHLE SOUBOR EXISTUJE
// ---------------------------
// Majitel: „můžeme před exportem reportu dát uživateli volbu a upozornění?"
// Rozhodnutí „ptát se / neptat se / co poslat na server" je tu oddělené od
// widgetu do čistých funkcí, aby se dalo testovat bez SDK a bez sítě.
//
// ⭐ Tři neporušitelné zásady (viz jednotlivé funkce):
//   1. Prázdný seznam ze serveru ⇒ ⛔ ŽÁDNÝ dialog. Kdo nemá nepoužívané
//      zařízení s daty, ⛔ nesmí poznat, že tahle funkce existuje.
//   2. 🔴 FAIL-OPEN: selhání přípravného dotazu (offline, starší backend →
//      404/422, timeout, rozbité JSON) ⇒ ⛔ žádný dialog, ⛔ žádná chyba,
//      report se vytvoří přesně jako dřív. Report je to, kvůli čemu člověk
//      jde k lékaři — ⛔ NESMÍ se nedat vytvořit kvůli doplňkové otázce.
//   3. „Zahrnout" ⇒ parametr `exclude_sources` se ⛔ neposílá VŮBEC, aby byl
//      požadavek na drátě k nerozeznání od starého APK.
//
// ⚠️ Server volbu ⛔ neukládá — platí jen pro ten jeden export (proto je
//    v dialogu nápověda, kde se to změní trvale).
import 'dart:async';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';

import 'package:mobile/l10n/app_localizations.dart';

/// Přípravný dotaz — stejné období (`days`) jako jde do `/export/generate`.
const String kExportUnusedSourcesPath =
    '/api/v1/export/unused-sources-with-data';

/// ⚠️ Krátký timeout. Nejkratší timeout, který projekt používá, je 6 s
/// (`app_version_gate.dart`, `proactive_alerts_api_client.dart`) — vzali
/// jsme ten. Přípravný dotaz je doplněk; ⛔ nesmí čekáním prodloužit něco,
/// co dnes funguje hned.
const Duration kExportUnusedSourcesTimeout = Duration(seconds: 6);

/// Jeden zdroj označený jako nepoužívaný, ze kterého v období reportu
/// přesto jsou data. Zrcadlí položku `sources[]` z přípravného dotazu.
@immutable
class UnusedSourceWithData {
  const UnusedSourceWithData({
    required this.key,
    required this.label,
    required this.intent,
    required this.daysWithData,
  });

  /// Klíč zdroje tak, jak ho zná server (`garmin`, `oura`, …). Přesně tenhle
  /// řetězec se posílá zpátky v `exclude_sources`.
  final String key;

  /// Lidský popisek pro dialog (server ho dodává už lokalizovaný).
  final String label;

  /// `dont_use` / `pause` — v dialogu se nezobrazuje, držíme kvůli diagnostice.
  final String intent;

  /// Kolik dní v období má tenhle zdroj data.
  final int daysWithData;

  /// Tolerantní parser: `label` chybí → použij `key`; `days_with_data` může
  /// přijít jako num. Položka BEZ klíče se zahodí (viz [parseUnusedSourcesResponse])
  /// — bez klíče by ji nešlo vynechat, a ukázat ji a pak ji stejně poslat
  /// by byla lež.
  static UnusedSourceWithData? tryFromJson(Object? raw) {
    if (raw is! Map) return null;
    final key = (raw['key'] as String?)?.trim() ?? '';
    if (key.isEmpty) return null;
    final label = (raw['label'] as String?)?.trim();
    return UnusedSourceWithData(
      key: key,
      label: (label == null || label.isEmpty) ? key : label,
      intent: raw['intent'] as String? ?? '',
      daysWithData: (raw['days_with_data'] as num?)?.toInt() ?? 0,
    );
  }

  @override
  bool operator ==(Object other) =>
      other is UnusedSourceWithData &&
      other.key == key &&
      other.label == label &&
      other.intent == intent &&
      other.daysWithData == daysWithData;

  @override
  int get hashCode => Object.hash(key, label, intent, daysWithData);

  @override
  String toString() =>
      'UnusedSourceWithData($key, $label, $intent, $daysWithData d)';
}

/// Výsledek dialogu.
enum ExportUnusedSourcesDecision {
  /// „Zahrnout" — export přesně jako dnes, ⛔ bez `exclude_sources`.
  include,

  /// „Vynechat" — do `generate` půjde `exclude_sources` se VŠEMI klíči.
  exclude,

  /// Dialog zavřen bez volby (Zpět). ⛔ Export se NESPUSTÍ — u zdravotní
  /// zprávy nechceme „výchozí" volbu z nepozornosti.
  cancelled,
}

/// Z těla odpovědi přípravného dotazu udělej seznam zdrojů.
///
/// Cokoli, co není `{"sources": [ {…}, … ]}`, se bere jako PRÁZDNÝ seznam
/// (→ žádný dialog). ⭐ Záměrně žádné výjimky: rozbitý tvar = fail-open.
List<UnusedSourceWithData> parseUnusedSourcesResponse(Object? body) {
  if (body is! Map) return const [];
  final raw = body['sources'];
  if (raw is! List) return const [];
  final out = <UnusedSourceWithData>[];
  for (final item in raw) {
    final parsed = UnusedSourceWithData.tryFromJson(item);
    if (parsed != null) out.add(parsed);
  }
  return List.unmodifiable(out);
}

/// ⭐ Jediné místo, kde se rozhoduje „ptát se / neptat se".
/// Prázdný seznam ⇒ ⛔ není se na co ptát.
bool shouldAskAboutUnusedSources(List<UnusedSourceWithData> sources) =>
    sources.isNotEmpty;

/// ⭐ Jediné místo, kde se skládá tělo pro `POST /api/v1/export/generate`.
///
/// ⚖️ **18. 9. 2026 — TĚLO SE UŽ POSÍLÁ VŽDYCKY.**
///
/// Do téhle změny se při volbě „Zahrnout" neposílalo tělo vůbec (`null`).
/// Server od backendu `1.20.0` ale čeká **potvrzení úkonu**
/// `sharing_acknowledged`: vydání odkazu na zprávu už není za trvalým
/// souhlasem, ⭐ potvrzuje se **pokaždé znovu**
/// (`docs/pravni/OTAZKY-SOUHLASY-2026-09-18.md`, otázka 5).
///
/// ⚠️ Chybějící pole server ⛔ neodmítne — bere ho jako ❔ *nevíme* (kvůli
/// starším APK) a na token zapíše `NULL`. ⇒ Kdybychom ho neposílali, odkaz
/// by vznikl, ⛔ ale ⛔ **bez dokladu, že ho člověk vědomě vydal**.
/// ⭐⭐ *Potvrzení, po kterém nezůstane stopa, ⛔ není potvrzení.*
///
/// 🔴 [acknowledged] ⛔ NESMÍ být `true` „automaticky". Volající ho smí
/// nastavit ⛔ jen tehdy, když člověk **doopravdy** potvrdil dialog, ve
/// kterém stálo, co vznikne. Proto je parametr **povinný** — ⛔ aby se
/// na něj nedalo zapomenout.
///
/// ⚠️ [ExportUnusedSourcesDecision.cancelled] sem nikdy nemá dorazit —
/// volající má export vůbec nespustit. Kdyby přece, vynechání se ⛔ nepošle
/// (= chování jako dřív), ⛔ nikdy ne exclude „z nepozornosti".
///
/// 🔎 **23. 9. 2026 — [clientVersion]: KDO potvrzení tvrdí.**
///
/// Server si k potvrzení ukládal jen **čas**; ⛔ nevěděl, **která verze
/// appky** (= které znění věty v `.arb`) potvrzení vydala. Proto jde s tělem
/// i `sharing_ack_client` = `DeviceContext.knownAppVersion` — ⭐ **tentýž
/// řetězec**, který appka posílá v heartbeatu dohledu a v telemetrii chyb
/// jako `app_version` (`package_info_plus`, ⛔ ne ručně zrcadlená konstanta).
///
/// ❔ Když appka verzi (ještě) nezná (`null`), pole se **VYNECHÁ** — stejně
/// jako v `error_telemetry.dart`. Server pak zapíše `NULL` = *nevíme*.
/// ⛔ Nikdy se neposílá náhrada („unknown"): *chybějící údaj je NEZNALOST,
/// ⛔ ne nula.* ⛔ Chybějící verze export ⛔ nikdy nezastaví.
Map<String, dynamic> buildGenerateBodyForDecision(
  ExportUnusedSourcesDecision decision,
  List<UnusedSourceWithData> sources, {
  required bool acknowledged,
  String? clientVersion,
}) {
  final body = <String, dynamic>{'sharing_acknowledged': acknowledged};
  final version = clientVersion?.trim();
  if (version != null && version.isNotEmpty) {
    body['sharing_ack_client'] = version;
  }
  if (decision != ExportUnusedSourcesDecision.exclude) return body;
  if (sources.isEmpty) return body;
  body['exclude_sources'] = [for (final s in sources) s.key];
  return body;
}

/// 🔴 Přípravný dotaz — FAIL-OPEN. ⛔ NIKDY nevyhazuje.
///
/// Jakékoli selhání (offline, 404/422 od staršího backendu, 5xx, timeout,
/// nečekaný tvar odpovědi) ⇒ vrátí PRÁZDNÝ seznam ⇒ volající neukáže dialog
/// a pustí export přesně jako dnes. Report je to, kvůli čemu člověk jde
/// k lékaři; ⛔ nesmí se nedat vytvořit kvůli doplňkové otázce.
///
/// [timeout] je injektovatelný jen kvůli testům (v provozu vždy
/// [kExportUnusedSourcesTimeout]).
Future<List<UnusedSourceWithData>> fetchUnusedSourcesWithDataFailOpen(
  Dio dio, {
  required int days,
  Duration timeout = kExportUnusedSourcesTimeout,
}) async {
  try {
    final resp = await dio
        .get<dynamic>(
          kExportUnusedSourcesPath,
          queryParameters: {'days': days},
          // receiveTimeout hlídá jen fázi příjmu; `.timeout` níž pokryje i
          // navazování spojení (base connectTimeout je 15 s — moc dlouho).
          options: Options(receiveTimeout: timeout),
        )
        .timeout(timeout);
    return parseUnusedSourcesResponse(resp.data);
  } catch (e) {
    // ⛔ Záměrně bez rethrow a bez UI chyby — jen ladicí stopa.
    debugPrint('[ExportUnusedSources] fail-open (export běží jako dřív): $e');
    return const [];
  }
}

/// Zobraz dialog a vrať rozhodnutí. ⛔ Nikdy nevrací `null`.
///
/// `barrierDismissible: false` (konvence projektu, viz `my_data_page.dart`):
/// klepnutí mimo dialog ho ⛔ nezavře. Tlačítko Zpět dialog zavře bez volby
/// → [ExportUnusedSourcesDecision.cancelled] → volající export NESPUSTÍ.
Future<ExportUnusedSourcesDecision> showExportUnusedSourcesDialog(
  BuildContext context,
  List<UnusedSourceWithData> sources,
) async {
  final result = await showDialog<ExportUnusedSourcesDecision>(
    context: context,
    barrierDismissible: false,
    builder: (_) => ExportUnusedSourcesDialog(sources: sources),
  );
  return result ?? ExportUnusedSourcesDecision.cancelled;
}

/// Vlastní obsah dialogu. Texty výhradně z l10n (klíče `exportUnusedSources*`).
class ExportUnusedSourcesDialog extends StatelessWidget {
  const ExportUnusedSourcesDialog({super.key, required this.sources});

  final List<UnusedSourceWithData> sources;

  static const Key dialogKey = Key('export_unused_sources_dialog');
  static const Key includeKey = Key('export_unused_sources_include');
  static const Key excludeKey = Key('export_unused_sources_exclude');

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // U3-4: barva z tématu (tmavý režim), ne natvrdo šedá.
    final muted = TextStyle(
      fontSize: 12,
      color: Theme.of(context).colorScheme.onSurfaceVariant,
    );
    return AlertDialog(
      key: dialogKey,
      title: Text(l10n.exportUnusedSourcesTitle),
      content: SingleChildScrollView(
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          mainAxisSize: MainAxisSize.min,
          children: [
            Text(l10n.exportUnusedSourcesBody, style: const TextStyle(fontSize: 13)),
            const SizedBox(height: 12),
            // Seznam dotčených zdrojů — každý s počtem dní s daty.
            for (final s in sources)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Row(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    const Padding(
                      padding: EdgeInsets.only(top: 2),
                      child: Icon(Icons.watch_outlined, size: 16),
                    ),
                    const SizedBox(width: 8),
                    Expanded(
                      child: Text(
                        l10n.exportUnusedSourcesItem(s.label, s.daysWithData),
                        style: const TextStyle(
                          fontSize: 13,
                          fontWeight: FontWeight.w600,
                        ),
                      ),
                    ),
                  ],
                ),
              ),
            const SizedBox(height: 12),
            // Poctivá poznámka: vynechání bude ve zprávě vidět.
            Text(l10n.exportUnusedSourcesNote, style: muted),
            const SizedBox(height: 8),
            // Nápověda, kde se to mění trvale (server volbu neukládá).
            Text(l10n.exportUnusedSourcesHint, style: muted),
          ],
        ),
      ),
      actions: [
        TextButton(
          key: excludeKey,
          onPressed: () =>
              Navigator.pop(context, ExportUnusedSourcesDecision.exclude),
          child: Text(l10n.exportUnusedSourcesExclude),
        ),
        FilledButton(
          key: includeKey,
          onPressed: () =>
              Navigator.pop(context, ExportUnusedSourcesDecision.include),
          child: Text(l10n.exportUnusedSourcesInclude),
        ),
      ],
    );
  }
}
