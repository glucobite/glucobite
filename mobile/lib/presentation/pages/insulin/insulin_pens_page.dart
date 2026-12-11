// AUDIT-FIX 2026-06 v2: odstraněn import flutter_colorpicker — barvu řeší
// sdílený PenColorSelector (audit §5.2 bod 1). novopen6_nfc_driver ZŮSTÁVÁ
// kvůli třídě PenConfig, kterou používá živý edit dialog pera.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/presentation/utils/pero_texty.dart'; // N13
import 'package:mobile/core/constants/insulin_subtypes.dart'; // sdílený katalog subtypů
import 'package:mobile/core/drivers/novopen6_nfc_driver.dart'; // PenConfig
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/pen_auto_prime_settings.dart'; // PROSTŘIK-AUTO
import 'package:mobile/core/services/pen_unknown_dose_store.dart'; // 🩺 Balík P
import 'package:mobile/core/services/supply_monitor_service.dart'; // ZÁSOBY: zrcadlo pro monitor
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/core/services/insulin_cartridge_service.dart';
import 'package:mobile/core/services/insulin_cartridge_reminder_service.dart';
import 'package:mobile/data/repositories/supplies_repository.dart'; // ZÁSOBY: odečet po výměně náplně
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/pen_subtype_api_client.dart'; // M236b
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/domain/repositories/auth_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/insulin/add_pen_wizard_page.dart';
import 'package:mobile/presentation/pages/insulin/insulin_entry_page.dart'; // 🩺 Balík P
import 'package:mobile/presentation/pages/insulin/pen_auto_prime_section.dart'; // PROSTŘIK-AUTO
import 'package:mobile/presentation/pages/insulin/pen_color_selector.dart'; // AUDIT-FIX 2026-06 v2
import 'package:mobile/presentation/pages/settings/settings_cubit.dart';
import 'package:mobile/presentation/pages/settings/settings_state.dart';
import 'package:mobile/presentation/widgets/day1_empty_state.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// ⭐ PA-4 (U7-3, 15. 10. 2026): zásoba, ze které se odečte vyměněná náplň —
/// první zásoba `kind == 'insulin'` se stejným typem inzulinu (rapid/long),
/// `null` = žádná taková (výměna proběhne i bez hlídané zásoby).
/// Retry „Zkusit znovu" tuhle volbu ⛔ NEOPAKUJE — použije `id` z prvního
/// pokusu (viz `_deductInsulinSupply(supplyId: …)`).
int? zasobaProOdecetNaplne(
  List<Map<String, dynamic>> zasoby,
  String insulinType,
) {
  for (final s in zasoby) {
    if ((s['kind'] as String?) == 'insulin' &&
        (s['insulin_type'] as String?) == insulinType) {
      return (s['id'] as num?)?.toInt();
    }
  }
  return null;
}

/// M91: Standalone insulin pens management page.
/// Extracted from Settings → accessible from drawer menu.
class InsulinPensPage extends StatelessWidget {
  const InsulinPensPage({super.key});

  // M127→M128: pendingAutoScan removed — Skenovat tab now uses bottom sheet
  // directly from MainScaffold instead of navigating here.

  @override
  Widget build(BuildContext context) {
    return BlocProvider(
      create: (_) => SettingsCubit(
        settingsService: getIt<UserSettingsService>(),
        authRepository: getIt<AuthRepository>(),
        appSettingsNotifier: getIt<AppSettingsNotifier>(),
        lluService: getIt<LibreLinkUpService>(),
        profileRepository: getIt<ProfileRepository>(),
      )..loadSettings(),
      child: const _InsulinPensView(),
    );
  }
}

class _InsulinPensView extends StatefulWidget {
  const _InsulinPensView();

  @override
  State<_InsulinPensView> createState() => _InsulinPensViewState();
}

// M236b: Dostupné subtypes pro dropdown.
// 2026-08-26: katalog se přestěhoval do `core/constants/insulin_subtypes.dart`,
// protože se na subtyp ptá i onboarding wizard — a dvě kopie téhož klinického
// seznamu by se časem rozešly (subtyp řídí DIA/peak v IOB modelu).
const _kSubtypeOptions = kInsulinSubtypeOptions;
const _kSubtypeShortLabel = kInsulinSubtypeShortLabel;

/// ⭐ M26 (Q2e ✅, V2a-M4 25. 9. 2026): typ inzulinu pera JEN z tohoto pera:
/// lokálně uložený `insulinSubtype`, jinak serverové mapování pod VLASTNÍM
/// jménem pera. ⛔ Nikdy z historie dávek jiného pera.
///
/// Dřív se bral první název z historie, který měl mapování: pero B
/// (NovoRapid) + Fiasp z pera A ⇒ badge i uložení Fiasp ⇒ IOB z 10 U před
/// 2 h 2,4 U místo 4,1 U ⇒ návrh o ~1,7 U vyšší.
String? effectivePenSubtype(
  PenConfig config,
  Map<String, String> serverSubtypes,
) {
  final local = config.insulinSubtype;
  if (local != null && local.isNotEmpty) return local;
  final server = serverSubtypes[config.name];
  if (server != null && server.isNotEmpty) return server;
  return null;
}

/// ⭐ M60 + M55 (V2a-M4 25. 9. 2026): uložení pera z dialogu.
///
///  1. [savePen] (lokální zápis PenConfig); selže ⇒ `false` a ⛔ nic dalšího;
///  2. jen když se v dialogu měnila náplň: [onCartridgeReplaced] — dluh
///     odečtu patřil STARÉ náplni a z nové se nesmí doočíst (M55).
///
/// Odečet ze zásob (server) a připomínky dělá volající AŽ po `true`.
Future<bool> commitPenEdit({
  required PenConfig updatedPen,
  required bool cartridgeReplaced,
  required Future<void> Function(PenConfig pen) savePen,
  required Future<bool> Function(String penId) onCartridgeReplaced,
}) async {
  try {
    await savePen(updatedPen);
  } catch (e) {
    debugPrint('[PensPage] uložení pera selhalo: $e');
    return false;
  }
  if (cartridgeReplaced) {
    try {
      await onCartridgeReplaced(updatedPen.penId);
    } catch (e) {
      debugPrint('[PensPage] úklid po výměně náplně selhal: $e');
    }
  }
  return true;
}

/// M26 (Q2e): „po aktualizaci jednou seznam per s typem — sedí to?“.
const String kPenSubtypeReviewShownKey = 'pen_subtype_review_shown_v1';

class _InsulinPensViewState extends State<_InsulinPensView> {
  // M236b: Mapa insulin_name → subtype načtená z API
  Map<String, String> _penSubtypes = {};
  List<String> _rapidDoseInsulinNames = [];
  late final PenSubtypeApiClient _penSubtypeClient;
  Future<void>? _subtypesLoading;
  bool _subtypeReviewChecked = false;

  @override
  void initState() {
    super.initState();
    _penSubtypeClient = PenSubtypeApiClient(
      dio: GetIt.instance<ApiClient>().dio,
    );
    _subtypesLoading = _loadSubtypes();
    _loadRapidDoseInsulinNames();
  }

