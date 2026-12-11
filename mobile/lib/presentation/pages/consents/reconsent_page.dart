/// Re-consent (D-01, 2026-08) — obrazovka „Znění souhlasů se změnilo".
///
/// T1-16 / O8 A (29. 9. 2026): tatáž obrazovka slouží i pro **první udělení**
/// (souhlas chybí, ale sbírá se — typicky nový uživatel s Dexcomem). Pak má
/// vlastní, pravdivý text („Potřebujeme váš souhlas"), viz `_jenNeudelene`.
///
/// PROČ EXISTUJE: právně platí souhlas s tím textem, který člověk **skutečně
/// viděl**. Když se znění na serveru změní (bump verze), musí se appka zeptat
/// znovu — jinak auditní stopa říká „granted v2", zatímco appka zobrazuje v3.
/// Do 2026-08 mobil příznak `needs_reconsent` nikdy nepřečetl; tohle je ta
/// chybějící část.
///
/// ⚠️ CO TAHLE OBRAZOVKA **NIKDY** NEDĚLÁ:
///  • **Neblokuje alarmy ani CGM.** Je to obyčejná stránka nad dashboardem;
///    `BackgroundCgmService` (hypo alarmy, stahování glykémií) o ní neví a
///    nečeká na ni. Souhlas se týká sdílení dat, ne bezpečnostních funkcí.
///  • **Nevynucuje souhlas.** „Odvolat souhlas" je rovnocenné tlačítko a
///    „Rozhodnu se později" zavře obrazovku bez následku. Vynucený souhlas
///    není svobodný, a tedy právně bezcenný.
///  • **Nezobrazuje texty z appky.** Znění se čte z `GET /consents/texts`.
///
/// Texty rozhraní jsou inline česky (konvence ostatních consent obrazovek,
/// viz `consents_page.dart`) a **vykají**. Právní text vykreslujeme tak, jak
/// přijde ze serveru.
library;

import 'dart:async';

import 'package:flutter/material.dart';

import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/reconsent_notifikace.dart';
import 'package:mobile/core/services/reconsent_service.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/presentation/pages/consents/appka_nebezi_cela.dart';
import 'package:mobile/presentation/pages/consents/odvolani_s_potvrzenim.dart';
import 'package:mobile/core/theme/semantic_colors.dart';

/// 🪤 Mapa se 19. 9. 2026 přesunula do `data/models/consent_info.dart`
/// (`kNazvyUcelu`), protože ji potřebuje i `ReconsentNotifikace` — a import
/// z **service** do **page** by udělal kruh.
/// ⭐ Jméno tu zůstává, ⛔ aby se nemusely přepisovat existující testy.
const Map<String, String> kReconsentPurposeFallbackTitles = kNazvyUcelu;

class ReconsentPage extends StatefulWidget {
  const ReconsentPage({
    super.key,
    required this.prompt,
    this.repository,
    this.service,
  });

  final ReconsentPrompt prompt;

  /// Injektovatelné kvůli testům; v aplikaci se bere z DI.
  final ConsentsRepository? repository;
  final ReconsentService? service;

  @override
  State<ReconsentPage> createState() => _ReconsentPageState();
}

class _ReconsentPageState extends State<ReconsentPage> {
  late final ConsentsRepository _repo =
      widget.repository ?? getIt<ConsentsRepository>();
  late final ReconsentService _service =
      widget.service ?? ReconsentService(repository: _repo);

  /// Účely vyřízené v tomhle sezení (souhlas i odvolání — obojí je rozhodnutí).
  final Set<String> _decided = <String>{};
  final Set<String> _busy = <String>{};

