// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for Czech (`cs`).
class AppLocalizationsCs extends AppLocalizations {
  AppLocalizationsCs([String locale = 'cs']) : super(locale);

  @override
  String get appTitle => 'GlucoBite';

  @override
  String get dashboardTitle => 'Přehled';

  @override
  String get loginTitle => 'Přihlášení';

  @override
  String get settingsTitle => 'Nastavení';

  @override
  String get email => 'E-mail';

  @override
  String get password => 'Heslo';

  @override
  String get loginButton => 'Přihlásit se';

  @override
  String get wizardV2Disclaimer =>
      '⚕️ GlucoBite je pomocník, ne lékař. O léčbě rozhoduje váš diabetolog.';

  @override
  String get wizardV2WelcomeTitle => 'Vítejte v GlucoBite 👋';

  @override
  String get wizardV2WelcomeHow =>
      'GlucoBite sbírá glykémii z CGM, inzulín z pera a jídla — počítá čas v cíli (TIR), aktivní inzulín (IOB) i trendy a upozorní vás na hypo i hyper, i na pozadí a v noci.';

  @override
  String get wizardV2WelcomeDont1 => 'Nenahrazuje lékaře ani glukometr';

  @override
  String get wizardV2WelcomeDont2 =>
      'Nedávkuje inzulín — čísla jsou orientační, úpravy léčby vždy jen s lékařem';

  @override
  String get wizardV2WelcomeIntro =>
      'Pojďme aplikaci nastavit společně — zabere to jen pár minut. Cokoli později upravíte v Menu.';

  @override
  String get wizardV2CgmTitle => 'Odkud berete glykémii?';

  @override
  String get wizardV2CgmHow =>
      'CGM (senzor) měří glykémii automaticky každou chvíli. Bez něj funguje appka na ruční zadávání, ale přijdete o alarmy a čas v cíli (TIR).';

  @override
  String get wizardV2CgmLibreSub =>
      'Libre přes LibreLinkUp (potřebuje internet)';

  @override
  String get wizardV2CgmNone => 'Zatím nemám / nastavím později';

  @override
  String get wizardV2CgmNoneSub => 'Přidáte kdykoli v Menu → Senzor';

  @override
  String get wizardV2CgmConnectTitle => 'Připojení senzoru';

  @override
  String get wizardV2CgmConnectHow =>
      'Libre přes LibreLinkUp (potřebuje internet): glykémie přichází z cloudu LibreLinkUp. Bez internetu nová data nepřijdou — hlavní alarmy proto nechte zapnuté v aplikaci senzoru.';

  @override
  String get wizardV2CgmConnectWarn =>
      'LibreLinkUp potřebuje JINÝ e-mail než váš hlavní Libre účet (tip: vy+libre@gmail.com)';

  @override
  String get wizardV2CgmConnectLogin => 'Přihlásit k LibreLinkUp';

  @override
  String get wizardV2CgmConnectDone => 'LibreLinkUp je připojený ✓';

  @override
  String get wizardV2CgmConnectFailed =>
      'Přihlášení se nezdařilo. Zkontrolujte e-mail a heslo.';

  @override
  String get wizardV2CgmConnectSkip =>
      'Až budete mít senzor, připojíte ho v Menu → Senzor. Teď můžete pokračovat dál.';

  @override
  String get wizardV2CgmDexcomSub =>
      'Připojení přes Dexcom Share (cloud) — Dexcom ONE / ONE+ / G6 / G7';

  @override
  String get wizardV2CgmDexcomHow =>
      'Dexcom připojíte rovnou tady — přes Dexcom Share. V dlaždici níž najdete i to, co musíte mít nastavené v aplikaci Dexcom.';

  @override
  String get wizardV2BatteryWarn =>
      'Bez výjimky z optimalizace baterie vás systém uspí a zmeškáte noční hypo alarm';

  @override
  String get wizardV2BatteryAllow => 'Povolit běh na pozadí';

  @override
  String get wizardV2BatteryGranted => 'Běh na pozadí je povolený ✓';

  @override
  String get wizardV2BatteryTipsTitle => 'Tipy pro konkrétní telefony';

  @override
  String get wizardV2TargetTitle => 'Cílové rozmezí glykémie';

  @override
  String get wizardV2TargetHow =>
      'Cíl je rozsah, ve kterém chcete být co nejvíc času (TIR). Z něj se odvodí i upozornění na nízkou a vysokou glykémii. Doporučení: 3.9–10.0 mmol/L.';

  @override
  String get wizardV2TargetUnit => 'Jednotka';

  @override
  String get wizardV2TargetLow => 'Dolní mez (cíl)';

  @override
  String get wizardV2TargetHigh => 'Horní mez (cíl)';

  @override
  String get wizardV2TargetWarn =>
      'Nevypínejte hypo alarm. Prahy si vždy potvrďte se svým lékařem.';

  @override
  String get wizardV2ThresholdsTitle => 'Prahy trendu';

  @override
  String get wizardV2ThresholdsWarn =>
      'Trend prahy jsou včasné varování, ne náhrada hypo/hyper alarmu.';

  @override
  String get wizardV2PenHow =>
      'S NovoPen 6 přečte appka dávku přes NFC — stačí přiložit pero po aplikaci. Bez pera zadáváte dávky ručně. Podrobné nastavení (náplň, výměna jehly, dlouhý inzulín) najdete v Menu → Inzulínová pera.';

  @override
  String get wizardV2ProfileTitle => 'Váš profil';

  @override
  String get wizardV2ProfileHow =>
      'Váha, výška a datum diagnózy zpřesní report. ICR a ISF jsou hodnoty od vašeho diabetologa — bez ICR vám aplikace nespočítá dávku na jídlo. Vše doplníte i později v Menu → Pacientský profil.';

  @override
  String get wizardV2ProfileWeight => 'Váha (kg)';

  @override
  String get wizardV2ProfileHeight => 'Výška (cm)';

  @override
  String get wizardV2ProfileOnset => 'Datum diagnózy DM1';

  @override
  String get wizardV2ProfileIsfSection => 'ISF — citlivost na inzulín';

  @override
  String get wizardV2ProfileIsf => 'ISF ručně (mmol/L na 1 j.)';

  @override
  String get wizardV2ProfileOptional =>
      'Vše nepovinné — doplníte i později v Menu → Pacientský profil.';

  @override
  String get wizardV2SummaryTitle => 'Shrnutí';

  @override
  String get wizardV2SummaryHow =>
      'Zkontrolujte nastavení. Klepnutím na Hotovo dokončíte onboarding — vše později změníte v Menu.';

  @override
  String get wizardV2SummaryTarget => 'Cílové rozmezí';

  @override
  String get wizardV2SummaryThresholds => 'Trend prahy (stoupání / klesání)';

  @override
  String get wizardV2SummaryPen => 'Pero';

  @override
  String get wizardV2SummaryManual => 'ruční zadávání';

  @override
  String get wizardV2ApptTitle => 'Kontrola u lékaře';

  @override
  String get wizardV2ApptHow =>
      'Zadejte termín příští kontroly a appka vám ho připomene 14 a 2 dny předem. Nepovinné — přidáte i později v Menu → Pacientský profil.';

  @override
  String get wizardV2ApptNone => 'Termín nenastaven';

  @override
  String get wizardV2ApptReminders => 'Připomeneme 14 a 2 dny předem';

  @override
  String get wizardV2ApptPick => 'Vybrat termín';

  @override
  String get wizardV2ApptChange => 'Změnit termín';

  @override
  String get wizardV2ApptClear => 'Zrušit termín';

  @override
  String get wizardV2SuppliesTitle => 'Zásoby';

  @override
  String get wizardV2SuppliesHow =>
      'Zadejte, kolik máte senzorů a inzulínu v zásobě. Appka pohlídá spotřebu a včas upozorní \'dochází — objednejte\'. Nepovinné, doplníte i v Menu → Zásoby.';

  @override
  String get wizardV2SuppliesEmpty => 'Zatím žádné zásoby.';

  @override
  String get wizardV2SuppliesAddSensor => 'Senzory';

  @override
  String get wizardV2SuppliesSensor => 'Senzor';

  @override
  String get wizardV2SuppliesInsulin => 'Inzulín';

  @override
  String get wizardV2BatteryTips =>
      'Xiaomi / Redmi / POCO (MIUI, HyperOS): zapněte Automatické spouštění a v Baterii zvolte „Bez omezení“. Samsung: vypněte „Uspávat nepoužívané aplikace“ a GlucoBite nedávejte mezi uspané. Huawei / Honor: Spouštění aplikací → spravovat ručně, vše zapnout. Oppo / Realme / OnePlus: povolte Automatické spouštění a běh na pozadí, GlucoBite zamkněte v posledních aplikacích. Vivo: povolte Automatické spouštění a vysokou spotřebu na pozadí. Názvy se liší podle verze systému — přesný postup pro váš telefon: dontkillmyapp.com.';

  @override
  String get wizardV2CgmLiveWaiting =>
      'Čekáme na první hodnotu ze senzoru… Obvykle dorazí do pěti minut po připojení.';

  @override
  String wizardV2CgmLiveSeen(String value, String unit) {
    return '✅ Vidíme vás: $value $unit';
  }

  @override
  String wizardV2CgmLiveAt(String time) {
    return 'naměřeno v $time';
  }

  @override
  String get wizardV2CgmConnectMissing =>
      'Vyplňte e-mail i heslo — bez nich se přihlásit nedá.';

  @override
  String get wizardV2PermTitle => 'Aby vás aplikace v noci vzbudila';

  @override
  String get wizardV2PermHow =>
      'Alarm zazní jen tehdy, když aplikace smí posílat upozornění a když ji Android nechá běžet na pozadí. Povolte prosím obojí.';

  @override
  String get wizardV2PermNotifLabel => 'Upozornění';

  @override
  String get wizardV2PermNotifGranted => 'Povoleno — upozornění vám přijdou';

  @override
  String get wizardV2PermNotifMissing =>
      'Nepovoleno — žádné upozornění vám nepřijde';

  @override
  String get wizardV2PermNotifAllow => 'Povolit upozornění';

  @override
  String get wizardV2PermBatteryLabel => 'Běh na pozadí (baterie)';

  @override
  String get wizardV2PermUnknown => 'Stav se nepodařilo zjistit';

  @override
  String get wizardV2PermOptional =>
      'Pokračovat můžete i bez povolení. Na konci průvodce vám to připomeneme.';

  @override
  String get wizardV2DndTitle => 'Aby vás vzbudilo i přes „Nerušit“';

  @override
  String get wizardV2DndHow =>
      'Když má telefon zapnutý režim „Nerušit“ (nebo noční či spánkový režim), ztlumí i alarm na nízkou glykémii. Aplikace ho přes něj umí protlačit — ale telefon jí to musí jednou povolit.';

  @override
  String get wizardV2DndLabel => 'Noční alarm i v režimu „Nerušit“';

  @override
  String get wizardV2DndGranted =>
      'Povoleno — nízká glykémie vás vzbudí i při zapnutém „Nerušit“';

  @override
  String get wizardV2DndMissing =>
      'Zatím nepovoleno — se zapnutým „Nerušit“ vás telefon v noci neprobudí';

  @override
  String get wizardV2DndAllow => 'Otevřít nastavení telefonu';

  @override
  String get wizardV2DndOff =>
      'Máte to vypnuté — při zapnutém „Nerušit“ vás nízká glykémie v noci neprobudí';

  @override
  String get wizardV2DndEnable => 'Zapnout';

  @override
  String get wizardV2DndStepsTitle => 'Co uvidíte v nastavení telefonu';

  @override
  String get wizardV2DndSteps =>
      '1. Otevře se systémový seznam „Přístup k Nerušit“. 2. Najděte v něm GlucoBite. 3. Přepněte ho na zapnuto. 4. Klepněte na Zpět — aplikace si stav sama zkontroluje a napíše, jak dopadl.';

  @override
  String get wizardV2DndNoScreen =>
      'Tenhle telefon takovou obrazovku sám neotevře. Najděte ji ručně: Nastavení telefonu → Oznámení → Přístup k Nerušit → GlucoBite.';

  @override
  String get wizardV2DndOnlyLow =>
      'Přes „Nerušit“ projde jedině nízká glykémie. Vysoká glykémie ani připomínky vás v noci budit nebudou.';

  @override
  String get wizardV2DndTimingWarn =>
      '⚠️ Povolte to raději teď. Aplikace si noční alarm připraví až ve chvíli, kdy povolení dostane — když ho udělíte později, může to chtít restart aplikace.';

  @override
  String get wizardV2TargetAlarmNote =>
      'Z tohoto rozmezí se rovnou nastaví i alarmy: aplikace vás upozorní, když klesnete pod dolní mez nebo stoupnete nad horní. Čím užší rozmezí, tím častější alarmy.';

  @override
  String get wizardV2ProfileSaved => 'Uloženo';

  @override
  String get wizardV2ProfileSaving => 'Ukládám…';

  @override
  String get wizardV2ProfileSaveFailed =>
      'Nepodařilo se uložit. Zkontrolujte připojení.';

  @override
  String get wizardV2ProfileRetry => 'Zkusit znovu';

  @override
  String get wizardV2SummaryChecklist => 'Co je hotové';

  @override
  String get wizardV2SummaryFix => 'Dodělat';

  @override
  String wizardV2SummaryCgmOk(String sensor) {
    return '$sensor — připojeno, data chodí';
  }

  @override
  String wizardV2SummaryCgmChosenOnly(String sensor) {
    return '$sensor — jen zvoleno, připojení zatím nefunguje';
  }

  @override
  String get wizardV2SummaryCgmNone =>
      'Bez senzoru — glykémii budete zadávat ručně';

  @override
  String get wizardV2SummaryNotifOk => 'Upozornění jsou povolená';

  @override
  String get wizardV2SummaryNotifMissing =>
      'Upozornění nejsou povolená — žádné vám nepřijde';

  @override
  String get wizardV2SummaryBatteryOk => 'Běh na pozadí je povolený';

  @override
  String get wizardV2SummaryBatteryMissing =>
      'Běh na pozadí není povolený — v noci vás systém uspí';

  @override
  String get wizardV2SummaryUnknown => 'Stav se nepodařilo zjistit';

  @override
  String get wizardV2SummaryIcrOk => 'Kalkulačka dávky: ICR je vyplněné';

  @override
  String get wizardV2SummaryIcrMissing =>
      'ICR chybí — dávku na jídlo aplikace nespočítá';

  @override
  String get wizardV2SummaryDndOk =>
      'Režim „Nerušit“: noční alarm na nízkou glykémii vás probudí';

  @override
  String get wizardV2SummaryDndMissing =>
      'Režim „Nerušit“ noční alarm na nízkou glykémii umlčí';

  @override
  String get wizardV2SummaryWarnHint =>
      'Body s vykřičníkem doděláte tlačítkem „Dodělat“, nebo kdykoli později v Menu.';

  @override
  String get wizardV2SummarySettings => 'Vaše nastavení';

  @override
  String get wizardV2BackBlocked =>
      'Nastavení dokončete, je to jen pár kroků. Na konci vás tlačítko Hotovo pustí do aplikace.';

  @override
  String wizardV2StepCounter(int current, int total) {
    return 'Krok $current z $total';
  }

  @override
  String get wizardV2FinishEarly => 'Dokončit teď';

  @override
  String get wizardV2FinishEarlyHint =>
      'Zbývající kroky jsou nepovinné — doladíte je kdykoli v Menu.';

  @override
  String get wizardV2LanguageHow =>
      'Jazyk aplikace. Kdykoli ho změníte v Nastavení.';

  @override
  String get wizardV2ThresholdsUnitHint =>
      'Prahy jsou ve stejné jednotce, jakou jste zvolili u cílového rozmezí.';

  @override
  String get wizardV2ProfileFirstName => 'Jméno';

  @override
  String get wizardV2ProfileLastName => 'Příjmení';

  @override
  String get wizardV2ProfileNameHow =>
      'Jméno se použije jen v reportu pro vašeho lékaře. Nepovinné.';

  @override
  String get wizardV2ProfileIcrSection => 'ICR — poměr inzulín : sacharidy';

  @override
  String get wizardV2ProfileIcr => 'ICR ručně (g sacharidů na 1 j.)';

  @override
  String get wizardV2ProfileValueHave => 'Hodnotu od lékaře mám — zadám ji';

  @override
  String get wizardV2ProfileValueNotNow => 'Teď ji nemám po ruce';

  @override
  String get wizardV2ProfileIcrAck =>
      'Rozumím, že mi aplikace dávku na jídlo nespočítá.';

  @override
  String get wizardV2ProfileIcrGateChoose =>
      'U ICR nemáte vybráno. Zvolte jednu z možností — buď hodnotu zadejte, nebo potvrďte, že ji zatím nemáte.';

  @override
  String get wizardV2ProfileIcrGateValue =>
      'Zadejte prosím hodnotu ICR, nebo zvolte možnost, že ji teď nemáte po ruce.';

  @override
  String get wizardV2ProfileIcrGateAck =>
      'Zaškrtněte prosím potvrzení, že rozumíte, co to znamená.';

  @override
  String get wizardV2ProfileIcrChoose =>
      'Vyberte jednu z možností. Dokud ICR nezadáte, aplikace vám dávku na jídlo nespočítá.';

  @override
  String get wizardV2ProfileIcrNoValue =>
      'Rozumím. Dokud ICR nedoplníte, aplikace vám dávku na jídlo NESPOČÍTÁ — jídlo si zapíšete a dávku zadáte sami. Žádnou náhradní hodnotu za vás nedosadíme; cizí ICR je horší než žádné. Doplníte kdykoli v Menu → Pacientský profil.';

  @override
  String get wizardV2ProfileIsfChoose =>
      'Vyberte jednu z možností. Bez ISF aplikace nepřipočítá korekci na aktuální glykémii.';

  @override
  String get wizardV2ProfileIsfNoValue =>
      'Rozumím. Bez ISF aplikace nepřipočítá korekci na aktuální glykémii; dávka na jídlo se počítá dál. Doplníte kdykoli v Menu → Pacientský profil.';

  @override
  String get wizardV2ProfileIsfHelpTitle => 'Co je ISF?';

  @override
  String get wizardV2ProfileIsfHelpBody =>
      'ISF (citlivost na inzulín) říká, o kolik klesne glykémie po 1 jednotce inzulínu. Hodnotu má váš diabetolog. Automatický odhad (pravidlo 100 / TDD) potřebuje několik týdnů vašich záznamů — na začátku ho aplikace nemá z čeho spočítat.';

  @override
  String get wizardV2ProfileIcrHelpTitle => 'Co je ICR?';

  @override
  String get wizardV2ProfileIcrHelpBody =>
      'ICR (poměr inzulín : sacharidy) říká, kolik gramů sacharidů pokryje 1 jednotka inzulínu. Bez něj nemá aplikace z čeho spočítat dávku na jídlo. Hodnotu má váš diabetolog. Automatický odhad (pravidlo 500 / TDD) potřebuje několik týdnů vašich záznamů — na začátku tedy dávku na jídlo nespočítá vůbec. Obvyklé hodnoty jsou 8 až 15 g na jednotku, ale opište tu svoji, nehádejte.';

  @override
  String get wizardV2RescueTitle => 'Čím léčíte hypoglykémii';

  @override
  String get wizardV2RescueHow =>
      'Vyberte, co u sebe nosíte na nízkou glykémii. Při léčbě pak stačí dvě klepnutí a aplikace si zapíše, kolik gramů jste snědli.';

  @override
  String get wizardV2RescueWarn =>
      'Sacharidy z léčby hypoglykémie se NIKDY nezapočítají do doporučené dávky — jenom se zaznamenají.';

  @override
  String get wizardV2RescueOptional =>
      'Nepovinné — doplníte i později v Menu → Čím léčím hypoglykémii.';

  @override
  String get wizardV2RescueUnavailable =>
      'Nabídku se teď nepodařilo načíst. Položky přidáte kdykoli v Menu → Čím léčím hypoglykémii.';

  @override
  String get wizardV2SensorLifeTitle => 'Životnost senzoru';

  @override
  String get wizardV2SensorLifeHow =>
      'Potvrďte, kdy jste senzor nasadili a jak dlouho vydrží. Aplikace pak ukáže odpočet a včas připomene výměnu.';

  @override
  String get wizardV2SensorLifeStart => 'Nasazeno';

  @override
  String get wizardV2SensorLifeDays => 'Životnost (dny)';

  @override
  String get wizardV2SensorLifeSave => 'Zaznamenat senzor';

  @override
  String get wizardV2SensorLifeSaved => 'Uloženo — odpočet běží.';

  @override
  String get wizardV2SensorLifeExisting =>
      'Senzor už máme zaznamenaný a odpočet běží. Znovu ho zadávat nemusíte.';

  @override
  String get wizardV2SensorLifeOptional =>
      'Nepovinné — zadáte i později na kartě senzoru.';

  @override
  String get wizardV2SensorLifeFailed =>
      'Nepodařilo se uložit. Zkuste to prosím znovu.';

  @override
  String get wizardV2PenSubtypeLabel => 'Jaký rychlý inzulín máte v peru?';

  @override
  String get wizardV2PenSubtypeHow =>
      'Fiasp nastupuje rychleji než NovoRapid. Podle typu aplikace počítá, kolik inzulínu vám ještě zbývá v těle (IOB).';

  @override
  String get wizardV2PenSubtypeUnset => 'Neurčeno';

  @override
  String get wizardV2NextTitle => 'Co teď?';

  @override
  String get wizardV2NextHow => 'Hotovo. Tady je, co se bude dít dál.';

  @override
  String get wizardV2Next1 =>
      'Na přehledu se do pár minut objeví první glykémie ze senzoru.';

  @override
  String get wizardV2Next2 =>
      'Zapište první jídlo — aplikace se z něj učí a rovnou spočítá sacharidy.';

  @override
  String get wizardV2Next3 =>
      'Dávky se načtou z pera přiložením k telefonu, nebo je zadáte ručně.';

  @override
  String get wizardV2Next4 =>
      'Cokoli z průvodce doladíte v Menu a průvodce jde kdykoli spustit znovu.';

  @override
  String get registerTitle => 'Vytvořit účet';

  @override
  String get registerDesc =>
      'Zadejte e-mail a heslo. Po vytvoření účtu se přihlásíte a projdete úvodním nastavením.';

  @override
  String get registerButton => 'Vytvořit účet';

  @override
  String get registerLink => 'Nemáte účet? Zaregistrujte se';

  @override
  String get registerHaveAccount => 'Už mám účet – přihlásit se';

  @override
  String get registerSuccessTitle => 'Účet je připravený';

  @override
  String get registerSuccessBody =>
      'Pokud je e-mail nový, účet byl vytvořen. Teď se prosím přihlaste.';

  @override
  String get registerFailed =>
      'Registraci se nepodařilo dokončit. Zkuste to prosím znovu.';

  @override
  String get registerUnavailable => 'Registrace zatím není dostupná.';

  @override
  String get registerInvalidEmail => 'Zadejte platný e-mail.';

  @override
  String get registerPasswordMinLength => 'Heslo musí mít alespoň 8 znaků.';

  @override
  String get registerPasswordHelper =>
      'Aspoň 8 znaků. Běžná hesla (např. 12345678 nebo heslo123) server odmítne.';

  @override
  String get passwordConfirm => 'Potvrzení hesla';

  @override
  String get registerInviteCodeLabel => 'Zvací kód (studie)';

  @override
  String get registerInviteCodeHelper =>
      'Máte-li zvací kód do studie, zadejte ho sem.';

  @override
  String get logoutButton => 'Odhlásit se';

  @override
  String get logoutConfirmTitle => 'Opravdu se odhlásit?';

  @override
  String get logoutConfirmAlarms =>
      'Přestanou chodit alarmy na nízkou a vysokou glykémii. Dokud se znovu nepřihlásíte, aplikace vás neupozorní — ani v noci.';

  @override
  String get logoutConfirmListIntro => 'Dál se stane tohle:';

  @override
  String get logoutConfirmBgOff =>
      'Vypne se sledování CGM na pozadí. Po dalším přihlášení se zapne samo.';

  @override
  String get logoutConfirmPhotos =>
      'Fotky u jídel v katalogu se z telefonu smažou. Ty, které se už stihly nahrát na server, se po přihlášení stáhnou zpět; fotka pořízená offline a ještě nenahraná se ztratí.';

  @override
  String get logoutConfirmDataStays =>
      'Vaše záznamy (glykémie, dávky, jídla) v telefonu zůstanou.';

  @override
  String get logoutConfirmCgmStays =>
      'Připojení k Libre / Dexcomu zůstane uložené, nemusíte ho nastavovat znovu.';

  @override
  String get logoutConfirmNeedsInternet =>
      'K opětovnému přihlášení potřebujete internet.';

  @override
  String get logoutConfirmOtherAccount =>
      'Pokud se pak přihlásíte JINÝM účtem, lokální data toho současného se z telefonu smažou.';

  @override
  String get language => 'Jazyk';

  @override
  String get darkMode => 'Tmavý režim';

  @override
  String get lightMode => 'Světlý režim';

  @override
  String get systemMode => 'Systémový';

  @override
  String get noData => 'Zatím žádná data';

  @override
  String get fieldRequired => 'Toto pole je povinné';

  @override
  String get loginFailed => 'Přihlášení se nezdařilo. Zkontrolujte údaje.';

  @override
  String get loginServerNedostupny =>
      'Server neodpovídá. Zkontrolujte připojení k internetu a VPN (např. Tailscale) a zkuste to znovu. Heslo je nejspíš v pořádku.';

  @override
  String get quickAddTitle => 'Přidat jídlo';

  @override
  String get historyTitle => 'Historie';

  @override
  String get selectMeal => 'Vyberte jídlo';

  @override
  String get portion => 'Porce';

  @override
  String get time => 'Čas';

  @override
  String get note => 'Poznámka';

  @override
  String get noteOptional => 'nepovinné...';

  @override
  String get save => 'Uložit';

  @override
  String get saved => 'Uloženo';

  @override
  String get allCategories => 'Vše';

  @override
  String get favorites => 'Oblíbené';

  @override
  String pendingSync(int count) {
    return '$count čeká';
  }

  @override
  String get mealSaved => 'Jídlo uloženo';

  @override
  String get noMealsFound => 'Žádná jídla nenalezena';

  @override
  String get searchMeals => 'Vyhledat jídlo...';

  @override
  String get noHistory => 'Zatím žádné záznamy';

  @override
  String get duplicateWarning => 'Toto jídlo bylo nedávno přidáno';

  @override
  String get syncing => 'Synchronizuji…';

  @override
  String lastSyncAgo(String time) {
    return 'Sync: před $time';
  }

  @override
  String get lastSyncNever => 'Zatím nesynchronizováno';

  @override
  String get currentGlucose => 'Aktuální glykémie';

  @override
  String get noCgmData => 'Žádná CGM data';

  @override
  String get now => 'Teď';

  @override
  String get tirInRange => 'V cíli';

  @override
  String get tirBelow => 'Pod';

  @override
  String get tirAbove => 'Nad';

  @override
  String get wizardWelcomeTitle => 'Vítejte v GlucoBite';

  @override
  String get wizardWelcomeSubtitle => 'Nastavíme aplikaci v několika krocích.';

  @override
  String get wizardLanguageLabel => 'Vyberte jazyk';

  @override
  String get wizardBack => 'Zpět';

  @override
  String get wizardNext => 'Další';

  @override
  String get wizardSkip => 'Přeskočit';

  @override
  String get wizardFinish => 'Hotovo';

  @override
  String get wizardGlucoseTitle => 'Cíle glykémie';

  @override
  String get wizardGlucoseSubtitle => 'Nastavte jednotky a cílový rozsah.';

  @override
  String get wizardUnitLabel => 'Jednotky';

  @override
  String wizardTargetLow(String value, String unit) {
    return 'Dolní mez: $value $unit';
  }

  @override
  String wizardTargetHigh(String value, String unit) {
    return 'Horní mez: $value $unit';
  }

  @override
  String get wizardRangePreview => 'Náhled cílového rozsahu';

  @override
  String get wizardPenTitle => 'Inzulínové pero';

  @override
  String get wizardPenSubtitle => 'Vyberte typ inzulínového pera.';

  @override
  String get wizardSensorTitle => 'CGM senzor';

  @override
  String get wizardSensorSubtitle =>
      'Vyberte váš senzor pro kontinuální měření glukózy.';

  @override
  String get wizardSensorComingSoon => 'Brzy k dispozici';

  @override
  String get wizardSensorNone => 'Nemám senzor';

  @override
  String get wizardSensorNoneDesc => 'Ruční zadání glykémie';

  @override
  String get wizardDoneTitle => 'Vše je nastaveno!';

  @override
  String get wizardDoneSubtitle => 'Tato nastavení můžete kdykoli změnit.';

  @override
  String get settingsProfileSection => 'Profil';

  @override
  String get settingsGlucoseSection => 'Glykémie';

  @override
  String get settingsPenConfigAdd => 'Přidat pero';

  @override
  String get settingsPenConfigName => 'Název';

  @override
  String get settingsPenConfigTypeRapid => 'Rychlý (rapid)';

  @override
  String get settingsPenConfigTypeLong => 'Pomalý (bazální)';

  @override
  String get settingsPenConfigDelete => 'Smazat';

  @override
  String get settingsPenConfigPenId => 'Pen ID';

  @override
  String get settingsPrivacySection => 'Soukromí';

  @override
  String get settingsTheme => 'Vzhled';

  @override
  String get settingsBiometricAuth => 'Biometrické přihlášení';

  @override
  String get settingsBiometricAuthDesc =>
      'Odemkněte otiskem prstu nebo obličejem';

  @override
  String get settingsRerunWizard => 'Spustit průvodce nastavením';

  @override
  String get debugTitle => 'Vývojář';

  @override
  String get debugAppInfo => 'Informace o aplikaci';

  @override
  String get debugConfigFlags => 'Konfigurační příznaky';

  @override
  String get debugSyncSection => 'Synchronizace';

  @override
  String get debugPendingSync => 'Čekající položky sync';

  @override
  String get debugLastSync => 'Poslední úspěšná sync';

  @override
  String get debugSyncNow => 'Synchronizovat';

  @override
  String get debugLocalDb => 'Lokální databáze';

  @override
  String get forgotPasswordLink => 'Zapomněli jste heslo?';

  @override
  String get forgotPasswordTitle => 'Obnovit heslo';

  @override
  String get forgotPasswordDesc =>
      'Zadejte e-mail a zašleme vám odkaz pro obnovení hesla.';

  @override
  String get forgotPasswordSend => 'Odeslat';

  @override
  String get forgotPasswordSent =>
      'Pokud e-mail existuje, byl odeslán odkaz pro obnovení.';

  @override
  String get recentRecords => 'Poslední záznamy';

  @override
  String get insulinAddDose => 'Přidat dávku';

  @override
  String get insulinAmount => 'Množství';

  @override
  String get insulinType => 'Typ';

  @override
  String get insulinTypeRapid => 'Rychlý (bolus)';

  @override
  String get insulinTypeLong => 'Pomalý (bazální)';

  @override
  String get insulinName => 'Název inzulínu';

  @override
  String get insulinNoData => 'Zatím žádná data o inzulínu';

  @override
  String get insulinDoseSaved => 'Dávka inzulínu uložena';

  @override
  String get aboutSection => 'O aplikaci';

  @override
  String get aboutVersion => 'Verze';

  @override
  String get aboutNewerVersionAvailable =>
      'Je k dispozici novější verze. Zeptejte se správce svého serveru na nové APK.';

  @override
  String aboutNewerVersionDetail(String version) {
    return 'Nejnovější verze: $version';
  }

  @override
  String newerVersionNoticeTitle(String version) {
    return 'Je k dispozici verze $version';
  }

  @override
  String get newerVersionNoticeDownload => 'Stáhnout';

  @override
  String get newerVersionNoticeDismiss => 'Zavřít';

  @override
  String p3ServerReleaseNotice(String version) {
    return 'Vyšla nová verze serveru GlucoBite $version. Aktualizaci dělá správce serveru.';
  }

  @override
  String get p3ServerReleaseNotes => 'Co je nového';

  @override
  String get newerVersionNoticeAskAuthor => 'Odkaz k vyžádání u autora';

  @override
  String get aboutContact => 'Kontakt';

  @override
  String get aboutPrivacyPolicy => 'Zásady ochrany osobních údajů';

  @override
  String get wizardPenInfoNovoPen6 =>
      'Přidržte pero k telefonu pro načtení dávek. Podporuje NovoPen 6 a NovoPen Echo Plus.';

  @override
  String get debugSyncResult => 'Výsledek sync';

  @override
  String get loginPasswordFallback => 'nebo se přihlaste heslem';

  @override
  String get insulinApplicationTime => 'Čas aplikace';

  @override
  String get settingsAlertRisingThreshold => 'Upozornit při stoupání na';

  @override
  String get settingsAlertFallingThreshold => 'Upozornit při klesání na';

  @override
  String get settingsDefaultChartRange => 'Výchozí rozsah grafu';

  @override
  String get privacyPolicyText =>
      'Úplné zásady ochrany osobních údajů zveřejňuje provozovatel serveru, ke kterému je aplikace připojená. Teď se je nepodařilo načíst — zkuste to znovu, až bude spojení se serverem.\n\nKopii svých dat si můžete kdykoli stáhnout a účet i s daty smazat v Menu → Nastavení → Moje data a účet.';

  @override
  String get resetPasswordTitle => 'Obnovit heslo';

  @override
  String get resetPasswordDesc => 'Zadejte nové heslo.';

  @override
  String get resetPasswordNew => 'Nové heslo';

  @override
  String get resetPasswordConfirm => 'Potvrdit heslo';

  @override
  String get resetPasswordMismatch => 'Hesla se neshodují';

  @override
  String get resetPasswordMinLength => 'Heslo musí mít alespoň 8 znaků.';

  @override
  String get resetPasswordSubmit => 'Nastavit heslo';

  @override
  String get resetPasswordSuccess =>
      'Heslo bylo úspěšně změněno. Můžete se přihlásit.';

  @override
  String get resetPasswordInvalidToken =>
      'Odkaz je neplatný nebo mu vypršela platnost. Vyžádejte si prosím nový.';

  @override
  String get resetPasswordFailed =>
      'Heslo se nepodařilo změnit. Zkuste to prosím znovu.';

  @override
  String get forgotPasswordHaveCode => 'Mám kód';

  @override
  String get resetPasswordCodeDesc =>
      'Zadejte kód pro obnovu hesla (z e-mailu nebo od správce serveru) a nové heslo.';

  @override
  String get resetPasswordCodeLabel => 'Kód pro obnovu hesla';

  @override
  String get resetPasswordCodeHint =>
      'Kód je dlouhý – vložte ho ze schránky. Můžete vložit i celý odkaz.';

  @override
  String get resetPasswordCodeInvalid =>
      'Kód je neplatný nebo už byl použit. Zkontrolujte ho, případně si vyžádejte nový.';

  @override
  String get resetPasswordCodeExpired =>
      'Platnost kódu vypršela. Vyžádejte si nový (e-mailem nebo u správce serveru).';

  @override
  String get mealsCatalogTitle => 'Katalog jídel';

  @override
  String get mealsCatalogSearch => 'Vyhledat jídlo…';

  @override
  String get mealsCatalogAdd => 'Přidat jídlo';

  @override
  String get mealsCatalogEdit => 'Upravit';

  @override
  String get mealsCatalogDelete => 'Smazat';

  @override
  String get mealsCatalogDeleteTitle => 'Smazat jídlo';

  @override
  String mealsCatalogDeleteConfirm(String name) {
    return 'Opravdu chcete smazat \"$name\"?';
  }

  @override
  String get mealRestoreTitle => 'Obnovit smazané jídlo?';

  @override
  String mealRestoreBody(String name) {
    return 'Jídlo »$name« jste dřív smazali. Chcete ho obnovit?';
  }

  @override
  String get mealRestoreRestore => 'Obnovit';

  @override
  String get mealRestoreKeepDeleted => 'Nechat smazané';

  @override
  String get mealsCatalogName => 'Název jídla';

  @override
  String get mealsCatalogDefaultPortion => 'Výchozí porce';

  @override
  String get mealsCatalogUnit => 'Jednotka';

  @override
  String get wizardThresholdsExplanation =>
      'Cílové rozmezí z předchozího kroku hlídá, kdy jste nízko nebo vysoko. Prahy trendu upozorní dřív — už když se k hranici blížíte. Při výchozím cíli 3,9–10,0 mmol/L dává smysl varovat při klesání na 4,5 a při stoupání na 6,5.';

  @override
  String get settingsPenConfigColor => 'Barva pera';

  @override
  String get settingsPenColorBlue => 'Modrá';

  @override
  String get settingsPenColorGrey => 'Šedá';

  @override
  String get wizardLluTitle => 'LibreLinkUp připojení';

  @override
  String get wizardLluSubtitle =>
      'Libre přes LibreLinkUp (potřebuje internet). Přes LibreLinkUp dostává GlucoBite glykémii z cloudu; hlavní alarmy zajišťuje aplikace senzoru.';

  @override
  String get wizardLluWarning =>
      'LibreLinkUp vyžaduje JINÝ email než váš FreeStyle Libre účet.\nTip: Pokud máte Gmail, použijte:\n  Libre app: vas@gmail.com\n  LibreLinkUp: vas+libre@gmail.com\n  (maily chodí do stejné schránky)';

  @override
  String get wizardLluEmail => 'LibreLinkUp email';

  @override
  String get wizardLluPassword => 'LibreLinkUp heslo';

  @override
  String get wizardLluLogin => 'Přihlásit se k LibreLinkUp';

  @override
  String get wizardLluStatusNotLoggedIn => 'Nepřihlášen';

