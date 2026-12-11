// Sledování životnosti senzoru — UI pro Menu → Senzory (CGM).
//
// Návrh: `docs/DESIGN-sledovani-zivotnosti-senzoru-2026-07-30.md`.
//
// Obsahuje:
//   • [SensorSessionHubCard] — karta „Výměna senzoru" v senzor hubu
//     (stav + tlačítko „Vyměněn teď" + úprava + návrh z LibreLinkUp),
//   • [showSensorChangeSheet] — modal s EDITOVATELNÝM časem a délkou,
//   • [askSensorSupplyDeduction] — dotaz „Odečíst 1 senzor ze zásob?".
//
// ⚠️ ZÁSOBY SE VŽDY PTAJÍ (majitel): „jen ať se to ptá ok? aby náhodou člověk
// neodečetl zásoby dvakrát — omylem že to jednou udělá on ručně a pak ještě
// tady". Fail-safe směr = NEODEČÍST (raději zásoba navíc než falešně prázdný
// sklad). Nikde v kódu proto není cesta, která by `consume()` zavolala bez
// explicitního klepnutí uživatele.
//
// ⚠️ AUTOMATICKÁ DETEKCE (Libre) taky JEN NAVRHUJE. LibreLinkUp vrací
// `sensor.sn` (sérium) a `sensor.a` (čas aktivace) — z toho start session
// odvodit lze, ale zakládá ji až potvrzení uživatele (konzistentní s pravidlem
// u zásob). Dexcom přes Share sensor info nevrací → tam vždy ruční zadání.
import 'package:dio/dio.dart' show DioException;
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';

import 'package:mobile/core/services/cgm_source_priority.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/sensor_reminder_service.dart';
import 'package:mobile/core/services/sensor_session_service.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/dao/glucose_reading_dao.dart';
import 'package:mobile/data/repositories/supplies_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

/// Modely senzorů nabízené v dialogu (label + výchozí životnost).
///
/// ⚠️ DÉLKY SE TU NEOPISUJÍ. Berou se z
/// [SensorSessionService.defaultDurationDays], aby katalog v UI nemohl utéct
/// od toho, čím se odpočet doopravdy počítá (Libre 2 Plus šel 14 → 15 a
/// takové změny se dřív musely psát na dvě místa). Uživatel je pořád smí
/// v dialogu přepsat.
final List<({String key, String label, int days})> kSensorPresets = [
  for (final key in const <String>[
    'libre2plus',
    'libre3',
    // D-2 (25. 11. 2026): 3 Plus chyběl ⇒ uživatel volil „Libre 3“ se 14 dny
    // místo 15. Délka z `defaultDurationDays` (15).
    'libre3plus',
    'dexcom_one_plus',
    // G7 chyběl — jeho uživatel neměl co vybrat, takže mu v poli zůstalo
    // fallback 14 (Libre) místo 10.
    'dexcom_g7',
    // 🔌 Vlna Syai (S1, 27. 10. 2026): Syai Tag (14 dní).
    'syai_tag',
  ])
    (
      key: key,
      // ⚠️ Ani NÁZVY se tu neopisují — jinak by se nabídka v dialogu rozešla
      // s tím, co o senzoru říká karta a připomínka.
      label: SensorSessionService.labelFor(key),
      days: SensorSessionService.defaultDurationFor(key),
    ),
];

/// Název modelu senzoru. ⚠️ Katalog názvů bydlí v
/// [SensorSessionService.modelLabels] — tady je jen průchozí alias, aby se
/// karta a text připomínky nemohly rozejít (připomínka o UI katalogu neví,
/// běží i z background isolatu).
String sensorPresetLabel(String? key) => SensorSessionService.labelFor(key);

/// Nápověda k poli „Životnost (dní)" — skládá se z [kSensorPresets], ať
/// nezůstane viset na staré hodnotě, když se katalog změní.
String sensorDurationHelperText() =>
    kSensorPresets.map((p) => '${p.label} ${p.days}').join(' · ');

// ─────────────────────────────────────────────────── karta v senzor hubu
/// Karta „Výměna senzoru" pro Menu → Senzory. Ukazuje aktuální stav
/// (vč. přetečení) a nabízí zadání výměny.
///
/// ⚠️ SOUBĚŽNÉ SENZORY (8/2026): karta zvládne víc běžících senzorů zároveň
/// (Libre + Dexcom). Každý má SVŮJ odpočet, SVOJE tlačítko „Vyměnit" a SVOJI
/// připomínku — výměna jednoho se toho druhého ANI NEDOTKNE. S jediným
/// běžícím senzorem vypadá karta i chová se přesně jako dřív.
class SensorSessionHubCard extends StatefulWidget {
  const SensorSessionHubCard({super.key});

  @override
  State<SensorSessionHubCard> createState() => _SensorSessionHubCardState();
}

class _SensorSessionHubCardState extends State<SensorSessionHubCard> {
  List<SensorSession> _sessions = const <SensorSession>[];

