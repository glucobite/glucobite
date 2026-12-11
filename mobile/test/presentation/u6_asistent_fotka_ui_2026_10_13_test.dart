/// ════════════════════════════════════════════════════════════════════════
/// U6-5 (13. 10. 2026) — 📸 UI fotky v asistentovi katalogu.
///
/// ⭐ Modelová situace: uživatel klepne 📷 → „Galerie" → vybere fotku ⇒
///    u pole se ukáže miniatura s ✕ a volbou „🏷️ Etiketa z obalu" /
///    „🍝 Jídlo na talíři". Zvolí talíř a pošle BEZ textu ⇒ služba dostane
///    fotku (`zeptatSeSFotkou`). Další dotaz „rohlík" jde bez fotky a
///    v historii je místo fotky jen „(fotka jídla)".
///    Snímek obrazovky v PNG ⇒ věta proč (DK11), nic se nepřiloží.
///
/// DNES (před U6-5) PADÁ: `AsistentPage(vybratFotku:)`, `ZamerFotky`,
/// klíče `u6…` ani `zeptatSeSFotkou` neexistují (nekompiluje se); texty
/// soukromí slibovaly „jen název potraviny a porce".
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:image_picker/image_picker.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart';

// ───────────────────────────────────────────────────────────── podvrhy ──

class _FakeSiwc implements SiwcSluzba {
  @override
  Future<SiwcStav> stav() async => const SiwcPrihlaseno(
        asistentPovolen: true,
        email: 'pacient-a@example.test',
        plan: 'plus',
      );

  @override
  Future<SiwcNastaveniAsistenta?> nastaveniAsistenta() async =>
      const SiwcNastaveniAsistenta(webSearch: 'nevime', uvitaniZobrazeno: true);

  @override
  Future<void> ulozitNastaveniAsistenta({
    String? model,
    bool smazatModel = false,
    String? webSearch,
    bool? uvitaniZobrazeno,
  }) async {}

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

/// Jeden zaznamenaný dotaz (text, fotka, historie).
class _Dotaz {
  _Dotaz(this.text, this.fotka, this.historie);

  final String text;
  final AsistentFotka? fotka;
  final List<AsistentTah> historie;
}

class _FakeAsistent implements AsistentKatalogu {
  final dotazy = <_Dotaz>[];

  AsistentOdpoved _odpoved() =>
      const AsistentOdpoved(model: 'gpt-test', text: 'Jak velká byla porce?');

  @override
  Future<AsistentOdpoved> zeptatSe(
    String text, {
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) async {
    dotazy.add(_Dotaz(text, null, historie));
    return _odpoved();
  }

  @override
  Future<AsistentOdpoved> zeptatSeSFotkou(
    String text, {
    required AsistentFotka fotka,
    List<AsistentTah> historie = const <AsistentTah>[],
    ZruseniDotazu? zruseni,
    void Function(String text)? priTextu,
  }) async {
    dotazy.add(_Dotaz(text, fotka, historie));
    return _odpoved();
  }

  @override
  Future<int> zbyvaDotazu() async => AsistentKonstanty.maxDotazu;

  @override
  Future<Duration?> casDoDalsihoDotazu() async => null;

  @override
  dynamic noSuchMethod(Invocation invocation) => super.noSuchMethod(invocation);
}

Uint8List _jpeg() {
  final b = Uint8List(32);
  b[0] = 0xFF;
  b[1] = 0xD8;
  b[2] = 0xFF;
  return b;
}

Widget _wrap(Widget home) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: home,
    );

/// ⚠️ NE `pumpAndSettle` (kurzor / spinnery plánují snímky donekonečna).
Future<void> _pumpPar(WidgetTester tester, [int n = 8]) async {
  for (var i = 0; i < n; i++) {
    await tester.pump(const Duration(milliseconds: 60));
  }
}

AppLocalizations _cs() => lookupAppLocalizations(const Locale('cs'));

Future<void> _vybratZGalerie(WidgetTester tester) async {
  await tester.tap(find.byKey(const Key('u6_asistent_foto')));
  await _pumpPar(tester);
  await tester.tap(find.byKey(const Key('u6_foto_galerie')));
  await _pumpPar(tester);
}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  group('U6-5 přiložení fotky', () {
    testWidgets('foto_tlacitko_nabidne_fotoaparat_a_galerii_2026_10_13',
        (tester) async {
      final zdroje = <ImageSource>[];
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: _FakeAsistent(),
            siwc: _FakeSiwc(),
            vybratFotku: (z) async {
              zdroje.add(z);
              return null; // uživatel výběr zrušil
            },
          ),
        ),
      );
      await _pumpPar(tester);
      final l10n = _cs();

      await tester.tap(find.byKey(const Key('u6_asistent_foto')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u6_foto_volba')), findsOneWidget);
      expect(find.text(l10n.u6PhotoCamera), findsOneWidget);
      expect(find.text(l10n.u6PhotoGallery), findsOneWidget);
      expect(find.text(l10n.u6PhotoSheetNote), findsOneWidget);

      await tester.tap(find.byKey(const Key('u6_foto_fotoaparat')));
      await _pumpPar(tester);
      expect(zdroje, [ImageSource.camera]);
      // zrušený výběr ⇒ nic přiloženo, žádná chyba
      expect(find.byKey(const Key('u6_foto_nahled')), findsNothing);
    });

    testWidgets('miniatura_se_ukaze_a_jde_odebrat_2026_10_13', (tester) async {
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: _FakeAsistent(),
            siwc: _FakeSiwc(),
            vybratFotku: (_) async => _jpeg(),
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);

      expect(find.byKey(const Key('u6_foto_miniatura')), findsOneWidget);
      expect(find.byKey(const Key('u6_zamer_etiketa')), findsOneWidget);
      expect(find.byKey(const Key('u6_zamer_talir')), findsOneWidget);
      // výchozí záměr = etiketa
      expect(
        tester
            .widget<ChoiceChip>(find.byKey(const Key('u6_zamer_etiketa')))
            .selected,
        isTrue,
      );

      await tester.tap(find.byKey(const Key('u6_foto_odebrat')));
      await _pumpPar(tester);
      expect(find.byKey(const Key('u6_foto_miniatura')), findsNothing);
      expect(find.byKey(const Key('u6_foto_nahled')), findsNothing);
    });

