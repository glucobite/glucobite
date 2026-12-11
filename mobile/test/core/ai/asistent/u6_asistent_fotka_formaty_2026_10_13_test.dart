/// ════════════════════════════════════════════════════════════════════════
/// U6-8 (13. 10. 2026) — 📸 asistent bere JAKÝKOLI obrázek (majitel
/// 13. 10.: z galerie i fotoaparátu na všech Androidech, ne jen JPEG).
///
/// ⭐ Modelová situace: Samsung uloží fotku talíře jako HEIC ⇒ appka ji
///    systémovým dekodérem převede na PNG (max 1280 px) a pošle jako
///    `data:image/png`. Snímek obrazovky v PNG jde beze změny. Poškozený
///    soubor ⇒ věta „Tento formát obrázku nejde přečíst …", ⛔ nic se
///    neodešle a nezapočítá do limitu.
///
/// DNES (před U6-8) PADÁ: `rozpoznatFormat`, `FormatFotky`, `mimeFotky`,
/// `pripravitFotku`, `PrevestFotku`, `prevestFotkuNaPng` ani
/// `AsistentKonstanty.stranyPrevoduFotky` neexistují (nekompiluje se);
/// `dataUrl` byl natvrdo `image/jpeg` a PNG končil `fotkaFormat`.
/// ════════════════════════════════════════════════════════════════════════
library;

import 'dart:typed_data';
import 'dart:ui' as ui;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';

// ───────────────────────────────────────────── vzorky hlaviček ──

Uint8List _bajty(List<int> hlavicka, [int delka = 64]) {
  final b = Uint8List(delka < hlavicka.length ? hlavicka.length : delka);
  b.setAll(0, hlavicka);
  return b;
}

List<int> _a(String s) => s.codeUnits;

Uint8List _jpeg([int delka = 64]) =>
    _bajty(<int>[0xFF, 0xD8, 0xFF, 0xE0], delka);
Uint8List _png([int delka = 64]) =>
    _bajty(<int>[0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A], delka);
Uint8List _webp() =>
    _bajty(<int>[..._a('RIFF'), 0x38, 0, 0, 0, ..._a('WEBPVP8 ')]);
Uint8List _webpAnimovany() {
  final b = _bajty(<int>[..._a('RIFF'), 0x38, 0, 0, 0, ..._a('WEBPVP8X')]);
  b[20] = 0x02; // příznak animace
  return b;
}

Uint8List _gif() => _bajty(_a('GIF89a'));
Uint8List _gifAnimovany() =>
    _bajty(<int>[..._a('GIF89a'), 0, 0, ..._a('NETSCAPE2.0')]);
Uint8List _ftyp(String znacka) =>
    _bajty(<int>[0, 0, 0, 0x18, ..._a('ftyp'), ..._a(znacka)]);
Uint8List _bmpHlavicka() => _bajty(_a('BM'));

/// Skutečný 2×2 BMP (24 bit) — formát, který OpenAI nebere ⇒ převod.
Uint8List _bmp2x2() {
  const radek = 8; // 2 px × 3 B + 2 B zarovnání
  final d = ByteData(54 + 2 * radek)
    ..setUint8(0, 0x42)
    ..setUint8(1, 0x4D)
    ..setUint32(2, 54 + 2 * radek, Endian.little)
    ..setUint32(10, 54, Endian.little)
    ..setUint32(14, 40, Endian.little)
    ..setInt32(18, 2, Endian.little)
    ..setInt32(22, 2, Endian.little)
    ..setUint16(26, 1, Endian.little)
    ..setUint16(28, 24, Endian.little)
    ..setUint32(34, 2 * radek, Endian.little);
  for (var i = 54; i < 54 + 2 * radek; i++) {
    d.setUint8(i, 0x80);
  }
  return d.buffer.asUint8List();
}

int _pngSirka(Uint8List p) => ByteData.sublistView(p).getUint32(16);
int _pngVyska(Uint8List p) => ByteData.sublistView(p).getUint32(20);

/// Podvržený převod: zapisuje volané strany, vrací PNG zadané délky.
class _Prevod {
  _Prevod(this.delkaProStranu);

  final int? Function(int strana) delkaProStranu;
  final strany = <int>[];

  Future<Uint8List?> call(Uint8List bajty, int strana) async {
    strany.add(strana);
    final d = delkaProStranu(strana);
    return d == null ? null : _png(d);
  }
}

