import 'dart:async';

import 'package:flutter/material.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/utils/mmol_text.dart'; // N10
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/injection.dart';
import 'package:mobile/l10n/app_localizations.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_controller.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_education.dart';
import 'package:mobile/presentation/pages/wizard/v2/wizard_step.dart';

/// B3 — Profil: jméno, váha, výška, datum diagnózy, **ISF a ICR**.
/// DESIGN-wizard-overhaul §2, kap. B.
///
/// Zdroj pravdy pro bolus/report je SERVEROVÝ profil (`user_profiles`), stejně
/// jako `profile_page.dart` — proto je krok samostatný `StatefulWidget` s
/// vlastními controllery, prefill přes `ProfileRepository.getProfile`, zápis
/// přes `updateProfile` (fire-and-forget se `.catchError`, jako `completeWizard`
/// u cílů). **Nesahá na `WizardCubit`/`WizardState`** → 0 rizika pro starý
/// wizard. Vše nepovinné, doplnitelné v Nastavení → Profil.
///
/// **Ukládání (opraveno 2026-08):** do té doby se zapisovalo AŽ v `dispose()`
/// a chyba skončila v `debugPrint`. Kdo na tomhle kroku zavřel aplikaci, přišel
/// o všechno, co napsal — a kdyby zápis selhal, nikdo mu to neřekl. Teď se
/// ukládá průběžně (debounce po psaní), při odchodu z aplikace na pozadí,
/// a při přechodu na další krok (`dispose`). Selhání je VIDĚT i s tlačítkem
/// „Zkusit znovu".
///
/// **ICR přibylo 2026-08-26.** Wizard se dosud ptal jen na ISF, takže bolusová
/// kalkulačka neměla z čeho spočítat dávku na jídlo (ICR = kolik gramů
/// sacharidů pokryje 1 jednotka). Ukládá se do TÉHOŽ serverového profilu, pod
/// klíč `icr` — stejnou cestou, jakou ho čte a zapisuje `profile_page.dart`.
/// Žádné nové pole na backendu nevzniká.
///
/// ─────────────────────────────────────────────────────────────────────────
/// **⭐ 2026-09-01 — konec tichého „automaticky".**
///
/// ISF i ICR měly do téhle změny `SwitchListTile` s výchozí hodnotou
/// **zapnuto = „počítat automaticky z dat"**. Kdo se ho nedotkl (tedy každý,
/// kdo wizardem jen prošel), poslal na server `icr: null` — a `null` znamená
/// „ruční hodnotu nemám".
///
/// Co „automaticky" doopravdy dělalo: server zkusí **pravidlo 500 / TDD**
/// (`bolus_calculator_service._get_user_icr`), ale jen když má dost dní
/// s dávkami (`MIN_TDD_DAYS_FOR_FALLBACK`). Nový uživatel žádné nemá, takže
/// odhad **nevznikne** a kalkulačka u prvního jídla vrátí
/// `bolus.no_dose.needs_icr` — „dávku zatím nespočítám". Uživatel se to
/// dozvěděl ve chvíli, kdy si chtěl píchnout, a nevěděl proč.
///
/// Náprava má tři části a **ani jedna nesahá na výpočet dávky**:
///   1. **Žádná předvybraná volba.** Výchozí stav je `_ValueChoice.undecided`
///      = „ještě jsem se nerozhodl". Tři stavy místo dvou — týž vzorec
///      „víme OK / víme problém / **nevíme**", jaký projekt drží u alarmů
///      i u dohledu nad pacientem.
///   2. **Následek je napsaný na obrazovce**, ne schovaný v nápovědě: dokud
///      ICR není, kalkulačka dávku na jídlo nespočítá.
///   3. ⛔ **Nikdy se nedosazuje výchozí ani cizí ICR.** Cizí ICR je horší než
///      žádné — proto tu není žádná „typická hodnota" k odklepnutí.
///
/// ⚠️ `undecided` se do zápisu **nedává vůbec** (klíč v payloadu chybí), takže
/// se nic nepřepíše ani nesmaže. Vědomé „zatím ji nemám" naopak `null` pošle —
/// to je legitimní vyčištění ruční hodnoty.
///
/// ─────────────────────────────────────────────────────────────────────────
/// **🔴 2026-09-22 — vědomé potvrzení + brána (rozhodnutí majitele 16. 9.).**
///
/// Body 1–3 výš zrušily *předvybranou* volbu, ⛔ ale ne **tichý průchod**:
/// „Další" fungovalo i ve stavu `undecided`, takže se dalo projít wizardem,
/// aniž by člověk o ICR vůbec zavadil. Text o následku byl jen poznámka —
/// ⛔ nic, co by se dalo odklepnout, a tedy nic, co by se dalo tvrdit.
///
///   4. **Zaškrtnutí** u volby „teď ji nemám" ([_prefIcrAck]) — *„Rozumím,
///      že mi aplikace dávku na jídlo nespočítá."* ⭐ Přečíst si následek
///      a potvrdit ho jsou dvě různé věci; jen to druhé je rozhodnutí.
///   5. **Brána** ([vyhodnotIcrBranu]) — z kroku se ven nejde, dokud
///      uživatel **nevybere**: buď hodnotu vyplní, nebo vědomě potvrdí, že
///      ji nemá. ⚠️ Platí i pro „Dokončit teď" (jinak by to byla obcházka).
///
/// ⚠️ ICR ZŮSTÁVÁ NEPOVINNÉ. Brána ⛔ nevyžaduje hodnotu — vyžaduje
/// **rozhodnutí**, a to jde učinit dvěma klepnutími, offline, bez jakéhokoli
/// oprávnění. ⭐ Brána, kterou nejde splnit, ⛔ není brána, ale past.
///
/// ⛔ ISF bránu ZÁMĚRNĚ nemá: bez něj se „jen" nepřipočítá korekce, kdežto
/// bez ICR kalkulačka nespočítá **nic**. Otravovat stejně u obojího znamená
/// vycvičit člověka odklikávat.
///
/// Volba se pamatuje v `SharedPreferences` ([_prefIsfChoice] / [_prefIcrChoice]),
/// aby se odlišilo „**vědomě zvolil, že hodnotu nemá**" od „**nevyplnil
/// a neví o tom**" i po návratu na krok. Na serveru je obojí `icr = null` —
/// server nemá kam ten rozdíl uložit a kvůli téhle jedné informaci se nezavádí
/// nový sloupec.
class ProfileStep extends WizardStep {
  const ProfileStep();

