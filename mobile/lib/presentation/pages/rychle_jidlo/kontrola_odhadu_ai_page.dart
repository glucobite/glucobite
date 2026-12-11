// ════════════════════════════════════════════════════════════════════════
// 🤖 U8-1 (16. 10. 2026): „🤖 Odhad AI — zkontrolujte" — POVINNÁ obrazovka
// mezi odpovědí AI a kartou dávky.
//
// ⭐⭐ AI číslo NIKDY potichu do dávky: karta dávky se otevře JEN po
//    klepnutí „Sacharidy souhlasí → spočítat dávku" a dostane PŘESNĚ
//    součet, který je tady vidět velkým číslem (`soucetSacharidu`).
// * Položky z AI (formát v1, `overitPolozku`); neplatná položka zůstane
//   jako řádek s důvodem (⛔ nezmizí potichu), do součtu se nepočítá.
// * Porce upravitelné (sacharidy položky se přepočtou poměrem porcí
//   a zaokrouhlí na 0,1 g — totéž číslo na obrazovce i v kartě).
// * „(odhad)" u fotky talíře / u položky s „(odhad)" v názvu.
// * R2: „Uložit do katalogu na příště" PŘEDVYPLNĚNO ANO (dá se odškrtnout).
// * R3: na kartě dávky řádek „🍽️ Sacharidy: odhad AI, potvrzeno vámi".
// * ⏰ Čas jídla = začátek toku „Jídlo s AI" (předává volající).
//
// ⛔ Výpočet dávky, `/suggest`, IOB a alarmy se tu NEMĚNÍ.
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/nutrition/meal_catalog_format.dart'
    show kPorceMax, kPorceMin;
import 'package:mobile/core/nutrition/rychle_jidlo.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/zapis_rychleho_jidla.dart';
import 'package:mobile/core/theme/semantic_colors.dart'; // RUN9c P5
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/meal_catalog_api_client.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/karta_davky_rychleho_jidla.dart';

/// Výchozí zápis pro jídlo z AI (DB + import katalogu `?source=ai` + sync).
ZapisRychlehoJidla zapisJidlaZAiVychozi() => ZapisRychlehoJidla(
      db: getIt<AppDatabase>(),
      userId: getIt<AccountScope>().userId,
      api: MealCatalogApiClient(dio: getIt<ApiClient>().dio),
      spustitSync: () => getIt<SyncService>().sync(),
    );

/// Text důvodu chyby součtu (DK11).
String textChybySacharidu(AppLocalizations l10n, ChybaSacharidu ch) =>
    switch (ch) {
      ChybaSacharidu.chybi => l10n.u8ErrCarbsMissing,
      ChybaSacharidu.mimoRozsah => l10n.u8ErrCarbsRange,
      ChybaSacharidu.neznamePolozky => l10n.u8ErrUnknownItems,
      ChybaSacharidu.zadnaPolozka => l10n.u8ErrNoItems,
    };

class KontrolaOdhaduAiPage extends StatefulWidget {
  const KontrolaOdhaduAiPage({
    super.key,
    required this.navrh,
    required this.cas,
    this.zamer,
    this.zadatRucne,
    this.zapis,
    this.jeOnline,
    this.hodiny,
    this.otevritKartu,
  });

  final AsistentNavrh navrh;

  /// ⏰ Čas jídla = začátek toku (⛔ ne okamžik odpovědi AI).
  final DateTime cas;

  /// Záměr fotky dotazu (talíř ⇒ „(odhad)").
  final ZamerFotky? zamer;

  /// DK11: „Zadat sacharidy ručně" (U8-0).
  final VoidCallback? zadatRucne;

  /// Testy: náhrady závislostí.
  final ZapisRychlehoJidla? zapis;
  final bool Function()? jeOnline;
  final DateTime Function()? hodiny;
  final OtevritKartuDavky? otevritKartu;

  @override
  State<KontrolaOdhaduAiPage> createState() => _KontrolaOdhaduAiPageState();
}

class _KontrolaOdhaduAiPageState extends State<KontrolaOdhaduAiPage> {
  late final List<RadekOdhadu> _radky;

  /// Platné položky (index = pořadí mezi platnými) + jejich pole porce.
  final List<PolozkaOdhadu> _polozky = <PolozkaOdhadu>[];
  final List<TextEditingController> _porce = <TextEditingController>[];
  final List<String?> _chybyPorce = <String?>[];

  late DateTime _cas;
  bool _doKatalogu = true; // ⭐ R2: předvyplněno ANO
  bool _ukladam = false;

  @override
  void initState() {
    super.initState();
    _cas = widget.cas;
    _radky = rozebratNavrhAi(widget.navrh.dokument);
    for (final r in _radky) {
      final p = r.polozka;
      if (p == null) continue;
      _polozky.add(p);
      _porce.add(TextEditingController(text: cisloPorce(p.porce)));
      _chybyPorce.add(null);
    }
  }

  @override
  void dispose() {
    for (final c in _porce) {
      c.dispose();
    }
    super.dispose();
  }

  bool get _jeOdhad =>
      widget.zamer == ZamerFotky.talir || _polozky.any((p) => p.jeOdhad);

