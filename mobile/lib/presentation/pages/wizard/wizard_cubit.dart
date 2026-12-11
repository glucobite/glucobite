import 'dart:async';
import 'dart:ui';

import 'package:flutter/foundation.dart';
import 'package:mobile/core/utils/l10n_bez_kontextu.dart';
import 'package:flutter_bloc/flutter_bloc.dart';
import 'package:shared_preferences/shared_preferences.dart';

import 'package:mobile/core/constants/pref_keys.dart';
import 'package:mobile/core/services/account_scope.dart'; // VINT-01
import 'package:mobile/core/services/app_settings_notifier.dart';
import 'package:mobile/core/services/app_settings_sync_service.dart';
import 'package:mobile/core/services/background_cgm_service.dart';
import 'package:mobile/core/services/libre_link_up_service.dart';
import 'package:mobile/core/services/pen_config_sync_service.dart'; // M3-003 Vlna D
import 'package:mobile/core/services/user_settings_service.dart';
import 'package:mobile/data/repositories/profile_repository.dart';
import 'package:mobile/presentation/pages/wizard/wizard_state.dart';

/// P1 / INT01 (Q16 B): výběr „koho sledovat“ v průvodci. Dostane seznam lidí
/// z LLU účtu (a `notFound` = zvolený člověk v účtu není, vyber znovu);
/// vrací `patientId`, nebo `null` (zrušeno ⇒ nic se neuloží).
/// UI předá `(p, nf) => showLluPatientChoiceDialog(context, p, notFound: nf)`.
typedef WizardLluPatientChooser = Future<String?> Function(
  List<LluPatientOption> patients,
  bool notFound,
);

class WizardCubit extends Cubit<WizardState> {
  WizardCubit({
    required UserSettingsService settingsService,
    required AppSettingsNotifier appSettingsNotifier,
    required LibreLinkUpService lluService,
    required ProfileRepository profileRepository,
    Future<void> Function()? sendHeartbeatNow,
  })  : _settings = settingsService,
        _appNotifier = appSettingsNotifier,
        _lluService = lluService,
        _profileRepo = profileRepository,
        _sendHeartbeatNow =
            sendHeartbeatNow ?? BackgroundCgmService.sendHeartbeatNow,
        super(const WizardState());

  final UserSettingsService _settings;
  final AppSettingsNotifier _appNotifier;
  final LibreLinkUpService _lluService;
  final ProfileRepository _profileRepo;

  /// Okamžitý provozní tep po dokončení průvodce (viz [completeWizard]).
  /// Injektovatelné kvůli testům — výchozí je
  /// [BackgroundCgmService.sendHeartbeatNow], který nikdy nehází.
  final Future<void> Function() _sendHeartbeatNow;

  /// M3-003 / „wizard předvyplní ze serveru" (2026-07-29):
  /// 1) stáhne serverová nastavení (prahy, sensor_type, pen_type, jednotky) —
  ///    doplní JEN to, co lokálně chybí (nový telefon = chybí vše),
  /// 2) pak teprve načte stav do wizardu → kroky jsou předvyplněné a uživatel
  ///    jen potvrzuje, místo aby vyplňoval znovu.
  /// Fail-open: chyba/offline jen znamená „bez předvyplnění", wizard jede dál.
  /// ⚠️ Citlivé údaje (Dexcom/LLU hesla) se ZE PRINCIPU nepřenášejí (secure
  /// storage je per-zařízení) → ty wizard musí vyžádat interaktivně.
  Future<void> restoreFromServerThenLoad(
    AppSettingsSyncService appSettingsSync, {
    PenConfigSyncService? penConfigSync,
  }) async {
    try {
      await appSettingsSync.pull();
    } catch (e) {
      debugPrint('[Wizard] restore ze serveru selhal (pokračuji): $e');
    }
    // M3-003 Vlna D: obnov konfiguraci per (vč. stavu náplně) — JEN když lokálně
    // žádné pero není (nový telefon). Existující lokální stav se NEPŘEPÍŠE:
    // náplň se odečítá offline z NFC, takže lokál je vždycky živější.
    try {
      if (penConfigSync != null) {
        final restored = await penConfigSync.pullIfEmpty(force: true);
        if (restored > 0) {
          // Pera obnovena → uživatel evidentně NovoPen používá; když lokálně
          // chybí i `pen_type`, doplň ho, ať wizard nenabízí „žádné pero".
          final penType = await _settings.getPenType();
          if (penType.isEmpty || penType == 'none') {
            await _settings.setPenType('novopen6');
          }
        }
      }
    } catch (e) {
      debugPrint('[Wizard] restore per selhal (pokračuji): $e');
    }
    await loadExisting();
  }