  @override
  String get id => 'profile';

  /// Nepovinný — bez profilu appka měří i alarmuje. Zpřesňuje jen výpočty.
  @override
  bool get optional => true;

  @override
  String title(BuildContext context) =>
      AppLocalizations.of(context)!.wizardV2ProfileTitle;

  @override
  Widget build(BuildContext context) => const _ProfileStepBody();
}

/// Stav jedné klinické hodnoty (ISF / ICR) na tomhle kroku.
///
/// ⛔ Nepřidávat čtvrtý stav „appka si to dopočítá" — to je přesně ta iluze,
/// kterou tahle změna ruší.
enum _ValueChoice {
  /// Uživatel se nerozhodl. **Nevíme** → do zápisu se pole nedává.
  undecided,

  /// „Hodnotu od lékaře mám" → vyplní ji do pole, uloží se jako ruční.
  fromDoctor,

  /// „Zatím ji nemám" → vědomé rozhodnutí, uloží se `null` (= žádná ruční).
  notNow,
}

/// Co brána kroku vytýká uživateli u ICR (⛔ nebo nic — [IcrBrana.pustit]).
///
/// ⭐ Vlastní typ místo `bool`, aby se dalo říct **co přesně** chybí. Hláška
/// „něco je špatně" je horší než žádná — člověk pak jen mačká dokola.
enum IcrBrana {
  /// ✅ Rozhodnuto — jde se dál.
  pustit,

  /// ❔ Ani jedna volba není vybraná (`undecided`).
  vyberteMoznost,

  /// „Hodnotu od lékaře mám", ⛔ ale pole je prázdné / nesmyslné.
  zadejteHodnotu,

  /// „Teď ji nemám", ⛔ ale potvrzení následku není zaškrtnuté.
  potvrdteRozumim,
}

/// 🔴 JEDINÉ místo, kde je napsané, co znamená „uživatel se u ICR rozhodl".
///
/// ⭐ Čistá funkce bez widgetů a bez `SharedPreferences` — jde ji změřit
/// testem bez plátna, takže pojistka měří PRAVIDLO, ⛔ ne kliky.
///
/// ⚠️ [hodnota] je SYROVÝ text z pole, protože právě ten je v okamžiku
/// klepnutí na „Další" jediná pravda — uložení na server běží se zpožděním
/// a nemusí být hotové (a offline neproběhne vůbec).
///
/// ⛔ Záporné a nulové ICR se nepouští: „0 g sacharidů na jednotku" není
/// hodnota, je to překlep, a dosazovat za něj cokoli je zakázané.
IcrBrana vyhodnotIcrBranu({
  required String volba,
  required String hodnota,
  required bool potvrzeno,
}) {
  if (volba == _ValueChoice.fromDoctor.name) {
    final cislo = double.tryParse(hodnota.trim().replaceAll(',', '.'));
    if (cislo == null || cislo <= 0 || !cislo.isFinite) {
      return IcrBrana.zadejteHodnotu;
    }
    return IcrBrana.pustit;
  }
  if (volba == _ValueChoice.notNow.name) {
    return potvrzeno ? IcrBrana.pustit : IcrBrana.potvrdteRozumim;
  }
  // `undecided` i cokoli neznámého ⇒ ⛔ nerozhodnuto. ⭐ Neznámá hodnota
  // se chová jako „nevíme", ⛔ ne jako „v pořádku".
  return IcrBrana.vyberteMoznost;
}

class _ProfileStepBody extends StatefulWidget {
  const _ProfileStepBody();

  @override
  State<_ProfileStepBody> createState() => _ProfileStepBodyState();
}

/// `partial` (W02): jméno/váha uloženy, ale ICR/ISF ⛔ NE — profil se
/// nepodařilo načíst, takže nevíme, co na serveru je.
enum _SaveState { idle, saving, saved, partial, failed }