  /// ⭐ M26 (Q2e ✅): po aktualizaci JEDNOU ukaž seznam rychlých per s typem
  /// inzulinu („sedí to?“). Typ se dřív mohl převzít z jiného pera, takže
  /// uživatel má šanci chybu vidět a opravit (klepnutím na pero).
  Future<void> _maybeShowSubtypeReview(List<PenConfig> pens) async {
    final rapid = pens.where((p) => p.insulinType == 'rapid').toList();
    if (rapid.isEmpty) return;
    try {
      final prefs = await SharedPreferences.getInstance();
      if (prefs.getBool(kPenSubtypeReviewShownKey) ?? false) return;
      final loading = _subtypesLoading;
      if (loading != null) {
        try {
          await loading;
        } catch (_) {}
      }
      if (!mounted) return;
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(AppLocalizations.of(ctx)!.insulinPensReviewTitle),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  AppLocalizations.of(ctx)!.insulinPensReviewBody,
                ),
                const SizedBox(height: 12),
                for (final p in rapid)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 4),
                    child: Text(
                      '• ${p.name}: '
                      '${_kSubtypeShortLabel[_effectiveSubtype(p)] ?? AppLocalizations.of(ctx)!.insulinPensReviewNotSet}',
                    ),
                  ),
              ],
            ),
          ),
          actions: [
            FilledButton(
              onPressed: () => Navigator.pop(ctx),
              child: Text(AppLocalizations.of(ctx)!.insulinPensReviewOk),
            ),
          ],
        ),
      );
      await prefs.setBool(kPenSubtypeReviewShownKey, true);
    } catch (e) {
      debugPrint('[PensPage] kontrola typů per selhala: $e');
    }
  }

  Future<void> _loadSubtypes() async {
    try {
      final mappings = await _penSubtypeClient.getSubtypes();
      if (mounted) {
        setState(() {
          _penSubtypes = {
            for (final m in mappings) m.insulinName: m.insulinSubtype,
          };
        });
      }
    } catch (e) {
      debugPrint('[PensPage] Load subtypes error: $e');
    }
  }

  Future<void> _loadRapidDoseInsulinNames() async {
    try {
      final names =
          await GetIt.instance<InsulinDoseDao>().getRecentRapidInsulinNames();
      if (mounted) {
        setState(() => _rapidDoseInsulinNames = names);
      }
    } catch (e) {
      debugPrint('[PensPage] Load rapid insulin names error: $e');
    }
  }

  List<String> _candidateInsulinNames(PenConfig config) {
    final seen = <String>{};
    final names = <String>[];

    void add(String value) {
      final name = value.trim();
      if (name.isEmpty || seen.contains(name)) return;
      seen.add(name);
      names.add(name);
    }

    add(config.name);
    for (final name in _rapidDoseInsulinNames) {
      add(name);
    }
    return names;
  }

  /// 🔁 M26 (Q2e ✅, V2a-M4 25. 9. 2026): typ inzulinu JEN z daného pera —
  /// viz [effectivePenSubtype]. Dřív se brala první jména z HISTORIE dávek
  /// (`_subtypeKeyForDisplay`), takže pero B (NovoRapid) převzalo Fiasp
  /// z pera A a po změně barvy se Fiasp i uložil.
  String? _effectiveSubtype(PenConfig config) =>
      effectivePenSubtype(config, _penSubtypes);

  Future<void> _upsertSubtype(String insulinName, String subtype) async {
    // Optimisticky nastav lokálně hned (UI ukáže zvolený typ).
    if (mounted) setState(() => _penSubtypes[insulinName] = subtype);
    // Server mapování je jen pro IOB výpočet — když selže, IOB použije
    // auto-detekci, takže to NENÍ kritické. 2 pokusy (transientní studený
    // backend po deployi občas timeoutuje na 15 s).
    Object? lastErr;
    for (var attempt = 1; attempt <= 2; attempt++) {
      try {
        await _penSubtypeClient.upsertSubtype(
          insulinName: insulinName,
          insulinSubtype: subtype,
        );
        if (mounted) {
          final l10n = AppLocalizations.of(context)!;
          ScaffoldMessenger.of(context)
            ..hideCurrentSnackBar()
            ..showSnackBar(
              SnackBar(
                content: Text(l10n.insulinPensSubtypeSaved),
                behavior: SnackBarBehavior.floating,
              ),
            );
        }
        return;
      } catch (e) {
        lastErr = e;
        debugPrint('[PensPage] Upsert subtype pokus $attempt selhal: $e');
        if (attempt == 1) {
          await Future<void>.delayed(const Duration(seconds: 2));
        }
      }
    }
    if (mounted) {
      final l10n = AppLocalizations.of(context)!;
      ScaffoldMessenger.of(context)
        ..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Text(l10n.insulinPensSubtypeSyncFailed),
            behavior: SnackBarBehavior.floating,
            duration: const Duration(seconds: 6),
          ),
        );
      debugPrint('[PensPage] Upsert subtype finálně selhal: $lastErr');
    }
  }

  Future<void> _deleteSubtype(String insulinName) async {
    try {
      await _penSubtypeClient.deleteSubtype(insulinName);
      if (mounted) {
        setState(() => _penSubtypes.remove(insulinName));
      }
    } catch (e) {
      debugPrint('[PensPage] Delete subtype error: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: Text(l10n.drawerInsulinPens)),
      body: BlocBuilder<SettingsCubit, SettingsState>(
        builder: (context, state) {
          if (state.isLoading) {
            return const Center(child: CircularProgressIndicator());
          }
          // M26 (Q2e): jednou po aktualizaci „sedí typ inzulinu?“.
          if (!_subtypeReviewChecked && state.penConfigs.isNotEmpty) {
            _subtypeReviewChecked = true;
            final pens = state.penConfigs;
            WidgetsBinding.instance.addPostFrameCallback((_) {
              unawaited(_maybeShowSubtypeReview(pens));
            });
          }

          return ListView(
            padding: const EdgeInsets.all(16),
            children: [
              // Info card
              Card(
                color:
                    theme.colorScheme.primaryContainer.withValues(alpha: 0.3),
                child: Padding(
                  padding: const EdgeInsets.all(16),
                  child: Row(
                    children: [
                      Icon(
                        Icons.info_outline,
                        color: theme.colorScheme.primary,
                      ),
                      const SizedBox(width: 12),
                      Expanded(
                        child: Text(
                          l10n.insulinPensInfo,
                          style: theme.textTheme.bodyMedium,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
              const SizedBox(height: 16),

              // 🩺 Balík P (DK11): dávky neznámé velikosti z pera — doplnit.
              PenUnknownDosesCard(pens: state.penConfigs),

              // Pen list
              if (state.penConfigs.isEmpty)
                // „Den 1": prázdný stav jen konstatoval fakt. Doplněno „proč"
                // + tlačítko, které rovnou otevře průvodce přidáním pera.
                Day1EmptyState(
                  key: const Key('insulin_pens_empty'),
                  icon: Icons.medical_services_outlined,
                  title: l10n.insulinPensEmpty,
                  body: l10n.day1EmptyPensBody,
                  primaryLabel: l10n.settingsPenConfigAdd,
                  onPrimary: () => _openAddPenWizard(context),
                )
              else
                ...state.penConfigs.map((config) {
                  final typeLabel = config.insulinType == 'long'
                      ? l10n.settingsPenConfigTypeLong
                      : l10n.settingsPenConfigTypeRapid;
                  // M236b: Subtype badge pro rapid pera
                  final subtypeStr = config.insulinType == 'rapid'
                      ? _kSubtypeShortLabel[_effectiveSubtype(config)] ?? '?'
                      : null;
                  return Card(
                    margin: const EdgeInsets.only(bottom: 8),
                    child: ListTile(
                      leading: Row(
                        mainAxisSize: MainAxisSize.min,
                        children: [
                          if (config.color != 'none')
                            Container(
                              width: 16,
                              height: 16,
                              margin: const EdgeInsets.only(right: 8),
                              decoration: BoxDecoration(
                                shape: BoxShape.circle,
                                color: config.color == 'blue'
                                    ? SemanticColors.penModra
                                    : SemanticColors.penSeda,
                              ),
                            ),
                          Icon(
                            config.insulinType == 'long'
                                ? Icons.nights_stay
                                : Icons.flash_on,
                            color: config.insulinType == 'long'
                                ? SemanticColors.seznamPerDlouhy
                                : SemanticColors.seznamPerRychly,
                          ),
                        ],
                      ),
                      title: Text(config.name),
                      subtitle: Column(
                        crossAxisAlignment: CrossAxisAlignment.start,
                        children: [
                          Text(
                            config.insulinType == 'rapid'
                                // 🟡 N13: ručně přidané pero bez „manual-…"
                                ? '$typeLabel  •  ${subtypeStr ?? l10n.insulinPensSubtypeMissing}  •  ID: ${zobrazitelneIdPera(l10n, config.penId)}'
                                : '$typeLabel  •  ID: ${zobrazitelneIdPera(l10n, config.penId)}',
                            style: subtypeStr == null &&
                                    config.insulinType == 'rapid'
                                ? TextStyle(color: theme.colorScheme.error)
                                : null,
                          ),
                          // 🩺 Balík P: model pera + upozornění u Echo Plus.
                          if (config.model != null)
                            Text(
                              '${l10n.penReadModelLabel}: '
                              '${PenModel.displayName(config.model)}',
                              key: ValueKey<String>('pen_model_${config.penId}'),
                            ),
                          if (config.isEchoPlus)
                            Text(
                              l10n.penReadEchoPlusWarning,
                              key: ValueKey<String>(
                                'pen_echo_warning_${config.penId}',
                              ),
                              style: theme.textTheme.bodySmall?.copyWith(
                                color: theme.colorScheme.tertiary,
                              ),
                            ),
                          // I11: badge zbývajícího inzulínu.
                          if (config.trackingEnabled &&
                              config.cartridgeRemainingU != null)
                            _CartridgeBadge(config: config),
                          // I15: badge jehly.
                          if (config.needleTrackingEnabled)
                            _NeedleBadge(config: config),
                        ],
                      ),
                      trailing: IconButton(
                        icon: const Icon(Icons.delete_outline),
                        tooltip: l10n.settingsPenConfigDelete,
                        onPressed: () => _confirmDelete(
                          context,
                          context.read<SettingsCubit>(),
                          config,
                          l10n,
                        ),
                      ),
                      onTap: () => _showEditDialog(
                        context,
                        context.read<SettingsCubit>(),
                        config,
                        l10n,
                      ),
                    ),
                  );
                }),

              const SizedBox(height: 16),

              // M115: Add pen button → opens wizard
              // ⭐ U12 / B11 (zkušebna U11): bez per už „Přidat pero" nabízí
              // prázdný stav výš ⇒ druhé stejné tlačítko pod ním jen mátlo.
              if (state.penConfigs.isNotEmpty)
                OutlinedButton.icon(
                  key: const Key('insulin_pens_pridat'),
                  icon: const Icon(Icons.add),
                  label: Text(l10n.settingsPenConfigAdd),
                  onPressed: () => _openAddPenWizard(context),
                ),
            ],
          );
        },
      ),
    );
  }

  // M115: Navigate to add pen wizard. Reload pen configs + subtypes on return.
  void _openAddPenWizard(BuildContext context) async {
    final result = await Navigator.push<bool>(
      context,
      MaterialPageRoute(builder: (_) => const AddPenWizardPage()),
    );
    if (result == true && context.mounted) {
      // Pen was added — reload settings + M236b subtypes
      context.read<SettingsCubit>().loadSettings();
      await _loadSubtypes();
      await _loadRapidDoseInsulinNames();
    }
  }

  void _confirmDelete(
    BuildContext context,
    SettingsCubit cubit,
    PenConfig config,
    AppLocalizations l10n,
  ) {
    showDialog<void>(
      context: context,
      builder: (ctx) => AlertDialog(
        title: Text('${l10n.settingsPenConfigDelete}?'),
        content: Text(config.name),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx),
            child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
          ),
          TextButton(
            onPressed: () {
              cubit.removePenConfig(config.penId);
              Navigator.pop(ctx);
            },
            child: Text(l10n.settingsPenConfigDelete),
          ),
        ],
      ),
    );
  }

  /// ZÁSOBY: najdi odpovídající zásobu inzulínu (kind='insulin' + stejný
  /// rapid/long typ) a odečti 1 (consume). Popup „Náplň odečtena ze zásob →
  /// zbývá X → vystačí přibližně na Y dní". Když žádná taková zásoba není,
  /// tiše nic nedělá (výměna náplně proběhne i bez hlídané zásoby).
  ///
  /// 🔁 M60: volá se AŽ po úspěšném uložení pera (dřív hned po „Vyměnil
  /// jsem náplň“ v rozpracovaném formuláři). Žije na stránce, protože
  /// dialog pera se mezitím zavírá.
  ///
  /// ⭐ PA-P5 / V4-9: odečet nese klíč idempotence, který vzniká JEDNOU pro
  /// tuto výměnu náplně ([klic] = `null`). Když se nepovede (třeba ztracená
  /// odpověď — server už odečetl), SnackBar nabídne „Zkusit znovu" se
  /// STEJNÝM klíčem ⇒ server náplň podruhé neodečte.
  ///
  /// ⭐ PA-4 (U7-3, 15. 10. 2026, varianta B): „Zkusit znovu" dostane i
  /// [supplyId] zásoby z prvního pokusu ⇒ druhý pokus odečte STEJNOU zásobu
  /// se STEJNÝM klíčem. Dřív si retry znovu vybral první kandidátní zásobu —
  /// když se mezitím seznam zásob změnil, šel stejný klíč na jiné `id`
  /// ⇒ server 409 a odečet se neprovedl. ⛔ Dávka ani výpočet — jen zásoby.
  Future<void> _deductInsulinSupply(
    String insulinType, {
    String? klic,
    int? supplyId,
  }) async {
    if (!mounted) return;
    final messenger = ScaffoldMessenger.of(context);
    final l10n = AppLocalizations.of(context)!;
    final idempotencyKey = klic ?? novyKlicZasob('pen-refill');
    var odecitanaZasoba = supplyId;
    try {
      final repo = getIt<SuppliesRepository>();
      final id = odecitanaZasoba ??
          zasobaProOdecetNaplne(await repo.list(), insulinType);
      // žádná odpovídající zásoba → jen lokálně
      if (id == null) return;
      odecitanaZasoba = id;

      final updated = await repo.consume(id, idempotencyKey: idempotencyKey);
      // Zrcadli čerstvý stav pro background low-stock monitor (konzistentní
      // s obrazovkou Zásob).
      try {
        await SupplyMonitorService.saveMirror(await repo.list());
      } catch (_) {}
      if (!mounted) return;

      final qty = (updated['quantity'] as num?)?.toDouble() ?? 0;
      final daysLeft = (updated['days_left'] as num?)?.toDouble();
      await showDialog<void>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(l10n.insulinPensDeductedTitle),
          content: Text(_deductMessage(l10n, qty, daysLeft)),
          actions: [
            FilledButton(
              onPressed: () => Navigator.pop(ctx),
              child: Text(MaterialLocalizations.of(ctx).okButtonLabel),
            ),
          ],
        ),
      );
    } catch (e) {
      debugPrint('[Cartridge] supply deduct error: $e');
      if (!mounted) return;
      messenger.showSnackBar(
        SnackBar(
          content: Text(l10n.insulinPensDeductFailed),
          action: SnackBarAction(
            label: l10n.suppliesRetry,
            onPressed: () {
              if (!mounted) return;
              unawaited(
                _deductInsulinSupply(
                  insulinType,
                  klic: idempotencyKey,
                  supplyId: odecitanaZasoba,
                ),
              );
            },
          ),
        ),
      );
    }
  }

  /// Popup po odečtu náplně ze zásob. Skloňování „pero / pera / per" dle
  /// zaokrouhleného počtu řeší ARB plural (`insulinPensDeductMessage`).
  static String _deductMessage(
    AppLocalizations l10n,
    double qty,
    double? daysLeft,
  ) {
    // 🔢 N10 dotažení: desetinná čárka podle jazyka (jen zobrazení).
    final pens = qty == qty.roundToDouble()
        ? qty.toStringAsFixed(0)
        : mmolText(qty, l10n.localeName.split('_').first);
    final base = l10n.insulinPensDeductMessage(qty.round(), pens);
    if (daysLeft != null && daysLeft > 0) {
      return l10n.insulinPensDeductDaysLeft(base, daysLeft.floor());
    }
    return '$base.';
  }

  Future<void> _showEditDialog(
    BuildContext context,
    SettingsCubit cubit,
    PenConfig config,
    AppLocalizations l10n,
  ) async {
    // 💉 PROSTŘIK-AUTO (29. 9. 2026): nastavení prostřiku pera žije mimo
    // PenConfig (secure storage `pen_auto_prime`, klíč = sériové číslo).
    // Chyba čtení ⇒ dialog ukáže výchozí „vypnuto" a uloží se JEN při změně.
    var autoPrimeInitial = PenAutoPrimeSettings.off;
    try {
      autoPrimeInitial = await GetIt.instance<UserSettingsService>()
          .getPenAutoPrimeSettings(config.penId);
    } catch (e) {
      debugPrint('[PensPage] načtení nastavení prostřiku selhalo: $e');
    }
    if (!context.mounted) return;
    var autoPrime = autoPrimeInitial;
    final nameController = TextEditingController(text: config.name);
    var selectedType = config.insulinType;
    var selectedColor = config.color;
    // 🩺 Balík P: model pera (NovoPen 6 × Echo Plus), null = nevím.
    var selectedModel = config.model;
    // ⭐ B6: krok pera (null = podle modelu: Echo Plus 0,5, jinak 1,0).
    var selectedStep = config.doseStepU;
    final candidateInsulinNames = _candidateInsulinNames(config);
    // M26: výchozí = VLASTNÍ jméno pera; jména z historie jsou jen nabídka
    // (uživatel je musí vědomě vybrat v rozbalovátku).
    var selectedInsulinName = config.name;
    // M26: předvyplň typ JEN z tohoto pera (lokální config, pak serverové
    // mapování pod jeho jménem) — ⛔ nikdy z jiného pera / historie.
    var selectedSubtype = effectivePenSubtype(config, _penSubtypes);
    // I11: mutovatelný stav náplně pro tento dialog (uloží se na OK).
    final cartridge = PenCartridgeEditState(config);
    // M60: během ukládání je OK/Zrušit zablokované (jedno uložení).
    var saving = false;

    showDialog<void>(
      context: context,
      builder: (ctx) => StatefulBuilder(
        builder: (ctx, setDialogState) => AlertDialog(
          title: Text(config.name),
          content: SingleChildScrollView(
            child: Column(
              mainAxisSize: MainAxisSize.min,
              children: [
                TextField(
                  controller: nameController,
                  decoration: InputDecoration(
                    labelText: l10n.settingsPenConfigName,
                  ),
                ),
                const SizedBox(height: 16),
                Text(
                  '${l10n.settingsPenConfigPenId}: '
                  '${zobrazitelneIdPera(l10n, config.penId)}',
                  style: Theme.of(ctx).textTheme.bodySmall,
                ),
                const SizedBox(height: 16),
                // 🩺 Balík P: model pera.
                DropdownButtonFormField<String?>(
                  key: const ValueKey<String>('pen_edit_model'),
                  initialValue: selectedModel,
                  decoration: InputDecoration(
                    labelText: l10n.penReadModelLabel,
                    border: const OutlineInputBorder(),
                    contentPadding: const EdgeInsets.symmetric(
                      horizontal: 12,
                      vertical: 10,
                    ),
                  ),
                  isExpanded: true,
                  items: [
                    DropdownMenuItem<String?>(
                      value: null,
                      child: Text(l10n.penReadModelUnknown),
                    ),
                    for (final m in const [PenModel.novoPen6, PenModel.echoPlus])
                      DropdownMenuItem<String?>(
                        value: m,
                        child: Text(PenModel.displayName(m)),
                      ),
                  ],
                  onChanged: (v) => setDialogState(() => selectedModel = v),
                ),
                if (selectedModel == PenModel.echoPlus) ...[
                  const SizedBox(height: 6),
                  Text(
                    l10n.penReadEchoPlusWarning,
                    style: Theme.of(ctx).textTheme.bodySmall,
                  ),
                ],
                const SizedBox(height: 16),
                SegmentedButton<String>(
                  segments: [
                    ButtonSegment(
                      value: 'rapid',
                      label: Text(l10n.settingsPenConfigTypeRapid),
                      icon: const Icon(Icons.flash_on),
                    ),
                    ButtonSegment(
                      value: 'long',
                      label: Text(l10n.settingsPenConfigTypeLong),
                      icon: const Icon(Icons.nights_stay),
                    ),
                  ],
                  selected: {selectedType},
                  onSelectionChanged: (v) =>
                      setDialogState(() => selectedType = v.first),
                ),
                // M236b: Subtype dropdown — pouze pro rapid pera
                if (selectedType == 'rapid') ...[
                  const SizedBox(height: 16),
                  DropdownButtonFormField<String>(
                    initialValue: selectedInsulinName,
                    decoration: InputDecoration(
                      labelText: l10n.insulinPensDoseNameForIob,
                      border: const OutlineInputBorder(),
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                    ),
                    isExpanded: true,
                    items: candidateInsulinNames
                        .map(
                          (name) => DropdownMenuItem<String>(
                            value: name,
                            child: Text(
                              name,
                              overflow: TextOverflow.ellipsis,
                            ),
                          ),
                        )
                        .toList(),
                    onChanged: (v) {
                      if (v == null) return;
                      setDialogState(() {
                        selectedInsulinName = v;
                        // M26: vlastní jméno pera ⇒ typ tohoto pera; jiné
                        // jméno z historie = vědomě vybraná nabídka.
                        selectedSubtype = v == config.name
                            ? effectivePenSubtype(config, _penSubtypes)
                            : _penSubtypes[v];
                      });
                    },
                  ),
                  const SizedBox(height: 12),
                  DropdownButtonFormField<String>(
                    initialValue: selectedSubtype,
                    decoration: InputDecoration(
                      labelText: l10n.insulinPensSubtypeLabel,
                      border: const OutlineInputBorder(),
                      contentPadding: const EdgeInsets.symmetric(
                        horizontal: 12,
                        vertical: 10,
                      ),
                    ),
                    isExpanded: true,
                    items: [
                      DropdownMenuItem<String>(
                        value: null,
                        child: Text(
                          l10n.insulinPensSubtypeUnset,
                          style: TextStyle(color: context.gb.text3),
                        ),
                      ),
                      ..._kSubtypeOptions.map(
                        (s) => DropdownMenuItem<String>(
                          value: s.value,
                          child: Text(
                            s.label,
                            style: const TextStyle(fontSize: 13),
                            overflow: TextOverflow.ellipsis,
                          ),
                        ),
                      ),
                    ],
                    onChanged: (v) => setDialogState(() => selectedSubtype = v),
                  ),
                  // ⭐ B6 (medicínský audit 2026-10): krok pera pro řádek
                  // „Na pero" u návrhu dávky. ⛔ Výpočet dávky nemění.
                  const SizedBox(height: 12),
                  Text(
                    l10n.penKrokLabel,
                    style: Theme.of(ctx).textTheme.labelLarge,
                  ),
                  const SizedBox(height: 6),
                  SegmentedButton<double>(
                    key: const ValueKey<String>('pen_edit_krok'),
                    segments: const [
                      ButtonSegment(value: 0.5, label: Text('0,5 U')),
                      ButtonSegment(value: 1.0, label: Text('1 U')),
                    ],
                    selected: {
                      (selectedStep == kKrokPeraEchoPlusU ||
                              selectedStep == kKrokPeraVychoziU)
                          ? selectedStep!
                          : (selectedModel == PenModel.echoPlus
                              ? kKrokPeraEchoPlusU
                              : kKrokPeraVychoziU),
                    },
                    onSelectionChanged: (v) =>
                        setDialogState(() => selectedStep = v.first),
                  ),
                  const SizedBox(height: 4),
                  Text(
                    l10n.penKrokPopis,
                    style: Theme.of(ctx).textTheme.bodySmall,
                  ),
                  const SizedBox(height: 6),
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: context.gb.infoBg,
                      borderRadius: BorderRadius.circular(6),
                      border: Border(
                        left: BorderSide(color: context.gb.infoLine, width: 3),
                      ),
                    ),
                    child: Text(
                      l10n.insulinPensSubtypeInfo,
                      style: TextStyle(
                        fontSize: 11,
                        color: context.gb.infoText,
                      ),
                    ),
                  ),
                ],
                const SizedBox(height: 16),
                // M94: Pen color selector
                // AUDIT-FIX 2026-06 v2: edit dialog přepnut na sdílený
                // PenColorSelector (stejný vzhled jako wizard) místo smazané
                // privátní kopie _PenColorSelector (audit §5.2 bod 1).
                PenColorSelector(
                  selected: selectedColor,
                  onChanged: (v) => setDialogState(() => selectedColor = v),
                ),
                const SizedBox(height: 16),
                const Divider(),
                // I11: sekce „Zbývající inzulín".
                PenCartridgeSection(
                  penId: config.penId,
                  insulinType: selectedType,
                  state: cartridge,
                  onChanged: () => setDialogState(() {}),
                ),
                const SizedBox(height: 8),
                const Divider(),
                // I15: sekce „Jehla".
                _NeedleSection(
                  penId: config.penId,
                  state: cartridge,
                  onChanged: () => setDialogState(() {}),
                ),
                const SizedBox(height: 8),
                const Divider(),
                // 💉 PROSTŘIK-AUTO: „Automaticky rozpoznat prostřik".
                PenAutoPrimeSection(
                  value: autoPrime,
                  onChanged: (v) => setDialogState(() => autoPrime = v),
                ),
              ],
            ),
          ),
          actions: [
            TextButton(
              // M60: „Zrušit“ ⇒ rozpracovaná výměna náplně se zahodí
              // (nic se neodečetlo ze zásob, nic se neresetovalo).
              onPressed: saving ? null : () => Navigator.pop(ctx),
              child: Text(MaterialLocalizations.of(ctx).cancelButtonLabel),
            ),
            FilledButton(
              // AUDIT-FIX 2026-06 v6 (E14): dialog se ⛔ NEČEKÁ na síť —
              // backend upsert/delete subtypu běží unawaited na pozadí (mají
              // vlastní snackbar potvrzení/chyby). Čeká se jen na LOKÁLNÍ
              // zápis pera (M60: odečet ze zásob až po úspěšném uložení).
              onPressed: saving
                  ? null
                  : () async {
                final name = nameController.text.trim();
                if (name.isNotEmpty) {
                  // Update pen config name/type/color (lokální).
                  // I11: explicitní konstruktor (zachová null subtyp pro
                  // long pera) + přenese stav náplně z dialogu.
                  final updatedPen = PenConfig(
                    penId: config.penId,
                    name: name,
                    insulinType: selectedType,
                    color: selectedColor,
                    insulinSubtype:
                        selectedType == 'rapid' ? selectedSubtype : null,
                    trackingEnabled: cartridge.trackingEnabled,
                    cartridgeFullU: cartridge.fullU,
                    cartridgeRemainingU: cartridge.remainingU,
                    lowThresholdU: cartridge.thresholdU,
                    cartridgeChangedAt: cartridge.changedAt,
                    // I15: stav jehly z dialogu.
                    needleTrackingEnabled: cartridge.needleTrackingEnabled,
                    needleInjectionCount: cartridge.needleCount,
                    needleMaxInjections: cartridge.needleMax,
                    needleChangedAt: cartridge.needleChangedAt,
                    // 🩺 Balík P: model se v dialogu ⛔ nesmí ztratit.
                    model: selectedModel,
                    modelRaw: config.modelRaw,
                    // ⭐ B6: krok pera se v dialogu ⛔ nesmí ztratit.
                    doseStepU: selectedStep,
                  );
                  // ⭐ M60 + M55 (V2a-M4 25. 9. 2026): nejdřív ULOŽIT pero;
                  // teprve po úspěchu důsledky výměny náplně (dluh staré
                  // náplně pryč, odečet ze zásob). Dřív se ze zásob odečítalo
                  // hned po „Vyměnil jsem náplň“ — i když pak přišlo Zrušit.
                  setDialogState(() => saving = true);
                  final ok = await commitPenEdit(
                    updatedPen: updatedPen,
                    // ⭐ V4-A / O45 (PREDAT V2a-6): dluh staré náplně pryč
                    // i po „Upravit zbývající" (ručně zadaný zůstatek = nová
                    // pravda). Odečet ze zásob níž dál JEN při výměně.
                    cartridgeReplaced: cartridge.nulovatDluhPoUlozeni,
                    savePen: cubit.updatePenConfig,
                    onCartridgeReplaced:
                        GetIt.instance<InsulinCartridgeService>()
                            .onCartridgeReplacedInUi,
                  );
                  if (!ok) {
                    if (ctx.mounted) {
                      setDialogState(() => saving = false);
                      ScaffoldMessenger.maybeOf(ctx)?.showSnackBar(
                        SnackBar(
                          content: Text(l10n.insulinPensSaveFailed),
                        ),
                      );
                    }
                    return;
                  }
                  // 💉 PROSTŘIK-AUTO: uložit jen při změně (nepovedené
                  // načtení nesmí výchozím „vypnuto" přepsat uložené).
                  if (autoPrime != autoPrimeInitial) {
                    try {
                      await GetIt.instance<UserSettingsService>()
                          .setPenAutoPrimeSettings(config.penId, autoPrime);
                    } catch (e) {
                      debugPrint('[PensPage] uložení prostřiku selhalo: $e');
                      if (ctx.mounted) {
                        ScaffoldMessenger.maybeOf(ctx)?.showSnackBar(
                          SnackBar(
                            content: Text(l10n.insulinPensSaveFailed),
                          ),
                        );
                      }
                    }
                  }
                  // I11: po změně prahu/zapnutí přepočítej upozornění.
                  // Nad prahem (nebo vyp. hlídání) → reset cooldown/snooze
                  // + zruš pending notifikaci; pod prahem → vyhodnoť.
                  final reminder =
                      GetIt.instance<InsulinCartridgeReminderService>();
                  final rem = updatedPen.cartridgeRemainingU;
                  final thr = updatedPen.lowThresholdU ??
                      InsulinCartridgeService.defaultThresholdU;
                  if (updatedPen.trackingEnabled &&
                      rem != null &&
                      rem <= thr) {
                    reminder.evaluateAfterDose(updatedPen);
                  } else {
                    reminder.resetForPen(config.penId);
                  }
                  // I15: stejně přepočítej upozornění jehly.
                  final needleMax = updatedPen.needleMaxInjections ??
                      InsulinCartridgeService.defaultNeedleMaxInjections;
                  if (updatedPen.needleTrackingEnabled &&
                      updatedPen.needleInjectionCount >= needleMax) {
                    reminder.evaluateNeedleAfterDose(updatedPen);
                  } else {
                    reminder.resetNeedleForPen(config.penId);
                  }
                  final subtypeKey = selectedInsulinName == config.name
                      ? name
                      : selectedInsulinName;
                  // M236b: Upsert/delete subtype mapping (fire-and-forget).
                  if (selectedType == 'rapid' && selectedSubtype != null) {
                    _upsertSubtype(subtypeKey, selectedSubtype!);
                    if (name != config.name && subtypeKey != config.name) {
                      _deleteSubtype(config.name);
                    }
                  } else if (selectedType != 'rapid' ||
                      selectedSubtype == null) {
                    _deleteSubtype(subtypeKey);
                    // Also remove old name key if pen was renamed
                    if (name != config.name && subtypeKey != config.name) {
                      _deleteSubtype(config.name);
                    }
                  }
                  // ZÁSOBY (M60): výměna náplně = spotřeba 1 náplně ze zásob
                  // — AŽ po uloženém peru a jen jednou. Běží na stránce
                  // (dialog se zavírá), popup ukáže stránka.
                  if (cartridge.replacedInDraft) {
                    unawaited(_deductInsulinSupply(selectedType));
                  }
                }
                if (ctx.mounted) Navigator.pop(ctx);
              },
              child: Text(MaterialLocalizations.of(ctx).okButtonLabel),
            ),
          ],
        ),
      ),
    ).then((_) {
      // AUDIT-FIX 2026-07 (3.5): dispose po zavření dialogu — dřív
      // controller unikal při každém otevření editu pera. Dispose během
      // exit animace je bezpečný: OK handler čte .text PŘED popem a
      // removeListener po dispose ChangeNotifier explicitně povoluje.
      nameController.dispose();
    });
  }

  // AUDIT-FIX 2026-06 v2: odstraněn mrtvý _showAddDialog (nikde nevolaný,
  // jiný vzhled, chyběl subtyp inzulínu — „druhá správa per") a duplicitní
  // privátní _PenColorSelector (165 ř. kopie sdíleného PenColorSelector).
  // Přidávání pera jde výhradně přes AddPenWizardPage, barvu řeší sdílený
  // PenColorSelector (audit §5.2 bod 1).
}