  @override
  String get wizardLluStatusLoggedIn => 'Přihlášen';

  @override
  String get wizardLluStatusLoggingIn => 'Přihlašuji...';

  @override
  String get wizardLluSkip => 'Přeskočit — nastavit později';

  @override
  String get wizardLluLoginFailed => 'Přihlášení selhalo';

  @override
  String get dashboardEmptyTitle => 'Žádná CGM data';

  @override
  String get dashboardEmptySubtitle => 'Připojte CGM zdroj v Menu → Senzor';

  @override
  String get dashboardEmptySetupLlu => 'Nastavit LibreLinkUp';

  @override
  String get settingsCgmSection => 'CGM připojení';

  @override
  String get settingsConnectionMode => 'Režim připojení';

  @override
  String get settingsLluCredentials => 'LibreLinkUp přihlášení';

  @override
  String get settingsLluEmail => 'Email';

  @override
  String get settingsLluPassword => 'Heslo';

  @override
  String get settingsLluLogin => 'Přihlásit';

  @override
  String get settingsLluLogout => 'Odhlásit';

  @override
  String get settingsLluConnected => 'Připojeno';

  @override
  String get settingsLluDisconnected => 'Nepřipojeno';

  @override
  String get cgmSourceLibreApi => 'Libre API';

  @override
  String get cgmSourceBle => 'BLE';

  @override
  String get cgmSourceNfc => 'NFC';

  @override
  String cgmAgo(int minutes) {
    return 'před $minutes min';
  }

  @override
  String get drawerManualGlucose => 'Zadat glykémii ručně';

  @override
  String get drawerSensor => 'Senzor';

  @override
  String get drawerInsulinPens => 'Inzulínová pera';

  @override
  String get insulinHistoryToday => 'Dnes';

  @override
  String get insulinHistoryYesterday => 'Včera';

  @override
  String get insulinStatsWeek => 'Týden';

  @override
  String get insulinStatsMonth => 'Měsíc';

  @override
  String get insulinStats3Months => '3 měsíce';

  @override
  String get insulinStatsRapidTitle => 'Krátký inzulín';

  @override
  String get insulinStatsLongTitle => 'Pomalý inzulín';

  @override
  String get gmiPoznamkaMaloDat => 'GMI se počítá od 10 dní s ≥ 70 % dat.';

  @override
  String gmiPoznamkaMaloDatDny(String days) {
    return 'GMI se počítá od 10 dní s ≥ 70 % dat (teď $days).';
  }

  @override
  String gmiPoznamkaOrientacni(String percent, String mmolmol) {
    return 'GMI $percent % ($mmolmol mmol/mol) je orientační — méně než 14 dní s ≥ 70 % dat.';
  }

  @override
  String gmiPoznamkaOk(String percent, String mmolmol) {
    return 'GMI $percent % ($mmolmol mmol/mol) — odhad HbA1c z CGM; porovnejte s cílem HbA1c od lékaře.';
  }

  @override
  String get insulinStatsAvg => 'Průměr';

  @override
  String get insulinStatsTotal => 'Celkem';

  @override
  String get insulinStatsDay => 'den';

  @override
  String get insulinStatsPrimeNote =>
      'Dávky označené jako prostřik jsou z výpočtů vyloučeny.';

  @override
  String get notificationsTitle => 'Upozornění';

  @override
  String get nfcScanClose => 'Zavřít';

  @override
  String get manualGlucoseSaved => 'Glykémie uložena';

  @override
  String get wizardSensorLibre2PlusBle =>
      'Libre přes LibreLinkUp (potřebuje internet)';

  @override
  String get wizardPenNovoPen6Desc => 'NFC chytré pero s pamětí dávek ✅';

  @override
  String get wizardPenEchoPlusComingSoon => 'Podpora připravována';

  @override
  String get wizardPenNoneManual => 'Nemám pero / ruční zadávání';

  @override
  String get wizardPenNoneManualDesc =>
      'Dávky budu zadávat ručně nebo pero nastavím později';

  @override
  String get penAddFirstMessage =>
      'Před skenováním dávek je nutné přidat pero v nastavení. Aplikace potřebuje znát typ inzulínu (rychlý/pomalý) přiřazený k peru.';

  @override
  String get penAddFirstAction => 'Přidat pero →';

  @override
  String get cancel => 'Zrušit';

  @override
  String get nfcScanHoldPenExtended =>
      'Přidržte pero k zadní straně telefonu a držte ho, dokud se dávky nenačtou.';

  @override
  String get errorGeneric => 'Nastala chyba. Zkuste to znovu.';

  @override
  String get insulinPensInfo =>
      'Přidejte svá inzulínová pera. Po přidání můžete skenovat dávky přes NFC.';

  @override
  String get insulinPensEmpty => 'Žádná pera nejsou nakonfigurována';

  @override
  String get insulinTypeLabel => 'Typ inzulínu';

  @override
  String get insulinPen => 'Pero';

  @override
  String get sensorSerial => 'Sériové číslo';

  @override
  String get sensorConnectionStatus => 'Stav připojení';

  @override
  String get sensorDataSource => 'Zdroj dat';

  @override
  String get sensorNotConnected => 'Nepřipojen';

  @override
  String get sensorPollingActive => 'Aktivní';

  @override
  String get sensorPollingStopped => 'Zastaveno';

  @override
  String get sensorLifetime => 'Životnost senzoru';

  @override
  String get sensorActivated => 'Aktivován';

  @override
  String get sensorExpires => 'Vyprší';

  @override
  String get sensorCurrentValue => 'Aktuální hodnota';

  @override
  String get sensorUpdated => 'Aktualizováno';

  @override
  String get sensorStatsToday => 'Statistiky dnes';

  @override
  String get sensorAvg => 'Průměr';

  @override
  String get sensorRefresh => 'Obnovit data';

  @override
  String get notifCgmAlarmsSection => 'Upozornění z CGM';

  @override
  String get notifHighThreshold => 'Vysoká glykémie';

  @override
  String get notifLowThreshold => 'Nízká glykémie';

  @override
  String get notifSignalLoss => 'Ztráta signálu';

  @override
  String get notifSignalLossDesc => 'Upozornit po >15 min bez dat';

  @override
  String get notifBgServiceRunning => '✅ Běží';

  @override
  String get notifBgServiceStopped => '⏹️ Zastaveno';

  @override
  String get openSettings => 'Otevřít nastavení';

  @override
  String get notifLowGlucose => 'Alarm nízké glykémie';

  @override
  String get notifLowGlucoseDesc => 'Upozornění při poklesu pod práh';

  @override
  String get notifHighGlucose => 'Alarm vysoké glykémie';

  @override
  String get notifHighGlucoseDesc => 'Upozornění při překročení prahu';

  @override
  String get notifRising => 'Glykémie nad prahem a stoupá';

  @override
  String get notifRisingDesc => 'Glykémie stoupá';

  @override
  String get notifFalling => 'Glykémie pod prahem a klesá';

  @override
  String get notifFallingDesc => 'Glykémie klesá';

  @override
  String get notifRapidRise => 'Rychlý vzestup';

  @override
  String get notifRapidRiseDesc => 'Glykémie stoupá rychle';

  @override
  String get notifThreshold => 'Práh';

  @override
  String get notifDelay => 'Zpoždění';

  @override
  String get backgroundMonitoring => 'Monitorování na pozadí';

  @override
  String get comingSoon => 'Připravujeme';

  @override
  String get comingSoonDesc =>
      'Tato funkce bude dostupná v příští verzi GlucoBite.';

  @override
  String get plannedIntegrations => 'Plánujeme napojení na:';

  @override
  String get notifRisingThreshold => 'Práh stoupání';

  @override
  String get notifFallingThreshold => 'Práh klesání';

  @override
  String get notifRapidRiseThreshold => 'Práh rychlého vzestupu';

  @override
  String get notifSlowFallThreshold => 'Práh pomalého sestupu';

  @override
  String get notifRapidFall => 'Rychlý pokles';

  @override
  String get notifRapidFallDesc => 'Glykémie rychle klesá';

  @override
  String get notifRapidFallThreshold => 'Práh rychlého poklesu';

  @override
  String get customColor => 'Vlastní';

  @override
  String get selectColor => 'Vybrat barvu';

  @override
  String get settingsBackgroundSection => 'Aplikace na pozadí';

  @override
  String get addPenWizardTitle => 'Přidat pero';

  @override
  String get addPenStepName => 'Jak chcete pero pojmenovat?';

  @override
  String get addPenStepType => 'Jaký typ inzulínu pero obsahuje?';

  @override
  String get addPenTypeMixed => 'Smíšený';

  @override
  String get addPenTypeMixedDesc => 'Kombinovaný inzulín';

  @override
  String get addPenStepColor => 'Vyberte barvu pera';

  @override
  String get addPenStepScan => 'Naskenujte pero přes NFC';

  @override
  String get addPenStartScan => 'Zahájit skenování';

  @override
  String get addPenScanDone => 'Načteno';

  @override
  String get addPenNewDoses => 'nových dávek';

  @override
  String get addPenScanNoDoses => 'Žádné nové dávky';

  @override
  String get addPenDuplicateSkipped => 'duplikátů přeskočeno';

  @override
  String get addPenRetryScan => 'Zkusit znovu';

  @override
  String get addPenBack => 'Zpět';

  @override
  String get addPenNext => 'Další';

  @override
  String get addPenSkipScan => 'Přeskočit sken';

  @override
  String get addPenFinish => 'Hotovo';

  @override
  String get iobTitle => 'Aktivní inzulín (IOB)';

  @override
  String get iobDisclaimer => '⚠️ Odhad — pouze rychlý inzulín';

  @override
  String get navOverview => 'Přehled';

  @override
  String get navStatistics => 'Statistiky';

  @override
  String get navInsulin => 'Inzulín';

  @override
  String get navScan => 'Skenovat';

  @override
  String get navFood => 'Jídlo';

  @override
  String get appointmentReminderTitle => 'Kontrola u lékaře';

  @override
  String get appointmentReminder14Body =>
      'Za 14 dní máte objednanou kontrolu u lékaře.';

  @override
  String get appointmentReminder2Body =>
      'Za 2 dny máte objednanou kontrolu u lékaře.';

  @override
  String get appointmentCardTitle => 'Příští kontrola';

