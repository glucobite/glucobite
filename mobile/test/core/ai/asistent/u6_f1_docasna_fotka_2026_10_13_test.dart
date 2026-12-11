/// ════════════════════════════════════════════════════════════════════════
/// U6-F1 (K-U6-2, 13. 10. 2026) — 🧹 dočasná fotka z `image_picker`.
///
/// ⭐ Modelová situace: uživatel vyfotí obal jogurtu pro asistenta.
///    `image_picker` na Androidu zapíše zmenšenou kopii do mezipaměti appky
///    (`<cache>/image_picker123.jpg`) a nemaže ji. Appka přečte bajty a
///    kopii hned smaže. Fotka z galerie mimo mezipaměť appky (originál)
///    se ⛔ NIKDY nesmaže. Chyba mazání ⛔ nikdy nevadí — bajty se vrátí.
///
/// DNES (e95c2a86) PADÁ: `precistAUkliditFotku`, `smazatDocasnouFotku`
/// ani `leziUvnitrSlozky` neexistují (nekompiluje se); `vybratFotkuImagePicker`
/// jen `readAsBytes()` a dočasný soubor nechával v mezipaměti.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:io';
import 'dart:typed_data';

import 'package:flutter_test/flutter_test.dart';
import 'package:path/path.dart' as p;

import 'package:mobile/core/ai/asistent/asistent_fotka.dart';

void main() {
  final bajty = Uint8List.fromList(<int>[0xFF, 0xD8, 0xFF, 1, 2, 3]);
  final cache = p.join(Directory.systemTemp.path, 'gb_cache_u6f1');

  group('U6-F1 úklid dočasné fotky (podvržené funkce)', () {
    test('⭐ cesta v mezipaměti appky ⇒ smazáno _2026_10_13', () async {
      final smazane = <String>[];
      final cesta = p.join(cache, 'image_picker123.jpg');
      final vysledek = await precistAUkliditFotku(
        cesta,
        () async => bajty,
        docasnaSlozka: () async => cache,
        smazat: (c) async => smazane.add(c),
      );
      expect(vysledek, bajty);
      expect(smazane, <String>[cesta]);
    });

    test('⭐ podsložka mezipaměti (image_picker/…) ⇒ smazáno _2026_10_13',
        () async {
      final cesta = p.join(cache, 'image_picker', 'scaled_1.jpg');
      expect(
        await smazatDocasnouFotku(
          cesta,
          docasnaSlozka: () async => cache,
          smazat: (_) async {},
        ),
        isTrue,
      );
    });

    test('⛔ cesta mimo mezipaměť (originál v galerii) ⇒ NEsmazáno _2026_10_13',
        () async {
      final smazane = <String>[];
      final galerie = p.join(Directory.systemTemp.path, 'DCIM', 'IMG_1.jpg');
      final vysledek = await precistAUkliditFotku(
        galerie,
        () async => bajty,
        docasnaSlozka: () async => cache,
        smazat: (c) async => smazane.add(c),
      );
      expect(vysledek, bajty);
      expect(smazane, isEmpty);
    });

    test('⛔ „..“ ven z mezipaměti, podobný název, sama složka ⇒ NEsmazáno',
        () async {
      final smazane = <String>[];
      for (final c in <String>[
        p.join(cache, '..', 'DCIM', 'IMG_1.jpg'),
        '${cache}_jina${p.separator}x.jpg',
        cache,
        '',
      ]) {
        expect(
          await smazatDocasnouFotku(
            c,
            docasnaSlozka: () async => cache,
            smazat: (x) async => smazane.add(x),
          ),
          isFalse,
          reason: c,
        );
      }
      expect(smazane, isEmpty);
    });

    test('⭐ chyba mazání ⇒ bajty se vrátí normálně, bez výjimky _2026_10_13',
        () async {
      final vysledek = await precistAUkliditFotku(
        p.join(cache, 'image_picker123.jpg'),
        () async => bajty,
        docasnaSlozka: () async => cache,
        smazat: (_) async => throw const FileSystemException('zamčeno'),
      );
      expect(vysledek, bajty);
    });

    test('chyba zjištění mezipaměti / žádná mezipaměť ⇒ nic se nemaže',
        () async {
      final smazane = <String>[];
      expect(
        await precistAUkliditFotku(
          p.join(cache, 'a.jpg'),
          () async => bajty,
          docasnaSlozka: () async => throw StateError('bez path_provider'),
          smazat: (c) async => smazane.add(c),
        ),
        bajty,
      );
      expect(
        await smazatDocasnouFotku(
          p.join(cache, 'a.jpg'),
          docasnaSlozka: () async => null,
          smazat: (c) async => smazane.add(c),
        ),
        isFalse,
      );
      expect(smazane, isEmpty);
    });

    test('chyba ČTENÍ jde dál (DK11) a nic se nemaže', () async {
      final smazane = <String>[];
      await expectLater(
        precistAUkliditFotku(
          p.join(cache, 'a.jpg'),
          () async => throw const FileSystemException('nečitelné'),
          docasnaSlozka: () async => cache,
          smazat: (c) async => smazane.add(c),
        ),
        throwsA(isA<FileSystemException>()),
      );
      expect(smazane, isEmpty);
    });
  });

  group('U6-F1 úklid dočasné fotky (skutečné soubory)', () {
    late Directory koren;

    setUp(() => koren = Directory.systemTemp.createTempSync('gb_u6f1_'));
    tearDown(() {
      if (koren.existsSync()) koren.deleteSync(recursive: true);
    });

    test('⭐ soubor v mezipaměti zmizí, soubor mimo zůstane _2026_10_13',
        () async {
      final mezipamet = Directory(p.join(koren.path, 'cache'))..createSync();
      final galerie = Directory(p.join(koren.path, 'DCIM'))..createSync();
      final docasna = File(p.join(mezipamet.path, 'image_picker1.jpg'))
        ..writeAsBytesSync(bajty);
      final original = File(p.join(galerie.path, 'IMG_1.jpg'))
        ..writeAsBytesSync(bajty);

      expect(
        await precistAUkliditFotku(
          docasna.path,
          docasna.readAsBytes,
          docasnaSlozka: () async => mezipamet.path,
        ),
        bajty,
      );
      expect(docasna.existsSync(), isFalse);

      expect(
        await precistAUkliditFotku(
          original.path,
          original.readAsBytes,
          docasnaSlozka: () async => mezipamet.path,
        ),
        bajty,
      );
      expect(original.existsSync(), isTrue, reason: '⛔ originál v galerii');
    });
  });
}