// ── I11: Stav náplně editovaný v dialogu pera ──────────────────────────
class PenCartridgeEditState {
  PenCartridgeEditState(PenConfig config)
      : trackingEnabled = config.trackingEnabled,
        fullU = config.cartridgeFullU,
        remainingU = config.cartridgeRemainingU,
        thresholdU = config.lowThresholdU ??
            InsulinCartridgeService.defaultThresholdU,
        changedAt = config.cartridgeChangedAt,
        // I15: stav jehly.
        needleTrackingEnabled = config.needleTrackingEnabled,
        needleCount = config.needleInjectionCount,
        needleMax = config.needleMaxInjections ??
            InsulinCartridgeService.defaultNeedleMaxInjections,
        needleChangedAt = config.needleChangedAt;

  bool trackingEnabled;
  double? fullU;
  double? remainingU;
  double? thresholdU;
  DateTime? changedAt;

  // I15: jehla.
  bool needleTrackingEnabled;
  int needleCount;
  int needleMax;
  DateTime? needleChangedAt;

  /// M60: v rozpracovaném formuláři proběhla „Vyměnil jsem náplň“. Důsledky
  /// (dluh, připomínka, zásoby) až po úspěšném Uložit ([commitPenEdit]).
  bool replacedInDraft = false;

  /// ⭐ V4-A / O45 (PREDAT V2a-6): v rozpracovaném formuláři proběhla ruční
  /// korekce „Upravit zbývající".
  bool remainingCorrectedInDraft = false;

