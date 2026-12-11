import 'package:flutter/material.dart';

import 'package:mobile/data/models/consent_info.dart';
import 'package:mobile/data/models/donation_models.dart';
import 'package:mobile/data/remote/donation_api_client.dart';
import 'package:mobile/data/repositories/consents_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/darovani/darovani_dokumenty_page.dart';
import 'package:mobile/presentation/pages/darovani/darovani_duvody.dart';
import 'package:mobile/presentation/pages/darovani/odvolaci_kod_uloziste.dart';
import 'package:mobile/presentation/pages/darovani/souhlas_cyklus_page.dart';
import 'package:mobile/presentation/pages/darovani/widgets/kategorie_prepinace.dart';
import 'package:mobile/presentation/pages/darovani/widgets/kontakt_volby.dart';
import 'package:mobile/presentation/pages/darovani/widgets/odvolaci_kod_karta.dart';

/// F9 — průvodce „Darovat data" (7 kroků, vykání; spec §9).
///
/// 1 Proč a komu · 2 Co · 3 Jak často · 4 Náhled · 5 Souhlas ·
/// 6 Odvolací kód (jen 1×) · 7 Hotovo.
///
/// ⭐ Souhlas `data_donation` se uděluje AŽ po zaškrtnutí obou políček, a to
/// k textu, který člověk na obrazovce opravdu viděl (verze + `text_hash`
/// ze serveru). ⛔ Volitelné kategorie jsou ve výchozím stavu vypnuté.
/// ⛔ Žádná vazba na alarmy, notifikace ani výpočet dávky.
class DarovaniPruvodcePage extends StatefulWidget {
  const DarovaniPruvodcePage({
    super.key,
    this.api,
    this.souhlasy,
    this.uloziste,
    this.sdilejText,
  });

  final DonationApiClient? api;
  final ConsentsRepository? souhlasy;
  final OdvolaciKodUloziste? uloziste;
  final Future<void> Function(String text, String predmet)? sdilejText;

  static const int pocetKroku = 7;

  @override
  State<DarovaniPruvodcePage> createState() => _DarovaniPruvodcePageState();
}

class _DarovaniPruvodcePageState extends State<DarovaniPruvodcePage> {
  late final DonationApiClient _api =
      widget.api ?? getIt<DonationApiClient>();
  late final ConsentsRepository _souhlasy =
      widget.souhlasy ?? getIt<ConsentsRepository>();
  late final OdvolaciKodUloziste _uloziste =
      widget.uloziste ?? OdvolaciKodUloziste();

  int _krok = 0;

  // stav serveru
  bool _nacitaniStavu = true;
  DonationStatus? _status;
  String? _chybaStavu;

  // výběr
  Map<String, bool> _vyber = const {};
  int _interval = kDonationDefaultInterval;

  // náhled
  bool _nahledNacita = false;
  DonationPreview? _nahled;
  String? _chybaNahledu;

  // souhlas
  bool _textyNacita = false;
  ConsentTexts _texty = ConsentTexts.empty;
  bool _chkSouhlas = false;
  bool _chkDospely = false;
  bool _zapinam = false;
  String? _chybaZapnuti;

  // výsledek zapnutí
  DonationEnableResult? _vysledek;

  /// ⭐ Kód drží JEN krok 6. Po „Pokračovat" se z obrazovky zahodí; kopie
  /// zůstává v zabezpečeném úložišti telefonu (uloženo automaticky).
  String? _kod;
  bool _kodUlozen = false;

  bool _vytvarim = false;
  String? _chybaVytvoreni;

  // F9-S doplněk: volitelný kontakt a domácnost (výchozí vypnuto).
  bool _kontakt = false;
  String _email = '';
  bool _domacnost = false;
  String? _chybaVoleb;

  // F9-S druhá vlna: samostatný souhlas pro kategorii `cycle`.
  bool _cyklusSouhlas = false;

  ConsentTextEntry? get _textCyklu =>
      _texty.byPurpose[kDonationCycleConsentPurpose];

