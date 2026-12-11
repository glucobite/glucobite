// ════════════════════════════════════════════════════════════════════════
// 📮 F9-S „přijímací schránka" (25. 10. 2026) — mobil.
//
// Dnes spadne (pole `dropbox_configured` / `last_sent_at` / `sent_at`, volání
// `/send`, `/revocation/send`, `/documents` ani nabídka před výmazem
// neexistují) → po implementaci projde. Hlídá:
//   * stav „odesílá se automaticky 1× denně" + poslední odeslání (změna
//     kontraktu 25. 10.: odesílá server po jednorázovém souhlasu);
//   * schránka nenastavená / starší server ⇒ věta proč, ⛔ tlačítko (DK11);
//   * vedlejší „Odeslat teď" jde jen po potvrzení dialogu;
//   * chyba odeslání ⇒ konkrétní důvod;
//   * odvolání ⇒ nabídka „Odeslat odvolání do schránky";
//   * dokumenty (NÁVRH) mají pruh, 404 ⇒ „server to zatím neumí";
//   * výmaz účtu: nabídka odvolání, ⛔ nikdy nezablokuje výmaz.
//
//     ověření jen přes .\scripts\gb.ps1 mobil
// ════════════════════════════════════════════════════════════════════════
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/data_subject_api_client.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_cubit.dart';
import 'package:mobile/presentation/pages/darovani/darovani_dokumenty_page.dart';
import 'package:mobile/presentation/pages/darovani/darovani_page.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';
import 'package:mobile/presentation/pages/darovani/odvolani_pred_vymazem.dart';
import 'package:mobile/presentation/pages/darovani/widgets/kontakt_volby.dart';
import 'package:mobile/presentation/pages/darovani/widgets/prosty_markdown.dart';
import 'package:mobile/presentation/pages/settings/my_data_page.dart';

class _Uloziste extends OdvolaciKodUloziste {
  @override
  Future<bool> uloz(String kod) async => true;
  @override
  Future<bool> jeUlozen() async => false;
  @override
  Future<String?> nacti() async => null;
  @override
  Future<void> smaz() async {}
}

DioException _chyba(String path, int kod, [dynamic data]) {
  final o = RequestOptions(path: path);
  return DioException(
    requestOptions: o,
    type: DioExceptionType.badResponse,
    response: Response<dynamic>(requestOptions: o, statusCode: kod, data: data),
  );
}

class _Api extends DonationApiClient {
  _Api({
    required this.stav,
    this.balicky = const [],
    this.odeslaniChyba,
    this.stavChyba,
    this.odvolani,
    this.dokumenty,
    this.dokumentyChyba,
  }) : super(dio: Dio());

  DonationStatus stav;
  List<DonationPackage> balicky;
  final DioException? odeslaniChyba;
  final Object? stavChyba;
  final DonationRevokeResult? odvolani;
  final DonationDocuments? dokumenty;
  final DioException? dokumentyChyba;
  final List<String> volani = [];

  @override
  Future<DonationStatus> getStatus() async {
    volani.add('status');
    if (stavChyba != null) throw stavChyba!;
    return stav;
  }

  @override
  Future<List<DonationPackage>> listPackages() async => balicky;

  @override
  Future<DonationSendResult> sendPackage(int id) async {
    volani.add('send:$id');
    if (odeslaniChyba != null) throw odeslaniChyba!;
    return DonationSendResult(status: 'sent', sentAt: DateTime(2026, 10, 25));
  }

  @override
  Future<DonationRevocationSendResult> sendRevocation() async {
    volani.add('revocation_send');
    if (odeslaniChyba != null) throw odeslaniChyba!;
    return const DonationRevocationSendResult(
      revocation: DonationSendResult(status: 'sent'),
    );
  }

  @override
  Future<DonationRevokeResult> revoke() async {
    volani.add('revoke');
    stav = const DonationStatus(
      available: true,
      reasonCode: 'revoked',
      dropboxConfigured: true,
    );
    return odvolani!;
  }

