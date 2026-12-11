// ⭐ B7 (medicínský audit 2026-10, K6 + K14 kolo 8; NOC-OTAZKY A5, A8):
// parametry aktivního inzulinu nastavitelné pro každého uživatele.
//
// Dnes (před B7) spadne: `IobCalculator.nastavParametry`, `calculateIobPresne`,
// `oknoMin`, `lib/utils/iob_parametry.dart` ani `IobParametryService`
// neexistují (test se nezkompiluje). Po B7 projde.
//
// ⭐ Pravidlo 0.8 (server i mobil počítají totéž): výpočet i validace se
// ověřují proti SPOLEČNÉMU fixture
// `backend/tests/fixtures/iob_parametry_shoda_2026_10_02.json` — tentýž
// soubor čte pytest na serveru. Testy se spouštějí z `mobile/` ⇒ cesta
// `../backend/...`.
//
// 🔒 Bit po bitu: s dnešními (migrovanými) parametry musí mobil počítat
// PŘESNĚ jako před B7.

import 'dart:convert';
import 'dart:io';

import 'package:dio/dio.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/account_switch_cleanup.dart';
import 'package:mobile/core/services/iob_parametry_service.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/data/remote/iob_nastaveni_api_client.dart';
import 'package:mobile/utils/iob_calculator.dart';
import 'package:mobile/utils/iob_parametry.dart';

const _fixture = '../backend/tests/fixtures/iob_parametry_shoda_2026_10_02.json';

final DateTime _ted = DateTime.utc(2026, 10, 2, 12);

InsulinDoseRow _davka({
  required double amount,
  required int minutPred,
  String insulinName = 'NovoRapid',
  String? insulinType = 'rapid',
  String? insulinSubtype,
  bool isPrime = false,
}) {
  final t = _ted.subtract(Duration(minutes: minutPred));
  final key = '${t.microsecondsSinceEpoch}-$amount-$insulinName-$minutPred';
  return InsulinDoseRow(
    localId: 1,
    localUuid: 'uuid-$key',
    userId: 1,
    amount: amount,
    // `insulinType` je v DB povinné; null z fixture ⇒ prázdný řetězec by
    // nebyl rapid — fixture ale typ posílá vždy (server `_is_rapid(None)`).
    insulinType: insulinType ?? 'rapid',
    insulinName: insulinName,
    timestamp: t,
    source: 'manual',
    idempotencyKey: 'idem-$key',
    insulinSubtype: insulinSubtype,
    isPrime: isPrime,
    isDeleted: false,
    syncStatus: 'synced',
    createdAtLocal: t,
    updatedAtLocal: t,
  );
}

/// Pestrá sada dávek: všechny subtypy, detekce z názvu, neznámý subtyp,
/// prostřik, bazál, budoucí dávka, dávka za hranou DIA.
List<InsulinDoseRow> _pestreDavky() => <InsulinDoseRow>[
      _davka(amount: 4, minutPred: 0, insulinSubtype: 'fiasp'),
      _davka(amount: 4, minutPred: 37, insulinSubtype: 'fiasp'),
      _davka(amount: 6.5, minutPred: 95, insulinSubtype: 'novorapid'),
      _davka(amount: 3, minutPred: 130, insulinSubtype: 'humalog'),
      _davka(amount: 2.5, minutPred: 200, insulinSubtype: 'apidra'),
      _davka(amount: 5, minutPred: 61, insulinSubtype: 'lyumjev'),
      _davka(amount: 1.5, minutPred: 250, insulinSubtype: 'other'),
      _davka(amount: 2, minutPred: 45, insulinName: 'Fiasp'),
      _davka(amount: 2, minutPred: 75, insulinName: 'Humalog Junior'),
      _davka(amount: 3, minutPred: 110, insulinSubtype: 'tajemny'),
      _davka(amount: 2, minutPred: 20, isPrime: true),
      _davka(amount: 12, minutPred: 60, insulinType: 'long'),
      _davka(amount: 3, minutPred: -10),
      _davka(amount: 8, minutPred: 299, insulinSubtype: 'novorapid'),
      _davka(amount: 8, minutPred: 241, insulinSubtype: 'fiasp'),
    ];

