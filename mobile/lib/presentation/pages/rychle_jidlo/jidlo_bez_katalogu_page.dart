// ════════════════════════════════════════════════════════════════════════
// 🍽️ U8-0 (16. 10. 2026): „+ → Jídlo bez katalogu" — sacharidy zadá člověk
// sám (jako na papíře), appka spočítá návrh dávky dnešní kalkulačkou.
//
// * Název nepovinný (výchozí „Jídlo HH:MM"), sacharidy v g POVINNÉ
//   (0 < g ≤ 500; server má navíc strop `carbs_max_g` z profilu), porce,
//   poznámka a čas volitelně.
// * „Uložit do katalogu na příště" — ❓ výchozí NE (rozhodnutí U8-0): ruční
//   jídlo bývá jednorázové (večeře u známých) a katalog by se zaplnil
//   „Jídlo 18:40"; kdo ho chce mít, zaškrtne.
// * Záznam jídla offline-first (`ZapisRychlehoJidla`), pak SDÍLENÉ
//   `decideBolusOffer` + `MealInsightCard` (`mealId: 0`, `carbsGrams`).
//
// ⛔ Výpočet dávky ani alarmy se tu NEMĚNÍ.
// ════════════════════════════════════════════════════════════════════════
import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/nutrition/meal_catalog_format.dart';
import 'package:mobile/core/nutrition/rychle_jidlo.dart';
import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/connectivity_service.dart';
import 'package:mobile/core/services/zapis_rychleho_jidla.dart';
import 'package:mobile/core/utils/localized_number.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/rychle_jidlo/karta_davky_rychleho_jidla.dart';

/// Výchozí zápis (DB + sync z GetIt).
ZapisRychlehoJidla zapisRychlehoJidlaVychozi() => ZapisRychlehoJidla(
      db: getIt<AppDatabase>(),
      userId: getIt<AccountScope>().userId,
      spustitSync: () => getIt<SyncService>().sync(),
    );

class JidloBezKataloguPage extends StatefulWidget {
  const JidloBezKataloguPage({
    super.key,
    this.cas,
    this.zapis,
    this.jeOnline,
    this.hodiny,
    this.otevritKartu,
  });

  /// ⏰ Čas jídla (z toku „Jídlo s AI" — zachycený při jeho startu);
  /// `null` = okamžik otevření obrazovky.
  final DateTime? cas;

  /// Testy: náhrady závislostí.
  final ZapisRychlehoJidla? zapis;
  final bool Function()? jeOnline;
  final DateTime Function()? hodiny;
  final OtevritKartuDavky? otevritKartu;

  @override
  State<JidloBezKataloguPage> createState() => _JidloBezKataloguPageState();
}

class _JidloBezKataloguPageState extends State<JidloBezKataloguPage> {
  final _nazev = TextEditingController();
  final _sacharidy = TextEditingController();
  final _porce = TextEditingController();
  final _poznamka = TextEditingController();

  late DateTime _cas;
  String _jednotka = 'porce';
  bool _doKatalogu = false; // ❓ U8-0: výchozí NE (viz hlavička)
  bool _ukladam = false;
  String? _chybaNazvu;
  String? _chybaSacharidu;
  String? _chybaPorce;

  DateTime _ted() => (widget.hodiny ?? DateTime.now)();

  @override
  void initState() {
    super.initState();
    _cas = widget.cas ?? _ted();
  }

  @override
  void dispose() {
    _nazev.dispose();
    _sacharidy.dispose();
    _porce.dispose();
    _poznamka.dispose();
    super.dispose();
  }

