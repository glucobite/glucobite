// 📤 O-6 (runbook vlny §3.7 c3 bod 5, auditor K-VLNA-O-6): varování na kartě
// dávky „dávky v karanténě mladší 6 h ⇒ IOB je nemusí obsahovat".
//
// Dávky přenesené při změně serveru do KARANTÉNY (samostatná tabulka, ⛔ živé
// tabulky) nejsou v IOB nového účtu. Dokud o nich člověk nerozhodne, karta
// dávky to řekne — ale JEN když karanténa obsahuje dávky mladší než
// [kIobWarningWindow] (6 h, `pen_unknown_dose_store.dart`); starší ukazuje jen
// pruh karantény (`KarantenaPruh`). Vzor `PenUnknownIobWarning`.
//
// DK11: počet nejde přečíst (`-1`) ⇒ „nevíme, zda…" (⛔ tvrdit 0).
//
// ⛔⛔ ČISTĚ ZOBRAZENÍ. IOB, výpočet dávky ani jeho vstupy se NEMĚNÍ — vstupem
// je jen celé číslo z `AppDatabase.pocetDavekVKaranteneMladsich`.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/services/pen_unknown_dose_store.dart'
    show kIobWarningWindow;
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// Co ukázat podle počtu (čistá funkce, testy).
enum KarantenaDavkyStav {
  /// Nic (žádné mladé dávky v karanténě, nebo se ještě načítá).
  nic,

  /// N dávek mladších než okno.
  davky,

  /// Počet nejde přečíst (DK11 „nevíme").
  nevime,
}

/// ⭐ D-4 (b): nejdelší čekání na počet dávek v karanténě; pak „nevíme".
const Duration kLimitNacitaniKaranteny = Duration(seconds: 3);

/// `null` = ještě se načítá; `-1` (a jakékoli záporné) = nevíme.
KarantenaDavkyStav stavKaranteneDavek(int? pocet) {
  if (pocet == null || pocet == 0) return KarantenaDavkyStav.nic;
  if (pocet < 0) return KarantenaDavkyStav.nevime;
  return KarantenaDavkyStav.davky;
}

/// Řádek varování na kartě dávky (a kde je IOB). Bez mladých dávek
/// v karanténě se nevykreslí nic (výchozí stav = dnešní chování).
class KarantenaDavkyIobVarovani extends StatefulWidget {
  const KarantenaDavkyIobVarovani({super.key, this.nactiPocet});

  /// Pro testy; `null` = `AppDatabase.pocetDavekVKaranteneMladsich(6 h)`.
  final Future<int> Function()? nactiPocet;

  @override
  State<KarantenaDavkyIobVarovani> createState() =>
      _KarantenaDavkyIobVarovaniState();
}

class _KarantenaDavkyIobVarovaniState
    extends State<KarantenaDavkyIobVarovani> {
  int? _pocet;

  /// ⭐ D-4 (b) (28. 10. 2026): čtení trvá déle než [kLimitNacitaniKaranteny]
  /// ⇒ „nevíme" (⛔ mlčet bez konce). Přijde-li počet později, nahradí ho.
  Timer? _limit;

  @override
  void initState() {
    super.initState();
    _limit = Timer(kLimitNacitaniKaranteny, () {
      if (!mounted || _pocet != null) return;
      debugPrint('[Karantena] pocet davek se cte prilis dlouho -> nevime');
      setState(() => _pocet = -1);
    });
    unawaited(_nacti());
  }

  @override
  void dispose() {
    _limit?.cancel();
    super.dispose();
  }

  static Future<int> _zDb() async {
    final gi = GetIt.instance;
    // Bez DB (testy, rozbitý start) karanténa neexistuje ⇒ nic k varování.
    if (!gi.isRegistered<AppDatabase>()) return 0;
    return gi<AppDatabase>().pocetDavekVKaranteneMladsich(kIobWarningWindow);
  }

  Future<void> _nacti() async {
    int pocet;
    try {
      pocet = await (widget.nactiPocet ?? _zDb)();
    } catch (e) {
      debugPrint('[Karantena] pocet davek pro kartu: $e');
      pocet = -1; // DK11 ⇒ „nevíme"
    }
    _limit?.cancel();
    if (mounted) setState(() => _pocet = pocet);
  }

  @override
  Widget build(BuildContext context) {
    final stav = stavKaranteneDavek(_pocet);
    if (stav == KarantenaDavkyStav.nic) return const SizedBox.shrink();
    // Bez lokalizace (holé testovací obaly karty) nic — v appce je vždy.
    final l10n = AppLocalizations.of(context);
    if (l10n == null) return const SizedBox.shrink();
    final hodiny = kIobWarningWindow.inHours;
    // 🌗 RUN8 B9: jantarová na bílé není vidět ⇒ ve světlém režimu
    // tmavší „varování" z tématu (tmavý = dnešní #FBBF24).
    final amber = context.gb.isDark ? SemanticColors.iobVarovaniJantar : context.gb.warn;
    return Container(
      key: const ValueKey<String>('karantena-davky-iob'),
      margin: const EdgeInsets.only(top: 8),
      padding: const EdgeInsets.fromLTRB(12, 8, 12, 8),
      decoration: BoxDecoration(
        color: SemanticColors.iobVarovaniJantarPodklad,
        borderRadius: BorderRadius.circular(8),
        border: Border.all(color: amber),
      ),
      child: Row(
        children: [
          Icon(Icons.warning_amber_rounded, color: amber),
          const SizedBox(width: 8),
          Expanded(
            child: Text(
              stav == KarantenaDavkyStav.davky
                  ? l10n.vzkKarantenaDavkyKarta(_pocet!, hodiny)
                  : l10n.vzkKarantenaDavkyNevime(hodiny),
            ),
          ),
        ],
      ),
    );
  }
}
