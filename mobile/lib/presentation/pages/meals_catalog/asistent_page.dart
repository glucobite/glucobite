import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:image_picker/image_picker.dart';

import 'package:mobile/core/ai/asistent/asistent_chyba.dart';
import 'package:mobile/core/ai/asistent/asistent_fotka.dart';
import 'package:mobile/core/ai/asistent/asistent_katalogu.dart';
import 'package:mobile/core/ai/asistent/asistent_konstanty.dart';
import 'package:mobile/core/ai/asistent/asistent_pozadavek.dart';
import 'package:mobile/core/ai/asistent/asistent_vystup.dart';
import 'package:mobile/core/ai/siwc/siwc_chyba.dart';
import 'package:mobile/core/ai/siwc/siwc_prihlaseni.dart';
import 'package:mobile/core/ai/siwc/siwc_stav.dart';
import 'package:mobile/core/theme/design_tokens.dart';
import 'package:mobile/core/theme/gb_colors.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/meals_catalog/meal_catalog_import_page.dart';
import 'package:mobile/presentation/pages/settings/chatgpt_sekce.dart';
import 'package:mobile/presentation/widgets/nad_spodni_listou.dart'; // U6-1

// ════════════════════════════════════════════════════════════════════════
// 🤖 U5-7 (12. 10. 2026): obrazovka „🤖 Asistent" (návrh U5 §3.2).
//
// Katalog jídel → „🤖 Zeptat se ChatGPT" → sem. Uživatel napíše, co chce
// přidat; asistent (U5-6) odpoví textem nebo návrhem položek ⇒ návrh se
// otevře v NÁHLEDU IMPORTU (`MealCatalogImportPage`, zdroj AI) — stejná
// přísná kontrola, ✅ až potvrzení uloží. Zpět z náhledu = zpět sem.
//
// 🔒 ⛔ Nic se tu neukládá. Model dostane jen text uživatele (+ předchozí
//    tahy této obrazovky, jen v paměti) a 📸 fotku, kterou uživatel sám
//    přiložil (U6-5; jen v paměti, jen v jednom tahu — do historie jde
//    místo ní text „(fotka obalu)"). ⛔ Žádné glykémie / dávky.
// ⛔ Alarmů ani výpočtu dávky se netýká; běží jen v popředí.
// ════════════════════════════════════════════════════════════════════════

/// Otevře návrh AI v náhledu importu (testy podvrhnou).
typedef OtevritNahledAi = Future<void> Function(
  BuildContext context,
  AsistentNavrh navrh,
);

/// Otevře přihlášení k ChatGPT (sekce Nastavení → ChatGPT).
typedef OtevritPrihlaseni = Future<void> Function(BuildContext context);

/// 🍽️ U8-1 / U8-3: režim „+ → Jídlo s AI" — odpověď (návrh položek a / nebo
/// shoda s katalogem) jde na obrazovku kontroly sacharidů místo náhledu
/// importu. [zamer] = záměr fotky, když ji uživatel k dotazu přiložil.
typedef PoOdpovediAi = Future<void> Function(
  BuildContext context,
  AsistentOdpoved odpoved,
  ZamerFotky? zamer,
);

/// 🔎 U8-2: před odesláním textu AI (`false` = neposílat — uživatel si
/// vybral jídlo z katalogu).
typedef PredDotazemAi = Future<bool> Function(
  BuildContext context,
  String text,
);

// 🔴 U6-1 (13. 10. 2026): náhled i přihlášení přes celou obrazovku (nad
// spodní lištou a FABem shellu), i kdyby se asistent otevřel z větve.
Future<void> _otevritNahledVychozi(BuildContext context, AsistentNavrh n) =>
    otevritPresCelouObrazovku<void>(
      context,
      (_) => MealCatalogImportPage(
        zdroj: ZdrojImportu.ai,
        pocatecniDokument: n.dokument,
      ),
    );

Future<void> _otevritPrihlaseniVychozi(BuildContext context) =>
    otevritPresCelouObrazovku<void>(
      context,
      (_) => const ChatGptNastaveniPage(),
    );