    testWidgets('odeslani_bez_textu_preda_fotku_sluzbe_2026_10_13',
        (tester) async {
      final asistent = _FakeAsistent();
      final foto = _jpeg();
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: _FakeSiwc(),
            vybratFotku: (_) async => foto,
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);
      await tester.tap(find.byKey(const Key('u6_zamer_talir')));
      await _pumpPar(tester);

      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);

      expect(asistent.dotazy, hasLength(1));
      final d = asistent.dotazy.single;
      expect(d.text, '');
      expect(d.fotka, isNotNull);
      expect(d.fotka!.bajty, foto);
      expect(d.fotka!.zamer, ZamerFotky.talir);
      // bublina „📷 Fotka jídla", miniatura u pole pryč
      expect(find.text(_cs().u6PhotoBubbleDish), findsOneWidget);
      expect(find.byKey(const Key('u6_foto_miniatura')), findsNothing);

      // další dotaz: ⛔ bez fotky, v historii jen zástupný text
      await tester.enterText(
        find.byKey(const Key('u5_asistent_pole')),
        'rohlík',
      );
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(asistent.dotazy, hasLength(2));
      final d2 = asistent.dotazy.last;
      expect(d2.fotka, isNull);
      expect(d2.text, 'rohlík');
      expect(d2.historie.first.jeUzivatel, isTrue);
      expect(d2.historie.first.text, '(fotka jídla)');
    });

    testWidgets('bez_fotky_a_bez_textu_se_nic_neodesle_2026_10_13',
        (tester) async {
      final asistent = _FakeAsistent();
      await tester.pumpWidget(
        _wrap(AsistentPage(asistent: asistent, siwc: _FakeSiwc())),
      );
      await _pumpPar(tester);
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(asistent.dotazy, isEmpty);
    });

    // 🟡 U6-8 (13. 10.): dřív `png_ukaze_duvod_a_neprilozi` — snímek
    // obrazovky v PNG se teď přiloží beze změny (bez převodu).
    testWidgets('png_se_prilozi_bez_prevodu_2026_10_13', (tester) async {
      final png = Uint8List.fromList(<int>[0x89, 0x50, 0x4E, 0x47, 0, 0]);
      var prevodu = 0;
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: _FakeAsistent(),
            siwc: _FakeSiwc(),
            vybratFotku: (_) async => png,
            prevestFotku: (_, __) async {
              prevodu++;
              return null;
            },
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);
      expect(find.byKey(const Key('u6_foto_miniatura')), findsOneWidget);
      expect(find.byKey(const Key('u6_foto_vada')), findsNothing);
      expect(prevodu, 0);
    });

    // 📸 U6-8: HEIC ze Samsungu ⇒ převod na PNG ⇒ přiloží se a službě
    // jde převedený PNG (DNES PADÁ: `prevestFotku:` neexistuje).
    testWidgets('heic_se_prevede_a_odesle_jako_png_2026_10_13',
        (tester) async {
      final asistent = _FakeAsistent();
      final heic = Uint8List.fromList(
        <int>[0, 0, 0, 0x18, ...'ftypheic'.codeUnits, 0, 0, 0, 0],
      );
      final png = Uint8List.fromList(
        <int>[0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, 1, 2],
      );
      final strany = <int>[];
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: _FakeSiwc(),
            vybratFotku: (_) async => heic,
            prevestFotku: (b, strana) async {
              expect(b, heic);
              strany.add(strana);
              return png;
            },
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);
      expect(strany, [1280]);
      expect(find.byKey(const Key('u6_foto_miniatura')), findsOneWidget);
      expect(find.byKey(const Key('u6_foto_vada')), findsNothing);

      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      final d = asistent.dotazy.single;
      expect(d.fotka!.bajty, png);
      expect(d.fotka!.dataUrl, startsWith('data:image/png;base64,'));
    });

    // 📸 U6-8: nečitelný obrázek ⇒ věta proč (DK11), ⛔ nic přiloženo
    // ani odesláno (DNES PADÁ: `prevestFotku:` neexistuje, text zmiňoval
    // jen JPEG).
    testWidgets('neprectitelny_obrazek_ukaze_duvod_a_neodesle_2026_10_13',
        (tester) async {
      final asistent = _FakeAsistent();
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: asistent,
            siwc: _FakeSiwc(),
            vybratFotku: (_) async => Uint8List.fromList(<int>[1, 2, 3, 4]),
            prevestFotku: (_, __) async => null,
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);
      expect(find.byKey(const Key('u6_foto_miniatura')), findsNothing);
      final text =
          tester.widget<Text>(find.byKey(const Key('u6_foto_vada'))).data;
      expect(text, _cs().u6ErrFotkaFormat);
      expect(
        text,
        'Tento formát obrázku nejde přečíst — zkuste jinou fotku nebo '
        'snímek obrazovky.',
      );
      expect(text, isNot(contains('JPEG')));
      await tester.tap(find.byKey(const Key('u5_asistent_odeslat')));
      await _pumpPar(tester);
      expect(asistent.dotazy, isEmpty);
    });

    testWidgets('chyba_vyberu_ukaze_duvod_2026_10_13', (tester) async {
      await tester.pumpWidget(
        _wrap(
          AsistentPage(
            asistent: _FakeAsistent(),
            siwc: _FakeSiwc(),
            vybratFotku: (_) async =>
                throw PlatformException(code: 'camera_access_denied'),
          ),
        ),
      );
      await _pumpPar(tester);
      await _vybratZGalerie(tester);
      expect(
        tester.widget<Text>(find.byKey(const Key('u6_foto_vada'))).data,
        _cs().u6ErrFotkaNenactena,
      );
    });
  });

  group('U6-5 texty', () {
    for (final loc in const ['cs', 'en', 'sk']) {
      test('texty_soukromi_zminuji_fotku_${loc}_2026_10_13', () {
        final l10n = lookupAppLocalizations(Locale(loc));
        for (final t in [
          l10n.u5SettingsExplain,
          l10n.u5WelcomeBody,
          l10n.u5AssistantIntro,
        ]) {
          final m = t.toLowerCase();
          expect(m, isNot(contains('název potraviny a porce')));
          expect(m, isNot(contains('food name and portion')));
          expect(m, isNot(contains('názov potraviny a porcia')));
          expect(m, contains(loc == 'en' ? 'photo' : 'fotk'));
        }
        // settings + welcome: jen jídlo / obal, nikdy glykémie ani dávky
        for (final t in [l10n.u5SettingsExplain, l10n.u5WelcomeBody]) {
          final m = t.toLowerCase();
          expect(
            m,
            contains(
              switch (loc) {
                'en' => 'food or packaging only',
                'sk' => 'len jedlo alebo obal',
                _ => 'jen jídlo nebo obal',
              },
            ),
          );
          expect(
            m,
            contains(loc == 'en' ? 'never glucose' : 'nikdy glykémie'),
          );
        }
      });
    }

    test('kazdy_duvod_fotky_ma_vlastni_text_2026_10_13', () {
      for (final loc in const ['cs', 'en', 'sk']) {
        final l10n = lookupAppLocalizations(Locale(loc));
        final texty = {
          for (final d in const [
            AsistentDuvod.fotkaFormat,
            AsistentDuvod.fotkaVelka,
            AsistentDuvod.fotkaNenactena,
            AsistentDuvod.fotkaNepodporovana,
          ])
            textAsistentDuvodu(l10n, d),
        };
        expect(texty, hasLength(4), reason: loc);
        // „1,5 MB" v textu = konstanta
        expect(AsistentKonstanty.maxBajtuFotky, 1500000);
        expect(
          textAsistentDuvodu(l10n, AsistentDuvod.fotkaVelka),
          contains(loc == 'en' ? '1.5 MB' : '1,5 MB'),
        );
      }
    });
  });
}
