// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Slovak (`sk`).
class AppLocalizationsSk extends AppLocalizations {
  AppLocalizationsSk([String locale = 'sk']) : super(locale);

  @override
  String get appTitle => 'GlucoBite';

  @override
  String get dashboardTitle => 'Prehľad';

  @override
  String get loginTitle => 'Prihlásenie';

  @override
  String get settingsTitle => 'Nastavenia';

  @override
  String get email => 'E-mail';

  @override
  String get password => 'Heslo';

  @override
  String get loginButton => 'Prihlásiť sa';

  @override
  String get wizardV2Disclaimer =>
      '⚕️ GlucoBite je pomocník, nie lekár. O liečbe rozhoduje váš diabetológ.';

  @override
  String get wizardV2WelcomeTitle => 'Vitajte v GlucoBite';

  @override
  String get wizardV2WelcomeHow =>
      'GlucoBite zbiera glykémiu z CGM, inzulín z pera a jedlá — počíta čas v cieli (TIR), aktívny inzulín (IOB) a trendy, a upozorní vás na hypo aj hyper, aj na pozadí a v noci.';

  @override
  String get wizardV2WelcomeDont1 => 'Nenahrádza lekára ani glukomer';

  @override
  String get wizardV2WelcomeDont2 =>
      'Nedávkuje inzulín — čísla sú orientačné, úpravy liečby len s lekárom';

  @override
  String get wizardV2WelcomeIntro =>
      'Nastavenie teraz prejdeme spoločne. Čokoľvek môžete upraviť aj neskôr v Menu.';

  @override
  String get wizardV2CgmTitle => 'Odkiaľ beriete glykémiu?';

  @override
  String get wizardV2CgmHow =>
      'CGM (senzor) meria glykémiu automaticky každú chvíľu. Bez neho appka funguje na ručné zadávanie, ale prídete o alarmy a čas v cieli (TIR).';

  @override
  String get wizardV2CgmLibreSub =>
      'Libre cez LibreLinkUp (potrebuje internet)';

  @override
  String get wizardV2CgmNone => 'Zatiaľ nemám / nastavím neskôr';

  @override
  String get wizardV2CgmNoneSub => 'Pridáte kedykoľvek v Menu → Senzor';

  @override
  String get wizardV2CgmConnectTitle => 'Pripojenie senzora';

  @override
  String get wizardV2CgmConnectHow =>
      'Libre cez LibreLinkUp (potrebuje internet): glykémia prichádza z cloudu LibreLinkUp. Bez internetu nové dáta neprídu — hlavné alarmy preto nechajte zapnuté v aplikácii senzora.';

  @override
  String get wizardV2CgmConnectWarn =>
      'LibreLinkUp potrebuje INÝ e-mail než váš hlavný Libre účet (tip: vy+libre@gmail.com)';

  @override
  String get wizardV2CgmConnectLogin => 'Prihlásiť do LibreLinkUp';

  @override
  String get wizardV2CgmConnectDone => 'LibreLinkUp je pripojený ✓';

  @override
  String get wizardV2CgmConnectFailed =>
      'Prihlásenie zlyhalo. Skontrolujte e-mail a heslo.';

  @override
  String get wizardV2CgmConnectSkip =>
      'Keď budete mať senzor, pripojíte ho v Menu → Senzor. Teraz môžete pokračovať.';

  @override
  String get wizardV2CgmDexcomSub =>
      'Cez Dexcom Share (cloud) — Dexcom ONE / ONE+ / G6 / G7';

  @override
  String get wizardV2CgmDexcomHow =>
      'Dexcom pripojíte rovno tu — cez Dexcom Share. V dlaždici nižšie nájdete aj to, čo musíte mať nastavené v aplikácii Dexcom.';

  @override
  String get wizardV2BatteryWarn =>
      'Bez výnimky z optimalizácie batérie vás systém uspí a zmeškáte nočný hypo alarm';

  @override
  String get wizardV2BatteryAllow => 'Povoliť beh na pozadí';

  @override
  String get wizardV2BatteryGranted => 'Beh na pozadí je povolený ✓';

  @override
  String get wizardV2BatteryTipsTitle => 'Tipy pre konkrétne telefóny';

  @override
  String get wizardV2TargetTitle => 'Cieľové rozmedzie glykémie';

  @override
  String get wizardV2TargetHow =>
      'Cieľ je rozsah, v ktorom chcete byť čo najviac času (TIR). Z neho sa odvodia aj upozornenia na nízku a vysokú glykémiu. Odporúčanie: 3.9–10.0 mmol/L.';

  @override
  String get wizardV2TargetUnit => 'Jednotka';

  @override
  String get wizardV2TargetLow => 'Dolná hranica (cieľ)';

  @override
  String get wizardV2TargetHigh => 'Horná hranica (cieľ)';

  @override
  String get wizardV2TargetWarn =>
      'Nevypínajte hypo alarm. Prahy si vždy potvrďte so svojím lekárom.';

  @override
  String get wizardV2ThresholdsTitle => 'Prahy trendu';

  @override
  String get wizardV2ThresholdsWarn =>
      'Trend prahy sú včasné varovanie, nie náhrada hypo/hyper alarmu.';

  @override
  String get wizardV2PenHow =>
      'S NovoPen 6 appka prečíta dávku cez NFC — stačí priložiť pero po aplikácii. Bez pera zadávate dávky ručne. Podrobné nastavenie (náplň, výmena ihly, dlhý inzulín) nájdete v Menu → Inzulínové perá.';

  @override
  String get wizardV2ProfileTitle => 'Váš profil';

  @override
  String get wizardV2ProfileHow =>
      'Váha, výška a dátum diagnózy spresnia report. ICR a ISF sú hodnoty od vášho diabetológa — bez ICR vám aplikácia nespočíta dávku na jedlo. Všetko doplníte aj neskôr v Menu → Pacientsky profil.';

  @override
  String get wizardV2ProfileWeight => 'Váha (kg)';

  @override
  String get wizardV2ProfileHeight => 'Výška (cm)';

  @override
  String get wizardV2ProfileOnset => 'Dátum diagnózy DM1';

  @override
  String get wizardV2ProfileIsfSection => 'ISF — citlivosť na inzulín';

  @override
  String get wizardV2ProfileIsf => 'ISF ručne (mmol/L na 1 j.)';

  @override
  String get wizardV2ProfileOptional =>
      'Všetko nepovinné — doplníte aj neskôr v Menu → Pacientsky profil.';

  @override
  String get wizardV2SummaryTitle => 'Zhrnutie';

  @override
  String get wizardV2SummaryHow =>
      'Skontrolujte nastavenie. Klepnutím na Hotovo dokončíte onboarding — všetko neskôr zmeníte v Menu.';

  @override
  String get wizardV2SummaryTarget => 'Cieľové rozmedzie';

  @override
  String get wizardV2SummaryThresholds => 'Trend prahy (stúpanie / klesanie)';

  @override
  String get wizardV2SummaryPen => 'Pero';

  @override
  String get wizardV2SummaryManual => 'ručné zadávanie';

  @override
  String get wizardV2ApptTitle => 'Kontrola u lekára';

  @override
  String get wizardV2ApptHow =>
      'Zadajte termín ďalšej kontroly a appka vám ho pripomenie 14 a 2 dni vopred. Nepovinné — pridáte aj neskôr v Menu → Pacientsky profil.';

  @override
  String get wizardV2ApptNone => 'Termín nenastavený';

  @override
  String get wizardV2ApptReminders => 'Pripomenieme 14 a 2 dni vopred';

  @override
  String get wizardV2ApptPick => 'Vybrať termín';

  @override
  String get wizardV2ApptChange => 'Zmeniť termín';

  @override
  String get wizardV2ApptClear => 'Zrušiť termín';

  @override
  String get wizardV2SuppliesTitle => 'Zásoby';

  @override
  String get wizardV2SuppliesHow =>
      'Zadajte, koľko máte senzorov a inzulínu v zásobe. Appka postráži spotrebu a včas upozorní \'dochádza — objednajte\'. Nepovinné, doplníte aj v Menu → Zásoby.';

  @override
  String get wizardV2SuppliesEmpty => 'Zatiaľ žiadne zásoby.';

  @override
  String get wizardV2SuppliesAddSensor => 'Senzory';

  @override
  String get wizardV2SuppliesSensor => 'Senzor';

  @override
  String get wizardV2SuppliesInsulin => 'Inzulín';

  @override
  String get wizardV2BatteryTips =>
      'Xiaomi / Redmi / POCO (MIUI, HyperOS): zapnite Automatické spúšťanie a v Batérii zvoľte „Bez obmedzenia“. Samsung: vypnite „Uspávať nepoužívané aplikácie“ a GlucoBite nedávajte medzi uspané. Huawei / Honor: Spúšťanie aplikácií → spravovať ručne, všetko zapnúť. Oppo / Realme / OnePlus: povoľte Automatické spúšťanie a beh na pozadí, GlucoBite zamknite v posledných aplikáciách. Vivo: povoľte Automatické spúšťanie a vysokú spotrebu na pozadí. Názvy sa líšia podľa verzie systému — presný postup pre váš telefón: dontkillmyapp.com.';

  @override
  String get wizardV2CgmLiveWaiting =>
      'Čakáme na prvú hodnotu zo senzora… Zvyčajne dorazí do piatich minút po pripojení.';

  @override
  String wizardV2CgmLiveSeen(String value, String unit) {
    return '✅ Vidíme vás: $value $unit';
  }

  @override
  String wizardV2CgmLiveAt(String time) {
    return 'namerané o $time';
  }

  @override
  String get wizardV2CgmConnectMissing =>
      'Vyplňte e-mail aj heslo — bez nich sa prihlásiť nedá.';

  @override
  String get wizardV2PermTitle => 'Aby vás aplikácia v noci zobudila';

  @override
  String get wizardV2PermHow =>
      'Alarm zaznie len vtedy, keď aplikácia smie posielať upozornenia a keď ju Android nechá bežať na pozadí. Povoľte prosím oboje.';

  @override
  String get wizardV2PermNotifLabel => 'Upozornenia';

  @override
  String get wizardV2PermNotifGranted => 'Povolené — upozornenia vám prídu';

  @override
  String get wizardV2PermNotifMissing =>
      'Nepovolené — žiadne upozornenie vám nepríde';

  @override
  String get wizardV2PermNotifAllow => 'Povoliť upozornenia';

  @override
  String get wizardV2PermBatteryLabel => 'Beh na pozadí (batéria)';

  @override
  String get wizardV2PermUnknown => 'Stav sa nepodarilo zistiť';

  @override
  String get wizardV2PermOptional =>
      'Pokračovať môžete aj bez povolenia. Na konci sprievodcu vám to pripomenieme.';

  @override
  String get wizardV2DndTitle => 'Aby vás zobudilo aj cez „Nerušiť“';

  @override
  String get wizardV2DndHow =>
      'Keď má telefón zapnutý režim „Nerušiť“ (alebo nočný či spánkový režim), stlmí aj alarm na nízku glykémiu. Aplikácia ho cezeň vie pretlačiť — ale telefón jej to musí raz povoliť.';

  @override
  String get wizardV2DndLabel => 'Nočný alarm aj v režime „Nerušiť“';

  @override
  String get wizardV2DndGranted =>
      'Povolené — nízka glykémia vás zobudí aj pri zapnutom „Nerušiť“';

  @override
  String get wizardV2DndMissing =>
      'Zatiaľ nepovolené — so zapnutým „Nerušiť“ vás telefón v noci nezobudí';

  @override
  String get wizardV2DndAllow => 'Otvoriť nastavenia telefónu';

  @override
  String get wizardV2DndOff =>
      'Máte to vypnuté — pri zapnutom „Nerušiť“ vás nízka glykémia v noci nezobudí';

  @override
  String get wizardV2DndEnable => 'Zapnúť';

  @override
  String get wizardV2DndStepsTitle => 'Čo uvidíte v nastaveniach telefónu';

  @override
  String get wizardV2DndSteps =>
      '1. Otvorí sa systémový zoznam „Prístup k Nerušiť“. 2. Nájdite v ňom GlucoBite. 3. Prepnite ho na zapnuté. 4. Klepnite na Späť — aplikácia si stav sama skontroluje a napíše, ako to dopadlo.';

  @override
  String get wizardV2DndNoScreen =>
      'Tento telefón takú obrazovku sám neotvorí. Nájdite ju ručne: Nastavenia telefónu → Oznámenia → Prístup k Nerušiť → GlucoBite.';

  @override
  String get wizardV2DndOnlyLow =>
      'Cez „Nerušiť“ prejde jedine nízka glykémia. Vysoká glykémia ani pripomienky vás v noci budiť nebudú.';

  @override
  String get wizardV2DndTimingWarn =>
      '⚠️ Povoľte to radšej teraz. Aplikácia si nočný alarm pripraví až vo chvíli, keď povolenie dostane — keď ho udelíte neskôr, môže to chcieť reštart aplikácie.';

  @override
  String get wizardV2TargetAlarmNote =>
      'Z tohto rozmedzia sa rovno nastavia aj alarmy: aplikácia vás upozorní, keď klesnete pod dolnú medzu alebo stúpnete nad hornú. Čím užšie rozmedzie, tým častejšie alarmy.';

  @override
  String get wizardV2ProfileSaved => 'Uložené';

  @override
  String get wizardV2ProfileSaving => 'Ukladám…';

  @override
  String get wizardV2ProfileSaveFailed =>
      'Nepodarilo sa uložiť. Skontrolujte pripojenie.';

  @override
  String get wizardV2ProfileRetry => 'Skúsiť znova';

  @override
  String get wizardV2SummaryChecklist => 'Čo je hotové';

  @override
  String get wizardV2SummaryFix => 'Dorobiť';

  @override
  String wizardV2SummaryCgmOk(String sensor) {
    return '$sensor — pripojené, dáta chodia';
  }

  @override
  String wizardV2SummaryCgmChosenOnly(String sensor) {
    return '$sensor — len zvolené, pripojenie zatiaľ nefunguje';
  }

  @override
  String get wizardV2SummaryCgmNone =>
      'Bez senzora — glykémiu budete zadávať ručne';

  @override
  String get wizardV2SummaryNotifOk => 'Upozornenia sú povolené';

  @override
  String get wizardV2SummaryNotifMissing =>
      'Upozornenia nie sú povolené — žiadne vám nepríde';

  @override
  String get wizardV2SummaryBatteryOk => 'Beh na pozadí je povolený';

  @override
  String get wizardV2SummaryBatteryMissing =>
      'Beh na pozadí nie je povolený — v noci vás systém uspí';

  @override
  String get wizardV2SummaryUnknown => 'Stav sa nepodarilo zistiť';

  @override
  String get wizardV2SummaryIcrOk => 'Kalkulačka dávky: ICR je vyplnené';

  @override
  String get wizardV2SummaryIcrMissing =>
      'ICR chýba — dávku na jedlo aplikácia nespočíta';

  @override
  String get wizardV2SummaryDndOk =>
      'Režim „Nerušiť“: nočný alarm na nízku glykémiu vás zobudí';

  @override
  String get wizardV2SummaryDndMissing =>
      'Režim „Nerušiť“ nočný alarm na nízku glykémiu umlčí';

  @override
  String get wizardV2SummaryWarnHint =>
      'Body s výkričníkom dorobíte tlačidlom „Dorobiť“, alebo kedykoľvek neskôr v Menu.';

  @override
  String get wizardV2SummarySettings => 'Vaše nastavenia';

  @override
  String get wizardV2BackBlocked =>
      'Nastavenie dokončite, je to len pár krokov. Na konci vás tlačidlo Hotovo pustí do aplikácie.';

  @override
  String wizardV2StepCounter(int current, int total) {
    return 'Krok $current z $total';
  }

  @override
  String get wizardV2FinishEarly => 'Dokončiť teraz';

  @override
  String get wizardV2FinishEarlyHint =>
      'Zvyšné kroky sú nepovinné — doladíte ich kedykoľvek v Menu.';

  @override
  String get wizardV2LanguageHow =>
      'Jazyk aplikácie. Kedykoľvek ho zmeníte v Nastaveniach.';

  @override
  String get wizardV2ThresholdsUnitHint =>
      'Prahy sú v tej istej jednotke, akú ste zvolili pri cieľovom rozmedzí.';

  @override
  String get wizardV2ProfileFirstName => 'Meno';

  @override
  String get wizardV2ProfileLastName => 'Priezvisko';

  @override
  String get wizardV2ProfileNameHow =>
      'Meno sa použije len v reporte pre vášho lekára. Nepovinné.';

  @override
  String get wizardV2ProfileIcrSection => 'ICR — pomer inzulín : sacharidy';

  @override
  String get wizardV2ProfileIcr => 'ICR ručne (g sacharidov na 1 j.)';

  @override
  String get wizardV2ProfileValueHave => 'Hodnotu od lekára mám — zadám ju';

  @override
  String get wizardV2ProfileValueNotNow => 'Teraz ju nemám poruke';

  @override
  String get wizardV2ProfileIcrAck =>
      'Rozumiem, že mi aplikácia dávku na jedlo nespočíta.';

  @override
  String get wizardV2ProfileIcrGateChoose =>
      'Pri ICR nemáte vybrané. Zvoľte jednu z možností — buď hodnotu zadajte, alebo potvrďte, že ju zatiaľ nemáte.';

  @override
  String get wizardV2ProfileIcrGateValue =>
      'Zadajte prosím hodnotu ICR, alebo zvoľte možnosť, že ju teraz nemáte poruke.';

  @override
  String get wizardV2ProfileIcrGateAck =>
      'Zaškrtnite prosím potvrdenie, že rozumiete, čo to znamená.';

  @override
  String get wizardV2ProfileIcrChoose =>
      'Vyberte jednu z možností. Kým ICR nezadáte, aplikácia vám dávku na jedlo nespočíta.';

  @override
  String get wizardV2ProfileIcrNoValue =>
      'Rozumiem. Kým ICR nedoplníte, aplikácia vám dávku na jedlo NESPOČÍTA — jedlo si zapíšete a dávku zadáte sami. Žiadnu náhradnú hodnotu za vás nedosadíme; cudzie ICR je horšie než žiadne. Doplníte kedykoľvek v Menu → Pacientsky profil.';

  @override
  String get wizardV2ProfileIsfChoose =>
      'Vyberte jednu z možností. Bez ISF aplikácia nepripočíta korekciu na aktuálnu glykémiu.';

  @override
  String get wizardV2ProfileIsfNoValue =>
      'Rozumiem. Bez ISF aplikácia nepripočíta korekciu na aktuálnu glykémiu; dávka na jedlo sa počíta ďalej. Doplníte kedykoľvek v Menu → Pacientsky profil.';

  @override
  String get wizardV2ProfileIsfHelpTitle => 'Čo je ISF?';

  @override
  String get wizardV2ProfileIsfHelpBody =>
      'ISF (citlivosť na inzulín) hovorí, o koľko klesne glykémia po 1 jednotke inzulínu. Hodnotu má váš diabetológ. Automatický odhad (pravidlo 100 / TDD) potrebuje niekoľko týždňov vašich záznamov — na začiatku ho aplikácia nemá z čoho spočítať.';

  @override
  String get wizardV2ProfileIcrHelpTitle => 'Čo je ICR?';

  @override
  String get wizardV2ProfileIcrHelpBody =>
      'ICR (pomer inzulín : sacharidy) hovorí, koľko gramov sacharidov pokryje 1 jednotka inzulínu. Bez neho nemá aplikácia z čoho spočítať dávku na jedlo. Hodnotu má váš diabetológ. Automatický odhad (pravidlo 500 / TDD) potrebuje niekoľko týždňov vašich záznamov — na začiatku teda dávku na jedlo nespočíta vôbec. Obvyklé hodnoty sú 8 až 15 g na jednotku, ale opíšte tú svoju, nehádajte.';

  @override
  String get wizardV2RescueTitle => 'Čím liečite hypoglykémiu';

  @override
  String get wizardV2RescueHow =>
      'Vyberte, čo pri sebe nosíte na nízku glykémiu. Pri liečbe potom stačia dve klepnutia a aplikácia si zapíše, koľko gramov ste zjedli.';

  @override
  String get wizardV2RescueWarn =>
      'Sacharidy z liečby hypoglykémie NIKDY nevstupujú do odporúčanej dávky — iba sa zaznamenajú.';

  @override
  String get wizardV2RescueOptional =>
      'Nepovinné — doplníte aj neskôr v Menu → Čím liečim hypoglykémiu.';

  @override
  String get wizardV2RescueUnavailable =>
      'Ponuku sa teraz nepodarilo načítať. Položky pridáte kedykoľvek v Menu → Čím liečim hypoglykémiu.';

  @override
  String get wizardV2SensorLifeTitle => 'Životnosť senzoru';

  @override
  String get wizardV2SensorLifeHow =>
      'Potvrďte, kedy ste senzor nasadili a ako dlho vydrží. Aplikácia potom ukáže odpočet a včas pripomenie výmenu.';

  @override
  String get wizardV2SensorLifeStart => 'Nasadené';

  @override
  String get wizardV2SensorLifeDays => 'Životnosť (dni)';

  @override
  String get wizardV2SensorLifeSave => 'Zaznamenať senzor';

  @override
  String get wizardV2SensorLifeSaved => 'Uložené — odpočet beží.';

  @override
  String get wizardV2SensorLifeExisting =>
      'Senzor už máme zaznamenaný a odpočet beží. Znovu ho zadávať nemusíte.';

  @override
  String get wizardV2SensorLifeOptional =>
      'Nepovinné — zadáte aj neskôr na karte senzoru.';

  @override
  String get wizardV2SensorLifeFailed =>
      'Nepodarilo sa uložiť. Skúste to prosím znovu.';

  @override
  String get wizardV2PenSubtypeLabel => 'Aký rýchly inzulín máte v pere?';

  @override
  String get wizardV2PenSubtypeHow =>
      'Fiasp nastupuje rýchlejšie než NovoRapid. Podľa typu aplikácia počíta, koľko inzulínu vám ešte zostáva v tele (IOB).';

  @override
  String get wizardV2PenSubtypeUnset => 'Neurčené';

  @override
  String get wizardV2NextTitle => 'Čo teraz?';

  @override
  String get wizardV2NextHow => 'Hotovo. Tu je, čo sa bude diať ďalej.';

  @override
  String get wizardV2Next1 =>
      'Na prehľade sa do pár minút objaví prvá glykémia zo senzoru.';

  @override
  String get wizardV2Next2 =>
      'Zapíšte prvé jedlo — aplikácia sa z neho učí a rovno spočíta sacharidy.';

  @override
  String get wizardV2Next3 =>
      'Dávky sa načítajú z pera priložením k telefónu, alebo ich zadáte ručne.';

  @override
  String get wizardV2Next4 =>
      'Čokoľvek z tohto sprievodcu doladíte v Menu a sprievodcu možno kedykoľvek spustiť znovu.';

  @override
  String get registerTitle => 'Vytvoriť účet';

  @override
  String get registerDesc =>
      'Zadajte e-mail a heslo. Po vytvorení účtu sa prihlásite a prejdete úvodným nastavením.';

  @override
  String get registerButton => 'Vytvoriť účet';

  @override
  String get registerLink => 'Nemáte účet? Zaregistrujte sa';

  @override
  String get registerHaveAccount => 'Už mám účet – prihlásiť sa';

  @override
  String get registerSuccessTitle => 'Účet je pripravený';

  @override
  String get registerSuccessBody =>
      'Ak je e-mail nový, účet bol vytvorený. Teraz sa prosím prihláste.';

  @override
  String get registerFailed =>
      'Registráciu sa nepodarilo dokončiť. Skúste to znova.';

  @override
  String get registerUnavailable => 'Registrácia zatiaľ nie je dostupná.';

  @override
  String get registerInvalidEmail => 'Zadajte platný e-mail.';

  @override
  String get registerPasswordMinLength => 'Heslo musí mať aspoň 8 znakov.';

  @override
  String get registerPasswordHelper =>
      'Aspoň 8 znakov. Bežné heslá (napr. 12345678 alebo heslo123) server odmietne.';

  @override
  String get passwordConfirm => 'Potvrdenie hesla';

  @override
  String get registerInviteCodeLabel => 'Pozývací kód (štúdia)';

  @override
  String get registerInviteCodeHelper =>
      'Ak máte pozývací kód do štúdie, zadajte ho sem.';

  @override
  String get logoutButton => 'Odhlásiť sa';

  @override
  String get logoutConfirmTitle => 'Naozaj sa odhlásiť?';

  @override
  String get logoutConfirmAlarms =>
      'Prestanú chodiť alarmy na nízku a vysokú glykémiu. Kým sa znova neprihlásite, aplikácia vás neupozorní — ani v noci.';

  @override
  String get logoutConfirmListIntro => 'Ďalej sa stane toto:';

  @override
  String get logoutConfirmBgOff =>
      'Vypne sa sledovanie CGM na pozadí. Po ďalšom prihlásení sa zapne samo.';

  @override
  String get logoutConfirmPhotos =>
      'Fotky pri jedlách v katalógu sa z telefónu zmažú. Tie, ktoré sa už stihli nahrať na server, sa po prihlásení stiahnu späť; fotka odfotená offline a ešte nenahraná sa stratí.';

  @override
  String get logoutConfirmDataStays =>
      'Vaše záznamy (glykémia, dávky, jedlá) v telefóne zostanú.';

  @override
  String get logoutConfirmCgmStays =>
      'Pripojenie k Libre / Dexcomu zostane uložené, nemusíte ho nastavovať znova.';

  @override
  String get logoutConfirmNeedsInternet =>
      'Na opätovné prihlásenie potrebujete internet.';

  @override
  String get logoutConfirmOtherAccount =>
      'Ak sa potom prihlásite INÝM účtom, lokálne dáta toho súčasného sa z telefónu zmažú.';

  @override
  String get language => 'Jazyk';

  @override
  String get darkMode => 'Tmavý režim';

  @override
  String get lightMode => 'Svetlý režim';

  @override
  String get systemMode => 'Systémový';

  @override
  String get noData => 'Zatiaľ žiadne dáta';

  @override
  String get fieldRequired => 'Toto pole je povinné';

  @override
  String get loginFailed => 'Prihlásenie zlyhalo. Skontrolujte údaje.';

  @override
  String get loginServerNedostupny =>
      'Server neodpovedá. Skontrolujte pripojenie k internetu a VPN (napr. Tailscale) a skúste to znova. Heslo je pravdepodobne v poriadku.';

  @override
  String get quickAddTitle => 'Pridať jedlo';

  @override
  String get historyTitle => 'História';

  @override
  String get selectMeal => 'Vyberte jedlo';

  @override
  String get portion => 'Porcia';

  @override
  String get time => 'Čas';

  @override
  String get note => 'Poznámka';

  @override
  String get noteOptional => 'nepovinné...';

  @override
  String get save => 'Uložiť';

  @override
  String get saved => 'Uložené';

  @override
  String get allCategories => 'Všetko';

  @override
  String get favorites => 'Obľúbené';

  @override
  String pendingSync(int count) {
    return '$count čaká';
  }

  @override
  String get mealSaved => 'Jedlo uložené';

  @override
  String get noMealsFound => 'Žiadne jedlá nenájdené';

  @override
  String get searchMeals => 'Vyhľadať jedlo...';

  @override
  String get noHistory => 'Zatiaľ žiadne záznamy';

  @override
  String get duplicateWarning => 'Toto jedlo bolo nedávno pridané';

  @override
  String get syncing => 'Synchronizujem…';

  @override
  String lastSyncAgo(String time) {
    return 'Sync: pred $time';
  }

  @override
  String get lastSyncNever => 'Zatiaľ nesynchronizované';

  @override
  String get currentGlucose => 'Aktuálna glykémia';

  @override
  String get noCgmData => 'Žiadne CGM dáta';

  @override
  String get now => 'Teraz';

  @override
  String get tirInRange => 'V cieli';

  @override
  String get tirBelow => 'Pod';

  @override
  String get tirAbove => 'Nad';

  @override
  String get wizardWelcomeTitle => 'Vitajte v GlucoBite';

  @override
  String get wizardWelcomeSubtitle =>
      'Nastavíme aplikáciu v niekoľkých krokoch.';

  @override
  String get wizardLanguageLabel => 'Vyberte jazyk';

  @override
  String get wizardBack => 'Späť';

  @override
  String get wizardNext => 'Ďalej';

  @override
  String get wizardSkip => 'Preskočiť';

  @override
  String get wizardFinish => 'Hotovo';

  @override
  String get wizardGlucoseTitle => 'Ciele glykémie';

  @override
  String get wizardGlucoseSubtitle => 'Nastavte jednotky a cieľový rozsah.';

  @override
  String get wizardUnitLabel => 'Jednotky';

  @override
  String wizardTargetLow(String value, String unit) {
    return 'Dolná hranica: $value $unit';
  }

  @override
  String wizardTargetHigh(String value, String unit) {
    return 'Horná hranica: $value $unit';
  }

  @override
  String get wizardRangePreview => 'Náhľad cieľového rozsahu';

  @override
  String get wizardPenTitle => 'Inzulínové pero';

  @override
  String get wizardPenSubtitle => 'Vyberte typ inzulínového pera.';

  @override
  String get wizardSensorTitle => 'CGM senzor';

  @override
  String get wizardSensorSubtitle =>
      'Vyberte váš senzor na kontinuálne meranie glukózy.';

  @override
  String get wizardSensorComingSoon => 'Čoskoro k dispozícii';

  @override
  String get wizardSensorNone => 'Nemám senzor';

  @override
  String get wizardSensorNoneDesc => 'Ručné zadanie glykémie';

  @override
  String get wizardDoneTitle => 'Všetko je nastavené!';

  @override
  String get wizardDoneSubtitle => 'Tieto nastavenia môžete kedykoľvek zmeniť.';

  @override
  String get settingsProfileSection => 'Profil';

  @override
  String get settingsGlucoseSection => 'Glykémia';

  @override
  String get settingsPenConfigAdd => 'Pridať pero';

  @override
  String get settingsPenConfigName => 'Názov';

  @override
  String get settingsPenConfigTypeRapid => 'Rýchly (rapid)';

  @override
  String get settingsPenConfigTypeLong => 'Pomalý (bazálny)';

  @override
  String get settingsPenConfigDelete => 'Zmazať';

  @override
  String get settingsPenConfigPenId => 'Pen ID';

  @override
  String get settingsPrivacySection => 'Súkromie';

  @override
  String get settingsTheme => 'Vzhľad';

  @override
  String get settingsBiometricAuth => 'Biometrické prihlásenie';

  @override
  String get settingsBiometricAuthDesc =>
      'Odomknite odtlačkom prsta alebo tvárou';

  @override
  String get settingsRerunWizard => 'Spustiť sprievodcu nastavením';

  @override
  String get debugTitle => 'Vývojár';

  @override
  String get debugAppInfo => 'Informácie o aplikácii';

  @override
  String get debugConfigFlags => 'Konfiguračné príznaky';

  @override
  String get debugSyncSection => 'Synchronizácia';

  @override
  String get debugPendingSync => 'Čakajúce položky sync';

  @override
  String get debugLastSync => 'Posledná úspešná sync';

  @override
  String get debugSyncNow => 'Synchronizovať';

  @override
  String get debugLocalDb => 'Lokálna databáza';

  @override
  String get forgotPasswordLink => 'Zabudli ste heslo?';

  @override
  String get forgotPasswordTitle => 'Obnoviť heslo';

  @override
  String get forgotPasswordDesc =>
      'Zadajte e-mail a zašleme vám odkaz na obnovenie hesla.';

  @override
  String get forgotPasswordSend => 'Odoslať';

  @override
  String get forgotPasswordSent =>
      'Ak e-mail existuje, bol odoslaný odkaz na obnovenie.';

  @override
  String get recentRecords => 'Posledné záznamy';

  @override
  String get insulinAddDose => 'Pridať dávku';

  @override
  String get insulinAmount => 'Množstvo';

  @override
  String get insulinType => 'Typ';

  @override
  String get insulinTypeRapid => 'Rýchly (bolus)';

  @override
  String get insulinTypeLong => 'Pomalý (bazálny)';

  @override
  String get insulinName => 'Názov inzulínu';

  @override
  String get insulinNoData => 'Zatiaľ žiadne dáta o inzulíne';

  @override
  String get insulinDoseSaved => 'Dávka inzulínu uložená';

  @override
  String get aboutSection => 'O aplikácii';

  @override
  String get aboutVersion => 'Verzia';

  @override
  String get aboutNewerVersionAvailable =>
      'Je k dispozícii novšia verzia. Opýtajte sa správcu svojho servera na novú APK.';

  @override
  String aboutNewerVersionDetail(String version) {
    return 'Najnovšia verzia: $version';
  }

  @override
  String newerVersionNoticeTitle(String version) {
    return 'Je k dispozícii verzia $version';
  }

  @override
  String get newerVersionNoticeDownload => 'Stiahnuť';

  @override
  String get newerVersionNoticeDismiss => 'Zavrieť';

  @override
  String p3ServerReleaseNotice(String version) {
    return 'Vyšla nová verzia servera GlucoBite $version. Aktualizáciu robí správca servera.';
  }

  @override
  String get p3ServerReleaseNotes => 'Čo je nové';

  @override
  String get newerVersionNoticeAskAuthor => 'Odkaz na vyžiadanie u autora';

  @override
  String get aboutContact => 'Kontakt';

  @override
  String get aboutPrivacyPolicy => 'Zásady ochrany osobných údajov';

  @override
  String get wizardPenInfoNovoPen6 =>
      'Pridržte pero k telefónu na načítanie dávok. Podporuje NovoPen 6 a NovoPen Echo Plus.';

  @override
  String get debugSyncResult => 'Výsledok sync';

  @override
  String get loginPasswordFallback => 'alebo sa prihláste heslom';

  @override
  String get insulinApplicationTime => 'Čas aplikácie';

  @override
  String get settingsAlertRisingThreshold => 'Upozorniť pri stúpaní na';

  @override
  String get settingsAlertFallingThreshold => 'Upozorniť pri klesaní na';

  @override
  String get settingsDefaultChartRange => 'Predvolený rozsah grafu';

  @override
  String get privacyPolicyText =>
      'Úplné zásady ochrany osobných údajov zverejňuje prevádzkovateľ servera, ku ktorému je aplikácia pripojená. Teraz sa ich nepodarilo načítať — skúste to znova, keď bude spojenie so serverom.\n\nKópiu svojich údajov si môžete kedykoľvek stiahnuť a účet aj s údajmi zmazať v Menu → Nastavenia → Moje údaje a účet.';

  @override
  String get resetPasswordTitle => 'Obnoviť heslo';

  @override
  String get resetPasswordDesc => 'Zadajte nové heslo.';

  @override
  String get resetPasswordNew => 'Nové heslo';

  @override
  String get resetPasswordConfirm => 'Potvrdiť heslo';

  @override
  String get resetPasswordMismatch => 'Heslá sa nezhodujú';

  @override
  String get resetPasswordMinLength => 'Heslo musí mať aspoň 8 znakov.';

  @override
  String get resetPasswordSubmit => 'Nastaviť heslo';

  @override
  String get resetPasswordSuccess =>
      'Heslo bolo úspešne zmenené. Môžete sa prihlásiť.';

  @override
  String get resetPasswordInvalidToken =>
      'Odkaz je neplatný alebo mu vypršala platnosť. Vyžiadajte si prosím nový.';

  @override
  String get resetPasswordFailed =>
      'Heslo sa nepodarilo zmeniť. Skúste to prosím znova.';

  @override
  String get forgotPasswordHaveCode => 'Mám kód';

  @override
  String get resetPasswordCodeDesc =>
      'Zadajte kód na obnovenie hesla (z e-mailu alebo od správcu servera) a nové heslo.';

  @override
  String get resetPasswordCodeLabel => 'Kód na obnovenie hesla';

  @override
  String get resetPasswordCodeHint =>
      'Kód je dlhý – vložte ho zo schránky. Môžete vložiť aj celý odkaz.';

  @override
  String get resetPasswordCodeInvalid =>
      'Kód je neplatný alebo už bol použitý. Skontrolujte ho, prípadne si vyžiadajte nový.';

  @override
  String get resetPasswordCodeExpired =>
      'Platnosť kódu vypršala. Vyžiadajte si nový (e-mailom alebo u správcu servera).';

  @override
  String get mealsCatalogTitle => 'Katalóg jedál';

  @override
  String get mealsCatalogSearch => 'Vyhľadať jedlo…';

  @override
  String get mealsCatalogAdd => 'Pridať jedlo';

  @override
  String get mealsCatalogEdit => 'Upraviť';

  @override
  String get mealsCatalogDelete => 'Vymazať';

  @override
  String get mealsCatalogDeleteTitle => 'Vymazať jedlo';

  @override
  String mealsCatalogDeleteConfirm(String name) {
    return 'Naozaj chcete vymazať \"$name\"?';
  }

  @override
  String get mealRestoreTitle => 'Obnoviť vymazané jedlo?';

  @override
  String mealRestoreBody(String name) {
    return 'Jedlo »$name« ste predtým vymazali. Chcete ho obnoviť?';
  }

  @override
  String get mealRestoreRestore => 'Obnoviť';

  @override
  String get mealRestoreKeepDeleted => 'Nechať vymazané';

  @override
  String get mealsCatalogName => 'Názov jedla';

  @override
  String get mealsCatalogDefaultPortion => 'Predvolená porcia';

  @override
  String get mealsCatalogUnit => 'Jednotka';

  @override
  String get wizardThresholdsExplanation =>
      'Cieľové rozmedzie z predchádzajúceho kroku sleduje, kedy ste nízko alebo vysoko. Prahy trendu upozornia skôr — už keď sa k hranici blížite. Pri predvolenom cieli 3,9–10,0 mmol/L dáva zmysel varovať pri klesaní na 4,5 a pri stúpaní na 6,5.';

  @override
  String get settingsPenConfigColor => 'Farba pera';

  @override
  String get settingsPenColorBlue => 'Modrá';

  @override
  String get settingsPenColorGrey => 'Sivá';

  @override
  String get wizardLluTitle => 'LibreLinkUp pripojenie';

  @override
  String get wizardLluSubtitle =>
      'Libre cez LibreLinkUp (potrebuje internet). Cez LibreLinkUp dostáva GlucoBite glykémiu z cloudu; hlavné alarmy zabezpečuje aplikácia senzora.';

  @override
  String get wizardLluWarning =>
      'LibreLinkUp vyžaduje INÝ email než váš FreeStyle Libre účet.\nTip: Ak máte Gmail, použite:\n  Libre app: vas@gmail.com\n  LibreLinkUp: vas+libre@gmail.com\n  (maily chodia do rovnakej schránky)';

  @override
  String get wizardLluEmail => 'LibreLinkUp email';

  @override
  String get wizardLluPassword => 'LibreLinkUp heslo';

  @override
  String get wizardLluLogin => 'Prihlásiť sa k LibreLinkUp';

  @override
  String get wizardLluStatusNotLoggedIn => 'Neprihlásený';

  @override
  String get wizardLluStatusLoggedIn => 'Prihlásený';

