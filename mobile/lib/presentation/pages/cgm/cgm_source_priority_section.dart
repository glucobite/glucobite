// Nastavení PRIORITY CGM ZDROJE (2026-08-25) — sekce v Senzory (CGM).
//
// PROČ EXISTUJE: uživatel nosí Libre (~64 měření/h) i Dexcom (~12 měření/h).
// Pravidlo „platí nejaktuálnější hodnota" znamená, že Libre vyhraje prakticky
// vždy, a protože se ty dva senzory reálně liší, zobrazená glykémie poskakuje.
// Tady si zvolí, čemu má appka věřit.
//
// ⚠️ SEZNAM ZDROJŮ SE BERE Z REGISTRU (`CgmSourceRegistry.catalog`), ne
// natvrdo — nový senzor se v nabídce objeví sám.
//
// ⭐ ALARMY (přepsáno 2026-09-25, rozhodnutí majitele K2-1 + K3-1, NEW05):
// Dřívější věta „alarmy se vyhodnocují ze VŠECH senzorů" už NEPLATÍ.
// Alarmy GlucoBite jdou podle STEJNÉHO výběru jako obrazovka (prioritní
// senzor; když 15 min neměří, druhý). A hlavně (DK1): GlucoBite je doplněk —
// hlavní alarmy musí zajistit aplikace senzoru. Majitel: „my jsme nadstavba
// … případné alarmy musí zajistit aplikace senzoru, pokud naše vypadne!"
// Proto text pod výběrem (`cgmPriorityAlarmsNote`) říká obojí.
//
// 🔴 M33 (audit 2026-09-23, V4-F2, 26. 9. 2026): OFFLINE ZMĚNA SE NESMÍ
// ZTRATIT. Dřív: volba se uložila lokálně, zrcadlo na server tiše selhalo
// (`catch (_) {}`) a při dalším otevření s internetem `_hydrate` bezpodmínečně
// převzal STARŠÍ serverovou volbu a uložil ji. Od K2-1 podle ní jedou i
// ALARMY ⇒ offline přepnutí na Libre se potichu vrátilo na Dexcom a alarmy
// hlídaly jiný senzor, než si člověk vybral.
// Teď: [CgmPriorityServerSync] zapíše příznak „čeká na odeslání" DŘÍV než
// PUT; dokud příznak platí, server se NEPŘEBÍRÁ, ale znovu se mu pošle
// lokální volba. Příznak je vázaný na účet (po přepnutí účtu neplatí).
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/cgm_source_liveness.dart';
import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/priorita_zdroju_server_sync.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

// V4-OPRAVY: [CgmPriorityServerSync] žije v `core` (volá ho i sync);
// re-export kvůli dosavadním importům (dashboard, testy).
export 'package:mobile/core/services/priorita_zdroju_server_sync.dart'
    show CgmPriorityServerSync;

class CgmSourcePrioritySection extends StatefulWidget {
  const CgmSourcePrioritySection({super.key});

  @override
  State<CgmSourcePrioritySection> createState() =>
      _CgmSourcePrioritySectionState();
}

class _CgmSourcePrioritySectionState extends State<CgmSourcePrioritySection> {
  CgmSourcePreference _pref = CgmSourcePreference.defaults;
  bool _ready = false;

  /// M33: volba platí v telefonu, ale server ji ještě nemá.
  bool _cekaNaOdeslani = false;

  @override
  void initState() {
    super.initState();
    _hydrate();
  }

  static Future<Map<String, dynamic>?> _getProfile() =>
      GetIt.instance<ProfileRepository>().getProfile();

  static Future<void> _putProfile(Map<String, dynamic> body) async {
    await GetIt.instance<ProfileRepository>().updateProfile(body);
  }

