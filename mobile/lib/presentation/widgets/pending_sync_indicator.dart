import 'dart:async';

import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/services/odmitnute_glykemie_potvrzeni.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/sync_queue_dao.dart';
import 'package:mobile/data/remote/sync_service.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/sync_pozornost_podrobnosti.dart';

/// AppBar widget that shows:
/// - Spinning sync icon while syncing
/// - Pending count badge when items are queued
/// - "Last sync: X min ago" when idle
///
/// Non-blocking, does not prevent UI interaction.
class PendingSyncIndicator extends StatefulWidget {
  const PendingSyncIndicator({super.key});

  @override
  State<PendingSyncIndicator> createState() => _PendingSyncIndicatorState();
}

class _PendingSyncIndicatorState extends State<PendingSyncIndicator>
    with SingleTickerProviderStateMixin {
  late final SyncService _syncService;
  late final AnimationController _spinController;
  StreamSubscription<bool>? _syncingSub;
  StreamSubscription<DateTime?>? _lastSyncSub;

  bool _isSyncing = false;
  DateTime? _lastSync;

  @override
  void initState() {
    super.initState();
    _syncService = getIt<SyncService>();
    _isSyncing = _syncService.isSyncing;
    _lastSync = _syncService.lastSyncTime;

    _spinController = AnimationController(
      vsync: this,
      duration: const Duration(seconds: 1),
    );
    if (_isSyncing) _spinController.repeat();

    _syncingSub = _syncService.syncingStream.listen((syncing) {
      if (!mounted) return;
      setState(() => _isSyncing = syncing);
      if (syncing) {
        _spinController.repeat();
      } else {
        _spinController.stop();
      }
    });

    _lastSyncSub = _syncService.lastSyncStream.listen((time) {
      if (!mounted) return;
      setState(() => _lastSync = time);
    });
  }

  @override
  void dispose() {
    _syncingSub?.cancel();
    _lastSyncSub?.cancel();
    _spinController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final db = getIt<AppDatabase>();

    if (_isSyncing) {
      return Padding(
        padding: const EdgeInsets.symmetric(horizontal: 8),
        child: RotationTransition(
          turns: _spinController,
          child: const Icon(Icons.sync, size: 20),
        ),
      );
    }

    return Row(
      mainAxisSize: MainAxisSize.min,
      children: [
        // L-04 + ⭐ V2b-8 / O-V4O-2 (V5-Z1): položky, které vyžadují
        // pozornost — rozepsané podle toho, KAM se jít podívat.
        const SyncPozornostIkona(),
        StreamBuilder<List<SyncQueueRow>>(
      stream: db.syncQueueDao.watchPending(),
      builder: (context, snapshot) {
        final count = snapshot.data?.length ?? 0;

        if (count > 0) {
          return Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: GestureDetector(
              onTap: () => _syncService.sync(),
              child: Chip(
                avatar:
                    const Icon(Icons.cloud_upload_outlined, size: 16),
                label: Text(
                  l10n.pendingSync(count),
                  style: Theme.of(context).textTheme.labelSmall,
                ),
                visualDensity: VisualDensity.compact,
                materialTapTargetSize: MaterialTapTargetSize.shrinkWrap,
              ),
            ),
          );
        }

        // No pending items — show last sync time.
        return GestureDetector(
          onTap: () => _syncService.sync(),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Text(
              _formatLastSync(l10n),
              style: Theme.of(context).textTheme.labelSmall?.copyWith(
                    color: Theme.of(context)
                        .colorScheme
                        .onSurface
                        .withValues(alpha: 0.6),
                  ),
            ),
          ),
        );
      },
        ),
      ],
    );
  }

  String _formatLastSync(AppLocalizations l10n) {
    if (_lastSync == null) return l10n.lastSyncNever;
    final diff = DateTime.now().difference(_lastSync!);
    if (diff.inMinutes < 1) return l10n.lastSyncAgo('< 1 min');
    if (diff.inMinutes < 60) return l10n.lastSyncAgo('${diff.inMinutes} min');
    return l10n.lastSyncAgo('${diff.inHours} h');
  }
}

