/// ════════════════════════════════════════════════════════════════════════
/// T2-A (T1-05 / O2 A / O2b A, 30. 9. 2026) — obrazovka „Upravit přehled",
/// patička skrytých karet a skrytá karta s varováním.
///
/// Dnes spadne: `DashboardLayoutEditorPage`, `DashboardHiddenFooter`,
/// `CartridgeStatusCard(onlyWhenWarning:)` neexistují (karta náplně byla
/// privátní `_CartridgeStatusCard` bez parametrů).
///
/// MUTACE, které test chytí:
///   • editor nabídne přepínač pro glykémii / hypo ⇒ test 1,
///   • přepínač se neuloží ⇒ test 2,
///   • `onReorder` bez `move` ⇒ test 3,
///   • výběr metriky, která už je v jiném slotu, ji zdvojí ⇒ test 4,
///   • patička se při 0 skrytých ukáže / při N neukáže ⇒ test 5,
///   • skrytá karta náplně se ukáže i BEZ varování / neukáže S varováním ⇒ 6.
///
///     cd mobile && flutter test test/presentation/dashboard/t2a_upravit_prehled_2026_09_30_test.dart
/// ════════════════════════════════════════════════════════════════════════
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/drivers/novopen6_nfc_driver.dart' show PenConfig;
import 'package:mobile/core/services/dashboard_layout_store.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_layout_editor_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart'
    show CartridgeStatusCard, cartridgeNeedsAttention;

/// Úložiště v paměti.
class PametovyBackend implements DashboardLayoutBackend {
  String? layout;
  String? slots;

  @override
  Future<String?> readLayout() async => layout;

  @override
  Future<void> writeLayout(String value) async {
    layout = value;
  }

  @override
  Future<String?> readGarminSlots() async => slots;

  @override
  Future<void> writeGarminSlots(String value) async {
    slots = value;
  }
}

Widget _app(Widget child) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: child,
    );

PenConfig _pero(double zbyva, {double prah = 20}) => PenConfig(
      penId: 'SN-1',
      name: 'Rychlé',
      insulinType: 'rapid',
      trackingEnabled: true,
      cartridgeFullU: 300,
      cartridgeRemainingU: zbyva,
      lowThresholdU: prah,
    );

