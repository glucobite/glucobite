import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/health_connect_service.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Stránka Health Connectu v Obchodu Play. Balíček je Googlem daný a nemění se.
const kHealthConnectPlayStoreUrl =
    'https://play.google.com/store/apps/details?id=com.google.android.apps.healthdata';

/// Otevření odkazu — v aplikaci `url_launcher`, v testu podstrčená funkce.
typedef UrlOpener = Future<bool> Function(Uri url);

/// ⭐ Co uživateli říct po kliknutí na „Povolit přístup".
///
/// Vyčleněno jako čistá funkce, aby šlo otestovat bez systémového dialogu.
/// ⛔ Nikdy nehlásí úspěch jen proto, že „něco přišlo" — rozhoduje stav
/// přečtený ZNOVU ze systému.
String requestFeedbackMessage(HealthConnectRequestResult r) {
  if (r.status.isGranted) return 'Oprávnění uděleno ✅';
  if (r.status.isUnknown) {
    return 'Stav oprávnění se nepodařilo ověřit. Data se přesto zkusí načíst.';
  }
  if (r.systemWontAskAgain) {
    // 🪤 Android po dvojím odmítnutí dialog už NEOTEVŘE (USER_FIXED) a vrátí
    // jen dřív udělená oprávnění. Klikat na „Povolit přístup" je pak marné.
    return 'Android už dialog nezobrazí. Otevřete nastavení Health Connectu '
        'a zapněte: ${r.status.missingLabels}.';
  }
  if (r.dialogUnavailable) {
    return 'Dialog se nepodařilo otevřít. Zapněte v nastavení Health Connectu: '
        '${r.status.missingLabels}.';
  }
  return 'Chybí ještě: ${r.status.missingLabels}.';
}

/// M135: Health Connect setup page.
/// Replaces Garmin SSO login — no credentials needed, just permissions.
///
/// U3 (2026-07): sekce „Zdroje dat – priorita" (per-metrika výběr zdroje, M145)
/// přesunuta odsud do vlastní položky ve wearables hubu
/// (DataSourcePrioritySection). Tady zůstává jen připojení/oprávnění + přehled
/// detekovaných zdrojů Health Connectu.
///
/// ⭐ 2026-09-04 — TŘI TICHÁ SELHÁNÍ OPRAVENA
///   1. „Nainstalovat Health Connect" mělo prázdné `onPressed` s `// TODO`.
///      Tester ho zmáčkl a ⛔ nestalo se vůbec nic, ani hláška.
///   2. Zamítnuté oprávnění nic neřeklo — `if (granted)` bez `else`.
///   3. Výjimka v [_checkStatus] nechala obrazovku ⛔ NAVŽDY v kolečku
///      (`_loading` se nikdy nesundalo). Točící se spinner je horší než
///      hlasitá chyba: uživatel čeká místo aby zkusil znovu.
class GarminSetupPage extends StatefulWidget {
  const GarminSetupPage({super.key, this.healthConnect, this.openUrl});

  /// Vstřik služby pro test. V aplikaci `null` ⇒ bere se z GetIt.
  final HealthConnectService? healthConnect;

  /// Vstřik otevírání odkazů pro test. V aplikaci `null` ⇒ `url_launcher`.
  final UrlOpener? openUrl;

  @override
  State<GarminSetupPage> createState() => _GarminSetupPageState();
}

class _GarminSetupPageState extends State<GarminSetupPage> {
  late final HealthConnectService _hc =
      widget.healthConnect ?? GetIt.instance<HealthConnectService>();
  bool _loading = true;
  bool _available = false;

  /// ⭐ TŘI STAVY (✅ máme / ⛔ nemáme / ❔ nevíme) + výčet toho, CO chybí.
  /// Výchozí hodnota je ❔ — ⛔ nikdy se nezačíná od „nemáme oprávnění".
  HealthConnectPermissionStatus _status =
      HealthConnectPermissionStatus.unknown('zatím nezjištěno');
  List<String> _dataSources = [];

