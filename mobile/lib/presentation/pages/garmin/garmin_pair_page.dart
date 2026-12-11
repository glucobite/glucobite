// Widget v2 (2026-08): obrazovka „Připojit hodinky".
//
// ⭐ SMĚR PÁROVÁNÍ SE OTOČIL (2026-08-27)
// ---------------------------------------
// Dřív tahle obrazovka kód VYDÁVALA a uživatel ho opisoval v Garmin Connect
// Mobile do *App Settings* widgetu. To u **sideloadované** Connect IQ aplikace
// vůbec nejde — nepublikovaná appka se v Garmin Connect Mobile neobjeví,
// takže žádné App Settings nemá.
//
// Nově kód obrazovka PŘIJÍMÁ: hodinky si ho vyžádají samy a zobrazí na
// displeji, uživatel ho opíše sem. Hodinky si pak doptáváním vyzvednou token.
// Stejný model jako párování televizní aplikace.
//
// ⭐ PÁROVÁNÍ JE ZE SERVERU DVOUKROKOVÉ (2026-08-27, druhá vlna)
//   1. [_submit] zavolá `/pair-lookup` → ⛔ JEN PŘEČTE, s čím se páruje,
//   2. [_confirmPairing] ukáže model a čeká na uživatele,
//   3. „Spárovat" → `/pair-confirm` (teprve tohle sváže hodinky s účtem),
//      „Zrušit" → NEVOLÁ SE NIC a na serveru nic nezůstane.
//   Zrušený `/pair-claim` obojí dělal najednou, takže se obrazovka ptala až
//   po dokončeném párování a „Zrušit" neodvolalo nic.
//
// ⛔ PRAVIDLA, KTERÁ SE TU NESMÍ PORUŠIT
//   1. Kód se NIKDY neloguje ani neposílá do telemetrie — je to jednorázový
//      přihlašovací údaj s platností 5 minut. Totéž platí pro `pairing_id`
//      z lookupu: žije JEN v lokální proměnné mezi lookupem a confirmem,
//      ⛔ neukládá se, neloguje se, neukazuje se.
//   2. ⭐ POTVRZOVACÍ DIALOG S MODELEM HODINEK JE POVINNÝ. Viz [_confirmPairing]
//      — je to jediná obrana proti podstrčenému kódu a NESMÍ se „zjednodušit".
//      ⛔ Zvlášť se nesmí volat `/pair-confirm` dřív, než uživatel klepne.
//   3. Selhání kteréhokoli volání NESMÍ shodit obrazovku: chyba se ukáže jako
//      česká věta a zbytek stránky funguje dál.
//   4. Odpojení zařízení = hodinky přestanou posílat data. Musí to být
//      v potvrzení napsané, ne až v důsledku.
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:dio/dio.dart';
import 'package:get_it/get_it.dart';

import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/core/utils/server_error_message.dart';
import 'package:mobile/data/remote/garmin_pair_api_client.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/widgets/ds/ds.dart';

/// ⭐ HUB03 (audit 2026-09-23, V4-C): text k `lastSeenAt` spárovaných hodinek.
///
/// 🪤 Dřív „Naposledy poslalo data …". Server ale `last_seen_at` posouvá při
/// KAŽDÉM kontaktu hodinek — i když si jen stáhly glykémii a nic zdravotního
/// neposlaly (`garmin_ciq.py` → `touch_last_seen` i u odpovědi 204 bez dat).
/// Text tvrdil něco, co údaj neříká. Teď poctivě „Naposledy se ozvalo …".
/// Bez údaje: „Zatím se neozvalo" (⛔ ne „právě teď").
String garminPosledniKontaktText(DateTime? seen, DateTime now) {
  if (seen == null) {
    return 'Zatím se neozvalo';
  }
  final diff = now.difference(seen);
  if (diff.isNegative || diff.inMinutes < 1) {
    return 'Naposledy se ozvalo právě teď';
  }
  if (diff.inMinutes < 60) {
    return 'Naposledy se ozvalo před ${diff.inMinutes} min';
  }
  if (diff.inHours < 24) {
    return 'Naposledy se ozvalo před ${diff.inHours} h';
  }
  return 'Naposledy se ozvalo před ${diff.inDays} dny';
}

