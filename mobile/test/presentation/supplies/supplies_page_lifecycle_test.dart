// Zásoby — životní cyklus stránky během `await` (analyzer: use_build_context_synchronously).
//
// Co se hlídá: uživatel klikne na akci (−1 / smazat / …), operace na serveru
// se protáhne a on mezitím odejde zpět. Stránka je pryč, ale `catch` blok se
// pořád vykoná. Když se v něm sáhne na `context` mrtvého widgetu (typicky
// `AppLocalizations.of(context)`), Flutter to v debug buildu shodí.
//
// Proto se `l10n` bere PŘED awaitem a `_snack` má `mounted` guard. Tenhle test
// tu pojistku drží — bez ní padá s „looking up a deactivated widget's ancestor".
//
//     cd mobile && flutter test test/presentation/supplies/supplies_page_lifecycle_test.dart
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/supplies/supplies_page.dart';

class MockSuppliesRepository extends Mock implements SuppliesRepository {}

/// Jedna zásoba inzulínu — jen klíče, které karta opravdu čte.
List<Map<String, dynamic>> _oneSupply() => [
      <String, dynamic>{
        'id': 1,
        'kind': 'insulin',
        'label': 'Fiasp',
        'quantity': 2,
        'is_low': false,
      },
    ];

Widget _app() => const MaterialApp(
      locale: Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: SuppliesPage(),
    );

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late MockSuppliesRepository repo;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    repo = MockSuppliesRepository();
    final getIt = GetIt.instance;
    if (getIt.isRegistered<SuppliesRepository>()) {
      getIt.unregister<SuppliesRepository>();
    }
    getIt.registerSingleton<SuppliesRepository>(repo);
    when(() => repo.list()).thenAnswer((_) async => _oneSupply());
  });

  tearDown(() {
    final getIt = GetIt.instance;
    if (getIt.isRegistered<SuppliesRepository>()) {
      getIt.unregister<SuppliesRepository>();
    }
  });

  testWidgets('odchod ze stránky během „−1" nezpůsobí výjimku',
      (tester) async {
    final pending = Completer<Map<String, dynamic>>();
    // PA-P5 / V4-9: stránka posílá i klíč idempotence (pojmenovaný argument).
    when(
      () => repo.consume(
        any(),
        idempotencyKey: any(named: 'idempotencyKey'),
      ),
    ).thenAnswer((_) => pending.future);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.remove_circle_outline));
    await tester.pump();

    // Uživatel odejde zpět, zatímco server ještě odpovídá → State je disposed.
    await tester.pumpWidget(const MaterialApp(home: SizedBox.shrink()));
    await tester.pump();

    // Teprve teď to na serveru selže. Nikdo už nesmí sáhnout na mrtvý context.
    pending.completeError(Exception('offline'));
    await tester.pump();

    expect(tester.takeException(), isNull);
  });

  testWidgets('odchod ze stránky během mazání nezpůsobí výjimku',
      (tester) async {
    final pending = Completer<void>();
    when(() => repo.delete(any())).thenAnswer((_) => pending.future);

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();

    await tester.tap(find.byIcon(Icons.delete_outline));
    await tester.pump();

    await tester.pumpWidget(const MaterialApp(home: SizedBox.shrink()));
    await tester.pump();

    pending.completeError(Exception('offline'));
    await tester.pump();

    expect(tester.takeException(), isNull);
  });

  testWidgets('happy path se nezměnil — po „−1" se seznam načte znovu',
      (tester) async {
    when(
      () => repo.consume(
        any(),
        idempotencyKey: any(named: 'idempotencyKey'),
      ),
    ).thenAnswer((_) async => <String, dynamic>{'id': 1, 'quantity': 1});

    await tester.pumpWidget(_app());
    await tester.pumpAndSettle();
    verify(() => repo.list()).called(1);

    await tester.tap(find.byIcon(Icons.remove_circle_outline));
    await tester.pumpAndSettle();

    verify(
      () => repo.consume(
        1,
        idempotencyKey: any(named: 'idempotencyKey'),
      ),
    ).called(1);
    verify(() => repo.list()).called(1); // reload po úspěšné akci
    expect(tester.takeException(), isNull);
  });
}