  Future<void> _ulozit() async {
    if (_ukladam) return;
    final l10n = AppLocalizations.of(context)!;

    // Název: prázdný ⇒ „Jídlo HH:MM"; jinak pravidla názvu katalogu.
    final napsano = _nazev.text.trim();
    String nazev;
    String? chybaNazvu;
    if (napsano.isEmpty) {
      nazev = l10n.u8DefaultMealName(hhmmRychle(_cas));
    } else {
      final cisty = vycistitNazev(napsano).nazev;
      nazev = cisty ?? napsano;
      if (cisty == null) chybaNazvu = l10n.u8ErrName;
    }

    // Sacharidy: povinné, 0 < g ≤ 500 (⛔ chybějící ≠ 0).
    final text = _sacharidy.text.trim();
    final g = text.isEmpty ? null : parseLocalizedNumber(text);
    final chybaG = zkontrolovatSacharidy(g);
    final chybaSacharidu = switch (chybaG) {
      null => null,
      ChybaSacharidu.chybi when text.isEmpty => l10n.u8ErrCarbsMissing,
      _ => l10n.u8ErrCarbsRange,
    };

    // Porce: nepovinná (prázdná = 1 porce).
    final porceText = _porce.text.trim();
    // Mez serveru `MealEventCreate.portion_value` 0,01–2000 (= `kPorceMin`
    // / `kPorceMax` formátu katalogu) — jinak by záznam sync odmítl (422).
    final porceRaw =
        porceText.isEmpty ? 1.0 : parseLocalizedPositive(porceText);
    final porce = porceRaw != null &&
            porceRaw >= kPorceMin &&
            porceRaw <= kPorceMax
        ? porceRaw
        : null;
    final chybaPorce = porce == null ? neplatneCisloHlaska : null;

    setState(() {
      _chybaNazvu = chybaNazvu;
      _chybaSacharidu = chybaSacharidu;
      _chybaPorce = chybaPorce;
    });
    if (chybaNazvu != null ||
        chybaSacharidu != null ||
        chybaPorce != null ||
        g == null ||
        porce == null) {
      return;
    }

    setState(() => _ukladam = true);
    final VysledekZapisuJidla vysledek;
    try {
      vysledek = await (widget.zapis ?? zapisRychlehoJidlaVychozi()).zapsatRucne(
        RychleJidlo(
          nazev: nazev,
          sacharidyG: g,
          cas: _cas,
          porce: porce,
          jednotka: _jednotka,
          poznamka: _poznamka.text,
        ),
        doKatalogu: _doKatalogu,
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
    final zprava = textUlozeniKatalogu(l10n, vysledek);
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
        jednotka: _jednotka,
        sacharidyG: g,
        cas: _cas,
        mealEventLocalUuid: vysledek.mealEventLocalUuid,
        lokalniMealId: vysledek.lokalniMealId,
      ),
      online: (widget.jeOnline ?? () => getIt<ConnectivityService>().isOnline)(),
      ted: _ted(),
      otevrit: widget.otevritKartu,
    );
    if (!mounted) return;
    // Jídlo je zapsané ⇒ zpět (✅ druhé uložení téhož jídla nejde).
    unawaited(Navigator.of(context).maybePop(true));
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    return Scaffold(
      appBar: AppBar(title: Text(l10n.u8ManualTitle)),
      body: SafeArea(
        child: ListView(
          padding: const EdgeInsets.all(16),
          children: [
            Text(l10n.u8ManualIntro, style: theme.textTheme.bodyMedium),
            const SizedBox(height: 16),
            TextField(
              key: const Key('u8_rucne_nazev'),
              controller: _nazev,
              maxLength: kNazevMax,
              decoration: InputDecoration(
                labelText: l10n.u8ManualName,
                hintText: l10n.u8DefaultMealName(hhmmRychle(_cas)),
                border: const OutlineInputBorder(),
                errorText: _chybaNazvu,
                counterText: '',
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('u8_rucne_sacharidy'),
              controller: _sacharidy,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              style: theme.textTheme.headlineSmall,
              decoration: InputDecoration(
                labelText: l10n.u8ManualCarbs,
                suffixText: 'g',
                border: const OutlineInputBorder(),
                errorText: _chybaSacharidu,
              ),
            ),
            const SizedBox(height: 12),
            Row(
              children: [
                Expanded(
                  flex: 2,
                  child: TextField(
                    key: const Key('u8_rucne_porce'),
                    controller: _porce,
                    keyboardType:
                        const TextInputType.numberWithOptions(decimal: true),
                    decoration: InputDecoration(
                      labelText: l10n.u8ManualPortion,
                      hintText: '1',
                      border: const OutlineInputBorder(),
                      errorText: _chybaPorce,
                    ),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: DropdownButtonFormField<String>(
                    key: const Key('u8_rucne_jednotka'),
                    initialValue: _jednotka,
                    items: [
                      for (final j in kJednotky)
                        DropdownMenuItem<String>(value: j, child: Text(j)),
                    ],
                    onChanged: (j) {
                      if (j != null) setState(() => _jednotka = j);
                    },
                    decoration: const InputDecoration(
                      border: OutlineInputBorder(),
                    ),
                  ),
                ),
              ],
            ),
            const SizedBox(height: 12),
            InkWell(
              key: const Key('u8_rucne_cas'),
              onTap: () async {
                final novy = await vybratCasJidla(context, _cas);
                if (novy != null && mounted) setState(() => _cas = novy);
              },
              borderRadius: BorderRadius.circular(8),
              child: InputDecorator(
                decoration: InputDecoration(
                  labelText: l10n.time,
                  border: const OutlineInputBorder(),
                  suffixIcon: const Icon(Icons.access_time),
                ),
                child: Text(
                  hhmmRychle(_cas),
                  style: theme.textTheme.bodyLarge,
                ),
              ),
            ),
            const SizedBox(height: 12),
            TextField(
              key: const Key('u8_rucne_poznamka'),
              controller: _poznamka,
              decoration: InputDecoration(
                labelText: l10n.note,
                border: const OutlineInputBorder(),
              ),
            ),
            const SizedBox(height: 8),
            CheckboxListTile(
              key: const Key('u8_rucne_katalog'),
              contentPadding: EdgeInsets.zero,
              value: _doKatalogu,
              onChanged: _ukladam
                  ? null
                  : (v) => setState(() => _doKatalogu = v ?? false),
              title: Text(l10n.u8SaveToCatalog),
              subtitle: Text(l10n.u8ManualSaveToCatalogNote),
              controlAffinity: ListTileControlAffinity.leading,
            ),
            const SizedBox(height: 16),
            FilledButton.icon(
              key: const Key('u8_rucne_ulozit'),
              onPressed: _ukladam ? null : () => unawaited(_ulozit()),
              icon: _ukladam
                  ? const SizedBox.square(
                      dimension: 20,
                      child: CircularProgressIndicator(strokeWidth: 2),
                    )
                  : const Icon(Icons.check),
              label: Text(l10n.u8ManualSaveButton),
            ),
          ],
        ),
      ),
    );
  }
}
