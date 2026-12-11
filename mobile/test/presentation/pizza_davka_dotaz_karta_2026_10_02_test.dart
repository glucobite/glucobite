import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/remote/pizza_label_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/pizza_davka_dotaz_karta.dart';

/// ⭐ B8.2 (medicínský audit 2026-10, M-041; NOC-OTAZKY B26) — karta
/// „Byla to pizza dávka?" (2. 10. 2026).
///
/// „Dnes spadne → po opravě projde": karta ani klient před B8 neexistovaly.
/// ⛔ Nic tu nepočítá dávku — odpověď jen označí dávku na serveru.
void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  late _FakeClient client;

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    SharedPreferences.resetStatic();
    client = _FakeClient();
    PizzaDavkaDotazKarta.clientOverride = client;
  });

  tearDown(() {
    PizzaDavkaDotazKarta.clientOverride = null;
  });

  Widget app(Widget child) => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(body: SingleChildScrollView(child: child)),
      );

  final dotaz = PizzaDotaz(
    doseId: 501,
    amount: 10.0,
    timestamp: DateTime(2026, 10, 2, 19, 30),
    mealEventId: 77,
    mealName: 'Pizza',
    mealTimestamp: DateTime(2026, 10, 2, 18, 0),
  );

  testWidgets('dotaz ze serveru ⇒ karta s textem a třemi volbami',
      (tester) async {
    client.polozky = <PizzaDotaz>[dotaz];
    await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
    await tester.pumpAndSettle();

    expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsOneWidget);
    const text = 'Dávka 10,0 U v 19:30 — byla to pizza dávka k jídlu Pizza '
        '(18:00)?';
    expect(find.text(text), findsOneWidget);
    expect(find.text('Ano, pizza dávka'), findsOneWidget);
    expect(find.text('Ne, korekce'), findsOneWidget);
    expect(find.text('Teď ne'), findsOneWidget);
  });

  testWidgets('„Ne, korekce" ⇒ uloží „ne" k dávce a karta zmizí',
      (tester) async {
    client.polozky = <PizzaDotaz>[dotaz];
    await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
    await tester.pumpAndSettle();

    client.polozky = const <PizzaDotaz>[]; // server už dávku neptá
    await tester.tap(find.byKey(const Key('pizza_dotaz_ne')));
    await tester.pumpAndSettle();

    expect(client.ulozeno, <(int, String?)>[(501, 'ne')]);
    expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsNothing);
    // Snackbar dobíhá — nechat ho doběhnout (žádný visící časovač).
    await tester.pump(const Duration(seconds: 5));
    await tester.pumpAndSettle();
  });

  testWidgets('„Teď ne" ⇒ nic se neuloží a podruhé se na tutéž dávku neptá',
      (tester) async {
    client.polozky = <PizzaDotaz>[dotaz];
    await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
    await tester.pumpAndSettle();

    await tester.tap(find.byKey(const Key('pizza_dotaz_pozdeji')));
    await tester.pumpAndSettle();
    expect(client.ulozeno, isEmpty);
    expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsNothing);

    // Nová obrazovka (karta znovu načte) ⇒ tutéž dávku už neukáže.
    await tester.pumpWidget(app(const SizedBox()));
    await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsNothing);
  });

  testWidgets('⛔ server neodpoví ⇒ karta se neukáže a nic nespadne',
      (tester) async {
    client.chyba = true;
    await tester.pumpWidget(app(const PizzaDavkaDotazKarta()));
    await tester.pumpAndSettle();
    expect(find.byKey(const Key('pizza_davka_dotaz_karta')), findsNothing);
  });

  testWidgets('detail dávky bez serverového id ⇒ jen vysvětlení', (tester) async {
    await tester.pumpWidget(app(const PizzaLabelVolba(serverDoseId: null)));
    await tester.pumpAndSettle();
    expect(
      find.textContaining('Odpověď půjde nastavit po synchronizaci dávky.'),
      findsOneWidget,
    );
  });

  testWidgets('detail dávky ⇒ odpověď jde změnit', (tester) async {
    client.ulozenyLabel = 'ano';
    await tester.pumpWidget(app(const PizzaLabelVolba(serverDoseId: 501)));
    await tester.pumpAndSettle();
    final ano = tester.widget<ChoiceChip>(find.byKey(const Key('pizza_label_ano')));
    expect(ano.selected, isTrue);

    await tester.tap(find.byKey(const Key('pizza_label_ne')));
    await tester.pumpAndSettle();
    expect(client.ulozeno, <(int, String?)>[(501, 'ne')]);
    final ne = tester.widget<ChoiceChip>(find.byKey(const Key('pizza_label_ne')));
    expect(ne.selected, isTrue);
  });
}

class _FakeClient extends PizzaLabelApiClient {
  _FakeClient() : super(dio: Dio());

  List<PizzaDotaz> polozky = const <PizzaDotaz>[];
  bool chyba = false;
  String? ulozenyLabel;
  final List<(int, String?)> ulozeno = <(int, String?)>[];

  @override
  Future<List<PizzaDotaz>> dotazy({Duration? timeout}) async {
    if (chyba) throw Exception('offline');
    return polozky;
  }

  @override
  Future<String?> label(int serverDoseId) async => ulozenyLabel;

  @override
  Future<void> nastav(int serverDoseId, String? label) async {
    ulozeno.add((serverDoseId, label));
    ulozenyLabel = label;
  }
}