  /// ⭐ O45: po úspěšném Uložit vynulovat dluh odečtu (`pen_pending_deduct`)?
  /// Ano po výměně náplně (M55) i po ruční korekci zůstatku — jinak by další
  /// sken pera odečetl dluh STARÉ náplně i z ručně opravené hodnoty
  /// (dluh 8 U, oprava na 120 U, sken bez nových dávek ⇒ 112 U).
  bool get nulovatDluhPoUlozeni => replacedInDraft || remainingCorrectedInDraft;

  /// ⭐ V4-OPRAVY (revize V4, nález 9): „Upravit zbývající" → OK. Za ruční
  /// korekci (⇒ vynulovat dluh) se počítá jen SKUTEČNÁ změna hodnoty. Dřív
  /// i OK s nezměněným číslem nastavilo [remainingCorrectedInDraft] a dluh
  /// `pen_pending_deduct` se vynuloval bez korekce (další sken by pak starý
  /// dluh neodečetl ⇒ odhad náplně vyšší, než je). Týká se jen odhadu
  /// náplně, ⛔ ne výpočtu dávky.
  void opravitZbyvajici(double hodnota) {
    final nova = hodnota.clamp(0.0, double.infinity);
    if (nova != remainingU) remainingCorrectedInDraft = true;
    remainingU = nova;
  }
}

