// GlucoBite Open - VEREJNA NAHRADA testu (tools/export/nahrady-core.toml):
// bez kontrol zdrojaku ovladacu Libre NFC / BLE (ve verejne verzi nejsou).
// ⭐ run3 MOBIL — drobnosti (29. 10. 2026): R2-13, R2-16, R2-17, U15, VV-S7.
//
//   * R2-13: výsledek `Share.shareXFiles` se kontroluje — zavřené sdílení
//     ⛔ není „Export hotový"; neznámý výsledek ⇒ „nevíme" (DK11).
//   * R2-16: Libre 3 driver — MAC do logu jen přes `maskMac`.
//   * R2-17: slovensky „neznáme" (ne české „neznámo").
//   * U15: desetinná čárka v ZOBRAZENÍ (ruční glykémie, Syai, Přehled).
//   * VV-S7: Oura na serveru nenastavená ⇒ appka řekne proč (⛔ obecná
//     chyba); starší server (modul neznámý) ⇒ beze změny.
//
// Dnes spadne → po opravě projde.
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:share_plus/share_plus.dart';

import 'package:mobile/core/config/server_config.dart';
import 'package:mobile/data/remote/oura_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/settings/my_data_page.dart';
import 'package:mobile/presentation/widgets/oura_connection_tile.dart';

class _FakeOura implements OuraApiClient {
  _FakeOura({this.loginChyba});

  final Object? loginChyba;

  @override
  Future<OuraStatus> getStatus() async => const OuraStatus();