/// Formátovač pole pro párovací kód: `XXXX-XXXX`.
///
/// * velká písmena automaticky,
/// * znaky mimo abecedu (včetně `0`, `O`, `1`, `I`, `L`) se do pole vůbec
///   nedostanou — uživatel opisuje z malého displeje na zápěstí a hláška
///   „neplatný znak" by mu nijak nepomohla; v kódu takový znak nikdy není,
///   takže ho není na co „opravit" (viz [kGarminPairAlphabet]),
/// * pomlčka se doplňuje průběžně, ale jde vložit i kód bez ní —
///   [sanitizeGarminPairCode] ji stejně zahodí.
///
/// ⚠️ Kurzor se po každé úpravě staví na KONEC. U osmiznakového kódu je to
/// v pořádku a je to výrazně bezpečnější než dopočítávat posun kurzoru kolem
/// vkládané pomlčky (klasický zdroj `RangeError` při vkládání ze schránky).
class GarminPairCodeInputFormatter extends TextInputFormatter {
  const GarminPairCodeInputFormatter();

  @override
  TextEditingValue formatEditUpdate(
    TextEditingValue oldValue,
    TextEditingValue newValue,
  ) {
    final formatted = formatGarminPairCode(
      sanitizeGarminPairCode(newValue.text),
    );
    return TextEditingValue(
      text: formatted,
      selection: TextSelection.collapsed(offset: formatted.length),
    );
  }
}

/// Párování hodinek Garmin opsáním kódu z displeje + správa zařízení.
///
/// Texty jsou české natvrdo — stejně jako celý Health hub a okolní stránky
/// Garminu (`health_hub_page.dart`, `garmin_setup_page.dart`). Zavádět tady
/// jako v jediném místě ARB by znamenalo dvě konvence vedle sebe.
class GarminPairPage extends StatefulWidget {
  const GarminPairPage({super.key, this.api, this.clock});

  /// Vstřik klienta pro test. V aplikaci `null` ⇒ bere se z GetIt.
  final GarminPairApiClient? api;

  /// Zdroj „teď" pro popisky „naposledy poslalo data". Jen pro test.
  final DateTime Function()? clock;

  @override
  State<GarminPairPage> createState() => _GarminPairPageState();
}

class _GarminPairPageState extends State<GarminPairPage> {
  late final GarminPairApiClient _api =
      widget.api ?? GetIt.instance<GarminPairApiClient>();

  DateTime _now() => (widget.clock ?? DateTime.now)();

  /// ⛔ Obsah NIKDY nelogovat — je to párovací kód.
  final TextEditingController _codeCtrl = TextEditingController();

  bool _claiming = false;

  /// Česká hláška k poslednímu selhání párování. `null` = žádná chyba.
  String? _claimError;

  /// Klidná zpráva, která NENÍ chyba volání — typicky zrušené potvrzení.
  /// Musí zůstat vidět, dokud uživatel nezkusí znovu.
  String? _claimWarning;

  /// Hláška o úspěchu (co se stane dál).
  String? _claimSuccess;

  List<GarminDevice> _devices = const [];
  bool _devicesLoading = true;

  /// Nepodařilo se načíst seznam zařízení. Pravidlo projektu: appka NESMÍ
  /// vypadat zdravě, když není — prázdný seznam by lhal „nic spárováno".
  String? _devicesError;

  @override
  void initState() {
    super.initState();
    // Překresluje tlačítko „Spárovat" (povolené až u osmi znaků).
    _codeCtrl.addListener(_onCodeChanged);
    _loadDevices();
  }

  @override
  void dispose() {
    _codeCtrl.removeListener(_onCodeChanged);
    _codeCtrl.dispose();
    super.dispose();
  }

  void _onCodeChanged() {
    if (mounted) setState(() {});
  }

  // ─────────────────────────── potvrzení kódu ───────────────────────────

  String get _bareCode => sanitizeGarminPairCode(_codeCtrl.text);

  bool get _codeComplete => _bareCode.length == kGarminPairCodeLength;

