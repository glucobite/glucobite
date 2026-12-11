// „Moje zdroje dat" — model odpovědi `GET/PUT /api/v1/data-sources` (2026-09).
//
// ⭐ MOBIL NEMÁ VLASTNÍ SEZNAM ZDROJŮ. Pořadí, klíče i popisky (`label`)
// přicházejí ze serveru. Když přibude nový wearable, appka ho ukáže BEZ nové
// verze — proto tu není žádný pevný výčet zdrojů (jen volitelné ikony podle
// klíče, viz `health_hub_page.dart`, a i ty mají fallback).
//
// ⛔ TOHLE JE POPISNÁ / DOHLEDOVÁ VRSTVA. `intent` říká „chci, aby se tenhle
//    zdroj hlídal", nic víc. NIKDY nesmí ovlivnit alarmy glykémie, CGM sync
//    ani výpočet bolusu/IOB — ty se o téhle vrstvě vůbec nedozví.
import 'package:flutter/foundation.dart';

/// Co uživatel o zdroji řekl. Drátové hodnoty MUSÍ sedět se serverem
/// (`use` · `dont_use` · `pause`), jinak PUT skončí 422.
enum DataSourceIntent {
  use('use'),
  dontUse('dont_use'),
  pause('pause');

  const DataSourceIntent(this.wire);

  /// Řetězec, jak ho posílá/přijímá server.
  final String wire;

  /// `null` = uživatel se zatím nevyjádřil (server posílá `null`) NEBO novější
  /// server poslal hodnotu, kterou tahle verze appky nezná. Obojí se v UI
  /// ukazuje jako „nevybráno" — ⛔ nikdy se z toho nedomýšlí `use`.
  static DataSourceIntent? fromWire(Object? raw) {
    if (raw is! String) return null;
    for (final v in values) {
      if (v.wire == raw) return v;
    }
    return null;
  }
}

/// Stav zdroje, jak ho vyhodnotil SERVER. Mobil ho jen zobrazuje.
enum DataSourceState {
  ok,
  stale,
  neverArrived,
  pending,
  notConnected,
  notUsed,
  paused,

  /// ⭐ FAIL-SAFE: sem spadne cokoli, co appka nezná. Novější backend může
  /// přidat stav a starší appka nesmí spadnout na výjimce — ukáže „neznámý",
  /// což je zároveň pravda (pravidlo pozitivní detekce: NEVÍME ≠ OK).
  unknown;

  static DataSourceState fromWire(Object? raw) {
    switch (raw) {
      case 'ok':
        return DataSourceState.ok;
      case 'stale':
        return DataSourceState.stale;
      case 'never_arrived':
        return DataSourceState.neverArrived;
      case 'pending':
        return DataSourceState.pending;
      case 'not_connected':
        return DataSourceState.notConnected;
      case 'not_used':
        return DataSourceState.notUsed;
      case 'paused':
        return DataSourceState.paused;
      default:
        return DataSourceState.unknown;
    }
  }
}

/// „Paradox" (2026-09): uživatel řekl `dont_use` / `pause`, a přesto z toho
/// zdroje CHODÍ čerstvá data. Který text má UI ukázat — čistá logika bez
/// l10n, aby šla otestovat bez Flutter SDK (viz `data_source_test.dart`).
///
/// ⭐ Tohle je JEN informace pro uživatele. Zdroj zůstává vynechaný
///    z hlídání (`state` je dál `not_used` / `paused`) — rozpor ⛔ NENÍ důvod
///    začít zase hlídat; to udělá až uživatel klepnutím na „Zapnout".
enum DataSourceReceivingNotice {
  /// Nic nekreslit (výchozí — a jediná bezpečná hodnota, když nevíme).
  none,

  /// `intent == dont_use` a data chodí → `dataSourceReceivingWhileNotUsed`.
  whileNotUsed,

  /// `intent == pause` a data chodí → `dataSourceReceivingWhilePaused`.
  whilePaused;

  /// ⛔ Blok se kreslí JEN když server výslovně řekl `receiving_anyway=true`
  /// A ZÁROVEŇ appka rozumí záměru (`dont_use` / `pause`). `use` nebo `null`
  /// (nevyjádřil se / neznámá hodnota) ⇒ [none] — nemá smysl říkat „chodí
  /// data, ale máte to vypnuté", když nevíme, že to je vypnuté.
  static DataSourceReceivingNotice forSource(DataSource s) {
    if (!s.receivingAnyway) return DataSourceReceivingNotice.none;
    switch (s.intent) {
      case DataSourceIntent.dontUse:
        return DataSourceReceivingNotice.whileNotUsed;
      case DataSourceIntent.pause:
        return DataSourceReceivingNotice.whilePaused;
      case DataSourceIntent.use:
      case null:
        return DataSourceReceivingNotice.none;
    }
  }
}

