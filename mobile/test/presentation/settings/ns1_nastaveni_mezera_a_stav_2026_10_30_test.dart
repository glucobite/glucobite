// ⚠️ NS-1 znovu (30. 10. 2026, APK 1.40.0+54, K11 neprošlo).
//
// 🗣️ Majitel: „jde zajet dolu tak, ze odhlasit se je skoro v polovine vysky
// obrazovky telefonu" a při rolování zpět nahoru to „skace" a „odrazi".
//
// Co se hlídá:
//   1. Pod poslední položkou po sjetí dolů není obří mezera — ani s gestovou
//      zónou Androidu (`systemGestureInsets`), která leží pod lištou shellu.
//      Poslední položka zůstává nad „+".
//   2. Dlaždice Nastavení se při rolování dolů a zpět nestaví znovu (líný
//      ListView je zahodil ⇒ po návratu se načítaly a měnily výšku ⇒ obsah
//      poskočil).
//
// Dnes spadne (odsazení 96 + gesta, líný ListView) → po opravě projde.
import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';

import 'package:mobile/presentation/pages/settings/nastaveni_seznam.dart';

const _fabKey = ValueKey<String>('test_fab');
const double _vyskaListy = 64; // V3NavBar (main_scaffold.dart)
const double _fab = 62; // _Fab (main_scaffold.dart)
const double _gesta = 48; // gestová navigace Androidu

/// Napodobenina shellu (`main_scaffold.dart`) s gestovou zónou Androidu.
Widget _app(List<Widget> polozky) => MaterialApp(
      builder: (context, child) => MediaQuery(
        data: MediaQuery.of(context).copyWith(
          systemGestureInsets: const EdgeInsets.only(bottom: _gesta),
        ),
        child: child!,
      ),
      home: Scaffold(
        body: Scaffold(
          appBar: AppBar(title: const Text('Nastavení')),
          body: SafeArea(child: NastaveniSeznam(children: polozky)),
        ),
        floatingActionButton: const SizedBox(
          key: _fabKey,
          width: _fab,
          height: _fab,
        ),
        floatingActionButtonLocation: FloatingActionButtonLocation.centerDocked,
        bottomNavigationBar: const SizedBox(height: _vyskaListy),
      ),
    );

/// Dlaždice, která počítá, kolikrát vznikla (jako dlaždice Nastavení, které
/// si po vzniku asynchronně načítají stav).
class _Pocitadlo extends StatefulWidget {
  const _Pocitadlo();

  static int vzniklo = 0;

  @override
  State<_Pocitadlo> createState() => _PocitadloState();
}

class _PocitadloState extends State<_Pocitadlo> {
  @override
  void initState() {
    super.initState();
    _Pocitadlo.vzniklo++;
  }

  @override
  Widget build(BuildContext context) => const ListTile(title: Text('PROFIL'));
}

List<Widget> _polozky() => [
      const _Pocitadlo(),
      for (var i = 0; i < 40; i++) ListTile(title: Text('Položka $i')),
      const ListTile(
        key: ValueKey<String>('posledni'),
        title: Text('Odhlásit se'),
      ),
    ];

void main() {
  testWidgets(
    'ns1_mezera_pod_posledni_polozkou_max_80px_2026_10_30',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(400, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      await tester.pumpWidget(_app(_polozky()));

      await tester.fling(
        find.byKey(const ValueKey('settings-list')),
        const Offset(0, -6000),
        4000,
      );
      await tester.pumpAndSettle();

      final dole = tester.getRect(find.byKey(const ValueKey('posledni'))).bottom;
      final fabTop = tester.getRect(find.byKey(_fabKey)).top;
      expect(
        dole,
        lessThanOrEqualTo(fabTop),
        reason: 'poslední položka nesmí ležet pod „+"',
      );
      expect(
        fabTop - dole,
        lessThanOrEqualTo(80),
        reason: 'pod poslední položkou nesmí zůstat obří mezera',
      );
    },
    variant: TargetPlatformVariant.only(TargetPlatform.android),
  );

  testWidgets(
    'ns1_dlazdice_se_pri_rolovani_nestavi_znovu_2026_10_30',
    (tester) async {
      await tester.binding.setSurfaceSize(const Size(400, 800));
      addTearDown(() => tester.binding.setSurfaceSize(null));
      _Pocitadlo.vzniklo = 0;
      await tester.pumpWidget(_app(_polozky()));
      final seznam = find.byKey(const ValueKey('settings-list'));

      await tester.fling(seznam, const Offset(0, -6000), 4000);
      await tester.pumpAndSettle();
      await tester.fling(seznam, const Offset(0, 6000), 4000);
      await tester.pumpAndSettle();

      expect(find.text('PROFIL').hitTestable(), findsOneWidget);
      expect(
        _Pocitadlo.vzniklo,
        1,
        reason: 'dlaždice se při rolování nesmí stavět znovu',
      );
    },
    variant: TargetPlatformVariant.only(TargetPlatform.android),
  );
}
