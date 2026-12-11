/// ════════════════════════════════════════════════════════════════════════
/// U2-2 (7. 10. 2026) — „Chyba odesílání": „Zkusit odeslat znovu" nic
/// neudělalo a přiřazení dávky 5 U k jídlu 12:42 „čekalo na odeslání".
///
/// Příčina (potvrzená majitelem 4. 10.): server odmítl JÍDLO (dead-letter
/// `meal_event`, 4xx), záměr vazby dávky na něj tiše čekal (bez důvodu,
/// bez pokusů) a tlačítko jen spustilo `sync()` — dead-letter položky
/// `getPending` dál vynechával.
///
/// Přání majitele: Ⓐ samo se opraví (chybějící id dávky dohledat),
/// Ⓑ křičí (po 2 h — rozhodnutí 7. 10.), Ⓒ doodešle („Zkusit znovu"
/// výslovně vrátí dead-letter). ⛔ Nic se nemaže potichu (DK11).
///
/// PROČ BY TO NA KÓDU PŘED OPRAVOU SPADLO — u každého testu v komentáři.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:dio/dio.dart';
import 'package:drift/drift.dart'
    show DatabaseConnection, Value, driftRuntimeOptions;
import 'package:drift/native.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/api_constants.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/record_history/record_history_page.dart'
    show ulozitRucniVazbu, ulozitUpravuJidla;
import 'package:mobile/presentation/widgets/pending_sync_indicator.dart';
import 'package:mobile/presentation/widgets/sync_pozornost_podrobnosti.dart';

import '../helpers/mock_user_settings_service.dart';

class MockDio extends Mock implements Dio {}

class MockConnectivityService extends Mock implements ConnectivityService {}

class FakeRequestOptions extends Fake implements RequestOptions {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  driftRuntimeOptions.dontWarnAboutMultipleDatabases = true;

  late AppDatabase db;
  late InsulinDoseDao dao;
  late MockDio mockDio;
  late MockConnectivityService connectivity;
  late SyncService sync;

  /// Kód, kterým server odmítne POST záznamu jídla (`null` = přijme).
  int? chybaZaznamuJidla;

  /// Dávky, které server vrátí na `GET /insulin/doses/` (dohledání id).
  late List<Map<String, dynamic>> serveroveDavky;
  late List<String> getyDavek;
  late List<String> patche;
  late List<Map<String, dynamic>> postyZaznamu;
  var dalsiId = 900;

  final cs = lookupAppLocalizations(const Locale('cs'));

  Response<dynamic> odpoved(String path, int kod, [Object? data]) =>
      Response<dynamic>(
        statusCode: kod,
        requestOptions: RequestOptions(path: path),
        data: data,
      );

  DioException chyba(String path, int kod, [Object? data]) => DioException(
        requestOptions: RequestOptions(path: path),
        response: odpoved(path, kod, data),
        type: DioExceptionType.badResponse,
      );

  setUpAll(() {
    registerFallbackValue(FakeRequestOptions());
  });

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    db = AppDatabase.forTesting(
      DatabaseConnection(
        NativeDatabase.memory(),
        closeStreamsSynchronously: true,
      ),
    );
    dao = InsulinDoseDao(db);
    mockDio = MockDio();
    connectivity = MockConnectivityService();
    when(() => connectivity.isOnline).thenReturn(true);
    when(() => connectivity.onConnectivityChanged)
        .thenAnswer((_) => const Stream<bool>.empty());

    chybaZaznamuJidla = null;
    serveroveDavky = [];
    getyDavek = [];
    patche = [];
    postyZaznamu = [];
    dalsiId = 900;

    when(
      () => mockDio.post(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      if (path == ApiConstants.mealEventsPath) {
        final kod = chybaZaznamuJidla;
        if (kod != null) {
          throw chyba(path, kod, <String, dynamic>{'detail': 'invalid'});
        }
        postyZaznamu.add(
          Map<String, dynamic>.from(inv.namedArguments[#data] as Map),
        );
        return odpoved(path, 201, <String, dynamic>{'id': dalsiId++});
      }
      return odpoved(path, 201, <String, dynamic>{});
    });

    when(
      () => mockDio.put(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      return odpoved(path, 200, <String, dynamic>{});
    });

    when(
      () => mockDio.patch(
        any(),
        data: any(named: 'data'),
        options: any(named: 'options'),
      ),
    ).thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      patche.add(path);
      return odpoved(path, 200, <String, dynamic>{});
    });

