// „Zdroje dat – priorita" — kdo u které metriky vyhrává (přepis 2026-08).
//
// ═════════════════════════════════════════════════════════════════════════
// PROČ SE TAHLE SEKCE PŘEPSALA
// ═════════════════════════════════════════════════════════════════════════
// Původní verze (M145/M293) nabízela devět rozbalovacích seznamů odvozených
// z `MetricSources.available` — tabulky, která se rozešla se serverem:
//   * nabízela HRV z Garminu, ⛔ ačkoli Connect IQ HRV NEVYSTAVUJE (ověřeno,
//     nezkoušet znovu) — uživatel si tedy mohl zvolit zdroj, který tu hodnotu
//     nikdy nepošle, a pak marně hledat chybu;
//   * nabízela „Teplotu", kterou serverový resolver vůbec nezná;
//   * neznala dechovou frekvenci ani SpO₂ z Garminu (migrace 0078);
//   * u spánku vynechávala Garmin, který ho posílat umí.
// Nová verze vychází z rodin v `wearable_metric_catalog.dart`, které zrcadlí
// `PREF_KEY_MAP` + `_REGISTRY` v `backend/services/wearable_source_priority.py`.
//
// ⭐ VOLBA POSUNE, NESMAŽE. Server volbu použije tak, že zvolený zdroj posune
// na první místo a ostatní ponechá jako zálohu (`priority_for`). Ve dnech, kdy
// preferovaný zdroj nic nepošle, se vezme další v pořadí. ⛔ Uživatel si tedy
// volbou nemůže nechtěně vypnout data — a je mu to i napsáno.
//
// ⛔ CO TO NEDĚLÁ: neovlivňuje to alarmy ani výpočet dávky. Rozhoduje jen,
// KTERÁ hodnota se zobrazí a použije v přehledech.
//
// ULOŽENÍ: lokálně do SharedPreferences (čte je `health_connect_service`
// a starší obrazovky) + zrcadlení na server do
// `user_profiles.data_source_preferences` přes `PUT /api/v1/profile`
// (mělký merge — nepřepíše podklíč „cgm").
//
// 🔴 M33 (audit 2026-09-23, V4-F2, 26. 9. 2026): offline změna se nesmí
// ztratit. Dřív `_hydrate` při každém otevření převzal serverovou (starší)
// volbu přes neodeslanou lokální. Teď [WearablePriorityServerSync]: klíče,
// které čekají na odeslání, server nepřebije; pošlou se znovu.
import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/account_scope.dart';
import 'package:mobile/core/services/priorita_zdroju_server_sync.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/models/health_data_source.dart';
import 'package:mobile/data/models/wearable_metric_catalog.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

// V4-OPRAVY: [WearablePriorityServerSync] a [kDataSourcePrefix] žijí
// v `core` (volá je i sync); re-export kvůli dosavadním importům.
export 'package:mobile/core/services/priorita_zdroju_server_sync.dart'
    show WearablePriorityServerSync, kDataSourcePrefix;

/// Lokální klíč pro rodinu.
String dataSourcePrefKeyFor(WearableSourceFamily family) =>
    '$kDataSourcePrefix${family.prefKey}';

/// Rodiny, u kterých má smysl něco nabízet. ⛔ Jednozdrojová rodina se
/// nezobrazí jako zašedlý přepínač, ale jako vysvětlení proč.
List<WearableSourceFamily> get choosableSourceFamilies =>
    kWearableSourceFamilies.where((f) => f.choosable).toList(growable: false);

class DataSourcePrioritySection extends StatefulWidget {
  const DataSourcePrioritySection({super.key});

  @override
  State<DataSourcePrioritySection> createState() =>
      _DataSourcePrioritySectionState();
}

class _DataSourcePrioritySectionState extends State<DataSourcePrioritySection> {
  /// prefKey rodiny → zvolený zdroj (`null` = automaticky / výchozí pořadí).
  final Map<String, String> _choice = <String, String>{};
  bool _ready = false;

  @override
  void initState() {
    super.initState();
    _hydrate();
  }

