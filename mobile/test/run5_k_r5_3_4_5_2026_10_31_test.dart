/// ════════════════════════════════════════════════════════════════════════
/// KONTROLA RUN5 (31. 10. 2026) — K-R5-3, K-R5-4, K-R5-5 (N-1).
/// Majitel 31. 10. 2026 doslova: *„vše ano a 3 udelej hned at to mame vsecko
/// v jednom"*.
///
/// K-R5-3: plugin `camera_android_camerax` 0.7.6+1 (přes `flutter_zxing`)
///   deklaruje `RECORD_AUDIO` a `WRITE_EXTERNAL_STORAGE`. Skener EAN
///   nenahrává ani neukládá ⇒ hlavní manifest je odstraní (`tools:node`).
///   DNES SPADNE: řádky v manifestu nejsou. PO OPRAVĚ PROJDE.
/// K-R5-4: nápověda kódu pozvánky tvrdila „první účet bez kódu se stane
///   správcem" — od R3-8 server prvního správce založí jen s jednorázovým
///   instalačním kódem z logu. DNES SPADNE (stará věta). PO OPRAVĚ PROJDE.
/// K-R5-5 N-1: Praha → Bratislava (jiný jen název, posun stejný teď, v lednu
///   i v červenci) ukazovala falešný dialog „pásmo se změnilo … 0 h".
///   DNES SPADNE (`pasmaSeStejnymPosunem` neexistuje, dialog by se ukázal).
///   PO OPRAVĚ PROJDE: potichu + server dostane Bratislavu; NY a Londýn dál
///   s dialogem.
/// ⛔ Výpočet dávky ani alarmová cesta se nemění.
///
///     .\scripts\gb.ps1 mobil
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';

import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/timezone_sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';

const _praha = 'Europe/Prague';
const _bratislava = 'Europe/Bratislava';
const _newYork = 'America/New_York';
const _londyn = 'Europe/London';

class _Svet {
  _Svet(this.zona);
  String zona;
  DateTime ted = DateTime.utc(2026, 11, 2, 12);
  final odeslano = <String>[];

  TimezoneSyncService sluzba() => TimezoneSyncService(
        detect: () => zona,
        updateProfile: (fields) async {
          odeslano.add(fields['timezone'] as String);
          return <String, dynamic>{'timezone': fields['timezone']};
        },
        isAuthenticated: () async => true,
        now: () => ted,
        resumeCheckInterval: Duration.zero,
      );
}