  /// Rodiny, ze kterých právě chodí data — viz [liveSensorFamilies]. Na hubu se
  /// podle nich NIC neskrývá (je to obrazovka na správu senzorů, řádek tu musí
  /// zůstat, aby šel senzor ukončit) — mění se jen VĚTA, ať dvě obrazovky
  /// netvrdí o témž senzoru něco jiného.
  Set<String> _liveFamilies = const <String>{};
  DetectedSensor? _detected;
  bool _loading = true;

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
      final svc = getIt<SensorSessionService>();
      // ⚠️ getActive(), ne getCurrent(): druhý běžící senzor se nesmí zamlčet.
      final sessions = await svc.getActive();
      final live = await liveSensorFamilies();
      // Návrh z LLU: primárně ze serveru (poller běží 24/7 i bez telefonu),
      // fallback z telefonní LLU cesty (uživatel nemusí mít LLU připojené na
      // serveru). Fail-open: chyba = prostě bez návrhu.
      final fromServer = await svc.fetchDetected();
      final detected = fromServer ?? await _localLluCandidate(svc);
      if (!mounted) return;
      setState(() {
        _sessions = sessions;
        _liveFamilies = live;
        _detected =
            (detected != null && !detected.alreadyTracked) ? detected : null;
        _loading = false;
      });
    } catch (_) {
      if (mounted) setState(() => _loading = false);
    }
  }

  /// Fallback detekce z TELEFONNÍ LLU cesty ([LibreLinkUpService.sensorInfo]),
  /// když server o Libre connection neví. Stejná data (`sensor.sn` + `sensor.a`
  /// z `/llu/connections`), jen jiný zdroj. Pole `sensor.w` se ZÁMĚRNĚ nebere
  /// jako životnost — mobil ho pozoroval jako 60 (= minuty warm-upu, ne dny).
  Future<DetectedSensor?> _localLluCandidate(SensorSessionService svc) async {
    try {
      if (!getIt.isRegistered<LibreLinkUpService>()) return null;
      final info = getIt<LibreLinkUpService>().sensorInfo;
      final activated = info?.activatedAt;
      if (info == null || activated == null) return null;
      final serial = info.serialNumber.isEmpty ? null : info.serialNumber;
      final tracked = await svc.isActivationTracked(
        sensorSerial: serial,
        activatedAt: activated,
        // ⚠️ LLU hlásí VÝHRADNĚ Libre. Bez tohohle omezení by stačilo nasadit
        // Dexcom pár hodin před Librem a shoda „podle času" by detekci Libre
        // umlčela („to už mám"), přestože o něm appka nic neví.
        family: 'libre',
      );
      return DetectedSensor(
        activatedAt: activated,
        sensorSerial: serial,
        alreadyTracked: tracked,
        suggestedDurationDays:
            SensorSessionService.defaultDurationFor('libre2plus'),
      );
    } catch (_) {
      return null;
    }
  }

  Future<void> _openSheet({
    SensorSession? existing,
    SensorSession? replaces,
    bool addAnother = false,
  }) async {
    final created = await showSensorChangeSheet(
      context,
      existing: existing,
      replaces: replaces,
      addAnother: addAnother,
    );
    if (!mounted) return;
    // Dotaz na zásoby jen u NOVÉ výměny (úprava času/délky nic nespotřebovala).
    if (created != null) await askSensorSupplyDeduction(context, created);
    if (mounted) await _load();
  }

  Future<void> _acceptDetected() async {
    final d = _detected;
    if (d == null) return;
    final svc = getIt<SensorSessionService>();
    // ⚠️ LLU hlásí Libre → smí ukončit jen běžící LIBRE (nebo session bez
    // určeného typu, což je skoro jistě on). Kdyby se sáhlo na „poslední
    // běžící" jako dřív, potvrzení návrhu by uživateli ukončilo DEXCOM.
    final libre = await svc.activeForFamily('libre');
    final created = libre == null
        ? await svc.addSensor(
            startedAt: d.activatedAt,
            durationDays: d.suggestedDurationDays,
            sensorType: 'libre2plus',
            source: 'auto_llu',
            sensorSerial: d.sensorSerial,
          )
        : await svc.replaceSensor(
            startedAt: d.activatedAt,
            durationDays: d.suggestedDurationDays,
            sensorType: 'libre2plus',
            source: 'auto_llu',
            sensorSerial: d.sensorSerial,
            replacesSessionId: libre.id,
          );
    await _rescheduleReminders();
    if (!mounted) return;
    // Zásoby i tady VŽDY jen s dotazem.
    await askSensorSupplyDeduction(context, created);
    if (mounted) await _load();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    if (_loading) {
      return const AppCard(
        child: SizedBox(
          height: 48,
          child: Center(child: CircularProgressIndicator(strokeWidth: 2)),
        ),
      );
    }

    final sessions = _sessions;
    final children = <Widget>[];

    if (sessions.isEmpty) {
      children.addAll([
        Text(
          l10n.sensorCardTrackingTitle,
          style: DT.title(color: context.gb.text, fontSize: 16),
        ),
        const SizedBox(height: DT.s2),
        Text(
          l10n.sensorCardTrackingIntro,
          style: DT.body(color: context.gb.text2, fontSize: 13),
        ),
        const SizedBox(height: DT.s3),
        Row(
          children: [
            Expanded(
              child: FilledButton.icon(
                onPressed: () => _openSheet(),
                icon: const Icon(Icons.swap_horiz, size: 18),
                label: Text(l10n.sensorCardReplacedNow),
              ),
            ),
          ],
        ),
      ]);
    } else {
      for (var i = 0; i < sessions.length; i++) {
        if (i > 0) {
          children.addAll([
            const SizedBox(height: DT.s3),
            Divider(height: 1, color: context.gb.surface3),
            const SizedBox(height: DT.s3),
          ]);
        }
        children.add(_sensorBlock(l10n, sessions[i]));
      }
      // Druhý senzor se přidává VĚDOMĚ — nikdy se nezaloží sám. „Vyměněn teď"
      // u konkrétního senzoru ukončí jen jeho, tohle neukončí nic.
      children.addAll([
        const SizedBox(height: DT.s2),
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            onPressed: () => _openSheet(addAnother: true),
            icon: const Icon(Icons.add, size: 18),
            label: Text(l10n.sensorCardAddAnother),
          ),
        ),
      ]);
    }

    // Návrh z LibreLinkUp — NIKDY se nezaloží tiše, vždy s potvrzením.
    final detected = _detected;
    if (detected != null) {
      children.addAll([
        const SizedBox(height: DT.s3),
        Container(
          padding: const EdgeInsets.all(DT.s3),
          decoration: BoxDecoration(
            color: context.gb.infoTint,
            borderRadius: BorderRadius.circular(DT.rBtn),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Text(
                detected.sensorSerial == null
                    ? l10n.sensorCardDetected(
                        textDatumCasuSenzoru(l10n, detected.activatedAt),
                      )
                    : l10n.sensorCardDetectedSerial(
                        textDatumCasuSenzoru(l10n, detected.activatedAt),
                        detected.sensorSerial!,
                      ),
                style: DT.body(color: context.gb.text, fontSize: 13),
              ),
              const SizedBox(height: DT.s2),
              Row(
                children: [
                  TextButton(
                    onPressed: () => setState(() => _detected = null),
                    child: Text(l10n.sensorCardNotNow),
                  ),
                  const Spacer(),
                  FilledButton(
                    onPressed: _acceptDetected,
                    child: Text(l10n.sensorCardUse),
                  ),
                ],
              ),
            ],
          ),
        ),
      ]);
    }

    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        mainAxisSize: MainAxisSize.min,
        children: children,
      ),
    );
  }

  /// Blok JEDNOHO běžícího senzoru: stav + odpočet + vlastní tlačítka.
  ///
  /// ⚠️ „Vyměněn teď" tady vždycky ukončí **jen tenhle** senzor
  /// ([SensorSession.id] jde do `replacesSessionId`). Dokud existoval jediný
  /// senzor, ukončovaly se „všechny běžící", což je při dvou souběžných tichá
  /// ztráta toho druhého i jeho připomínky.
  Widget _sensorBlock(AppLocalizations l10n, SensorSession session) {
    final life = SensorSessionService.evaluate(session);
    // Přeteklý senzor, který nehlásí data, zatímco měří jiný → jen konstatování
    // stavu místo výzvy „zaznamenejte výměnu" (viz [isSupersededByLiveSensor]).
    final superseded = SensorSessionService.isSupersededByLiveSensor(
      session,
      liveFamilies: _liveFamilies,
    );
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      mainAxisSize: MainAxisSize.min,
      children: [
        Row(
          children: [
            Icon(Icons.sensors, size: 18, color: _stateColor(context, life.state)),
            const SizedBox(width: DT.s2),
            Expanded(
              child: Text(
                sensorPresetLabel(session.sensorType),
                style: DT.title(color: context.gb.text, fontSize: 16),
              ),
            ),
            if (session.source == 'auto_llu')
              Icon(Icons.auto_awesome, size: 14, color: context.gb.text3),
          ],
        ),
        const SizedBox(height: DT.s2),
        Text(
          sensorStatusText(l10n, life, supersededByLiveSensor: superseded),
          style: DT.body(color: _stateColor(context, life.state), fontSize: 14),
        ),
        const SizedBox(height: DT.s1),
        Text(
          // Životnost je vidět schválně — je to jediné místo, kde si uživatel
          // ověří, že Dexcomu appka nepočítá Libre délku (10 vs 14/15 dní).
          l10n.sensorCardAppliedLifetime(
            textDatumCasuSenzoru(l10n, session.startedAt),
            session.durationDays,
          ),
          style: DT.body(color: context.gb.text3, fontSize: 12),
        ),
        Text(
          // Stejný přesný konec jako na dashboardu — jedna věta, jeden zdroj.
          sensorEndsText(l10n, life),
          style: DT.body(color: context.gb.text3, fontSize: 12),
        ),
        const SizedBox(height: DT.s3),
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            // Ubývá (jako náplň pera), NE přibývá — viz remainingFraction.
            value: life.remainingFraction(session.durationDays),
            minHeight: 6,
            backgroundColor: context.gb.surface3,
            valueColor: AlwaysStoppedAnimation<Color>(_stateColor(context, life.state)),
          ),
        ),
        const SizedBox(height: DT.s3),
        Row(
          children: [
            Expanded(
              child: FilledButton.icon(
                onPressed: () => _openSheet(replaces: session),
                icon: const Icon(Icons.swap_horiz, size: 18),
                label: Text(l10n.sensorCardReplacedNow),
              ),
            ),
            const SizedBox(width: DT.s2),
            OutlinedButton(
              onPressed: () => _openSheet(existing: session),
              child: Text(l10n.sensorCardEdit),
            ),
          ],
        ),
      ],
    );
  }
}

