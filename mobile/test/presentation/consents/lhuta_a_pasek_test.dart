/// ⏱️🟠 Lhůta v dialogu + pásek „aplikace neběží celá".
///
/// 🔴 Vzniklo 19. 9. 2026. Dvě věty majitele, dvě poloviny téhož:
///   • *„aby se to nestalo jakoby náhodou někomu :-("* → řekni lhůtu PŘEDEM
///   • *„aby se člověk dozvěděl, že jeho apka není úplně funkční kompletně"*
///     → řekni to i POTOM
library;

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/presentation/pages/consents/appka_nebezi_cela.dart';
import 'package:mobile/presentation/pages/consents/reconsent_page.dart';

const _text = ConsentTextEntry(
  purpose: 'model_training',
  title: 'Trénink modelu',
  body: 'Tady je znění souhlasu ze serveru.',
);

ReconsentPrompt _prompt({LhutaObnoveni lhuta = const LhutaObnoveni()}) =>
    ReconsentPrompt(
      version: 4,
      locale: 'cs',
      items: const [
        ReconsentItem(
          purpose: 'model_training',
          text: _text,
          grantedVersion: 3,
        ),
      ],
      lhuta: lhuta,
    );

const _zapnuta = LhutaObnoveni(
  zapnuto: true,
  lhutaDnu: 10,
  zastavitelne: ['model_training', 'crash_reports'],
  nikdyNezastavime: ['care_analytics', 'third_party_integrations'],
  zbyvaDnu: {'model_training': 6, 'crash_reports': 2},
);

Future<void> _vykresli(WidgetTester t, Widget w) async {
  await t.pumpWidget(MaterialApp(home: w));
  await t.pump();
}

void main() {
  group('⏱️ Karta s lhůtou v dialogu', () {
    testWidgets('🔴 vypnutá varianta C ⇒ karta ⛔ NENÍ', (t) async {
      // ⭐⭐ *Nesmíme hrozit něčím, co neuděláme.*
      await _vykresli(t, ReconsentPage(prompt: _prompt()));
      expect(find.byKey(const Key('reconsent_lhuta_karta')), findsNothing);
      expect(find.textContaining('pozastavíme', findRichText: true),
          findsNothing,);
    });

    testWidgets('⭐ zapnutá varianta ⇒ karta JE a říká kolik zbývá',
        (t) async {
      await _vykresli(t, ReconsentPage(prompt: _prompt(lhuta: _zapnuta)));
      expect(find.byKey(const Key('reconsent_lhuta_karta')), findsOneWidget);
      // ⭐ Nejkratší lhůta, ⛔ ne průměr ani první v pořadí.
      expect(find.textContaining('Zbývají 2 dny'), findsOneWidget);
    });

    testWidgets('🔴 karta JMENUJE, co se pozastaví', (t) async {
      await _vykresli(t, ReconsentPage(prompt: _prompt(lhuta: _zapnuta)));
      // ⛔ Ne „některé funkce" — člověk musí vědět CO.
      expect(find.textContaining('Trénink modelu'), findsWidgets);
      expect(find.textContaining('Hlášení chyb a pádů'), findsOneWidget);
    });

    testWidgets('🔴🔴 karta říká, že ALARMY BĚŽÍ DÁL', (t) async {
      // ⚠️ Nejdůležitější věta. Bez ní si člověk myslí, že přijde i o ně,
      // a začne appce nedůvěřovat v tom jediném, na čem záleží.
      await _vykresli(t, ReconsentPage(prompt: _prompt(lhuta: _zapnuta)));
      expect(find.textContaining('NIKDY nezastavují'), findsOneWidget);
    });

    testWidgets('⭐ karta říká, že to jde vrátit', (t) async {
      await _vykresli(t, ReconsentPage(prompt: _prompt(lhuta: _zapnuta)));
      expect(find.textContaining('zpracování se zase obnoví'), findsOneWidget);
    });

    testWidgets('⛔ lhůta se bere ze SERVERU, ⛔ ne natvrdo', (t) async {
      const jinaLhuta = LhutaObnoveni(
        zapnuto: true,
        lhutaDnu: 30,
        zastavitelne: ['model_training'],
        zbyvaDnu: {'model_training': 21},
      );
      await _vykresli(t, ReconsentPage(prompt: _prompt(lhuta: jinaLhuta)));
      expect(find.textContaining('máte 30 dní'), findsOneWidget);
      expect(find.textContaining('máte 10 dní'), findsNothing);
    });
  });

  group('🟠 Trvalý pásek „aplikace neběží celá"', () {
    testWidgets('⛔ nic zastaveného ⇒ pásek se ⛔ VŮBEC nevykreslí',
        (t) async {
      // ⭐ Koho se to netýká, ⛔ nesmí poznat, že tahle funkce existuje.
      await _vykresli(t, const PasekAppkaNebeziCela(zastavene: []));
      expect(find.byKey(const Key('pasek_appka_necela')), findsNothing);
    });

    testWidgets('⭐ pásek řekne KOLIK a že alarmy běží', (t) async {
      await _vykresli(
        t,
        const PasekAppkaNebeziCela(zastavene: [
          ConsentStoppedPurpose(purpose: 'model_training', duvod: 'lhůta'),
          ConsentStoppedPurpose(purpose: 'crash_reports', duvod: 'lhůta'),
        ],),
      );
      expect(find.byKey(const Key('pasek_appka_necela')), findsOneWidget);
      expect(find.text('Aplikace neběží celá'), findsOneWidget);
      expect(find.textContaining('2 věci'), findsOneWidget);
      expect(find.textContaining('Alarmy běží dál'), findsOneWidget);
    });

    testWidgets('⭐ jednotné číslo u jedné položky', (t) async {
      await _vykresli(
        t,
        const PasekAppkaNebeziCela(zastavene: [
          ConsentStoppedPurpose(purpose: 'model_training', duvod: 'lhůta'),
        ],),
      );
      expect(find.textContaining('1 věc,'), findsOneWidget);
    });

    testWidgets('⭐ pásek je klepnutelný (vede do Souhlasů)', (t) async {
      await _vykresli(
        t,
        const PasekAppkaNebeziCela(zastavene: [
          ConsentStoppedPurpose(purpose: 'model_training', duvod: 'lhůta'),
        ],),
      );
      expect(find.byType(InkWell), findsOneWidget,
          reason: '🔴 Pásek bez prokliku by byl jen cedule. Majitel chtěl '
              '„rovnou tam dát i proklik".',);
    });
  });
}