/// ⭐ V2b-8 + O-V4O-2 → B (V5-Z1, 26. 9. 2026): souhrn položek fronty
/// synchronizace, které vyžadují pozornost člověka.
///
/// Dřív ukazatel hlásil jen „N blokovaných položek" a klepnutí spustilo
/// sync — od V2b ale mezi „blokované" patří i rozdíl katalogu telefon ×
/// server (Q11 i) čeká na rozhodnutí) a neodeslatelná vazba dávky, které
/// sync sám nevyřeší. Navíc (O-V4O-2 B) položka, kterou se déle než
/// [SyncQueueDao.nejdeOdeslatPo] nedaří odeslat (server ji opakovaně
/// odmítá), je ⚠ „nejde odeslat". ⛔ Nic se nemaže, zkouší se dál.
///
/// ⭐ PA-P1 (O48 / O138 B, 27. 9. 2026): navíc hodnoty glykémie a dávky
/// inzulinu, které server TRVALE odmítl po položkách (`permanent == true`)
/// — neposílají se dokola, ⛔ nemažou se a musí být vidět (DK11).
class SyncPozornost {
  const SyncPozornost({
    this.katalog = 0,
    this.historie = 0,
    this.nejdeOdeslat = 0,
    this.glykemie = 0,
    this.davky = 0,
    this.vazby = 0,
  });

  /// Rozsouzení podle `entity_type` a stavu (dead-letter vs. dlouho visí).
  /// [glykemie] / [davky] = počty trvale odmítnutých záznamů (PA-P1) z
  /// `GlucoseReadingDao.watchPocetOdmitnutych` /
  /// `InsulinDoseDao.watchPocetNeodeslatelnych`.
  factory SyncPozornost.z(
    Iterable<SyncQueueRow> radky, {
    int glykemie = 0,
    int davky = 0,
  }) {
    var katalog = 0;
    var historie = 0;
    var nejdeOdeslat = 0;
    var vazby = 0;
    for (final r in radky) {
      if (r.entityType == SyncQueueDao.typVazbyDavky &&
          r.attempts < SyncQueueDao.maxSyncAttempts) {
        // ⭐ U2-2: záměr vazby dávky k jídlu visí déle než 2 h.
        vazby++;
      } else if (r.attempts < SyncQueueDao.maxSyncAttempts) {
        // Ještě se zkouší, ale visí déle než 7 dní (O-V4O-2).
        nejdeOdeslat++;
      } else if (r.entityType == SyncService.frontaJidloKatalogu ||
          r.entityType == SyncService.frontaRozdilKatalogu) {
        katalog++;
      } else {
        historie++;
      }
    }
    return SyncPozornost(
      katalog: katalog,
      historie: historie,
      nejdeOdeslat: nejdeOdeslat,
      glykemie: glykemie,
      davky: davky,
      vazby: vazby,
    );
  }

  /// Blokované položky katalogu jídel (úprava / rozdíl čeká na rozhodnutí).
  final int katalog;

  /// Blokované záznamy historie (jídla, vazby dávek, …).
  final int historie;

  /// ⚠ Položky, které se nedaří odeslat déle než 7 dní (zkouší se dál).
  final int nejdeOdeslat;

  /// ⭐ PA-P1 (O138 B): hodnoty glykémie, které server trvale odmítl (mimo
  /// rozsah, čas o dny napřed, vadný záznam). Zůstávají v telefonu.
  final int glykemie;

  /// ⭐ PA-P1 (O48): dávky inzulinu, které se na server trvale nedostaly
  /// (odmítnutá dávka / oprava, nedohledané smazání). Zůstávají v telefonu.
  final int davky;

  /// ⭐ U2-2 (7. 10. 2026): záměry přiřazení dávky k jídlu, které čekají
  /// déle než [SyncQueueDao.vazbaKriciPo] (2 h) — dřív visely potichu.
  final int vazby;

  int get celkem =>
      katalog + historie + nejdeOdeslat + glykemie + davky + vazby;

