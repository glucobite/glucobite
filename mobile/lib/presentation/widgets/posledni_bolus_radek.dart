// 💡 RUN6-IOB-BOLUS (3. 11. 2026): „poslední bolus před X h Y min" pod IOB
// (Přehled, karta dávky, korekce).
//
// 🗣️ Majitel 1. 11.: „…pod tim cislem byla informace kdy byl pichnuty
// posledni bolus -> protoze to stejne je na ciferniku hodinek a ukazalo se to
// jako extra super uzitecna informace spolecne s IOB".
//
// Zdroj = stejný výběr jako `last_bolus_ago_s` ciferníku / widgetu 1.30.0
// (backend `garmin_ciq._newest_dose_age_seconds(insulin_type="rapid")`):
// nejnovější dávka RYCHLÉHO inzulinu, ⛔ smazaná, ⛔ prostřik, ⛔ v budoucnu.
// Formát jako widget (`GlucoBiteWidgetView._bolusText`): < 1 min „teď",
// < 60 min „před M min", < 24 h „před H h M min", jinak dny.
//
// DK11: žádný záznam ⇒ „nevíme — v telefonu není záznam"; čtení selže ⇒
// „nevíme — nejde načíst" (⛔ nikdy „před 0 min").
//
// ⛔⛔ ČISTĚ ZOBRAZENÍ. IOB, výpočet dávky ani jejich vstupy se NEMĚNÍ —
// řádek čte vlastní dotaz `InsulinDoseDao.watchPosledniRychleDavky`.
import 'dart:async';

import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/data/local/app_database.dart';
import 'package:mobile/data/local/dao/insulin_dose_dao.dart';
import 'package:mobile/l10n/app_localizations.dart';

/// Čas nejnovější dávky rychlého inzulinu, která už proběhla (≤ [ted]).
/// Řádky přicházejí od nejnovější. `null` = žádná.
DateTime? casPoslednihoBolusu(List<InsulinDoseRow> davky, DateTime ted) {
  for (final d in davky) {
    if (d.isDeleted || d.isPrime || d.insulinType != 'rapid') continue;
    if (d.timestamp.isAfter(ted)) continue; // ⛔ v budoucnu
    return d.timestamp;
  }
  return null;
}

/// Text řádku. [cas] `null` ⇒ „nevíme" (DK11).
String textPoslednihoBolusu(
  AppLocalizations l10n,
  DateTime? cas,
  DateTime ted,
) {
  if (cas == null) return l10n.posledniBolusZadnyZaznam;
  final s = ted.difference(cas).inSeconds;
  if (s < 60) return l10n.posledniBolusTed;
  final m = s ~/ 60;
  if (m < 60) return l10n.posledniBolusMin(m);
  if (m < 24 * 60) return l10n.posledniBolusHodMin(m ~/ 60, m % 60);
  return l10n.posledniBolusDny(m ~/ (24 * 60));
}

/// Řádek „poslední bolus před …". Bez databáze (holé testovací obaly) ani
/// lokalizací nevykreslí nic — v appce jsou vždy.
class PosledniBolusRadek extends StatefulWidget {
  const PosledniBolusRadek({
    super.key,
    this.zdroj,
    this.ted,
    this.styl,
    this.zarovnani,
  });

  /// Pro testy; `null` = `InsulinDoseDao.watchPosledniRychleDavky()`.
  final Stream<List<InsulinDoseRow>> Function()? zdroj;

  /// Pro testy; `null` = `DateTime.now`.
  final DateTime Function()? ted;

  /// Styl textu (výchozí = drobný šedý text jako pod IOB).
  final TextStyle? styl;

  /// Zarovnání víceřádkového textu (Přehled: vpravo pod číslem IOB).
  final TextAlign? zarovnani;

  /// Klíč textu (testy).
  static const Key klic = ValueKey<String>('run6_posledni_bolus');

  @override
  State<PosledniBolusRadek> createState() => _PosledniBolusRadekState();
}

enum _Stav { nacita, data, chyba, bezDb }

class _PosledniBolusRadekState extends State<PosledniBolusRadek> {
  StreamSubscription<List<InsulinDoseRow>>? _sub;
  Timer? _obnova;
  _Stav _stav = _Stav.nacita;
  List<InsulinDoseRow> _davky = const [];

  DateTime _ted() => (widget.ted ?? DateTime.now)();

  @override
  void initState() {
    super.initState();
    _prihlas();
    // Text stárne i bez nové dávky ⇒ jednou za minutu překreslit.
    _obnova = Timer.periodic(const Duration(minutes: 1), (_) {
      if (mounted && _stav == _Stav.data) setState(() {});
    });
  }

  void _prihlas() {
    Stream<List<InsulinDoseRow>> stream;
    try {
      final z = widget.zdroj;
      if (z != null) {
        stream = z();
      } else {
        final gi = GetIt.instance;
        if (!gi.isRegistered<InsulinDoseDao>()) {
          _stav = _Stav.bezDb;
          return;
        }
        stream = gi<InsulinDoseDao>().watchPosledniRychleDavky();
      }
    } catch (e) {
      debugPrint('[PosledniBolus] dotaz nejde spustit: $e');
      _stav = _Stav.chyba; // DK11 ⇒ „nevíme"
      return;
    }
    _sub = stream.listen(
      (davky) {
        if (!mounted) return;
        setState(() {
          _davky = davky;
          _stav = _Stav.data;
        });
      },
      onError: (Object e) {
        debugPrint('[PosledniBolus] čtení dávek: $e');
        if (mounted) setState(() => _stav = _Stav.chyba);
      },
    );
  }

  @override
  void dispose() {
    _obnova?.cancel();
    unawaited(_sub?.cancel());
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context);
    if (l10n == null) return const SizedBox.shrink();
    final String text;
    switch (_stav) {
      case _Stav.bezDb:
      case _Stav.nacita:
        // Načítá se (zlomek sekundy z lokální DB) / bez DB ⇒ nic.
        return const SizedBox.shrink();
      case _Stav.chyba:
        text = l10n.posledniBolusNelzeNacist;
      case _Stav.data:
        final ted = _ted();
        final cas = casPoslednihoBolusu(_davky, ted);
        text = textPoslednihoBolusu(l10n, cas, ted);
    }
    return Text(
      text,
      key: PosledniBolusRadek.klic,
      textAlign: widget.zarovnani,
      style: widget.styl ?? DT.font(fontSize: 11.5, color: context.gb.text3),
    );
  }
}
