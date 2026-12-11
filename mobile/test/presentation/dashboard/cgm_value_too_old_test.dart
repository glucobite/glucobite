// ════════════════════════════════════════════════════════════════════════
// 🔴 HODNOTA STARŠÍ NEŽ HODINU SE ⛔ NEKRESLÍ JAKO ČÍSLO
//
// CO SE STALO (10. 9. 2026):
//   Vypadl cloud Dexcom Share. Appka podle preference zdroje spadla na druhý
//   senzor (Libre) — jenže ten neměřil ~14 dní. Na Přehledu svítilo velké
//   zelené `4.7 →`, vedle drobně „Libre API · před 19987 min" a věta
//   „Dexcom nyní neměří — zobrazená hodnota je z druhého senzoru."
//
//   ⭐ Appka NELHALA. ⚠️ Ale velké číslo se šipkou JE znak čerstvosti — kdo se
//   na telefon jen mrkne, přečte „mám 4,7".
//
// ⭐ PRAVIDLO: u appky pro DM1 ⛔ nestačí, aby obrazovka neříkala nepravdu —
//   ⛔ nesmí se dát přehlédnout. Poctivá věta drobným písmem vedle velkého
//   zeleného čísla ⛔ NENÍ třetí stav.
//
// ⚠️ PROČ SE TU PUMPUJE CELÁ KARTA A NE MODEL:
//   Model může být správně a obrazovka přesto ukázat číslo (jiná větev, jiný
//   widget, zapomenutá dlaždice). ⭐ Tvrdí se tedy na VYKRESLENÉ obrazovce:
//   „řetězec 4.7 tam NENÍ".
//
//     cd mobile && flutter test test/presentation/dashboard/cgm_value_too_old_test.dart
// ════════════════════════════════════════════════════════════════════════
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/constants/glucose_display_freshness.dart';
import 'package:mobile/core/services/mock_cgm_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_page.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_state.dart';

/// Karta zabalená do minimálního MaterialApp s l10n (projekt VYKÁ, čeština).
Widget _host(DashboardState state) => MaterialApp(
      locale: const Locale('cs'),
      localizationsDelegates: AppLocalizations.localizationsDelegates,
      supportedLocales: AppLocalizations.supportedLocales,
      home: Scaffold(body: CgmCombinedCard(state: state)),
    );

DashboardState _stateWithAge({
  required double value,
  required Duration age,
  String source = 'libre_api',
  bool fellBack = false,
  String? fellBackFrom,
  DateTime? timestamp,
}) {
  final ts = timestamp ?? DateTime.now().subtract(age);
  return DashboardState(
    status: DashboardStatus.loaded,
    currentGlucose: GlucoseReading(timestamp: ts, value: value),
    // ⭐ Trend je schválně NEnulový — kdyby se číslo skrylo, ale šipka zůstala,
    // obrazovka pořád tvrdí „právě teď stoupá". To je stejná lež.
    trend: GlucoseTrend.rising,
    cgmSource: source,
    hasAnyData: true,
    isDataStale: age > const Duration(minutes: 15),
    cgmPreferenceFellBack: fellBack,
    cgmPreferenceFellBackFrom: fellBackFrom,
  );
}