  @override
  String get wizardLluStatusLoggingIn => 'Prihlasujem...';

  @override
  String get wizardLluSkip => 'Preskočiť — nastaviť neskôr';

  @override
  String get wizardLluLoginFailed => 'Prihlásenie zlyhalo';

  @override
  String get dashboardEmptyTitle => 'Žiadne CGM dáta';

  @override
  String get dashboardEmptySubtitle => 'Pripojte CGM zdroj v Menu → Senzor';

  @override
  String get dashboardEmptySetupLlu => 'Nastaviť LibreLinkUp';

  @override
  String get settingsCgmSection => 'CGM pripojenie';

  @override
  String get settingsConnectionMode => 'Režim pripojenia';

  @override
  String get settingsLluCredentials => 'LibreLinkUp prihlásenie';

  @override
  String get settingsLluEmail => 'Email';

  @override
  String get settingsLluPassword => 'Heslo';

  @override
  String get settingsLluLogin => 'Prihlásiť';

  @override
  String get settingsLluLogout => 'Odhlásiť';

  @override
  String get settingsLluConnected => 'Pripojené';

  @override
  String get settingsLluDisconnected => 'Nepripojené';

  @override
  String get cgmSourceLibreApi => 'Libre API';

  @override
  String get cgmSourceBle => 'BLE';

  @override
  String get cgmSourceNfc => 'NFC';

  @override
  String cgmAgo(int minutes) {
    return 'pred $minutes min';
  }

  @override
  String get drawerManualGlucose => 'Zadať glykémiu ručne';

  @override
  String get drawerSensor => 'Senzor';

  @override
  String get drawerInsulinPens => 'Inzulínové perá';

  @override
  String get insulinHistoryToday => 'Dnes';

  @override
  String get insulinHistoryYesterday => 'Včera';

  @override
  String get insulinStatsWeek => 'Týždeň';

  @override
  String get insulinStatsMonth => 'Mesiac';

  @override
  String get insulinStats3Months => '3 mesiace';

  @override
  String get insulinStatsRapidTitle => 'Krátky inzulín';

  @override
  String get insulinStatsLongTitle => 'Pomalý inzulín';

  @override
  String get gmiPoznamkaMaloDat => 'GMI sa počíta od 10 dní s ≥ 70 % dát.';

  @override
  String gmiPoznamkaMaloDatDny(String days) {
    return 'GMI sa počíta od 10 dní s ≥ 70 % dát (teraz $days).';
  }

  @override
  String gmiPoznamkaOrientacni(String percent, String mmolmol) {
    return 'GMI $percent % ($mmolmol mmol/mol) je orientačné — menej ako 14 dní s ≥ 70 % dát.';
  }

  @override
  String gmiPoznamkaOk(String percent, String mmolmol) {
    return 'GMI $percent % ($mmolmol mmol/mol) — odhad HbA1c z CGM; porovnajte s cieľom HbA1c od lekára.';
  }

  @override
  String get insulinStatsAvg => 'Priemer';

  @override
  String get insulinStatsTotal => 'Celkom';

  @override
  String get insulinStatsDay => 'deň';

  @override
  String get insulinStatsPrimeNote =>
      'Dávky označené ako prietok pera sú z výpočtov vylúčené.';

  @override
  String get notificationsTitle => 'Upozornenia';

  @override
  String get nfcScanClose => 'Zavrieť';

  @override
  String get manualGlucoseSaved => 'Glykémia uložená';

  @override
  String get wizardSensorLibre2PlusBle =>
      'Libre cez LibreLinkUp (potrebuje internet)';

  @override
  String get wizardPenNovoPen6Desc => 'NFC chytré pero s pamäťou dávok ✅';

  @override
  String get wizardPenEchoPlusComingSoon => 'Podpora sa pripravuje';

  @override
  String get wizardPenNoneManual => 'Nemám pero / ručné zadávanie';

  @override
  String get wizardPenNoneManualDesc =>
      'Dávky budem zadávať ručne alebo pero nastavím neskôr';

  @override
  String get penAddFirstMessage =>
      'Pred skenovaním dávok je nutné pridať pero v nastaveniach. Aplikácia potrebuje poznať typ inzulínu (rýchly/pomalý) priradený k peru.';

  @override
  String get penAddFirstAction => 'Pridať pero →';

  @override
  String get cancel => 'Zrušiť';

  @override
  String get nfcScanHoldPenExtended =>
      'Pridržte pero k zadnej strane telefónu a držte ho, kým sa dávky nenačítajú.';

  @override
  String get errorGeneric => 'Nastala chyba. Skúste to znova.';

  @override
  String get insulinPensInfo =>
      'Pridajte svoje inzulínové perá. Po pridaní môžete skenovať dávky cez NFC.';

  @override
  String get insulinPensEmpty => 'Žiadne perá nie sú nakonfigurované';

  @override
  String get insulinTypeLabel => 'Typ inzulínu';

  @override
  String get insulinPen => 'Pero';

  @override
  String get sensorSerial => 'Sériové číslo';

  @override
  String get sensorConnectionStatus => 'Stav pripojenia';

  @override
  String get sensorDataSource => 'Zdroj dát';

  @override
  String get sensorNotConnected => 'Nepripojený';

  @override
  String get sensorPollingActive => 'Aktívny';

  @override
  String get sensorPollingStopped => 'Zastavené';

  @override
  String get sensorLifetime => 'Životnosť senzoru';

  @override
  String get sensorActivated => 'Aktivovaný';

  @override
  String get sensorExpires => 'Vyprší';

  @override
  String get sensorCurrentValue => 'Aktuálna hodnota';

  @override
  String get sensorUpdated => 'Aktualizované';

  @override
  String get sensorStatsToday => 'Štatistiky dnes';

  @override
  String get sensorAvg => 'Priemer';

  @override
  String get sensorRefresh => 'Obnoviť dáta';

  @override
  String get notifCgmAlarmsSection => 'Upozornenia z CGM';

  @override
  String get notifHighThreshold => 'Vysoká glykémia';

  @override
  String get notifLowThreshold => 'Nízka glykémia';

  @override
  String get notifSignalLoss => 'Strata signálu';

  @override
  String get notifSignalLossDesc => 'Upozorniť po >15 min bez dát';

  @override
  String get notifBgServiceRunning => '✅ Beží';

  @override
  String get notifBgServiceStopped => '⏹️ Zastavené';

  @override
  String get openSettings => 'Otvoriť nastavenia';

  @override
  String get notifLowGlucose => 'Alarm nízkej glykémie';

  @override
  String get notifLowGlucoseDesc => 'Upozornenie pri poklese pod prah';

  @override
  String get notifHighGlucose => 'Alarm vysokej glykémie';

  @override
  String get notifHighGlucoseDesc => 'Upozornenie pri prekročení prahu';

  @override
  String get notifRising => 'Glykémia nad prahom a stúpa';

  @override
  String get notifRisingDesc => 'Glykémia stúpa';

  @override
  String get notifFalling => 'Glykémia pod prahom a klesá';

  @override
  String get notifFallingDesc => 'Glykémia klesá';

  @override
  String get notifRapidRise => 'Rýchly vzostup';

  @override
  String get notifRapidRiseDesc => 'Glykémia stúpa rýchlo';

  @override
  String get notifThreshold => 'Prah';

  @override
  String get notifDelay => 'Oneskorenie';

  @override
  String get backgroundMonitoring => 'Monitorovanie na pozadí';

  @override
  String get comingSoon => 'Pripravujeme';

  @override
  String get comingSoonDesc =>
      'Táto funkcia bude dostupná v ďalšej verzii GlucoBite.';

  @override
  String get plannedIntegrations => 'Plánujeme napojenie na:';

  @override
  String get notifRisingThreshold => 'Prah stúpania';

  @override
  String get notifFallingThreshold => 'Prah klesania';

  @override
  String get notifRapidRiseThreshold => 'Prah rýchleho vzostupu';

  @override
  String get notifSlowFallThreshold => 'Prah pomalého zostupu';

  @override
  String get notifRapidFall => 'Rýchly pokles';

  @override
  String get notifRapidFallDesc => 'Glykémia rýchlo klesá';

  @override
  String get notifRapidFallThreshold => 'Prah rýchleho poklesu';

  @override
  String get customColor => 'Vlastná';

  @override
  String get selectColor => 'Vybrať farbu';

  @override
  String get settingsBackgroundSection => 'Aplikácia na pozadí';

  @override
  String get addPenWizardTitle => 'Pridať pero';

  @override
  String get addPenStepName => 'Ako chcete pero pomenovať?';

  @override
  String get addPenStepType => 'Aký typ inzulínu pero obsahuje?';

  @override
  String get addPenTypeMixed => 'Zmiešaný';

  @override
  String get addPenTypeMixedDesc => 'Kombinovaný inzulín';

  @override
  String get addPenStepColor => 'Vyberte farbu pera';

  @override
  String get addPenStepScan => 'Naskenujte pero cez NFC';

  @override
  String get addPenStartScan => 'Začať skenovanie';

  @override
  String get addPenScanDone => 'Načítané';

  @override
  String get addPenNewDoses => 'nových dávok';

  @override
  String get addPenScanNoDoses => 'Žiadne nové dávky';

  @override
  String get addPenDuplicateSkipped => 'duplikátov preskočených';

  @override
  String get addPenRetryScan => 'Skúsiť znova';

  @override
  String get addPenBack => 'Späť';

  @override
  String get addPenNext => 'Ďalej';

  @override
  String get addPenSkipScan => 'Preskočiť sken';

  @override
  String get addPenFinish => 'Hotovo';

  @override
  String get iobTitle => 'Aktívny inzulín (IOB)';

  @override
  String get iobDisclaimer => '⚠️ Odhad — iba rýchly inzulín';

  @override
  String get navOverview => 'Prehľad';

  @override
  String get navStatistics => 'Štatistiky';

  @override
  String get navInsulin => 'Inzulín';

  @override
  String get navScan => 'Skenovať';

  @override
  String get navFood => 'Jedlo';

  @override
  String get appointmentReminderTitle => 'Kontrola u lekára';

  @override
  String get appointmentReminder14Body =>
      'O 14 dní máte objednanú kontrolu u lekára.';

  @override
  String get appointmentReminder2Body =>
      'O 2 dni máte objednanú kontrolu u lekára.';

  @override
  String get appointmentCardTitle => 'Najbližšia kontrola';

