/// ⭐ B9 (medicínský audit 2026-10): upozornění při korekci — N1, N2, N3.
///
/// Runbook `docs/audit-medicinsky-2026-10/RUNBOOK-PRO-AGENTA-2026-09-29.md`,
/// kap. B9. Zkušební data (dotazy 5 a 6): korekce do 3 h po jídle, při
/// klesající glykémii a s aktivním inzulinem ≥ 0,5 U končí hypem do 3 h
/// výrazně častěji.
///
/// 🔒 JEN UPOZORNĚNÍ — nic se neblokuje, dávka, IOB ani vstupy výpočtu se
/// ⛔ nemění. Funkce jen ČTE hodnoty, které appka už má.
///
/// ⭐ Pravidlo 0.8: tohle je dvojče serverové čisté funkce
/// `backend/services/upozorneni_korekce.py` (`upozorneni_korekce`). Shodu
/// hlídá SPOLEČNÝ fixture
/// `backend/tests/fixtures/upozorneni_korekce_2026_10_02.json`
/// (Dart test `test/core/utils/upozorneni_korekce_2026_10_02_test.dart`).
///
/// Podmínky (jen když je CGM NAD korekčním cílem):
///  * **N2** rychlost CGM < −0,03 mmol/l/min (dashboard: `trendRateForAlarm`
///    nad řadou vybraného senzoru — stejná funkce jako alarmy),
///  * **N1** poslední nesmazané jídlo před 30 min až 3 h (meze včetně),
///  * **N3** aktivní inzulin ≥ 0,5 U (stejný [IobCalculator] jako dashboard).
///
/// Pořadí řádků: N2, N1, N3. Chybějící údaj (`null`) = podmínku nelze
/// posoudit ⇒ se neukáže (⛔ chybějící ≠ 0, DK11).
library;

/// Kódy upozornění (stejné jako `kod` v odpovědi `/suggest`).
enum UpozorneniKorekceKod { n1, n2, n3 }

/// Jedno upozornění. [jidloV] jen u N1, [iobU] (zaokrouhlené na 0,1 U)
/// jen u N3.
class UpozorneniKorekce {
  const UpozorneniKorekce(this.kod, {this.jidloV, this.iobU});

  final UpozorneniKorekceKod kod;
  final DateTime? jidloV;
  final double? iobU;

  /// Kód jako ve fixture / ze serveru (`N1` / `N2` / `N3`).
  String get kodText => switch (kod) {
        UpozorneniKorekceKod.n1 => 'N1',
        UpozorneniKorekceKod.n2 => 'N2',
        UpozorneniKorekceKod.n3 => 'N3',
      };

  /// Ze serverového pole `upozorneni_korekce` (`{kod, text, jidlo_v?,
  /// iob_u?}`). Neznámý kód / jiný tvar ⇒ `null` (položka se přeskočí).
  static UpozorneniKorekce? fromJson(Object? json) {
    if (json is! Map) return null;
    final kod = switch (json['kod']) {
      'N1' => UpozorneniKorekceKod.n1,
      'N2' => UpozorneniKorekceKod.n2,
      'N3' => UpozorneniKorekceKod.n3,
      _ => null,
    };
    if (kod == null) return null;
    final jidloRaw = json['jidlo_v'];
    final iobRaw = json['iob_u'];
    final jidloV = jidloRaw is String ? DateTime.tryParse(jidloRaw) : null;
    final iobU = iobRaw is num ? iobRaw.toDouble() : null;
    if (kod == UpozorneniKorekceKod.n1 && jidloV == null) return null;
    if (kod == UpozorneniKorekceKod.n3 && iobU == null) return null;
    return UpozorneniKorekce(kod, jidloV: jidloV, iobU: iobU);
  }

  @override
  bool operator ==(Object other) =>
      other is UpozorneniKorekce &&
      other.kod == kod &&
      other.jidloV == jidloV &&
      other.iobU == iobU;

  @override
  int get hashCode => Object.hash(kod, jidloV, iobU);

  @override
  String toString() => 'UpozorneniKorekce($kodText, $jidloV, $iobU)';
}

// ── Prahy (runbook B9; shodné se serverem) ─────────────────────────────────
const double kUpozorneniN1OdMin = 30;
const double kUpozorneniN1DoMin = 180;
const double kUpozorneniN2Rychlost = -0.03;
const double kUpozorneniN3IobU = 0.5;

bool _konecne(double? x) => x != null && x.isFinite;

/// IOB pro text na 0,1 U — „půl nahoru" (stejně jako server
/// `zaokrouhli_iob`). ⚠️ Ne `toStringAsFixed` na surové hodnotě — Python
/// a Dart zaokrouhlují hraniční případy jinak.
double zaokrouhliIobProText(double iob) => (iob * 10 + 0.5).floorToDouble() / 10;

/// ⭐ B9: jedna čistá funkce podmínek N1–N3 (dvojče serveru).
List<UpozorneniKorekce> upozorneniKorekce({
  required double? cgm,
  required double? korekcniCil,
  required double? rychlost,
  required DateTime? posledniJidlo,
  required double? iob,
  required DateTime now,
}) {
  if (!_konecne(cgm) || !_konecne(korekcniCil)) return const [];
  // Pod / na korekčním cíli korekce nepřichází v úvahu ⇒ nic (ani při
  // poklesu — to hlídají alarmy, ne tohle upozornění).
  if (!(cgm! > korekcniCil!)) return const [];
  final out = <UpozorneniKorekce>[];
  if (_konecne(rychlost) && rychlost! < kUpozorneniN2Rychlost) {
    out.add(const UpozorneniKorekce(UpozorneniKorekceKod.n2));
  }
  if (posledniJidlo != null) {
    final vekMin =
        now.difference(posledniJidlo).inMicroseconds / Duration.microsecondsPerMinute;
    if (vekMin >= kUpozorneniN1OdMin && vekMin <= kUpozorneniN1DoMin) {
      out.add(
        UpozorneniKorekce(UpozorneniKorekceKod.n1, jidloV: posledniJidlo),
      );
    }
  }
  if (_konecne(iob) && iob! >= kUpozorneniN3IobU) {
    out.add(
      UpozorneniKorekce(
        UpozorneniKorekceKod.n3,
        iobU: zaokrouhliIobProText(iob),
      ),
    );
  }
  return out;
}

/// Korekční cíl pro dashboard — STEJNÝ výběr jako server `_vyber_korekce`:
/// `user_profiles.target_postmeal` (korekční cíl z profilu), jinak střed
/// rozmezí `(targetLow + targetHigh) / 2` na 0,1. Bez profilu (offline) =
/// záložní střed z uloženého rozmezí.
double korekcniCilProUpozorneni({
  required double? korekcniCilProfil,
  required double targetLow,
  required double targetHigh,
}) {
  if (korekcniCilProfil != null && korekcniCilProfil.isFinite) {
    return (korekcniCilProfil * 10).roundToDouble() / 10;
  }
  return (((targetLow + targetHigh) / 2) * 10).roundToDouble() / 10;
}

/// Poslední NESMAZANÉ jídlo do [now] (seznam může být v libovolném pořadí).
DateTime? posledniJidloDo(Iterable<DateTime> casyJidel, DateTime now) {
  DateTime? best;
  for (final t in casyJidel) {
    if (t.isAfter(now)) continue;
    if (best == null || t.isAfter(best)) best = t;
  }
  return best;
}