/// I11: Sekce „Zbývající inzulín" v edit dialogu pera.
///
/// Veřejná kvůli widget testu M60 (výměna náplně jen v rozpracovaném
/// formuláři — `profil_pera_vstupy_2026_09_25_test.dart`).
class PenCartridgeSection extends StatefulWidget {
  const PenCartridgeSection({
    super.key,
    required this.penId,
    required this.insulinType,
    required this.state,
    required this.onChanged,
  });

  final String penId;
  final String insulinType;
  final PenCartridgeEditState state;
  final VoidCallback onChanged;

  @override
  State<PenCartridgeSection> createState() => _PenCartridgeSectionState();
}

class _PenCartridgeSectionState extends State<PenCartridgeSection> {
  double _avgDose = 0;
  double _avgDaily = 0;
  double _recommend = 0; // 0 = málo dat → „Doporučit" disabled

  @override
  void initState() {
    super.initState();
    _loadStats();
  }

  @override
  void didUpdateWidget(covariant PenCartridgeSection oldWidget) {
    super.didUpdateWidget(oldWidget);
    if (oldWidget.insulinType != widget.insulinType) {
      _loadStats();
    }
  }

  Future<void> _loadStats() async {
    try {
      final svc = GetIt.instance<InsulinCartridgeService>();
      final avgDose = await svc.averageDoseU(widget.insulinType);
      final avgDaily = await svc.averageDailyU(widget.insulinType);
      final rec = await svc.recommendThresholdU(widget.insulinType);
      if (mounted) {
        setState(() {
          _avgDose = avgDose;
          _avgDaily = avgDaily;
          _recommend = rec;
        });
      }
    } catch (e) {
      debugPrint('[Cartridge] stats load error: $e');
    }
  }