class _ProfileStepBodyState extends State<_ProfileStepBody>
    with WidgetsBindingObserver {
  /// Zapamatovaná volba (viz doc u [ProfileStep]). Hodnoty = `name` enumu.
  static const String _prefIsfChoice = 'wizard_profile_isf_choice';
  static const String _prefIcrChoice = 'wizard_profile_icr_choice';

  /// ⭐ Zaškrtnuté „Rozumím, že mi aplikace dávku nespočítá".
  ///
  /// ⚠️ Pamatuje se ze stejného důvodu jako volba: bez toho by se člověk,
  /// který se na krok vrátí, musel potvrzovat znovu — a opakované odklikávání
  /// téhož je přesně to, co z potvrzení dělá formalitu.
  static const String _prefIcrAck = 'wizard_profile_icr_ack';

  final TextEditingController _firstName = TextEditingController();
  final TextEditingController _lastName = TextEditingController();
  final TextEditingController _weight = TextEditingController();
  final TextEditingController _height = TextEditingController();
  final TextEditingController _isf = TextEditingController();
  final TextEditingController _icr = TextEditingController();
  DateTime? _onsetDate;
  _ValueChoice _isfChoice = _ValueChoice.undecided;
  _ValueChoice _icrChoice = _ValueChoice.undecided;

  /// ⭐ Vědomé potvrzení následku u „teď ICR nemám" (viz [_prefIcrAck]).
  bool _icrAck = false;
  bool _dirty = false;

  /// Brána kroku registrovaná u [WizardController]. ⭐ Drží se v poli, aby
  /// se při `dispose()` odhlásila PRÁVĚ TAHLE (viz `odregistrujBranu`).
  String? Function()? _brana;
  WizardController? _wizard;

  /// Povedlo se přečíst serverový profil?
  ///
  /// ⚠️ POJISTKA: `_pendingFields` posílá `isf_manual`/`icr` jako `null`, když
  /// uživatel vědomě zvolil „zatím ji nemám" — a `null` na serveru ruční
  /// hodnotu MAŽE. Kdyby prefill selhal (offline, 5xx), nevěděli bychom, co na
  /// serveru je, a uložení jiného pole (třeba váhy) by mu mohlo smazat ISF/ICR,
  /// které mu nastavil lékař. Dokud profil neznáme, tahle dvě pole tedy do
  /// zápisu vůbec nedáváme.
  bool _profileLoaded = false;
  Timer? _debounce;
  _SaveState _saveState = _SaveState.idle;

  /// ⭐ W01 (Q2k ✅, V2a-M4 25. 9. 2026): číslo revize formuláře — zvedá se
  /// při KAŽDÉ změně ([_touch]). „Uloženo“ se ukáže jen tehdy, když odešla
  /// přesně ta revize, kterou uživatel vidí. Dřív: napsal „1“, pauza, zápis
  /// odešel, mezitím dopsal „12“ — po návratu prvního requestu se `_dirty`
  /// shodil a „12“ už NIKDY neodešlo (na serveru ICR 1 ⇒ pizza 60 g 20 U).
  int _rev = 0;

  /// W01: nanejvýš JEDEN request v letu; další změny počkají a pošle se
  /// nejnovější revize.
  bool _inFlight = false;

  /// Po jak dlouhém klidu v psaní se ukládá. Dost dlouho, aby se neposílal
  /// request na každé písmeno, dost krátko, aby se to stihlo, než někdo
  /// aplikaci zavře.
  static const Duration _debounceDelay = Duration(milliseconds: 1200);

  @override
  void initState() {
    super.initState();
    WidgetsBinding.instance.addObserver(this);
    unawaited(_load());
  }

  /// ⛔ BRÁNA: registruje se TADY, ⛔ ne v `initState()` — `WizardScope` je
  /// `InheritedWidget` a ten se dřív než v `didChangeDependencies` číst nesmí.
  ///
  /// ⭐ Registrace ⛔ nic nepřekresluje (ukládá se jen callback), takže ji
  /// uprostřed stavby stromu udělat smíme. Kdyby se místo toho posílala
  /// HODNOTA, shodilo by to build („setState() called during build").
  ///
  /// ⚠️ Mimo wizard (widget testy samotného kroku) je `maybeOf` `null` —
  /// krok pak funguje jako dosud, jen bez brány.
  @override
  void didChangeDependencies() {
    super.didChangeDependencies();
    final controller = WizardScope.maybeOf(context);
    if (controller == null || identical(controller, _wizard)) return;
    _odhlasBranu();
    final brana = _duvodZablokovani;
    controller.registrujBranu(const ProfileStep().id, brana);
    _wizard = controller;
    _brana = brana;
  }

  void _odhlasBranu() {
    final brana = _brana;
    if (brana != null) {
      _wizard?.odregistrujBranu(const ProfileStep().id, brana);
    }
    _brana = null;
    _wizard = null;
  }

  /// Verdikt brány pro shell. Vrací **lokalizovaný důvod**, nebo `null`.
  ///
  /// ⚠️ Čte ŽIVÝ stav (`_icrChoice`, `_icr.text`, `_icrAck`), ⛔ ne prefs ani
  /// server: obojí se zapisuje se zpožděním a offline se nezapíše vůbec.
  String? _duvodZablokovani() {
    if (!mounted) return null; // ⛔ zmizelý krok nemá co blokovat
    final l10n = AppLocalizations.of(context);
    if (l10n == null) return null; // ⛔ bez překladů radši pustit než mlčet
    switch (vyhodnotIcrBranu(
      volba: _icrChoice.name,
      hodnota: _icr.text,
      potvrzeno: _icrAck,
    )) {
      case IcrBrana.pustit:
        return null;
      case IcrBrana.vyberteMoznost:
        return l10n.wizardV2ProfileIcrGateChoose;
      case IcrBrana.zadejteHodnotu:
        return l10n.wizardV2ProfileIcrGateValue;
      case IcrBrana.potvrdteRozumim:
        return l10n.wizardV2ProfileIcrGateAck;
    }
  }

  @override
  void didChangeAppLifecycleState(AppLifecycleState state) {
    // Odchod na plochu / zavření aplikace — poslední šance zapsat.
    if (state == AppLifecycleState.paused ||
        state == AppLifecycleState.detached) {
      unawaited(_persist());
    }
  }

  /// Označ změnu a naplánuj uložení.
  void _touch() {
    _dirty = true;
    _rev++;
    _debounce?.cancel();
    _debounce = Timer(_debounceDelay, () => unawaited(_persist()));
  }

  Future<void> _load() async {
    // 1) Zapamatovaná volba. Nese jedinou informaci, kterou server neumí:
    //    „rozhodl se vědomě" vs „nerozhodl se vůbec".
    await _loadRememberedChoices();
    // 2) Serverový profil je nadřazený — když tam ruční hodnota JE, volba je
    //    tím pádem „mám ji od lékaře", ať si prefs myslí cokoli.
    try {
      final data = await getIt<ProfileRepository>().getProfile();
      // Úspěšné čtení (i prázdný profil) = víme, co na serveru je → smíme
      // posílat isf_manual/icr. Viz `_profileLoaded`.
      if (!mounted) return;
      setState(() => _profileLoaded = true);
      if (data == null) return;
      setState(() {
        _firstName.text = data['first_name']?.toString() ?? '';
        _lastName.text = data['last_name']?.toString() ?? '';
        if (data['weight_kg'] != null) {
          _weight.text = (data['weight_kg'] as num).toString();
        }
        if (data['height_cm'] != null) {
          _height.text = (data['height_cm'] as num).toString();
        }
        if (data['diabetes_onset_date'] != null) {
          _onsetDate = DateTime.tryParse(data['diabetes_onset_date'] as String);
        }
        if (data['isf_manual'] != null) {
          _isfChoice = _ValueChoice.fromDoctor;
          // 🔢 N10: předvyplnění s čárkou podle jazyka; pole čte čárku
          // i tečku (`_platnaHodnota`) ⇒ hodnota beze změny.
          _isf.text = _predvyplnCislo((data['isf_manual'] as num).toDouble());
        }
        if (data['icr'] != null) {
          _icrChoice = _ValueChoice.fromDoctor;
          _icr.text = _predvyplnCislo((data['icr'] as num).toDouble());
        }
      });
    } catch (e) {
      debugPrint('[WizardProfil] prefill selhal: $e');
    }
  }

  Future<void> _loadRememberedChoices() async {
    try {
      final prefs = await SharedPreferences.getInstance();
      final isf = _choiceFromName(prefs.getString(_prefIsfChoice));
      final icr = _choiceFromName(prefs.getString(_prefIcrChoice));
      final ack = prefs.getBool(_prefIcrAck) ?? false;
      if (!mounted) return;
      setState(() {
        _isfChoice = isf;
        _icrChoice = icr;
        _icrAck = ack;
      });
    } catch (e) {
      // Nedostupné prefs = zůstane „nerozhodnuto", což je bezpečná strana:
      // zeptáme se znovu, místo abychom si vymysleli souhlas s automatem.
      debugPrint('[WizardProfil] volba z prefs se nenačetla: $e');
    }
  }

  static _ValueChoice _choiceFromName(String? name) {
    for (final c in _ValueChoice.values) {
      if (c.name == name) return c;
    }
    return _ValueChoice.undecided;
  }

  Future<void> _rememberChoice(String key, _ValueChoice choice) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setString(key, choice.name);
    } catch (e) {
      debugPrint('[WizardProfil] volba se neuložila: $e');
    }
  }

  /// ⭐ Přepnutí potvrzení. Stav se drží v paměti (brána čte JEHO), zápis do
  /// prefs je jen pro návrat na krok — ⛔ a jeho selhání nesmí potvrzení
  /// „odškrtnout": člověk ho právě udělal.
  void _setIcrAck(bool value) {
    setState(() => _icrAck = value);
    unawaited(_rememberAck(value));
  }

  Future<void> _rememberAck(bool value) async {
    try {
      final prefs = await SharedPreferences.getInstance();
      await prefs.setBool(_prefIcrAck, value);
    } catch (e) {
      debugPrint('[WizardProfil] potvrzení ICR se neuložilo: $e');
    }
  }

  /// ICR nebo ISF má co zapsat (volba „mám od lékaře“ / „teď nemám“).
  bool get _needsClinicalWrite =>
      _icrChoice != _ValueChoice.undecided ||
      _isfChoice != _ValueChoice.undecided;

  /// ⭐ W02 (Q2l ✅): profil se na začátku nenačetl, ale je co zapsat do
  /// ICR/ISF ⇒ zkus ho načíst ZNOVU těsně před zápisem. Bez toho by se
  /// ICR/ISF tiše neposlalo a přesto by svítilo „Uloženo“.
  /// ⛔ Ochrana lékařovy hodnoty zůstává: dokud profil neznáme,
  /// `isf_manual`/`icr` se do zápisu nedávají (`null` by je smazal).
  Future<void> _reloadProfileForWrite() async {
    try {
      final data = await getIt<ProfileRepository>().getProfile();
      // Krok zmizel ⇒ volby nejde sladit s profilem ⇒ radši dál „neznáme"
      // (⛔ `null` nesmí smazat lékařovu hodnotu).
      if (!mounted) return;
      setState(() {
        _profileLoaded = true;
        _mergeLateProfile(data);
      });
    } catch (e) {
      debugPrint('[WizardProfil] opakované načtení profilu selhalo: $e');
    }
  }

  /// Pozdě načtený profil: stejné pravidlo jako prefill v [_load] — ruční
  /// hodnota na serveru ⇒ volba „mám od lékaře“ — ale ⛔ jen tam, kde
  /// uživatel sám hodnotu nezadal (jeho viditelné číslo má přednost, Q2l).
  /// Jinak by „teď nemám“ poslalo `null` a smazalo lékařovu hodnotu,
  /// kterou uživatel nikdy neviděl.
  ///
  /// 🔴 V2a-OPRAVY (revize V2a, nález 2): „mám od lékaře“ s PRÁZDNÝM (nebo
  /// nečíselným) polem není „uživatel hodnotu zadal“ ⇒ i tam se převezme
  /// serverová hodnota (uživatel ji pak vidí v poli). Dřív se sloučení
  /// přeskočilo a z prázdného pole odešlo `icr: null` ⇒ smazalo lékařovu
  /// hodnotu, kterou uživatel nikdy neviděl.
  void _mergeLateProfile(Map<String, dynamic>? data) {
    if (data == null) return;
    final isf = data['isf_manual'];
    if (isf is num &&
        (_isfChoice != _ValueChoice.fromDoctor ||
            _platnaHodnota(_isf.text) == null)) {
      _isfChoice = _ValueChoice.fromDoctor;
      _isf.text = _predvyplnCislo(isf.toDouble());
    }
    final icr = data['icr'];
    if (icr is num &&
        (_icrChoice != _ValueChoice.fromDoctor ||
            _platnaHodnota(_icr.text) == null)) {
      _icrChoice = _ValueChoice.fromDoctor;
      _icr.text = _predvyplnCislo(icr.toDouble());
    }
  }

  /// 🔢 RUN5-NAL N10 (31. 10. 2026): text předvyplněného čísla — stejné
  /// zaokrouhlení jako dřív (1 místo), jen čárka v cs / sk. ⛔ Hodnota se
  /// nemění: pole čte čárku i tečku ([_platnaHodnota]).
  String _predvyplnCislo(double v) => mmolText(
        v,
        Localizations.maybeLocaleOf(context)?.languageCode ?? 'en',
      );

  /// Kladné konečné číslo z pole (čárka i tečka), jinak `null`.
  static double? _platnaHodnota(String text) {
    final cislo = double.tryParse(text.trim().replaceAll(',', '.'));
    if (cislo == null || !cislo.isFinite || cislo <= 0) return null;
    return cislo;
  }

  Future<void> _persist() async {
    _debounce?.cancel();
    // W01: jeden request v letu. Změna během letu zvedne [_rev] a smyčka
    // níž ji po návratu dopošle — tady se nic nezahazuje.
    if (_inFlight) return;
    if (!_dirty) return;
    _inFlight = true;
    try {
      while (true) {
        _debounce?.cancel();
        if (!_profileLoaded && _needsClinicalWrite) {
          await _reloadProfileForWrite();
        }
        final rev = _rev;
        final fields = _pendingFields();
        final clinicalSkipped = !_profileLoaded && _needsClinicalWrite;
        if (mounted) setState(() => _saveState = _SaveState.saving);
        try {
          await getIt<ProfileRepository>().updateProfile(fields);
        } catch (e) {
          // `_dirty` zůstává — další pokus (odchod z kroku, „Zkusit znovu")
          // data pošle znovu.
          debugPrint('[WizardProfil] uložení selhalo: $e');
          if (mounted) setState(() => _saveState = _SaveState.failed);
          return;
        }
        // ⭐ W01: mezitím uživatel psal dál ⇒ odešla STARÁ revize. Pošli
        // hned tu, kterou vidí; „Uloženo“ až po ní.
        if (_rev != rev) continue;
        if (clinicalSkipped) {
          // ⭐ W02: pravdivě — ICR/ISF NEuloženo. `_dirty` zůstává, ať ho
          // „Zkusit znovu“ i odchod z kroku pošlou znovu.
          if (mounted) setState(() => _saveState = _SaveState.partial);
          return;
        }
        _dirty = false;
        if (mounted) setState(() => _saveState = _SaveState.saved);
        return;
      }
    } finally {
      _inFlight = false;
    }
  }

  @override
  void dispose() {
    _debounce?.cancel();
    _odhlasBranu();
    WidgetsBinding.instance.removeObserver(this);
    // Poslední zápis při odchodu z kroku. Widget už mizí, takže výsledek nemá
    // kdo zobrazit — proto je to fire-and-forget; interaktivní zpětnou vazbu
    // dává debounce výše, dokud je krok na obrazovce.
    if (_dirty && getIt.isRegistered<ProfileRepository>()) {
      unawaited(
        getIt<ProfileRepository>().updateProfile(_pendingFields()).then(
          (_) {},
          onError: (Object e) =>
              debugPrint('[WizardProfil] závěrečné uložení selhalo: $e'),
        ),
      );
    }
    _firstName.dispose();
    _lastName.dispose();
    _weight.dispose();
    _height.dispose();
    _isf.dispose();
    _icr.dispose();
    super.dispose();
  }

  /// Hodnoty z formuláře pro zápis (sdílí `_persist` i `dispose`).
  Map<String, dynamic> _pendingFields() {
    final fields = <String, dynamic>{};
    final first = _firstName.text.trim();
    final last = _lastName.text.trim();
    if (first.isNotEmpty) fields['first_name'] = first;
    if (last.isNotEmpty) fields['last_name'] = last;
    final w = double.tryParse(_weight.text.replaceAll(',', '.'));
    if (w != null) fields['weight_kg'] = w;
    final h = double.tryParse(_height.text.replaceAll(',', '.'));
    if (h != null) fields['height_cm'] = h;
    if (_onsetDate != null) {
      fields['diabetes_onset_date'] =
          _onsetDate!.toIso8601String().split('T').first;
    }
    // `null` = „žádná ruční hodnota" a zároveň MAŽE ruční hodnotu na serveru —
    // proto jen když víme, co v profilu je (viz `_profileLoaded`).
    // ⛔ `undecided` klíč NEPOSÍLÁ vůbec: „nerozhodl jsem se" není totéž co
    // „smaž mi, co tam je".
    if (_profileLoaded) {
      _putValue(fields, 'isf_manual', _isfChoice, _isf);
      _putValue(fields, 'icr', _icrChoice, _icr);
    }
    return fields;
  }

  static void _putValue(
    Map<String, dynamic> fields,
    String key,
    _ValueChoice choice,
    TextEditingController controller,
  ) {
    if (choice == _ValueChoice.undecided) return; // klíč se neposílá
    if (choice == _ValueChoice.notNow) {
      fields[key] = null;
      return;
    }
    // „Mám ji od lékaře" — ⛔ nikdy se nedosazuje náhradní číslo; cizí
    // hodnota je horší než žádná.
    // 🔴 V2a-OPRAVY (Q2l): prázdné / rozepsané / nesmyslné pole = klíč se
    // NEPOSÍLÁ. Dřív odešlo `null` ⇒ server smazal lékařovu hodnotu, kterou
    // uživatel neviděl. Smazat ruční hodnotu jde jen vědomou volbou
    // „teď ji nemám" (výš).
    final hodnota = _platnaHodnota(controller.text);
    if (hodnota == null) return;
    fields[key] = hodnota;
  }

  Future<void> _pickOnset() async {
    final now = DateTime.now();
    final picked = await showDatePicker(
      context: context,
      initialDate: _onsetDate ?? now,
      firstDate: DateTime(1950),
      lastDate: now,
    );
    if (picked != null) {
      setState(() => _onsetDate = picked);
      _touch();
    }
  }

  @override
  Widget build(BuildContext context) {
    final l10n = AppLocalizations.of(context)!;
    final textTheme = Theme.of(context).textTheme;
    final onset = _onsetDate;
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2ProfileTitle,
          style: textTheme.headlineSmall,
          textAlign: TextAlign.center,
        ),
        const SizedBox(height: 16),
        WizardHowItWorksCard(text: l10n.wizardV2ProfileHow),
        const SizedBox(height: 20),
        // Jméno — jediné, k čemu ho appka používá, je report pro lékaře.
        TextField(
          controller: _firstName,
          textCapitalization: TextCapitalization.words,
          decoration: InputDecoration(
            labelText: l10n.wizardV2ProfileFirstName,
            border: const OutlineInputBorder(),
          ),
          onChanged: (_) => _touch(),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _lastName,
          textCapitalization: TextCapitalization.words,
          decoration: InputDecoration(
            labelText: l10n.wizardV2ProfileLastName,
            border: const OutlineInputBorder(),
          ),
          onChanged: (_) => _touch(),
        ),
        const SizedBox(height: 4),
        Text(l10n.wizardV2ProfileNameHow, style: textTheme.bodySmall),
        const SizedBox(height: 16),
        TextField(
          controller: _weight,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(
            labelText: l10n.wizardV2ProfileWeight,
            border: const OutlineInputBorder(),
          ),
          onChanged: (_) => _touch(),
        ),
        const SizedBox(height: 12),
        TextField(
          controller: _height,
          keyboardType: const TextInputType.numberWithOptions(decimal: true),
          decoration: InputDecoration(
            labelText: l10n.wizardV2ProfileHeight,
            border: const OutlineInputBorder(),
          ),
          onChanged: (_) => _touch(),
        ),
        const SizedBox(height: 12),
        OutlinedButton.icon(
          onPressed: _pickOnset,
          icon: const Icon(Icons.event),
          label: Text(
            onset == null
                ? l10n.wizardV2ProfileOnset
                : '${l10n.wizardV2ProfileOnset}: '
                    '${onset.year}-${onset.month.toString().padLeft(2, '0')}-'
                    '${onset.day.toString().padLeft(2, '0')}',
          ),
        ),
        const SizedBox(height: 20),
        // ── ICR je PRVNÍ ze dvou schválně: bez něj kalkulačka nespočítá NIC,
        //    kdežto bez ISF „jen" nepřipočítá korekci. Nejdůležitější věc
        //    nesmí být až pod přeskočitelnou nápovědou.
        _valueSection(
          context: context,
          keyPrefix: 'icr',
          sectionTitle: l10n.wizardV2ProfileIcrSection,
          choice: _icrChoice,
          onChoice: (c) {
            setState(() => _icrChoice = c);
            unawaited(_rememberChoice(_prefIcrChoice, c));
            _touch();
          },
          haveLabel: l10n.wizardV2ProfileValueHave,
          notNowLabel: l10n.wizardV2ProfileValueNotNow,
          fieldLabel: l10n.wizardV2ProfileIcr,
          controller: _icr,
          choosePrompt: l10n.wizardV2ProfileIcrChoose,
          noValueNote: l10n.wizardV2ProfileIcrNoValue,
          helpTitle: l10n.wizardV2ProfileIcrHelpTitle,
          helpBody: l10n.wizardV2ProfileIcrHelpBody,
          // ⭐ Potvrzení má JEN ICR — viz doc u `ProfileStep`.
          ackLabel: l10n.wizardV2ProfileIcrAck,
          ackValue: _icrAck,
          onAck: _setIcrAck,
        ),
        const SizedBox(height: 16),
        _valueSection(
          context: context,
          keyPrefix: 'isf',
          sectionTitle: l10n.wizardV2ProfileIsfSection,
          choice: _isfChoice,
          onChoice: (c) {
            setState(() => _isfChoice = c);
            unawaited(_rememberChoice(_prefIsfChoice, c));
            _touch();
          },
          haveLabel: l10n.wizardV2ProfileValueHave,
          notNowLabel: l10n.wizardV2ProfileValueNotNow,
          fieldLabel: l10n.wizardV2ProfileIsf,
          controller: _isf,
          choosePrompt: l10n.wizardV2ProfileIsfChoose,
          noValueNote: l10n.wizardV2ProfileIsfNoValue,
          helpTitle: l10n.wizardV2ProfileIsfHelpTitle,
          helpBody: l10n.wizardV2ProfileIsfHelpBody,
        ),
        const SizedBox(height: 12),
        _saveIndicator(context, l10n),
        const SizedBox(height: 8),
        Text(
          l10n.wizardV2ProfileOptional,
          style: textTheme.bodySmall,
        ),
      ],
    );
  }

  /// Jedna klinická hodnota (ISF / ICR): nadpis, dvě volby, pole a **následek**.
  ///
  /// ⛔ Žádná volba není předvybraná. Dokud si uživatel nevybere, je vidět
  /// neutrální „nevíme" pobídka — ne tichý souhlas s automatem.
  ///
  /// ⭐ [ackLabel] / [onAck] (22. 9. 2026) zapnou **vědomé potvrzení** pod
  /// volbou „teď ji nemám". ⚠️ Předává ho JEN ICR — u ISF by to byl další
  /// klik navíc bez odpovídající sázky (viz doc u [ProfileStep]).
  Widget _valueSection({
    required BuildContext context,
    required String keyPrefix,
    required String sectionTitle,
    required _ValueChoice choice,
    required ValueChanged<_ValueChoice> onChoice,
    required String haveLabel,
    required String notNowLabel,
    required String fieldLabel,
    required TextEditingController controller,
    required String choosePrompt,
    required String noValueNote,
    required String helpTitle,
    required String helpBody,
    String? ackLabel,
    bool ackValue = false,
    ValueChanged<bool>? onAck,
  }) {
    final theme = Theme.of(context);
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        Text(
          sectionTitle,
          style: theme.textTheme.titleSmall?.copyWith(
            fontWeight: FontWeight.w700,
          ),
        ),
        // Záměrně ListTile + ikona místo RadioListTile — stejný důvod jako
        // v `sensor_session_card.dart`: jednodušší API, které se nemění mezi
        // verzemi Flutteru, ať build nestojí na deprecacích.
        _choiceTile(
          context: context,
          tileKey: Key('wizard_profile_${keyPrefix}_have'),
          label: haveLabel,
          selected: choice == _ValueChoice.fromDoctor,
          onTap: () => onChoice(_ValueChoice.fromDoctor),
        ),
        if (choice == _ValueChoice.fromDoctor)
          Padding(
            padding: const EdgeInsets.only(left: 40, bottom: 8),
            child: TextField(
              key: Key('wizard_profile_$keyPrefix'),
              controller: controller,
              keyboardType:
                  const TextInputType.numberWithOptions(decimal: true),
              decoration: InputDecoration(
                labelText: fieldLabel,
                border: const OutlineInputBorder(),
              ),
              onChanged: (_) => _touch(),
            ),
          ),
        _choiceTile(
          context: context,
          tileKey: Key('wizard_profile_${keyPrefix}_not_now'),
          label: notNowLabel,
          selected: choice == _ValueChoice.notNow,
          onTap: () => onChoice(_ValueChoice.notNow),
        ),
        // „Nevíme" (nerozhodnuto) vs „víme problém" (vědomě zvoleno bez
        // hodnoty). Obojí říká NAHLAS, co to znamená pro kalkulačku.
        if (choice == _ValueChoice.undecided)
          _noteBox(
            context: context,
            noteKey: Key('wizard_profile_${keyPrefix}_choose'),
            icon: Icons.help_outline,
            color: theme.colorScheme.onSurfaceVariant,
            text: choosePrompt,
          ),
        if (choice == _ValueChoice.notNow)
          _noteBox(
            context: context,
            noteKey: Key('wizard_profile_${keyPrefix}_no_value'),
            icon: Icons.info_outline,
            color: theme.colorScheme.error,
            text: noValueNote,
          ),
        // 🔴 VĚDOMÉ POTVRZENÍ (22. 9. 2026). ⭐ Až sem, pod následek —
        // zaškrtnout se dá jen to, co je nad tím napsané.
        //
        // ⛔ Ukazuje se JEN u „teď ji nemám": u vyplněné hodnoty není co
        // potvrzovat a u nerozhodnutého stavu by to byla třetí možnost,
        // která se tváří jako volba.
        if (ackLabel != null && onAck != null && choice == _ValueChoice.notNow)
          CheckboxListTile(
            key: Key('wizard_profile_${keyPrefix}_ack'),
            value: ackValue,
            // `?? false` — tříhodnotový checkbox tu není, `null` znamená
            // „odškrtnuto".
            onChanged: (v) => onAck(v ?? false),
            title: Text(ackLabel, style: theme.textTheme.bodyMedium),
            controlAffinity: ListTileControlAffinity.leading,
            contentPadding: EdgeInsets.zero,
            dense: true,
          ),
        // Zkratky bez opory byly nález analýzy — nápověda je tu proto vždy,
        // ne až po zapnutí ručního režimu.
        WizardLearnMore(title: helpTitle, body: helpBody),
      ],
    );
  }

  Widget _choiceTile({
    required BuildContext context,
    required Key tileKey,
    required String label,
    required bool selected,
    required VoidCallback onTap,
  }) {
    return ListTile(
      key: tileKey,
      contentPadding: EdgeInsets.zero,
      dense: true,
      leading: Icon(
        selected ? Icons.radio_button_checked : Icons.radio_button_unchecked,
        color: selected
            ? Theme.of(context).colorScheme.primary
            : Theme.of(context).colorScheme.onSurfaceVariant,
      ),
      title: Text(label, style: Theme.of(context).textTheme.bodyMedium),
      onTap: onTap,
    );
  }

  Widget _noteBox({
    required BuildContext context,
    required Key noteKey,
    required IconData icon,
    required Color color,
    required String text,
  }) {
    final theme = Theme.of(context);
    return Container(
      key: noteKey,
      margin: const EdgeInsets.only(top: 4, bottom: 4),
      padding: const EdgeInsets.all(12),
      decoration: BoxDecoration(
        color: theme.colorScheme.surfaceContainerHighest,
        borderRadius: BorderRadius.circular(12),
      ),
      child: Row(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Icon(icon, size: 18, color: color),
          const SizedBox(width: 8),
          Expanded(
            child: Text(text, style: theme.textTheme.bodySmall),
          ),
        ],
      ),
    );
  }

  /// Stav ukládání. Selhání se NESMÍ ztratit v logu — uživatel ho musí vidět
  /// a musí mít co zmáčknout.
  Widget _saveIndicator(BuildContext context, AppLocalizations l10n) {
    final scheme = Theme.of(context).colorScheme;
    final small = Theme.of(context).textTheme.bodySmall;
    switch (_saveState) {
      case _SaveState.idle:
        return const SizedBox.shrink();
      case _SaveState.saving:
        return Row(
          children: [
            const SizedBox(
              width: 14,
              height: 14,
              child: CircularProgressIndicator(strokeWidth: 2),
            ),
            const SizedBox(width: 8),
            Text(l10n.wizardV2ProfileSaving, style: small),
          ],
        );
      case _SaveState.saved:
        return Row(
          children: [
            Icon(Icons.check_circle, size: 16, color: scheme.primary),
            const SizedBox(width: 8),
            Text(l10n.wizardV2ProfileSaved, style: small),
          ],
        );
      case _SaveState.partial:
        // ⭐ W02 (Q2l): pravda místo „Uloženo“. Průvodce pustí dál (brána
        // čte živý stav), jen s tímhle varováním.
        return Row(
          key: const Key('wizard_profile_save_partial'),
          children: [
            Icon(Icons.warning_amber_rounded, size: 16, color: scheme.error),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                l10n.wizardV2ProfileSavePartial,
                style: small?.copyWith(color: scheme.error),
              ),
            ),
            TextButton(
              onPressed: () => unawaited(_persist()),
              child: Text(l10n.wizardV2ProfileRetry),
            ),
          ],
        );
      case _SaveState.failed:
        return Row(
          children: [
            Icon(Icons.error_outline, size: 16, color: scheme.error),
            const SizedBox(width: 8),
            Expanded(
              child: Text(
                l10n.wizardV2ProfileSaveFailed,
                style: small?.copyWith(color: scheme.error),
              ),
            ),
            TextButton(
              onPressed: () => unawaited(_persist()),
              child: Text(l10n.wizardV2ProfileRetry),
            ),
          ],
        );
    }
  }
}