Future<SharedPreferences> _prefs(Map<String, Object> hodnoty) async {
  SharedPreferences.setMockInitialValues(hodnoty);
  SharedPreferences.resetStatic();
  return SharedPreferences.getInstance();
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  setUp(() => TimezoneSyncService.cekajiciZmena.value = null);

  group('K-R5-3 — oprávnění z pluginu kamery pryč', () {
    final manifest =
        File('android/app/src/main/AndroidManifest.xml').readAsStringSync();

    test('mikrofon_odstranen_z_manifestu_2026_10_31', () {
      expect(
        manifest,
        contains('<uses-permission android:name="android.permission.'
            'RECORD_AUDIO" tools:node="remove" />'),
      );
    });

    test('zapis_na_uloziste_odstranen_z_manifestu_2026_10_31', () {
      expect(
        manifest,
        contains('<uses-permission android:name="android.permission.'
            'WRITE_EXTERNAL_STORAGE" tools:node="remove" />'),
      );
    });

    // A7e (31. 10. 2026): slučování manifestů k zápisu samo přidá odvozené
    // čtení úložiště (1. build 1.42.0+56 ho měl) ⇒ hlavní manifest ho odstraní.
    test('cteni_uloziste_odstraneno_z_manifestu_2026_10_31', () {
      expect(
        manifest,
        contains('<uses-permission android:name="android.permission.'
            'READ_EXTERNAL_STORAGE" tools:node="remove" />'),
      );
    });

    test('kamera_zustava_a_tools_je_deklarovany_2026_10_31', () {
      expect(
        manifest,
        contains(
          '<uses-permission android:name="android.permission.CAMERA" />',
        ),
      );
      expect(
        manifest,
        contains('xmlns:tools="http://schemas.android.com/tools"'),
      );
    });
  });

  group('K-R5-4 — nápověda kódu pozvánky (první správce)', () {
    Future<String> helper(String jazyk) async =>
        (await AppLocalizations.delegate.load(Locale(jazyk)))
            .vr1KodPozvankyHelper;

    test('cs_instalacni_kod_ne_bez_kodu_2026_10_31', () async {
      final t = await helper('cs');
      expect(t, contains('instalační kód'));
      expect(t, isNot(contains('bez kódu')));
      expect(t, contains('správcem'));
    });

    test('en_setup_code_ne_without_a_code_2026_10_31', () async {
      final t = await helper('en');
      expect(t, contains('setup code'));
      expect(t, isNot(contains('without a code')));
      expect(t, contains('administrator'));
    });

    test('sk_instalacny_kod_ne_bez_kodu_2026_10_31', () async {
      final t = await helper('sk');
      expect(t, contains('inštalačný kód'));
      expect(t, isNot(contains('bez kódu')));
      expect(t, contains('správcom'));
    });
  });

  group('K-R5-5 N-1 — jiný jen název pásma ⇒ potichu', () {
    test('stejny_posun_ted_leden_cervenec_2026_10_31', () {
      final ted = DateTime.utc(2026, 11, 2, 12);
      expect(pasmaSeStejnymPosunem(_praha, _bratislava, ted), isTrue);
      expect(pasmaSeStejnymPosunem(_praha, 'Europe/Berlin', ted), isTrue);
      expect(pasmaSeStejnymPosunem(_praha, _newYork, ted), isFalse);
      // Londýn: v lednu i v červenci o hodinu jinde než Praha
      expect(pasmaSeStejnymPosunem(_praha, _londyn, ted), isFalse);
      // Lagos (+1 celý rok) = Praha v zimě, ⛔ ale ne v létě ⇒ dialog
      expect(pasmaSeStejnymPosunem(_praha, 'Africa/Lagos', ted), isFalse);
      expect(pasmaSeStejnymPosunem('Mars/Olympus', _praha, ted), isFalse,
          reason: 'neznámé pásmo ⇒ radši upozornit',);
    });

    test('praha_bratislava_bez_dialogu_server_dostane_bratislavu_2026_10_31',
        () async {
      final prefs = await _prefs({kProfileTimezoneSyncedKey: _praha});
      final svet = _Svet(_praha);
      final s = svet.sluzba()..initAtStartup();

      svet.zona = _bratislava;
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      expect(svet.odeslano, <String>[_bratislava]);
      expect(prefs.getString(kProfileTimezoneSyncedKey), _bratislava);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
      expect(prefs.getString(kTzZmenaCekajiciZKey), isNull);
    });

    test('praha_bratislava_bez_site_taky_bez_dialogu_2026_10_31', () async {
      await _prefs({kProfileTimezoneSyncedKey: _praha});
      final s = TimezoneSyncService(
        detect: () => _bratislava,
        updateProfile: (_) async => throw const SocketException('bez sítě'),
        isAuthenticated: () async => true,
        now: () => DateTime.utc(2026, 7, 1, 12),
      )..initAtStartup();
      expect(await s.syncAtStartup(), TimezoneSyncOutcome.failed);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
    });

    test('ulozene_falesne_upozorneni_se_po_restartu_neukaze_2026_10_31',
        () async {
      final prefs = await _prefs({
        kProfileTimezoneSyncedKey: _praha,
        kTzZmenaCekajiciZKey: _praha,
        kTzZmenaCekajiciNaKey: _bratislava,
      });
      final svet = _Svet(_bratislava);
      expect(await svet.sluzba().nactiCekajiciZmenu(), isNull);
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
    });

    test('praha_new_york_dialog_dal_2026_10_31', () async {
      await _prefs({kProfileTimezoneSyncedKey: _praha});
      final svet = _Svet(_praha);
      final s = svet.sluzba()..initAtStartup();
      svet.zona = _newYork;
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      final z = TimezoneSyncService.cekajiciZmena.value;
      expect(z?.z, _praha);
      expect(z?.na, _newYork);
      expect(svet.odeslano, <String>[_newYork]);
    });

    test('praha_londyn_dialog_2026_10_31', () async {
      await _prefs({kProfileTimezoneSyncedKey: _praha});
      final svet = _Svet(_praha);
      final s = svet.sluzba()..initAtStartup();
      svet.zona = _londyn;
      expect(await s.syncOnResume(), TimezoneSyncOutcome.sent);
      final z = TimezoneSyncService.cekajiciZmena.value;
      expect(z?.na, _londyn);
      expect(z?.posunMinut, -60);
    });

    test('cekajici_ny_a_pak_bratislava_upozorneni_zrusi_2026_10_31', () async {
      // Praha → NY bez potvrzení serverem, pak telefon zpátky „doma" pod
      // jiným názvem (Bratislava) ⇒ upozornění na NY už neplatí.
      final prefs = await _prefs({kProfileTimezoneSyncedKey: _praha});
      var zona = _newYork;
      final s = TimezoneSyncService(
        detect: () => zona,
        updateProfile: (_) async => throw const SocketException('bez sítě'),
        isAuthenticated: () async => true,
        now: () => DateTime.utc(2026, 11, 2, 12),
        resumeCheckInterval: Duration.zero,
      );
      await s.syncOnResume();
      expect(TimezoneSyncService.cekajiciZmena.value?.na, _newYork);
      zona = _bratislava;
      await s.syncOnResume();
      expect(TimezoneSyncService.cekajiciZmena.value, isNull);
      expect(prefs.getString(kTzZmenaCekajiciNaKey), isNull);
    });
  });
}
