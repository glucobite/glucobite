/// ════════════════════════════════════════════════════════════════════════
/// 📤 Neodeslané záznamy — export, import a karanténa (vlna „Tvůj server",
/// runbook §3.7 c1 / c2 / c3, 27. 10. 2026). Logika bez widgetů.
///
/// 🗣️ Majitel 26. 10. 2026 (doslova): *„export, jinak zahodit -> ale musime
/// pak umoznit i import -> to je doufam jasny ne? a teoreticky by tam mohla
/// byt i volba odeslat az na novy server"*; O-3 (c) fotky do exportu ⛔,
/// věta „N fotek se nepřenese"; (d) karanténa při smazání účtu ⇒ export.
///
/// Co se PŘENÁŠÍ (export / import / karanténa): záznamy, které server ještě
/// NIKDY neviděl — `sync_status = 'pending'`, bez `server_id`, nesmazané —
/// v 7 zdravotních tabulkách. Každý si nese svůj klíč (`idempotency_key` /
/// `local_uuid`) ⇒ tentýž soubor naimportovaný 2× = každý záznam jednou.
///
/// Co se ⛔ NEPŘENÁŠÍ (a vždy se to řekne počtem, DK11):
///   * fotky jídel čekající na nahrání (O-3 c);
///   * neodeslané ÚPRAVY / SMAZÁNÍ záznamů, které už jsou na starém serveru
///     (mají jeho `server_id` — na jiném serveru nedávají smysl);
///   * ostatní operace ve frontě synchronizace (katalog jídel, vazby…);
///   * telemetrie `app_event_logs` (O-3 b, neblokuje).
///
/// ⛔ Výpočet dávky ani IOB se tu NEMĚNÍ: importované dávky jsou data jako
/// ručně zadané; množství, čas a výživa se přenášejí BEZE ZMĚNY (žádné
/// přepočty vstupů). Karanténa je SAMOSTATNÁ tabulka (v15) — živé tabulky,
/// jejich filtry a dotazy IOB / alarmů / grafu ji nevidí.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:convert';
import 'dart:io';
import 'dart:math';

import 'package:drift/drift.dart';
import 'package:flutter/foundation.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/config/server_config.dart'
    show klicUctu, otiskOriginu;
import 'package:mobile/core/services/syai/syai_do_db.dart'
    show prevedFrontuSyaiPredPrepnutim; // ZK-4
import 'package:mobile/core/services/syai/syai_fronta.dart'
    show SyaiPolozka; // V-3
import 'package:mobile/core/services/syai/syai_klice.dart'; // V-3
import 'package:mobile/core/services/syai/syai_nastaveni.dart'; // V-3
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart' show SyncService;

/// Značka formátu souboru (⛔ překládat — je to kontrolní řetězec).
const String kFormatNeodeslanych = 'glucobite-neodeslane';

/// Verze formátu souboru. Vyšší verze ⇒ import odmítne (`version`).
const int kVerzeFormatuNeodeslanych = 1;

/// Limit jednoho souboru = limit výběru souboru (`JsonFilePickerPlugin.kt`
/// `MAX_BYTES`, `json_file_picker.dart`). Větší soubor by nešel naimportovat.
const int kLimitSouboruNeodeslanych = 1024 * 1024;

/// Nejvýš tolik souborů na jeden export; víc ⇒ odmítnout s větou.
const int kMaxCastiExportu = 20;

/// O-6 bod 6: okno pro „možné duplicity" (stejný druh, čas ±5 min, stejné
/// množství).
const Duration kOknoDuplicity = Duration(minutes: 5);

/// Záznam z budoucnosti (víc než tolik dopředu) se ⛔ neimportuje.
const Duration kTolerantniBudoucnost = Duration(minutes: 5);

/// §3.7 c3 bod 3: slovo, které se opisuje u „patří to mně".
/// ⛔ Není v l10n — kontrolní řetězec (vzor `kDeleteConfirmWord`).
const String kSlovoMoje = 'MOJE';

bool slovoMojeOpsano(String vstup) => vstup.trim().toUpperCase() == kSlovoMoje;

/// Druhy záznamů (shodné s `PocetNeodeslanych.tabulkyDruhu`).
const List<String> kDruhyNeodeslanych = [
  'glykemie',
  'davky',
  'jidla',
  'hypo',
  'tlak',
  'hba1c',
  'vaha',
];

// ─── Model ──────────────────────────────────────────────────────────────

/// Jeden neodeslaný záznam v přenosném tvaru (soubor / karanténa).
@immutable
class NeodeslanyZaznam {
  const NeodeslanyZaznam({
    required this.druh,
    required this.klic,
    required this.cas,
    required this.data,
  });

  /// `glykemie` / `davky` / `jidla` / `hypo` / `tlak` / `hba1c` / `vaha`.
  final String druh;

  /// Idempotentní klíč (`idempotency_key` / `local_uuid`).
  final String klic;

  /// Čas záznamu (UTC).
  final DateTime cas;

  /// Pole záznamu (JSON hodnoty; časy jako ISO 8601 UTC).
  final Map<String, Object?> data;

  Map<String, Object?> toJson() => <String, Object?>{
        'druh': druh,
        'klic': klic,
        'cas': cas.toUtc().toIso8601String(),
        'data': data,
      };

  /// ⛔ Vyhazuje [ChybaBaliku] (`format`) při neplatném tvaru.
  static NeodeslanyZaznam fromJson(Object? j) {
    if (j is! Map) throw const ChybaBaliku('format');
    final druh = j['druh'];
    final klic = j['klic'];
    final cas = _cas(j['cas']);
    final data = j['data'];
    if (druh is! String ||
        !kDruhyNeodeslanych.contains(druh) ||
        klic is! String ||
        klic.isEmpty ||
        cas == null ||
        data is! Map) {
      throw const ChybaBaliku('format');
    }
    return NeodeslanyZaznam(
      druh: druh,
      klic: klic,
      cas: cas,
      data: Map<String, Object?>.from(data),
    );
  }
}

/// Odkud záznamy pocházejí (server + účet). Do souboru jde adresa i otisk;
/// do diagnostiky ⛔ adresa (jen otisk).
@immutable
class ZdrojNeodeslanych {
  const ZdrojNeodeslanych({required this.server, required this.userId});

  final String? server;
  final int? userId;

  String? get otiskServeru => server == null ? null : otiskOriginu(server!);

  /// Otisk `origin|id` (identita účtu ve vlně = server + id).
  String? get otiskUctu => server == null || userId == null
      ? null
      : otiskOriginu(klicUctu(server!, userId!));

  /// Je to tentýž účet na tomtéž serveru?
  bool jeStejny({required String? server, required int? userId}) {
    final muj = otiskUctu;
    if (muj == null || server == null || userId == null) return false;
    return muj == otiskOriginu(klicUctu(server, userId));
  }

  Map<String, Object?> toJson() => <String, Object?>{
        'server': server,
        'server_otisk': otiskServeru,
        'user_id': userId,
        'ucet_otisk': otiskUctu,
      };