  /// Stav se nepodařilo zjistit. ⛔ NESMÍ vypadat jako „Health Connect není
  /// k dispozici" — to je jiná informace (víme, že není × nevíme nic).
  String? _statusError;

  /// ❔ „Nevíme" — ať už proto, že to řekla služba, nebo proto, že spadl dotaz.
  /// ⚠️ „Health Connect tu není" NENÍ „nevíme": to je poznatek, ne mezera.
  bool get _unknown =>
      _statusError != null || (_available && _status.isUnknown);
  bool get _connected => _statusError == null && _status.isGranted;

  @override
  void initState() {
    super.initState();
    _checkStatus();
  }

  Future<void> _checkStatus() async {
    setState(() {
      _loading = true;
      _statusError = null;
    });

    var available = false;
    var status = HealthConnectPermissionStatus.unknown('zatím nezjištěno');
    var sources = const <String>[];
    String? error;

    try {
      available = await _hc.isAvailable();
      if (available) {
        status = await _hc.checkPermissions();
      }
      // Try to get data sources from cache
      final cached = await _hc.getCachedData();
      sources = cached?.dataSources ?? const <String>[];
    } catch (e) {
      // ⛔ Fail-safe: bez téhle větve zůstane `_loading == true` napořád.
      debugPrint('[HC] checkStatus error: $e');
      error = 'Stav Health Connectu se nepodařilo zjistit. '
          'Zkuste to prosím znovu.';
    }

    if (!mounted) return;
    setState(() {
      _available = available;
      _status = status;
      _dataSources = sources;
      _statusError = error;
      _loading = false;
    });
  }

  /// ⭐ Hlásí SKUTEČNÝ stav, ⛔ ne „něco přišlo".
  ///
  /// Dřív se úspěch odvozoval z toho, že systém vrátil neprázdnou množinu
  /// (`MainActivity.kt:168` `granted.isNotEmpty()`). Jenže Android dialog
  /// VŮBEC neotevře, je-li kterékoli žádané oprávnění dvakrát odmítnuté
  /// (USER_FIXED) — a přesto vrátí dřív udělená oprávnění. Appka tak hlásila
  /// „Oprávnění uděleno ✅" pokaždé, i když se nestalo nic.
  Future<void> _requestPermissions() async {
    HealthConnectRequestResult result;
    try {
      result = await _hc.requestPermissions();
    } catch (e) {
      debugPrint('[HC] requestPermissions error: $e');
      if (mounted) {
        _snack('Oprávnění se nepodařilo vyžádat. Zkuste to prosím znovu.');
      }
      return;
    }

    if (!mounted) return;
    setState(() {
      _status = result.status;
      _statusError = null;
    });

    // ⭐ Data se zkusí načíst i při ČÁSTEČNÉM a při ❔ NEJISTÉM stavu — typy
    // bez oprávnění plugin sám přeskočí, takže „zkusit" nic nerozbije.
    if (result.status.canAttemptRead) {
      try {
        final data = await _hc.fetchTodayData();
        if (data != null && mounted) {
          setState(() => _dataSources = data.dataSources);
        }
      } catch (e) {
        debugPrint('[HC] fetchTodayData error: $e');
      }
    }

    if (!mounted) return;
    _snack(requestFeedbackMessage(result), good: result.status.isGranted);
  }

  /// Otevření odkazu: v aplikaci `url_launcher`, v testu podstrčená funkce.
  Future<bool> _launch(Uri url) {
    final opener = widget.openUrl;
    if (opener != null) return opener(url);
    return launchUrl(url, mode: LaunchMode.externalApplication);
  }

  /// Otevře Health Connect v Obchodu Play. ⛔ Když se to nepovede, musí to
  /// uživatel vědět — dřív tady bylo prázdné `onPressed` s `// TODO`.
  Future<void> _openPlayStore() async {
    var opened = false;
    try {
      opened = await _launch(Uri.parse(kHealthConnectPlayStoreUrl));
    } catch (e) {
      debugPrint('[HC] openPlayStore error: $e');
      opened = false;
    }
    if (!mounted || opened) return;
    _snack('Obchod Play se nepodařilo otevřít. Health Connect v něm '
        'najdete pod názvem „Health Connect".');
  }

