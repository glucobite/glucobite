/// ════════════════════════════════════════════════════════════════════════
/// RUN5-NAL TZ-N5 / TZ-N6 (31. 10. 2026) — pásmo telefonu z Androidu.
///
/// TZ-N5: otisk offsetu vracel PRVNÍ zónu se stejnými pravidly ⇒ telefon
/// v New Yorku hlásil `America/Detroit` (v upozornění stálo jiné město).
/// Teď se použije skutečné IANA id z Androidu (`TimeZone.getDefault()`).
/// TZ-N6: běžící appka změnu pásma za běhu nezaznamenala (Dart drží pásmo
/// procesu, navíc brzda 5 min) ⇒ dotaz na Android při návratu do popředí,
/// změna id ⇒ bez brzdy; dialog poradí restart, dokud Dart jede ve starém.
///
/// Dnes spadne: `NativniPasmo`, parametr `nativni` ani `nactiNativni`
/// neexistují (test se nepřeloží). Po opravě projde.
/// ⛔ Žádný poměr (ICR / ISF) se nemění — jen jméno pásma do profilu.
///
///     cd mobile && flutter test test/run5_tz_n5_n6_pasmo_z_androidu_2026_10_31_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:timezone/data/latest.dart' as tzdata;
import 'package:timezone/timezone.dart' as tz;

import 'package:mobile/core/services/timezone_sync_service.dart';

int _offsetMinut(String zona, DateTime utc) {
  tzdata.initializeTimeZones();
  return tz.TZDateTime.from(utc, tz.getLocation(zona))
      .timeZoneOffset
      .inMinutes;
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  tearDown(() => posledniNativniPasmo = null);

  group('TZ-N5 — skutečné město z Androidu', () {
    test('new_york_neni_detroit_2026_10_31', () {
      final ted = DateTime.utc(2026, 10, 31, 12);
      final zona = detectIanaTimeZone(
        now: ted,
        setLocal: false,
        nativni: NativniPasmo(
          id: 'America/New_York',
          offsetMinut: _offsetMinut('America/New_York', ted),
        ),
      );
      expect(zona, 'America/New_York');
    });

    test('nesmyslne_id_z_androidu_se_ignoruje_2026_10_31', () {
      final ted = DateTime.utc(2026, 10, 31, 12);
      final bez = detectIanaTimeZone(now: ted, setLocal: false);
      final sNesmyslem = detectIanaTimeZone(
        now: ted,
        setLocal: false,
        nativni: const NativniPasmo(id: 'Mars/Olympus', offsetMinut: 0),
      );
      expect(sNesmyslem, bez, reason: 'neznámé id ⇒ otisk jako dřív');
    });

    test('id_ktere_nesedi_s_posunem_se_nepouzije_2026_10_31', () {
      final ted = DateTime.utc(2026, 10, 31, 12);
      final bez = detectIanaTimeZone(now: ted, setLocal: false);
      final spatne = detectIanaTimeZone(
        now: ted,
        setLocal: false,
        nativni: const NativniPasmo(id: 'Asia/Tokyo', offsetMinut: -123),
      );
      // Tokio nesedí ani s otiskem (není-li PC v Tokiu), ani s posunem -123.
      if (bez != 'Asia/Tokyo') expect(spatne, bez);
    });
  });

  group('TZ-N6 — změna pásma za běhu', () {
    test('zmena_id_z_androidu_obejde_brzdu_navratu_2026_10_31', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        kProfileTimezoneSyncedKey: 'Europe/Prague',
      });
      var zona = 'Europe/Prague';
      var nativni = const NativniPasmo(id: 'Europe/Prague', offsetMinut: 60);
      final odeslano = <String>[];
      final sluzba = TimezoneSyncService(
        detect: () => zona,
        updateProfile: (fields) async {
          odeslano.add(fields['timezone'] as String);
          return <String, dynamic>{'timezone': fields['timezone']};
        },
        isAuthenticated: () async => true,
        now: () => DateTime(2026, 10, 31, 12),
        // brzda 5 min — čas v testu stojí ⇒ druhý návrat by byl „throttled"
        nactiNativni: () async => nativni,
      );
      expect(
        await sluzba.syncOnResume(),
        TimezoneSyncOutcome.unchanged,
      );
      // Přelet: Android hlásí New York, appka se vrátí do popředí hned.
      zona = 'America/New_York';
      nativni = const NativniPasmo(id: 'America/New_York', offsetMinut: -240);
      final druhy = await sluzba.syncOnResume();
      expect(druhy, isNot(TimezoneSyncOutcome.throttled));
      expect(odeslano, <String>['America/New_York']);
      expect(TimezoneSyncService.cekajiciZmena.value?.na, 'America/New_York');
      TimezoneSyncService.cekajiciZmena.value = null;
    });

    test('bez_zmeny_brzda_plati_dal_2026_10_31', () async {
      SharedPreferences.setMockInitialValues(<String, Object>{
        kProfileTimezoneSyncedKey: 'Europe/Prague',
      });
      final sluzba = TimezoneSyncService(
        detect: () => 'Europe/Prague',
        updateProfile: (fields) async => <String, dynamic>{},
        isAuthenticated: () async => true,
        now: () => DateTime(2026, 10, 31, 12),
        nactiNativni: () async =>
            const NativniPasmo(id: 'Europe/Prague', offsetMinut: 60),
      );
      await sluzba.syncOnResume();
      expect(await sluzba.syncOnResume(), TimezoneSyncOutcome.throttled);
    });

    test('dart_ve_starem_pasmu_rekne_restart_2026_10_31', () {
      final ted = DateTime.now();
      posledniNativniPasmo = NativniPasmo(
        id: 'X/Y',
        offsetMinut: ted.timeZoneOffset.inMinutes + 300,
      );
      expect(hodinyAplikaceVeStaremPasmu(now: ted), isTrue);
      posledniNativniPasmo = NativniPasmo(
        id: 'X/Y',
        offsetMinut: ted.timeZoneOffset.inMinutes,
      );
      expect(hodinyAplikaceVeStaremPasmu(now: ted), isFalse);
    });
  });
}
