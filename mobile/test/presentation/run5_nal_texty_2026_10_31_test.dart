/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL (31. 10. 2026) — opravy nálezů z návodu aplikace (N2, N6, N7,
/// N10, N11, N13, N14, N15, N17, N18, N19, N21, R3-8). Čisté funkce a texty.
///
/// Dnes spadne (kód HEAD 066e2c39): funkce / klíče neexistují (test se
/// nepřeloží) nebo texty tvrdí původní chybu („neodečteno", „vedle Libre",
/// „Posledni mereni"). Po opravě projde.
///
/// ⛔ Výpočet dávky ani vstupy se tu netestují — nic se na nich neměnilo.
///
///     cd mobile && flutter test test/presentation/run5_nal_texty_2026_10_31_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';
import 'dart:ui' show Locale;

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/bp_reminder_service.dart';
import 'package:mobile/core/services/health_connect_foreground_sync.dart';
import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/data/models/health_connect_data.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/auth/register_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/menu/menu_page.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/welcome_step.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/whats_next_step.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';
import 'package:mobile/presentation/utils/pero_texty.dart';
import 'package:mobile/presentation/widgets/meal_occurrence_view.dart';
import 'package:mobile/domain/entities/meal_event_entity.dart';

class _MockDio extends Mock implements Dio {}

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));
  final en = lookupAppLocalizations(const Locale('en'));

  group('⭐ N2 — věta pod „Aktivní inzulín" sedí s výpočtem', () {
    test('text_odecita_cele_iob_2026_10_31', () {
      final t = cs.run5IobPrirazenoOdecteno('0,3');
      expect(t, contains('0,3 U'));
      expect(t, isNot(contains('neodečteno')));
      expect(t, contains('celý aktivní inzulín'));
    });

    test('karta_davky_uz_nerika_neodecteno_2026_10_31', () {
      final src = File('lib/presentation/widgets/meal_insight_card.dart')
          .readAsStringSync();
      // Dnes: `'k p<esc>edchoz<esc>mu j<esc>dlu <esc-pomlčka> neode…'`
      // (pomlčka zapsaná jako 6znakový escape, proto `.{6}`).
      expect(RegExp('dlu .{6} neode').hasMatch(src), isFalse);
      expect(src.contains('run5IobPrirazenoOdecteno'), isTrue);
    });
  });

  group('N6 — jméno v hlavičce Menu z profilu', () {
    test('jmeno_z_profilu_ma_prednost_pred_emailem_2026_10_31', () {
      final r = jmenoHlavickyMenu(
        jmeno: 'Eva',
        prijmeni: 'Nová',
        email: 'navod.novy@example.test',
      );
      expect(r?.jmeno, 'Eva Nová');
      expect(r?.inicialy, 'EN');
    });

    test('bez_jmena_zaloha_z_emailu_jako_drive_2026_10_31', () {
      final r = jmenoHlavickyMenu(email: 'navod.novy@example.test');
      expect(r?.jmeno, 'Navod Novy');
      expect(jmenoHlavickyMenu(jmeno: '  ', email: null), isNull);
    });
  });

  group('N7 — bazál není „pre-bolus"', () {
    final jidlo = DateTime(2026, 10, 31, 12);
    final pred47 = jidlo.subtract(const Duration(minutes: 47));

    test('dlouhy_inzulin_bez_slova_pre_bolus_2026_10_31', () {
      final t = casDavkyUJidla(
        cs,
        insulinType: 'long',
        t: pred47,
        mealTime: jidlo,
      );
      expect(t, isNot(contains('pre-bolus')));
      expect(t, cs.mealOccurrenceBeforeMeal(47));
    });

    test('rychly_inzulin_pre_bolus_zustava_2026_10_31', () {
      expect(
        casDavkyUJidla(cs, insulinType: 'rapid', t: pred47, mealTime: jidlo),
        cs.mealDetailPreBolus(47),
      );
    });
  });

  group('N10 — desetinná čárka (jen zobrazení)', () {
    test('porce_v_prehledu_s_carkou_v_cs_2026_10_31', () {
      final t0 = DateTime(2026, 10, 31, 12);
      final jidlo = MealEventEntity(
        localId: 1,
        localUuid: 'j',
        userId: 1,
        mealId: 7,
        mealNameSnapshot: 'Oběd',
        portionValue: 150,
        portionUnit: 'g',
        eventTime: t0,
        isDeleted: false,
        syncStatus: 'synced',
        createdAtLocal: t0,
        updatedAtLocal: t0,
      );
      expect(dashboardMealRowMeta(jidlo, null, jazyk: 'cs'), '150,0 g');
      // en / výchozí beze změny
      expect(dashboardMealRowMeta(jidlo, null), '150.0 g');
    });
  });

  group('N11 — připomínka tlaku s diakritikou', () {
    test('text_pripominky_s_hacky_2026_10_31', () {
      final fire = DateTime(2026, 10, 31, 8);
      expect(
        BpReminderService.bodyFor(lastMeasurement: null, fireAt: fire),
        'Zatím nemáte žádné měření tlaku.',
      );
      expect(
        BpReminderService.bodyFor(
          lastMeasurement: fire.subtract(const Duration(days: 1)),
          fireAt: fire,
        ),
        'Poslední měření bylo včera.',
      );
      expect(BpReminderService.channelDesc, contains('připomínka'));
      expect(cs.run5BpTitulek, 'Připomínka měření TK');
    });
  });

  group('N13 — lidské ID pera a česká hláška NFC', () {
    test('rucni_pero_bez_technickeho_id_2026_10_31', () {
      expect(
        zobrazitelneIdPera(cs, 'manual-1793396292107'),
        cs.run5PeroBezNfc,
      );
      expect(zobrazitelneIdPera(cs, 'AB12-3456'), 'AB12-3456');
    });

    test('telefon_bez_nfc_a_vypnute_nfc_cesky_2026_10_31', () {
      expect(textChybyNfcPera(cs, 'NFC_UNAVAILABLE'), cs.run5NfcNedostupne);
      expect(textChybyNfcPera(cs, 'NFC_DISABLED'), cs.run5NfcVypnute);
      // starší build: INIT_ERROR + „NFC not available"
      expect(
        textChybyNfcPera(
          cs,
          'INIT_ERROR',
          zprava: 'INIT_ERROR: NFC not available',
        ),
        cs.run5NfcNedostupne,
      );
      expect(textChybyNfcPera(cs, 'PEN_ENDED'), isNull);
      expect(cs.run5NfcNedostupne, isNot(contains('INIT_ERROR')));
    });

    test('nativni_kod_pro_vypnute_nfc_2026_10_31', () {
      final kt = File(
        'android/app/src/main/kotlin/com/glucobite/mobile/NovoPenPlugin.kt',
      ).readAsStringSync();
      expect(kt.contains('NFC_DISABLED'), isTrue);
      expect(kt.contains('adapter.isEnabled'), isTrue);
    });
  });

  test('N14 — Dexcom ⛔ „druhý zdroj vedle Libre"_2026_10_31', () {
    expect(cs.run5DexcomPopis, isNot(contains('vedle Libre')));
    final src = File('lib/presentation/widgets/dexcom_connection_tile.dart')
        .readAsStringSync();
    expect(src.contains("'Připojte Dexcom Share jako druhý"), isFalse);
  });

  group('N15 — „Co teď?" nezná jen „bez senzoru"', () {
    test('zvoleno_ale_nepripojeno_bez_slibu_2026_10_31', () {
      final r = WhatsNextStep.radky(
        cs,
        const WizardState(sensorType: 'libre2', penType: 'novopen6'),
        cgmPripojeno: false,
      );
      expect(r[0], cs.run5WizardNextNepripojeno);
      expect(r[0], isNot(cs.wizardV2Next1));
    });

    test('pripojeno_nebo_nevime_beze_zmeny_2026_10_31', () {
      const s = WizardState(sensorType: 'dexcom', penType: 'novopen6');
      expect(
        WhatsNextStep.radky(cs, s, cgmPripojeno: true)[0],
        cs.wizardV2Next1,
      );
      expect(WhatsNextStep.radky(cs, s)[0], cs.wizardV2Next1);
    });
  });

  group('N17 — účet už nastavený ⇒ uvítání to řekne', () {
    test('nastaveny_ucet_pozna_2026_10_31', () {
      expect(
        jeUcetUzNastaveny(<String, dynamic>{
          'target_low': 3.9,
          'target_high': 10.0,
          'icr': 10,
        }),
        isTrue,
      );
    });

    test('novy_ucet_jen_vychozi_cile_nepozna_2026_10_31', () {
      expect(jeUcetUzNastaveny(null), isFalse);
      expect(
        jeUcetUzNastaveny(<String, dynamic>{
          'target_low': 3.9,
          'target_high': 10.0,
        }),
        isFalse,
      );
      expect(cs.run5WizardNavratUctu, contains('Dokončit teď'));
    });
  });

  test('N18 — kompletnost = druhy dat, ne dny_2026_10_31', () {
    expect(cs.run5ExportKompletnostDruhu('100'), contains('druhů dat'));
    expect(cs.run5ExportDnySDaty(13, 14), startsWith('Dny s daty: 13 z 14'));
    final src = File('lib/presentation/pages/export/export_page.dart')
        .readAsStringSync();
    expect(src.contains("'Kompletnost: \${"), isFalse);
  });

  group('N19 — Health Connect bez hodnot se neposílá', () {
    final prazdny = HealthConnectData(date: DateTime(2026, 10, 31));

    test('server_sync_den_bez_hodnot_neodesle_2026_10_31', () async {
      final dio = _MockDio();
      final ok = await HealthConnectService().syncDailyToServer(prazdny, dio);
      expect(ok, isFalse);
      verifyNever(
        () => dio.post<dynamic>(any(), data: any(named: 'data')),
      );
    });

    test('popredi_den_bez_hodnot_neodesle_2026_10_31', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      var odeslano = 0;
      final sync = HealthConnectForegroundSync(
        fetchDay: (d) async => HealthConnectData(date: d),
        uploadDaily: (_) async {
          odeslano++;
          return true;
        },
        uploadHr: (_) async => true,
        clock: () => DateTime(2026, 10, 31, 10),
      );
      final vysledek = await sync.maybeSync(force: true);
      expect(odeslano, 0, reason: 'prázdný den ⛔ na server');
      expect(vysledek, HcSyncOutcome.noData);
    });

    test('regrese_den_s_kroky_se_posle_2026_10_31', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{});
      var odeslano = 0;
      final sync = HealthConnectForegroundSync(
        fetchDay: (d) async => HealthConnectData(date: d, steps: 0),
        uploadDaily: (_) async {
          odeslano++;
          return true;
        },
        uploadHr: (_) async => true,
        clock: () => DateTime(2026, 10, 31, 10),
      );
      await sync.maybeSync(force: true);
      expect(odeslano, greaterThanOrEqualTo(1), reason: '0 kroků je hodnota');
    });
  });

  test('N21 — čas senzoru se ukládá jako okamžik (s „Z")_2026_10_31', () {
    final start = DateTime(2026, 10, 30, 22, 6);
    final s = SensorSession(
      id: 'x',
      startedAt: start,
      durationDays: 14,
    );
    final j = s.toJson();
    expect(j['startedAt'] as String, endsWith('Z'));
    final zpet = SensorSession.fromJson(j)!;
    expect(zpet.startedAt.isUtc, isFalse);
    expect(zpet.startedAt.isAtSameMomentAs(start), isTrue);
    // starší uložený tvar (bez posunu) se čte jako dřív
    final stary = SensorSession.fromJson(<String, dynamic>{
      'id': 'y',
      'startedAt': '2026-10-30T22:06:00.000',
      'durationDays': 14,
    })!;
    expect(stary.startedAt, DateTime(2026, 10, 30, 22, 6));
  });

  group('R3-8 — registrace: věta serveru o prvním správci', () {
    const vetaBezKodu = 'Tento server ještě nemá správce. První účet založí '
        'jen ten, kdo do pole „Kód pozvánky“ zadá jednorázový instalační kód.';

    test('403_prvni_spravce_ukaze_vetu_serveru_2026_10_31', () {
      for (final sKodem in <bool>[true, false]) {
        expect(
          textChybyRegistrace(
            403,
            <String, dynamic>{'error': vetaBezKodu, 'status_code': 403},
            pozvanky: true,
            sKodem: sKodem,
            l10n: cs,
          ),
          vetaBezKodu,
        );
      }
    });

    test('403_bez_vety_nebo_neplatna_pozvanka_vlastni_text_2026_10_31', () {
      expect(
        textChybyRegistrace(
          403,
          null,
          pozvanky: true,
          sKodem: true,
          l10n: cs,
        ),
        cs.vr1ChybaKodNeplatny,
      );
      expect(
        textChybyRegistrace(
          403,
          <String, dynamic>{'error': 'Neplatný nebo použitý zvací kód.'},
          pozvanky: true,
          sKodem: true,
          l10n: en,
        ),
        en.vr1ChybaKodNeplatny,
      );
    });
  });
}