  bool get _chybaPorce => _chybyPorce.any((c) => c != null);

  void _zmenitPorci(int i, String text) {
    final cislo = parseLocalizedPositive(text);
    // Mez serveru `portion_value` 0,01–2000 (`kPorceMin` / `kPorceMax`).
    final porce =
        cislo != null && cislo >= kPorceMin && cislo <= kPorceMax ? cislo : null;
    setState(() {
      _chybyPorce[i] = porce == null ? neplatneCisloHlaska : null;
      if (porce != null) _polozky[i] = _polozky[i].copyWith(porce: porce);
    });
  }

  Future<void> _potvrdit() async {
    if (_ukladam || _chybaPorce) return;
    final l10n = AppLocalizations.of(context)!;
    final soucet = soucetSacharidu(_polozky);
    final g = soucet.gramy;
    if (soucet.chyba != null || g == null) return;

    final zahrnute = _polozky.where((p) => p.zahrnuta).toList();
    final jedna = zahrnute.length == 1 ? zahrnute.single : null;
    final nazev = jedna?.nazev ??
        nazevSlozenehoJidla(zahrnute.map((p) => p.nazev));
    final porce = jedna?.porce ?? 1.0;
    final jednotka = jedna?.jednotka ?? 'porce';
    double? soucetZnamych(double? Function(PolozkaOdhadu) f) {
      var s = 0.0;
      for (final p in zahrnute) {
        final v = f(p);
        if (v == null) return null; // ⛔ chybějící ≠ 0
        s += v;
      }
      return zaokrouhlitDesetiny(s);
    }

    final polozkaKatalogu =
        _doKatalogu ? polozkaKataloguZOdhadu(_polozky) : null;

    setState(() => _ukladam = true);
    final VysledekZapisuJidla vysledek;
    try {
      vysledek = await (widget.zapis ?? zapisJidlaZAiVychozi()).zapsatZAi(
        RychleJidlo(
          nazev: nazev,
          sacharidyG: g,
          cas: _cas,
          porce: porce,
          jednotka: jednotka,
          kcal: soucetZnamych((p) => p.kcal),
          bilkoviny: soucetZnamych((p) => p.bilkoviny),
          tuky: soucetZnamych((p) => p.tuky),
          vlaknina: soucetZnamych((p) => p.vlaknina),
          gramyPorce: soucetZnamych((p) => p.gramyPorce),
        ),
        polozkaKatalogu: polozkaKatalogu,
      );
    } catch (e) {
      if (mounted) {
        setState(() => _ukladam = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(content: Text(l10n.nutritionError('$e'))),
        );
      }
      return;
    }
    if (!mounted) return;
    final zprava = _doKatalogu && polozkaKatalogu == null
        ? l10n.u8CatalogInvalid
        : textUlozeniKatalogu(l10n, vysledek);
    if (zprava != null) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(zprava), duration: const Duration(seconds: 3)),
      );
    }
    await nabidnoutDavkuPoRychlemJidle(
      context,
      vstup: VstupKartyRychlehoJidla(
        nazev: nazev,
        porce: porce,
        jednotka: jednotka,
        sacharidyG: g, // ⭐ PŘESNĚ potvrzený součet
        cas: _cas,
        mealEventLocalUuid: vysledek.mealEventLocalUuid,
        sacharidyOdhadAi: true, // R3
      ),
      online: (widget.jeOnline ?? () => getIt<ConnectivityService>().isOnline)(),
      ted: (widget.hodiny ?? DateTime.now)(),
      otevrit: widget.otevritKartu,
    );
    if (!mounted) return;
    unawaited(Navigator.of(context).maybePop(true));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final soucet = soucetSacharidu(_polozky);
    final chyba = soucet.chyba;
    final g = soucet.gramy;
    final lzePotvrdit =
        !_ukladam && !_chybaPorce && chyba == null && g != null;
    return Scaffold(
      appBar: AppBar(title: Text(l10n.u8ReviewTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(l10n.u8ReviewIntro, style: theme.textTheme.bodyMedium),
            if (_jeOdhad) ...[
              const SizedBox(height: 8),
              Container(
                key: const Key('u8_kontrola_odhad'),
                padding: const EdgeInsets.all(10),
                decoration: BoxDecoration(
                  color:
                      SemanticColors.odhadAiUpozorneni.withValues(alpha: 0.25),
                  border: Border.all(
                    color: SemanticColors.odhadAiUpozorneni.shade700,
                  ),
                  borderRadius: BorderRadius.circular(8),
                ),
                child: Text(
                  l10n.u8ReviewEstimateNote,
                  style: TextStyle(
                    fontSize: 13,
                    color: theme.colorScheme.onSurface,
                    fontWeight: FontWeight.w600,
                  ),
                ),
              ),
            ],
            const SizedBox(height: 12),
            if (_polozky.isEmpty)
              Text(
                l10n.u8NoItemsFromAi,
                key: const Key('u8_kontrola_zadna'),
                style: TextStyle(color: theme.colorScheme.error),
              ),
            ..._radkyWidgety(l10n, theme),
            const Divider(height: 24),
            Text(l10n.u8ReviewTotalLabel, style: theme.textTheme.titleSmall),
            Text(
              g == null
                  ? '—'
                  : '${cisloSacharidu(g)} g${_jeOdhad ? ' ${l10n.u8ReviewEstimate}' : ''}',
              key: const Key('u8_soucet'),
              style: theme.textTheme.displaySmall?.copyWith(
                fontWeight: FontWeight.w700,
              ),
            ),
            if (chyba != null)
              Padding(
                padding: const EdgeInsets.only(top: 4),
                child: Text(
                  textChybySacharidu(l10n, chyba),
                  key: const Key('u8_soucet_chyba'),
                  style: TextStyle(color: theme.colorScheme.error),
                ),
              ),
            const SizedBox(height: 12),
            InkWell(
              key: const Key('u8_kontrola_cas'),
              onTap: _ukladam
                  ? null
                  : () async {
                      final novy = await vybratCasJidla(context, _cas);
                      if (novy != null && mounted) {
                        setState(() => _cas = novy);
                      }
                    },
              child: Padding(
                padding: const EdgeInsets.symmetric(vertical: 8),
                child: Row(
                  children: [
                    const Icon(Icons.access_time, size: 18),
                    const SizedBox(width: 8),
                    Text(l10n.u8ReviewMealTime(hhmmRychle(_cas))),
                  ],
                ),
              ),
            ),
            CheckboxListTile(
              key: const Key('u8_kontrola_katalog'),
              contentPadding: EdgeInsets.zero,
              value: _doKatalogu,
              onChanged: _ukladam
                  ? null
                  : (v) => setState(() => _doKatalogu = v ?? false),
              title: Text(l10n.u8SaveToCatalog),
              subtitle: Text(l10n.u8SaveToCatalogNote),
              controlAffinity: ListTileControlAffinity.leading,
            ),
            const SizedBox(height: 12),
            FilledButton.icon(
              key: const Key('u8_souhlasi'),
              onPressed: lzePotvrdit ? () => unawaited(_potvrdit()) : null,
              icon: _ukladam
                  ? const SizedBox.square(
                      dimension: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.check),
              label: Text(l10n.u8CarbsAgree),
            ),
            if (widget.zadatRucne != null) ...[
              const SizedBox(height: 8),
              OutlinedButton.icon(
                key: const Key('u8_kontrola_rucne'),
                onPressed: _ukladam ? null : widget.zadatRucne,
                icon: const Icon(Icons.edit_outlined),
                label: Text(l10n.u8EnterCarbsManually),
              ),
            ],
          ],
        ),
      ),
    );
  }

  List<Widget> _radkyWidgety(AppLocalizations l10n, ThemeData theme) {
    final vysledek = <Widget>[];
    var i = 0;
    for (var r = 0; r < _radky.length; r++) {
      final radek = _radky[r];
      if (radek.polozka == null) {
        vysledek.add(
          ListTile(
            key: Key('u8_polozka_neplatna_$r'),
            contentPadding: EdgeInsets.zero,
            leading: Icon(Icons.error_outline, color: theme.colorScheme.error),
            title: Text(radek.nazevZeVstupu ?? '—'),
            subtitle: Text(l10n.u8ReviewItemInvalid),
          ),
        );
        continue;
      }
      final idx = i++;
      final p = _polozky[idx];
      final s = p.sacharidy;
      vysledek.add(
        Padding(
          key: Key('u8_polozka_$idx'),
          padding: const EdgeInsets.symmetric(vertical: 4),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Checkbox(
                key: Key('u8_polozka_zahrnout_$idx'),
                value: p.zahrnuta,
                onChanged: _ukladam
                    ? null
                    : (v) => setState(
                          () => _polozky[idx] =
                              p.copyWith(zahrnuta: v ?? false),
                        ),
              ),
              Expanded(
                child: Column(
                  crossAxisAlignment: CrossAxisAlignment.start,
                  children: [
                    Text(p.nazev, style: theme.textTheme.titleSmall),
                    Text(
                      s == null
                          ? l10n.u8ReviewItemCarbsUnknown
                          : l10n.u8ReviewItemCarbs(cisloSacharidu(s)),
                      key: Key('u8_polozka_sacharidy_$idx'),
                      style: s == null
                          ? TextStyle(color: theme.colorScheme.error)
                          : theme.textTheme.bodyMedium,
                    ),
                  ],
                ),
              ),
              const SizedBox(width: 8),
              SizedBox(
                width: 110,
                child: TextField(
                  key: Key('u8_polozka_porce_$idx'),
                  controller: _porce[idx],
                  enabled: !_ukladam && p.zahrnuta,
                  keyboardType:
                      const TextInputType.numberWithOptions(decimal: true),
                  decoration: InputDecoration(
                    labelText: l10n.u8ReviewPortion,
                    suffixText: p.jednotka,
                    isDense: true,
                    border: const OutlineInputBorder(),
                    errorText: _chybyPorce[idx],
                  ),
                  onChanged: (t) => _zmenitPorci(idx, t),
                ),
              ),
            ],
          ),
        ),
      );
    }
    return vysledek;
  }
}
