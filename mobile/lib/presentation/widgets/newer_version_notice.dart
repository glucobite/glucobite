import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:url_launcher/url_launcher.dart';

import 'package:mobile/core/services/app_version_gate.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ Kdy se proužek „je k dispozici verze X" smí ukázat znovu po zavření.
///
/// Čistá logika bez Flutteru — proto je testovatelná bez widgetu a bez
/// úložiště. Vstupem je, co si appka pamatuje ze zavření ([dismissedVersion],
/// [dismissedAtMs]) a co server hlásí teď ([latestVersion]).
///
/// 🗣️ Majitel 24. 9. 2026: *„nepřipomínat dokola — když uživatel zavře,
/// neotravovat při každém spuštění (rozumný odstup, např. jednou za den)."*
///
/// PRAVIDLA
///   * nikdy nezavřeno              ⇒ ukázat
///   * zavřeno u JINÉ verze          ⇒ ukázat (vyšla další, to je nová zpráva)
///   * zavřeno u téhle verze         ⇒ ukázat až po [snooze] (24 h)
///   * razítko zavření v budoucnosti ⇒ ⛔ neukazovat (hodiny skočily —
///     radši mlčet než otravovat; napraví se samo, až čas doběhne)
class NewerVersionNoticeSnooze {
  const NewerVersionNoticeSnooze._();

  /// Odstup mezi dvěma ukázáními téže verze po zavření.
  static const Duration snooze = Duration(hours: 24);

  /// Klíče v `SharedPreferences`.
  static const String keyDismissedVersion =
      'newer_version_notice_dismissed_version';
  static const String keyDismissedAtMs = 'newer_version_notice_dismissed_at_ms';

  static bool shouldShow({
    required String latestVersion,
    required String? dismissedVersion,
    required int? dismissedAtMs,
    required DateTime now,
  }) {
    if (dismissedVersion == null || dismissedAtMs == null) return true;
    if (dismissedVersion != latestVersion) return true;
    final dismissedAt = DateTime.fromMillisecondsSinceEpoch(dismissedAtMs);
    final elapsed = now.difference(dismissedAt);
    if (elapsed.isNegative) return false;
    return elapsed >= snooze;
  }
}

/// ⭐ **NEVTÍRAVÝ** proužek „Je k dispozici verze 1.14.0 — Stáhnout" (24. 9. 2026).
///
/// Obaluje celou appku (`MaterialApp.router(builder: …)`) a pod obsah přidá
/// jeden řádek, když [AppVersionGate.updateOffer] říká, že server má novější
/// verzi.
///
/// 🗣️ Majitel 24. 9. 2026: *„ten odkaz na stažení nové verze → zatím tam dej
/// jen text „odkaz k vyžádání u autora"."* ⇒ když server odkaz neposlal
/// (`APP_UPDATE_URL` prázdné, [AppUpdateOffer.updateUrl] `null`), proužek se
/// ukáže **bez tlačítka** a místo něj je text „Odkaz k vyžádání u autora".
/// ⛔ Nikdy klikací Stáhnout, které nikam nevede (zásada: *tlačítko, které
/// nikdy nic nepotvrdí, je horší než chybějící tlačítko*).
///
/// ⛔⛔ **CO TENHLE WIDGET NESMÍ** (rozhodnutí 0.1 — *alarm nesmí zmlknout
/// kvůli číslu verze*):
///  * ⛔ **nic neblokuje** — obsah appky ([child]) se vykreslí VŽDY, proužek
///    je pod ním, ⛔ ne přes něj; nezasahuje do routeru, přihlášení, alarmů,
///    synchronizace ani bolusové kalkulačky,
///  * ⛔ **není to dialog, notifikace ani FCM push** — jen dotaz při startu,
///  * ⭐ **fail-open** — bez odpovědi serveru, s nečitelnou verzí nebo
///    s rozbitým úložištěm se vykreslí **jen [child]**, přesně jako dřív,
///  * ⭐ **nepřipomíná dokola** — po zavření se u téže verze vrátí nejdřív
///    za [NewerVersionNoticeSnooze.snooze]; rozhoduje
///    [NewerVersionNoticeSnooze.shouldShow].
///
/// [prefs] a [now] jsou jen pro testy; v appce se použije `SharedPreferences`
/// a skutečný čas.
/// 📣 P3 RUN9b: klíč, pod kterým si appka pamatuje zavřené vydání SERVERU.
/// Zavření platí pro tu verzi natrvalo; další vydání se ukáže znovu.
const String kServerReleaseDismissedKey = 'server_release_notice_dismissed';

class NewerVersionNotice extends StatefulWidget {
  const NewerVersionNotice({
    required this.child,
    super.key,
    this.prefs,
    this.now,
    this.openUrl,
  });

  final Widget child;

  /// Test: podstrč úložiště. `null` = `SharedPreferences.getInstance()`.
  final Future<SharedPreferences> Function()? prefs;

  /// Test: podstrč hodiny. `null` = `DateTime.now()`.
  final DateTime Function()? now;