  /// Load any previously saved values so re-running wizard is idempotent.
  Future<void> loadExisting() async {
    final lang = await _settings.getLanguage();
    final unit = await _settings.getGlucoseUnit();
    // P-02: storage je kanonicky mmol/L, ale STAV wizardu drží hodnoty v
    // ZOBRAZOVACÍ jednotce (slidery jsou v mg/dL při mg/dL). Při mg/dL převeď
    // mmol/L → mg/dL pro zobrazení; kanonická hodnota zůstává ve storage.
    var lowCanonical = await _settings.getGlucoseTargetLow();
    var highCanonical = await _settings.getGlucoseTargetHigh();
    // M3-003 (2026-07-29): SERVER FALLBACK pro cílové rozmezí. Na novém telefonu
    // je secure storage prázdná → wizard by nabídl DEFAULTY, i když uživatel má
    // cíle dávno nastavené (profil na serveru je drží: target_low/target_high).
    // Vzor převzat z appointment_step. Fail-open (chyba → zůstanou lokální).
    try {
      final profile = await _profileRepo.getProfile();
      final srvLow = (profile?['target_low'] as num?)?.toDouble();
      final srvHigh = (profile?['target_high'] as num?)?.toDouble();
      if (srvLow != null && srvHigh != null && srvHigh > srvLow) {
        lowCanonical = srvLow;
        highCanonical = srvHigh;
        // Zapiš i lokálně, ať to vidí dashboard/alarmy hned (kanonicky mmol/L).
        await _settings.setGlucoseTargetLow(srvLow);
        await _settings.setGlucoseTargetHigh(srvHigh);
      }
    } catch (e) {
      debugPrint('[Wizard] server fallback cílů selhal: $e');
    }
    final low = unit == 'mg/dL'
        ? UserSettingsService.mmolToMgdl(lowCanonical)
        : lowCanonical;
    final high = unit == 'mg/dL'
        ? UserSettingsService.mmolToMgdl(highCanonical)
        : highCanonical;
    final pen = await _settings.getPenType();
    final sensor = await _settings.getSensorType();
    final alertRising = await _settings.getAlertRisingThreshold();
    final alertFalling = await _settings.getAlertFallingThreshold();
    final lluEmail = await _settings.getLluEmail() ?? '';
    final lluLoggedIn = _lluService.isLoggedIn;

    emit(state.copyWith(
      language: lang,
      glucoseUnit: unit,
      glucoseTargetLow: low,
      glucoseTargetHigh: high,
      penType: pen,
      sensorType: sensor,
      alertRisingThreshold: alertRising,
      alertFallingThreshold: alertFalling,
      lluEmail: lluEmail,
      lluStatus: lluLoggedIn ? LluLoginStatus.loggedIn : LluLoginStatus.notLoggedIn,
    ),);
  }

  /// Auto-detect language from system locale.
  void detectLanguage(Locale systemLocale) {
    final code = systemLocale.languageCode;
    if (['cs', 'en', 'sk'].contains(code)) {
      emit(state.copyWith(language: code));
    }
  }

  // ── Navigace kroků: POUZE starý wizard v1 (`wizard_page.dart`) ───────────
  //
  // Wizard v2 (`v2/wizard_v2_page.dart`, dnes výchozí) navigaci NEŘÍDÍ odsud —
  // dělá to `WizardController` (vlastní seznam kroků + perzistovaný progres).
  // `state.currentStep`, `WizardState.totalSteps = 7` ani `v1SkipWizard()`
  // proto ve v2 nic neznamenají. Nemažou se jen proto, že v1 je pořád v kódu
  // jako záloha za `--dart-define=WIZARD_V2=false`.
  //
  // ⚠️ PROČ PREFIX `v1` (2026-08-26): dřív se metody jmenovaly `nextStep` /
  // `previousStep` / `goToStep` / `skipWizard` a vypadaly jako navigace CELÉHO
  // wizardu. Kdo upravoval v2, sahal do nich — a divil se, že se nic neděje.
  // Prefix tu past ruší: z volání je na první pohled vidět, že je to v1.
  // **Až v1 zmizí, smaž i tohle.**

