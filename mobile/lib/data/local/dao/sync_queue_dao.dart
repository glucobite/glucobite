import 'package:drift/drift.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/tables/sync_queue_table.dart';

part 'sync_queue_dao.g.dart';

@DriftAccessor(tables: [SyncQueueTable])
class SyncQueueDao extends DatabaseAccessor<AppDatabase>
    with _$SyncQueueDaoMixin {
  SyncQueueDao(super.db);

  /// L-04 (Codex audit 2026-07): dead-letter práh. Položka, která dosáhne
  /// tolika pokusů, vypadne z normální fronty (`getPending` ji přeskočí) →
  /// vadné položky (trvalá 4xx / schema chyba) přestanou retryovat věčně a
  /// nezdrží novější sync. Diagnostika přes [countDead] / [getDead].
  /// ⭐ M65 (V4-F1): výpadek serveru (síť / 5xx) se sem ⛔ nedopočítá —
  /// [zaznamenatVypadek] se zastaví na `maxSyncAttempts - 1`.
  static const int maxSyncAttempts = 8;

  /// Vrátí nejstarší položky připravené k pushi.
  ///
  /// L-04: FILTRUJE „mrtvé" položky (`attempts >= maxSyncAttempts`) — ty už se
  /// neopakují (dead-letter). Navíc jednoduchý per-položkový backoff: položku,
  /// která nedávno selhala (`attempts > 0`), přeskočí, dokud neuplyne
  /// exponenciální okno od posledního pokusu ([_backoffWindow]). Backoff čte
  /// `last_attempt` z EXISTUJÍCÍHO sloupce (žádná schema změna).
  ///
  /// POZN.: filtr dead + backoff se dělá v Dartu AŽ po SQL selectu (řazeno dle
  /// `created_at`), takže `limit` platí na už-připravené položky, ne na syrové
  /// řádky — mrtvé/čekající položky tedy nikdy nevyplýtvají okno `limit`.
  Future<List<SyncQueueRow>> getPending({int limit = 50}) async {
    final now = DateTime.now();
    final rows = await (select(syncQueueTable)
          ..where((t) => t.attempts.isSmallerThanValue(maxSyncAttempts))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)]))
        .get();
    final ready = <SyncQueueRow>[];
    for (final r in rows) {
      if (_isBackingOff(r, now)) continue;
      ready.add(r);
      if (ready.length >= limit) break;
    }
    return ready;
  }

  /// Všechny položky ve frontě (VČETNĚ dead-letter i backoff), nejstarší první.
  ///
  /// Používá self-heal orphan-detekce v `SyncService._pushMealEvents`: musí
  /// vidět i mrtvé/čekající položky, jinak by je považovala za „nezařazené" a
  /// znovu je enqueovala (= duplikát + reset dead-letteru). NEpoužívat pro push.
  Future<List<SyncQueueRow>> getAllQueued({int limit = 500}) {
    return (select(syncQueueTable)
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)])
          ..limit(limit))
        .get();
  }

  /// Živý stream „aktivní" fronty (bez dead-letter položek), pro UI odznak.
  /// Backoff se ZDE NEaplikuje — počet by jinak blikal podle časování.
  Stream<List<SyncQueueRow>> watchPending({int limit = 50}) {
    return (select(syncQueueTable)
          ..where((t) => t.attempts.isSmallerThanValue(maxSyncAttempts))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)])
          ..limit(limit))
        .watch();
  }

  /// L-04: počet dead-letter položek (attempts >= max) — „X položek vyžaduje
  /// pozornost". Napojeno na O-02 outcome + debug screen.
  Future<int> countDead() async {
    final cnt = syncQueueTable.id.count();
    final row = await (selectOnly(syncQueueTable)
          ..addColumns([cnt])
          ..where(syncQueueTable.attempts
              .isBiggerOrEqualValue(maxSyncAttempts),))
        .getSingle();
    return row.read(cnt) ?? 0;
  }

  /// Živý stream počtu dead-letter položek (pro UI varování).
  Stream<int> watchDeadCount() {
    final cnt = syncQueueTable.id.count();
    return (selectOnly(syncQueueTable)
          ..addColumns([cnt])
          ..where(syncQueueTable.attempts
              .isBiggerOrEqualValue(maxSyncAttempts),))
        .map((row) => row.read(cnt) ?? 0)
        .watchSingle();
  }

  /// ⭐ O-V4O-2 → B (majitel 26. 9. 2026 „dle doporučení", V5-Z1): položka,
  /// která se nedaří odeslat (server ji opakovaně odmítá 5xx / výpadek) déle
  /// než tohle, se v appce ukáže jako ⚠ „nejde odeslat". ⛔ Nic se nemaže,
  /// zkouší se dál (tichá ztráta je horší než trvalé upozornění).
  static const Duration nejdeOdeslatPo = Duration(days: 7);

  /// ⭐ U2-2 (rozhodnutí majitele 7. 10. 2026): záměr vazby dávky k jídlu,
  /// který visí neodeslaný (čeká na serverové id dávky / jídla, nebo ho
  /// server nebere) déle než tohle, „křičí" — ikona + panel s důvodem.
  /// Dřív čekal potichu a bez důvodu klidně navždy (⛔ DK11).
  static const Duration vazbaKriciPo = Duration(hours: 2);

  /// `sync_queue.entity_type` záměru vazby dávky k jídlu
  /// (= `InsulinDoseDao.frontaVazbaDavky`; tady kvůli pravidlu
  /// [watchVyzadujePozornost] bez importu DAO dávek).
  static const String typVazbyDavky = 'insulin_link';

  /// ⭐ V2b-8 + O-V4O-2 (V5-Z1): položky, které vyžadují pozornost člověka —
  /// dead-letter (`attempts >= max`, např. rozdíl katalogu Q11 i),
  /// neodeslatelná vazba dávky) ⭐ a navíc položky, které čekají déle než
  /// [nejdeOdeslatPo] a poslední pokus selhal. [ted] = hodiny (testy).
  ///
  /// ⭐ V5-OPRAVY L4: „poslední pokus selhal" = `last_attempt` + `last_error`
  /// (úspěšná položka se z fronty maže), ⛔ ne `attempts > 0` — vazby dávek
  /// (M30, [zaznamenatPrechodnouChybu]) záměrně drží `attempts = 0` a jinak
  /// by se jako „nejde odeslat" nikdy neukázaly.
  /// ⚠️ V5-OPRAVY L3: `hranice` se počítá při ZALOŽENÍ streamu ⇒ dlouho
  /// otevřená obrazovka musí stream občas založit znovu
  /// (`SyncPozornostIkona` — časovač + návrat appky do popředí).
  ///
  /// ⭐ U2-2 (7. 10. 2026): navíc záměr vazby dávky k jídlu, který čeká
  /// déle než [vazbaKriciPo] (2 h) — bez ohledu na `last_error` (čekání
  /// na serverové id dřív žádnou chybu nezapsalo a viselo potichu).
  Stream<List<SyncQueueRow>> watchVyzadujePozornost({DateTime? ted}) {
    final nyni = ted ?? DateTime.now();
    final hranice = nyni.subtract(nejdeOdeslatPo);
    final hraniceVazby = nyni.subtract(vazbaKriciPo);
    return (select(syncQueueTable)
          ..where(
            (t) =>
                t.attempts.isBiggerOrEqualValue(maxSyncAttempts) |
                (t.lastAttempt.isNotNull() &
                    t.lastError.isNotNull() &
                    t.createdAt.isSmallerThanValue(hranice)) |
                (t.entityType.equals(typVazbyDavky) &
                    t.createdAt.isSmallerThanValue(hraniceVazby)),
          )
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)])
          ..limit(500))
        .watch();
  }

  /// Dead-letter položky (attempts >= max) pro diagnostiku / ruční řešení.
  Future<List<SyncQueueRow>> getDead({int limit = 100}) {
    return (select(syncQueueTable)
          ..where((t) => t.attempts.isBiggerOrEqualValue(maxSyncAttempts))
          ..orderBy([(t) => OrderingTerm.asc(t.createdAt)])
          ..limit(limit))
        .get();
  }

  Future<int> enqueue({
    required String entityType,
    required String entityLocalUuid,
    required String operation,
  }) {
    return into(syncQueueTable).insert(
      SyncQueueTableCompanion.insert(
        entityType: entityType,
        entityLocalUuid: entityLocalUuid,
        operation: operation,
        createdAt: DateTime.now(),
      ),
    );
  }

  /// Neklasifikovaná chyba (např. 403, 409 mimo duplicitu, 2xx bez těla):
  /// inkrementuj `attempts` + zaznamenej čas a chybu. Po [maxSyncAttempts]
  /// inkrementech položka spadne do dead-letter (vyfiltruje ji [getPending]).
  /// ⭐ M65 (V4-F1): VÝPADEK (síť, timeout, 5xx) sem ⛔ nepatří — ten jde přes
  /// [zaznamenatVypadek], který položku z fronty nikdy nevyřadí.
  ///
  /// POZOR: `last_attempt` je Drift `DateTimeColumn` → Drift ji (bez
  /// `storeDateTimeAsText`) ukládá jako UNIX čas v SEKUNDÁCH. Píšeme proto
  /// `~/ 1000`, aby raw UPDATE souhlasil s Drift kodekem a `last_attempt` šla
  /// zpětně přečíst pro backoff (dřív se psaly milisekundy → nekonzistence).
  ///
  /// ⭐ V5-OPRAVY L3: všechny raw UPDATE fronty jdou přes `customUpdate`
  /// s `updates: {syncQueueTable}` — ⛔ ne `customStatement`, který Drift
  /// streamům NEohlásí (ikona „vyžaduje pozornost" / odznak fronty by se
  /// po selhání položky neobnovily, dokud nepřibude jiná položka).
  Future<void> markAttempt({
    required int id,
    String? error,
  }) async {
    await customUpdate(
      'UPDATE sync_queue SET attempts = attempts + 1, '
      'last_attempt = ?, last_error = ? WHERE id = ?',
      variables: [
        Variable.withInt(DateTime.now().millisecondsSinceEpoch ~/ 1000),
        Variable<String>(error),
        Variable.withInt(id),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// V2b-OPRAVY (revize V2b, vazby dávek): PŘECHODNÁ chyba, která se
  /// ⛔ NEpočítá do [maxSyncAttempts] — zapíše jen čas a chybu (diagnostika),
  /// `attempts` zůstává. Pro záměry, které nesmí výpadek serveru zahodit
  /// (ruční vazba dávka ↔ jídlo, M30). Dead-letter jen [markDeadLetter].
  Future<void> zaznamenatPrechodnouChybu({
    required int id,
    String? error,
  }) async {
    await customUpdate(
      'UPDATE sync_queue SET last_attempt = ?, last_error = ? WHERE id = ?',
      variables: [
        Variable.withInt(DateTime.now().millisecondsSinceEpoch ~/ 1000),
        Variable<String>(error),
        Variable.withInt(id),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// ⭐ M65 (V4-F1, audit 2026-09-23): VÝPADEK (síť, timeout, 5xx,
  /// 401/408/429 — [SyncService.jePrechodnaChybaVazby]) ⛔ nesmí položku
  /// vyřadit z fronty jen proto, že trval dlouho.
  ///
  /// Dřív šel výpadek přes [markAttempt]: 3 pokusy za sync × 3 syncy = 9
  /// ⇒ položka natrvalo v dead-letter, i když ji server po návratu přijme
  /// (jídlo v telefonu je, na serveru a v dohledu chybí, appka hlásí
  /// „synchronizováno").
  ///
  /// Teď se `attempts` dál zvyšuje (roste backoff — [_backoffWindow]), ale
  /// zastaví se na `maxSyncAttempts - 1` ⇒ položka zůstává v [getPending]
  /// a zkouší se nejvýš jednou za ~16 min, dokud server nepřijme nebo trvale
  /// neodmítne ([markDeadLetter]). Podmínka `attempts < max` v UPDATE
  /// zaručí, že opožděná chyba ⛔ nepřepíše už zapsaný dead-letter.
  /// Bez nového sloupce, bez migrace.
  Future<void> zaznamenatVypadek({
    required int id,
    String? error,
  }) async {
    await customUpdate(
      'UPDATE sync_queue SET attempts = MIN(attempts + 1, ?), '
      'last_attempt = ?, last_error = ? WHERE id = ? AND attempts < ?',
      variables: [
        Variable.withInt(maxSyncAttempts - 1),
        Variable.withInt(DateTime.now().millisecondsSinceEpoch ~/ 1000),
        Variable<String>(error),
        Variable.withInt(id),
        Variable.withInt(maxSyncAttempts),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// ⭐ M65 (V4-F1): jednorázové (a idempotentní) vrácení položek, které do
  /// dead-letter dostal JEN výpadek — starší verze appky počítala i výpadek
  /// do [maxSyncAttempts]. Poznají se podle `last_error`, který zapsal
  /// přechodný [markAttempt]: `DioExceptionType.<bez odpovědi>` nebo
  /// `DioExceptionType.badResponse` s kódem 5xx / 401 / 408 / 429.
  /// ⛔ Trvalé chyby (`HTTP 4xx (permanent)`, rozdíly katalogu, neodeslatelná
  /// pole…) mají jiný text a zůstávají, kde jsou. [vynechatTypy] = typy
  /// fronty s vlastním pravidlem (vazby dávek, rozdíly katalogu).
  /// Vrací počet vrácených položek.
  Future<int> vratitObetiVypadku({
    List<String> vynechatTypy = const [],
  }) {
    const vzory = <String>[
      'DioExceptionType.connectionTimeout%',
      'DioExceptionType.sendTimeout%',
      'DioExceptionType.receiveTimeout%',
      'DioExceptionType.connectionError%',
      'DioExceptionType.unknown%',
      'DioExceptionType.badResponse%status code of 5__ %',
      'DioExceptionType.badResponse%status code of 401 %',
      'DioExceptionType.badResponse%status code of 408 %',
      'DioExceptionType.badResponse%status code of 429 %',
    ];
    final podminkaTypu = vynechatTypy.isEmpty
        ? ''
        : ' AND entity_type NOT IN '
            '(${List.filled(vynechatTypy.length, '?').join(', ')})';
    return customUpdate(
      'UPDATE sync_queue SET attempts = ? '
      'WHERE attempts >= ? AND last_error IS NOT NULL AND ('
      '${List.filled(vzory.length, 'last_error LIKE ?').join(' OR ')})'
      '$podminkaTypu',
      variables: [
        Variable.withInt(maxSyncAttempts - 1),
        Variable.withInt(maxSyncAttempts),
        for (final v in vzory) Variable.withString(v),
        for (final t in vynechatTypy) Variable.withString(t),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// L-04: TRVALÁ chyba (permanent 4xx — 400/404/422): rovnou dead-letter.
  /// Nastaví `attempts = maxSyncAttempts`, takže položka okamžitě vypadne z
  /// [getPending] a přestane se opakovat (žádné další retry). 409 (duplikát)
  /// řeší `SyncService._pushWithRetry` vlastní cestou (onDuplicate).
  Future<void> markDeadLetter({
    required int id,
    String? error,
  }) async {
    await customUpdate(
      'UPDATE sync_queue SET attempts = ?, '
      'last_attempt = ?, last_error = ? WHERE id = ?',
      variables: [
        Variable.withInt(maxSyncAttempts),
        Variable.withInt(DateTime.now().millisecondsSinceEpoch ~/ 1000),
        Variable<String>(error),
        Variable.withInt(id),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// ⭐ U2-2 (7. 10. 2026): VÝSLOVNÉ „Zkusit odeslat znovu" uživatele —
  /// dead-letter položky (`attempts >= max`) se vrátí do fronty
  /// (`attempts = 0`, `last_attempt = NULL` ⇒ bez backoffu, další sync je
  /// zkusí hned). Dřív tlačítko jen spustilo sync a [getPending] je dál
  /// vynechával ⇒ „nic se nestalo". `last_error` zůstává (diagnostika,
  /// přepíše ho další pokus). ⛔ Nic se nemaže. [vynechatTypy] = typy, které
  /// čekají na ROZHODNUTÍ uživatele (rozdíl katalogu Q11 i)), ne na pokus.
  /// Vrací id vrácených položek.
  Future<List<int>> vratitDeadLetterDoFronty({
    List<String> vynechatTypy = const [],
  }) {
    return transaction(() async {
      final mrtve = await (select(syncQueueTable)
            ..where(
              (t) => vynechatTypy.isEmpty
                  ? t.attempts.isBiggerOrEqualValue(maxSyncAttempts)
                  : t.attempts.isBiggerOrEqualValue(maxSyncAttempts) &
                      t.entityType.isNotIn(vynechatTypy),
            ))
          .get();
      if (mrtve.isEmpty) return const <int>[];
      final ids = mrtve.map((r) => r.id).toList();
      await customUpdate(
        'UPDATE sync_queue SET attempts = 0, last_attempt = NULL '
        'WHERE id IN (${List.filled(ids.length, '?').join(', ')})',
        variables: [for (final id in ids) Variable.withInt(id)],
        updates: {syncQueueTable},
        updateKind: UpdateKind.update,
      );
      return ids;
    });
  }

  /// ⭐ U2-2: uživatel záznam znovu uložil (oprava v historii) ⇒ jeho
  /// trvale odmítnutá položka [entityType] / [entityLocalUuid] dostane novou
  /// šanci (`attempts = 0`). Jen dead-letter řádky; vrací počet vrácených.
  Future<int> vratitPolozkuDoFronty({
    required String entityType,
    required String entityLocalUuid,
  }) {
    return customUpdate(
      'UPDATE sync_queue SET attempts = 0, last_attempt = NULL '
      'WHERE entity_type = ? AND entity_local_uuid = ? AND attempts >= ?',
      variables: [
        Variable.withString(entityType),
        Variable.withString(entityLocalUuid),
        Variable.withInt(maxSyncAttempts),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  /// ⭐ U2-2: důvod, proč položka (záměr vazby) zatím neodešla —
  /// strojový kód (`SyncService.duvodCeka…`), panel ho přeloží lidsky.
  /// ⛔ Nepočítá se do pokusů, nemění `last_attempt` (backoff) a zapisuje se
  /// jen při změně (ať každý sync zbytečně nepřepočítává streamy UI).
  /// Dead-letter řádek nemění (nese důvod odmítnutí).
  Future<int> zapsatDuvodCekani({
    required int id,
    required String duvod,
  }) {
    return customUpdate(
      'UPDATE sync_queue SET last_error = ? '
      'WHERE id = ? AND attempts < ? '
      'AND (last_error IS NULL OR last_error <> ?)',
      variables: [
        Variable.withString(duvod),
        Variable.withInt(id),
        Variable.withInt(maxSyncAttempts),
        Variable.withString(duvod),
      ],
      updates: {syncQueueTable},
      updateKind: UpdateKind.update,
    );
  }

  Future<int> deleteById(int id) {
    return (delete(syncQueueTable)..where((t) => t.id.equals(id))).go();
  }

  Future<int> deleteByEntity({
    required String entityType,
    required String entityLocalUuid,
  }) {
    return (delete(syncQueueTable)
          ..where(
            (t) =>
                t.entityType.equals(entityType) &
                t.entityLocalUuid.equals(entityLocalUuid),
          ))
        .go();
  }

  // ── Backoff helpers (L-04) ──────────────────────────────────────
  // Cross-sync backoff přes existující `last_attempt`. Bez nového sloupce.

  bool _isBackingOff(SyncQueueRow r, DateTime now) {
    if (r.attempts <= 0) return false;
    final last = r.lastAttempt;
    if (last == null) return false;
    // Guard: starší buildy psaly do `last_attempt` MILISEKUNDY (do sekundového
    // sloupce) → po dekódování „daleká budoucnost". Takové hodnoty (>= now)
    // NEblokujeme (bereme jako připravené), ať se položka nezasekne navždy.
    if (!last.isBefore(now)) return false;
    return now.difference(last) < _backoffWindow(r.attempts);
  }

  Duration _backoffWindow(int attempts) {
    // Exponenciálně: 15s, 30s, 60s, … strop ~16 min (attempts < max = 8).
    final shift = (attempts - 1).clamp(0, 8);
    final seconds = 15 * (1 << shift);
    return Duration(seconds: seconds > 3600 ? 3600 : seconds);
  }
}