  /// Test: co udělá Stáhnout. `null` = `url_launcher`.
  final Future<void> Function(Uri uri)? openUrl;

  @override
  State<NewerVersionNotice> createState() => _NewerVersionNoticeState();
}

class _NewerVersionNoticeState extends State<NewerVersionNotice> {
  /// Nabídka, která PROŠLA odstupem a smí být vidět. `null` = nic.
  AppUpdateOffer? _visible;

  /// 📣 P3: vydání serveru, které smí být vidět (nezavřené). `null` = nic.
  ServerReleaseOffer? _serverVisible;

  @override
  void initState() {
    super.initState();
    AppVersionGate.instance.updateOffer.addListener(_onOfferChanged);
    AppVersionGate.instance.serverRelease.addListener(_onServerChanged);
    _onOfferChanged();
    _onServerChanged();
  }

  @override
  void dispose() {
    AppVersionGate.instance.updateOffer.removeListener(_onOfferChanged);
    AppVersionGate.instance.serverRelease.removeListener(_onServerChanged);
    super.dispose();
  }

  void _onServerChanged() {
    final offer = AppVersionGate.instance.serverRelease.value;
    if (offer == null) {
      if (_serverVisible != null && mounted) {
        setState(() => _serverVisible = null);
      }
      return;
    }
    _decideServer(offer);
  }

  Future<void> _decideServer(ServerReleaseOffer offer) async {
    bool show;
    try {
      final prefs = await _prefs();
      show = prefs.getString(kServerReleaseDismissedKey) != offer.release;
    } catch (e) {
      // Fail-open = ticho (bez paměti by se proužek vracel při každém startu).
      debugPrint('[NewerVersionNotice] úložiště nečitelné (server), mlčím: $e');
      show = false;
    }
    if (!mounted) return;
    if (AppVersionGate.instance.serverRelease.value != offer) return;
    setState(() => _serverVisible = show ? offer : null);
  }

  Future<void> _dismissServer(ServerReleaseOffer offer) async {
    if (mounted) setState(() => _serverVisible = null);
    try {
      final prefs = await _prefs();
      await prefs.setString(kServerReleaseDismissedKey, offer.release);
    } catch (e) {
      debugPrint('[NewerVersionNotice] zavření (server) se neuložilo: $e');
    }
  }

  Future<void> _openNotes(ServerReleaseOffer offer) async {
    final uri = Uri.tryParse(offer.notesUrl ?? '');
    if (uri == null) return;
    try {
      if (widget.openUrl != null) {
        await widget.openUrl!(uri);
      } else {
        await launchUrl(uri, mode: LaunchMode.externalApplication);
      }
    } catch (e) {
      debugPrint('[NewerVersionNotice] otevření poznámek selhalo: $e');
    }
  }

  Future<SharedPreferences> _prefs() =>
      widget.prefs?.call() ?? SharedPreferences.getInstance();

  DateTime _now() => widget.now?.call() ?? DateTime.now();

  void _onOfferChanged() {
    final offer = AppVersionGate.instance.updateOffer.value;
    if (offer == null) {
      if (_visible != null && mounted) setState(() => _visible = null);
      return;
    }
    // ⚠️ Rozhodnutí je asynchronní (úložiště). Do té doby se ⛔ neukazuje
    // nic — „radši chvíli ticho než proužek, který hned zmizí".
    _decide(offer);
  }

  Future<void> _decide(AppUpdateOffer offer) async {
    bool show;
    try {
      final prefs = await _prefs();
      show = NewerVersionNoticeSnooze.shouldShow(
        latestVersion: offer.latestVersion,
        dismissedVersion:
            prefs.getString(NewerVersionNoticeSnooze.keyDismissedVersion),
        dismissedAtMs: prefs.getInt(NewerVersionNoticeSnooze.keyDismissedAtMs),
        now: _now(),
      );
    } catch (e) {
      // ⭐ Fail-open = ticho. Bez paměti bychom nedokázali držet odstup
      // a proužek by se vracel při každém startu — to je přesně to, co nesmí.
      debugPrint('[NewerVersionNotice] úložiště nečitelné, mlčím: $e');
      show = false;
    }
    if (!mounted) return;
    // Mezitím se nabídka mohla změnit / zmizet — ukaž jen tu, o které jsme
    // rozhodovali.
    if (AppVersionGate.instance.updateOffer.value != offer) return;
    setState(() => _visible = show ? offer : null);
  }

  Future<void> _remember(AppUpdateOffer offer) async {
    try {
      final prefs = await _prefs();
      await prefs.setString(
        NewerVersionNoticeSnooze.keyDismissedVersion,
        offer.latestVersion,
      );
      await prefs.setInt(
        NewerVersionNoticeSnooze.keyDismissedAtMs,
        _now().millisecondsSinceEpoch,
      );
    } catch (e) {
      debugPrint('[NewerVersionNotice] zavření se neuložilo: $e');
    }
  }

  Future<void> _dismiss(AppUpdateOffer offer) async {
    if (mounted) setState(() => _visible = null);
    await _remember(offer);
  }