  /// Má panel nabídnout historii záznamů?
  bool get odkazNaHistorii =>
      historie > 0 || nejdeOdeslat > 0 || davky > 0 || vazby > 0;

  /// Řádky vysvětlení (tooltip i spodní panel).
  List<String> radky(AppLocalizations l10n) => <String>[
        if (katalog > 0) l10n.pendingSyncAttentionCatalog(katalog),
        if (historie > 0) l10n.pendingSyncAttentionHistory(historie),
        if (nejdeOdeslat > 0)
          l10n.pendingSyncAttentionStuck(
            nejdeOdeslat,
            SyncQueueDao.nejdeOdeslatPo.inDays,
          ),
        if (vazby > 0)
          l10n.pendingSyncAttentionLinks(
            vazby,
            SyncQueueDao.vazbaKriciPo.inHours,
          ),
        if (davky > 0) l10n.pendingSyncAttentionDoses(davky),
        if (glykemie > 0) l10n.pendingSyncAttentionGlucose(glykemie),
      ];

  /// Obsah tooltipu ikony.
  String popis(AppLocalizations l10n) => radky(l10n).join('\n');
}

/// ⭐ V2b-8 + O-V4O-2 (V5-Z1): varovná ikona „vyžaduje pozornost" do AppBaru.
/// Nic nevidí (0 položek / DB není k dispozici) ⇒ nic nekreslí. Klepnutí
/// otevře panel s vysvětlením a odkazem TAM, kde se to dá vyřešit (katalog
/// jídel / historie záznamů) — ne jen další pokus o sync.
class SyncPozornostIkona extends StatefulWidget {
  const SyncPozornostIkona({super.key});

  /// ⭐ V5-OPRAVY L3: jak často se přepočítá hranice „nejde odeslat"
  /// ([SyncQueueDao.nejdeOdeslatPo]) za běhu (+ vždy při návratu do popředí).
  /// ⭐ U2-2: 15 min (dřív 1 h) — hranice vazby je 2 h, ať se ⚠ neukáže
  /// až o hodinu později.
  static const Duration obnovaHranice = Duration(minutes: 15);

  @override
  State<SyncPozornostIkona> createState() => _SyncPozornostIkonaState();
}