// ───────────────────────────────────────────────────── sdílené helpery
Color _stateColor(BuildContext context, SensorState state) => switch (state) {
      SensorState.ok => context.gb.good,
      SensorState.ending => context.gb.warn,
      // PŘETEČENÍ: žlutá (ne červená — není to alarm, je to nejistota v ručně
      // udržovaném údaji). Barva zůstává i tehdy, když se výzva ke zaznamenání
      // výměny ztlumí, protože měří jiný senzor — stav je pořád „po životnosti".
      SensorState.overdue => context.gb.warn,
    };

/// Text stavu senzoru. ⚠️ Formulace i výpočet bydlí v
/// [SensorSessionService.statusText] — tady je jen průchozí alias, ať se
/// nedají rozejít (dřív měl detail Libre vlastní, jiný odpočet).
String sensorStatusText(
  AppLocalizations l10n,
  SensorLifetime life, {
  bool supersededByLiveSensor = false,
}) =>
    SensorSessionService.statusText(
      l10n,
      life,
      supersededByLiveSensor: supersededByLiveSensor,
    );

/// Které RODINY senzorů (`'libre'` / `'dexcom'`) uživateli PRÁVĚ TEĎ měří?
///
/// ⭐ POZITIVNÍ DETEKCE: „aktivní senzor" = **dorazila z něj nedávná hodnota**
/// ([SensorSessionService.liveDataMaxAge]), ne „má zaznamenanou životnost, která
/// ještě neuplynula". Evidence lže — senzor může mít platnou session a přitom
/// ležet v šuplíku; hodnota v databázi je důkaz, že čidlo doopravdy měří.
/// (`docs/KB-PRAVIDLO-pozitivni-detekce-2026-07-30.md`.)
///
/// Nejnovější čtení per zdroj se počítá `CgmSourceSelector.candidates` — týmž
/// kódem jako arbitráž „která hodnota je ta aktuální", takže se seznam zdrojů
/// nemůže rozejít s registrem (ruční zadání a kalibrace se odfiltrují samy).
///
/// ⛔ S ALARMY ANI S VÝBĚREM ZOBRAZENÉ GLYKÉMIE TOHLE NIC NEDĚLÁ. Slouží jen
/// k rozhodnutí, jestli má smysl připomínat zapomenutou výměnu senzoru.
///
/// Fail-safe: jakákoli chyba → prázdná množina = „nevíme o žádném živém
/// senzoru" = připomínky se chovají jako dřív (radši šum než mlčení).
Future<Set<String>> liveSensorFamilies() async {
  try {
    if (!getIt.isRegistered<GlucoseReadingDao>()) return const <String>{};
    final rows = await getIt<GlucoseReadingDao>().getRecentForArbitration(
      lookback: SensorSessionService.liveDataMaxAge,
      // Limit musí pohodlně pokrýt celé okno i při nejhustší kadenci (Libre
      // ~64/h): dotaz řadí od NEJNOVĚJŠÍCH, takže malý limit by uřízl pomalejší
      // zdroj a ten by falešně vypadal jako mrtvý.
      limit: 500,
    );
    final now = DateTime.now();
    final families = <String>{};
    for (final c in CgmSourceSelector.candidates(
      rows.map(
        (r) => CgmRowLike(
          source: r.source,
          value: r.value,
          timestamp: r.timestamp,
          isCalibration: r.isCalibration,
        ),
      ),
    )) {
      if (now.difference(c.timestamp) > SensorSessionService.liveDataMaxAge) {
        continue;
      }
      final family = SensorSessionService.familyOfSourceId(c.sourceId);
      if (family != null) families.add(family);
    }
    return families;
  } catch (_) {
    return const <String>{};
  }
}