  static ZdrojNeodeslanych fromJson(Object? j) {
    if (j is! Map) return const ZdrojNeodeslanych(server: null, userId: null);
    final s = j['server'];
    final u = j['user_id'];
    return ZdrojNeodeslanych(
      server: s is String && s.isNotEmpty ? s : null,
      userId: u is int ? u : (u is num ? u.toInt() : null),
    );
  }
}

/// Co se NEpřenese (počty, DK11).
@immutable
class NeprenesitelneNeodeslane {
  const NeprenesitelneNeodeslane({
    this.fotky = 0,
    this.upravy = 0,
    this.operace = 0,
    this.telemetrie = 0,
    this.senzory = 0,
  });

  /// Fotky jídel čekající na nahrání (O-3 c).
  final int fotky;

  /// Neodeslané úpravy / smazání záznamů, které už má starý server.
  final int upravy;

  /// Ostatní operace ve frontě synchronizace.
  final int operace;

  /// Telemetrie (neblokuje, jen se řekne).
  final int telemetrie;

  /// ⭐ N-4 (3. 11. 2026): změna senzoru (životnost), kterou server ještě
  /// nepotvrdil. Do souboru se nepřenese (senzory nejsou v DB) ⇒ dialog to
  /// řekne (`vs2ExportSenzory`), ⛔ nezmizí potichu.
  final int senzory;

  /// Blokující, ale nepřenositelné (bez telemetrie).
  int get blokujici => fotky + upravy + operace + senzory;

  Map<String, Object?> toJson() => <String, Object?>{
        'fotky': fotky,
        'upravy': upravy,
        'operace': operace,
        'telemetrie': telemetrie,
        'senzory': senzory,
      };

  static NeprenesitelneNeodeslane fromJson(Object? j) {
    int n(Object? v) => v is num ? v.toInt() : 0;
    if (j is! Map) return const NeprenesitelneNeodeslane();
    return NeprenesitelneNeodeslane(
      fotky: n(j['fotky']),
      upravy: n(j['upravy']),
      operace: n(j['operace']),
      telemetrie: n(j['telemetrie']),
      senzory: n(j['senzory']),
    );
  }
}

/// Výsledek [seberNeodeslane].
@immutable
class SberNeodeslanych {
  const SberNeodeslanych({
    required this.zaznamy,
    required this.pocet,
    required this.nepreneseno,
  });

  /// Přenositelné záznamy.
  final List<NeodeslanyZaznam> zaznamy;

  /// Celkový počet (stejný jako `AppDatabase.pocetNeodeslanych`).
  final PocetNeodeslanych pocet;

  /// Co se nepřenese.
  final NeprenesitelneNeodeslane nepreneseno;

  /// Přenositelné podle druhu (pro větu „2 jídla, 1 dávka").
  PocetNeodeslanych get prenositelne => pocetPodleDruhu(zaznamy);
}

/// Počet podle druhu ve tvaru [PocetNeodeslanych] (kvůli `popisCs`).
PocetNeodeslanych pocetPodleDruhu(Iterable<NeodeslanyZaznam> zaznamy) {
  final m = <String, int>{};
  for (final z in zaznamy) {
    m[z.druh] = (m[z.druh] ?? 0) + 1;
  }
  return PocetNeodeslanych(
    podleDruhu: m,
    fronta: const <String, int>{},
    fotky: 0,
    telemetrie: 0,
  );
}

/// Chyba čtení souboru. [kod]: `too_large`, `not_json`, `format`,
/// `version` (novější formát), `empty`.
class ChybaBaliku implements Exception {
  const ChybaBaliku(this.kod);

  final String kod;

  @override
  String toString() => 'ChybaBaliku($kod)';
}

/// Export se do limitu nevejde ani po rozdělení (O-2: ⛔ uložit soubor,
/// který nepůjde naimportovat).
class ExportNadLimit implements Exception {
  const ExportNadLimit(this.duvod);

  /// `zaznam_nad_limit` (jeden záznam > 1 MiB) / `prilis_mnoho_casti`.
  final String duvod;

  @override
  String toString() => 'ExportNadLimit($duvod)';
}

// ─── Sběr (co v telefonu čeká) ──────────────────────────────────────────

String _iso(DateTime d) => d.toUtc().toIso8601String();

DateTime? _cas(Object? v) {
  if (v is! String) return null;
  return DateTime.tryParse(v)?.toUtc();
}

double? _cislo(Object? v) => v is num ? v.toDouble() : null;
int? _cele(Object? v) => v is num ? v.toInt() : null;
String? _text(Object? v) => v is String ? v : null;