IobTabulka _tabulkaZFixture(Object? raw) {
  final t = iobTabulkaZJson(raw);
  expect(t, isNotNull, reason: 'vadná tabulka ve fixture: $raw');
  return t!;
}

class _FakeApi extends IobNastaveniApiClient {
  _FakeApi(this.odpoved) : super(dio: Dio());

  IobNastaveni? Function() odpoved;
  int volani = 0;

  @override
  Future<IobNastaveni> nacti({Duration? timeout}) async {
    volani++;
    final o = odpoved();
    if (o == null) throw Exception('offline');
    return o;
  }
}

IobNastaveni _odpoved(IobTabulka t, String verze) => IobNastaveni.fromJson(
      <String, Object?>{
        'verze': verze,
        'bez_nastaveni': false,
        'parametry': <String, Object?>{
          for (final e in t.entries)
            e.key: <String, int>{
              'dia_min': e.value['dia']!,
              'peak_min': e.value['peak']!,
            },
        },
        'polozky': <Object?>[],
      },
    );

void main() {
  tearDown(IobCalculator.resetNaNenactene);

  group('🔒 bit po bitu s dnešními parametry (migrace)', () {
    test('výchozí stav = nenačteno ⇒ dnešní tabulka', () {
      expect(IobCalculator.parametryNactene, isFalse);
      expect(
        iobTabulkySeShoduji(
          IobCalculator.aktivniParametry,
          IobCalculator.parametryPredB7,
        ),
        isTrue,
      );
      expect(
        iobTabulkySeShoduji(IobPredvolby.migrace, IobCalculator.parametryPredB7),
        isTrue,
        reason: 'předvolba „převzato" = dnešní tabulka (jako server)',
      );
    });

    test('calculateIob: bez parametrů == s parametry migrace (každý čas)', () {
      final davky = _pestreDavky();
      for (var posun = -30; posun <= 330; posun += 7) {
        final now = _ted.add(Duration(minutes: posun));
        final bez = IobCalculator.calculateIob(davky, now: now);
        final s = IobCalculator.calculateIob(
          davky,
          now: now,
          parametry: IobPredvolby.migrace,
        );
        expect(s, bez, reason: 'posun $posun min');
        // Přesná hodnota taky bit po bitu (ne jen po zaokrouhlení).
        expect(
          IobCalculator.calculateIobPresne(
            davky,
            now: now,
            parametry: IobPredvolby.migrace,
          ),
          IobCalculator.calculateIobPresne(davky, now: now),
          reason: 'posun $posun min',
        );
      }
    });

    test('calculateIob po nastavParametry(migrace) == před načtením', () {
      final davky = _pestreDavky();
      final pred = <double>[
        for (var m = 0; m <= 320; m += 13)
          IobCalculator.calculateIob(
            davky,
            now: _ted.add(Duration(minutes: m)),
          ),
      ];
      IobCalculator.nastavParametry(IobPredvolby.migrace, verze: 'migrace');
      expect(IobCalculator.parametryNactene, isTrue);
      final po = <double>[
        for (var m = 0; m <= 320; m += 13)
          IobCalculator.calculateIob(
            davky,
            now: _ted.add(Duration(minutes: m)),
          ),
      ];
      expect(po, pred);
    });

    test('calculateIob = zaokrouhlené calculateIobPresne (1 desetina)', () {
      final davky = _pestreDavky();
      final presne = IobCalculator.calculateIobPresne(davky, now: _ted);
      expect(
        IobCalculator.calculateIob(davky, now: _ted),
        double.parse(presne.toStringAsFixed(1)),
      );
    });

    test('golden A2 beze změny: 10 U NovoRapid ve 120 min ≈ 4.1 U', () {
      final d = [_davka(amount: 10, minutPred: 120)];
      expect(IobCalculator.calculateIob(d, now: _ted), closeTo(4.1, 0.05));
      IobCalculator.nastavParametry(IobPredvolby.migrace, verze: 'm');
      expect(IobCalculator.calculateIob(d, now: _ted), closeTo(4.1, 0.05));
    });
  });

  group('golden runbooku B7.3 (šablona v1 = Loop)', () {
    test('Fiasp 4 U po 120 min ≈ 1,26 U (dnes 0,96)', () {
      final d = [_davka(amount: 4, minutPred: 120, insulinSubtype: 'fiasp')];
      expect(
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
        closeTo(1.26, 0.05),
      );
      expect(
        IobCalculator.calculateIobPresne(d, now: _ted),
        closeTo(0.96, 0.05),
      );
    });

    test('NovoRapid 12 U po 180 min ≈ 2,50 U (dnes 1,91)', () {
      final d = [
        _davka(amount: 12, minutPred: 180, insulinSubtype: 'novorapid'),
      ];
      expect(
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
        closeTo(2.50, 0.05),
      );
      expect(
        IobCalculator.calculateIobPresne(d, now: _ted),
        closeTo(1.91, 0.05),
      );
    });

    test('aktivní parametry (null) = nastavené ze serveru', () {
      final d = [_davka(amount: 4, minutPred: 120, insulinSubtype: 'fiasp')];
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'v1');
      expect(
        IobCalculator.calculateIobPresne(d, now: _ted),
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
      );
    });

    test('neznámý subtyp ⇒ novorapid z AKTIVNÍ tabulky (jako server)', () {
      final d = [_davka(amount: 5, minutPred: 200, insulinSubtype: 'xyz')];
      final n = [
        _davka(amount: 5, minutPred: 200, insulinSubtype: 'novorapid'),
      ];
      expect(
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
        IobCalculator.calculateIobPresne(
          n,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
      );
    });

    test('živý příklad = stejná funkce jako výpočet dávky', () {
      final d = [_davka(amount: 4, minutPred: 120, insulinSubtype: 'fiasp')];
      expect(
        IobCalculator.prikladIob(
          subtyp: 'fiasp',
          davkaU: 4,
          minutPo: 120,
          parametry: IobPredvolby.loop,
        ),
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
      );
    });
  });

  group('⭐ A8: okno dávek = max(DIA) uživatele', () {
    test('nenačteno ⇒ 300, migrace ⇒ 300, Loop ⇒ 360, AAPS ⇒ 300', () {
      expect(IobCalculator.oknoMin, 300);
      IobCalculator.nastavParametry(IobPredvolby.migrace, verze: 'm');
      expect(IobCalculator.oknoMin, 300);
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'l');
      expect(IobCalculator.oknoMin, 360);
      IobCalculator.nastavParametry(IobPredvolby.aaps, verze: 'a');
      expect(IobCalculator.oknoMin, 300);
    });

    test('vlastní 9 h u jednoho subtypu ⇒ 540; nikdy méně než 300', () {
      final t = <String, Map<String, int>>{
        for (final s in kIobSubtypy) s: <String, int>{'dia': 255, 'peak': 60},
      };
      expect(IobCalculator.oknoProParametry(t), 300);
      t['humalog'] = <String, int>{'dia': 540, 'peak': 75};
      expect(IobCalculator.oknoProParametry(t), 540);
    });

    test('DAO okno: bez hoursBack = oknoMin, s hoursBack = hodiny', () {
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'l');
      expect(InsulinDoseDao.oknoIob(), const Duration(minutes: 360));
      expect(
        InsulinDoseDao.oknoIob(hoursBack: 720),
        const Duration(hours: 720),
      );
      IobCalculator.resetNaNenactene();
      expect(InsulinDoseDao.oknoIob(), const Duration(minutes: 300));
    });

    test('dávka 330 min stará: s Loopem se počítá, s dnešní tabulkou ne', () {
      final d = [
        _davka(amount: 10, minutPred: 330, insulinSubtype: 'novorapid'),
      ];
      expect(IobCalculator.calculateIobPresne(d, now: _ted), 0.0);
      expect(
        IobCalculator.calculateIobPresne(
          d,
          now: _ted,
          parametry: IobPredvolby.loop,
        ),
        greaterThan(0.0),
      );
    });
  });

  group('validace mezí + A5 (kódy jako server)', () {
    IobValidace v(String s, int d, int p) =>
        validujIobParametr(subtyp: s, diaMin: d, peakMin: p);

    test('runbook B7.7: 200 / 600 / peak 30 u Fiaspu ⇒ chyby; 240 ⇒ varování',
        () {
      expect(v('fiasp', 200, 55).chyby, ['dia_mimo_meze', 'dia_krok']);
      expect(v('fiasp', 600, 55).chyby, ['dia_mimo_meze']);
      expect(v('fiasp', 360, 30).chyby, ['peak_mimo_meze']);
      final w = v('fiasp', 240, 55);
      expect(w.chyby, isEmpty);
      expect(w.varovani, ['dia_pod_5h']);
      expect(v('fiasp', 300, 55).varovani, isEmpty);
    });

    test('A5: peak ≤ DIA/2 − 5', () {
      expect(v('other', 240, 120).chyby, contains('peak_nad_polovinou_dia'));
      expect(v('other', 240, 115).chyby, isEmpty);
      expect(IobMeze.peakMaxProDia(240), 115);
    });

    test('kroky, rozsahy subtypů, neznámý subtyp', () {
      expect(v('novorapid', 365, 75).chyby, ['dia_krok']);
      expect(v('novorapid', 360, 77).chyby, ['peak_krok']);
      expect(v('lyumjev', 360, 35).chyby, isEmpty);
      expect(v('humalog', 360, 45).chyby, ['peak_mimo_meze']);
      expect(v('xyz', 360, 75).chyby, ['neznamy_subtyp']);
      // Všechny předvolby jsou platné.
      for (final t in [
        IobPredvolby.loop,
        IobPredvolby.aaps,
        IobPredvolby.migrace,
      ]) {
        for (final s in kIobSubtypy) {
          expect(v(s, t[s]!['dia']!, t[s]!['peak']!).chyby, isEmpty);
        }
      }
    });

    test('nastavParametry odmítne nepoužitelnou tabulku a stav nezmění', () {
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'l');
      final spatna = <String, Map<String, int>>{
        for (final s in kIobSubtypy) s: <String, int>{'dia': 240, 'peak': 120},
      };
      expect(
        () => IobCalculator.nastavParametry(spatna, verze: 'x'),
        throwsArgumentError,
      );
      final neuplna = <String, Map<String, int>>{
        'fiasp': <String, int>{'dia': 360, 'peak': 55},
      };
      expect(
        () => IobCalculator.nastavParametry(neuplna, verze: 'y'),
        throwsArgumentError,
      );
      expect(IobCalculator.verzeParametru, 'l');
      expect(IobCalculator.oknoMin, 360);
    });

    test('zmenaParametru hlásí změnu (dashboard přepočítá okno)', () {
      var pocet = 0;
      void l() => pocet++;
      IobCalculator.zmenaParametru.addListener(l);
      addTearDown(() => IobCalculator.zmenaParametru.removeListener(l));
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'l');
      IobCalculator.nastavParametry(IobPredvolby.loop, verze: 'l'); // beze změny
      IobCalculator.resetNaNenactene();
      expect(pocet, 2);
    });
  });

  group('⭐ shoda se serverem (sdílený fixture)', () {
    late Map<String, dynamic> fx;

    setUpAll(() {
      final f = File(_fixture);
      expect(
        f.existsSync(),
        isTrue,
        reason: 'chybí sdílený fixture $_fixture (vytváří backend B7)',
      );
      fx = jsonDecode(f.readAsStringSync()) as Map<String, dynamic>;
    });

    test('předvolby ve fixture = předvolby v mobilu', () {
      final p = fx['predvolby'] as Map<String, dynamic>;
      expect(
        iobTabulkySeShoduji(_tabulkaZFixture(p['loop']), IobPredvolby.loop),
        isTrue,
      );
      expect(
        iobTabulkySeShoduji(_tabulkaZFixture(p['aaps']), IobPredvolby.aaps),
        isTrue,
      );
      expect(
        iobTabulkySeShoduji(
          _tabulkaZFixture(p['migrace']),
          IobPredvolby.migrace,
        ),
        isTrue,
      );
    });

    test('IOB: calculateIobPresne == serverový calculate_iob_at_time', () {
      final predvolby = fx['predvolby'] as Map<String, dynamic>;
      final pripady = fx['pripady'] as List<dynamic>;
      expect(pripady, isNotEmpty);
      for (final raw in pripady) {
        final c = raw as Map<String, dynamic>;
        final IobTabulka parametry = c['parametry'] != null
            ? _tabulkaZFixture(c['parametry'])
            : _tabulkaZFixture(predvolby[c['predvolba'] as String]);
        final davky = <InsulinDoseRow>[
          for (final d in (c['davky'] as List<dynamic>))
            _davka(
              amount: ((d as Map<String, dynamic>)['amount'] as num).toDouble(),
              minutPred: (d['minut_pred'] as num).toInt(),
              insulinSubtype: d['insulin_subtype'] as String?,
              insulinName: (d['insulin_name'] as String?) ?? '',
              insulinType: d['insulin_type'] as String?,
              isPrime: d['is_prime'] == true,
            ),
        ];
        final vysledek = IobCalculator.calculateIobPresne(
          davky,
          now: _ted,
          parametry: parametry,
        );
        expect(
          vysledek,
          closeTo((c['ocekavane_iob'] as num).toDouble(), 0.001),
          reason: '${c['nazev']}',
        );
      }
    });

    test('validace: kódy chyb a varování == server', () {
      final validace = fx['validace'] as List<dynamic>;
      expect(validace, isNotEmpty);
      for (final raw in validace) {
        final c = raw as Map<String, dynamic>;
        final v = validujIobParametr(
          subtyp: c['insulin_subtype'] as String,
          diaMin: (c['dia_min'] as num).toInt(),
          peakMin: (c['peak_min'] as num).toInt(),
        );
        final popis =
            '${c['insulin_subtype']} ${c['dia_min']}/${c['peak_min']}';
        expect(
          v.chyby,
          unorderedEquals((c['chyby'] as List<dynamic>).cast<String>()),
          reason: popis,
        );
        expect(
          v.varovani,
          unorderedEquals((c['varovani'] as List<dynamic>).cast<String>()),
          reason: popis,
        );
      }
    });
  });

  group('API kontrakt GET /iob/nastaveni', () {
    test('odpověď serveru se přečte; vadná ⇒ FormatException', () {
      final n = IobNastaveni.fromJson(<String, Object?>{
        'verze': '17',
        'bez_nastaveni': true,
        'parametry': <String, Object?>{
          for (final s in kIobSubtypy)
            s: <String, int>{
              'dia_min': IobPredvolby.loop[s]!['dia']!,
              'peak_min': IobPredvolby.loop[s]!['peak']!,
            },
        },
        'polozky': <Object?>[
          <String, Object?>{
            'insulin_subtype': 'fiasp',
            'dia_min': 360,
            'peak_min': 55,
            'zdroj': 'sablona',
            'predvolba': 'loop',
            'platne_od': null,
            'poznamka': null,
          },
        ],
        'max_dia_min': 360,
      });
      expect(n.verze, '17');
      expect(n.bezNastaveni, isTrue);
      expect(iobTabulkySeShoduji(n.parametry, IobPredvolby.loop), isTrue);
      expect(n.polozka('fiasp')?.predvolba, 'loop');

      expect(
        () => IobNastaveni.fromJson(<String, Object?>{
          'verze': '1',
          'parametry': <String, Object?>{
            'fiasp': <String, int>{'dia_min': 360, 'peak_min': 55},
          },
        }),
        throwsFormatException,
      );
    });
  });

  group('cache a účty (IobParametryService)', () {
    late _FakeApi api;
    late IobParametryService sluzba;
    IobNastaveni? odpoved;

    setUp(() {
      SharedPreferences.setMockInitialValues(<String, Object>{
        AccountScope.prefKeyActiveAccountUserId: 7,
      });
      odpoved = _odpoved(IobPredvolby.loop, 'v1');
      api = _FakeApi(() => odpoved);
      sluzba = IobParametryService(api: () => api);
    });

    tearDown(() => sluzba.dispose());

    test('server ⇒ výpočet + cache s user_id; restart ⇒ z cache', () async {
      final n = await sluzba.obnovZeServeru();
      expect(n, isNotNull);
      expect(IobCalculator.parametryNactene, isTrue);
      expect(IobCalculator.oknoMin, 360);
      final prefs = await SharedPreferences.getInstance();
      final cache = jsonDecode(prefs.getString(IobParametryService.prefKlic)!)
          as Map<String, dynamic>;
      expect(cache['user_id'], 7);
      expect(cache['verze'], 'v1');

      // „Restart appky": paměť pryč, cache zůstala.
      IobCalculator.resetNaNenactene();
      expect(await sluzba.nactiZCache(), isTrue);
      expect(IobCalculator.verzeParametru, 'v1');
      expect(IobCalculator.oknoMin, 360);
    });

    test('⛔ cache jiného účtu se nepoužije (a smaže se)', () async {
      await sluzba.obnovZeServeru();
      IobCalculator.resetNaNenactene();
      final prefs = await SharedPreferences.getInstance();
      await prefs.setInt(AccountScope.prefKeyActiveAccountUserId, 8);
      expect(await sluzba.nactiZCache(), isFalse);
      expect(IobCalculator.parametryNactene, isFalse);
      expect(prefs.getString(IobParametryService.prefKlic), isNull);
    });

    test('offline bez cache ⇒ zůstane „nenačteno" (dnešní tabulka)', () async {
      odpoved = null;
      await sluzba.obnovKdyzTreba();
      expect(api.volani, 1);
      expect(IobCalculator.parametryNactene, isFalse);
      expect(IobCalculator.oknoMin, 300);
    });

    test('offline s cache téhož účtu ⇒ použije cache', () async {
      await sluzba.obnovZeServeru();
      IobCalculator.resetNaNenactene();
      odpoved = null;
      await sluzba.obnovKdyzTreba();
      expect(IobCalculator.parametryNactene, isTrue);
      expect(IobCalculator.verzeParametru, 'v1');
    });

    test('čerstvé parametry ⇒ obnovKdyzTreba nejde na server', () async {
      await sluzba.obnovZeServeru();
      await sluzba.obnovKdyzTreba();
      expect(api.volani, 1);
    });

    test('změna generace účtu ⇒ nenačteno', () async {
      await sluzba.obnovZeServeru();
      expect(IobCalculator.parametryNactene, isTrue);
      AccountScope.bumpGeneration('test_b7');
      expect(IobCalculator.parametryNactene, isFalse);
    });

    test('přepnutí účtu maže cache (prefsOsobni) i paměť', () async {
      await sluzba.obnovZeServeru();
      expect(
        AccountSwitchCleanup.prefsOsobni,
        contains(IobParametryService.prefKlic),
      );
      await sluzba.smazCache();
      final prefs = await SharedPreferences.getInstance();
      expect(prefs.getString(IobParametryService.prefKlic), isNull);
      expect(IobCalculator.parametryNactene, isFalse);
    });
  });
}