class _SyncPozornostIkonaState extends State<SyncPozornostIkona>
    with WidgetsBindingObserver {
  Stream<List<SyncQueueRow>>? _stream;
  // ⭐ PA-P1: trvale odmítnuté glykémie / počty dávek (DK11).
  // ⭐ U15 / B6 B: glykémie jako KLÍČE (kvůli „Beru na vědomí").
  Stream<List<String>>? _glykemie;
  Stream<int>? _davky;

  /// ⭐ U15 / B6 B: odmítnuté glykémie vzaté na vědomí (prefs).
  Set<String> _potvrzene = <String>{};
  Timer? _obnovaHranice;

  @override
  void initState() {
    super.initState();
    _zalozStream();
    unawaited(_nactiPotvrzene());
    // ⭐ V5-OPRAVY L3: hranice „déle než 7 dní" se v DAO počítá při založení
    // streamu. Přehled bývá otevřený hodiny až dny ⇒ stream se zakládá znovu
    // pravidelně ([SyncPozornostIkona.obnovaHranice]) a po návratu appky do
    // popředí — jinak by položka, která mezitím překročila 7 dní, ⚠ neukázala.
    if (_stream != null) {
      WidgetsBinding.instance.addObserver(this);
      _obnovaHranice = Timer.periodic(
        SyncPozornostIkona.obnovaHranice,
        (_) => _obnovStream(),
      );
    }
  }

  void _zalozStream() {
    // Fail-safe: bez DB (testy obrazovek, start) se ikona prostě neukáže.
    if (getIt.isRegistered<AppDatabase>()) {
      final db = getIt<AppDatabase>();
      _stream = db.syncQueueDao.watchVyzadujePozornost();
      _glykemie = db.glucoseReadingDao.watchKliceOdmitnutych();
      _davky = db.insulinDoseDao.watchPocetNeodeslatelnych();
    }
  }

  /// ⭐ U15 / B6 B. ⛔ Selže-li úložiště ⇒ nic potvrzeno (⚠ radši vidět).
  Future<void> _nactiPotvrzene() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final p = OdmitnuteGlykemiePotvrzeni.nacti(prefs);
      if (mounted) setState(() => _potvrzene = p);
    } catch (e) {
      debugPrint('[SyncPozornost] potvrzení odmítnutých nejde načíst: $e');
    }
  }

  /// ⭐ U15 / B6 B: „Beru na vědomí" — ⚠ pro TYHLE odmítnuté hodnoty zmizí,
  /// ⛔ záznamy zůstávají v telefonu.
  Future<void> _beruNaVedomi(List<String> odmitnute) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final p = await OdmitnuteGlykemiePotvrzeni.potvrd(prefs, odmitnute);
      if (mounted) setState(() => _potvrzene = p);
    } catch (e) {
      debugPrint('[SyncPozornost] potvrzení odmítnutých nejde uložit: $e');
    }
  }

  void _obnovStream() {
    if (!mounted) return;
    setState(_zalozStream);
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    if (state == AppLifecycleState.resumed) _obnovStream();
  }

  @override
  void dispose() {
    _obnovaHranice?.cancel();
    WidgetsBinding.instance.removeObserver(this);
    super.dispose();
  }

  Future<void> _ukazPanel(
    SyncPozornost p,
    List<SyncQueueRow> radky,
    List<String> odmitnuteGlykemie,
  ) async {
    final l10n = AppLocalizations.of(context)!;
    // ⭐ U2-2: ke každé položce typ + čas + důvod lidsky + co udělat.
    var polozky = const <PolozkaPozornosti>[];
    if (getIt.isRegistered<AppDatabase>()) {
      try {
        polozky =
            await nacistPolozkyPozornosti(getIt<AppDatabase>(), radky);
      } catch (_) {
        // Podrobnosti jsou bonus — počty níž se ukážou vždy.
      }
    }
    if (!mounted) return;
    await showModalBottomSheet<void>(
      isScrollControlled: true,
      context: context,
      builder: (sheetContext) {
        void jdi(String route) {
          Navigator.of(sheetContext).pop();
          if (route == 'record-history') {
            // ⭐ V5-OPRAVY L8: Deník je KOŘEN větve StatefulShell ⇒ přepnout
            // větev (`goNamed`, jako `context.go('/dashboard')` jinde
            // v appce), ⛔ ne pushnout druhou instanci stránky nad kořen.
            context.goNamed(route);
          } else {
            // Podstránka (katalog jídel) ⇒ push jako v menu / rychlém přidání.
            context.pushNamed(route);
          }
        }

        return SafeArea(
          child: SingleChildScrollView(
            padding: const EdgeInsets.fromLTRB(16, 16, 16, 8),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l10n.pendingSyncAttentionTitle,
                  style: Theme.of(sheetContext).textTheme.titleMedium,
                ),
                const SizedBox(height: 8),
                for (final r in p.radky(l10n))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6),
                    child: Text(r),
                  ),
                for (final polozka in polozky.take(kPolozkyPozornostiMax))
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6, left: 8),
                    child: Text(
                      '• ${textPolozkyPozornosti(polozka, l10n)}',
                      style: Theme.of(sheetContext).textTheme.bodySmall,
                    ),
                  ),
                if (polozky.length > kPolozkyPozornostiMax)
                  Padding(
                    padding: const EdgeInsets.only(bottom: 6, left: 8),
                    child: Text(
                      l10n.syncPolozkyDalsi(
                        polozky.length - kPolozkyPozornostiMax,
                      ),
                      style: Theme.of(sheetContext).textTheme.bodySmall,
                    ),
                  ),
                if (p.katalog > 0)
                  ListTile(
                    leading: const Icon(Icons.menu_book_outlined),
                    title: Text(l10n.pendingSyncOpenCatalog),
                    onTap: () => jdi('meals-catalog'),
                  ),
                if (p.odkazNaHistorii)
                  ListTile(
                    leading: const Icon(Icons.history),
                    title: Text(l10n.pendingSyncOpenHistory),
                    onTap: () => jdi('record-history'),
                  ),
                // ⭐ U15 / B6 B: trvale odmítnuté glykémie vzít na vědomí.
                if (p.glykemie > 0)
                  ListTile(
                    key: const ValueKey('sync-pozornost-beru-na-vedomi'),
                    leading: const Icon(Icons.check_circle_outline),
                    title: Text(l10n.u15RejectedGlucoseAck),
                    subtitle: Text(l10n.u15RejectedGlucoseAckHint),
                    onTap: () {
                      Navigator.of(sheetContext).pop();
                      unawaited(_beruNaVedomi(odmitnuteGlykemie));
                    },
                  ),
                ListTile(
                  leading: const Icon(Icons.sync),
                  title: Text(l10n.pendingSyncRetrySend),
                  onTap: () {
                    Navigator.of(sheetContext).pop();
                    unawaited(_zkusitZnovu());
                  },
                ),
              ],
            ),
          ),
        );
      },
    );
  }

  /// ⭐ U2-2 Ⓒ: „Zkusit odeslat znovu" — vrátí dead-letter do fronty,
  /// počká na sync a ŘEKNE výsledek (dřív jen `sync()` bez odezvy; při
  /// běžícím syncu / offline se nestalo nic).
  Future<void> _zkusitZnovu() async {
    final l10n = AppLocalizations.of(context)!;
    final messenger = ScaffoldMessenger.maybeOf(context);
    void ukaz(String text) {
      messenger
        ?..hideCurrentSnackBar()
        ..showSnackBar(
          SnackBar(
            content: Text(text),
            duration: const Duration(seconds: 8),
          ),
        );
    }

    ukaz(l10n.syncZnovuOdesilam);
    VysledekOdeslaniZnovu v;
    try {
      v = await getIt<SyncService>().zkusitOdeslatZnovu();
    } catch (e) {
      v = VysledekOdeslaniZnovu(
        stav: StavOdeslaniZnovu.chyba,
        chyba: '$e',
      );
    }
    ukaz(textVysledkuOdeslaniZnovu(v, l10n));
  }

  @override
  Widget build(BuildContext context) {
    final stream = _stream;
    if (stream == null) return const SizedBox.shrink();
    // ⭐ PA-P1: fronta + trvale odmítnuté glykémie + dávky v jedné ikoně.
    return StreamBuilder<List<String>>(
      stream: _glykemie,
      builder: (context, glykemieSnap) => StreamBuilder<int>(
        stream: _davky,
        builder: (context, davkySnap) =>
            _ikona(stream, glykemieSnap.data, davkySnap.data),
      ),
    );
  }

  Widget _ikona(
    Stream<List<SyncQueueRow>> stream,
    List<String>? glykemie,
    int? davky,
  ) {
    final odmitnute = glykemie ?? const <String>[];
    return StreamBuilder<List<SyncQueueRow>>(
      stream: stream,
      builder: (context, snap) {
        final p = SyncPozornost.z(
          snap.data ?? const <SyncQueueRow>[],
          // ⭐ U15 / B6 B: jen ty, které člověk ještě nevzal na vědomí.
          glykemie: OdmitnuteGlykemiePotvrzeni.nepotvrzenych(
            odmitnute,
            _potvrzene,
          ),
          davky: davky ?? 0,
        );
        if (p.celkem <= 0) return const SizedBox.shrink();
        return Padding(
          padding: const EdgeInsets.only(right: 2),
          child: Tooltip(
            message: p.popis(AppLocalizations.of(context)!),
            child: IconButton(
              key: const ValueKey('sync-pozornost'),
              visualDensity: VisualDensity.compact,
              onPressed: () => _ukazPanel(
                p,
                snap.data ?? const <SyncQueueRow>[],
                odmitnute,
              ),
              icon: Icon(
                Icons.error_outline,
                size: 20,
                color: Theme.of(context).colorScheme.error,
              ),
            ),
          ),
        );
      },
    );
  }
}