  @override
  Future<String> createLoginUrl() async {
    final e = loginChyba;
    if (e != null) throw e;
    return 'https://oura.example/authorize';
  }

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

DioException _nenastavena() {
  final req = RequestOptions(path: '/api/v1/oura/login-url');
  return DioException(
    requestOptions: req,
    response: Response<Map<String, dynamic>>(
      requestOptions: req,
      statusCode: 503,
      data: <String, dynamic>{
        'detail': <String, dynamic>{
          'reason_code': 'oura_not_configured',
          'message': 'Oura není na tomto serveru nastavená.',
        },
      },
    ),
  );
}

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));

  group('R2-13 — výsledek sdílení exportu', () {
    test('r2_13_zavrene_sdileni_neni_hotovy_export_2026_10_29', () {
      final h = hlaskaPoSdileniExportu(cs, ShareResultStatus.dismissed, '2 MB');
      expect(h.text, cs.myDataExportNotSaved);
      expect(h.text, isNot(cs.myDataExportDone('2 MB')));
      expect(h.chyba, isTrue);
    });

    test('r2_13_neznamy_vysledek_nevime_2026_10_29', () {
      final h =
          hlaskaPoSdileniExportu(cs, ShareResultStatus.unavailable, '2 MB');
      expect(h.text, cs.myDataExportUnknown('2 MB'));
      expect(h.text, contains('nevíme'));
      expect(h.text, contains('2 MB'));
    });

    test('r2_13_uspech_export_hotovy_2026_10_29', () {
      final h = hlaskaPoSdileniExportu(cs, ShareResultStatus.success, '2 MB');
      expect(h.text, cs.myDataExportDone('2 MB'));
      expect(h.chyba, isFalse);
    });

    test('r2_13_my_data_pouziva_vysledek_sdileni_2026_10_29', () {
      final src = File('lib/presentation/pages/settings/my_data_page.dart')
          .readAsStringSync();
      expect(src.contains('final sdileni = await Share.shareXFiles('), isTrue);
      expect(src.contains('sdileni.status'), isTrue);
    });

    test('r2_13_texty_ve_vsech_jazycich_2026_10_29', () {
      for (final loc in const ['cs', 'en', 'sk']) {
        final l = lookupAppLocalizations(Locale(loc));
        expect(l.myDataExportNotSaved, isNotEmpty);
        expect(l.myDataExportUnknown('1 kB'), contains('1 kB'));
      }
    });
  });

  // (GlucoBite Open: r2_16 kontroloval zdroják ovladače Libre 3 BLE - ve veřejné verzi není.)

  test('r2_17_slovensky_neznáme_2026_10_29', () {
    final sk = lookupAppLocalizations(const Locale('sk'));
    expect(sk.vr1DatumNezname, 'neznáme');
  });

  test('u15_zobrazeni_desetinne_carky_2026_10_29', () {
    String cti(String p) => File(p).readAsStringSync();
    final rucni = cti('lib/presentation/pages/cgm/manual_glucose_entry_page.dart');
    expect(rucni, contains(r"'${mmolUi(context, _value)} mmol/L'"));
    expect(rucni, isNot(contains(r"'${_value.toStringAsFixed(1)} mmol/L'")));
    // ⛔ Vstup / uložení beze změny (hodnota se dál ukládá jako double).
    final syai = cti('lib/presentation/pages/cgm/sensor_syai_page.dart');
    expect(syai, contains(r"'${mmolUi(context, hodnota!)} mmol/L'"));
    final prehled = cti('lib/presentation/pages/dashboard/dashboard_page.dart');
    for (final stare in const [
      r'${temp.toStringAsFixed(1)}',
      r"'${iob.toStringAsFixed(1)} U'",
      r'${rescue.amount!.toStringAsFixed(1)}',
    ]) {
      expect(prehled, isNot(contains(stare)), reason: stare);
    }
  });

  group('VV-S7 — Oura na serveru nenastavená', () {
    setUp(() {
      final getIt = GetIt.instance;
      if (getIt.isRegistered<OuraApiClient>()) {
        getIt.unregister<OuraApiClient>();
      }
    });
    tearDown(() {
      ServerConfig.moduly.value = VersionInfoModuly.neznamo;
      final getIt = GetIt.instance;
      if (getIt.isRegistered<OuraApiClient>()) {
        getIt.unregister<OuraApiClient>();
      }
    });

    Widget app() => const MaterialApp(
          locale: Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          home: Scaffold(
            body: SingleChildScrollView(child: OuraConnectionTile()),
          ),
        );

    test('vv_s7_pomocnik_modul_a_chyba_2026_10_29', () {
      expect(
        ouraNenastavenaNaServeru(
          moduly: const VersionInfoModuly(<String, bool>{'oura': false}),
        ),
        isTrue,
      );
      expect(
        ouraNenastavenaNaServeru(moduly: VersionInfoModuly.neznamo),
        isFalse,
        reason: 'starší server ⇒ beze změny',
      );
      expect(
        ouraNenastavenaNaServeru(
          moduly: const VersionInfoModuly(<String, bool>{'oura': true}),
        ),
        isFalse,
      );
      expect(jeChybaOuraNenastavena(_nenastavena()), isTrue);
      expect(jeChybaOuraNenastavena(StateError('x')), isFalse);
    });

    testWidgets('vv_s7_modul_vypnuty_appka_rekne_proc_2026_10_29',
        (tester) async {
      GetIt.instance.registerSingleton<OuraApiClient>(_FakeOura());
      ServerConfig.moduly.value =
          const VersionInfoModuly(<String, bool>{'oura': false});
      await tester.pumpWidget(app());
      await tester.pump();
      expect(find.byKey(const ValueKey('oura_not_configured')), findsOneWidget);
      expect(find.text(cs.ouraNotConfiguredOnServer), findsOneWidget);
      expect(find.text('Připojit Oura Ring'), findsNothing);
    });

    testWidgets('vv_s7_starsi_server_beze_zmeny_2026_10_29', (tester) async {
      GetIt.instance.registerSingleton<OuraApiClient>(_FakeOura());
      await tester.pumpWidget(app());
      await tester.pump();
      expect(find.byKey(const ValueKey('oura_not_configured')), findsNothing);
      expect(find.text('Připojit Oura Ring'), findsOneWidget);
    });

    testWidgets('vv_s7_server_odmitne_pripojeni_ne_obecna_chyba_2026_10_29',
        (tester) async {
      GetIt.instance.registerSingleton<OuraApiClient>(
        _FakeOura(loginChyba: _nenastavena()),
      );
      await tester.pumpWidget(app());
      await tester.pump();
      await tester.tap(find.text('Připojit Oura Ring'));
      await tester.pump();
      await tester.pump();
      expect(find.byKey(const ValueKey('oura_not_configured')), findsOneWidget);
      expect(find.textContaining('nepovedlo spustit'), findsNothing);
      expect(find.textContaining('selhalo'), findsNothing);
    });
  });
}