  void v1NextStep() {
    if (!state.isLastStep) {
      emit(state.copyWith(currentStep: state.currentStep + 1));
    }
  }

  void v1PreviousStep() {
    if (!state.isFirstStep) {
      emit(state.copyWith(currentStep: state.currentStep - 1));
    }
  }

  void v1GoToStep(int step) {
    if (step >= 0 && step < WizardState.totalSteps) {
      emit(state.copyWith(currentStep: step));
    }
  }

  // --- Step 1: Language ---

  Future<void> setLanguage(String lang) async {
    emit(state.copyWith(language: lang));
    await _appNotifier.setLocale(lang);
  }

  // --- Step 2: Glucose ---

  /// Přepnutí jednotky (mmol/L ↔ mg/dL).
  ///
  /// 🔁 WST01 (Q2m ✅, 25. 9. 2026): dřív tu cíle SKOČILY na výchozí
  /// (5,0–8,0 mmol ⇒ mg/dL ⇒ zpět = 3,8–7,8). Cíl korekce se tím posunul
  /// z 6,5 na 5,8 a alarm „vysoko“ začal na 7,8 (12 mmol/l, ISF 2: korekce
  /// 3,1 U místo 2,75 U). Majitel: *„Při přepnutí jednotky cíle jen převést.
  /// Výchozí hodnoty vrátí jen tlačítko ‚Obnovit doporučené‘.“*
  /// ⇒ tady se cíle JEN PŘEVEDOU (kanonická mmol/L zůstává stejná);
  /// výchozí vrací jen [restoreRecommendedTargets].
  Future<void> setGlucoseUnit(String unit) async {
    if (unit == state.glucoseUnit) {
      // Tatáž jednotka ⇒ nic nepřevádět (převod tam a zpět by zaokrouhlil).
      await _settings.setGlucoseUnit(unit);
      return;
    }
    final wasMgdl = state.glucoseUnit == 'mg/dL';
    final isMgdl = unit == 'mg/dL';
    // Kanonická mmol/L z AKTUÁLNĚ zobrazených hodnot (P-02: storage = mmol).
    final lowMmol = wasMgdl
        ? UserSettingsService.mgdlToMmol(state.glucoseTargetLow)
        : state.glucoseTargetLow;
    final highMmol = wasMgdl
        ? UserSettingsService.mgdlToMmol(state.glucoseTargetHigh)
        : state.glucoseTargetHigh;
    // Stav drží ZOBRAZOVACÍ jednotku (slidery v mg/dL při mg/dL).
    final displayLow =
        isMgdl ? UserSettingsService.mmolToMgdl(lowMmol) : lowMmol;
    final displayHigh =
        isMgdl ? UserSettingsService.mmolToMgdl(highMmol) : highMmol;
    emit(state.copyWith(
      glucoseUnit: unit,
      glucoseTargetLow: displayLow,
      glucoseTargetHigh: displayHigh,
    ),);
    await _settings.setGlucoseUnit(unit);
    // Do storage jde VŽDY kanonická mmol/L — tatáž hodnota jako před
    // přepnutím (převod jednotky cíl nemění).
    await _settings.setGlucoseTargetLow(lowMmol);
    await _settings.setGlucoseTargetHigh(highMmol);
  }

  /// WST01 (Q2m): „Obnovit doporučené“ — JEDINÁ cesta, kterou se cíle vrátí
  /// na výchozí (v aktuální jednotce). ⚠️ Tlačítko v kroku průvodce
  /// (`target_range_step.dart`) doplní balík, který ten soubor vlastní.
  ///
  /// 🟠 V2a-OPRAVY (revize V2a, nález 3): JEDNA kanonická dvojice pro obě
  /// jednotky — tatáž, kterou dnes dostane nový profil (server
  /// `user_profile.target_low/high` default 3,9/10,0 a
  /// `UserSettingsService.defaultGlucoseTarget*`). V mg/dL je to jen převod
  /// (70/180). Dřív mg/dL vracelo `WizardState.defaultLow/HighMgDl` = 68/140
  /// (= 3,8–7,8 mmol) ⇒ jiný střed korekce i jiný práh „vysoko“ podle jednotky.
  Future<void> restoreRecommendedTargets() async {
    final isMgdl = state.glucoseUnit == 'mg/dL';
    const lowMmol = UserSettingsService.defaultGlucoseTargetLow;
    const highMmol = UserSettingsService.defaultGlucoseTargetHigh;
    final displayLow =
        isMgdl ? UserSettingsService.mmolToMgdl(lowMmol) : lowMmol;
    final displayHigh =
        isMgdl ? UserSettingsService.mmolToMgdl(highMmol) : highMmol;
    emit(state.copyWith(
      glucoseTargetLow: displayLow,
      glucoseTargetHigh: displayHigh,
    ),);
    // P-02: do storage jde VŽDY kanonická mmol/L — v obou jednotkách tatáž.
    await _settings.setGlucoseTargetLow(lowMmol);
    await _settings.setGlucoseTargetHigh(highMmol);
  }