void main() {
  // ─────────────────────────────────────────────── magické bajty ──
  group('U6-8 rozpoznání formátu', () {
    test('magicke_bajty_jpeg_png_webp_gif_heic_bmp_2026_10_13', () {
      expect(rozpoznatFormat(_jpeg()), FormatFotky.jpeg);
      expect(rozpoznatFormat(_png()), FormatFotky.png);
      expect(rozpoznatFormat(_webp()), FormatFotky.webp);
      expect(rozpoznatFormat(_gif()), FormatFotky.gif);
      expect(rozpoznatFormat(_bajty(_a('GIF87a'))), FormatFotky.gif);
      for (final z in const ['heic', 'heix', 'mif1', 'msf1', 'avif']) {
        expect(rozpoznatFormat(_ftyp(z)), FormatFotky.heif, reason: z);
      }
      expect(rozpoznatFormat(_bmpHlavicka()), FormatFotky.bmp);
      expect(rozpoznatFormat(_ftyp('isom')), FormatFotky.nezname); // MP4
      expect(rozpoznatFormat(const <int>[1, 2, 3]), FormatFotky.nezname);
      expect(rozpoznatFormat(const <int>[]), FormatFotky.nezname);
      expect(rozpoznatFormat(_a('RIFF')), FormatFotky.nezname); // krátké
    });

    test('mime_jen_pro_formaty_ktere_openai_bere_2026_10_13', () {
      expect(mimeFotky(_jpeg()), 'image/jpeg');
      expect(mimeFotky(_png()), 'image/png');
      expect(mimeFotky(_webp()), 'image/webp');
      expect(mimeFotky(_gif()), 'image/gif');
      // animované ⇒ převod (OpenAI bere jen neanimovaný)
      expect(mimeFotky(_gifAnimovany()), isNull);
      expect(mimeFotky(_webpAnimovany()), isNull);
      expect(mimeFotky(_ftyp('heic')), isNull);
      expect(mimeFotky(_bmpHlavicka()), isNull);
      expect(mimeFotky(const <int>[9, 9, 9, 9]), isNull);
    });

    test('data_url_ma_spravny_mime_2026_10_13', () {
      String url(Uint8List b) =>
          AsistentFotka(b, zamer: ZamerFotky.talir).dataUrl;
      expect(url(_jpeg()), startsWith('data:image/jpeg;base64,'));
      expect(url(_png()), startsWith('data:image/png;base64,'));
      expect(url(_webp()), startsWith('data:image/webp;base64,'));
      expect(url(_gif()), startsWith('data:image/gif;base64,'));
    });

    test('kontrola_pred_odeslanim_heic_bmp_neprojde_2026_10_13', () {
      expect(zkontrolovatFotku(_png()), isNull);
      expect(zkontrolovatFotku(_webp()), isNull);
      expect(zkontrolovatFotku(_gif()), isNull);
      expect(zkontrolovatFotku(_ftyp('heic')), AsistentDuvod.fotkaFormat);
      expect(zkontrolovatFotku(_bmpHlavicka()), AsistentDuvod.fotkaFormat);
      expect(
        zkontrolovatFotku(_png(AsistentKonstanty.maxBajtuFotky + 1)),
        AsistentDuvod.fotkaVelka,
      );
    });
  });

  // ─────────────────────────────────────────── příprava / převod ──
  group('U6-8 příprava fotky', () {
    test('png_projde_beze_zmeny_bez_prevodu_2026_10_13', () async {
      final prevod = _Prevod((_) => 100);
      final png = _png();
      final r = await pripravitFotku(png, prevest: prevod.call);
      expect(r.vada, isNull);
      expect(identical(r.bajty, png), isTrue);
      expect(prevod.strany, isEmpty);
    });

    test('heic_se_prevede_na_png_1280_2026_10_13', () async {
      final prevod = _Prevod((_) => 500);
      final r = await pripravitFotku(_ftyp('heic'), prevest: prevod.call);
      expect(r.vada, isNull);
      expect(rozpoznatFormat(r.bajty!), FormatFotky.png);
      expect(r.bajty, hasLength(500));
      expect(prevod.strany, [1280]);
      expect(
        AsistentFotka(r.bajty!, zamer: ZamerFotky.talir).dataUrl,
        startsWith('data:image/png;base64,'),
      );
    });

    test('bmp_animovany_gif_a_nezname_jdou_pres_prevod_2026_10_13', () async {
      for (final b in [_bmpHlavicka(), _gifAnimovany(), _webpAnimovany()]) {
        final prevod = _Prevod((_) => 200);
        final r = await pripravitFotku(b, prevest: prevod.call);
        expect(r.vada, isNull);
        expect(prevod.strany, [1280]);
      }
    });

    test('velka_fotka_se_postupne_zmensi_2026_10_13', () async {
      const max = AsistentKonstanty.maxBajtuFotky;
      final prevod = _Prevod((s) => s >= 1024 ? max + 1 : max);
      final r = await pripravitFotku(_jpeg(max + 1), prevest: prevod.call);
      expect(r.vada, isNull);
      expect(r.bajty, hasLength(max));
      expect(prevod.strany, [1280, 1024, 800]);
      expect(AsistentKonstanty.stranyPrevoduFotky, [1280, 1024, 800, 640]);
    });

    test('ani_nejmensi_se_nevejde_je_fotka_velka_2026_10_13', () async {
      final prevod = _Prevod((_) => AsistentKonstanty.maxBajtuFotky + 1);
      final r = await pripravitFotku(_ftyp('heic'), prevest: prevod.call);
      expect(r.bajty, isNull);
      expect(r.vada, AsistentDuvod.fotkaVelka);
      expect(prevod.strany, AsistentKonstanty.stranyPrevoduFotky);
    });

    test('neprectitelny_obrazek_je_fotka_format_2026_10_13', () async {
      // dekodér vrátí null
      final nic = _Prevod((_) => null);
      final r1 = await pripravitFotku(_ftyp('heic'), prevest: nic.call);
      expect(r1.vada, AsistentDuvod.fotkaFormat);
      expect(r1.bajty, isNull);
      expect(nic.strany, [1280]); // ⛔ žádné další pokusy
      // dekodér vyhodí výjimku
      final r2 = await pripravitFotku(
        Uint8List.fromList(<int>[1, 2, 3, 4]),
        prevest: (_, __) async => throw StateError('dekodér'),
      );
      expect(r2.vada, AsistentDuvod.fotkaFormat);
      // dekodér vrátí něco, co není obrázek
      final r3 = await pripravitFotku(
        _bmpHlavicka(),
        prevest: (_, __) async => Uint8List.fromList(<int>[7, 7, 7]),
      );
      expect(r3.vada, AsistentDuvod.fotkaFormat);
      // prázdné
      final r4 = await pripravitFotku(Uint8List(0), prevest: nic.call);
      expect(r4.vada, AsistentDuvod.fotkaFormat);
    });
  });

  // ─────────────────────────── skutečný dekodér `dart:ui` (Skia) ──
  group('U6-8 výchozí převod dart:ui', () {
    testWidgets('png_se_zmensi_a_zachova_pomer_stran_2026_10_13',
        (tester) async {
      await tester.runAsync(() async {
        final rec = ui.PictureRecorder();
        Canvas(rec).drawRect(
          const Rect.fromLTWH(0, 0, 40, 20),
          Paint()..color = const Color(0xFF2E7D32),
        );
        final obraz = await rec.endRecording().toImage(40, 20);
        final data = await obraz.toByteData(format: ui.ImageByteFormat.png);
        obraz.dispose();
        final vstup = data!.buffer.asUint8List();

        final mensi = await prevestFotkuNaPng(vstup, 16);
        expect(mensi, isNotNull);
        expect(rozpoznatFormat(mensi!), FormatFotky.png);
        expect(_pngSirka(mensi), 16);
        expect(_pngVyska(mensi), 8);

        // menší než limit ⇒ nezvětšuje se
        final stejna = await prevestFotkuNaPng(vstup, 1280);
        expect(_pngSirka(stejna!), 40);
        expect(_pngVyska(stejna), 20);
      });
    });

    testWidgets('bmp_se_prevede_na_png_2026_10_13', (tester) async {
      await tester.runAsync(() async {
        final r = await pripravitFotku(_bmp2x2());
        expect(r.vada, isNull);
        expect(rozpoznatFormat(r.bajty!), FormatFotky.png);
        expect(_pngSirka(r.bajty!), 2);
        expect(_pngVyska(r.bajty!), 2);
      });
    });

    testWidgets('poskozeny_soubor_vrati_null_2026_10_13', (tester) async {
      await tester.runAsync(() async {
        final nic = await prevestFotkuNaPng(_ftyp('heic'), 1280);
        expect(nic, isNull);
        final r = await pripravitFotku(Uint8List.fromList(<int>[1, 2, 3, 4]));
        expect(r.vada, AsistentDuvod.fotkaFormat);
      });
    });
  });
}