  /// Nastavení Health Connectu + přečtení stavu po návratu.
  Future<void> _openHealthConnectSettings() async {
    await _hc.openSettings();
    await _checkStatus();
  }

  void _snack(String message, {bool good = false}) {
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text(message),
        backgroundColor: good ? SemanticColors.snackUspech : null,
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);

    return Scaffold(
      appBar: AppBar(title: const Text('Nastavení zdraví')),
      body: _loading
          ? const Center(child: CircularProgressIndicator())
          : SingleChildScrollView(
              padding: const EdgeInsets.all(24),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.stretch,
                children: [
                  // Header
                  Icon(
                    _connected
                        ? Icons.check_circle
                        : _unknown
                            ? Icons.help_outline
                            : Icons.health_and_safety,
                    size: 64,
                    color: _connected
                        ? context.gb.good
                        : theme.colorScheme.primary,
                  ),
                  const SizedBox(height: 16),
                  Text(
                    'Android Health Connect',
                    style: theme.textTheme.titleLarge,
                    textAlign: TextAlign.center,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    _unknown
                        ? 'Stav se nepodařilo ověřit'
                        : _connected
                            ? 'Připojeno ✅'
                            : _available
                                ? _status.granted.isEmpty
                                    ? 'Oprávnění potřeba'
                                    : 'Chybí: ${_status.missingLabels}'
                                : 'Health Connect není k dispozici',
                    style: theme.textTheme.bodyLarge?.copyWith(
                      color: _connected
                          ? context.gb.good
                          // ⛔ „Nevíme" NENÍ chyba → ⛔ ne červeně.
                          : _unknown
                              ? theme.colorScheme.onSurface
                                  .withValues(alpha: 0.7)
                              : theme.colorScheme.error,
                    ),
                    textAlign: TextAlign.center,
                  ),

                  // ⛔ „Nevíme" se nesmí tvářit jako „víme, že to není",
                  // a ⛔ nesmí z toho být výzva k akci.
                  if (_unknown) ...[
                    const SizedBox(height: 8),
                    Text(
                      _statusError ??
                          'Health Connect na dotaz neodpověděl. Data se '
                              'přesto zkusí načíst.',
                      style: theme.textTheme.bodySmall?.copyWith(
                        color:
                            theme.colorScheme.onSurface.withValues(alpha: 0.6),
                      ),
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _checkStatus,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Zkusit znovu'),
                    ),
                  ],
                  const SizedBox(height: 24),

                  // Detekované zdroje, které do Health Connectu zapisují data
                  // (např. Garmin Connect, Fitbit…). NENÍ to výběr priority —
                  // ten je ve wearables hubu (Zdroje dat – priorita).
                  if (_dataSources.isNotEmpty) ...[
                    Text(
                      'Zdroje dat:',
                      style: theme.textTheme.titleSmall,
                    ),
                    const SizedBox(height: 4),
                    for (final src in _dataSources)
                      Padding(
                        padding: const EdgeInsets.only(left: 8, bottom: 2),
                        child: Row(
                          children: [
                            Icon(
                              Icons.check,
                              size: 16,
                              color: context.gb.good,
                            ),
                            const SizedBox(width: 8),
                            Text(src, style: theme.textTheme.bodyMedium),
                          ],
                        ),
                      ),
                    const SizedBox(height: 16),
                  ],

                  // ⭐ Oprávnění PO JEDNOM. Dřív se všech pět řádků kreslilo
                  // jednou barvou podle jediného boolu, takže uživatel neměl
                  // šanci zjistit, co má v Health Connectu zaškrtnout.
                  // ⚠️ Seznam se bere ze služby (6 skutečných oprávnění =
                  // 9 datových typů), ⛔ není opsaný ručně.
                  Text('Oprávnění:', style: theme.textTheme.titleSmall),
                  const SizedBox(height: 4),
                  for (final group in HealthPermissionGroup.values)
                    Padding(
                      padding: const EdgeInsets.only(left: 8, bottom: 2),
                      child: Row(
                        children: [
                          Icon(
                            _unknown
                                ? Icons.help_outline
                                : _status.granted.contains(group)
                                    ? Icons.check
                                    : Icons.remove,
                            size: 16,
                            color: _unknown
                                ? context.gb.text3
                                : _status.granted.contains(group)
                                    ? context.gb.good
                                    : context.gb.warn,
                          ),
                          const SizedBox(width: 8),
                          Text(group.label, style: theme.textTheme.bodyMedium),
                        ],
                      ),
                    ),
                  const SizedBox(height: 24),

                  // Action buttons
                  // ⛔ Když stav neznáme, NENABÍZÍME akce — „Nainstalovat"
                  //    vedle „Stav se nepodařilo zjistit" by tvrdilo něco,
                  //    co nevíme. Zbývá jediné poctivé tlačítko: Zkusit znovu.
                  if (_statusError != null)
                    const SizedBox.shrink()
                  else if (!_available)
                    FilledButton.icon(
                      // ⭐ 2026-09-04: dřív prázdné `onPressed` s `// TODO`.
                      onPressed: _openPlayStore,
                      icon: const Icon(Icons.download),
                      label: const Text('Nainstalovat Health Connect'),
                    )
                  // ⛔ Při ❔ „nevíme" se NEVYZÝVÁ k udělení oprávnění — nevíme,
                  // že chybí. Zbývá cesta, která funguje vždycky: nastavení HC.
                  else if (_unknown)
                    OutlinedButton.icon(
                      onPressed: _openHealthConnectSettings,
                      icon: const Icon(Icons.settings),
                      label: const Text('Otevřít Health Connect nastavení'),
                    )
                  else if (_connected) ...[
                    FilledButton.icon(
                      onPressed: _requestPermissions,
                      icon: const Icon(Icons.refresh),
                      label: const Text('Aktualizovat oprávnění'),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _openHealthConnectSettings,
                      icon: const Icon(Icons.settings),
                      label: const Text('Otevřít Health Connect nastavení'),
                    ),
                  ]
                  // ⭐ Když už něco udělené je, systémový dialog nejspíš znovu
                  // nevyskočí (USER_FIXED) → hlavní tlačítko vede do nastavení
                  // Health Connectu, jak doporučuje i Google.
                  else if (_status.isPartial) ...[
                    Text(
                      'V Health Connectu zapněte: ${_status.missingLabels}',
                      style: theme.textTheme.bodySmall,
                      textAlign: TextAlign.center,
                    ),
                    const SizedBox(height: 8),
                    FilledButton.icon(
                      onPressed: _openHealthConnectSettings,
                      icon: const Icon(Icons.settings),
                      label: const Text('Otevřít Health Connect nastavení'),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _requestPermissions,
                      icon: const Icon(Icons.security),
                      label: const Text('Zkusit systémový dialog'),
                    ),
                  ] else ...[
                    FilledButton.icon(
                      onPressed: _requestPermissions,
                      icon: const Icon(Icons.security),
                      label: const Text('Povolit přístup'),
                    ),
                    const SizedBox(height: 8),
                    OutlinedButton.icon(
                      onPressed: _openHealthConnectSettings,
                      icon: const Icon(Icons.settings),
                      label: const Text('Otevřít Health Connect nastavení'),
                    ),
                  ],

                  const SizedBox(height: 24),
                  const Divider(),
                  const SizedBox(height: 12),
                  Text(
                    'ℹ️ Body Battery a Stres nejsou dostupné '
                    'přes Health Connect. Tato data zůstávají '
                    'v Garmin Connect aplikaci.',
                    style: theme.textTheme.bodySmall?.copyWith(
                      color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
                    ),
                  ),
                ],
              ),
            ),
    );
  }
}