  Future<void> setGlucoseTargetLow(double value) async {
    // [value] je v ZOBRAZOVACÍ jednotce (slider). STAV = zobrazovací jednotka;
    // storage = kanonická mmol/L (P-02).
    emit(state.copyWith(glucoseTargetLow: value));
    await _settings.setGlucoseTargetLow(
      state.glucoseUnit == 'mg/dL'
          ? UserSettingsService.mgdlToMmol(value)
          : value,
    );
  }

  Future<void> setGlucoseTargetHigh(double value) async {
    emit(state.copyWith(glucoseTargetHigh: value));
    await _settings.setGlucoseTargetHigh(
      state.glucoseUnit == 'mg/dL'
          ? UserSettingsService.mgdlToMmol(value)
          : value,
    );
  }

  // --- Step 3: Pen ---

  Future<void> setPenType(String type) async {
    emit(state.copyWith(penType: type));
    await _settings.setPenType(type);
  }

  // --- Step 4: Sensor ---

  Future<void> setSensorType(String type) async {
    emit(state.copyWith(sensorType: type));
    await _settings.setSensorType(type);
  }

  // --- Step 2b: Alert thresholds ---

  Future<void> setAlertRisingThreshold(double value) async {
    emit(state.copyWith(alertRisingThreshold: value));
    await _settings.setAlertRisingThreshold(value);
  }

  Future<void> setAlertFallingThreshold(double value) async {
    emit(state.copyWith(alertFallingThreshold: value));
    await _settings.setAlertFallingThreshold(value);
  }

  // 🗑️ 2026-09-17: setHaWebhookUrl / setInfluxdbUrl / setInfluxdbToken /
  // setNightscoutUrl smazány spolu s krokem „Integrace" wizardu v1.
  // ⭐ Wizard v2 (dnes výchozí) ten krok nikdy neměl.
  // Viz docs/ODSTRANENO-INTEGRACE-HA-INFLUX-NIGHTSCOUT-2026-09-17.md

  // --- Step 5: LibreLinkUp ---

  void setLluEmail(String email) {
    emit(state.copyWith(lluEmail: email));
  }

  void setLluPassword(String password) {
    emit(state.copyWith(lluPassword: password));
  }

  /// Kód v `WizardState.lluError`, který znamená „nevyplněná pole".
  ///
  /// PROČ kód a ne rovnou věta: cubit nemá `BuildContext`, takže se k
  /// `AppLocalizations` nedostane. Text doplní krok wizardu; tady zůstává
  /// jen strojově testovatelný příznak.
  static const String lluMissingCredentials = 'llu_missing_credentials';

  /// Text v `WizardState.lluError`: uživatel výběr člověka zrušil ⇒ nic se
  /// neuložilo (INT01/NEW06). Rovnou věta (ne kód), protože krok průvodce
  /// neznámý kód ukáže doslova. Stejná věta jako v Nastavení (V1-B).
  // Česká výchozí podoba (= ARB cs `lluPatientChoiceCancelledMessage`);
  // do stavu jde text z ARB v jazyce aplikace.
  static const String lluPatientChoiceCancelled =
      'Nic se neuložilo — bez výběru člověka se účet nepřipojí.';