/// Jeden zdroj dat (řádek z `GET /api/v1/data-sources`).
@immutable
class DataSource {
  const DataSource({
    required this.key,
    required this.label,
    required this.state,
    this.intent,
    this.setBy,
    this.updatedAt,
    this.connected,
    this.since,
    this.lastDataAt,
    this.hint,
    this.hintKey,
    this.receivingAnyway = false,
  });

  /// Serverový klíč (`garmin` · `oura` · `health_connect` · cokoli dalšího).
  final String key;

  /// Popisek pro uživatele — ⭐ přichází ze serveru, appka ho NEPŘEKLÁDÁ.
  final String label;

  /// Volba uživatele; `null` = nevyjádřil se (viz [DataSourceIntent.fromWire]).
  final DataSourceIntent? intent;

  /// Kdo volbu zapsal (`user` / `wizard` / …). Jen informativní.
  final String? setBy;

  /// Kdy byla volba naposledy změněna (místní čas).
  final DateTime? updatedAt;

  /// ⚠️ TRI-STAV — `true` / `false` / `null`.
  ///
  /// `null` = ⛔ **„NEUMÍME ZJISTIT"** (typicky Health Connect, kde server
  /// nevidí, jestli je oprávnění uděleno), ⛔ **NE** „není připojeno".
  /// V tomhle projektu je to tvrdé pravidlo: víme OK / víme problém / NEVÍME.
  /// ⛔ Nikdy z toho nedělat `bool` s defaultem — `?? false` by z „nevíme"
  ///    udělalo „nemá" a UI by lhalo.
  final bool? connected;

  /// Stav vyhodnocený serverem (fail-safe → [DataSourceState.unknown]).
  final DataSourceState state;

  /// **OD KDY zdroj máme** (místní čas) = kdy vznikl token / kdy uživatel
  /// zdroj připojil. ⛔ NENÍ to čas posledních dat — to je [lastDataAt].
  ///
  /// 🪤 W-4 (audit 2026-09): dřívější komentář tvrdil „u `ok` čas posledních
  ///    dat, u `stale` kdy data přestala chodit" a hub podle toho kreslil
  ///    „data chodí (před 200 d)" / „data nechodí od {datum tokenu}" — tedy
  ///    lhal, protože server v `since` posílá vznik tokenu. Pro `ok`/`stale`
  ///    se `since` v UI ⛔ NEPOUŽÍVÁ; má smysl jen u `pending` a
  ///    `never_arrived` („připojeno X dní a nic nedorazilo").
  ///
  /// `null` = server ho neposlal → UI si ho NEDOMÝŠLÍ.
  final DateTime? since;

  /// **KDY NAPOSLEDY DORAZILA DATA** (místní čas) — pole `last_data_at`
  /// v `GET /api/v1/data-sources`. Tohle je správná kotva pro `ok` („data
  /// chodí (před 3 min)") i `stale` („data nechodí od 6. 9.").
  ///
  /// ⚠️ Pole přibývá na serveru paralelně (2026-09) — starší server ho vůbec
  /// neposílá. Proto `null` = „nevíme" a UI pak ukáže stav BEZ času.
  /// ⛔ NIKDY se místo něj nedosazuje [since] — to je přesně chyba W-4.
  final DateTime? lastDataAt;

  /// Rada „co s tím" — server ji posílá JEN když je co řešit. `null` = nic
  /// neukazovat (⛔ žádný prázdný řádek ani zástupný text).
  ///
  /// ⚠️ Věta je ze serveru **česky** (registr ji nepřekládá). Od 2026-09-10
  /// chodí vedle ní [hintKey] a UI má větu použít jen jako **fallback** —
  /// viz `localizedDataSourceHint` v `presentation/pages/health/`.
  final String? hint;

  /// 🌐 Stabilní klíč téže rady (pole `hint_key`, 2026-09-10) — např.
  /// `oura_open_app`. Appka si k němu má text v ARB (cs / en / sk) a
  /// ⭐ preferuje ho před [hint], protože jazyk uživatele zná jen ona
  /// (server ho neumí: `Accept-Language` neposíláme a profil slovenštinu
  /// nezná — mapuje ji na `en`).
  ///
  /// `null` = starší server (pole neposlal) ⇒ ukázat [hint]. Klíč, který
  /// tahle verze appky nezná (nový wearable v registru), ⇒ taky [hint].
  /// ⛔ Klíč sám se uživateli NIKDY neukazuje.
  final String? hintKey;

  /// **PARADOX** (pole `receiving_anyway`, 2026-09): `true` ⟺ uživatel má
  /// `intent` = `dont_use` nebo `pause`, a přesto z tohoto zdroje chodí čerstvá
  /// data, která dorazila AŽ PO jeho volbě. Server k tomu vyplní i
  /// [lastDataAt]. ⛔ `state` zůstává `not_used` / `paused` a zdroj zůstává
  /// vynechaný z hlídání — tohle je jen informace pro uživatele.
  ///
  /// 🪤 Na rozdíl od [connected] tu NENÍ tri-stav, ale `bool` s defaultem
  ///    `false` — a to ZÁMĚRNĚ. „Nevíme" a „není rozpor" tu vedou ke stejné
  ///    akci (nekreslit nic), a `false` je bezpečná strana: radši rozpor
  ///    neukázat, než ho vymyslet z ničeho. Starší server pole neposílá a
  ///    nesmí shodit novější appku.
  final bool receivingAnyway;