/// Text s přesným koncem životnosti — viz [SensorSessionService.endsText].
String sensorEndsText(AppLocalizations l10n, SensorLifetime life) =>
    SensorSessionService.endsText(life, l10n: l10n);

/// Odpočet ZAZNAMENANÉ session pro detail JEDNOHO senzoru (Libre, Dexcom, …).
///
/// ⚖️ SYMETRIE (8/2026): tenhle widget je SPOLEČNÝ pro všechny detaily
/// senzorů. Do teď měl odpočet životnosti jen Libre detail — Dexcom detail
/// neměl žádný, takže „kolik zbývá" se dalo zjistit jen u jednoho ze dvou
/// senzorů. A Libre detail navíc jako jediná obrazovka nevěděl o
/// [SensorSessionService.isSupersededByLiveSensor], takže o témž senzoru
/// tvrdil „možná jste zapomněl(a) zaznamenat výměnu" ve chvíli, kdy hub
/// i dashboard už mlčely.
///
/// [liveFamilies] = rodiny, ze kterých REÁLNĚ chodí data ([liveSensorFamilies]).
/// Prázdná množina = „o žádném živém senzoru nevíme" → text zůstává v plné,
/// vyzývající podobě (fail-safe: radši šum než mlčení).
///
/// ⚠️ Čísla ani věty se tu NEPOČÍTAJÍ — všechno jde přes [SensorSessionService].
class TrackedSensorLifetime extends StatelessWidget {
  const TrackedSensorLifetime({
    required this.session,
    this.liveFamilies = const <String>{},
    super.key,
  });