void main() {
  group('⭐ práh 60 minut — hranice se testuje z OBOU stran', () {
    testWidgets('59 min stará hodnota SE KRESLÍ', (tester) async {
      await tester.pumpWidget(
        _host(_stateWithAge(value: 4.7, age: const Duration(minutes: 59))),
      );
      await tester.pump();

      expect(
        find.text('4,7'),
        findsOneWidget,
        reason: '59 min je POD prahem — číslo musí zůstat. Kdyby zmizelo, '
            'schovali bychom uživateli i použitelné hodnoty.',
      );
    });

    testWidgets('61 min stará hodnota ⛔ NENÍ na obrazovce (ani šipka trendu)',
        (tester) async {
      await tester.pumpWidget(
        _host(_stateWithAge(value: 4.7, age: const Duration(minutes: 61))),
      );
      await tester.pump();

      expect(
        find.text('4,7'),
        findsNothing,
        reason: '⛔ TOHLE je celé zadání: nad hodinu se číslo nekreslí.',
      );
      // ⛔ Šipka trendu je druhá polovina té lži — sama o sobě říká
      // „hodnota se právě teď hýbe".
      for (final arrow in <String>['→', '↗', '↑', '↘', '↓']) {
        expect(
          find.text(arrow),
          findsNothing,
          reason: 'nad prahem nesmí být ani šipka trendu ($arrow)',
        );
      }
      // ⭐ A na jejím místě musí být FAKT, ne prázdno.
      expect(find.text('Nemáme aktuální glykémii'), findsOneWidget);
      expect(
        find.text('Zkontrolujte senzor a přihlášení ke službě CGM.'),
        findsOneWidget,
      );
    });

    // ⚠️ Přesnou vteřinu hranice ⛔ NEJDE tvrdit na vykreslené obrazovce:
    // widget si bere `DateTime.now()` o pár mikrosekund později než test,
    // takže „přesně 60:00" spadne na 60:00,0003 a test by blikal. Hranici
    // proto tvrdíme na čisté funkci s DOSAZENÝM časem — a na obrazovce
    // testujeme 59 a 61 minut (výš), kde žádná nejednoznačnost není.
    test('hranice na vteřinu: 60:00 kreslit, 60:01 už ⛔ ne', () {
      final now = DateTime(2026, 9, 10, 12);
      expect(
        GlucoseDisplayGate.isDisplayable(
          now.subtract(const Duration(minutes: 60)),
          now: now,
        ),
        isTrue,
        reason: 'práh je „STARŠÍ než hodinu" — rovných 60 min ještě projde',
      );
      expect(
        GlucoseDisplayGate.isDisplayable(
          now.subtract(const Duration(minutes: 60, seconds: 1)),
          now: now,
        ),
        isFalse,
      );
    });

    testWidgets('59 min 30 s SE KRESLÍ (těsně pod prahem)', (tester) async {
      await tester.pumpWidget(
        _host(
          _stateWithAge(
            value: 8.3,
            age: const Duration(minutes: 59, seconds: 30),
          ),
        ),
      );
      await tester.pump();
      expect(find.text('8,3'), findsOneWidget);
    });
  });

  group('⚠️ FAIL-SAFE: neznámé stáří se chová jako STARÉ', () {
    test('razítko chybí (null) ⇒ ⛔ nekreslit', () {
      expect(
        GlucoseDisplayGate.isDisplayable(null),
        isFalse,
        reason: '⛔ chybějící údaj nesmí vypadat jako „v pořádku" — to je '
            'pravidlo tří stavů',
      );
      expect(
        GlucoseDisplayGate.age(null),
        isNull,
        reason: 'neznámé stáří je null, ⛔ NIKDY nula',
      );
    });

    test('razítko divoce z budoucnosti (rozbité hodiny) ⇒ ⛔ nekreslit', () {
      final now = DateTime(2026, 9, 10, 12);
      expect(
        GlucoseDisplayGate.isDisplayable(
          now.add(const Duration(hours: 3)),
          now: now,
        ),
        isFalse,
      );
      // ⭐ Ale drobné rozjetí hodin telefon vs. server je běžný provoz
      // a čerstvou hodnotu kvůli němu ⛔ neschováváme.
      expect(
        GlucoseDisplayGate.isDisplayable(
          now.add(const Duration(minutes: 2)),
          now: now,
        ),
        isTrue,
      );
    });

    testWidgets('razítko z epochy (sentinel „nevíme") ⇒ ⛔ žádné číslo',
        (tester) async {
      await tester.pumpWidget(
        _host(
          _stateWithAge(
            value: 5.5,
            age: Duration.zero,
            timestamp: DateTime.fromMillisecondsSinceEpoch(0),
          ),
        ),
      );
      await tester.pump();
      expect(find.text('5,5'), findsNothing);
      expect(find.text('Nemáme aktuální glykémii'), findsOneWidget);
    });
  });

  testWidgets(
      '🔴 REÁLNÝ PŘÍPAD 10. 9. 2026: Libre API, 19987 min, fallback z Dexcomu '
      '⇒ řetězec „4.7" NENÍ nikde na obrazovce', (tester) async {
    await tester.pumpWidget(
      _host(
        _stateWithAge(
          value: 4.7,
          age: const Duration(minutes: 19987), // ~13,9 dne
          source: 'libre_api',
          fellBack: true,
          fellBackFrom: 'Dexcom',
        ),
      ),
    );
    await tester.pump();

    // ⛔ To, co majitel viděl na telefonu.
    expect(find.text('4,7'), findsNothing);
    // ⭐ A to, co má vidět místo toho: KDY, ODKUD a CO S TÍM.
    expect(find.text('Nemáme aktuální glykémii'), findsOneWidget);
    expect(find.text('Poslední hodnota: před 13 dny · Libre API'),
        findsOneWidget,);
    expect(
      find.text('Číslo neukazujeme — za tu dobu se glykémie mohla úplně '
          'změnit.'),
      findsOneWidget,
    );
    // 🪤🪤 TADY PŮVODNĚ STÁLO: „Prázdný displej ⛔ nesmí vypadat jako »appka
    // nic nehlídá«" + kontrola věty „Upozornění … běží dál."
    //
    // 🔴 **Ta úvaha byla obrácená a majitel ji 10. 9. 2026 zachytil:**
    //     „když nevím CGM, nemůžu alarmovat prahy … nedostanou trigger,
    //      takže nemůžou vystřelit … je zavádějící to tam psát, aby si
    //      nikdo nemyslel, že ho apka pořád hlídá, když nehlídá."
    //
    // ⇒ Appka v tu chvíli **opravdu nehlídá** — smyčka se sice točí (a na
    // zobrazovací bránu ⛔ nesahá), ⛔ ale nemá ŽÁDNÉ hodnoty, které by
    // vyhodnotila. ⭐ Prázdný displej tedy **MÁ** vypadat jako „nehlídám",
    // protože to je pravda.
    //
    // ⭐⭐ Pravidlo: u appky pro DM1 je **falešný pocit, že tě něco hlídá,
    // horší než přiznané „nehlídám"**. Uklidňující věta ⛔ nesmí být
    // odvozená od toho, že se něco *spouští* — jen od toho, že to *může
    // doopravdy zafungovat*.
    //
    // ⭐ Celou třídu téhle chyby (ve všech třech jazycích) hlídá
    // `cgm_too_old_neslibuje_hlidani_test.dart`.
    expect(
      find.text(
        'Bez hodnot ze senzoru na nízkou ani vysokou glykémii upozornit '
        'neumíme. Spolehněte se na aplikaci senzoru a její alarmy.',
      ),
      findsOneWidget,
    );
    // ⭐ Původní poctivá věta o fallbacku ZŮSTÁVÁ — jen už není jediná obrana.
    expect(
      find.text('Dexcom nyní neměří — zobrazená hodnota je z druhého senzoru.'),
      findsOneWidget,
    );
  });
}