/// DK11: věta „proč" pro každý [AsistentDuvod] (switch je úplný ⇒ nová
/// hodnota výčtu bez textu se nezkompiluje).
String textAsistentDuvodu(AppLocalizations l10n, AsistentDuvod d) =>
    switch (d) {
      AsistentDuvod.limitPlanu => l10n.u5ErrLimitPlanu,
      AsistentDuvod.nemaNarok => l10n.u5ErrNemaNarok,
      AsistentDuvod.nedostupne => l10n.u5ErrNedostupne,
      AsistentDuvod.modelNedostupny => l10n.u5ErrModelNedostupny,
      AsistentDuvod.nepodporovanaFunkce => l10n.u5ErrNepodporovanaFunkce,
      AsistentDuvod.prihlaseniNeplati => l10n.u5ErrPrihlaseniNeplati,
      AsistentDuvod.neprihlaseno => l10n.u5ErrNeprihlaseno,
      AsistentDuvod.chybiOpravneni => l10n.u5ErrChybiOpravneni,
      AsistentDuvod.chybaNastaveni => l10n.u5ErrChybaNastaveni,
      AsistentDuvod.odmitnuto => l10n.u5ErrOdmitnuto,
      AsistentDuvod.sit => l10n.u5ErrSit,
      AsistentDuvod.casovyLimit => l10n.u5ErrCasovyLimit,
      AsistentDuvod.nedokonceno => l10n.u5ErrNedokonceno,
      AsistentDuvod.preruseno => l10n.u5ErrPreruseno,
      AsistentDuvod.chybaOpenAi => l10n.u5ErrChybaOpenAi,
      AsistentDuvod.prazdnyVysledek => l10n.u5ErrPrazdnyVysledek,
      AsistentDuvod.neplatnyVystup => l10n.u5ErrNeplatnyVystup,
      AsistentDuvod.mistniLimit =>
        l10n.u5ErrMistniLimit(AsistentKonstanty.maxDotazu), // U6-3
      AsistentDuvod.zruseno => l10n.u5ErrZruseno,
      AsistentDuvod.bezModelu => l10n.u5ErrBezModelu,
      AsistentDuvod.jinyDotazBezi => l10n.u5ErrJinyDotazBezi,
      AsistentDuvod.prazdnyDotaz => l10n.u5ErrPrazdnyDotaz,
      AsistentDuvod.dlouhyDotaz => l10n.u5ErrDlouhyDotaz,
      // 📸 U6-5
      AsistentDuvod.fotkaFormat => l10n.u6ErrFotkaFormat,
      AsistentDuvod.fotkaVelka => l10n.u6ErrFotkaVelka,
      AsistentDuvod.fotkaNenactena => l10n.u6ErrFotkaNenactena,
      AsistentDuvod.fotkaNepodporovana => l10n.u6ErrFotkaNepodporovana,
    };

/// „2 h 5 min" / „12 min" (zaokrouhleno nahoru, min. 1 min).
String textDoby(AppLocalizations l10n, Duration d) {
  var minuty = (d.inSeconds / 60).ceil();
  if (minuty < 1) minuty = 1;
  final hodiny = minuty ~/ 60;
  if (hodiny == 0) return l10n.u5DurationMinutes(minuty);
  return l10n.u5DurationHoursMinutes(hodiny, minuty % 60);
}

/// Jedna zpráva konverzace (jen v paměti obrazovky).
class _Zprava {
  // 📸 U6-5: [zamerFotky] = uživatel přiložil fotku (v bublině jen štítek,
  // ⛔ bajty fotky se v konverzaci nedrží).
  _Zprava.uzivatel(this.text, {this.zamerFotky})
      : jeUzivatel = true,
        navrh = null,
        chyba = null,
        webNedostupny = false,
        odpoved = null,
        zamerOdpovedi = null;

  _Zprava.asistent(
    this.text, {
    this.navrh,
    this.webNedostupny = false,
    this.odpoved,
    this.zamerOdpovedi,
  })  : jeUzivatel = false,
        chyba = null,
        zamerFotky = null;

  _Zprava.chyba(AsistentChyba this.chyba)
      : jeUzivatel = false,
        text = '',
        navrh = null,
        webNedostupny = false,
        zamerFotky = null,
        odpoved = null,
        zamerOdpovedi = null;

  final bool jeUzivatel;
  final String text;
  final AsistentNavrh? navrh;
  final AsistentChyba? chyba;
  final bool webNedostupny;
  final ZamerFotky? zamerFotky;

  /// 🍽️ U8: celá odpověď (pro obrazovku kontroly) + záměr fotky dotazu.
  final AsistentOdpoved? odpoved;
  final ZamerFotky? zamerOdpovedi;
}

class AsistentPage extends StatefulWidget {
  const AsistentPage({
    super.key,
    this.asistent,
    this.siwc,
    this.otevritNahled,
    this.otevritPrihlaseni,
    this.otevritOdkaz,
    this.vybratFotku,
    this.prevestFotku,
    this.titulek,
    this.uvod,
    this.nazvyKatalogu,
    this.predDotazem,
    this.poOdpovedi,
    this.zadatRucne,
  });

  /// Testy: náhrady závislostí (výchozí GetIt / navigace / prohlížeč).
  final AsistentKatalogu? asistent;
  final SiwcSluzba? siwc;
  final OtevritNahledAi? otevritNahled;
  final OtevritPrihlaseni? otevritPrihlaseni;
  final OtevritOdkaz? otevritOdkaz;

  /// 📸 U6-5: výběr fotky (výchozí `image_picker`, testy podvrhnou).
  final VybratFotku? vybratFotku;

  /// 📸 U6-8: převod jiného formátu / velké fotky na PNG (výchozí
  /// `dart:ui`, testy podvrhnou).
  final PrevestFotku? prevestFotku;

  // ─── 🍽️ U8 „+ → Jídlo s AI" (vše `null` = katalogový asistent jako dřív) ──