  /// M88: Login to LibreLinkUp from wizard.
  ///
  /// 🔁 V2a-M4 / P1 (INT01 + NEW06, Q16 B, 25. 9. 2026): průvodce jde stejnou
  /// cestou jako Nastavení — [LibreLinkUpService.connectWithResult]. Když účet
  /// sleduje víc lidí, zavolá [choosePatient] (UI ukáže
  /// `showLluPatientChoiceDialog` z `sensor_libre_page.dart`) a připojí JEN
  /// zvoleného člověka. ⛔ E-mail a heslo se uloží až PO výběru člověka —
  /// dřív se ukládaly hned na začátku, ještě před výběrem (proti NEW06:
  /// *bez výběru se nic neukládá*). Zrušení výběru ⇒ nic se neuloží.
  ///
  /// Bez [choosePatient] (starší volající) se u účtu s víc lidmi nic
  /// neuloží ani nepřipojí a v [WizardState.lluError] je hláška služby
  /// („vyber v Senzory → Libre“) — stejně bezpečně jako po V1-B.
  Future<void> lluLogin({WizardLluPatientChooser? choosePatient}) async {
    // P1-1 (2026-08): dřív tu bylo holé `return` — tlačítko po klepnutí mlčky
    // nic neudělalo a uživatel neměl jak zjistit proč.
    if (state.lluEmail.isEmpty || state.lluPassword.isEmpty) {
      emit(state.copyWith(
        lluStatus: LluLoginStatus.error,
        lluError: lluMissingCredentials,
      ),);
      return;
    }

    emit(state.copyWith(lluStatus: LluLoginStatus.loggingIn, lluError: ''));

    // Údaje si drž jen v paměti, dokud není jasné, koho sledovat.
    final email = state.lluEmail;
    final password = state.lluPassword;

    // connectWithResult = login → výběr člověka → poller → push na server
    // (serverová 24/7 záloha, best-effort) — stejně jako Nastavení.
    // ⭐ VINT-01 (Q-C1 A): po změně účtu se údaje ⛔ neuloží.
    final generace = AccountScope.currentGeneration;
    var result = await _lluService.connectWithResult(email, password);
    while (result.needsPatientChoice && choosePatient != null) {
      final chosen = await choosePatient(
        result.patients,
        result.outcome == LluConnectOutcome.patientNotFound,
      );
      if (chosen == null) {
        // ⛔ Zrušeno ⇒ nic se neuložilo (ani údaje, ani člověk).
        emit(state.copyWith(
          lluStatus: LluLoginStatus.error,
          lluError: l10nBezKontextu().lluPatientChoiceCancelledMessage,
        ),);
        return;
      }
      result = await _lluService.connectWithResult(
        email,
        password,
        patientId: chosen,
      );
    }

    if (result.outcome == LluConnectOutcome.accountChanged ||
        !AccountScope.isCurrent(generace)) {
      // ⭐ VINT-01: účet se mezitím změnil ⇒ ⛔ nic neukládat.
      if (!isClosed) {
        emit(state.copyWith(
          lluStatus: LluLoginStatus.error,
          lluError: LibreLinkUpService.chybaZmenaUctu,
        ),);
      }
      return;
    }

    if (result.needsPatientChoice) {
      // Výběr nebyl možný (volající bez dialogu) ⇒ ⛔ nic neukládat.
      emit(state.copyWith(
        lluStatus: LluLoginStatus.error,
        lluError: result.message ?? _lluService.lastError ?? 'Unknown error',
      ),);
      return;
    }

    // Údaje se ukládají jako v Nastavení (V1-B `SettingsCubit.lluLogin`):
    // i při chybě sítě (příští start to zkusí znovu); jen čekání na výběr
    // člověka ukládání zdrží.
    await _settings.setLluEmail(email);
    await _settings.setLluPassword(password);

    if (result.ok) {
      emit(state.copyWith(lluStatus: LluLoginStatus.loggedIn));
      // Poller už běží (connectWithResult); dotáhni historii.
      await _lluService.fetchAndSaveHistory();
      return;
    }

    emit(state.copyWith(
      lluStatus: LluLoginStatus.error,
      lluError: result.message ?? _lluService.lastError ?? 'Unknown error',
    ),);
  }

  // --- Step 7: Finish ---