  /// Nejdřív lokální hodnoty (fungují offline), pak dorovnání ze serveru, ať
  /// volba drží napříč zařízeními. Selhání serveru je NO-OP.
  Future<void> _hydrate() async {
    final prefs = await SharedPreferences.getInstance();
    for (final family in kWearableSourceFamilies) {
      final stored = prefs.getString(dataSourcePrefKeyFor(family));
      final source = _sourceIdFromPrefValue(stored, family);
      if (source != null) _choice[family.prefKey] = source;
    }
    if (mounted) setState(() {});

    try {
      // 🔴 M33: nejdřív dopošli, co offline čekalo. Klíče, které pořád
      // čekají, server NEPŘEBIJE (lokální volba je novější).
      final cekajici = await WearablePriorityServerSync.flushPending(
        prefs,
        put: _putProfile,
      );
      final generace = AccountScope.currentGeneration;
      final profile = await GetIt.instance<ProfileRepository>().getProfile();
      final raw = profile?['data_source_preferences'];
      // ⛔ Během čekání se přepnul účet ⇒ serverovou odpověď nepřebírat.
      if (raw is Map && AccountScope.isCurrent(generace)) {
        // Mezitím mohl člověk něco přepnout ⇒ čekající klíče načti znovu.
        final nepribirat = <String>{
          ...cekajici,
          ...WearablePriorityServerSync.pendingKeys(prefs),
        };
        for (final family in kWearableSourceFamilies) {
          if (nepribirat.contains(family.prefKey)) continue;
          final value = raw[family.prefKey];
          if (value is! String) continue;
          // ⭐ V4-OPRAVY (nález 2): znovu TĚSNĚ před zápisem — mezi
          // iteracemi jsou awaity a člověk mohl mezitím přepnout (jeho
          // `_apply` klíč označí jako čekající DŘÍV, než zapíše hodnotu).
          if (WearablePriorityServerSync.pendingKeys(prefs)
              .contains(family.prefKey)) {
            continue;
          }
          final source = _sourceIdFromPrefValue(value, family);
          if (source == null) {
            _choice.remove(family.prefKey);
          } else {
            _choice[family.prefKey] = source;
          }
          await prefs.setString(dataSourcePrefKeyFor(family), value);
        }
      }
    } catch (_) {
      // Offline / server nedostupný → drž lokální volbu.
    }
    if (mounted) setState(() => _ready = true);
  }

  /// Uložená hodnota → ID zdroje, nebo `null` pro „automaticky".
  /// FAIL-SAFE: neznámý řetězec i zdroj, který rodina nemá, = automaticky.
  static String? _sourceIdFromPrefValue(
    String? stored,
    WearableSourceFamily family,
  ) {
    if (stored == null || stored.isEmpty) return null;
    final source = switch (HealthDataSource.fromKey(stored)) {
      HealthDataSource.ouraRing => WearableSourceIds.oura,
      HealthDataSource.garminCiq => WearableSourceIds.garmin,
      HealthDataSource.healthConnect => WearableSourceIds.healthConnect,
      HealthDataSource.auto => null,
    };
    if (source == null || !family.defaultOrder.contains(source)) return null;
    return source;
  }

  Future<void> _apply(WearableSourceFamily family, String? sourceId) async {
    setState(() {
      if (sourceId == null) {
        _choice.remove(family.prefKey);
      } else {
        _choice[family.prefKey] = sourceId;
      }
    });

    final prefValue = sourceId == null
        ? HealthDataSource.auto.key
        : (WearableSourceIds.toPreference(sourceId) ?? HealthDataSource.auto).key;

    final prefs = await SharedPreferences.getInstance();
    // Posílá se jen tahle rodina — server dělá MĚLKÝ MERGE, takže ostatní
    // klíče (včetně podklíče „cgm") zůstanou nedotčené.
    final payload = <String, String>{family.prefKey: prefValue};
    for (final mirror in family.mirrorPrefKeys) {
      payload[mirror.substring(kDataSourcePrefix.length)] = prefValue;
    }
    // ⭐ V4-OPRAVY (revize V4, nález 2): „čeká na odeslání" PŘED lokálním
    // zápisem — jinak by souběžné dorovnání se serverem (`_hydrate`) mohlo
    // novou volbu přepsat starší serverovou.
    try {
      await WearablePriorityServerSync.oznacitCekajici(prefs, payload.keys);
    } catch (_) {
      // Příznak se nezapsal ⇒ lokální volba platí i tak (jako dřív).
    }
    await prefs.setString(dataSourcePrefKeyFor(family), prefValue);
    // ⚠️ `health_connect_service` čte kalorie pod vlastním klíčem — bez
    // zrcadlení by rodina „Pohyb" změnila kroky, ale kalorie ne.
    for (final mirror in family.mirrorPrefKeys) {
      await prefs.setString(mirror, prefValue);
    }

    // Zrcadlení na server: lokální volba platí i tak. 🔴 M33: když se
    // nepovede, klíče zůstanou označené „čeká" a příští otevření / sync je
    // pošle znovu (a server je nepřebije).
    await WearablePriorityServerSync.push(prefs, payload, put: _putProfile);
  }

  static Future<void> _putProfile(Map<String, dynamic> body) async {
    await GetIt.instance<ProfileRepository>().updateProfile(body);
  }

  @override
  Widget build(BuildContext context) {
    if (!_ready && _choice.isEmpty) {
      return const Padding(
        padding: EdgeInsets.symmetric(vertical: 24),
        child: Center(
          child: SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
        ),
      );
    }

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const _IntroCard(),
        for (final family in kWearableSourceFamilies) ...[
          const SizedBox(height: DT.s3),
          _FamilyCard(
            family: family,
            selected: _choice[family.prefKey],
            onSelect: (source) => _apply(family, source),
          ),
        ],
      ],
    );
  }
}

