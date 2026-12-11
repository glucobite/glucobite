// Wizard v2 — krok Profil: ICR (nález analýzy 2026-08-06, doplněno 2026-09-01).
//
// Co tohle napravuje: wizard se ptal jen na ISF. Bez ICR (poměr inzulín :
// sacharidy) nemá bolusová kalkulačka z čeho spočítat dávku na jídlo — a první
// externí tester nemá historii, ze které by se to dalo odhadnout.
//
// ⭐ 2026-09-01: ICR sice ve wizardu bylo, ale s předvybraným přepínačem
// „počítat automaticky z dat" → tiše se posílalo `icr: null`. Tester prošel
// wizardem, nic nevynechal, nikde nedostal varování — a pak mu kalkulačka
// u prvního jídla nespočítala nic. Volba teď NENÍ předvybraná.
//
// Co se hlídá:
//   1. ICR se předvyplní ze SERVEROVÉHO profilu (`icr`) — hodnota od lékaře
//      nesmí zmizet.
//   2. Ruční ICR se uloží zpátky do TÉHOŽ profilu pod klíč `icr` (žádné nové
//      pole na backendu).
//   3. POJISTKA: když se profil NEPODAŘÍ načíst (offline), krok NESMÍ poslat
//      `isf_manual: null` / `icr: null` — to by na serveru smazalo hodnoty,
//      které uživateli nastavil diabetolog.
//   4. ⭐ „NEVÍME": dokud si uživatel nevybere, klíč `icr` se NEPOSÍLÁ vůbec
//      a na obrazovce je vidět, co to pro kalkulačku znamená.
//   5. ⭐ „VÍME PROBLÉM": vědomé „teď ji nemám" pošle `icr: null` a řekne
//      nahlas, že kalkulačka dávku na jídlo nespočítá.
//
//     cd mobile && flutter test test/presentation/wizard/wizard_v2_profile_icr_test.dart
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:get_it/get_it.dart';
import 'package:mocktail/mocktail.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/steps/profile_step.dart';

class _MockProfileRepository extends Mock implements ProfileRepository {}