  Future<void> completeWizard() async {
    emit(state.copyWith(isSaving: true));
    await _settings.setWizardCompleted(true);
    // M102: Save default notification thresholds on wizard complete
    await _saveDefaultNotifThresholds();
    // M217: sync target range to backend (fire-and-forget).
    // P-02: backend validuje cíle jako mmol/L → posílej VŽDY mmol/L (nikdy
    // raw mg/dL, jinak 422). Chybu PUT NEspolkni tiše — zaloguj (offline
    // fallback = kanonická hodnota už je v secure storage, dashboard čte odtud).
    final isMgdl = state.glucoseUnit == 'mg/dL';
    final lowMmol = isMgdl
        ? UserSettingsService.mgdlToMmol(state.glucoseTargetLow)
        : state.glucoseTargetLow;
    final highMmol = isMgdl
        ? UserSettingsService.mgdlToMmol(state.glucoseTargetHigh)
        : state.glucoseTargetHigh;
    _profileRepo
        .updateProfile({
          'target_low': lowMmol,
          'target_high': highMmol,
        })
        .catchError((Object e) {
          debugPrint('[Wizard] profil sync cílů selhal '
              '(mmol/L $lowMmol/$highMmol): $e');
          return <String, dynamic>{};
        });
    // ⭐ 2026-09-21: řekni to dohledu HNED, ne až příštím cyklem.
    //
    // Průvodce právě zapsal přepínače alarmů (`notif_low_enabled`, …), které
    // tep hlásí — do té doby se server o čerstvě nastaveném telefonu dozvěděl
    // až s příštím background cyklem (klidně 30 min), a u prvního externího
    // testera by dohled celou tu dobu tvrdil „alarmy nevíme“. Vědomá akce
    // uživatele = jediný důvod, kdy smí `force` přebít časovou brzdu
    // (viz `MonitorHeartbeatReporter.reportIfDue`).
    // ⚠️ AŽ PO zápisu prahů (`_saveDefaultNotifThresholds` výš), jinak by
    // odešel starý stav. Fire-and-forget: tep nikdy nehází a ⛔ nesmí zdržet
    // odchod z průvodce.
    unawaited(_sendHeartbeatNow());
    emit(state.copyWith(isSaving: false));
  }