  /// Nejdřív lokální hodnota (funguje offline i hned), pak dorovnání se
  /// serverem přes [CgmPriorityServerSync.hydrate] (🔴 M33: neodeslanou
  /// lokální volbu server nepřebije). Selhání serveru je NO-OP.
  Future<void> _hydrate() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final local = await CgmSourcePreference.load(prefs);
      if (mounted) setState(() => _pref = local);
      final vysledek = await CgmPriorityServerSync.hydrate(
        prefs,
        getProfile: _getProfile,
        put: _putProfile,
      );
      if (mounted) {
        setState(() {
          _pref = vysledek;
          _cekaNaOdeslani = CgmPriorityServerSync.isPending(prefs);
        });
      }
    } catch (_) {
      // Úložiště nedostupné → ukaž, co máme (výchozí = dnešní chování).
    }
    if (mounted) setState(() => _ready = true);
  }

  Future<void> _apply(CgmSourcePreference next) async {
    setState(() => _pref = next);
    try {
      final prefs = await SharedPreferences.getInstance();
      // Lokální zápis je AUTORITATIVNÍ pro chod appky (i alarmy, K2-1);
      // server dostane volbu hned, nebo až při dalším otevření (M33).
      final odeslano = await CgmPriorityServerSync.saveAndPush(
        prefs,
        next,
        put: _putProfile,
      );
      if (mounted) setState(() => _cekaNaOdeslani = !odeslano);
    } catch (_) {
      // Zápis do úložiště selhal — obrazovka při dalším otevření ukáže
      // skutečně uloženou volbu.
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    if (!_ready) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 16),
        child: Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    }

    return AppCard(
      padding: const EdgeInsets.fromLTRB(14, 10, 14, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(
            l10n.cgmPriorityIntro,
            style: DT.font(fontSize: 12.5, color: context.gb.text3),
          ),
          const SizedBox(height: DT.s2),

          // Volba 1: dnešní chování.
          _OptionTile(
            title: l10n.cgmPriorityLatestTitle,
            subtitle: l10n.cgmPriorityLatestSubtitle,
            selected: _pref.isLatest,
            onTap: () => _apply(CgmSourcePreference.defaults),
          ),

          // Volby 2..N: jeden řádek na KAŽDÝ zdroj z registru. Zadání znělo
          // „tři možnosti", ale třetí je jen druhá s jiným senzorem — proto
          // generováno z registru, ne zadrátováno.
          for (final source in CgmSourceRegistry.catalog)
            _OptionTile(
              title: l10n.cgmPriorityPreferTitle(source.label),
              subtitle: l10n.cgmPriorityPreferSubtitle(source.label),
              selected: !_pref.isLatest && _pref.preferredId == source.id,
              onTap: () => _apply(
                CgmSourcePreference(
                  mode: CgmPriorityMode.prefer,
                  preferredId: source.id,
                ),
              ),
            ),

          // 🔴 M33: řekni pravdu — volba platí, jen ji server ještě nemá.
          if (_cekaNaOdeslani) ...[
            const SizedBox(height: DT.s2),
            Text(
              l10n.cgmPriorityPendingUpload,
              key: const Key('cgm_priority_ceka_na_odeslani'),
              style: DT.font(fontSize: 11.5, color: context.gb.text3),
            ),
          ],

          const SizedBox(height: DT.s2),
          // ⛔ Bezpečnostní věta (K2-1, K3-1): GlucoBite je doplněk, hlavní
          // alarmy dělá aplikace senzoru; alarmy GlucoBite jdou podle
          // prioritního senzoru (při výpadku podle druhého). ⛔ Neslibovat
          // „alarmy ze všech senzorů" — to od K2-1 neplatí.
          Row(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Icon(Icons.info_outline, size: 15, color: context.gb.text3),
              const SizedBox(width: 7),
              Expanded(
                child: Text(
                  l10n.cgmPriorityAlarmsNote,
                  style: DT.font(fontSize: 11.5, color: context.gb.text3),
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }
}

class _OptionTile extends StatelessWidget {
  const _OptionTile({
    required this.title,
    required this.subtitle,
    required this.selected,
    required this.onTap,
  });

  final String title;
  final String subtitle;
  final bool selected;
  final VoidCallback onTap;

  @override
  Widget build(BuildContext context) {
    return InkWell(
      onTap: onTap,
      borderRadius: BorderRadius.circular(10),
      child: Padding(
        padding: const EdgeInsets.symmetric(vertical: 7),
        child: Row(
          children: [
            Icon(
              selected
                  ? Icons.radio_button_checked
                  : Icons.radio_button_unchecked,
              size: 20,
              color: selected ? context.gb.good : context.gb.text3,
            ),
            const SizedBox(width: 10),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    title,
                    style: DT.font(
                      fontSize: 14,
                      fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                      color: context.gb.text,
                    ),
                  ),
                  Text(
                    subtitle,
                    style: DT.font(fontSize: 11.5, color: context.gb.text3),
                  ),
                ],
              ),
            ),
          ],
        ),
      ),
    );
  }
}