  Future<void> _submit() async {
    if (_claiming) return;
    if (!_codeComplete) {
      setState(() {
        _claimError = 'Kód má osm znaků. Opište ho prosím celý.';
        _claimSuccess = null;
      });
      return;
    }

    setState(() {
      _claiming = true;
      _claimError = null;
      _claimWarning = null;
      _claimSuccess = null;
    });

    // ⛔ Kód se drží v lokální proměnné a předává se dál až do confirmu.
    // Číst `_bareCode` znovu po dialogu by znamenalo potvrdit něco jiného,
    // než co uživatel před chvílí schválil.
    final code = _bareCode;

    final GarminPairLookup lookup;
    try {
      // ⛔ JEN ČTE. Dokud uživatel nepotvrdí, na serveru se nic nestalo.
      lookup = await _api.lookupPairCode(code);
    } catch (e) {
      // Fail-safe: cokoli se pokazí skončí jako věta pod tlačítkem.
      // ⛔ Chybu NElogujeme s tělem požadavku — je v něm kód.
      if (!mounted) return;
      setState(() {
        _claiming = false;
        _claimError = _describeLookupError(e);
      });
      return;
    }

    if (!mounted) return;
    // `_claiming` ZŮSTÁVÁ true až do konce celého dvoukrokového párování —
    // brání to druhému odeslání, když se dialog z jakéhokoli důvodu zavře
    // a uživatel klepne znovu.
    await _confirmPairing(code, lookup);
  }

  /// Hláška k selhání `/pair-lookup`.
  ///
  /// ⚠️ 400 a 429 se NESMÍ nechat na [describeApiError]: server u nich vrací
  /// strojové `{"detail": "invalid_code"}` / `{"detail": "too_many_attempts"}`
  /// a ten helper vezme `detail` jako hotovou větu pro uživatele. Uživatel by
  /// pak četl „invalid_code".
  static String _describeLookupError(Object error) {
    if (error is DioException) {
      final code = error.response?.statusCode;
      if (code == 400 || code == 404 || code == 422) {
        // Server ZÁMĚRNĚ nerozlišuje „neexistuje / prošlý / už použitý", ať
        // nejde hádáním zjistit, který kód existuje. Hláška to kopíruje.
        return 'Kód neplatí nebo vypršel. Nechte si na hodinkách zobrazit '
            'nový.';
      }
      if (code == 429) {
        return 'Příliš mnoho pokusů, zkuste to za chvíli.';
      }
    }
    return describeApiError(
      error,
      fallback: 'Hodinky se nepodařilo spárovat. Zkuste to prosím znovu.',
    );
  }

  /// Hláška k selhání `/pair-confirm`.
  ///
  /// ⚠️ Liší se od [_describeLookupError] ZÁMĚRNĚ: kód tady před chvílí platil
  /// (lookup prošel), takže 400 v drtivé většině znamená, že mezitím vypršel —
  /// uživatel četl dialog a okno je jen 5 minut. „Kód neplatí" by ho poslalo
  /// hledat překlep, který v kódu není.
  static String _describeConfirmError(Object error) {
    if (error is DioException) {
      final code = error.response?.statusCode;
      if (code == 400 || code == 404 || code == 422) {
        return 'Kód mezitím vypršel. Nechte si na hodinkách zobrazit nový.';
      }
      if (code == 429) {
        return 'Příliš mnoho pokusů, zkuste to za chvíli.';
      }
    }
    return describeApiError(
      error,
      fallback: 'Hodinky se nepodařilo spárovat. Zkuste to prosím znovu.',
    );
  }