  /// M102: Persist notification thresholds so notifications_page
  /// and background_cgm_service read the correct values from SharedPreferences.
  /// M107: Use wizard state values (user-selected) instead of hardcoded defaults.
  ///
  /// AUDIT-FIX 2026-06 #4: Wizard nyní zapisuje do KANONICKÝCH PrefKeys.notif*
  /// klíčů, které reálně čte produkční evaluátor
  /// BackgroundCgmService.checkGlucoseAlarm(). Low/high alarm prahy se berou
  /// z cílového rozsahu zvoleného uživatelem (dříve natvrdo 3.9/10.0, takže
  /// uživatelových např. 7.8 se v produkci ignorovalo).
  Future<void> _saveDefaultNotifThresholds() async {
    final prefs = await SharedPreferences.getInstance();

    // Kanonická jednotka prahů je mmol/L — při mg/dL wizardu převést.
    // P-02: jeden konzistentní faktor přes UserSettingsService (mmol=mg/dL/18).
    double toMmol(double v) =>
        state.glucoseUnit == 'mg/dL' ? UserSettingsService.mgdlToMmol(v) : v;
    final lowMmol =
        double.parse(toMmol(state.glucoseTargetLow).toStringAsFixed(1));
    final highMmol =
        double.parse(toMmol(state.glucoseTargetHigh).toStringAsFixed(1));

    // Enable trend alerts by default, use wizard-selected thresholds
    await prefs.setBool(PrefKeys.notifRisingEnabled, true);
    await prefs.setDouble(
      PrefKeys.notifRisingThreshold, state.alertRisingThreshold,
    );
    await prefs.setBool(PrefKeys.notifFallingEnabled, true);
    await prefs.setDouble(
      PrefKeys.notifFallingThreshold, state.alertFallingThreshold,
    );
    await prefs.setBool(PrefKeys.notifRapidRiseEnabled, true);
    // M103: Renamed slow fall → rapid fall
    await prefs.setBool(PrefKeys.notifRapidFallEnabled, true);
    // AUDIT-FIX 2026-06 #4: rychlostní prahy (mmol/L/min) nejsou ve wizard
    // UI — při opakovaném běhu wizardu nepřepisovat uživatelovu hodnotu,
    // jen doplnit default, pokud chybí.
    //
    // ⭐ 2026-09-02: co průvodce zapíše „za uživatele", označ jako VÝCHOZÍ
    // ZÁSTUPKU ([AppSettingsSyncService.markSeededDefault]). Tyhle tři prahy
    // nejsou nikde v UI průvodce — uživatel je nikdy neviděl, takže to NEMŮŽE
    // být jeho vědomé rozhodnutí. Bez markeru platilo: průvodce zapsal
    // default → `containsKey` je true → `pull()` (`onlyMissing`) je už NIKDY
    // nedoplnil, i kdyby se síť za minutu vrátila. Marker se sám smaže při
    // prvním úspěšném stažení i při první vědomé změně v Nastavení.
    if (!prefs.containsKey(PrefKeys.notifRapidRiseThreshold)) {
      await prefs.setDouble(
        PrefKeys.notifRapidRiseThreshold, PrefKeys.defaultRapidRiseThreshold,
      );
      await AppSettingsSyncService.markSeededDefault(
        prefs, PrefKeys.notifRapidRiseThreshold,
      );
    }
    if (!prefs.containsKey(PrefKeys.notifRapidFallThreshold)) {
      await prefs.setDouble(
        PrefKeys.notifRapidFallThreshold, PrefKeys.defaultRapidFallThreshold,
      );
      await AppSettingsSyncService.markSeededDefault(
        prefs, PrefKeys.notifRapidFallThreshold,
      );
    }

    // Enable low/high + signal loss. Prahy se zapisují přes
    // UserSettingsService, aby zůstaly v sync i legacy secure-storage kopie
    // (alarm_hypo/hyper_threshold zobrazované v Nastavení).
    await prefs.setBool(PrefKeys.notifLowEnabled, true);
    await prefs.setBool(PrefKeys.notifHighEnabled, true);
    await _settings.setAlarmHypoThreshold(lowMmol);
    await _settings.setAlarmHyperThreshold(highMmol);
    await prefs.setBool(PrefKeys.notifSignalLossEnabled, true);
    // ⛔ 2026-09-02 OPRAVA: tenhle zápis byl BEZPODMÍNEČNÝ — každé dokončení
    // průvodce (a jde spustit znovu z Nastavení → „Průvodce nastavením")
    // přepsalo uživatelových třeba 30 minut zpátky na 15, tiše. Komentář
    // o pár řádků výš přitom slibuje pravý opak. Teď stejná ochrana jako
    // u rychlostních prahů: doplň, jen když chybí — a označ jako zástupku.
    if (!prefs.containsKey(PrefKeys.notifSignalLossMinutes)) {
      await prefs.setInt(
        PrefKeys.notifSignalLossMinutes, PrefKeys.defaultSignalLossMinutes,
      );
      await AppSettingsSyncService.markSeededDefault(
        prefs, PrefKeys.notifSignalLossMinutes,
      );
    }

    // Ověření — přečti zpět co bylo uloženo:
    final verify = await SharedPreferences.getInstance();
    debugPrint(
      'WIZARD VERIFY: rising='
      '${verify.getBool(PrefKeys.notifRisingEnabled)}'
      ' threshold=${verify.getDouble(PrefKeys.notifRisingThreshold)}'
      ' (state=${state.alertRisingThreshold})',
    );
    debugPrint(
      'WIZARD VERIFY: falling='
      '${verify.getBool(PrefKeys.notifFallingEnabled)}'
      ' threshold=${verify.getDouble(PrefKeys.notifFallingThreshold)}'
      ' (state=${state.alertFallingThreshold})',
    );
    // AUDIT-FIX 2026-06 #4: ověření low/high alarm prahů
    debugPrint(
      'WIZARD VERIFY: low=${verify.getDouble(PrefKeys.notifLowThreshold)}'
      ' high=${verify.getDouble(PrefKeys.notifHighThreshold)}'
      ' (state=${state.glucoseTargetLow}/${state.glucoseTargetHigh}'
      ' ${state.glucoseUnit})',
    );
  }

  /// Skip wizard — mark completed with whatever defaults are set.
  ///
  /// POZOR: používá JEN wizard v1 (viz prefix `v1`). Ve v2 se dokončuje přes
  /// [completeWizard] — i tlačítko „Dokončit teď" jde tudy, protože
  /// `completeWizard` navíc zapisuje výchozí prahy notifikací. Tahle metoda by
  /// pustila testera do appky BEZ alarmů; ve v2 ji nikdy nevolej.
  Future<void> v1SkipWizard() async {
    emit(state.copyWith(isSaving: true));
    await _settings.setWizardCompleted(true);
    emit(state.copyWith(isSaving: false));
  }
}
