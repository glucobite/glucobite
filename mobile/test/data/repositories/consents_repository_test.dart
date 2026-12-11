import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/remote/consents_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';

/// Consent (D-01): parsování odpovědí serveru.
///
/// PROČ: `needs_reconsent` je JEDINÝ signál, že se změnilo znění souhlasu.
/// Když ho appka přehlédne (jak se to dělo do 2026-08), uživatel se o změně
/// nedozví a auditní stopa lže. Tenhle test hlídá přesný tvar, který dnes
/// vrací `GET /api/v1/consents` (`routers/consents.py`).
///
///     cd mobile && flutter test test/data/repositories/consents_repository_test.dart
class MockConsentsApiClient extends Mock implements ConsentsApiClient {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockConsentsApiClient api;
  late ConsentsRepository repo;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    api = MockConsentsApiClient();
    repo = ConsentsRepository(apiClient: api);
  });

  Map<String, dynamic> serverResponse() => <String, dynamic>{
        'consents': [
          {
            'purpose': 'care_analytics',
            'status': 'granted',
            'version': 2,
            'locale': 'cs',
            'granted_at': '2026-08-03T10:00:00Z',
            'revoked_at': null,
            'needs_reconsent': true,
          },
          {
            'purpose': 'model_training',
            'status': 'revoked',
            'version': null,
            'locale': null,
            'granted_at': null,
            'revoked_at': '2026-07-01T10:00:00Z',
            'needs_reconsent': false,
          },
        ],
      };

  group('getStates', () {
    test('přečte needs_reconsent i udělenou verzi z tvaru dnešního serveru',
        () async {
      when(() => api.getStates()).thenAnswer((_) async => serverResponse());

      final states = await repo.getStates();

      final care = states.firstWhere((s) => s.purpose == 'care_analytics');
      expect(care.granted, isTrue);
      expect(care.needsReconsent, isTrue);
      expect(care.version, 2);

      final model = states.firstWhere((s) => s.purpose == 'model_training');
      expect(model.granted, isFalse);
      expect(model.needsReconsent, isFalse);
    });

    test('chybějící needs_reconsent = false (starší server → neptáme se)',
        () async {
      when(() => api.getStates()).thenAnswer((_) async => <String, dynamic>{
            'consents': [
              {'purpose': 'care_analytics', 'status': 'granted', 'version': 3},
            ],
          },);

      final states = await repo.getStates();
      expect(states.single.granted, isTrue);
      expect(states.single.needsReconsent, isFalse);
    });

    test('getGrantedMap zůstává mapou purpose→granted', () async {
      when(() => api.getStates()).thenAnswer((_) async => serverResponse());

      final map = await repo.getGrantedMap();
      expect(map['care_analytics'], isTrue);
      expect(map['model_training'], isFalse);
    });
  });

  group('getTexts', () {
    test('parsuje znění, verzi i otisk textu', () async {
      when(() => api.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => <String, dynamic>{
                'version': 3,
                'locale': 'cs',
                'draft': true,
                'available': true,
                'purposes': {
                  'care_analytics': {
                    'title': 'Zpracování dat pro péči',
                    'body': 'Dlouhý právní text.',
                    'text_hash': 'abc123',
                  },
                },
              },);

      final texts = await repo.getTexts(locale: 'cs');
      expect(texts.isAvailable, isTrue);
      expect(texts.version, 3);
      expect(texts.locale, 'cs');
      expect(texts.byPurpose['care_analytics']!.body, 'Dlouhý právní text.');
      expect(texts.byPurpose['care_analytics']!.textHash, 'abc123');
    });

    test('available=false → prázdné (appka se pak neptá)', () async {
      when(() => api.getTexts(locale: any(named: 'locale')))
          .thenAnswer((_) async => <String, dynamic>{
                'version': null,
                'locale': 'cs',
                'purposes': <String, dynamic>{},
                'available': false,
              },);

      final texts = await repo.getTexts(locale: 'cs');
      expect(texts.isAvailable, isFalse);
    });
  });

  // ═════════════════════════════════════════════════════════════════════════
  // ⚖️ VARIANTA C3 (18. 9. 2026) — server umí říct, co ZASTAVIL
  // ═════════════════════════════════════════════════════════════════════════
  //
  // 🔴 Kdyby appka tohle pole přehlédla, zpracování by se zastavilo
  // **potichu** a uživatel by viděl jen to, že mu něco přestalo fungovat.
  // ⭐⭐ *Zastavení, o kterém se člověk nedozví, je porucha.*
  group('getSnapshot / zastavene_ucely', () {
    test('přečte seznam zastavených účelů i s důvodem', () async {
      when(() => api.getStates()).thenAnswer((_) async => <String, dynamic>{
            'consents': <dynamic>[],
            'zastavene_ucely': [
              {
                'purpose': 'model_training',
                'duvod': 'Nové znění souhlasu čeká na potvrzení už 15 dní.',
                'dnu_po_lhute': 5,
              },
            ],
          },);

      final snap = await repo.getSnapshot();
      expect(snap.stopped, hasLength(1));
      expect(snap.stopped.single.purpose, 'model_training');
      expect(snap.stopped.single.dnuPoLhute, 5);
      expect(snap.stopped.single.duvod, contains('15 dní'));
    });

    test('starší backend pole neposílá ⇒ prázdno, ⛔ ne pád', () async {
      // ⭐ Tohle je ta věc, která NESMÍ rozbít obrazovku Souhlasy: pole je
      // doplňkové a jeho absence znamená „server neumí zastavovat".
      when(() => api.getStates()).thenAnswer((_) async => <String, dynamic>{
            'consents': <dynamic>[],
          },);

      final snap = await repo.getSnapshot();
      expect(snap.stopped, isEmpty);
    });

    test('⛔ položka bez důvodu se přeskočí', () async {
      // 🪤 Prázdný řádek „něco se zastavilo, ale nevíme co" je horší než
      // žádný — uživatel by neměl co dělat.
      when(() => api.getStates()).thenAnswer((_) async => <String, dynamic>{
            'consents': <dynamic>[],
            'zastavene_ucely': [
              {'purpose': 'model_training'},
              {'duvod': 'bez účelu'},
              {'purpose': 'crash_reports', 'duvod': '   '},
              {'purpose': 'labs_docs_processing', 'duvod': 'Platný důvod.'},
            ],
          },);

      final snap = await repo.getSnapshot();
      expect(snap.stopped, hasLength(1));
      expect(snap.stopped.single.purpose, 'labs_docs_processing');
    });

    test('⛔ rozbitý tvar nepoloží obrazovku', () async {
      when(() => api.getStates()).thenAnswer((_) async => <String, dynamic>{
            'consents': <dynamic>[],
            'zastavene_ucely': 'tohle tam nemá co dělat',
          },);

      final snap = await repo.getSnapshot();
      expect(snap.stopped, isEmpty);
    });
  });
}
