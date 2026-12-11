import 'package:flutter/material.dart';
import 'package:get_it/get_it.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/data/remote/api_client.dart';
import 'package:mobile/data/remote/pizza_label_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/obnova_prehledu.dart';

/// ⭐ B8.2 (medicínský audit 2026-10, M-041; NOC-OTAZKY B26): karta
/// „Byla to pizza dávka?" na hlavní obrazovce.
///
/// Server vrátí neoznačené rychlé dávky posledních 6 h, které jsou > 30 min
/// po jídle s první dávkou (a nejsou k jinému jídlu ani prostřik). Karta
/// ukáže nejnovější:
///   „Dávka {X} U v {HH:MM} — byla to pizza dávka k jídlu {jídlo} ({HH:MM})?"
///   [Ano, pizza dávka] [Ne, korekce] [Teď ne]
///
/// * Ptá se nejvýš 1× na dávku: odpověď uloží server; „Teď ne" se pamatuje
///   v telefonu ([kOdbytoKey]). Odpověď jde změnit v detailu dávky.
/// * Neoznačené dávky se počítají jako dřív (O50).
/// * ⛔ Offline / chyba ⇒ karta se neukáže (nic neblokuje, žádná notifikace).
/// * ⛔ Do výpočtu dávky ani alarmů nevstupuje.
class PizzaDavkaDotazKarta extends StatefulWidget {
  const PizzaDavkaDotazKarta({super.key, this.margin = EdgeInsets.zero});

  final EdgeInsetsGeometry margin;

  /// Serverová id dávek, u kterých uživatel klepl „Teď ne".
  static const kOdbytoKey = 'pizza_dotaz_odbyto_ids';

  /// Testovací seam: podvržený klient (v produkci `null` = GetIt ApiClient).
  @visibleForTesting
  static PizzaLabelApiClient? clientOverride;

  @override
  State<PizzaDavkaDotazKarta> createState() => _PizzaDavkaDotazKartaState();
}

class _PizzaDavkaDotazKartaState extends State<PizzaDavkaDotazKarta>
    with ObnovaPrehleduMixin<PizzaDavkaDotazKarta> {
  PizzaDotaz? _dotaz;
  bool _ukladam = false;

  /// 🔄 25. 10. 2026: návrat z pozadí ⇒ znovu se zeptat serveru. Během
  /// ukládání odpovědi ne (karta by mohla probliknout).
  @override
  void naObnovuPrehledu() {
    if (_ukladam) return;
    _nacti();
  }

  PizzaLabelApiClient? _client() {
    final o = PizzaDavkaDotazKarta.clientOverride;
    if (o != null) return o;
    if (!GetIt.instance.isRegistered<ApiClient>()) return null;
    return PizzaLabelApiClient(dio: GetIt.instance<ApiClient>().dio);
  }

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    try {
      final client = _client();
      if (client == null) return;
      final polozky = await client
          .dotazy(timeout: const Duration(seconds: 8))
          .timeout(const Duration(seconds: 10));
      final prefs = await SharedPreferences.getInstance();
      final odbyto =
          (prefs.getStringList(PizzaDavkaDotazKarta.kOdbytoKey) ?? const <String>[])
              .toSet();
      final dalsi = polozky
          .where((d) => !odbyto.contains('${d.doseId}'))
          .toList();
      if (!mounted) return;
      setState(() => _dotaz = dalsi.isEmpty ? null : dalsi.first);
    } catch (_) {
      // Offline / starší server / chyba ⇒ karta se neukáže.
    }
  }

  Future<void> _odbyt(PizzaDotaz d) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final odbyto =
          (prefs.getStringList(PizzaDavkaDotazKarta.kOdbytoKey) ?? const <String>[])
              .toList()
            ..add('${d.doseId}');
      // Jen posledních 50 — dotazy se týkají posledních 6 h.
      final kUlozeni =
          odbyto.length > 50 ? odbyto.sublist(odbyto.length - 50) : odbyto;
      await prefs.setStringList(PizzaDavkaDotazKarta.kOdbytoKey, kUlozeni);
    } catch (_) {
      // best-effort
    }
    if (mounted) setState(() => _dotaz = null);
  }

  Future<void> _odpovez(PizzaDotaz d, String label) async {
    final l10n = AppLocalizations.of(context)!;
    final messenger = ScaffoldMessenger.maybeOf(context);
    setState(() => _ukladam = true);
    var ok = false;
    try {
      final client = _client();
      if (client != null) {
        await client.nastav(d.doseId, label).timeout(const Duration(seconds: 10));
        ok = true;
      }
    } catch (_) {
      ok = false;
    }
    if (!mounted) return;
    setState(() {
      _ukladam = false;
      if (ok) _dotaz = null;
    });
    messenger?.showSnackBar(
      SnackBar(content: Text(ok ? l10n.pizzaDotazUlozeno : l10n.pizzaDotazChyba)),
    );
    if (ok) await _nacti();
  }

  static String _hhmm(DateTime t) =>
      '${t.hour.toString().padLeft(2, '0')}:${t.minute.toString().padLeft(2, '0')}';

  @override
  Widget build(BuildContext context) {
    final d = _dotaz;
    if (d == null) return const SizedBox.shrink();
    final l10n = AppLocalizations.of(context)!;
    final theme = Theme.of(context);
    // 🔢 N10 kolo 2: čárka jen cs / sk (dřív natvrdo i v en). Jen zobrazení.
    final davka = mmolUi(context, d.amount);
    return Card(
      key: const Key('pizza_davka_dotaz_karta'),
      margin: widget.margin,
      child: Padding(
        padding: const EdgeInsets.all(12),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.stretch,
          children: [
            Text(
              '🍕 ${l10n.pizzaDotazNadpis}',
              style: theme.textTheme.titleSmall,
            ),
            const SizedBox(height: 6),
            Text(
              l10n.pizzaDotazText(
                davka,
                _hhmm(d.timestamp),
                d.mealName ?? '—',
                _hhmm(d.mealTimestamp),
              ),
            ),
            const SizedBox(height: 8),
            Wrap(
              spacing: 8,
              runSpacing: 4,
              children: [
                FilledButton(
                  key: const Key('pizza_dotaz_ano'),
                  onPressed: _ukladam ? null : () => _odpovez(d, 'ano'),
                  child: Text(l10n.pizzaDotazAno),
                ),
                OutlinedButton(
                  key: const Key('pizza_dotaz_ne'),
                  onPressed: _ukladam ? null : () => _odpovez(d, 'ne'),
                  child: Text(l10n.pizzaDotazNe),
                ),
                TextButton(
                  key: const Key('pizza_dotaz_pozdeji'),
                  onPressed: _ukladam ? null : () => _odbyt(d),
                  child: Text(l10n.pizzaDotazPozdeji),
                ),
              ],
            ),
          ],
        ),
      ),
    );
  }
}