  // ══════════════════════════════════════════════════════════════════════
  //  ⭐⛔ POVINNÝ POTVRZOVACÍ KROK — NESMÍ SE ODSTRANIT ANI „ZJEDNODUŠIT"
  // ══════════════════════════════════════════════════════════════════════
  //
  // PROČ TU JE:
  // Otočený směr párování (hodinky vydají kód, uživatel ho opíše sem) má
  // riziko, které původní směr neměl — **útok podstrčeným kódem**. Útočník si
  // nechá vygenerovat kód na SVÝCH hodinkách a podstrčí ho oběti („zadejte si
  // prosím tenhle kód, ať vám to funguje"). Oběť ho potvrdí a útočníkovy
  // hodinky dostanou přístup k jejím zdravotním datům — glykémii, inzulinu.
  // Ze serveru to vypadá jako naprosto legitimní párování a sám to nepozná
  // (viz `backend/services/garmin_pair_service.py`, sekce o útoku).
  //
  // Jediná obrana je, že uživatel VIDÍ, CO SCHVALUJE: model zařízení, které
  // o kód požádalo. Je to stejný model jako párování televizní aplikace —
  // a stejně jako tam se to čistě serverově vyřešit nedá.
  //
  // ⛔ Kdo by tenhle dialog v budoucnu chtěl vyhodit „ať je párování na jedno
  //    kliknutí": tím se ruší JEDINÁ obrana proti podstrčenému kódu. Ne.
  //
  // ⭐ „ZRUŠIT" TEĎ OPRAVDU RUŠÍ. Sem se přijde po `/pair-lookup`, který je
  //    striktně read-only — dokud se nezavolá `/pair-confirm` ve větvi „Ano",
  //    na serveru žádné párování neexistuje a hodinky si přes `/pair-poll`
  //    nemají co vyzvednout. Dřív to tak nebylo (`/pair-claim` sváděl obojí
  //    do jednoho volání) a obrazovka musela po zrušení posílat uživatele
  //    zařízení odpojovat.
  //    ⛔ Proto se `/pair-confirm` NESMÍ zavolat nikde jinde než ve větvi po
  //    kladném výsledku dialogu. Hlídá to test „Zrušit NEVOLÁ pair-confirm".
  Future<void> _confirmPairing(String code, GarminPairLookup lookup) async {
    final label = lookup.modelLabel;

    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: context.gb.surface,
        title: Text('Spárovat hodinky?', style: DT.title(color: context.gb.text, fontSize: 17)),
        content: Column(
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Text.rich(
              TextSpan(
                style: DT.font(fontSize: 14, color: context.gb.text2, height: 1.4),
                children: [
                  const TextSpan(text: 'Model: '),
                  TextSpan(
                    // ⛔ Neznámý model = syrová hodnota ze serveru, NIKDY
                    //    „neznámé zařízení". Uživatel musí vidět přesně to,
                    //    co mu server řekl — jinak nemá podle čeho poznat
                    //    cizí hodinky.
                    text: label ?? 'hodinky model neuvedly',
                    style: DT.font(
                      fontSize: 15,
                      fontWeight: FontWeight.w800,
                      color: label == null ? context.gb.warn : context.gb.text,
                    ),
                  ),
                ],
              ),
            ),
            if (label == null) ...[
              const SizedBox(height: DT.s3),
              // ⛔ Chybějící model se NESMÍ přejít mlčky — právě on je tou
              //    obranou. Bez něj uživatel schvaluje naslepo.
              _noteRow(
                Icons.warning_amber_rounded,
                'Hodinky svůj model neposlaly, takže nejde ověřit, čí jsou. '
                'Pokračujte, jen pokud kód opravdu svítí na displeji VAŠICH '
                'hodinek.',
                context.gb.warn,
              ),
            ],
            const SizedBox(height: DT.s3),
            Text(
              'Hodinky získají přístup k vašim údajům o glykémii a inzulinu.',
              style: DT.font(fontSize: 13.5, color: context.gb.text2, height: 1.4),
            ),
            const SizedBox(height: DT.s3),
            Text(
              'Pokud jste o kód sami nepožádali na svých hodinkách, párování '
              'zrušte.',
              style: DT.font(fontSize: 12.5, color: context.gb.text3, height: 1.4),
            ),
          ],
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text('Zrušit', style: DT.font(color: context.gb.text2)),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text(
              'Spárovat',
              style: DT.font(color: context.gb.copper.accent, fontWeight: FontWeight.w700),
            ),
          ),
        ],
      ),
    );

    if (!mounted) return;

    if (ok != true) {
      // ⭐ Na serveru se OPRAVDU nic nestalo — lookup nic nezapisuje a confirm
      // se nezavolal. Žádné varování, žádné posílání uživatele něco odpojovat;
      // jen klidné potvrzení, že se nic neděje.
      // ⛔ Seznam zařízení se schválně NEPŘENAČÍTÁ: nemá se co změnit a další
      // volání by jen naznačovalo, že se možná něco stalo.
      setState(() {
        _claiming = false;
        _claimWarning = 'Párování jste zrušili. Kód se nepoužil a hodinky '
            'zůstávají nepřipojené.';
      });
      return;
    }

    final GarminPairConfirmation confirmation;
    try {
      // Teprve TEĎ se hodinky svážou s účtem. `pairing_id` jde rovnou z lookupu
      // do volání — ⛔ nikam se neukládá ani nevypisuje.
      confirmation = await _api.confirmPairCode(code, lookup.pairingId);
    } catch (e) {
      // ⛔ Nepovedené potvrzení se NESMÍ tvářit jako úspěch. Nejčastější případ:
      // kód vypršel, zatímco uživatel četl dialog (okno je 5 minut).
      if (!mounted) return;
      setState(() {
        _claiming = false;
        _claimError = _describeConfirmError(e);
      });
      return;
    }

    if (!mounted) return;

    // Server model vrací znovu — ukazujeme ten POTVRZENÝ, ať hláška odpovídá
    // tomu, co se opravdu svázalo. Když ho neposlal, zůstane popisek z dialogu.
    final confirmedLabel = confirmation.modelLabel ?? label;

    setState(() {
      _claiming = false;
      _codeCtrl.clear();
      _claimSuccess = confirmedLabel == null
          ? 'Potvrzeno. Hodinky se během chvíle připojí a objeví se '
              'v seznamu níže.'
          : '$confirmedLabel — potvrzeno. Hodinky se během chvíle připojí '
              'a objeví se v seznamu níže.';
    });
    await _loadDevices();
  }

  // ────────────────────── spárovaná zařízení ──────────────────────

  Future<void> _loadDevices() async {
    setState(() {
      _devicesLoading = true;
      _devicesError = null;
    });
    try {
      final devices = await _api.listDevices();
      if (!mounted) return;
      setState(() {
        _devices = devices;
        _devicesLoading = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _devicesLoading = false;
        _devicesError = describeApiError(
          e,
          fallback: 'Seznam zařízení se nepodařilo načíst.',
        );
      });
    }
  }

  Future<void> _confirmDisconnect(GarminDevice device) async {
    final ok = await showDialog<bool>(
      context: context,
      builder: (ctx) => AlertDialog(
        backgroundColor: context.gb.surface,
        title: Text('Odpojit ${device.title}?', style: DT.title(color: context.gb.text, fontSize: 17)),
        content: Text(
          // ⚠️ Následek se říká PŘEDEM, ne až po kliknutí.
          'Hodinky po odpojení přestanou posílat data (tep, stres, kroky…) '
          'a přestanou zobrazovat glykémii.\n\n'
          'Data, která už poslaly, zůstanou uložená. Připojit je můžete '
          'kdykoli znovu novým kódem z jejich displeje.',
          style: DT.font(fontSize: 13.5, color: context.gb.text2, height: 1.4),
        ),
        actions: [
          TextButton(
            onPressed: () => Navigator.pop(ctx, false),
            child: Text('Zrušit', style: DT.font(color: context.gb.text2)),
          ),
          TextButton(
            onPressed: () => Navigator.pop(ctx, true),
            child: Text('Odpojit', style: DT.font(color: context.gb.bad)),
          ),
        ],
      ),
    );
    if (ok != true || !mounted) return;

    try {
      await _api.revokeDevice(device.id);
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text('${device.title} odpojeny.')),
      );
      await _loadDevices();
    } catch (e) {
      if (!mounted) return;
      // Fail-safe: neúspěšné odpojení se NESMÍ tvářit jako úspěch.
      final message = describeApiError(
        e,
        fallback: 'Zařízení se nepodařilo odpojit. Zkuste to prosím znovu.',
      );
      setState(() => _devicesError = message);
      ScaffoldMessenger.of(context)
          .showSnackBar(SnackBar(content: Text(message)));
    }
  }

  // ───────────────────────────── build ─────────────────────────────

  @override
  Widget build(BuildContext context) {
    final bottomInset = MediaQuery.of(context).padding.bottom;

    return Scaffold(
      backgroundColor: context.gb.bg,
      appBar: AppBar(
        backgroundColor: context.gb.bg,
        elevation: 0,
        title: Text('Připojit hodinky', style: DT.title(color: context.gb.text, fontSize: 20)),
      ),
      body: ListView(
        padding: EdgeInsets.fromLTRB(18, 4, 18, 24 + bottomInset),
        children: [
          const SectionLabel('Jak hodinky připojit'),
          _howToCard(),
          const SectionLabel('Kód z hodinek'),
          _codeCard(),
          const SectionLabel('Spárovaná zařízení'),
          _devicesCard(),
        ],
      ),
    );
  }

  /// Postup pro laika. Musí být krátký a v pořadí, ve kterém se to dělá.
  ///
  /// ⭐ POCTIVOST K TESTEROVI (2026-09-04)
  /// Krok 1 dřív rovnou říkal „na hodinkách otevřete aplikaci GlucoBite" —
  /// jenže tu aplikaci si dnes nikdo cizí nemá odkud vzít: v obchodě
  /// Connect IQ NENÍ a beta odkazy tam Garmin ukazuje jen účtu vývojáře
  /// („URLs to the beta will not be visible outside of your account").
  /// Sideload znamená kabel, konkrétní model v `manifest.xml` a podpis
  /// vývojářským klíčem. Bez téhle věty vypadá párování jako funkce, kterou
  /// uživatel má — a mlčky mu nefunguje. ⛔ Neodstraňovat, dokud widget
  /// nebude v obchodě.
  ///
  /// 🌐 R2 (APK 1.48.0, 19. 11. 2026): „widget GlucoBite" (jako web a
  /// `dataSourceHintGarminCheckWidget`), texty karty v `.arb` (cs / sk / en).
  Widget _howToCard() {
    final l10n = AppLocalizations.of(context)!;
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          _noteRow(
            Icons.info_outline,
            l10n.garminPairNeedWidget,
            context.gb.warn,
          ),
          const SizedBox(height: DT.s3),
          Text(
            l10n.garminPairRestWorks,
            style: DT.font(fontSize: 12.5, color: context.gb.text3, height: 1.4),
          ),
          const SizedBox(height: DT.s4),
          _step(1, l10n.garminPairStep1),
          _step(2, l10n.garminPairStep2),
          _step(3, l10n.garminPairStep3),
          const SizedBox(height: DT.s2),
          // ⚠️ Platnost MUSÍ být napsaná — je to nejčastější důvod, proč se
          //    párování nepovede, a bez ní si to uživatel vyloží jako závadu.
          _noteRow(
            Icons.timer_outlined,
            l10n.garminPairCodeValidity,
            context.gb.text2,
          ),
          const SizedBox(height: DT.s3),
          Text(
            'Kód nikomu nepřeposílejte a nezadávejte kód, který jste dostali '
            'od někoho jiného — připojil by k vašemu účtu jeho zařízení.',
            style: DT.font(fontSize: 12, color: context.gb.text3, height: 1.4),
          ),
        ],
      ),
    );
  }

  Widget _codeCard() {
    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          TextField(
            controller: _codeCtrl,
            enabled: !_claiming,
            autocorrect: false,
            enableSuggestions: false,
            textCapitalization: TextCapitalization.characters,
            textAlign: TextAlign.center,
            textInputAction: TextInputAction.done,
            onSubmitted: (_) => _submit(),
            inputFormatters: const [GarminPairCodeInputFormatter()],
            // tnum = pevná šířka číslic, ať kód při psaní „neskáče".
            style: DT.font(
              color: context.gb.text, fontSize: 28,
              fontWeight: FontWeight.w800,
              letterSpacing: 4,
              tnum: true,
            ),
            decoration: InputDecoration(
              hintText: 'XXXX-XXXX',
              hintStyle: DT.font(
                fontSize: 28,
                fontWeight: FontWeight.w800,
                color: context.gb.text3,
                letterSpacing: 4,
              ),
              filled: true,
              fillColor: context.gb.surface2,
              contentPadding: const EdgeInsets.symmetric(vertical: DT.s4),
              enabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(DT.rCard),
                borderSide: BorderSide(color: context.gb.border),
              ),
              focusedBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(DT.rCard),
                borderSide: BorderSide(color: context.gb.copper.accent),
              ),
              disabledBorder: OutlineInputBorder(
                borderRadius: BorderRadius.circular(DT.rCard),
                borderSide: BorderSide(color: context.gb.border),
              ),
            ),
          ),
          const SizedBox(height: DT.s3),
          Text(
            // Vysvětlení, proč se některé znaky do pole „nechytnou".
            'Kód obsahuje jen velká písmena a číslice. Znaky 0, O, 1, I a L '
            'v něm nikdy nejsou, proto je pole nepřijme.',
            style: DT.font(fontSize: 12, color: context.gb.text3, height: 1.4),
          ),
          const SizedBox(height: DT.s4),
          AppButton(
            label: _claiming ? 'Páruji…' : 'Spárovat',
            icon: Icons.watch_outlined,
            variant: AppButtonVariant.primary,
            // Neúplný kód se na server ZÁMĚRNĚ neposílá: rozpočet je 5 pokusů
            // za 15 minut a je škoda ho utratit za zjevný překlep.
            onPressed: (_claiming || !_codeComplete) ? null : _submit,
          ),
          if (_claimError != null) ...[
            const SizedBox(height: DT.s3),
            _noteRow(Icons.error_outline, _claimError!, context.gb.bad),
          ],
          if (_claimWarning != null) ...[
            const SizedBox(height: DT.s3),
            _noteRow(Icons.warning_amber_rounded, _claimWarning!, context.gb.warn),
          ],
          if (_claimSuccess != null) ...[
            const SizedBox(height: DT.s3),
            _noteRow(Icons.check_circle_outline, _claimSuccess!, context.gb.good),
          ],
        ],
      ),
    );
  }

  Widget _step(int number, String text) => Padding(
        padding: const EdgeInsets.only(bottom: DT.s3),
        child: Row(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Container(
              width: 22,
              height: 22,
              alignment: Alignment.center,
              decoration: BoxDecoration(
                color: context.gb.copper.accentTint2,
                shape: BoxShape.circle,
              ),
              child: Text(
                '$number',
                style: DT.font(
                  fontSize: 12,
                  fontWeight: FontWeight.w700,
                  color: context.gb.copper.accent,
                ),
              ),
            ),
            const SizedBox(width: DT.s3),
            Expanded(
              child: Text(
                text,
                style: DT.font(fontSize: 13.5, color: context.gb.text2, height: 1.4),
              ),
            ),
          ],
        ),
      );

  Widget _devicesCard() {
    if (_devicesLoading) {
      return AppCard(
        child: Row(
          children: [
            const SizedBox(
              width: 16,
              height: 16,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: DT.s3),
            Text(
              'Načítám zařízení…',
              style: DT.font(fontSize: 13.5, color: context.gb.text2),
            ),
          ],
        ),
      );
    }

    // Odvolaná zařízení do seznamu nepatří — jsou to mrtvé řádky historie.
    final active = _devices.where((d) => d.isActive(_now())).toList();

    return AppCard(
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          if (_devicesError != null) ...[
            _noteRow(Icons.error_outline, _devicesError!, context.gb.warn),
            const SizedBox(height: DT.s3),
          ] else if (active.isEmpty)
            Text(
              'Zatím nejsou spárované žádné hodinky.',
              style: DT.font(fontSize: 13.5, color: context.gb.text2),
            ),
          for (var i = 0; i < active.length; i++) ...[
            if (i > 0) Divider(height: 1, color: context.gb.border),
            _deviceRow(active[i]),
          ],
          const SizedBox(height: DT.s2),
          Align(
            alignment: Alignment.centerLeft,
            child: TextButton.icon(
              onPressed: _loadDevices,
              icon: Icon(Icons.refresh, size: 16, color: context.gb.copper.accent),
              label: Text(
                'Obnovit',
                style: DT.font(fontSize: 13, color: context.gb.copper.accent),
              ),
            ),
          ),
        ],
      ),
    );
  }

  Widget _deviceRow(GarminDevice device) => Padding(
        padding: const EdgeInsets.symmetric(vertical: DT.s3),
        child: Row(
          children: [
            Icon(Icons.watch, size: 23, color: context.gb.copper.accent),
            const SizedBox(width: DT.s3),
            Expanded(
              child: Column(
                crossAxisAlignment: CrossAxisAlignment.start,
                children: [
                  Text(
                    device.title,
                    overflow: TextOverflow.ellipsis,
                    style: DT.font(
                      color: context.gb.text, fontSize: 15,
                      fontWeight: FontWeight.w600,
                    ),
                  ),
                  const SizedBox(height: 2),
                  Text(
                    _lastSeenLabel(device, _now()),
                    style: DT.font(fontSize: 12.5, color: context.gb.text2),
                  ),
                ],
              ),
            ),
            TextButton(
              onPressed: () => _confirmDisconnect(device),
              child:
                  Text('Odpojit', style: DT.font(fontSize: 13, color: context.gb.bad)),
            ),
          ],
        ),
      );

  /// „Naposledy se ozvalo před 4 min" — viz [garminPosledniKontaktText].
  static String _lastSeenLabel(GarminDevice device, DateTime now) =>
      garminPosledniKontaktText(device.lastSeenAt, now);

  static Widget _noteRow(IconData icon, String message, Color color) => Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 16, color: color),
          const SizedBox(width: DT.s2),
          Expanded(
            child: Text(
              message,
              style: DT.font(fontSize: 13, color: color, height: 1.4),
            ),
          ),
        ],
      );
}