  Future<void> _decide(ReconsentItem item, {required bool grant}) async {
    if (_busy.contains(item.purpose) || _decided.contains(item.purpose)) return;
    // ⚖️ UX02 (V3-F): verze ZOBRAZENÉHO účelu, ⛔ ne globální. 🔴 Dřív tu
    // stálo `widget.prompt.version` ⇒ po změně textu jednoho účelu (6 při
    // globálu 5) by server potvrzení odmítl jako zastaralé.
    final verze = widget.prompt.verzePolozky(item);
    setState(() => _busy.add(item.purpose));
    try {
      if (grant) {
        await _repo.grant(
          item.purpose,
          // Verze i otisk textu jdou ze serveru → audit sedí na to, co uživatel
          // opravdu viděl.
          version: verze.toString(),
          locale: widget.prompt.locale,
          textHash: item.text.textHash,
        );
      } else {
        // 🔴 15. 9. 2026: tady dialog CHYBĚL. Obrazovka souhlasů ho měla,
        // tahle ne — a přitom prochází tytéž účely včetně
        // `third_party_integrations`. ⇒ Odtud si člověk mohl vypnout sběr
        // (a s ním noční alarmy) **potichu**.
        // ⭐⭐ *Novou kontrolu dáváš tam, kde věc VZNIKÁ.*
        final odvolano = await odvolejSPotvrzenim(
          context: context,
          repo: _repo,
          purpose: item.purpose,
        );
        if (!odvolano) {
          // ⭐ Člověk couvl. ⛔ Rozhodnutí se NEZAPISUJE (`markDecided`) —
          // nerozhodl se, jen si to rozmyslel ⇒ zeptáme se příště znovu.
          // ⛔ A ŽÁDNÁ chybová hláška: zrušení není chyba.
          if (!mounted) return;
          setState(() => _busy.remove(item.purpose));
          return;
        }
      }
      // Rozhodnuto → pro tuhle verzi se už neptáme (i kdyby server odpověděl
      // jinak, než čekáme).
      // ⚖️ UX02: klíč (účel, verze účelu) — ⛔ ne globální verze.
      await _service.markDecided(verze, item.purpose);
      if (!mounted) return;
      setState(() {
        _busy.remove(item.purpose);
        _decided.add(item.purpose);
      });
      final messenger = ScaffoldMessenger.of(context);
      final navigator = Navigator.of(context);
      messenger.showSnackBar(SnackBar(
        content: Text(
          grant
              ? 'Souhlas jsme uložili.'
              // T1-16: neudělený souhlas se „neodvolává".
              : (item.currentlyGranted
                  ? 'Souhlas jsme odvolali.'
                  : 'Rozhodnutí jsme uložili.'),
        ),
      ),);
      if (_remaining.isEmpty && navigator.canPop()) {
        navigator.pop();
      }
    } catch (e) {
      debugPrint('[reconsent] uložení rozhodnutí selhalo: $e');
      if (!mounted) return;
      setState(() => _busy.remove(item.purpose));
      // ⚖️ 22. 9. 2026 (rozhodnutí majitele 18. 9., bod 10):
      // ⭐ **VĚTA ZE SERVERU.**
      //
      // 🔴 Tahle obrazovka je to ⛔ nejhorší možné místo pro obecnou hlášku:
      // ⭐ jde tudy **grant s `text_hash`**, takže je to jediné místo
      // v appce, kde `text_hash_mismatch` (409) opravdu nastane. Uživatel
      // by se dozvěděl *„zkontrolujte připojení"* nad chybou, která
      // ⛔ se sítí ⛔ nemá nic společného — a zkoušel by to znovu donekonečna.
      //
      // ⚠️ Fallback zůstává doslova ten původní, ⭐ včetně věty
      // *„do té doby platí vaše dosavadní nastavení"*: člověk musí vědět,
      // že se ⛔ **nic nezměnilo**, ⛔ ne jen že se něco nepovedlo.
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(
          content: Text(
            describeApiError(
              e,
              fallback:
                  'Změnu se nepodařilo uložit. Zkontrolujte připojení '
                  'a zkuste to prosím znovu — do té doby platí vaše '
                  'dosavadní nastavení.',
            ),
          ),
        ),
      );
    }
  }

  /// T1-16 / O8 A (29. 9. 2026): ⭐ **Pravdivý text.** Nový uživatel
  /// s Dexcomem dostal tuhle obrazovku s větou *„Text souhlasu, na který jste
  /// kdysi kývl(a), se změnil"* — přitom nikdy nic neudělil. Server ji ukazuje
  /// i pro souhlas, který **chybí nebo je odvolaný**, zatímco se sbírá
  /// (`consent_service._doplnit_obnoveni_sberu`).
  ///
  /// * všechny položky neudělené ⇒ „Potřebujeme váš souhlas" (první udělení),
  /// * všechny udělené na starší znění ⇒ původní texty beze změny,
  /// * mix ⇒ neutrální text, který platí pro obojí.
  bool get _jenNeudelene =>
      widget.prompt.items.every((i) => !i.currentlyGranted);

  bool get _mix =>
      !_jenNeudelene && widget.prompt.items.any((i) => !i.currentlyGranted);

  String get _nadpisObrazovky => _jenNeudelene
      ? 'Potřebujeme váš souhlas'
      : (_mix ? 'Souhlasy k rozhodnutí' : 'Souhlasy se změnily');

  String get _nadpisKarty => _jenNeudelene
      ? 'Chybí nám váš souhlas'
      : (_mix
          ? 'Souhlasy čekají na vaše rozhodnutí'
          : 'Upravili jsme znění souhlasů');

  String _uvodniText() {
    final verze = _verzeVHlavicce();
    if (_jenNeudelene) {
      return 'K tomu, co máte v aplikaci zapnuté (například připojený '
          'senzor nebo hodinky), od vás zatím nemáme platný souhlas. Níže '
          'je jeho znění$verze přesně tak, jak je uložené na serveru. '
          'Přečtěte si ho prosím a rozhodněte se — souhlasit i nesouhlasit '
          'je rovnocenná volba.';
    }
    if (_mix) {
      return 'U některých souhlasů se změnilo znění, jiné od vás zatím '
          'nemáme. U každého je níže jeho znění$verze přesně tak, jak je '
          'uložené na serveru. Přečtěte si je prosím a rozhodněte se — '
          'souhlasit i odmítnout je rovnocenná volba.';
    }
    return 'Text souhlasu, na který jste kdysi kývli, se změnil. '
        'Níže je jeho nové znění$verze '
        'přesně tak, jak je uložené na serveru. Přečtěte si ho '
        'prosím a rozhodněte se znovu — souhlasit i odvolat je '
        'rovnocenná volba.';
  }

  List<ReconsentItem> get _remaining => widget.prompt.items
      .where((i) => !_decided.contains(i.purpose))
      .toList();

  /// Lidsky: „6 dní" / „zítra" / „dnes je poslední den".
  static String _kolikZbyva(int dnu) {
    if (dnu <= 0) return 'Dnes je poslední den';
    if (dnu == 1) return 'Zbývá poslední den';
    if (dnu < 5) return 'Zbývají $dnu dny';
    return 'Zbývá $dnu dní';
  }

  static String _nazev(String purpose) =>
      kReconsentPurposeFallbackTitles[purpose] ?? purpose;

  /// ⏱️ Karta „máte na to lhůtu a tohle se stane, když ji necháte projít".
  ///
  /// ═════════════════════════════════════════════════════════════════════
  /// 🔴 PROČ (19. 9. 2026)
  /// ═════════════════════════════════════════════════════════════════════
  ///
  /// Do dneška tenhle soubor neobsahoval slovo *„lhůta"*, *„dní"* ani
  /// *„zastaví"* ⛔ **ani jednou**. ⇒ Člověk mohl dostat tři výzvy, ⛔ ani
  /// jednou se nedozvědět, že něco běží, a pak zjistit, že mu appka
  /// nefunguje celá. Majitel: *„aby se to nestalo jakoby náhodou někomu"*.
  ///
  /// ⭐⭐ *Souhlas, u kterého jsme zamlčeli následek, ⛔ není informovaný.*
  ///
  /// ═════════════════════════════════════════════════════════════════════
  /// ⛔ A DRUHÁ POLOVINA: TAHLE KARTA SE UKÁŽE ⛔ JEN KDYŽ JE PRAVDIVÁ
  /// ═════════════════════════════════════════════════════════════════════
  ///
  /// Volá se ⛔ jen při `lhuta.maCoRict` — tedy když server variantu C
  /// **opravdu má zapnutou** a pošle čísla. Při vypnuté se po lhůtě
  /// ⛔ nestane nic ⇒ věta o zastavení by byla **lež**, jen obráceným
  /// směrem. ⭐⭐ *Nesmíme hrozit něčím, co neuděláme.*
  ///
  /// ⭐ Všechna čísla i seznamy jdou **ze serveru** — ⛔ nic natvrdo.
  Widget _lhutaKarta(ThemeData theme, LhutaObnoveni l) {
    final nejmene = l.nejmeneDnu;
    final naleha = nejmene != null && nejmene <= 2;
    final barva = naleha ? theme.colorScheme.error : SemanticColors.pozastavenoTmava;

    return Card(
      key: const Key('reconsent_lhuta_karta'),
      color: barva.withValues(alpha: 0.08),
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Row(children: [
              Icon(naleha ? Icons.timer : Icons.schedule, color: barva),
              const SizedBox(width: 10),
              Expanded(
                child: Text(
                  nejmene == null
                      ? 'Na potvrzení máte lhůtu'
                      : _kolikZbyva(nejmene),
                  style: theme.textTheme.titleMedium
                      ?.copyWith(fontWeight: FontWeight.w700, color: barva),
                ),
              ),
            ],),
            const SizedBox(height: 8),
            Text(
              'Na potvrzení nového znění máte ${l.lhutaDnu} dní. '
              'Když je necháte projít, u těchto účelů zpracování '
              'POZASTAVÍME:',
              style: theme.textTheme.bodyMedium,
            ),
            const SizedBox(height: 8),
            // ⭐ Jmenovitě, ⛔ ne „některé funkce". Člověk musí vědět CO.
            for (final p in l.zastavitelne)
              Padding(
                padding: const EdgeInsets.only(bottom: 4),
                child: Text(
                  l.zbyvaDnu.containsKey(p)
                      ? '• ${_nazev(p)} — ${_kolikZbyva(l.zbyvaDnu[p]!).toLowerCase()}'
                      : '• ${_nazev(p)}',
                  style: theme.textTheme.bodySmall,
                ),
              ),
            const SizedBox(height: 8),
            // 🔴 NEJDŮLEŽITĚJŠÍ VĚTA CELÉ KARTY.
            // ⚠️ Bez ní si člověk myslí, že přijde i o alarmy — a začne
            // appce nedůvěřovat v tom jediném, na čem opravdu záleží.
            // ⭐ Alarmové účely posílá server v `nikdy_nezastavime`; appka
            // si je ⛔ nevymýšlí.
            Container(
              padding: const EdgeInsets.all(10),
              decoration: BoxDecoration(
                color: SemanticColors.alarmyBezi.withValues(alpha: 0.12),
                borderRadius: BorderRadius.circular(8),
              ),
              child: Row(children: [
                const Icon(Icons.notifications_active,
                    size: 18, color: SemanticColors.alarmyBeziTmava,),
                const SizedBox(width: 8),
                Expanded(
                  child: Text(
                    'Upozornění na nízkou glykémii a měření ze senzoru '
                    'běží dál. Ty se NIKDY nezastavují.',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: SemanticColors.alarmyBeziText),
                  ),
                ),
              ],),
            ),
            const SizedBox(height: 8),
            // ⭐ Cesta zpátky — ⛔ nikdy to nesmí vypadat nevratně.
            Text(
              'Nic z toho není nevratné: jakmile souhlas potvrdíte, '
              'zpracování se zase obnoví. Potvrdit jde kdykoli '
              'v Nastavení → Souhlasy a soukromí dat.',
              style:
                  theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
            ),
          ],
        ),
      ),
    );
  }

  void _later() {
    final navigator = Navigator.of(context);
    if (navigator.canPop()) navigator.pop();
  }

  @override
  Widget build(BuildContext context) {
    final theme = Theme.of(context);
    final remaining = _remaining;
    return Scaffold(
      appBar: AppBar(
        title: Text(_nadpisObrazovky),
      ),
      body: ListView(
        padding: const EdgeInsets.fromLTRB(12, 12, 12, 32),
        children: [
          Card(
            child: Padding(
              padding: const EdgeInsets.all(16),
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Row(
                    children: [
                      Icon(Icons.privacy_tip_outlined,
                          color: theme.colorScheme.primary,),
                      const SizedBox(width: 10),
                      Expanded(
                        child: Text(
                          _nadpisKarty,
                          style: theme.textTheme.titleMedium
                              ?.copyWith(fontWeight: FontWeight.w700),
                        ),
                      ),
                    ],
                  ),
                  const SizedBox(height: 8),
                  Text(
                    _uvodniText(),
                    style: theme.textTheme.bodyMedium,
                  ),
                  const SizedBox(height: 8),
                  Text(
                    'Rozhodnutí můžete odložit a aplikaci používat dál. '
                    'Upozornění na nízkou glykémii a měření ze senzoru běží '
                    'nezávisle na souhlasech — ty se týkají zpracování '
                    'a sdílení dat, ne bezpečnostních funkcí.',
                    style: theme.textTheme.bodySmall
                        ?.copyWith(color: theme.hintColor),
                  ),
                ],
              ),
            ),
          ),
          // ⏱️ LHŮTA — ⭐ jen když je to pravda. Viz `_lhutaKarta`.
          if (widget.prompt.lhuta.maCoRict) ...[
            const SizedBox(height: 8),
            _lhutaKarta(theme, widget.prompt.lhuta),
          ],
          const SizedBox(height: 4),
          // Když se obrazovka nemá kam zavřít (teoreticky jediná v zásobníku),
          // ať uživatel aspoň vidí, že je hotovo.
          if (remaining.isEmpty)
            const Padding(
              padding: EdgeInsets.all(16),
              child: Text('Hotovo — vše jste vyřídili.'),
            ),
          for (final item in remaining) _buildItem(theme, item),
          const SizedBox(height: 8),
          Center(
            child: TextButton(
              onPressed: _later,
              child: const Text('Rozhodnu se později'),
            ),
          ),
          const SizedBox(height: 4),
          Padding(
            padding: const EdgeInsets.symmetric(horizontal: 8),
            child: Text(
              'Souhlasy najdete kdykoli v Nastavení → Souhlasy a soukromí dat.',
              textAlign: TextAlign.center,
              style: theme.textTheme.bodySmall?.copyWith(color: theme.hintColor),
            ),
          ),
        ],
      ),
    );
  }

  /// ⚖️ UX02: číslo verze v hlavičce jen tehdy, když je u všech položek
  /// **stejné** — ⛔ jinak by hlavička tvrdila verzi, kterou některý účel
  /// nemá. (Každá karta níž říká svou verzi sama.)
  String _verzeVHlavicce() {
    final verze = {
      for (final i in widget.prompt.items) widget.prompt.verzePolozky(i),
    };
    return verze.length == 1 ? ' (verze ${verze.single})' : '';
  }

  Widget _buildItem(ThemeData theme, ReconsentItem item) {
    final busy = _busy.contains(item.purpose);
    // ⚖️ UX02: verze TOHOTO účelu (⛔ ne globální).
    final verze = widget.prompt.verzePolozky(item);
    final title = item.text.title.isNotEmpty
        ? item.text.title
        : (kReconsentPurposeFallbackTitles[item.purpose] ?? item.purpose);
    return Card(
      child: Padding(
        padding: const EdgeInsets.all(16),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text(
              title,
              style: theme.textTheme.titleSmall
                  ?.copyWith(fontWeight: FontWeight.w700),
            ),
            const SizedBox(height: 6),
            Text(
              // T1-16: neudělený souhlas ⛔ nemá „nové" znění ani „dříve".
              !item.currentlyGranted
                  ? 'Znění souhlasu (verze $verze)'
                  : item.grantedVersion == null
                  ? 'Nové znění (verze $verze)'
                  : 'Nové znění — dříve jste souhlasili s verzí '
                      '${item.grantedVersion}, nyní platí verze '
                      '$verze.',
              style: theme.textTheme.bodySmall
                  ?.copyWith(color: theme.hintColor),
            ),
            const SizedBox(height: 10),
            // PRÁVNÍ TEXT ZE SERVERU — nikdy ne kopie zamrzlá v appce.
            Text(item.text.body, style: theme.textTheme.bodyMedium),
            const SizedBox(height: 14),
            Wrap(
              spacing: 8,
              runSpacing: 8,
              children: [
                FilledButton(
                  onPressed:
                      busy ? null : () => _decide(item, grant: true),
                  child: Text(
                    item.currentlyGranted
                        ? 'Souhlasím s novým zněním'
                        : 'Souhlasím',
                  ),
                ),
                OutlinedButton(
                  onPressed:
                      busy ? null : () => _decide(item, grant: false),
                  // T1-16: co není udělené, se „neodvolává".
                  child: Text(
                    item.currentlyGranted ? 'Odvolat souhlas' : 'Nesouhlasím',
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

/// Běží už kontrola? (dashboard se může přestavět víckrát)
bool _reconsentInFlight = false;

/// Zjisti u serveru, jestli se má appka znovu zeptat na souhlas — a když ano,
/// otevři [ReconsentPage].
///
/// Volá se z dashboardu (první obrazovka po přihlášení) přes post-frame
/// callback, tedy až po vykreslení. **Best-effort a fail-open:** jakékoli
/// selhání (offline, server mimo, 401) se jen zaloguje a appka jede dál.
/// Nic v téhle cestě nesouvisí s alarmy ani se stahováním CGM.
Future<void> maybeShowReconsent(
  BuildContext context, {
  ReconsentService? service,
}) async {
  if (_reconsentInFlight) return;
  _reconsentInFlight = true;
  try {
    final svc =
        service ?? ReconsentService(repository: getIt<ConsentsRepository>());
    final prompt = await svc.check(locale: _currentLocale());
    if (prompt == null) return;
    // ⚖️ UX02 (V3-F): strop „3× a dost" per (účel, verze), ⛔ ne globálně.
    await svc.markPromptShown(prompt);

    // 🔔 19. 9. 2026 — „pásek i kšandy": naplánuj tři připomínky.
    //
    // ⭐ **Tady, ⛔ ne v `check()`.** `check()` je podle své vlastní
    // dokumentace *„čistě čtecí kontrola"* — a plánování **zapisuje** do
    // `SharedPreferences`, tedy do téhož úložiště, ze kterého si `check()`
    // čte frekvenční strop. Když jsem to dal tam, spadly tři testy.
    // ⭐⭐ *Vedlejší účinek ve funkci, jejíž dokumentace tvrdí, že žádný
    // nemá, je chyba ⛔ i když zrovna projde.*
    //
    // ⭐ A dává to smysl i významem: plánuje se ve chvíli, kdy jsme se
    // **opravdu zeptali** (`markPromptShown` je hned nad tím), ⛔ ne při každém
    // nahlédnutí na stav.
    //
    // ⛔ `unawaited` — dialog ⛔ nesmí čekat na notifikační plugin.
    // ⛔ Fail-open uvnitř; při vypnuté variantě C ⛔ nenaplánuje nic
    // (*nesmíme hrozit něčím, co neuděláme*).
    unawaited(ReconsentNotifikace.naplanujJednou(
      lhuta: prompt.lhuta,
      verze: prompt.version,
      nazvyUcelu: [
        for (final p in prompt.lhuta.zastavitelne) kNazvyUcelu[p] ?? p,
      ],
    ),);

    if (!context.mounted) return;
    await Navigator.of(context, rootNavigator: true).push<void>(
      MaterialPageRoute<void>(
        builder: (_) => ReconsentPage(prompt: prompt, service: svc),
      ),
    );
  } catch (e) {
    debugPrint('[reconsent] kontrola selhala (nekritické): $e');
  } finally {
    _reconsentInFlight = false;
  }
}

/// ⚠️ Po lhůtě: ukaž **jednou** dialog „aplikace neběží celá" a vrať seznam
/// zastavených účelů pro **trvalý pásek**.
///
/// ═══════════════════════════════════════════════════════════════════════════
/// 🔴 PROČ JE TO ZVLÁŠŤ OD [maybeShowReconsent]
/// ═══════════════════════════════════════════════════════════════════════════
///
/// [maybeShowReconsent] je **výzva k souhlasu** a má strop *„3× a dost"* —
/// donekonečna opakovaná výzva není svobodně udělený souhlas. ⇒ Jakmile ten
/// strop dojde, `check()` vrátí `null` a ⛔ **neřekne se vůbec nic**.
///
/// ⛔ Jenže tou dobou už může být zpracování **zastavené** — a to ⛔ NENÍ
/// výzva, ⭐ je to **fakt o stavu appky**. Zamlčet ho je horší než vyrušit.
/// ⭐⭐ *Připomínka je tlak. Oznámení o stavu je informace.*
///
/// ⚠️ **Stojí to jeden `GET /consents` navíc** oproti [maybeShowReconsent].
/// ⭐ Je to schválně: dashboard ten seznam potřebuje **i tak** kvůli pásku,
/// a slepit obojí do jednoho volání by znamenalo provázat dvě věci, které
/// mají ⛔ **různá pravidla** (strop vs. bez stropu). *Raději jeden dotaz
/// navíc než jedna sdílená cesta se dvěma významy.*
///
/// ⛔ Fail-open: cokoli selže ⇒ prázdný seznam, ⛔ žádný dialog, appka jede.
Future<List<ConsentStoppedPurpose>> maybeShowAppkaNecela(
  BuildContext context, {
  ConsentsRepository? repository,
}) async {
  try {
    final repo = repository ?? getIt<ConsentsRepository>();
    final snapshot = await repo.getSnapshot();
    if (snapshot.stopped.isEmpty) return const [];
    if (!context.mounted) return snapshot.stopped;

    // ⭐ Verze znění klíčuje „už jsme to řekli". ❔ Když ji neznáme,
    // použije se 0 — ⛔ pořád jen jednou, jen bez rozlišení verzí.
    final texts = await repo.getTexts(locale: _currentLocale()).then(
          (t) => t.version ?? 0,
          onError: (_) => 0,
        );
    if (!context.mounted) return snapshot.stopped;
    await ukazJednouDialogONecelosti(
      context: context,
      zastavene: snapshot.stopped,
      verze: texts,
    );
    return snapshot.stopped;
  } catch (e) {
    debugPrint('[reconsent] kontrola zastavených selhala (nekritické): $e');
    return const [];
  }
}

/// Jazyk pro dotaz na texty (server umí fallback na `cs`).
String _currentLocale() {
  try {
    return getIt<AppSettingsNotifier>().locale.languageCode;
  } catch (_) {
    return 'cs';
  }
}