/// ⭐ B8.2: volba „Pizza dávka?" v detailu dávky — odpověď jde změnit.
/// Bez serverového id dávky (ještě nesynchronizovaná) jen vysvětlí, že to
/// půjde po synchronizaci. ⛔ Chyba / offline ⇒ nic se nezmění, jen hláška.
class PizzaLabelVolba extends StatefulWidget {
  const PizzaLabelVolba({super.key, required this.serverDoseId});

  final int? serverDoseId;

  @override
  State<PizzaLabelVolba> createState() => _PizzaLabelVolbaState();
}

class _PizzaLabelVolbaState extends State<PizzaLabelVolba> {
  String? _label;
  bool _nacteno = false;
  bool _ukladam = false;

  PizzaLabelApiClient? _client() {
    final o = PizzaDavkaDotazKarta.clientOverride;
    if (o != null) return o;
    if (!GetIt.instance.isRegistered<ApiClient>()) return null;
    return PizzaLabelApiClient(dio: GetIt.instance<ApiClient>().dio);
  }

  @override
  void initState() {
    super.initState();
    _nacti();
  }

  Future<void> _nacti() async {
    final id = widget.serverDoseId;
    if (id == null || id <= 0) return;
    try {
      final client = _client();
      if (client == null) return;
      final l = await client.label(id).timeout(const Duration(seconds: 8));
      if (!mounted) return;
      setState(() {
        _label = l;
        _nacteno = true;
      });
    } catch (_) {
      // offline ⇒ volba zůstane skrytá
    }
  }

  Future<void> _nastav(String? label) async {
    final id = widget.serverDoseId;
    if (id == null) return;
    final l10n = AppLocalizations.of(context)!;
    final messenger = ScaffoldMessenger.maybeOf(context);
    final puvodni = _label;
    setState(() {
      _label = label;
      _ukladam = true;
    });
    var ok = false;
    try {
      final client = _client();
      if (client != null) {
        await client.nastav(id, label).timeout(const Duration(seconds: 10));
        ok = true;
      }
    } catch (_) {
      ok = false;
    }
    if (!mounted) return;
    setState(() {
      _ukladam = false;
      if (!ok) _label = puvodni;
    });
    if (!ok) {
      messenger?.showSnackBar(SnackBar(content: Text(l10n.pizzaDotazChyba)));
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final id = widget.serverDoseId;
    if (id == null || id <= 0) {
      return Padding(
        padding: const EdgeInsets.symmetric(vertical: 4),
        child: Text(
          '🍕 ${l10n.pizzaLabelDetail} ${l10n.pizzaLabelBezServeru}',
          style: const TextStyle(fontSize: 12),
        ),
      );
    }
    if (!_nacteno) return const SizedBox.shrink();
    return Column(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Text('🍕 ${l10n.pizzaLabelDetail}'),
        const SizedBox(height: 4),
        Wrap(
          spacing: 8,
          children: [
            ChoiceChip(
              key: const Key('pizza_label_ano'),
              label: Text(l10n.pizzaDotazAno),
              selected: _label == 'ano',
              onSelected: _ukladam ? null : (_) => _nastav('ano'),
            ),
            ChoiceChip(
              key: const Key('pizza_label_ne'),
              label: Text(l10n.pizzaDotazNe),
              selected: _label == 'ne',
              onSelected: _ukladam ? null : (_) => _nastav('ne'),
            ),
            ChoiceChip(
              key: const Key('pizza_label_nic'),
              label: Text(l10n.pizzaLabelNeoznaceno),
              selected: _label == null,
              onSelected: _ukladam ? null : (_) => _nastav(null),
            ),
          ],
        ),
      ],
    );
  }
}