  final SensorSession session;
  final Set<String> liveFamilies;

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final life = SensorSessionService.evaluate(session);
    final superseded = SensorSessionService.isSupersededByLiveSensor(
      session,
      liveFamilies: liveFamilies,
    );
    // Barva se ztlumením NEMĚNÍ — stav je pořád „po životnosti" (viz
    // [_stateColor]). Mění se jen věta.
    final color = _stateColor(context, life.state);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        ClipRRect(
          borderRadius: BorderRadius.circular(4),
          child: LinearProgressIndicator(
            // Ubývá (jako náplň pera), NE přibývá — viz remainingFraction.
            value: life.remainingFraction(session.durationDays),
            backgroundColor: theme.colorScheme.surfaceContainerHighest,
            valueColor: AlwaysStoppedAnimation<Color>(color),
            minHeight: 10,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          '${sensorStatusText(l10n, life, supersededByLiveSensor: superseded)} · '
          '${sensorEndsText(l10n, life)}',
          style: theme.textTheme.bodySmall
              ?.copyWith(color: color, fontWeight: FontWeight.bold),
        ),
      ],
    );
  }
}

/// Datum a čas nasazení / konce senzoru podle jazyka appky.
/// ⭐ U4 (11. 10. 2026): dřív natvrdo český tvar „6. 9. 2026 08:05" i v EN
/// (EN teď „6/9/2026 08:05", vzor U3-3 `sensorStatusDayMonth`).
/// ⛔ Hodnota beze změny (žádný převod časového pásma navíc).
String textDatumCasuSenzoru(AppLocalizations l10n, DateTime d) {
  String two(int n) => n.toString().padLeft(2, '0');
  return l10n.sensorDateTime(
    d.day,
    d.month,
    d.year,
    '${two(d.hour)}:${two(d.minute)}',
  );
}

/// Přeplánuj připomínky podle AKTUÁLNÍHO stavu úložiště.
///
/// ⚠️ Vždycky se přeplánovává CELÁ sada běžících senzorů, ne jen ten právě
/// změněný. `SensorReminderService.rescheduleAll` nejdřív vyčistí celé pásmo
/// ID, takže poslat mu jen jeden senzor by tomu druhému připomínku zrušilo.
Future<void> _rescheduleReminders() async {
  try {
    if (!getIt.isRegistered<SensorReminderService>()) return;
    final active = await getIt<SensorSessionService>().getActive();
    await getIt<SensorReminderService>().rescheduleAll(active);
  } catch (_) {
    // Fail-open: bez připomínky se karta pořád počítá správně.
  }
}

// ─────────────────────────────────────────────── modal „Výměna senzoru"
/// Modal pro zadání výměny senzoru.
///
/// Režimy (vzájemně se vylučují):
///   * [existing] != null → **úprava** existující session (nezakládá novou),
///   * [addAnother] = true → **přidání DALŠÍHO** souběžného senzoru; nic se
///     neukončuje,
///   * [replaces] != null → **výměna konkrétního** senzoru (ukončí se jen on),
///   * nic z toho → výměna jako dřív (ukončí VŠECHNY běžící). Tohle je
///     výchozí chování kvůli zpětné kompatibilitě; volá se, jen když žádný
///     senzor neběží.
///
/// Vrací **nově založenou session** (→ volající se MÁ zeptat na odečet ze
/// zásob přes [askSensorSupplyDeduction]), nebo null při úpravě/zrušení.
Future<SensorSession?> showSensorChangeSheet(
  BuildContext context, {
  SensorSession? existing,
  SensorSession? replaces,
  bool addAnother = false,
}) {
  return showModalBottomSheet<SensorSession>(
    context: context,
    isScrollControlled: true,
    builder: (_) => _SensorChangeSheet(
      existing: existing,
      replaces: replaces,
      addAnother: addAnother,
    ),
  );
}

class _SensorChangeSheet extends StatefulWidget {
  const _SensorChangeSheet({
    this.existing,
    this.replaces,
    this.addAnother = false,
  });

  final SensorSession? existing;

  /// Senzor, který se vyměňuje (ukončí se jen tenhle). null = všechny běžící.
  final SensorSession? replaces;

  /// true = přidává se DALŠÍ souběžný senzor, nic se neukončuje.
  final bool addAnother;

  @override
  State<_SensorChangeSheet> createState() => _SensorChangeSheetState();
}

class _SensorChangeSheetState extends State<_SensorChangeSheet> {
  late DateTime _startedAt;
  late TextEditingController _daysCtrl;
  String? _presetKey;
  bool _saving = false;
  bool _prefilled = false;
  bool _userEditedDays = false;

  bool get _isEdit => widget.existing != null;
  bool get _isAdd => widget.addAnother;

  @override
  void initState() {
    super.initState();
    final e = widget.existing;
    // „Vyměněn TEĎ" = předvyplněné aktuální datum a čas, ale EDITOVATELNÉ
    // („jeden nikdy neví, kdy to budu chtít zadávat").
    _startedAt = e?.startedAt ?? DateTime.now();
    _presetKey = e?.sensorType;
    _daysCtrl = TextEditingController(
      text: '${e?.durationDays ?? SensorSessionService.fallbackDurationDays}',
    );
    if (e == null) _prefillNew();
  }

