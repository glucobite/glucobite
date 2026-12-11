// ⭐ U7-1 (15. 10. 2026): sken EAN, když je vlastní omezovač Open Food Facts
// na serveru plný ⇒ server odpoví 503 `off_rate_limited` (rozhodnutí
// majitele). Telefon to ⛔ nesmí ukázat jako „nenalezeno" ani jako
// „bez spojení" — řekne „Databáze výrobků je teď přetížená…" a nabídne
// ruční zadání (stejná akce „Zadat ručně" jako u nenalezeno).
//
// Dnes (před U7-1) soubor nejde přeložit: `PotravinaPodleKodu.pretizeno`,
// `jePretizeniDatabazeVyrobku`, `textNenalezenehoKodu` ani
// `barcodeDatabaseBusy` neexistují; 503 skončila jako „Bez spojení se
// serverem — produkt … v telefonu uložený není".
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/data/remote/food_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/food/barcode_scanner_page.dart';

DioException _chyba(int status, Object? data) {
  final req = RequestOptions(path: '/api/v1/foods/barcode/8594001234561');
  return DioException(
    requestOptions: req,
    response: Response<dynamic>(
      requestOptions: req,
      statusCode: status,
      data: data,
    ),
    type: DioExceptionType.badResponse,
  );
}

/// Tvar PO DRÁTĚ (globální handler `backend/main.py` rozbalí dict s `error`).
const _teloPretizeni = <String, dynamic>{
  'error': 'off_rate_limited',
  'message': 'Databáze výrobků je teď přetížená.',
  'retry_after_s': 60,
  'status_code': 503,
};

Future<PotravinaPodleKodu> _najdi(DioException chyba) =>
    najdiPotravinuPodleKodu(
      barcode: '8594001234561',
      online: true,
      zeServeru: (_) async => throw chyba,
      zTelefonu: (_) async => null,
      ulozDoTelefonu: (_) async {},
    );

void main() {
  final cs = lookupAppLocalizations(const Locale('cs'));

  group('U7-1 — 503 off_rate_limited u skenu', () {
    test('rozpoznání kódu: tvar po drátě i holý FastAPI tvar', () {
      expect(jePretizeniDatabazeVyrobku(_chyba(503, _teloPretizeni)), isTrue);
      expect(
        jePretizeniDatabazeVyrobku(
          _chyba(503, {
            'detail': {'error': 'off_rate_limited'},
          }),
        ),
        isTrue,
      );
    });

    // U7-1b (majitel 15. 10. 2026): OFF SÁM neodpověděl ⇒ 503
    // `off_unavailable` ⇒ stejná věta jako přetížení, ⛔ ne „nenalezeno".
    // Na kódu před U7-1b (f57185aa) padá — kód `off_unavailable` mobil neznal.
    test('U7-1b: 503 off_unavailable (OFF sám neodpověděl) ⇒ přetížení', () async {
      final chyba = _chyba(503, {
        'error': 'off_unavailable',
        'message': 'Databáze výrobků je teď přetížená.',
        'retry_after_s': 60,
        'status_code': 503,
      });
      expect(jePretizeniDatabazeVyrobku(chyba), isTrue);
      final v = await _najdi(chyba);
      expect(v.pretizeno, isTrue);
      expect(v.serverNenasel, isFalse);
    });

    test('jiná 503 (restart, nginx) ani 429/500 ⛔ nejsou přetížení', () {
      final restart = _chyba(503, 'Service Unavailable');
      final jinyKod = _chyba(503, {'error': 'jine'});
      final chyba500 = _chyba(500, _teloPretizeni);
      expect(jePretizeniDatabazeVyrobku(restart), isFalse);
      expect(jePretizeniDatabazeVyrobku(jinyKod), isFalse);
      expect(jePretizeniDatabazeVyrobku(chyba500), isFalse);
    });

    test('⭐ 503 přetížení ⇒ pretizeno, ⛔ ne „nenalezeno"', () async {
      final v = await _najdi(_chyba(503, _teloPretizeni));
      expect(v.food, isNull);
      expect(v.pretizeno, isTrue);
      expect(v.serverNenasel, isFalse);
      // Ostatní volající (hledání) se chovají jako u výpadku sítě.
      expect(v.offline, isTrue);
    });

    test('jiná chyba sítě ⇒ jako dřív offline, ne přetížení', () async {
      final v = await _najdi(_chyba(502, null));
      expect(v.pretizeno, isFalse);
      expect(v.offline, isTrue);
    });

    test('⭐ věta: přetížení / bez spojení / nenalezeno (vykání)', () {
      const kod = '8594001234561';
      expect(
        textNenalezenehoKodu(
          cs,
          const PotravinaPodleKodu(food: null, offline: true, pretizeno: true),
          kod,
        ),
        'Databáze výrobků je teď přetížená. Zkuste to prosím za minutu, '
        'nebo zadejte hodnoty ručně.',
      );
      expect(
        textNenalezenehoKodu(
          cs,
          const PotravinaPodleKodu(food: null, offline: true),
          kod,
        ),
        cs.barcodeOfflineNotCached(kod),
      );
      expect(
        textNenalezenehoKodu(cs, const PotravinaPodleKodu(food: null), kod),
        cs.barcodeNotFound(kod),
      );
    });

    test('en / sk překlad existuje a liší se od „nenalezeno"', () {
      for (final loc in ['en', 'sk']) {
        final l = lookupAppLocalizations(Locale(loc));
        expect(l.barcodeDatabaseBusy, isNotEmpty);
        expect(l.barcodeDatabaseBusy, isNot(l.barcodeNotFound('1')));
      }
    });

    test('skener nabízí u přetížení stejnou akci „Zadat ručně" '
        '(statická kontrola zdrojáku)', () {
      const cesta = 'lib/presentation/pages/food/barcode_scanner_page.dart';
      final zdroj = File(cesta).readAsStringSync();
      final i = zdroj.indexOf('textNenalezenehoKodu(l10n, vysledek, barcode)');
      expect(i, greaterThan(0), reason: 'SnackBar používá společnou větu');
      final akce = zdroj.indexOf('l10n.barcodeEnterManually', i);
      expect(akce, greaterThan(i), reason: 'akce Zadat ručně ve SnackBaru');
      expect(akce - i, lessThan(1200));
    });
  });
}