  /// Nadpis a úvodní věta místo katalogových.
  final String? titulek;
  final String? uvod;

  /// 🔎 U8-3 (R5): JEN názvy jídel z katalogu pro AI (načtou se před
  /// každým dotazem). Chyba / `null` ⇒ dotaz bez seznamu.
  final Future<List<String>> Function()? nazvyKatalogu;

  /// 🔎 U8-2: hledání v katalogu před dotazem.
  final PredDotazemAi? predDotazem;

  /// 🍽️ U8-1: odpověď → kontrola sacharidů (místo náhledu importu).
  final PoOdpovediAi? poOdpovedi;

  /// DK11: „Zadat sacharidy ručně" (U8-0) — nahoře vždy a u každé chyby.
  final VoidCallback? zadatRucne;

  @override
  State<AsistentPage> createState() => _AsistentPageState();
}

class _AsistentPageState extends State<AsistentPage> {
  late final AsistentKatalogu _asistent =
      widget.asistent ?? getIt<AsistentKatalogu>();
  late final SiwcSluzba _siwc = widget.siwc ?? getIt<SiwcSluzba>();

  final _pole = TextEditingController();
  final _posun = ScrollController();
  final List<_Zprava> _zpravy = <_Zprava>[];
  final List<AsistentTah> _historie = <AsistentTah>[];

  SiwcStav? _stav;
  bool _bezi = false;
  String _zivyText = '';
  ZruseniDotazu? _zruseni;
  String? _posledniDotaz;
  bool _webOznameno = false;
  int? _zbyva;
  Duration? _casDoDalsiho;

  // 📸 U6-5: přiložená fotka (jen v paměti) + záměr + důvod, proč ji
  // nešlo přiložit (DK11).
  Uint8List? _fotka;
  ZamerFotky _zamer = ZamerFotky.etiketa;
  AsistentDuvod? _vadaFotky;
  AsistentFotka? _posledniFotka;
  // 📸 U6-8: běží převod obrázku (HEIC → PNG …) ⇒ přiložit / odeslat čeká.
  bool _pripravujeFotku = false;

  @override
  void initState() {
    super.initState();
    unawaited(_nacistStav());
  }

  @override
  void dispose() {
    // Odchod z obrazovky = zastavit běžící dotaz (nic se neuloží).
    _zruseni?.zrusit();
    _pole.dispose();
    _posun.dispose();
    super.dispose();
  }

  Future<void> _nacistStav() async {
    SiwcStav s;
    try {
      s = await _siwc.stav();
    } catch (_) {
      s = const SiwcNeprihlaseno(duvod: SiwcDuvod.ulozisteNecitelne);
    }
    if (!mounted) return;
    setState(() => _stav = s);
    if (s is SiwcPrihlaseno && s.asistentPovolen) {
      await _nacistLimit();
      if (mounted) {
        await ukazatUvitaniJednou(
          context,
          _siwc,
          otevrit: widget.otevritOdkaz,
        );
      }
    }
  }

  Future<void> _nacistLimit() async {
    try {
      final zbyva = await _asistent.zbyvaDotazu();
      final cas = await _asistent.casDoDalsihoDotazu();
      if (!mounted) return;
      setState(() {
        _zbyva = zbyva;
        _casDoDalsiho = cas;
      });
    } catch (_) {
      // Limit nejde přečíst ⇒ odeslání ho stejně zkontroluje (DK11 tam).
    }
  }

  Future<void> _prihlasit() async {
    await (widget.otevritPrihlaseni ?? _otevritPrihlaseniVychozi)(context);
    if (mounted) await _nacistStav();
  }

  Future<void> _odeslatZPole() async {
    final text = _pole.text.trim();
    final bajty = _fotka;
    // 📸 U6-5: s fotkou smí být text prázdný (výchozí dotaz podle záměru).
    if ((text.isEmpty && bajty == null) || _bezi || _pripravujeFotku) return;
    // 🔎 U8-2: nejdřív katalog — shoda a „Použít" ⇒ AI se neptáme.
    final pred = widget.predDotazem;
    if (pred != null && text.isNotEmpty && bajty == null) {
      final pokracovat = await pred(context, text);
      if (!pokracovat || !mounted) return;
    }
    final fotka = bajty == null ? null : AsistentFotka(bajty, zamer: _zamer);
    _pole.clear();
    setState(() {
      _zpravy.add(_Zprava.uzivatel(text, zamerFotky: fotka?.zamer));
      _fotka = null;
      _vadaFotky = null;
    });
    unawaited(_odeslat(text, fotka: fotka));
  }

  Future<void> _zkusitZnovu(AsistentChyba e) async {
    final text = _posledniDotaz;
    if (text == null || _bezi) return;
    if (e.duvod == AsistentDuvod.limitPlanu) _asistent.obnovitPoLimitu();
    await _odeslat(text, fotka: _posledniFotka);
  }

  // ─────────────────────────────────────────────────────── 📸 fotka ──