  /// Předvyplnění NOVÉ výměny. Pořadí zdrojů — vyhrává první, který něco ví:
  ///
  ///   1. **poslední zaznamenaná session** — nejlepší odhad („člověk používá
  ///      pořád stejný senzor") a jediný zdroj, který přežije ztrátu
  ///      `sensor_type` z wizardu (nastavení se na nový telefon nemusí
  ///      přenést),
  ///   2. `sensor_type` z wizardu ('libre2' → Libre 2 Plus, 'dexcom' → ONE+),
  ///   3. nic → v poli zůstane fallback 14 dní.
  ///
  /// ⚠️ Bod 1 je oprava konkrétní pasti: uživatel Dexcomu, který krok CGM ve
  /// wizardu neprošel (nebo se mu `sensor_type` nesynchronizoval a spadl na
  /// výchozí 'none'), dostal předvyplněných **14 dní — tedy LIBRE životnost
  /// pro DEXCOM senzor**, o čtyři dny delší, než senzor vydrží.
  ///
  /// Uživatelův vlastní zásah do pole má vždycky přednost ([_userEditedDays]).
  ///   0. **senzor, který se vyměňuje** ([_SensorChangeSheet.replaces]) —
  ///      u dvou souběžných je to jediný spolehlivý zdroj; „poslední session"
  ///      by při výměně Dexcomu klidně nabídla Libre,
  ///   0b. **přidávám další senzor** → model rodiny, která ZROVNA NEBĚŽÍ
  ///      (k běžícímu Libre se skoro jistě přidává Dexcom, ne druhé Libre).
  Future<void> _prefillNew() async {
    String? preset;
    // 0. Výměna konkrétního senzoru — vyměňuje se za stejný model.
    preset = SensorSessionService.presetForWizardSensorType(
      widget.replaces?.sensorType,
    );
    try {
      final svc = getIt<SensorSessionService>();
      if (preset == null && _isAdd) {
        // 0b. Nabídni rodinu, která teď neběží.
        final running = <String>{};
        for (final s in await svc.getActive()) {
          final f = SensorSessionService.familyOf(s.sensorType);
          if (f != null) running.add(f);
        }
        for (final p in kSensorPresets) {
          final f = SensorSessionService.familyOf(p.key);
          if (f != null && !running.contains(f)) {
            preset = p.key;
            break;
          }
        }
      }
      // 1. getAll() vrací nejnovější první.
      if (preset == null) {
        for (final s in await svc.getAll()) {
          final key =
              SensorSessionService.presetForWizardSensorType(s.sensorType);
          if (key != null) {
            preset = key;
            break;
          }
        }
      }
    } catch (_) {
      // Lokální úložiště nedostupné → zkusíme wizard.
    }
    if (preset == null) {
      try {
        preset = SensorSessionService.presetForWizardSensorType(
          await getIt<UserSettingsService>().getSensorType(),
        );
      } catch (_) {
        // Bez prefillu se jen zobrazí fallback 14 dní.
      }
    }
    final key = preset;
    if (!mounted || key == null || _prefilled || _userEditedDays) return;
    setState(() {
      _prefilled = true;
      _presetKey = key;
      _daysCtrl.text = '${SensorSessionService.defaultDurationFor(key)}';
    });
  }

  @override
  void dispose() {
    _daysCtrl.dispose();
    super.dispose();
  }

  Future<void> _pickDateTime() async {
    final now = DateTime.now();
    // Zpětné zadání povolené (typicky pár dní), do budoucna ne.
    var first = now.subtract(const Duration(days: 60));
    // POZOR: showDatePicker ASERTUJE first ≤ initial ≤ last. U úpravy staré
    // session (nasazena před víc než 60 dny) by neošetřený initialDate shodil
    // obrazovku → meze radši roztáhneme podle uložené hodnoty.
    if (_startedAt.isBefore(first)) first = _startedAt;
    final initial = _startedAt.isAfter(now) ? now : _startedAt;
    final date = await showDatePicker(
      context: context,
      initialDate: initial,
      firstDate: first,
      lastDate: now,
    );
    if (date == null || !mounted) return;
    final time = await showTimePicker(
      context: context,
      initialTime: TimeOfDay.fromDateTime(_startedAt),
    );
    if (!mounted) return;
    final t = time ?? TimeOfDay.fromDateTime(_startedAt);
    final picked =
        DateTime(date.year, date.month, date.day, t.hour, t.minute);
    setState(() {
      // Čas z budoucnosti = překlep (senzor nasazený „zítra"). Ořízneme na
      // teď, ať odpočet neukazuje víc dní, než je životnost.
      _startedAt = picked.isAfter(DateTime.now()) ? DateTime.now() : picked;
    });
  }

  int get _days {
    final parsed = int.tryParse(_daysCtrl.text.trim());
    return SensorSessionService.clampDuration(parsed);
  }