  @override
  String appointmentInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'o $count dní',
      few: 'o $count dni',
      one: 'o $count deň',
    );
    return '$_temp0';
  }

  @override
  String get appointmentToday => 'Dnes';

  @override
  String get appointmentTomorrow => 'Zajtra';

  @override
  String get appointmentPast => 'Termín už prebehol';

  @override
  String get appointmentSetLabel => 'Termín najbližšej kontroly';

  @override
  String get appointmentClear => 'Zrušiť termín';

  @override
  String get suppliesTitle => 'Zásoby';

  @override
  String get supplyMenuSubtitle => 'Inzulín · senzory';

  @override
  String get supplyInsulin => 'Inzulín';

  @override
  String get supplySensor => 'Senzory';

  @override
  String get supplyAdd => 'Pridať zásobu';

  @override
  String get supplyNewTitle => 'Nová zásoba';

  @override
  String get supplyEditTitle => 'Upraviť zásobu';

  @override
  String get supplyLabel => 'Štítok (voliteľné)';

  @override
  String get supplyLabelHint => 'napr. Fiasp / Libre 2';

  @override
  String get supplyQuantity => 'Počet v zásobe';

  @override
  String get supplyDaysPerSensor => 'Dní na jeden senzor';

  @override
  String get supplyUnitsPerPen => 'IU na jedno pero';

  @override
  String get supplyThresholdSensor => 'Upozorniť pri počte ≤';

  @override
  String get supplyThresholdInsulinDays => 'Upozorniť pri dňoch ≤';

  @override
  String get supplyUsedOne => '−1 · Vymenené';

  @override
  String get supplyDelete => 'Zmazať';

  @override
  String get supplySave => 'Uložiť';

  @override
  String get supplyCancel => 'Zrušiť';

  @override
  String get supplyRunningLow => 'Dochádza';

  @override
  String get supplyEmpty =>
      'Zatiaľ žiadne zásoby. Pridajte inzulín alebo senzory a apka vás upozorní skôr, než dôjdu.';

  @override
  String get supplyLoadError => 'Zásoby sa nepodarilo načítať';

  @override
  String get supplyReserveUnknown => 'Spotreba inzulínu zatiaľ neznáma';

  @override
  String get supplyRemaining => 'Zostáva';

  @override
  String supplySensorsCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count senzorov',
      few: '$count senzory',
      one: '$count senzor',
    );
    return '$_temp0';
  }

  @override
  String supplyLastsApprox(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'vydrží ~$count dní',
      few: 'vydrží ~$count dni',
      one: 'vydrží ~$count deň',
    );
    return '$_temp0';
  }

  @override
  String get supplyLowNotifTitle => 'Dochádzajú zásoby';

  @override
  String supplyLowNotifBody(String label, int count) {
    return 'Dochádza: $label ($count). Objednajte novú zásobu.';
  }

  @override
  String get supplyDashboardTitle => 'Dochádzajú zásoby';

  @override
  String get rescueItemsTitle => 'Čím liečim hypoglykémiu';

  @override
  String get rescueItemsMenuSub => 'Vaša zásoba · gramy · typ cukru';

  @override
  String get rescueEduTitle => 'Prečo práve hroznový cukor?';

  @override
  String get rescueEduBody =>
      'Hroznový cukor (glukóza) ide do krvi rovno. Obyčajný cukor (sacharóza) musí telo najprv rozštiepiť, a preto zaberie neskôr. Keď si môžete vybrať, siahnite po hroznovom cukre.';

  @override
  String get rescueItemsIntro =>
      'Nastavte si, čím hypoglykémiu liečite. Potom ju zaznamenáte dvoma klepnutiami — vy zadáte počet kusov, gramy dopočíta aplikácia.';

  @override
  String get rescueItemsEmpty =>
      'Zatiaľ tu nič nie je. Pridajte, čím hypoglykémiu liečite.';

  @override
  String get rescueSuggestionsLabel => 'Návrhy na pridanie';

  @override
  String get rescueMyItemsLabel => 'Moje položky';

  @override
  String get rescueAddCustom => 'Pridať vlastnú položku';

  @override
  String get rescueItemName => 'Názov';

  @override
  String get rescueItemUnitLabel => 'Názov jedného kusu';

  @override
  String get rescueItemUnitHint => 'kocka · tableta · cukrík · 100 ml';

  @override
  String get rescueItemGrams => 'Sacharidov na jeden kus (g)';

  @override
  String get rescueItemGramsHint => 'odpíšte z obalu';

  @override
  String get rescueItemGramsMissing => 'Doplňte gramáž';

  @override
  String get rescueItemGramsUnverified => 'Overte na obale';

  @override
  String get rescueItemGramsVerify => 'Gramáž overená na obale';

  @override
  String get rescueItemCarbType => 'Typ cukru';

  @override
  String get rescueCarbGlucose => 'Hroznový cukor (glukóza)';

  @override
  String get rescueCarbSucrose => 'Obyčajný cukor (sacharóza)';

  @override
  String get rescueCarbMixed => 'Zmes (med, džús)';

  @override
  String get rescueCarbOther => 'Iné';

  @override
  String get rescueItemIsDefault => 'Predvolené — ponúkne sa prvé';

  @override
  String get rescueItemDefaultBadge => 'predvolené';

  @override
  String get rescueItemDelete => 'Zmazať položku';

  @override
  String rescueItemDeleteConfirm(String name) {
    return 'Zmazať „$name“? Skoršie záznamy liečby zostanú bez zmeny.';
  }

  @override
  String get rescueItemSave => 'Uložiť';

  @override
  String get rescueItemNameRequired => 'Doplňte názov';

  @override
  String rescuePerUnit(String grams, String unit) {
    return '$grams g / $unit';
  }

  @override
  String get rescueGramsUnknown => 'gramáž neuvedená';

  @override
  String get rescueTitle => 'Liečba hypoglykémie';

  @override
  String rescueTitleWithCgm(String value) {
    return 'Liečba hypoglykémie ($value mmol/L)';
  }

  @override
  String get rescueHowMany => 'Koľko kusov?';

  @override
  String get rescueOtherAmount => 'Iný počet';

  @override
  String get rescueOtherTreatment => 'Mimoriadne iná liečba';

  @override
  String get rescueGramsTotal => 'Sacharidov celkovo (g)';

  @override
  String get rescueJustRecord => 'Zaznamenať bez množstva';

  @override
  String get rescueSetupPrompt => 'Nastaviť, čím liečim';

  @override
  String get rescueSaved => 'Liečba zaznamenaná';

  @override
  String get rescueSavedOffline => 'Uložené offline — odošle sa po pripojení';

  @override
  String rescueSaveError(String error) {
    return 'Uloženie zlyhalo: $error';
  }

  @override
  String get rescueTimeLabel => 'Čas';

  @override
  String get rescueNoteLabel => 'Poznámka (nepovinné)';

  @override
  String get rescueNoteHint => 'napr. džús · telo si to vyriešilo samo';

  @override
  String get rescueNoteDialogTitle => 'Poznámka k liečbe';

  @override
  String get rescueNoteSaved => 'Poznámka uložená';

  @override
  String get rescueCancel => 'Zrušiť';

  @override
  String get rescueSave => 'Uložiť';

  @override
  String rescueRecentDisclaimer(int minutes) {
    return 'Pred $minutes min ste liečili hypoglykémiu. Súčasný vzostup môže byť od nej — zvážte, či korekciu naozaj potrebujete. (Aplikácia sama dávku nemení.)';
  }

  @override
  String get pizzaEffectSectionTitle => 'Pizza efekt (druhý vzostup)';

  @override
  String get pizzaEffectIntro =>
      'Viete, že sa po tomto jedle musíte o chvíľu kompenzovať znova? Zadajte to sem a aplikácia vám kontrolu pripomenie. Počet jednotiek tým nezmeníte — ten sa ďalej počíta len z nameraných dát.';

  @override
  String get pizzaEffectSwitch => 'Toto jedlo má druhý vzostup';

  @override
  String get pizzaEffectDelayLabel => 'Za ako dlho po jedle (min)';

  @override
  String get pizzaEffectDelayHint => '20 – 300 min, napríklad 60';

  @override
  String get pizzaEffectSourceDeclared => 'zadali ste vy';

  @override
  String get pizzaEffectSourceDetected => 'namerala aplikácia';

  @override
  String get pizzaEffectSourceBoth => 'vaše zadanie aj meranie';

  @override
  String pizzaEffectAgreement(int measured) {
    return 'Váš odhad sedí — aplikácia v dátach meria ~$measured min.';
  }

  @override
  String pizzaEffectConflictTiming(int declared, int measured) {
    return 'Vy uvádzate $declared min, aplikácia v dátach meria ~$measured min. Platí ďalej vaša hodnota — rozhodnite, čo s tým.';
  }

  @override
  String get pizzaEffectConflictAppSees =>
      'Vy uvádzate, že toto jedlo druhý vzostup nemá, ale aplikácia ho v nameraných dátach vidí. Platí ďalej vaše nastavenie.';

  @override
  String get pizzaEffectConflictAppMisses =>
      'Vy uvádzate druhý vzostup, ale aplikácia ho v nameraných dátach nevidí. Platí ďalej vaše nastavenie.';

  @override
  String get pizzaEffectKeepMine => 'Nechať moje';

  @override
  String get pizzaEffectAcceptMeasured => 'Prijať namerané';

  @override
  String get pizzaEffectDeclaredOnly =>
      'Platí vaše zadanie. Aplikácia zatiaľ nemá dosť dát, aby ho potvrdila.';

  @override
  String pizzaEffectTransparencyPattern(
      int evaluated, int withDose, int needed) {
    return '$evaluated vyhodnotených záznamov, druhá dávka pri $withDose z nich. Na automatické rozpoznanie potrebujem aspoň $needed.';
  }

  @override
  String pizzaEffectTransparencyFewRecords(int evaluated, int minimum) {
    return 'Zatiaľ $evaluated vyhodnotených záznamov. Na automatické rozpoznanie potrebujem aspoň $minimum.';
  }

  @override
  String pizzaEffectTransparencyDetected(String frequency) {
    return 'Rozpoznané z nameraných dát ($frequency).';
  }

  @override
  String get pizzaEffectSaved => 'Uložené';

  @override
  String get pizzaEffectSaveError => 'Nepodarilo sa uložiť. Skúste to znova.';

  @override
  String get pizzaEffectClear => 'Zrušiť moje zadanie';

  @override
  String get pizzaEffectNotSet => 'Nezadané — rozhoduje meranie';

  @override
  String get cgmPriorityIntro =>
      'Keď merajú dva senzory naraz, rozhodnite, ktorej hodnote má aplikácia veriť.';

  @override
  String get cgmPriorityLatestTitle => 'Najaktuálnejšia hodnota';

  @override
  String get cgmPriorityLatestSubtitle =>
      'Platí meranie, ktoré dorazilo ako posledné. Predvolené nastavenie.';

  @override
  String cgmPriorityPreferTitle(String source) {
    return 'Prednosť má $source';
  }

  @override
  String cgmPriorityPreferSubtitle(String source) {
    return 'Zobrazí sa hodnota zo senzora $source, aj keď je o niečo staršia. Keď prestane merať, aplikácia siahne po druhom senzore.';
  }

  @override
  String get cgmPriorityAlarmsNote =>
      'GlucoBite je doplnok. Hlavné alarmy zabezpečuje aplikácia vášho senzora — nechajte ich zapnuté. Alarmy GlucoBite sa riadia rovnakou hodnotou ako obrazovka: pri zvolenej prednosti prioritným senzorom, a keď ten 15 minút nemeria, druhým.';

  @override
  String cgmSourceFellBack(String source) {
    return '$source teraz nemeria — zobrazená hodnota je z druhého senzora.';
  }

  @override
  String cgmSourceDisagreement(String lowerSource, String lowerValue,
      String higherSource, String higherValue) {
    return 'Senzory sa nezhodujú: $lowerSource $lowerValue vs $higherSource $higherValue mmol/L.';
  }

  @override
  String get cgmSourceDisagreementHint =>
      'Rozdiel je väčší, než sa dá vysvetliť bežnou odchýlkou. Pred dávkou si glykémiu radšej overte glukomerom.';

  @override
  String get day1EmptyMealsTitle => 'Katalóg jedál je zatiaľ prázdny';

  @override
  String get day1EmptyMealsBody =>
      'Pridajte si jedlá, ktoré bežne jete. Sacharidy odpíšte z obalu alebo ich vezmite z databázy potravín — aplikácia si ich nedomýšľa.';

  @override
  String get day1EmptyMealsAddOwn => 'Pridať vlastné jedlo';

  @override
  String get day1EmptyMealsSearchDb => 'Hľadať v databáze potravín';

  @override
  String get day1NoSearchMatch =>
      'Hľadanie nič nenašlo. Skúste kratší výraz, alebo si jedlo pridajte.';

  @override
  String get day1EmptyHistoryTitle => 'Denník je zatiaľ prázdny';

  @override
  String get day1EmptyHistoryBody =>
      'Objavia sa tu glykémie, jedlá a dávky inzulínu. Začnite tlačidlom + dole uprostred.';

  @override
  String get day1FoodSearchHint =>
      'Napíšte názov potraviny (aspoň 2 znaky). Hľadá sa v Open Food Facts — sacharidy pochádzajú z obalu výrobku, nie sú to odhady.';

  @override
  String get day1NoCategoriesHint =>
      'Kategórie sa stiahnu pri prvej synchronizácii so serverom. Jedlo sa dá uložiť aj bez kategórie.';

  @override
  String get day1ExportNoDataWarning =>
      'Za zvolené obdobie nie sú žiadne dáta — report by bol prázdny. Nechajte aplikáciu nazbierať aspoň pár dní glykémií, jedál a dávok.';

  @override
  String get day1EmptyPensBody =>
      'Pridajte pero, aby aplikácia strážila náplň a vedela spočítať inzulín na palube. Bez pera sa dávky zadávajú ručne.';

  @override
  String get dataSourcesTitle => 'Moje zdroje dát';

  @override
  String get dataSourcesHelp =>
      'Povedzte nám, ktoré zariadenia používate. Zdroje, ktoré nepoužívate, nestrážime, neupozorňujeme na ne a v prehľadoch sa neukazujú. Zapnúť ich môžete kedykoľvek.';

  @override
  String get dataSourcesLoadError =>
      'Stav zdrojov sa teraz nepodarilo načítať.';

  @override
  String get dataSourcesRetry => 'Skúsiť znova';

  @override
  String get dataSourcesSaveError =>
      'Zmenu sa nepodarilo uložiť. Skúste to prosím znova.';

  @override
  String get dataSourceIntentUse => 'Používam';

  @override
  String get dataSourceIntentPause => 'Dočasne nestrážiť';

  @override
  String get dataSourceIntentDontUse => 'Nepoužívam';

  @override
  String dataSourceStateOk(String ago) {
    return 'Pripojené · dáta chodia ($ago)';
  }

  @override
  String dataSourceStateStale(String date) {
    return 'Pripojené · dáta nechodia od $date';
  }

  @override
  String dataSourceStateNeverArrived(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'Pripojené $days dní, žiadne dáta nedorazili',
      few: 'Pripojené $days dni, žiadne dáta nedorazili',
      one: 'Pripojené $days deň, žiadne dáta nedorazili',
    );
    return '$_temp0';
  }

  @override
  String get dataSourceStatePending => 'Pripojené · čaká na prvé dáta';

  @override
  String get dataSourceStateNotConnected => 'Používate, ale nie je pripojené';

  @override
  String get dataSourceStateNotUsed => 'Nepoužívam';

  @override
  String get dataSourceStatePaused => 'Stráženie pozastavené';

  @override
  String get dataSourceStateUnknown => 'Stav nevieme zistiť';

  @override
  String get dataSourceConnectCta => 'Pripojiť';

  @override
  String get dataSourceHintCta => 'Čo s tým?';

  @override
  String get dataSourceHintOuraOpenApp =>
      'Prsteň Oura je pripojený, ale za sledované obdobie neprišli žiadne dáta — zvyčajne pomôže otvoriť aplikáciu Oura (prsteň nahráva do cloudu až po jej otvorení).';

  @override
  String get dataSourceHintGarminCheckWidget =>
      'Hodinky Garmin sú spárované, ale za sledované obdobie neprišli žiadne dáta — skontrolujte, že na hodinkách beží widget GlucoBite a telefón má pripojenie.';

  @override
  String get dataSourceHintHealthConnectPullRefresh =>
      'Health Connect je zapnutý, ale za sledované obdobie neprišli žiadne dáta — v aplikácii GlucoBite otvorte „Prehľad dát“ a potiahnite nadol.';

  @override
  String dataSourceDontUseConfirmTitle(String label) {
    return 'Prestať strážiť $label?';
  }

  @override
  String get dataSourceDontUseConfirmBody =>
      'Zariadenie zostane pripojené a dáta zostanú. Len ho prestaneme strážiť a nebude v prehľadoch.';

  @override
  String get dataSourceDontUseConfirmOk => 'Prestať strážiť';

  @override
  String get dataSourceDontUseConfirmCancel => 'Zrušiť';

  @override
  String get wizardWearablesTitle => 'Máte hodinky alebo prsteň?';

  @override
  String get wizardWearablesBody =>
      'GlucoBite vie pridať dáta z hodiniek Garmin, prsteňa Oura alebo z Health Connect. Zaškrtnite, čo používate — alebo preskočte, nastavíte to kedykoľvek v Menu → Zdravie & wearables.';

  @override
  String get wizardWearablesNone => 'Nič z toho';

  @override
  String get wizardWearablesSkip => 'Preskočiť';

  @override
  String get wizardWearablesSaveError =>
      'Voľbu sa nepodarilo uložiť, ale môžete pokračovať — nastavíte ju kedykoľvek v Menu → Zdravie & wearables.';

  @override
  String get dataSourceReceivingWhileNotUsed =>
      'Z tohto zdroja chodia dáta, ale máte ho nastavený ako nepoužívaný. Chcete ho zase strážiť?';

  @override
  String dataSourceReceivingWhilePaused(String label) {
    return '$label zase posiela dáta. Chcete obnoviť stráženie?';
  }

  @override
  String get dataSourceReceivingCta => 'Zapnúť';

  @override
  String dataSourceReceivingSince(String ago) {
    return 'Posledné dáta: $ago';
  }

  @override
  String get exportUnusedSourcesTitle =>
      'Zahrnúť dáta zo zariadení, ktoré nepoužívate?';

  @override
  String get exportUnusedSourcesBody =>
      'V tomto období sú dáta zo zariadenia, ktoré máte v aplikácii nastavené ako nepoužívané. Rozhodnite, či ich má vaša lekárka v tejto správe vidieť.';

  @override
  String exportUnusedSourcesItem(String label, int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: '$label — $days dní s dátami',
      few: '$label — $days dni s dátami',
      one: '$label — $days deň s dátami',
    );
    return '$_temp0';
  }

  @override
  String get exportUnusedSourcesNote =>
      'Ak ich vynecháte, bude to v správe poznamenané — lekárka sa tak nedozvie ich obsah, ale bude vedieť, že niečo chýba.';

  @override
  String get exportUnusedSourcesInclude => 'Zahrnúť';

  @override
  String get exportUnusedSourcesExclude => 'Vynechať';

  @override
  String get exportUnusedSourcesHint =>
      'Natrvalo to zmeníte v Menu → Zdravie & wearables. Táto voľba platí len pre túto správu.';

  @override
  String sourceContradictionNotifTitle(String label) {
    return '$label: dáta chodia, ale máte ich vypnuté';
  }

  @override
  String get sourceContradictionNotifBody =>
      'Označili ste zariadenie ako nepoužívané, napriek tomu z neho prichádzajú dáta. Otvorte Zdravie & wearables a rozhodnite, čo s tým.';

  @override
  String get notifSourcesTitle => 'Zdroje dát';

  @override
  String get notifSourcesSubtitle =>
      'Ktoré zdroje strážime a upozorňujeme na ich výpadky, nastavíte v Menu → Zdravie & wearables.';

  @override
  String get cgmTooOldTitle => 'Nemáme aktuálnu glykémiu';

  @override
  String get cgmTooOldWhy =>
      'Číslo neukazujeme — za ten čas sa glykémia mohla úplne zmeniť.';

  @override
  String cgmTooOldLast(String age, String source) {
    return 'Posledná hodnota: $age · $source';
  }

  @override
  String cgmTooOldLastNoSource(String age) {
    return 'Posledná hodnota: $age';
  }

  @override
  String get cgmTooOldUnknownAge => 'Nevieme, aká stará je posledná hodnota.';

  @override
  String get cgmTooOldAction =>
      'Skontrolujte senzor a prihlásenie k službe CGM.';

  @override
  String get cgmTooOldAlarmsNote =>
      'Bez hodnôt zo senzora na nízku ani vysokú glykémiu upozorniť nevieme. Spoľahnite sa na aplikáciu senzora a jej alarmy.';

  @override
  String cgmAgeMinutes(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'pred $count minútami',
      few: 'pred $count minútami',
      one: 'pred $count minútou',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeHours(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'pred $count hodinami',
      few: 'pred $count hodinami',
      one: 'pred $count hodinou',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'pred $count dňami',
      few: 'pred $count dňami',
      one: 'pred $count dňom',
    );
    return '$_temp0';
  }

  @override
  String get myDataTitle => 'Moje údaje a účet';

  @override
  String get myDataSectionExport => 'Export údajov';

  @override
  String get myDataExportZipTitle => 'Stiahnuť všetky moje údaje (ZIP)';

  @override
  String get myDataExportZipSubtitle =>
      'Kompletná kópia: glykémie, dávky, jedlá, merania, fotky jedál aj nahrané lekárske dokumenty.';

  @override
  String get myDataExportJsonTitle => 'Stiahnuť ako JSON (bez fotiek)';

  @override
  String get myDataExportJsonSubtitle =>
      'Jeden textový súbor — na ďalšie spracovanie.';

  @override
  String get myDataExportNote =>
      'Export sa zostavuje na serveri, pri dlhej histórii to môže trvať aj niekoľko minút. Nechajte aplikáciu otvorenú.';

  @override
  String myDataQuarantineNote(String size) {
    return 'Okrem toho leží v telefóne $size starých údajov, ktoré sa nepodarilo otvoriť. Aplikácia ich sama zmaže 30 dní po tom, čo ich odložila — nemusíte s tým robiť nič.';
  }

  @override
  String get myDataSectionAccount => 'Účet';

  @override
  String get myDataDeactivateTileTitle => 'Dočasne deaktivovať účet';

  @override
  String get myDataDeactivateTileSubtitle =>
      'Vratné. Prihlásenie a synchronizácia sa zastavia, údaje zostanú.';

  @override
  String get myDataDeleteTileTitle => 'Nenávratne zmazať účet a všetky údaje';

  @override
  String get myDataDeleteTileSubtitle =>
      'Údaje zmiznú natrvalo. Nedá sa to vrátiť ani obnoviť zo zálohy.';

  @override
  String get myDataExportProgressBuilding => 'Zostavujem export na serveri…';

  @override
  String myDataExportProgressDownloading(String received) {
    return 'Sťahujem… $received MB';
  }

  @override
  String myDataExportProgressDownloadingOf(String received, String total) {
    return 'Sťahujem… $received MB z $total MB';
  }

  @override
  String get myDataExportShareSubject => 'Export mojich údajov z GlucoBite';

  @override
  String myDataExportDone(String size) {
    return 'Export hotový ($size). Uložte si ho niekam natrvalo — súbor v telefóne je len dočasný.';
  }

  @override
  String get myDataExportNotSaved =>
      'Export neuložený — zdieľanie sa zatvorilo bez uloženia. Ak ho chcete mať, spustite export znova.';

  @override
  String myDataExportUnknown(String size) {
    return 'Export pripravený ($size), ale nevieme, či sa uložil — telefón to neoznámil. Overte, že súbor máte.';
  }

  @override
  String myDataExportFailed(String error) {
    return 'Export sa nepodaril: $error';
  }

  @override
  String get myDataDeactivateDialogTitle => 'Dočasne deaktivovať účet?';

  @override
  String get myDataDeactivateDialogBody =>
      'Účet sa uzamkne: nebude sa dať prihlásiť a zastaví sa synchronizácia so serverom. VAŠE ÚDAJE ZOSTANÚ — znova účet sprístupní správca vášho servera.\n\nPozor: prestanú chodiť aj upozornenia, ktoré počíta server (napr. riziko hypoglykémie, nočný vzorec).';

  @override
  String get myDataDeactivateDialogConfirm => 'Deaktivovať';

  @override
  String myDataDeactivateFailed(String error) {
    return 'Deaktivácia sa nepodarila: $error';
  }

  @override
  String get myDataDeleteProgress => 'Mažem účet a všetky údaje…';

  @override
  String myDataDeleteDone(int rows, int files) {
    return 'Účet a všetky údaje boli zmazané ($rows záznamov, $files súborov).';
  }

  @override
  String get myDataDeleteErrorWrongPassword =>
      'Nesprávne heslo — účet NEBOL zmazaný. Skúste to znova.';

  @override
  String get myDataDeleteErrorTooManyAttempts =>
      'Príliš veľa pokusov. Počkajte minútu a skúste to znova.';

  @override
  String get myDataDeleteErrorMissingConfirmation =>
      'Chýba potvrdenie — účet NEBOL zmazaný.';

  @override
  String myDataDeleteErrorGeneric(String error) {
    return 'Zmazanie sa nepodarilo ($error). Účet zostal bez zmeny.';
  }

  @override
  String get myDataErrorConnection => 'chyba pripojenia';

  @override
  String get myDataDeleteWarningTitle => 'Čo sa zmazaním nenávratne stratí';

  @override
  String get myDataDeleteWarningIntro =>
      'Toto nie je len zrušenie účtu. Prídete o:';

  @override
  String get myDataDeleteWarningAlarmsTitle => 'Upozornenia a alarmy';

  @override
  String get myDataDeleteWarningAlarmsBody =>
      'Prestanú fungovať — vrátane nočných alarmov na nízku glykémiu.';

  @override
  String get myDataDeleteWarningHistoryTitle => 'Celú históriu';

  @override
  String get myDataDeleteWarningHistoryBody =>
      'Glykémie, dávky inzulínu, jedlá, tlak, HbA1c, váhu, fotky aj nahrané lekárske dokumenty. Nedá sa obnoviť ani zo zálohy.';

  @override
  String get myDataDeleteWarningDoctorTitle => 'Podklady pre lekára';

  @override
  String get myDataDeleteWarningDoctorBody =>
      'Reporty a štatistiky sa počítajú z histórie — po zmazaní nie je z čoho ich vytvoriť.';

  @override
  String get myDataDeleteWarningLearnedTitle => 'Naučené dávkovanie';

  @override
  String get myDataDeleteWarningLearnedBody =>
      'Kalkulačka sa učí z vašej histórie jedál. Po zmazaní začína od nuly.';

  @override
  String get myDataDeleteWarningRecommendation =>
      'Odporúčanie: najprv si údaje vyexportujte (na predchádzajúcej obrazovke, „Stiahnuť všetky moje údaje\"). Po zmazaní to už nepôjde.\n\nAk si chcete dať len pauzu, použite namiesto toho DOČASNÚ DEAKTIVÁCIU — tá je vratná.';

  @override
  String get myDataDeleteWarningContinue => 'Rozumiem, pokračovať';

  @override
  String get myDataDeleteConfirmTitle => 'Posledný krok';

  @override
  String myDataDeleteConfirmPrompt(String word) {
    return 'Na potvrdenie opíšte veľkými písmenami slovo $word a zadajte svoje heslo.';
  }

  @override
  String myDataDeleteConfirmWordLabel(String word) {
    return 'Opíšte: $word';
  }

  @override
  String get myDataDeleteConfirmPasswordLabel => 'Vaše heslo';

  @override
  String get myDataDeleteConfirmSubmit => 'Nenávratne zmazať';

  @override
  String get cgmSupplementNote =>
      'GlucoBite je doplnok. Hlavné alarmy zabezpečuje aplikácia vášho senzora — nechajte ich zapnuté.';

  @override
  String get alarmChannelMutedTitle => 'Kanál hypo alarmu je v systéme stlmený';

  @override
  String get alarmNotificationsDisabledTitle =>
      'Oznámenia GlucoBite sú v systéme vypnuté';

  @override
  String get alarmChannelMutedBody =>
      'Alarm pri nízkej glykémii by zaznel potichu alebo vôbec. GlucoBite vaše nastavenia nemení — zvuk a dôležitosť kanála zapnete v nastaveniach systému.';

  @override
  String get alarmChannelMutedOpen => 'Otvoriť nastavenia kanála';

  @override
  String get sensorHubTitle => 'Senzory (CGM)';

  @override
  String get sensorHubCgmSection => 'CGM senzory';

  @override
  String get sensorHubPrioritySection => 'Priorita zdroja';

  @override
  String get sensorHubConnectedPolling => 'Pripojené · sledovanie aktívne';

  @override
  String get sensorCardTrackingTitle => 'Sledovanie životnosti senzora';

  @override
  String get sensorCardTrackingIntro =>
      'Zaznamenajte výmenu a apka vám bude počítať, koľko dní senzoru zostáva — aby ste vedeli, či si na cestu vziať náhradný.';

  @override
  String get sensorCardReplacedNow => 'Vymenený teraz';

  @override
  String get sensorCardAddAnother => 'Pridať ďalší senzor';

  @override
  String sensorCardDetected(String date) {
    return 'LibreLinkUp hlási senzor nasadený $date.';
  }

  @override
  String sensorCardDetectedSerial(String date, String serial) {
    return 'LibreLinkUp hlási senzor nasadený $date (č. $serial).';
  }

  @override
  String get sensorCardNotNow => 'Teraz nie';

  @override
  String get sensorCardUse => 'Použiť';

  @override
  String sensorCardAppliedLifetime(String date, int days) {
    return 'Nasadený $date · životnosť $days dní';
  }

  @override
  String get sensorCardEdit => 'Upraviť';

  @override
  String get sensorCardSaveFailed => 'Výmenu sa nepodarilo uložiť';

  @override
  String get sensorCardSheetTitleEdit => 'Upraviť senzor';

  @override
  String get sensorCardSheetTitleAdd => 'Ďalší senzor';

  @override
  String get sensorCardSheetTitleChange => 'Výmena senzora';

  @override
  String get sensorCardSheetAddHint =>
      'Pridá sa ĎALŠÍ senzor vedľa už bežiaceho. Každý si ďalej počíta vlastnú životnosť, ten existujúci sa neukončí.';

  @override
  String get sensorCardSheetCheckHint =>
      'Skontrolujte čas nasadenia a životnosť — apka podľa toho počíta, koľko dní zostáva.';

  @override
  String sensorCardAppliedAt(String date) {
    return 'Nasadený: $date';
  }

  @override
  String get sensorCardLifetimeDaysLabel => 'Životnosť (dní)';

  @override
  String sensorCardEndsAt(String date) {
    return 'Skončí $date';
  }

  @override
  String get sensorCardAddSensor => 'Pridať senzor';

  @override
  String get sensorCardRecordChange => 'Zaznamenať výmenu';

  @override
  String get sensorCardSupplyDeducted => 'Odpočítaný 1 ks zo zásob';

  @override
  String get sensorCardSupplyDeductFailed => 'Odpočet zo zásob sa nepodaril';

  @override
  String sensorCardSupplyStock(String name, int qty) {
    return '$name — na sklade $qty ks';
  }

  @override
  String get sensorCardSupplyDialogTitle => 'Odpočítať 1 senzor zo zásob?';

  @override
  String get sensorCardSupplyDialogBody =>
      'Ak ste si ho zo zásob už odpočítali ručne, ťuknite na „Nie, ďakujem“ — aby sa neodpočítal dvakrát.';

  @override
  String get sensorCardNoThanks => 'Nie, ďakujem';

  @override
  String get sensorCardDeductOne => 'Odpočítať 1';

  @override
  String get sensorSessionOverdueSuperseded =>
      'Životnosť vypršala — senzor už nehlási dáta';

  @override
  String get sensorSessionOverdueForgot =>
      'Životnosť vypršala — možno ste zabudli zaznamenať výmenu';

  @override
  String get sensorSessionEndsWithinHour => 'Senzor končí do hodiny';

  @override
  String sensorSessionHoursLeft(int hours) {
    return 'Senzoru zostáva $hours h';
  }

  @override
  String sensorSessionExactDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zostáva presne $count dní',
      few: 'Senzoru zostávajú presne $count dni',
      one: 'Senzoru zostáva presne $count deň',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysHoursLeft(int count, int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zostáva $count dní a $hours h',
      few: 'Senzoru zostávajú $count dni a $hours h',
      one: 'Senzoru zostáva $count deň a $hours h',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zostáva $count dní',
      few: 'Senzoru zostávajú $count dni',
      one: 'Senzoru zostáva $count deň',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionEndsAt(int day, int month, String time) {
    return 'končí $day. $month. o $time';
  }

  @override
  String sensorSessionEndedAt(int day, int month, String time) {
    return 'životnosť skončila $day. $month. o $time';
  }

  @override
  String sensorStatusAppliedEnds(String date, String ends) {
    return 'Nasadený $date · $ends';
  }

  @override
  String get cgmPriorityPendingUpload =>
      'Voľba platí v tomto telefóne (aj pre alarmy). Na server sa odošle, keď bude pripojenie.';

  @override
  String get sensorDexcomRegion => 'Región';

  @override
  String get sensorDexcomRegionJapan => 'Japonsko';

  @override
  String get sensorDexcomRegionEu => 'EÚ (mimo USA)';

  @override
  String get sensorDexcomStatus => 'Stav';

  @override
  String get sensorDexcomPollingActive => 'Sledovanie aktívne';

  @override
  String get sensorDexcomConnectedPollingStopped =>
      'Pripojené (sledovanie zastavené)';

  @override
  String get sensorDexcomSession => 'Session';

  @override
  String get sensorDexcomLoggedIn => 'Prihlásené';

  @override
  String get sensorDexcomRenewOnNextFetch => 'Obnoví sa pri ďalšom stiahnutí';

  @override
  String get sensorDexcomLastFetch => 'Posledné stiahnutie';

  @override
  String get sensorDexcomNoneYet => 'Zatiaľ žiadne';

  @override
  String get sensorDexcomLastError => 'Posledná chyba';

  @override
  String get dexcomChybaUdaje =>
      'Dexcom odmietol prihlasovacie údaje. Skontrolujte meno a heslo k účtu Dexcom (Share).';

  @override
  String get dexcomChybaRelace =>
      'Prihlásenie k Dexcomu vypršalo. Aplikácia sa prihlási znova sama.';

  @override
  String dexcomChybaServer(String code) {
    return 'Server Dexcomu vrátil chybu (HTTP $code). Aplikácia to o chvíľu skúsi znova; keď to trvá, skontrolujte meno a heslo.';
  }

  @override
  String get dexcomChybaCasovac =>
      'Server Dexcomu neodpovedal včas. Aplikácia to o chvíľu skúsi znova.';

  @override
  String get dexcomChybaSit =>
      'Nepodarilo sa spojiť so serverom Dexcomu (skontrolujte internet). Aplikácia to o chvíľu skúsi znova.';

  @override
  String get dexcomChybaZmenaUctu =>
      'Pripojenie k Dexcomu sa prerušilo zmenou účtu. Pripojte Dexcom znova.';

  @override
  String get dexcomChybaJina =>
      'Spojenie s Dexcomom sa nepodarilo. Aplikácia to o chvíľu skúsi znova.';

  @override
  String get sensorDexcomApplied => 'Nasadený';

  @override
  String get sensorDexcomEnd => 'Koniec';

  @override
  String get sensorDexcomLastReadings => 'Posledné merania';

  @override
  String get sensorDexcomStatsToday => 'Dnešná štatistika (Dexcom)';

  @override
  String get sensorDexcomRefresh => 'Obnoviť';

  @override
  String get sensorDexcomShareInfo =>
      'Cez Dexcom Share nie je dostupné sériové číslo snímača ani aktivácia/expirácia senzora (to dáva len Libre cez NFC). Share poskytuje glykémiu, trend a čas merania — a tie GlucoBite polluje ~1× za minútu z Dexcom cloudu. Odpočet životnosti preto ide zo zaznamenanej výmeny (Senzory → Životnosť senzora), rovnako ako pri Libre.';

  @override
  String get sensorLibreStatus => 'Stav';

  @override
  String get sensorLibreOnePersonWarning =>
      'Jeden účet LibreLinkUp = jeden človek. Ak účet sleduje viac ľudí, vyberte správneho — cudzia glykémia by išla do alarmov aj dávky.';

  @override
  String get sensorLibrePatientMissing =>
      'Sledovaný človek už v účte LibreLinkUp nie je — dáta z Libre sa neberú. Odpojte účet a pripojte ho znova s výberom človeka.';

  @override
  String get sensorLibreServerPatientMissing =>
      'Serverová záloha: sledovaný človek už v účte LibreLinkUp nie je — dáta sa neberú. Odpojte účet a pripojte ho znova s výberom človeka.';

  @override
  String get sensorLibreServerSelectionRequired =>
      'Serverová záloha: účet LibreLinkUp sleduje viac ľudí a nie je vybrané koho — dáta sa neberú. Odpojte účet a pripojte ho znova s výberom človeka.';

  @override
  String get sensorLibreConfirmPatient =>
      'Tento účet LibreLinkUp sleduje viac ľudí. Potvrďte, koho má GlucoBite sledovať.';

  @override
  String get sensorLibreServerDisconnectFailed =>
      'Na serveri sa nepodarilo odpojiť';

  @override
  String get sensorLibreRetry => 'Skúsiť znova';

  @override
  String get sensorLibreChoosePerson => 'Vybrať človeka';

  @override
  String get sensorLibreNothingSaved =>
      'Nič sa neuložilo — bez výberu človeka sa účet nepripojí.';

  @override
  String get sensorLibreServerBackupDisconnected =>
      'Serverová záloha odpojená.';

  @override
  String get sensorLibreWhoToFollow => 'Koho má GlucoBite sledovať?';

  @override
  String get sensorLibrePatientNotFound =>
      'Zvolený človek v účte nie je — vyberte znova.';

  @override
  String get sensorLibreFollow => 'Sledovať';

  @override
  String get sensorLibreLoginFailed =>
      'Pripojenie LibreLinkUp sa nepodarilo — nič sa nezmenilo, skúste to znova.';

  @override
  String suppliesStatsDailyUse(String amount) {
    return '~$amount j/deň';
  }

  @override
  String get suppliesStatsRapidInsulin => 'krátky inzulín';

  @override
  String get suppliesStatsLongInsulin => 'dlhý inzulín';

  @override
  String get supplyStockSaveError => 'Nepodarilo sa uložiť do zásob';

  @override
  String get supplyStockTitle => 'Naskladniť do zásob';

  @override
  String get supplyStockSensorQuestion =>
      'Koľko senzorov máte navyše v zásobe (okrem nasadeného)?';

  @override
  String get supplyStockInsulinQuestion =>
      'Koľko pier / náplní máte navyše v zásobe?';

  @override
  String get supplyStockTypeRapid => 'Krátky';

  @override
  String get supplyStockTypeLong => 'Pomalý';

  @override
  String get supplyStockSensorQuantity => 'Počet senzorov navyše';

  @override
  String get supplyStockInsulinQuantity => 'Počet pier / náplní navyše';

  @override
  String get supplyStockEmptyError =>
      'Bez zadaného množstva nie je možné zásobu strážiť';

  @override
  String get supplyStockDaysPerSensor => 'Dní na senzor';

  @override
  String get supplyStockUnitsPerPen => 'IU na pero';

  @override
  String get supplyStockThresholdCount => 'Upozorniť ≤ ks';

  @override
  String get supplyStockThresholdDays => 'Upozorniť ≤ dní';

  @override
  String get supplyStockEmptyNote =>
      'Bez zadaného množstva sa stráženie nevytvorí.';

  @override
  String get supplyStockNotNow => 'Teraz nie';

  @override
  String get supplyStockConfirm => 'Naskladniť';

  @override
  String get suppliesRetry => 'Skúsiť znova';

  @override
  String get suppliesRestockButton => 'Doplnené';

  @override
  String suppliesDailyUse(String amount) {
    return 'spotreba ~$amount j/deň';
  }

  @override
  String get suppliesTypeRapid => 'krátky';

  @override
  String get suppliesTypeLong => 'dlhý';

  @override
  String get suppliesSensorType => 'Typ senzora';

  @override
  String get suppliesSelectSensor => 'Vyberte senzor';

  @override
  String get suppliesPrefillFromPen => 'Predvyplniť z pera (voliteľné)';

  @override
  String get suppliesSelectInsulin => 'Vyberte inzulín';

  @override
  String get suppliesRestockTitle => 'Doplnenie zásob';

  @override
  String get suppliesRestockQuestion => 'Koľko kusov ste pridali?';

  @override
  String get suppliesRestockConfirm => 'Doplniť';

  @override
  String get penScanTimeoutRetry => 'Časový limit — skúste znova';

  @override
  String get penScanUnknownPen =>
      'Neznáme pero — najprv ho pridajte, aby sa dávky uložili so správnym typom inzulínu.';

  @override
  String get penScanTagLost =>
      'Pero sa počas čítania odpojilo (NFC spojenie sa prerušilo). Držte pero priložené k telefónu, kým čítanie neprebehne. Ak na pere nie je žiadna nová dávka, nie je čo načítať.';

  @override
  String get penScanDialToZero =>
      'Nastavte dávkovacie koliesko na pere na nulu (0) a skúste znova.';

  @override
  String get penScanReadFailed =>
      'Nepodarilo sa prečítať pero. Skontrolujte:\n• Priložte pero bližšie k NFC čítačke\n• Nastavte koliesko na 0\n• Skúste pero otočiť alebo posunúť';

  @override
  String penScanLoadedDoses(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '✅ Načítaných $count dávok',
      few: '✅ Načítané $count dávky',
      one: '✅ Načítaná $count dávka',
    );
    return '$_temp0';
  }

  @override
  String get penScanNoDosesTip =>
      'Tip: Otočte dávkovacie koliesko na 0 a priložte pero bližšie k NFC čítačke.';

  @override
  String penScanDuplicatesSkipped(int count) {
    return '($count preskočené — duplikáty)';
  }

  @override
  String get penScanPrimeHint =>
      'Dva rovnaké záznamy počas minúty — jeden je najskôr prietok pera, označte ho.';

  @override
  String get insulinEntrySaveFailed =>
      'Dávku sa nepodarilo uložiť. Skúste to znova.';

  @override
  String get insulinEntrySavedSyncLater =>
      'Dávka uložená, na server sa odošle neskôr.';

  @override
  String get insulinEntryDateInFuture => 'Dátum nesmie byť v budúcnosti.';

  @override
  String insulinEntryDaysAgo(int days) {
    return 'Pred $days dňami';
  }

  @override
  String get insulinEntryNewNeedle => 'Nová ihla';

  @override
  String get insulinEntryNewNeedleDesc =>
      'Táto dávka je prvý vpich novou ihlou.';

  @override
  String insulinStatsShortenedPeriod(int days) {
    return 'ℹ️ Len posledných $days dní — dlhšie obdobie by graf neprehľadne zahltilo.';
  }

  @override
  String addPenSaveError(String error) {
    return 'Chyba pri ukladaní pera: $error';
  }

  @override
  String get addPenRapidSubtypeTitle => 'Vyberte typ rýchleho inzulínu:';

  @override
  String get addPenRapidSubtypeHint => 'Ovplyvňuje presnosť výpočtu IOB.';

  @override
  String get addPenSubtypeFiaspDesc =>
      'Najrýchlejší nástup. DIA 4h, peak 55min';

  @override
  String get addPenSubtypeStandardDesc =>
      'Štandardný rýchly analóg. DIA 5h, peak 75min';

  @override
  String get addPenSubtypeOther => 'Iný / Neviem';

  @override
  String get addPenSubtypeOtherDesc =>
      'Použije predvolené parametre. DIA 5h, peak 75min';

  @override
  String get addPenThresholdHintLowData =>
      'Zatiaľ málo dát — ponechaný predvolený prah 50 U';

  @override
  String get addPenThresholdHintError =>
      'Nie je možné odporučiť — ponechaný predvolený prah';

  @override
  String get addPenCartridgeNeedleTitle => 'Náplň a ihla';

  @override
  String get addPenCartridgeNeedleSubtitle =>
      'Voliteľné — appka potom stráži dochádzajúci inzulín a výmenu ihly.';

  @override
  String get addPenCartridgeTracking => 'Strážiť zostávajúci inzulín';

  @override
  String get addPenCartridgeTrackingDesc => 'Odpočítava U po každej dávke';

  @override
  String get addPenCartridgeFull => 'Objem plnej náplne (U)';

  @override
  String get addPenCartridgeFullHelper => 'NovoPen Penfill = 300 U (3 ml)';

  @override
  String get addPenCartridgeRemaining => 'Aktuálne zostáva (U)';

  @override
  String get addPenCartridgeRemainingHelper =>
      'Nová plná náplň = rovnaké ako objem vyššie';

  @override
  String get addPenLowThreshold => 'Prah upozornenia (U)';

  @override
  String get addPenRecommend => 'Odporučiť';

  @override
  String get addPenNeedleTracking => 'Strážiť výmenu ihly';

  @override
  String get addPenNeedleTrackingDesc => 'Počíta vpichy a pripomenie výmenu';

  @override
  String get addPenNeedleMax => 'Výmena po počte vpichov';

  @override
  String get addPenSeededDosesTitle =>
      'Dávky z naskenovaného pera sú pripravené';

  @override
  String get addPenSeededDosesDesc =>
      'Uložte ich so správnym typom inzulínu, ktorý ste vybrali vyššie.';

  @override
  String addPenSaveSeededDoses(int count) {
    return 'Uložiť dávky ($count)';
  }

  @override
  String get insulinPensReviewTitle => 'Sedí typ inzulínu pri perách?';

  @override
  String get insulinPensReviewBody =>
      'Typ inzulínu ovplyvňuje aktívny inzulín (IOB) a tým návrh dávky. Skontrolujte ho pri každom pere — keď nesedí, ťuknite na pero a opravte ho.';

  @override
  String get insulinPensReviewNotSet => '⚠ nenastavené';

  @override
  String get insulinPensReviewOk => 'Sedí';

  @override
  String get insulinPensSubtypeSaved => 'Uložené ✓';

  @override
  String get insulinPensSubtypeSyncFailed =>
      'Typ inzulínu uložený lokálne. Synchronizácia so serverom sa nepodarila (server možno chvíľu nabieha) — IOB zatiaľ použije autodetekciu. Skúste to o chvíľu znova.';

  @override
  String get insulinPensSubtypeMissing => '⚠ Typ nenastavený';

  @override
  String get insulinPensDeductedTitle => 'Odpočítané zo zásob';

  @override
  String get insulinPensDeductFailed =>
      'Zásobu inzulínu sa nepodarilo odpočítať';

  @override
  String insulinPensDeductMessage(int count, String amount) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Náplň odpočítaná zo zásob → zostáva $amount pier',
      few: 'Náplň odpočítaná zo zásob → zostávajú $amount perá',
      one: 'Náplň odpočítaná zo zásob → zostáva $amount pero',
    );
    return '$_temp0';
  }

  @override
  String insulinPensDeductDaysLeft(String base, int days) {
    return '$base → vystačí približne na $days dní.';
  }

  @override
  String get insulinPensDoseNameForIob => 'Názov dávky pre IOB';

  @override
  String get insulinPensSubtypeLabel => 'Typ inzulínu (pre výpočet IOB)';

  @override
  String get insulinPensSubtypeUnset => 'Nevyplnené (autodetekcia)';

  @override
  String get insulinPensSubtypeInfo =>
      'Ovplyvňuje presnosť IOB (aktívny inzulín). Fiasp DIA=240 min vs. NovoRapid DIA=300 min.';

  @override
  String get insulinPensSaveFailed =>
      'Pero sa nepodarilo uložiť — nič sa nezmenilo, skúste to znova.';

  @override
  String insulinPensProjectionDoses(int count) {
    return '≈ $count dávok';
  }

  @override
  String insulinPensProjectionDays(int count) {
    return '≈ $count dní';
  }

  @override
  String get insulinPensTrackingOffHint =>
      'Zapnite stráženie a zadajte objem náplne (tlačidlo „Náplň vymenená\").';

  @override
  String insulinPensRemaining(String remaining, String full) {
    return 'Zostáva: $remaining / $full U';
  }

  @override
  String get insulinPensAlertAt => 'Upozorniť pri: ';

  @override
  String insulinPensThresholdProjection(String projection) {
    return 'Prah $projection';
  }

  @override
  String get insulinPensCartridgeChanged => 'Náplň vymenená';

  @override
  String get insulinPensCorrectRemaining => 'Upraviť zostávajúci';

  @override
  String insulinPensLastChange(String date) {
    return 'Posledná výmena: $date';
  }

  @override
  String get insulinPensChangeCartridgeTitle => 'Vymeniť náplň';

  @override
  String get insulinPensCartridgeVolume => 'Objem náplne (U)';

  @override
  String get insulinPensRemainingInsulin => 'Zostávajúci inzulín (U)';

  @override
  String insulinPensBadgeDays(int days) {
    return '(≈ $days dní)';
  }

  @override
  String get insulinPensNeedleTracking => 'Strážiť ihlu';

  @override
  String get insulinPensNeedleOffHint =>
      'Zapnite stráženie a appka bude počítať vpichy. Po dosiahnutí limitu vám jemne pripomenie výmenu ihly.';

  @override
  String get insulinPensNeedleCount => 'Vpichov: ';

  @override
  String get insulinPensNeedleChangeAfter => 'Vymeniť po: ';

  @override
  String get insulinPensNeedleInjections => 'vpichoch';

  @override
  String get insulinPensNeedleChanged => 'Ihla vymenená';

  @override
  String get catalogDiffFieldName => 'Názov';

  @override
  String get catalogDiffFieldCarbs => 'Sacharidy';

  @override
  String get catalogDiffUnknown => 'neviem';

  @override
  String get catalogDiffYes => 'áno';

  @override
  String get catalogDiffNo => 'nie';

  @override
  String catalogDiffRow(String field, String phone, String server) {
    return '$field: v telefóne $phone, na serveri $server';
  }

  @override
  String catalogDiffTitle(String name) {
    return '$name — čo platí?';
  }

  @override
  String get catalogDiffBody =>
      'Táto položka katalógu sa v telefóne líši od servera. Nedá sa zistiť, ktorá verzia je novšia — rozhodnite vy.';

  @override
  String get catalogDiffDecideLater => 'Rozhodnem neskôr';

  @override
  String get catalogDiffServerWins => 'Platí server';

  @override
  String get catalogDiffPhoneWins => 'Platí telefón';

  @override
  String nutritionSavedServerNotFound(String date) {
    return 'Server výrobok teraz nenašiel — ukazujem hodnotu uloženú v telefóne dňa $date. Overte na etikete.';
  }

  @override
  String nutritionSavedNotVerified(String date) {
    return 'Hodnota uložená v telefóne dňa $date — server ju teraz neoveril. Overte na etikete.';
  }

  @override
  String get nutritionConfVerified => 'Overené';

  @override
  String get nutritionConfLabel => 'Z etikety';

  @override
  String get nutritionConfCommunity => 'Komunitné';

  @override
  String get nutritionConfEstimate => 'Odhad';

  @override
  String get nutritionSourceRestaurant => 'Reštaurácia';

  @override
  String nutritionError(String error) {
    return 'Chyba: $error';
  }

  @override
  String nutritionAddedToCatalog(String name) {
    return '\"$name\" pridané do katalógu';
  }

  @override
  String get nutritionPortionLabel => 'Porcia:';

  @override
  String get nutritionPortionInvalid => 'Neplatné';

  @override
  String get nutritionCarbs => 'Sacharidy';

  @override
  String get nutritionProtein => 'Proteíny';

  @override
  String get nutritionFat => 'Tuky';

  @override
  String get nutritionEnergy => 'Energia';

  @override
  String nutritionRecordMealWithCarbs(String carbs) {
    return 'Zaznamenať jedlo (${carbs}g sach.)';
  }

  @override
  String get nutritionRecordMeal => 'Zaznamenať jedlo';

  @override
  String get nutritionSaving => 'Ukladám...';

  @override
  String get nutritionAddToCatalogOnly => '⭐ Pridať do katalógu (bez záznamu)';

  @override
  String get nutritionDisclaimer =>
      '⚠️ Presnosť závisí od zdroja dát. Overte na etikete.';

  @override
  String barcodeOfflineNotCached(String code) {
    return 'Bez spojenia so serverom — produkt s kódom $code v telefóne uložený nie je';
  }

  @override
  String barcodeNotFound(String code) {
    return 'Produkt s kódom $code sa nenašiel';
  }

  @override
  String get barcodeEnterManually => 'Zadať ručne';

  @override
  String get barcodeTitle => 'Naskenovať čiarový kód';

  @override
  String get barcodeSearching => 'Hľadám produkt...';

  @override
  String get barcodeHint => 'Namierte kameru na čiarový kód produktu';

  @override
  String foodSearchServerUnavailable(String reason) {
    return 'Server nedostupný — ukazujem len hodnoty uložené v telefóne ($reason).';
  }

  @override
  String get foodSearchOffline =>
      'Bez spojenia — ukazujem len hodnoty uložené v telefóne.';

  @override
  String foodSearchBarcodeUnverified(String code) {
    return 'Výrobok s kódom $code sa teraz nedá overiť na serveri. Skúste ho naskenovať znova neskôr.';
  }

  @override
  String foodSearchBarcodeUnverifiedOffline(String code) {
    return 'Hodnoty výrobku s kódom $code sa teraz nedajú overiť na serveri (bez spojenia). Naskenujte ho znova neskôr.';
  }

  @override
  String get foodSearchHint => 'Hľadať potravinu...';

  @override
  String foodSearchNoResults(String query) {
    return 'Žiadne výsledky pre \"$query\"';
  }

  @override
  String foodSearchSources(String sources) {
    return 'Zdroje: $sources';
  }

  @override
  String get foodSearchRecent => 'Nedávne';

  @override
  String foodSearchCarbsPer100g(String carbs) {
    return 'Sach: ${carbs}g/100g';
  }

  @override
  String get mealDetailTitle => 'Detail jedla';

  @override
  String mealDetailLoadError(String error) {
    return 'Chyba načítania dát: $error';
  }

  @override
  String get mealDetailChartTitle => 'Priebeh CGM + IOB';

  @override
  String get mealDetailChartWindow => '1 h pred jedlom až 5 h po';

  @override
  String get mealDetailNoDoses => 'Žiadne dávky v okne jedla';

  @override
  String get mealDetailDosesTitle => 'Pichnuté dávky';

  @override
  String mealDetailPreBolus(int minutes) {
    return 'pre-bolus $minutes min pred jedlom';
  }

  @override
  String get mealDetailAtMeal => 'pri jedle';

  @override
  String mealDetailAfterMeal(int minutes) {
    return '+$minutes min po jedle';
  }

  @override
  String get mealDetailRapid => 'Rýchly';

  @override
  String get mealDetailLong => 'Pomalý';

  @override
  String get mealDetailPrime => 'prietok pera';

  @override
  String get mealDetailLegendDose => 'dávka';

  @override
  String get mealDetailNoData => 'Žiadne CGM dáta ani IOB v tomto okne';

  @override
  String get mealDetailMealMarker => 'jedlo';

  @override
  String get mealsCatalogSuccessNotEvaluated => 'Úsp: nevyhodnotené';

  @override
  String mealsCatalogSuccessRate(int percent, int count) {
    return 'Úsp: $percent % (z $count vyhodnotených)';
  }

  @override
  String mealsCatalogAvgFirstDose(String dose) {
    return 'Ø 1. dávka: $dose U';
  }

  @override
  String get mealsCatalogPizzaDeclared => '🍕 Pizza efekt (zadali ste vy)';

  @override
  String get mealsCatalogPizzaBoth => '🍕 Pizza efekt (zadanie aj meranie)';

  @override
  String get mealsCatalogPizza => '🍕 Pizza efekt';

  @override
  String get mealsCatalogCarbsLabel => 'Sacharidy (g)';

  @override
  String get mealsCatalogCarbsHint => 'Voliteľné — vyplňte, ak viete';

  @override
  String mealsCatalogCarbsShort(String carbs) {
    return '$carbs g sach.';
  }

  @override
  String get mealsCatalogConfReliable => 'Spoľahlivé';

  @override
  String get mealsCatalogConfApproximate => 'Orientačné';

  @override
  String get mealsCatalogConfNewMeal => 'Nové jedlo';

  @override
  String get mealsCatalogConfNoData => 'Bez dát';

  @override
  String get foodDetailTakePhoto => 'Odfotiť';

  @override
  String get foodDetailFromGallery => 'Z galérie';

  @override
  String get foodDetailRemovePhoto => 'Odstrániť fotku';

  @override
  String foodDetailPhotoError(String error) {
    return 'Chyba fotky: $error';
  }

  @override
  String get foodDetailNotFound => 'Jedlo sa nenašlo';

  @override
  String get foodDetailMealCardTitle => 'Jedlo';

  @override
  String get foodDetailPhotoTapToAdd => 'Ťuknutím pridáte fotku';

  @override
  String get foodDetailPhotoTapToChange =>
      'Ťuknutím zmeníte · podržaním odstránite';

  @override
  String get foodDetailType => 'Typ';

  @override
  String get foodDetailHistorySubtitle => 'Minulé výskyty tohto jedla';

  @override
  String get foodDetailNoOccurrences => 'Zatiaľ žiadne výskyty';

  @override
  String get historieJidlaNedostupna =>
      'História tohto jedla sa tu nezobrazuje: jedlo nemá v telefóne jednoznačnú položku katalógu, takže sa nedá spoľahlivo zistiť, ktoré skoršie záznamy k nemu patria. Nájdete ich v histórii záznamov.';

  @override
  String get historieJidlaPodleNazvu => 'podľa názvu';

  @override
  String get historieJidlaPodleNazvuVysvetleni =>
      'Záznamy označené „podľa názvu“ majú len rovnaký názov — môže ísť o inú potravinu s rovnakým menom.';

  @override
  String get mealOccurrenceChartWindow => '1 h pred jedlom až 4 h po';

  @override
  String get mealOccurrenceTitle => 'Výskyt jedla';

  @override
  String get mealOccurrenceThisMeal => 'toto jedlo';

  @override
  String get mealOccurrenceSugarCubes => 'kocky cukru';

  @override
  String get mealOccurrenceHoneySpoons => 'lyžičky medu';

  @override
  String get mealOccurrenceHypoTreatment => 'Liečba hypo';

  @override
  String get mealOccurrenceEventsTitle => 'Udalosti v okne';

  @override
  String mealOccurrenceBeforeMeal(int minutes) {
    return '$minutes min pred jedlom';
  }

  @override
  String get mealOccurrenceOtherMeal => 'iné jedlo';

  @override
  String get mealOccurrenceLegendHypo => 'liečba hypo';

  @override
  String get recordHistoryDoseEditMax => 'Oprava môže byť najviac 100 U';

  @override
  String get recordHistoryMealTimeFuture => 'Čas jedla nemôže byť v budúcnosti';

  @override
  String get recordHistoryDoseTimeFuture => 'Čas dávky nemôže byť v budúcnosti';

  @override
  String get recordHistoryTypeRapid => 'Rýchly (bolus)';

  @override
  String get recordHistoryTypeLong => 'Pomalý (bazálny)';

  @override
  String get recordHistoryTypeMixed => 'Mix (pôvodný typ)';

  @override
  String get recordHistoryTypeSlow => 'Pomalý – slow (pôvodný typ)';

  @override
  String recordHistoryLinkedTo(String meal) {
    return 'Dávka priradená k $meal. Na server sa odošle pri synchronizácii (bez signálu počká).';
  }

  @override
  String get recordHistoryUnlinked =>
      'Dávka odpárovaná. Na server sa odošle pri synchronizácii (bez signálu počká).';

  @override
  String recordHistoryUnlinkedFrom(String meal) {
    return 'Dávka odpárovaná od $meal. Na server sa odošle pri synchronizácii (bez signálu počká).';
  }

  @override
  String get recordHistoryLinkPending =>
      '⏳ Priradenie k jedlu čaká na odoslanie';

  @override
  String get recordHistoryUnlinkPending => '⏳ Odpárovanie čaká na odoslanie';

  @override
  String get recordHistoryLinkRejected =>
      '⚠ Priradenie sa nepodarilo odoslať – zadajte ho znova';

  @override
  String recordHistoryPenPair(int count, String units) {
    return '⚠ $count× $units U do minúty — jeden je najskôr prietok pera, označte ho';
  }

  @override
  String get recordHistoryFilterInsulin => '💉 Inzulín';

  @override
  String get recordHistoryFilterMeals => '🍽 Jedlá';

  @override
  String get recordHistoryFilterRescue => '🍬 Liečba hypo';

  @override
  String get recordHistoryFilterBloodPressure => '🩺 Tlak';

  @override
  String get recordHistoryFilterWeight => '⚖️ Hmotnosť';

  @override
  String get recordHistoryFilterNote => '📝 Poznámka';

  @override
  String get recordHistoryEditRejected =>
      '⚠ Server opravu odmietol – neodoslané';

  @override
  String get recordHistoryUnpairedDose => 'Voľná dávka (korekcia)';

  @override
  String get recordHistoryAssignToMeal => 'Priradiť k jedlu';

  @override
  String get recordHistoryEditMeal => 'Upraviť jedlo';

  @override
  String get recordHistoryEditInsulin => 'Upraviť inzulín';

  @override
  String get recordHistoryDoseLabel => 'Dávka (U)';

  @override
  String get recordHistoryPrimeToggle => 'Prietok pera (test prietoku)';

  @override
  String get recordHistoryPrimeToggleHint => 'Vylúči dávku z IOB aj štatistík.';

  @override
  String get recordHistoryDelete => 'Vymazať';

  @override
  String get menuTitle => 'Menu';

  @override
  String get menuSectionHealth => 'Zdravie';

  @override
  String get menuPatientProfile => 'Pacientsky profil';

  @override
  String get menuPatientProfileSub => 'Váha, výška, ciele, HbA1c';

  @override
  String get menuPatientCard => 'Karta pacienta';

  @override
  String get menuPatientCardSub => 'Krvné hodnoty · dokumenty od lekára';

  @override
  String get menuHealthWearables => 'Zdravie & wearables';

  @override
  String get menuSectionRecords => 'Záznamy & dáta';

  @override
  String get menuMealsCatalogSub => 'Vlastná databáza jedál';

  @override
  String get menuNotificationsSub => 'Glykémia, trendy, predpovede';

  @override
  String get menuNotifHistorySub => 'Prečítajte si, čo vám apka poslala';

  @override
  String get menuExport => 'Export pre lekára';

  @override
  String get menuExportSub => 'Report TIR / AGP';

  @override
  String get menuSectionApp => 'Aplikácia';

  @override
  String get menuSettingsSub => 'Jednotky, vzhľad, súkromie';

  @override
  String get menuMyProfile => 'Môj profil';

  @override
  String get menuAccountSub => 'Účet · identita · heslo';

  @override
  String get navDiary => 'Denník';

  @override
  String get navMenu => 'Menu';

  @override
  String get navBackAgainToExit => 'Stlačte Späť znova na ukončenie aplikácie';

  @override
  String get navQuickAction => 'Rýchla akcia';

  @override
  String get navQuickActionPrompt => 'Čo chcete zaznamenať?';

  @override
  String get navActionHypo => 'Liečba hypo';

  @override
  String get navActionHypoSub => 'Zaznamenať hypoglykémiu';

  @override
  String get navActionBp => 'Tlak';

  @override
  String get navActionBpSub => 'Krvný tlak';

  @override
  String get navActionGlucose => 'Glykémia';

  @override
  String get navActionGlucoseSub => 'Ručná hodnota';

  @override
  String get navActionInsulinSub => 'Dávka U';

  @override
  String get navActionPenSub => 'NFC sken';

  @override
  String get navActionFoodSub => 'Výpočet bolusu';

  @override
  String get healthHubTitle => 'Zdravie & wearables';

  @override
  String get ouraNotConfiguredOnServer =>
      'Oura na tomto serveri nie je nastavená (správca musí doplniť prístup k Oura API). Pripojenie prsteňa teraz nejde.';

  @override
  String get healthHubSectionOverview => 'Prehľad';

  @override
  String get healthHubDataOverview => 'Prehľad dát (kroky, spánok, tep…)';

  @override
  String get healthHubDataOverviewSub => 'Súhrn z hodiniek a prsteňa';

  @override
  String get healthHubSourcePriority => 'Zdroje dát – priorita';

  @override
  String get healthHubSourcePrioritySub =>
      'Ktorý zdroj pre ktorú hodnotu (Oura/Garmin/…)';

  @override
  String get healthHubSectionDevices => 'Pripojené zariadenia';

  @override
  String get healthHubOuraSub => 'Prsteň — spánok, HRV, teplota';

  @override
  String get healthHubGarminPair => 'Pripojiť hodinky Garmin';

  @override
  String get healthHubGarminPairSub => 'Opíšte kód z displeja hodiniek';

  @override
  String get healthHubHealthConnectSub => 'Oprávnenia (Android Health)';

  @override
  String get healthHubMoreDevices => 'Ďalšie zariadenia (čoskoro)';

  @override
  String get wearableNoDataYet => 'Zatiaľ žiadne dáta z náramkov';

  @override
  String get wearableConnectInvite =>
      'Pripojte hodinky alebo prsteň v sekcii Pripojené zariadenia. Hneď ako pošlú prvý deň, zobrazí sa tu.';

  @override
  String wearableValuesFor(String day) {
    return 'Hodnoty za $day';
  }

  @override
  String get wearableDayToday => 'dnes';

  @override
  String get wearableDayYesterday => 'včera';

  @override
  String get wearableDayUnknown => 'neznámy dátum';

  @override
  String get wearableNotMeasuredValue => 'nemerané';

  @override
  String get wearableHowComputed => 'Ako hodnota vzniká';

  @override
  String get wearableWhoDelivered => 'Kto ju dodal';

  @override
  String get wearableSourcesNeverSummed =>
      'Zdroje sa nikdy nesčítavajú — za každý deň vyhráva jeden. Poradie si môžete zmeniť v Zdroje dát – priorita.';

  @override
  String wearableBreakdownEntry(String source, int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count dní',
      few: '$count dni',
      one: '$count deň',
      zero: '$count dní',
    );
    return '$source: $_temp0';
  }

  @override
  String get wearableNotMeasuredTitle => 'Nemerané';

  @override
  String wearableNotMeasuredFooter(String labels) {
    return '$labels — tieto hodnoty vaše pripojené zariadenia neposielajú. Nejde o chybu ani o nulu.';
  }

  @override
  String get wearableLoadFailed =>
      'Denný prehľad sa nepodarilo načítať. Skontrolujte pripojenie a skúste to znova (potiahnite stránku nadol).';

  @override
  String get dataSourcePriorityIntro =>
      'Ak nosíte viac zariadení naraz, časť hodnôt hlási každé z nich. Tu si poviete, komu má aplikácia pri ktorej hodnote veriť viac.';

  @override
  String get dataSourcePriorityNotePrefer =>
      'Voľba zdroj len uprednostní — nevypne. Keď zvolené zariadenie v daný deň nič nepošle, automaticky sa použije ďalšie v poradí. O hodnoty teda neprídete.';

  @override
  String get dataSourcePriorityNotePerValue =>
      'Nastavuje sa pri každej hodnote zvlášť, nie pri zariadení. Spánok z Oury a tep z Garminu je bežná a správna kombinácia.';

  @override
  String get dataSourcePriorityNoteAlarms =>
      'Na upozornenia na nízku alebo vysokú glykémiu to nemá žiadny vplyv — tie idú zo senzora vlastnou cestou.';

  @override
  String dataSourcePrioritySingleSource(String source) {
    return 'Jediný možný zdroj: $source';
  }

  @override
  String get dataSourcePriorityAuto => 'Automaticky (predvolené)';

  @override
  String dataSourcePriorityAutoSub(String order, String reason) {
    return 'Poradie: $order. $reason';
  }

  @override
  String dataSourcePriorityPrefer(String source) {
    return 'Prednostne $source';
  }

  @override
  String get dataSourcePrioritySameAsAuto =>
      'Rovnaké ako automaticky, ale napevno.';

  @override
  String dataSourcePriorityFirstPlace(String source) {
    return '$source pôjde na prvé miesto; ostatné zostanú ako záloha.';
  }

  @override
  String get garminDashboardChangePriority =>
      'Zmeniť, kto pri ktorej hodnote vyhráva';

  @override
  String get labsTitle => 'Karta pacienta';

  @override
  String get labsTabValues => 'Hodnoty';

  @override
  String get labsTabDocuments => 'Dokumenty';

  @override
  String get labsAddValue => 'Pridať hodnotu';

  @override
  String get labsUploadDocument => 'Nahrať dokument';

  @override
  String get notifHistoryTitle => 'História upozornení';

  @override
  String get notifHistoryClearTitle => 'Vymazať históriu?';

  @override
  String get notifHistoryClearBody =>
      'Vymaže sa len tento archív v telefóne. Zobrazené notifikácie ani nastavenia alarmov to neovplyvní.';

  @override
  String get notifHistoryClearConfirm => 'Vymazať';

  @override
  String get notifHistoryClearTooltip => 'Vymazať históriu';

  @override
  String notifHistoryHeader(int count) {
    return 'Posledných $count notifikácií. Ťuknite pre celý text.';
  }

  @override
  String get notifHistoryEmptyTitle => 'Zatiaľ žiadne notifikácie';

  @override
  String get notifHistoryEmptyBody =>
      'Hneď ako vám apka pošle upozornenie, nájdete ho tu aj po vymazaní z notifikačnej lišty.';

  @override
  String get notifDetailHistory => 'História';

  @override
  String get notifDetailClose => 'Zavrieť';

  @override
  String get notificationsHistorySub => 'Prečítajte si celý text aj spätne';

  @override
  String get notificationsPostMealSavedLocally =>
      'Uložené v telefóne, server zatiaľ nepotvrdil. Odoslanie sa zopakuje automaticky — dovtedy server stráži predchádzajúcu hranicu.';

  @override
  String get notificationsDiagnostics => 'Diagnostika notifikácií';

  @override
  String get notificationsDiagnosticsHelp =>
      'Nechajte apku OTVORENÚ 1 minútu a sledujte:\n• Okamžitá prišla, plánovaná NIE → telefón zabíja alarmy (Xiaomi, Huawei, Honor, Oppo, Vivo a ďalšie): zapnite Automatické spúšťanie a v Batérii „Bez obmedzenia“.\n• Okamžitá NEprišla → zapnite notifikácie pre kanál „Připomínka dávky inzulínu\".';

  @override
  String get notificationsClose => 'Zavrieť';

  @override
  String get notificationsPermTitle => 'Systémové povolenie notifikácií';

  @override
  String get notificationsPermChecking => 'Zisťujem stav…';

  @override
  String get notificationsPermGranted => 'Povolené systémom.';

  @override
  String get notificationsPermDenied =>
      'Zakázané — upozornenia ani pripomienky z GlucoBite sa nezobrazia.';

  @override
  String get notificationsPermAllow => 'Povoliť';

  @override
  String get notificationsPermDeniedSettings =>
      'Zakázané v systéme — upozornenia ani pripomienky z GlucoBite sa nezobrazia. Povoliť sa dá len v nastaveniach telefónu.';

  @override
  String get notificationsPermUnknown =>
      'Stav sa nepodarilo zistiť — nepovažujte notifikácie za povolené. Overte to v nastaveniach telefónu.';

  @override
  String infoButtonSemantics(String title) {
    return 'Vysvetlenie: $title';
  }

  @override
  String get infoButtonIdealValues => '🎯 Ideálne hodnoty:';

  @override
  String get infoButtonOk => 'Rozumiem';

  @override
  String tirBarTitr(String pct) {
    return 'TITR 3,9–7,8: $pct%';
  }

  @override
  String get debugPenScanDisplayOnly =>
      '(Debug sken dávky len zobrazuje — nič neukladá. Na uloženie použite bežný sken pera.)';

  @override
  String get settingsMyDataSubtitle =>
      'Stiahnuť kópiu svojich údajov, deaktivovať alebo zmazať účet';

  @override
  String get settingsBolusMethodTitle => 'Metóda výpočtu bolusu';

  @override
  String get settingsBolusMethodSubtitle =>
      'MIDI (história) + ICR (gramy/U) + ISF (korekcia)';

  @override
  String get settingsBolusMethodDialogTitle => 'ℹ️ Metóda výpočtu';

  @override
  String get settingsBolusMethodMidi =>
      'MIDI (Multi-dose Insulin Dosing Intelligence)\nUčí sa z vašej histórie, ako reagujete na konkrétne jedlá. Najpresnejšie pre opakované jedlá.';

  @override
  String get settingsBolusMethodClassic =>
      'Klasický výpočet (ICR + ISF)\nICR: gramy sacharidov / 1 U inzulínu\nISF: 1 U zníži glykémiu o X mmol/L\nKorekcia = (aktuálna - korekčný cieľ) / ISF';

  @override
  String get settingsBolusMethodIsfPriority =>
      'Priorita ISF:\n1. Vypočítaný z vašich korekcií pre túto časť dňa (aspoň 5 korekcií)\n2. Vypočítaný celodenný (aspoň 10 korekcií)\n3. Ručný (od lekára) — len keď je zadaný, inak sa preskočí\n4. 100 ÷ denná dávka (aspoň 5 dní dávok)\nV noci smie vlastné ISF dávku len zmenšiť, nikdy zväčšiť.\nKeď sa ručný a vypočítaný líšia o viac ako 25 %, aplikácia sa opýta, čo s tým.';

  @override
  String get settingsBolusMethodIcrPriority =>
      'Priorita ICR:\n1. Ručný (od lekára)\n2. Rule of 500 (500/TDD)';

  @override
  String get settingsBolusMethodOk => 'Rozumiem';

  @override
  String get settingsCgmSmoothingTitle => 'Vyhladzovať CGM krivku';

  @override
  String get settingsCgmSmoothingSubtitle =>
      'Graf na prehľade vyhladí kĺzavým priemerom (len vizuálne, namerané hodnoty zostávajú bez zmeny).';

  @override
  String get settingsAgoJustNow => 'práve teraz';

  @override
  String settingsAgoHours(int hours) {
    return 'pred $hours h';
  }

  @override
  String settingsAgoDays(int days) {
    return 'pred $days d';
  }

  @override
  String get settingsBgWaitingFirstData =>
      'Monitorovanie beží, čakám na prvé dáta…';

  @override
  String get settingsBgLastCgmNone => 'Posledné meranie CGM: — (zatiaľ žiadne)';

  @override
  String settingsBgLastCgm(String ago) {
    return 'Posledné meranie CGM: $ago';
  }

  @override
  String settingsBgLastCgmStale(String ago) {
    return 'Posledné meranie CGM: $ago — senzor nedodáva dáta';
  }

  @override
  String settingsBgCycles(String service, String backup, String app) {
    return 'Cyklus — služba: $service · poistka: $backup · aplikácia: $app';
  }

  @override
  String settingsBgLastPush(String ago) {
    return 'Posledné odoslanie: $ago';
  }

  @override
  String settingsBgLastError(String error, String ago) {
    return 'Posledná chyba: $error ($ago)';
  }

  @override
  String get settingsTestNotificationTitle => 'Vyskúšať notifikáciu';

  @override
  String get settingsTestNotificationSubtitle =>
      'Pošle jednu testovaciu notifikáciu. Keď nepríde, nepríde ani alarm.';

  @override
  String get settingsTestNotificationSent =>
      'Odoslané. Keď do pár sekúnd nič neprišlo, skontrolujte povolenie notifikácií vyššie.';

  @override
  String settingsTestNotificationFailed(String error) {
    return 'Nepodarilo sa odoslať: $error';
  }

  @override
  String get settingsTestLowAlarmTitle => 'Vyskúšať alarm nízkej glykémie';

  @override
  String get settingsTestLowAlarmSubtitle =>
      'Pošle skúšobný alarm rovnakým kanálom a zvukom ako skutočný alarm nízkej glykémie, vrátane prebitia režimu Nerušiť, ak ho máte vyššie zapnuté a povolené. Nezapíše sa ako skutočný alarm.';

  @override
  String get settingsTestLowAlarmNotifTitle => 'SKÚŠKA — alarm nízkej glykémie';

  @override
  String get settingsTestLowAlarmNotifBody =>
      'Toto je len skúška alarmu. Glykémia sa nemerala.';

  @override
  String get settingsTestLowAlarmSent =>
      'Skúšobný alarm odoslaný. Ak ho nepočujete, skontrolujte vyššie povolenie notifikácií a prebitie režimu Nerušiť a v systéme hlasitosť budíka a nastavenie kanála alarmu nízkej glykémie.';

  @override
  String get settingsDndDialogTitle => '🔕 Povoľte prebitie režimu Nerušiť';

  @override
  String get settingsDndDialogBody =>
      'Aby vás alarm pri nízkej glykémii zobudil aj v režime Nerušiť, musíte aplikácii GlucoBite povoliť prístup k nastaveniu „Nerušiť\" v systéme.\n\nV ďalšom kroku nájdite v zozname GlucoBite a prepínač zapnite.';

  @override
  String get settingsLater => 'Neskôr';

  @override
  String get settingsDndOff =>
      'Vypnuté — v režime Nerušiť vás nočná hypoglykémia NEZOBUDÍ';

  @override
  String get settingsDndActive =>
      'Alarm pri nízkej glykémii zaznie aj v režime Nerušiť';

  @override
  String get settingsDndChecking => 'Zisťujem stav…';

  @override
  String get settingsDndMissingPermission =>
      'Chýba systémové povolenie — v režime Nerušiť alarm nebudete počuť';

  @override
  String get settingsDndTitle => 'Hypo alarm prebije režim Nerušiť';

  @override
  String get settingsDndScope =>
      'Týka sa VÝHRADNE nízkej glykémie. Pripomienky dávky, kontrol ani vysoká glykémia režim Nerušiť neprebíjajú.';

  @override
  String get lluOmezeniPrihlaseni =>
      'LibreLinkUp dočasne obmedzil prihlasovanie (veľa pokusov za krátky čas). Nič neskúšajte znova, počkajte asi 15–30 minút — apka to potom skúsi sama.';

  @override
  String get jednotkyJenCileAPrahy =>
      'Platí len pre zadanie cieľov a prahov. Glykémia sa inde zobrazuje v mmol/L (v sprievodcovi vo zvolenej jednotke — ciele aj prvá hodnota zo senzora).';

  @override
  String get loginUcetDeaktivovan =>
      'Účet je deaktivovaný (údaje zostali). Znova ho sprístupní správca vášho servera — napíšte mu.';

  @override
  String get alarmDokolaTitle => 'Alarm nízkej glykémie hrá dokola';

  @override
  String alarmDokolaDesc(int minutes) {
    return 'Zvuk budíka sa opakuje, kým upozornenie neotvoríte alebo neodsuniete, alebo kým nezačnete pracovať v aplikácii (stíši ho aj stiahnutie lišty, keď je aplikácia otvorená) — najdlhšie $minutes minút, potom stíchne a kým je glykémia nízko, ozve sa znova o 15 minút. Hrá aj počas hovoru (mimo režimu Nerušiť). V režime Nerušiť hrá cez systém a iné upozornenie ho môže prerušiť. Hodí sa, keď alarm v noci počuje rodič v inej miestnosti. Predvolene: vypnuté.';
  }

  @override
  String get alarmDokolaPotrebujeNerusit =>
      'Hrá dokola len so zapnutým prepínačom vyššie (alarm cez režim Nerušiť).';

  @override
  String get syncPanelTitle => 'Synchronizácia';

  @override
  String syncPanelPosledni(String when) {
    return 'Posledná synchronizácia: $when';
  }

  @override
  String get syncPanelVseOdeslano =>
      '✓ Všetko odoslané — v telefóne nič nečaká.';

  @override
  String syncPanelCeka(String popis) {
    return 'Čaká na odoslanie: $popis. Nič sa nemaže, aplikácia to skúša ďalej.';
  }

  @override
  String get syncPanelZjistuji => 'Zisťujem, čo čaká na odoslanie…';

  @override
  String get syncPanelNevime =>
      'Nepodarilo sa zistiť, čo čaká na odoslanie. Skúste odoslať znova.';

  @override
  String get syncPanelProbiha => 'Odosielam…';

  @override
  String get watchdogTitle => '⚠️ Sledovanie glykémie na pozadí nebeží';

  @override
  String watchdogBody(int minutes) {
    return 'GlucoBite už $minutes minút nezbiera dáta zo senzora. Alarmy (vrátane nočného hypo) sa teraz NEVYHODNOCUJÚ. Otvorte aplikáciu. Ak sa to opakuje, skontrolujte Nastavenia → Monitoring na pozadí a vypnutie optimalizácie batérie; pri telefónoch Xiaomi, Huawei, Honor, Oppo, Realme, OnePlus a Vivo aj Automatické spúšťanie.';
  }

  @override
  String get settingsDndNoAccessWarn =>
      'Bez povolenia „prístup k Nerušiť\" Android alarm umlčí.';

  @override
  String get settingsAllow => 'Povoliť';

  @override
  String get exactAlarmDenied =>
      '⛔ Systém aplikácii odoprel presné budíky — pripomienky dávky a poistka sledovania môžu prísť neskoro';

  @override
  String get profileIsfHelpBody =>
      'Určuje, o koľko mmol/L zníži 1 U inzulínu glykémiu.\n\nKde zistiť:\n• Od diabetológa (najpresnejšie)\n• Aplikácia odhadne z histórie (5+ korekcií)\n• Alebo Rule of 100: ISF = 100 / TDD\n\nPriorita: z histórie pre časť dňa > z histórie celodenný > ručný (len keď je zadaný) > Rule of 100\nTypické hodnoty: 1.5 – 4.0 mmol/L/U';

  @override
  String get profileLoadErrorTitle => 'Nepodarilo sa načítať profil';

  @override
  String get profileLoadErrorCheckConnection => 'Skontrolujte pripojenie.';

  @override
  String get profileLoadErrorNothingSaved =>
      'Kým sa profil nenačíta, nedá sa nič uložiť — nič sa neprepíše.';

  @override
  String get profileRetry => 'Skúsiť znova';

  @override
  String get accountTitle => 'Účet a identita';

  @override
  String get accountSaved => 'Účet uložený';

  @override
  String accountSaveFailed(String error) {
    return 'Nepodarilo sa uložiť: $error';
  }

  @override
  String get accountIdentitySection => 'Identita';

  @override
  String get accountFirstNameHint => 'napr. Ján';

  @override
  String get accountLastNameHint => 'napr. Novák';

  @override
  String accountMaxChars(int max) {
    return 'Max. $max znakov';
  }

  @override
  String get accountAddress => 'Adresa';

  @override
  String get accountAddressHint => 'Ulica, mesto, PSČ';

  @override
  String get accountLoginSection => 'Prihlasovacie údaje';

  @override
  String get accountUnavailable => 'Nedostupné';

  @override
  String get accountPrivacyNote =>
      '🔒 Údaje sú uložené iba na vašom serveri. Nie sú zdieľané s tretími stranami.';

  @override
  String get accountSave => 'Uložiť účet';

  @override
  String get accountPasswordChanged => 'Heslo bolo zmenené';

  @override
  String get accountChangePasswordTitle => 'Zmena hesla';

  @override
  String get accountCurrentPassword => 'Súčasné heslo';

  @override
  String get accountCurrentPasswordRequired => 'Zadajte súčasné heslo';

  @override
  String get accountPasswordMinHint => 'Aspoň 8 znakov';

  @override
  String get accountPasswordTooShort => 'Heslo musí mať aspoň 8 znakov';

  @override
  String get accountPasswordMustDiffer => 'Nové heslo musí byť odlišné';

  @override
  String get accountNewPasswordAgain => 'Nové heslo znova';

  @override
  String get accountChangePasswordButton => 'Zmeniť heslo';

  @override
  String get loginForcedLogoutTitle => 'Boli ste odhlásení';

  @override
  String get loginForcedLogoutBody =>
      'Aplikácia stratila prihlásenie k serveru. Odvtedy sa NEVYHODNOCUJÚ alarmy — vrátane nočného hypo. Prihláste sa, prosím, znova; monitorovanie sa potom spustí samo.';

  @override
  String get loginTemporaryError =>
      'Automatické prihlásenie sa teraz nepodarilo (asi bez siete). Prihlásenie v telefóne zostalo — skúste to znova, keď bude sieť, alebo sa prihláste nižšie.';

  @override
  String get loginRetry => 'Skúsiť znova';

  @override
  String get pendingSyncAttentionTitle => 'Vyžaduje pozornosť';

  @override
  String pendingSyncAttentionCatalog(int count) {
    return 'Katalóg jedál: $count — čaká na vaše rozhodnutie (úprava alebo rozdiel telefón × server).';
  }

  @override
  String pendingSyncAttentionHistory(int count) {
    return 'História záznamov: $count — server záznam neprijal, zostáva v telefóne.';
  }

  @override
  String pendingSyncAttentionStuck(int count, int days) {
    return '⚠ Nedá sa odoslať: $count — čaká dlhšie ako $days dní. Nič sa nemaže, aplikácia to skúša ďalej.';
  }

  @override
  String pendingSyncAttentionDoses(int count) {
    return '⚠ Dávky inzulínu: $count — server ich neprijal (napr. množstvo mimo rozsahu alebo čas v budúcnosti). Zostávajú v telefóne a v histórii — opravte ich alebo zmažte.';
  }

  @override
  String pendingSyncAttentionGlucose(int count) {
    return '⚠ Glykémia: $count — server hodnotu neprijal (mimo rozsahu alebo chybný čas). Zostáva v telefóne, na server sa už neposiela.';
  }

  @override
  String get pendingSyncOpenCatalog => 'Otvoriť katalóg jedál';

  @override
  String get pendingSyncOpenHistory => 'Otvoriť históriu záznamov';

  @override
  String get pendingSyncRetrySend => 'Skúsiť odoslať znova';

  @override
  String pendingSyncAttentionLinks(int count, int hours) {
    return '⚠ Priradenie dávky k jedlu: $count — čaká dlhšie ako $hours h. Nič sa nemaže, aplikácia to skúša ďalej; dôvod je nižšie.';
  }

  @override
  String get syncDuvodJidloOdmitnuto =>
      'server jedlo, ku ktorému dávka patrí, neprijal — priradenie čaká naň';

  @override
  String get syncDuvodJidloNeodeslano =>
      'jedlo ešte neodišlo na server — priradenie počká a odíde samo';

  @override
  String get syncDuvodDavkaNeodeslana =>
      'dávka ešte neodišla na server — priradenie počká a odíde samo';

  @override
  String get syncDuvodDavkaOdmitnuta =>
      'server dávku neprijal — priradenie čaká na ňu';

  @override
  String get syncDuvodDavkaBezId =>
      'server dávku ešte nepotvrdil (telefón nepozná jej číslo na serveri) — aplikácia ho dohľadáva sama';

  @override
  String get syncDuvodDavkaNaServeruNeni =>
      'server túto dávku nemá (pravdepodobne bola skôr zmazaná a znova načítaná z pera) — aplikácia ju sama nenaviaže';

  @override
  String get syncDuvodJidloSmazano =>
      'jedlo bolo v telefóne zmazané — priradenie nemá kam';

  @override
  String syncDuvodServerOdmitl(String kod) {
    return 'server záznam odmietol (chyba $kod)';
  }

  @override
  String get syncDuvodVypadek =>
      'výpadok spojenia alebo servera — aplikácia to skúša ďalej';

  @override
  String get syncDuvodNeznamy => 'dôvod nevieme (aplikácia ho nezaznamenala)';

  @override
  String syncCoUdelatJidlo(String cas) {
    return 'Čo urobiť: otvorte jedlo $cas v histórii záznamov, skontrolujte ho a uložte znova — alebo ťuknite na „Skúsiť odoslať znova“.';
  }

  @override
  String syncCoUdelatDavka(String cas) {
    return 'Čo urobiť: otvorte dávku $cas v histórii záznamov a skontrolujte ju (opravte ju alebo zmažte).';
  }

  @override
  String syncCoUdelatPriradit(String cas) {
    return 'Čo urobiť: otvorte dávku $cas v histórii záznamov a priraďte ju znova k správnemu jedlu.';
  }

  @override
  String get syncCoUdelatZnovu =>
      'Čo urobiť: ťuknite na „Skúsiť odoslať znova“.';

  @override
  String get syncCoUdelatNahlasit =>
      'Čo urobiť: dávka zostáva v telefóne; nahláste to prosím správcovi aplikácie — nič sa nezmazalo.';

  @override
  String get syncCoUdelatPockat =>
      'Čo urobiť: nič — odíde samo; keď to trvá dlho, ťuknite na „Skúsiť odoslať znova“.';

  @override
  String syncPolozkaJidlo(String nazev, String cas, String duvod) {
    return 'Jedlo „$nazev“ ($cas): $duvod.';
  }

  @override
  String syncPolozkaJidloBezNazvu(String cas, String duvod) {
    return 'Jedlo ($cas): $duvod.';
  }

  @override
  String syncPolozkaVazba(String cas, String duvod) {
    return 'Priradenie dávky z $cas k jedlu: $duvod.';
  }

  @override
  String syncPolozkaJine(String cas, String duvod) {
    return 'Záznam ($cas): $duvod.';
  }

  @override
  String syncPolozkyDalsi(int count) {
    return '… a ďalšie: $count';
  }

  @override
  String get syncZnovuOdesilam => 'Odosielam znova…';

  @override
  String get syncZnovuBezi =>
      'Synchronizácia už beží — počkajte chvíľku a potom sa pozrite na ikonu; keď bude stále svietiť, skúste to znova.';

  @override
  String syncZnovuOffline(int count) {
    return 'Ste offline. Vrátené do frontu: $count — odošle sa samo, keď bude pripojenie.';
  }

  @override
  String get syncZnovuChyba =>
      'Synchronizácia sa teraz nepodarila (sieť alebo server). Nič sa nezmazalo — skúste to znova neskôr.';

  @override
  String syncZnovuOdeslano(int count) {
    return 'Odoslané: $count.';
  }

  @override
  String syncZnovuBlokovano(int count, String duvod) {
    return 'Stále blokované: $count — $duvod.';
  }

  @override
  String syncZnovuCeka(int count, String duvod) {
    return 'Čaká: $count — $duvod.';
  }

  @override
  String get syncZnovuNicNevisi => 'Nič ďalšie nevisí.';

  @override
  String historieNenabiziSe(int pocet, int min) {
    return '📊 Z histórie sa zatiaľ neponúka — úspešne vyhodnotených jedál s vlastnou dávkou je len $pocet z $min potrebných.';
  }

  @override
  String get historieDuvodZadnyZaznam =>
      'Toto jedlo zatiaľ v histórii nemá žiadny záznam.';

  @override
  String historieDuvodCeka(int count) {
    return '⏳ Čaká na vyhodnotenie: $count — vyhodnotí sa samo, najskôr 4 h po jedle.';
  }

  @override
  String historieDuvodNelzePosoudit(int count) {
    return '❔ Nedá sa posúdiť: $count — po jedle chýbali dáta (typicky medzera v CGM), takže sa nepočítajú.';
  }

  @override
  String historieDuvodNeuspech(int count) {
    return '❌ Neúspešné: $count — glykémia po jedle nevyšla v cieli, do návrhu sa neberú.';
  }

  @override
  String historieDuvodSdileny(int count) {
    return '👥 Zdieľaný bolus: $count — jedna dávka na viac jedál, nedá sa rozdeliť.';
  }

  @override
  String historieDuvodBezDavky(int count) {
    return '💉 Bez vlastnej dávky: $count — k jedlu nebola priradená žiadna dávka (len korekcia alebo dávka k inému jedlu).';
  }

  @override
  String historieDuvodJinaSkupina(int count) {
    return '🔀 Iné množstvo aktívneho inzulínu: $count — aplikácia teraz berie len jedlá s podobným aktívnym inzulínom, ako máte teraz.';
  }

  @override
  String historieDuvodPribude(int min) {
    return 'Ponúkne sa samo, keď bude $min úspešných jedál s vlastnou dávkou.';
  }

  @override
  String get historieDuvodBezMealId =>
      '📊 Z histórie sa neponúka: jedlo nemá číslo na serveri (nie je v katalógu alebo sa ešte neodoslalo), históriu k nemu aplikácia nenájde.';

  @override
  String historieDuvodServerNeposila(int pocet, int min) {
    return '📊 Z histórie sa zatiaľ neponúka (započítané $pocet z $min potrebných jedál). Prečo presne, nevieme — server dôvod neposiela (staršia verzia servera).';
  }

  @override
  String historieDuvodNespocitano(int pocet, int min) {
    return '📊 Z histórie sa zatiaľ neponúka (započítané $pocet z $min potrebných jedál). Prečo presne, teraz nevieme — server dôvod tentoraz nespočítal; skúste to neskôr znova.';
  }

  @override
  String get bloodPressureErrorBothRequired =>
      'Zadajte systolický aj diastolický tlak (celé čísla).';

  @override
  String bloodPressureErrorSysRange(int min, int max) {
    return 'Systolický musí byť $min–$max mmHg.';
  }

  @override
  String bloodPressureErrorDiaRange(int min, int max) {
    return 'Diastolický musí byť $min–$max mmHg.';
  }

  @override
  String get bloodPressureErrorSysNotAboveDia =>
      'Zadajte platné hodnoty (systolický > diastolický)';

  @override
  String bloodPressureErrorPulseRange(int min, int max) {
    return 'Pulz musí byť $min–$max úderov/min.';
  }

  @override
  String bloodPressureErrorNoteTooLong(int max) {
    return 'Poznámka je dlhšia ako $max znakov.';
  }

  @override
  String bloodPressureSaveFailed(String error) {
    return 'Meranie sa neuložilo: $error';
  }

  @override
  String get bloodPressureSaved => 'Meranie uložené';

  @override
  String get bloodPressureTitle => '🩺 Meranie krvného tlaku';

  @override
  String get bloodPressureSystolicLabel => 'Systolický (mmHg)';

  @override
  String get bloodPressureDiastolicLabel => 'Diastolický (mmHg)';

  @override
  String get bloodPressurePulseLabel => 'Pulz (bpm) — voliteľné';

  @override
  String get bloodPressureNoteLabel => 'Poznámka (voliteľné)';

  @override
  String get bloodPressureClassNormal => '🟢 Normálny (<120/80)';

  @override
  String get bloodPressureClassElevated => '🟡 Zvýšený (120-129/<80)';

  @override
  String get bloodPressureClassHyper1 => '🟠 Hypertenzia st.1 (130-139/80-89)';

  @override
  String get bloodPressureClassHyper2 => '🔴 Hypertenzia st.2 (≥140/≥90)';

  @override
  String get bloodPressureReference =>
      'Normálny: <120/80\nZvýšený: 120-129/<80\nHypertenzia st.1: 130-139/80-89\nHypertenzia st.2: ≥140/≥90\nCieľ ADA 2025 (DM1): <130/80';

  @override
  String get bloodPressureSave => 'Uložiť meranie';

  @override
  String settingsRestoreVaultNotSaved(String items) {
    return 'Prahy alarmov sú obnovené zo zálohy, ale $items sa do telefónu nepodarilo uložiť (zabezpečené úložisko telefónu nefunguje). Skontrolujte ich v Nastaveniach.';
  }

  @override
  String get settingsRestoreNotVerified =>
      'Nastavenia zatiaľ neboli overené voči serveru';

  @override
  String get settingsRestoreDownloadFailed =>
      'Nastavenia sa nepodarilo stiahnuť zo servera';

  @override
  String get settingsRestoreMaybeDefaults =>
      '— prahy alarmov nižšie môžu byť PREDVOLENÉ, nie vaše';

  @override
  String get settingsRestoreRetryAuto => 'Skúsime to znova automaticky.';

  @override
  String settingsRestoreFailuresInRow(int count) {
    return '$count× po sebe';
  }

  @override
  String get settingsRestoreRetrying => 'Skúšam…';

  @override
  String get settingsRestoreRetryNow => 'Skúsiť teraz';

  @override
  String get settingsRestoreKeySensorType => 'typ senzora';

  @override
  String get settingsRestoreKeyPenType => 'typ pera';

  @override
  String get settingsRestoreKeyGlucoseUnit => 'jednotku glykémie';

  @override
  String settingsRestoreListAnd(String list, String last) {
    return '$list a $last';
  }

  @override
  String get wizardV2TargetRestoreRecommended => 'Obnoviť odporúčané';

  @override
  String get wizardV2ProfileSavePartial =>
      'Meno a váha uložené, ICR/ISF zatiaľ NIE — profil sa nepodarilo načítať. Môžete pokračovať, ale ICR/ISF uložte znova.';

  @override
  String get bolusOfferNotOfferedOffline =>
      'Jedlo uložené offline 💾 — synchronizuje sa po pripojení. Odporúčanie bolusu nie je bez siete k dispozícii.';

  @override
  String get bolusOfferNotOfferedTooOld =>
      'Jedlo zaznamenané spätne. Odporúčanie bolusu nie je k dispozícii pre jedlá staršie ako 1 hodina.';

  @override
  String get bolusOfferNotOfferedNoCarbs =>
      'Jedlo uložené. Odporúčanie dávky neponúkam — pri jedle chýbajú sacharidy a aplikácia k nemu nemá históriu. Doplňte sacharidy v katalógu.';

  @override
  String get quickAddMealNoCarbsSaved =>
      'Jedlo uložené. Má 0 g sacharidov, takže dávku na jedlo neponúkam.';

  @override
  String dashboardTirSection(int hours) {
    return 'Čas v rozmedzí — $hours h';
  }

  @override
  String get dashboardAppointmentSection => 'Kontrola u lekára';

  @override
  String get dashboardAlarmsFollowThisSensor =>
      'Alarmy GlucoBite teraz strážia podľa tohto senzora.';

  @override
  String get dashboardLegendInsulin => 'Inzulín';

  @override
  String get dashboardLegendMeal => 'Jedlo';

  @override
  String dashboardChartTarget(String low, String high, String mode) {
    return 'Cieľ $low–$high · $mode';
  }

  @override
  String get dashboardChartSmoothed => 'Vyhladené';

  @override
  String get dashboardChartRaw => 'Surové dáta';

  @override
  String get dashboardBothSensorsActive => 'Oba senzory aktívne';

  @override
  String dashboardStaleDataMinutes(int minutes) {
    return 'Staré dáta · pred $minutes min · čakám na nové čítanie';
  }

  @override
  String dashboardStaleDataHours(int hours) {
    return 'Staré dáta · pred $hours h · čakám na nové čítanie';
  }

  @override
  String dashboardStaleDataDays(int days) {
    return 'Staré dáta · pred $days d · čakám na nové čítanie';
  }

  @override
  String cgmPriorityPromptQuestionTwo(String labels) {
    return 'Vidím dva senzory ($labels) — ktorý je pre vás hlavný? Podľa neho sa budú riadiť alarmy, dávky aj graf.';
  }

  @override
  String cgmPriorityPromptQuestionMany(String labels) {
    return 'Vidím niekoľko senzorov ($labels) — ktorý je pre vás hlavný? Podľa neho sa budú riadiť alarmy, dávky aj graf.';
  }

  @override
  String get cgmPriorityPromptInterim =>
      'Kým nevyberiete, alarmy GlucoBite strážia všetky senzory.';

  @override
  String get cgmPriorityPromptLater => 'Neskôr';

  @override
  String get cgmPriorityPromptReminder =>
      'Alarmy strážia oba senzory — vyberte prioritný';

  @override
  String get dashboardPrimeDoseLabel => 'test prietoku';

  @override
  String get dashboardDoseRapid => 'Rýchly';

  @override
  String get dashboardDoseLong => 'Pomalý';

  @override
  String get morningStrainComponentTemperature => 'teplota';

  @override
  String get morningStrainComponentSleep => 'spánok';

  @override
  String get morningStrainComponentRestingHr => 'pokojový tep';

  @override
  String get morningStrainComponentReadiness => 'pripravenosť';

  @override
  String morningStrainDataFrom(int day, int month) {
    return 'Dáta z $day. $month. — nie z dnešnej noci';
  }

  @override
  String get morningStrainNightUnknown => 'Nevieme, z ktorej noci dáta sú';

  @override
  String get morningStrainRiskHigh => 'vysoké riziko';

  @override
  String get morningStrainRiskElevated => 'zvýšené riziko';

  @override
  String get morningStrainRiskMild => 'mierne riziko';

  @override
  String get morningStrainRiskLow => 'nízke riziko';

  @override
  String morningStrainTitle(int score) {
    return 'Ranná predikcia: $score/100';
  }

  @override
  String morningStrainMissing(String components) {
    return 'Chýba: $components';
  }

  @override
  String get dashboardStatAvg => 'Priem';

  @override
  String rescueErrorMaxPieces(int max) {
    return 'Najviac $max ks. Viac? Zadajte gramy v „Mimoriadne iná liečba“.';
  }

  @override
  String rescueErrorMaxGrams(int max) {
    return 'Najviac $max g.';
  }

  @override
  String rescueErrorMaxGramsTotal(int max) {
    return 'Najviac $max g celkom.';
  }

  @override
  String get rescueTimeYesterday => 'včera';

  @override
  String get isfDisagreeTitle => 'Ručné ISF × z histórie';

  @override
  String get isfDisagreeDeleteManual => 'Zmazať ručné';

  @override
  String get isfDisagreeEdit => 'Upraviť';

  @override
  String get isfDisagreeKeep => 'Ponechať';

  @override
  String get isfDisagreeDeleted => 'Ručné ISF zmazané.';

  @override
  String get isfDisagreeKept => 'Dobre, ručné ISF ponechávam.';

  @override
  String get isfDisagreeSaveFailed =>
      'Voľbu sa nepodarilo uložiť — opýtam sa znova nabudúce.';

  @override
  String get cgmConnectAccountChanged =>
      'Medzitým sa zmenil účet — pripojte senzor znova.';

  @override
  String get insulinPensAutoPrimeTitle => 'Automaticky rozpoznať prietok pera';

  @override
  String insulinPensAutoPrimeInfo(String units, int minutes) {
    return 'Prietok pera (test prietoku) pero zapíše ako dávku. Keď je zapnuté: záznam do $units U, po ktorom do $minutes min nasleduje ďalší záznam z tohto pera, aplikácia označí ako prietok pera — nezapočíta sa do aktívneho inzulínu (zo zásoby v pere sa odpočíta ďalej). Platí len pre dávky načítané z pera, nie pre ručné zápisy.';
  }

  @override
  String get insulinPensAutoPrimeMaxLabel => 'Prietok pera najviac';

  @override
  String get insulinPensAutoPrimeWindowLabel => 'Ďalšia dávka do';

  @override
  String insulinPensAutoPrimeWindowValue(int minutes) {
    return '$minutes min';
  }

  @override
  String get insulinPensAutoPrimeUndoHint =>
      'Po skene uvidíte, čo sa označilo, a dá sa to vrátiť. Posledný záznam, za ktorým zatiaľ nič nie je, sa neoznačí — rozhodne až ďalší sken.';

  @override
  String penScanAutoPrimeMarked(String units, String time) {
    return 'Prvý záznam ($units U, $time) označený ako prietok pera.';
  }

  @override
  String penScanAutoPrimeMarkedMany(int count) {
    return 'Označené ako prietok pera: $count.';
  }

  @override
  String get penScanAutoPrimeUndo => 'Vrátiť';

  @override
  String penScanAutoPrimeUndone(String units) {
    return 'Vrátené — $units U sa počíta ako dávka.';
  }

  @override
  String get penScanAutoPrimeFootnote =>
      'Prietok pera sa nepočíta do aktívneho inzulínu. Zmeniť to ide aj v histórii záznamov.';

  @override
  String get penScanAutoPrimeUndoFailed =>
      'Vrátenie sa nepodarilo — zrušte označenie v histórii záznamov (Prietok pera).';

  @override
  String get recordHistoryPrimeLabel => 'prietok pera';

  @override
  String get recordHistoryPrimeAutoLabel => 'prietok pera (automaticky)';

  @override
  String get penReadEchoPlusWarning =>
      'Pero čítajte s kolieskom na 0, po dokončenej dávke a nie rýchlo po sebe s inou aplikáciou.';

  @override
  String get penReadTransferring =>
      'Čítam pero… držte ho pri telefóne, kým nebude hotovo.';

  @override
  String get penReadTimeoutNoPen =>
      'Pero sa nepodarilo zachytiť. Priložte ho k telefónu a skúste to znova.';

  @override
  String penReadRetryIn(int seconds) {
    return 'Skúsiť znova (o $seconds s)';
  }

  @override
  String penReadWaitBeforeNext(int seconds) {
    return 'Chvíľu počkajte pred ďalším čítaním pera ($seconds s)…';
  }

  @override
  String get penReadAlreadyRunning => 'Čítanie pera už prebieha.';

  @override
  String get penReadPenEnded =>
      'Pero spojenie ukončilo. Počkajte chvíľu a skúste to znova.';

  @override
  String penReadUnknownTitle(int count) {
    return 'Dávky bez veľkosti: $count';
  }

  @override
  String get penReadUnknownBody =>
      'Pero zaznamenalo čas dávky, ale nie počet jednotiek. Tieto dávky sa NEpočítajú do IOB — doplňte jednotky, ak ich poznáte. Dávku neopakujte, zmerajte glykémiu.';

  @override
  String penReadUnknownItem(String time) {
    return 'Dávka $time — veľkosť neznáma';
  }

  @override
  String get penReadUnknownFill => 'Doplniť';

  @override
  String get penReadUnknownDismiss => 'Nebola to dávka';

  @override
  String penReadUnknownOld(int count) {
    return 'Staršie záznamy bez veľkosti (viac ako 14 dní): $count — neprenesené.';
  }

  @override
  String get penReadNoKnownSizeDoses => 'Žiadne nové dávky so známou veľkosťou';

  @override
  String penReadIobUnknownWarning(int hours) {
    return 'V posledných $hours h je dávka neznámej veľkosti — IOB môže byť vyššie.';
  }

  @override
  String get penReadUnknownSectionTitle => 'Dávky neznámej veľkosti';

  @override
  String get penReadModelLabel => 'Model pera';

  @override
  String get penReadModelUnknown => 'Neviem';

  @override
  String get penReadEchoPlusTileDesc =>
      'NFC chytré pero s pamäťou dávok (krok 0,5 U)';

  @override
  String get penReadAutoPrimeUndoAll => 'Vrátiť celé načítanie';

  @override
  String penReadAutoPrimeWizardMarked(int count) {
    return 'Automaticky označené ako prestrek: $count';
  }

  @override
  String get penReadAutoPrimeWizardUndone =>
      'Označenie prestrekov z tohto načítania bolo vrátené — záznamy sa počítajú ako dávky.';

  @override
  String get penReadAutoPrimeWizardHint =>
      'Pravidlo platí aj pre toto prvé načítanie. Každé označenie pôjde vrátiť.';

  @override
  String get t1aRegisterInviteCodeTooLong =>
      'Pozývací kód má zvyčajne 16 znakov — vložte len samotný kód.';

  @override
  String get t1aCgmConsentTitle => 'Súhlas s prepojením senzora';

  @override
  String get t1aCgmConsentWhy =>
      'Glykémie zo senzora sťahujeme z cloudu výrobcu (Dexcom Share alebo LibreLinkUp) — to je služba tretej strany. Aby sme sa k nej mohli pripojiť, potrebujeme váš výslovný súhlas s prepojením so službami tretích strán.';

  @override
  String get t1aCgmConsentWithout =>
      'Bez súhlasu môžete v sprievodcovi pokračovať, senzor sa však teraz nepripojí a glykémie zo senzora (a s nimi ani upozornenia na nízku glykémiu) do aplikácie chodiť nebudú. Súhlas môžete udeliť aj neskôr v Nastaveniach → „Souhlasy a soukromí dat“ (súhlasy a súkromie dát).';

  @override
  String get t1aCgmConsentShowText => 'Celé znenie súhlasu';

  @override
  String get t1aCgmConsentCheckbox =>
      'Súhlasím s prepojením so službami tretích strán';

  @override
  String get t1aCgmConsentGranted =>
      'Súhlas s prepojením je udelený — senzor môžete pripojiť.';

  @override
  String get t1aCgmConsentLoadFailed =>
      'Znenie súhlasu sa nepodarilo načítať. Skontrolujte pripojenie k internetu a skúste to znova. V sprievodcovi môžete aj tak pokračovať.';

  @override
  String get t1aCgmConsentRetry => 'Skúsiť znova';

  @override
  String get t1aCgmConsentSaveFailed =>
      'Súhlas sa nepodarilo uložiť. Skontrolujte pripojenie a skúste to prosím znova.';

  @override
  String get t1aSupplyStockInsulinQuestion =>
      'Koľko náplní (alebo jednorazových pier) máte doma navyše — okrem tej, ktorú máte práve v pere?';

  @override
  String get t1aSupplyStockInsulinQuantity =>
      'Náplne / perá navyše (bez tej v pere)';

  @override
  String get t1aChartSmoothingInfoTitle => 'Vyhladené / Surové dáta';

  @override
  String get t1aChartSmoothingInfoBody =>
      'Vyhladené: krivka v grafe je len pre oko uhladená váženým kĺzavým priemerom susedných meraní. Najnovší a najstarší bod sa neposúvajú.\n\nSurové dáta: každé meranie tak, ako prišlo zo senzora.\n\nAktuálna hodnota hore, uložené dáta, štatistiky aj upozornenia pracujú vždy s nameranými hodnotami — vyhladenie mení len vzhľad krivky. Prepnúť sa dá v Nastaveniach → Vyhladzovať CGM krivku.';

  @override
  String t1fAccentSubtitle(String name) {
    return 'Farba zvýraznenia: $name';
  }

  @override
  String get t1fAccentSheetTitle => 'Farba zvýraznenia';

  @override
  String get t1fAccentSheetNote =>
      'Mení tlačidlá, prepínače a zvýraznenia. Farby glykémie, alarmov a upozornení zostávajú vždy rovnaké.';

  @override
  String get t1fAccentCopper => 'Medená (predvolená)';

  @override
  String get t1fAccentLavender => 'Levanduľová';

  @override
  String get t1fAccentBlue => 'Modrá';

  @override
  String get t1fAccentTeal => 'Tyrkysová';

  @override
  String get t1fAccentRose => 'Ružová';

  @override
  String get t2aDashEditTitle => 'Upraviť prehľad';

  @override
  String get t2aDashEditFixedTitle => 'Vždy hore';

  @override
  String get t2aDashEditFixedBody =>
      'Tieto časti nejde skryť ani presunúť: aktuálna glykémia (vrátane upozornení pri nej), liečba hypoglykémie, pruh „aplikácia nebeží naplno“ a upozornenie na možnú chorobu.';

  @override
  String get t2aDashEditCardsTitle => 'Karty — poradie zmeníte ťahaním za ☰';

  @override
  String get t2aDashEditHidden => 'Skryté';

  @override
  String get t2aDashEditWarningNote => 'Pri varovaní sa ukáže aj skrytá';

  @override
  String get t2aDashEditReset => 'Obnoviť predvolené';

  @override
  String get t2aDashEditResetDone => 'Prehľad je opäť v predvolenom stave.';

  @override
  String get t2aDashEditDragHandle => 'Presunúť kartu';

  @override
  String get t2aDashCardIob => 'Aktívny inzulín (IOB)';

  @override
  String get t2aDashCardCartridge => 'Inzulín v náplni pera';

  @override
  String get t2aDashCardSensor => 'Životnosť senzora';

  @override
  String get t2aDashCardSupplies => 'Dochádzajúce zásoby';

  @override
  String get t2aDashCardGarmin => 'Hodinky Garmin';

  @override
  String get t2aDashCardOura => 'Oura — pripravenosť';

  @override
  String get t2aDashCardMorningStrain => 'Ranná záťaž';

  @override
  String get t2aDashCardTir => 'Čas v cieľovom rozmedzí (TIR)';

  @override
  String get t2aDashCardAppointment => 'Najbližšia kontrola u lekára';

  @override
  String get t2aDashCardRecent => 'Posledné záznamy';

  @override
  String t2aDashFooterHidden(int count) {
    return 'Skryté karty: $count · Upraviť';
  }

  @override
  String get t2aDashHiddenShownWarning =>
      'Skrytá karta — zobrazuje sa kvôli varovaniu';

  @override
  String get t2aGarminTitle => 'Hodinky Garmin';

  @override
  String get t2aGarminSlotsTitle => 'Karta Garmin — 4 hodnoty';

  @override
  String get t2aGarminSlotsHint =>
      'Vyberte, ktoré 4 hodnoty z hodiniek chcete vidieť na prehľade. Keď hodinky hodnotu neposlali, ukáže sa „—“.';

  @override
  String t2aGarminSlotLabel(int n) {
    return 'Miesto $n';
  }

  @override
  String t2aDurMinutes(int n) {
    return '$n min';
  }

  @override
  String t2aDurHours(int n) {
    return '$n h';
  }

  @override
  String t2aDurDays(int n) {
    return '$n d';
  }

  @override
  String t2aAgo(String ago) {
    return 'pred $ago';
  }

  @override
  String t2aGarminNoDataFor(String ago) {
    return '⚠ hodinky neposlali dáta $ago (nie sú na ruke?)';
  }

  @override
  String get t2aGarminYesterday => 'včera';

  @override
  String get t2aGarminMetricHeartRate => 'TF (pulz)';

  @override
  String get t2aGarminMetricBodyBattery => 'Body Battery (energia tela)';

  @override
  String get t2aGarminMetricStress => 'Stres';

  @override
  String get t2aGarminMetricSteps => 'Kroky';

  @override
  String get t2aGarminMetricRestingHr => 'Pokojový pulz (priemer 7 dní)';

  @override
  String get t2aGarminMetricCalories => 'Kalórie';

  @override
  String get t2aGarminMetricFloors => 'Poschodia';

  @override
  String get t2aGarminMetricActiveMinutes => 'Aktívne minúty';

  @override
  String get t2aGarminMetricRespiration => 'Dych';

  @override
  String get t2aGarminMetricSpo2 => 'SpO₂';

  @override
  String get t2aGarminMetricDistance => 'Vzdialenosť';

  @override
  String get t2aGarminStressCalm => 'Pokojný';

  @override
  String get t2aGarminStressLow => 'Nízky';

  @override
  String get t2aGarminStressMedium => 'Stredný';

  @override
  String get t2aGarminStressHigh => 'Vysoký';

  @override
  String get t2aSettingsEditDashboard => 'Upraviť prehľad';

  @override
  String get t2aSettingsEditDashboardSub =>
      'Poradie a skrývanie kariet, hodnoty z hodiniek Garmin';

  @override
  String get t2cMenuImportAi => 'Import z AI';

  @override
  String get t2cMenuExport => 'Exportovať katalóg';

  @override
  String get t2cNutritionSectionTitle => 'Výživa (voliteľné)';

  @override
  String get t2cNutritionSectionHint =>
      'Hodnoty na predvolenú porciu. Prázdne pole = neviem. Do výpočtu dávky sa nezapočítavajú.';

  @override
  String get t2cKcalLabel => 'Energia (kcal)';

  @override
  String get t2cProteinLabel => 'Bielkoviny (g)';

  @override
  String get t2cFatLabel => 'Tuky (g)';

  @override
  String get t2cFiberLabel => 'Vláknina (g)';

  @override
  String get t2cPortionGramsLabel => 'Hmotnosť porcie (g)';

  @override
  String t2cNutritionMaxError(String max) {
    return 'Najviac $max';
  }

  @override
  String get t2cFromImportBadge => 'z importu';

  @override
  String t2cKcalShort(String value) {
    return '$value kcal';
  }

  @override
  String t2cCarbsShort(String value) {
    return 'S $value g';
  }

  @override
  String t2cProteinShort(String value) {
    return 'B $value g';
  }

  @override
  String t2cFatShort(String value) {
    return 'T $value g';
  }

  @override
  String t2cFiberShort(String value) {
    return 'V $value g';
  }

  @override
  String get t2cImportTitle => 'Import katalógu z AI';

  @override
  String get t2cImportIntro =>
      'Katalóg jedál si môžete nechať pripraviť umelou inteligenciou (napr. ChatGPT) mimo aplikácie. 1) Skopírujte prompt a vložte ho do AI spolu so zoznamom svojich jedál. 2) Odpoveď AI uložte ako súbor .json, alebo ju rovno skopírujte. 3) Vyberte súbor alebo vložte text zo schránky — aplikácia ho skontroluje a ukáže náhľad. Nič sa neuloží, kým import nepotvrdíte.';

  @override
  String get t2cImportWarning =>
      '⚠️ Sacharidy z importu sa použijú v návrhu dávky ako pri každom inom jedle z katalógu — hodnoty v náhľade preto skontrolujte. Fotky sa neimportujú.';

  @override
  String get t2cImportCopyPrompt => 'Skopírovať prompt';

  @override
  String get t2cImportPromptCopied =>
      'Prompt je v schránke — vložte ho do AI a doplňte svoje jedlá.';

  @override
  String get t2cImportShareSample => 'Zdieľať vzorový súbor';

  @override
  String get t2cSampleSubject => 'GlucoBite — vzorový súbor katalógu jedál';

  @override
  String get t2cImportPickFile => 'Vybrať súbor (.json)';

  @override
  String get t2cImportPaste => 'Vložiť zo schránky';

  @override
  String get t2cImportClipboardEmpty => 'V schránke nie je žiadny text.';

  @override
  String get t2cImportPickerUnavailable =>
      'Výber súboru v tejto verzii aplikácie nejde. Otvorte súbor, skopírujte jeho obsah a použite „Vložiť zo schránky“.';

  @override
  String get t2cImportReadError => 'Súbor sa nepodarilo prečítať.';

  @override
  String get t2cImportNotJson => 'Vyberte súbor s príponou .json.';

  @override
  String get t2cImportOfflineError =>
      'Bez pripojenia k internetu import nejde. Nič sa nezmenilo — skúste to, keď budete online.';

  @override
  String get t2cFileErrJson =>
      'Text nie je platný JSON. Skontrolujte, že obsahuje iba JSON bez textu okolo.';

  @override
  String get t2cFileErrFormat =>
      'Súbor nemá formát katalógu GlucoBite (chýba „format“: „glucobite-meal-catalog“ alebo zoznam „items“).';

  @override
  String t2cFileErrUnknownField(String field) {
    return 'Súbor obsahuje neznáme pole „$field“.';
  }

  @override
  String get t2cFileErrVersion =>
      'Nepodporovaná verzia formátu (aplikácia vie iba verziu 1).';

  @override
  String t2cFileErrTooMany(String count) {
    return 'Súbor má $count položiek, naraz ide najviac 500.';
  }

  @override
  String get t2cFileErrTooLarge => 'Súbor je príliš veľký (najviac 1 MiB).';

  @override
  String get t2cFileErrRateLimited =>
      'Príliš veľa importov za sebou. Skúste to o 10 minút.';

  @override
  String get t2cFileErrServerOld =>
      'Server import zatiaľ nevie (čaká na aktualizáciu servera). Nič sa nezmenilo.';

  @override
  String get t2cFileErrServer =>
      'Server teraz požiadavku nespracoval. Nič sa nezmenilo — skúste to neskôr.';

  @override
  String get t2cPreviewTitle => 'Náhľad importu';

  @override
  String t2cPreviewCounts(String total, String selected) {
    return 'Položiek v súbore: $total · vybrané: $selected';
  }

  @override
  String t2cPreviewDuplicate(String name) {
    return 'V katalógu už je „$name“ — predvolene sa preskočí. Zaškrtnutím doplníte iba prázdne polia.';
  }

  @override
  String t2cPreviewRejected(String reason) {
    return 'Odmietnuté: $reason';
  }

  @override
  String t2cPreviewImportButton(String count) {
    return 'Importovať vybrané ($count)';
  }

  @override
  String get t2cPreviewCancel => 'Späť';

  @override
  String get t2cWarnMacrosOverGrams =>
      'Živiny spolu vážia viac ako celá porcia — skontrolujte.';

  @override
  String get t2cWarnCarbsNearlyAll =>
      'Sacharidy tvoria takmer celú porciu — sedí to?';

  @override
  String get t2cWarnKcalMismatch =>
      'Kalórie nesedia so živinami (rozdiel nad 25 %) — skontrolujte.';

  @override
  String get t2cWarnNoGrams =>
      'Porcia v kusoch bez hmotnosti v gramoch — hodnoty nejde overiť.';

  @override
  String get t2cWarnNoCarbs =>
      'Chýbajú sacharidy — pri tomto jedle nepôjde vypočítať dávku z gramov.';

  @override
  String get t2cReasonItemInvalid => 'položka nie je objekt';

  @override
  String t2cReasonUnknownField(String field) {
    return 'neznáme pole „$field“';
  }

  @override
  String t2cReasonMissingField(String field) {
    return 'chýba povinné pole „$field“';
  }

  @override
  String get t2cReasonNameInvalid => 'názov nie je text';

  @override
  String get t2cReasonNameLength => 'názov musí mať 2–120 znakov';

  @override
  String get t2cReasonNameForbidden =>
      'názov obsahuje zakázané znaky (HTML, odkaz alebo neviditeľné znaky)';

  @override
  String get t2cReasonUnit => 'jednotka musí byť g, ml, ks alebo porce';

  @override
  String t2cReasonNumber(String field) {
    return 'pole „$field“ musí byť číslo alebo null (nie text)';
  }

  @override
  String t2cReasonRange(String field) {
    return 'pole „$field“ je mimo povoleného rozsahu';
  }

  @override
  String t2cReasonExceeds(String field) {
    return '„$field“ je viac, než koľko váži celá porcia';
  }

  @override
  String get t2cReasonMacrosExceed =>
      'sacharidy, bielkoviny a tuky spolu vážia viac ako porcia';

  @override
  String get t2cReasonGramsMismatch =>
      'pri jednotke g musí hmotnosť porcie zodpovedať veľkosti porcie';

  @override
  String t2cReasonDupFile(String number) {
    return 'rovnaký názov už je v súbore (položka č. $number)';
  }

  @override
  String get t2cReasonDupExisting => 'už je v katalógu';

  @override
  String get t2cReasonDupUnsynced =>
      'rovnaké jedlo v telefóne ešte čaká na synchronizáciu — importujte až po nej';

  @override
  String get t2cReasonNothingToFill =>
      'existujúca položka nemá prázdne polia na doplnenie';

  @override
  String get t2cReasonFillPortion =>
      'porcia v katalógu je iná — hodnoty nejde doplniť';

  @override
  String get t2cReasonCarbsLimit =>
      'sacharidy prekračujú váš bezpečnostný strop';

  @override
  String get t2cReasonGeneric => 'položku nešlo spracovať';

  @override
  String get t2cServerCheckTitle => 'Kontrola serverom';

  @override
  String t2cServerCheckBody(String count) {
    return 'Server by $count z vybraných položiek neprijal (zoznam nižšie). Importovať ostatné?';
  }

  @override
  String get t2cServerCheckContinue => 'Importovať ostatné';

  @override
  String get t2cServerNothing =>
      'Server by žiadnu z vybraných položiek neprijal — nič sa neimportovalo.';

  @override
  String get t2cImportChecking => 'Kontrolujem na serveri…';

  @override
  String get t2cImportRunning => 'Importujem…';

  @override
  String get t2cSummaryTitle => 'Výsledok importu';

  @override
  String t2cSummaryCounts(
      String created, String filled, String skipped, String rejected) {
    return 'Vytvorené $created · doplnené $filled · preskočené $skipped · odmietnuté $rejected';
  }

  @override
  String get t2cSummarySyncNote =>
      'Nové jedlá sa v katalógu objavia po synchronizácii (spustila sa sama) a budú mať značku „z importu“.';

  @override
  String get t2cSummaryDone => 'Hotovo';

  @override
  String get t2cStatusCreated => 'vytvorené';

  @override
  String t2cStatusFilled(String fields) {
    return 'doplnené: $fields';
  }

  @override
  String get t2cStatusSkipped => 'preskočené';

  @override
  String get t2cStatusNotSelected => 'preskočené (nevybrané)';

  @override
  String get t2cStatusRejected => 'odmietnuté';

  @override
  String get t2cStatusUnknown => '❔ nevieme — server k položke nič nevrátil';

  @override
  String get t2cImportUncertain =>
      'Spojenie sa prerušilo a nevieme, či import prebehol. Po synchronizácii skontrolujte katalóg. Opakovaný import už vytvorené položky preskočí ako duplicity.';

  @override
  String get t2cExportRunning => 'Exportujem katalóg…';

  @override
  String t2cExportError(String reason) {
    return 'Export sa nepodaril: $reason';
  }

  @override
  String get t2cExportOffline => 'Bez pripojenia k internetu export nejde.';

  @override
  String get t2cExportSubject => 'GlucoBite — katalóg jedál';

  @override
  String get t2cStatsDay => 'Deň';

  @override
  String get t2cDayPrev => 'Predchádzajúci deň';

  @override
  String get t2cDayNext => 'Ďalší deň';

  @override
  String get t2cDayToday => 'Dnes';

  @override
  String get t2cDayYesterday => 'Včera';

  @override
  String get t2cDayOtherStatsNote =>
      'Ostatné štatistiky sa počítajú za dlhšie obdobie — nájdete ich v rozsahu Týždeň, Mesiac alebo 3 mesiace.';

  @override
  String get t2cNutritionCardTitle => 'Výživa';

  @override
  String get t2cNutritionNoMeals => 'V tento deň nie je zapísané žiadne jedlo.';

  @override
  String t2cNutritionIncomplete(String total, String known) {
    return 'Z $total jedál má údaje $known.';
  }

  @override
  String t2cNutritionAtLeast(String value) {
    return 'najmenej $value';
  }

  @override
  String t2cNutritionMissingFor(String count) {
    return '$count bez údaja';
  }

  @override
  String get t2cNutritionUnknown => 'neviem';

  @override
  String get t2cNutritionLocalSource =>
      'Spočítané z telefónu (server teraz nebol k dispozícii alebo ešte nemá všetky jedlá).';

  @override
  String get t2cNutritionNotInDose =>
      'Iba na prehľad — do výpočtu dávky sa nezapočítava.';

  @override
  String get t2cNutritionLoadFailed =>
      'Výživu za tento deň sa nepodarilo načítať.';

  @override
  String get t2cNutrientKcal => 'Energia';

  @override
  String get t2cNutrientCarbs => 'Sacharidy';

  @override
  String get t2cNutrientProtein => 'Bielkoviny';

  @override
  String get t2cNutrientFat => 'Tuky';

  @override
  String get t2cNutrientFiber => 'Vláknina';

  @override
  String get b7SettingsInsulinSection => 'Inzulín a perá';

  @override
  String get b7ShowPrimeTitle => 'Zobrazovať test prietoku pera';

  @override
  String get b7ShowPrimeSubtitle =>
      'Test prietoku pred dávkou. Vypnuté: v Denníku a v Posledných záznamoch je namiesto nich len sivý riadok „N testov prietoku skrytých“. Do zásob sa počíta ďalej, do IOB nie.';

  @override
  String b7PrimesHidden(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count testov prietoku skrytých',
      few: '$count testy prietoku skryté',
      one: '$count test prietoku skrytý',
    );
    return '$_temp0';
  }

  @override
  String get b7PrimesShow => 'zobraziť';

  @override
  String get b7DayPickTooltip => 'Vybrať deň v kalendári';

  @override
  String get b7DayPickHelp => 'Vyberte deň';

  @override
  String get b8FoodSourceBls => 'Všeobecná tabuľka (BLS)';

  @override
  String get b8FoodBlsAverageNote =>
      'Priemerná hodnota zo všeobecnej tabuľky, nie z obalu výrobku. Overte ju podľa svojej porcie, etikety alebo receptu.';

  @override
  String get b8FoodConfBlsTable => 'Tabuľkové';

  @override
  String get b8FoodConfBlsRecipe => 'Priemer (recept)';

  @override
  String get b8FoodAttributionBls =>
      'Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut (blsdb.de) — licencia CC BY 4.0 (creativecommons.org/licenses/by/4.0), upravené, preložené';

  @override
  String get upozorneniKorekceSekce => 'Korekcia';

  @override
  String get upozorneniKorekceNastaveni => 'Upozornenia pri korekcii';

  @override
  String get upozorneniKorekceNastaveniPopis =>
      'Na hlavnej obrazovke a pri návrhu dávky upozorní, keď korekcia teraz častejšie končí hypom: krátko po jedle, pri klesajúcej glykémii alebo keď ešte pôsobí inzulín. Len text v appke — žiadna notifikácia, dávku nemení.';

  @override
  String get upozorneniKorekceNadpis => 'Skôr než si dáte korekciu';

  @override
  String upozorneniKorekceN1(String cas) {
    return '🍽️ Inzulín k jedlu ešte pôsobí (jedlo o $cas). Korekcia teraz častejšie končí hypom — zvážte, či počkať.';
  }

  @override
  String get upozorneniKorekceN2 =>
      '📉 Glykémia klesá. S korekciou počkajte, kým sa pokles zastaví.';

  @override
  String upozorneniKorekceN3(String iob) {
    return '💉 Ešte vám pôsobí $iob U inzulínu. Korekcia sa k nemu pripočíta — započítajte ho.';
  }

  @override
  String get pizzaDotazNadpis => 'Bola to pizza dávka?';

  @override
  String pizzaDotazText(
      String davka, String cas, String jidlo, String casJidla) {
    return 'Dávka $davka U o $cas — bola to pizza dávka k jedlu $jidlo ($casJidla)?';
  }

  @override
  String get pizzaDotazAno => 'Áno, pizza dávka';

  @override
  String get pizzaDotazNe => 'Nie, korekcia';

  @override
  String get pizzaDotazPozdeji => 'Teraz nie';

  @override
  String get pizzaDotazUlozeno =>
      'Uložené. Odpoveď sa dá zmeniť v detaile dávky.';

  @override
  String get pizzaDotazChyba =>
      'Nepodarilo sa uložiť — skúste to neskôr v detaile dávky.';

  @override
  String get pizzaLabelDetail => 'Pizza dávka?';

  @override
  String get pizzaLabelNeoznaceno => 'Neoznačené';

  @override
  String get pizzaLabelBezServeru =>
      'Odpoveď pôjde nastaviť po synchronizácii dávky.';

  @override
  String get penKrokLabel => 'Krok pera (pre „Na pero“)';

  @override
  String get penKrokPopis =>
      'Koľko jednotiek pero pridá jedným cvaknutím: NovoPen 6 = 1 U, Echo Plus = 0,5 U. Len pre riadok „Na pero“ pri návrhu dávky — výpočet dávky nemení.';

  @override
  String get korekceTlacitko => 'Korekcia';

  @override
  String get korekceTlacitkoPopis => 'Vypočítať korekciu bez jedla';

  @override
  String get upozorneniKorekceSkryt =>
      'Skryť túto radu (vráti sa pri novej situácii)';

  @override
  String get korekceNadpis => 'Korekcia bez jedla';

  @override
  String korekceGlykemieCil(String cgm, String cil) {
    return 'Glykémia $cgm → korekčný cieľ $cil';
  }

  @override
  String get korekceSlovoKorekce => 'korekcia';

  @override
  String get korekceSlovoAktivni => 'aktívny';

  @override
  String get korekceSlovoTrend => 'trend';

  @override
  String get korekceSlovoStropAktivni => 'strop aktívneho inzulínu';

  @override
  String korekceSlovoStropAbs(String cap) {
    return 'strop $cap U';
  }

  @override
  String korekceZmirnena(String bez, String ted) {
    return 'Glykémia klesá — korekcia zmiernená z $bez na $ted U.';
  }

  @override
  String korekcePrijmout(String davka) {
    return 'Dám si $davka U';
  }

  @override
  String get korekcePrijmoutPopis =>
      'Uloží návrh a zavrie sa. Dávku z pera, ktorú si pichnete do 10 minút, appka priradí k tejto korekcii; bez pera ju zapíšte ručne. Koľko si naozaj dáte, rozhodujete vy.';

  @override
  String get korekceZapamatovano =>
      'Zapamätané — dávku z pera do 10 minút priradím k tejto korekcii. Bez pera ju zapíšte ručne.';

  @override
  String korekceDavkaPrirazena(String davka, String cas) {
    return 'Dávka $davka U ($cas) priradená ku korekcii.';
  }

  @override
  String korekceDavkaNenalezena(String cas) {
    return 'Ku korekcii z $cas sa v pere nenašla dávka do 10 minút — zostáva bez priradenej dávky. Ak ste si ju dali inak, zapíšte ju ručne.';
  }

  @override
  String get korekceZavrit => 'Zavrieť';

  @override
  String get korekceZnovu => 'Vypočítať znova';

  @override
  String get korekceZadatGlykemii => 'Zadať glykémiu ručne';

  @override
  String get korekceNevimCgm =>
      '❔ Neviem — glykémia zo senzora nie je čerstvá. Zmerajte glykémiu glukomerom a skúste to znova.';

  @override
  String get korekceNevimIob =>
      '❔ Neviem — možno nesynchronizovaná dávka. Počkajte na synchronizáciu dávok a skúste to znova.';

  @override
  String korekceHypo(String gramy) {
    return '🛑 Glykémia pod 3,9 — žiadny inzulín. Najprv ošetrite hypo (asi $gramy g rýchlych sacharidov).';
  }

  @override
  String korekceKonflikt(String cgm, String glukometr) {
    return 'Senzor ukazuje $cgm, glukomer $glukometr. Z ktorej hodnoty mám počítať?';
  }

  @override
  String get korekceZeSenzoru => 'Zo senzora';

  @override
  String get korekceZGlukometru => 'Z glukomera';

  @override
  String get korekceStropUkazat => 'Ukázať vypočítanú dávku (bez stropu)';

  @override
  String get korekceStropSchovat => 'Skryť vypočítanú dávku';

  @override
  String get korekceTrendChybi => 'Počítané z glukomera — trend chýba.';

  @override
  String get iobParametryNenactene =>
      'Parametre aktívneho inzulínu nie sú načítané zo servera — počíta sa s predchádzajúcimi hodnotami.';

  @override
  String get iobNastaveniTitulek => 'Aktívny inzulín (pokročilé)';

  @override
  String get iobNastaveniDlazdicePopis =>
      'Doba pôsobenia a vrchol účinku inzulínu';

  @override
  String get iobNastaveniBfu =>
      'Aktívny inzulín = koľko inzulínu z predchádzajúcich dávok ešte pôsobí. Appka ho odpočítava od ďalšej dávky, aby ste nepichali ‚dávku na dávku\'.\n• Doba pôsobenia — ako dlho appka počíta, že dávka ešte pôsobí. Dlhšia = appka je opatrnejšia a po nedávnej dávke navrhne menšiu korekciu. Kratšia = appka skôr dovolí ďalšiu dávku, riziko hypa je vyššie.\n• Vrchol účinku — kedy inzulín pôsobí najviac. Neskorší vrchol = appka v prvých hodinách počíta viac aktívneho inzulínu.\nNeviete si rady? Nechajte predvolené hodnoty a zmenu preberte s lekárom.';

  @override
  String get iobNastaveniTypInzulinu => 'Typ inzulínu v pere';

  @override
  String get iobNastaveniVolbaLoop => 'Predvolené (6 h)';

  @override
  String get iobNastaveniVolbaAaps => 'Kratšie (5 h)';

  @override
  String get iobNastaveniVolbaVlastni => 'Vlastné';

  @override
  String get iobNastaveniVolbaPrevzato =>
      'Vlastné (prevzaté z predchádzajúcej verzie)';

  @override
  String get iobNastaveniPredvolbaProVsechny =>
      'Predvoľba sa použije pre všetky typy rýchleho inzulínu.';

  @override
  String get iobNastaveniVlastniJenTento =>
      'Vlastné hodnoty sa uložia len pre vybraný typ inzulínu.';

  @override
  String iobNastaveniTed(String doba, String vrchol) {
    return 'Teraz: doba pôsobenia $doba, vrchol $vrchol min';
  }

  @override
  String iobNastaveniDoba(String doba) {
    return 'Doba pôsobenia: $doba';
  }

  @override
  String iobNastaveniVrchol(String vrchol) {
    return 'Vrchol účinku: $vrchol min';
  }

  @override
  String iobNastaveniPriklad(String x, String y) {
    return 'Keď si teraz pichnete 4 U, appka bude o 2 h počítať s $x U a o 3 h s $y U aktívneho inzulínu.';
  }

  @override
  String get iobNastaveniVarovaniPod5h =>
      '⚠️ Kratšie ako 5 h. Bežne sa používa najmenej 5 h. Appka potom počíta menej aktívneho inzulínu a po korekciách je vyššie riziko hypa.';

  @override
  String get iobNastaveniUlozit => 'Uložiť';

  @override
  String get iobNastaveniVratitVychozi => 'Vrátiť predvolené (6 h)';

  @override
  String get iobNastaveniDialogTitulek => 'Zmeniť aktívny inzulín?';

  @override
  String iobNastaveniDialogZmena(String subtyp, String pred, String po) {
    return '$subtyp: $pred → $po';
  }

  @override
  String iobNastaveniDialogPriklad(
      String pred2, String po2, String pred3, String po3) {
    return 'Keď si pichnete 4 U, appka bude počítať aktívny inzulín o 2 h: $pred2 U → $po2 U, o 3 h: $pred3 U → $po3 U.';
  }

  @override
  String get iobNastaveniDialogPlatnost =>
      'Nové hodnoty platia od uloženia. Predchádzajúce výpočty sa neprepočítavajú.';

  @override
  String get iobNastaveniDialogPotvrdit => 'Uložiť zmenu';

  @override
  String get iobNastaveniZrusit => 'Zrušiť';

  @override
  String get iobNastaveniUlozeno => 'Uložené.';

  @override
  String get iobNastaveniBezZmeny => 'Nič sa nezmenilo.';

  @override
  String get iobNastaveniOffline =>
      'Neuložené — server nie je dostupný. Skúste to znova, keď budete online.';

  @override
  String iobNastaveniOdmitnuto(String zprava) {
    return 'Neuložené: $zprava';
  }

  @override
  String get iobNastaveniChybaNacteni =>
      'Nastavenia sa nepodarilo načítať zo servera, a preto ich teraz nejde meniť. Skúste to znova, keď budete online.';

  @override
  String get iobNastaveniZkusitZnovu => 'Skúsiť znova';

  @override
  String get iobChybaNeznamySubtyp => 'Neznámy typ inzulínu.';

  @override
  String get iobChybaDiaMimoMeze => 'Doba pôsobenia musí byť 4–9 h.';

  @override
  String get iobChybaDiaKrok => 'Doba pôsobenia sa nastavuje po 15 min.';

  @override
  String iobChybaPeakMimoMeze(String od, String az) {
    return 'Vrchol účinku musí byť $od–$az min.';
  }

  @override
  String get iobChybaPeakKrok => 'Vrchol účinku sa nastavuje po 5 min.';

  @override
  String iobChybaPeakNadPolovinou(String max) {
    return 'Vrchol účinku musí byť najviac polovica doby pôsobenia mínus 5 min (teraz najviac $max min).';
  }

  @override
  String get recoveryLowBanner =>
      'Dnes nižšia recovery (HRV/readiness) ako zvyčajne — častejšie sa pozrite na glykémiu. (Aplikácia dávku nemení.)';

  @override
  String get recordHistoryFilterManualGlucose => '🧪 Ručná glykémia';

  @override
  String get recordHistoryManualGlucoseLabel => 'ručné meranie';

  @override
  String get recordHistoryManualGlucoseSynced =>
      'Záznam je odoslaný na server.';

  @override
  String get recordHistoryManualGlucosePending =>
      'Záznam je uložený v telefóne a čaká na odoslanie na server.';

  @override
  String get recordHistoryManualGlucoseRejected =>
      'Server hodnotu odmietol — záznam zostáva len v telefóne.';

  @override
  String get recordHistoryManualGlucoseSyncUnknown =>
      'Stav odoslania na server nevieme.';

  @override
  String get statsTirBelowTarget => 'Pod cieľom';

  @override
  String sensorStatusDayMonth(int day, int month) {
    return '$day. $month.';
  }

  @override
  String get manualGlucoseWhenMeasured => 'Kedy ste merali?';

  @override
  String get manualGlucoseAtWhatTime => 'O koľkej?';

  @override
  String get manualGlucoseFutureTime =>
      'Tento čas je v budúcnosti — meranie sa ukladá až potom, čo prebehne. Vyberte prosím čas, ktorý už nastal.';

  @override
  String manualGlucoseDate(int day, int month, int year) {
    return '$day. $month. $year';
  }

  @override
  String sensorDateTime(int day, int month, int year, String time) {
    return '$day. $month. $year $time';
  }

  @override
  String get statsTirCardTitle => 'Čas v rozmedzí';

  @override
  String statsTirBelow39(String percent) {
    return 'z toho pod 3,9: $percent %';
  }

  @override
  String get isfCardSubtitle => 'O koľko klesne glykémia po 1 U inzulínu';

  @override
  String get isfCardMorning => 'Ráno (6–12 h)';

  @override
  String get isfCardAfternoon => 'Popoludnie (12–18 h)';

  @override
  String get isfCardEvening => 'Večer (18–24 h)';

  @override
  String get isfCardNight => 'Noc (0–6 h)';

  @override
  String get isfCardConfidenceHigh => 'vysoká';

  @override
  String get isfCardConfidenceMedium => 'stredná';

  @override
  String get isfCardConfidenceLow => 'nízka';

  @override
  String get isfCardNotEnoughData => '— (málo dát)';

  @override
  String get isfCardDisclaimer => '⚕️ Orientačné. Poraďte sa s lekárom.';

  @override
  String get t2cWarnAiEstimate =>
      'Hodnoty sú odhad AI — overte ich podľa obalu alebo tabuliek, skôr než podľa nich budete dávkovať.';

  @override
  String get u5AiBadge => 'AI odhad';

  @override
  String get u5AiBadgeLong => 'Makroživiny odhadnuté alebo nájdené pomocou AI';

  @override
  String get u5AiDetailHint =>
      'Skontrolujte hodnoty podľa obalu alebo tabuliek. Po potvrdení alebo úprave a uložení makroživín označenie zmizne.';

  @override
  String get u5ConfirmValues => 'Potvrdiť hodnoty';

  @override
  String get u5ConfirmSaveFirst =>
      'Máte neuložené zmeny — najprv ich uložte. Uložením upravených makroživín označenie AI tiež zmizne.';

  @override
  String get u5ConfirmValuesTitle => 'Potvrdiť hodnoty?';

  @override
  String get u5ConfirmValuesBody =>
      'Skontrolovali ste makroživiny podľa obalu? Po potvrdení zmizne označenie „AI odhad“. Hodnoty sa nemenia.';

  @override
  String get u5ConfirmValuesYes => 'Áno, skontrolované';

  @override
  String get u5ConfirmValuesDone => 'Hodnoty potvrdené';

  @override
  String get u5PreviewAiBanner =>
      'Všetky položky navrhla AI — overte ich podľa obalu.';

  @override
  String get t2cWarnAiSource =>
      'Položku navrhla AI — hodnoty overte podľa obalu alebo tabuliek.';

  @override
  String get u5SettingsSectionTitle => '🤖 ChatGPT — asistent katalógu jedál';

  @override
  String get u5ContinueWithChatgpt => 'Continue with ChatGPT';

  @override
  String get u5SettingsExplain =>
      'Asistent pomáha len s vyhľadaním a odhadom makroživín potravín pre váš katalóg jedál. Požiadavky čerpajú z vášho predplatného ChatGPT Plus alebo Pro, GlucoBite za to nič neúčtuje. Do ChatGPT sa posiela len text, ktorý napíšete, a fotka, ktorú sami priložíte (len jedlo alebo obal); pri „Jedle s AI“ navyše názvy jedál z vášho katalógu (len názvy), aby AI spoznala, čo už máte — nikdy glykémie, dávky ani sacharidy z katalógu. Nič sa neuloží bez vášho potvrdenia.';

  @override
  String get u5EstimateWarning =>
      'Hodnoty od AI sú odhad. Pred uložením ich skontrolujete; podľa neoverených hodnôt nedávkujte.';

  @override
  String get u5SignInWaiting => 'Čakám na prihlásenie v prehliadači…';

  @override
  String get u5SignInCancelButton => 'Zrušiť prihlásenie';

  @override
  String u5SignedInAs(String email) {
    return 'Prihlásený účet: $email';
  }

  @override
  String get u5SignedInNoEmail => 'Prihlásené do ChatGPT';

  @override
  String u5PlanLabel(String plan) {
    return 'Plán: $plan';
  }

  @override
  String get u5UsingChatgptPlan => 'Používa sa plán ChatGPT';

  @override
  String get u5ManageUsage => 'Spravovať využitie';

  @override
  String get u5SignOut => 'Odhlásiť';

  @override
  String get u5SignOutDone => 'Odhlásené z ChatGPT.';

  @override
  String get u5RevokeNotConfirmed =>
      'Odhlásené v telefóne, ale odvolanie prístupu sa nepodarilo potvrdiť. Odpojiť ho môžete v ChatGPT → Nastavenia.';

  @override
  String get u5ForgetAccount => 'Zabudnúť uložený účet';

  @override
  String u5ErrorCode(String code) {
    return 'Kód: $code';
  }

  @override
  String get u5SiwcZrusenoVChatGpt =>
      'Prihlásenie ste v ChatGPT odmietli. Nič sa nezmenilo.';

  @override
  String get u5SiwcZrusenoVAplikaci => 'Prihlásenie ste zrušili.';

  @override
  String get u5SiwcCasovyLimit =>
      'Prihlásenie nebolo dokončené do 5 minút. Skúste to znova.';

  @override
  String get u5SiwcProhlizecNejde =>
      'Nepodarilo sa otvoriť prehliadač na prihlásenie. Skontrolujte, že máte v telefóne prehliadač (napr. Chrome).';

  @override
  String get u5SiwcPosluchacNejde =>
      'Telefón nedovolil pripraviť návrat z prihlásenia. Skúste to znova, prípadne reštartujte aplikáciu.';

  @override
  String get u5SiwcChybiKod =>
      'Prihlásenie sa vrátilo neúplné (chýba kód). Skúste to znova.';

  @override
  String get u5SiwcChybiClientId =>
      'ChatGPT pri prvej registrácii nevrátil identifikátor aplikácie. Skúste to znova.';

  @override
  String get u5SiwcJinyClientId =>
      'Prihlásenie sa vrátilo pre inú registráciu aplikácie. Skúste to znova.';

  @override
  String get u5SiwcChybaOpenAi => 'ChatGPT prihlásenie odmietol.';

  @override
  String get u5SiwcVymenaKoduOdmitnuta =>
      'ChatGPT neprijal dokončenie prihlásenia. Skúste to znova.';

  @override
  String get u5SiwcSit =>
      'Bez pripojenia k ChatGPT. Skontrolujte internet a skúste to znova.';

  @override
  String get u5SiwcServerOpenAi =>
      'Služba ChatGPT teraz neodpovedá. Skúste to o chvíľu.';

  @override
  String get u5SiwcNeplatnyIdToken =>
      'Prihlásenie neprešlo bezpečnostnou kontrolou, preto nebolo prijaté. Skontrolujte dátum a čas v telefóne a skúste to znova.';

  @override
  String get u5SiwcJinyUcet =>
      'Prihlásil sa iný účet ChatGPT, než ktorý je v telefóne uložený. Ak chcete prejsť na nový účet, najprv uložený účet zabudnite.';

  @override
  String get u5SiwcRelaceVyprsela =>
      'Prihlásenie do ChatGPT už neplatí (vypršalo alebo bolo odvolané). Prihláste sa znova.';

  @override
  String get u5SiwcChybaKonfigurace =>
      'Chyba nastavenia aplikácie pri ChatGPT. Nahláste ju, prosím.';

  @override
  String get u5SiwcUlozisteNecitelne =>
      'Uložené prihlásenie do ChatGPT sa v telefóne nedalo prečítať (napr. po obnove zálohy), preto bolo zmazané. Prihláste sa znova.';

  @override
  String get u5SiwcNeprihlaseno => 'Nie ste prihlásení do ChatGPT.';

  @override
  String get u5SiwcChybiOpravneni =>
      'Pri prihlásení nebolo povolené čerpanie plánu ChatGPT. Asistent je preto vypnutý — prihláste sa znova a čerpanie povoľte.';

  @override
  String get u5SiwcNeocekavanaOdpoved =>
      'Odpoveď ChatGPT pri prihlásení sa nedala prečítať. Skúste to znova.';

  @override
  String get u5WelcomeTitle => 'Asistent používa váš plán ChatGPT';

  @override
  String get u5WelcomeBody =>
      'Každý dotaz na asistenta čerpá z limitu vášho predplatného ChatGPT (Plus alebo Pro). Využitie môžete sledovať a spravovať v ChatGPT → Nastavenia → Využitie. Do ChatGPT sa posiela len text, ktorý napíšete, a fotka, ktorú sami priložíte (len jedlo alebo obal); pri „Jedle s AI“ navyše názvy jedál z vášho katalógu (len názvy), aby AI spoznala, čo už máte — nikdy glykémie, dávky ani sacharidy z katalógu. Hodnoty od AI sú odhad — pred uložením do katalógu ich skontrolujete.';

  @override
  String get u5WelcomeOk => 'Rozumiem';

  @override
  String get u5AskChatgptButton => '🤖 Opýtať sa ChatGPT';

  @override
  String get u5AssistantTitle => '🤖 Asistent';

  @override
  String get u5AssistantIntro =>
      'Napíšte, čo chcete pridať do katalógu, alebo priložte fotku nutričnej tabuľky z obalu či jedla na tanieri. Asistent nájde alebo odhadne makroživiny a vy ich pred uložením skontrolujete. Posiela sa len text, ktorý napíšete, a fotka, ktorú sami priložíte.';

  @override
  String get u5AssistantInputLabel => 'Čo chcete pridať do katalógu?';

  @override
  String get u5AssistantInputHint =>
      'napr. Snickers, rožok, 200 g kuracích pŕs';

  @override
  String get u5AssistantNoHealthData =>
      'Neposielajte glykémie ani dávky — asistent ich nepotrebuje.';

  @override
  String get u5AssistantSend => 'Odoslať';

  @override
  String get u5AssistantStop => 'Zastaviť';

  @override
  String get u5AssistantThinking => 'ChatGPT odpovedá…';

  @override
  String get u5AssistantYou => 'Vy';

  @override
  String get u5AssistantNeedsSignIn =>
      'Asistent potrebuje prihlásenie do ChatGPT. Prihlásiť sa môžete v Nastavenia → ChatGPT.';

  @override
  String get u5OpenSettingsSignIn => 'Prihlásiť v Nastaveniach';

  @override
  String get u5SignInAgain => 'Prihlásiť znova';

  @override
  String get u5TryAgain => 'Skúsiť znova';

  @override
  String u5RemainingQueries(int count, int max) {
    return 'Zostáva dotazov: $count z $max (za 24 hodín)';
  }

  @override
  String u5NextQueryIn(String time) {
    return 'Ďalší dotaz pôjde o $time.';
  }

  @override
  String u5DurationHoursMinutes(int hours, int minutes) {
    return '$hours h $minutes min';
  }

  @override
  String u5DurationMinutes(int minutes) {
    return '$minutes min';
  }

  @override
  String u5ReviewItems(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Skontrolovať $count položiek',
      few: 'Skontrolovať $count položky',
      one: 'Skontrolovať $count položku',
    );
    return '$_temp0';
  }

  @override
  String u5TooManyItems(int total, int shown) {
    return 'Návrhov od AI: $total, zobrazených prvých $shown.';
  }

  @override
  String get u5WebSearchUnavailable =>
      'Hľadanie na webe nie je pre váš účet alebo model dostupné — hodnoty sú z pamäte modelu, overte ich podľa obalu.';

  @override
  String u5RequestId(String id) {
    return 'Kód požiadavky: $id';
  }

  @override
  String u5SaveToCatalogButton(String count) {
    return 'Uložiť do katalógu ($count)';
  }

  @override
  String get u5ErrLimitPlanu =>
      'Došiel limit, ktorý ChatGPT pre GlucoBite povoľuje (týždenný limit aplikácie alebo limit vášho plánu). Kedy sa obnoví, nevieme. Nič sa neuložilo.';

  @override
  String get u5ErrNemaNarok =>
      'Váš účet ChatGPT nemá nárok na čerpanie plánu v aplikáciách (potrebné Plus alebo Pro; firemné účty môžu mať zákaz).';

  @override
  String get u5ErrNedostupne =>
      'ChatGPT teraz nevie overiť váš limit. Skúste to o chvíľu. Nič sa neuložilo.';

  @override
  String get u5ErrModelNedostupny =>
      'Vybraný model ChatGPT nie je pre váš účet dostupný. Pri ďalšom pokuse aplikácia vyberie iný.';

  @override
  String get u5ErrNepodporovanaFunkce =>
      'Váš účet ChatGPT túto funkciu asistenta nepodporuje.';

  @override
  String get u5ErrPrihlaseniNeplati =>
      'Prihlásenie do ChatGPT už neplatí — prihláste sa znova.';

  @override
  String get u5ErrNeprihlaseno =>
      'Nie ste prihlásení do ChatGPT. Prihlásiť sa môžete v Nastavenia → ChatGPT.';

  @override
  String get u5ErrChybiOpravneni =>
      'Pri prihlásení nebolo povolené čerpanie plánu ChatGPT. Asistent je vypnutý — prihláste sa znova a čerpanie povoľte.';

  @override
  String get u5ErrChybaNastaveni =>
      'Chyba nastavenia aplikácie pri ChatGPT. Nahláste ju, prosím (s kódom nižšie).';

  @override
  String get u5ErrOdmitnuto =>
      'ChatGPT požiadavku odmietol (napr. kvôli oblasti alebo pravidlám účtu).';

  @override
  String get u5ErrSit => 'Bez pripojenia k ChatGPT — nič sa neuložilo.';

  @override
  String get u5ErrCasovyLimit =>
      'ChatGPT neodpovedal do 2 minút — nič sa neuložilo.';

  @override
  String get u5ErrNedokonceno =>
      'Odpoveď ChatGPT nebola dokončená — nič sa neuložilo.';

  @override
  String get u5ErrPreruseno =>
      'Spojenie s ChatGPT sa prerušilo — nič sa neuložilo.';

  @override
  String get u5ErrChybaOpenAi => 'ChatGPT vrátil chybu — nič sa neuložilo.';

  @override
  String get u5ErrPrazdnyVysledek =>
      'ChatGPT nič nenavrhol ani nenapísal. Skúste dotaz napísať inak.';

  @override
  String get u5ErrNeplatnyVystup =>
      'ChatGPT vrátil dáta, ktoré nie sú platný katalóg — nič sa neukáže na uloženie. Skúste to znova.';

  @override
  String u5ErrMistniLimit(int max) {
    return 'Vyčerpali ste limit aplikácie: $max dotazov za 24 hodín.';
  }

  @override
  String get u5ErrZruseno => 'Dotaz ste zastavili — nič sa neuložilo.';

  @override
  String get u5ErrBezModelu =>
      'Pre váš účet ChatGPT teraz nie je dostupný žiadny vhodný model.';

  @override
  String get u5ErrJinyDotazBezi =>
      'Už beží iný dotaz. Počkajte na odpoveď alebo ho zastavte.';

  @override
  String get u5ErrPrazdnyDotaz => 'Napíšte, čo chcete pridať do katalógu.';

  @override
  String get u5ErrDlouhyDotaz =>
      'Dotaz je príliš dlhý (najviac 2000 znakov). Skráťte ho alebo ho rozdeľte.';

  @override
  String get u6PhotoAttach => 'Priložiť fotku';

  @override
  String get u6PhotoSheetTitle => 'Fotka jedla alebo obalu';

  @override
  String get u6PhotoSheetNote =>
      'Fotografujte len jedlo alebo obal — nie ľudí ani doklady. Fotka sa pošle do ChatGPT len s týmto dotazom a nikam sa neukladá.';

  @override
  String get u6PhotoCamera => 'Fotoaparát';

  @override
  String get u6PhotoGallery => 'Galéria';

  @override
  String get u6PhotoIntentLabel => '🏷️ Etiketa z obalu';

  @override
  String get u6PhotoIntentDish => '🍝 Jedlo na tanieri';

  @override
  String get u6PhotoRemove => 'Odobrať fotku';

  @override
  String get u6PhotoInputHint =>
      'Text je nepovinný — napr. názov výrobku alebo veľkosť porcie';

  @override
  String get u6PhotoBubbleLabel => '📷 Fotka obalu';

  @override
  String get u6PhotoBubbleDish => '📷 Fotka jedla';

  @override
  String get u6ErrFotkaFormat =>
      'Tento formát obrázka sa nedá prečítať — skúste inú fotku alebo snímku obrazovky.';

  @override
  String get u6ErrFotkaVelka =>
      'Fotka je aj po zmenšení väčšia ako 1,5 MB, preto sa neodoslala. Odfoťte len tabuľku alebo tanier zblízka, prípadne vyberte menšiu fotku.';

  @override
  String get u6ErrFotkaNenactena =>
      'Fotku sa nepodarilo načítať — fotoaparát alebo galéria nie sú dostupné, alebo aplikácia nemá povolenie. Nič sa neodoslalo; môžete napísať názov textom.';

  @override
  String get u6ErrFotkaNepodporovana =>
      'ChatGPT túto fotku neprijal (formát alebo veľkosť nie sú podporované, alebo fotky nie sú pri vašom účte dostupné). Skúste inú fotku alebo napíšte názov textom.';

  @override
  String get u6BreakdownShow => 'Zobraziť výpočet';

  @override
  String get u6BreakdownHide => 'Skryť výpočet';

  @override
  String get u6BreakdownSettingTitle =>
      'Výpočet dávky: zobraziť rozpis automaticky';

  @override
  String get u6BreakdownSettingSubtitle =>
      'Vypnuté: na karte dávky vidíte veľké číslo a všetky upozornenia, rozpis výpočtu otvoríte tlačidlom „Zobraziť výpočet“.';

  @override
  String get barcodeDatabaseBusy =>
      'Databáza výrobkov je teraz preťažená. Skúste to prosím o minútu, alebo zadajte hodnoty ručne.';

  @override
  String get u8FabAiMeal => 'Jedlo s AI';

  @override
  String get u8FabAiMealSub => 'Popis alebo fotka';

  @override
  String get u8FabManualMeal => 'Jedlo bez katalógu';

  @override
  String get u8FabManualMealSub => 'Sacharidy ručne';

  @override
  String get u8AiTitle => '🤖 Jedlo s AI';

  @override
  String get u8AiIntro =>
      'Napíšte, čo jete (napríklad „sviečková, 4 knedle“), alebo priložte fotku taniera či etikety. ChatGPT odhadne sacharidy, vy ich skontrolujete a návrh dávky vypočíta aplikácia ako obvykle. ChatGPT dostane aj názvy jedál z vášho katalógu (len názvy), aby našiel zhodu.';

  @override
  String get u8EnterCarbsManually => 'Zadať sacharidy ručne';

  @override
  String get u8CatalogMatchTitle => 'V katalógu máte podobné jedlo';

  @override
  String get u8CatalogMatchBody =>
      'Použiť ho? Uvidíte aj históriu dávok k tomuto jedlu.';

  @override
  String u8CatalogMatchUse(String name) {
    return 'Použiť „$name“';
  }

  @override
  String get u8CatalogMatchAskAi => 'Nie, opýtať sa AI';

  @override
  String get u8AiCatalogMatchTitle =>
      'AI to rozpoznala ako jedlo z vášho katalógu';

  @override
  String u8AiCatalogMatchBody(String name) {
    return 'Je to „$name“? Použiť ho z katalógu (s históriou dávok), alebo skontrolovať odhad AI?';
  }

  @override
  String get u8AiCatalogMatchUse => 'Použiť z katalógu';

  @override
  String get u8AiCatalogMatchReview => 'Skontrolovať odhad AI';

  @override
  String get u8ReviewTitle => '🤖 Odhad AI — skontrolujte';

  @override
  String get u8ReviewIntro =>
      'Skontrolujte položky a porcie. Sacharidy sa pre návrh dávky použijú, až keď ich potvrdíte.';

  @override
  String get u8ReviewTotalLabel => 'Sacharidy spolu';

  @override
  String get u8ReviewEstimate => '(odhad)';

  @override
  String get u8ReviewEstimateNote =>
      'Odhad z fotky alebo bez overeného zdroja — porovnajte ho s tým, čo naozaj jete.';

  @override
  String u8ReviewItemCarbs(String carbs) {
    return '$carbs g sacharidov';
  }

  @override
  String get u8ReviewItemCarbsUnknown => 'sacharidy neznáme';

  @override
  String get u8ReviewItemInvalid =>
      'Položka od AI má neplatné hodnoty — do súčtu sa nepočíta.';

  @override
  String get u8ReviewPortion => 'Porcia';

  @override
  String u8ReviewMealTime(String time) {
    return 'Čas jedla: $time';
  }

  @override
  String get u8SaveToCatalog => 'Uložiť do katalógu na budúce';

  @override
  String get u8SaveToCatalogNote =>
      'Nabudúce jedlo nájdete v katalógu aj s históriou dávok.';

  @override
  String get u8CarbsAgree => 'Sacharidy sedia → vypočítať dávku';

  @override
  String get u8ErrUnknownItems =>
      'Niektorá zahrnutá položka nemá sacharidy — odškrtnite ju, alebo zadajte sacharidy ručne.';

  @override
  String get u8ErrNoItems => 'Nie je zahrnutá žiadna položka.';

  @override
  String get u8ErrCarbsRange =>
      'Sacharidy musia byť viac ako 0 a najviac 500 g.';

  @override
  String get u8ErrCarbsMissing => 'Zadajte sacharidy v gramoch.';

  @override
  String get u8NoItemsFromAi =>
      'AI nenavrhla žiadnu použiteľnú položku. Skúste popis spresniť, alebo zadajte sacharidy ručne.';

  @override
  String get u8ManualTitle => 'Jedlo bez katalógu';

  @override
  String get u8ManualIntro =>
      'Zadajte sacharidy sami — ako na papieri. Návrh dávky vypočíta aplikácia rovnako ako pri jedle z katalógu.';

  @override
  String get u8ManualName => 'Názov (nepovinné)';

  @override
  String u8DefaultMealName(String time) {
    return 'Jedlo $time';
  }

  @override
  String get u8ManualCarbs => 'Sacharidy spolu (g)';

  @override
  String get u8ManualPortion => 'Porcia (nepovinné)';

  @override
  String get u8ManualSaveButton => 'Uložiť a vypočítať dávku';

  @override
  String get u8ManualSaveToCatalogNote =>
      'Uloží sa ako vaše jedlo: zadané sacharidy na túto porciu.';

  @override
  String get u8ErrName =>
      'Názov musí mať 2–120 znakov, bez odkazov a bez znakov < >.';

  @override
  String get u8CarbsAiConfirmed => '🍽️ Sacharidy: odhad AI, potvrdené vami';

  @override
  String get u8CatalogSaved => 'Jedlo je uložené aj v katalógu.';

  @override
  String get u8CatalogExists =>
      'V katalógu už je jedlo s rovnakým názvom — znova sa neukladá. Záznam jedla je uložený.';

  @override
  String u8CatalogRejected(String reason) {
    return 'Do katalógu sa neuložilo: $reason Záznam jedla je uložený.';
  }

  @override
  String get u8CatalogFailed =>
      'Do katalógu sa teraz uložiť nepodarilo (bez spojenia so serverom). Záznam jedla je uložený.';

  @override
  String get u8CatalogInvalid =>
      'Do katalógu sa neuložilo: hodnoty od AI neprešli kontrolou katalógu. Záznam jedla je uložený.';

  @override
  String get u9ReloginTitle => 'Znova sa prihlásiť k serveru';

  @override
  String u9LoginExpiresInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          'Prihlásenie k serveru vyprší o $count dní — prihláste sa prosím znova',
      few:
          'Prihlásenie k serveru vyprší o $count dni — prihláste sa prosím znova',
      one:
          'Prihlásenie k serveru vyprší o $count deň — prihláste sa prosím znova',
    );
    return '$_temp0';
  }

  @override
  String get u9LoginExpiresToday =>
      'Prihlásenie k serveru vyprší dnes — prihláste sa prosím znova';

  @override
  String get u9LoginExpiresButton => 'Prihlásiť sa';

  @override
  String get u10FabTip =>
      'Tip: podržaním dlaždice môžete zmeniť poradie alebo dlaždice skryť.';

  @override
  String get u10FabEdit => 'Upraviť';

  @override
  String get u10FabEditHint => 'Upraviť poradie a skrytie dlaždíc';

  @override
  String get u10FabEditTitle => 'Úprava ponuky';

  @override
  String get u10FabEditPrompt =>
      'Potiahnite dlaždicu na iné miesto alebo použite šípky. Oko dlaždicu skryje alebo zobrazí.';

  @override
  String get u10FabDone => 'Hotovo';

  @override
  String get u10FabReset => 'Obnoviť predvolené';

  @override
  String get u10FabHiddenLabel => 'Skryté';

  @override
  String get u10FabCannotHide => 'Nedá sa skryť';

  @override
  String get u10FabHypoLocked =>
      'Rýchlu pomoc pri hypo nemožno skryť, musí byť vždy poruke. Presunúť ju môžete.';

  @override
  String u10FabHide(String name) {
    return 'Skryť dlaždicu $name';
  }

  @override
  String u10FabShow(String name) {
    return 'Zobraziť dlaždicu $name';
  }

  @override
  String u10FabMoveUp(String name) {
    return 'Posunúť vyššie: $name';
  }

  @override
  String u10FabMoveDown(String name) {
    return 'Posunúť nižšie: $name';
  }

  @override
  String u10FabDrag(String name) {
    return 'Presunúť dlaždicu $name';
  }

  @override
  String u10FabHiddenFooter(int count) {
    return 'Skryté dlaždice: $count · Upraviť';
  }

  @override
  String get u12FoodSearchSourceUnavailable =>
      'Databáza potravín je teraz nedostupná — skúste to o chvíľu';

  @override
  String get u12BolusZapsatRucne => 'Zapísať dávku ručne';

  @override
  String get u12BolusZapsatRucneHint =>
      'Bez pera: po prijatí sa otvorí ručný zápis s hodnotou z karty — skontrolujte ju a uložte. Dávku z pera už ručne nezapisujte, bola by dvakrát.';

  @override
  String get u12InsulinEntryPrefilledFromCard =>
      'Predvyplnené z karty dávky — skontrolujte množstvo a čas a uložte.';

  @override
  String u12AgoHours(int hours) {
    return 'pred $hours h';
  }

  @override
  String u12AgoDays(int days) {
    return 'pred $days d';
  }

  @override
  String get u12WizardNextNoSensor =>
      'Bez senzora zadávate glykémie ručne cez „+“. Senzor môžete kedykoľvek pripojiť v Menu → Senzor.';

  @override
  String get u12WizardNextNoPen =>
      'Dávky inzulínu zapisujete ručne cez „+“. Pero môžete kedykoľvek pridať v Menu → Inzulínové perá.';

  @override
  String get u12DataSourceStateNotConnectedNoIntent => 'Nepripojené';

  @override
  String get u14FoodSearchRateLimited =>
      'Príliš veľa hľadaní naraz — skúste to o minútu.';

  @override
  String get u14DvojiZapisTitle => 'Možno dvakrát zapísaná dávka';

  @override
  String u14DvojiZapisOtazka(String time) {
    return 'Je to tá istá dávka ako ručný záznam o $time?';
  }

  @override
  String u14DvojiZapisDetail(
      String manual, String manualTime, String pen, String penTime) {
    return 'Ručne: $manual U o $manualTime · z pera: $pen U o $penTime';
  }

  @override
  String get u14DvojiZapisVysvetleni =>
      'Ak áno, appka ponúkne zmazanie ručného záznamu (zmazanie ešte potvrdíte) a zostane záznam z pera — má presný čas aj množstvo. Ak nie, zostanú oba. Bez voľby zostanú oba a história dvojicu zvýrazní.';

  @override
  String get u14DvojiZapisAno => 'Áno, je to tá istá';

  @override
  String get u14DvojiZapisNe => 'Nie, sú to dve dávky';

  @override
  String get u14DvojiZapisSmazano =>
      'Ručný záznam zmazaný — zostáva záznam z pera.';

  @override
  String get u14DvojiZapisSmazaniSelhalo =>
      'Ručný záznam sa nepodarilo zmazať — zostávajú oba, skontrolujte históriu.';

  @override
  String get u14DvojiZapisHistorie =>
      '❔ Možno tá istá dávka zapísaná ručne aj z pera (do 30 min) — skontrolujte';

  @override
  String get u14Hba1cNejnovejsi => 'HbA1c — najnovšia hodnota';

  @override
  String get u14Hba1cZdrojKarta => 'z karty pacienta';

  @override
  String get u14Hba1cZdrojProfil => 'z profilu pacienta';

  @override
  String get u14Hba1cZadna =>
      '— · Zatiaľ žiadna hodnota HbA1c (ani v karte pacienta, ani v profile pacienta).';

  @override
  String get u14Hba1cProfilNedostupny =>
      'HbA1c z profilu pacienta sa teraz nedá načítať — ukazujem len kartu pacienta.';

  @override
  String get u14KontaktNenastaven => 'Kontakt nie je nastavený';

  @override
  String get u14KontaktNelzeNacist =>
      'Kontakt sa teraz nedá načítať (bez spojenia so serverom)';

  @override
  String get u15RejectedGlucoseAck => 'Beriem na vedomie';

  @override
  String get u15RejectedGlucoseAckHint =>
      'Skryje ⚠ pri týchto odmietnutých glykémiách. Záznamy v telefóne zostanú; nové odmietnutie sa ukáže znova.';

  @override
  String get u15ImportMultipleBlocks =>
      'Vložte iba odpoveď AI (bez celej konverzácie).';

  @override
  String get f9DlazdiceNazev => 'Darovať dáta pre výskum';

  @override
  String get f9DlazdicePodtitul => 'Dobrovoľné, len s vaším súhlasom';

  @override
  String get f9StavNadpis => 'Darovanie dát';

  @override
  String get f9StavZapnuto => 'Darovanie je zapnuté';

  @override
  String get f9StavVypnuto => 'Darovanie je vypnuté';

  @override
  String get f9StavNedostupne => 'Darovanie teraz nie je k dispozícii';

  @override
  String f9StavDuvod(String duvod) {
    return 'Prečo: $duvod';
  }

  @override
  String get f9ZkusitZnovu => 'Skúsiť znova';

  @override
  String get f9TlacitkoZapnout => 'Zapnúť darovanie';

  @override
  String get f9PauzaPrepinac => 'Darovanie beží';

  @override
  String get f9PauzaPopis =>
      'Vypnutím sa balíky prestanú chystať aj odosielať. Súhlas aj pripravené balíky zostanú.';

  @override
  String f9PosledniBalicek(String datum) {
    return 'Posledný balík: $datum';
  }

  @override
  String get f9PosledniBalicekZadny => 'Zatiaľ nevznikol žiadny balík.';

  @override
  String f9DalsiBalicek(String datum) {
    return 'Ďalší balík okolo $datum';
  }

  @override
  String get f9DalsiBalicekNevime => 'Termín ďalšieho balíka server neuviedol.';

  @override
  String get f9KodVTelefonu =>
      'Odvolací kód máte uložený v zabezpečenom úložisku telefónu.';

  @override
  String get f9BalickySeznamNadpis => 'Pripravené balíky';

  @override
  String get f9BalickyZadne => 'Na serveri nečaká žiadny balík.';

  @override
  String get f9VytvoritTed => 'Vytvoriť balík teraz';

  @override
  String get f9VytvoritTedSpusteno =>
      'Balík sa pripravuje. Keď bude hotový, objaví sa v zozname (obnovte stránku).';

  @override
  String get f9Obnovit => 'Obnoviť';

  @override
  String get f9BalicekStavBuilding => 'Pripravuje sa';

  @override
  String get f9BalicekStavReady => 'Pripravený na zdieľanie';

  @override
  String get f9BalicekStavFailed => 'Nepodaril sa';

  @override
  String get f9BalicekStavDeleted => 'Zmazaný';

  @override
  String get f9BalicekStavDeletedRevoked => 'Zmazaný po odvolaní';

  @override
  String f9BalicekStavNeznamy(String stav) {
    return 'Neznámy stav: $stav';
  }

  @override
  String get f9BalicekDruhData => 'Balík dát';

  @override
  String get f9BalicekDruhOdvolani => 'Odvolacia správa';

  @override
  String f9BalicekVytvoren(String datum) {
    return 'Vytvorený: $datum';
  }

  @override
  String f9BalicekVelikost(String velikost) {
    return 'Veľkosť: $velikost';
  }

  @override
  String f9BalicekObdobi(String zacatek, String konec) {
    return 'Obdobie (časovo posunuté kvôli súkromiu): $zacatek – $konec';
  }

  @override
  String f9BalicekStazen(String datum) {
    return 'Stiahnuté: $datum';
  }

  @override
  String get f9BalicekSdilet => 'Stiahnuť a zdieľať';

  @override
  String get f9BalicekNahled => 'Náhľad';

  @override
  String get f9BalicekSmazat => 'Zmazať';

  @override
  String get f9BalicekSmazatPotvrzeni =>
      'Zmazať tento balík zo servera? Dáta v aplikácii zostanú.';

  @override
  String get f9Zrusit => 'Zrušiť';

  @override
  String get f9Zavrit => 'Zavrieť';

  @override
  String f9ChybaAkce(String duvod) {
    return 'Nepodarilo sa: $duvod';
  }

  @override
  String get f9ZmenitKategorie => 'Zmeniť kategórie a interval';

  @override
  String get f9UlozitNastaveni => 'Uložiť';

  @override
  String get f9NastaveniUlozeno => 'Nastavenie darovania je uložené.';

  @override
  String get f9OdvolatTlacitko => 'Odvolať darovanie';

  @override
  String get f9OdvolatDialogNadpis => 'Odvolať darovanie?';

  @override
  String get f9OdvolatDialogText =>
      'Po odvolaní sa súhlas zruší, žiadny ďalší balík nevznikne ani neodíde a balíky čakajúce na vašom serveri sa zmažú. Aplikácia pripraví odvolaciu správu pre príjemcu – odošlete ju do prijímacej schránky alebo ju zdieľate ako súbor. Dáta, ktoré už boli použité v hotovom modeli, z neho nemožno spätne odstrániť. Výpočet dávky ani upozornenia na nízku a vysokú glykémiu sa tým nemenia.';

  @override
  String get f9OdvolatPotvrdit => 'Odvolať';

  @override
  String f9OdvolanoHotovo(int pocet) {
    return 'Darovanie je odvolané. Zmazaných balíkov: $pocet.';
  }

  @override
  String get f9OdvolanoHotovoBezPoctu =>
      'Darovanie je odvolané. Koľko balíkov sa zmazalo, server neuviedol.';

  @override
  String get f9OdvolaniSdiletZpravu => 'Zdieľať odvolaciu správu';

  @override
  String get f9OdvolaniRucne =>
      'Odvolaciu správu sa nepodarilo pripraviť automaticky. Pošlite prosím príjemcovi ručne tieto dva údaje:';

  @override
  String f9OdvolaniDonorId(String id) {
    return 'Označenie darcu: $id';
  }

  @override
  String f9OdvolaniKod(String kod) {
    return 'Odvolací kód: $kod';
  }

  @override
  String get f9ServerNezna =>
      'Váš server darovanie zatiaľ nepozná (je staršia verzia). Aplikácia s ním funguje ďalej normálne.';

  @override
  String get f9NikdyNeodchazi =>
      'Nikdy neodchádza: mená, e-mail, adresa, dátum narodenia, poznámky, fotky a sériové čísla.';

  @override
  String get f9PrijemcePrepsan =>
      'Pozor: príjemca na vašom serveri je prepísaný nastavením servera. Dáta by išli INÉMU príjemcovi, než uvádza projekt GlucoBite. Pokračujte, len ak viete prečo.';

  @override
  String get f9DuvodOk => 'Všetko je v poriadku.';

  @override
  String get f9DuvodServerDisabled =>
      'Darovanie dát na tomto serveri nie je zapnuté. Zapína ho prevádzkovateľ servera; kým ho nezapne, nič sa neprijíma ani neodosiela.';

  @override
  String get f9DuvodNoRecipients =>
      'Server nemá nastaveného príjemcu, pre ktorého by balík zašifroval. Žiadny balík nevznikne.';

  @override
  String get f9DuvodRecipientsInvalid =>
      'Kľúč príjemcu na serveri je neplatný. Z bezpečnostných dôvodov žiadny balík nevznikne.';

  @override
  String get f9DuvodEncryptionUnavailable =>
      'Serveru chýba šifrovacia knižnica. Bez šifrovania balík nevznikne.';

  @override
  String get f9DuvodConsentMissing => 'Chýba váš súhlas s darovaním dát.';

  @override
  String get f9DuvodUserDisabled => 'Darovanie ste pozastavili.';

  @override
  String get f9DuvodRevoked => 'Darovanie ste odvolali.';

  @override
  String get f9DuvodIdentitySecretUnreadable =>
      'Server nedokáže prečítať tajný kľúč vášho darcovstva. Z bezpečnostných dôvodov balík nevznikne – napíšte prosím správcovi servera.';

  @override
  String get f9DuvodDiskLow => 'Na serveri dochádza miesto na disku.';

  @override
  String get f9DuvodOutboxUnwritable =>
      'Server nemôže zapisovať do priečinka pre balíky.';

  @override
  String get f9DuvodBuilding => 'Balík sa práve pripravuje.';

  @override
  String get f9DuvodTimeout =>
      'Príprava balíka trvala príliš dlho a bola zastavená.';

  @override
  String get f9DuvodTooLarge => 'Balík by bol príliš veľký.';

  @override
  String get f9DuvodRotace =>
      'Balík bol zmazaný, pretože ich bolo pripravených príliš veľa (najstaršie sa mažú prvé).';

  @override
  String get f9DuvodNevime => 'Nevieme prečo. Server dôvod neuviedol.';

  @override
  String get f9DuvodSpojeni =>
      'Server je nedostupný. Skontrolujte pripojenie a skúste to znova.';

  @override
  String f9DuvodNeznamy(String kod) {
    return 'Nevieme prečo (kód $kod).';
  }

  @override
  String get f9KatGlucose => 'Glykémia zo senzora';

  @override
  String get f9KatInsulin => 'Dávky inzulínu';

  @override
  String get f9KatCarbs => 'Jedlá: sacharidy a názvy jedál';

  @override
  String get f9KatMacros => 'Tuky, bielkoviny, vláknina a energia';

  @override
  String get f9KatRescue => 'Záchranné sacharidy';

  @override
  String get f9KatProfile =>
      'Nastavenie liečby (pomer na sacharidy, citlivosť, ciele)';

  @override
  String get f9KatSensors => 'Výmeny senzora';

  @override
  String get f9KatBolusSuggestions => 'Návrhy dávky a čo ste s nimi urobili';

  @override
  String get f9KatIob => 'Aktívny inzulín (uložené hodnoty)';

  @override
  String get f9KatAlerts => 'Upozornenia a ich výsledok';

  @override
  String get f9KatGarmin => 'Garmin (aktivity a denné údaje)';

  @override
  String get f9KatOura => 'Oura (spánok, pripravenosť, tep)';

  @override
  String get f9KatHealthConnect => 'Health Connect (denné údaje, tep)';

  @override
  String get f9KatBody =>
      'Telo: výška zaokrúhlená na 5 cm, váha na celé kg, HbA1c';

  @override
  String f9KatNeznama(String klic) {
    return 'Kategória $klic';
  }

  @override
  String get f9RizikoNizke => 'nízke riziko';

  @override
  String get f9RizikoStredni => 'stredné riziko';

  @override
  String get f9RizikoVysoke => 'vyššie riziko identifikácie';

  @override
  String get f9RizikoNezname => 'riziko neuvedené';

  @override
  String get f9PruvodceNadpis => 'Darovať dáta';

  @override
  String f9KrokZ(int krok, int celkem) {
    return 'Krok $krok z $celkem';
  }

  @override
  String get f9Pokracovat => 'Pokračovať';

  @override
  String get f9Zpet => 'Späť';

  @override
  String get f9UcelNadpis => 'Prečo a komu';

  @override
  String get f9UcelText =>
      'Svoje dáta môžete dobrovoľne darovať výskumu, ktorý vedie autor projektu GlucoBite. Pomôžu zlepšovať aplikáciu a lepšie porozumieť cukrovke. Váš server pripraví zašifrovaný balík a uvidíte jeho náhľad. Keď je na serveri nastavená prijímacia schránka, balík sa po zapnutí odosiela automaticky 1× denne; inak ho môžete stiahnuť a zdieľať sami. Vypnúť môžete kedykoľvek.';

  @override
  String get f9UcelPseudonym =>
      'Dáta sú pseudonymizované, nie anonymné: priebeh glykémie je jedinečný a s ďalšími informáciami môže viesť k vašej identifikácii. Ide o údaje o zdraví.';

  @override
  String get f9UcelBezDarovani =>
      'Keď dáta nedarujete, o nič neprídete. Výpočet dávky ani upozornenia na nízku a vysokú glykémiu sa tým nemenia.';

  @override
  String get f9UcelPrijemciNadpis => 'Príjemca (odtlačok kľúča):';

  @override
  String f9UcelPrijemce(String label, String otisk) {
    return '$label: $otisk';
  }

  @override
  String get f9UcelZadnyPrijemce => 'Server zatiaľ nemá žiadneho príjemcu.';

  @override
  String get f9UcelOtiskPorovnejte =>
      'Odtlačok si môžete porovnať s odtlačkom zverejneným na webe GlucoBite.';

  @override
  String get f9KategorieNadpis => 'Čo darovať';

  @override
  String get f9KategorieUvod =>
      'Vyberte, čo smie balík obsahovať. Voliteľné kategórie sú vypnuté, kým ich sami nezapnete.';

  @override
  String get f9KategorieZadnaData => 'zatiaľ žiadne dáta';

  @override
  String get f9KategorieAsponJedna => 'Zapnite aspoň jednu kategóriu.';

  @override
  String get f9IntervalNadpis => 'Ako často';

  @override
  String get f9IntervalUvod => 'Balík vždy obsahuje len nové dáta od minula.';

  @override
  String get f9IntervalDenne => 'Denne';

  @override
  String get f9IntervalTydne => 'Týždenne';

  @override
  String get f9IntervalMesicne => 'Mesačne';

  @override
  String f9IntervalDni(int pocet) {
    return 'Každých $pocet dní';
  }

  @override
  String get f9NahledNadpis => 'Náhľad';

  @override
  String get f9NahledUvod =>
      'Takto by vyzeral balík podľa vášho výberu. Počty sú za celé obdobie, ukážka obsahu je z posledných 24 hodín.';

  @override
  String get f9NahledPripravuji => 'Pripravujem náhľad…';

  @override
  String f9NahledChyba(String duvod) {
    return 'Náhľad sa nepodarilo pripraviť: $duvod';
  }

  @override
  String f9NahledPocet(String soubor, int pocet) {
    return '$soubor: $pocet';
  }

  @override
  String f9NahledObdobi(String zacatek, String konec) {
    return 'Obdobie (posunuté): $zacatek – $konec';
  }

  @override
  String get f9NahledOdstraneno => 'Odstránené z balíka:';

  @override
  String get f9NahledText => 'Presný obsah ukážky';

  @override
  String get f9NahledPrazdny => 'Server nevrátil žiadne počty.';

  @override
  String get f9SouhlasNadpis => 'Súhlas';

  @override
  String get f9SouhlasChybiText =>
      'Znenie tohto súhlasu sa zo servera nepodarilo načítať. Bez neho darovanie zapnúť nejde.';

  @override
  String get f9SouhlasCheckSouhlas => 'Súhlasím s textom vyššie.';

  @override
  String get f9SouhlasCheckDospely =>
      'Mám 18 rokov alebo viac a darujem len svoje vlastné dáta.';

  @override
  String get f9SouhlasZapnout => 'Súhlasím a zapnúť darovanie';

  @override
  String f9SouhlasChyba(String duvod) {
    return 'Darovanie sa nepodarilo zapnúť: $duvod';
  }

  @override
  String get f9KodNadpis => 'Odvolací kód';

  @override
  String get f9KodUvod =>
      'Kód slúži na to, aby príjemca spoznal, že darovanie odvolávate práve vy. Server ho znova neukáže.';

  @override
  String get f9KodServerZna =>
      'Váš server kód pozná tiež a pri odvolaní ho vloží sám. Ak stratíte server, zostane len kópia v telefóne a tá, ktorú si uložíte inde.';

  @override
  String get f9KodKopirovat => 'Kopírovať';

  @override
  String get f9KodZkopirovan => 'Kód je skopírovaný.';

  @override
  String get f9KodSdilet => 'Zdieľať';

  @override
  String get f9KodUlozit => 'Uložiť do telefónu';

  @override
  String get f9KodUlozen => 'Kód je uložený v zabezpečenom úložisku telefónu.';

  @override
  String get f9KodUlozitChyba =>
      'Kód sa do telefónu nepodarilo uložiť. Skopírujte si ho prosím.';

  @override
  String get f9KodUzUkazan =>
      'Odvolací kód vám server už ukázal skôr. Znova sa nezobrazuje.';

  @override
  String get f9KodChybi =>
      'Server odvolací kód neposlal a neuviedol prečo. Pri odvolaní ho server vloží sám.';

  @override
  String get f9KodOdejitNadpis => 'Odísť bez uloženia kódu?';

  @override
  String get f9KodOdejitText => 'Kód už znova neuvidíte.';

  @override
  String get f9KodOdejit => 'Odísť';

  @override
  String get f9KodSdiletPredmet => 'GlucoBite – odvolací kód darovania dát';

  @override
  String get f9HotovoNadpis => 'Hotovo';

  @override
  String get f9HotovoText =>
      'Darovanie je zapnuté. Keď je na serveri nastavená prijímacia schránka, balík sa odosiela automaticky 1× denne. Balíky nájdete v Menu → Darovať dáta pre výskum.';

  @override
  String get f9HotovoVytvorit => 'Vytvoriť balík hneď';

  @override
  String get f9NazvyJidel =>
      'Balík obsahuje aj názvy jedál (napríklad „kurací rezeň so zemiakmi“) – pomáhajú pochopiť, čo ste jedli. Poznámky, ktoré si píšete, nikdy neodchádzajú.';

  @override
  String get f9KategoriePovinna => 'povinné';

  @override
  String get f9KategorieJadroVysvetleni =>
      'Základ (glykémie, dávky inzulínu, jedlá, záchranné sacharidy, nastavenie liečby a výmeny senzora) je súčasťou každého daru a vypnúť nejde – bez neho by dáta výskumu nedávali zmysel. Patrí k nemu aj vekové pásmo (po 5 rokoch, určí sa raz pri zapnutí), pásmo dĺžky diabetu a pohlavie, ak ho máte v profile vyplnené. Dátum narodenia sa neposiela. Ak základ darovať nechcete, darovanie nezapínajte.';

  @override
  String get f9KodZobrazit => 'Zobraziť odvolací kód';

  @override
  String get f9KodNacistChyba => 'Kód sa z telefónu nepodarilo načítať.';

  @override
  String get f9SchrankaOdeslat => 'Odoslať teraz';

  @override
  String get f9SchrankaDialogNadpis => 'Odoslať balík teraz?';

  @override
  String get f9SchrankaDialogText =>
      'Tento balík sa odošle do prijímacej schránky výskumu hneď – nečaká na automatické denné odoslanie. Obsah je zašifrovaný – schránka ho neprečíta, otvoriť ho vie len príjemca s kľúčom. Po odoslaní ho ide vziať späť len odvolaním darovania.';

  @override
  String get f9SchrankaDialogPotvrdit => 'Odoslať';

  @override
  String get f9SchrankaOdeslano => 'Odoslané do schránky.';

  @override
  String get f9SchrankaUzOdeslano => 'Balík už bol do schránky odoslaný skôr.';

  @override
  String f9BalicekOdeslan(String datum) {
    return 'Odoslané do schránky: $datum';
  }

  @override
  String f9BalicekOdeslaniChyba(String duvod) {
    return 'Posledný pokus o odoslanie sa nepodaril: $duvod';
  }

  @override
  String get f9SchrankaNenastavena =>
      'Prijímacia schránka na serveri nie je nastavená – balíky zatiaľ ide len stiahnuť a zdieľať ručne.';

  @override
  String get f9SchrankaServerNeumi =>
      'Odosielanie do schránky tento server zatiaľ nevie (je staršia verzia). Balíky ide stiahnuť a zdieľať ručne.';

  @override
  String get f9OdvolaniOdeslatDoSchranky => 'Odoslať odvolanie do schránky';

  @override
  String get f9OdvolaniOdeslano =>
      'Odvolanie odišlo do schránky. Kód si nechajte – zíde sa, ak si budete chcieť overiť vymazanie.';

  @override
  String f9OdvolaniOdeslaniChyba(String duvod) {
    return 'Odvolanie sa nepodarilo odoslať: $duvod Môžete ho zdieľať ako súbor alebo poslať ručne (označenie darcu a kód).';
  }

  @override
  String get f9DuvodDropboxNotConfigured =>
      'Prijímacia schránka na serveri nie je nastavená.';

  @override
  String get f9DuvodDonationDisabled =>
      'Darovanie je na serveri vypnuté, nič sa neodosiela.';

  @override
  String get f9DuvodPackageNotReady =>
      'Balík ešte nie je pripravený (alebo už bol vymazaný).';

  @override
  String get f9DuvodPackageTooLarge => 'Balík je pre schránku príliš veľký.';

  @override
  String get f9DuvodDropboxUnreachable =>
      'Schránka teraz neodpovedá. Skúste to neskôr alebo balík zdieľajte ručne.';

  @override
  String get f9DuvodDropboxRejected =>
      'Schránka balík odmietla. Skúste to neskôr alebo ho zdieľajte ručne.';

  @override
  String get f9DokumentyTlacitko => 'Dokumenty k darovaniu';

  @override
  String f9DokumentyVerze(String verze) {
    return 'Verzia dokumentov: $verze';
  }

  @override
  String get f9DokumentyPrazdne => 'Server neposlal žiadny dokument.';

  @override
  String f9DokumentyChyba(String duvod) {
    return 'Dokumenty sa nepodarilo načítať: $duvod';
  }

  @override
  String get f9DokumentyServerNeumi =>
      'Váš server dokumenty k darovaniu zatiaľ nevie ukázať (je staršia verzia).';

  @override
  String get f9VymazNadpis => 'Darovali ste dáta pre výskum';

  @override
  String get f9VymazText =>
      'Vymazaním účtu sa nevymažú dáta, ktoré už dostal prevádzkovateľ výskumu – vymažú sa len po odvolaní. Chcete mu pred vymazaním účtu poslať odvolanie?';

  @override
  String get f9VymazSdiletSoubor => 'Zdieľať odvolací súbor';

  @override
  String get f9VymazPokracovatBez => 'Pokračovať bez odvolania';

  @override
  String get f9VymazPokracovatBezPozn =>
      'Kód sa vymaže s účtom. Odvolať potom pôjde len s kódom, ktorý máte uložený inde.';

  @override
  String get f9SchrankaAutomaticky =>
      'Balík sa odosiela automaticky 1× denne do prijímacej schránky. Vypnúť môžete kedykoľvek prepínačom nižšie.';

  @override
  String f9PosledniOdeslani(String datum) {
    return 'Posledné odoslanie: $datum';
  }

  @override
  String get f9ZatimNeodeslano => 'Zatiaľ nič neodoslané.';

  @override
  String get f9VolitelneNadpis => 'Voliteľne: kontakt a domácnosť';

  @override
  String get f9KontaktVolba =>
      'Pripojiť môj e-mail, aby ste ma mohli kontaktovať (napr. kvôli dotazníku alebo výsledkom výskumu)';

  @override
  String get f9KontaktVarovani =>
      'S e-mailom už balíky nie sú pseudonymné – prevádzkovateľ bude vedieť, kto ste. Voliteľné, predvolene vypnuté. Keď voľbu vypnete, e-mail sa na serveri vymaže.';

  @override
  String get f9KontaktEmail => 'E-mail';

  @override
  String get f9KontaktEmailChyba => 'Zadajte platný e-mail.';

  @override
  String get f9DomacnostVolba => 'Označiť, že sme jedna domácnosť (bez mien)';

  @override
  String get f9DomacnostPopis =>
      'Balíky členov rodiny na tomto serveri ponesú spoločné náhodné číslo. Voliteľné, predvolene vypnuté.';

  @override
  String f9KontaktStav(String email) {
    return 'Pripojený e-mail na kontakt: $email';
  }

  @override
  String get f9DomacnostStav => 'Označené ako jedna domácnosť.';

  @override
  String f9VolbyNeulozeny(String duvod) {
    return 'Voľby kontaktu a domácnosti sa nepodarilo uložiť: $duvod Darovanie je zapnuté, voľby môžete zmeniť neskôr.';
  }

  @override
  String get f9KatCycle => 'Tehotenstvo a menštruačný cyklus';

  @override
  String get f9NahledZakladniUdaje =>
      'Navyše odídu základné údaje: vekové pásmo (po 5 rokoch, určené raz pri zapnutí), pásmo dĺžky diabetu a pohlavie z profilu (keď nie je vyplnené, odíde „neuvedené“). Dátum narodenia sa neposiela.';

  @override
  String get f9IntervalDenneInfo =>
      'Balík sa pripravuje a (keď je nastavená prijímacia schránka) odosiela automaticky 1× denne. Vždy obsahuje len nové dáta od minula.';

  @override
  String get f9DuvodNotRevoked =>
      'Darovanie ešte nie je odvolané – odvolaciu správu nejde odoslať.';

  @override
  String get f9DuvodNoIdentity =>
      'Server k vám nemá žiadnu identitu darcu (darovanie zrejme nikdy nebolo zapnuté).';

  @override
  String get f9DuvodDocumentsUnavailable =>
      'Dokumenty k darovaniu teraz nie sú na serveri k dispozícii.';

  @override
  String get f9DuvodCycleDataNotCollected =>
      'Menštruačný cyklus aplikácia zatiaľ nezbiera – kategória nesie len údaj o tehotenstve z profilu.';

  @override
  String get f9BalicekStavSent => 'Odoslané do schránky';

  @override
  String f9OdvolaniDropy(String smazano, String nenalezeno, String chyba) {
    return 'V schránke: vymazané čakajúce balíky $smazano, už vyzdvihnuté alebo nenájdené $nenalezeno, nepodarilo sa vymazať $chyba.';
  }

  @override
  String get f9ProfilPohlavi => 'Pohlavie';

  @override
  String get f9ProfilNeuvedeno => 'Neuvedené';

  @override
  String get f9ProfilPohlaviZena => 'Žena';

  @override
  String get f9ProfilPohlaviMuz => 'Muž';

  @override
  String get f9ProfilPohlaviJine => 'Iné';

  @override
  String get f9ProfilNechciUvest => 'Nechcem uviesť';

  @override
  String get f9ProfilTehotenstvi => 'Tehotenstvo';

  @override
  String get f9ProfilTehotenstviAno => 'Áno, tehotenstvo práve prebieha';

  @override
  String get f9ProfilTehotenstviNe => 'Nie';

  @override
  String get f9ProfilVysvetleni =>
      'Voliteľné. Slúži len na darovanie dát pre výskum. Na výpočet dávky ani upozornenia nemá žiadny vplyv.';

  @override
  String get f9CyklusSouhlasNadpis =>
      'Súhlas: tehotenstvo a menštruačný cyklus';

  @override
  String get f9CyklusSouhlasCheck =>
      'Súhlasím s darovaním údajov o tehotenstve a menštruačnom cykle podľa textu vyššie.';

  @override
  String get f9CyklusSouhlasPotvrdit => 'Súhlasím a zapnúť';

  @override
  String get f9CyklusSouhlasChybi =>
      'Text súhlasu sa nepodarilo načítať – kategóriu nejde zapnúť.';

  @override
  String get f9DuvodCycleConsentMissing =>
      'Chýba samostatný súhlas s darovaním údajov o tehotenstve a cykle.';

  @override
  String get wizardV2CgmSyaiSub =>
      'Hodnoty z oficiálnej aplikácie Syai v tomto telefóne';

  @override
  String get wizardV2CgmSyaiHow =>
      'Hodnoty Syai prídu priamo z oficiálnej aplikácie Syai v tomto telefóne (bez internetu a bez prihlásenia). Potvrďte, že ju používate, a zapnite v nej zdieľanie podľa návodu.';

  @override
  String get sensorSyaiTitle => 'Syai';

  @override
  String get sensorSyaiIntro =>
      'GlucoBite preberá glykémiu z oficiálnej aplikácie Syai, ktorá so senzorom komunikuje cez Bluetooth. Hodnoty sa zobrazujú, strážia ich alarmy, posielajú sa na server a ukazujú na hodinkách rovnako ako pri Libre alebo Dexcome.';

  @override
  String get sensorSyaiPotvrzeni =>
      'Používam senzory Syai, mám nainštalovanú oficiálnu aplikáciu Syai a funguje mi spojenie senzora s ňou (Bluetooth)';

  @override
  String get sensorSyaiNavodTitle => 'Ako zapnúť zdieľanie v aplikácii Syai';

  @override
  String get sensorSyaiNavodKroky =>
      '1. V aplikácii Syai: Profil → Ekosystém Syai Health → Health Connect → pripojte a povoľte zápis glukózy.\n2. Vráťte sa sem, zapnite Syai a ťuknite na „Povoliť čítanie z Health Connect“ (glukóza a čítanie na pozadí).\n3. GlucoBite hodnoty prevezme sám, prvá by mala prísť do 5 minút.\n\nTip: povoľte výnimku z optimalizácie batérie pre obe aplikácie (Syai aj GlucoBite).';

  @override
  String get sensorSyaiZapnout => 'Zapnúť Syai';

  @override
  String get sensorSyaiVypnout => 'Vypnúť Syai';

  @override
  String get sensorSyaiVypnoutInfo =>
      'Vypnutie zastaví len príjem hodnôt zo Syai. Alarmy z ostatných senzorov (Libre, Dexcom) bežia ďalej bez zmeny.';

  @override
  String get sensorSyaiPotvrzeniChybi => 'Najprv zaškrtnite potvrdenie vyššie.';

  @override
  String sensorSyaiChybaZapnuti(String duvod) {
    return 'Syai sa nepodarilo zapnúť: $duvod';
  }

  @override
  String get sensorSyaiStavVypnuto => 'Vypnuté';

  @override
  String get sensorSyaiStavCekam => 'Čakám na prvú hodnotu…';

  @override
  String get sensorSyaiStavPripojeno => 'Syai pripojené ✅';

  @override
  String get sensorSyaiStavNicNeprislo => 'Zatiaľ neprišla žiadna hodnota';

  @override
  String get sensorSyaiStavMlci => 'Syai neposiela dáta (dlhšie ako 15 minút)';

  @override
  String get sensorSyaiCoZkontrolovat =>
      'Skontrolujte: aplikácia Syai beží, senzor je s ňou spojený (Bluetooth), zdieľanie je zapnuté (návod nižšie) a obe aplikácie majú výnimku z optimalizácie batérie. Kým hodnoty neprídu, nemôže z nich GlucoBite strážiť alarmy.';

  @override
  String sensorSyaiPosledniHodnota(String hodnota, String cas) {
    return 'Posledná hodnota: $hodnota ($cas)';
  }

  @override
  String get sensorSyaiZadnaHodnota =>
      'Zo Syai zatiaľ v telefóne nie je žiadna hodnota.';

  @override
  String sensorSyaiOtisk(String otisk) {
    return 'Odtlačok podpisu aplikácie Syai: $otisk';
  }

  @override
  String get sensorSyaiOtiskNeznamy =>
      'Odtlačok podpisu aplikácie Syai sa uloží s prvou prijatou hodnotou.';

  @override
  String get sensorSyaiVarovani =>
      'Vyzerá to, že hodnoty CGM nie sú úplne z aplikácie Syai — preverte to, prosím. Hodnoty sa ďalej zobrazujú a strážia ich alarmy.';

  @override
  String get sensorSyaiJenAndroid =>
      'Príjem hodnôt zo Syai zatiaľ funguje len na Androide.';

  @override
  String get vsServerLabel => 'Server';

  @override
  String get vsServerHint => 'https://adresa-vasho-servera';

  @override
  String get vsServerNapoveda =>
      'Napíšte adresu servera a ťuknite na „Overiť a uložiť“. Až potom sa prihláste alebo si založte účet.';

  @override
  String get vsServerNeznamy =>
      'Aplikácia nevie, na aký server patrí — zadajte adresu svojho servera GlucoBite.';

  @override
  String get vsServerZmenit => 'Zmeniť server';

  @override
  String get vsServerUlozit => 'Overiť a uložiť';

  @override
  String get vsServerNeplatna =>
      'Toto nie je platná adresa servera (https://…, bez cesty a bez lomky na konci).';

  @override
  String get vsServerNepovolena =>
      'Aplikácia sa smie pripojiť len k serveru s https://.';

  @override
  String get vsServerNeniGlucoBite =>
      'Na tejto adrese nebeží GlucoBite server.';

  @override
  String get vsServerNedostupny =>
      'Server teraz neodpovedá — skontrolujte adresu a pripojenie k internetu.';

  @override
  String get vsServerUlozeno => 'Server uložený ✅';

  @override
  String vsNeodeslaneServer(String popis, String server) {
    return 'Server teraz zmeniť nejde: v telefóne ležia neodoslané záznamy ($popis) pre server $server. Prihláste sa k nemu a odošlite ich — alebo ich vedome zahoďte.';
  }

  @override
  String vsNeodeslaneUcet(String popis, String server) {
    return 'Týmto účtom sa teraz prihlásiť nedá: v telefóne ležia neodoslané záznamy predchádzajúceho účtu ($popis) na serveri $server. Prihláste sa najprv tým účtom a odošlite ich — alebo ich vedome zahoďte.';
  }

  @override
  String get vsZahoditTlacitko => 'Zahodiť neodoslané…';

  @override
  String get vsZahoditTitulek => 'Zahodiť neodoslané záznamy?';

  @override
  String vsZahoditText(String popis) {
    return 'Natrvalo sa zmaže: $popis. Na server sa už nedostanú. Na potvrdenie opíšte slovo ZAHODIT.';
  }

  @override
  String vsZahoditTelemetrie(int count) {
    return 'Záznamy diagnostiky ($count) sa neodošlú a zahodia.';
  }

  @override
  String get vsZahoditPotvrdit => 'Zahodiť';

  @override
  String get vsZahoditHotovo => 'Neodoslané záznamy zahodené.';

  @override
  String get vsRegistraceVypnuta =>
      'Registrácia na tomto serveri nie je zapnutá — účet vám založí správca vášho servera.';

  @override
  String vsOdhlaseniNeodeslane(String popis) {
    return 'V telefóne ležia neodoslané záznamy: $popis. Po odhlásení pôjdu odoslať len po prihlásení k rovnakému serveru a účtu.';
  }

  @override
  String get vsOdhlaseniNejdrivOdeslat => 'Najprv odoslať';

  @override
  String get vsOdhlaseniOdeslano => 'Odoslané — nič ďalšie nečaká ✅';

  @override
  String vsOdhlaseniOdeslatSelhalo(String duvod) {
    return 'Všetko odoslať sa nepodarilo ($duvod). Skúste to znova, keď bude server dostupný.';
  }

  @override
  String get vsNastaveniServer => 'Server';

  @override
  String get vsNastaveniServerNeznamy => 'neznámy — aplikácia nevie, kam patrí';

  @override
  String get vsNastaveniServerZmena =>
      'Server sa mení na prihlasovacej obrazovke (po odhlásení).';

  @override
  String get vsPozadiBezAdresy =>
      'Sledovanie na pozadí nevie, na aký server posielať dáta. Alarmy z Libre bežia ďalej, ale dáta sa neodosielajú. Prihláste sa znova k svojmu serveru.';

  @override
  String get vsNovejsiVerzeSpravce =>
      'Je k dispozícii novšia verzia — povedzte si o novú APK správcovi svojho servera.';

  @override
  String get vsOdkazUSpravce => 'Odkaz k vyžiadaniu u správcu servera';

  @override
  String get syaiZdrojDavkyNeovereny =>
      'Zdroj glykémie: Syai (neoverený odosielateľ)';

  @override
  String get vs2ExportTlacitko => 'Uložiť do súboru…';

  @override
  String get vs2ExportTitulek => 'Uložiť neodoslané záznamy do súboru';

  @override
  String vs2ExportCo(String popis) {
    return 'Do súboru sa uloží: $popis.';
  }

  @override
  String get vs2ExportNicKUlozeni =>
      'Nie je čo uložiť — žiadny z čakajúcich záznamov sa nedá preniesť.';

  @override
  String get vs2ExportZdravotni =>
      '⚠️ Súbor obsahuje vaše zdravotné údaje. Uložte ho len tam, kam nikto cudzí nemá prístup.';

  @override
  String vs2ExportFotky(int count) {
    return 'Fotky jedál čakajúce na nahranie sa do súboru neprenesú (počet: $count).';
  }

  @override
  String vs2ExportNeprenosne(int count) {
    return 'Neodoslané úpravy skorších záznamov a ostatné čakajúce operácie sa neprenesú (počet: $count).';
  }

  @override
  String get vs2ExportUlozit => 'Uložiť a overiť';

  @override
  String vs2ExportOvereno(int count) {
    return 'Uložené a overené ✅ (súborov: $count).';
  }

  @override
  String get vs2ExportNeovereno =>
      'Uložený súbor sa nepodarilo spätne prečítať a overiť — nič sa neuvoľnilo. Skúste iné miesto uloženia.';

  @override
  String get vs2ExportZruseno =>
      'Ukladanie zrušené — nič sa neuvoľnilo, záznamy zostávajú v telefóne.';

  @override
  String vs2ExportNadLimit(int count) {
    return 'Záznamov je toľko, že sa nevojdú ani do $count súborov po 1 MiB. Súbor sa neuložil — záznamy zostávajú v telefóne.';
  }

  @override
  String vs2ExportNejde(String duvod) {
    return 'Súbor teraz uložiť nejde ($duvod). Záznamy zostávajú v telefóne.';
  }

  @override
  String get vs2ExportUvolnit => 'Uvoľniť — záznamy sú v súbore';

  @override
  String get vs2ExportUvolnitText =>
      'Po uvoľnení sa neodoslané záznamy z telefónu zmažú (zostanú len v uloženom súbore) a pôjde zmeniť server alebo účet. Na nový server ich dostanete cez Nastavenia → Importovať neodoslané záznamy.';

  @override
  String get vs2ExportMezitimPribylo =>
      'Medzitým pribudli nové neodoslané záznamy — uložte súbor znova.';

  @override
  String get vs2ExportUvolneno =>
      'Uvoľnené — záznamy sú už len v uloženom súbore.';

  @override
  String get vs2Zavrit => 'Zavrieť';

  @override
  String get vs2NovyServerTlacitko => 'Odoslať až na nový server…';

  @override
  String get vs2NovyServerTitulek => 'Odoslať záznamy až na nový server?';

  @override
  String vs2NovyServerText(String popis, String server) {
    return 'Záznamy ($popis) zo servera $server sa odložia nabok (karanténa). Nič sa neodošle, kým po prihlásení k novému serveru nepotvrdíte, že patria vám — opísaním slova MOJE. Dovtedy nie sú v grafe, v IOB ani v novom účte.';
  }

  @override
  String vs2NovyServerNeprenosne(int fotky, int operace) {
    return 'Neprenesie sa a zahodí sa: fotky jedál čakajúce na nahranie ($fotky), neodoslané úpravy a ostatné operácie ($operace). Na potvrdenie opíšte slovo ZAHODIT.';
  }

  @override
  String get vs2NovyServerPotvrdit => 'Odložiť a zmeniť server';

  @override
  String get vs2NovyServerHotovo =>
      'Záznamy odložené nabok. Po prihlásení k novému serveru sa aplikácia opýta, či patria vám.';

  @override
  String get vs2ImportTile => 'Importovať neodoslané záznamy';

  @override
  String get vs2ImportTileSub =>
      'Zo súboru uloženého pri zmene servera alebo účtu';

  @override
  String get vs2NahledTitulek => 'Náhľad importu';

  @override
  String vs2NahledCo(String popis) {
    return 'Záznamy: $popis.';
  }

  @override
  String vs2NahledRozsah(String od, String az) {
    return 'Obdobie: $od – $az.';
  }

  @override
  String vs2NahledZdroj(String server, String ucet) {
    return 'Zo servera $server, účet č. $ucet.';
  }

  @override
  String vs2NahledNove(int count) {
    return 'Nových na import: $count.';
  }

  @override
  String vs2NahledExistuji(int count) {
    return 'Už v telefóne sú (preskočia sa): $count.';
  }

  @override
  String vs2NahledNeplatne(int count) {
    return 'Neprejdú kontrolou (mimo rozsahu alebo z budúcnosti) a nenaimportujú sa: $count.';
  }

  @override
  String vs2NahledDuplicity(int count) {
    return '⚠️ Možné duplicity (rovnaký druh, čas ±5 min, rovnaké množstvo): $count. Ručne zadaný záznam má iný kľúč, server ho sám nespozná.';
  }

  @override
  String get vs2NahledVynechat => 'Vynechať možné duplicity';

  @override
  String get vs2NahledMojeOtazka =>
      'Patria tieto záznamy vám — rovnakému človeku ako účet, ku ktorému ste teraz prihlásení? Na potvrdenie opíšte slovo MOJE.';

  @override
  String get vs2NahledImportovat => 'Importovať';

  @override
  String get vs2NahledNicNoveho => 'Nič nové na import.';

  @override
  String vs2ImportHotovo(int vlozeno, int preskoceno, int neplatne) {
    return 'Naimportované: $vlozeno, preskočené: $preskoceno, neplatných: $neplatne. Odošle sa pri ďalšej synchronizácii.';
  }

  @override
  String vs2ImportChyba(String duvod) {
    return 'Súbor nejde naimportovať: $duvod.';
  }

  @override
  String get vs2ChybaFormat =>
      'nie je to súbor neodoslaných záznamov GlucoBite';

  @override
  String get vs2ChybaVerze =>
      'súbor je z novšej verzie aplikácie — aktualizujte aplikáciu';

  @override
  String get vs2ChybaVelky => 'súbor je väčší ako 1 MiB';

  @override
  String get vs2ChybaNelze => 'súbor nejde prečítať';

  @override
  String get vs2ImportBezUctu =>
      'Aplikácia nevie, ku ktorému účtu záznamy pridať — prihláste sa prosím znova.';

  @override
  String get vs2KarantenaTitulek => 'Záznamy z iného servera';

  @override
  String vs2KarantenaOtazka(
      String popis, String od, String az, String server, String ucet) {
    return 'V telefóne čakajú neodoslané záznamy ($popis, $od – $az) zo servera $server, účet č. $ucet. Patria vám — rovnakému človeku ako účet, ku ktorému ste sa teraz prihlásili?';
  }

  @override
  String get vs2KarantenaAno => 'Áno, ukázať náhľad';

  @override
  String get vs2KarantenaNe => 'Nepatria mne';

  @override
  String get vs2KarantenaOdmitnuto =>
      'Nič sa neodošle. Záznamy zostávajú v telefóne — v Nastaveniach ich môžete uložiť do súboru alebo zahodiť.';

  @override
  String vs2KarantenaPreneseno(int count) {
    return 'Prenesené: $count. Odošlú sa na tento server.';
  }

  @override
  String vs2KarantenaPruh(String popis) {
    return '⚠️ V telefóne čakajú záznamy z iného servera ($popis). Neodosielajú sa, kým o nich nerozhodnete.';
  }

  @override
  String vs2KarantenaPruhDavky(int count) {
    return 'Neodoslané dávky čakajú na potvrdenie ($count) — IOB ich nemusí obsahovať.';
  }

  @override
  String get vs2KarantenaPrenest => 'Preniesť…';

  @override
  String get vs2KarantenaZahozeno => 'Záznamy z iného servera zahodené.';

  @override
  String vs2SmazaniKarantenaText(String popis) {
    return 'V telefóne čakajú záznamy z iného servera ($popis) — nie sú na žiadnom serveri. Pred zmazaním účtu ich môžete uložiť do súboru. Zmazanie účtu ich z telefónu neodstráni.';
  }

  @override
  String get vs2SmazaniPokracovat => 'Pokračovať k zmazaniu';

  @override
  String vzkSyaiHodnotaJenVeFronte(String cas) {
    return 'Posledná hodnota zo Syai prišla $cas. Do histórie v telefóne sa prenesie pri ďalšom otvorení Prehľadu.';
  }

  @override
  String get vzkSyaiOtiskNeznamyPoHodnote =>
      'Hodnoty zo Syai prichádzajú, ale odtlačok podpisu aplikácie Syai nepoznáme — aplikácia Syai (com.syai.tag) v telefóne nie je vidieť. Hodnoty sa ďalej zobrazujú a strážia alarmy; preverte to prosím.';

  @override
  String get vzkLoginObnovaDocasneSelhala =>
      'Prihlásenie sa teraz nepodarilo obnoviť (sieť alebo server neodpovedá). Nič sme neodhlásili — dáta v telefóne zostávajú a alarmy z hodnôt senzora v telefóne bežia ďalej. Hodnoty zo servera sa stiahnu, keď sa prihlásenie obnoví: skúste to znova, alebo sa prihláste nižšie.';

  @override
  String vzkZdrojGlykemie(String zdroj) {
    return 'Zdroj glykémie: $zdroj';
  }

  @override
  String get vzkZdrojGlykemieGlukometr =>
      'Zdroj glykémie: ručné meranie (glukomer)';

  @override
  String vzkZdrojGlykemieNeznamy(String kod) {
    return 'Zdroj glykémie: neznámy zdroj ($kod)';
  }

  @override
  String get vzkZdrojGlykemieNevime =>
      'Zdroj glykémie: nevieme — hodnotu sa v telefóne nepodarilo dohľadať';

  @override
  String vzkKarantenaDavkyKarta(int count, int hodiny) {
    return 'Z iného servera čakajú na potvrdenie dávky z posledných $hodiny h ($count) — IOB ich neobsahuje, aktívny inzulín preto môže byť vyšší. Rozhodnite o nich v Nastaveniach.';
  }

  @override
  String vzkKarantenaDavkyNevime(int hodiny) {
    return 'Nevieme, či z iného servera nečakajú na potvrdenie dávky z posledných $hodiny h (nepodarilo sa to prečítať) — aktívny inzulín preto môže byť vyšší, než ukazuje IOB.';
  }

  @override
  String vzkSyaiFrontaNadLimit(int pocet) {
    return 'Vo fronte Syai v telefóne je $pocet starých dielov (viac než obvykle) — merania sa dlho nedostali na server ani do lokálnej databázy. Nič sa nemaže. Otvorte prosím Prehľad a skontrolujte pripojenie k serveru.';
  }

  @override
  String get vzkSyaiFrontaNevime =>
      'Stav fronty Syai v telefóne sa nepodarilo zistiť.';

  @override
  String vzkSyaiZachrana(int pocet) {
    return 'V telefóne je odložená fronta Syai z predchádzajúceho účtu ($pocet meraní). Nikam sa neodosiela a nepoužíva. Pri zmazaní účtu alebo pri exporte neodoslaných záznamov vám ju aplikácia ponúkne uložiť do súboru.';
  }

  @override
  String get vzkSyaiPushServerBezSyai =>
      'Server zatiaľ Syai nepodporuje (staršia verzia) — hodnoty Syai sa naň neposielajú a čakajú v telefóne. Alarmy z nich bežia ďalej. Po aktualizácii servera sa odošlú samy.';

  @override
  String get vzkSyaiPushServerOdmitl =>
      'Server hodnoty Syai odmietol ako neznámy zdroj (staršia verzia) — čakajú v telefóne a alarmy z nich bežia ďalej. Po aktualizácii servera sa odošlú samy.';

  @override
  String get vzkSyaiPushNevime =>
      'Nepodarilo sa overiť, či server Syai podporuje — hodnoty Syai zatiaľ čakajú v telefóne. Alarmy z nich bežia ďalej.';

  @override
  String vzkZdrojGlykemieViceZdroju(String zdroje) {
    return 'Zdroj glykémie: v rovnakom čase viac zdrojov ($zdroje) — nevieme, z ktorého je hodnota vyššie';
  }

  @override
  String get vzkKarantenaPruhNevime =>
      '⚠️ Nevieme, či v telefóne nečakajú záznamy z iného servera — nepodarilo sa ich prečítať. Nič sa nemaže. Skúste aplikáciu zavrieť a znova otvoriť.';

  @override
  String get myDataDeleteWarningIrreversible =>
      'Zmazanie nejde vrátiť späť. Účet ani dáta už nepôjde obnoviť — ani zo zálohy.';

  @override
  String get myDataDeleteWarningPhoneTitle => 'Dáta v tomto telefóne';

  @override
  String get myDataDeleteWarningPhoneBody =>
      'História, nastavenia aj prihlásenie k senzoru sa z telefónu zmažú a aplikácia sa odhlási.';

  @override
  String get myDataDeleteWarningLocalTitle =>
      'V telefóne a zatiaľ nie na serveri';

  @override
  String myDataDeleteWarningUnsent(String popis) {
    return 'Neodoslané záznamy: $popis. Po zmazaní účtu ich už nepôjde odoslať.';
  }

  @override
  String get myDataDeleteWarningUnsentNone => 'Neodoslané záznamy: žiadne.';

  @override
  String get myDataDeleteWarningUnsentUnknown =>
      'Neodoslané záznamy: nevieme, koľko ich je (nepodarilo sa ich spočítať). Pre istotu ich uložte do súboru.';

  @override
  String myDataDeleteWarningQuarantine(int count) {
    return 'Záznamy z iného servera (počet: $count): nie sú na žiadnom serveri. Po zmazaní účtu vám aplikácia ponúkne uložiť kópiu alebo ich (po potvrdení) vymazať.';
  }

  @override
  String get myDataDeleteWarningQuarantineUnknown =>
      'Záznamy z iného servera: nevieme, koľko ich je (nepodarilo sa ich prečítať).';

  @override
  String myDataDeleteWarningSyai(int count) {
    return 'Odložená fronta Syai (počet hodnôt: $count): nie sú na žiadnom serveri. Po zmazaní účtu vám aplikácia ponúkne uložiť kópiu alebo ich (po potvrdení) vymazať.';
  }

  @override
  String get myDataDeleteWarningSyaiUnknown =>
      'Odložená fronta Syai: nevieme, koľko hodnôt v nej je (priečinok Syai sa nepodarilo zistiť). Nič sa z nej nezmaže.';

  @override
  String get myDataDeleteWarningExportHint =>
      'Pred zmazaním si dáta môžete uložiť:';

  @override
  String get myDataDeleteWarningExportUnsent => 'Uložiť neodoslané do súboru…';

  @override
  String get vr1KodPozvankyLabel => 'Kód pozvánky (od správcu servera)';

  @override
  String get vr1KodPozvankyHelper =>
      'Nepovinné. Sem patrí aj inštalačný kód prvého správcu: na úplne novom serveri ho prvý účet opíše zo záznamu (logu) servera a stane sa správcom. Ostatní potrebujú kód od správcu servera (alebo pozývací kód do štúdie).';

  @override
  String get vr1ChybaKodNeplatny =>
      'Kód pozvánky neplatí — je preklepnutý, prepadnutý (platí 7 dní), už použitý alebo zrušený. Požiadajte správcu servera o novú pozvánku.';

  @override
  String get vr1ChybaBezKodu =>
      'Na tomto serveri sa bez pozvánky registrovať nedá. Požiadajte správcu servera o kód pozvánky a zadajte ho vyššie.';

  @override
  String get vr1ChybaSlabeHeslo =>
      'Heslo je príliš slabé alebo príliš bežné. Zvoľte dlhšie heslo (aspoň 8 znakov), ktoré nepoužívate inde.';

  @override
  String get vr1ChybaLimit =>
      'Príliš veľa pokusov o registráciu. Počkajte minútu a skúste to znova.';

  @override
  String vr1OdkazServerJiny(String cil, String aktualni) {
    return 'Pozvánka je pre server $cil. Aplikácia je teraz nastavená na $aktualni.';
  }

  @override
  String vr1OdkazServerZadny(String cil) {
    return 'Pozvánka je pre server $cil. Aplikácia zatiaľ nemá nastavený žiadny server.';
  }

  @override
  String get vr1OdkazServerNeplatny =>
      'Adresa servera v odkaze nie je platná — aplikácia ju nepoužije. Kód pozvánky je predvyplnený.';

  @override
  String get vr1OdkazServerPrihlaseno =>
      'Server sa dá prepnúť len po odhlásení. Kým aplikáciu neprepnete, registrácia prebehne na nastavenom serveri.';

  @override
  String get vr1OdkazServerPrepnout => 'Prepnúť na tento server';

  @override
  String get vr1PrepnoutTitulek => 'Prepnúť server?';

  @override
  String vr1PrepnoutText(String cil) {
    return 'Aplikácia sa prepne na server $cil. Najprv overíme, že tam beží GlucoBite. Keď sú v telefóne neodoslané záznamy, prepnutie sa nevykoná a nič sa nezmaže.';
  }

  @override
  String get vr1PrepnoutAno => 'Prepnúť';

  @override
  String get vr1SekceDomacnost => 'Domácnosť';

  @override
  String get vr1PozvatTitulek => 'Pozvať člena domácnosti';

  @override
  String get vr1PozvatPopis =>
      'Každý člen má vlastný účet a vlastné dáta — nič sa nezdieľa.';

  @override
  String get vr1NejsteSpravce =>
      'Členov domácnosti pozýva správca servera. Ak potrebujete pozvánku pre niekoho ďalšieho, obráťte sa naňho.';

  @override
  String get vr1ServerNeumi =>
      'Váš server pozvánky členov domácnosti nepodporuje — je potrebná novšia verzia servera.';

  @override
  String get vr1ServerNezname =>
      'Nepodarilo sa zistiť, či váš server podporuje pozvánky členov domácnosti. Skúste to neskôr znova.';

  @override
  String get vr1StrankaTitulek => 'Pozvánky do domácnosti';

  @override
  String get vr1StrankaPopis =>
      'Pozvánka je jednorazový kód pre jedného človeka a platí 7 dní. Pozvaný si s ním v aplikácii založí vlastný účet (vlastný e-mail, heslo aj dáta).';

  @override
  String get vr1PoznamkaLabel => 'Pre koho je pozvánka (nepovinné)';

  @override
  String get vr1PoznamkaHint => 'napr. manželka';

  @override
  String get vr1Vytvorit => 'Vytvoriť pozvánku';

  @override
  String get vr1KodJenTedTitulek => 'Pozvánka je hotová';

  @override
  String vr1KodJenTedText(String datum) {
    return 'Kód uvidíte len teraz — po zatvorení okna ho aplikácia už neukáže. Pošlite pozvanému kód alebo celý odkaz. Platí do $datum.';
  }

  @override
  String get vr1DatumNezname => 'neznáme';

  @override
  String get vr1KopirovatKod => 'Kopírovať kód';

  @override
  String get vr1KopirovatOdkaz => 'Kopírovať odkaz';

  @override
  String get vr1Sdilet => 'Zdieľať';

  @override
  String get vr1Zkopirovano => 'Skopírované.';

  @override
  String get vr1ZavritKod => 'Zavrieť — kód sa už neukáže';

  @override
  String vr1SdiletText(String kod, String odkaz, String datum) {
    return 'Pozvánka do GlucoBite: v aplikácii GlucoBite zvoľte „Vytvoriť účet“ a zadajte kód pozvánky $kod. Alebo v telefóne otvorte odkaz: $odkaz — Kód platí do $datum a dá sa použiť len raz.';
  }

  @override
  String get vr1SdiletPredmet => 'Pozvánka do GlucoBite';

  @override
  String get vr1SeznamNadpis => 'Vydané pozvánky';

  @override
  String get vr1SeznamPrazdny => 'Zatiaľ žiadne pozvánky.';

  @override
  String get vr1BezPoznamky => 'Pozvánka bez poznámky';

  @override
  String vr1StavAktivni(String datum) {
    return 'Čaká na použitie · platí do $datum';
  }

  @override
  String vr1StavPouzita(String datum) {
    return 'Použitá · $datum';
  }

  @override
  String vr1StavProsla(String datum) {
    return 'Prepadnutá · $datum';
  }

  @override
  String vr1StavZrusena(String datum) {
    return 'Zrušená · $datum';
  }

  @override
  String get vr1StavNeznamy =>
      'Stav nevieme — server poslal stav, ktorý aplikácia nepozná.';

  @override
  String get vr1ZrusitTlacitko => 'Zrušiť';

  @override
  String get vr1ZrusitTitulek => 'Zrušiť pozvánku?';

  @override
  String vr1ZrusitText(String poznamka) {
    return 'Pozvánka „$poznamka“ prestane platiť a nikto sa s ňou už nezaregistruje. Vrátiť to nejde — prípadne vytvoríte novú pozvánku.';
  }

  @override
  String get vr1ZrusitAno => 'Zrušiť pozvánku';

  @override
  String get vr1Ponechat => 'Ponechať';

  @override
  String get vr1Zruseno => 'Pozvánka je zrušená.';

  @override
  String get vr1ChybaNeniSpravce => 'Pozvánky vytvára len správca servera.';

  @override
  String get vr1ChybaStrop =>
      'Máte 20 aktívnych pozvánok — najprv niektorú zrušte, alebo počkajte, kým vyprší.';

  @override
  String get vr1ChybaUzPouzita => 'Pozvánka už bola použitá — zrušiť ju nejde.';

  @override
  String get vr1ChybaNeexistuje => 'Pozvánka už na serveri nie je.';

  @override
  String get vr1ChybaNacist =>
      'Pozvánky sa nepodarilo načítať. Skontrolujte pripojenie a skúste to znova.';

  @override
  String get vr1ChybaVytvorit =>
      'Pozvánku sa nepodarilo vytvoriť. Skontrolujte pripojenie a skúste to znova.';

  @override
  String get vr1ChybaZrusit =>
      'Pozvánku sa nepodarilo zrušiť. Skontrolujte pripojenie a skúste to znova.';

  @override
  String get vr1ZkusitZnovu => 'Skúsiť znova';

  @override
  String vzkSyaiDbZapisSelhava(String cas, int pocet) {
    return 'Hodnoty Syai sa od $cas nedarí uložiť do databázy v telefóne (čaká hodnôt: $pocet). Zostávajú vo fronte a aplikácia to skúša znova.';
  }

  @override
  String get barcodeCameraDenied =>
      'Aplikácia nemá prístup ku kamere, takže kód teraz nejde naskenovať. Povoľte kameru v nastaveniach telefónu, alebo zadajte hodnoty ručne.';

  @override
  String get barcodeCameraUnavailable =>
      'Kamera sa nespustila (telefón žiadnu neponúkol alebo neodpovedala včas), takže kód teraz nejde naskenovať. Zadajte hodnoty ručne.';

  @override
  String barcodeCameraError(String error) {
    return 'Kamera sa nespustila, takže kód teraz nejde naskenovať. Zadajte hodnoty ručne. (Dôvod: $error)';
  }

  @override
  String get barcodeOpenSettings => 'Otvoriť nastavenia';

  @override
  String get tzZmenaTitulek => 'Zmenilo sa časové pásmo';

  @override
  String tzZmenaPasma(String z, String na) {
    return 'Telefón je teraz v časovom pásme $na (predtým $z).';
  }

  @override
  String tzZmenaPosun(String posun) {
    return 'Posun hodín: $posun';
  }

  @override
  String get tzZmenaDenniUseky =>
      'Aplikácia odteraz počíta deň, noc a časti dňa (noc, ráno, popoludnie, večer) podľa miestneho času.';

  @override
  String get tzZmenaPomery =>
      'Po prelete cez časové pásma môže telo reagovať úplne inak a nastavené ICR, ISF ani ďalšie pomery nemusia sedieť. Upravte si ich sami (napríklad po porade s lekárom). Aplikácia žiadne pomery sama nemení.';

  @override
  String get tzZmenaRozumim => 'Rozumiem';

  @override
  String run5IobPrirazenoOdecteno(String units) {
    return 'z toho $units U patrí k predchádzajúcemu jedlu — odpočíta sa celý aktívny inzulín';
  }

  @override
  String get run5RescueKatalogNenacten =>
      'Vaše položky sa zatiaľ nenačítali — ponúkam všeobecné. Záznam funguje aj tak.';

  @override
  String get run5BpSekce => 'Pripomienka merania tlaku';

  @override
  String get run5BpTitulek => 'Pripomienka merania TK';

  @override
  String get run5BpPodtitulek => 'Pravidelná pripomienka odmerať krvný tlak';

  @override
  String get run5PeroBezNfc => 'pridané ručne (bez NFC)';

  @override
  String get run5NfcNedostupne =>
      'Tento telefón nemá NFC, pero sa preto nedá načítať. Pero môžete pridať bez načítania a dávky zapisovať ručne.';

  @override
  String get run5NfcVypnute =>
      'NFC je vypnuté. Zapnite ho v Nastaveniach telefónu (Pripojené zariadenia → NFC) a skúste to znova.';

  @override
  String get run5NfcNespusteno =>
      'Čítačku NFC sa nepodarilo spustiť. Skúste to znova, prípadne telefón reštartujte.';

  @override
  String get run5DexcomPopis =>
      'Pripojte Dexcom Share — glykémia a alarmy v reálnom čase priamo z cloudu Dexcom. Funguje samostatne aj vedľa iného senzora.';

  @override
  String get run5WizardNextNepripojeno =>
      'Senzor zatiaľ nie je pripojený, glykémia sa preto na prehľade neobjaví. Pripojte ho v Menu → Senzor.';

  @override
  String get run5ShrnutiIsf => 'Citlivosť na inzulín (ISF)';

  @override
  String get run5ShrnutiLecbaHypo => 'Čím liečim hypoglykémiu';

  @override
  String get run5ShrnutiZasoby => 'Zásoby';

  @override
  String run5ShrnutiZasobyPocet(int pocet) {
    return 'Položiek: $pocet';
  }

  @override
  String get run5ShrnutiTermin => 'Ďalšia kontrola u lekára';

  @override
  String get run5ShrnutiHodinky => 'Hodinky / prsteň';

  @override
  String get run5ShrnutiNevyplneno => 'nevyplnené';

  @override
  String get run5ShrnutiNezjisteno =>
      'nezistené (skúste neskôr v Nastaveniach)';

  @override
  String get run5WizardNavratUctu =>
      'Tento účet je už nastavený — hodnoty sú predvyplnené zo servera. Na tomto telefóne stačí prejsť povinné kroky (senzor, upozornenia, Nerušiť, cieľové rozmedzie) a potom ťuknúť na „Dokončiť teraz“.';

  @override
  String run5ExportKompletnostDruhu(String pct) {
    return 'Kompletnosť druhov údajov: $pct %';
  }

  @override
  String run5ExportDnySDaty(int dny, int celkem) {
    return 'Dni s údajmi: $dny z $celkem · kompletnosť = či sú v reporte glykémie, inzulín, jedlá a aktívny inzulín';
  }

  @override
  String get run5TzRestartHint =>
      'Časy v aplikácii sa novému pásmu prispôsobia až po novom spustení aplikácie (zatvorte ju a otvorte znova). Alarmy glykémie bežia ďalej.';

  @override
  String get posledniBolusTed => 'Posledný bolus: práve teraz';

  @override
  String posledniBolusMin(int minuty) {
    return 'Posledný bolus pred $minuty min';
  }

  @override
  String posledniBolusHodMin(int hodiny, int minuty) {
    return 'Posledný bolus pred $hodiny h $minuty min';
  }

  @override
  String posledniBolusDny(int dny) {
    String _temp0 = intl.Intl.pluralLogic(
      dny,
      locale: localeName,
      other: '$dny dňami',
      one: '$dny dňom',
    );
    return 'Posledný bolus pred $_temp0';
  }

  @override
  String get posledniBolusZadnyZaznam =>
      'Posledný bolus: nevieme — v telefóne nie je záznam rýchleho inzulínu';

  @override
  String get posledniBolusNelzeNacist =>
      'Posledný bolus: nevieme — záznamy dávok sa nedajú načítať';

  @override
  String get r39EmailNeovereny =>
      'E-mail zatiaľ nie je overený. Aplikácia funguje ďalej — overenie nič neblokuje.';

  @override
  String get r39PoslatZnovu => 'Poslať overovací e-mail znova';

  @override
  String get r39Odeslano =>
      'Odkaz na overenie sme poslali na váš e-mail (platí 7 dní). Ak nepríde, pozrite sa aj do spamu.';

  @override
  String get r39UzOvereno => 'E-mail je už overený.';

  @override
  String get r39Limit => 'Príliš veľa pokusov. Skúste to znova o minútu.';

  @override
  String get r39BezPosty =>
      'Tento server teraz nevie posielať e-maily (nemá nastavenú odchádzajúcu poštu). Overenie zariadi správca servera.';

  @override
  String get r39BezAdresy =>
      'Tento server nemá nastavenú verejnú adresu, takže odkaz na overenie sa nedá vytvoriť. Overenie zariadi správca servera.';

  @override
  String get r39NelzePoslat =>
      'Server teraz overovací e-mail poslať nevie. Overenie zariadi správca servera.';

  @override
  String get r39BezSpojeni =>
      'Nepodarilo sa spojiť so serverom — overovací e-mail neodišiel. Skontrolujte pripojenie a skúste to znova.';

  @override
  String get r39Neprihlasen =>
      'Prihlásenie vypršalo — overovací e-mail neodišiel. Prihláste sa znova a potom to skúste.';

  @override
  String get r39ServerNeumi =>
      'Tento server opätovné poslanie overovacieho e-mailu ešte nevie (staršia verzia servera).';

  @override
  String r39ChybaKod(int kod) {
    return 'Overovací e-mail sa nepodarilo poslať (chyba servera $kod). Skúste to neskôr.';
  }

  @override
  String get r39Nevime =>
      'Nevieme, či overovací e-mail odišiel — server odpovedal nečakane. Skúste to neskôr.';

  @override
  String get vs2ExportSenzory =>
      'Zmena senzora (nasadenie / výmena / úprava), ktorú server ešte nedostal, sa do súboru neprenesie — senzory sa zálohujú len na server. Aby sa nestratila, prihláste sa predchádzajúcim účtom s pripojením na internet: aplikácia ju odošle sama. Inak sa zahodí.';

  @override
  String get recordHistoryManualGlucoseEdit => 'Upraviť hodnotu';

  @override
  String get recordHistoryManualGlucoseDelete => 'Vymazať';

  @override
  String get recordHistoryManualGlucoseEditTitle => 'Upraviť ručnú glykémiu';

  @override
  String get recordHistoryManualGlucoseEditHint =>
      'Hodnota v mmol/L (1,0–25,0)';

  @override
  String get recordHistoryManualGlucoseEditInvalid =>
      'Zadajte číslo od 1,0 do 25,0 mmol/L.';

  @override
  String get recordHistoryManualGlucoseNoRecalc =>
      'Návrhy dávok, ktoré túto hodnotu už použili, sa spätne neprepočítajú.';

  @override
  String get recordHistoryManualGlucoseDeleteTitle => 'Vymazať ručnú glykémiu?';

  @override
  String recordHistoryManualGlucoseDeleteBody(String value, String time) {
    return 'Vymaže sa hodnota $value mmol/L z $time — v telefóne aj na serveri (odošle sa, keď bude signál).';
  }

  @override
  String get recordHistoryManualGlucoseUpdated => 'Hodnota upravená';

  @override
  String get recordHistoryManualGlucoseDeletedDone => 'Ručná glykémia vymazaná';

  @override
  String get recordHistoryManualGlucoseChangePending =>
      'Zmena je uložená v telefóne a čaká na odoslanie na server.';

  @override
  String get recordHistoryManualGlucoseNotEditable =>
      'Tento záznam sa už nedá upraviť (medzitým bol vymazaný alebo zmenený).';

  @override
  String get poSmazaniZbytekTitulek => 'V telefóne zostali údaje';

  @override
  String poSmazaniZbytekText(String popis) {
    return 'Účet je vymazaný. V telefóne však zostalo: $popis. Nie sú na žiadnom serveri. Môžete si ich uložiť do súboru, nechať v telefóne alebo vymazať.';
  }

  @override
  String poSmazaniKarantena(int pocet) {
    return 'záznamy z iného servera: $pocet';
  }

  @override
  String get poSmazaniKarantenaNevime =>
      'záznamy z iného servera (počet sa nedá zistiť)';

  @override
  String poSmazaniSyai(int pocet) {
    return 'súbory odloženej fronty Syai: $pocet';
  }

  @override
  String poSmazaniSyaiNecitelne(int pocet) {
    return 'z toho sa nedajú prečítať ani uložiť: $pocet';
  }

  @override
  String get poSmazaniUlozit => 'Uložiť kópiu';

  @override
  String get poSmazaniNechat => 'Nechať v telefóne';

  @override
  String get poSmazaniSmazat => 'Vymazať…';

  @override
  String get poSmazaniPotvrzeniTitulek => 'Naozaj vymazať?';

  @override
  String get poSmazaniPotvrzeniText =>
      'Údaje sa z telefónu vymažú nenávratne. Ak ste si neuložili kópiu, nebudete ich mať už nikde.';

  @override
  String get poSmazaniPotvrdit => 'Vymazať';

  @override
  String get poSmazaniHotovo => 'Údaje z telefónu vymazané';

  @override
  String poSmazaniNejdeSmazat(int pocet) {
    return 'Časť údajov sa nedala vymazať a zostáva v telefóne (súborov: $pocet).';
  }

  @override
  String get vsServerQrTlacitko => 'Načítať QR kód';

  @override
  String get vsServerQrTitulek => 'QR kód servera';

  @override
  String get vsServerQrNapoveda =>
      'Namierte kameru na QR kód s adresou servera (dostanete ho od správcu servera).';

  @override
  String get vsServerQrPotvrzeniTitulek => 'Použiť túto adresu servera?';

  @override
  String vsServerQrPotvrzeniText(String origin) {
    return 'Naskenovaná adresa: $origin\n\nAdresa sa vyplní do poľa. Uloží sa až tlačidlom „Uložiť“ — aplikácia server najprv overí.';
  }

  @override
  String get vsServerQrPouzit => 'Použiť';

  @override
  String get vsServerQrNeniAdresa =>
      'QR kód neobsahuje adresu servera (https://…).';

  @override
  String get vsServerQrTajemstvi =>
      'QR kód obsahuje viac než adresu servera (cestu, parametre alebo prihlasovacie údaje), preto ho aplikácia nepoužije. Požiadajte správcu o QR kód len s adresou.';

  @override
  String get b9RezimTitle => 'Tmavý / svetlý režim';

  @override
  String get b9RezimTmavy => 'Tmavý (predvolený)';

  @override
  String get b9RezimSvetly => 'Svetlý';

  @override
  String get b9RezimSystem => 'Podľa systému telefónu';

  @override
  String get b9RezimPoznamka =>
      'Farby glykémie znamenajú v oboch režimoch to isté: nízko červená, v rozmedzí zelená, vysoko žltá.';

  @override
  String get run9IdAplikaceNazev => 'ID aplikácie a odtlačok podpisu';

  @override
  String run9IdAplikaceId(String id) {
    return 'ID aplikácie: $id';
  }

  @override
  String run9IdAplikaceOtisk(String otisk) {
    return 'Odtlačok podpisu (SHA-256): $otisk';
  }

  @override
  String get run9IdAplikaceNevime => 'nevieme (aplikácia ho nezistila)';

  @override
  String get run9IdAplikaceNapoveda =>
      'Odtlačok použije inštalácia vášho servera (odkaz na obnovu hesla). Ťuknutím ID a odtlačok skopírujete.';

  @override
  String get run9IdAplikaceZkopirovano => 'ID aplikácie a odtlačok skopírované';

  @override
  String get p6Titulek => 'Nahlásiť problém';

  @override
  String get p6Popis =>
      'Technický balík bez zdravotných údajov – prezriete si ho a odošlete sami';

  @override
  String get p6Uvod =>
      'Aplikácia pripraví technický balík na nahlásenie chyby. Nič sa neodošle samo: obsah si nižšie celý prezrite a potom ho pošlite sami e-mailom alebo inou aplikáciou.';

  @override
  String get p6CoNeobsahuje =>
      'Obsahuje len verziu aplikácie, model telefónu, verziu Androidu a anonymizované chybové riadky. Neobsahuje glykémie, dávky, jedlá, mená, e-maily, adresu servera ani prístupové kľúče. Anonymizácia nemusí byť dokonalá – preto náhľad.';

  @override
  String get p6Nahled => 'Náhľad celého obsahu';

  @override
  String get p6Prohlednuto =>
      'Náhľad je skontrolovaný a nie sú v ňom osobné ani zdravotné údaje';

  @override
  String p6OdeslatEmailem(String email) {
    return 'Odoslať e-mailom na $email';
  }

  @override
  String get p6Sdilet => 'Zdieľať inou aplikáciou';

  @override
  String get p6Predmet => 'GlucoBite – hlásenie problému';

  @override
  String get p6EmailUvod =>
      'Popíšte prosím, čo sa stalo a kedy (bez glykémií, dávok a mien):';

  @override
  String p6EmailNejde(String email) {
    return 'Poštová aplikácia sa neotvorila. Vyberte aplikáciu v zdieľaní, adresa: $email';
  }

  @override
  String get reportDosahNadpis => 'Lekár sa k odkazu pravdepodobne nedostane';

  @override
  String get reportDosahDuvodTailnet =>
      'Adresa servera je v sieti Tailscale. Odkaz otvorí len zariadenie prihlásené vo vašej sieti Tailscale — lekár mimo nej nie.';

  @override
  String get reportDosahDuvodTsNet =>
      'Adresa servera končí na .ts.net (sieť Tailscale). Lekár mimo vašej siete Tailscale odkaz neotvorí — pokiaľ nemáte zapnutý Tailscale Funnel.';

  @override
  String get reportDosahDuvodDomaciSit =>
      'Adresa servera je v domácej alebo miestnej sieti. Odkaz otvorí len zariadenie v rovnakej sieti — lekár mimo nej nie.';

  @override
  String get reportDosahDuvodBezAdresy =>
      'Odkaz neobsahuje adresu servera (správca servera nenastavil verejnú adresu), takže ho lekár sám neotvorí.';

  @override
  String get reportDosahPdfKroky =>
      'Pošlite lekárovi radšej PDF:\n1. Otvorte report v prehliadači (tlačidlo nižšie).\n2. V reporte ťuknite na „Tisknout / Uložit PDF“ (alebo v menu prehliadača Zdieľať → Tlačiť).\n3. Ako tlačiareň zvoľte „Uložiť ako PDF“.\n4. Skontrolujte, že PDF obsahuje grafy, a pošlite ho lekárovi e-mailom.\nPDF obsahuje vaše zdravotné údaje — posielajte ho len lekárovi.';

  @override
  String get sensorSyaiHcTitle => 'Health Connect';

  @override
  String get sensorSyaiHcInfo =>
      'Aplikácia Syai zatiaľ posiela hodnoty priamo len do iného open-source systému na riadenie inzulínu, preto ich GlucoBite číta z Health Connect. Syai ich tam zapisuje s oneskorením asi 2–5 minút. Je to dočasné riešenie, kým Syai nepridá zdieľanie s ďalšími aplikáciami.';

  @override
  String get sensorSyaiHcPovolit => 'Povoliť čítanie z Health Connect';

  @override
  String get sensorSyaiHcOk => 'Čítanie z Health Connect je povolené ✅';

  @override
  String get sensorSyaiHcChybiGlukoza =>
      'Chýba oprávnenie na čítanie glukózy z Health Connect — bez neho hodnoty Syai neprídu.';

  @override
  String get sensorSyaiHcChybiPozadi =>
      'Chýba oprávnenie na čítanie na pozadí — hodnoty prídu len s otvorenou aplikáciou a so zatvorenou aplikáciou z nich alarmy nepobežia.';

  @override
  String get sensorSyaiHcPozadiNeumi =>
      'Health Connect v tomto telefóne čítanie na pozadí nevie — hodnoty Syai prídu len s otvorenou aplikáciou a so zatvorenou aplikáciou z nich alarmy nepobežia. Aktualizujte Health Connect (Obchod Play) a vráťte sa sem.';

  @override
  String get sensorSyaiHcNedostupne =>
      'Health Connect v tomto telefóne nie je k dispozícii — hodnoty Syai neprídu.';

  @override
  String get sensorSyaiHcNevime => 'Stav Health Connect sa nepodarilo zistiť.';

  @override
  String sensorSyaiHcPosledniCteni(String cas) {
    return 'Posledné čítanie z Health Connect: $cas';
  }

  @override
  String sensorSyaiHcChybaCteni(String druh) {
    return 'Posledné čítanie z Health Connect zlyhalo ($druh). Skúsi sa znova o 5 minút.';
  }

  @override
  String get darovaniKartaTitulek => 'Chcete pomôcť výskumu diabetu?';

  @override
  String get darovaniKartaText =>
      'Svoje dáta môžete dobrovoľne darovať pre výskum. Je to len na vás – aplikácia funguje rovnako aj bez toho a darovanie sa dá kedykoľvek odvolať.';

  @override
  String get darovaniKartaZjistit => 'Zistiť viac';

  @override
  String get darovaniKartaTedNe => 'Teraz nie';

  @override
  String get darovaniKartaNikdy => 'Už sa nepýtať';

  @override
  String get f9BalicekOdeslanNaServeruNeni =>
      'Balíček je v schránke výskumu. Z vášho servera sa po odoslaní zmazal, preto ho už nemožno zobraziť ani stiahnuť.';

  @override
  String get privacyLoading => 'Načítavam zásady zo servera…';

  @override
  String get privacyErrorNotProvided =>
      'Tento server zásady ochrany údajov zatiaľ neposkytuje (staršia verzia servera).';

  @override
  String get privacyErrorUnavailable =>
      'Zásady sa teraz nepodarilo načítať zo servera (bez spojenia alebo chyba servera).';

  @override
  String get privacyRetry => 'Skúsiť znova';

  @override
  String get privacyController => 'Prevádzkovateľ osobných údajov';

  @override
  String privacyVersionUpdated(String version, String date) {
    return 'Verzia $version · aktualizované $date';
  }

  @override
  String get mealBolusZeroDoseFallback =>
      '0 U — ďalší inzulín nie je potrebný.';

  @override
  String mealKorekceRadek(String current, String target) {
    return 'Korekcia ($current → korekčný cieľ $target)';
  }

  @override
  String get mealUsdaFiberText =>
      'Sacharidy vrátane vlákniny (USDA) — overte na etikete.';

  @override
  String mealGlucometerBox(String time, String value) {
    return '🩸 Počítané z glukomera ($time): $value mmol/L — trend chýba.\nČi klesáte, alebo stúpate, z jedného merania zistiť nejde — to ukáže až ďalšie meranie.';
  }

  @override
  String mealInfoRowGlucometer(String glucose, String iob) {
    return 'Glukomer: $glucose mmol/L  IOB: $iob U  Trend: chýba';
  }

  @override
  String mealHistoryInformative(String count) {
    return '📊 Z histórie: len $count podaní — zatiaľ informatívne';
  }

  @override
  String get mealCapTitleCritical => 'Dávku znížil bezpečnostný strop';

  @override
  String get mealCapTitleWarning => 'Veľká dávka — skontrolujte zadanie';

  @override
  String get mealCapTitleAdjusted => 'Dávka upravená';

  @override
  String get mealHistoryNotEvaluated => 'nevyhodnotené';

  @override
  String mealHistorySuccess(String pct) {
    return 'úspešnosť $pct %';
  }

  @override
  String mealHistoryLine(String total, String success) {
    return 'História: $total×, $success';
  }

  @override
  String mealHistoryCannotAssess(String count) {
    return '($count× nemožno posúdiť)';
  }

  @override
  String mealHistoryNegative(String units) {
    return '📊 Z histórie by vyšlo $units U — len pre informáciu (málo podaní), dávka sa riadi výpočtom z gramov.';
  }

  @override
  String mealIsfUsed(String desc) {
    return '📐 Počítané s $desc';
  }

  @override
  String get mealIobCapWarning =>
      '⚠️ V tele máte veľa aktívneho inzulínu — dávku poriadne zvážte.';

  @override
  String mealIobCapWarningWithIob(String iob) {
    return '⚠️ V tele máte veľa aktívneho inzulínu ($iob U) — dávku poriadne zvážte.';
  }

  @override
  String get mealIobCapPrefilled => 'Predvyplnené je číslo so stropom.';

  @override
  String mealIobCapPrefilledWithLimit(String cap) {
    return 'Predvyplnené je číslo so stropom (aktívny inzulín + dávka najviac $cap U = 40 % dennej dávky).';
  }

  @override
  String get mealIobCapHide => 'Skryť vypočítanú dávku';

  @override
  String get mealIobCapShow => 'Ukázať vypočítanú dávku (bez stropu)';

  @override
  String mealGuardrailHintCapButton(String hint) {
    return '$hint — vypočítanú dávku bez stropu ukáže tlačidlo hore';
  }

  @override
  String mealNoDataGlucometerLine(String iob, String glucose) {
    return 'IOB: $iob U\nGlukomer: $glucose mmol/L (trend chýba)';
  }

  @override
  String get mealConflictTitle => 'CGM a glukomer sa líšia';

  @override
  String mealConflictValues(
      String cgm, String cgmTime, String glu, String gluTime) {
    return 'CGM: $cgm mmol/L ($cgmTime)\nGlukomer: $glu mmol/L ($gluTime)';
  }

  @override
  String get mealConflictChoose =>
      'Vyberte, z ktorej hodnoty mám dávku vypočítať. Bez výberu dávku neodporučím.';

  @override
  String mealConflictUseGlucometer(String value) {
    return 'Počítať z glukomera ($value) — trend chýba';
  }

  @override
  String mealConflictUseCgm(String value) {
    return 'Počítať z CGM ($value)';
  }

  @override
  String get mealNoGlucoseMeasure =>
      'Zmerajte glykémiu glukomerom a zadajte ju ručne — meranie z posledných 15 minút potom použijem na výpočet (bez trendu). Bez aktuálnej hodnoty vám neodporučíme dávku.';

  @override
  String get mealSavedOffline =>
      'Jedlo uložené — zosynchronizuje sa, keď bude server dostupný. Odporúčanie bolusu nie je k dispozícii.';

  @override
  String get mealHistoryOccurrencesButton => 'Historické výskyty';

  @override
  String get mealNoHistoryOccurrences =>
      'Pre toto jedlo zatiaľ nie sú žiadne historické výskyty.';

  @override
  String get mealHistoryOfThisMeal => 'História tohto jedla';

  @override
  String get mealNoOccurrencesYet => 'Zatiaľ žiadne výskyty tohto jedla.';

  @override
  String mealShowAllWithChart(String count) {
    return 'Zobraziť všetko ($count) s grafom';
  }

  @override
  String get mealShowWithChart => 'Zobraziť s grafom';

  @override
  String get profileCorrectionTargetTitle => 'Korekčný cieľ';

  @override
  String get profileCorrectionTargetSource =>
      'Hodnotu si nastavte podľa odporúčania svojho lekára.';

  @override
  String profileCorrectionTargetDesc(String mid) {
    return 'Na túto hodnotu aplikácia počíta každú korekciu — po jedle, nalačno aj v noci. Keď ju nenastavíte, použije sa stred vášho cieľového rozmedzia (teraz $mid mmol/L).';
  }

  @override
  String get korekceNoServerResult =>
      'Korekciu teraz nevypočítam — server neposlal výsledok. Skúste to znova alebo rozhodnite sami.';

  @override
  String korekceCalcFailed(String reason) {
    return 'Korekciu sa nepodarilo vypočítať ($reason). Skúste to znova.';
  }

  @override
  String get lluMissingCredentialsMessage =>
      'Chýbajú prihlasovacie údaje LibreLinkUp.';

  @override
  String get lluPatientChoiceCancelledMessage =>
      'Nič sa neuložilo — bez výberu človeka sa účet nepripojí.';

  @override
  String get lluSelectionRequiredError =>
      'Účet LibreLinkUp sleduje viac ľudí — vyberte, koho má GlucoBite sledovať (Menu → Senzor → Libre).';

  @override
  String get lluPatientNotFoundError =>
      'Zvolený človek v tomto účte LibreLinkUp nie je.';

  @override
  String get lluPatientMissingError =>
      'Sledovaný človek v účte LibreLinkUp už nie je — údaje sa neberú. Pripojte účet znova a vyberte človeka.';

  @override
  String get invalidPositiveNumber => 'Zadajte kladné číslo, napr. 0,5';

  @override
  String get rescueDeletedElsewhereTitle =>
      'Záznam liečby hypa bol zmazaný inde';

  @override
  String rescueDeletedElsewhereBody(String when, String grams) {
    return 'Záznam liečby hypoglykémie z $when$grams bol zmazaný na inom zariadení (napr. na webe), preto zmizol aj z telefónu. Ak to nebol váš zámer, zapíšte liečbu znova.';
  }

  @override
  String get sensorGenericLabel => 'Senzor';

  @override
  String get sensorReminderWhatLastDay => 'zostáva posledný deň';

  @override
  String sensorReminderWhatDays(String days) {
    return 'zostávajú $days dni';
  }

  @override
  String sensorReminderTitleMulti(String label, String what) {
    return '🩹 $label — $what';
  }

  @override
  String get sensorReminderTitleLastDay => '🩹 Senzoru zostáva posledný deň';

  @override
  String sensorReminderTitleDays(String days) {
    return '🩹 Senzoru zostávajú $days dni';
  }

  @override
  String sensorReminderBody(String end) {
    return 'Končí $end. Cestujete niekam? Vezmite si náhradný senzor so sebou.';
  }

  @override
  String get needleReminderTitle => '🪡 Zvážte výmenu ihly';

  @override
  String needleReminderBody(String pen, String count, String max) {
    return 'Pero „$pen\": $count vpichov (limit $max). Tupá ihla bolí viac a horšie dávkuje — zvážte výmenu.';
  }

  @override
  String get cartridgeChangeNotSavedTitle => '🛢 Výmena náplne sa NEZAPÍSALA';

  @override
  String get needleChangeNotSavedTitle => '🪡 Výmena ihly sa NEZAPÍSALA';

  @override
  String cartridgeChangeNotSavedBody(String pen) {
    return 'Tlačidlo na výmenu náplne v notifikácii aplikácia už nemá, preto sa pri pere$pen nič nezmenilo. Ak ste náplň vymenili, potvrďte to na obrazovke pier — ťuknite sem.';
  }

  @override
  String needleChangeNotSavedBody(String pen) {
    return 'Tlačidlo na výmenu ihly v notifikácii aplikácia už nemá, preto sa pri pere$pen nič nezmenilo. Ak ste ihlu vymenili, potvrďte to na obrazovke pier — ťuknite sem.';
  }

  @override
  String get doseSnoozeNotConvertedTitle =>
      '💉 Odložená pripomienka dávky sa NEPRENIESLA';

  @override
  String get doseSnoozeNotConvertedBody =>
      'Pred aktualizáciou ste v notifikácii stlačili „Odložiť\", ale od plánovaného času už ubehlo viac ako 3 hodiny, preto aplikácia pripomienku znova neposiela (hrozila by dvojitá dávka). Skontrolujte, či máte dávku zapísanú; ťuknutím otvoríte zápis dávky.';

  @override
  String get doseFromNotificationNotSavedTitle =>
      '💉 Dávka z notifikácie sa NEULOŽILA';

  @override
  String doseFromNotificationNotSavedBody(String when) {
    return 'Tlačidlo „Uložiť dávku\" v notifikácii$when aplikácia už nemá, preto sa nič nezapísalo. Ak ste si dávku pichli, zapíšte ju prosím v aplikácii — ťuknite sem.';
  }

  @override
  String get settingsConsentsTile => 'Súhlasy a súkromie údajov';

  @override
  String get settingsConsentsTileSub =>
      'Spravujte, ako sa vaše údaje používajú';

  @override
  String get garminPairNeedWidget =>
      'Najprv musí byť widget GlucoBite v hodinkách. Ten zatiaľ NIE JE v obchode Connect IQ, takže sa nedá stiahnuť — nahráva sa do hodiniek ručne káblom z počítača a len pre vybrané modely. Dnes to teda nie je pre každého. Ak vám ho nikto nenahral, párovanie zatiaľ nepôjde; napíšte nám.';

  @override
  String get garminPairRestWorks =>
      'Zvyšok aplikácie — glykémia, inzulín aj upozornenia — funguje aj bez hodiniek Garmin.';

  @override
  String get garminPairStep1 => 'Na hodinkách otvorte widget GlucoBite.';

  @override
  String get garminPairStep2 => 'Na displeji sa zobrazí osemznakový kód.';

  @override
  String get garminPairStep3 =>
      'Opíšte ho sem do poľa nižšie a ťuknite na Spárovať.';

  @override
  String get garminPairCodeValidity =>
      'Kód platí 5 minút. Keď vyprší, nechajte si na hodinkách zobraziť nový.';

  @override
  String get notifHypoRiskTitle => 'Riziko hypoglykémie';

  @override
  String get notifHypoRiskSubtitle => 'CGM + IOB + Body Battery + Stres';

  @override
  String get notifHypoRiskDesc =>
      'Kombinuje viac faktorov naraz: trend CGM, aktívny inzulín (IOB), Body Battery a stres. Upozornenie pri skóre ≥ 70/100. Max 1× za 30 min.\n⚕️ Toto nie je lekársky nástroj.';

  @override
  String get notifNightHypoPatternTitle => 'Nočný hypo vzorec';

  @override
  String get notifNightHypoPatternSubtitle =>
      'Večerný bolus → nočná hypoglykémia';

  @override
  String get notifNightHypoPatternDesc =>
      'Analyzuje 14-dňovú históriu: ak ≥2× večerný bolus (18–22 h) predchádzal nočnej hypoglykémii do 3 hodín, zobrazí varovanie. Max 1× za 24 h.\n⚕️ Toto nie je lekársky nástroj.';

  @override
  String get notifPizzaTitle => 'Pizza efekt pripomienky';

  @override
  String get notifPizzaSubtitle =>
      'Druhá dávka pri jedlách s oneskoreným vstrebávaním';

  @override
  String get notifPizzaDesc =>
      'Po potvrdení jedla s pizza efektom nastaví pripomienku na odporúčanú druhú dávku.\n⚠️ Toto nie je lekársky nástroj.';

  @override
  String get notifHypoPredictionTitle => 'Prediktívne hypo varovanie';

  @override
  String get notifHypoPredictionSubtitle =>
      'Trend CGM + IOB → predikcia o 30 min';

  @override
  String get notifHypoPredictionDesc =>
      'Upozorní, ak trend CGM a aktívny inzulín ukazujú na riziko hypoglykémie v ďalších 30 minútach. Max 1× za 30 min.\n⚠️ Toto nie je lekársky nástroj.';

  @override
  String get notifPostMealSection => 'Kontrola po jedle';

  @override
  String get notifPostMealTitle => '🍽 Kontrola CGM 2 h po jedle';

  @override
  String get notifPostMealSubtitle =>
      'Upozorní vás, ak je CGM po jedle mimo rozmedzia (vysoké, klesajúce alebo hypo)';

  @override
  String get notifPostMealThresholdLabel => 'Hranica pre upozornenie:';

  @override
  String notifPostMealThresholdDesc(String value) {
    return 'Upozornenie príde 2 h po jedle, ak CGM > $value mmol/L.';
  }

  @override
  String get notifPostMealRecommendation =>
      'Odporúčanie: konzervatívne 7,5 | štandardné 10,0';

  @override
  String get notifBpIntervalLabel => 'Interval:';

  @override
  String notifBpIntervalDays(int count) {
    return '$count dní';
  }

  @override
  String get notifReminderTimeLabel => 'Čas pripomienky:';

  @override
  String get notifDoseReminderSection => 'Pripomienka dávky inzulínu';

  @override
  String get notifDoseReminderTitle => 'Denná pripomienka dávky';

  @override
  String get notifDoseReminderSubtitle =>
      'Pripomenie aplikovať inzulín v nastavenom čase';

  @override
  String z6PruhInfo(String zdroje) {
    return 'V telefóne nie je prihlásený žiadny senzor ($zdroje) — hodnoty chodia len zo servera s oneskorením a alarmy sa počítajú z nich. Pre hodnoty v reálnom čase sa prihláste: Menu → Senzor';
  }

  @override
  String z6PruhPoplach(String zdroje) {
    return 'Nie je prihlásený žiadny senzor ($zdroje) — nefungujú hodnoty v reálnom čase ani alarmy. Prihláste sa: Menu → Senzor';
  }

  @override
  String z6NotifInfo(String zdroje) {
    return 'V telefóne nie je prihlásený žiadny senzor ($zdroje) — hodnoty chodia len zo servera s oneskorením a alarmy sa počítajú z nich. Pre hodnoty v reálnom čase sa prihláste: Menu → Senzor.';
  }

  @override
  String z6NotifPoplach(String zdroje) {
    return 'Nie je prihlásený žiadny senzor ($zdroje) — nefungujú hodnoty v reálnom čase ani alarmy. Prihláste sa: Menu → Senzor.';
  }

  @override
  String get z6ZdrojeSpojka => 'ani';
}
