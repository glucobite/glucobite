// ⭐ Web 10. kolo (25. 11. 2026, majitel R2): panel „Synchronizace“ po klepnutí
// na odznak. ⛔ Jen zobrazení + „Zkusit odeslat znovu“, nic nemaže.
import 'dart:async';
import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:mocktail/mocktail.dart';

import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/sync_panel.dart';

class _MockSync extends Mock implements SyncService {}

PocetNeodeslanych _pocet({int jidla = 0, int davky = 0}) => PocetNeodeslanych(
      podleDruhu: {'jidla': jidla, 'davky': davky},
      fronta: const {},
      fotky: 0,
      telemetrie: 0,
    );

Widget _app(Widget w) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: w),
    );

void main() {
  late _MockSync sync;
  late StreamController<bool> syncing;

  setUp(() {
    sync = _MockSync();
    syncing = StreamController<bool>.broadcast();
    when(() => sync.isSyncing).thenReturn(false);
    when(() => sync.syncingStream).thenAnswer((_) => syncing.stream);
    when(() => sync.lastSyncStream).thenAnswer((_) => const Stream.empty());
    when(() => sync.lastSyncTime).thenReturn(DateTime.now().subtract(const Duration(minutes: 3)));
    when(() => sync.sync()).thenAnswer((_) async => const SyncResult());
  });

  tearDown(() => syncing.close());

  String stav(WidgetTester t) =>
      (t.widget(find.byKey(const ValueKey('sync_panel_stav'))) as Text).data!;

  testWidgets('prázdná fronta ⇒ „✓ Vše odesláno“', (t) async {
    await t.pumpWidget(_app(SyncPanel(syncService: sync, nactiPocet: () async => _pocet())));
    await t.pumpAndSettle();
    expect(stav(t), '✓ Vše odesláno — v telefonu nic nečeká.');
    expect(find.text('Poslední synchronizace: před 3 min'), findsOneWidget);
  });

  testWidgets('čekající záznamy ⇒ počet podle druhu, nic nemaže', (t) async {
    await t.pumpWidget(
        _app(SyncPanel(syncService: sync, nactiPocet: () async => _pocet(jidla: 2, davky: 1))),);
    await t.pumpAndSettle();
    expect(stav(t), 'Čeká na odeslání: 2 jídla, 1 dávka. Nic se nemaže, aplikace to zkouší dál.');
  });

  testWidgets('nečitelné počty ⇒ ⛔ netvrdí „Vše odesláno“', (t) async {
    await t.pumpWidget(
        _app(SyncPanel(syncService: sync, nactiPocet: () async => throw StateError('x'))),);
    await t.pumpAndSettle();
    expect(stav(t), isNot(contains('Vše odesláno')));
    expect(stav(t), contains('Nepodařilo se zjistit'));
  });

  testWidgets('„Zkusit odeslat znovu“ spustí stávající synchronizaci', (t) async {
    await t.pumpWidget(_app(SyncPanel(syncService: sync, nactiPocet: () async => _pocet())));
    await t.pumpAndSettle();
    expect(find.text('Zkusit odeslat znovu'), findsOneWidget);
    await t.tap(find.byKey(const ValueKey('sync_panel_odeslat')));
    await t.pump();
    verify(() => sync.sync()).called(1);
  });

  testWidgets('během synchronizace tlačítko nejde a po doběhnutí se přepočítá', (t) async {
    var volani = 0;
    await t.pumpWidget(_app(SyncPanel(
      syncService: sync,
      nactiPocet: () async {
        volani++;
        return _pocet();
      },
    ),),);
    await t.pumpAndSettle();
    syncing.add(true);
    await t.pump();
    await t.pump();
    expect(find.text('Odesílám…'), findsOneWidget);
    syncing.add(false);
    await t.pumpAndSettle();
    expect(volani, 2);
  });

  test('odznak na Přehledu otevře panel (ne okamžitý sync); panel nic nemaže', () {
    final dash = File('lib/presentation/pages/dashboard/dashboard_page.dart').readAsStringSync();
    expect(dash, contains('onTap: () => unawaited(otevriSyncPanel(context))'));
    final panel = File('lib/presentation/widgets/sync_panel.dart').readAsStringSync();
    for (final zakazane in ['delete(', 'zahodNeodeslane', 'vratitDeadLetterDoFronty', '.remove(']) {
      expect(panel, isNot(contains(zakazane)), reason: zakazane);
    }
  });
}
