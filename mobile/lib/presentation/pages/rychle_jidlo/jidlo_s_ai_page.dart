// ════════════════════════════════════════════════════════════════════════
// 🤖 U8-1 / U8-2 / U8-3 (16. 10. 2026): „+ → 🤖 Jídlo s AI".
//
// Tok: popis / fotka (STEJNÝ asistent jako v katalogu — `AsistentPage`,
// SIWC, limit 300 / 24 h, fotky) →
//   🔎 U8-2: nejdřív MŮJ katalog (`podobnaJidla`) ⇒ „Máte v katalogu …
//      — použít?" ⇒ klasická cesta Quick Add (historie dávek),
//   🔎 U8-3: AI dostane JEN názvy jídel z katalogu (R5) a může vrátit
//      shodu ⇒ appka ji OVĚŘÍ (`overitShoduKatalogu`) a nabídne to jídlo,
//   🤖 jinak odhad AI ⇒ POVINNÁ kontrola sacharidů (`KontrolaOdhaduAiPage`)
//      ⇒ karta dávky s řádkem „odhad AI, potvrzeno vámi" (R3).
// ⏰ Čas jídla se zachytí HNED při otevření (odpověď s fotkou trvá až
//    120 s — jídlo > 60 min staré by dávku nedostalo, BUG-025).
// DK11: bez sítě / bez ChatGPT / limit / chyba AI ⇒ věta proč (asistent)
//    + „Zadat sacharidy ručně" (U8-0) nahoře i u každé chyby.
//
// ⛔ Výpočet dávky, `/suggest`, IOB, alarmy ani instrukce asistenta
//    o zdraví se NEMĚNÍ (K-U5-1: AI nedostane nic zdravotního).
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/nutrition/hledani_jidel.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/domain/entities/meal_entity.dart';
import 'package:mobile/domain/repositories/meal_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/asistent_page.dart';
import 'package:mobile/presentation/pages/quick_add/quick_add_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/jidlo_bez_katalogu_page.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/kontrola_odhadu_ai_page.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart';

/// Výchozí katalog (aktivní jídla z Driftu).
Future<List<MealEntity>> _katalogVychozi() =>
    getIt<MealRepository>().watchMeals().first;

/// Výchozí počty záznamů jídel podle lokálního id katalogu (řazení názvů
/// pro AI — nejčastější první). Chyba ⇒ prázdné (řadí se jen oblíbená
/// a novější).
Future<Map<int, int>> _poctyZaznamuVychozi() async {
  try {
    final db = getIt<AppDatabase>();
    final radky = await db
        .customSelect(
          'SELECT meal_id, COUNT(*) AS n FROM meal_events '
          'WHERE is_deleted = 0 AND meal_id > 0 GROUP BY meal_id',
        )
        .get();
    return <int, int>{
      for (final r in radky) r.read<int>('meal_id'): r.read<int>('n'),
    };
  } catch (_) {
    return const <int, int>{};
  }
}

/// Otevře obrazovku (testy podvrhnou navigaci).
typedef OtevritObrazovku = Future<Object?> Function(
  BuildContext context,
  WidgetBuilder builder,
);

Future<Object?> _otevritVychozi(BuildContext context, WidgetBuilder b) =>
    otevritPresCelouObrazovku<Object?>(context, b);

class JidloSAiPage extends StatefulWidget {
  const JidloSAiPage({
    super.key,
    this.asistent,
    this.siwc,
    this.katalog,
    this.poctyZaznamu,
    this.otevrit,
    this.hodiny,
    this.vybratFotku,
    this.prevestFotku,
  });

  /// Testy: náhrady závislostí.
  final AsistentKatalogu? asistent;
  final SiwcSluzba? siwc;
  final Future<List<MealEntity>> Function()? katalog;
  final Future<Map<int, int>> Function()? poctyZaznamu;
  final OtevritObrazovku? otevrit;
  final DateTime Function()? hodiny;
  final VybratFotku? vybratFotku;
  final PrevestFotku? prevestFotku;

  @override
  State<JidloSAiPage> createState() => _JidloSAiPageState();
}

class _JidloSAiPageState extends State<JidloSAiPage> {
  /// ⏰ Čas jídla = otevření toku (zachycený v [initState], ⛔ ne líně).
  late final DateTime _cas;

  @override
  void initState() {
    super.initState();
    _cas = (widget.hodiny ?? DateTime.now)();
  }

  /// 🔎 U8-3: názvy, které AI naposledy dostala (ověření shody).
  List<String> _odeslaneNazvy = const <String>[];

  Future<List<MealEntity>> _katalog() async {
    try {
      return await (widget.katalog ?? _katalogVychozi)();
    } catch (_) {
      return const <MealEntity>[];
    }
  }

  Future<Object?> _otevrit(WidgetBuilder b) =>
      (widget.otevrit ?? _otevritVychozi)(context, b);

