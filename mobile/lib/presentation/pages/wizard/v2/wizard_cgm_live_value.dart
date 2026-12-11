import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/services/dexcom_share_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Jedna glykémie tak, jak ji potřebuje wizard: hodnota v **kanonických
/// mmol/L** a čas měření. Vědomě nesdílí typ s `GlucoseReading`, aby wizard
/// nezáležel na tom, ze kterého zdroje hodnota přišla.
@immutable
class WizardCgmSample {
  const WizardCgmSample({required this.mmol, required this.at});

  final double mmol;
  final DateTime at;
}

/// Zdroj hodnoty pro [WizardCgmLiveValue]. V testech se podstrčí vlastní.
typedef WizardCgmProbe = Future<WizardCgmSample?> Function();

/// „✅ Vidíme vás: 6,4 mmol/L" — první živá hodnota přímo v kroku wizardu.
///
/// PROČ to tu je (analýza wizardu 2026-08-06, §5): moment, kdy člověk uvěří,
/// že aplikace funguje, je ten, kdy uvidí SVOJI glykémii. Do 6. 8. na něj
/// čekal až za všemi jedenácti kroky — a to jen pokud si sám našel
/// Nastavení → Senzory. Tahle karta ho posouvá na konec kroku připojení.
///
/// Chování: opakovaně se ptá [probe] (výchozí = poslední čtení z Dexcomu,
/// LibreLinkUpu nebo lokální databáze) a **jakmile jednou hodnotu dostane,
/// přestane** — cílem je „první přijatá hodnota", ne živý graf. Tím se z toho
/// nemůže stát budík na baterii uvnitř onboardingu.
///
/// Nikdy nic neblokuje: když hodnota nedorazí, zůstane vlídné „čekáme…" a
/// tlačítko Další zůstává aktivní.
class WizardCgmLiveValue extends StatefulWidget {
  const WizardCgmLiveValue({
    super.key,
    required this.unit,
    this.probe,
    this.pollInterval = const Duration(seconds: 10),
  });

  /// Zobrazovací jednotka wizardu (`mmol/L` nebo `mg/dL`).
  final String unit;

  /// Vlastní zdroj hodnoty (testy). `null` = výchozí čtení ze služeb.
  final WizardCgmProbe? probe;

  final Duration pollInterval;

  @override
  State<WizardCgmLiveValue> createState() => _WizardCgmLiveValueState();
}

class _WizardCgmLiveValueState extends State<WizardCgmLiveValue> {
  Timer? _timer;
  WizardCgmSample? _sample;

  @override
  void initState() {
    super.initState();
    unawaited(_tick());
    _timer = Timer.periodic(widget.pollInterval, (_) => unawaited(_tick()));
  }

  @override
  void dispose() {
    _timer?.cancel();
    super.dispose();
  }

  Future<void> _tick() async {
    if (_sample != null) return;
    final probe = widget.probe ?? defaultWizardCgmProbe;
    WizardCgmSample? found;
    try {
      found = await probe();
    } catch (e) {
      // Fail-open: wizard nesmí spadnout kvůli ozdobné kartičce.
      debugPrint('[wizard] živá hodnota CGM selhala (nevadí): $e');
      return;
    }
    if (!mounted || found == null) return;
    setState(() => _sample = found);
    _timer?.cancel(); // první hodnota stačí
  }

  static String _fmtTime(DateTime dt) {
    final local = dt.toLocal();
    return '${local.hour.toString().padLeft(2, '0')}:'
        '${local.minute.toString().padLeft(2, '0')}';
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final scheme = Theme.of(context).colorScheme;
    final sample = _sample;

    if (sample == null) {
      return Card(
        elevation: 0,
        color: scheme.surfaceContainerHighest,
        child: ListTile(
          leading: const SizedBox(
            width: 20,
            height: 20,
            child: CircularProgressIndicator(strokeWidth: 2),
          ),
          title: Text(
            l10n.wizardV2CgmLiveWaiting,
            style: Theme.of(context).textTheme.bodySmall,
          ),
        ),
      );
    }

    final mgdl = widget.unit == 'mg/dL';
    final shown = mgdl
        ? UserSettingsService.mmolToMgdl(sample.mmol).toStringAsFixed(0)
        : mmolUi(context, sample.mmol); // 🔢 N10
    return Card(
      elevation: 0,
      color: scheme.primaryContainer,
      child: ListTile(
        leading: Icon(Icons.check_circle, color: scheme.primary),
        title: Text(
          l10n.wizardV2CgmLiveSeen(shown, widget.unit),
          style: Theme.of(context)
              .textTheme
              .titleMedium
              ?.copyWith(color: scheme.onPrimaryContainer),
        ),
        subtitle: Text(
          l10n.wizardV2CgmLiveAt(_fmtTime(sample.at)),
          style: Theme.of(context)
              .textTheme
              .bodySmall
              ?.copyWith(color: scheme.onPrimaryContainer),
        ),
      ),
    );
  }
}

/// Jak stará smí hodnota být, aby se dala ukázat jako „vidíme vás".
///
/// Bez tohohle stropu by karta po reinstalaci nebo na starých datech
/// vyhlásila úspěch nad měsíc starým čtením z databáze — tedy by LHALA
/// přesně v tom okamžiku, kdy se tester rozhoduje, jestli appce věří.
const Duration kWizardCgmFreshness = Duration(minutes: 30);

/// Výchozí zdroj: nejčerstvější hodnota z čehokoli, co už běží.
///
/// Pořadí je záměrné — služby v paměti (Dexcom / LibreLinkUp) mají hodnotu
/// dřív, než se stihne zapsat do databáze. Lokální databáze je poslední
/// záchrana (přímé BLE čtení Libre zapisuje rovnou tam). Cokoli chybí nebo
/// selže se přeskočí; `null` znamená prostě „zatím nic".
Future<WizardCgmSample?> defaultWizardCgmProbe() async {
  WizardCgmSample? best;
  final cutoff = DateTime.now().subtract(kWizardCgmFreshness);

  void offer(DateTime? at, double? value) {
    if (at == null || value == null || value <= 0) return;
    if (at.toLocal().isBefore(cutoff)) return; // příliš staré = nic netvrdíme
    if (best == null || at.isAfter(best!.at)) {
      best = WizardCgmSample(mmol: value, at: at);
    }
  }

  try {
    if (getIt.isRegistered<DexcomShareService>()) {
      final r = getIt<DexcomShareService>().lastReading;
      offer(r?.timestamp, r?.value);
    }
  } catch (_) {
    // služba není k dispozici — jde se dál
  }
  try {
    if (getIt.isRegistered<LibreLinkUpService>()) {
      final r = getIt<LibreLinkUpService>().lastReading;
      offer(r?.timestamp, r?.value);
    }
  } catch (_) {
    // služba není k dispozici — jde se dál
  }
  try {
    if (getIt.isRegistered<GlucoseReadingDao>()) {
      final row = await getIt<GlucoseReadingDao>().getLastReading();
      offer(row?.timestamp, row?.value);
    }
  } catch (_) {
    // databáze není k dispozici — jde se dál
  }
  return best;
}