  Future<void> _download(AppUpdateOffer offer) async {
    // ⭐ Po klepnutí na Stáhnout se proužek taky schová a zapamatuje — člověk
    // odkaz dostal; kdyby instalaci nedokončil, za den se připomene znovu.
    await _dismiss(offer);
    final url = offer.updateUrl;
    if (url == null) return; // ⛔ bez odkazu tlačítko vůbec neexistuje
    final uri = Uri.tryParse(url);
    if (uri == null) return;
    try {
      if (widget.openUrl != null) {
        await widget.openUrl!(uri);
      } else {
        await launchUrl(uri, mode: LaunchMode.externalApplication);
      }
    } catch (e) {
      // Otevření selhalo — ⛔ nic dalšího; řádek v Nastavení zůstává.
      debugPrint('[NewerVersionNotice] otevření odkazu selhalo: $e');
    }
  }

  @override
  Widget build(BuildContext context) {
    final offer = _visible;
    final server = _serverVisible;
    if (offer == null && server == null) return widget.child;
    return Column(
      children: [
        Expanded(child: widget.child),
        if (offer != null) _apkRow(context, offer),
        if (server != null) _serverRow(context, server),
      ],
    );
  }

  /// 📣 P3: řádek „vyšla nová verze serveru" — stejný vzhled jako řádek APK,
  /// pod obsahem (⛔ přes něj), ⛔ nic neblokuje, alarmy beze změny.
  Widget _serverRow(BuildContext context, ServerReleaseOffer server) {
    final l10n = AppLocalizations.of(context);
    final scheme = Theme.of(context).colorScheme;
    return Material(
      key: const Key('server_release_notice'),
      color: scheme.surfaceContainerHighest,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 6, 4, 6),
          child: Row(
            children: [
              Icon(Icons.dns_outlined, color: scheme.primary),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  l10n?.p3ServerReleaseNotice(server.release) ??
                      'Vyšla nová verze serveru GlucoBite ${server.release}. '
                          'Aktualizaci dělá správce serveru.',
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
              ),
              if (server.notesUrl != null)
                TextButton(
                  key: const Key('server_release_notice_notes'),
                  onPressed: () => _openNotes(server),
                  child: Text(l10n?.p3ServerReleaseNotes ?? 'Co je nového'),
                ),
              // ⛔ tooltip (proužek je nad Navigatorem bez Overlay — viz níž).
              IconButton(
                key: const Key('server_release_notice_dismiss'),
                onPressed: () => _dismissServer(server),
                icon: Icon(
                  Icons.close,
                  semanticLabel: l10n?.newerVersionNoticeDismiss ?? 'Zavřít',
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }

  Widget _apkRow(BuildContext context, AppUpdateOffer offer) {
    final l10n = AppLocalizations.of(context);
    final scheme = Theme.of(context).colorScheme;
    return Material(
      key: const Key('newer_version_notice'),
      color: scheme.surfaceContainerHighest,
      child: SafeArea(
        top: false,
        child: Padding(
          padding: const EdgeInsets.fromLTRB(16, 6, 4, 6),
          child: Row(
            children: [
              Icon(Icons.system_update_outlined, color: scheme.primary),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  l10n?.newerVersionNoticeTitle(offer.latestVersion) ??
                      'Je k dispozici verze ${offer.latestVersion}',
                  style: Theme.of(context).textTheme.bodyMedium,
                ),
              ),
              // ⭐ Server poslal odkaz ⇒ Stáhnout. Bez odkazu ⇒ jen text
              // „Odkaz k vyžádání u autora" — ⛔ nikdy tlačítko do prázdna.
              if (offer.hasDownloadUrl)
                TextButton.icon(
                  key: const Key('newer_version_notice_download'),
                  onPressed: () => _download(offer),
                  icon: const Icon(Icons.download),
                  label: Text(l10n?.newerVersionNoticeDownload ?? 'Stáhnout'),
                )
              else
                Padding(
                  key: const Key('newer_version_notice_ask_author'),
                  padding: const EdgeInsets.symmetric(horizontal: 8),
                  child: Text(
                    // ⭐ VV-B7 (vlna 27. 10. 2026): „správce serveru"
                    // místo autora/majitele — každý má vlastní server.
                    l10n?.vsOdkazUSpravce ??
                        'Odkaz k vyžádání u správce serveru',
                    style: Theme.of(context).textTheme.bodySmall?.copyWith(
                          color: scheme.onSurfaceVariant,
                        ),
                  ),
                ),
              // 🔴 Zkušebna Z (27. 10. 2026): ⛔ `tooltip` — proužek je
              // v `MaterialApp.router(builder:)` NAD Navigatorem, kde
              // není Overlay ⇒ Tooltip hodil „No Overlay widget found"
              // a rozbil celou obrazovku. Popisek pro čtečku nese ikona.
              IconButton(
                key: const Key('newer_version_notice_dismiss'),
                onPressed: () => _dismiss(offer),
                icon: Icon(
                  Icons.close,
                  semanticLabel: l10n?.newerVersionNoticeDismiss ?? 'Zavřít',
                ),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