/// Úvod: co se tu vlastně nastavuje a co to NEudělá.
class _IntroCard extends StatelessWidget {
  const _IntroCard();

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AppCard(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 13),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            l10n.dataSourcePriorityIntro,
            style: DT.font(fontSize: 12.5, color: context.gb.text2, height: 1.4),
          ),
          const SizedBox(height: DT.s2),
          _NoteRow(
            icon: Icons.shield_outlined,
            color: context.gb.good,
            // ⭐ Nejdůležitější věta obrazovky.
            text: l10n.dataSourcePriorityNotePrefer,
          ),
          const SizedBox(height: 6),
          _NoteRow(
            icon: Icons.tune,
            color: context.gb.info,
            text: l10n.dataSourcePriorityNotePerValue,
          ),
          const SizedBox(height: 6),
          _NoteRow(
            icon: Icons.notifications_off_outlined,
            color: context.gb.text3,
            // ⛔ Ať nikdo nenabude dojmu, že si tím sáhl na alarmy.
            text: l10n.dataSourcePriorityNoteAlarms,
          ),
        ],
      ),
    );
  }
}

class _NoteRow extends StatelessWidget {
  const _NoteRow({required this.icon, required this.color, required this.text});

  final IconData icon;
  final Color color;
  final String text;

  @override
  Widget build(BuildContext context) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 15, color: color),
        const SizedBox(width: 7),
        Expanded(
          child: Text(
            text,
            style: DT.font(fontSize: 11.5, color: context.gb.text3, height: 1.35),
          ),
        ),
      ],
    );
  }
}

/// Karta jedné rodiny metrik.
class _FamilyCard extends StatelessWidget {
  const _FamilyCard({
    required this.family,
    required this.selected,
    required this.onSelect,
  });

  final WearableSourceFamily family;

  /// ID zvoleného zdroje, nebo `null` = automaticky (výchozí pořadí).
  final String? selected;

  final ValueChanged<String?> onSelect;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AppCard(
      padding: const EdgeInsets.fromLTRB(14, 12, 14, 12),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          Text(family.title, style: DT.font(color: context.gb.text, fontSize: 14.5, fontWeight: FontWeight.w700)),
          const SizedBox(height: 2),
          Text(
            family.covers,
            style: DT.font(fontSize: 11.5, color: context.gb.text3, height: 1.3),
          ),
          const SizedBox(height: DT.s2),
          if (family.choosable) ..._choices(l10n) else _singleSource(context, l10n),
          if (family.caveat != null) ...[
            const SizedBox(height: DT.s2),
            _NoteRow(
              icon: Icons.info_outline,
              color: context.gb.text3,
              text: family.caveat!,
            ),
          ],
        ],
      ),
    );
  }

  /// ⛔ Jediný možný zdroj → ŽÁDNÁ volba, jen vysvětlení proč. Kdyby tu byl
  /// zašedlý přepínač, uživatel by hledal, kde se odemyká.
  Widget _singleSource(BuildContext context, AppLocalizations l10n) {
    return Container(
      padding: const EdgeInsets.fromLTRB(11, 9, 11, 10),
      decoration: BoxDecoration(
        color: context.gb.surface2,
        borderRadius: BorderRadius.circular(DT.rBtn),
        border: Border.all(color: context.gb.border2),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            children: [
              Icon(Icons.lock_outline, size: 14, color: context.gb.text3),
              const SizedBox(width: 6),
              Text(
                l10n.dataSourcePrioritySingleSource(
                  WearableSourceIds.label(family.defaultSource),
                ),
                style: DT.font(color: context.gb.text, fontSize: 12.5, fontWeight: FontWeight.w600),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Text(
            family.reason,
            style: DT.font(fontSize: 11.5, color: context.gb.text3, height: 1.35),
          ),
        ],
      ),
    );
  }

  List<Widget> _choices(AppLocalizations l10n) {
    final defaultOrderText = family.defaultOrder
        .map(WearableSourceIds.label)
        .join(' → ');

    return <Widget>[
      // ⭐ Výchozí stav a PROČ je takový.
      _OptionTile(
        title: l10n.dataSourcePriorityAuto,
        subtitle: l10n.dataSourcePriorityAutoSub(
          defaultOrderText,
          family.reason,
        ),
        selected: selected == null,
        onTap: () => onSelect(null),
      ),
      for (final source in family.defaultOrder)
        _OptionTile(
          title: l10n.dataSourcePriorityPrefer(WearableSourceIds.label(source)),
          subtitle: source == family.defaultSource
              ? l10n.dataSourcePrioritySameAsAuto
              : l10n.dataSourcePriorityFirstPlace(
                  WearableSourceIds.label(source),
                ),
          selected: selected == source,
          onTap: () => onSelect(source),
        ),
    ];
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
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Icon(
              selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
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
                      fontSize: 13.5,
                      fontWeight: selected ? FontWeight.w700 : FontWeight.w500,
                      color: context.gb.text,
                    ),
                  ),
                  const SizedBox(height: 1),
                  Text(
                    subtitle,
                    style: DT.font(fontSize: 11.5, color: context.gb.text3, height: 1.3),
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