  /// Katalog pro průvodce: `cycle` jen když server zná její účel souhlasu.
  List<DonationCategory> _katalog(DonationStatus s) => [
        for (final c in s.catalog)
          if (c.key != kDonationCycleCategory || _textCyklu != null) c,
      ];

  Future<void> _zmenKategorii(String k, bool v) async {
    if (k == kDonationCycleCategory && v) {
      final ano = await Navigator.of(context).push<bool>(
        MaterialPageRoute<bool>(
          builder: (_) => SouhlasCyklusPage(text: _textCyklu),
        ),
      );
      if (!mounted || ano != true) return;
      setState(() {
        _cyklusSouhlas = true;
        _vyber = {..._vyber, k: true};
      });
      return;
    }
    setState(() {
      if (k == kDonationCycleCategory) _cyklusSouhlas = false;
      _vyber = {..._vyber, k: v};
    });
  }

  bool get _ukazKontakt => _status?.settings.contactOptIn != null;
  bool get _ukazDomacnost => _status?.settings.shareHousehold != null;
  bool get _emailOk =>
      KontaktVolby.emailOk(kontakt: _kontakt && _ukazKontakt, email: _email);

  @override
  void initState() {
    super.initState();
    _nactiStav();
  }

  Future<void> _nactiStav() async {
    setState(() {
      _nacitaniStavu = true;
      _chybaStavu = null;
    });
    try {
      final s = await _api.getStatus();
      if (!mounted) return;
      setState(() {
        _status = s;
        _vyber = s.vychoziVyber();
        // F9-S: `cycle` jen s vlastním souhlasem V TOMTO průvodci ⇒
        // výchozí vypnuto i u dřívějšího uloženého výběru.
        if (_vyber[kDonationCycleCategory] == true) {
          _vyber = {..._vyber, kDonationCycleCategory: false};
        }
        // F9-S druhá vlna (majitel 25. 10. 2026): server posílá 1× denně ⇒
        // volba intervalu je schovaná; nový dárce = 1 den, ⛔ uložený
        // interval stávajícího uživatele se nemění.
        final ulozeny = s.settings.intervalDays;
        _interval = ulozeny != null && kDonationIntervals.contains(ulozeny)
            ? ulozeny
            : kDonationWizardInterval;
        // ⭐ Výchozí vypnuto; dřív uložená volba člověka (např. po pauze)
        // se zachová.
        _kontakt = s.settings.contactOptIn ?? false;
        _email = s.settings.contactEmail ?? '';
        _domacnost = s.settings.shareHousehold ?? false;
        _nacitaniStavu = false;
      });
      // F9-S: texty souhlasů hned — podle nich se pozná, zda server zná
      // účel `data_donation_cycle` (jinak se kategorie `cycle` skryje).
      if (!_texty.isAvailable) _nactiTexty();
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chybaStavu = DonationApiChyba.z(e).kodDuvodu(proStav: true);
        _nacitaniStavu = false;
      });
    }
  }

  Future<void> _nactiNahled() async {
    setState(() {
      _nahledNacita = true;
      _nahled = null;
      _chybaNahledu = null;
    });
    try {
      final n = await _api.preview(
        categories: _vyber,
        intervalDays: _interval,
      );
      if (!mounted) return;
      setState(() {
        _nahled = n;
        _nahledNacita = false;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chybaNahledu = DonationApiChyba.z(e).kodDuvodu();
        _nahledNacita = false;
      });
    }
  }

  Future<void> _nactiTexty() async {
    final jazyk = Localizations.localeOf(context).languageCode;
    setState(() => _textyNacita = true);
    var texty = ConsentTexts.empty;
    try {
      texty = await _souhlasy.getTexts(locale: jazyk);
    } catch (e) {
      debugPrint('[Darovani] texty souhlasu nejdou nacist: ${e.runtimeType}');
    }
    if (!mounted) return;
    setState(() {
      _texty = texty;
      _textyNacita = false;
    });
  }

  ConsentTextEntry? get _textSouhlasu =>
      _texty.byPurpose[kDonationConsentPurpose];

  String? get _verzeSouhlasu =>
      _texty.verzeUcelu(kDonationConsentPurpose)?.toString();

  bool get _lzeZapnout =>
      _chkSouhlas &&
      _chkDospely &&
      _textSouhlasu != null &&
      _verzeSouhlasu != null &&
      !_zapinam &&
      (_status?.available ?? false);

  bool get _nejakaKategorie => _vyber.values.any((v) => v);

  Future<void> _zapnout() async {
    final text = _textSouhlasu;
    final verze = _verzeSouhlasu;
    if (!_lzeZapnout || text == null || verze == null) return;
    setState(() {
      _zapinam = true;
      _chybaZapnuti = null;
    });
    try {
      await _souhlasy.grant(
        kDonationConsentPurpose,
        version: verze,
        locale: _texty.locale,
        textHash: text.textHash,
      );
      // F9-S: `cycle` jen s vlastním souhlasem k textu, který člověk viděl.
      // Bez něj se cyklus ⛔ zapne (posílá se false).
      var kategorie = _vyber;
      final cyklus = _textCyklu;
      final verzeCyklu = _texty.verzeUcelu(kDonationCycleConsentPurpose);
      if (kategorie[kDonationCycleCategory] == true) {
        if (_cyklusSouhlas && cyklus != null && verzeCyklu != null) {
          await _souhlasy.grant(
            kDonationCycleConsentPurpose,
            version: verzeCyklu.toString(),
            locale: _texty.locale,
            textHash: cyklus.textHash,
          );
        } else {
          kategorie = {...kategorie, kDonationCycleCategory: false};
        }
      }
      final v = await _api.enable(
        categories: kategorie,
        intervalDays: _interval,
        consentVersion: verze,
      );
      // ⭐ Majitel 23. 10. 2026: odvolací kód AUTOMATICKY do zabezpečeného
      // úložiště telefonu (⛔ nikdy nevyhazuje; neúspěch karta řekne).
      final kod = v.revocationCode;
      final ulozen = kod != null && await _uloziste.uloz(kod);
      // F9-S doplněk: volitelné volby jen když je člověk zapnul. Chyba
      // ⛔ nezruší zapnutí — řekne se v kroku Hotovo (DK11).
      String? chybaVoleb;
      final kontakt = _ukazKontakt && _kontakt;
      final domacnost = _ukazDomacnost && _domacnost;
      if (kontakt || domacnost) {
        try {
          await _api.putSettings(
            categories: _vyber,
            intervalDays: _interval,
            contactOptIn: _ukazKontakt ? kontakt : null,
            contactEmail: _email,
            shareHousehold: _ukazDomacnost ? domacnost : null,
          );
        } catch (e) {
          chybaVoleb = DonationApiChyba.z(e).kodDuvodu(noveRozhrani: true);
        }
      }
      if (!mounted) return;
      setState(() {
        _chybaVoleb = chybaVoleb;
        _vysledek = v;
        _kod = kod;
        _kodUlozen = ulozen;
        _zapinam = false;
        _krok = 5;
      });
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chybaZapnuti = DonationApiChyba.z(e).kodDuvodu();
        _zapinam = false;
      });
    }
  }

  Future<void> _vytvoritHned(AppLocalizations l10n) async {
    setState(() {
      _vytvarim = true;
      _chybaVytvoreni = null;
    });
    try {
      await _api.buildPackage();
      if (!mounted) return;
      ScaffoldMessenger.of(context).showSnackBar(
        SnackBar(content: Text(l10n.f9VytvoritTedSpusteno)),
      );
      Navigator.of(context).pop(true);
    } catch (e) {
      if (!mounted) return;
      setState(() {
        _chybaVytvoreni = DonationApiChyba.z(e).kodDuvodu();
        _vytvarim = false;
      });
    }
  }

  void _jdiNa(int krok) {
    setState(() => _krok = krok);
    if (krok == 3) _nactiNahled();
    if (krok == 4 && !_texty.isAvailable) _nactiTexty();
  }

  /// Krok 6 s kódem: odchod zpět se ptá (kód už znovu neuvidíte).
  Future<void> _poOdchodu(bool didPop) async {
    if (didPop) return;
    final l10n = AppLocalizations.of(context)!;
    final nav = Navigator.of(context);
    // Kód uložený v telefonu ⇒ odchod se neptá (kopie zůstává).
    if (_krok == 5 && _kod != null && !_kodUlozen) {
      final odejit = await showDialog<bool>(
        context: context,
        builder: (ctx) => AlertDialog(
          title: Text(l10n.f9KodOdejitNadpis),
          content: Text(l10n.f9KodOdejitText),
          actions: [
            TextButton(
              onPressed: () => Navigator.of(ctx).pop(false),
              child: Text(l10n.f9Zrusit),
            ),
            TextButton(
              key: const Key('f9_kod_odejit'),
              onPressed: () => Navigator.of(ctx).pop(true),
              child: Text(l10n.f9KodOdejit),
            ),
          ],
        ),
      );
      if (odejit != true || !mounted) return;
      setState(() => _kod = null);
    }
    nav.pop(_vysledek != null);
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    // Po zapnutí (krok 6–7) se ⛔ nevrací do kroků 1–5; zpět = zavřít.
    final hlidatOdchod = _krok >= 5;
    return PopScope(
      canPop: !hlidatOdchod,
      onPopInvokedWithResult: (didPop, _) => _poOdchodu(didPop),
      child: Scaffold(
        appBar: AppBar(title: Text(l10n.f9PruvodceNadpis)),
        body: SafeArea(child: _telo(l10n)),
        bottomNavigationBar: _tlacitka(l10n),
      ),
    );
  }

  Widget _telo(AppLocalizations l10n) {
    if (_nacitaniStavu) {
      return const Center(child: CircularProgressIndicator());
    }
    final status = _status;
    if (status == null || !status.available) {
      // ⭐ DK11: proč to nejde, ⛔ nikdy prázdná obrazovka.
      final kod = _chybaStavu ?? status?.reasonCode;
      return ListView(
        padding: const EdgeInsets.all(16),
        children: [
          Text(
            l10n.f9StavNedostupne,
            style: Theme.of(context).textTheme.titleMedium,
          ),
          const SizedBox(height: 8),
          Text(
            textDuvodu(l10n, kod),
            key: const Key('f9_pruvodce_duvod'),
          ),
          if (_chybaStavu != null) ...[
            const SizedBox(height: 16),
            OutlinedButton(
              onPressed: _nactiStav,
              child: Text(l10n.f9ZkusitZnovu),
            ),
          ],
        ],
      );
    }
    final obsah = switch (_krok) {
      0 => _krokUcel(l10n, status),
      1 => _krokKategorie(l10n, status),
      2 => _krokInterval(l10n),
      3 => _krokNahled(l10n),
      4 => _krokSouhlas(l10n),
      5 => _krokKod(l10n),
      _ => _krokHotovo(l10n),
    };
    return ListView(
      padding: const EdgeInsets.all(16),
      children: [
        Text(
          l10n.f9KrokZ(_krok + 1, DarovaniPruvodcePage.pocetKroku),
          style: Theme.of(context).textTheme.labelMedium,
        ),
        const SizedBox(height: 8),
        ...obsah,
      ],
    );
  }

  Widget _nadpis(String text) => Padding(
        padding: const EdgeInsets.only(bottom: 12),
        child: Text(text, style: Theme.of(context).textTheme.titleLarge),
      );

  List<Widget> _krokUcel(AppLocalizations l10n, DonationStatus s) {
    final scheme = Theme.of(context).colorScheme;
    return [
      _nadpis(l10n.f9UcelNadpis),
      Text(l10n.f9UcelText),
      const SizedBox(height: 12),
      Text(l10n.f9UcelPseudonym, key: const Key('f9_ucel_pseudonym')),
      const SizedBox(height: 12),
      const NazvyJidelInfo(key: Key('f9_nazvy_jidel_ucel')),
      Text(l10n.f9UcelBezDarovani),
      const SizedBox(height: 16),
      if (s.recipientsOverriddenByEnv)
        Card(
          key: const Key('f9_prijemce_prepsan'),
          color: scheme.errorContainer,
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Text(
              l10n.f9PrijemcePrepsan,
              style: TextStyle(color: scheme.onErrorContainer),
            ),
          ),
        ),
      Text(
        l10n.f9UcelPrijemciNadpis,
        style: Theme.of(context).textTheme.titleSmall,
      ),
      if (s.recipients.isEmpty) Text(l10n.f9UcelZadnyPrijemce),
      for (final r in s.recipients)
        SelectableText(
          l10n.f9UcelPrijemce(r.label, r.fingerprint),
          style: const TextStyle(fontFamily: 'monospace'),
        ),
      const SizedBox(height: 4),
      Text(l10n.f9UcelOtiskPorovnejte),
    ];
  }

  List<Widget> _krokKategorie(AppLocalizations l10n, DonationStatus s) => [
        _nadpis(l10n.f9KategorieNadpis),
        Text(l10n.f9KategorieUvod),
        const SizedBox(height: 8),
        KategoriePrepinace(
          katalog: _katalog(s),
          vyber: _vyber,
          onZmena: (k, v) => _zmenKategorii(k, v),
        ),
        if (!_nejakaKategorie)
          Padding(
            padding: const EdgeInsets.only(top: 8),
            child: Text(
              l10n.f9KategorieAsponJedna,
              style: TextStyle(color: Theme.of(context).colorScheme.error),
            ),
          ),
        KontaktVolby(
          ukazKontakt: _ukazKontakt,
          ukazDomacnost: _ukazDomacnost,
          kontakt: _kontakt,
          email: _email,
          domacnost: _domacnost,
          onKontakt: (v) => setState(() => _kontakt = v),
          onEmail: (v) => setState(() => _email = v),
          onDomacnost: (v) => setState(() => _domacnost = v),
        ),
      ];

  /// F9-S druhá vlna: ⛔ volba 1 / 7 / 30 dní schovaná (server odesílá
  /// 1× denně) — krok jen vysvětlí, jak často balíček vzniká.
  List<Widget> _krokInterval(AppLocalizations l10n) => [
        _nadpis(l10n.f9IntervalNadpis),
        Text(l10n.f9IntervalDenneInfo, key: const Key('f9_interval_denne')),
      ];

  List<Widget> _krokNahled(AppLocalizations l10n) {
    final n = _nahled;
    return [
      _nadpis(l10n.f9NahledNadpis),
      Text(l10n.f9NahledUvod),
      const SizedBox(height: 8),
      // F9-S druhá vlna: jádro nese i základní údaje (pásma, pohlaví).
      Text(
        l10n.f9NahledZakladniUdaje,
        key: const Key('f9_nahled_zakladni_udaje'),
      ),
      const SizedBox(height: 12),
      if (_nahledNacita)
        Row(
          children: [
            const SizedBox(
              width: 20,
              height: 20,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 12),
            Text(l10n.f9NahledPripravuji),
          ],
        ),
      if (_chybaNahledu != null) ...[
        Text(
          l10n.f9NahledChyba(textDuvodu(l10n, _chybaNahledu)),
          key: const Key('f9_nahled_chyba'),
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: _nactiNahled,
          child: Text(l10n.f9ZkusitZnovu),
        ),
      ],
      if (n != null) ...[
        if (n.counts.isEmpty) Text(l10n.f9NahledPrazdny),
        for (final e in n.counts.entries)
          Text(l10n.f9NahledPocet(e.key, e.value)),
        if (n.periodFrom != null || n.periodTo != null)
          Text(l10n.f9NahledObdobi(n.periodFrom ?? '?', n.periodTo ?? '?')),
        const NazvyJidelInfo(key: Key('f9_nazvy_jidel_nahled')),
        if (n.removed.isNotEmpty) ...[
          const SizedBox(height: 8),
          Text(l10n.f9NahledOdstraneno),
          for (final r in n.removed) Text('• $r'),
        ],
        const SizedBox(height: 8),
        ExpansionTile(
          key: const Key('f9_nahled_text'),
          title: Text(l10n.f9NahledText),
          children: [
            SelectableText(
              n.previewText ?? l10n.f9DuvodNevime,
              style: const TextStyle(fontFamily: 'monospace', fontSize: 12),
            ),
          ],
        ),
      ],
    ];
  }

  List<Widget> _krokSouhlas(AppLocalizations l10n) {
    final text = _textSouhlasu;
    return [
      _nadpis(l10n.f9SouhlasNadpis),
      if (_textyNacita) const LinearProgressIndicator(),
      if (!_textyNacita && (text == null || _verzeSouhlasu == null)) ...[
        Text(
          l10n.f9SouhlasChybiText,
          key: const Key('f9_souhlas_chybi'),
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
        const SizedBox(height: 8),
        OutlinedButton(
          onPressed: _nactiTexty,
          child: Text(l10n.f9ZkusitZnovu),
        ),
      ],
      if (text != null) ...[
        Card(
          child: Padding(
            padding: const EdgeInsets.all(12),
            child: Column(
              crossAxisAlignment: CrossAxisAlignment.start,
              children: [
                Text(
                  text.title,
                  style: Theme.of(context).textTheme.titleMedium,
                ),
                const SizedBox(height: 8),
                Text(text.body, key: const Key('f9_souhlas_text')),
              ],
            ),
          ),
        ),
        // F9-S: dokumenty k darování (souhlas, informace, odvolání).
        Align(
          alignment: Alignment.centerLeft,
          child: TextButton.icon(
            key: const Key('f9_souhlas_dokumenty'),
            onPressed: () => otevritDokumentyDarovani(context, _api),
            icon: const Icon(Icons.description_outlined),
            label: Text(l10n.f9DokumentyTlacitko),
          ),
        ),
        CheckboxListTile(
          key: const Key('f9_chk_souhlas'),
          value: _chkSouhlas,
          onChanged: _zapinam
              ? null
              : (v) => setState(() => _chkSouhlas = v ?? false),
          title: Text(l10n.f9SouhlasCheckSouhlas),
          controlAffinity: ListTileControlAffinity.leading,
        ),
        CheckboxListTile(
          key: const Key('f9_chk_dospely'),
          value: _chkDospely,
          onChanged: _zapinam
              ? null
              : (v) => setState(() => _chkDospely = v ?? false),
          title: Text(l10n.f9SouhlasCheckDospely),
          controlAffinity: ListTileControlAffinity.leading,
        ),
      ],
      if (_chybaZapnuti != null)
        Text(
          l10n.f9SouhlasChyba(textDuvodu(l10n, _chybaZapnuti)),
          key: const Key('f9_zapnuti_chyba'),
          style: TextStyle(color: Theme.of(context).colorScheme.error),
        ),
    ];
  }

  List<Widget> _krokKod(AppLocalizations l10n) {
    final kod = _kod;
    return [
      _nadpis(l10n.f9KodNadpis),
      if (kod != null) ...[
        Text(l10n.f9KodUvod),
        const SizedBox(height: 12),
        OdvolaciKodKarta(
          kod: kod,
          uloziste: _uloziste,
          uzUlozeno: _kodUlozen,
          sdilejText: widget.sdilejText,
        ),
        const SizedBox(height: 12),
        Text(l10n.f9KodServerZna),
      ] else
        Text(
          (_vysledek?.revocationCodeAlreadyShown ?? false)
              ? l10n.f9KodUzUkazan
              : l10n.f9KodChybi,
          key: const Key('f9_kod_neni'),
        ),
    ];
  }

  List<Widget> _krokHotovo(AppLocalizations l10n) {
    final jazyk = Localizations.localeOf(context).languageCode;
    final dalsi = _vysledek?.nextDueAt;
    return [
      _nadpis(l10n.f9HotovoNadpis),
      Text(l10n.f9HotovoText),
      const SizedBox(height: 8),
      Text(
        dalsi != null
            ? l10n.f9DalsiBalicek(formatDatum(dalsi, jazyk))
            : l10n.f9DalsiBalicekNevime,
      ),
      if (_chybaVoleb != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            l10n.f9VolbyNeulozeny(textDuvodu(l10n, _chybaVoleb)),
            key: const Key('f9_volby_chyba'),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ),
      if (_chybaVytvoreni != null)
        Padding(
          padding: const EdgeInsets.only(top: 8),
          child: Text(
            l10n.f9ChybaAkce(textDuvodu(l10n, _chybaVytvoreni)),
            style: TextStyle(color: Theme.of(context).colorScheme.error),
          ),
        ),
    ];
  }

  Widget? _tlacitka(AppLocalizations l10n) {
    if (_nacitaniStavu || !(_status?.available ?? false)) return null;
    final dale = switch (_krok) {
      1 => _nejakaKategorie && _emailOk,
      3 => _nahled != null && !_nahledNacita,
      _ => true,
    };
    final List<Widget> deti;
    switch (_krok) {
      case 0:
      case 1:
      case 2:
      case 3:
        deti = [
          if (_krok > 0)
            TextButton(
              key: const Key('f9_zpet'),
              onPressed: () => _jdiNa(_krok - 1),
              child: Text(l10n.f9Zpet),
            ),
          _hlavni(
            FilledButton(
              key: const Key('f9_dale'),
              onPressed: dale ? () => _jdiNa(_krok + 1) : null,
              child: Text(l10n.f9Pokracovat),
            ),
          ),
        ];
      case 4:
        deti = [
          TextButton(
            key: const Key('f9_zpet'),
            onPressed: _zapinam ? null : () => _jdiNa(3),
            child: Text(l10n.f9Zpet),
          ),
          _hlavni(
            FilledButton(
              key: const Key('f9_zapnout'),
              onPressed: _lzeZapnout ? _zapnout : null,
              child: Text(l10n.f9SouhlasZapnout),
            ),
          ),
        ];
      case 5:
        deti = [
          _hlavni(
            FilledButton(
              key: const Key('f9_dale'),
              // ⭐ Kód se zahodí — znovu ho neuvidíte (ani zpět).
              onPressed: () => setState(() {
                _kod = null;
                _krok = 6;
              }),
              child: Text(l10n.f9Pokracovat),
            ),
          ),
        ];
      default:
        deti = [
          TextButton(
            key: const Key('f9_zavrit'),
            onPressed: () => Navigator.of(context).pop(true),
            child: Text(l10n.f9Zavrit),
          ),
          _hlavni(
            FilledButton(
              key: const Key('f9_vytvorit_hned'),
              onPressed: _vytvarim ? null : () => _vytvoritHned(l10n),
              child: Text(l10n.f9HotovoVytvorit),
            ),
          ),
        ];
    }
    return SafeArea(
      child: Padding(
        padding: const EdgeInsets.fromLTRB(16, 8, 16, 8),
        child: Row(children: deti),
      ),
    );
  }

  /// Hlavní tlačítko vpravo. ⭐ Dlouhý text (např. „Souhlasím a zapnout
  /// darování" na úzkém telefonu) se zalomí, ⛔ nepřeteče řádek.
  /// 🪤 `heightFactor: 1` je nutné: bez něj `Align` v liště (volná výška)
  /// roztáhne řádek na CELOU výšku obrazovky a obsah průvodce zmizí.
  Widget _hlavni(Widget tlacitko) => Flexible(
        child: Align(
          alignment: Alignment.centerRight,
          heightFactor: 1,
          child: tlacitko,
        ),
      );
}
