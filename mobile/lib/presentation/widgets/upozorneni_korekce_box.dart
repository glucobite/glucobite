import 'package:flutter/material.dart';

import 'package:mobile/core/theme/semantic_colors.dart';
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/core/utils/upozorneni_korekce.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// ⭐ B9 (medicínský audit 2026-10): čas jídla do textu N1 („hh:mm", místní).
String casJidlaProUpozorneni(DateTime t) {
  final l = t.toLocal();
  return '${l.hour.toString().padLeft(2, '0')}:'
      '${l.minute.toString().padLeft(2, '0')}';
}

/// ⭐ B9: texty řádků boxu (v pořadí upozornění — N2, N1, N3).
List<String> textyUpozorneniKorekce(
  AppLocalizations l10n,
  List<UpozorneniKorekce> upozorneni,
) {
  return <String>[
    for (final u in upozorneni)
      switch (u.kod) {
        UpozorneniKorekceKod.n1 =>
          l10n.upozorneniKorekceN1(casJidlaProUpozorneni(u.jidloV!)),
        UpozorneniKorekceKod.n2 => l10n.upozorneniKorekceN2,
        // 🔢 N10 dotažení: jen oddělovač podle jazyka (cs / sk „4,9"),
        // ⛔ hodnota, zaokrouhlení ani logika karty beze změny.
        UpozorneniKorekceKod.n3 => l10n.upozorneniKorekceN3(
            mmolText(u.iobU!, l10n.localeName.split('_').first),
          ),
      },
  ];
}

/// ⭐ UX 2026-10-02 (majitel): klíč „situace" pro křížek na Přehledu.
/// N1 = konkrétní jídlo (nové jídlo = nová situace); N2 / N3 = podmínka
/// trvá (číslo aktivního inzulinu se mění každou minutu ⇒ v klíči není).
String klicUpozorneniKorekce(UpozorneniKorekce u) => switch (u.kod) {
      UpozorneniKorekceKod.n1 =>
        'n1@${u.jidloV?.toUtc().toIso8601String() ?? ''}',
      UpozorneniKorekceKod.n2 => 'n2',
      UpozorneniKorekceKod.n3 => 'n3',
    };

/// ⭐ UX 2026-10-02 (majitel): rady ke korekci skryté křížkem na Přehledu.
///
/// * Křížek skryje jen TEĎ zobrazené rady. Jakmile podmínka skončí (rada
///   v seznamu chybí), zapomene se ⇒ při nové situaci se rada ukáže znovu.
/// * Jen v paměti (restart appky = rady zase vidět) a jen na Přehledu —
///   u návrhu dávky a na stránce Korekce se rada ukáže vždy.
/// * Trvalé vypnutí = vypínač „Upozornění při korekci" (Nastavení →
///   Notifikace a editor Přehledu).
/// ⛔ Jen zobrazení — výpočet dávky, IOB ani alarmy se nemění.
class SkryteRadyKorekce {
  SkryteRadyKorekce._();

  static final Set<String> _skryte = <String>{};

  /// ⭐ C3 = K-PN3 (noc 3. 10. 2026): pásmo aktivního inzulinu (po 1 U,
  /// `floor(iobU)`) v okamžiku skrytí N3. Rada N3 se ukáže znovu, když
  /// aktivní inzulin vystoupá do VYŠŠÍHO pásma (nová velká dávka) — pokles
  /// aktivního inzulinu ji ⛔ neobnoví. N2 (pokles) se obnoví sama: když
  /// pokles skončí, rada ze seznamu zmizí a skrytí se zapomene ⇒ nový
  /// začátek poklesu = rada znovu vidět.
  static int? _n3Pasmo;

  static int? _pasmoIob(UpozorneniKorekce u) {
    final iob = u.iobU;
    if (iob == null || !iob.isFinite) return null;
    return iob.floor();
  }

  /// Změna po klepnutí na křížek (překreslí box).
  static final ValueNotifier<int> zmena = ValueNotifier<int>(0);

  /// Rady, které se mají ukázat; zároveň zapomene skryté rady, jejichž
  /// situace skončila.
  static List<UpozorneniKorekce> viditelne(List<UpozorneniKorekce> vse) {
    final aktualni = <String>{for (final u in vse) klicUpozorneniKorekce(u)};
    _skryte.removeWhere((k) => !aktualni.contains(k));
    if (!_skryte.contains('n3')) _n3Pasmo = null;
    // ⭐ C3: N3 skrytá, ale aktivní inzulin je teď ve vyšším pásmu ⇒ znovu.
    for (final u in vse) {
      if (u.kod != UpozorneniKorekceKod.n3 || !_skryte.contains('n3')) {
        continue;
      }
      final pasmo = _pasmoIob(u);
      if (pasmo != null && (_n3Pasmo == null || pasmo > _n3Pasmo!)) {
        _skryte.remove('n3');
        _n3Pasmo = null;
      }
    }
    return <UpozorneniKorekce>[
      for (final u in vse)
        if (!_skryte.contains(klicUpozorneniKorekce(u))) u,
    ];
  }