  /// Přiložit fotku: volba Fotoaparát / Galerie → bajty v paměti.
  /// Zrušení výběru = nic; chyba / špatná fotka ⇒ věta proč (DK11).
  Future<void> _prilozitFotku() async {
    if (_bezi || _pripravujeFotku) return;
    final l10n = AppLocalizations.of(context)!;
    final zdroj = await showModalBottomSheet<ImageSource>(
      context: context,
      showDragHandle: true,
      builder: (ctx) => SafeArea(
        child: Column(
          key: const Key('u6_foto_volba'),
          mainAxisSize: MainAxisSize.min,
          crossAxisAlignment: CrossAxisAlignment.start,
          children: [
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 4),
              child: Text(
                l10n.u6PhotoSheetTitle,
                style: DT.font(color: context.gb.text, fontSize: 16, fontWeight: FontWeight.w600),
              ),
            ),
            Padding(
              padding: const EdgeInsets.fromLTRB(16, 0, 16, 8),
              child: Text(
                l10n.u6PhotoSheetNote,
                style: DT.font(fontSize: 12.5, color: context.gb.text2),
              ),
            ),
            ListTile(
              key: const Key('u6_foto_fotoaparat'),
              leading: const Icon(Icons.photo_camera_outlined),
              title: Text(l10n.u6PhotoCamera),
              onTap: () => Navigator.of(ctx).pop(ImageSource.camera),
            ),
            ListTile(
              key: const Key('u6_foto_galerie'),
              leading: const Icon(Icons.photo_library_outlined),
              title: Text(l10n.u6PhotoGallery),
              onTap: () => Navigator.of(ctx).pop(ImageSource.gallery),
            ),
          ],
        ),
      ),
    );
    if (zdroj == null || !mounted) return;
    Uint8List? bajty;
    try {
      bajty = await (widget.vybratFotku ?? vybratFotkuImagePicker)(zdroj);
    } catch (_) {
      // PlatformException (povolení), chyba čtení … ⛔ obsah se neloguje.
      AsistentLog.udalost('fotka_nenactena');
      if (mounted) {
        setState(() => _vadaFotky = AsistentDuvod.fotkaNenactena);
      }
      return;
    }
    if (bajty == null || !mounted) return; // uživatel výběr zrušil
    // 📸 U6-8: jakýkoli obrázek — JPEG / PNG / WEBP / GIF beze změny,
    // jiný (HEIC ze Samsungu, BMP …) nebo velký ⇒ převod na PNG; nejde
    // přečíst ⇒ věta proč (DK11), ⛔ nic se nepřiloží.
    setState(() => _pripravujeFotku = true);
    PripravenaFotka hotovo;
    try {
      hotovo = await pripravitFotku(bajty, prevest: widget.prevestFotku);
    } catch (_) {
      hotovo = (bajty: null, vada: AsistentDuvod.fotkaFormat);
    }
    if (hotovo.vada != null) {
      AsistentLog.udalost('fotka_vada', kod: hotovo.vada!.name);
    }
    if (!mounted) return;
    setState(() {
      _pripravujeFotku = false;
      _vadaFotky = hotovo.vada;
      _fotka = hotovo.vada == null ? hotovo.bajty : null;
    });
  }

  void _odebratFotku() => setState(() {
        _fotka = null;
        _vadaFotky = null;
      });

  Future<void> _odeslat(String text, {AsistentFotka? fotka}) async {
    final zruseni = ZruseniDotazu();
    setState(() {
      _bezi = true;
      _zivyText = '';
      _zruseni = zruseni;
      _posledniDotaz = text;
      _posledniFotka = fotka;
    });
    _dolu();
    AsistentNavrh? kOtevreni;
    void priTextu(String t) {
      if (!mounted) return;
      setState(() => _zivyText = t);
      _dolu();
    }

    AsistentOdpoved? kKontrole; // 🍽️ U8
    try {
      final historie = List<AsistentTah>.of(_historie);
      // 🔎 U8-3: režim „Jídlo s AI" ⇒ dotaz se seznamem názvů z katalogu;
      // katalogový asistent ⇒ přesně jako dřív.
      final odp = widget.nazvyKatalogu != null
          ? await _asistent.zeptatSeSNazvyKatalogu(
              text,
              nazvyKatalogu: await _nacistNazvyKatalogu(),
              fotka: fotka,
              historie: historie,
              zruseni: zruseni,
              priTextu: priTextu,
            )
          : fotka == null
              ? await _asistent.zeptatSe(
                  text,
                  historie: historie,
                  zruseni: zruseni,
                  priTextu: priTextu,
                )
              : await _asistent.zeptatSeSFotkou(
                  text,
                  fotka: fotka,
                  historie: historie,
                  zruseni: zruseni,
                  priTextu: priTextu,
                );
      if (!mounted) return;
      final navrh = odp.navrh;
      final ukazatWeb = odp.webSearchNedostupny && !_webOznameno;
      setState(() {
        // 📸 U6-5: ⛔ fotka do historie ne — jen zástupný text, aby se
        // s dalším dotazem neposílala znovu.
        _historie.add(
          AsistentTah.uzivatel(
            fotka == null ? text : textTahuSFotkou(text, fotka.zamer),
          ),
        );
        _posledniFotka = null;
        final odpovedProHistorii = odp.text.trim().isNotEmpty
            ? odp.text.trim()
            : navrh == null
                ? ''
                // ⛔ Jen pro kontext modelu (ne UI): co navrhl.
                : '(navrženo ${navrh.pocetCelkem} položek k náhledu)';
        if (odpovedProHistorii.isNotEmpty) {
          _historie.add(AsistentTah.asistent(odpovedProHistorii));
        }
        _zpravy.add(
          _Zprava.asistent(
            odp.text.trim(),
            navrh: navrh,
            webNedostupny: ukazatWeb,
            odpoved: odp,
            zamerOdpovedi: fotka?.zamer,
          ),
        );
        if (ukazatWeb) _webOznameno = true;
      });
      _dolu();
      kOtevreni = navrh;
      if (widget.poOdpovedi != null &&
          (navrh != null || odp.shodaKatalogu != null)) {
        kKontrole = odp;
      }
    } on AsistentChyba catch (e) {
      if (mounted) setState(() => _zpravy.add(_Zprava.chyba(e)));
    } catch (_) {
      if (mounted) {
        setState(
          () => _zpravy.add(
            _Zprava.chyba(const AsistentChyba(AsistentDuvod.chybaOpenAi)),
          ),
        );
      }
    } finally {
      if (mounted) {
        setState(() {
          _bezi = false;
          _zivyText = '';
          _zruseni = null;
        });
        _dolu();
      }
    }
    await _nacistLimit();
    // 🍽️ U8: odpověď ⇒ kontrola sacharidů (zpět = sem).
    final poOdpovedi = widget.poOdpovedi;
    if (poOdpovedi != null) {
      if (kKontrole != null && mounted) {
        await poOdpovedi(context, kKontrole, fotka?.zamer);
      }
      return;
    }
    // Návrh ⇒ rovnou náhled importu (až po doběhnutí dotazu; zpět = sem).
    if (kOtevreni != null) await _otevritNavrh(kOtevreni);
  }

  /// 🔎 U8-3: názvy z katalogu pro AI; chyba ⇒ bez seznamu (dotaz jde dál).
  Future<List<String>> _nacistNazvyKatalogu() async {
    final f = widget.nazvyKatalogu;
    if (f == null) return const <String>[];
    try {
      return await f();
    } catch (_) {
      AsistentLog.udalost('u8_nazvy_katalogu_chyba');
      return const <String>[];
    }
  }

  Future<void> _otevritNavrh(AsistentNavrh navrh) async {
    if (!mounted) return;
    await (widget.otevritNahled ?? _otevritNahledVychozi)(context, navrh);
  }

  /// Tlačítko „Zkontrolovat" v bublině: U8 ⇒ kontrola sacharidů, jinak
  /// náhled importu.
  Future<void> _otevritZBubliny(_Zprava z) async {
    final poOdpovedi = widget.poOdpovedi;
    final odpoved = z.odpoved;
    if (poOdpovedi != null && odpoved != null) {
      if (mounted) await poOdpovedi(context, odpoved, z.zamerOdpovedi);
      return;
    }
    final navrh = z.navrh;
    if (navrh != null) await _otevritNavrh(navrh);
  }

  void _zastavit() => _zruseni?.zrusit();

  void _dolu() {
    WidgetsBinding.instance.addPostFrameCallback((_) {
      if (!_posun.hasClients) return;
      _posun.jumpTo(_posun.position.maxScrollExtent);
    });
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final stav = _stav;
    return Scaffold(
      appBar: AppBar(title: Text(widget.titulek ?? l10n.u5AssistantTitle)),
      body: SafeArea(
        child: switch (stav) {
          null => const Center(child: CircularProgressIndicator()),
          SiwcPrihlaseno(asistentPovolen: true) => _konverzace(l10n),
          SiwcPrihlaseno() => _bezPrihlaseni(l10n, SiwcDuvod.chybiOpravneni),
          SiwcNeprihlaseno(:final duvod) => _bezPrihlaseni(l10n, duvod),
          SiwcChybaStav(:final duvod) => _bezPrihlaseni(l10n, duvod),
          // Přihlašování běží v Nastavení — tady jen vysvětlit.
          SiwcPrihlasuje() => _bezPrihlaseni(l10n, null),
        },
      ),
    );
  }

  /// DK11: proč asistent nejde + cesta k přihlášení v Nastavení.
  Widget _bezPrihlaseni(AppLocalizations l10n, SiwcDuvod? duvod) {
    return ListView(
      key: const Key('u5_asistent_neprihlasen'),
      padding: const EdgeInsets.all(16),
      children: [
        Text(l10n.u5AssistantNeedsSignIn, style: DT.font(color: context.gb.text, fontSize: 14.5)),
        if (duvod != null) ...[
          const SizedBox(height: 8),
          Text(
            textSiwcDuvodu(l10n, duvod),
            key: const Key('u5_asistent_siwc_duvod'),
            style: DT.font(fontSize: 13, color: context.gb.warn),
          ),
        ],
        const SizedBox(height: 12),
        Text(
          l10n.u5SettingsExplain,
          style: DT.font(fontSize: 13, color: context.gb.text2),
        ),
        const SizedBox(height: 16),
        FilledButton.icon(
          key: const Key('u5_asistent_do_nastaveni'),
          onPressed: () => unawaited(_prihlasit()),
          icon: const Icon(Icons.login),
          label: Text(l10n.u5OpenSettingsSignIn),
        ),
        // DK11 (U8): bez ChatGPT jde jídlo zadat ručně.
        if (widget.zadatRucne != null) ...[
          const SizedBox(height: 8),
          OutlinedButton.icon(
            key: const Key('u8_zadat_rucne_bez_prihlaseni'),
            onPressed: widget.zadatRucne,
            icon: const Icon(Icons.edit_outlined),
            label: Text(l10n.u8EnterCarbsManually),
          ),
        ],
      ],
    );
  }

  Widget _konverzace(AppLocalizations l10n) {
    final zbyva = _zbyva;
    final vycerpano = zbyva != null && zbyva <= 0;
    return Column(
      key: const Key('u5_asistent_konverzace'),
      children: [
        // ✅ pravidla SIWC: při čerpání plánu vždy vidět „Používá se plán
        // ChatGPT" + „Spravovat využití".
        Material(
          color: context.gb.surface2,
          child: Padding(
            padding: const EdgeInsets.fromLTRB(16, 4, 8, 4),
            child: Row(
              children: [
                Expanded(
                  child: Text(
                    l10n.u5UsingChatgptPlan,
                    style: DT.font(fontSize: 12.5, color: context.gb.text2),
                  ),
                ),
                TextButton(
                  key: const Key('u5_asistent_vyuziti'),
                  onPressed: () =>
                      unawaited(otevritSpravovatVyuziti(widget.otevritOdkaz)),
                  child: Text(l10n.u5ManageUsage),
                ),
              ],
            ),
          ),
        ),
        // DK11 (U8): ruční zadání sacharidů je vidět vždy.
        if (widget.zadatRucne != null)
          Align(
            alignment: Alignment.centerRight,
            child: TextButton.icon(
              key: const Key('u8_zadat_rucne'),
              onPressed: _bezi ? null : widget.zadatRucne,
              icon: const Icon(Icons.edit_outlined, size: 18),
              label: Text(l10n.u8EnterCarbsManually),
            ),
          ),
        Expanded(
          child: ListView(
            controller: _posun,
            padding: const EdgeInsets.all(16),
            children: [
              Text(
                widget.uvod ?? l10n.u5AssistantIntro,
                style: DT.font(color: context.gb.text, fontSize: 13.5),
              ),
              const SizedBox(height: 6),
              Text(
                l10n.u5AssistantNoHealthData,
                style: DT.font(fontSize: 12.5, color: context.gb.warn),
              ),
              const SizedBox(height: 12),
              for (var i = 0; i < _zpravy.length; i++)
                _bublina(l10n, _zpravy[i], i),
              if (_bezi) _zivaBublina(l10n),
            ],
          ),
        ),
        Padding(
          padding: const EdgeInsets.fromLTRB(16, 4, 16, 0),
          child: Align(
            alignment: Alignment.centerLeft,
            child: Text(
              [
                if (zbyva != null)
                  l10n.u5RemainingQueries(zbyva, AsistentKonstanty.maxDotazu),
                if (vycerpano && _casDoDalsiho != null)
                  l10n.u5NextQueryIn(textDoby(l10n, _casDoDalsiho!)),
              ].join(' · '),
              key: const Key('u5_asistent_limit'),
              style: DT.font(
                fontSize: 12,
                color: vycerpano ? context.gb.warn : context.gb.text3,
              ),
            ),
          ),
        ),
        if (_fotka != null || _vadaFotky != null) _nahledFotky(l10n),
        Padding(
          padding: const EdgeInsets.fromLTRB(12, 4, 12, 12),
          child: Row(
            crossAxisAlignment: CrossAxisAlignment.end,
            children: [
              IconButton(
                key: const Key('u6_asistent_foto'),
                tooltip: l10n.u6PhotoAttach,
                onPressed: _bezi || vycerpano || _pripravujeFotku
                    ? null
                    : () => unawaited(_prilozitFotku()),
                icon: const Icon(Icons.photo_camera_outlined),
              ),
              Expanded(
                child: TextField(
                  key: const Key('u5_asistent_pole'),
                  controller: _pole,
                  enabled: !_bezi,
                  minLines: 1,
                  maxLines: 4,
                  maxLength: AsistentKonstanty.maxDelkaDotazu,
                  textInputAction: TextInputAction.send,
                  onSubmitted: (_) => unawaited(_odeslatZPole()),
                  decoration: InputDecoration(
                    labelText: l10n.u5AssistantInputLabel,
                    hintText: _fotka == null
                        ? l10n.u5AssistantInputHint
                        : l10n.u6PhotoInputHint,
                    border: const OutlineInputBorder(),
                    counterText: '',
                    isDense: true,
                  ),
                ),
              ),
              const SizedBox(width: 8),
              if (_bezi)
                OutlinedButton.icon(
                  key: const Key('u5_asistent_zastavit'),
                  onPressed: _zastavit,
                  icon: const Icon(Icons.stop),
                  label: Text(l10n.u5AssistantStop),
                )
              else
                FilledButton.icon(
                  key: const Key('u5_asistent_odeslat'),
                  onPressed: vycerpano || _pripravujeFotku
                      ? null
                      : () => unawaited(_odeslatZPole()),
                  icon: const Icon(Icons.send),
                  label: Text(l10n.u5AssistantSend),
                ),
            ],
          ),
        ),
      ],
    );
  }

  /// 📸 U6-5: náhled přiložené fotky (✕ odebrat) + volba záměru, nebo
  /// věta, proč fotku nešlo přiložit (DK11).
  Widget _nahledFotky(AppLocalizations l10n) {
    final fotka = _fotka;
    final vada = _vadaFotky;
    return Padding(
      key: const Key('u6_foto_nahled'),
      padding: const EdgeInsets.fromLTRB(12, 4, 12, 0),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          if (vada != null)
            Text(
              textAsistentDuvodu(l10n, vada),
              key: const Key('u6_foto_vada'),
              style: DT.font(fontSize: 12.5, color: context.gb.warn),
            ),
          if (fotka != null)
            Row(
              children: [
                ClipRRect(
                  borderRadius: BorderRadius.circular(8),
                  child: Image.memory(
                    fotka,
                    key: const Key('u6_foto_miniatura'),
                    width: 56,
                    height: 56,
                    fit: BoxFit.cover,
                    semanticLabel: l10n.u6PhotoAttach,
                    errorBuilder: (_, __, ___) => const SizedBox.square(
                      dimension: 56,
                      child: Icon(Icons.image_outlined),
                    ),
                  ),
                ),
                IconButton(
                  key: const Key('u6_foto_odebrat'),
                  tooltip: l10n.u6PhotoRemove,
                  onPressed: _bezi ? null : _odebratFotku,
                  icon: const Icon(Icons.close),
                ),
                Expanded(
                  child: Wrap(
                    spacing: 6,
                    runSpacing: 4,
                    children: [
                      ChoiceChip(
                        key: const Key('u6_zamer_etiketa'),
                        label: Text(l10n.u6PhotoIntentLabel),
                        selected: _zamer == ZamerFotky.etiketa,
                        onSelected: _bezi
                            ? null
                            : (_) =>
                                setState(() => _zamer = ZamerFotky.etiketa),
                      ),
                      ChoiceChip(
                        key: const Key('u6_zamer_talir'),
                        label: Text(l10n.u6PhotoIntentDish),
                        selected: _zamer == ZamerFotky.talir,
                        onSelected: _bezi
                            ? null
                            : (_) => setState(() => _zamer = ZamerFotky.talir),
                      ),
                    ],
                  ),
                ),
              ],
            ),
        ],
      ),
    );
  }

  Widget _zivaBublina(AppLocalizations l10n) {
    return _obal(
      key: const Key('u5_asistent_ziva'),
      vpravo: false,
      deti: [
        Row(
          children: [
            const SizedBox.square(
              dimension: 14,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 8),
            Text(
              l10n.u5AssistantThinking,
              style: DT.font(fontSize: 12, color: context.gb.text2),
            ),
          ],
        ),
        if (_zivyText.isNotEmpty) ...[
          const SizedBox(height: 6),
          Text(_zivyText, style: DT.font(color: context.gb.text, fontSize: 14)),
        ],
      ],
    );
  }

  Widget _bublina(AppLocalizations l10n, _Zprava z, int i) {
    final chyba = z.chyba;
    if (chyba != null) return _chybaBublina(l10n, chyba, i);
    if (z.jeUzivatel) {
      return _obal(
        key: Key('u5_zprava_$i'),
        vpravo: true,
        deti: [
          Text(
            l10n.u5AssistantYou,
            style: DT.font(fontSize: 11.5, color: context.gb.text3),
          ),
          if (z.zamerFotky != null)
            Text(
              z.zamerFotky == ZamerFotky.talir
                  ? l10n.u6PhotoBubbleDish
                  : l10n.u6PhotoBubbleLabel,
              key: Key('u6_zprava_fotka_$i'),
              style: DT.font(fontSize: 13, color: context.gb.text2),
            ),
          if (z.text.isNotEmpty) Text(z.text, style: DT.font(color: context.gb.text, fontSize: 14)),
        ],
      );
    }
    final navrh = z.navrh;
    final poznamka = navrh?.poznamka;
    return _obal(
      key: Key('u5_zprava_$i'),
      vpravo: false,
      deti: [
        Text('ChatGPT', style: DT.font(fontSize: 11.5, color: context.gb.text3)),
        // ⛔ Odpověď modelu VÝHRADNĚ jako prostý text (Text), nikdy HTML.
        if (z.text.isNotEmpty) Text(z.text, style: DT.font(color: context.gb.text, fontSize: 14)),
        if (poznamka != null && poznamka.isNotEmpty) ...[
          const SizedBox(height: 4),
          Text(poznamka, style: DT.font(fontSize: 12.5, color: context.gb.text2)),
        ],
        if (z.webNedostupny) ...[
          const SizedBox(height: 6),
          Text(
            l10n.u5WebSearchUnavailable,
            key: const Key('u5_web_nedostupny'),
            style: DT.font(fontSize: 12.5, color: context.gb.warn),
          ),
        ],
        if (navrh != null) ...[
          if (navrh.oriznuto) ...[
            const SizedBox(height: 6),
            Text(
              l10n.u5TooManyItems(navrh.pocetCelkem, navrh.pocetZobrazeno),
              key: Key('u5_oriznuto_$i'),
              style: DT.font(fontSize: 12.5, color: context.gb.warn),
            ),
          ],
          const SizedBox(height: 8),
          FilledButton.tonal(
            key: Key('u5_zkontrolovat_$i'),
            onPressed: _bezi ? null : () => unawaited(_otevritZBubliny(z)),
            child: Text(l10n.u5ReviewItems(navrh.pocetZobrazeno)),
          ),
        ],
      ],
    );
  }

  Widget _chybaBublina(AppLocalizations l10n, AsistentChyba e, int i) {
    final detail = e.detail;
    final kod = e.kod;
    final req = e.requestId;
    final dalsi = e.dalsiPokusZa;
    return _obal(
      key: Key('u5_chyba_$i'),
      vpravo: false,
      barva: context.gb.bad.withValues(alpha: 0.10),
      deti: [
        Text(
          textAsistentDuvodu(l10n, e.duvod),
          key: Key('u5_chyba_text_$i'),
          style: DT.font(color: context.gb.text, fontSize: 13.5),
        ),
        // ⛔ `detail` od OpenAI jen jako prostý text.
        if (detail != null && detail.isNotEmpty)
          Text(detail, style: DT.font(fontSize: 12.5, color: context.gb.text2)),
        if (dalsi != null)
          Text(
            l10n.u5NextQueryIn(textDoby(l10n, dalsi)),
            style: DT.font(fontSize: 12.5, color: context.gb.text2),
          ),
        if (e.duvod == AsistentDuvod.chybaNastaveni && kod != null)
          Text(
            l10n.u5ErrorCode(kod),
            style: DT.font(fontSize: 11.5, color: context.gb.text3),
          ),
        if (req != null)
          Text(
            l10n.u5RequestId(req),
            style: DT.font(fontSize: 11, color: context.gb.text3),
          ),
        Wrap(
          spacing: 8,
          children: [
            if (e.nabidnoutSpravovatVyuziti)
              TextButton(
                key: Key('u5_chyba_vyuziti_$i'),
                onPressed: () =>
                    unawaited(otevritSpravovatVyuziti(widget.otevritOdkaz)),
                child: Text(l10n.u5ManageUsage),
              ),
            if (e.nabidnoutPrihlaseni)
              TextButton(
                key: Key('u5_chyba_prihlasit_$i'),
                onPressed: () => unawaited(_prihlasit()),
                child: Text(l10n.u5SignInAgain),
              ),
            if (e.lzeZkusitZnovu && i == _zpravy.length - 1)
              TextButton(
                key: Key('u5_chyba_znovu_$i'),
                onPressed: _bezi ? null : () => unawaited(_zkusitZnovu(e)),
                child: Text(l10n.u5TryAgain),
              ),
            // DK11 (U8): chyba AI ⇒ jídlo jde zadat ručně.
            if (widget.zadatRucne != null)
              TextButton(
                key: Key('u8_zadat_rucne_chyba_$i'),
                onPressed: widget.zadatRucne,
                child: Text(l10n.u8EnterCarbsManually),
              ),
          ],
        ),
      ],
    );
  }

  Widget _obal({
    required Key key,
    required bool vpravo,
    required List<Widget> deti,
    Color? barva,
  }) {
    return Align(
      key: key,
      alignment: vpravo ? Alignment.centerRight : Alignment.centerLeft,
      child: Container(
        margin: const EdgeInsets.only(bottom: 10),
        padding: const EdgeInsets.all(10),
        constraints: const BoxConstraints(maxWidth: 520),
        decoration: BoxDecoration(
          color: barva ?? (vpravo ? context.gb.copper.accentTint : context.gb.surface2),
          borderRadius: BorderRadius.circular(DT.rCard),
        ),
        child: Column(
          crossAxisAlignment: CrossAxisAlignment.start,
          children: deti,
        ),
      ),
    );
  }
}