  @override
  String appointmentInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'za $count dní',
      few: 'za $count dny',
      one: 'za $count den',
    );
    return '$_temp0';
  }

  @override
  String get appointmentToday => 'Dnes';

  @override
  String get appointmentTomorrow => 'Zítra';

  @override
  String get appointmentPast => 'Termín už proběhl';

  @override
  String get appointmentSetLabel => 'Termín příští kontroly';

  @override
  String get appointmentClear => 'Zrušit termín';

  @override
  String get suppliesTitle => 'Zásoby';

  @override
  String get supplyMenuSubtitle => 'Inzulín · senzory';

  @override
  String get supplyInsulin => 'Inzulín';

  @override
  String get supplySensor => 'Senzory';

  @override
  String get supplyAdd => 'Přidat zásobu';

  @override
  String get supplyNewTitle => 'Nová zásoba';

  @override
  String get supplyEditTitle => 'Upravit zásobu';

  @override
  String get supplyLabel => 'Štítek (volitelné)';

  @override
  String get supplyLabelHint => 'např. Fiasp / Libre 2';

  @override
  String get supplyQuantity => 'Počet v zásobě';

  @override
  String get supplyDaysPerSensor => 'Dní na jeden senzor';

  @override
  String get supplyUnitsPerPen => 'IU na jedno pero';

  @override
  String get supplyThresholdSensor => 'Upozornit při počtu ≤';

  @override
  String get supplyThresholdInsulinDays => 'Upozornit při dnech ≤';

  @override
  String get supplyUsedOne => '−1 · Vyměněno';

  @override
  String get supplyDelete => 'Smazat';

  @override
  String get supplySave => 'Uložit';

  @override
  String get supplyCancel => 'Zrušit';

  @override
  String get supplyRunningLow => 'Dochází';

  @override
  String get supplyEmpty =>
      'Zatím žádné zásoby. Přidejte inzulín nebo senzory a appka vás upozorní, než dojdou.';

  @override
  String get supplyLoadError => 'Zásoby se nepodařilo načíst';

  @override
  String get supplyReserveUnknown => 'Spotřeba inzulínu zatím neznámá';

  @override
  String get supplyRemaining => 'Zbývá';

  @override
  String supplySensorsCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count senzorů',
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
      few: 'vydrží ~$count dny',
      one: 'vydrží ~$count den',
    );
    return '$_temp0';
  }

  @override
  String get supplyLowNotifTitle => 'Docházejí zásoby';

  @override
  String supplyLowNotifBody(String label, int count) {
    return 'Dochází: $label ($count). Objednejte novou zásobu.';
  }

  @override
  String get supplyDashboardTitle => 'Docházejí zásoby';

  @override
  String get rescueItemsTitle => 'Čím léčím hypoglykémii';

  @override
  String get rescueItemsMenuSub => 'Vaše zásoba · gramy · typ cukru';

  @override
  String get rescueEduTitle => 'Proč zrovna hroznový cukr?';

  @override
  String get rescueEduBody =>
      'Hroznový cukr (glukóza) jde do krve rovnou. Obyčejný cukr (sacharóza) musí tělo nejdřív rozštěpit, a proto zabere později. Když si můžete vybrat, sáhněte po hroznovém cukru.';

  @override
  String get rescueItemsIntro =>
      'Nastavte si, čím hypoglykémii léčíte. Pak ji zaznamenáte dvěma klepnutími — vy zadáte počet kusů, gramy dopočítá aplikace.';

  @override
  String get rescueItemsEmpty =>
      'Zatím tu nic není. Přidejte, čím hypoglykémii léčíte.';

  @override
  String get rescueSuggestionsLabel => 'Návrhy k přidání';

  @override
  String get rescueMyItemsLabel => 'Moje položky';

  @override
  String get rescueAddCustom => 'Přidat vlastní položku';

  @override
  String get rescueItemName => 'Název';

  @override
  String get rescueItemUnitLabel => 'Název jednoho kusu';

  @override
  String get rescueItemUnitHint => 'kostka · tableta · bonbon · 100 ml';

  @override
  String get rescueItemGrams => 'Sacharidů na jeden kus (g)';

  @override
  String get rescueItemGramsHint => 'opište z obalu';

  @override
  String get rescueItemGramsMissing => 'Doplňte gramáž';

  @override
  String get rescueItemGramsUnverified => 'Ověřte na obalu';

  @override
  String get rescueItemGramsVerify => 'Gramáž ověřena na obalu';

  @override
  String get rescueItemCarbType => 'Typ cukru';

  @override
  String get rescueCarbGlucose => 'Hroznový cukr (glukóza)';

  @override
  String get rescueCarbSucrose => 'Obyčejný cukr (sacharóza)';

  @override
  String get rescueCarbMixed => 'Směs (med, džus)';

  @override
  String get rescueCarbOther => 'Jiné';

  @override
  String get rescueItemIsDefault => 'Výchozí — nabídne se první';

  @override
  String get rescueItemDefaultBadge => 'výchozí';

  @override
  String get rescueItemDelete => 'Smazat položku';

  @override
  String rescueItemDeleteConfirm(String name) {
    return 'Smazat „$name“? Dřívější záznamy léčby zůstanou beze změny.';
  }

  @override
  String get rescueItemSave => 'Uložit';

  @override
  String get rescueItemNameRequired => 'Doplňte název';

  @override
  String rescuePerUnit(String grams, String unit) {
    return '$grams g / $unit';
  }

  @override
  String get rescueGramsUnknown => 'gramáž neuvedena';

  @override
  String get rescueTitle => 'Léčba hypoglykémie';

  @override
  String rescueTitleWithCgm(String value) {
    return 'Léčba hypoglykémie ($value mmol/L)';
  }

  @override
  String get rescueHowMany => 'Kolik kusů?';

  @override
  String get rescueOtherAmount => 'Jiný počet';

  @override
  String get rescueOtherTreatment => 'Mimořádně jiná léčba';

  @override
  String get rescueGramsTotal => 'Sacharidů celkem (g)';

  @override
  String get rescueJustRecord => 'Zaznamenat bez množství';

  @override
  String get rescueSetupPrompt => 'Nastavit, čím léčím';

  @override
  String get rescueSaved => 'Léčba zaznamenána';

  @override
  String get rescueSavedOffline => 'Uloženo offline — odešle se po připojení';

  @override
  String rescueSaveError(String error) {
    return 'Uložení selhalo: $error';
  }

  @override
  String get rescueTimeLabel => 'Čas';

  @override
  String get rescueNoteLabel => 'Poznámka (nepovinné)';

  @override
  String get rescueNoteHint => 'např. džus · tělo si to vyřešilo samo';

  @override
  String get rescueNoteDialogTitle => 'Poznámka k léčbě';

  @override
  String get rescueNoteSaved => 'Poznámka uložena';

  @override
  String get rescueCancel => 'Zrušit';

  @override
  String get rescueSave => 'Uložit';

  @override
  String rescueRecentDisclaimer(int minutes) {
    return 'Před $minutes min jste léčili hypoglykémii. Současný vzestup může být od ní — zvažte, jestli korekci opravdu potřebujete. (Aplikace sama dávku nemění.)';
  }

  @override
  String get pizzaEffectSectionTitle => 'Pizza efekt (druhý vzestup)';

  @override
  String get pizzaEffectIntro =>
      'Víte, že se po tomhle jídle musíte za chvíli kompenzovat znovu? Zadejte to sem a aplikace vám kontrolu připomene. Počet jednotek tím nezměníte — ten se dál počítá jen z naměřených dat.';

  @override
  String get pizzaEffectSwitch => 'Toto jídlo má druhý vzestup';

  @override
  String get pizzaEffectDelayLabel => 'Za jak dlouho po jídle (min)';

  @override
  String get pizzaEffectDelayHint => '20–300 min, například 60';

  @override
  String get pizzaEffectSourceDeclared => 'zadali jste vy';

  @override
  String get pizzaEffectSourceDetected => 'naměřila aplikace';

  @override
  String get pizzaEffectSourceBoth => 'vaše zadání i měření';

  @override
  String pizzaEffectAgreement(int measured) {
    return 'Váš odhad sedí — aplikace v datech měří ~$measured min.';
  }

  @override
  String pizzaEffectConflictTiming(int declared, int measured) {
    return 'Vy uvádíte $declared min, aplikace v datech měří ~$measured min. Platí dál vaše hodnota — rozhodněte, co s tím.';
  }

  @override
  String get pizzaEffectConflictAppSees =>
      'Vy uvádíte, že toto jídlo druhý vzestup nemá, ale aplikace ho v naměřených datech vidí. Platí dál vaše nastavení.';

  @override
  String get pizzaEffectConflictAppMisses =>
      'Vy uvádíte druhý vzestup, ale aplikace ho v naměřených datech nevidí. Platí dál vaše nastavení.';

  @override
  String get pizzaEffectKeepMine => 'Nechat moje';

  @override
  String get pizzaEffectAcceptMeasured => 'Přijmout naměřené';

  @override
  String get pizzaEffectDeclaredOnly =>
      'Platí vaše zadání. Aplikace zatím nemá dost dat, aby ho potvrdila.';

  @override
  String pizzaEffectTransparencyPattern(
      int evaluated, int withDose, int needed) {
    return '$evaluated vyhodnocených záznamů, druhá dávka u $withDose z nich. Pro automatické rozpoznání potřebuji aspoň $needed.';
  }

  @override
  String pizzaEffectTransparencyFewRecords(int evaluated, int minimum) {
    return 'Zatím $evaluated vyhodnocených záznamů. Pro automatické rozpoznání potřebuji aspoň $minimum.';
  }

  @override
  String pizzaEffectTransparencyDetected(String frequency) {
    return 'Rozpoznáno z naměřených dat ($frequency).';
  }

  @override
  String get pizzaEffectSaved => 'Uloženo';

  @override
  String get pizzaEffectSaveError =>
      'Nepodařilo se uložit. Zkuste to prosím znovu.';

  @override
  String get pizzaEffectClear => 'Zrušit moje zadání';

  @override
  String get pizzaEffectNotSet => 'Nezadáno — rozhoduje měření';

  @override
  String get cgmPriorityIntro =>
      'Když měříte dvěma senzory naráz, rozhodněte, které hodnotě má aplikace věřit.';

  @override
  String get cgmPriorityLatestTitle => 'Nejaktuálnější hodnota';

  @override
  String get cgmPriorityLatestSubtitle =>
      'Platí měření, které dorazilo jako poslední. Výchozí nastavení.';

  @override
  String cgmPriorityPreferTitle(String source) {
    return 'Přednost má $source';
  }

  @override
  String cgmPriorityPreferSubtitle(String source) {
    return 'Zobrazí se hodnota ze senzoru $source, i když je o něco starší. Když přestane měřit, aplikace sáhne po druhém senzoru.';
  }

  @override
  String get cgmPriorityAlarmsNote =>
      'GlucoBite je doplněk. Hlavní alarmy zajišťuje aplikace vašeho senzoru — nechte je zapnuté. Alarmy GlucoBite se řídí stejnou hodnotou jako obrazovka: při zvolené přednosti prioritním senzorem, a když ten 15 minut neměří, druhým.';

  @override
  String cgmSourceFellBack(String source) {
    return '$source nyní neměří — zobrazená hodnota je z druhého senzoru.';
  }

  @override
  String cgmSourceDisagreement(String lowerSource, String lowerValue,
      String higherSource, String higherValue) {
    return 'Senzory se neshodují: $lowerSource $lowerValue vs $higherSource $higherValue mmol/L.';
  }

  @override
  String get cgmSourceDisagreementHint =>
      'Rozdíl je větší, než se dá vysvětlit běžnou odchylkou. Před dávkou si glykémii raději ověřte glukometrem.';

  @override
  String get day1EmptyMealsTitle => 'Katalog jídel je zatím prázdný';

  @override
  String get day1EmptyMealsBody =>
      'Přidejte si jídla, která běžně jíte. Sacharidy opište z obalu nebo je vezměte z databáze potravin — aplikace si je nedomýšlí.';

  @override
  String get day1EmptyMealsAddOwn => 'Přidat vlastní jídlo';

  @override
  String get day1EmptyMealsSearchDb => 'Hledat v databázi potravin';

  @override
  String get day1NoSearchMatch =>
      'Hledání nic nenašlo. Zkuste kratší výraz, nebo si jídlo přidejte.';

  @override
  String get day1EmptyHistoryTitle => 'Deník je zatím prázdný';

  @override
  String get day1EmptyHistoryBody =>
      'Objeví se tu glykémie, jídla a dávky inzulínu. Začněte tlačítkem + dole uprostřed.';

  @override
  String get day1FoodSearchHint =>
      'Napište název potraviny (aspoň 2 znaky). Hledá se v Open Food Facts — sacharidy pocházejí z obalu výrobku, nejsou to odhady.';

  @override
  String get day1NoCategoriesHint =>
      'Kategorie se stáhnou při první synchronizaci se serverem. Jídlo jde uložit i bez kategorie.';

  @override
  String get day1ExportNoDataWarning =>
      'Za zvolené období nejsou žádná data — report by byl prázdný. Nechte aplikaci nasbírat aspoň pár dní glykémií, jídel a dávek.';

  @override
  String get day1EmptyPensBody =>
      'Přidejte pero, aby aplikace hlídala náplň a uměla spočítat inzulín na palubě. Bez pera se dávky zadávají ručně.';

  @override
  String get dataSourcesTitle => 'Moje zdroje dat';

  @override
  String get dataSourcesHelp =>
      'Řekněte nám, která zařízení používáte. Zdroje, které nepoužíváte, nehlídáme, neupozorňujeme na ně a v přehledech se neukazují. Zapnout je můžete kdykoli.';

  @override
  String get dataSourcesLoadError => 'Stav zdrojů se teď nepodařilo načíst.';

  @override
  String get dataSourcesRetry => 'Zkusit znovu';

  @override
  String get dataSourcesSaveError =>
      'Změnu se nepodařilo uložit. Zkuste to prosím znovu.';

  @override
  String get dataSourceIntentUse => 'Používám';

  @override
  String get dataSourceIntentPause => 'Dočasně nehlídat';

  @override
  String get dataSourceIntentDontUse => 'Nepoužívám';

  @override
  String dataSourceStateOk(String ago) {
    return 'Připojeno · data chodí ($ago)';
  }

  @override
  String dataSourceStateStale(String date) {
    return 'Připojeno · data nechodí od $date';
  }

  @override
  String dataSourceStateNeverArrived(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'Připojeno $days dní, žádná data nedorazila',
      few: 'Připojeno $days dny, žádná data nedorazila',
      one: 'Připojeno $days den, žádná data nedorazila',
    );
    return '$_temp0';
  }

  @override
  String get dataSourceStatePending => 'Připojeno · čeká na první data';

  @override
  String get dataSourceStateNotConnected => 'Používáte, ale není připojeno';

  @override
  String get dataSourceStateNotUsed => 'Nepoužívám';

  @override
  String get dataSourceStatePaused => 'Hlídání pozastaveno';

  @override
  String get dataSourceStateUnknown => 'Stav neumíme zjistit';

  @override
  String get dataSourceConnectCta => 'Připojit';

  @override
  String get dataSourceHintCta => 'Co s tím?';

  @override
  String get dataSourceHintOuraOpenApp =>
      'Prsten Oura je připojený, ale za sledované období nedorazila žádná data — obvykle pomůže otevřít aplikaci Oura (prsten nahrává do cloudu až po jejím otevření).';

  @override
  String get dataSourceHintGarminCheckWidget =>
      'Hodinky Garmin jsou spárované, ale za sledované období nedorazila žádná data — zkontrolujte, že na hodinkách běží widget GlucoBite a telefon má připojení.';

  @override
  String get dataSourceHintHealthConnectPullRefresh =>
      'Health Connect je zapnutý, ale za sledované období nedorazila žádná data — v aplikaci GlucoBite otevřete „Přehled dat“ a potáhněte dolů.';

  @override
  String dataSourceDontUseConfirmTitle(String label) {
    return 'Přestat hlídat $label?';
  }

  @override
  String get dataSourceDontUseConfirmBody =>
      'Zařízení zůstane připojené a data zůstanou. Jen ho přestaneme hlídat a nebude v přehledech.';

  @override
  String get dataSourceDontUseConfirmOk => 'Přestat hlídat';

  @override
  String get dataSourceDontUseConfirmCancel => 'Zrušit';

  @override
  String get wizardWearablesTitle => 'Máte hodinky nebo prsten?';

  @override
  String get wizardWearablesBody =>
      'GlucoBite umí přidat data z hodinek Garmin, prstenu Oura nebo z Health Connect. Zaškrtněte, co používáte — nebo přeskočte, nastavíte to kdykoli v Menu → Zdraví & wearables.';

  @override
  String get wizardWearablesNone => 'Nic z toho';

  @override
  String get wizardWearablesSkip => 'Přeskočit';

  @override
  String get wizardWearablesSaveError =>
      'Volbu se nepodařilo uložit, ale můžete pokračovat — nastavíte ji kdykoli v Menu → Zdraví & wearables.';

  @override
  String get dataSourceReceivingWhileNotUsed =>
      'Z tohoto zdroje chodí data, ale máte ho nastavený jako nepoužívaný. Chcete ho zase hlídat?';

  @override
  String dataSourceReceivingWhilePaused(String label) {
    return '$label zase posílá data. Chcete obnovit hlídání?';
  }

  @override
  String get dataSourceReceivingCta => 'Zapnout';

  @override
  String dataSourceReceivingSince(String ago) {
    return 'Poslední data: $ago';
  }

  @override
  String get exportUnusedSourcesTitle =>
      'Zahrnout data ze zařízení, která nepoužíváte?';

  @override
  String get exportUnusedSourcesBody =>
      'V tomto období jsou data ze zařízení, které máte v aplikaci nastavené jako nepoužívané. Rozhodněte, jestli je má vaše lékařka v této zprávě vidět.';

  @override
  String exportUnusedSourcesItem(String label, int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: '$label — $days dní s daty',
      few: '$label — $days dny s daty',
      one: '$label — $days den s daty',
    );
    return '$_temp0';
  }

  @override
  String get exportUnusedSourcesNote =>
      'Když je vynecháte, bude to ve zprávě poznamenané — lékařka se tak nedozví jejich obsah, ale bude vědět, že něco chybí.';

  @override
  String get exportUnusedSourcesInclude => 'Zahrnout';

  @override
  String get exportUnusedSourcesExclude => 'Vynechat';

  @override
  String get exportUnusedSourcesHint =>
      'Trvale to změníte v Menu → Zdraví & wearables. Tato volba platí jen pro tuto zprávu.';

  @override
  String sourceContradictionNotifTitle(String label) {
    return '$label: data chodí, ale máte je vypnuté';
  }

  @override
  String get sourceContradictionNotifBody =>
      'Označili jste zařízení jako nepoužívané, přesto z něj přicházejí data. Otevřete Zdraví & wearables a rozhodněte, co s tím.';

  @override
  String get notifSourcesTitle => 'Zdroje dat';

  @override
  String get notifSourcesSubtitle =>
      'Které zdroje hlídáme a upozorňujeme na jejich výpadky, nastavíte v Menu → Zdraví & wearables.';

  @override
  String get cgmTooOldTitle => 'Nemáme aktuální glykémii';

  @override
  String get cgmTooOldWhy =>
      'Číslo neukazujeme — za tu dobu se glykémie mohla úplně změnit.';

  @override
  String cgmTooOldLast(String age, String source) {
    return 'Poslední hodnota: $age · $source';
  }

  @override
  String cgmTooOldLastNoSource(String age) {
    return 'Poslední hodnota: $age';
  }

  @override
  String get cgmTooOldUnknownAge => 'Nevíme, jak stará je poslední hodnota.';

  @override
  String get cgmTooOldAction =>
      'Zkontrolujte senzor a přihlášení ke službě CGM.';

  @override
  String get cgmTooOldAlarmsNote =>
      'Bez hodnot ze senzoru na nízkou ani vysokou glykémii upozornit neumíme. Spolehněte se na aplikaci senzoru a její alarmy.';

  @override
  String cgmAgeMinutes(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'před $count minutami',
      few: 'před $count minutami',
      one: 'před $count minutou',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeHours(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'před $count hodinami',
      few: 'před $count hodinami',
      one: 'před $count hodinou',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'před $count dny',
      few: 'před $count dny',
      one: 'před $count dnem',
    );
    return '$_temp0';
  }

  @override
  String get myDataTitle => 'Moje data a účet';

  @override
  String get myDataSectionExport => 'Export dat';

  @override
  String get myDataExportZipTitle => 'Stáhnout všechna moje data (ZIP)';

  @override
  String get myDataExportZipSubtitle =>
      'Kompletní kopie: glykémie, dávky, jídla, měření, fotky jídel i nahrané lékařské dokumenty.';

  @override
  String get myDataExportJsonTitle => 'Stáhnout jako JSON (bez fotek)';

  @override
  String get myDataExportJsonSubtitle =>
      'Jeden textový soubor — pro další zpracování.';

  @override
  String get myDataExportNote =>
      'Export se sestavuje na serveru, u dlouhé historie to může trvat i několik minut. Nechte aplikaci otevřenou.';

  @override
  String myDataQuarantineNote(String size) {
    return 'Kromě toho leží v telefonu $size starých dat, která se nepodařilo otevřít. Aplikace je sama smaže 30 dní po tom, co je odložila — dělat s tím nemusíte nic.';
  }

  @override
  String get myDataSectionAccount => 'Účet';

  @override
  String get myDataDeactivateTileTitle => 'Dočasně deaktivovat účet';

  @override
  String get myDataDeactivateTileSubtitle =>
      'Vratné. Přihlášení a synchronizace se zastaví, data zůstanou.';

  @override
  String get myDataDeleteTileTitle => 'Nevratně smazat účet a všechna data';

  @override
  String get myDataDeleteTileSubtitle =>
      'Data zmizí natrvalo. Nejde vrátit ani obnovit ze zálohy.';

  @override
  String get myDataExportProgressBuilding => 'Sestavuji export na serveru…';

  @override
  String myDataExportProgressDownloading(String received) {
    return 'Stahuji… $received MB';
  }

  @override
  String myDataExportProgressDownloadingOf(String received, String total) {
    return 'Stahuji… $received MB z $total MB';
  }

  @override
  String get myDataExportShareSubject => 'Export mých dat z GlucoBite';

  @override
  String myDataExportDone(String size) {
    return 'Export hotový ($size). Uložte si ho někam trvale — soubor v telefonu je jen dočasný.';
  }

  @override
  String get myDataExportNotSaved =>
      'Export neuložen — sdílení se zavřelo bez uložení. Pokud ho chcete mít, spusťte export znovu.';

  @override
  String myDataExportUnknown(String size) {
    return 'Export připraven ($size), ale nevíme, zda se uložil — telefon to neoznámil. Ověřte, že soubor máte.';
  }

  @override
  String myDataExportFailed(String error) {
    return 'Export se nepodařil: $error';
  }

  @override
  String get myDataDeactivateDialogTitle => 'Dočasně deaktivovat účet?';

  @override
  String get myDataDeactivateDialogBody =>
      'Účet se uzamkne: nepůjde se přihlásit a přestane synchronizace se serverem. VAŠE DATA ZŮSTANOU — znovu účet zpřístupní správce vašeho serveru.\n\nPozor: přestanou chodit i upozornění, která počítá server (např. riziko hypoglykémie, noční vzorec).';

  @override
  String get myDataDeactivateDialogConfirm => 'Deaktivovat';

  @override
  String myDataDeactivateFailed(String error) {
    return 'Deaktivace se nepodařila: $error';
  }

  @override
  String get myDataDeleteProgress => 'Mažu účet a všechna data…';

  @override
  String myDataDeleteDone(int rows, int files) {
    return 'Účet a všechna data byla smazána ($rows záznamů, $files souborů).';
  }

  @override
  String get myDataDeleteErrorWrongPassword =>
      'Špatné heslo — účet NEBYL smazán. Zkuste to znovu.';

  @override
  String get myDataDeleteErrorTooManyAttempts =>
      'Příliš mnoho pokusů. Počkejte minutu a zkuste to znovu.';

  @override
  String get myDataDeleteErrorMissingConfirmation =>
      'Chybí potvrzení — účet NEBYL smazán.';

  @override
  String myDataDeleteErrorGeneric(String error) {
    return 'Smazání se nepodařilo ($error). Účet zůstal beze změny.';
  }

  @override
  String get myDataErrorConnection => 'chyba připojení';

  @override
  String get myDataDeleteWarningTitle => 'Co se smazáním nenávratně ztratí';

  @override
  String get myDataDeleteWarningIntro =>
      'Tohle není jen zrušení účtu. Přijdete o:';

  @override
  String get myDataDeleteWarningAlarmsTitle => 'Upozornění a alarmy';

  @override
  String get myDataDeleteWarningAlarmsBody =>
      'Přestanou fungovat — včetně nočních alarmů na nízkou glykémii.';

  @override
  String get myDataDeleteWarningHistoryTitle => 'Celou historii';

  @override
  String get myDataDeleteWarningHistoryBody =>
      'Glykémie, dávky inzulínu, jídla, tlak, HbA1c, váhu, fotky i nahrané lékařské dokumenty. Nepůjde obnovit ani ze zálohy.';

  @override
  String get myDataDeleteWarningDoctorTitle => 'Podklady pro lékaře';

  @override
  String get myDataDeleteWarningDoctorBody =>
      'Reporty a statistiky se počítají z historie — po smazání není z čeho je vytvořit.';

  @override
  String get myDataDeleteWarningLearnedTitle => 'Naučené dávkování';

  @override
  String get myDataDeleteWarningLearnedBody =>
      'Kalkulačka se učí z vaší historie jídel. Po smazání začíná od nuly.';

  @override
  String get myDataDeleteWarningRecommendation =>
      'Doporučení: nejdřív si data vyexportujte (na předchozí obrazovce, „Stáhnout všechna moje data\"). Po smazání už to nepůjde.\n\nPokud si chcete jen dát pauzu, použijte místo toho DOČASNOU DEAKTIVACI — ta je vratná.';

  @override
  String get myDataDeleteWarningContinue => 'Rozumím, pokračovat';

  @override
  String get myDataDeleteConfirmTitle => 'Poslední krok';

  @override
  String myDataDeleteConfirmPrompt(String word) {
    return 'Pro potvrzení opište velkými písmeny slovo $word a zadejte své heslo.';
  }

  @override
  String myDataDeleteConfirmWordLabel(String word) {
    return 'Opište: $word';
  }

  @override
  String get myDataDeleteConfirmPasswordLabel => 'Vaše heslo';

  @override
  String get myDataDeleteConfirmSubmit => 'Nevratně smazat';

  @override
  String get cgmSupplementNote =>
      'GlucoBite je doplněk. Hlavní alarmy zajišťuje aplikace vašeho senzoru — nechte je zapnuté.';

  @override
  String get alarmChannelMutedTitle =>
      'Kanál hypo alarmu je v systému ztlumený';

  @override
  String get alarmNotificationsDisabledTitle =>
      'Oznámení GlucoBite jsou v systému vypnutá';

  @override
  String get alarmChannelMutedBody =>
      'Alarm při nízké glykémii by zazněl potichu nebo vůbec. GlucoBite vaše nastavení nemění — zvuk a důležitost kanálu zapnete v nastavení systému.';

  @override
  String get alarmChannelMutedOpen => 'Otevřít nastavení kanálu';

  @override
  String get sensorHubTitle => 'Senzory (CGM)';

  @override
  String get sensorHubCgmSection => 'CGM senzory';

  @override
  String get sensorHubPrioritySection => 'Priorita zdroje';

  @override
  String get sensorHubConnectedPolling => 'Připojeno · sledování aktivní';

  @override
  String get sensorCardTrackingTitle => 'Sledování životnosti senzoru';

  @override
  String get sensorCardTrackingIntro =>
      'Zaznamenejte výměnu a appka vám bude počítat, kolik dní senzoru zbývá — ať víte, jestli si na cestu vzít náhradní.';

  @override
  String get sensorCardReplacedNow => 'Vyměněn teď';

  @override
  String get sensorCardAddAnother => 'Přidat další senzor';

  @override
  String sensorCardDetected(String date) {
    return 'LibreLinkUp hlásí senzor nasazený $date.';
  }

  @override
  String sensorCardDetectedSerial(String date, String serial) {
    return 'LibreLinkUp hlásí senzor nasazený $date (č. $serial).';
  }

  @override
  String get sensorCardNotNow => 'Teď ne';

  @override
  String get sensorCardUse => 'Použít';

  @override
  String sensorCardAppliedLifetime(String date, int days) {
    return 'Nasazen $date · životnost $days dní';
  }

  @override
  String get sensorCardEdit => 'Upravit';

  @override
  String get sensorCardSaveFailed => 'Výměnu se nepodařilo uložit';

  @override
  String get sensorCardSheetTitleEdit => 'Upravit senzor';

  @override
  String get sensorCardSheetTitleAdd => 'Další senzor';

  @override
  String get sensorCardSheetTitleChange => 'Výměna senzoru';

  @override
  String get sensorCardSheetAddHint =>
      'Přidá se DALŠÍ senzor vedle už běžícího. Každý si dál počítá vlastní životnost, ten stávající se neukončí.';

  @override
  String get sensorCardSheetCheckHint =>
      'Zkontrolujte čas nasazení a životnost — appka podle toho počítá, kolik dní zbývá.';

  @override
  String sensorCardAppliedAt(String date) {
    return 'Nasazen: $date';
  }

  @override
  String get sensorCardLifetimeDaysLabel => 'Životnost (dní)';

  @override
  String sensorCardEndsAt(String date) {
    return 'Skončí $date';
  }

  @override
  String get sensorCardAddSensor => 'Přidat senzor';

  @override
  String get sensorCardRecordChange => 'Zaznamenat výměnu';

  @override
  String get sensorCardSupplyDeducted => 'Odečteno 1 ks ze zásob';

  @override
  String get sensorCardSupplyDeductFailed => 'Odečet ze zásob se nepovedl';

  @override
  String sensorCardSupplyStock(String name, int qty) {
    return '$name — skladem $qty ks';
  }

  @override
  String get sensorCardSupplyDialogTitle => 'Odečíst 1 senzor ze zásob?';

  @override
  String get sensorCardSupplyDialogBody =>
      'Pokud jste si ho ze zásob už odečetli ručně, klepněte na „Ne, díky\" — ať se neodečte dvakrát.';

  @override
  String get sensorCardNoThanks => 'Ne, díky';

  @override
  String get sensorCardDeductOne => 'Odečíst 1';

  @override
  String get sensorSessionOverdueSuperseded =>
      'Životnost vypršela — senzor už nehlásí data';

  @override
  String get sensorSessionOverdueForgot =>
      'Životnost vypršela — možná jste zapomněli zaznamenat výměnu';

  @override
  String get sensorSessionEndsWithinHour => 'Senzor končí během hodiny';

  @override
  String sensorSessionHoursLeft(int hours) {
    return 'Senzoru zbývá $hours h';
  }

  @override
  String sensorSessionExactDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zbývá přesně $count dní',
      few: 'Senzoru zbývají přesně $count dny',
      one: 'Senzoru zbývá přesně $count den',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysHoursLeft(int count, int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zbývá $count dní a $hours h',
      few: 'Senzoru zbývají $count dny a $hours h',
      one: 'Senzoru zbývá $count den a $hours h',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Senzoru zbývá $count dní',
      few: 'Senzoru zbývají $count dny',
      one: 'Senzoru zbývá $count den',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionEndsAt(int day, int month, String time) {
    return 'končí $day. $month. v $time';
  }

  @override
  String sensorSessionEndedAt(int day, int month, String time) {
    return 'životnost skončila $day. $month. v $time';
  }

  @override
  String sensorStatusAppliedEnds(String date, String ends) {
    return 'Nasazen $date · $ends';
  }

  @override
  String get cgmPriorityPendingUpload =>
      'Volba platí v tomto telefonu (i pro alarmy). Na server se odešle, až bude připojení.';

  @override
  String get sensorDexcomRegion => 'Region';

  @override
  String get sensorDexcomRegionJapan => 'Japonsko';

  @override
  String get sensorDexcomRegionEu => 'EU (mimo USA)';

  @override
  String get sensorDexcomStatus => 'Status';

  @override
  String get sensorDexcomPollingActive => 'Sledování aktivní';

  @override
  String get sensorDexcomConnectedPollingStopped =>
      'Připojeno (sledování zastaveno)';

  @override
  String get sensorDexcomSession => 'Session';

  @override
  String get sensorDexcomLoggedIn => 'Přihlášeno';

  @override
  String get sensorDexcomRenewOnNextFetch => 'Obnoví se při dalším stažení';

  @override
  String get sensorDexcomLastFetch => 'Poslední stažení';

  @override
  String get sensorDexcomNoneYet => 'Zatím žádné';

  @override
  String get sensorDexcomLastError => 'Poslední chyba';

  @override
  String get dexcomChybaUdaje =>
      'Dexcom odmítl přihlašovací údaje. Zkontrolujte jméno a heslo k účtu Dexcom (Share).';

  @override
  String get dexcomChybaRelace =>
      'Přihlášení k Dexcomu vypršelo. Aplikace se přihlásí znovu sama.';

  @override
  String dexcomChybaServer(String code) {
    return 'Server Dexcomu vrátil chybu (HTTP $code). Aplikace to za chvíli zkusí znovu; když to trvá, zkontrolujte jméno a heslo.';
  }

  @override
  String get dexcomChybaCasovac =>
      'Server Dexcomu neodpověděl včas. Aplikace to za chvíli zkusí znovu.';

  @override
  String get dexcomChybaSit =>
      'Nepodařilo se spojit se serverem Dexcomu (zkontrolujte internet). Aplikace to za chvíli zkusí znovu.';

  @override
  String get dexcomChybaZmenaUctu =>
      'Připojení k Dexcomu se přerušilo změnou účtu. Připojte Dexcom znovu.';

  @override
  String get dexcomChybaJina =>
      'Spojení s Dexcomem se nepovedlo. Aplikace to za chvíli zkusí znovu.';

  @override
  String get sensorDexcomApplied => 'Nasazen';

  @override
  String get sensorDexcomEnd => 'Konec';

  @override
  String get sensorDexcomLastReadings => 'Poslední čtení';

  @override
  String get sensorDexcomStatsToday => 'Dnešní statistika (Dexcom)';

  @override
  String get sensorDexcomRefresh => 'Obnovit';

  @override
  String get sensorDexcomShareInfo =>
      'Přes Dexcom Share nejsou dostupné sériové číslo čidla ani aktivace/expirace senzoru (to dává jen Libre přes NFC). Share poskytuje glykémii, trend a čas měření — a ty GlucoBite polluje ~1× za minutu z Dexcom cloudu. Odpočet životnosti proto jede ze zaznamenané výměny (Senzory → Životnost senzoru), stejně jako u Libre.';

  @override
  String get sensorLibreStatus => 'Status';

  @override
  String get sensorLibreOnePersonWarning =>
      'Jeden účet LibreLinkUp = jeden člověk. Pokud účet sleduje víc lidí, vyberte správného — cizí glykémie by šla do alarmů i dávky.';

  @override
  String get sensorLibrePatientMissing =>
      'Sledovaný člověk v účtu LibreLinkUp už není — data z Libre se neberou. Odpojte účet a připojte ho znovu s výběrem člověka.';

  @override
  String get sensorLibreServerPatientMissing =>
      'Serverová záloha: sledovaný člověk v účtu LibreLinkUp už není — data se neberou. Odpojte účet a připojte ho znovu s výběrem člověka.';

  @override
  String get sensorLibreServerSelectionRequired =>
      'Serverová záloha: účet LibreLinkUp sleduje víc lidí a není vybráno koho — data se neberou. Odpojte účet a připojte ho znovu s výběrem člověka.';

  @override
  String get sensorLibreConfirmPatient =>
      'Tento účet LibreLinkUp sleduje víc lidí. Potvrďte, koho má GlucoBite sledovat.';

  @override
  String get sensorLibreServerDisconnectFailed =>
      'Na serveru se nepodařilo odpojit';

  @override
  String get sensorLibreRetry => 'Zkusit znovu';

  @override
  String get sensorLibreChoosePerson => 'Vybrat člověka';

  @override
  String get sensorLibreNothingSaved =>
      'Nic se neuložilo — bez výběru člověka se účet nepřipojí.';

  @override
  String get sensorLibreServerBackupDisconnected =>
      'Serverová záloha odpojena.';

  @override
  String get sensorLibreWhoToFollow => 'Koho má GlucoBite sledovat?';

  @override
  String get sensorLibrePatientNotFound =>
      'Zvolený člověk v účtu není — vyberte znovu.';

  @override
  String get sensorLibreFollow => 'Sledovat';

  @override
  String get sensorLibreLoginFailed =>
      'Připojení LibreLinkUp se nepovedlo — nic se nezměnilo, zkuste to znovu.';

  @override
  String suppliesStatsDailyUse(String amount) {
    return '~$amount j/den';
  }

  @override
  String get suppliesStatsRapidInsulin => 'krátký inzulín';

  @override
  String get suppliesStatsLongInsulin => 'dlouhý inzulín';

  @override
  String get supplyStockSaveError => 'Nepodařilo se uložit do zásob';

  @override
  String get supplyStockTitle => 'Naskladnit do zásob';

  @override
  String get supplyStockSensorQuestion =>
      'Kolik senzorů máte navíc v zásobě (kromě nasazeného)?';

  @override
  String get supplyStockInsulinQuestion =>
      'Kolik per / náplní máte navíc v zásobě?';

  @override
  String get supplyStockTypeRapid => 'Krátký';

  @override
  String get supplyStockTypeLong => 'Pomalý';

  @override
  String get supplyStockSensorQuantity => 'Počet senzorů navíc';

  @override
  String get supplyStockInsulinQuantity => 'Počet per / náplní navíc';

  @override
  String get supplyStockEmptyError =>
      'Bez zadaného množství nelze zásobu hlídat';

  @override
  String get supplyStockDaysPerSensor => 'Dní na senzor';

  @override
  String get supplyStockUnitsPerPen => 'IU na pero';

  @override
  String get supplyStockThresholdCount => 'Upozornit ≤ ks';

  @override
  String get supplyStockThresholdDays => 'Upozornit ≤ dní';

  @override
  String get supplyStockEmptyNote =>
      'Bez zadaného množství se hlídání nevytvoří.';

  @override
  String get supplyStockNotNow => 'Teď ne';

  @override
  String get supplyStockConfirm => 'Naskladnit';

  @override
  String get suppliesRetry => 'Zkusit znovu';

  @override
  String get suppliesRestockButton => 'Doplněno';

  @override
  String suppliesDailyUse(String amount) {
    return 'spotřeba ~$amount j/den';
  }

  @override
  String get suppliesTypeRapid => 'krátký';

  @override
  String get suppliesTypeLong => 'dlouhý';

  @override
  String get suppliesSensorType => 'Typ senzoru';

  @override
  String get suppliesSelectSensor => 'Vyberte senzor';

  @override
  String get suppliesPrefillFromPen => 'Předvyplnit z pera (volitelné)';

  @override
  String get suppliesSelectInsulin => 'Vyberte inzulín';

  @override
  String get suppliesRestockTitle => 'Doplnění zásob';

  @override
  String get suppliesRestockQuestion => 'Kolik kusů jste přidali?';

  @override
  String get suppliesRestockConfirm => 'Doplnit';

  @override
  String get penScanTimeoutRetry => 'Časový limit — zkuste znovu';

  @override
  String get penScanUnknownPen =>
      'Neznámé pero — nejdřív ho přidejte, ať se dávky uloží se správným typem inzulínu.';

  @override
  String get penScanTagLost =>
      'Pero se během čtení odpojilo (NFC spojení se přerušilo). Držte pero přiložené k telefonu, dokud čtení neproběhne. Pokud na peru není žádná nová dávka, není co načíst.';

  @override
  String get penScanDialToZero =>
      'Nastavte dávkovací kolečko na peru na nulu (0) a zkuste znovu.';

  @override
  String get penScanReadFailed =>
      'Nepodařilo se přečíst pero. Zkontrolujte:\n• Přiložte pero blíže k NFC čtečce\n• Nastavte kolečko na 0\n• Zkuste pero otočit nebo posunout';

  @override
  String penScanLoadedDoses(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '✅ Načteno $count dávek',
      few: '✅ Načteny $count dávky',
      one: '✅ Načtena $count dávka',
    );
    return '$_temp0';
  }

  @override
  String get penScanNoDosesTip =>
      'Tip: Otočte dávkovací kolečko na 0 a přiložte pero blíže k NFC čtečce.';

  @override
  String penScanDuplicatesSkipped(int count) {
    return '($count přeskočeno — duplikáty)';
  }

  @override
  String get penScanPrimeHint =>
      'Dva stejné záznamy během minuty — jeden je nejspíš prostřik, označte ho.';

  @override
  String get insulinEntrySaveFailed =>
      'Dávku se nepodařilo uložit. Zkuste to znovu.';

  @override
  String get insulinEntrySavedSyncLater =>
      'Dávka uložena, na server se odešle později.';

  @override
  String get insulinEntryDateInFuture => 'Datum nesmí být v budoucnosti.';

  @override
  String insulinEntryDaysAgo(int days) {
    return 'Před $days dny';
  }

  @override
  String get insulinEntryNewNeedle => 'Nová jehla';

  @override
  String get insulinEntryNewNeedleDesc =>
      'Tato dávka je první vpich novou jehlou.';

  @override
  String insulinStatsShortenedPeriod(int days) {
    return 'ℹ️ Jen posledních $days dní — delší období by graf nečitelně zahltilo.';
  }

  @override
  String addPenSaveError(String error) {
    return 'Chyba při ukládání pera: $error';
  }

  @override
  String get addPenRapidSubtypeTitle => 'Vyberte typ rychlého inzulínu:';

  @override
  String get addPenRapidSubtypeHint => 'Ovlivňuje přesnost výpočtu IOB.';

  @override
  String get addPenSubtypeFiaspDesc =>
      'Nejrychlejší nástup. DIA 4h, peak 55min';

  @override
  String get addPenSubtypeStandardDesc =>
      'Standardní rychlý analog. DIA 5h, peak 75min';

  @override
  String get addPenSubtypeOther => 'Jiný / Nevím';

  @override
  String get addPenSubtypeOtherDesc =>
      'Použije výchozí parametry. DIA 5h, peak 75min';

  @override
  String get addPenThresholdHintLowData =>
      'Zatím málo dat — ponechán výchozí práh 50 U';

  @override
  String get addPenThresholdHintError =>
      'Nelze doporučit — ponechán výchozí práh';

  @override
  String get addPenCartridgeNeedleTitle => 'Náplň a jehla';

  @override
  String get addPenCartridgeNeedleSubtitle =>
      'Volitelné — appka pak hlídá docházející inzulín a výměnu jehly.';

  @override
  String get addPenCartridgeTracking => 'Hlídat zbývající inzulín';

  @override
  String get addPenCartridgeTrackingDesc => 'Odečítá U po každé dávce';

  @override
  String get addPenCartridgeFull => 'Objem plné náplně (U)';

  @override
  String get addPenCartridgeFullHelper => 'NovoPen Penfill = 300 U (3 ml)';

  @override
  String get addPenCartridgeRemaining => 'Aktuálně zbývá (U)';

  @override
  String get addPenCartridgeRemainingHelper =>
      'Nová plná náplň = stejné jako objem výše';

  @override
  String get addPenLowThreshold => 'Práh upozornění (U)';

  @override
  String get addPenRecommend => 'Doporučit';

  @override
  String get addPenNeedleTracking => 'Hlídat výměnu jehly';

  @override
  String get addPenNeedleTrackingDesc => 'Počítá vpichy a připomene výměnu';

  @override
  String get addPenNeedleMax => 'Výměna po počtu vpichů';

  @override
  String get addPenSeededDosesTitle =>
      'Dávky z naskenovaného pera jsou připravené';

  @override
  String get addPenSeededDosesDesc =>
      'Uložte je se správným typem inzulínu, který jste vybrali výše.';

  @override
  String addPenSaveSeededDoses(int count) {
    return 'Uložit dávky ($count)';
  }

  @override
  String get insulinPensReviewTitle => 'Sedí typ inzulinu u per?';

  @override
  String get insulinPensReviewBody =>
      'Typ inzulinu ovlivňuje aktivní inzulin (IOB) a tím návrh dávky. Zkontrolujte ho u každého pera — když nesedí, klepněte na pero a opravte ho.';

  @override
  String get insulinPensReviewNotSet => '⚠ nenastaveno';

  @override
  String get insulinPensReviewOk => 'Sedí';

  @override
  String get insulinPensSubtypeSaved => 'Uloženo ✓';

  @override
  String get insulinPensSubtypeSyncFailed =>
      'Typ inzulínu uložen lokálně. Synchronizace se serverem se nezdařila (server možná chvíli nabíhá) — IOB zatím použije auto-detekci. Zkuste to za chvíli znovu.';

  @override
  String get insulinPensSubtypeMissing => '⚠ Typ nenastaven';

  @override
  String get insulinPensDeductedTitle => 'Odečteno ze zásob';

  @override
  String get insulinPensDeductFailed => 'Zásobu inzulínu se nepodařilo odečíst';

  @override
  String insulinPensDeductMessage(int count, String amount) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Náplň odečtena ze zásob → zbývá $amount per',
      few: 'Náplň odečtena ze zásob → zbývá $amount pera',
      one: 'Náplň odečtena ze zásob → zbývá $amount pero',
    );
    return '$_temp0';
  }

  @override
  String insulinPensDeductDaysLeft(String base, int days) {
    return '$base → vystačí přibližně na $days dní.';
  }

  @override
  String get insulinPensDoseNameForIob => 'Název dávky pro IOB';

  @override
  String get insulinPensSubtypeLabel => 'Typ inzulínu (pro IOB výpočet)';

  @override
  String get insulinPensSubtypeUnset => 'Nevyplněno (auto-detekce)';

  @override
  String get insulinPensSubtypeInfo =>
      'Ovlivňuje přesnost IOB (aktivní inzulín). Fiasp DIA=240 min vs. NovoRapid DIA=300 min.';

  @override
  String get insulinPensSaveFailed =>
      'Pero se nepodařilo uložit — nic se nezměnilo, zkuste to znovu.';

  @override
  String insulinPensProjectionDoses(int count) {
    return '≈ $count dávek';
  }

  @override
  String insulinPensProjectionDays(int count) {
    return '≈ $count dní';
  }

  @override
  String get insulinPensTrackingOffHint =>
      'Zapněte hlídání a zadejte objem náplně (tlačítko „Náplň vyměněna\").';

  @override
  String insulinPensRemaining(String remaining, String full) {
    return 'Zbývá: $remaining / $full U';
  }

  @override
  String get insulinPensAlertAt => 'Upozornit při: ';

  @override
  String insulinPensThresholdProjection(String projection) {
    return 'Práh $projection';
  }

  @override
  String get insulinPensCartridgeChanged => 'Náplň vyměněna';

  @override
  String get insulinPensCorrectRemaining => 'Upravit zbývající';

  @override
  String insulinPensLastChange(String date) {
    return 'Poslední výměna: $date';
  }

  @override
  String get insulinPensChangeCartridgeTitle => 'Vyměnit náplň';

  @override
  String get insulinPensCartridgeVolume => 'Objem náplně (U)';

  @override
  String get insulinPensRemainingInsulin => 'Zbývající inzulín (U)';

  @override
  String insulinPensBadgeDays(int days) {
    return '(≈ $days dní)';
  }

  @override
  String get insulinPensNeedleTracking => 'Hlídat jehlu';

  @override
  String get insulinPensNeedleOffHint =>
      'Zapněte hlídání a appka bude počítat vpichy. Po dosažení limitu vám jemně připomene výměnu jehly.';

  @override
  String get insulinPensNeedleCount => 'Vpichů: ';

  @override
  String get insulinPensNeedleChangeAfter => 'Vyměnit po: ';

  @override
  String get insulinPensNeedleInjections => 'vpiších';

  @override
  String get insulinPensNeedleChanged => 'Jehla vyměněna';

  @override
  String get catalogDiffFieldName => 'Název';

  @override
  String get catalogDiffFieldCarbs => 'Sacharidy';

  @override
  String get catalogDiffUnknown => 'nevím';

  @override
  String get catalogDiffYes => 'ano';

  @override
  String get catalogDiffNo => 'ne';

  @override
  String catalogDiffRow(String field, String phone, String server) {
    return '$field: v telefonu $phone, na serveru $server';
  }

  @override
  String catalogDiffTitle(String name) {
    return '$name — co platí?';
  }

  @override
  String get catalogDiffBody =>
      'Tahle položka katalogu se v telefonu liší od serveru. Nejde poznat, která verze je novější — rozhodněte vy.';

  @override
  String get catalogDiffDecideLater => 'Rozhodnu později';

  @override
  String get catalogDiffServerWins => 'Platí server';

  @override
  String get catalogDiffPhoneWins => 'Platí telefon';

  @override
  String nutritionSavedServerNotFound(String date) {
    return 'Server výrobek teď nenašel — ukazuji hodnotu uloženou v telefonu dne $date. Ověřte na etiketě.';
  }

  @override
  String nutritionSavedNotVerified(String date) {
    return 'Hodnota uložená v telefonu dne $date — server ji teď neověřil. Ověřte na etiketě.';
  }

  @override
  String get nutritionConfVerified => 'Ověřeno';

  @override
  String get nutritionConfLabel => 'Etiketové';

  @override
  String get nutritionConfCommunity => 'Komunitní';

  @override
  String get nutritionConfEstimate => 'Odhad';

  @override
  String get nutritionSourceRestaurant => 'Restaurace';

  @override
  String nutritionError(String error) {
    return 'Chyba: $error';
  }

  @override
  String nutritionAddedToCatalog(String name) {
    return '\"$name\" přidáno do katalogu';
  }

  @override
  String get nutritionPortionLabel => 'Porce:';

  @override
  String get nutritionPortionInvalid => 'Neplatné';

  @override
  String get nutritionCarbs => 'Sacharidy';

  @override
  String get nutritionProtein => 'Proteiny';

  @override
  String get nutritionFat => 'Tuky';

  @override
  String get nutritionEnergy => 'Energie';

  @override
  String nutritionRecordMealWithCarbs(String carbs) {
    return 'Zaznamenat jídlo (${carbs}g sach.)';
  }

  @override
  String get nutritionRecordMeal => 'Zaznamenat jídlo';

  @override
  String get nutritionSaving => 'Ukládám...';

  @override
  String get nutritionAddToCatalogOnly => '⭐ Přidat do katalogu (bez záznamu)';

  @override
  String get nutritionDisclaimer =>
      '⚠️ Přesnost závisí na zdroji dat. Ověřte na etiketě.';

  @override
  String barcodeOfflineNotCached(String code) {
    return 'Bez spojení se serverem — produkt s kódem $code v telefonu uložený není';
  }

  @override
  String barcodeNotFound(String code) {
    return 'Produkt s kódem $code nenalezen';
  }

  @override
  String get barcodeEnterManually => 'Zadat ručně';

  @override
  String get barcodeTitle => 'Naskenovat čárový kód';

  @override
  String get barcodeSearching => 'Hledám produkt...';

  @override
  String get barcodeHint => 'Namiřte kameru na čárový kód produktu';

  @override
  String foodSearchServerUnavailable(String reason) {
    return 'Server nedostupný — ukazuji jen hodnoty uložené v telefonu ($reason).';
  }

  @override
  String get foodSearchOffline =>
      'Bez spojení — ukazuji jen hodnoty uložené v telefonu.';

  @override
  String foodSearchBarcodeUnverified(String code) {
    return 'Výrobek s kódem $code teď nejde ověřit na serveru. Zkuste ho naskenovat znovu později.';
  }

  @override
  String foodSearchBarcodeUnverifiedOffline(String code) {
    return 'Hodnoty výrobku s kódem $code teď nejde ověřit na serveru (bez spojení). Naskenujte ho znovu později.';
  }

  @override
  String get foodSearchHint => 'Hledat potravinu...';

  @override
  String foodSearchNoResults(String query) {
    return 'Žádné výsledky pro \"$query\"';
  }

  @override
  String foodSearchSources(String sources) {
    return 'Zdroje: $sources';
  }

  @override
  String get foodSearchRecent => 'Nedávné';

  @override
  String foodSearchCarbsPer100g(String carbs) {
    return 'Sach: ${carbs}g/100g';
  }

  @override
  String get mealDetailTitle => 'Detail jídla';

  @override
  String mealDetailLoadError(String error) {
    return 'Chyba načtání dat: $error';
  }

  @override
  String get mealDetailChartTitle => 'Průběh CGM + IOB';

  @override
  String get mealDetailChartWindow => '1 h před jídlem až 5 h po';

  @override
  String get mealDetailNoDoses => 'Žádné dávky v okně jídla';

  @override
  String get mealDetailDosesTitle => 'Napíchnuté dávky';

  @override
  String mealDetailPreBolus(int minutes) {
    return 'pre-bolus $minutes min před jídlem';
  }

  @override
  String get mealDetailAtMeal => 'při jídle';

  @override
  String mealDetailAfterMeal(int minutes) {
    return '+$minutes min po jídle';
  }

  @override
  String get mealDetailRapid => 'Rychlý';

  @override
  String get mealDetailLong => 'Pomalý';

  @override
  String get mealDetailPrime => 'prostřik';

  @override
  String get mealDetailLegendDose => 'dávka';

  @override
  String get mealDetailNoData => 'Žádná CGM data ani IOB v tomto okně';

  @override
  String get mealDetailMealMarker => 'jídlo';

  @override
  String get mealsCatalogSuccessNotEvaluated => 'Úsp: nevyhodnoceno';

  @override
  String mealsCatalogSuccessRate(int percent, int count) {
    return 'Úsp: $percent % (z $count vyhodnocených)';
  }

  @override
  String mealsCatalogAvgFirstDose(String dose) {
    return 'Ø 1. dávka: $dose U';
  }

  @override
  String get mealsCatalogPizzaDeclared => '🍕 Pizza efekt (zadali jste vy)';

  @override
  String get mealsCatalogPizzaBoth => '🍕 Pizza efekt (zadání i měření)';

  @override
  String get mealsCatalogPizza => '🍕 Pizza efekt';

  @override
  String get mealsCatalogCarbsLabel => 'Sacharidy (g)';

  @override
  String get mealsCatalogCarbsHint => 'Volitelné — vyplňte pokud znáte';

  @override
  String mealsCatalogCarbsShort(String carbs) {
    return '$carbs g sach.';
  }

  @override
  String get mealsCatalogConfReliable => 'Spolehlivé';

  @override
  String get mealsCatalogConfApproximate => 'Orientační';

  @override
  String get mealsCatalogConfNewMeal => 'Nové jídlo';

  @override
  String get mealsCatalogConfNoData => 'Bez dat';

  @override
  String get foodDetailTakePhoto => 'Vyfotit';

  @override
  String get foodDetailFromGallery => 'Z galerie';

  @override
  String get foodDetailRemovePhoto => 'Odebrat foto';

  @override
  String foodDetailPhotoError(String error) {
    return 'Chyba fotky: $error';
  }

  @override
  String get foodDetailNotFound => 'Jídlo nenalezeno';

  @override
  String get foodDetailMealCardTitle => 'Jídlo';

  @override
  String get foodDetailPhotoTapToAdd => 'Klepnutím přidáte foto';

  @override
  String get foodDetailPhotoTapToChange =>
      'Klepnutím změníte · podržením odeberete';

  @override
  String get foodDetailType => 'Typ';

  @override
  String get foodDetailHistorySubtitle => 'Minulé výskyty tohoto jídla';

  @override
  String get foodDetailNoOccurrences => 'Zatím žádné výskyty';

  @override
  String get historieJidlaNedostupna =>
      'Historie tohoto jídla se tady neukazuje: jídlo nemá v telefonu jednoznačnou položku katalogu, takže nejde spolehlivě poznat, které dřívější záznamy k němu patří. Najdete je v historii záznamů.';

  @override
  String get historieJidlaPodleNazvu => 'podle názvu';

  @override
  String get historieJidlaPodleNazvuVysvetleni =>
      'Záznamy označené „podle názvu“ mají jen stejný název — může jít o jinou potravinu stejného jména.';

  @override
  String get mealOccurrenceChartWindow => '1 h před jídlem až 4 h po';

  @override
  String get mealOccurrenceTitle => 'Výskyt jídla';

  @override
  String get mealOccurrenceThisMeal => 'toto jídlo';

  @override
  String get mealOccurrenceSugarCubes => 'kostky cukru';

  @override
  String get mealOccurrenceHoneySpoons => 'lžičky medu';

  @override
  String get mealOccurrenceHypoTreatment => 'Léčba hypo';

  @override
  String get mealOccurrenceEventsTitle => 'Události v okně';

  @override
  String mealOccurrenceBeforeMeal(int minutes) {
    return '$minutes min před jídlem';
  }

  @override
  String get mealOccurrenceOtherMeal => 'jiné jídlo';

  @override
  String get mealOccurrenceLegendHypo => 'léčba hypo';

  @override
  String get recordHistoryDoseEditMax => 'Oprava může být nejvýš 100 U';

  @override
  String get recordHistoryMealTimeFuture =>
      'Čas jídla nemůže být v budoucnosti';

  @override
  String get recordHistoryDoseTimeFuture =>
      'Čas dávky nemůže být v budoucnosti';

  @override
  String get recordHistoryTypeRapid => 'Rychlý (bolus)';

  @override
  String get recordHistoryTypeLong => 'Pomalý (bazální)';

  @override
  String get recordHistoryTypeMixed => 'Mix (původní typ)';

  @override
  String get recordHistoryTypeSlow => 'Pomalý – slow (původní typ)';

  @override
  String recordHistoryLinkedTo(String meal) {
    return 'Dávka přiřazena k $meal. Na server se odešle při synchronizaci (bez signálu počká).';
  }

  @override
  String get recordHistoryUnlinked =>
      'Dávka odpárována. Na server se odešle při synchronizaci (bez signálu počká).';

  @override
  String recordHistoryUnlinkedFrom(String meal) {
    return 'Dávka odpárována od $meal. Na server se odešle při synchronizaci (bez signálu počká).';
  }

  @override
  String get recordHistoryLinkPending => '⏳ Přiřazení k jídlu čeká na odeslání';

  @override
  String get recordHistoryUnlinkPending => '⏳ Odpárování čeká na odeslání';

  @override
  String get recordHistoryLinkRejected =>
      '⚠ Přiřazení se nepodařilo odeslat – zadejte ho znovu';

  @override
  String recordHistoryPenPair(int count, String units) {
    return '⚠ $count× $units U do minuty — jeden je nejspíš prostřik, označte ho';
  }

  @override
  String get recordHistoryFilterInsulin => '💉 Inzulín';

  @override
  String get recordHistoryFilterMeals => '🍽 Jídla';

  @override
  String get recordHistoryFilterRescue => '🍬 Léčba hypo';

  @override
  String get recordHistoryFilterBloodPressure => '🩺 Tlak';

  @override
  String get recordHistoryFilterWeight => '⚖️ Váha';

  @override
  String get recordHistoryFilterNote => '📝 Poznámka';

  @override
  String get recordHistoryEditRejected => '⚠ Server opravu odmítl – neodesláno';

  @override
  String get recordHistoryUnpairedDose => 'Volná dávka (korekce)';

  @override
  String get recordHistoryAssignToMeal => 'Přiřadit k jídlu';

  @override
  String get recordHistoryEditMeal => 'Upravit jídlo';

  @override
  String get recordHistoryEditInsulin => 'Upravit inzulín';

  @override
  String get recordHistoryDoseLabel => 'Dávka (U)';

  @override
  String get recordHistoryPrimeToggle => 'Prostřik (test průtoku)';

  @override
  String get recordHistoryPrimeToggleHint => 'Vyloučí dávku z IOB i statistik.';

  @override
  String get recordHistoryDelete => 'Smazat';

  @override
  String get menuTitle => 'Menu';

  @override
  String get menuSectionHealth => 'Zdraví';

  @override
  String get menuPatientProfile => 'Pacientský profil';

  @override
  String get menuPatientProfileSub => 'Váha, výška, cíle, HbA1c';

  @override
  String get menuPatientCard => 'Karta pacienta';

  @override
  String get menuPatientCardSub => 'Krevní hodnoty · dokumenty od lékaře';

  @override
  String get menuHealthWearables => 'Zdraví & wearables';

  @override
  String get menuSectionRecords => 'Záznamy & data';

  @override
  String get menuMealsCatalogSub => 'Vlastní databáze jídel';

  @override
  String get menuNotificationsSub => 'Glykémie, trendy, předpovědi';

  @override
  String get menuNotifHistorySub => 'Přečtěte si, co vám appka poslala';

  @override
  String get menuExport => 'Export pro lékaře';

  @override
  String get menuExportSub => 'Report TIR / AGP';

  @override
  String get menuSectionApp => 'Aplikace';

  @override
  String get menuSettingsSub => 'Jednotky, vzhled, soukromí';

  @override
  String get menuMyProfile => 'Můj profil';

  @override
  String get menuAccountSub => 'Účet · identita · heslo';

  @override
  String get navDiary => 'Deník';

  @override
  String get navMenu => 'Menu';

  @override
  String get navBackAgainToExit => 'Stiskněte Zpět znovu pro ukončení aplikace';

  @override
  String get navQuickAction => 'Rychlá akce';

  @override
  String get navQuickActionPrompt => 'Co chcete zaznamenat?';

  @override
  String get navActionHypo => 'Léčba hypo';

  @override
  String get navActionHypoSub => 'Zaznamenat hypoglykémii';

  @override
  String get navActionBp => 'Tlak';

  @override
  String get navActionBpSub => 'Krevní tlak';

  @override
  String get navActionGlucose => 'Glykémie';

  @override
  String get navActionGlucoseSub => 'Ruční hodnota';

  @override
  String get navActionInsulinSub => 'Dávka U';

  @override
  String get navActionPenSub => 'NFC sken';

  @override
  String get navActionFoodSub => 'Bolus výpočet';

  @override
  String get healthHubTitle => 'Zdraví & wearables';

  @override
  String get ouraNotConfiguredOnServer =>
      'Oura na tomto serveru není nastavená (správce musí doplnit přístup k Oura API). Připojení prstenu teď nejde.';

  @override
  String get healthHubSectionOverview => 'Přehled';

  @override
  String get healthHubDataOverview => 'Přehled dat (kroky, spánek, tep…)';

  @override
  String get healthHubDataOverviewSub => 'Souhrn z hodinek a prstenu';

  @override
  String get healthHubSourcePriority => 'Zdroje dat – priorita';

  @override
  String get healthHubSourcePrioritySub =>
      'Který zdroj pro kterou hodnotu (Oura/Garmin/…)';

  @override
  String get healthHubSectionDevices => 'Připojená zařízení';

  @override
  String get healthHubOuraSub => 'Prsten — spánek, HRV, teplota';

  @override
  String get healthHubGarminPair => 'Připojit hodinky Garmin';

  @override
  String get healthHubGarminPairSub => 'Opište kód z displeje hodinek';

  @override
  String get healthHubHealthConnectSub => 'Oprávnění (Android Health)';

  @override
  String get healthHubMoreDevices => 'Další zařízení (brzy)';

  @override
  String get wearableNoDataYet => 'Zatím žádná data z náramků';

  @override
  String get wearableConnectInvite =>
      'Připojte hodinky nebo prsten v sekci Připojená zařízení. Jakmile pošlou první den, objeví se tu.';

  @override
  String wearableValuesFor(String day) {
    return 'Hodnoty za $day';
  }

  @override
  String get wearableDayToday => 'dnes';

  @override
  String get wearableDayYesterday => 'včera';

  @override
  String get wearableDayUnknown => 'neznámé datum';

  @override
  String get wearableNotMeasuredValue => 'neměřeno';

  @override
  String get wearableHowComputed => 'Jak hodnota vzniká';

  @override
  String get wearableWhoDelivered => 'Kdo ji dodal';

  @override
  String get wearableSourcesNeverSummed =>
      'Zdroje se nikdy nesčítají — za každý den vyhrává jeden. Pořadí si můžete změnit v Zdroje dat – priorita.';

  @override
  String wearableBreakdownEntry(String source, int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count dnů',
      few: '$count dny',
      one: '$count den',
      zero: '$count dnů',
    );
    return '$source: $_temp0';
  }

  @override
  String get wearableNotMeasuredTitle => 'Neměřeno';

  @override
  String wearableNotMeasuredFooter(String labels) {
    return '$labels — tyhle hodnoty vaše připojená zařízení neposílají. Nejde o chybu ani o nulu.';
  }

  @override
  String get wearableLoadFailed =>
      'Denní přehled se nepodařilo načíst. Zkontrolujte připojení a zkuste to znovu (potáhněte stránku dolů).';

  @override
  String get dataSourcePriorityIntro =>
      'Nosíte-li víc zařízení najednou, část hodnot hlásí každé z nich. Tady si řeknete, komu má aplikace u které hodnoty věřit víc.';

  @override
  String get dataSourcePriorityNotePrefer =>
      'Volba zdroj jen upřednostní — nevypne. Když zvolené zařízení daný den nic nepošle, použije se automaticky další v pořadí. O hodnoty tedy nepřijdete.';

  @override
  String get dataSourcePriorityNotePerValue =>
      'Nastavuje se u každé hodnoty zvlášť, ne u zařízení. Spánek z Oury a tep z Garminu je běžná a správná kombinace.';

  @override
  String get dataSourcePriorityNoteAlarms =>
      'Na upozornění na nízkou nebo vysokou glykémii to nemá žádný vliv — ta jedou ze senzoru vlastní cestou.';

  @override
  String dataSourcePrioritySingleSource(String source) {
    return 'Jediný možný zdroj: $source';
  }

  @override
  String get dataSourcePriorityAuto => 'Automaticky (výchozí)';

  @override
  String dataSourcePriorityAutoSub(String order, String reason) {
    return 'Pořadí: $order. $reason';
  }

  @override
  String dataSourcePriorityPrefer(String source) {
    return 'Přednostně $source';
  }

  @override
  String get dataSourcePrioritySameAsAuto =>
      'Stejné jako automaticky, ale napevno.';

  @override
  String dataSourcePriorityFirstPlace(String source) {
    return '$source půjde na první místo; ostatní zůstanou jako záloha.';
  }

  @override
  String get garminDashboardChangePriority =>
      'Změnit, kdo u které hodnoty vyhrává';

  @override
  String get labsTitle => 'Karta pacienta';

  @override
  String get labsTabValues => 'Hodnoty';

  @override
  String get labsTabDocuments => 'Dokumenty';

  @override
  String get labsAddValue => 'Přidat hodnotu';

  @override
  String get labsUploadDocument => 'Nahrát dokument';

  @override
  String get notifHistoryTitle => 'Historie upozornění';

  @override
  String get notifHistoryClearTitle => 'Smazat historii?';

  @override
  String get notifHistoryClearBody =>
      'Smaže se jen tenhle archiv v telefonu. Zobrazená upozornění ani jejich nastavení to neovlivní.';

  @override
  String get notifHistoryClearConfirm => 'Smazat';

  @override
  String get notifHistoryClearTooltip => 'Smazat historii';

  @override
  String notifHistoryHeader(int count) {
    return 'Posledních $count upozornění. Klepněte pro celý text.';
  }

  @override
  String get notifHistoryEmptyTitle => 'Zatím žádná upozornění';

  @override
  String get notifHistoryEmptyBody =>
      'Jakmile vám appka pošle upozornění, najdete ho tady i po smazání z notifikační lišty.';

  @override
  String get notifDetailHistory => 'Historie';

  @override
  String get notifDetailClose => 'Zavřít';

  @override
  String get notificationsHistorySub => 'Přečtěte si celý text i zpětně';

  @override
  String get notificationsPostMealSavedLocally =>
      'Uloženo v telefonu, server zatím nepotvrdil. Odeslání se zopakuje automaticky — do té doby server hlídá předchozí hranici.';

  @override
  String get notificationsDiagnostics => 'Diagnostika upozornění';

  @override
  String get notificationsDiagnosticsHelp =>
      'Nechte appku OTEVŘENOU 1 minutu a sledujte:\n• Okamžitá přišla, plánovaná NE → telefon zabíjí alarmy (Xiaomi, Huawei, Honor, Oppo, Vivo a další): zapněte Automatické spouštění a v Baterii „Bez omezení“.\n• Okamžitá NEpřišla → zapněte upozornění pro kanál „Připomínka dávky inzulínu\".';

  @override
  String get notificationsClose => 'Zavřít';

  @override
  String get notificationsPermTitle => 'Systémové povolení upozornění';

  @override
  String get notificationsPermChecking => 'Zjišťuji stav…';

  @override
  String get notificationsPermGranted => 'Povoleno systémem.';

  @override
  String get notificationsPermDenied =>
      'Zakázáno — upozornění ani připomínky z GlucoBite se neukážou.';

  @override
  String get notificationsPermAllow => 'Povolit';

  @override
  String get notificationsPermDeniedSettings =>
      'Zakázáno v systému — upozornění ani připomínky z GlucoBite se neukážou. Povolit jde jen v nastavení telefonu.';

  @override
  String get notificationsPermUnknown =>
      'Stav se nepodařilo zjistit — nepovažujte upozornění za povolená. Ověřte to v nastavení telefonu.';

  @override
  String infoButtonSemantics(String title) {
    return 'Vysvětlení: $title';
  }

  @override
  String get infoButtonIdealValues => '🎯 Ideální hodnoty:';

  @override
  String get infoButtonOk => 'Rozumím';

  @override
  String tirBarTitr(String pct) {
    return 'TITR 3,9–7,8: $pct%';
  }

  @override
  String get debugPenScanDisplayOnly =>
      '(Debug sken dávky jen zobrazuje — nic neukládá. Pro uložení použijte běžný sken pera.)';

  @override
  String get settingsMyDataSubtitle =>
      'Stáhnout kopii svých dat, deaktivovat nebo smazat účet';

  @override
  String get settingsBolusMethodTitle => 'Metoda výpočtu bolusu';

  @override
  String get settingsBolusMethodSubtitle =>
      'MIDI (historie) + ICR (gramy/U) + ISF (korekce)';

  @override
  String get settingsBolusMethodDialogTitle => 'ℹ️ Metoda výpočtu';

  @override
  String get settingsBolusMethodMidi =>
      'MIDI (Multi-dose Insulin Dosing Intelligence)\nUčí se z vaší historie jak reagujete na konkrétní jídla. Nejpřesnější pro opakovaná jídla.';

  @override
  String get settingsBolusMethodClassic =>
      'Klasický výpočet (ICR + ISF)\nICR: gramy sacharidů / 1 U inzulínu\nISF: 1 U sníží glykémii o X mmol/L\nKorekce = (aktuální - korekční cíl) / ISF';

  @override
  String get settingsBolusMethodIsfPriority =>
      'Priorita ISF:\n1. Vypočtený z vašich korekcí pro tuto část dne (aspoň 5 korekcí)\n2. Vypočtený celodenní (aspoň 10 korekcí)\n3. Ruční (od lékaře) — jen když je zadaný, jinak se přeskočí\n4. 100 ÷ denní dávka (aspoň 5 dní dávek)\nV noci smí vlastní ISF dávku jen zmenšit, nikdy zvětšit.\nKdyž se ruční a vypočtený liší o víc než 25 %, appka se zeptá, co s tím.';

  @override
  String get settingsBolusMethodIcrPriority =>
      'Priorita ICR:\n1. Ruční (od lékaře)\n2. Rule of 500 (500/TDD)';

  @override
  String get settingsBolusMethodOk => 'Rozumím';

  @override
  String get settingsCgmSmoothingTitle => 'Vyhlazovat CGM křivku';

  @override
  String get settingsCgmSmoothingSubtitle =>
      'Graf na přehledu vyhladí klouzavým průměrem (jen vizuální, naměřené hodnoty zůstávají beze změny).';

  @override
  String get settingsAgoJustNow => 'právě teď';

  @override
  String settingsAgoHours(int hours) {
    return 'před $hours h';
  }

  @override
  String settingsAgoDays(int days) {
    return 'před $days d';
  }

  @override
  String get settingsBgWaitingFirstData =>
      'Monitorování běží, čekám na první data…';

  @override
  String get settingsBgLastCgmNone => 'Poslední měření CGM: — (zatím žádné)';

  @override
  String settingsBgLastCgm(String ago) {
    return 'Poslední měření CGM: $ago';
  }

  @override
  String settingsBgLastCgmStale(String ago) {
    return 'Poslední měření CGM: $ago — senzor nedodává data';
  }

  @override
  String settingsBgCycles(String service, String backup, String app) {
    return 'Cyklus — služba: $service · pojistka: $backup · appka: $app';
  }

  @override
  String settingsBgLastPush(String ago) {
    return 'Poslední odeslání: $ago';
  }

  @override
  String settingsBgLastError(String error, String ago) {
    return 'Poslední chyba: $error ($ago)';
  }

  @override
  String get settingsTestNotificationTitle => 'Vyzkoušet upozornění';

  @override
  String get settingsTestNotificationSubtitle =>
      'Pošle jedno zkušební upozornění. Když nedorazí, nedorazí ani alarm.';

  @override
  String get settingsTestNotificationSent =>
      'Odesláno. Když do pár vteřin nic nepřišlo, zkontrolujte povolení upozornění výše.';

  @override
  String settingsTestNotificationFailed(String error) {
    return 'Nepodařilo se odeslat: $error';
  }

  @override
  String get settingsTestLowAlarmTitle => 'Vyzkoušet alarm nízké glykémie';

  @override
  String get settingsTestLowAlarmSubtitle =>
      'Pošle zkušební alarm stejným kanálem a zvukem jako skutečný alarm nízké glykémie, včetně přebití režimu Nerušit, pokud ho máte výše zapnuté a povolené. Nezapíše se jako skutečný alarm.';

  @override
  String get settingsTestLowAlarmNotifTitle => 'ZKOUŠKA — alarm nízké glykémie';

  @override
  String get settingsTestLowAlarmNotifBody =>
      'Toto je jen zkouška alarmu. Glykémie se neměřila.';

  @override
  String get settingsTestLowAlarmSent =>
      'Zkušební alarm odeslán. Pokud ho neslyšíte, zkontrolujte výše povolení upozornění a přebití režimu Nerušit a v systému hlasitost budíku a nastavení kanálu alarmu nízké glykémie.';

  @override
  String get settingsDndDialogTitle => '🔕 Povolte přebití režimu Nerušit';

  @override
  String get settingsDndDialogBody =>
      'Aby vás alarm při nízké glykémii probudil i v režimu Nerušit, musíte aplikaci GlucoBite povolit přístup k nastavení „Nerušit\" v systému.\n\nV dalším kroku najděte v seznamu GlucoBite a přepínač zapněte.';

  @override
  String get settingsLater => 'Později';

  @override
  String get settingsDndOff =>
      'Vypnuto — v režimu Nerušit vás noční hypoglykémie NEPROBUDÍ';

  @override
  String get settingsDndActive =>
      'Alarm při nízké glykémii zazní i v režimu Nerušit';

  @override
  String get settingsDndChecking => 'Zjišťuji stav…';

  @override
  String get settingsDndMissingPermission =>
      'Chybí systémové povolení — v režimu Nerušit alarm neuslyšíte';

  @override
  String get settingsDndTitle => 'Hypo alarm přebije režim Nerušit';

  @override
  String get settingsDndScope =>
      'Týká se VÝHRADNĚ nízké glykémie. Připomínky dávky, kontrol ani vysoká glykémie režim Nerušit nepřebíjejí.';

  @override
  String get lluOmezeniPrihlaseni =>
      'LibreLinkUp dočasně omezil přihlašování (moc pokusů za krátkou dobu). Nic nezkoušejte znovu, počkejte asi 15–30 minut — appka to pak zkusí sama.';

  @override
  String get jednotkyJenCileAPrahy =>
      'Platí jen pro zadání cílů a prahů. Glykémie se jinde zobrazuje v mmol/L (v průvodci ve zvolené jednotce — cíle i první hodnota ze senzoru).';

  @override
  String get loginUcetDeaktivovan =>
      'Účet je deaktivovaný (data zůstala). Znovu ho zpřístupní správce vašeho serveru — napište mu.';

  @override
  String get alarmDokolaTitle => 'Alarm nízké glykémie hraje dokola';

  @override
  String alarmDokolaDesc(int minutes) {
    return 'Zvuk budíku se opakuje, dokud upozornění neotevřete nebo neodsunete, nebo dokud nezačnete pracovat v aplikaci (ztiší ho i stažení lišty, když je aplikace otevřená) — nejdéle $minutes minut, pak ztichne a dokud je glykémie nízko, ozve se znovu za 15 minut. Hraje i během hovoru (mimo režim Nerušit). V režimu Nerušit hraje přes systém a jiné upozornění ho může přerušit. Hodí se, když alarm v noci slyší rodič v jiné místnosti. Výchozí: vypnuto.';
  }

  @override
  String get alarmDokolaPotrebujeNerusit =>
      'Hraje dokola jen se zapnutým přepínačem výš (alarm přes režim Nerušit).';

  @override
  String get syncPanelTitle => 'Synchronizace';

  @override
  String syncPanelPosledni(String when) {
    return 'Poslední synchronizace: $when';
  }

  @override
  String get syncPanelVseOdeslano => '✓ Vše odesláno — v telefonu nic nečeká.';

  @override
  String syncPanelCeka(String popis) {
    return 'Čeká na odeslání: $popis. Nic se nemaže, aplikace to zkouší dál.';
  }

  @override
  String get syncPanelZjistuji => 'Zjišťuji, co čeká na odeslání…';

  @override
  String get syncPanelNevime =>
      'Nepodařilo se zjistit, co čeká na odeslání. Zkuste odeslat znovu.';

  @override
  String get syncPanelProbiha => 'Odesílám…';

  @override
  String get watchdogTitle => '⚠️ Sledování glykémie na pozadí neběží';

  @override
  String watchdogBody(int minutes) {
    return 'GlucoBite už $minutes minut nesbírá data ze senzoru. Alarmy (včetně nočního hypo) se teď NEVYHODNOCUJÍ. Otevřete aplikaci. Pokud se to opakuje, zkontrolujte Nastavení → Monitoring na pozadí a vypnutí optimalizace baterie; u telefonů Xiaomi, Huawei, Honor, Oppo, Realme, OnePlus a Vivo i Automatické spouštění.';
  }

  @override
  String get settingsDndNoAccessWarn =>
      'Bez povolení „přístup k Nerušit\" Android alarm umlčí.';

  @override
  String get settingsAllow => 'Povolit';

  @override
  String get exactAlarmDenied =>
      '⛔ Systém aplikaci odepřel přesné budíky — připomínky dávky a pojistka sledování můžou přijít pozdě';

  @override
  String get profileIsfHelpBody =>
      'Určuje o kolik mmol/L sníží 1 U inzulínu glykémii.\n\nKde zjistit:\n• Od diabetologa (nejpřesnější)\n• Aplikace odhadne z historie (5+ korekcí)\n• Nebo Rule of 100: ISF = 100 / TDD\n\nPriorita: z historie pro část dne > z historie celodenní > ruční (jen když je zadaný) > Rule of 100\nTypické hodnoty: 1.5 – 4.0 mmol/L/U';

  @override
  String get profileLoadErrorTitle => 'Nepodařilo se načíst profil';

  @override
  String get profileLoadErrorCheckConnection => 'Zkontrolujte připojení.';

  @override
  String get profileLoadErrorNothingSaved =>
      'Dokud se profil nenačte, nejde nic uložit — nic se nepřepíše.';

  @override
  String get profileRetry => 'Zkusit znovu';

  @override
  String get accountTitle => 'Účet a identita';

  @override
  String get accountSaved => 'Účet uložen';

  @override
  String accountSaveFailed(String error) {
    return 'Nepodařilo se uložit: $error';
  }

  @override
  String get accountIdentitySection => 'Identita';

  @override
  String get accountFirstNameHint => 'např. Jan';

  @override
  String get accountLastNameHint => 'např. Novák';

  @override
  String accountMaxChars(int max) {
    return 'Max. $max znaků';
  }

  @override
  String get accountAddress => 'Adresa';

  @override
  String get accountAddressHint => 'Ulice, město, PSČ';

  @override
  String get accountLoginSection => 'Přihlašovací údaje';

  @override
  String get accountUnavailable => 'Nedostupné';

  @override
  String get accountPrivacyNote =>
      '🔒 Údaje jsou uloženy pouze na vašem serveru. Nejsou sdíleny s třetími stranami.';

  @override
  String get accountSave => 'Uložit účet';

  @override
  String get accountPasswordChanged => 'Heslo bylo změněno';

  @override
  String get accountChangePasswordTitle => 'Změna hesla';

  @override
  String get accountCurrentPassword => 'Současné heslo';

  @override
  String get accountCurrentPasswordRequired => 'Zadejte současné heslo';

  @override
  String get accountPasswordMinHint => 'Alespoň 8 znaků';

  @override
  String get accountPasswordTooShort => 'Heslo musí mít alespoň 8 znaků';

  @override
  String get accountPasswordMustDiffer => 'Nové heslo musí být odlišné';

  @override
  String get accountNewPasswordAgain => 'Nové heslo znovu';

  @override
  String get accountChangePasswordButton => 'Změnit heslo';

  @override
  String get loginForcedLogoutTitle => 'Byli jste odhlášeni';

  @override
  String get loginForcedLogoutBody =>
      'Aplikace ztratila přihlášení k serveru. Od té doby se NEVYHODNOCUJÍ alarmy — včetně nočního hypo. Přihlaste se prosím znovu; monitoring se pak spustí sám.';

  @override
  String get loginTemporaryError =>
      'Automatické přihlášení se teď nepovedlo (nejspíš bez sítě). Přihlášení v telefonu zůstalo — zkuste to znovu, až bude síť, nebo se přihlaste níž.';

  @override
  String get loginRetry => 'Zkusit znovu';

  @override
  String get pendingSyncAttentionTitle => 'Vyžaduje pozornost';

  @override
  String pendingSyncAttentionCatalog(int count) {
    return 'Katalog jídel: $count — čeká na vaše rozhodnutí (úprava nebo rozdíl telefon × server).';
  }

  @override
  String pendingSyncAttentionHistory(int count) {
    return 'Historie záznamů: $count — server záznam nepřijal, zůstává v telefonu.';
  }

  @override
  String pendingSyncAttentionStuck(int count, int days) {
    return '⚠ Nejde odeslat: $count — čeká déle než $days dní. Nic se nemaže, appka to zkouší dál.';
  }

  @override
  String pendingSyncAttentionDoses(int count) {
    return '⚠ Dávky inzulinu: $count — server je nepřijal (např. množství mimo rozsah nebo čas v budoucnosti). Zůstávají v telefonu a v historii — opravte je nebo smažte.';
  }

  @override
  String pendingSyncAttentionGlucose(int count) {
    return '⚠ Glykémie: $count — server hodnotu nepřijal (mimo rozsah nebo vadný čas). Zůstává v telefonu, na server se už neposílá.';
  }

  @override
  String get pendingSyncOpenCatalog => 'Otevřít katalog jídel';

  @override
  String get pendingSyncOpenHistory => 'Otevřít historii záznamů';

  @override
  String get pendingSyncRetrySend => 'Zkusit odeslat znovu';

  @override
  String pendingSyncAttentionLinks(int count, int hours) {
    return '⚠ Přiřazení dávky k jídlu: $count — čeká déle než $hours h. Nic se nemaže, appka to zkouší dál; důvod je níž.';
  }

  @override
  String get syncDuvodJidloOdmitnuto =>
      'server jídlo, ke kterému dávka patří, nepřijal — přiřazení čeká na něj';

  @override
  String get syncDuvodJidloNeodeslano =>
      'jídlo ještě neodešlo na server — přiřazení počká a odejde samo';

  @override
  String get syncDuvodDavkaNeodeslana =>
      'dávka ještě neodešla na server — přiřazení počká a odejde samo';

  @override
  String get syncDuvodDavkaOdmitnuta =>
      'server dávku nepřijal — přiřazení čeká na ni';

  @override
  String get syncDuvodDavkaBezId =>
      'server dávku ještě nepotvrdil (telefon nezná její číslo na serveru) — appka ho dohledává sama';

  @override
  String get syncDuvodDavkaNaServeruNeni =>
      'server tuhle dávku nemá (nejspíš byla dřív smazaná a znovu načtená z pera) — appka ji sama nenaváže';

  @override
  String get syncDuvodJidloSmazano =>
      'jídlo bylo v telefonu smazáno — přiřazení nemá kam';

  @override
  String syncDuvodServerOdmitl(String kod) {
    return 'server záznam odmítl (chyba $kod)';
  }

  @override
  String get syncDuvodVypadek =>
      'výpadek spojení nebo serveru — appka to zkouší dál';

  @override
  String get syncDuvodNeznamy => 'důvod nevíme (appka ho nezaznamenala)';

  @override
  String syncCoUdelatJidlo(String cas) {
    return 'Co udělat: otevřete jídlo $cas v historii záznamů, zkontrolujte ho a uložte znovu — nebo ťukněte na „Zkusit odeslat znovu“.';
  }

  @override
  String syncCoUdelatDavka(String cas) {
    return 'Co udělat: otevřete dávku $cas v historii záznamů a zkontrolujte ji (opravte ji nebo smažte).';
  }

  @override
  String syncCoUdelatPriradit(String cas) {
    return 'Co udělat: otevřete dávku $cas v historii záznamů a přiřaďte ji znovu ke správnému jídlu.';
  }

  @override
  String get syncCoUdelatZnovu =>
      'Co udělat: ťukněte na „Zkusit odeslat znovu“.';

  @override
  String get syncCoUdelatNahlasit =>
      'Co udělat: dávka zůstává v telefonu; nahlaste to prosím správci appky — nic se nesmazalo.';

  @override
  String get syncCoUdelatPockat =>
      'Co udělat: nic — odejde samo; když to trvá dlouho, ťukněte na „Zkusit odeslat znovu“.';

  @override
  String syncPolozkaJidlo(String nazev, String cas, String duvod) {
    return 'Jídlo „$nazev“ ($cas): $duvod.';
  }

  @override
  String syncPolozkaJidloBezNazvu(String cas, String duvod) {
    return 'Jídlo ($cas): $duvod.';
  }

  @override
  String syncPolozkaVazba(String cas, String duvod) {
    return 'Přiřazení dávky z $cas k jídlu: $duvod.';
  }

  @override
  String syncPolozkaJine(String cas, String duvod) {
    return 'Záznam ($cas): $duvod.';
  }

  @override
  String syncPolozkyDalsi(int count) {
    return '… a další: $count';
  }

  @override
  String get syncZnovuOdesilam => 'Odesílám znovu…';

  @override
  String get syncZnovuBezi =>
      'Synchronizace už běží — počkejte chvilku a pak se podívejte na ikonu; když bude pořád svítit, zkuste to znovu.';

  @override
  String syncZnovuOffline(int count) {
    return 'Jste offline. Vráceno do fronty: $count — odešle se samo, až bude připojení.';
  }

  @override
  String get syncZnovuChyba =>
      'Synchronizace se teď nepovedla (síť nebo server). Nic se nesmazalo — zkuste to znovu později.';

  @override
  String syncZnovuOdeslano(int count) {
    return 'Odesláno: $count.';
  }

  @override
  String syncZnovuBlokovano(int count, String duvod) {
    return 'Stále blokováno: $count — $duvod.';
  }

  @override
  String syncZnovuCeka(int count, String duvod) {
    return 'Čeká: $count — $duvod.';
  }

  @override
  String get syncZnovuNicNevisi => 'Nic dalšího nevisí.';

  @override
  String historieNenabiziSe(int pocet, int min) {
    return '📊 Z historie se zatím nenabízí — úspěšně vyhodnocených jídel s vlastní dávkou je jen $pocet z $min potřebných.';
  }

  @override
  String get historieDuvodZadnyZaznam =>
      'Tohle jídlo zatím v historii nemá žádný záznam.';

  @override
  String historieDuvodCeka(int count) {
    return '⏳ Čeká na vyhodnocení: $count — vyhodnotí se samo, nejdřív 4 h po jídle.';
  }

  @override
  String historieDuvodNelzePosoudit(int count) {
    return '❔ Nelze posoudit: $count — po jídle chyběla data (typicky mezera v CGM), takže se nepočítají.';
  }

  @override
  String historieDuvodNeuspech(int count) {
    return '❌ Neúspěšné: $count — glykémie po jídle nevyšla v cíli, do návrhu se neberou.';
  }

  @override
  String historieDuvodSdileny(int count) {
    return '👥 Sdílený bolus: $count — jedna dávka na víc jídel, nedá se rozdělit.';
  }

  @override
  String historieDuvodBezDavky(int count) {
    return '💉 Bez vlastní dávky: $count — k jídlu nebyla přiřazená žádná dávka (jen korekce nebo dávka k jinému jídlu).';
  }

  @override
  String historieDuvodJinaSkupina(int count) {
    return '🔀 Jiné množství aktivního inzulinu: $count — appka teď bere jen jídla s podobným aktivním inzulinem, jako máte teď.';
  }

  @override
  String historieDuvodPribude(int min) {
    return 'Nabídne se samo, až bude $min úspěšných jídel s vlastní dávkou.';
  }

  @override
  String get historieDuvodBezMealId =>
      '📊 Z historie se nenabízí: jídlo nemá číslo na serveru (není v katalogu nebo se ještě neodeslalo), historii k němu appka nenajde.';

  @override
  String historieDuvodServerNeposila(int pocet, int min) {
    return '📊 Z historie se zatím nenabízí (započteno $pocet z $min potřebných jídel). Proč přesně, nevíme — server důvod neposílá (starší verze serveru).';
  }

  @override
  String historieDuvodNespocitano(int pocet, int min) {
    return '📊 Z historie se zatím nenabízí (započteno $pocet z $min potřebných jídel). Proč přesně, teď nevíme — server důvod tentokrát nespočítal; zkuste to později znovu.';
  }

  @override
  String get bloodPressureErrorBothRequired =>
      'Zadejte systolický i diastolický tlak (celá čísla).';

  @override
  String bloodPressureErrorSysRange(int min, int max) {
    return 'Systolický musí být $min–$max mmHg.';
  }

  @override
  String bloodPressureErrorDiaRange(int min, int max) {
    return 'Diastolický musí být $min–$max mmHg.';
  }

  @override
  String get bloodPressureErrorSysNotAboveDia =>
      'Zadejte platné hodnoty (systolický > diastolický)';

  @override
  String bloodPressureErrorPulseRange(int min, int max) {
    return 'Puls musí být $min–$max tepů/min.';
  }

  @override
  String bloodPressureErrorNoteTooLong(int max) {
    return 'Poznámka je delší než $max znaků.';
  }

  @override
  String bloodPressureSaveFailed(String error) {
    return 'Měření se neuložilo: $error';
  }

  @override
  String get bloodPressureSaved => 'Měření uloženo';

  @override
  String get bloodPressureTitle => '🩺 Měření krevního tlaku';

  @override
  String get bloodPressureSystolicLabel => 'Systolický (mmHg)';

  @override
  String get bloodPressureDiastolicLabel => 'Diastolický (mmHg)';

  @override
  String get bloodPressurePulseLabel => 'Puls (bpm) — volitelné';

  @override
  String get bloodPressureNoteLabel => 'Poznámka (volitelné)';

  @override
  String get bloodPressureClassNormal => '🟢 Normální (<120/80)';

  @override
  String get bloodPressureClassElevated => '🟡 Zvýšený (120-129/<80)';

  @override
  String get bloodPressureClassHyper1 => '🟠 Hypertenze st.1 (130-139/80-89)';

  @override
  String get bloodPressureClassHyper2 => '🔴 Hypertenze st.2 (≥140/≥90)';

  @override
  String get bloodPressureReference =>
      'Normální: <120/80\nZvýšený: 120-129/<80\nHypertenze st.1: 130-139/80-89\nHypertenze st.2: ≥140/≥90\nCíl ADA 2025 (DM1): <130/80';

  @override
  String get bloodPressureSave => 'Uložit měření';

  @override
  String settingsRestoreVaultNotSaved(String items) {
    return 'Prahy alarmů jsou obnovené ze zálohy, ale $items se do telefonu nepodařilo uložit (zabezpečené úložiště telefonu nefunguje). Zkontrolujte je v Nastavení.';
  }

  @override
  String get settingsRestoreNotVerified =>
      'Nastavení zatím nebylo ověřeno proti serveru';

  @override
  String get settingsRestoreDownloadFailed =>
      'Nastavení se nepodařilo stáhnout ze serveru';

  @override
  String get settingsRestoreMaybeDefaults =>
      '— prahy alarmů níže můžou být VÝCHOZÍ, ne vaše';

  @override
  String get settingsRestoreRetryAuto => 'Zkusíme to znovu automaticky.';

  @override
  String settingsRestoreFailuresInRow(int count) {
    return '$count× po sobě';
  }

  @override
  String get settingsRestoreRetrying => 'Zkouším…';

  @override
  String get settingsRestoreRetryNow => 'Zkusit teď';

  @override
  String get settingsRestoreKeySensorType => 'typ senzoru';

  @override
  String get settingsRestoreKeyPenType => 'typ pera';

  @override
  String get settingsRestoreKeyGlucoseUnit => 'jednotku glykémie';

  @override
  String settingsRestoreListAnd(String list, String last) {
    return '$list a $last';
  }

  @override
  String get wizardV2TargetRestoreRecommended => 'Obnovit doporučené';

  @override
  String get wizardV2ProfileSavePartial =>
      'Jméno a váha uloženy, ICR/ISF zatím NE — profil se nepodařilo načíst. Můžete pokračovat, ale ICR/ISF uložte znovu.';

  @override
  String get bolusOfferNotOfferedOffline =>
      'Jídlo uloženo offline 💾 — synchronizuje se po připojení. Doporučení bolusu není bez sítě k dispozici.';

  @override
  String get bolusOfferNotOfferedTooOld =>
      'Jídlo zaznamenáno zpětně. Doporučení bolusu není k dispozici pro jídla starší než 1 hodinu.';

  @override
  String get bolusOfferNotOfferedNoCarbs =>
      'Jídlo uloženo. Doporučení dávky nenabízím — u jídla chybí sacharidy a appka k němu nemá historii. Doplňte sacharidy v katalogu.';

  @override
  String get quickAddMealNoCarbsSaved =>
      'Jídlo uloženo. Má 0 g sacharidů, takže dávku na jídlo nenabízím.';

  @override
  String dashboardTirSection(int hours) {
    return 'Čas v rozmezí — $hours h';
  }

  @override
  String get dashboardAppointmentSection => 'Kontrola u lékaře';

  @override
  String get dashboardAlarmsFollowThisSensor =>
      'Alarmy GlucoBite teď hlídají podle tohoto senzoru.';

  @override
  String get dashboardLegendInsulin => 'Inzulín';

  @override
  String get dashboardLegendMeal => 'Jídlo';

  @override
  String dashboardChartTarget(String low, String high, String mode) {
    return 'Cíl $low–$high · $mode';
  }

  @override
  String get dashboardChartSmoothed => 'Vyhlazeno';

  @override
  String get dashboardChartRaw => 'Surová data';

  @override
  String get dashboardBothSensorsActive => 'Obě čidla aktivní';

  @override
  String dashboardStaleDataMinutes(int minutes) {
    return 'Stará data · před $minutes min · čekám na nové čtení';
  }

  @override
  String dashboardStaleDataHours(int hours) {
    return 'Stará data · před $hours h · čekám na nové čtení';
  }

  @override
  String dashboardStaleDataDays(int days) {
    return 'Stará data · před $days d · čekám na nové čtení';
  }

  @override
  String cgmPriorityPromptQuestionTwo(String labels) {
    return 'Vidím dva senzory ($labels) — který je pro vás hlavní? Podle něj se budou řídit alarmy, dávky i graf.';
  }

  @override
  String cgmPriorityPromptQuestionMany(String labels) {
    return 'Vidím několik senzorů ($labels) — který je pro vás hlavní? Podle něj se budou řídit alarmy, dávky i graf.';
  }

  @override
  String get cgmPriorityPromptInterim =>
      'Dokud nevyberete, alarmy GlucoBite hlídají všechny senzory.';

  @override
  String get cgmPriorityPromptLater => 'Později';

  @override
  String get cgmPriorityPromptReminder =>
      'Alarmy hlídají oba senzory — vyberte prioritní';

  @override
  String get dashboardPrimeDoseLabel => 'test průtoku';

  @override
  String get dashboardDoseRapid => 'Rychlý';

  @override
  String get dashboardDoseLong => 'Pomalý';

  @override
  String get morningStrainComponentTemperature => 'teplota';

  @override
  String get morningStrainComponentSleep => 'spánek';

  @override
  String get morningStrainComponentRestingHr => 'klidový tep';

  @override
  String get morningStrainComponentReadiness => 'připravenost';

  @override
  String morningStrainDataFrom(int day, int month) {
    return 'Data z $day. $month. — ne z dnešní noci';
  }

  @override
  String get morningStrainNightUnknown => 'Nevíme, ze které noci data jsou';

  @override
  String get morningStrainRiskHigh => 'vysoké riziko';

  @override
  String get morningStrainRiskElevated => 'zvýšené riziko';

  @override
  String get morningStrainRiskMild => 'mírné riziko';

  @override
  String get morningStrainRiskLow => 'nízké riziko';

  @override
  String morningStrainTitle(int score) {
    return 'Ranní predikce: $score/100';
  }

  @override
  String morningStrainMissing(String components) {
    return 'Chybí: $components';
  }

  @override
  String get dashboardStatAvg => 'Prům';

  @override
  String rescueErrorMaxPieces(int max) {
    return 'Nejvýš $max ks. Víc? Zadejte gramy v „Mimořádně jiná léčba“.';
  }

  @override
  String rescueErrorMaxGrams(int max) {
    return 'Nejvýš $max g.';
  }

  @override
  String rescueErrorMaxGramsTotal(int max) {
    return 'Nejvýš $max g celkem.';
  }

  @override
  String get rescueTimeYesterday => 'včera';

  @override
  String get isfDisagreeTitle => 'Ruční ISF × z historie';

  @override
  String get isfDisagreeDeleteManual => 'Smazat ruční';

  @override
  String get isfDisagreeEdit => 'Upravit';

  @override
  String get isfDisagreeKeep => 'Nechat';

  @override
  String get isfDisagreeDeleted => 'Ruční ISF smazán.';

  @override
  String get isfDisagreeKept => 'Dobře, ruční ISF nechávám.';

  @override
  String get isfDisagreeSaveFailed =>
      'Volbu se nepodařilo uložit — zeptám se znovu příště.';

  @override
  String get cgmConnectAccountChanged =>
      'Mezitím se změnil účet — připojte senzor znovu.';

  @override
  String get insulinPensAutoPrimeTitle => 'Automaticky rozpoznat prostřik';

  @override
  String insulinPensAutoPrimeInfo(String units, int minutes) {
    return 'Prostřik (test průtoku) pero zapíše jako dávku. Když je zapnuto: záznam do $units U, po kterém do $minutes min následuje další záznam z tohoto pera, aplikace označí jako prostřik — nepočítá se do aktivního inzulínu (ze zásoby v peru se odečte dál). Platí jen pro dávky načtené z pera, ne pro ruční zápisy.';
  }

  @override
  String get insulinPensAutoPrimeMaxLabel => 'Prostřik nejvýš';

  @override
  String get insulinPensAutoPrimeWindowLabel => 'Další dávka do';

  @override
  String insulinPensAutoPrimeWindowValue(int minutes) {
    return '$minutes min';
  }

  @override
  String get insulinPensAutoPrimeUndoHint =>
      'Po skenu uvidíte, co se označilo, a jde to vrátit. Poslední záznam, za kterým zatím nic není, se neoznačí — rozhodne až další sken.';

  @override
  String penScanAutoPrimeMarked(String units, String time) {
    return 'První záznam ($units U, $time) označen jako prostřik.';
  }

  @override
  String penScanAutoPrimeMarkedMany(int count) {
    return 'Označeno jako prostřik: $count.';
  }

  @override
  String get penScanAutoPrimeUndo => 'Vrátit';

  @override
  String penScanAutoPrimeUndone(String units) {
    return 'Vráceno — $units U se počítá jako dávka.';
  }

  @override
  String get penScanAutoPrimeFootnote =>
      'Prostřik se nepočítá do aktivního inzulínu. Změnit to jde i v historii záznamů.';

  @override
  String get penScanAutoPrimeUndoFailed =>
      'Vrátit se nepovedlo — zrušte označení v historii záznamů (Prostřik).';

  @override
  String get recordHistoryPrimeLabel => 'prostřik';

  @override
  String get recordHistoryPrimeAutoLabel => 'prostřik (automaticky)';

  @override
  String get penReadEchoPlusWarning =>
      'Pero čtěte s kolečkem na 0, po dokončené dávce a ne rychle po sobě s jinou aplikací.';

  @override
  String get penReadTransferring =>
      'Čtu pero… držte ho u telefonu, dokud nebude hotovo.';

  @override
  String get penReadTimeoutNoPen =>
      'Pero se nepodařilo zachytit. Přiložte ho k telefonu a zkuste to znovu.';

  @override
  String penReadRetryIn(int seconds) {
    return 'Zkusit znovu (za $seconds s)';
  }

  @override
  String penReadWaitBeforeNext(int seconds) {
    return 'Chvíli počkejte před dalším čtením pera ($seconds s)…';
  }

  @override
  String get penReadAlreadyRunning => 'Čtení pera už probíhá.';

  @override
  String get penReadPenEnded =>
      'Pero spojení ukončilo. Počkejte chvíli a zkuste to znovu.';

  @override
  String penReadUnknownTitle(int count) {
    return 'Dávky bez velikosti: $count';
  }

  @override
  String get penReadUnknownBody =>
      'Pero zaznamenalo čas dávky, ale ne počet jednotek. Tyto dávky se NEpočítají do IOB — doplňte jednotky, pokud je znáte. Dávku neopakujte, změřte glykémii.';

  @override
  String penReadUnknownItem(String time) {
    return 'Dávka $time — velikost neznámá';
  }

  @override
  String get penReadUnknownFill => 'Doplnit';

  @override
  String get penReadUnknownDismiss => 'Nebyla to dávka';

  @override
  String penReadUnknownOld(int count) {
    return 'Starší záznamy bez velikosti (víc než 14 dní): $count — nepřeneseny.';
  }

  @override
  String get penReadNoKnownSizeDoses => 'Žádné nové dávky se známou velikostí';

  @override
  String penReadIobUnknownWarning(int hours) {
    return 'V posledních $hours h je dávka neznámé velikosti — IOB může být vyšší.';
  }

  @override
  String get penReadUnknownSectionTitle => 'Dávky neznámé velikosti';

  @override
  String get penReadModelLabel => 'Model pera';

  @override
  String get penReadModelUnknown => 'Nevím';

  @override
  String get penReadEchoPlusTileDesc =>
      'NFC chytré pero s pamětí dávek (krok 0,5 U)';

  @override
  String get penReadAutoPrimeUndoAll => 'Vrátit celé načtení';

  @override
  String penReadAutoPrimeWizardMarked(int count) {
    return 'Automaticky označeno jako prostřik: $count';
  }

  @override
  String get penReadAutoPrimeWizardUndone =>
      'Označení prostřiků z tohoto načtení bylo vráceno — záznamy se počítají jako dávky.';

  @override
  String get penReadAutoPrimeWizardHint =>
      'Pravidlo platí i pro toto první načtení. Každé označení půjde vrátit.';

  @override
  String get t1aRegisterInviteCodeTooLong =>
      'Zvací kód má obvykle 16 znaků — vložte jen samotný kód.';

  @override
  String get t1aCgmConsentTitle => 'Souhlas s propojením senzoru';

  @override
  String get t1aCgmConsentWhy =>
      'Glykémie ze senzoru stahujeme z cloudu výrobce (Dexcom Share nebo LibreLinkUp) — to je služba třetí strany. Abychom se k ní mohli připojit, potřebujeme váš výslovný souhlas s propojením se službami třetích stran.';

  @override
  String get t1aCgmConsentWithout =>
      'Bez souhlasu můžete v průvodci pokračovat, senzor se ale teď nepřipojí a glykémie ze senzoru (a s nimi ani upozornění na nízkou glykémii) do aplikace chodit nebudou. Souhlas můžete udělit i později v Nastavení → Souhlasy a soukromí dat.';

  @override
  String get t1aCgmConsentShowText => 'Celé znění souhlasu';

  @override
  String get t1aCgmConsentCheckbox =>
      'Souhlasím s propojením se službami třetích stran';

  @override
  String get t1aCgmConsentGranted =>
      'Souhlas s propojením je udělený — senzor můžete připojit.';

  @override
  String get t1aCgmConsentLoadFailed =>
      'Znění souhlasu se nepodařilo načíst. Zkontrolujte připojení k internetu a zkuste to znovu. V průvodci můžete i tak pokračovat.';

  @override
  String get t1aCgmConsentRetry => 'Zkusit znovu';

  @override
  String get t1aCgmConsentSaveFailed =>
      'Souhlas se nepodařilo uložit. Zkontrolujte připojení a zkuste to prosím znovu.';

  @override
  String get t1aSupplyStockInsulinQuestion =>
      'Kolik náplní (nebo jednorázových per) máte doma navíc — kromě té, kterou máte právě v peru?';

  @override
  String get t1aSupplyStockInsulinQuantity =>
      'Náplně / pera navíc (bez té v peru)';

  @override
  String get t1aChartSmoothingInfoTitle => 'Vyhlazeno / Surová data';

  @override
  String get t1aChartSmoothingInfoBody =>
      'Vyhlazeno: křivka v grafu je jen pro oko uhlazená váženým klouzavým průměrem sousedních měření. Nejnovější a nejstarší bod se neposouvají.\n\nSurová data: každé měření tak, jak přišlo ze senzoru.\n\nAktuální hodnota nahoře, uložená data, statistiky i upozornění pracují vždy s naměřenými hodnotami — vyhlazení mění jen vzhled křivky. Přepnout jde v Nastavení → Vyhlazovat CGM křivku.';

  @override
  String t1fAccentSubtitle(String name) {
    return 'Barva zvýraznění: $name';
  }

  @override
  String get t1fAccentSheetTitle => 'Barva zvýraznění';

  @override
  String get t1fAccentSheetNote =>
      'Mění tlačítka, přepínače a zvýraznění. Barvy glykémie, alarmů a varování zůstávají vždy stejné.';

  @override
  String get t1fAccentCopper => 'Měděná (výchozí)';

  @override
  String get t1fAccentLavender => 'Levandulová';

  @override
  String get t1fAccentBlue => 'Modrá';

  @override
  String get t1fAccentTeal => 'Tyrkysová';

  @override
  String get t1fAccentRose => 'Růžová';

  @override
  String get t2aDashEditTitle => 'Upravit přehled';

  @override
  String get t2aDashEditFixedTitle => 'Vždy nahoře';

  @override
  String get t2aDashEditFixedBody =>
      'Tyto části nejde skrýt ani přesunout: aktuální glykémie (včetně upozornění u ní), léčba hypoglykémie, pruh „aplikace neběží naplno“ a upozornění na možnou nemoc.';

  @override
  String get t2aDashEditCardsTitle => 'Karty — pořadí změníte tažením za ☰';

  @override
  String get t2aDashEditHidden => 'Skryto';

  @override
  String get t2aDashEditWarningNote => 'Při varování se ukáže i skrytá';

  @override
  String get t2aDashEditReset => 'Obnovit výchozí';

  @override
  String get t2aDashEditResetDone => 'Přehled je zase ve výchozím stavu.';

  @override
  String get t2aDashEditDragHandle => 'Přesunout kartu';

  @override
  String get t2aDashCardIob => 'Aktivní inzulín (IOB)';

  @override
  String get t2aDashCardCartridge => 'Inzulín v náplni pera';

  @override
  String get t2aDashCardSensor => 'Životnost senzoru';

  @override
  String get t2aDashCardSupplies => 'Docházející zásoby';

  @override
  String get t2aDashCardGarmin => 'Garmin hodinky';

  @override
  String get t2aDashCardOura => 'Oura — připravenost';

  @override
  String get t2aDashCardMorningStrain => 'Ranní zátěž';

  @override
  String get t2aDashCardTir => 'Čas v cílovém rozmezí (TIR)';

  @override
  String get t2aDashCardAppointment => 'Příští kontrola u lékaře';

  @override
  String get t2aDashCardRecent => 'Poslední záznamy';

  @override
  String t2aDashFooterHidden(int count) {
    return 'Skryté karty: $count · Upravit';
  }

  @override
  String get t2aDashHiddenShownWarning =>
      'Skrytá karta — ukazuje se kvůli varování';

  @override
  String get t2aGarminTitle => 'Garmin hodinky';

  @override
  String get t2aGarminSlotsTitle => 'Garmin karta — 4 hodnoty';

  @override
  String get t2aGarminSlotsHint =>
      'Vyberte, které 4 hodnoty z hodinek chcete vidět na přehledu. Když hodinky hodnotu neposlaly, ukáže se „—“.';

  @override
  String t2aGarminSlotLabel(int n) {
    return 'Místo $n';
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
    return 'před $ago';
  }

  @override
  String t2aGarminNoDataFor(String ago) {
    return '⚠ hodinky neposlaly data $ago (nejsou na ruce?)';
  }

  @override
  String get t2aGarminYesterday => 'včera';

  @override
  String get t2aGarminMetricHeartRate => 'TF (tep)';

  @override
  String get t2aGarminMetricBodyBattery => 'Body Battery (energie těla)';

  @override
  String get t2aGarminMetricStress => 'Stres';

  @override
  String get t2aGarminMetricSteps => 'Kroky';

  @override
  String get t2aGarminMetricRestingHr => 'Klidový tep (průměr 7 dní)';

  @override
  String get t2aGarminMetricCalories => 'Kalorie';

  @override
  String get t2aGarminMetricFloors => 'Patra';

  @override
  String get t2aGarminMetricActiveMinutes => 'Aktivní minuty';

  @override
  String get t2aGarminMetricRespiration => 'Dech';

  @override
  String get t2aGarminMetricSpo2 => 'SpO₂';

  @override
  String get t2aGarminMetricDistance => 'Vzdálenost';

  @override
  String get t2aGarminStressCalm => 'Klidný';

  @override
  String get t2aGarminStressLow => 'Nízký';

  @override
  String get t2aGarminStressMedium => 'Střední';

  @override
  String get t2aGarminStressHigh => 'Vysoký';

  @override
  String get t2aSettingsEditDashboard => 'Upravit přehled';

  @override
  String get t2aSettingsEditDashboardSub =>
      'Pořadí a skrývání karet, hodnoty z hodinek Garmin';

  @override
  String get t2cMenuImportAi => 'Import z AI';

  @override
  String get t2cMenuExport => 'Exportovat katalog';

  @override
  String get t2cNutritionSectionTitle => 'Výživa (volitelné)';

  @override
  String get t2cNutritionSectionHint =>
      'Hodnoty na výchozí porci. Prázdné pole = nevím. Do výpočtu dávky se nepočítají.';

  @override
  String get t2cKcalLabel => 'Energie (kcal)';

  @override
  String get t2cProteinLabel => 'Bílkoviny (g)';

  @override
  String get t2cFatLabel => 'Tuky (g)';

  @override
  String get t2cFiberLabel => 'Vláknina (g)';

  @override
  String get t2cPortionGramsLabel => 'Hmotnost porce (g)';

  @override
  String t2cNutritionMaxError(String max) {
    return 'Nejvýš $max';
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
  String get t2cImportTitle => 'Import katalogu z AI';

  @override
  String get t2cImportIntro =>
      'Katalog jídel si můžete nechat připravit umělou inteligencí (např. ChatGPT) mimo aplikaci. 1) Zkopírujte prompt a vložte ho do AI spolu se seznamem svých jídel. 2) Odpověď AI uložte jako soubor .json, nebo ji rovnou zkopírujte. 3) Vyberte soubor nebo vložte text ze schránky — aplikace ho zkontroluje a ukáže náhled. Nic se neuloží, dokud import nepotvrdíte.';

  @override
  String get t2cImportWarning =>
      '⚠️ Sacharidy z importu se použijí v návrhu dávky jako u každého jiného jídla z katalogu — hodnoty v náhledu proto zkontrolujte. Fotky se neimportují.';

  @override
  String get t2cImportCopyPrompt => 'Zkopírovat prompt';

  @override
  String get t2cImportPromptCopied =>
      'Prompt je ve schránce — vložte ho do AI a doplňte svá jídla.';

  @override
  String get t2cImportShareSample => 'Sdílet vzorový soubor';

  @override
  String get t2cSampleSubject => 'GlucoBite — vzorový soubor katalogu jídel';

  @override
  String get t2cImportPickFile => 'Vybrat soubor (.json)';

  @override
  String get t2cImportPaste => 'Vložit ze schránky';

  @override
  String get t2cImportClipboardEmpty => 'Ve schránce není žádný text.';

  @override
  String get t2cImportPickerUnavailable =>
      'Výběr souboru v této verzi aplikace nejde. Otevřete soubor, zkopírujte jeho obsah a použijte „Vložit ze schránky“.';

  @override
  String get t2cImportReadError => 'Soubor se nepodařilo přečíst.';

  @override
  String get t2cImportNotJson => 'Vyberte soubor s příponou .json.';

  @override
  String get t2cImportOfflineError =>
      'Bez připojení k internetu import nejde. Nic se nezměnilo — zkuste to, až budete online.';

  @override
  String get t2cFileErrJson =>
      'Text není platný JSON. Zkontrolujte, že obsahuje jen JSON bez textu okolo.';

  @override
  String get t2cFileErrFormat =>
      'Soubor nemá formát katalogu GlucoBite (chybí „format“: „glucobite-meal-catalog“ nebo seznam „items“).';

  @override
  String t2cFileErrUnknownField(String field) {
    return 'Soubor obsahuje neznámé pole „$field“.';
  }

  @override
  String get t2cFileErrVersion =>
      'Nepodporovaná verze formátu (aplikace umí jen verzi 1).';

  @override
  String t2cFileErrTooMany(String count) {
    return 'Soubor má $count položek, najednou jde nejvýš 500.';
  }

  @override
  String get t2cFileErrTooLarge => 'Soubor je příliš velký (nejvýš 1 MiB).';

  @override
  String get t2cFileErrRateLimited =>
      'Příliš mnoho importů za sebou. Zkuste to za 10 minut.';

  @override
  String get t2cFileErrServerOld =>
      'Server import zatím neumí (čeká na aktualizaci serveru). Nic se nezměnilo.';

  @override
  String get t2cFileErrServer =>
      'Server teď požadavek nezpracoval. Nic se nezměnilo — zkuste to později.';

  @override
  String get t2cPreviewTitle => 'Náhled importu';

  @override
  String t2cPreviewCounts(String total, String selected) {
    return 'Položek v souboru: $total · vybráno: $selected';
  }

  @override
  String t2cPreviewDuplicate(String name) {
    return 'V katalogu už je „$name“ — výchozí je přeskočit. Zaškrtnutím doplníte jen prázdná pole.';
  }

  @override
  String t2cPreviewRejected(String reason) {
    return 'Odmítnuto: $reason';
  }

  @override
  String t2cPreviewImportButton(String count) {
    return 'Importovat vybrané ($count)';
  }

  @override
  String get t2cPreviewCancel => 'Zpět';

  @override
  String get t2cWarnMacrosOverGrams =>
      'Živiny dohromady váží víc než celá porce — zkontrolujte.';

  @override
  String get t2cWarnCarbsNearlyAll =>
      'Sacharidy tvoří skoro celou porci — sedí to?';

  @override
  String get t2cWarnKcalMismatch =>
      'Kalorie nesedí se živinami (rozdíl přes 25 %) — zkontrolujte.';

  @override
  String get t2cWarnNoGrams =>
      'Porce v kusech bez hmotnosti v gramech — hodnoty nejde ověřit.';

  @override
  String get t2cWarnNoCarbs =>
      'Chybí sacharidy — u tohoto jídla nepůjde spočítat dávku z gramů.';

  @override
  String get t2cReasonItemInvalid => 'položka není objekt';

  @override
  String t2cReasonUnknownField(String field) {
    return 'neznámé pole „$field“';
  }

  @override
  String t2cReasonMissingField(String field) {
    return 'chybí povinné pole „$field“';
  }

  @override
  String get t2cReasonNameInvalid => 'název není text';

  @override
  String get t2cReasonNameLength => 'název musí mít 2–120 znaků';

  @override
  String get t2cReasonNameForbidden =>
      'název obsahuje zakázané znaky (HTML, odkaz nebo neviditelné znaky)';

  @override
  String get t2cReasonUnit => 'jednotka musí být g, ml, ks nebo porce';

  @override
  String t2cReasonNumber(String field) {
    return 'pole „$field“ musí být číslo nebo null (ne text)';
  }

  @override
  String t2cReasonRange(String field) {
    return 'pole „$field“ je mimo povolený rozsah';
  }

  @override
  String t2cReasonExceeds(String field) {
    return '„$field“ je víc, než kolik váží celá porce';
  }

  @override
  String get t2cReasonMacrosExceed =>
      'sacharidy, bílkoviny a tuky dohromady váží víc než porce';

  @override
  String get t2cReasonGramsMismatch =>
      'u jednotky g musí hmotnost porce odpovídat velikosti porce';

  @override
  String t2cReasonDupFile(String number) {
    return 'stejný název už je v souboru (položka č. $number)';
  }

  @override
  String get t2cReasonDupExisting => 'už je v katalogu';

  @override
  String get t2cReasonDupUnsynced =>
      'stejné jídlo v telefonu ještě čeká na synchronizaci — importujte až po ní';

  @override
  String get t2cReasonNothingToFill =>
      'existující položka nemá prázdná pole k doplnění';

  @override
  String get t2cReasonFillPortion =>
      'porce v katalogu je jiná — hodnoty nejde doplnit';

  @override
  String get t2cReasonCarbsLimit =>
      'sacharidy překračují váš bezpečnostní strop';

  @override
  String get t2cReasonGeneric => 'položku nešlo zpracovat';

  @override
  String get t2cServerCheckTitle => 'Kontrola serverem';

  @override
  String t2cServerCheckBody(String count) {
    return 'Server by $count z vybraných položek nepřijal (seznam níže). Importovat ostatní?';
  }

  @override
  String get t2cServerCheckContinue => 'Importovat ostatní';

  @override
  String get t2cServerNothing =>
      'Server by žádnou z vybraných položek nepřijal — nic se neimportovalo.';

  @override
  String get t2cImportChecking => 'Kontroluji na serveru…';

  @override
  String get t2cImportRunning => 'Importuji…';

  @override
  String get t2cSummaryTitle => 'Výsledek importu';

  @override
  String t2cSummaryCounts(
      String created, String filled, String skipped, String rejected) {
    return 'Vytvořeno $created · doplněno $filled · přeskočeno $skipped · odmítnuto $rejected';
  }

  @override
  String get t2cSummarySyncNote =>
      'Nová jídla se v katalogu objeví po synchronizaci (spustila se sama) a ponesou značku „z importu“.';

  @override
  String get t2cSummaryDone => 'Hotovo';

  @override
  String get t2cStatusCreated => 'vytvořeno';

  @override
  String t2cStatusFilled(String fields) {
    return 'doplněno: $fields';
  }

  @override
  String get t2cStatusSkipped => 'přeskočeno';

  @override
  String get t2cStatusNotSelected => 'přeskočeno (nevybráno)';

  @override
  String get t2cStatusRejected => 'odmítnuto';

  @override
  String get t2cStatusUnknown => '❔ nevíme — server k položce nic nevrátil';

  @override
  String get t2cImportUncertain =>
      'Spojení se přerušilo a nevíme, jestli import proběhl. Po synchronizaci zkontrolujte katalog. Opakovaný import už vytvořené položky přeskočí jako duplicity.';

  @override
  String get t2cExportRunning => 'Exportuji katalog…';

  @override
  String t2cExportError(String reason) {
    return 'Export se nepovedl: $reason';
  }

  @override
  String get t2cExportOffline => 'Bez připojení k internetu export nejde.';

  @override
  String get t2cExportSubject => 'GlucoBite — katalog jídel';

  @override
  String get t2cStatsDay => 'Den';

  @override
  String get t2cDayPrev => 'Předchozí den';

  @override
  String get t2cDayNext => 'Další den';

  @override
  String get t2cDayToday => 'Dnes';

  @override
  String get t2cDayYesterday => 'Včera';

  @override
  String get t2cDayOtherStatsNote =>
      'Ostatní statistiky se počítají za delší období — najdete je v rozsahu Týden, Měsíc nebo 3 měsíce.';

  @override
  String get t2cNutritionCardTitle => 'Výživa';

  @override
  String get t2cNutritionNoMeals => 'V tento den není zapsané žádné jídlo.';

  @override
  String t2cNutritionIncomplete(String total, String known) {
    return 'Z $total jídel má údaje $known.';
  }

  @override
  String t2cNutritionAtLeast(String value) {
    return 'nejméně $value';
  }

  @override
  String t2cNutritionMissingFor(String count) {
    return '$count bez údaje';
  }

  @override
  String get t2cNutritionUnknown => 'nevím';

  @override
  String get t2cNutritionLocalSource =>
      'Spočítáno z telefonu (server teď nebyl k dispozici nebo ještě nemá všechna jídla).';

  @override
  String get t2cNutritionNotInDose =>
      'Jen pro přehled — do výpočtu dávky se nepočítá.';

  @override
  String get t2cNutritionLoadFailed =>
      'Výživu za tento den se nepodařilo načíst.';

  @override
  String get t2cNutrientKcal => 'Energie';

  @override
  String get t2cNutrientCarbs => 'Sacharidy';

  @override
  String get t2cNutrientProtein => 'Bílkoviny';

  @override
  String get t2cNutrientFat => 'Tuky';

  @override
  String get t2cNutrientFiber => 'Vláknina';

  @override
  String get b7SettingsInsulinSection => 'Inzulín a pera';

  @override
  String get b7ShowPrimeTitle => 'Zobrazovat prostřik pera';

  @override
  String get b7ShowPrimeSubtitle =>
      'Test průtoku před dávkou. Vypnuto: v Deníku a v Posledních záznamech je místo prostřiků jen šedý řádek „N prostřiků skryto“. Do zásob se počítá dál, do IOB ne.';

  @override
  String b7PrimesHidden(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count prostřiků skryto',
      few: '$count prostřiky skryty',
      one: '$count prostřik skrytý',
    );
    return '$_temp0';
  }

  @override
  String get b7PrimesShow => 'zobrazit';

  @override
  String get b7DayPickTooltip => 'Vybrat den v kalendáři';

  @override
  String get b7DayPickHelp => 'Vyberte den';

  @override
  String get b8FoodSourceBls => 'Obecná tabulka (BLS)';

  @override
  String get b8FoodBlsAverageNote =>
      'Průměrná hodnota z obecné tabulky, ne z obalu výrobku. Ověřte ji podle své porce, etikety nebo receptu.';

  @override
  String get b8FoodConfBlsTable => 'Tabulkové';

  @override
  String get b8FoodConfBlsRecipe => 'Průměr (recept)';

  @override
  String get b8FoodAttributionBls =>
      'Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut (blsdb.de) — licence CC BY 4.0 (creativecommons.org/licenses/by/4.0), upraveno, přeloženo';

  @override
  String get upozorneniKorekceSekce => 'Korekce';

  @override
  String get upozorneniKorekceNastaveni => 'Upozornění při korekci';

  @override
  String get upozorneniKorekceNastaveniPopis =>
      'Na hlavní obrazovce a u návrhu dávky upozorní, když korekce teď častěji končí hypem: krátce po jídle, při klesající glykémii nebo když ještě působí inzulin. Jen text v appce — žádné upozornění, dávku nemění.';

  @override
  String get upozorneniKorekceNadpis => 'Než si dáte korekci';

  @override
  String upozorneniKorekceN1(String cas) {
    return '🍽️ Inzulin k jídlu ještě působí (jídlo v $cas). Korekce teď častěji končí hypem — zvažte, jestli počkat.';
  }

  @override
  String get upozorneniKorekceN2 =>
      '📉 Glykémie klesá. S korekcí počkejte, až se pokles zastaví.';

  @override
  String upozorneniKorekceN3(String iob) {
    return '💉 Ještě vám působí $iob U inzulinu. Korekce se k němu přičte — započítejte ho.';
  }

  @override
  String get pizzaDotazNadpis => 'Byla to pizza dávka?';

  @override
  String pizzaDotazText(
      String davka, String cas, String jidlo, String casJidla) {
    return 'Dávka $davka U v $cas — byla to pizza dávka k jídlu $jidlo ($casJidla)?';
  }

  @override
  String get pizzaDotazAno => 'Ano, pizza dávka';

  @override
  String get pizzaDotazNe => 'Ne, korekce';

  @override
  String get pizzaDotazPozdeji => 'Teď ne';

  @override
  String get pizzaDotazUlozeno =>
      'Uloženo. Odpověď jde změnit v detailu dávky.';

  @override
  String get pizzaDotazChyba =>
      'Nepovedlo se uložit — zkuste to později v detailu dávky.';

  @override
  String get pizzaLabelDetail => 'Pizza dávka?';

  @override
  String get pizzaLabelNeoznaceno => 'Neoznačeno';

  @override
  String get pizzaLabelBezServeru =>
      'Odpověď půjde nastavit po synchronizaci dávky.';

  @override
  String get penKrokLabel => 'Krok pera (pro „Na pero“)';

  @override
  String get penKrokPopis =>
      'Kolik jednotek pero přidá jedním cvaknutím: NovoPen 6 = 1 U, Echo Plus = 0,5 U. Jen pro řádek „Na pero“ u návrhu dávky — výpočet dávky nemění.';

  @override
  String get korekceTlacitko => 'Korekce';

  @override
  String get korekceTlacitkoPopis => 'Spočítat korekci bez jídla';

  @override
  String get upozorneniKorekceSkryt =>
      'Skrýt tuto radu (vrátí se při nové situaci)';

  @override
  String get korekceNadpis => 'Korekce bez jídla';

  @override
  String korekceGlykemieCil(String cgm, String cil) {
    return 'Glykémie $cgm → korekční cíl $cil';
  }

  @override
  String get korekceSlovoKorekce => 'korekce';

  @override
  String get korekceSlovoAktivni => 'aktivní';

  @override
  String get korekceSlovoTrend => 'trend';

  @override
  String get korekceSlovoStropAktivni => 'strop aktivního inzulinu';

  @override
  String korekceSlovoStropAbs(String cap) {
    return 'strop $cap U';
  }

  @override
  String korekceZmirnena(String bez, String ted) {
    return 'Glykémie klesá — korekce zmírněná z $bez na $ted U.';
  }

  @override
  String korekcePrijmout(String davka) {
    return 'Dám si $davka U';
  }

  @override
  String get korekcePrijmoutPopis =>
      'Uloží návrh a zavře se. Dávku z pera, kterou si píchnete do 10 minut, appka přiřadí k téhle korekci; bez pera ji zapište ručně. Kolik si opravdu dáte, rozhodujete vy.';

  @override
  String get korekceZapamatovano =>
      'Zapamatováno — dávku z pera do 10 minut přiřadím k téhle korekci. Bez pera ji zapište ručně.';

  @override
  String korekceDavkaPrirazena(String davka, String cas) {
    return 'Dávka $davka U ($cas) přiřazena ke korekci.';
  }

  @override
  String korekceDavkaNenalezena(String cas) {
    return 'Ke korekci z $cas se v peru nenašla dávka do 10 minut — zůstává bez přiřazené dávky. Pokud jste si ji dali jinak, zapište ji ručně.';
  }

  @override
  String get korekceZavrit => 'Zavřít';

  @override
  String get korekceZnovu => 'Spočítat znovu';

  @override
  String get korekceZadatGlykemii => 'Zadat glykémii ručně';

  @override
  String get korekceNevimCgm =>
      '❔ Nevím — glykémie ze senzoru není čerstvá. Změřte glykémii glukometrem a zkuste to znovu.';

  @override
  String get korekceNevimIob =>
      '❔ Nevím — možná nesynchronizovaná dávka. Počkejte na synchronizaci dávek a zkuste to znovu.';

  @override
  String korekceHypo(String gramy) {
    return '🛑 Glykémie pod 3,9 — žádný inzulin. Nejdřív ošetřete hypo (asi $gramy g rychlých sacharidů).';
  }

  @override
  String korekceKonflikt(String cgm, String glukometr) {
    return 'Senzor ukazuje $cgm, glukometr $glukometr. Ze které hodnoty mám počítat?';
  }

  @override
  String get korekceZeSenzoru => 'Ze senzoru';

  @override
  String get korekceZGlukometru => 'Z glukometru';

  @override
  String get korekceStropUkazat => 'Ukázat spočtenou dávku (bez stropu)';

  @override
  String get korekceStropSchovat => 'Schovat spočtenou dávku';

  @override
  String get korekceTrendChybi => 'Počítáno z glukometru — trend chybí.';

  @override
  String get iobParametryNenactene =>
      'Parametry aktivního inzulinu nejsou načtené ze serveru — počítá se s dřívějšími hodnotami.';

  @override
  String get iobNastaveniTitulek => 'Aktivní inzulin (pokročilé)';

  @override
  String get iobNastaveniDlazdicePopis =>
      'Doba působení a vrchol účinku inzulinu';

  @override
  String get iobNastaveniBfu =>
      'Aktivní inzulin = kolik inzulinu z předchozích dávek ještě působí. Appka ho odečítá od další dávky, abyste nepíchali ‚dávku na dávku\'.\n• Doba působení — jak dlouho appka počítá, že dávka ještě působí. Delší = appka je opatrnější a po nedávné dávce navrhne menší korekci. Kratší = appka dřív dovolí další dávku, riziko hypa je vyšší.\n• Vrchol účinku — kdy inzulin působí nejvíc. Pozdější vrchol = appka v prvních hodinách počítá víc aktivního inzulinu.\nNevíte si rady? Nechte výchozí hodnoty a změnu proberete s lékařem.';

  @override
  String get iobNastaveniTypInzulinu => 'Typ inzulinu v peru';

  @override
  String get iobNastaveniVolbaLoop => 'Výchozí (6 h)';

  @override
  String get iobNastaveniVolbaAaps => 'Kratší (5 h)';

  @override
  String get iobNastaveniVolbaVlastni => 'Vlastní';

  @override
  String get iobNastaveniVolbaPrevzato => 'Vlastní (převzato z dřívější verze)';

  @override
  String get iobNastaveniPredvolbaProVsechny =>
      'Předvolba se použije pro všechny typy rychlého inzulinu.';

  @override
  String get iobNastaveniVlastniJenTento =>
      'Vlastní hodnoty se uloží jen pro vybraný typ inzulinu.';

  @override
  String iobNastaveniTed(String doba, String vrchol) {
    return 'Teď: doba působení $doba, vrchol $vrchol min';
  }

  @override
  String iobNastaveniDoba(String doba) {
    return 'Doba působení: $doba';
  }

  @override
  String iobNastaveniVrchol(String vrchol) {
    return 'Vrchol účinku: $vrchol min';
  }

  @override
  String iobNastaveniPriklad(String x, String y) {
    return 'Když si teď píchnete 4 U, appka bude za 2 h počítat s $x U a za 3 h s $y U aktivního inzulinu.';
  }

  @override
  String get iobNastaveniVarovaniPod5h =>
      '⚠️ Kratší než 5 h. Běžně se používá nejméně 5 h. Appka pak počítá méně aktivního inzulinu a po korekcích je vyšší riziko hypa.';

  @override
  String get iobNastaveniUlozit => 'Uložit';

  @override
  String get iobNastaveniVratitVychozi => 'Vrátit výchozí (6 h)';

  @override
  String get iobNastaveniDialogTitulek => 'Změnit aktivní inzulin?';

  @override
  String iobNastaveniDialogZmena(String subtyp, String pred, String po) {
    return '$subtyp: $pred → $po';
  }

  @override
  String iobNastaveniDialogPriklad(
      String pred2, String po2, String pred3, String po3) {
    return 'Když si píchnete 4 U, appka bude počítat aktivní inzulin za 2 h: $pred2 U → $po2 U, za 3 h: $pred3 U → $po3 U.';
  }

  @override
  String get iobNastaveniDialogPlatnost =>
      'Nové hodnoty platí od uložení. Dřívější výpočty se nepřepočítávají.';

  @override
  String get iobNastaveniDialogPotvrdit => 'Uložit změnu';

  @override
  String get iobNastaveniZrusit => 'Zrušit';

  @override
  String get iobNastaveniUlozeno => 'Uloženo.';

  @override
  String get iobNastaveniBezZmeny => 'Nic se nezměnilo.';

  @override
  String get iobNastaveniOffline =>
      'Neuloženo — server není dostupný. Zkuste to znovu, až budete online.';

  @override
  String iobNastaveniOdmitnuto(String zprava) {
    return 'Neuloženo: $zprava';
  }

  @override
  String get iobNastaveniChybaNacteni =>
      'Nastavení se nepodařilo načíst ze serveru, a proto ho teď nejde měnit. Zkuste to znovu, až budete online.';

  @override
  String get iobNastaveniZkusitZnovu => 'Zkusit znovu';

  @override
  String get iobChybaNeznamySubtyp => 'Neznámý typ inzulinu.';

  @override
  String get iobChybaDiaMimoMeze => 'Doba působení musí být 4–9 h.';

  @override
  String get iobChybaDiaKrok => 'Doba působení se nastavuje po 15 min.';

  @override
  String iobChybaPeakMimoMeze(String od, String az) {
    return 'Vrchol účinku musí být $od–$az min.';
  }

  @override
  String get iobChybaPeakKrok => 'Vrchol účinku se nastavuje po 5 min.';

  @override
  String iobChybaPeakNadPolovinou(String max) {
    return 'Vrchol účinku musí být nejvýš polovina doby působení minus 5 min (teď nejvýš $max min).';
  }

  @override
  String get recoveryLowBanner =>
      'Dnes nižší recovery (HRV/readiness) než obvykle — častěji se koukněte na glykémii. (Aplikace dávku nemění.)';

  @override
  String get recordHistoryFilterManualGlucose => '🧪 Ruční glykémie';

  @override
  String get recordHistoryManualGlucoseLabel => 'ruční měření';

  @override
  String get recordHistoryManualGlucoseSynced =>
      'Záznam je odeslaný na server.';

  @override
  String get recordHistoryManualGlucosePending =>
      'Záznam je uložený v telefonu a čeká na odeslání na server.';

  @override
  String get recordHistoryManualGlucoseRejected =>
      'Server hodnotu odmítl — záznam zůstává jen v telefonu.';

  @override
  String get recordHistoryManualGlucoseSyncUnknown =>
      'Stav odeslání na server nevíme.';

  @override
  String get statsTirBelowTarget => 'Pod cílem';

  @override
  String sensorStatusDayMonth(int day, int month) {
    return '$day. $month.';
  }

  @override
  String get manualGlucoseWhenMeasured => 'Kdy jste měřili?';

  @override
  String get manualGlucoseAtWhatTime => 'V kolik hodin?';

  @override
  String get manualGlucoseFutureTime =>
      'Tenhle čas je v budoucnosti — měření se ukládá až poté, co proběhne. Vyberte prosím čas, který už nastal.';

  @override
  String manualGlucoseDate(int day, int month, int year) {
    return '$day. $month. $year';
  }

  @override
  String sensorDateTime(int day, int month, int year, String time) {
    return '$day. $month. $year $time';
  }

  @override
  String get statsTirCardTitle => 'Čas v rozmezí';

  @override
  String statsTirBelow39(String percent) {
    return 'z toho pod 3,9: $percent %';
  }

  @override
  String get isfCardSubtitle => 'O kolik klesne glykémie po 1 U inzulinu';

  @override
  String get isfCardMorning => 'Ráno (6–12 h)';

  @override
  String get isfCardAfternoon => 'Odpoledne (12–18 h)';

  @override
  String get isfCardEvening => 'Večer (18–24 h)';

  @override
  String get isfCardNight => 'Noc (0–6 h)';

  @override
  String get isfCardConfidenceHigh => 'vysoká';

  @override
  String get isfCardConfidenceMedium => 'střední';

  @override
  String get isfCardConfidenceLow => 'nízká';

  @override
  String get isfCardNotEnoughData => '— (málo dat)';

  @override
  String get isfCardDisclaimer => '⚕️ Orientační. Konzultujte s lékařem.';

  @override
  String get t2cWarnAiEstimate =>
      'Hodnoty jsou odhad AI — ověřte je podle obalu nebo tabulek, než podle nich budete dávkovat.';

  @override
  String get u5AiBadge => 'AI odhad';

  @override
  String get u5AiBadgeLong => 'Makroživiny odhadnuté nebo nalezené pomocí AI';

  @override
  String get u5AiDetailHint =>
      'Zkontrolujte hodnoty podle obalu nebo tabulek. Po potvrzení nebo úpravě a uložení makroživin označení zmizí.';

  @override
  String get u5ConfirmValues => 'Potvrdit hodnoty';

  @override
  String get u5ConfirmSaveFirst =>
      'Máte neuložené změny — nejdřív je uložte. Uložením upravených makroživin označení AI také zmizí.';

  @override
  String get u5ConfirmValuesTitle => 'Potvrdit hodnoty?';

  @override
  String get u5ConfirmValuesBody =>
      'Zkontrolovali jste makroživiny podle obalu? Po potvrzení zmizí označení „AI odhad“. Hodnoty se nemění.';

  @override
  String get u5ConfirmValuesYes => 'Ano, zkontrolováno';

  @override
  String get u5ConfirmValuesDone => 'Hodnoty potvrzeny';

  @override
  String get u5PreviewAiBanner =>
      'Všechny položky navrhla AI — ověřte je podle obalu.';

  @override
  String get t2cWarnAiSource =>
      'Položku navrhla AI — hodnoty ověřte podle obalu nebo tabulek.';

  @override
  String get u5SettingsSectionTitle => '🤖 ChatGPT — asistent katalogu jídel';

  @override
  String get u5ContinueWithChatgpt => 'Continue with ChatGPT';

  @override
  String get u5SettingsExplain =>
      'Asistent pomáhá jen s vyhledáním a odhadem makroživin potravin pro váš katalog jídel. Požadavky čerpají z vašeho předplatného ChatGPT Plus nebo Pro, GlucoBite za to nic neúčtuje. Do ChatGPT se posílá jen text, který napíšete, a fotka, kterou sami přiložíte (jen jídlo nebo obal); u „Jídla s AI“ navíc názvy jídel z vašeho katalogu (jen názvy), aby AI poznala, co už máte — nikdy glykémie, dávky ani sacharidy z katalogu. Nic se neuloží bez vašeho potvrzení.';

  @override
  String get u5EstimateWarning =>
      'Hodnoty od AI jsou odhad. Před uložením je zkontrolujete; podle neověřených hodnot nedávkujte.';

  @override
  String get u5SignInWaiting => 'Čekám na přihlášení v prohlížeči…';

  @override
  String get u5SignInCancelButton => 'Zrušit přihlášení';

  @override
  String u5SignedInAs(String email) {
    return 'Přihlášený účet: $email';
  }

  @override
  String get u5SignedInNoEmail => 'Přihlášeno k ChatGPT';

  @override
  String u5PlanLabel(String plan) {
    return 'Plán: $plan';
  }

  @override
  String get u5UsingChatgptPlan => 'Používá se plán ChatGPT';

  @override
  String get u5ManageUsage => 'Spravovat využití';

  @override
  String get u5SignOut => 'Odhlásit';

  @override
  String get u5SignOutDone => 'Odhlášeno od ChatGPT.';

  @override
  String get u5RevokeNotConfirmed =>
      'Odhlášeno v telefonu, ale odvolání přístupu se nepodařilo potvrdit. Odpojit ho můžete v ChatGPT → Nastavení.';

  @override
  String get u5ForgetAccount => 'Zapomenout uložený účet';

  @override
  String u5ErrorCode(String code) {
    return 'Kód: $code';
  }

  @override
  String get u5SiwcZrusenoVChatGpt =>
      'Přihlášení jste v ChatGPT odmítli. Nic se nezměnilo.';

  @override
  String get u5SiwcZrusenoVAplikaci => 'Přihlášení jste zrušili.';

  @override
  String get u5SiwcCasovyLimit =>
      'Přihlášení nebylo dokončeno do 5 minut. Zkuste to znovu.';

  @override
  String get u5SiwcProhlizecNejde =>
      'Nepodařilo se otevřít prohlížeč pro přihlášení. Zkontrolujte, že máte v telefonu prohlížeč (např. Chrome).';

  @override
  String get u5SiwcPosluchacNejde =>
      'Telefon nedovolil připravit návrat z přihlášení. Zkuste to znovu, případně restartujte aplikaci.';

  @override
  String get u5SiwcChybiKod =>
      'Přihlášení se vrátilo neúplné (chybí kód). Zkuste to znovu.';

  @override
  String get u5SiwcChybiClientId =>
      'ChatGPT při první registraci nevrátil identifikátor aplikace. Zkuste to znovu.';

  @override
  String get u5SiwcJinyClientId =>
      'Přihlášení se vrátilo pro jinou registraci aplikace. Zkuste to znovu.';

  @override
  String get u5SiwcChybaOpenAi => 'ChatGPT přihlášení odmítl.';

  @override
  String get u5SiwcVymenaKoduOdmitnuta =>
      'ChatGPT nepřijal dokončení přihlášení. Zkuste to znovu.';

  @override
  String get u5SiwcSit =>
      'Bez připojení k ChatGPT. Zkontrolujte internet a zkuste to znovu.';

  @override
  String get u5SiwcServerOpenAi =>
      'Služba ChatGPT teď neodpovídá. Zkuste to za chvíli.';

  @override
  String get u5SiwcNeplatnyIdToken =>
      'Přihlášení neprošlo bezpečnostní kontrolou, proto nebylo přijato. Zkontrolujte datum a čas v telefonu a zkuste to znovu.';

  @override
  String get u5SiwcJinyUcet =>
      'Přihlásil se jiný účet ChatGPT, než který je v telefonu uložený. Chcete-li přejít na nový účet, nejdřív uložený účet zapomeňte.';

  @override
  String get u5SiwcRelaceVyprsela =>
      'Přihlášení k ChatGPT už neplatí (vypršelo nebo bylo odvoláno). Přihlaste se znovu.';

  @override
  String get u5SiwcChybaKonfigurace =>
      'Chyba nastavení aplikace u ChatGPT. Nahlaste ji prosím.';

  @override
  String get u5SiwcUlozisteNecitelne =>
      'Uložené přihlášení k ChatGPT nešlo v telefonu přečíst (např. po obnově zálohy), proto bylo smazáno. Přihlaste se znovu.';

  @override
  String get u5SiwcNeprihlaseno => 'Nejste přihlášeni k ChatGPT.';

  @override
  String get u5SiwcChybiOpravneni =>
      'Při přihlášení nebylo povoleno čerpání plánu ChatGPT. Asistent je proto vypnutý — přihlaste se znovu a čerpání povolte.';

  @override
  String get u5SiwcNeocekavanaOdpoved =>
      'Odpověď ChatGPT při přihlášení nešla přečíst. Zkuste to znovu.';

  @override
  String get u5WelcomeTitle => 'Asistent používá váš plán ChatGPT';

  @override
  String get u5WelcomeBody =>
      'Každý dotaz na asistenta čerpá z limitu vašeho předplatného ChatGPT (Plus nebo Pro). Využití můžete sledovat a spravovat v ChatGPT → Nastavení → Využití. Do ChatGPT se posílá jen text, který napíšete, a fotka, kterou sami přiložíte (jen jídlo nebo obal); u „Jídla s AI“ navíc názvy jídel z vašeho katalogu (jen názvy), aby AI poznala, co už máte — nikdy glykémie, dávky ani sacharidy z katalogu. Hodnoty od AI jsou odhad — před uložením do katalogu je zkontrolujete.';

  @override
  String get u5WelcomeOk => 'Rozumím';

  @override
  String get u5AskChatgptButton => '🤖 Zeptat se ChatGPT';

  @override
  String get u5AssistantTitle => '🤖 Asistent';

  @override
  String get u5AssistantIntro =>
      'Napište, co chcete přidat do katalogu, nebo přiložte fotku nutriční tabulky z obalu či jídla na talíři. Asistent najde nebo odhadne makroživiny a vy je před uložením zkontrolujete. Posílá se jen text, který napíšete, a fotka, kterou sami přiložíte.';

  @override
  String get u5AssistantInputLabel => 'Co chcete přidat do katalogu?';

  @override
  String get u5AssistantInputHint =>
      'např. Snickers, rohlík, 200 g kuřecích prsou';

  @override
  String get u5AssistantNoHealthData =>
      'Neposílejte glykémie ani dávky — asistent je nepotřebuje.';

  @override
  String get u5AssistantSend => 'Odeslat';

  @override
  String get u5AssistantStop => 'Zastavit';

  @override
  String get u5AssistantThinking => 'ChatGPT odpovídá…';

  @override
  String get u5AssistantYou => 'Vy';

  @override
  String get u5AssistantNeedsSignIn =>
      'Asistent potřebuje přihlášení k ChatGPT. Přihlásit se můžete v Nastavení → ChatGPT.';

  @override
  String get u5OpenSettingsSignIn => 'Přihlásit v Nastavení';

  @override
  String get u5SignInAgain => 'Přihlásit znovu';

  @override
  String get u5TryAgain => 'Zkusit znovu';

  @override
  String u5RemainingQueries(int count, int max) {
    return 'Zbývá dotazů: $count z $max (za 24 hodin)';
  }

  @override
  String u5NextQueryIn(String time) {
    return 'Další dotaz půjde za $time.';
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
      other: 'Zkontrolovat $count položek',
      few: 'Zkontrolovat $count položky',
      one: 'Zkontrolovat $count položku',
    );
    return '$_temp0';
  }

  @override
  String u5TooManyItems(int total, int shown) {
    return 'Návrhů od AI: $total, zobrazeno prvních $shown.';
  }

  @override
  String get u5WebSearchUnavailable =>
      'Hledání na webu není pro váš účet nebo model dostupné — hodnoty jsou z paměti modelu, ověřte je podle obalu.';

  @override
  String u5RequestId(String id) {
    return 'Kód požadavku: $id';
  }

  @override
  String u5SaveToCatalogButton(String count) {
    return 'Uložit do katalogu ($count)';
  }

  @override
  String get u5ErrLimitPlanu =>
      'Došel limit, který ChatGPT pro GlucoBite povoluje (týdenní limit aplikace nebo limit vašeho plánu). Kdy se obnoví, nevíme. Nic se neuložilo.';

  @override
  String get u5ErrNemaNarok =>
      'Váš účet ChatGPT nemá nárok na čerpání plánu v aplikacích (potřeba Plus nebo Pro; firemní účty mohou mít zákaz).';

  @override
  String get u5ErrNedostupne =>
      'ChatGPT teď neumí ověřit váš limit. Zkuste to za chvíli. Nic se neuložilo.';

  @override
  String get u5ErrModelNedostupny =>
      'Vybraný model ChatGPT není pro váš účet dostupný. Při dalším pokusu aplikace vybere jiný.';

  @override
  String get u5ErrNepodporovanaFunkce =>
      'Váš účet ChatGPT tuto funkci asistenta nepodporuje.';

  @override
  String get u5ErrPrihlaseniNeplati =>
      'Přihlášení k ChatGPT už neplatí — přihlaste se znovu.';

  @override
  String get u5ErrNeprihlaseno =>
      'Nejste přihlášeni k ChatGPT. Přihlásit se můžete v Nastavení → ChatGPT.';

  @override
  String get u5ErrChybiOpravneni =>
      'Při přihlášení nebylo povoleno čerpání plánu ChatGPT. Asistent je vypnutý — přihlaste se znovu a čerpání povolte.';

  @override
  String get u5ErrChybaNastaveni =>
      'Chyba nastavení aplikace u ChatGPT. Nahlaste ji prosím (s kódem níže).';

  @override
  String get u5ErrOdmitnuto =>
      'ChatGPT požadavek odmítl (např. kvůli oblasti nebo pravidlům účtu).';

  @override
  String get u5ErrSit => 'Bez připojení k ChatGPT — nic se neuložilo.';

  @override
  String get u5ErrCasovyLimit =>
      'ChatGPT neodpověděl do 2 minut — nic se neuložilo.';

  @override
  String get u5ErrNedokonceno =>
      'Odpověď ChatGPT nebyla dokončena — nic se neuložilo.';

  @override
  String get u5ErrPreruseno =>
      'Spojení s ChatGPT se přerušilo — nic se neuložilo.';

  @override
  String get u5ErrChybaOpenAi => 'ChatGPT vrátil chybu — nic se neuložilo.';

  @override
  String get u5ErrPrazdnyVysledek =>
      'ChatGPT nic nenavrhl ani nenapsal. Zkuste dotaz napsat jinak.';

  @override
  String get u5ErrNeplatnyVystup =>
      'ChatGPT vrátil data, která nejsou platný katalog — nic se neukáže k uložení. Zkuste to znovu.';

  @override
  String u5ErrMistniLimit(int max) {
    return 'Vyčerpali jste limit aplikace: $max dotazů za 24 hodin.';
  }

  @override
  String get u5ErrZruseno => 'Dotaz jste zastavili — nic se neuložilo.';

  @override
  String get u5ErrBezModelu =>
      'Pro váš účet ChatGPT teď není dostupný žádný vhodný model.';

  @override
  String get u5ErrJinyDotazBezi =>
      'Už běží jiný dotaz. Počkejte na odpověď nebo ho zastavte.';

  @override
  String get u5ErrPrazdnyDotaz => 'Napište, co chcete přidat do katalogu.';

  @override
  String get u5ErrDlouhyDotaz =>
      'Dotaz je moc dlouhý (nejvýš 2000 znaků). Zkraťte ho nebo ho rozdělte.';

  @override
  String get u6PhotoAttach => 'Přiložit fotku';

  @override
  String get u6PhotoSheetTitle => 'Fotka jídla nebo obalu';

  @override
  String get u6PhotoSheetNote =>
      'Fotografujte jen jídlo nebo obal — ne lidi ani doklady. Fotka se pošle do ChatGPT jen s tímto dotazem a nikam se neukládá.';

  @override
  String get u6PhotoCamera => 'Fotoaparát';

  @override
  String get u6PhotoGallery => 'Galerie';

  @override
  String get u6PhotoIntentLabel => '🏷️ Etiketa z obalu';

  @override
  String get u6PhotoIntentDish => '🍝 Jídlo na talíři';

  @override
  String get u6PhotoRemove => 'Odebrat fotku';

  @override
  String get u6PhotoInputHint =>
      'Text je nepovinný — např. název výrobku nebo velikost porce';

  @override
  String get u6PhotoBubbleLabel => '📷 Fotka obalu';

  @override
  String get u6PhotoBubbleDish => '📷 Fotka jídla';

  @override
  String get u6ErrFotkaFormat =>
      'Tento formát obrázku nejde přečíst — zkuste jinou fotku nebo snímek obrazovky.';

  @override
  String get u6ErrFotkaVelka =>
      'Fotka je i po zmenšení větší než 1,5 MB, proto se neodeslala. Vyfoťte jen tabulku nebo talíř zblízka, případně vyberte menší fotku.';

  @override
  String get u6ErrFotkaNenactena =>
      'Fotku se nepodařilo načíst — fotoaparát nebo galerie nejsou dostupné, nebo aplikace nemá povolení. Nic se neodeslalo; můžete napsat název textem.';

  @override
  String get u6ErrFotkaNepodporovana =>
      'ChatGPT tuto fotku nepřijal (formát nebo velikost nejsou podporované, nebo fotky nejsou u vašeho účtu dostupné). Zkuste jinou fotku, nebo napište název textem.';

  @override
  String get u6BreakdownShow => 'Zobrazit výpočet';

  @override
  String get u6BreakdownHide => 'Skrýt výpočet';

  @override
  String get u6BreakdownSettingTitle =>
      'Výpočet dávky: zobrazit rozpis automaticky';

  @override
  String get u6BreakdownSettingSubtitle =>
      'Vypnuto: na kartě dávky vidíte velké číslo a všechna upozornění, rozpis výpočtu otevřete tlačítkem „Zobrazit výpočet“.';

  @override
  String get barcodeDatabaseBusy =>
      'Databáze výrobků je teď přetížená. Zkuste to prosím za minutu, nebo zadejte hodnoty ručně.';

  @override
  String get u8FabAiMeal => 'Jídlo s AI';

  @override
  String get u8FabAiMealSub => 'Popis nebo fotka';

  @override
  String get u8FabManualMeal => 'Jídlo bez katalogu';

  @override
  String get u8FabManualMealSub => 'Sacharidy ručně';

  @override
  String get u8AiTitle => '🤖 Jídlo s AI';

  @override
  String get u8AiIntro =>
      'Napište, co jíte (třeba „svíčková, 4 knedlíky“), nebo přiložte fotku talíře či etikety. ChatGPT odhadne sacharidy, vy je zkontrolujete a návrh dávky spočítá appka jako obvykle. ChatGPT dostane i názvy jídel z vašeho katalogu (jen názvy), aby našel shodu.';

  @override
  String get u8EnterCarbsManually => 'Zadat sacharidy ručně';

  @override
  String get u8CatalogMatchTitle => 'Máte v katalogu podobné jídlo';

  @override
  String get u8CatalogMatchBody =>
      'Použít ho? Uvidíte i historii dávek k tomuto jídlu.';

  @override
  String u8CatalogMatchUse(String name) {
    return 'Použít „$name“';
  }

  @override
  String get u8CatalogMatchAskAi => 'Ne, zeptat se AI';

  @override
  String get u8AiCatalogMatchTitle =>
      'AI to poznala jako jídlo z vašeho katalogu';

  @override
  String u8AiCatalogMatchBody(String name) {
    return 'Je to „$name“? Použít ho z katalogu (s historií dávek), nebo zkontrolovat odhad AI?';
  }

  @override
  String get u8AiCatalogMatchUse => 'Použít z katalogu';

  @override
  String get u8AiCatalogMatchReview => 'Zkontrolovat odhad AI';

  @override
  String get u8ReviewTitle => '🤖 Odhad AI — zkontrolujte';

  @override
  String get u8ReviewIntro =>
      'Zkontrolujte položky a porce. Sacharidy se pro návrh dávky použijí, až je potvrdíte.';

  @override
  String get u8ReviewTotalLabel => 'Sacharidy celkem';

  @override
  String get u8ReviewEstimate => '(odhad)';

  @override
  String get u8ReviewEstimateNote =>
      'Odhad z fotky nebo bez ověřeného zdroje — porovnejte ho s tím, co opravdu jíte.';

  @override
  String u8ReviewItemCarbs(String carbs) {
    return '$carbs g sacharidů';
  }

  @override
  String get u8ReviewItemCarbsUnknown => 'sacharidy neznámé';

  @override
  String get u8ReviewItemInvalid =>
      'Položka od AI má neplatné hodnoty — do součtu se nepočítá.';

  @override
  String get u8ReviewPortion => 'Porce';

  @override
  String u8ReviewMealTime(String time) {
    return 'Čas jídla: $time';
  }

  @override
  String get u8SaveToCatalog => 'Uložit do katalogu na příště';

  @override
  String get u8SaveToCatalogNote =>
      'Příště jídlo najdete v katalogu i s historií dávek.';

  @override
  String get u8CarbsAgree => 'Sacharidy souhlasí → spočítat dávku';

  @override
  String get u8ErrUnknownItems =>
      'Některá zahrnutá položka nemá sacharidy — odškrtněte ji, nebo zadejte sacharidy ručně.';

  @override
  String get u8ErrNoItems => 'Není zahrnutá žádná položka.';

  @override
  String get u8ErrCarbsRange =>
      'Sacharidy musí být větší než 0 a nejvýše 500 g.';

  @override
  String get u8ErrCarbsMissing => 'Zadejte sacharidy v gramech.';

  @override
  String get u8NoItemsFromAi =>
      'AI nenavrhla žádnou použitelnou položku. Zkuste popis upřesnit, nebo zadejte sacharidy ručně.';

  @override
  String get u8ManualTitle => 'Jídlo bez katalogu';

  @override
  String get u8ManualIntro =>
      'Zadejte sacharidy sami — jako na papíře. Návrh dávky spočítá appka stejně jako u jídla z katalogu.';

  @override
  String get u8ManualName => 'Název (nepovinné)';

  @override
  String u8DefaultMealName(String time) {
    return 'Jídlo $time';
  }

  @override
  String get u8ManualCarbs => 'Sacharidy celkem (g)';

  @override
  String get u8ManualPortion => 'Porce (nepovinné)';

  @override
  String get u8ManualSaveButton => 'Uložit a spočítat dávku';

  @override
  String get u8ManualSaveToCatalogNote =>
      'Uloží se jako vaše jídlo: zadané sacharidy na tuto porci.';

  @override
  String get u8ErrName =>
      'Název musí mít 2–120 znaků, bez odkazů a bez znaků < >.';

  @override
  String get u8CarbsAiConfirmed => '🍽️ Sacharidy: odhad AI, potvrzeno vámi';

  @override
  String get u8CatalogSaved => 'Jídlo je uložené i v katalogu.';

  @override
  String get u8CatalogExists =>
      'V katalogu už je jídlo se stejným názvem — znovu se neukládá. Záznam jídla je uložený.';

  @override
  String u8CatalogRejected(String reason) {
    return 'Do katalogu se neuložilo: $reason Záznam jídla je uložený.';
  }

  @override
  String get u8CatalogFailed =>
      'Do katalogu se teď uložit nepodařilo (bez spojení se serverem). Záznam jídla je uložený.';

  @override
  String get u8CatalogInvalid =>
      'Do katalogu se neuložilo: hodnoty od AI neprošly kontrolou katalogu. Záznam jídla je uložený.';

  @override
  String get u9ReloginTitle => 'Znovu přihlásit k serveru';

  @override
  String u9LoginExpiresInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          'Přihlášení k serveru vyprší za $count dní — přihlaste se prosím znovu',
      few:
          'Přihlášení k serveru vyprší za $count dny — přihlaste se prosím znovu',
      one:
          'Přihlášení k serveru vyprší za $count den — přihlaste se prosím znovu',
    );
    return '$_temp0';
  }

  @override
  String get u9LoginExpiresToday =>
      'Přihlášení k serveru vyprší dnes — přihlaste se prosím znovu';

  @override
  String get u9LoginExpiresButton => 'Přihlásit se';

  @override
  String get u10FabTip =>
      'Tip: podržením dlaždice můžete změnit pořadí nebo dlaždice skrýt.';

  @override
  String get u10FabEdit => 'Upravit';

  @override
  String get u10FabEditHint => 'Upravit pořadí a skrytí dlaždic';

  @override
  String get u10FabEditTitle => 'Úprava nabídky';

  @override
  String get u10FabEditPrompt =>
      'Přetáhněte dlaždici na jiné místo nebo použijte šipky. Oko dlaždici skryje nebo zobrazí.';

  @override
  String get u10FabDone => 'Hotovo';

  @override
  String get u10FabReset => 'Obnovit výchozí';

  @override
  String get u10FabHiddenLabel => 'Skryto';

  @override
  String get u10FabCannotHide => 'Nelze skrýt';

  @override
  String get u10FabHypoLocked =>
      'Rychlou pomoc při hypo nelze skrýt, musí být vždy po ruce. Přesunout ji můžete.';

  @override
  String u10FabHide(String name) {
    return 'Skrýt dlaždici $name';
  }

  @override
  String u10FabShow(String name) {
    return 'Zobrazit dlaždici $name';
  }

  @override
  String u10FabMoveUp(String name) {
    return 'Posunout výš: $name';
  }

  @override
  String u10FabMoveDown(String name) {
    return 'Posunout níž: $name';
  }

  @override
  String u10FabDrag(String name) {
    return 'Přesunout dlaždici $name';
  }

  @override
  String u10FabHiddenFooter(int count) {
    return 'Skryté dlaždice: $count · Upravit';
  }

  @override
  String get u12FoodSearchSourceUnavailable =>
      'Databáze potravin je teď nedostupná — zkuste to za chvíli';

  @override
  String get u12BolusZapsatRucne => 'Zapsat dávku ručně';

  @override
  String get u12BolusZapsatRucneHint =>
      'Bez pera: po přijetí se otevře ruční zápis s hodnotou z karty — zkontrolujte ji a uložte. Dávku z pera už ručně nezapisujte, byla by dvakrát.';

  @override
  String get u12InsulinEntryPrefilledFromCard =>
      'Předvyplněno z karty dávky — zkontrolujte množství a čas a uložte.';

  @override
  String u12AgoHours(int hours) {
    return 'před $hours h';
  }

  @override
  String u12AgoDays(int days) {
    return 'před $days d';
  }

  @override
  String get u12WizardNextNoSensor =>
      'Bez senzoru zadáváte glykémie ručně přes „+“. Senzor můžete kdykoli připojit v Menu → Senzor.';

  @override
  String get u12WizardNextNoPen =>
      'Dávky inzulínu zapisujete ručně přes „+“. Pero můžete kdykoli přidat v Menu → Inzulínová pera.';

  @override
  String get u12DataSourceStateNotConnectedNoIntent => 'Nepřipojeno';

  @override
  String get u14FoodSearchRateLimited =>
      'Příliš mnoho hledání najednou — zkuste to za minutu.';

  @override
  String get u14DvojiZapisTitle => 'Možná dvakrát zapsaná dávka';

  @override
  String u14DvojiZapisOtazka(String time) {
    return 'Je to tatáž dávka jako ruční záznam v $time?';
  }

  @override
  String u14DvojiZapisDetail(
      String manual, String manualTime, String pen, String penTime) {
    return 'Ručně: $manual U v $manualTime · z pera: $pen U v $penTime';
  }

  @override
  String get u14DvojiZapisVysvetleni =>
      'Když ano, appka nabídne smazání ručního záznamu (smazání ještě potvrdíte) a zůstane záznam z pera — má přesný čas i množství. Když ne, zůstanou oba. Bez volby zůstanou oba a historie dvojici zvýrazní.';

  @override
  String get u14DvojiZapisAno => 'Ano, je to tatáž';

  @override
  String get u14DvojiZapisNe => 'Ne, jsou to dvě dávky';

  @override
  String get u14DvojiZapisSmazano =>
      'Ruční záznam smazán — zůstává záznam z pera.';

  @override
  String get u14DvojiZapisSmazaniSelhalo =>
      'Ruční záznam se nepodařilo smazat — zůstávají oba, zkontrolujte historii.';

  @override
  String get u14DvojiZapisHistorie =>
      '❔ Možná tatáž dávka zapsaná ručně i z pera (do 30 min) — zkontrolujte';

  @override
  String get u14Hba1cNejnovejsi => 'HbA1c — nejnovější hodnota';

  @override
  String get u14Hba1cZdrojKarta => 'z Karty pacienta';

  @override
  String get u14Hba1cZdrojProfil => 'z Pacientského profilu';

  @override
  String get u14Hba1cZadna =>
      '— · Zatím žádná hodnota HbA1c (ani v Kartě pacienta, ani v Pacientském profilu).';

  @override
  String get u14Hba1cProfilNedostupny =>
      'HbA1c z Pacientského profilu teď nejde načíst — ukazuji jen Kartu pacienta.';

  @override
  String get u14KontaktNenastaven => 'Kontakt není nastaven';

  @override
  String get u14KontaktNelzeNacist =>
      'Kontakt teď nejde načíst (bez spojení se serverem)';

  @override
  String get u15RejectedGlucoseAck => 'Beru na vědomí';

  @override
  String get u15RejectedGlucoseAckHint =>
      'Skryje ⚠ u těchto odmítnutých glykémií. Záznamy v telefonu zůstanou; nové odmítnutí se ukáže znovu.';

  @override
  String get u15ImportMultipleBlocks =>
      'Vložte jen odpověď AI (bez celé konverzace).';

  @override
  String get f9DlazdiceNazev => 'Darovat data pro výzkum';

  @override
  String get f9DlazdicePodtitul => 'Dobrovolné, jen s vaším souhlasem';

  @override
  String get f9StavNadpis => 'Darování dat';

  @override
  String get f9StavZapnuto => 'Darování je zapnuté';

  @override
  String get f9StavVypnuto => 'Darování je vypnuté';

  @override
  String get f9StavNedostupne => 'Darování teď není k dispozici';

  @override
  String f9StavDuvod(String duvod) {
    return 'Proč: $duvod';
  }

  @override
  String get f9ZkusitZnovu => 'Zkusit znovu';

  @override
  String get f9TlacitkoZapnout => 'Zapnout darování';

  @override
  String get f9PauzaPrepinac => 'Darování běží';

  @override
  String get f9PauzaPopis =>
      'Vypnutím se balíčky přestanou chystat i odesílat. Souhlas i připravené balíčky zůstanou.';

  @override
  String f9PosledniBalicek(String datum) {
    return 'Poslední balíček: $datum';
  }

  @override
  String get f9PosledniBalicekZadny => 'Zatím nevznikl žádný balíček.';

  @override
  String f9DalsiBalicek(String datum) {
    return 'Další balíček kolem $datum';
  }

  @override
  String get f9DalsiBalicekNevime => 'Termín dalšího balíčku server neuvedl.';

  @override
  String get f9KodVTelefonu =>
      'Odvolací kód máte uložený v zabezpečeném úložišti telefonu.';

  @override
  String get f9BalickySeznamNadpis => 'Připravené balíčky';

  @override
  String get f9BalickyZadne => 'Na serveru nečeká žádný balíček.';

  @override
  String get f9VytvoritTed => 'Vytvořit balíček teď';

  @override
  String get f9VytvoritTedSpusteno =>
      'Balíček se připravuje. Až bude hotový, objeví se v seznamu (obnovte stránku).';

  @override
  String get f9Obnovit => 'Obnovit';

  @override
  String get f9BalicekStavBuilding => 'Připravuje se';

  @override
  String get f9BalicekStavReady => 'Připraven ke sdílení';

  @override
  String get f9BalicekStavFailed => 'Nepovedl se';

  @override
  String get f9BalicekStavDeleted => 'Smazán';

  @override
  String get f9BalicekStavDeletedRevoked => 'Smazán po odvolání';

  @override
  String f9BalicekStavNeznamy(String stav) {
    return 'Neznámý stav: $stav';
  }

  @override
  String get f9BalicekDruhData => 'Balíček dat';

  @override
  String get f9BalicekDruhOdvolani => 'Odvolací zpráva';

  @override
  String f9BalicekVytvoren(String datum) {
    return 'Vytvořen: $datum';
  }

  @override
  String f9BalicekVelikost(String velikost) {
    return 'Velikost: $velikost';
  }

  @override
  String f9BalicekObdobi(String zacatek, String konec) {
    return 'Období (časově posunuté kvůli soukromí): $zacatek – $konec';
  }

  @override
  String f9BalicekStazen(String datum) {
    return 'Staženo: $datum';
  }

  @override
  String get f9BalicekSdilet => 'Stáhnout a sdílet';

  @override
  String get f9BalicekNahled => 'Náhled';

  @override
  String get f9BalicekSmazat => 'Smazat';

  @override
  String get f9BalicekSmazatPotvrzeni =>
      'Smazat tento balíček ze serveru? Data v aplikaci zůstanou.';

  @override
  String get f9Zrusit => 'Zrušit';

  @override
  String get f9Zavrit => 'Zavřít';

  @override
  String f9ChybaAkce(String duvod) {
    return 'Nepovedlo se: $duvod';
  }

  @override
  String get f9ZmenitKategorie => 'Změnit kategorie a interval';

  @override
  String get f9UlozitNastaveni => 'Uložit';

  @override
  String get f9NastaveniUlozeno => 'Nastavení darování je uložené.';

  @override
  String get f9OdvolatTlacitko => 'Odvolat darování';

  @override
  String get f9OdvolatDialogNadpis => 'Odvolat darování?';

  @override
  String get f9OdvolatDialogText =>
      'Po odvolání se souhlas zruší, žádný další balíček nevznikne ani neodejde a balíčky čekající na vašem serveru se smažou. Aplikace připraví odvolací zprávu pro příjemce – odešlete ji do přijímací schránky, nebo ji sdílíte jako soubor. Data, která už byla použita v hotovém modelu, z něj nelze zpětně odstranit. Výpočet dávky ani upozornění na nízkou a vysokou glykémii se tím nemění.';

  @override
  String get f9OdvolatPotvrdit => 'Odvolat';

  @override
  String f9OdvolanoHotovo(int pocet) {
    return 'Darování je odvolané. Smazaných balíčků: $pocet.';
  }

  @override
  String get f9OdvolanoHotovoBezPoctu =>
      'Darování je odvolané. Kolik balíčků se smazalo, server neuvedl.';

  @override
  String get f9OdvolaniSdiletZpravu => 'Sdílet odvolací zprávu';

  @override
  String get f9OdvolaniRucne =>
      'Odvolací zprávu se nepodařilo připravit automaticky. Pošlete prosím příjemci ručně tyto dva údaje:';

  @override
  String f9OdvolaniDonorId(String id) {
    return 'Označení dárce: $id';
  }

  @override
  String f9OdvolaniKod(String kod) {
    return 'Odvolací kód: $kod';
  }

  @override
  String get f9ServerNezna =>
      'Váš server darování zatím nezná (je starší verze). Aplikace s ním funguje dál normálně.';

  @override
  String get f9NikdyNeodchazi =>
      'Nikdy neodchází: jména, e-mail, adresa, datum narození, poznámky, fotky a sériová čísla.';

  @override
  String get f9PrijemcePrepsan =>
      'Pozor: příjemce na vašem serveru je přepsaný nastavením serveru. Data by šla JINÉMU příjemci, než uvádí projekt GlucoBite. Pokračujte, jen pokud víte proč.';

  @override
  String get f9DuvodOk => 'Vše je v pořádku.';

  @override
  String get f9DuvodServerDisabled =>
      'Darování dat na tomto serveru není zapnuté. Zapíná ho provozovatel serveru; dokud ho nezapne, nic se nepřijímá ani neodesílá.';

  @override
  String get f9DuvodNoRecipients =>
      'Server nemá nastaveného příjemce, pro kterého by balíček zašifroval. Žádný balíček nevznikne.';

  @override
  String get f9DuvodRecipientsInvalid =>
      'Klíč příjemce na serveru je neplatný. Z bezpečnostních důvodů žádný balíček nevznikne.';

  @override
  String get f9DuvodEncryptionUnavailable =>
      'Serveru chybí šifrovací knihovna. Bez šifrování balíček nevznikne.';

  @override
  String get f9DuvodConsentMissing => 'Chybí váš souhlas s darováním dat.';

  @override
  String get f9DuvodUserDisabled => 'Darování jste pozastavili.';

  @override
  String get f9DuvodRevoked => 'Darování jste odvolali.';

  @override
  String get f9DuvodIdentitySecretUnreadable =>
      'Server nedokáže přečíst tajný klíč vašeho dárcovství. Z bezpečnostních důvodů balíček nevznikne – napište prosím správci serveru.';

  @override
  String get f9DuvodDiskLow => 'Na serveru dochází místo na disku.';

  @override
  String get f9DuvodOutboxUnwritable =>
      'Server nemůže zapisovat do složky pro balíčky.';

  @override
  String get f9DuvodBuilding => 'Balíček se právě připravuje.';

  @override
  String get f9DuvodTimeout =>
      'Příprava balíčku trvala příliš dlouho a byla zastavena.';

  @override
  String get f9DuvodTooLarge => 'Balíček by byl příliš velký.';

  @override
  String get f9DuvodRotace =>
      'Balíček byl smazán, protože jich bylo připraveno příliš mnoho (nejstarší se mažou první).';

  @override
  String get f9DuvodNevime => 'Nevíme proč. Server důvod neuvedl.';

  @override
  String get f9DuvodSpojeni =>
      'Server je nedostupný. Zkontrolujte připojení a zkuste to znovu.';

  @override
  String f9DuvodNeznamy(String kod) {
    return 'Nevíme proč (kód $kod).';
  }

  @override
  String get f9KatGlucose => 'Glykémie ze senzoru';

  @override
  String get f9KatInsulin => 'Dávky inzulinu';

  @override
  String get f9KatCarbs => 'Jídla: sacharidy a názvy jídel';

  @override
  String get f9KatMacros => 'Tuky, bílkoviny, vláknina a energie';

  @override
  String get f9KatRescue => 'Záchranné sacharidy';

  @override
  String get f9KatProfile =>
      'Nastavení léčby (poměr na sacharidy, citlivost, cíle)';

  @override
  String get f9KatSensors => 'Výměny senzoru';

  @override
  String get f9KatBolusSuggestions => 'Návrhy dávky a co jste s nimi udělali';

  @override
  String get f9KatIob => 'Aktivní inzulin (uložené hodnoty)';

  @override
  String get f9KatAlerts => 'Upozornění a jejich výsledek';

  @override
  String get f9KatGarmin => 'Garmin (aktivity a denní údaje)';

  @override
  String get f9KatOura => 'Oura (spánek, připravenost, tep)';

  @override
  String get f9KatHealthConnect => 'Health Connect (denní údaje, tep)';

  @override
  String get f9KatBody =>
      'Tělo: výška zaokrouhlená na 5 cm, váha na celé kg, HbA1c';

  @override
  String f9KatNeznama(String klic) {
    return 'Kategorie $klic';
  }

  @override
  String get f9RizikoNizke => 'nízké riziko';

  @override
  String get f9RizikoStredni => 'střední riziko';

  @override
  String get f9RizikoVysoke => 'vyšší riziko identifikace';

  @override
  String get f9RizikoNezname => 'riziko neuvedeno';

  @override
  String get f9PruvodceNadpis => 'Darovat data';

  @override
  String f9KrokZ(int krok, int celkem) {
    return 'Krok $krok z $celkem';
  }

  @override
  String get f9Pokracovat => 'Pokračovat';

  @override
  String get f9Zpet => 'Zpět';

  @override
  String get f9UcelNadpis => 'Proč a komu';

  @override
  String get f9UcelText =>
      'Svá data můžete dobrovolně darovat výzkumu, který vede autor projektu GlucoBite. Pomohou zlepšovat aplikaci a lépe porozumět cukrovce. Váš server připraví zašifrovaný balíček a uvidíte jeho náhled. Když je na serveru nastavená přijímací schránka, balíček se po zapnutí odesílá automaticky 1× denně; jinak ho můžete stáhnout a sdílet sami. Vypnout můžete kdykoli.';

  @override
  String get f9UcelPseudonym =>
      'Data jsou pseudonymizovaná, ne anonymní: průběh glykémie je jedinečný a s dalšími informacemi může vést k vaší identifikaci. Jde o údaje o zdraví.';

  @override
  String get f9UcelBezDarovani =>
      'Když data nedarujete, o nic nepřijdete. Výpočet dávky ani upozornění na nízkou a vysokou glykémii se tím nemění.';

  @override
  String get f9UcelPrijemciNadpis => 'Příjemce (otisk klíče):';

  @override
  String f9UcelPrijemce(String label, String otisk) {
    return '$label: $otisk';
  }

  @override
  String get f9UcelZadnyPrijemce => 'Server zatím nemá žádného příjemce.';

  @override
  String get f9UcelOtiskPorovnejte =>
      'Otisk si můžete porovnat s otiskem zveřejněným na webu GlucoBite.';

  @override
  String get f9KategorieNadpis => 'Co darovat';

  @override
  String get f9KategorieUvod =>
      'Vyberte, co smí balíček obsahovat. Volitelné kategorie jsou vypnuté, dokud je sami nezapnete.';

  @override
  String get f9KategorieZadnaData => 'zatím žádná data';

  @override
  String get f9KategorieAsponJedna => 'Zapněte aspoň jednu kategorii.';

  @override
  String get f9IntervalNadpis => 'Jak často';

  @override
  String get f9IntervalUvod => 'Balíček vždy obsahuje jen nová data od minula.';

  @override
  String get f9IntervalDenne => 'Denně';

  @override
  String get f9IntervalTydne => 'Týdně';

  @override
  String get f9IntervalMesicne => 'Měsíčně';

  @override
  String f9IntervalDni(int pocet) {
    return 'Každých $pocet dní';
  }

  @override
  String get f9NahledNadpis => 'Náhled';

  @override
  String get f9NahledUvod =>
      'Takhle by vypadal balíček podle vašeho výběru. Počty jsou za celé období, ukázka obsahu je z posledních 24 hodin.';

  @override
  String get f9NahledPripravuji => 'Připravuji náhled…';

  @override
  String f9NahledChyba(String duvod) {
    return 'Náhled se nepodařilo připravit: $duvod';
  }

  @override
  String f9NahledPocet(String soubor, int pocet) {
    return '$soubor: $pocet';
  }

  @override
  String f9NahledObdobi(String zacatek, String konec) {
    return 'Období (posunuté): $zacatek – $konec';
  }

  @override
  String get f9NahledOdstraneno => 'Odstraněno z balíčku:';

  @override
  String get f9NahledText => 'Přesný obsah ukázky';

  @override
  String get f9NahledPrazdny => 'Server nevrátil žádné počty.';

  @override
  String get f9SouhlasNadpis => 'Souhlas';

  @override
  String get f9SouhlasChybiText =>
      'Znění tohoto souhlasu se ze serveru nepodařilo načíst. Bez něj darování zapnout nejde.';

  @override
  String get f9SouhlasCheckSouhlas => 'Souhlasím s textem výše.';

  @override
  String get f9SouhlasCheckDospely =>
      'Je mi 18 let nebo víc a daruji jen svá vlastní data.';

  @override
  String get f9SouhlasZapnout => 'Souhlasím a zapnout darování';

  @override
  String f9SouhlasChyba(String duvod) {
    return 'Darování se nepodařilo zapnout: $duvod';
  }

  @override
  String get f9KodNadpis => 'Odvolací kód';

  @override
  String get f9KodUvod =>
      'Kód slouží k tomu, aby příjemce poznal, že darování odvoláváte právě vy. Server ho znovu neukáže.';

  @override
  String get f9KodServerZna =>
      'Váš server kód zná taky a při odvolání ho vloží sám. Ztratíte-li server, zůstane jen kopie v telefonu a ta, kterou si uložíte jinam.';

  @override
  String get f9KodKopirovat => 'Kopírovat';

  @override
  String get f9KodZkopirovan => 'Kód je zkopírovaný.';

  @override
  String get f9KodSdilet => 'Sdílet';

  @override
  String get f9KodUlozit => 'Uložit do telefonu';

  @override
  String get f9KodUlozen => 'Kód je uložený v zabezpečeném úložišti telefonu.';

  @override
  String get f9KodUlozitChyba =>
      'Kód se do telefonu nepodařilo uložit. Zkopírujte si ho prosím.';

  @override
  String get f9KodUzUkazan =>
      'Odvolací kód vám server už ukázal dříve. Znovu se nezobrazuje.';

  @override
  String get f9KodChybi =>
      'Server odvolací kód neposlal a neuvedl proč. Při odvolání ho server vloží sám.';

  @override
  String get f9KodOdejitNadpis => 'Odejít bez uložení kódu?';

  @override
  String get f9KodOdejitText => 'Kód už znovu neuvidíte.';

  @override
  String get f9KodOdejit => 'Odejít';

  @override
  String get f9KodSdiletPredmet => 'GlucoBite – odvolací kód darování dat';

  @override
  String get f9HotovoNadpis => 'Hotovo';

  @override
  String get f9HotovoText =>
      'Darování je zapnuté. Když je na serveru nastavená přijímací schránka, balíček se odesílá automaticky 1× denně. Balíčky najdete v Menu → Darovat data pro výzkum.';

  @override
  String get f9HotovoVytvorit => 'Vytvořit balíček hned';

  @override
  String get f9NazvyJidel =>
      'Balíček obsahuje i názvy jídel (například „kuřecí řízek s bramborem“) – pomáhají pochopit, co jste jedli. Poznámky, které si píšete, nikdy neodcházejí.';

  @override
  String get f9KategoriePovinna => 'povinné';

  @override
  String get f9KategorieJadroVysvetleni =>
      'Základ (glykémie, dávky inzulinu, jídla, záchranné sacharidy, nastavení léčby a výměny senzoru) je součástí každého daru a vypnout nejde – bez něj by data výzkumu nedávala smysl. Patří k němu i věkové pásmo (po 5 letech, určí se jednou při zapnutí), pásmo délky diabetu a pohlaví, pokud ho máte v profilu vyplněné. Datum narození se neposílá. Pokud základ darovat nechcete, darování nezapínejte.';

  @override
  String get f9KodZobrazit => 'Zobrazit odvolací kód';

  @override
  String get f9KodNacistChyba => 'Kód se z telefonu nepodařilo načíst.';

  @override
  String get f9SchrankaOdeslat => 'Odeslat teď';

  @override
  String get f9SchrankaDialogNadpis => 'Odeslat balíček teď?';

  @override
  String get f9SchrankaDialogText =>
      'Tento balíček se odešle do přijímací schránky výzkumu hned – nečeká na automatické denní odeslání. Obsah je zašifrovaný – schránka ho nepřečte, otevřít ho umí jen příjemce s klíčem. Po odeslání ho jde vzít zpět jen odvoláním darování.';

  @override
  String get f9SchrankaDialogPotvrdit => 'Odeslat';

  @override
  String get f9SchrankaOdeslano => 'Odesláno do schránky.';

  @override
  String get f9SchrankaUzOdeslano =>
      'Balíček už byl do schránky odeslán dříve.';

  @override
  String f9BalicekOdeslan(String datum) {
    return 'Odesláno do schránky: $datum';
  }

  @override
  String f9BalicekOdeslaniChyba(String duvod) {
    return 'Poslední pokus o odeslání se nepovedl: $duvod';
  }

  @override
  String get f9SchrankaNenastavena =>
      'Přijímací schránka na serveru není nastavená – balíčky zatím jde jen stáhnout a sdílet ručně.';

  @override
  String get f9SchrankaServerNeumi =>
      'Odesílání do schránky tento server zatím neumí (je starší verze). Balíčky jde stáhnout a sdílet ručně.';

  @override
  String get f9OdvolaniOdeslatDoSchranky => 'Odeslat odvolání do schránky';

  @override
  String get f9OdvolaniOdeslano =>
      'Odvolání odešlo do schránky. Kód si nechte – hodí se, kdybyste si chtěli ověřit, že je smazáno.';

  @override
  String f9OdvolaniOdeslaniChyba(String duvod) {
    return 'Odvolání se nepodařilo odeslat: $duvod Můžete ho sdílet jako soubor, nebo poslat ručně (označení dárce a kód).';
  }

  @override
  String get f9DuvodDropboxNotConfigured =>
      'Přijímací schránka na serveru není nastavená.';

  @override
  String get f9DuvodDonationDisabled =>
      'Darování je na serveru vypnuté, nic se neodesílá.';

  @override
  String get f9DuvodPackageNotReady =>
      'Balíček ještě není připravený (nebo už byl smazán).';

  @override
  String get f9DuvodPackageTooLarge => 'Balíček je pro schránku příliš velký.';

  @override
  String get f9DuvodDropboxUnreachable =>
      'Schránka teď neodpovídá. Zkuste to později, nebo balíček sdílejte ručně.';

  @override
  String get f9DuvodDropboxRejected =>
      'Schránka balíček odmítla. Zkuste to později, nebo ho sdílejte ručně.';

  @override
  String get f9DokumentyTlacitko => 'Dokumenty k darování';

  @override
  String f9DokumentyVerze(String verze) {
    return 'Verze dokumentů: $verze';
  }

  @override
  String get f9DokumentyPrazdne => 'Server neposlal žádný dokument.';

  @override
  String f9DokumentyChyba(String duvod) {
    return 'Dokumenty se nepodařilo načíst: $duvod';
  }

  @override
  String get f9DokumentyServerNeumi =>
      'Váš server dokumenty k darování zatím neumí ukázat (je starší verze).';

  @override
  String get f9VymazNadpis => 'Darovali jste data pro výzkum';

  @override
  String get f9VymazText =>
      'Smazáním účtu se nesmažou data, která už dostal správce výzkumu – smažou se jen po odvolání. Chcete mu před smazáním účtu poslat odvolání?';

  @override
  String get f9VymazSdiletSoubor => 'Sdílet odvolací soubor';

  @override
  String get f9VymazPokracovatBez => 'Pokračovat bez odvolání';

  @override
  String get f9VymazPokracovatBezPozn =>
      'Kód se smaže s účtem. Odvolat pak půjde jen s kódem, který máte uložený jinde.';

  @override
  String get f9SchrankaAutomaticky =>
      'Balíček se odesílá automaticky 1× denně do přijímací schránky. Vypnout můžete kdykoli přepínačem níže.';

  @override
  String f9PosledniOdeslani(String datum) {
    return 'Poslední odeslání: $datum';
  }

  @override
  String get f9ZatimNeodeslano => 'Zatím nic neodesláno.';

  @override
  String get f9VolitelneNadpis => 'Volitelně: kontakt a domácnost';

  @override
  String get f9KontaktVolba =>
      'Připojit můj e-mail, abyste mě mohli kontaktovat (např. kvůli dotazníku nebo výsledkům výzkumu)';

  @override
  String get f9KontaktVarovani =>
      'S e-mailem už balíčky nejsou pseudonymní – správce bude vědět, kdo jste. Volitelné, výchozí vypnuto. Když volbu vypnete, e-mail se na serveru smaže.';

  @override
  String get f9KontaktEmail => 'E-mail';

  @override
  String get f9KontaktEmailChyba => 'Zadejte platný e-mail.';

  @override
  String get f9DomacnostVolba => 'Označit, že jsme jedna domácnost (bez jmen)';

  @override
  String get f9DomacnostPopis =>
      'Balíčky členů rodiny na tomto serveru ponesou společné náhodné číslo. Volitelné, výchozí vypnuto.';

  @override
  String f9KontaktStav(String email) {
    return 'Připojený e-mail pro kontakt: $email';
  }

  @override
  String get f9DomacnostStav => 'Označeno jako jedna domácnost.';

  @override
  String f9VolbyNeulozeny(String duvod) {
    return 'Volby kontaktu a domácnosti se nepodařilo uložit: $duvod Darování je zapnuté, volby můžete změnit později.';
  }

  @override
  String get f9KatCycle => 'Těhotenství a menstruační cyklus';

  @override
  String get f9NahledZakladniUdaje =>
      'Navíc odejdou základní údaje: věkové pásmo (po 5 letech, určené jednou při zapnutí), pásmo délky diabetu a pohlaví z profilu (když není vyplněné, odejde „neuvedeno“). Datum narození se neposílá.';

  @override
  String get f9IntervalDenneInfo =>
      'Balíček se připravuje a (když je nastavená přijímací schránka) odesílá automaticky 1× denně. Vždy obsahuje jen nová data od minula.';

  @override
  String get f9DuvodNotRevoked =>
      'Darování ještě není odvolané – odvolací zprávu nejde odeslat.';

  @override
  String get f9DuvodNoIdentity =>
      'Server k vám nemá žádnou identitu dárce (darování nejspíš nikdy nebylo zapnuté).';

  @override
  String get f9DuvodDocumentsUnavailable =>
      'Dokumenty k darování teď nejsou na serveru k dispozici.';

  @override
  String get f9DuvodCycleDataNotCollected =>
      'Menstruační cyklus aplikace zatím nesbírá – kategorie nese jen údaj o těhotenství z profilu.';

  @override
  String get f9BalicekStavSent => 'Odesláno do schránky';

  @override
  String f9OdvolaniDropy(String smazano, String nenalezeno, String chyba) {
    return 'Ve schránce: smazáno čekajících balíčků $smazano, už vyzvednutých nebo nenalezených $nenalezeno, nepodařilo se smazat $chyba.';
  }

  @override
  String get f9ProfilPohlavi => 'Pohlaví';

  @override
  String get f9ProfilNeuvedeno => 'Neuvedeno';

  @override
  String get f9ProfilPohlaviZena => 'Žena';

  @override
  String get f9ProfilPohlaviMuz => 'Muž';

  @override
  String get f9ProfilPohlaviJine => 'Jiné';

  @override
  String get f9ProfilNechciUvest => 'Nechci uvést';

  @override
  String get f9ProfilTehotenstvi => 'Těhotenství';

  @override
  String get f9ProfilTehotenstviAno => 'Ano, těhotenství právě probíhá';

  @override
  String get f9ProfilTehotenstviNe => 'Ne';

  @override
  String get f9ProfilVysvetleni =>
      'Volitelné. Slouží jen k darování dat pro výzkum. Na výpočet dávky ani upozornění nemá žádný vliv.';

  @override
  String get f9CyklusSouhlasNadpis =>
      'Souhlas: těhotenství a menstruační cyklus';

  @override
  String get f9CyklusSouhlasCheck =>
      'Souhlasím s darováním údajů o těhotenství a menstruačním cyklu podle textu výše.';

  @override
  String get f9CyklusSouhlasPotvrdit => 'Souhlasím a zapnout';

  @override
  String get f9CyklusSouhlasChybi =>
      'Text souhlasu se nepodařilo načíst – kategorii nejde zapnout.';

  @override
  String get f9DuvodCycleConsentMissing =>
      'Chybí samostatný souhlas s darováním údajů o těhotenství a cyklu.';

  @override
  String get wizardV2CgmSyaiSub =>
      'Hodnoty z oficiální aplikace Syai v tomto telefonu';

  @override
  String get wizardV2CgmSyaiHow =>
      'Hodnoty Syai přijdou přímo z oficiální aplikace Syai v tomto telefonu (bez internetu a bez přihlášení). Potvrďte, že ji používáte, a zapněte v ní sdílení podle návodu.';

  @override
  String get sensorSyaiTitle => 'Syai';

  @override
  String get sensorSyaiIntro =>
      'GlucoBite přebírá glykémii z oficiální aplikace Syai, která se senzorem mluví přes Bluetooth. Hodnoty se zobrazují, hlídají alarmy, posílají na server a ukazují na hodinkách stejně jako u Libre nebo Dexcomu.';

  @override
  String get sensorSyaiPotvrzeni =>
      'Používám senzory Syai, mám nainstalovanou oficiální aplikaci Syai a funguje mi spojení senzoru s ní (Bluetooth)';

  @override
  String get sensorSyaiNavodTitle => 'Jak zapnout sdílení v aplikaci Syai';

  @override
  String get sensorSyaiNavodKroky =>
      '1. V aplikaci Syai: Profil → Ekosystém Syai Health → Health Connect → připojte a povolte zápis glukózy.\n2. Vraťte se sem, zapněte Syai a klepněte na „Povolit čtení z Health Connect“ (glukóza a čtení na pozadí).\n3. GlucoBite hodnoty převezme sám, první by měla přijít do 5 minut.\n\nTip: povolte výjimku z optimalizace baterie pro obě aplikace (Syai i GlucoBite).';

  @override
  String get sensorSyaiZapnout => 'Zapnout Syai';

  @override
  String get sensorSyaiVypnout => 'Vypnout Syai';

  @override
  String get sensorSyaiVypnoutInfo =>
      'Vypnutí zastaví jen příjem hodnot ze Syai. Alarmy z ostatních senzorů (Libre, Dexcom) běží dál beze změny.';

  @override
  String get sensorSyaiPotvrzeniChybi => 'Nejdřív zaškrtněte potvrzení výše.';

  @override
  String sensorSyaiChybaZapnuti(String duvod) {
    return 'Syai se nepodařilo zapnout: $duvod';
  }

  @override
  String get sensorSyaiStavVypnuto => 'Vypnuto';

  @override
  String get sensorSyaiStavCekam => 'Čekám na první hodnotu…';

  @override
  String get sensorSyaiStavPripojeno => 'Syai připojeno ✅';

  @override
  String get sensorSyaiStavNicNeprislo => 'Zatím nepřišla žádná hodnota';

  @override
  String get sensorSyaiStavMlci => 'Syai neposílá data (déle než 15 minut)';

  @override
  String get sensorSyaiCoZkontrolovat =>
      'Zkontrolujte: aplikace Syai běží, senzor je s ní spojený (Bluetooth), sdílení je zapnuté (návod níže) a obě aplikace mají výjimku z optimalizace baterie. Dokud hodnoty nepřijdou, nemůže z nich GlucoBite hlídat alarmy.';

  @override
  String sensorSyaiPosledniHodnota(String hodnota, String cas) {
    return 'Poslední hodnota: $hodnota ($cas)';
  }

  @override
  String get sensorSyaiZadnaHodnota =>
      'Ze Syai zatím v telefonu není žádná hodnota.';

  @override
  String sensorSyaiOtisk(String otisk) {
    return 'Otisk podpisu aplikace Syai: $otisk';
  }

  @override
  String get sensorSyaiOtiskNeznamy =>
      'Otisk podpisu aplikace Syai se uloží s první přijatou hodnotou.';

  @override
  String get sensorSyaiVarovani =>
      'Vypadá to, že hodnoty CGM nejsou úplně z aplikace Syai — prověřte to prosím. Hodnoty se dál zobrazují a hlídají alarmy.';

  @override
  String get sensorSyaiJenAndroid =>
      'Příjem hodnot ze Syai zatím funguje jen na Androidu.';

  @override
  String get vsServerLabel => 'Server';

  @override
  String get vsServerHint => 'https://adresa-vaseho-serveru';

  @override
  String get vsServerNapoveda =>
      'Napište adresu serveru a klepněte na „Ověřit a uložit“. Teprve potom se přihlaste nebo založte účet.';

  @override
  String get vsServerNeznamy =>
      'Aplikace neví, na jaký server patří — zadejte adresu svého serveru GlucoBite.';

  @override
  String get vsServerZmenit => 'Změnit server';

  @override
  String get vsServerUlozit => 'Ověřit a uložit';

  @override
  String get vsServerNeplatna =>
      'Tohle není platná adresa serveru (https://…, bez cesty a bez lomítka na konci).';

  @override
  String get vsServerNepovolena =>
      'Aplikace se smí připojit jen k serveru s https://.';

  @override
  String get vsServerNeniGlucoBite =>
      'Na téhle adrese neběží GlucoBite server.';

  @override
  String get vsServerNedostupny =>
      'Server teď neodpovídá — zkontrolujte adresu a připojení k internetu.';

  @override
  String get vsServerUlozeno => 'Server uložen ✅';

  @override
  String vsNeodeslaneServer(String popis, String server) {
    return 'Server teď změnit nejde: v telefonu leží neodeslané záznamy ($popis) pro server $server. Přihlaste se k němu a odešlete je — nebo je vědomě zahoďte.';
  }

  @override
  String vsNeodeslaneUcet(String popis, String server) {
    return 'Tímto účtem se teď přihlásit nejde: v telefonu leží neodeslané záznamy předchozího účtu ($popis) na serveru $server. Přihlaste se nejdřív tím účtem a odešlete je — nebo je vědomě zahoďte.';
  }

  @override
  String get vsZahoditTlacitko => 'Zahodit neodeslané…';

  @override
  String get vsZahoditTitulek => 'Zahodit neodeslané záznamy?';

  @override
  String vsZahoditText(String popis) {
    return 'Natrvalo se smaže: $popis. Na server se už nedostanou. Pro potvrzení opište slovo ZAHODIT.';
  }

  @override
  String vsZahoditTelemetrie(int count) {
    return 'Záznamy diagnostiky ($count) se neodešlou a zahodí.';
  }

  @override
  String get vsZahoditPotvrdit => 'Zahodit';

  @override
  String get vsZahoditHotovo => 'Neodeslané záznamy zahozeny.';

  @override
  String get vsRegistraceVypnuta =>
      'Registrace na tomhle serveru není zapnutá — účet vám založí správce vašeho serveru.';

  @override
  String vsOdhlaseniNeodeslane(String popis) {
    return 'V telefonu leží neodeslané záznamy: $popis. Po odhlášení půjdou odeslat jen po přihlášení ke stejnému serveru a účtu.';
  }

  @override
  String get vsOdhlaseniNejdrivOdeslat => 'Nejdřív odeslat';

  @override
  String get vsOdhlaseniOdeslano => 'Odesláno — nic dalšího nečeká ✅';

  @override
  String vsOdhlaseniOdeslatSelhalo(String duvod) {
    return 'Všechno odeslat se nepovedlo ($duvod). Zkuste to znovu, až bude server dostupný.';
  }

  @override
  String get vsNastaveniServer => 'Server';

  @override
  String get vsNastaveniServerNeznamy => 'neznámý — aplikace neví, kam patří';

  @override
  String get vsNastaveniServerZmena =>
      'Server se mění na přihlašovací obrazovce (po odhlášení).';

  @override
  String get vsPozadiBezAdresy =>
      'Sledování na pozadí neví, na jaký server posílat data. Alarmy z Libre běží dál, ale data se neodesílají. Přihlaste se znovu ke svému serveru.';

  @override
  String get vsNovejsiVerzeSpravce =>
      'Je k dispozici novější verze — řekněte si o nové APK správci svého serveru.';

  @override
  String get vsOdkazUSpravce => 'Odkaz k vyžádání u správce serveru';

  @override
  String get syaiZdrojDavkyNeovereny =>
      'Zdroj glykémie: Syai (neověřený odesílatel)';

  @override
  String get vs2ExportTlacitko => 'Uložit do souboru…';

  @override
  String get vs2ExportTitulek => 'Uložit neodeslané záznamy do souboru';

  @override
  String vs2ExportCo(String popis) {
    return 'Do souboru se uloží: $popis.';
  }

  @override
  String get vs2ExportNicKUlozeni =>
      'Není co uložit — žádný z čekajících záznamů se nedá přenést.';

  @override
  String get vs2ExportZdravotni =>
      '⚠️ Soubor obsahuje vaše zdravotní údaje. Uložte ho jen tam, kam nikdo cizí nemá přístup.';

  @override
  String vs2ExportFotky(int count) {
    return 'Fotky jídel čekající na nahrání se do souboru nepřenesou (počet: $count).';
  }

  @override
  String vs2ExportNeprenosne(int count) {
    return 'Neodeslané úpravy dřívějších záznamů a ostatní čekající operace se nepřenesou (počet: $count).';
  }

  @override
  String get vs2ExportUlozit => 'Uložit a ověřit';

  @override
  String vs2ExportOvereno(int count) {
    return 'Uloženo a ověřeno ✅ (souborů: $count).';
  }

  @override
  String get vs2ExportNeovereno =>
      'Uložený soubor se nepodařilo zpětně přečíst a ověřit — nic se neuvolnilo. Zkuste jiné místo uložení.';

  @override
  String get vs2ExportZruseno =>
      'Ukládání zrušeno — nic se neuvolnilo, záznamy zůstávají v telefonu.';

  @override
  String vs2ExportNadLimit(int count) {
    return 'Záznamů je tolik, že se nevejdou ani do $count souborů po 1 MiB. Soubor se neuložil — záznamy zůstávají v telefonu.';
  }

  @override
  String vs2ExportNejde(String duvod) {
    return 'Soubor teď uložit nejde ($duvod). Záznamy zůstávají v telefonu.';
  }

  @override
  String get vs2ExportUvolnit => 'Uvolnit — záznamy jsou v souboru';

  @override
  String get vs2ExportUvolnitText =>
      'Po uvolnění se neodeslané záznamy z telefonu smažou (zůstanou jen v uloženém souboru) a půjde změnit server nebo účet. Na nový server je dostanete přes Nastavení → Importovat neodeslané záznamy.';

  @override
  String get vs2ExportMezitimPribylo =>
      'Mezitím přibyly nové neodeslané záznamy — uložte soubor znovu.';

  @override
  String get vs2ExportUvolneno =>
      'Uvolněno — záznamy jsou už jen v uloženém souboru.';

  @override
  String get vs2Zavrit => 'Zavřít';

  @override
  String get vs2NovyServerTlacitko => 'Odeslat až na nový server…';

  @override
  String get vs2NovyServerTitulek => 'Odeslat záznamy až na nový server?';

  @override
  String vs2NovyServerText(String popis, String server) {
    return 'Záznamy ($popis) ze serveru $server se odloží stranou (karanténa). Nic se neodešle, dokud po přihlášení k novému serveru nepotvrdíte, že patří vám — opsáním slova MOJE. Do té doby nejsou v grafu, v IOB ani v novém účtu.';
  }

  @override
  String vs2NovyServerNeprenosne(int fotky, int operace) {
    return 'Nepřenese se a zahodí se: fotky jídel čekající na nahrání ($fotky), neodeslané úpravy a ostatní operace ($operace). Pro potvrzení opište slovo ZAHODIT.';
  }

  @override
  String get vs2NovyServerPotvrdit => 'Odložit a změnit server';

  @override
  String get vs2NovyServerHotovo =>
      'Záznamy odloženy stranou. Po přihlášení k novému serveru se aplikace zeptá, jestli patří vám.';

  @override
  String get vs2ImportTile => 'Importovat neodeslané záznamy';

  @override
  String get vs2ImportTileSub =>
      'Ze souboru uloženého při změně serveru nebo účtu';

  @override
  String get vs2NahledTitulek => 'Náhled importu';

  @override
  String vs2NahledCo(String popis) {
    return 'Záznamy: $popis.';
  }

  @override
  String vs2NahledRozsah(String od, String az) {
    return 'Období: $od – $az.';
  }

  @override
  String vs2NahledZdroj(String server, String ucet) {
    return 'Ze serveru $server, účet č. $ucet.';
  }

  @override
  String vs2NahledNove(int count) {
    return 'Nových k importu: $count.';
  }

  @override
  String vs2NahledExistuji(int count) {
    return 'Už v telefonu jsou (přeskočí se): $count.';
  }

  @override
  String vs2NahledNeplatne(int count) {
    return 'Neprojdou kontrolou (mimo rozsah nebo z budoucnosti) a nenaimportují se: $count.';
  }

  @override
  String vs2NahledDuplicity(int count) {
    return '⚠️ Možné duplicity (stejný druh, čas ±5 min, stejné množství): $count. Ručně zadaný záznam má jiný klíč, server ho sám nepozná.';
  }

  @override
  String get vs2NahledVynechat => 'Vynechat možné duplicity';

  @override
  String get vs2NahledMojeOtazka =>
      'Patří tyto záznamy vám — stejnému člověku jako účet, ke kterému jste teď přihlášeni? Pro potvrzení opište slovo MOJE.';

  @override
  String get vs2NahledImportovat => 'Importovat';

  @override
  String get vs2NahledNicNoveho => 'Nic nového k importu.';

  @override
  String vs2ImportHotovo(int vlozeno, int preskoceno, int neplatne) {
    return 'Naimportováno: $vlozeno, přeskočeno: $preskoceno, neplatných: $neplatne. Odešle se při další synchronizaci.';
  }

  @override
  String vs2ImportChyba(String duvod) {
    return 'Soubor nejde naimportovat: $duvod.';
  }

  @override
  String get vs2ChybaFormat => 'není to soubor neodeslaných záznamů GlucoBite';

  @override
  String get vs2ChybaVerze =>
      'soubor je z novější verze aplikace — aktualizujte aplikaci';

  @override
  String get vs2ChybaVelky => 'soubor je větší než 1 MiB';

  @override
  String get vs2ChybaNelze => 'soubor nejde přečíst';

  @override
  String get vs2ImportBezUctu =>
      'Aplikace neví, ke kterému účtu záznamy přidat — přihlaste se prosím znovu.';

  @override
  String get vs2KarantenaTitulek => 'Záznamy z jiného serveru';

  @override
  String vs2KarantenaOtazka(
      String popis, String od, String az, String server, String ucet) {
    return 'V telefonu čekají neodeslané záznamy ($popis, $od – $az) ze serveru $server, účet č. $ucet. Patří vám — stejnému člověku jako účet, ke kterému jste se teď přihlásili?';
  }

  @override
  String get vs2KarantenaAno => 'Ano, ukázat náhled';

  @override
  String get vs2KarantenaNe => 'Nepatří mně';

  @override
  String get vs2KarantenaOdmitnuto =>
      'Nic se neodešle. Záznamy zůstávají v telefonu — v Nastavení je můžete uložit do souboru, nebo zahodit.';

  @override
  String vs2KarantenaPreneseno(int count) {
    return 'Přeneseno: $count. Odešlou se na tento server.';
  }

  @override
  String vs2KarantenaPruh(String popis) {
    return '⚠️ V telefonu čekají záznamy z jiného serveru ($popis). Neodesílají se, dokud o nich nerozhodnete.';
  }

  @override
  String vs2KarantenaPruhDavky(int count) {
    return 'Neodeslané dávky čekají na potvrzení ($count) — IOB je nemusí obsahovat.';
  }

  @override
  String get vs2KarantenaPrenest => 'Přenést…';

  @override
  String get vs2KarantenaZahozeno => 'Záznamy z jiného serveru zahozeny.';

  @override
  String vs2SmazaniKarantenaText(String popis) {
    return 'V telefonu čekají záznamy z jiného serveru ($popis) — nejsou na žádném serveru. Před smazáním účtu je můžete uložit do souboru. Smazání účtu je z telefonu neodstraní.';
  }

  @override
  String get vs2SmazaniPokracovat => 'Pokračovat ke smazání';

  @override
  String vzkSyaiHodnotaJenVeFronte(String cas) {
    return 'Poslední hodnota ze Syai přišla $cas. Do historie v telefonu se přenese při příštím otevření Přehledu.';
  }

  @override
  String get vzkSyaiOtiskNeznamyPoHodnote =>
      'Hodnoty ze Syai přicházejí, ale otisk podpisu aplikace Syai neznáme — aplikace Syai (com.syai.tag) v telefonu není vidět. Hodnoty se dál zobrazují a hlídají alarmy; prověřte to prosím.';

  @override
  String get vzkLoginObnovaDocasneSelhala =>
      'Přihlášení se teď nepodařilo obnovit (síť nebo server neodpovídá). Nic jsme neodhlásili — data v telefonu zůstávají a alarmy z hodnot senzoru v telefonu běží dál. Hodnoty ze serveru se stáhnou, až se přihlášení obnoví: zkuste to znovu, nebo se přihlaste níž.';

  @override
  String vzkZdrojGlykemie(String zdroj) {
    return 'Zdroj glykémie: $zdroj';
  }

  @override
  String get vzkZdrojGlykemieGlukometr =>
      'Zdroj glykémie: ruční měření (glukometr)';

  @override
  String vzkZdrojGlykemieNeznamy(String kod) {
    return 'Zdroj glykémie: neznámý zdroj ($kod)';
  }

  @override
  String get vzkZdrojGlykemieNevime =>
      'Zdroj glykémie: nevíme — hodnotu se v telefonu nepodařilo dohledat';

  @override
  String vzkKarantenaDavkyKarta(int count, int hodiny) {
    return 'Z jiného serveru čekají na potvrzení dávky z posledních $hodiny h ($count) — IOB je neobsahuje, aktivní inzulin proto může být vyšší. Rozhodněte o nich v Nastavení.';
  }

  @override
  String vzkKarantenaDavkyNevime(int hodiny) {
    return 'Nevíme, zda z jiného serveru nečekají na potvrzení dávky z posledních $hodiny h (nepodařilo se to přečíst) — aktivní inzulin proto může být vyšší, než ukazuje IOB.';
  }

  @override
  String vzkSyaiFrontaNadLimit(int pocet) {
    return 'Ve frontě Syai v telefonu je $pocet starých dílů (víc než obvykle) — měření se dlouho nedostala na server ani do lokální databáze. Nic se nemaže. Otevřete prosím Přehled a zkontrolujte připojení k serveru.';
  }

  @override
  String get vzkSyaiFrontaNevime =>
      'Stav fronty Syai v telefonu se nepodařilo zjistit.';

  @override
  String vzkSyaiZachrana(int pocet) {
    return 'V telefonu je odložená fronta Syai z dřívějšího účtu ($pocet měření). Nikam se neodesílá a nepoužívá. Při smazání účtu nebo při exportu neodeslaných záznamů vám ji aplikace nabídne uložit do souboru.';
  }

  @override
  String get vzkSyaiPushServerBezSyai =>
      'Server zatím Syai nepodporuje (starší verze) — hodnoty Syai se na něj neposílají a čekají v telefonu. Alarmy z nich běží dál. Po aktualizaci serveru se odešlou samy.';

  @override
  String get vzkSyaiPushServerOdmitl =>
      'Server hodnoty Syai odmítl jako neznámý zdroj (starší verze) — čekají v telefonu a alarmy z nich běží dál. Po aktualizaci serveru se odešlou samy.';

  @override
  String get vzkSyaiPushNevime =>
      'Nepodařilo se ověřit, zda server Syai podporuje — hodnoty Syai zatím čekají v telefonu. Alarmy z nich běží dál.';

  @override
  String vzkZdrojGlykemieViceZdroju(String zdroje) {
    return 'Zdroj glykémie: ve stejném čase víc zdrojů ($zdroje) — nevíme, ze kterého je hodnota výše';
  }

  @override
  String get vzkKarantenaPruhNevime =>
      '⚠️ Nevíme, zda v telefonu nečekají záznamy z jiného serveru — nepodařilo se je přečíst. Nic se nemaže. Zkuste aplikaci zavřít a znovu otevřít.';

  @override
  String get myDataDeleteWarningIrreversible =>
      'Smazání nejde vrátit zpět. Účet ani data už nepůjde obnovit — ani ze zálohy.';

  @override
  String get myDataDeleteWarningPhoneTitle => 'Data v tomto telefonu';

  @override
  String get myDataDeleteWarningPhoneBody =>
      'Historie, nastavení i přihlášení k senzoru se z telefonu smažou a aplikace se odhlásí.';

  @override
  String get myDataDeleteWarningLocalTitle =>
      'V telefonu a zatím ne na serveru';

  @override
  String myDataDeleteWarningUnsent(String popis) {
    return 'Neodeslané záznamy: $popis. Po smazání účtu už je nepůjde odeslat.';
  }

  @override
  String get myDataDeleteWarningUnsentNone => 'Neodeslané záznamy: žádné.';

  @override
  String get myDataDeleteWarningUnsentUnknown =>
      'Neodeslané záznamy: nevíme, kolik jich je (nepodařilo se je spočítat). Pro jistotu je uložte do souboru.';

  @override
  String myDataDeleteWarningQuarantine(int count) {
    return 'Záznamy z jiného serveru (počet: $count): nejsou na žádném serveru. Po smazání účtu vám aplikace nabídne uložit kopii, nebo je (po potvrzení) smazat.';
  }

  @override
  String get myDataDeleteWarningQuarantineUnknown =>
      'Záznamy z jiného serveru: nevíme, kolik jich je (nepodařilo se je přečíst).';

  @override
  String myDataDeleteWarningSyai(int count) {
    return 'Odložená fronta Syai (počet hodnot: $count): nejsou na žádném serveru. Po smazání účtu vám aplikace nabídne uložit kopii, nebo je (po potvrzení) smazat.';
  }

  @override
  String get myDataDeleteWarningSyaiUnknown =>
      'Odložená fronta Syai: nevíme, kolik hodnot v ní je (složku Syai se nepodařilo zjistit). Nic se z ní nesmaže.';

  @override
  String get myDataDeleteWarningExportHint =>
      'Před smazáním si data můžete uložit:';

  @override
  String get myDataDeleteWarningExportUnsent => 'Uložit neodeslané do souboru…';

  @override
  String get vr1KodPozvankyLabel => 'Kód pozvánky (od správce serveru)';

  @override
  String get vr1KodPozvankyHelper =>
      'Nepovinné. Sem patří i instalační kód prvního správce: na úplně novém serveru ho první účet opíše ze záznamu (logu) serveru a stane se správcem. Ostatní potřebují kód od správce serveru (nebo zvací kód do studie).';

  @override
  String get vr1ChybaKodNeplatny =>
      'Kód pozvánky neplatí — je překlepnutý, prošlý (platí 7 dní), už použitý, nebo zrušený. Požádejte správce serveru o novou pozvánku.';

  @override
  String get vr1ChybaBezKodu =>
      'Na tomto serveru se bez pozvánky registrovat nejde. Požádejte správce serveru o kód pozvánky a zadejte ho výše.';

  @override
  String get vr1ChybaSlabeHeslo =>
      'Heslo je příliš slabé nebo příliš běžné. Zvolte delší heslo (aspoň 8 znaků), které nepoužíváte jinde.';

  @override
  String get vr1ChybaLimit =>
      'Příliš mnoho pokusů o registraci. Počkejte minutu a zkuste to znovu.';

  @override
  String vr1OdkazServerJiny(String cil, String aktualni) {
    return 'Pozvánka je pro server $cil. Appka je teď nastavená na $aktualni.';
  }

  @override
  String vr1OdkazServerZadny(String cil) {
    return 'Pozvánka je pro server $cil. Appka zatím žádný server nastavený nemá.';
  }

  @override
  String get vr1OdkazServerNeplatny =>
      'Adresa serveru v odkazu není platná — appka ji nepoužije. Kód pozvánky je předvyplněný.';

  @override
  String get vr1OdkazServerPrihlaseno =>
      'Server se dá přepnout jen po odhlášení. Dokud appku nepřepnete, registrace proběhne na nastaveném serveru.';

  @override
  String get vr1OdkazServerPrepnout => 'Přepnout na tento server';

  @override
  String get vr1PrepnoutTitulek => 'Přepnout server?';

  @override
  String vr1PrepnoutText(String cil) {
    return 'Appka se přepne na server $cil. Nejdřív ověříme, že tam běží GlucoBite. Když jsou v telefonu neodeslané záznamy, přepnutí se neprovede a nic se nesmaže.';
  }

  @override
  String get vr1PrepnoutAno => 'Přepnout';

  @override
  String get vr1SekceDomacnost => 'Domácnost';

  @override
  String get vr1PozvatTitulek => 'Pozvat člena domácnosti';

  @override
  String get vr1PozvatPopis =>
      'Každý člen má vlastní účet a vlastní data — nic se nesdílí.';

  @override
  String get vr1NejsteSpravce =>
      'Členy domácnosti zve správce serveru. Potřebujete-li pozvánku pro někoho dalšího, obraťte se na něj.';

  @override
  String get vr1ServerNeumi =>
      'Váš server pozvánky členů domácnosti neumí — je potřeba novější verze serveru.';

  @override
  String get vr1ServerNezname =>
      'Nepodařilo se zjistit, jestli váš server umí pozvánky členů domácnosti. Zkuste to později znovu.';

  @override
  String get vr1StrankaTitulek => 'Pozvánky do domácnosti';

  @override
  String get vr1StrankaPopis =>
      'Pozvánka je jednorázový kód pro jednoho člověka a platí 7 dní. Pozvaný si s ním v appce založí vlastní účet (vlastní e-mail, heslo i data).';

  @override
  String get vr1PoznamkaLabel => 'Pro koho je pozvánka (nepovinné)';

  @override
  String get vr1PoznamkaHint => 'např. manželka';

  @override
  String get vr1Vytvorit => 'Vytvořit pozvánku';

  @override
  String get vr1KodJenTedTitulek => 'Pozvánka je hotová';

  @override
  String vr1KodJenTedText(String datum) {
    return 'Kód uvidíte jen teď — po zavření okna ho appka už neukáže. Pošlete pozvanému kód nebo celý odkaz. Platí do $datum.';
  }

  @override
  String get vr1DatumNezname => 'neznámo';

  @override
  String get vr1KopirovatKod => 'Kopírovat kód';

  @override
  String get vr1KopirovatOdkaz => 'Kopírovat odkaz';

  @override
  String get vr1Sdilet => 'Sdílet';

  @override
  String get vr1Zkopirovano => 'Zkopírováno.';

  @override
  String get vr1ZavritKod => 'Zavřít — kód už se neukáže';

  @override
  String vr1SdiletText(String kod, String odkaz, String datum) {
    return 'Pozvánka do GlucoBite: v aplikaci GlucoBite zvolte „Vytvořit účet“ a zadejte kód pozvánky $kod. Nebo v telefonu otevřete odkaz: $odkaz — Kód platí do $datum a jde použít jen jednou.';
  }

  @override
  String get vr1SdiletPredmet => 'Pozvánka do GlucoBite';

  @override
  String get vr1SeznamNadpis => 'Vydané pozvánky';

  @override
  String get vr1SeznamPrazdny => 'Zatím žádné pozvánky.';

  @override
  String get vr1BezPoznamky => 'Pozvánka bez poznámky';

  @override
  String vr1StavAktivni(String datum) {
    return 'Čeká na použití · platí do $datum';
  }

  @override
  String vr1StavPouzita(String datum) {
    return 'Použitá · $datum';
  }

  @override
  String vr1StavProsla(String datum) {
    return 'Prošlá · $datum';
  }

  @override
  String vr1StavZrusena(String datum) {
    return 'Zrušená · $datum';
  }

  @override
  String get vr1StavNeznamy =>
      'Stav nevíme — server poslal stav, který appka nezná.';

  @override
  String get vr1ZrusitTlacitko => 'Zrušit';

  @override
  String get vr1ZrusitTitulek => 'Zrušit pozvánku?';

  @override
  String vr1ZrusitText(String poznamka) {
    return 'Pozvánka „$poznamka“ přestane platit a nikdo se s ní už nezaregistruje. Vrátit to nejde — případně vytvoříte novou pozvánku.';
  }

  @override
  String get vr1ZrusitAno => 'Zrušit pozvánku';

  @override
  String get vr1Ponechat => 'Ponechat';

  @override
  String get vr1Zruseno => 'Pozvánka je zrušená.';

  @override
  String get vr1ChybaNeniSpravce => 'Pozvánky vytváří jen správce serveru.';

  @override
  String get vr1ChybaStrop =>
      'Máte 20 aktivních pozvánek — nejdřív některou zrušte, nebo počkejte, až vyprší.';

  @override
  String get vr1ChybaUzPouzita => 'Pozvánka už byla použita — zrušit ji nejde.';

  @override
  String get vr1ChybaNeexistuje => 'Pozvánka už na serveru není.';

  @override
  String get vr1ChybaNacist =>
      'Pozvánky se nepodařilo načíst. Zkontrolujte připojení a zkuste to znovu.';

  @override
  String get vr1ChybaVytvorit =>
      'Pozvánku se nepodařilo vytvořit. Zkontrolujte připojení a zkuste to znovu.';

  @override
  String get vr1ChybaZrusit =>
      'Pozvánku se nepodařilo zrušit. Zkontrolujte připojení a zkuste to znovu.';

  @override
  String get vr1ZkusitZnovu => 'Zkusit znovu';

  @override
  String vzkSyaiDbZapisSelhava(String cas, int pocet) {
    return 'Hodnoty Syai se od $cas nedaří uložit do databáze v telefonu (čeká hodnot: $pocet). Zůstávají ve frontě a aplikace to zkouší znovu.';
  }

  @override
  String get barcodeCameraDenied =>
      'Aplikace nemá přístup ke kameře, takže kód teď nejde naskenovat. Povolte kameru v nastavení telefonu, nebo zadejte hodnoty ručně.';

  @override
  String get barcodeCameraUnavailable =>
      'Kamera se nespustila (telefon žádnou nenabídl nebo neodpověděla včas), takže kód teď nejde naskenovat. Zadejte hodnoty ručně.';

  @override
  String barcodeCameraError(String error) {
    return 'Kamera se nespustila, takže kód teď nejde naskenovat. Zadejte hodnoty ručně. (Důvod: $error)';
  }

  @override
  String get barcodeOpenSettings => 'Otevřít nastavení';

  @override
  String get tzZmenaTitulek => 'Změnilo se časové pásmo';

  @override
  String tzZmenaPasma(String z, String na) {
    return 'Telefon je teď v časovém pásmu $na (dřív $z).';
  }

  @override
  String tzZmenaPosun(String posun) {
    return 'Posun hodin: $posun';
  }

  @override
  String get tzZmenaDenniUseky =>
      'Aplikace od teď počítá den, noc a úseky dne (noc, ráno, odpoledne, večer) podle místního času.';

  @override
  String get tzZmenaPomery =>
      'Po přeletu přes časová pásma může tělo reagovat úplně jinak a nastavené ICR, ISF ani další poměry nemusí sedět. Upravte si je sami (třeba po poradě s lékařem). Aplikace žádné poměry sama nemění.';

  @override
  String get tzZmenaRozumim => 'Rozumím';

  @override
  String run5IobPrirazenoOdecteno(String units) {
    return 'z toho $units U patří k předchozímu jídlu — odečítá se celý aktivní inzulín';
  }

  @override
  String get run5RescueKatalogNenacten =>
      'Vaše položky se zatím nenačetly — nabízím obecné. Záznam funguje i tak.';

  @override
  String get run5BpSekce => 'Připomínka měření tlaku';

  @override
  String get run5BpTitulek => 'Připomínka měření TK';

  @override
  String get run5BpPodtitulek => 'Pravidelná připomínka změřit krevní tlak';

  @override
  String get run5PeroBezNfc => 'přidáno ručně (bez NFC)';

  @override
  String get run5NfcNedostupne =>
      'Tento telefon nemá NFC, pero se proto nedá načíst. Pero můžete přidat bez načtení a dávky zapisovat ručně.';

  @override
  String get run5NfcVypnute =>
      'NFC je vypnuté. Zapněte ho v Nastavení telefonu (Připojená zařízení → NFC) a zkuste to znovu.';

  @override
  String get run5NfcNespusteno =>
      'Čtečku NFC se nepodařilo spustit. Zkuste to znovu, případně telefon restartujte.';

  @override
  String get run5DexcomPopis =>
      'Připojte Dexcom Share — glykémie a alarmy v reálném čase přímo z cloudu Dexcom. Funguje samostatně i vedle jiného senzoru.';

  @override
  String get run5WizardNextNepripojeno =>
      'Senzor zatím není připojený, glykémie se proto na přehledu neobjeví. Připojte ho v Menu → Senzor.';

  @override
  String get run5ShrnutiIsf => 'Citlivost na inzulín (ISF)';

  @override
  String get run5ShrnutiLecbaHypo => 'Čím léčím hypoglykémii';

  @override
  String get run5ShrnutiZasoby => 'Zásoby';

  @override
  String run5ShrnutiZasobyPocet(int pocet) {
    return 'Položek: $pocet';
  }

  @override
  String get run5ShrnutiTermin => 'Příští kontrola u lékaře';

  @override
  String get run5ShrnutiHodinky => 'Hodinky / prsten';

  @override
  String get run5ShrnutiNevyplneno => 'nevyplněno';

  @override
  String get run5ShrnutiNezjisteno => 'nezjištěno (zkuste později v Nastavení)';

  @override
  String get run5WizardNavratUctu =>
      'Tento účet už je nastavený — hodnoty jsou předvyplněné ze serveru. Na tomto telefonu stačí projít povinné kroky (senzor, upozornění, Nerušit, cílové rozmezí) a pak klepnout na „Dokončit teď“.';

  @override
  String run5ExportKompletnostDruhu(String pct) {
    return 'Kompletnost druhů dat: $pct %';
  }

  @override
  String run5ExportDnySDaty(int dny, int celkem) {
    return 'Dny s daty: $dny z $celkem · kompletnost = jsou-li v reportu glykémie, inzulín, jídla a aktivní inzulín';
  }

  @override
  String get run5TzRestartHint =>
      'Časy v aplikaci se novému pásmu přizpůsobí až po novém spuštění aplikace (zavřete ji a otevřete znovu). Alarmy glykémie běží dál.';

  @override
  String get posledniBolusTed => 'Poslední bolus: právě teď';

  @override
  String posledniBolusMin(int minuty) {
    return 'Poslední bolus před $minuty min';
  }

  @override
  String posledniBolusHodMin(int hodiny, int minuty) {
    return 'Poslední bolus před $hodiny h $minuty min';
  }

  @override
  String posledniBolusDny(int dny) {
    String _temp0 = intl.Intl.pluralLogic(
      dny,
      locale: localeName,
      other: '$dny dny',
      one: '$dny dnem',
    );
    return 'Poslední bolus před $_temp0';
  }

  @override
  String get posledniBolusZadnyZaznam =>
      'Poslední bolus: nevíme — v telefonu není záznam rychlého inzulinu';

  @override
  String get posledniBolusNelzeNacist =>
      'Poslední bolus: nevíme — záznamy dávek nejde načíst';

  @override
  String get r39EmailNeovereny =>
      'E-mail zatím není ověřený. Appka funguje dál — ověření nic neblokuje.';

  @override
  String get r39PoslatZnovu => 'Poslat ověřovací e-mail znovu';

  @override
  String get r39Odeslano =>
      'Odkaz k ověření jsme poslali na váš e-mail (platí 7 dní). Když nedorazí, podívejte se i do spamu.';

  @override
  String get r39UzOvereno => 'E-mail je už ověřený.';

  @override
  String get r39Limit => 'Příliš mnoho pokusů. Zkuste to znovu za minutu.';

  @override
  String get r39BezPosty =>
      'Tento server teď neumí posílat e-maily (nemá nastavenou odchozí poštu). Ověření zařídí správce serveru.';

  @override
  String get r39BezAdresy =>
      'Tento server nemá nastavenou veřejnou adresu, takže odkaz k ověření nejde vytvořit. Ověření zařídí správce serveru.';

  @override
  String get r39NelzePoslat =>
      'Server teď ověřovací e-mail poslat neumí. Ověření zařídí správce serveru.';

  @override
  String get r39BezSpojeni =>
      'Nepodařilo se spojit se serverem — ověřovací e-mail neodešel. Zkontrolujte připojení a zkuste to znovu.';

  @override
  String get r39Neprihlasen =>
      'Přihlášení vypršelo — ověřovací e-mail neodešel. Přihlaste se znovu a zkuste to pak.';

  @override
  String get r39ServerNeumi =>
      'Tento server poslání ověřovacího e-mailu znovu ještě neumí (starší verze serveru).';

  @override
  String r39ChybaKod(int kod) {
    return 'Ověřovací e-mail se nepodařilo poslat (chyba serveru $kod). Zkuste to později.';
  }

  @override
  String get r39Nevime =>
      'Nevíme, jestli ověřovací e-mail odešel — server odpověděl nečekaně. Zkuste to později.';

  @override
  String get vs2ExportSenzory =>
      'Změna senzoru (nasazení / výměna / úprava), kterou server ještě nedostal, se do souboru nepřenese — senzory se zálohují jen na server. Aby se neztratila, přihlaste se předchozím účtem s připojením k internetu: aplikace ji odešle sama. Jinak se zahodí.';

  @override
  String get recordHistoryManualGlucoseEdit => 'Upravit hodnotu';

  @override
  String get recordHistoryManualGlucoseDelete => 'Smazat';

  @override
  String get recordHistoryManualGlucoseEditTitle => 'Upravit ruční glykémii';

  @override
  String get recordHistoryManualGlucoseEditHint =>
      'Hodnota v mmol/L (1,0–25,0)';

  @override
  String get recordHistoryManualGlucoseEditInvalid =>
      'Zadejte číslo od 1,0 do 25,0 mmol/L.';

  @override
  String get recordHistoryManualGlucoseNoRecalc =>
      'Návrhy dávek, které tuto hodnotu už použily, se zpětně nepřepočítají.';

  @override
  String get recordHistoryManualGlucoseDeleteTitle => 'Smazat ruční glykémii?';

  @override
  String recordHistoryManualGlucoseDeleteBody(String value, String time) {
    return 'Smaže se hodnota $value mmol/L z $time — v telefonu i na serveru (odešle se, až bude signál).';
  }

  @override
  String get recordHistoryManualGlucoseUpdated => 'Hodnota upravena';

  @override
  String get recordHistoryManualGlucoseDeletedDone => 'Ruční glykémie smazána';

  @override
  String get recordHistoryManualGlucoseChangePending =>
      'Změna je uložená v telefonu a čeká na odeslání na server.';

  @override
  String get recordHistoryManualGlucoseNotEditable =>
      'Tento záznam už nejde upravit (byl mezitím smazán nebo změněn).';

  @override
  String get poSmazaniZbytekTitulek => 'V telefonu zůstala data';

  @override
  String poSmazaniZbytekText(String popis) {
    return 'Účet je smazaný. V telefonu ale zůstalo: $popis. Na žádném serveru nejsou. Můžete si je uložit do souboru, nechat je v telefonu, nebo je smazat.';
  }

  @override
  String poSmazaniKarantena(int pocet) {
    return 'záznamy z jiného serveru: $pocet';
  }

  @override
  String get poSmazaniKarantenaNevime =>
      'záznamy z jiného serveru (počet nejde zjistit)';

  @override
  String poSmazaniSyai(int pocet) {
    return 'soubory odložené fronty Syai: $pocet';
  }

  @override
  String poSmazaniSyaiNecitelne(int pocet) {
    return 'z toho nejdou přečíst ani uložit: $pocet';
  }

  @override
  String get poSmazaniUlozit => 'Uložit kopii';

  @override
  String get poSmazaniNechat => 'Nechat v telefonu';

  @override
  String get poSmazaniSmazat => 'Smazat…';

  @override
  String get poSmazaniPotvrzeniTitulek => 'Opravdu smazat?';

  @override
  String get poSmazaniPotvrzeniText =>
      'Data z telefonu se smažou nevratně. Pokud jste si neuložili kopii, nebudete je už mít nikde.';

  @override
  String get poSmazaniPotvrdit => 'Smazat';

  @override
  String get poSmazaniHotovo => 'Data z telefonu smazána';

  @override
  String poSmazaniNejdeSmazat(int pocet) {
    return 'Část dat nešla smazat a zůstává v telefonu (souborů: $pocet).';
  }

  @override
  String get vsServerQrTlacitko => 'Načíst QR kód';

  @override
  String get vsServerQrTitulek => 'QR kód serveru';

  @override
  String get vsServerQrNapoveda =>
      'Namiřte kameru na QR kód s adresou serveru (dostanete ho od správce serveru).';

  @override
  String get vsServerQrPotvrzeniTitulek => 'Použít tuto adresu serveru?';

  @override
  String vsServerQrPotvrzeniText(String origin) {
    return 'Naskenovaná adresa: $origin\n\nAdresa se vyplní do pole. Uloží se až tlačítkem „Uložit“ — aplikace server nejdřív ověří.';
  }

  @override
  String get vsServerQrPouzit => 'Použít';

  @override
  String get vsServerQrNeniAdresa =>
      'QR kód neobsahuje adresu serveru (https://…).';

  @override
  String get vsServerQrTajemstvi =>
      'QR kód obsahuje víc než adresu serveru (cestu, parametry nebo přihlašovací údaje), proto ho aplikace nepoužije. Požádejte správce o QR kód jen s adresou.';

  @override
  String get b9RezimTitle => 'Tmavý / světlý režim';

  @override
  String get b9RezimTmavy => 'Tmavý (výchozí)';

  @override
  String get b9RezimSvetly => 'Světlý';

  @override
  String get b9RezimSystem => 'Podle systému telefonu';

  @override
  String get b9RezimPoznamka =>
      'Barvy glykémie znamenají v obou režimech totéž: nízko červená, v rozmezí zelená, vysoko žlutá.';

  @override
  String get run9IdAplikaceNazev => 'ID aplikace a otisk podpisu';

  @override
  String run9IdAplikaceId(String id) {
    return 'ID aplikace: $id';
  }

  @override
  String run9IdAplikaceOtisk(String otisk) {
    return 'Otisk podpisu (SHA-256): $otisk';
  }

  @override
  String get run9IdAplikaceNevime => 'nevíme (aplikace ho nezjistila)';

  @override
  String get run9IdAplikaceNapoveda =>
      'Otisk použije instalace vašeho serveru (odkaz pro obnovu hesla). Klepnutím ID a otisk zkopírujete.';

  @override
  String get run9IdAplikaceZkopirovano => 'ID aplikace a otisk zkopírovány';

  @override
  String get p6Titulek => 'Nahlásit problém';

  @override
  String get p6Popis =>
      'Technický balíček bez zdravotních údajů – prohlédnete si ho a odešlete sami';

  @override
  String get p6Uvod =>
      'Aplikace připraví technický balíček pro nahlášení chyby. Nic se neodešle samo: obsah si níže celý prohlédněte a pak ho pošlete sami e-mailem nebo jinou aplikací.';

  @override
  String get p6CoNeobsahuje =>
      'Obsahuje jen verzi aplikace, model telefonu, verzi Androidu a anonymizované chybové řádky. Neobsahuje glykémie, dávky, jídla, jména, e-maily, adresu serveru ani přístupové klíče. Anonymizace nemusí být dokonalá – proto náhled.';

  @override
  String get p6Nahled => 'Náhled celého obsahu';

  @override
  String get p6Prohlednuto =>
      'Náhled je zkontrolovaný a nejsou v něm osobní ani zdravotní údaje';

  @override
  String p6OdeslatEmailem(String email) {
    return 'Odeslat e-mailem na $email';
  }

  @override
  String get p6Sdilet => 'Sdílet jinou aplikací';

  @override
  String get p6Predmet => 'GlucoBite – hlášení problému';

  @override
  String get p6EmailUvod =>
      'Popište prosím, co se stalo a kdy (bez glykémií, dávek a jmen):';

  @override
  String p6EmailNejde(String email) {
    return 'Poštovní aplikace se neotevřela. Vyberte aplikaci ve sdílení, adresa: $email';
  }

  @override
  String get reportDosahNadpis => 'Lékař se k odkazu nejspíš nedostane';

  @override
  String get reportDosahDuvodTailnet =>
      'Adresa serveru je v síti Tailscale. Odkaz otevře jen zařízení přihlášené ve vaší síti Tailscale — lékař mimo ni ne.';

  @override
  String get reportDosahDuvodTsNet =>
      'Adresa serveru končí na .ts.net (síť Tailscale). Lékař mimo vaši síť Tailscale odkaz neotevře — pokud nemáte zapnutý Tailscale Funnel.';

  @override
  String get reportDosahDuvodDomaciSit =>
      'Adresa serveru je v domácí nebo místní síti. Odkaz otevře jen zařízení ve stejné síti — lékař mimo ni ne.';

  @override
  String get reportDosahDuvodBezAdresy =>
      'Odkaz neobsahuje adresu serveru (správce serveru nenastavil veřejnou adresu), takže ho lékař sám neotevře.';

  @override
  String get reportDosahPdfKroky =>
      'Pošlete lékaři raději PDF:\n1. Otevřete report v prohlížeči (tlačítko níže).\n2. V reportu klepněte na „Tisknout / Uložit PDF“ (nebo v menu prohlížeče Sdílet → Tisk).\n3. Jako tiskárnu zvolte „Uložit jako PDF“.\n4. Zkontrolujte, že PDF obsahuje grafy, a pošlete ho lékaři e-mailem.\nPDF obsahuje vaše zdravotní údaje — posílejte ho jen lékaři.';

  @override
  String get sensorSyaiHcTitle => 'Health Connect';

  @override
  String get sensorSyaiHcInfo =>
      'Aplikace Syai zatím posílá hodnoty přímo jen do jiného open-source systému pro řízení inzulinu, proto je GlucoBite čte z Health Connect. Syai je tam zapisuje se zpožděním asi 2–5 minut. Je to dočasné řešení, dokud Syai nepřidá sdílení s dalšími aplikacemi.';

  @override
  String get sensorSyaiHcPovolit => 'Povolit čtení z Health Connect';

  @override
  String get sensorSyaiHcOk => 'Čtení z Health Connect je povolené ✅';

  @override
  String get sensorSyaiHcChybiGlukoza =>
      'Chybí oprávnění ke čtení glukózy z Health Connect — bez něj hodnoty Syai nepřijdou.';

  @override
  String get sensorSyaiHcChybiPozadi =>
      'Chybí oprávnění ke čtení na pozadí — hodnoty přijdou jen s otevřenou aplikací a se zavřenou aplikací z nich alarmy nepoběží.';

  @override
  String get sensorSyaiHcPozadiNeumi =>
      'Health Connect v tomto telefonu čtení na pozadí neumí — hodnoty Syai přijdou jen s otevřenou aplikací a se zavřenou aplikací z nich alarmy nepoběží. Aktualizujte Health Connect (Obchod Play) a vraťte se sem.';

  @override
  String get sensorSyaiHcNedostupne =>
      'Health Connect v tomto telefonu není k dispozici — hodnoty Syai nepřijdou.';

  @override
  String get sensorSyaiHcNevime => 'Stav Health Connect se nepodařilo zjistit.';

  @override
  String sensorSyaiHcPosledniCteni(String cas) {
    return 'Poslední čtení z Health Connect: $cas';
  }

  @override
  String sensorSyaiHcChybaCteni(String druh) {
    return 'Poslední čtení z Health Connect selhalo ($druh). Zkusí se znovu za 5 minut.';
  }

  @override
  String get darovaniKartaTitulek => 'Chcete pomoci výzkumu diabetu?';

  @override
  String get darovaniKartaText =>
      'Svá data můžete dobrovolně darovat pro výzkum. Je to jen na vás – aplikace funguje stejně i bez toho a darování jde kdykoli odvolat.';

  @override
  String get darovaniKartaZjistit => 'Zjistit víc';

  @override
  String get darovaniKartaTedNe => 'Teď ne';

  @override
  String get darovaniKartaNikdy => 'Už se neptat';

  @override
  String get f9BalicekOdeslanNaServeruNeni =>
      'Balíček je ve schránce výzkumu. Z vašeho serveru se po odeslání smazal, proto ho už nejde zobrazit ani stáhnout.';

  @override
  String get privacyLoading => 'Načítám zásady ze serveru…';

  @override
  String get privacyErrorNotProvided =>
      'Tento server zásady ochrany dat zatím neposkytuje (starší verze serveru).';

  @override
  String get privacyErrorUnavailable =>
      'Zásady se teď nepodařilo načíst ze serveru (bez spojení nebo chyba serveru).';

  @override
  String get privacyRetry => 'Zkusit znovu';

  @override
  String get privacyController => 'Správce osobních údajů';

  @override
  String privacyVersionUpdated(String version, String date) {
    return 'Verze $version · aktualizováno $date';
  }

  @override
  String get mealBolusZeroDoseFallback => '0 U — další inzulin není potřeba.';

  @override
  String mealKorekceRadek(String current, String target) {
    return 'Korekce ($current → korekční cíl $target)';
  }

  @override
  String get mealUsdaFiberText =>
      'Sacharidy včetně vlákniny (USDA) — ověřte na etiketě.';

  @override
  String mealGlucometerBox(String time, String value) {
    return '🩸 Počítáno z glukometru ($time): $value mmol/L — trend chybí.\nJestli klesáte, nebo stoupáte, z jednoho měření poznat nejde — to řekne až další měření.';
  }

  @override
  String mealInfoRowGlucometer(String glucose, String iob) {
    return 'Glukometr: $glucose mmol/L  IOB: $iob U  Trend: chybí';
  }

  @override
  String mealHistoryInformative(String count) {
    return '📊 Z historie: jen $count podání — zatím informativně';
  }

  @override
  String get mealCapTitleCritical => 'Dávku srazil bezpečnostní strop';

  @override
  String get mealCapTitleWarning => 'Velká dávka — zkontrolujte zadání';

  @override
  String get mealCapTitleAdjusted => 'Dávka upravena';

  @override
  String get mealHistoryNotEvaluated => 'nevyhodnoceno';

  @override
  String mealHistorySuccess(String pct) {
    return 'úspěšnost $pct %';
  }

  @override
  String mealHistoryLine(String total, String success) {
    return 'Historie: $total×, $success';
  }

  @override
  String mealHistoryCannotAssess(String count) {
    return '($count× nelze posoudit)';
  }

  @override
  String mealHistoryNegative(String units) {
    return '📊 Z historie by vyšlo $units U — jen pro informaci (málo podání), dávka se řídí výpočtem z gramů.';
  }

  @override
  String mealIsfUsed(String desc) {
    return '📐 Počítáno s $desc';
  }

  @override
  String get mealIobCapWarning =>
      '⚠️ V těle máte hodně aktivního inzulinu — dávku pořádně zvažte.';

  @override
  String mealIobCapWarningWithIob(String iob) {
    return '⚠️ V těle máte hodně aktivního inzulinu ($iob U) — dávku pořádně zvažte.';
  }

  @override
  String get mealIobCapPrefilled => 'Předvyplněno je číslo se stropem.';

  @override
  String mealIobCapPrefilledWithLimit(String cap) {
    return 'Předvyplněno je číslo se stropem (aktivní inzulin + dávka nejvýš $cap U = 40 % denní dávky).';
  }

  @override
  String get mealIobCapHide => 'Schovat spočtenou dávku';

  @override
  String get mealIobCapShow => 'Ukázat spočtenou dávku (bez stropu)';

  @override
  String mealGuardrailHintCapButton(String hint) {
    return '$hint — spočtenou dávku bez stropu ukáže tlačítko nahoře';
  }

  @override
  String mealNoDataGlucometerLine(String iob, String glucose) {
    return 'IOB: $iob U\nGlukometr: $glucose mmol/L (trend chybí)';
  }

  @override
  String get mealConflictTitle => 'CGM a glukometr se liší';

  @override
  String mealConflictValues(
      String cgm, String cgmTime, String glu, String gluTime) {
    return 'CGM: $cgm mmol/L ($cgmTime)\nGlukometr: $glu mmol/L ($gluTime)';
  }

  @override
  String get mealConflictChoose =>
      'Vyberte, ze které hodnoty mám dávku spočítat. Bez výběru dávku nedoporučím.';

  @override
  String mealConflictUseGlucometer(String value) {
    return 'Počítat z glukometru ($value) — trend chybí';
  }

  @override
  String mealConflictUseCgm(String value) {
    return 'Počítat z CGM ($value)';
  }

  @override
  String get mealNoGlucoseMeasure =>
      'Změřte glykémii glukometrem a zadejte ji ručně — měření z posledních 15 minut pak použiju pro výpočet (bez trendu). Bez aktuální hodnoty vám nedoporučíme dávku.';

  @override
  String get mealSavedOffline =>
      'Jídlo uloženo — synchronizuje se, až bude server dostupný. Doporučení bolusu není k dispozici.';

  @override
  String get mealHistoryOccurrencesButton => 'Historické výskyty';

  @override
  String get mealNoHistoryOccurrences =>
      'Pro toto jídlo zatím nejsou žádné historické výskyty.';

  @override
  String get mealHistoryOfThisMeal => 'Historie tohoto jídla';

  @override
  String get mealNoOccurrencesYet => 'Zatím žádné výskyty tohoto jídla.';

  @override
  String mealShowAllWithChart(String count) {
    return 'Zobrazit vše ($count) s grafem';
  }

  @override
  String get mealShowWithChart => 'Zobrazit s grafem';

  @override
  String get profileCorrectionTargetTitle => 'Korekční cíl';

  @override
  String get profileCorrectionTargetSource =>
      'Hodnotu si nastavte podle doporučení svého lékaře.';

  @override
  String profileCorrectionTargetDesc(String mid) {
    return 'Na tuhle hodnotu appka počítá každou korekci — po jídle, nalačno i v noci. Když ji nenastavíte, použije se střed vašeho cílového rozmezí (teď $mid mmol/L).';
  }

  @override
  String get korekceNoServerResult =>
      'Korekci teď nespočítám — server neposlal výsledek. Zkuste to znovu nebo rozhodněte sami.';

  @override
  String korekceCalcFailed(String reason) {
    return 'Korekci se nepodařilo spočítat ($reason). Zkuste to znovu.';
  }

  @override
  String get lluMissingCredentialsMessage =>
      'Chybí přihlašovací údaje LibreLinkUp.';

  @override
  String get lluPatientChoiceCancelledMessage =>
      'Nic se neuložilo — bez výběru člověka se účet nepřipojí.';

  @override
  String get lluSelectionRequiredError =>
      'Účet LibreLinkUp sleduje víc lidí — vyberte, koho má GlucoBite sledovat (Menu → Senzor → Libre).';

  @override
  String get lluPatientNotFoundError =>
      'Zvolený člověk v tomto účtu LibreLinkUp není.';

  @override
  String get lluPatientMissingError =>
      'Sledovaný člověk v účtu LibreLinkUp už není — data se neberou. Připojte účet znovu a vyberte člověka.';

  @override
  String get invalidPositiveNumber => 'Zadejte kladné číslo, např. 0,5';

  @override
  String get rescueDeletedElsewhereTitle =>
      'Záznam léčby hypa byl smazán jinde';

  @override
  String rescueDeletedElsewhereBody(String when, String grams) {
    return 'Záznam léčby hypoglykémie z $when$grams byl smazán na jiném zařízení (např. na webu), proto zmizel i z telefonu. Pokud to nebyl váš záměr, zapište léčbu znovu.';
  }

  @override
  String get sensorGenericLabel => 'Senzor';

  @override
  String get sensorReminderWhatLastDay => 'zbývá poslední den';

  @override
  String sensorReminderWhatDays(String days) {
    return 'zbývají $days dny';
  }

  @override
  String sensorReminderTitleMulti(String label, String what) {
    return '🩹 $label — $what';
  }

  @override
  String get sensorReminderTitleLastDay => '🩹 Senzoru zbývá poslední den';

  @override
  String sensorReminderTitleDays(String days) {
    return '🩹 Senzoru zbývají $days dny';
  }

  @override
  String sensorReminderBody(String end) {
    return 'Končí $end. Jedete někam? Vezměte si náhradní senzor s sebou.';
  }

  @override
  String get needleReminderTitle => '🪡 Zvažte výměnu jehly';

  @override
  String needleReminderBody(String pen, String count, String max) {
    return 'Pero „$pen\": $count vpichů (limit $max). Tupá jehla bolí víc a hůř dávkuje — zvažte výměnu.';
  }

  @override
  String get cartridgeChangeNotSavedTitle => '🛢 Výměna náplně se NEZAPSALA';

  @override
  String get needleChangeNotSavedTitle => '🪡 Výměna jehly se NEZAPSALA';

  @override
  String cartridgeChangeNotSavedBody(String pen) {
    return 'Tlačítko pro výměnu náplně v upozornění appka už nemá, proto se u pera$pen nic nezměnilo. Pokud jste náplň vyměnili, potvrďte to na obrazovce per — klepněte sem.';
  }

  @override
  String needleChangeNotSavedBody(String pen) {
    return 'Tlačítko pro výměnu jehly v upozornění appka už nemá, proto se u pera$pen nic nezměnilo. Pokud jste jehlu vyměnili, potvrďte to na obrazovce per — klepněte sem.';
  }

  @override
  String get doseSnoozeNotConvertedTitle =>
      '💉 Odložená připomínka dávky se NEPŘEVEDLA';

  @override
  String get doseSnoozeNotConvertedBody =>
      'Před aktualizací jste v upozornění zmáčkli „Odložit\", ale od plánovaného času už uběhlo víc než 3 hodiny, proto appka připomínku znovu neposílá (hrozila by dvojí dávka). Zkontrolujte, jestli máte dávku zapsanou; klepnutím otevřete zápis dávky.';

  @override
  String get doseFromNotificationNotSavedTitle =>
      '💉 Dávka z upozornění se NEULOŽILA';

  @override
  String doseFromNotificationNotSavedBody(String when) {
    return 'Tlačítko „Uložit dávku\" v upozornění$when appka už nemá, proto se nic nezapsalo. Pokud jste si dávku píchli, zapište ji prosím v appce — klepněte sem.';
  }

  @override
  String get settingsConsentsTile => 'Souhlasy a soukromí dat';

  @override
  String get settingsConsentsTileSub => 'Spravujte, jak se vaše data používají';

  @override
  String get garminPairNeedWidget =>
      'Nejdřív musí být widget GlucoBite v hodinkách. Ten zatím NENÍ v obchodě Connect IQ, takže se nedá stáhnout — nahrává se do hodinek ručně kabelem z počítače a jen pro vybrané modely. Dnes to tedy není pro každého. Pokud vám ho nikdo nenahrál, párování zatím nepůjde; napište nám.';

  @override
  String get garminPairRestWorks =>
      'Zbytek aplikace — glykémie, inzulin i upozornění — funguje i bez hodinek Garmin.';

  @override
  String get garminPairStep1 => 'Na hodinkách otevřete widget GlucoBite.';

  @override
  String get garminPairStep2 => 'Na displeji se zobrazí osmiznakový kód.';

  @override
  String get garminPairStep3 =>
      'Opište ho sem do pole níže a klepněte na Spárovat.';

  @override
  String get garminPairCodeValidity =>
      'Kód platí 5 minut. Když vyprší, nechte si na hodinkách zobrazit nový.';

  @override
  String get notifHypoRiskTitle => 'Riziko hypoglykémie';

  @override
  String get notifHypoRiskSubtitle => 'CGM + IOB + Body Battery + Stres';

  @override
  String get notifHypoRiskDesc =>
      'Kombinuje více faktorů najednou: CGM trend, aktivní inzulín (IOB), Body Battery a stres. Upozornění při skóre ≥ 70/100. Max 1× za 30 min.\n⚕️ Toto není lékařský nástroj.';

  @override
  String get notifNightHypoPatternTitle => 'Noční hypo vzorec';

  @override
  String get notifNightHypoPatternSubtitle =>
      'Večerní bolus → noční hypoglykémie';

  @override
  String get notifNightHypoPatternDesc =>
      'Analyzuje 14denní historii: pokud ≥2× večerní bolus (18–22 h) předcházel noční hypoglykémii do 3 hodin, zobrazí varování. Max 1× za 24 h.\n⚕️ Toto není lékařský nástroj.';

  @override
  String get notifPizzaTitle => 'Pizza efekt připomínky';

  @override
  String get notifPizzaSubtitle =>
      'Druhá dávka u jídel se zpožděným vstřebáváním';

  @override
  String get notifPizzaDesc =>
      'Po potvrzení jídla s pizza efektem nastaví připomínku na doporučenou druhou dávku.\n⚠️ Toto není lékařský nástroj.';

  @override
  String get notifHypoPredictionTitle => 'Prediktivní hypo varování';

  @override
  String get notifHypoPredictionSubtitle =>
      'CGM trend + IOB → predikce za 30 min';

  @override
  String get notifHypoPredictionDesc =>
      'Upozorní, pokud CGM trend a aktivní inzulín ukazují na riziko hypoglykémie v dalších 30 minutách. Max 1× za 30 min.\n⚠️ Toto není lékařský nástroj.';

  @override
  String get notifPostMealSection => 'Kontrola po jídle';

  @override
  String get notifPostMealTitle => '🍽 Kontrola CGM 2 h po jídle';

  @override
  String get notifPostMealSubtitle =>
      'Upozorní vás, pokud je CGM po jídle mimo rozmezí (vysoké, klesající nebo hypo)';

  @override
  String get notifPostMealThresholdLabel => 'Hranice pro upozornění:';

  @override
  String notifPostMealThresholdDesc(String value) {
    return 'Upozornění přijde 2 h po jídle, pokud CGM > $value mmol/L.';
  }

  @override
  String get notifPostMealRecommendation =>
      'Doporučení: konzervativní 7,5 | standardní 10,0';

  @override
  String get notifBpIntervalLabel => 'Interval:';

  @override
  String notifBpIntervalDays(int count) {
    return '$count dní';
  }

  @override
  String get notifReminderTimeLabel => 'Čas připomínky:';

  @override
  String get notifDoseReminderSection => 'Připomínka dávky inzulínu';

  @override
  String get notifDoseReminderTitle => 'Denní připomínka dávky';

  @override
  String get notifDoseReminderSubtitle =>
      'Připomene aplikovat inzulín v nastavený čas';

  @override
  String z6PruhInfo(String zdroje) {
    return 'V telefonu není přihlášený žádný senzor ($zdroje) — hodnoty chodí jen ze serveru se zpožděním a alarmy se počítají z nich. Pro hodnoty v reálném čase se přihlaste: Menu → Senzor';
  }

  @override
  String z6PruhPoplach(String zdroje) {
    return 'Není přihlášený žádný senzor ($zdroje) — nefungují hodnoty v reálném čase ani alarmy. Přihlaste se: Menu → Senzor';
  }

  @override
  String z6NotifInfo(String zdroje) {
    return 'V telefonu není přihlášený žádný senzor ($zdroje) — hodnoty chodí jen ze serveru se zpožděním a alarmy se počítají z nich. Pro hodnoty v reálném čase se přihlaste: Menu → Senzor.';
  }

  @override
  String z6NotifPoplach(String zdroje) {
    return 'Není přihlášený žádný senzor ($zdroje) — nefungují hodnoty v reálném čase ani alarmy. Přihlaste se: Menu → Senzor.';
  }

  @override
  String get z6ZdrojeSpojka => 'ani';
}
