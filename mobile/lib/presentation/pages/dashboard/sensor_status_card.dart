// Sledování životnosti senzoru — karta na dashboardu („kolik dní zbývá").
//
// Návrh: `docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md`.
// Vzor: `CartridgeStatusCard` v dashboard_page.dart (fetch v initState,
// `SizedBox.shrink()` když není co ukázat).
//
// TŘI STAVY:
//   • normální  — zelená, „Senzor · zbývá 12 dní" + progress ukazatel,
//   • blíží se konec (≤ 2 dny) — oranžová, „Zbývá poslední den",
//   • PŘETEKLO — karta NEZMIZÍ, zežloutne a přizná nejistotu: „Životnost
//     vypršela — možná jsi zapomněl zaznamenat výměnu".
//
// ⚠️ Poslední bod je záměr, ne nedodělek: je to ručně udržovaný údaj, takže
// tiše ukazovat „zbývá −3 dny" nebo kartu schovat by uživatele mýlilo. Stejné
// pravidlo jako u CGM banneru — `docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`.
//
// ⚠️ Karta se NEZOBRAZÍ, dokud uživatel výměnu nezadal — „nenastaveno
// = neotravuje" (žádný přepínač navíc).
//
// ⚠️ SOUBĚŽNÉ SENZORY (8/2026): běží-li víc senzorů (Libre + Dexcom), karta
// ukazuje ŘÁDEK PRO KAŽDÝ, oddělené linkou. Nikdy jen jeden — zamlčený senzor
// = prošvihnutá výměna. S jedním běžícím vypadá karta přesně jako dřív
// (žádný název navíc, žádná linka), takže kdo má senzor jeden, nepozná rozdíl.
//
// ⚠️ JEDNA VÝJIMKA ZE „ZAMLČENÝ SENZOR = PROŠVIHNUTÁ VÝMĚNA" (provoz 8/2026):
// přeteklá session senzoru, který NEHLÁSÍ DATA, zatímco JINÝ senzor měří, se
// z dashboardu vypustí. Majitel přestal používat Libre, session mu přetekla a
// karta ho vyzývala, ať zaznamená výměnu senzoru, který nemá — a odváděla
// pozornost od Dexcomu, který mu opravdu běží. Rozhoduje o tom JEDINÉ místo,
// `SensorSessionService.isSupersededByLiveSensor` (pozitivní detekce: „přišla
// z něj nedávno hodnota?", ne „má platnou životnost?").
//
// ⛔ Když NIC nehlásí data, řádek ZŮSTANE i s výzvou — bez živého zdroje
// uživatel nemá alarmy a to musí být vidět VÍC, ne míň. Samostatné červené
// varování „není přihlášený žádný senzor" (`CgmSourceRegistry` → banner
// v `dashboard_bloc.dart` + notifikace z pozadí) běží úplně jinudy a tahle
// karta se ho nedotýká.
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/cgm/sensor_session_card.dart';
import 'package:mobile/presentation/pages/dashboard/dashboard_layout_editor_page.dart'
    show DashboardHiddenWarningNote;
import 'package:mobile/presentation/widgets/obnova_prehledu.dart';

/// T2-A (O2b A): varování senzoru = končí (≤ 2 dny) nebo je po životnosti
/// (žlutá / oranžová řádka). Stejné vyhodnocení jako barva řádku.
bool sensorSessionNeedsAttention(SensorSession s) =>
    SensorSessionService.evaluate(s).state != SensorState.ok;

/// U3-3 / PA-6 (2026-10-08): den nasazení „d. m." podle jazyka appky
/// (EN „d/m" jako `sensorSessionEndsAt`). Dřív česky pro všechny jazyky.
@visibleForTesting
String textDneNasazeniSenzoru(DateTime d, AppLocalizations l10n) =>
    l10n.sensorStatusDayMonth(d.day, d.month);

class SensorStatusCard extends StatefulWidget {
  const SensorStatusCard({super.key, this.onlyWhenWarning = false});

  /// 🧩 T2-A (O2b A): karta je v rozvržení přehledu SKRYTÁ ⇒ kreslí se jen,
  /// když některý senzor končí nebo je po životnosti, a to s poznámkou
  /// „Skrytá karta — ukazuje se kvůli varování".
  final bool onlyWhenWarning;

  @override
  State<SensorStatusCard> createState() => _SensorStatusCardState();
}