  String _projection(AppLocalizations l10n, double u) {
    final parts = <String>[];
    if (_avgDose > 0) {
      parts.add(l10n.insulinPensProjectionDoses((u / _avgDose).floor()));
    }
    if (_avgDaily > 0) {
      parts.add(l10n.insulinPensProjectionDays((u / _avgDaily).floor()));
    }
    return parts.join(' · ');
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final st = widget.state;
    final full = st.fullU ?? InsulinCartridgeService.defaultCartridgeU;
    final remaining = st.remainingU ?? full;
    final threshold =
        st.thresholdU ?? InsulinCartridgeService.defaultThresholdU;
    final ratio = full > 0 ? (remaining / full).clamp(0.0, 1.0) : 0.0;
    final barColor = remaining <= threshold / 2
        ? SemanticColors.naplnDochazi
        : remaining <= threshold
            ? SemanticColors.naplnNizka
            : SemanticColors.naplnOk;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          title: Text(l10n.addPenCartridgeTracking),
          value: st.trackingEnabled,
          onChanged: (v) {
            setState(() {
              st.trackingEnabled = v;
              if (v) {
                st.fullU ??= InsulinCartridgeService.defaultCartridgeU;
                st.remainingU ??= st.fullU;
                st.thresholdU ??=
                    InsulinCartridgeService.defaultThresholdU;
              }
            });
            widget.onChanged();
          },
        ),
        if (!st.trackingEnabled)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              l10n.insulinPensTrackingOffHint,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
          )
        else ...[
          const SizedBox(height: 4),
          ClipRRect(
            borderRadius: BorderRadius.circular(6),
            child: LinearProgressIndicator(
              value: ratio,
              minHeight: 10,
              backgroundColor: theme.colorScheme.surfaceContainerHighest,
              valueColor: AlwaysStoppedAnimation<Color>(barColor),
            ),
          ),
          const SizedBox(height: 6),
          Text(
            l10n.insulinPensRemaining(
              remaining.toStringAsFixed(0),
              full.toStringAsFixed(0),
            ),
            style: theme.textTheme.bodyMedium
                ?.copyWith(fontWeight: FontWeight.bold),
          ),
          if (_projection(l10n, remaining).isNotEmpty)
            Text(
              _projection(l10n, remaining),
              style: theme.textTheme.bodySmall,
            ),
          const SizedBox(height: 12),
          Row(
            children: [
              Text(l10n.insulinPensAlertAt),
              Expanded(
                child: Text(
                  '${threshold.toStringAsFixed(0)} U',
                  style: const TextStyle(fontWeight: FontWeight.bold),
                ),
              ),
              TextButton(
                onPressed: _recommend > 0
                    ? () {
                        setState(() => st.thresholdU = _recommend);
                        widget.onChanged();
                      }
                    : null,
                child: Text(l10n.addPenRecommend),
              ),
            ],
          ),
          Slider(
            value: threshold.clamp(0.0, full),
            max: full,
            divisions: full >= 10 ? (full ~/ 10) : null,
            label: '${threshold.toStringAsFixed(0)} U',
            onChanged: (v) {
              setState(() => st.thresholdU = v.roundToDouble());
              widget.onChanged();
            },
          ),
          if (_projection(l10n, threshold).isNotEmpty)
            Text(
              l10n.insulinPensThresholdProjection(_projection(l10n, threshold)),
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
          const SizedBox(height: 12),
          Wrap(
            spacing: 8,
            runSpacing: 4,
            children: [
              OutlinedButton.icon(
                icon: const Icon(Icons.swap_horiz, size: 18),
                label: Text(l10n.insulinPensCartridgeChanged),
                onPressed: _onChangeCartridge,
              ),
              OutlinedButton.icon(
                icon: const Icon(Icons.edit, size: 18),
                label: Text(l10n.insulinPensCorrectRemaining),
                onPressed: _onCorrectRemaining,
              ),
            ],
          ),
          if (st.changedAt != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                l10n.insulinPensLastChange(
                  '${st.changedAt!.day}.'
                  '${st.changedAt!.month}.${st.changedAt!.year}',
                ),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
                ),
              ),
            ),
        ],
      ],
    );
  }

  Future<void> _onChangeCartridge() async {
    final l10n = AppLocalizations.of(context)!;
    final st = widget.state;
    // AUDIT-FIX 2026-07 (3.5): TextEditingController vlastní _UnitInputDialog
    // (StatefulWidget s dispose) — dřív tu vznikal controller bez dispose
    // při každém otevření dialogu (leak).
    final result = await showDialog<double>(
      context: context,
      builder: (ctx) => _UnitInputDialog(
        title: l10n.insulinPensChangeCartridgeTitle,
        label: l10n.insulinPensCartridgeVolume,
        initialValue: st.fullU ?? InsulinCartridgeService.defaultCartridgeU,
      ),
    );
    if (result == null || result <= 0) return;
    if (!mounted) return;
    // 🔁 M60 (V2a-M4 25. 9. 2026): tady se mění JEN rozpracovaný formulář.
    // Dřív se hned resetovala připomínka a ze zásob se odečetla náplň
    // (`repo.consume`) — ještě před „Uložit“; po „Zrušit“ zůstal odečet
    // ze zásob, ale pero se neuložilo. Důsledky výměny (dluh staré náplně,
    // připomínka, odečet ze zásob) teď dělá až úspěšné Uložit
    // ([commitPenEdit]).
    setState(() {
      st.trackingEnabled = true;
      st.fullU = result;
      st.remainingU = result;
      st.changedAt = DateTime.now();
      st.replacedInDraft = true;
    });
    widget.onChanged();
  }

  Future<void> _onCorrectRemaining() async {
    final l10n = AppLocalizations.of(context)!;
    final st = widget.state;
    final full = st.fullU ?? InsulinCartridgeService.defaultCartridgeU;
    // AUDIT-FIX 2026-07 (3.5): controller vlastní _UnitInputDialog (dispose).
    final result = await showDialog<double>(
      context: context,
      builder: (ctx) => _UnitInputDialog(
        title: l10n.insulinPensCorrectRemaining,
        label: l10n.insulinPensRemainingInsulin,
        initialValue: st.remainingU ?? full,
      ),
    );
    if (result == null || result < 0) return;
    if (!mounted) return;
    setState(() {
      // O45: dluh vynulovat po Uložit — V4-OPRAVY: jen při změně hodnoty.
      st.opravitZbyvajici(result);
    });
    widget.onChanged();
  }
}

