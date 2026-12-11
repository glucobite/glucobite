// T1-24 (29. 9. 2026): popisek „Cíl … · Vyhlazeno / Surová data" pod grafem
// glykémie s vysvětlením po ťuknutí.
//
// 🗣️ Tester se ptal, co znamená „vyhlazeno" vedle cílového rozmezí.
//
// CO VYHLAZENÍ OPRAVDU DĚLÁ (ověřeno v kódu, `dashboard_page.dart`,
// `_CgmZoneChart._movingAverage3` / `_smoothPass`): jen při kreslení křivky
// se body 4× proženou váženým klouzavým průměrem sousedních měření
// ([1,2,3,2,1]/9, u krajů [1,2,1]/4); nejnovější a nejstarší bod se nehýbou,
// čas (osa X) se nemění. Hodnoty v databázi, aktuální hodnota na kartě,
// statistiky i alarmy (`BackgroundCgmService`) pracují s naměřenými
// hodnotami — vyhlazení je čistě vizuální. Přepínač: Nastavení → „Vyhlazovat
// CGM křivku" (`settings_page.dart`, `_CgmSmoothingTile`).
//
// ⚠️ Záměrně ⛔ ne `InfoButton` (48 dp): graf je v kartě `Expanded`, takže by
// vyšší řádek legendy graf zmenšil. Klikací je celý popisek (šíře textu +
// ikona) a čtečka obrazovky ho ohlásí jako tlačítko.
//
// ⭐ T2-A (30. 9. 2026, otázka 5 z T1-A): klikací plocha má 48 dp na výšku,
// ⛔ ale ROZVRŽENÍ se nemění — [ExpandedHitArea] jen rozšíří oblast, která
// přijímá dotyk (nahoru přes popisky osy X grafu, které dotyk nepoužívají —
// graf má `LineTouchData(enabled: false)`, a dolů do okraje karty). Výška
// grafu zůstává na pixel stejná.
library;

import 'dart:math' as math;

import 'package:flutter/material.dart';
import 'package:flutter/rendering.dart';

import 'package:mobile/l10n/app_localizations.dart';

class ChartSmoothingLegend extends StatelessWidget {
  const ChartSmoothingLegend({
    super.key,
    required this.text,
    required this.style,
  });

  /// Hotový popisek (`dashboardChartTarget(low, high, mode)`).
  final String text;
  final TextStyle style;

  Future<void> _vysvetlit(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text(l10n.t1aChartSmoothingInfoTitle),
        content: SingleChildScrollView(
          child: Text(l10n.t1aChartSmoothingInfoBody),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(l10n.infoButtonOk),
          ),
        ],
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return Semantics(
      button: true,
      label: l10n.infoButtonSemantics(l10n.t1aChartSmoothingInfoTitle),
      child: InkWell(
        key: const Key('t1a_legenda_vyhlazeni'),
        borderRadius: BorderRadius.circular(6),
        onTap: () => _vysvetlit(context),
        child: Padding(
          padding: const EdgeInsets.symmetric(horizontal: 4),
          child: Row(
            mainAxisSize: MainAxisSize.min,
            children: [
              Text(text, style: style),
              const SizedBox(width: 4),
              Icon(Icons.info_outline, size: 13, color: style.color),
            ],
          ),
        ),
      ),
    );
  }
}

/// T2-A: rozšíří plochu, která PŘIJÍMÁ DOTYK, na [minHeight] — ⛔ bez změny
/// rozvržení (velikost widgetu = velikost dítěte).
///
/// Dotyk v rozšířeném pásu se „posune" dovnitř dítěte (svisle na jeho
/// střed), takže ho dostane prvek, který je pod ním ve vodorovném směru.
/// Když tam žádný klikací prvek není (nebo je obalený `IgnorePointer`),
/// dotyk propadne dál (graf / karta) jako dřív.
///
/// ⚠️ Rodič musí rozšířený pás sám obsahovat (hit-test rodiče jinam
/// nepustí) ⇒ na dashboardu je legenda přímo v `Column` karty a pod ní je
/// místo okraje karty `SizedBox` uvnitř téhož `Column`.
class ExpandedHitArea extends SingleChildRenderObjectWidget {
  const ExpandedHitArea({
    super.key,
    this.minHeight = kMinInteractiveDimension,
    this.extendBelow = 0,
    required Widget super.child,
  });

  /// Cílová výška plochy dotyku (48 dp).
  final double minHeight;

  /// Kolik z přídavku jde DOLŮ (zbytek nahoru).
  final double extendBelow;

  @override
  RenderObject createRenderObject(BuildContext context) =>
      _RenderExpandedHitArea(minHeight: minHeight, extendBelow: extendBelow);

  @override
  void updateRenderObject(BuildContext context, RenderObject renderObject) {
    (renderObject as _RenderExpandedHitArea)
      ..minHeight = minHeight
      ..extendBelow = extendBelow;
  }
}

class _RenderExpandedHitArea extends RenderProxyBox {
  _RenderExpandedHitArea({
    required double minHeight,
    required double extendBelow,
  })  : _minHeight = minHeight,
        _extendBelow = extendBelow;

  double _minHeight;
  set minHeight(double v) => _minHeight = v;

  double _extendBelow;
  set extendBelow(double v) => _extendBelow = v;

  /// Rozšířená oblast v lokálních souřadnicích.
  Rect get hitRect {
    final extra = math.max(0.0, _minHeight - size.height);
    final below = math.min(_extendBelow, extra);
    final above = extra - below;
    return Rect.fromLTRB(0, -above, size.width, size.height + below);
  }

  @override
  bool hitTest(BoxHitTestResult result, {required Offset position}) {
    if (size.contains(position)) {
      return super.hitTest(result, position: position);
    }
    if (!hitRect.contains(position) || size.isEmpty) return false;
    // Svisle na střed dítěte, vodorovně beze změny.
    final inside = Offset(position.dx, size.height / 2);
    return super.hitTest(result, position: inside);
  }
}