void main() {
  TestWidgetsFlutterBinding.ensureInitialized();

  final getIt = GetIt.instance;
  late _MockProfileRepository profile;

  setUpAll(() => registerFallbackValue(<String, dynamic>{}));

  setUp(() {
    SharedPreferences.setMockInitialValues(<String, Object>{});
    profile = _MockProfileRepository();
    when(() => profile.updateProfile(any()))
        .thenAnswer((_) async => <String, dynamic>{});
    if (getIt.isRegistered<ProfileRepository>()) {
      getIt.unregister<ProfileRepository>();
    }
    getIt.registerSingleton<ProfileRepository>(profile);
  });

  tearDown(() => getIt.unregister<ProfileRepository>());

  Widget host() => MaterialApp(
        locale: const Locale('cs'),
        localizationsDelegates: AppLocalizations.localizationsDelegates,
        supportedLocales: AppLocalizations.supportedLocales,
        home: Scaffold(
          body: SingleChildScrollView(
            child: Builder(
              builder: (context) => const ProfileStep().build(context),
            ),
          ),
        ),
      );

  /// Klepnutí na volbu (krok je delší než testovací plátno).
  Future<void> tapChoice(WidgetTester tester, String key) async {
    final finder = find.byKey(Key(key));
    await tester.ensureVisible(finder);
    await tester.pumpAndSettle();
    await tester.tap(finder);
    await tester.pumpAndSettle();
  }

  List<Map<String, dynamic>> sentPayloads() =>
      verify(() => profile.updateProfile(captureAny()))
          .captured
          .cast<Map<String, dynamic>>();

  testWidgets('ICR ze serveru se předvyplní a zůstane jako ruční hodnota',
      (tester) async {
    when(() => profile.getProfile()).thenAnswer(
      (_) async => <String, dynamic>{'icr': 11.0, 'isf_manual': 2.0},
    );

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // 🔢 RUN5-NAL N10 (31. 10. 2026): předvyplnění s čárkou (cs); pole čte
    // čárku i tečku ⇒ hodnota 11 beze změny.
    expect(find.text('11,0'), findsOneWidget);
    expect(find.text('ICR ručně (g sacharidů na 1 j.)'), findsOneWidget);
    // Když hodnotu známe, nemá se na co ptát ani čím strašit.
    expect(find.byKey(const Key('wizard_profile_icr_choose')), findsNothing);
    expect(find.byKey(const Key('wizard_profile_icr_no_value')), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('ruční ICR se uloží do profilu pod klíč icr', (tester) async {
    when(() => profile.getProfile()).thenAnswer((_) async => null);

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    await tapChoice(tester, 'wizard_profile_icr_have');
    await tester.enterText(find.byKey(const Key('wizard_profile_icr')), '10');
    // Ukládá se s prodlevou po psaní (aby se neposílal request na písmeno).
    await tester.pump(const Duration(milliseconds: 1500));
    await tester.pumpAndSettle();

    final sent = sentPayloads();
    expect(sent, isNotEmpty);
    expect(sent.last['icr'], 10.0);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('když se profil nenačte, ICR ani ISF se NEmažou', (tester) async {
    // Offline / 5xx → nevíme, co na serveru je.
    when(() => profile.getProfile()).thenThrow(Exception('offline'));

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // Uživatel vyplní jen váhu.
    await tester.enterText(find.byType(TextField).at(2), '80');
    await tester.pump(const Duration(milliseconds: 1500));
    await tester.pumpAndSettle();

    final sent = sentPayloads();
    expect(sent, isNotEmpty);
    for (final payload in sent) {
      expect(payload['weight_kg'], 80.0);
      // ⚠️ Tohle je ta pojistka: `null` by serverovou hodnotu SMAZALO.
      expect(payload.containsKey('icr'), isFalse);
      expect(payload.containsKey('isf_manual'), isFalse);
    }

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⭐ výchozí stav je NEROZHODNUTO — nic se nepředvybírá',
      (tester) async {
    when(() => profile.getProfile()).thenAnswer((_) async => null);

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    // Ani jedna volba není zaškrtnutá → místo pole je vidět pobídka
    // s NÁSLEDKEM (a ne tichý souhlas s „automaticky").
    expect(find.byKey(const Key('wizard_profile_icr_choose')), findsOneWidget);
    expect(find.byKey(const Key('wizard_profile_icr')), findsNothing);
    expect(
      find.textContaining('dávku na jídlo nespočítá'),
      findsWidgets,
    );

    // A hlavně: dokud se nerozhodl, klíč `icr` se na server NEPOSÍLÁ.
    await tester.enterText(find.byType(TextField).at(2), '80');
    await tester.pump(const Duration(milliseconds: 1500));
    await tester.pumpAndSettle();

    final sent = sentPayloads();
    expect(sent, isNotEmpty);
    for (final payload in sent) {
      expect(payload.containsKey('icr'), isFalse);
      expect(payload.containsKey('isf_manual'), isFalse);
    }

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('⭐ vědomé „teď ji nemám" pošle null a řekne, co to znamená',
      (tester) async {
    when(() => profile.getProfile()).thenAnswer((_) async => null);

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    await tapChoice(tester, 'wizard_profile_icr_not_now');
    await tester.pump(const Duration(milliseconds: 1500));
    await tester.pumpAndSettle();

    // Následek je NAPSANÝ na obrazovce, ne schovaný v nápovědě.
    expect(
      find.byKey(const Key('wizard_profile_icr_no_value')),
      findsOneWidget,
    );
    expect(find.byKey(const Key('wizard_profile_icr_choose')), findsNothing);

    final sent = sentPayloads();
    expect(sent, isNotEmpty);
    // Vědomé rozhodnutí = legitimní vyčištění ruční hodnoty.
    expect(sent.last.containsKey('icr'), isTrue);
    expect(sent.last['icr'], isNull);
    // ISF se nedotklo → jeho klíč tam pořád není.
    expect(sent.last.containsKey('isf_manual'), isFalse);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  testWidgets('volba se pamatuje — návrat na krok se neptá znovu',
      (tester) async {
    when(() => profile.getProfile()).thenAnswer((_) async => null);

    await tester.pumpWidget(host());
    await tester.pumpAndSettle();
    await tapChoice(tester, 'wizard_profile_icr_not_now');
    await tester.pumpWidget(const SizedBox.shrink());
    await tester.pumpAndSettle();

    // Znovu otevřený krok (uživatel se vrátil zpátky).
    await tester.pumpWidget(host());
    await tester.pumpAndSettle();

    expect(
      find.byKey(const Key('wizard_profile_icr_no_value')),
      findsOneWidget,
    );
    expect(find.byKey(const Key('wizard_profile_icr_choose')), findsNothing);

    await tester.pumpWidget(const SizedBox.shrink());
  });

  test('krok je nepovinný — profil není podmínka funkčnosti', () {
    expect(const ProfileStep().optional, isTrue);
  });
}