/// AUDIT-FIX 2026-07 (3.5): sdílený číselný dialog (výměna náplně / korekce
/// zbývajícího inzulínu). Jako StatefulWidget VLASTNÍ svůj
/// TextEditingController a disponuje ho v dispose() — tj. přesně při
/// unmountu dialogu (po exit animaci). Robustnější než dispose po
/// showDialog().then(): nikdy nesáhne na controller, který ještě používá
/// živý TextField. Vrací zadanou hodnotu přes Navigator.pop(ctx, v),
/// null = zrušeno.
class _UnitInputDialog extends StatefulWidget {
  const _UnitInputDialog({
    required this.title,
    required this.label,
    required this.initialValue,
  });

  final String title;
  final String label;
  final double initialValue;

  @override
  State<_UnitInputDialog> createState() => _UnitInputDialogState();
}

class _UnitInputDialogState extends State<_UnitInputDialog> {
  late final TextEditingController _ctrl;

  @override
  void initState() {
    super.initState();
    _ctrl = TextEditingController(
      text: widget.initialValue.toStringAsFixed(0),
    );
  }

  @override
  void dispose() {
    _ctrl.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return AlertDialog(
      title: Text(widget.title),
      content: TextField(
        controller: _ctrl,
        keyboardType: TextInputType.number,
        decoration: InputDecoration(
          labelText: widget.label,
          suffixText: 'U',
        ),
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.pop(context),
          child: Text(MaterialLocalizations.of(context).cancelButtonLabel),
        ),
        FilledButton(
          onPressed: () {
            final v = double.tryParse(_ctrl.text.replaceAll(',', '.'));
            Navigator.pop(context, v);
          },
          child: Text(MaterialLocalizations.of(context).okButtonLabel),
        ),
      ],
    );
  }
}

/// I11: Kompaktní badge zbývajícího inzulínu v seznamu per.
class _CartridgeBadge extends StatefulWidget {
  const _CartridgeBadge({required this.config});
  final PenConfig config;

  @override
  State<_CartridgeBadge> createState() => _CartridgeBadgeState();
}