  /// 🔎 U8-3 (R5): JEN názvy jídel z katalogu.
  Future<List<String>> _nazvyProAi() async {
    final k = await _katalog();
    final pocty = await (widget.poctyZaznamu ?? _poctyZaznamuVychozi)();
    final nazvy = nazvyProAi(k, pocetZaznamu: pocty);
    _odeslaneNazvy = nazvy;
    return nazvy;
  }

  Future<void> _quickAdd(MealEntity jidlo) => _otevrit(
        (_) => QuickAddPage(predvybraneJidlo: jidlo, casJidla: _cas),
      );

  void _zadatRucne() =>
      unawaited(_otevrit((_) => JidloBezKataloguPage(cas: _cas)));

  /// 🔎 U8-2: před dotazem AI hledat v katalogu. `true` = zeptat se AI.
  Future<bool> _predDotazem(BuildContext ctx, String text) async {
    final podobna = podobnaJidla(text, await _katalog());
    if (podobna.isEmpty || !ctx.mounted) return true;
    final l10n = AppLocalizations.of(ctx)!;
    final volba = await showModalBottomSheet<Object>(
      context: ctx,
      showDragHandle: true,
      builder: (sheet) => SafeArea(
        child: Column(
          key: const Key('u8_katalog_nabidka'),
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 4),
              child: Text(
                l10n.u8CatalogMatchTitle,
                style: Theme.of(sheet).textTheme.titleMedium,
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Text(l10n.u8CatalogMatchBody),
            ),
            for (var i = 0; i < podobna.length; i++)
              ListTile(
                key: Key('u8_katalog_pouzit_$i'),
                leading: const Icon(Icons.restaurant_menu),
                title: Text(l10n.u8CatalogMatchUse(podobna[i].jidlo.name)),
                subtitle: Text(
                  '${desetinnaCarkaVTextuUi(context, '${podobna[i].jidlo.defaultPortionValue}')} '
                  '${podobna[i].jidlo.defaultPortionUnit}',
                ),
                onTap: () => Navigator.of(sheet).pop(podobna[i].jidlo),
              ),
            ListTile(
              key: const Key('u8_katalog_zeptat_ai'),
              leading: const Icon(Icons.smart_toy_outlined),
              title: Text(l10n.u8CatalogMatchAskAi),
              onTap: () => Navigator.of(sheet).pop(true),
            ),
          ],
        ),
      ),
    );
    if (volba is MealEntity) {
      await _quickAdd(volba);
      return false;
    }
    // „Ne, zeptat se AI" ⇒ dotaz; zavření nabídky ⇒ nic (text zůstane).
    return volba == true;
  }

  /// 🍽️ U8-1 / U8-3: odpověď AI ⇒ (ověřená shoda s katalogem?) ⇒ kontrola.
  Future<void> _poOdpovedi(
    BuildContext ctx,
    AsistentOdpoved odpoved,
    ZamerFotky? zamer,
  ) async {
    final shoda = overitShoduKatalogu(
      odpoved.shodaKatalogu,
      _odeslaneNazvy,
      await _katalog(),
    );
    if (shoda != null && ctx.mounted) {
      final l10n = AppLocalizations.of(ctx)!;
      final maNavrh = odpoved.navrh != null;
      final pouzit = await showDialog<bool>(
        context: ctx,
        builder: (d) => AlertDialog(
          key: const Key('u8_ai_shoda'),
          title: Text(l10n.u8AiCatalogMatchTitle),
          content: Text(l10n.u8AiCatalogMatchBody(shoda.name)),
          actions: [
            if (maNavrh)
              TextButton(
                key: const Key('u8_ai_shoda_kontrola'),
                onPressed: () => Navigator.of(d).pop(false),
                child: Text(l10n.u8AiCatalogMatchReview),
              ),
            FilledButton(
              key: const Key('u8_ai_shoda_pouzit'),
              onPressed: () => Navigator.of(d).pop(true),
              child: Text(l10n.u8AiCatalogMatchUse),
            ),
          ],
        ),
      );
      if (pouzit == true) {
        await _quickAdd(shoda);
        return;
      }
      if (pouzit == null) return; // zavřeno — zůstat v konverzaci
    }
    final navrh = odpoved.navrh;
    if (navrh == null || !mounted) return;
    final hotovo = await _otevrit(
      (_) => KontrolaOdhaduAiPage(
        navrh: navrh,
        cas: _cas,
        zamer: zamer,
        zadatRucne: _zadatRucne,
      ),
    );
    // Jídlo zapsané (a dávka nabídnutá) ⇒ zpět z toku.
    if (hotovo == true && mounted) {
      unawaited(Navigator.of(context).maybePop());
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AsistentPage(
      asistent: widget.asistent,
      siwc: widget.siwc,
      vybratFotku: widget.vybratFotku,
      prevestFotku: widget.prevestFotku,
      titulek: l10n.u8AiTitle,
      uvod: l10n.u8AiIntro,
      nazvyKatalogu: _nazvyProAi,
      predDotazem: _predDotazem,
      poOdpovedi: _poOdpovedi,
      zadatRucne: _zadatRucne,
    );
  }
}