  static void skryj(Iterable<UpozorneniKorekce> rady) {
    for (final u in rady) {
      _skryte.add(klicUpozorneniKorekce(u));
      if (u.kod == UpozorneniKorekceKod.n3) _n3Pasmo = _pasmoIob(u);
    }
    zmena.value++;
  }

  @visibleForTesting
  static void reset() {
    _skryte.clear();
    _n3Pasmo = null;
  }
}

/// ⭐ B9: JEDEN box „Než si dáš korekci" — víc podmínek = řádky pod sebou.
///
/// Jen informuje: ⛔ nic neblokuje, ⛔ dávku nemění, ⛔ žádná notifikace.
/// Vypínač v Nastavení → Notifikace a v editoru Přehledu ([UserSettingsService
/// .upozorneniKorekceZapnuto], výchozí zapnuto). Prázdný seznam nebo
/// vypnuto ⇒ nekreslí se nic.
///
/// ⭐ UX 2026-10-02 (majitel): menší box; [zavritelny] (Přehled) přidá
/// křížek, který skryje jen aktuální rady ([SkryteRadyKorekce]).
class UpozorneniKorekceBox extends StatelessWidget {
  const UpozorneniKorekceBox({
    super.key,
    required this.upozorneni,
    this.margin = const EdgeInsets.only(bottom: 8),
    this.zavritelny = false,
  });

  final List<UpozorneniKorekce> upozorneni;
  final EdgeInsetsGeometry margin;
  final bool zavritelny;

  @override
  Widget build(BuildContext context) {
    return ValueListenableBuilder<bool>(
      valueListenable: UserSettingsService.upozorneniKorekceZapnuto,
      builder: (context, zapnuto, _) {
        if (!zapnuto) return const SizedBox.shrink();
        if (!zavritelny) {
          if (upozorneni.isEmpty) return const SizedBox.shrink();
          return _box(context, upozorneni);
        }
        return ValueListenableBuilder<int>(
          valueListenable: SkryteRadyKorekce.zmena,
          builder: (context, _, __) {
            // ⭐ I prázdný seznam projde [SkryteRadyKorekce.viditelne] —
            // tím se zapomene skrytá rada, jejíž situace skončila.
            final viditelne = SkryteRadyKorekce.viditelne(upozorneni);
            if (viditelne.isEmpty) return const SizedBox.shrink();
            return _box(context, viditelne);
          },
        );
      },
    );
  }

  Widget _box(BuildContext context, List<UpozorneniKorekce> rady) {
    final l10n = AppLocalizations.of(context)!;
    final radky = textyUpozorneniKorekce(l10n, rady);
    return Container(
      key: const Key('upozorneni_korekce_box'),
      width: double.infinity,
      margin: margin,
      padding: EdgeInsets.fromLTRB(10, 8, zavritelny ? 4 : 10, 8),
      decoration: BoxDecoration(
        color: SemanticColors.upozorneniKorekce.withValues(alpha: 0.14),
        border: Border.all(color: SemanticColors.upozorneniKorekce.shade700),
        borderRadius: BorderRadius.circular(8),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Expanded(
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  l10n.upozorneniKorekceNadpis,
                  style: const TextStyle(
                    fontSize: 12,
                    fontWeight: FontWeight.w700,
                  ),
                ),
                for (final r in radky)
                  Padding(
                    padding: const EdgeInsets.only(top: 3),
                    child: Text(r, style: const TextStyle(fontSize: 11.5)),
                  ),
              ],
            ),
          ),
          if (zavritelny)
            IconButton(
              key: const Key('upozorneni_korekce_zavrit'),
              tooltip: l10n.upozorneniKorekceSkryt,
              icon: const Icon(Icons.close, size: 16),
              visualDensity: VisualDensity.compact,
              padding: EdgeInsets.zero,
              constraints: const BoxConstraints(minWidth: 32, minHeight: 32),
              onPressed: () => SkryteRadyKorekce.skryj(rady),
            ),
        ],
      ),
    );
  }
}