    Future<Response<dynamic>> fakeGet(Invocation inv) async {
      final path = inv.positionalArguments.first as String;
      if (path == ApiConstants.insulinDosesPath) {
        getyDavek.add(path);
        return odpoved(path, 200, serveroveDavky);
      }
      if (path == ApiConstants.mealsPath) {
        return odpoved(path, 200, <String, dynamic>{
          'items': <dynamic>[],
          'total': 0,
        });
      }
      return odpoved(path, 200, <dynamic>[]);
    }

    when(() => mockDio.get(any())).thenAnswer(fakeGet);
    when(
      () => mockDio.get(any(), queryParameters: any(named: 'queryParameters')),
    ).thenAnswer(fakeGet);
    when(() => mockDio.delete(any(), options: any(named: 'options')))
        .thenAnswer((inv) async {
      final path = inv.positionalArguments.first as String;
      return odpoved(path, 204);
    });

    sync = SyncService(
      dio: mockDio,
      db: db,
      connectivity: connectivity,
      settings: createMockUserSettingsService(),
      glucoseDao: GlucoseReadingDao(db),
      insulinDao: dao,
    );
  });

  tearDown(() async {
    sync.dispose();
    await db.close();
  });

  // ─── pomocníci ─────────────────────────────────────────────────────────

  final casJidla = DateTime.now().subtract(const Duration(hours: 3));

  Future<MealEventRow> vlozJidlo({
    required String uuid,
    int? serverId,
    bool doFronty = false,
  }) async {
    final now = DateTime.now();
    await db.mealEventDao.insertEvent(
      MealEventsTableCompanion.insert(
        localUuid: uuid,
        serverId: Value(serverId),
        userId: 1,
        mealId: 0,
        mealNameSnapshot: 'Oběd',
        portionValue: 1.0,
        portionUnit: 'porce',
        eventTime: casJidla,
        syncStatus: Value(serverId == null ? 'pending' : 'synced'),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    if (doFronty) {
      await db.syncQueueDao.enqueue(
        entityType: 'meal_event',
        entityLocalUuid: uuid,
        operation: 'create',
      );
    }
    return (await db.mealEventDao.getByLocalUuid(uuid))!;
  }

  Future<InsulinDoseRow> vlozDavku({
    required String klic,
    int? serverId,
    String stav = 'synced',
  }) async {
    final now = DateTime.now();
    await dao.insertDose(
      InsulinDosesTableCompanion.insert(
        localUuid: 'uuid-$klic',
        serverId: Value(serverId),
        userId: 1,
        amount: 5.0,
        insulinType: 'rapid',
        insulinName: 'NovoRapid',
        timestamp: casJidla.add(const Duration(minutes: 2)),
        source: 'nfc',
        penSerial: const Value('PEN1'),
        idempotencyKey: klic,
        syncStatus: Value(stav),
        createdAtLocal: now,
        updatedAtLocal: now,
      ),
    );
    return (await dao.findByIdempotencyKey(klic))!;
  }

  /// Záměr vazby „založený před [stari]" (pro samo-dohledání id).
  Future<void> zestarnoutZamery(Duration stari) async {
    await (db.update(db.syncQueueTable)
          ..where(
            (t) => t.entityType.equals(InsulinDoseDao.frontaVazbaDavky),
          ))
        .write(
      SyncQueueTableCompanion(createdAt: Value(DateTime.now().subtract(stari))),
    );
  }

  Future<List<SyncQueueRow>> pozornost(Duration za) =>
      db.syncQueueDao.watchVyzadujePozornost(ted: DateTime.now().add(za)).first;

  Future<SyncQueueRow> zamer() async => (await dao.getZameryVazby()).single;

  Future<String> textyPanelu(List<SyncQueueRow> radky) async =>
      (await nacistPolozkyPozornosti(db, radky))
          .map((p) => textPolozkyPozornosti(p, cs))
          .join('\n');

  final casJidlaText = casPozornosti(casJidla, 'cs');

  // ═══════════════════════════════════════════════════════════════════
  group('Ⓑ záměr vazby čekající na id křičí po 2 h — s důvodem', () {
    test(
        'jidlo_v_dead_letteru_a_cekajici_vazba_po_2h_panel_s_duvodem_'
        '2026_10_07', () async {
      // Dnes by spadlo: záměr čekal bez `last_error` a
      // `watchVyzadujePozornost` ho neukázal nikdy (jen dead-letter /
      // > 7 dní s chybou) ⇒ panel o přiřazení dávky mlčel.
      final jidlo = await vlozJidlo(uuid: 'me-1242', doFronty: true);
      final davka = await vlozDavku(klic: 'k-5u', serverId: 501);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);

      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();
      await sync.pushVazbyDavekForTest();

      expect(patche, isEmpty, reason: 'jídlo nemá serverové id');
      expect((await zamer()).lastError, SyncService.duvodCekaJidloOdmitnuto);

      // Před 2 h: jen jídlo (dead-letter), vazba ještě ne.
      final pred = SyncPozornost.z(
        await pozornost(const Duration(hours: 1, minutes: 59)),
      );
      expect(pred.historie, 1);
      expect(pred.vazby, 0);

      // Po 2 h: ikona ukáže i vazbu, panel typ + čas + důvod + co udělat.
      final radky = await pozornost(const Duration(hours: 2, minutes: 1));
      final po = SyncPozornost.z(radky);
      expect(po.historie, 1);
      expect(po.vazby, 1);
      expect(po.odkazNaHistorii, isTrue);
      expect(po.popis(cs), contains('Přiřazení dávky k jídlu: 1'));
      expect(po.popis(cs), contains('déle než 2 h'));

      final panel = await textyPanelu(radky);
      expect(panel, contains('Jídlo „Oběd“ ($casJidlaText)'));
      expect(panel, contains('chyba 422'));
      expect(panel, contains('Přiřazení dávky z'));
      expect(panel, contains('server jídlo, ke kterému dávka patří, nepřijal'));
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(
        panel,
        contains('otevřete jídlo $casJidlaText v historii záznamů'),
      );

      // ⛔ Nic se nesmazalo.
      expect(await db.mealEventDao.getByLocalUuid('me-1242'), isNotNull);
      expect(await dao.getZameryVazby(), hasLength(1));
    });

    test('rejected_davka_a_zamer_hlaseno_s_duvodem_2026_10_07', () async {
      // Dnes by spadlo: dávka odmítnutá serverem nemá id ⇒ záměr čekal
      // potichu navždy (bez důvodu, panel ho neukázal).
      final jidlo = await vlozJidlo(uuid: 'me-r', serverId: 40);
      final davka = await vlozDavku(
        klic: 'k-rej',
        stav: InsulinDoseDao.stavOdmitnuto,
      );
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);

      await sync.pushVazbyDavekForTest();

      expect((await zamer()).lastError, SyncService.duvodCekaDavkaOdmitnuta);
      final radky = await pozornost(const Duration(hours: 3));
      expect(SyncPozornost.z(radky).vazby, 1);
      final panel = await textyPanelu(radky);
      expect(panel, contains('server dávku nepřijal'));
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(panel, contains('otevřete dávku'));
      expect(await dao.findByIdempotencyKey('k-rej'), isNotNull);
    });

    test(
        'serverId0_nikdy_nenavazane_hlaseno_ne_tise_nic_nesmazano_2026_10_07',
        () async {
      // Dnes by spadlo: `serverId = 0` (duplicate na dřív smazanou dávku
      // se stejným klíčem pera) ⇒ záměr čekal navždy bez důvodu.
      final jidlo = await vlozJidlo(uuid: 'me-0', serverId: 41);
      final davka = await vlozDavku(klic: 'k-0', serverId: 0);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);
      await zestarnoutZamery(const Duration(hours: 3));
      serveroveDavky = []; // server ji jako aktivní nemá

      await sync.pushVazbyDavekForTest();

      expect(getyDavek, isNotEmpty, reason: 'appka id sama dohledává');
      expect(patche, isEmpty);
      expect(
        (await zamer()).lastError,
        SyncService.duvodCekaDavkaNaServeruNeni,
      );
      final radky = await pozornost(Duration.zero);
      expect(SyncPozornost.z(radky).vazby, 1, reason: 'záměr starší 2 h');
      final panel = await textyPanelu(radky);
      expect(panel, contains('server tuhle dávku nemá'));
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(panel, contains('nahlaste to prosím'));
      // ⛔ Nic se nesmazalo — dávka ani záměr.
      final d = (await dao.findByIdempotencyKey('k-0'))!;
      expect(d.isDeleted, isFalse);
      expect(d.serverId, 0);
      expect(await dao.getZameryVazby(), hasLength(1));
    });

    test('serverId0_samooprava_dohleda_id_a_vazba_odejde_2026_10_07',
        () async {
      // Dnes by spadlo: id dávky se dohledávalo jen pro smazání
      // (tombstony) ⇒ PATCH vazby se nikdy neodeslal.
      final jidlo = await vlozJidlo(uuid: 'me-ok', serverId: 42);
      final davka = await vlozDavku(klic: 'k-ok', serverId: 0);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);
      await zestarnoutZamery(const Duration(minutes: 30));
      serveroveDavky = [
        <String, dynamic>{
          'id': 777,
          'idempotency_key': 'k-ok',
          'timestamp': davka.timestamp.toUtc().toIso8601String(),
        },
      ];

      await sync.pushVazbyDavekForTest();

      expect(patche, ['${ApiConstants.insulinDosesPath}777/link']);
      expect((await dao.findByIdempotencyKey('k-ok'))!.serverId, 777);
      expect(await dao.getZameryVazby(), isEmpty);
    });

    test('cerstvy_zamer_nedohledava_hned_jen_zapise_duvod_2026_10_07',
        () async {
      // Pull change feedu id obvykle naváže sám ⇒ prvních 10 min bez GET.
      final jidlo = await vlozJidlo(uuid: 'me-new', serverId: 43);
      final davka = await vlozDavku(klic: 'k-new', serverId: 0);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);

      await sync.pushVazbyDavekForTest();

      expect(getyDavek, isEmpty);
      expect((await zamer()).lastError, SyncService.duvodCekaDavkaBezId);
      expect(
        SyncPozornost.z(await pozornost(const Duration(hours: 1))).vazby,
        0,
        reason: 'před 2 h nekřičí',
      );
    });

    test('jidlo_ktere_se_mezitim_odesle_vazba_projde_sama_2026_10_07',
        () async {
      final jidlo = await vlozJidlo(uuid: 'me-pozde', doFronty: true);
      final davka = await vlozDavku(klic: 'k-p', serverId: 502);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);

      await sync.pushVazbyDavekForTest();
      expect((await zamer()).lastError, SyncService.duvodCekaJidloNeodeslano);

      await sync.pushMealEventsForTest(); // server jídlo přijme (id 900)
      await sync.pushVazbyDavekForTest();
      expect(patche, ['${ApiConstants.insulinDosesPath}502/link']);
      expect(await dao.getZameryVazby(), isEmpty);
    });

    test('hranice 2 h a typ vazby sedí s DAO dávek', () {
      expect(SyncQueueDao.vazbaKriciPo, const Duration(hours: 2));
      expect(SyncQueueDao.typVazbyDavky, InsulinDoseDao.frontaVazbaDavky);
      expect(
        SyncPozornostIkona.obnovaHranice,
        lessThanOrEqualTo(const Duration(minutes: 30)),
        reason: 'ať se 2h hranice neukáže o hodinu později',
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('Ⓒ „Zkusit odeslat znovu" vrátí dead-letter a řekne výsledek', () {
    test(
        'zkusit_znovu_vrati_dead_letter_do_fronty_a_ukaze_vysledek_'
        '2026_10_07', () async {
      final jidlo = await vlozJidlo(uuid: 'me-z', doFronty: true);
      final davka = await vlozDavku(klic: 'k-z', serverId: 503);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);
      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();
      chybaZaznamuJidla = null; // server už jídlo vezme

      // Dnešní tlačítko = jen `sync()` ⇒ dead-letter se NEodešle.
      await sync.sync();
      expect(postyZaznamu, isEmpty, reason: 'getPending dead-letter vynechá');
      expect(await db.syncQueueDao.countDead(), 1);

      // Dnes by spadlo: `zkusitOdeslatZnovu` neexistovalo.
      final v = await sync.zkusitOdeslatZnovu();

      expect(v.stav, StavOdeslaniZnovu.hotovo);
      expect(v.vraceno, 1);
      expect(v.odeslano, 2, reason: 'jídlo + přiřazení dávky');
      expect(v.blokovano, 0);
      expect(v.ceka, 0);
      expect(postyZaznamu, hasLength(1));
      expect(patche, ['${ApiConstants.insulinDosesPath}503/link']);
      expect(await db.syncQueueDao.countDead(), 0);
      final text = textVysledkuOdeslaniZnovu(v, cs);
      expect(text, contains('Odesláno: 2'));
      expect(text, contains('Nic dalšího nevisí'));
    });

    test(
        'zkusit_znovu_server_znovu_odmitne_blokovano_s_duvodem_nic_'
        'nesmazano_2026_10_07', () async {
      final jidlo = await vlozJidlo(uuid: 'me-x', doFronty: true);
      final davka = await vlozDavku(klic: 'k-x', serverId: 504);
      await ulozitRucniVazbu(dao: dao, dose: davka, jidlo: jidlo);
      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();

      final v = await sync.zkusitOdeslatZnovu();

      expect(v.stav, StavOdeslaniZnovu.hotovo);
      expect(v.vraceno, 1);
      expect(v.odeslano, 0);
      expect(v.blokovano, 1);
      expect(v.duvodBlokace, contains('HTTP 422'));
      expect(v.ceka, 1);
      expect(v.duvodCekani, SyncService.duvodCekaJidloOdmitnuto);
      final text = textVysledkuOdeslaniZnovu(v, cs);
      expect(text, contains('Odesláno: 0'));
      expect(text, contains('Stále blokováno: 1 — server záznam odmítl'));
      expect(text, contains('chyba 422'));
      expect(text, contains('Čeká: 1'));
      // ⛔ Nic se nesmazalo.
      expect(await db.mealEventDao.getByLocalUuid('me-x'), isNotNull);
      expect(await db.syncQueueDao.countDead(), 1);
      expect(await dao.getZameryVazby(), hasLength(1));
    });

    test(
        'zkusit_znovu_offline_odezva_vraceno_do_fronty_rozdil_katalogu_'
        'zustava_2026_10_07', () async {
      await vlozJidlo(uuid: 'me-off', doFronty: true);
      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();
      final rozdil = await db.syncQueueDao.enqueue(
        entityType: SyncService.frontaRozdilKatalogu,
        entityLocalUuid: '7',
        operation: 'update',
      );
      await db.syncQueueDao.markDeadLetter(id: rozdil, error: '{}');
      when(() => connectivity.isOnline).thenReturn(false);
      clearInteractions(mockDio);

      final v = await sync.zkusitOdeslatZnovu();

      // Dnes by spadlo: offline tlačítko neudělalo nic a neřeklo nic.
      expect(v.stav, StavOdeslaniZnovu.offline);
      expect(v.vraceno, 1);
      // 🟡 U3-5 (8. 10. 2026): appka vyká (rozhodnutí majitele) — hlídá se jen nové znění.
      expect(textVysledkuOdeslaniZnovu(v, cs), contains('Jste offline'));
      expect(textVysledkuOdeslaniZnovu(v, cs), contains('fronty: 1'));
      verifyNever(
        () => mockDio.post(
          any(),
          data: any(named: 'data'),
          options: any(named: 'options'),
        ),
      );
      final fronta = await db.syncQueueDao.getAllQueued();
      final jidloVeFronte =
          fronta.singleWhere((q) => q.entityLocalUuid == 'me-off');
      expect(jidloVeFronte.attempts, 0, reason: 'zpátky ve frontě');
      expect(jidloVeFronte.lastError, contains('HTTP 422'),
          reason: 'diagnostika zůstává',);
      final r = fronta.singleWhere((q) => q.id == rozdil);
      expect(r.attempts, SyncQueueDao.maxSyncAttempts,
          reason: 'rozdíl katalogu čeká na rozhodnutí, ne na pokus',);
    });

    test('zkusit_znovu_pri_bezicim_syncu_odezva_2026_10_07', () async {
      await vlozJidlo(uuid: 'me-b', doFronty: true);
      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();

      final bezici = sync.sync(); // `_isSyncing` se nastaví hned
      expect(sync.isSyncing, isTrue);
      final v = await sync.zkusitOdeslatZnovu();
      await bezici;

      // Dnes by spadlo: tlačítko při běžícím syncu neudělalo nic.
      expect(v.stav, StavOdeslaniZnovu.bezi);
      expect(textVysledkuOdeslaniZnovu(v, cs), contains('už běží'));
      expect(await db.syncQueueDao.countDead(), 1,
          reason: 'bez zásahu do fronty — výsledek přinese běžící sync',);
    });

    test('oprava_zaznamu_v_historii_vrati_odmitnute_zalozeni_2026_10_07',
        () async {
      // Panel radí „otevři jídlo a ulož znovu" — dřív to nepomohlo, protože
      // odmítnuté založení zůstalo vyřazené z fronty.
      final jidlo = await vlozJidlo(uuid: 'me-u', doFronty: true);
      chybaZaznamuJidla = 422;
      await sync.pushMealEventsForTest();
      expect(await db.syncQueueDao.countDead(), 1);

      await ulozitUpravuJidla(
        db: db,
        meal: jidlo,
        porce: 2.0,
        cas: jidlo.eventTime,
      );

      expect(await db.syncQueueDao.countDead(), 0);
      expect(
        (await db.syncQueueDao.getPending()).map((q) => q.entityLocalUuid),
        contains('me-u'),
      );
    });
  });

  // ═══════════════════════════════════════════════════════════════════
  group('texty — nikdy prázdno (DK11)', () {
    test('neznamy_duvod_rika_nevime_proc_2026_10_07', () {
      expect(lidskyDuvodFronty(null, cs), contains('důvod nevíme'));
      expect(lidskyDuvodFronty('', cs), contains('důvod nevíme'));
      expect(lidskyDuvodFronty('něco divného', cs), contains('důvod nevíme'));
      expect(
        lidskyDuvodFronty(
          'DioExceptionType.badResponse: This exception was thrown because '
          'the response has a status code of 503 and …',
          cs,
        ),
        contains('výpadek'),
      );
      expect(
        lidskyDuvodFronty('HTTP 404 (permanent): {}', cs),
        contains('chyba 404'),
      );
    });

    test('texty existují ve všech jazycích', () {
      for (final loc in ['cs', 'en', 'sk']) {
        final l = lookupAppLocalizations(Locale(loc));
        expect(l.syncZnovuOdesilam, isNotEmpty);
        expect(l.pendingSyncAttentionLinks(1, 2), contains('2'));
        expect(l.syncCoUdelatJidlo('12:42'), contains('12:42'));
        expect(l.syncZnovuBlokovano(1, 'x'), contains('1'));
      }
    });

    test('tlačítko volá zkusitOdeslatZnovu a ukáže výsledek (statická)', () {
      // Dnes by spadlo: `onTap` bylo `unawaited(getIt<SyncService>().sync())`.
      final s = File('lib/presentation/widgets/pending_sync_indicator.dart')
          .readAsStringSync();
      expect(s.contains('unawaited(getIt<SyncService>().sync())'), isFalse);
      expect(s, contains('zkusitOdeslatZnovu()'));
      expect(s, contains('textVysledkuOdeslaniZnovu('));
      expect(s, contains('l10n.syncZnovuOdesilam'));
    });
  });
}