  /// Který text „paradoxu" ukázat (viz [DataSourceReceivingNotice]).
  DataSourceReceivingNotice get receivingNotice =>
      DataSourceReceivingNotice.forSource(this);

  /// Server posílá ISO 8601 v UTC; do UI patří místní čas (stejně jako
  /// `GarminDevice._parse` v `garmin_pair_api_client.dart`).
  static DateTime? _parseDate(Object? value) {
    if (value is! String || value.trim().isEmpty) return null;
    return DateTime.tryParse(value)?.toLocal();
  }

  /// ⭐ Tolerantní parsování: žádné pole kromě `key` nesmí shodit celý
  /// seznam. Chybějící `label` se nahradí klíčem, ať uživatel aspoň vidí,
  /// o který zdroj jde.
  factory DataSource.fromJson(Map<String, dynamic> json) {
    final rawKey = json['key'];
    final key = rawKey is String ? rawKey.trim() : '';
    final rawLabel = json['label'];
    final label = rawLabel is String && rawLabel.trim().isNotEmpty
        ? rawLabel.trim()
        : key;
    final rawConnected = json['connected'];
    final rawHint = json['hint'];
    final rawHintKey = json['hint_key'];
    final rawReceiving = json['receiving_anyway'];
    return DataSource(
      key: key,
      label: label,
      intent: DataSourceIntent.fromWire(json['intent']),
      setBy: json['set_by'] is String ? json['set_by'] as String : null,
      updatedAt: _parseDate(json['updated_at']),
      // ⚠️ Tri-stav: cokoli, co není přesně bool, je `null` = nevíme.
      connected: rawConnected is bool ? rawConnected : null,
      state: DataSourceState.fromWire(json['state']),
      since: _parseDate(json['since']),
      // ⭐ Tolerantně: chybějící / `null` / nerozparsovatelné `last_data_at`
      // ⇒ `null`, ⛔ žádná výjimka — starší server nesmí shodit novější appku.
      lastDataAt: _parseDate(json['last_data_at']),
      hint: rawHint is String && rawHint.trim().isNotEmpty
          ? rawHint.trim()
          : null,
      // 🌐 Stejně tolerantně jako `hint`: chybějící / `null` / prázdný /
      // ne-řetězec ⇒ `null` (starší server), ⛔ žádná výjimka.
      hintKey: rawHintKey is String && rawHintKey.trim().isNotEmpty
          ? rawHintKey.trim()
          : null,
      // ⭐ Tolerantně: JEN přesně `true` zapne blok. Chybějící pole, `null`,
      // řetězec "true", číslo… ⇒ `false` (bezpečná strana, viz komentář
      // u pole). ⛔ Žádná výjimka.
      receivingAnyway: rawReceiving == true,
    );
  }

  /// Kopie s jinou volbou — pro optimistický zápis v UI (a jeho vrácení).
  ///
  /// ⭐ `receivingAnyway` se KOPÍRUJE beze změny (je to serverový fakt, appka
  /// ho ani nevymýšlí, ani nemaže). Že po optimistickém „Zapnout" blok
  /// zmizí, zajišťuje [DataSourceReceivingNotice.forSource] — pro `use`
  /// vrací `none` bez ohledu na příznak. 🪤 Kdyby se tu příznak shazoval na
  /// `false`, vrácení po chybě PUT (`_replaceIntent` volá `copyWithIntent`
  /// na už změněné kopii) by blok ztratilo, ačkoli ho server poslal.
  DataSource copyWithIntent(DataSourceIntent? intent) => DataSource(
        key: key,
        label: label,
        intent: intent,
        setBy: setBy,
        updatedAt: updatedAt,
        connected: connected,
        state: state,
        since: since,
        lastDataAt: lastDataAt,
        hint: hint,
        hintKey: hintKey,
        receivingAnyway: receivingAnyway,
      );

  /// Rozparsuje pole `sources` z odpovědi GET i PUT (mají stejný tvar).
  /// Řádky bez `key` se ZAHODÍ — bez klíče se nedají ani zobrazit, ani
  /// zapsat, a shodit kvůli nim celý seznam by bylo horší.
  static List<DataSource> listFromResponse(Map<String, dynamic>? json) {
    final raw = json?['sources'];
    if (raw is! List) return const <DataSource>[];
    final out = <DataSource>[];
    for (final row in raw) {
      if (row is! Map) continue;
      final ds = DataSource.fromJson(row.cast<String, dynamic>());
      if (ds.key.isEmpty) continue;
      out.add(ds);
    }
    return out;
  }
}