  @override
  Future<DonationDocuments> getDocuments(String lang) async {
    volani.add('documents:$lang');
    if (dokumentyChyba != null) throw dokumentyChyba!;
    return dokumenty!;
  }
}

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: child,
    );

/// ⛔ pumpAndSettle — stránka má spinner. 12 × 50 ms = dialogy stihnou
/// animaci zavření.
Future<void> _pumpuj(WidgetTester tester) async {
  for (var i = 0; i < 12; i++) {
    await tester.pump(const Duration(milliseconds: 50));
  }
}

/// Vysoká plocha ⇒ ListView postaví všechny karty (jinak líně chybí).
void _vysokaPlocha(WidgetTester tester) {
  tester.view.physicalSize = const Size(800, 3000);
  tester.view.devicePixelRatio = 1;
  addTearDown(tester.view.reset);
}

Future<void> _stranka(WidgetTester tester, _Api api) async {
  _vysokaPlocha(tester);
  await tester.pumpWidget(
    _app(
      DarovaniPage(
        vytvorCubit: () => DarovaniCubit(api: api, uloziste: _Uloziste()),
      ),
    ),
  );
  await _pumpuj(tester);
}

const _pripraveny = DonationPackage(id: 5, kind: 'data', status: 'ready');

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();
  final l10n = lookupAppLocalizations(const Locale('cs'));

  group('A modely a chyby', () {
    test('status čte dropbox_configured a last_sent_at; chybí ⇒ null'
        '_2026_10_25', () {
      final s = DonationStatus.fromJson(<String, dynamic>{
        'available': true,
        'enabled': true,
        'dropbox_configured': true,
        'last_sent_at': '2026-10-24T03:00:00Z',
      });
      expect(s.dropboxConfigured, isTrue);
      expect(s.lastSentAt, DateTime.utc(2026, 10, 24, 3));
      expect(s.odesilaAutomaticky, isTrue);
      final stary = DonationStatus.fromJson(<String, dynamic>{
        'available': true,
        'enabled': true,
      });
      expect(stary.dropboxConfigured, isNull);
      expect(stary.lastSentAt, isNull);
      expect(stary.odesilaAutomaticky, isFalse, reason: '⛔ vymyslet „odesílá"');
    });

    test('balíček čte sent_at / send_error; výsledek odeslání; dokumenty'
        '_2026_10_25', () {
      final p = DonationPackage.fromJson(<String, dynamic>{
        'id': 3,
        'status': 'ready',
        'sent_at': '2026-10-25T08:00:00Z',
        'send_error': 'dropbox_unreachable',
      });
      expect(p.jeOdeslan, isTrue);
      expect(p.sendError, 'dropbox_unreachable');
      expect(
        DonationSendResult.fromJson(<String, dynamic>{'status': 'already_sent'})
            .uzDrive,
        isTrue,
      );
      final d = DonationDocuments.fromJson(<String, dynamic>{
        'status': 'draft',
        'version': '2026-10-25',
        'documents': [
          {'id': 'souhlas', 'title': 'Souhlas', 'body_markdown': '# A'},
          'nesmysl',
        ],
      });
      expect(d.jeNavrh, isTrue);
      expect(d.documents.single.id, 'souhlas');
      expect(
        DonationDocuments.fromJson(const <String, dynamic>{}).jeNavrh,
        isTrue,
        reason: 'neznámý stav ⇒ pořád NÁVRH (fail-safe)',
      );
    });

    test('404 bez kódu na nové cestě ⇒ server_unsupported; s kódem ⇒ kód'
        '_2026_10_25', () {
      final bezKodu = DonationApiChyba.z(
        _chyba('/x', 404, {'error': 'Not Found', 'status_code': 404}),
      );
      expect(
        bezKodu.kodDuvodu(noveRozhrani: true),
        kDonationServerUnsupported,
      );
      expect(bezKodu.kodDuvodu(), 'nevime', reason: 'staré cesty beze změny');
      final sKodem = DonationApiChyba.z(
        _chyba('/x', 409, {
          'error': {'code': 'x', 'reason_code': 'dropbox_not_configured'},
        }),
      );
      expect(
        sKodem.kodDuvodu(noveRozhrani: true),
        'dropbox_not_configured',
      );
    });
  });

  group('B stránka darování', () {
    testWidgets('zapnuto + schránka ⇒ „automaticky 1× denně" + poslední '
        'odeslání_2026_10_25', (tester) async {
      final api = _Api(
        stav: DonationStatus(
          available: true,
          reasonCode: 'ok',
          enabled: true,
          dropboxConfigured: true,
          lastSentAt: DateTime(2026, 10, 24, 12),
        ),
      );
      await _stranka(tester, api);
      expect(find.text(l10n.f9SchrankaAutomaticky), findsOneWidget);
      expect(
        find.text(l10n.f9PosledniOdeslani('24. 10. 2026')),
        findsOneWidget,
      );
      // Vypínač = dosavadní pauza.
      expect(find.byKey(const Key('f9_pauza')), findsOneWidget);
    });

    testWidgets('zapnuto + schránka, nic neodesláno ⇒ „Zatím nic"'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
      );
      await _stranka(tester, api);
      expect(find.text(l10n.f9ZatimNeodeslano), findsOneWidget);
    });

    testWidgets('schránka nenastavená ⇒ věta proč, ⛔ „Odeslat teď"'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: false,
        ),
        balicky: const [_pripraveny],
      );
      await _stranka(tester, api);
      expect(find.byKey(const Key('f9_schranka_nenastavena')), findsOneWidget);
      expect(find.byKey(const Key('f9_odeslat_5')), findsNothing);
      expect(find.byKey(const Key('f9_schranka_auto')), findsNothing);
    });

    testWidgets('starší server (bez pole) ⇒ „server to zatím neumí", '
        '⛔ tlačítko_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(available: true, enabled: true),
        balicky: const [_pripraveny],
      );
      await _stranka(tester, api);
      expect(find.text(l10n.f9SchrankaServerNeumi), findsOneWidget);
      expect(find.byKey(const Key('f9_odeslat_5')), findsNothing);
    });

    testWidgets('„Odeslat teď" jen po potvrzení dialogu_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
        balicky: const [_pripraveny],
      );
      await _stranka(tester, api);
      final b = find.byKey(const Key('f9_odeslat_5'));
      await tester.ensureVisible(b);
      await tester.tap(b);
      await _pumpuj(tester);
      expect(find.byKey(const Key('f9_odeslat_dialog')), findsOneWidget);
      expect(api.volani, isNot(contains('send:5')), reason: '⛔ bez potvrzení');
      await tester.tap(find.byKey(const Key('f9_odeslat_potvrdit')));
      await _pumpuj(tester);
      expect(api.volani, contains('send:5'));
      expect(find.text(l10n.f9SchrankaOdeslano), findsOneWidget);
    });

    testWidgets('chyba odeslání ⇒ konkrétní důvod_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
        balicky: const [_pripraveny],
        odeslaniChyba: _chyba('/send', 502, {
          'error': {
            'code': 'dropbox_unreachable',
            'reason_code': 'dropbox_unreachable',
          },
        }),
      );
      await _stranka(tester, api);
      final b = find.byKey(const Key('f9_odeslat_5'));
      await tester.ensureVisible(b);
      await tester.tap(b);
      await _pumpuj(tester);
      await tester.tap(find.byKey(const Key('f9_odeslat_potvrdit')));
      await _pumpuj(tester);
      expect(
        find.text(l10n.f9ChybaAkce(l10n.f9DuvodDropboxUnreachable)),
        findsOneWidget,
      );
    });

    testWidgets('odeslaný balíček ⇒ datum, ⛔ tlačítko; send_error ⇒ důvod'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
        balicky: [
          DonationPackage(
            id: 6,
            kind: 'data',
            status: 'ready',
            sentAt: DateTime(2026, 10, 25, 9),
          ),
          const DonationPackage(
            id: 7,
            kind: 'data',
            status: 'ready',
            sendError: 'dropbox_rejected',
          ),
        ],
      );
      await _stranka(tester, api);
      expect(find.text(l10n.f9BalicekOdeslan('25. 10. 2026')), findsOneWidget);
      expect(find.byKey(const Key('f9_odeslat_6')), findsNothing);
      expect(
        find.text(l10n.f9BalicekOdeslaniChyba(l10n.f9DuvodDropboxRejected)),
        findsOneWidget,
      );
      expect(find.byKey(const Key('f9_odeslat_7')), findsOneWidget);
    });

    testWidgets('po odvolání nabídne „Odeslat odvolání do schránky"'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          reasonCode: 'ok',
          enabled: true,
          dropboxConfigured: true,
        ),
        odvolani: const DonationRevokeResult(
          revoked: true,
          deletedPackages: 1,
          revocationPackage:
              DonationPackage(id: 9, kind: 'revocation', status: 'ready'),
        ),
      );
      await _stranka(tester, api);
      final o = find.byKey(const Key('f9_odvolat'));
      await tester.ensureVisible(o);
      await tester.tap(o);
      await _pumpuj(tester);
      await tester.tap(find.byKey(const Key('f9_odvolat_potvrdit')));
      await _pumpuj(tester);
      final s = find.byKey(const Key('f9_odvolani_do_schranky'));
      expect(s, findsOneWidget);
      expect(find.byKey(const Key('f9_odvolani_sdilet')), findsOneWidget);
      await tester.tap(s);
      await _pumpuj(tester);
      expect(api.volani, contains('revocation_send'));
      expect(find.text(l10n.f9OdvolaniOdeslano), findsOneWidget);
    });
  });

  // ⭐ RUN10 (13. 11. 2026, majitel „smaz slova navrh“): pruh „NÁVRH“
  // zmizel ⇒ testy hlídají, že ho stránka NEUKAZUJE (ani u stavu draft).
  group('C dokumenty', () {
    testWidgets('bez pruhu NÁVRH + seznam v jazyce appky_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(available: false),
        dokumenty: const DonationDocuments(
          status: 'draft',
          version: 'v-test',
          documents: [
            DonationDocument(
              id: 'souhlas',
              title: 'Souhlas s darováním',
              bodyMarkdown: '# Nadpis\n- **tučně** bod',
            ),
          ],
        ),
      );
      await tester.pumpWidget(
        _app(DarovaniDokumentyPage(nacti: api.getDocuments)),
      );
      await _pumpuj(tester);
      expect(api.volani, contains('documents:cs'));
      expect(find.byKey(const Key('f9_dokumenty_navrh')), findsNothing);
      expect(find.textContaining('NÁVRH'), findsNothing);
      expect(find.text('Souhlas s darováním'), findsOneWidget);
      expect(find.text(l10n.f9DokumentyVerze('v-test')), findsOneWidget);
    });

    testWidgets('starší server 404 ⇒ „zatím neumí", ⛔ pád_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(available: false),
        dokumentyChyba: _chyba('/documents', 404, {'error': 'Not Found'}),
      );
      await tester.pumpWidget(
        _app(DarovaniDokumentyPage(nacti: api.getDocuments)),
      );
      await _pumpuj(tester);
      expect(find.text(l10n.f9DokumentyServerNeumi), findsOneWidget);
      expect(find.byKey(const Key('f9_dokumenty_navrh')), findsNothing);
    });

    test('markdown: tučné úseky, ⛔ hvězdičky v textu_2026_10_25', () {
      final u = ProstyMarkdown.radekNaUseky('a **b** c', null);
      expect(u.map((s) => s.text).join(), 'a b c');
      expect(u[1].style?.fontWeight, FontWeight.w700);
    });
  });

  group('D výmaz účtu — nabídka odvolání (K-F9-1)', () {
    Future<bool?> spust(WidgetTester tester, _Api api) async {
      bool? vysledek;
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () async {
                  vysledek = await nabidnoutOdvolaniPredVymazem(
                    context,
                    api: api,
                    uloziste: _Uloziste(),
                  );
                },
                child: const Text('SPUSTIT'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('SPUSTIT'));
      await _pumpuj(tester);
      return vysledek;
    }

    testWidgets('starší server 404 ⇒ výmaz pokračuje bez dialogu_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(available: false),
        stavChyba: _chyba('/status', 404),
      );
      final v = await spust(tester, api);
      expect(v, isTrue);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsNothing);
    });

    testWidgets('bez darování ⇒ bez dialogu_2026_10_25', (tester) async {
      final api = _Api(stav: const DonationStatus(available: false));
      expect(await spust(tester, api), isTrue);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsNothing);
    });

    testWidgets('darování ⇒ dialog; „Zpět" ⇒ výmaz se nespustí_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
      );
      await spust(tester, api);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsOneWidget);
      // RUN10: poznámka „Text je NÁVRH“ odstraněna.
      expect(find.byKey(const Key('f9_vymaz_navrh')), findsNothing);
      expect(find.byKey(const Key('f9_vymaz_do_schranky')), findsOneWidget);
      await tester.tap(find.byKey(const Key('f9_vymaz_zpet')));
      await _pumpuj(tester);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsNothing);
      expect(api.volani, isNot(contains('revoke')));
    });

    testWidgets('„Odeslat do schránky" ⇒ odvolá + odešle, pak pokračuje'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
        odvolani: const DonationRevokeResult(
          revoked: true,
          revocationPackage:
              DonationPackage(id: 9, kind: 'revocation', status: 'ready'),
        ),
      );
      bool? v;
      await tester.pumpWidget(
        _app(
          Builder(
            builder: (context) => Scaffold(
              body: TextButton(
                onPressed: () async {
                  v = await nabidnoutOdvolaniPredVymazem(
                    context,
                    api: api,
                    uloziste: _Uloziste(),
                  );
                },
                child: const Text('SPUSTIT'),
              ),
            ),
          ),
        ),
      );
      await tester.tap(find.text('SPUSTIT'));
      await _pumpuj(tester);
      await tester.tap(find.byKey(const Key('f9_vymaz_do_schranky')));
      await _pumpuj(tester);
      expect(api.volani, containsAllInOrder(['revoke', 'revocation_send']));
      expect(v, isTrue);
      expect(find.text(l10n.f9OdvolaniOdeslano), findsOneWidget);
    });

    testWidgets('odeslání selže ⇒ důvod + kód, nabídka znovu (⛔ tiché '
        'selhání)_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          dropboxConfigured: true,
        ),
        odvolani: const DonationRevokeResult(
          revoked: true,
          donorId: 'donor-x',
          revocationCode: 'KOD-1234',
          revocationPackage:
              DonationPackage(id: 9, kind: 'revocation', status: 'ready'),
        ),
        odeslaniChyba: _chyba('/revocation/send', 502, {
          'error': {'reason_code': 'dropbox_unreachable'},
        }),
      );
      await spust(tester, api);
      await tester.tap(find.byKey(const Key('f9_vymaz_do_schranky')));
      await _pumpuj(tester);
      expect(
        find.text(
          l10n.f9OdvolaniOdeslaniChyba(l10n.f9DuvodDropboxUnreachable),
        ),
        findsOneWidget,
      );
      expect(find.text(l10n.f9OdvolaniKod('KOD-1234')), findsOneWidget);
      await tester.tap(find.text(l10n.f9Zavrit));
      await _pumpuj(tester);
      // Nabídka znovu ⇒ jde sdílet nebo pokračovat bez.
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsOneWidget);
      await tester.tap(find.byKey(const Key('f9_vymaz_bez')));
      await _pumpuj(tester);
      expect(
        api.volani.where((c) => c == 'revoke').length,
        1,
        reason: '⛔ odvolat dvakrát',
      );
    });

    testWidgets('už odvolané, neodeslané ⇒ nabídne odeslat bez revoke'
        '_2026_10_25', (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          reasonCode: 'revoked',
          dropboxConfigured: true,
        ),
        balicky: const [
          DonationPackage(id: 9, kind: 'revocation', status: 'ready'),
        ],
      );
      final v = await spust(tester, api);
      expect(v, isNull, reason: 'čeká na volbu v dialogu');
      await tester.tap(find.byKey(const Key('f9_vymaz_do_schranky')));
      await _pumpuj(tester);
      expect(api.volani, contains('revocation_send'));
      expect(api.volani, isNot(contains('revoke')));
    });
  });

  group('F volitelný kontakt a domácnost', () {
    test('settings čte volby; chybí ⇒ null; kořen statusu jako záloha'
        '_2026_10_25', () {
      final s = DonationStatus.fromJson(<String, dynamic>{
        'available': true,
        'settings': {
          'contact_opt_in': true,
          'contact_email': 'a@example.com',
          'share_household': false,
        },
      });
      expect(s.settings.contactOptIn, isTrue);
      expect(s.settings.contactEmail, 'a@example.com');
      expect(s.settings.shareHousehold, isFalse);
      final koren = DonationStatus.fromJson(<String, dynamic>{
        'available': true,
        'contact_opt_in': false,
        'share_household': false,
      });
      expect(koren.settings.contactOptIn, isFalse);
      final stary = DonationStatus.fromJson(<String, dynamic>{'available': true});
      expect(stary.settings.contactOptIn, isNull);
      expect(stary.settings.shareHousehold, isNull);
      expect(jePlatnyEmail('jmeno@example.com'), isTrue);
      expect(jePlatnyEmail('jmeno@'), isFalse);
      expect(jePlatnyEmail('bez zavinace.cz'), isFalse);
    });

    test('PUT /settings: vypnutý kontakt ⇒ e-mail null (smazat); starší '
        'volání bez nových klíčů_2026_10_25', () async {
      final tela = <dynamic>[];
      final dio = Dio()
        ..interceptors.add(
          InterceptorsWrapper(
            onRequest: (o, h) {
              tela.add(o.data);
              h.resolve(
                Response<dynamic>(
                  requestOptions: o,
                  statusCode: 200,
                  data: const <String, dynamic>{},
                ),
              );
            },
          ),
        );
      final api = DonationApiClient(dio: dio);
      await api.putSettings(
        categories: const {'glucose': true},
        intervalDays: 1,
        contactOptIn: false,
        contactEmail: 'a@example.com',
        shareHousehold: true,
      );
      await api.putSettings(categories: const {'glucose': true}, intervalDays: 1);
      final prvni = tela[0] as Map;
      expect(prvni['contact_opt_in'], isFalse);
      expect(prvni.containsKey('contact_email'), isTrue);
      expect(prvni['contact_email'], isNull, reason: 'vypnutí ⇒ smazat');
      expect(prvni['share_household'], isTrue);
      final druhe = tela[1] as Map;
      expect(druhe.containsKey('contact_opt_in'), isFalse);
      expect(druhe.containsKey('share_household'), isFalse);
    });

    testWidgets('volby: starší server ⇒ nic; zapnutý kontakt ⇒ varování '
        'a kontrola e-mailu_2026_10_25', (tester) async {
      var kontakt = false;
      var email = '';
      Widget volby({required bool ukaz}) => _app(
            Scaffold(
              body: StatefulBuilder(
                builder: (context, set) => ListView(
                  children: [
                    KontaktVolby(
                      ukazKontakt: ukaz,
                      ukazDomacnost: ukaz,
                      kontakt: kontakt,
                      email: email,
                      domacnost: false,
                      onKontakt: (v) => set(() => kontakt = v),
                      onEmail: (v) => set(() => email = v),
                      onDomacnost: (_) {},
                    ),
                  ],
                ),
              ),
            ),
          );
      await tester.pumpWidget(volby(ukaz: false));
      expect(find.byKey(const Key('f9_kontakt_volby')), findsNothing);

      await tester.pumpWidget(volby(ukaz: true));
      await _pumpuj(tester);
      expect(find.text(l10n.f9KontaktVarovani), findsOneWidget);
      expect(find.text(l10n.f9DomacnostVolba), findsOneWidget);
      expect(find.byKey(const Key('f9_kontakt_email')), findsNothing);
      await tester.tap(find.byKey(const Key('f9_kontakt_prepinac')));
      await _pumpuj(tester);
      expect(kontakt, isTrue);
      expect(find.text(l10n.f9KontaktEmailChyba), findsOneWidget);
      expect(KontaktVolby.emailOk(kontakt: kontakt, email: email), isFalse);
      await tester.enterText(
        find.byKey(const Key('f9_kontakt_email')),
        'clovek@example.com',
      );
      await _pumpuj(tester);
      expect(find.text(l10n.f9KontaktEmailChyba), findsNothing);
      expect(KontaktVolby.emailOk(kontakt: kontakt, email: email), isTrue);
    });

    testWidgets('stav: zapnuté volby jsou vidět na kartě_2026_10_25',
        (tester) async {
      final api = _Api(
        stav: const DonationStatus(
          available: true,
          enabled: true,
          settings: DonationSettings(
            contactOptIn: true,
            contactEmail: 'clovek@example.com',
            shareHousehold: true,
          ),
        ),
      );
      await _stranka(tester, api);
      expect(
        find.text(l10n.f9KontaktStav('clovek@example.com')),
        findsOneWidget,
      );
      expect(find.text(l10n.f9DomacnostStav), findsOneWidget);
    });
  });

  group('E výmaz účtu v Moje data', () {
    late _Api api;

    setUp(() async {
      await GetIt.instance.reset();
      api = _Api(
        stav: const DonationStatus(available: true, enabled: true),
      );
      GetIt.instance.registerSingleton<DataSubjectApiClient>(
        DataSubjectApiClient(dio: Dio()),
      );
      GetIt.instance.registerSingleton<AuthRepository>(_Auth());
      GetIt.instance.registerSingleton<DonationApiClient>(api);
    });

    tearDown(() async => GetIt.instance.reset());

    testWidgets('dárce: nejdřív nabídka odvolání, „bez" ⇒ dál varování '
        'o výmazu_2026_10_25', (tester) async {
      final router = GoRouter(
        initialLocation: '/my-data',
        routes: [
          GoRoute(path: '/my-data', builder: (_, __) => const MyDataPage()),
        ],
      );
      await tester.pumpWidget(
        MaterialApp.router(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      );
      await _pumpuj(tester);
      await tester.tap(find.byKey(const Key('my_data_delete_account')));
      await _pumpuj(tester);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsOneWidget);
      // Starší server bez schránky ⇒ jen sdílení / bez / zpět.
      expect(find.byKey(const Key('f9_vymaz_do_schranky')), findsNothing);
      await tester.tap(find.byKey(const Key('f9_vymaz_bez')));
      await _pumpuj(tester);
      expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    });

    testWidgets('server darování nezná ⇒ rovnou varování (⛔ blok)'
        '_2026_10_25', (tester) async {
      await GetIt.instance.unregister<DonationApiClient>();
      GetIt.instance.registerSingleton<DonationApiClient>(
        _Api(
          stav: const DonationStatus(available: false),
          stavChyba: _chyba('/status', 404),
        ),
      );
      final router = GoRouter(
        initialLocation: '/my-data',
        routes: [
          GoRoute(path: '/my-data', builder: (_, __) => const MyDataPage()),
        ],
      );
      await tester.pumpWidget(
        MaterialApp.router(
          locale: const Locale('cs'),
          localizationsDelegates: AppLocalizations.localizationsDelegates,
          supportedLocales: AppLocalizations.supportedLocales,
          routerConfig: router,
        ),
      );
      await _pumpuj(tester);
      await tester.tap(find.byKey(const Key('my_data_delete_account')));
      await _pumpuj(tester);
      expect(find.byKey(const Key('f9_vymaz_odvolani_dialog')), findsNothing);
      expect(find.byKey(const Key('delete_warning_dialog')), findsOneWidget);
    });
  });
}

class _Auth implements AuthRepository {
  @override
  Future<void> purgeLocalAccountData() async {}
  @override
  Future<void> forceLogout() async {}
  @override
  Future<void> logout() async {}
  @override
  Future<void> login({required String email, required String password}) async {}
  @override
  Future<bool> tryAutoLogin() async => false;
  @override
  Future<bool> get isAuthenticated async => true;
}
