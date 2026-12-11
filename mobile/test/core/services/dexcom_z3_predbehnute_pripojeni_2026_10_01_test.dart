// ════════════════════════════════════════════════════════════════════════
// ⭐ Z-3 (revize `docs/tester1/zaznamy/REVIZE-B8-MOBIL.md`, majitel
// 1. 10. 2026: „Z3 udělej, nezabije nás to") — předběhnuté připojení
// Dexcomu ⛔ nesmí v dialogu radit „zkontroluj Account ID".
//
// ⭐ Modelová situace: připojuješ Dexcom a během přihlašování se změní
// účet (odhlášení / přepnutí). Připojení se správně zahodí, ale dialog
// řekl „Přihlášení neprošlo + Account ID", i když údaje byly v pořádku.
// Správně (jako u Libre): „Mezitím se změnil účet — připoj senzor znovu".
//
// Proti kódu PŘED opravou padá Z3-1 (parametr `priPredbehnuti` neexistuje)
// a Z3-3 (dialog ho nepoužívá); Z3-2 je pojistka — špatné heslo dál vede
// na radu s Account ID.
//
//     cd mobile && flutter test test/core/services/dexcom_z3_predbehnute_pripojeni_2026_10_01_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';
import 'dart:convert';
import 'dart:io';
import 'dart:typed_data';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/dexcom_share_service.dart';

const String _dexA = '11111111-1111-1111-1111-111111111111';

/// Dexcom na oko: umí podržet první přihlášení a odmítnout údaje.
class _DexcomNaOko implements HttpClientAdapter {
  /// `true` ⇒ přihlášení vrátí neplatné ID (špatné údaje).
  bool odmitnout = false;

  /// `true` ⇒ PRVNÍ přihlášení se podrží do [pustit].
  bool drzet = false;
  final Completer<void> odeslano = Completer<void>();
  final Completer<void> pustit = Completer<void>();

  @override
  Future<ResponseBody> fetch(
    RequestOptions options,
    Stream<Uint8List>? requestStream,
    Future<void>? cancelFuture,
  ) async {
    if (options.path.contains('LoginPublisherAccountById')) {
      if (drzet && !odeslano.isCompleted) {
        odeslano.complete();
        await pustit.future;
      }
      return _odpoved(
        odmitnout ? '"00000000-0000-0000-0000-000000000000"' : '"sesA1"',
      );
    }
    return _odpoved(jsonEncode(<Object>[]));
  }

  ResponseBody _odpoved(String telo) => ResponseBody.fromString(
        telo,
        200,
        headers: <String, List<String>>{
          Headers.contentTypeHeader: <String>['application/json'],
        },
      );

  @override
  void close({bool force = false}) {}
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
  });

  test(
      'Z3-1 ⭐ připojení předběhnuté přepnutím účtu ⇒ false + ohlásí '
      '„předběhnuto" (⛔ vypadá jako špatné údaje)', () async {
    final dex = _DexcomNaOko()..drzet = true;
    final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
    var predbehnuto = false;

    final pripojeni = svc.connect(
      _dexA,
      'heslo-A',
      priPredbehnuti: () {
        predbehnuto = true;
      },
    );
    await dex.odeslano.future;
    AccountScope.bumpGeneration('test-logout');
    await svc.clearCredentials(); // přepnutí účtu ⇒ nová epocha
    dex.pustit.complete();
    final ok = await pripojeni;
    svc.stopPolling();

    expect(ok, isFalse);
    expect(predbehnuto, isTrue, reason: 'dialog musí říct „změnil se účet"');
  });

  test(
      'Z3-2 🪤 špatné údaje ⇒ false, ⛔ „předběhnuto" (dialog dál radí '
      'Account ID)', () async {
    final dex = _DexcomNaOko()..odmitnout = true;
    final svc = DexcomShareService(dio: Dio()..httpClientAdapter = dex);
    var predbehnuto = false;

    final ok = await svc.connect(
      _dexA,
      'spatne-heslo',
      priPredbehnuti: () {
        predbehnuto = true;
      },
    );

    expect(ok, isFalse);
    expect(predbehnuto, isFalse);
    expect(svc.lastError, 'Bad credentials');
  });

  test(
      'Z3-3 dialog Dexcomu: „předběhnuto" vede na hlášku o změně účtu '
      'DŘÍV než na radu s Account ID', () {
    final s = File('lib/presentation/widgets/dexcom_connection_tile.dart')
        .readAsStringSync();
    final zpetneVolani = s.indexOf('priPredbehnuti: () {');
    final vetev = s.indexOf('} else if (predbehnuto ||');
    final hlaska = s.indexOf('cgmConnectAccountChanged');
    final rada = s.indexOf(r"'Přihlášení neprošlo. $_accountIdHint'");
    expect(zpetneVolani, greaterThan(0));
    expect(vetev, greaterThan(zpetneVolani));
    expect(hlaska, greaterThan(vetev));
    expect(rada, greaterThan(hlaska));
  });
}
