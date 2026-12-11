import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// ⭐ „Jsou prahy alarmů opravdu tvoje?" — řádek, který se přizná, že to appka
/// neví (2026-09-02).
///
/// ## Proč to existuje
///
/// Nastavení se po odinstalaci NEPŘENÁŠÍ (`allowBackup=false`), takže po
/// přeinstalaci je jedinou cestou zpátky `AppSettingsSyncService.pull()`.
/// Ten je ZÁMĚRNĚ fail-open: když selže, průvodce i přihlášení jedou dál —
/// ⛔ ale do 2026-09-02 to nikde neřekl. Uživatel s prahem rychlého poklesu
/// 0,1 mmol/L/min dostal potichu 0,2, tedy MÉNĚ varování, než si nastavil,
/// a v Nastavení viděl „0,2" jako by to bylo jeho číslo.
///
/// ## Co se tu zobrazuje
///
/// Tři stavy, ⛔ nikdy ne dva:
///   * `ok` → **nic** (žádný banner, žádný šum),
///   * `problem` → stahování selhalo a prahy můžou být výchozí,
///   * `unknown` → ještě se to nezkusilo (čerstvá instalace, nepřihlášen).
///
/// ⛔ Tohle NENÍ alarm ani dialog — je to řádek. Nic neblokuje.
class SettingsRestoreStatusBanner extends StatefulWidget {
  const SettingsRestoreStatusBanner({super.key, this.dense = false});

  /// Kompaktní varianta pro vnořené karty (Nastavení → monitoring).
  final bool dense;

  @override
  State<SettingsRestoreStatusBanner> createState() =>
      _SettingsRestoreStatusBannerState();
}

class _SettingsRestoreStatusBannerState
    extends State<SettingsRestoreStatusBanner> {
  AppSettingsRestoreStatus? _status;
  bool _retrying = false;

  @override
  void initState() {
    super.initState();
    _load();
  }

  Future<void> _load() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.reload();
      final status = AppSettingsSyncService.readStatus(prefs);
      if (mounted) setState(() => _status = status);
    } catch (e) {
      debugPrint('[RestoreStatus] čtení stavu selhalo: $e');
    }
  }

  Future<void> _retry() async {
    if (_retrying) return;
    setState(() => _retrying = true);
    try {
      if (GetIt.instance.isRegistered<AppSettingsSyncService>()) {
        await GetIt.instance<AppSettingsSyncService>().pull();
      }
    } catch (e) {
      // Fail-open — tlačítko nikdy nesmí shodit obrazovku.
      debugPrint('[RestoreStatus] ruční pokus selhal: $e');
    }
    if (mounted) setState(() => _retrying = false);
    await _load();
  }

  @override
  Widget build(BuildContext context) {
    final status = _status;
    // ⭐ Dokud stav neznáme, NEKRESLI nic — ale ani netvrď „vše v pořádku".
    if (status == null) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    // ⭐ V4-OPRAVY (revize V4, nález 5): prahy jsou obnovené, ale typ
    // senzoru / pera / jednotka se do trezoru telefonu nezapsaly ani po
    // opakovaných pokusech ⇒ HLASITĚ, ⛔ ne „vše v pořádku".
    if (status.isKnownGood && status.trezorNeobnoven.isNotEmpty) {
      return _radek(
        l10n,
        l10n.settingsRestoreVaultNotSaved(
          textNeobnovenychKlicu(l10n, status.trezorNeobnoven),
        ),
        _oranzova,
      );
    }
    if (status.isKnownGood) return const SizedBox.shrink();

    final unknown = status.state == AppSettingsRestoreState.unknown;
    final maybeDefaults = status.thresholdsMayBeDefaults;
    final color = maybeDefaults
        ? _cervena // víme o konkrétním riziku
        : _oranzova; // jen „zatím nevíme"

    final buffer = StringBuffer()
      ..write(
        unknown
            ? l10n.settingsRestoreNotVerified
            : l10n.settingsRestoreDownloadFailed,
      );
    if (maybeDefaults) {
      buffer.write(' ${l10n.settingsRestoreMaybeDefaults}');
    }
    buffer.write('. ${l10n.settingsRestoreRetryAuto}');
    if (status.lastErrorCode != null) {
      buffer.write(' (${status.lastErrorCode}');
      if (status.failures > 1) {
        buffer.write(', ${l10n.settingsRestoreFailuresInRow(status.failures)}');
      }
      buffer.write(')');
    }

    return _radek(l10n, buffer.toString(), color);
  }

  // 🌗 RUN8 B9: tmavý = dnešní odstíny; světlý = čitelné tmavší z tématu.
  Color get _oranzova =>
      context.gb.isDark ? SemanticColors.obnovaVarovaniTmava : context.gb.warn;
  Color get _cervena =>
      context.gb.isDark ? SemanticColors.obnovaChybaTmava : context.gb.bad;

  Widget _radek(AppLocalizations l10n, String text, Color color) {
    return Padding(
      key: const Key('settings_restore_status_banner'),
      padding: widget.dense
          ? const EdgeInsets.fromLTRB(16, 0, 16, 8)
          : const EdgeInsets.fromLTRB(16, 12, 16, 4),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(Icons.cloud_off, size: 14, color: color),
          const SizedBox(width: 6),
          Expanded(
            child: Text(
              text,
              style: TextStyle(fontSize: 11, color: color),
            ),
          ),
          TextButton(
            onPressed: _retrying ? null : _retry,
            child: Text(
              _retrying
                  ? l10n.settingsRestoreRetrying
                  : l10n.settingsRestoreRetryNow,
              style: TextStyle(fontSize: 11, color: _oranzova),
            ),
          ),
        ],
      ),
    );
  }
}

/// V4-OPRAVY: lidský výčet neobnovených klíčů trezoru (`sensor_type` …).
String textNeobnovenychKlicu(AppLocalizations l10n, List<String> klice) {
  final nazvy = <String, String>{
    'sensor_type': l10n.settingsRestoreKeySensorType,
    'pen_type': l10n.settingsRestoreKeyPenType,
    'glucose_unit': l10n.settingsRestoreKeyGlucoseUnit,
  };
  final casti = <String>[for (final k in klice) nazvy[k] ?? k];
  if (casti.length <= 1) return casti.join();
  return l10n.settingsRestoreListAnd(
    casti.sublist(0, casti.length - 1).join(', '),
    casti.last,
  );
}