  Future<void> _submit() async {
    final l10n = AppLocalizations.of(context)!;
    setState(() => _saving = true);
    final svc = getIt<SensorSessionService>();
    try {
      if (_isEdit) {
        await svc.updateSession(
          widget.existing!.id,
          startedAt: _startedAt,
          durationDays: _days,
          sensorType: _presetKey,
        );
        // Připomínky se přeplánují z ULOŽENÉHO stavu (viz
        // [_rescheduleReminders]) — návratová hodnota už k tomu není potřeba.
        await _rescheduleReminders();
        if (!mounted) return;
        // Úprava = žádná nová spotřeba → volajícímu nevracíme session,
        // takže se na odečet ze zásob NEPTÁ.
        Navigator.of(context).pop();
        return;
      }

      // ⚠️ Přidání DALŠÍHO senzoru nesmí ukončit ten běžící; výměna ukončí
      // jen ten, u kterého uživatel klepl (`replaces`). `replacesSessionId:
      // null` = staré chování „ukonči všechny běžící" a nastane jen tehdy,
      // když žádný senzor neběží.
      final created = _isAdd
          ? await svc.addSensor(
              startedAt: _startedAt,
              durationDays: _days,
              sensorType: _presetKey,
            )
          : await svc.replaceSensor(
              startedAt: _startedAt,
              durationDays: _days,
              sensorType: _presetKey,
              replacesSessionId: widget.replaces?.id,
            );
      await _rescheduleReminders();
      if (!mounted) return;
      // Zavři modal PŘED dotazem na zásoby, ať se dialogy nepřekrývají —
      // dotaz položí volající nad svým kontextem.
      Navigator.of(context).pop(created);
    } catch (e) {
      if (!mounted) return;
      setState(() => _saving = false);
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sensorCardSaveFailed)),
      );
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    final bottomInset = MediaQuery.of(context).viewInsets.bottom;
    final endsAt = _startedAt.add(Duration(days: _days));

    return Padding(
      padding: EdgeInsets.fromLTRB(16, 16, 16, 16 + bottomInset),
      child: SingleChildScrollView(
        child: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Row(
              children: [
                Icon(Icons.sensors, color: theme.colorScheme.primary),
                const SizedBox(width: 10),
                Expanded(
                  child: Text(
                    _isEdit
                        ? l10n.sensorCardSheetTitleEdit
                        : _isAdd
                            ? l10n.sensorCardSheetTitleAdd
                            : l10n.sensorCardSheetTitleChange,
                    style: theme.textTheme.titleLarge,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 6),
            Text(
              _isAdd
                  // Aby bylo předem jasné, že tenhle krok NIC neukončuje —
                  // uživatel si nemá myslet, že přišel o ten první senzor.
                  ? l10n.sensorCardSheetAddHint
                  : l10n.sensorCardSheetCheckHint,
              style: theme.textTheme.bodyMedium?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
            const SizedBox(height: 16),

            // Model senzoru — přednastaví životnost, ale nepřebíjí ruční úpravu.
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: kSensorPresets.map((p) {
                return ChoiceChip(
                  label: Text(p.label),
                  selected: _presetKey == p.key,
                  onSelected: (_) => setState(() {
                    _presetKey = p.key;
                    _daysCtrl.text = '${p.days}';
                    // Volba modelu je vědomá akce → asynchronní prefill,
                    // který doběhne až po ní, ji nesmí přebít.
                    _prefilled = true;
                  }),
                );
              }).toList(),
            ),
            const SizedBox(height: 12),

            // Čas nasazení — EDITOVATELNÝ (zpětné zadání je běžné).
            OutlinedButton.icon(
              onPressed: _saving ? null : _pickDateTime,
              icon: const Icon(Icons.schedule),
              label: Text(l10n.sensorCardAppliedAt(textDatumCasuSenzoru(l10n, _startedAt))),
            ),
            const SizedBox(height: 12),

            TextField(
              controller: _daysCtrl,
              keyboardType: TextInputType.number,
              inputFormatters: [FilteringTextInputFormatter.digitsOnly],
              decoration: InputDecoration(
                labelText: l10n.sensorCardLifetimeDaysLabel,
                helperText: sensorDurationHelperText(),
                border: const OutlineInputBorder(),
              ),
              // Jakmile do pole uživatel sáhne, prefill už ho nesmí přepsat.
              onChanged: (_) => setState(() => _userEditedDays = true),
            ),
            const SizedBox(height: 8),
            Text(
              l10n.sensorCardEndsAt(textDatumCasuSenzoru(l10n, endsAt)),
              style: theme.textTheme.bodySmall?.copyWith(
                color: theme.colorScheme.onSurface.withValues(alpha: 0.6),
              ),
            ),
            const SizedBox(height: 16),

            Row(
              children: [
                Expanded(
                  child: OutlinedButton(
                    onPressed:
                        _saving ? null : () => Navigator.of(context).pop(),
                    child: Text(l10n.cancel),
                  ),
                ),
                const SizedBox(width: 12),
                Expanded(
                  child: FilledButton.icon(
                    onPressed: _saving ? null : _submit,
                    icon: _saving
                        ? const SizedBox(
                            width: 16,
                            height: 16,
                            child: CircularProgressIndicator(strokeWidth: 2),
                          )
                        : const Icon(Icons.check),
                    label: Text(
                      _isEdit
                          ? l10n.save
                          : _isAdd
                              ? l10n.sensorCardAddSensor
                              : l10n.sensorCardRecordChange,
                    ),
                  ),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

// ────────────────────────────────────────── dotaz na odečet ze zásob
/// HR07 (audit 2026-09-23): klíč idempotence odečtu senzoru ze zásob.
///
/// Odvozený z id session (výměny) ⇒ je „uložený před požadavkem" už tím, že
/// session existuje, a každé opakování u TÉŽE výměny pošle stejný klíč.
/// Server (`POST /supplies/{id}/consume`, hlavička `Idempotency-Key`, migrace
/// 0092) pak při ztracené odpovědi neodečte podruhé. Starý server hlavičku
/// ignoruje ⇒ chování jako dřív.
String klicOdectuSenzoru(String sessionId) => 'sensor-supply:$sessionId';

/// HR07: odečet 1 ks s hlavičkou `Idempotency-Key`. Projde, když server
/// odečet provedl TEĎ nebo už dřív (replay / 409 = klíč už použit); jinak
/// vyhodí (volající ukáže „nepovedlo se" a nechá `supplyDeducted` false).
///
/// PA-P5 / V4-9: přes [SuppliesRepository.consume] s klíčem (dřív přímo
/// přes `Dio`, protože klient hlavičku neuměl — záznam V4-G „Předat").
Future<void> _odecistSenzorIdempotentne(int supplyId, String sessionId) async {
  try {
    await getIt<SuppliesRepository>().consume(
      supplyId,
      idempotencyKey: klicOdectuSenzoru(sessionId),
    );
  } on DioException catch (e) {
    if (e.response?.statusCode == 409) return; // klíč už odečetl dřív
    rethrow;
  }
}

/// Zeptej se, jestli odečíst 1 senzor ze zásob. **Nikdy neodečítá sám.**
///
/// Fail-safe: cokoli jiného než explicitní klepnutí na „Odečíst" = NEODEČÍST
/// (raději zásoba navíc než falešně prázdný sklad). Když uživatel odečet
/// potvrdí, poznamenáme si to do session, aby se u téže výměny neptalo znovu.
///
/// Nikdy nevyhazuje — chyby jen SnackBarem.
Future<void> askSensorSupplyDeduction(
  BuildContext context,
  SensorSession session,
) async {
  if (session.supplyDeducted) return; // u téhle výměny už odečteno
  // l10n načíst PŘED prvním await (context se pak už jen kontroluje).
  final l10n = AppLocalizations.of(context)!;
  List<Map<String, dynamic>> sensorSupplies = const [];
  try {
    final all = await getIt<SuppliesRepository>().list();
    sensorSupplies = all
        .where((s) =>
            (s['kind'] as String?) == 'sensor' &&
            ((s['quantity'] as num?)?.toDouble() ?? 0) > 0,)
        .toList();
  } catch (_) {
    return; // offline / server nedostupný → mlčky bez dotazu (fail-safe)
  }
  if (sensorSupplies.isEmpty || !context.mounted) return;

  final chosen = await showDialog<Map<String, dynamic>>(
    context: context,
    builder: (ctx) => _SupplyDeductDialog(supplies: sensorSupplies),
  );
  if (chosen == null) return; // „Ne, díky" / zavřeno = NEODEČÍST

  final id = (chosen['id'] as num?)?.toInt();
  if (id == null) return;
  try {
    // HR07: stejný klíč pro tutéž výměnu ⇒ opakovaný pokus po ztracené
    // odpovědi už zásobu neodečte podruhé.
    await _odecistSenzorIdempotentne(id, session.id);
    await getIt<SensorSessionService>()
        .updateSession(session.id, supplyDeducted: true);
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sensorCardSupplyDeducted)),
      );
    }
  } catch (_) {
    if (context.mounted) {
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.sensorCardSupplyDeductFailed)),
      );
    }
  }
}

class _SupplyDeductDialog extends StatefulWidget {
  const _SupplyDeductDialog({required this.supplies});

  final List<Map<String, dynamic>> supplies;

  @override
  State<_SupplyDeductDialog> createState() => _SupplyDeductDialogState();
}

class _SupplyDeductDialogState extends State<_SupplyDeductDialog> {
  int? _selectedIndex;

  @override
  void initState() {
    super.initState();
    // Jediná zásoba senzorů → předvybraná. Víc druhů → uživatel musí zvolit
    // (nikdy neodečteme „nějaký" senzor za něj).
    if (widget.supplies.length == 1) _selectedIndex = 0;
  }

  String _label(AppLocalizations l10n, Map<String, dynamic> s) {
    final raw = (s['label'] as String?)?.trim();
    final qty = ((s['quantity'] as num?)?.toDouble() ?? 0).round();
    final name = (raw == null || raw.isEmpty) ? l10n.supplySensor : raw;
    return l10n.sensorCardSupplyStock(name, qty);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    return AlertDialog(
      title: Text(l10n.sensorCardSupplyDialogTitle),
      content: Column(
        mainAxisSize: MainAxisSize.min,
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Text(
            // Přesně to, o co majiteli šlo: dvojitý odečet je horší než žádný.
            l10n.sensorCardSupplyDialogBody,
          ),
          const SizedBox(height: 12),
          // Záměrně ListTile + ikona místo RadioListTile — jednodušší API,
          // které se nemění mezi verzemi Flutteru (v projektu se jinde
          // nepoužívá, tak ať build nestojí na jeho deprecacích).
          for (var i = 0; i < widget.supplies.length; i++)
            ListTile(
              contentPadding: EdgeInsets.zero,
              dense: true,
              leading: Icon(
                _selectedIndex == i
                    ? Icons.radio_button_checked
                    : Icons.radio_button_unchecked,
              ),
              title: Text(_label(l10n, widget.supplies[i])),
              onTap: () => setState(() => _selectedIndex = i),
            ),
        ],
      ),
      actions: [
        TextButton(
          onPressed: () => Navigator.of(context).pop(),
          child: Text(l10n.sensorCardNoThanks),
        ),
        FilledButton(
          onPressed: _selectedIndex == null
              ? null
              : () => Navigator.of(context)
                  .pop(widget.supplies[_selectedIndex!]),
          child: Text(l10n.sensorCardDeductOne),
        ),
      ],
    );
  }
}