void main() {
  late PametovyBackend backend;
  late DashboardLayoutStore store;

  setUp(() {
    backend = PametovyBackend();
    store = DashboardLayoutStore(backend: backend);
  });

  Future<void> otevri(WidgetTester tester) async {
    tester.view.physicalSize = const Size(1080, 3200);
    tester.view.devicePixelRatio = 2.0;
    addTearDown(tester.view.resetPhysicalSize);
    addTearDown(tester.view.resetDevicePixelRatio);
    await tester.pumpWidget(_app(DashboardLayoutEditorPage(store: store)));
    await tester.pumpAndSettle();
  }

  testWidgets('1) ⛔ pevné karty nemají přepínač, jen informaci „Vždy nahoře"',
      (tester) async {
    await otevri(tester);
    expect(find.text('Vždy nahoře'), findsOneWidget);
    // Přepínač má přesně 10 přesouvatelných karet — ⛔ žádná pevná.
    // 🪤 UX 2026-10-02: editor má navíc vypínač „Upozornění při korekci"
    // (mimo seznam karet) ⇒ počítají se jen přepínače v seznamu karet.
    expect(
      find.descendant(
        of: find.byType(ReorderableListView),
        matching: find.byType(Switch),
      ),
      findsNWidgets(10),
    );
    for (final id in DashboardCardIds.fixedTop) {
      expect(
        find.byKey(ValueKey<String>('t2a_edit_switch_$id')),
        findsNothing,
        reason: '$id se nesmí dát skrýt',
      );
    }
    expect(find.byType(ReorderableListView), findsOneWidget);
    // Výchozí pořadí v editoru = dnešní pořadí.
    final nazvy = <String>[
      'Aktivní inzulín (IOB)',
      'Inzulín v náplni pera',
      'Životnost senzoru',
    ];
    final y = <double>[
      for (final n in nazvy) tester.getTopLeft(find.text(n)).dy,
    ];
    expect(y[0] < y[1] && y[1] < y[2], isTrue);
  });

  testWidgets('2) vypnutí přepínače ⇒ karta skrytá a uložená', (tester) async {
    await otevri(tester);
    await tester.tap(find.byKey(const ValueKey<String>('t2a_edit_switch_tir')));
    await tester.pumpAndSettle();
    expect(store.layout.value.isHidden('tir'), isTrue);
    expect(DashboardLayout.decode(backend.layout).isHidden('tir'), isTrue);
    expect(find.text('Skryto'), findsOneWidget);
  });

  testWidgets('3) přetažení (onReorder) změní pořadí a uloží ho',
      (tester) async {
    await otevri(tester);
    final list = tester.widget<ReorderableListView>(
      find.byType(ReorderableListView),
    );
    // Garmin (index 4) pod glykémii = na začátek (přání testera).
    list.onReorderItem!(4, 0);
    await tester.pumpAndSettle();
    expect(store.layout.value.order.first, 'garmin');
    expect(DashboardLayout.decode(backend.layout).order.first, 'garmin');
  });

  testWidgets('4) Garmin slot: metrika z jiného slotu se prohodí, ne zdvojí',
      (tester) async {
    await otevri(tester);
    // Slot 1 (TF) ⇒ „Kroky", které jsou ve slotu 4.
    await tester.tap(
      find.byKey(const ValueKey<String>('t2a_garmin_dropdown_0')),
    );
    await tester.pumpAndSettle();
    await tester.tap(find.text('Kroky').last);
    await tester.pumpAndSettle();
    expect(store.garminSlots.value, <String>[
      'steps',
      'body_battery',
      'stress',
      'heart_rate',
    ]);
  });

  testWidgets('5) patička: 0 skrytých ⇒ nic, 2 ⇒ „Skryté karty: 2"',
      (tester) async {
    var klik = 0;
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: Column(
            children: [
              DashboardHiddenFooter(count: 0, onEdit: () => klik++),
              DashboardHiddenFooter(count: 2, onEdit: () => klik++),
            ],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.textContaining('Skryté karty'), findsOneWidget);
    expect(find.textContaining('2'), findsOneWidget);
    await tester.tap(find.textContaining('Skryté karty'));
    expect(klik, 1);
  });

  testWidgets('6) O2b A: skrytá karta náplně se ukáže JEN s varováním',
      (tester) async {
    expect(cartridgeNeedsAttention(_pero(15)), isTrue);
    expect(cartridgeNeedsAttention(_pero(200)), isFalse);

    // a) Skrytá, náplň OK ⇒ nic.
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: CartridgeStatusCard(
            onlyWhenWarning: true,
            loadPens: () async => <PenConfig>[_pero(200)],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Rychlé'), findsNothing);
    expect(find.byType(DashboardHiddenWarningNote), findsNothing);

    // b) Skrytá, náplň dochází ⇒ karta + poznámka „skrytá karta".
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: CartridgeStatusCard(
            key: const ValueKey<String>('b'),
            onlyWhenWarning: true,
            loadPens: () async => <PenConfig>[_pero(15)],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Rychlé'), findsOneWidget);
    expect(
      find.text('Skrytá karta — ukazuje se kvůli varování'),
      findsOneWidget,
    );

    // c) Viditelná (výchozí) ⇒ jako dřív, bez poznámky.
    await tester.pumpWidget(
      _app(
        Scaffold(
          body: CartridgeStatusCard(
            key: const ValueKey<String>('c'),
            loadPens: () async => <PenConfig>[_pero(200)],
          ),
        ),
      ),
    );
    await tester.pumpAndSettle();
    expect(find.text('Rychlé'), findsOneWidget);
    expect(find.byType(DashboardHiddenWarningNote), findsNothing);
  });

  testWidgets('7) „Obnovit výchozí" vrátí pořadí, viditelnost i sloty',
      (tester) async {
    await store.saveLayout(
      DashboardLayout.defaults.move(4, 0).setHidden('iob', hide: true),
    );
    await store.saveGarminSlots(<String>['spo2', 'floors', 'stress', 'steps']);
    await otevri(tester);
    await tester.tap(find.byKey(const ValueKey<String>('t2a_edit_reset')));
    await tester.pumpAndSettle();
    expect(store.layout.value, DashboardLayout.defaults);
    expect(store.garminSlots.value, <String>[
      'heart_rate',
      'body_battery',
      'stress',
      'steps',
    ]);
  });
}