/// ⭐ Seber přenositelné neodeslané záznamy + spočítej, co se nepřenese.
/// ⛔ Nic nemaže. ⭐ ZK-4 (27. 10. 2026): jediný zápis — fronta Syai (soubor
/// mimo DB) se nejdřív převede do DB jako neodeslané glykémie, ať je export
/// / karanténa ponese (jinak by je úklid změny smazal). Převod selže ⇒
/// zůstanou ve frontě a [PocetNeodeslanych.syaiFronta] změnu dál blokuje.
Future<SberNeodeslanych> seberNeodeslane(
  AppDatabase db, {
  SharedPreferences? prefs,
}) async {
  await prevedFrontuSyaiPredPrepnutim(db: db, prefs: prefs);
  final zaznamy = <NeodeslanyZaznam>[];

  // R8-C5 (KONTROLA-RUN8, 6. 11. 2026): i ruční glykémie upravená offline
  // DŘÍV, než odešla (`pending_update` bez `server_id`) — server ji nikdy
  // neviděl ⇒ přenese se jako nová s AKTUÁLNÍ hodnotou (dřív nepřenositelná).
  final gl = await (db.select(db.glucoseReadingsTable)
        ..where(
          (t) =>
              t.syncStatus.isIn(const <String>['pending', 'pending_update']) &
              t.serverId.isNull() &
              t.isDeleted.equals(false),
        ))
      .get();
  for (final r in gl) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'glykemie',
      klic: r.localUuid,
      cas: r.timestamp.toUtc(),
      data: <String, Object?>{
        'local_uuid': r.localUuid,
        'value': r.value,
        'timestamp': _iso(r.timestamp),
        'source': r.source,
        'sensor_serial': r.sensorSerial,
        'raw_value': r.rawValue,
        'is_calibration': r.isCalibration,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final dv = await (db.select(db.insulinDosesTable)
        ..where(
          (t) =>
              t.syncStatus.equals('pending') &
              t.serverId.isNull() &
              t.isDeleted.equals(false),
        ))
      .get();
  for (final r in dv) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'davky',
      klic: r.idempotencyKey,
      cas: r.timestamp.toUtc(),
      data: <String, Object?>{
        'local_uuid': r.localUuid,
        'idempotency_key': r.idempotencyKey,
        'amount': r.amount,
        'insulin_type': r.insulinType,
        'insulin_name': r.insulinName,
        'timestamp': _iso(r.timestamp),
        'source': r.source,
        'pen_serial': r.penSerial,
        'note': r.note,
        'insulin_subtype': r.insulinSubtype,
        'meal_event_id': r.mealEventId,
        'bolus_suggestion_id': r.bolusSuggestionId,
        'is_prime': r.isPrime,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final je = await (db.select(db.mealEventsTable)
        ..where(
          (t) =>
              t.syncStatus.equals('pending') &
              t.serverId.isNull() &
              t.isDeleted.equals(false),
        ))
      .get();
  for (final r in je) {
    int? serverMealId;
    if (r.mealId < 0) {
      serverMealId = -r.mealId;
    } else if (r.mealId > 0) {
      final m = await (db.select(db.mealsTable)
            ..where((t) => t.id.equals(r.mealId)))
          .getSingleOrNull();
      serverMealId = m?.serverId;
    }
    zaznamy.add(NeodeslanyZaznam(
      druh: 'jidla',
      klic: r.localUuid,
      cas: r.eventTime.toUtc(),
      data: <String, Object?>{
        'local_uuid': r.localUuid,
        'meal_server_id': serverMealId,
        'meal_name_snapshot': r.mealNameSnapshot,
        'category_snapshot': r.categorySnapshot,
        'portion_value': r.portionValue,
        'portion_unit': r.portionUnit,
        'event_time': _iso(r.eventTime),
        'note': r.note,
        'nutrition_carbs_g': r.nutritionCarbsG,
        'nutrition_kcal': r.nutritionKcal,
        'nutrition_protein_g': r.nutritionProteinG,
        'nutrition_fat_g': r.nutritionFatG,
        'nutrition_fiber_g': r.nutritionFiberG,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final hy = await (db.select(db.rescueEventsTable)
        ..where((t) => t.syncStatus.equals('pending') & t.serverId.isNull()))
      .get();
  for (final r in hy) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'hypo',
      klic: SyncService.klicZachrany(r),
      cas: r.timestamp.toUtc(),
      data: <String, Object?>{
        'timestamp': _iso(r.timestamp),
        'unit_type': r.unitType,
        'amount': r.amount,
        'note': r.note,
        'carbs_grams': r.carbsGrams,
        'carbs_source': r.carbsSource,
        'carb_type': r.carbType,
        'rescue_item_key': r.rescueItemKey,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final tl = await (db.select(db.bloodPressureTable)
        ..where((t) => t.syncStatus.equals('pending') & t.serverId.isNull()))
      .get();
  for (final r in tl) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'tlak',
      klic: r.idempotencyKey,
      cas: r.timestamp.toUtc(),
      data: <String, Object?>{
        'timestamp': _iso(r.timestamp),
        'systolic': r.systolic,
        'diastolic': r.diastolic,
        'pulse': r.pulse,
        'arm': r.arm,
        'position': r.position,
        'note': r.note,
        'idempotency_key': r.idempotencyKey,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final hb = await (db.select(db.hba1cTable)
        ..where((t) => t.syncStatus.equals('pending') & t.serverId.isNull()))
      .get();
  for (final r in hb) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'hba1c',
      klic: r.idempotencyKey,
      cas: r.measuredAt.toUtc(),
      data: <String, Object?>{
        'measured_at': _iso(r.measuredAt),
        'value': r.value,
        'note': r.note,
        'idempotency_key': r.idempotencyKey,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final va = await (db.select(db.weightTable)
        ..where((t) => t.syncStatus.equals('pending') & t.serverId.isNull()))
      .get();
  for (final r in va) {
    zaznamy.add(NeodeslanyZaznam(
      druh: 'vaha',
      klic: r.idempotencyKey,
      cas: r.measuredAt.toUtc(),
      data: <String, Object?>{
        'measured_at': _iso(r.measuredAt),
        'value': r.value,
        'note': r.note,
        'idempotency_key': r.idempotencyKey,
        'created_at_local': _iso(r.createdAtLocal),
      },
    ),);
  }

  final pocet = await db.pocetNeodeslanych(prefs: prefs);

  // Úpravy / smazání = blokující v tabulkách, které nejsou přenositelné.
  final prenositelne = pocetPodleDruhu(zaznamy).podleDruhu;
  var upravy = 0;
  for (final d in kDruhyNeodeslanych) {
    final rozdil = (pocet.podleDruhu[d] ?? 0) - (prenositelne[d] ?? 0);
    if (rozdil > 0) upravy += rozdil;
  }
  // Fronta: položky „založit záznam jídla" přenášených jídel se nepočítají
  // (jídlo se přenáší celé); vše ostatní ve frontě se nepřenese.
  final uuidJidel = {
    for (final z in zaznamy)
      if (z.druh == 'jidla') z.klic,
  };
  final fronta = await db.select(db.syncQueueTable).get();
  var operace = 0;
  for (final q in fronta) {
    if (q.entityType == 'meal_event' && uuidJidel.contains(q.entityLocalUuid)) {
      continue;
    }
    operace++;
  }

  zaznamy.sort((a, b) => a.cas.compareTo(b.cas));
  return SberNeodeslanych(
    zaznamy: List<NeodeslanyZaznam>.unmodifiable(zaznamy),
    pocet: pocet,
    nepreneseno: NeprenesitelneNeodeslane(
      fotky: pocet.fotky,
      upravy: upravy,
      operace: operace,
      telemetrie: pocet.telemetrie,
      senzory: pocet.senzory, // N-4
    ),
  );
}

// ─── V-3: odložená fronta Syai (`zachrana_*`) ───────────────────────────

/// Měření z odložené fronty jako přenosné glykémie (klíč = `syai_<s>`, ⇒
/// import 2× = každé jednou). ⛔ Hodnota beze změny (mmol/L jako fronta).
List<NeodeslanyZaznam> zachranaSyaiJakoZaznamy(
  List<SyaiPolozka> mereni, {
  DateTime? ted,
}) {
  final kdy = _iso(ted ?? DateTime.now());
  return <NeodeslanyZaznam>[
    for (final m in mereni)
      NeodeslanyZaznam(
        druh: 'glykemie',
        klic: m.idempotencyKey,
        cas: m.cas.toUtc(),
        data: <String, Object?>{
          'local_uuid': m.idempotencyKey,
          'value': m.hodnotaMmol,
          'timestamp': _iso(m.cas),
          'source': SyaiKlice.zdrojGlykemie,
          'sensor_serial': null,
          'raw_value': null,
          'is_calibration': false,
          'created_at_local': kdy,
        },
      ),
  ];
}

/// ⭐ V-3 (KONTROLA vlny Syai, 27. 10. 2026): měření z odložených front
/// Syai (třetí pojistka přepnutí účtu) k exportu M5 — jinak by se k nim
/// člověk nedostal. Patří DŘÍVĚJŠÍMU účtu ⇒ volající je dává do souboru
/// s NEZNÁMÝM zdrojem (⛔ vydávat za aktuální účet). Synchronně (dialog
/// nečeká na platformu): [dir] ?? složka známá z dřívějška
/// ([SyaiNastaveni.slozkaZnama]); neznámá ⇒ prázdný seznam. Nehází.
List<NeodeslanyZaznam> zachranaSyaiKExportu({Directory? dir}) {
  try {
    final slozka = dir ?? SyaiNastaveni.slozkaZnama;
    if (slozka == null) return const <NeodeslanyZaznam>[];
    return zachranaSyaiJakoZaznamy(SyaiNastaveni.nactiZachranu(slozka));
  } catch (_) {
    return const <NeodeslanyZaznam>[];
  }
}

// ─── Export (c1) ────────────────────────────────────────────────────────

/// Náhodné id exportu (spojuje části a ověření trvalé kopie).
String noveIdExportu([Random? rnd]) {
  final r = rnd ?? Random.secure();
  return List<String>.generate(
    16,
    (_) => r.nextInt(256).toRadixString(16).padLeft(2, '0'),
  ).join();
}

/// ⭐ Sestaví soubor(y) exportu. Každý ≤ [limitBajtu] (jinak by nešel
/// naimportovat); nevejde-li se, rozdělí se na víc částí. Jeden záznam nad
/// limit nebo víc než [kMaxCastiExportu] částí ⇒ [ExportNadLimit].
List<Uint8List> sestavExport({
  required List<NeodeslanyZaznam> zaznamy,
  required ZdrojNeodeslanych zdroj,
  NeprenesitelneNeodeslane nepreneseno = const NeprenesitelneNeodeslane(),
  DateTime? ted,
  String? exportId,
  int limitBajtu = kLimitSouboruNeodeslanych,
}) {
  final id = exportId ?? noveIdExportu();
  final kdy = _iso(ted ?? DateTime.now());

  Uint8List zakoduj(List<NeodeslanyZaznam> cast, int i, int n) {
    return Uint8List.fromList(utf8.encode(jsonEncode(<String, Object?>{
      'format': kFormatNeodeslanych,
      'verze': kVerzeFormatuNeodeslanych,
      'export_id': id,
      'vytvoreno': kdy,
      'cast': i,
      'casti': n,
      'zdroj': zdroj.toJson(),
      // Fotky a ostatní se nepřenášejí — v souboru jen počet (O-3 c).
      'nepreneseno': nepreneseno.toJson(),
      'pocty': pocetPodleDruhu(cast).podleDruhu,
      'zaznamy': [for (final z in cast) z.toJson()],
    }),),);
  }

  // Hlavička bez záznamů + rezerva na čísla částí a počty.
  final hlavicka = zakoduj(const [], 99, 99).length + 256;
  final casti = <List<NeodeslanyZaznam>>[];
  var aktualni = <NeodeslanyZaznam>[];
  var velikost = hlavicka;
  for (final z in zaznamy) {
    final delka = utf8.encode(jsonEncode(z.toJson())).length + 1;
    if (hlavicka + delka > limitBajtu) {
      throw const ExportNadLimit('zaznam_nad_limit');
    }
    if (velikost + delka > limitBajtu && aktualni.isNotEmpty) {
      casti.add(aktualni);
      aktualni = <NeodeslanyZaznam>[];
      velikost = hlavicka;
    }
    aktualni.add(z);
    velikost += delka;
  }
  if (aktualni.isNotEmpty || casti.isEmpty) casti.add(aktualni);
  if (casti.length > kMaxCastiExportu) {
    throw const ExportNadLimit('prilis_mnoho_casti');
  }
  final vysledek = <Uint8List>[
    for (var i = 0; i < casti.length; i++)
      zakoduj(casti[i], i + 1, casti.length),
  ];
  for (final b in vysledek) {
    // Pojistka: ⛔ nikdy nevydat soubor nad limit.
    if (b.length > limitBajtu) throw const ExportNadLimit('zaznam_nad_limit');
  }
  return vysledek;
}

/// Navržené jméno souboru (bez cesty).
String nazevSouboruExportu({
  required DateTime ted,
  required int cast,
  required int casti,
}) {
  String d2(int n) => n.toString().padLeft(2, '0');
  final l = ted.toLocal();
  final zaklad = 'glucobite-neodeslane-${l.year}${d2(l.month)}${d2(l.day)}-'
      '${d2(l.hour)}${d2(l.minute)}';
  return casti <= 1 ? '$zaklad.json' : '$zaklad-$cast-z-$casti.json';
}

/// Načtený soubor exportu.
@immutable
class BalikNeodeslanych {
  const BalikNeodeslanych({
    required this.exportId,
    required this.cast,
    required this.casti,
    required this.zdroj,
    required this.zaznamy,
    required this.nepreneseno,
  });

  final String exportId;
  final int cast;
  final int casti;
  final ZdrojNeodeslanych zdroj;
  final List<NeodeslanyZaznam> zaznamy;
  final NeprenesitelneNeodeslane nepreneseno;
}

/// ⭐ Přečte soubor exportu. ⛔ Nic nezapisuje. Vyhazuje [ChybaBaliku].
BalikNeodeslanych parsujBalik(Uint8List bajty) {
  if (bajty.length > kLimitSouboruNeodeslanych) {
    throw const ChybaBaliku('too_large');
  }
  if (bajty.isEmpty) throw const ChybaBaliku('empty');
  final Object? j;
  try {
    j = jsonDecode(utf8.decode(bajty));
  } catch (_) {
    throw const ChybaBaliku('not_json');
  }
  if (j is! Map || j['format'] != kFormatNeodeslanych) {
    throw const ChybaBaliku('format');
  }
  final verze = j['verze'];
  if (verze is! int) throw const ChybaBaliku('format');
  if (verze > kVerzeFormatuNeodeslanych) throw const ChybaBaliku('version');
  final id = j['export_id'];
  final seznam = j['zaznamy'];
  if (id is! String || id.isEmpty || seznam is! List) {
    throw const ChybaBaliku('format');
  }
  return BalikNeodeslanych(
    exportId: id,
    cast: _cele(j['cast']) ?? 1,
    casti: _cele(j['casti']) ?? 1,
    zdroj: ZdrojNeodeslanych.fromJson(j['zdroj']),
    zaznamy: [for (final z in seznam) NeodeslanyZaznam.fromJson(z)],
    nepreneseno: NeprenesitelneNeodeslane.fromJson(j['nepreneseno']),
  );
}

/// ⭐ O-2: je zpětně přečtený soubor TRVALÁ kopie toho, co jsme uložili?
/// Shoda id exportu, části a VŠECH klíčů záznamů. ⛔ Nečitelné ⇒ `false`.
bool overTrvalouKopii({
  required Uint8List ulozeno,
  required Uint8List? zpetne,
}) {
  if (zpetne == null) return false;
  try {
    final a = parsujBalik(ulozeno);
    final b = parsujBalik(zpetne);
    if (a.exportId != b.exportId || a.cast != b.cast) return false;
    if (a.zaznamy.length != b.zaznamy.length) return false;
    for (var i = 0; i < a.zaznamy.length; i++) {
      if (a.zaznamy[i].klic != b.zaznamy[i].klic ||
          a.zaznamy[i].druh != b.zaznamy[i].druh) {
        return false;
      }
    }
    return true;
  } catch (_) {
    return false;
  }
}

/// Dva stavy neodeslaných jsou „stejné" (mezi exportem a uvolněním nic
/// nepřibylo)? Porovnává počty podle druhu, frontu i fotky.
bool stejnyPocet(PocetNeodeslanych a, PocetNeodeslanych b) {
  if (a.blokujici != b.blokujici || a.fotky != b.fotky) return false;
  for (final d in kDruhyNeodeslanych) {
    if ((a.podleDruhu[d] ?? 0) != (b.podleDruhu[d] ?? 0)) return false;
  }
  return mapEquals(a.fronta, b.fronta);
}

// ─── Import (c2) a přechod z karantény (c3) ─────────────────────────────

/// Stav jedné položky náhledu importu.
enum StavPolozkyImportu {
  /// Nová — naimportuje se.
  nova,

  /// Stejný klíč už v telefonu je ⇒ přeskočí se (idempotence).
  uzExistuje,

  /// ⚠️ Možná duplicita (stejný druh, čas ±5 min, stejné množství) —
  /// ručně zadaný záznam má jiný klíč, server ho neodhalí.
  moznaDuplicita,

  /// Neprošla kontrolou (rozsah, budoucnost) ⇒ ⛔ import.
  neplatna,
}

@immutable
class PolozkaImportu {
  const PolozkaImportu(this.zaznam, this.stav, {this.duvod});

  final NeodeslanyZaznam zaznam;
  final StavPolozkyImportu stav;

  /// Proč neplatná (`rozsah`, `budoucnost`, `tvar`).
  final String? duvod;
}

/// Náhled importu (c2) / přenosu z karantény (c3).
@immutable
class NahledImportu {
  const NahledImportu({
    required this.polozky,
    required this.zdroj,
    required this.ciziZdroj,
  });

  final List<PolozkaImportu> polozky;
  final ZdrojNeodeslanych zdroj;

  /// Zdrojový server / účet ≠ aktuální ⇒ potvrzení „patří to mně" (MOJE).
  final bool ciziZdroj;

  Iterable<PolozkaImportu> _se(StavPolozkyImportu s) =>
      polozky.where((p) => p.stav == s);

  int get nove => _se(StavPolozkyImportu.nova).length;
  int get existujici => _se(StavPolozkyImportu.uzExistuje).length;
  int get duplicity => _se(StavPolozkyImportu.moznaDuplicita).length;
  int get neplatne => _se(StavPolozkyImportu.neplatna).length;

  /// Platné záznamy podle druhu (pro větu náhledu).
  PocetNeodeslanych get podleDruhu => pocetPodleDruhu(
        polozky
            .where((p) => p.stav != StavPolozkyImportu.neplatna)
            .map((p) => p.zaznam),
      );

  DateTime? get od => polozky.isEmpty
      ? null
      : polozky.map((p) => p.zaznam.cas).reduce((a, b) => a.isBefore(b) ? a : b);

  DateTime? get doCasu => polozky.isEmpty
      ? null
      : polozky.map((p) => p.zaznam.cas).reduce((a, b) => a.isAfter(b) ? a : b);
}

/// Výsledek [provedImport].
@immutable
class VysledekImportu {
  const VysledekImportu({
    required this.vlozeno,
    required this.preskoceno,
    required this.neplatne,
    required this.vyrizeneKlice,
  });

  final int vlozeno;

  /// Už existující + vynechané duplicity.
  final int preskoceno;
  final int neplatne;

  /// Klíče, které jsou VYŘÍZENÉ (vloženo / už bylo / vědomě vynecháno) —
  /// ty se smí smazat z karantény. Neplatné ⛔ (zůstávají, DK11).
  final Set<String> vyrizeneKlice;
}

// Meze JEN proti poškozenému / podvrženému souboru (záznamy vznikly
// v appce a prošly její validací). ⛔ Nic se nepřepočítává.
const double _glykemieMin = 0.5; // mmol/L — rozsah jako Dexcom / Syai (A8)
const double _glykemieMax = 40.0;
const double _davkaMax = 100.0; // = `kMaxOpravaDavkyU` (oprava v historii)

String? _duvodNeplatnosti(NeodeslanyZaznam z, DateTime ted) {
  if (z.cas.isAfter(ted.toUtc().add(kTolerantniBudoucnost))) {
    return 'budoucnost';
  }
  final d = z.data;
  bool mimo(double? v, double min, double max) =>
      v == null || !v.isFinite || v < min || v > max;
  switch (z.druh) {
    case 'glykemie':
      if (mimo(_cislo(d['value']), _glykemieMin, _glykemieMax)) {
        return 'rozsah';
      }
      if (_text(d['source']) == null || _text(d['local_uuid']) == null) {
        return 'tvar';
      }
    case 'davky':
      final a = _cislo(d['amount']);
      if (a == null || !a.isFinite || a <= 0 || a > _davkaMax) return 'rozsah';
      if (_text(d['insulin_type']) == null ||
          _text(d['insulin_name']) == null ||
          _text(d['source']) == null) {
        return 'tvar';
      }
    case 'jidla':
      final p = _cislo(d['portion_value']);
      if (p == null || !p.isFinite || p <= 0 || p > 100000) return 'rozsah';
      final s = _cislo(d['nutrition_carbs_g']);
      if (s != null && mimo(s, 0, 5000)) return 'rozsah';
      if (_text(d['meal_name_snapshot']) == null ||
          _text(d['portion_unit']) == null) {
        return 'tvar';
      }
    case 'hypo':
      final g = _cislo(d['carbs_grams']);
      if (g != null && mimo(g, 0, 1000)) return 'rozsah';
      final a = _cislo(d['amount']);
      if (a != null && mimo(a, 0, 1000)) return 'rozsah';
    case 'tlak':
      if (mimo(_cele(d['systolic'])?.toDouble(), 40, 300) ||
          mimo(_cele(d['diastolic'])?.toDouble(), 20, 250)) {
        return 'rozsah';
      }
      final p = _cele(d['pulse']);
      if (p != null && mimo(p.toDouble(), 20, 300)) return 'rozsah';
    case 'hba1c':
      if (mimo(_cislo(d['value']), 1, 250)) return 'rozsah';
    case 'vaha':
      if (mimo(_cislo(d['value']), 1, 700)) return 'rozsah';
  }
  return null;
}

bool _stejne(double? a, double? b, {double eps = 0.001}) =>
    a != null && b != null && (a - b).abs() < eps;

/// Existuje stejný klíč v telefonu?
Future<bool> _existuje(AppDatabase db, NeodeslanyZaznam z) async {
  final d = z.data;
  switch (z.druh) {
    case 'glykemie':
      return (await (db.select(db.glucoseReadingsTable)
                ..where((t) => t.localUuid.equals(z.klic)))
              .getSingleOrNull()) !=
          null;
    case 'davky':
      final uuid = _text(d['local_uuid']) ?? z.klic;
      return (await (db.select(db.insulinDosesTable)
                ..where(
                  (t) => t.idempotencyKey.equals(z.klic) |
                      t.localUuid.equals(uuid),
                ))
              .get())
          .isNotEmpty;
    case 'jidla':
      return (await (db.select(db.mealEventsTable)
                ..where((t) => t.localUuid.equals(z.klic)))
              .getSingleOrNull()) !=
          null;
    case 'hypo':
      // Lokální tabulka nemá UUID (klíč = id řádku) ⇒ přesná shoda polí.
      final cas = _cas(d['timestamp']);
      if (cas == null) return false;
      final radky = await (db.select(db.rescueEventsTable)
            ..where((t) => t.timestamp.equals(cas)))
          .get();
      return radky.any(
        (r) =>
            r.carbsGrams == _cislo(d['carbs_grams']) &&
            r.amount == _cislo(d['amount']) &&
            r.unitType == _text(d['unit_type']),
      );
    case 'tlak':
      return (await (db.select(db.bloodPressureTable)
                ..where((t) => t.idempotencyKey.equals(z.klic)))
              .get())
          .isNotEmpty;
    case 'hba1c':
      return (await (db.select(db.hba1cTable)
                ..where((t) => t.idempotencyKey.equals(z.klic)))
              .get())
          .isNotEmpty;
    case 'vaha':
      return (await (db.select(db.weightTable)
                ..where((t) => t.idempotencyKey.equals(z.klic)))
              .get())
          .isNotEmpty;
  }
  return false;
}

/// O-6 bod 6: je v telefonu záznam stejného druhu ±5 min se stejným
/// množstvím (ručně zadaný na novém serveru má jiný klíč)?
Future<bool> _moznaDuplicita(AppDatabase db, NeodeslanyZaznam z) async {
  final od = z.cas.subtract(kOknoDuplicity);
  final az = z.cas.add(kOknoDuplicity);
  final d = z.data;
  switch (z.druh) {
    case 'glykemie':
      final r = await (db.select(db.glucoseReadingsTable)
            ..where(
              (t) =>
                  t.isDeleted.equals(false) &
                  t.timestamp.isBetweenValues(od, az),
            ))
          .get();
      return r.any((x) => _stejne(x.value, _cislo(d['value']), eps: 0.05));
    case 'davky':
      final r = await (db.select(db.insulinDosesTable)
            ..where(
              (t) =>
                  t.isDeleted.equals(false) &
                  t.timestamp.isBetweenValues(od, az),
            ))
          .get();
      return r.any((x) => _stejne(x.amount, _cislo(d['amount'])));
    case 'jidla':
      final r = await (db.select(db.mealEventsTable)
            ..where(
              (t) =>
                  t.isDeleted.equals(false) &
                  t.eventTime.isBetweenValues(od, az),
            ))
          .get();
      return r.any(
        (x) =>
            _stejne(x.portionValue, _cislo(d['portion_value'])) &&
            x.portionUnit == _text(d['portion_unit']),
      );
    case 'hypo':
      final r = await (db.select(db.rescueEventsTable)
            ..where((t) => t.timestamp.isBetweenValues(od, az)))
          .get();
      final mnozstvi = _cislo(d['carbs_grams']) ?? _cislo(d['amount']);
      return r.any((x) => _stejne(x.carbsGrams ?? x.amount, mnozstvi));
    case 'tlak':
      final r = await (db.select(db.bloodPressureTable)
            ..where((t) => t.timestamp.isBetweenValues(od, az)))
          .get();
      return r.any(
        (x) =>
            x.systolic == _cele(d['systolic']) &&
            x.diastolic == _cele(d['diastolic']),
      );
    case 'hba1c':
      final r = await (db.select(db.hba1cTable)
            ..where((t) => t.measuredAt.isBetweenValues(od, az)))
          .get();
      return r.any((x) => _stejne(x.value, _cislo(d['value'])));
    case 'vaha':
      final r = await (db.select(db.weightTable)
            ..where((t) => t.measuredAt.isBetweenValues(od, az)))
          .get();
      return r.any((x) => _stejne(x.value, _cislo(d['value'])));
  }
  return false;
}

/// ⭐ Náhled importu: kontrola, idempotence, možné duplicity. ⛔ Nic nemění.
Future<NahledImportu> pripravNahledImportu(
  AppDatabase db, {
  required List<NeodeslanyZaznam> zaznamy,
  required ZdrojNeodeslanych zdroj,
  required String? aktualniServer,
  required int? aktualniUcet,
  DateTime? ted,
}) async {
  final kdy = ted ?? DateTime.now();
  final polozky = <PolozkaImportu>[];
  final videne = <String>{};
  for (final z in zaznamy) {
    final duvod = _duvodNeplatnosti(z, kdy);
    if (duvod != null) {
      polozky.add(PolozkaImportu(z, StavPolozkyImportu.neplatna, duvod: duvod));
      continue;
    }
    // Tentýž klíč 2× v jednom souboru ⇒ podruhé „už existuje".
    if (!videne.add('${z.druh}|${z.klic}') || await _existuje(db, z)) {
      polozky.add(PolozkaImportu(z, StavPolozkyImportu.uzExistuje));
      continue;
    }
    if (await _moznaDuplicita(db, z)) {
      polozky.add(PolozkaImportu(z, StavPolozkyImportu.moznaDuplicita));
      continue;
    }
    polozky.add(PolozkaImportu(z, StavPolozkyImportu.nova));
  }
  return NahledImportu(
    polozky: List<PolozkaImportu>.unmodifiable(polozky),
    zdroj: zdroj,
    ciziZdroj: !zdroj.jeStejny(server: aktualniServer, userId: aktualniUcet),
  );
}

/// ⭐ Proveď import: záznamy do živých tabulek jako NEODESLANÉ (`pending`)
/// AKTUÁLNÍHO účtu, s PŮVODNÍM klíčem (server deduplikuje podle
/// `idempotency_key`). Klíč, který mezitím přibyl, se přeskočí.
///
/// [vynechatDuplicity] `true` ⇒ možné duplicity se nevloží (vědomé
/// rozhodnutí v náhledu). ⛔ Hodnoty se nemění (množství, čas, výživa).
/// Vazby na serverová id (jídlo z katalogu, návrh dávky, záznam jídla) se
/// zachovají JEN na stejném serveru — jinde by ukazovaly na cizí záznamy.
Future<VysledekImportu> provedImport(
  AppDatabase db, {
  required NahledImportu nahled,
  required int userId,
  required String? aktualniServer,
  bool vynechatDuplicity = true,
  DateTime? ted,
}) async {
  final kdy = (ted ?? DateTime.now()).toUtc();
  final stejnyServer =
      aktualniServer != null && nahled.zdroj.server == aktualniServer;
  var vlozeno = 0;
  var preskoceno = 0;
  var neplatne = 0;
  final vyrizene = <String>{};
  await db.transaction(() async {
    for (final p in nahled.polozky) {
      final z = p.zaznam;
      switch (p.stav) {
        case StavPolozkyImportu.neplatna:
          neplatne++;
          continue;
        case StavPolozkyImportu.uzExistuje:
          preskoceno++;
          vyrizene.add(z.klic);
          continue;
        case StavPolozkyImportu.moznaDuplicita:
          if (vynechatDuplicity) {
            preskoceno++;
            vyrizene.add(z.klic);
            continue;
          }
        case StavPolozkyImportu.nova:
          break;
      }
      // Idempotence i proti souběhu (mezitím přibylo).
      if (await _existuje(db, z)) {
        preskoceno++;
        vyrizene.add(z.klic);
        continue;
      }
      await _vloz(db, z, userId: userId, stejnyServer: stejnyServer, ted: kdy);
      vlozeno++;
      vyrizene.add(z.klic);
    }
  });
  debugPrint('[Neodeslane] import: vlozeno $vlozeno, preskoceno $preskoceno, '
      'neplatnych $neplatne (zdroj ${nahled.zdroj.otiskServeru ?? '?'})');
  return VysledekImportu(
    vlozeno: vlozeno,
    preskoceno: preskoceno,
    neplatne: neplatne,
    vyrizeneKlice: vyrizene,
  );
}

Future<void> _vloz(
  AppDatabase db,
  NeodeslanyZaznam z, {
  required int userId,
  required bool stejnyServer,
  required DateTime ted,
}) async {
  final d = z.data;
  final vytvoreno = _cas(d['created_at_local']) ?? ted;
  const pending = Value('pending');
  switch (z.druh) {
    case 'glykemie':
      await db.into(db.glucoseReadingsTable).insert(
            GlucoseReadingsTableCompanion.insert(
              localUuid: z.klic,
              userId: userId,
              value: _cislo(d['value'])!,
              timestamp: _cas(d['timestamp']) ?? z.cas,
              source: _text(d['source'])!,
              sensorSerial: Value(_text(d['sensor_serial'])),
              rawValue: Value(_cele(d['raw_value'])),
              isCalibration: Value(d['is_calibration'] == true),
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
    case 'davky':
      await db.into(db.insulinDosesTable).insert(
            InsulinDosesTableCompanion.insert(
              localUuid: _text(d['local_uuid']) ?? z.klic,
              userId: userId,
              amount: _cislo(d['amount'])!,
              insulinType: _text(d['insulin_type'])!,
              insulinName: _text(d['insulin_name'])!,
              timestamp: _cas(d['timestamp']) ?? z.cas,
              source: _text(d['source'])!,
              penSerial: Value(_text(d['pen_serial'])),
              idempotencyKey: z.klic,
              note: Value(_text(d['note'])),
              insulinSubtype: Value(_text(d['insulin_subtype'])),
              mealEventId:
                  Value(stejnyServer ? _cele(d['meal_event_id']) : null),
              bolusSuggestionId:
                  Value(stejnyServer ? _cele(d['bolus_suggestion_id']) : null),
              isPrime: Value(d['is_prime'] == true),
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
    case 'jidla':
      // Katalog nového serveru má jiná id ⇒ jinde jen jméno (server ho
      // vezme jako `meal_name_override`, `_eventToPayload`). Na stejném
      // serveru: lokální katalog, jinak záporné serverové id (FOOD05).
      var mealId = 0;
      final serverMealId = _cele(d['meal_server_id']);
      if (stejnyServer && serverMealId != null && serverMealId > 0) {
        final m = await (db.select(db.mealsTable)
              ..where((t) => t.serverId.equals(serverMealId)))
            .getSingleOrNull();
        mealId = m?.id ?? -serverMealId;
      }
      await db.into(db.mealEventsTable).insert(
            MealEventsTableCompanion.insert(
              localUuid: z.klic,
              userId: userId,
              mealId: mealId,
              mealNameSnapshot: _text(d['meal_name_snapshot'])!,
              categorySnapshot: Value(_text(d['category_snapshot'])),
              portionValue: _cislo(d['portion_value'])!,
              portionUnit: _text(d['portion_unit'])!,
              eventTime: _cas(d['event_time']) ?? z.cas,
              note: Value(_text(d['note'])),
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
              nutritionCarbsG: Value(_cislo(d['nutrition_carbs_g'])),
              nutritionKcal: Value(_cislo(d['nutrition_kcal'])),
              nutritionProteinG: Value(_cislo(d['nutrition_protein_g'])),
              nutritionFatG: Value(_cislo(d['nutrition_fat_g'])),
              nutritionFiberG: Value(_cislo(d['nutrition_fiber_g'])),
            ),
          );
      // Záznamy jídel se odesílají přes frontu (`_pushMealEvents`).
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: z.klic,
        operation: 'create',
      );
    case 'hypo':
      await db.into(db.rescueEventsTable).insert(
            RescueEventsTableCompanion.insert(
              userId: userId,
              timestamp: _cas(d['timestamp']) ?? z.cas,
              unitType: Value(_text(d['unit_type'])),
              amount: Value(_cislo(d['amount'])),
              note: Value(_text(d['note'])),
              carbsGrams: Value(_cislo(d['carbs_grams'])),
              carbsSource: Value(_text(d['carbs_source'])),
              carbType: Value(_text(d['carb_type'])),
              rescueItemKey: Value(_text(d['rescue_item_key'])),
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
    case 'tlak':
      await db.into(db.bloodPressureTable).insert(
            BloodPressureTableCompanion.insert(
              userId: userId,
              timestamp: _cas(d['timestamp']) ?? z.cas,
              systolic: _cele(d['systolic'])!,
              diastolic: _cele(d['diastolic'])!,
              pulse: Value(_cele(d['pulse'])),
              arm: Value(_text(d['arm'])),
              position: Value(_text(d['position'])),
              note: Value(_text(d['note'])),
              idempotencyKey: z.klic,
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
    case 'hba1c':
      await db.into(db.hba1cTable).insert(
            Hba1cTableCompanion.insert(
              userId: userId,
              measuredAt: _cas(d['measured_at']) ?? z.cas,
              value: _cislo(d['value'])!,
              note: Value(_text(d['note'])),
              idempotencyKey: z.klic,
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
    case 'vaha':
      await db.into(db.weightTable).insert(
            WeightTableCompanion.insert(
              userId: userId,
              measuredAt: _cas(d['measured_at']) ?? z.cas,
              value: _cislo(d['value'])!,
              note: Value(_text(d['note'])),
              idempotencyKey: z.klic,
              syncStatus: pending,
              createdAtLocal: vytvoreno,
              updatedAtLocal: ted,
            ),
          );
  }
}

// ─── Karanténa (c3 „odeslat až na nový server") ─────────────────────────

/// Jeden řádek karantény.
@immutable
class RadekKaranteny {
  const RadekKaranteny({
    required this.id,
    required this.zaznam,
    required this.zdroj,
    required this.zdrojOtisk,
    required this.cilServer,
    required this.cilUcet,
    required this.stav,
  });

  final int id;
  final NeodeslanyZaznam zaznam;
  final ZdrojNeodeslanych zdroj;
  final String zdrojOtisk;
  final String cilServer;
  final String? cilUcet;

  /// `ceka` / `odmitnuto`.
  final String stav;
}

/// Souhrn karantény pro dialog a pruh.
@immutable
class KarantenaSouhrn {
  const KarantenaSouhrn(this.radky);

  static const KarantenaSouhrn prazdna = KarantenaSouhrn(<RadekKaranteny>[]);

  final List<RadekKaranteny> radky;

  bool get jePrazdna => radky.isEmpty;
  int get pocet => radky.length;

  /// Podle druhu (pro „2 jídla, 1 dávka").
  PocetNeodeslanych get podleDruhu =>
      pocetPodleDruhu(radky.map((r) => r.zaznam));

  /// Dávky v karanténě (NEJSOU v IOB nového účtu — jen text, ⛔ výpočet).
  int get davky => radky.where((r) => r.zaznam.druh == 'davky').length;

  DateTime? get od => radky.isEmpty
      ? null
      : radky.map((r) => r.zaznam.cas).reduce((a, b) => a.isBefore(b) ? a : b);

  DateTime? get doCasu => radky.isEmpty
      ? null
      : radky.map((r) => r.zaznam.cas).reduce((a, b) => a.isAfter(b) ? a : b);

  ZdrojNeodeslanych? get zdroj => radky.isEmpty ? null : radky.first.zdroj;

  /// Řádky, které smí přenést účet [klicAktualnihoUctu] (`origin|id`):
  /// čekají, patří PRVNÍMU účtu po změně serveru (§3.7 c3 bod 4).
  List<RadekKaranteny> prenositelneUctem(String? klicAktualnihoUctu) {
    if (klicAktualnihoUctu == null) return const <RadekKaranteny>[];
    return radky
        .where((r) => r.stav == 'ceka' && r.cilUcet == klicAktualnihoUctu)
        .toList();
  }

  bool lzePrenest(String? klicAktualnihoUctu) =>
      prenositelneUctem(klicAktualnihoUctu).isNotEmpty;
}

/// Načti karanténu. Poškozený řádek se ⛔ nezahodí potichu — vrátí se jako
/// řádek s druhem z tabulky a prázdnými daty (náhled ho označí neplatným).
Future<KarantenaSouhrn> nactiKarantenu(AppDatabase db) async {
  final radky = <RadekKaranteny>[];
  for (final r in await db.radkyKaranteny()) {
    NeodeslanyZaznam z;
    try {
      z = NeodeslanyZaznam.fromJson(jsonDecode(r['data'] as String));
    } catch (_) {
      z = NeodeslanyZaznam(
        druh: r['druh'] as String,
        klic: r['klic'] as String,
        cas: DateTime.fromMillisecondsSinceEpoch(
          r['cas_ms'] as int,
          isUtc: true,
        ),
        data: const <String, Object?>{},
      );
    }
    radky.add(RadekKaranteny(
      id: r['id'] as int,
      zaznam: z,
      zdroj: ZdrojNeodeslanych(
        server: r['zdroj_server'] as String?,
        userId: r['zdroj_ucet'] as int?,
      ),
      zdrojOtisk: r['zdroj_otisk'] as String,
      cilServer: r['cil_server'] as String,
      cilUcet: r['cil_ucet'] as String?,
      stav: r['stav'] as String,
    ),);
  }
  return KarantenaSouhrn(List<RadekKaranteny>.unmodifiable(radky));
}

/// ⭐ §3.7 c3 bod 2: přesuň přenositelné neodeslané záznamy do karantény
/// (jen při změně SERVERU) a pak vyčisti živé neodeslané (vč. toho, co se
/// nepřenáší — volající to předem řekl počtem). Pořadí je ZÁMĚRNÉ:
/// nejdřív zápis do karantény + kontrola počtu, teprve pak mazání
/// (spadne-li cokoli mezi, data jsou 2×, ⛔ nikdy 0×).
Future<int> presunDoKaranteny(
  AppDatabase db, {
  required SberNeodeslanych sber,
  required ZdrojNeodeslanych zdroj,
  required String cilServer,
  SharedPreferences? prefs,
  DateTime? ted,
}) async {
  final otisk = zdroj.otiskUctu ?? zdroj.otiskServeru ?? '?';
  await db.transaction(() async {
    for (final z in sber.zaznamy) {
      await db.vlozDoKaranteny(
        druh: z.druh,
        klic: z.klic,
        cas: z.cas,
        dataJson: jsonEncode(z.toJson()),
        zdrojOtisk: otisk,
        zdrojServer: zdroj.server ?? '?',
        zdrojUcet: zdroj.userId,
        cilServer: cilServer,
        ted: ted,
      );
    }
  });
  final ulozene = (await nactiKarantenu(db))
      .radky
      .where((r) => r.zdrojOtisk == otisk)
      .map((r) => '${r.zaznam.druh}|${r.zaznam.klic}')
      .toSet();
  for (final z in sber.zaznamy) {
    if (!ulozene.contains('${z.druh}|${z.klic}')) {
      throw StateError('karantena: zaznam se neulozil -> nic nemazu');
    }
  }
  await db.zahodNeodeslane(prefs: prefs);
  debugPrint('[Neodeslane] do karanteny: ${sber.zaznamy.length} zaznamu '
      '(zdroj ${zdroj.otiskServeru ?? '?'}, cil ${otiskOriginu(cilServer)})');
  return sber.zaznamy.length;
}

/// ⭐ §3.7 c3 bod 3: přechod z karantény = STEJNÝ kód jako import (c2).
/// Vrací výsledek importu; vyřízené řádky se z karantény smažou, neplatné
/// zůstávají (DK11 — pruh svítí dál).
Future<VysledekImportu> prenesZKaranteny(
  AppDatabase db, {
  required List<RadekKaranteny> radky,
  required NahledImportu nahled,
  required int userId,
  required String aktualniServer,
  bool vynechatDuplicity = true,
}) async {
  final v = await provedImport(
    db,
    nahled: nahled,
    userId: userId,
    aktualniServer: aktualniServer,
    vynechatDuplicity: vynechatDuplicity,
  );
  await db.smazZKaranteny(
    idcka: [
      for (final r in radky)
        if (v.vyrizeneKlice.contains(r.zaznam.klic)) r.id,
    ],
  );
  debugPrint('[Neodeslane] preneseno z karanteny ${v.vlozeno} zaznamu '
      'z jineho serveru (otisk ${nahled.zdroj.otiskServeru ?? '?'})');
  return v;
}

/// Soubor(y) exportu z karantény (po zdrojích — každý zdroj vlastní export).
List<({ZdrojNeodeslanych zdroj, List<NeodeslanyZaznam> zaznamy})>
    skupinyKaranteny(KarantenaSouhrn k) {
  final mapa = <String, List<RadekKaranteny>>{};
  for (final r in k.radky) {
    mapa.putIfAbsent(r.zdrojOtisk, () => <RadekKaranteny>[]).add(r);
  }
  return [
    for (final s in mapa.values)
      (zdroj: s.first.zdroj, zaznamy: [for (final r in s) r.zaznam]),
  ];
}