class _CartridgeBadgeState extends State<_CartridgeBadge> {
  double _avgDaily = 0;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final svc = GetIt.instance<InsulinCartridgeService>();
      final avg = await svc.averageDailyU(widget.config.insulinType);
      if (mounted) setState(() => _avgDaily = avg);
    } catch (_) {
      // tichá chyba — badge se zobrazí bez „dní".
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final c = widget.config;
    final remaining = c.cartridgeRemainingU ?? 0;
    final threshold =
        c.lowThresholdU ?? InsulinCartridgeService.defaultThresholdU;
    final color = remaining <= threshold / 2
        ? SemanticColors.naplnDochazi
        : remaining <= threshold
            ? SemanticColors.naplnNizka
            : SemanticColors.naplnOk;
    final daysTxt = _avgDaily > 0
        ? ' ${l10n.insulinPensBadgeDays((remaining / _avgDaily).floor())}'
        : '';
    return Padding(
      padding: const EdgeInsets.only(top: 2),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          Icon(Icons.local_drink, size: 14, color: color),
          const SizedBox(width: 4),
          Text(
            '${remaining.toStringAsFixed(0)} U$daysTxt',
            style: theme.textTheme.bodySmall?.copyWith(
              color: color,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

// ── I15: Sekce „Jehla" v edit dialogu pera ─────────────────────────────
/// Drobná, kompaktní sekce: switch hlídání, počet vpichů / limit (oranžová
/// při dosažení limitu), stepper limitu, tlačítko „Vyměnil jsem jehlu".
class _NeedleSection extends StatefulWidget {
  const _NeedleSection({
    required this.penId,
    required this.state,
    required this.onChanged,
  });

  final String penId;
  final PenCartridgeEditState state;
  final VoidCallback onChanged;

  @override
  State<_NeedleSection> createState() => _NeedleSectionState();
}

class _NeedleSectionState extends State<_NeedleSection> {
  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final st = widget.state;
    final atLimit = st.needleCount >= st.needleMax;
    final countColor = atLimit ? SemanticColors.jehlaVymenit : null;

    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        SwitchListTile(
          contentPadding: EdgeInsets.zero,
          secondary: const Text('🪡', style: TextStyle(fontSize: 20)),
          title: Text(l10n.insulinPensNeedleTracking),
          value: st.needleTrackingEnabled,
          onChanged: (v) {
            setState(() {
              st.needleTrackingEnabled = v;
              if (v && st.needleChangedAt == null) {
                // Zapnutí bez historie → ber to jako čerstvou jehlu.
                st.needleChangedAt = DateTime.now();
              }
            });
            widget.onChanged();
          },
        ),
        if (!st.needleTrackingEnabled)
          Padding(
            padding: const EdgeInsets.only(bottom: 8),
            child: Text(
              l10n.insulinPensNeedleOffHint,
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
          )
        else ...[
          const SizedBox(height: 4),
          Row(
            children: [
              Text(l10n.insulinPensNeedleCount),
              Text(
                '${st.needleCount} / ${st.needleMax}',
                style: theme.textTheme.bodyMedium?.copyWith(
                  fontWeight: FontWeight.bold,
                  color: countColor,
                ),
              ),
              if (atLimit) ...[
                const SizedBox(width: 6),
                const Icon(Icons.warning_amber_rounded,
                    size: 16, color: SemanticColors.jehlaVymenit,),
              ],
            ],
          ),
          const SizedBox(height: 8),
          Row(
            children: [
              Text(l10n.insulinPensNeedleChangeAfter),
              IconButton(
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.remove_circle_outline),
                onPressed: st.needleMax > 1
                    ? () {
                        setState(() => st.needleMax -= 1);
                        widget.onChanged();
                      }
                    : null,
              ),
              Text(
                '${st.needleMax}',
                style: const TextStyle(fontWeight: FontWeight.bold),
              ),
              IconButton(
                visualDensity: VisualDensity.compact,
                icon: const Icon(Icons.add_circle_outline),
                onPressed: st.needleMax < 30
                    ? () {
                        setState(() => st.needleMax += 1);
                        widget.onChanged();
                      }
                    : null,
              ),
              Text(l10n.insulinPensNeedleInjections),
            ],
          ),
          const SizedBox(height: 8),
          OutlinedButton.icon(
            icon: const Icon(Icons.change_circle_outlined, size: 18),
            label: Text(l10n.insulinPensNeedleChanged),
            onPressed: _onChangeNeedle,
          ),
          if (st.needleChangedAt != null)
            Padding(
              padding: const EdgeInsets.only(top: 6),
              child: Text(
                l10n.insulinPensLastChange(
                  '${st.needleChangedAt!.day}.'
                  '${st.needleChangedAt!.month}.${st.needleChangedAt!.year}',
                ),
                style: theme.textTheme.bodySmall?.copyWith(
                  color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
                ),
              ),
            ),
        ],
      ],
    );
  }

  Future<void> _onChangeNeedle() async {
    final st = widget.state;
    setState(() {
      st.needleTrackingEnabled = true;
      st.needleCount = 0;
      st.needleChangedAt = DateTime.now();
    });
    widget.onChanged();
    // I15: zruš pending notifikaci jehly tohoto pera.
    try {
      await GetIt.instance<InsulinCartridgeReminderService>()
          .resetNeedleForPen(widget.penId);
    } catch (e) {
      debugPrint('[Needle] reset error: $e');
    }
  }
}

/// I15: Kompaktní badge jehly v seznamu per („🪡 count/max").
class _NeedleBadge extends StatelessWidget {
  const _NeedleBadge({required this.config});
  final PenConfig config;

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final count = config.needleInjectionCount;
    final max = config.needleMaxInjections ??
        InsulinCartridgeService.defaultNeedleMaxInjections;
    final atLimit = count >= max;
    final color = atLimit ? SemanticColors.jehlaVymenit : theme.colorScheme.onSurface;
    return Padding(
      padding: const EdgeInsets.only(top: 2),
      child: Row(
        mainAxisSize: MainAxisSize.min,
        children: [
          const Text('🪡', style: TextStyle(fontSize: 12)),
          const SizedBox(width: 4),
          Text(
            '$count/$max',
            style: theme.textTheme.bodySmall?.copyWith(
              color: color,
              fontWeight: FontWeight.w600,
            ),
          ),
        ],
      ),
    );
  }
}

/// 🩺 Balík P (incident 29. 9. 2026, DK11): otevřené „dávky neznámé
/// velikosti" z pera — viditelně, s možností doplnit jednotky (ruční zápis
/// s časem z pera) nebo označit „Nebyla to dávka". ⛔ Nepočítají se jako 0 U.
class PenUnknownDosesCard extends StatefulWidget {
  const PenUnknownDosesCard({super.key, required this.pens, this.store});

  final List<PenConfig> pens;

  /// Pro testy; null = výchozí úložiště.
  final PenUnknownDoseStore? store;

  @override
  State<PenUnknownDosesCard> createState() => _PenUnknownDosesCardState();
}

class _PenUnknownDosesCardState extends State<PenUnknownDosesCard> {
  late final PenUnknownDoseStore _store =
      widget.store ?? PenUnknownDoseStore();
  List<PenUnknownDose> _open = const <PenUnknownDose>[];

  @override
  void initState() {
    super.initState();
    unawaited(_reload());
  }

  Future<void> _reload() async {
    final list = await _store.open();
    if (mounted) setState(() => _open = list);
  }

  String _penName(String serial) {
    for (final p in widget.pens) {
      if (p.penId == serial) return p.name;
    }
    return serial;
  }

  String _when(DateTime t) {
    final l = t.toLocal();
    String two(int n) => n.toString().padLeft(2, '0');
    return '${l.day}.${l.month}. ${two(l.hour)}:${two(l.minute)}';
  }

  Future<void> _fill(PenUnknownDose d) async {
    await Navigator.of(context).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => InsulinEntryPage(
          initialTime: d.timestamp,
          unknownDoseId: d.id,
          unknownDoseStore: _store,
        ),
      ),
    );
    await _reload();
  }

  Future<void> _dismiss(PenUnknownDose d) async {
    await _store.markDismissed(d.id);
    await _reload();
  }

  @override
  Widget build(BuildContext context) {
    if (_open.isEmpty) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    return Card(
      key: const ValueKey<String>('pen_unknown_doses_card'),
      color: theme.colorScheme.tertiaryContainer,
      margin: const EdgeInsets.only(bottom: 16),
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              '${l10n.penReadUnknownSectionTitle} (${_open.length})',
              style: theme.textTheme.titleSmall,
            ),
            const SizedBox(height: 4),
            Text(l10n.penReadUnknownBody, style: theme.textTheme.bodySmall),
            for (final d in _open)
              Row(
                children: [
                  Expanded(
                    child: Text(
                      '${_penName(d.penSerial)} · '
                      '${l10n.penReadUnknownItem(_when(d.timestamp))}',
                      style: theme.textTheme.bodyMedium,
                    ),
                  ),
                  TextButton(
                    key: ValueKey<String>('pen_unknown_card_fill_${d.id}'),
                    onPressed: () => _fill(d),
                    child: Text(l10n.penReadUnknownFill),
                  ),
                  TextButton(
                    key: ValueKey<String>('pen_unknown_card_dismiss_${d.id}'),
                    onPressed: () => _dismiss(d),
                    child: Text(l10n.penReadUnknownDismiss),
                  ),
                ],
              ),
          ],
        ),
      ),
    );
  }
}