class _SensorStatusCardState extends State<SensorStatusCard>
    with ObnovaPrehleduMixin<SensorStatusCard> {
  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ přenačíst (výměna senzoru
  /// zapsaná jinde / změna, který senzor měří). Chyba ⇒ poslední stav.
  @override
  void naObnovuPrehledu() => _onRevision();

  List<SensorSession> _sessions = const <SensorSession>[];

  /// Rodiny senzorů, ze kterých právě chodí data (viz [liveSensorFamilies]).
  Set<String> _liveFamilies = const <String>{};

  @override
  void initState() {
    super.initState();
    SensorSessionService.revision.addListener(_onRevision);
    _load();
  }

  @override
  void dispose() {
    SensorSessionService.revision.removeListener(_onRevision);
    super.dispose();
  }

  void _onRevision() {
    if (mounted) _load();
  }

  Future<void> _load() async {
    try {
      if (!getIt.isRegistered<SensorSessionService>()) return;
      // ⚠️ getActive(), ne getCurrent(): druhý běžící senzor se nesmí zamlčet.
      final s = await getIt<SensorSessionService>().getActive();
      // Které senzory uživateli REÁLNĚ MĚŘÍ (ne co má zaznamenané).
      final live = await liveSensorFamilies();
      if (mounted) {
        setState(() {
          _sessions = s;
          _liveFamilies = live;
        });
      }
    } catch (_) {
      // Tichá chyba — karta se prostě nezobrazí (stejně jako u náplně pera).
    }
  }

  @override
  Widget build(BuildContext context) {
    // Vypadnou jen senzory, které jsou PO životnosti A NIC z nich nechodí,
    // zatímco JINÝ senzor měří (viz hlavička souboru). Když neměří nic, projde
    // sem všechno i s výzvou k zaznamenání výměny.
    final sessions = _sessions
        .where(
          (s) => !SensorSessionService.isSupersededByLiveSensor(
            s,
            liveFamilies: _liveFamilies,
          ),
        )
        .toList();
    // Nenastaveno = karta neexistuje. Žádný přepínač, žádné otravování.
    if (sessions.isEmpty) return const SizedBox.shrink();
    // T2-A (O2b A): skrytá karta jen při varování.
    if (widget.onlyWhenWarning &&
        !sessions.any(sensorSessionNeedsAttention)) {
      return const SizedBox.shrink();
    }

    final theme = Theme.of(context);
    // Název modelu se do prvního řádku píše, JEN když běží víc senzorů —
    // jinak by se karta jednoho senzoru změnila oproti dnešku.
    final multi = sessions.length > 1;
    final rows = <Widget>[];
    for (var i = 0; i < sessions.length; i++) {
      if (i > 0) {
        rows.add(
          Padding(
            padding: const EdgeInsets.symmetric(vertical: 8),
            child: Divider(height: 1, color: theme.colorScheme.outlineVariant),
          ),
        );
      }
      rows.add(_row(context, sessions[i], showLabel: multi));
    }

    final card = Padding(
      padding: const EdgeInsets.only(bottom: 8),
      child: Card(
        child: InkWell(
          // Klepnutí vede na Menu → Senzory, kde je zadání výměny.
          onTap: () => context.push('/sensor'),
          borderRadius: BorderRadius.circular(12),
          child: Padding(
            padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 10),
            child: Column(
              mainAxisSize: MainAxisSize.min,
              crossAxisAlignment: CrossAxisAlignment.start,
              children: rows,
            ),
          ),
        ),
      ),
    );
    if (!widget.onlyWhenWarning) return card;
    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [const DashboardHiddenWarningNote(), card],
    );
  }

  /// Jeden běžící senzor. [showLabel] = předřaď název modelu (běží jich víc,
  /// jinak by nebylo poznat, kterému senzoru odpočet patří).
  ///
  /// ⚠️ Odpočet ani formulace se tu NEPOČÍTAJÍ — jde to přes
  /// `SensorSessionService.evaluate/statusText/endsText`, jediné místo pravdy.
  Widget _row(
    BuildContext context,
    SensorSession session, {
    required bool showLabel,
  }) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final life = SensorSessionService.evaluate(session);
    final color = switch (life.state) {
      SensorState.ok => context.gb.good,
      SensorState.ending => context.gb.warn,
      // Přetečení = žlutá + přiznaná nejistota, ne červený alarm.
      SensorState.overdue => context.gb.warn,
    };
    final label = sensorPresetLabel(session.sensorType);

    return Column(
      mainAxisSize: MainAxisSize.min,
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Row(
          children: [
            Icon(Icons.sensors, size: 16, color: color),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                showLabel
                    ? '$label · ${sensorStatusText(l10n, life)}'
                    : sensorStatusText(l10n, life),
                style: theme.textTheme.bodyMedium?.copyWith(
                  color: color,
                  fontWeight: FontWeight.w600,
                ),
              ),
            ),
            Icon(
              Icons.chevron_right,
              size: 18,
              color: theme.colorScheme.outline,
            ),
          ],
        ),
        const SizedBox(height: 6),
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            // Ubývá (jako náplň pera), NE přibývá — viz remainingFraction.
            value: life.remainingFraction(session.durationDays),
            minHeight: 5,
            backgroundColor: theme.colorScheme.surfaceContainerHighest,
            valueColor: AlwaysStoppedAnimation<Color>(color),
          ),
        ),
        const SizedBox(height: 4),
        Text(
          // ⚠️ Konec se ukazuje VČETNĚ HODINY (`sensorEndsText`).
          // Dokud tu bylo jen datum, četl si to člověk jako kalendářní
          // dny a proti odpočtu v celých 24h blocích mu to vycházelo
          // o den jinak. Přetečení navíc ukáže i čas nasazení — to je
          // to, co appka ví jistě.
          life.isOverdue
              ? l10n.sensorStatusAppliedEnds(
                  textDneNasazeniSenzoru(session.startedAt, l10n),
                  sensorEndsText(l10n, life),
                )
              : '$label · ${sensorEndsText(l10n, life)}',
          style: theme.textTheme.bodySmall?.copyWith(
            color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
          ),
        ),
      ],
    );
  }
}
