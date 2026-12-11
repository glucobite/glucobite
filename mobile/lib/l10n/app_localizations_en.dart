// ignore: unused_import
import 'package:intl/intl.dart' as intl;
import 'app_localizations.dart';

// ignore_for_file: type=lint

/// The translations for English (`en`).
class AppLocalizationsEn extends AppLocalizations {
  AppLocalizationsEn([String locale = 'en']) : super(locale);

  @override
  String get appTitle => 'GlucoBite';

  @override
  String get dashboardTitle => 'Dashboard';

  @override
  String get loginTitle => 'Login';

  @override
  String get settingsTitle => 'Settings';

  @override
  String get email => 'Email';

  @override
  String get password => 'Password';

  @override
  String get loginButton => 'Log in';

  @override
  String get wizardV2Disclaimer =>
      '⚕️ GlucoBite is a helper, not a doctor. Your diabetologist decides about treatment.';

  @override
  String get wizardV2WelcomeTitle => 'Welcome to GlucoBite';

  @override
  String get wizardV2WelcomeHow =>
      'GlucoBite collects glucose from your CGM, insulin from your pen and meals — it computes time in range (TIR), insulin on board (IOB) and trends, and alerts you to lows and highs, even in the background and at night.';

  @override
  String get wizardV2WelcomeDont1 =>
      'Does not replace a doctor or a glucometer';

  @override
  String get wizardV2WelcomeDont2 =>
      'Does not dose insulin — numbers are indicative, change treatment only with your doctor';

  @override
  String get wizardV2WelcomeIntro =>
      'We\'ll go through the setup together now. You can change anything later in the Menu.';

  @override
  String get wizardV2CgmTitle => 'Where do you get glucose from?';

  @override
  String get wizardV2CgmHow =>
      'A CGM (sensor) measures glucose automatically all the time. Without it the app works with manual entry, but you lose alarms and time in range (TIR).';

  @override
  String get wizardV2CgmLibreSub => 'Libre via LibreLinkUp (needs internet)';

  @override
  String get wizardV2CgmNone => 'I don\'t have one yet / set up later';

  @override
  String get wizardV2CgmNoneSub => 'You can add it anytime in Menu → Sensor';

  @override
  String get wizardV2CgmConnectTitle => 'Connect your sensor';

  @override
  String get wizardV2CgmConnectHow =>
      'Libre via LibreLinkUp (needs internet): glucose arrives from the LibreLinkUp cloud. Without internet no new data arrives — so keep the main alarms switched on in your sensor\'s app.';

  @override
  String get wizardV2CgmConnectWarn =>
      'LibreLinkUp needs a DIFFERENT e-mail than your main Libre account (tip: you+libre@gmail.com)';

  @override
  String get wizardV2CgmConnectLogin => 'Sign in to LibreLinkUp';

  @override
  String get wizardV2CgmConnectDone => 'LibreLinkUp connected ✓';

  @override
  String get wizardV2CgmConnectFailed =>
      'Sign-in failed. Check your e-mail and password.';

  @override
  String get wizardV2CgmConnectSkip =>
      'Once you have a sensor, connect it in Menu → Sensor. You can continue for now.';

  @override
  String get wizardV2CgmDexcomSub =>
      'Via Dexcom Share (cloud) — Dexcom ONE / ONE+ / G6 / G7';

  @override
  String get wizardV2CgmDexcomHow =>
      'You connect Dexcom right here — via Dexcom Share. The tile below also tells you what you need set up in the Dexcom app.';

  @override
  String get wizardV2BatteryWarn =>
      'Without a battery optimization exception the system will sleep the app and you\'ll miss night hypo alarms';

  @override
  String get wizardV2BatteryAllow => 'Allow background running';

  @override
  String get wizardV2BatteryGranted => 'Background running is allowed ✓';

  @override
  String get wizardV2BatteryTipsTitle => 'Tips for specific phones';

  @override
  String get wizardV2TargetTitle => 'Target glucose range';

  @override
  String get wizardV2TargetHow =>
      'The target is the range you want to be in as much as possible (TIR). Low/high glucose alerts are derived from it. Recommended: 3.9–10.0 mmol/L.';

  @override
  String get wizardV2TargetUnit => 'Unit';

  @override
  String get wizardV2TargetLow => 'Lower bound (target)';

  @override
  String get wizardV2TargetHigh => 'Upper bound (target)';

  @override
  String get wizardV2TargetWarn =>
      'Don\'t turn off the hypo alarm. Always confirm thresholds with your doctor.';

  @override
  String get wizardV2ThresholdsTitle => 'Trend thresholds';

  @override
  String get wizardV2ThresholdsWarn =>
      'Trend thresholds are an early warning, not a replacement for the low/high alarm.';

  @override
  String get wizardV2PenHow =>
      'With NovoPen 6 the app reads your dose over NFC — just tap the pen after injecting. Without a pen you log doses manually. Detailed setup (cartridge, needle change, long-acting insulin) is in Menu → Insulin Pens.';

  @override
  String get wizardV2ProfileTitle => 'Your profile';

  @override
  String get wizardV2ProfileHow =>
      'Weight, height and diagnosis date make the report more accurate. ICR and ISF are values from your diabetologist — without ICR the app cannot calculate a meal dose. You can add everything later in Menu → Patient profile.';

  @override
  String get wizardV2ProfileWeight => 'Weight (kg)';

  @override
  String get wizardV2ProfileHeight => 'Height (cm)';

  @override
  String get wizardV2ProfileOnset => 'T1D diagnosis date';

  @override
  String get wizardV2ProfileIsfSection => 'ISF — insulin sensitivity';

  @override
  String get wizardV2ProfileIsf => 'Manual ISF (mmol/L per 1 U)';

  @override
  String get wizardV2ProfileOptional =>
      'All optional — you can fill this later in Menu → Patient profile.';

  @override
  String get wizardV2SummaryTitle => 'Summary';

  @override
  String get wizardV2SummaryHow =>
      'Review your setup. Tap Done to finish onboarding — you can change everything later in the Menu.';

  @override
  String get wizardV2SummaryTarget => 'Target range';

  @override
  String get wizardV2SummaryThresholds => 'Trend thresholds (rise / fall)';

  @override
  String get wizardV2SummaryPen => 'Pen';

  @override
  String get wizardV2SummaryManual => 'manual entry';

  @override
  String get wizardV2ApptTitle => 'Doctor appointment';

  @override
  String get wizardV2ApptHow =>
      'Set your next appointment and the app reminds you 14 and 2 days ahead. Optional — you can add it later in Menu → Patient profile.';

  @override
  String get wizardV2ApptNone => 'No appointment set';

  @override
  String get wizardV2ApptReminders => 'We\'ll remind you 14 and 2 days ahead';

  @override
  String get wizardV2ApptPick => 'Pick date';

  @override
  String get wizardV2ApptChange => 'Change date';

  @override
  String get wizardV2ApptClear => 'Clear appointment';

  @override
  String get wizardV2SuppliesTitle => 'Supplies';

  @override
  String get wizardV2SuppliesHow =>
      'Enter how many sensors and insulin units you have in stock. The app tracks usage and warns you in time to reorder. Optional — you can add it in Menu → Supplies too.';

  @override
  String get wizardV2SuppliesEmpty => 'No supplies yet.';

  @override
  String get wizardV2SuppliesAddSensor => 'Sensors';

  @override
  String get wizardV2SuppliesSensor => 'Sensor';

  @override
  String get wizardV2SuppliesInsulin => 'Insulin';

  @override
  String get wizardV2BatteryTips =>
      'Xiaomi / Redmi / POCO (MIUI, HyperOS): turn on Autostart and set Battery to \"No restrictions\". Samsung: turn off \"Put unused apps to sleep\" and don\'t add GlucoBite to sleeping apps. Huawei / Honor: App launch → manage manually, turn everything on. Oppo / Realme / OnePlus: allow Autostart and background activity, lock GlucoBite in recent apps. Vivo: allow Autostart and high background power use. Names differ by system version — exact steps for your phone: dontkillmyapp.com.';

  @override
  String get wizardV2CgmLiveWaiting =>
      'Waiting for the first reading from your sensor… It usually arrives within five minutes of connecting.';

  @override
  String wizardV2CgmLiveSeen(String value, String unit) {
    return '✅ We can see you: $value $unit';
  }

  @override
  String wizardV2CgmLiveAt(String time) {
    return 'measured at $time';
  }

  @override
  String get wizardV2CgmConnectMissing =>
      'Please fill in both e-mail and password — sign-in needs them.';

  @override
  String get wizardV2PermTitle => 'So the app can wake you at night';

  @override
  String get wizardV2PermHow =>
      'An alarm can only sound if the app is allowed to send notifications and Android lets it run in the background. Please allow both.';

  @override
  String get wizardV2PermNotifLabel => 'Notifications';

  @override
  String get wizardV2PermNotifGranted => 'Allowed — alerts will reach you';

  @override
  String get wizardV2PermNotifMissing =>
      'Not allowed — no alert will reach you';

  @override
  String get wizardV2PermNotifAllow => 'Allow notifications';

  @override
  String get wizardV2PermBatteryLabel => 'Background running (battery)';

  @override
  String get wizardV2PermUnknown => 'Could not determine the status';

  @override
  String get wizardV2PermOptional =>
      'You can continue without allowing this. We will remind you at the end of the wizard.';

  @override
  String get wizardV2DndTitle => 'So Do Not Disturb cannot silence you';

  @override
  String get wizardV2DndHow =>
      'When your phone has Do Not Disturb on (or a night or sleep mode), it also mutes the low glucose alarm. The app can push that one alarm through — but your phone has to allow it once.';

  @override
  String get wizardV2DndLabel => 'Night alarm even in Do Not Disturb';

  @override
  String get wizardV2DndGranted =>
      'Allowed — a low glucose alarm will wake you even in Do Not Disturb';

  @override
  String get wizardV2DndMissing =>
      'Not allowed yet — with Do Not Disturb on, your phone will not wake you at night';

  @override
  String get wizardV2DndAllow => 'Open phone settings';

  @override
  String get wizardV2DndOff =>
      'This is switched off — with Do Not Disturb on, a low glucose alarm will not wake you at night';

  @override
  String get wizardV2DndEnable => 'Switch on';

  @override
  String get wizardV2DndStepsTitle => 'What you will see in the phone settings';

  @override
  String get wizardV2DndSteps =>
      '1. The system list “Do Not Disturb access” opens. 2. Find GlucoBite in it. 3. Switch it on. 4. Tap Back — the app checks the result itself and tells you how it went.';

  @override
  String get wizardV2DndNoScreen =>
      'This phone cannot open that screen on its own. Find it by hand: phone Settings → Notifications → Do Not Disturb access → GlucoBite.';

  @override
  String get wizardV2DndOnlyLow =>
      'Only a low glucose alarm gets through Do Not Disturb. High glucose and reminders will not wake you at night.';

  @override
  String get wizardV2DndTimingWarn =>
      '⚠️ Best do it now. The app prepares the night alarm only once it has this permission — granting it later may require restarting the app.';

  @override
  String get wizardV2TargetAlarmNote =>
      'This range also sets your alarms: the app alerts you when you drop below the lower bound or rise above the upper one. The narrower the range, the more alarms.';

  @override
  String get wizardV2ProfileSaved => 'Saved';

  @override
  String get wizardV2ProfileSaving => 'Saving…';

  @override
  String get wizardV2ProfileSaveFailed =>
      'Could not save. Please check your connection.';

  @override
  String get wizardV2ProfileRetry => 'Try again';

  @override
  String get wizardV2SummaryChecklist => 'What is done';

  @override
  String get wizardV2SummaryFix => 'Finish it';

  @override
  String wizardV2SummaryCgmOk(String sensor) {
    return '$sensor — connected, data is arriving';
  }

  @override
  String wizardV2SummaryCgmChosenOnly(String sensor) {
    return '$sensor — only selected, the connection does not work yet';
  }

  @override
  String get wizardV2SummaryCgmNone =>
      'No sensor — you will enter glucose manually';

  @override
  String get wizardV2SummaryNotifOk => 'Notifications are allowed';

  @override
  String get wizardV2SummaryNotifMissing =>
      'Notifications are not allowed — no alert will reach you';

  @override
  String get wizardV2SummaryBatteryOk => 'Background running is allowed';

  @override
  String get wizardV2SummaryBatteryMissing =>
      'Background running is not allowed — the system will sleep the app at night';

  @override
  String get wizardV2SummaryUnknown => 'Could not determine the status';

  @override
  String get wizardV2SummaryIcrOk => 'Dose calculator: ICR is filled in';

  @override
  String get wizardV2SummaryIcrMissing =>
      'ICR is missing — the app cannot calculate a meal dose';

  @override
  String get wizardV2SummaryDndOk =>
      'Do Not Disturb: the night low glucose alarm will wake you';

  @override
  String get wizardV2SummaryDndMissing =>
      'Do Not Disturb will silence the night low glucose alarm';

  @override
  String get wizardV2SummaryWarnHint =>
      'Items with a warning sign can be finished now with “Finish it”, or later in the Menu.';

  @override
  String get wizardV2SummarySettings => 'Your settings';

  @override
  String get wizardV2BackBlocked =>
      'Please finish the setup, it is only a few steps. The Done button at the end takes you into the app.';

  @override
  String wizardV2StepCounter(int current, int total) {
    return 'Step $current of $total';
  }

  @override
  String get wizardV2FinishEarly => 'Finish now';

  @override
  String get wizardV2FinishEarlyHint =>
      'The remaining steps are optional — you can complete them anytime in the Menu.';

  @override
  String get wizardV2LanguageHow =>
      'App language. You can change it anytime in Settings.';

  @override
  String get wizardV2ThresholdsUnitHint =>
      'Thresholds use the same unit you picked for the target range.';

  @override
  String get wizardV2ProfileFirstName => 'First name';

  @override
  String get wizardV2ProfileLastName => 'Last name';

  @override
  String get wizardV2ProfileNameHow =>
      'Your name is only used in the report for your doctor. Optional.';

  @override
  String get wizardV2ProfileIcrSection => 'ICR — insulin-to-carb ratio';

  @override
  String get wizardV2ProfileIcr => 'ICR manually (g of carbs per 1 U)';

  @override
  String get wizardV2ProfileValueHave =>
      'I have the value from my doctor — I will enter it';

  @override
  String get wizardV2ProfileValueNotNow => 'I do not have it right now';

  @override
  String get wizardV2ProfileIcrAck =>
      'I understand the app will not calculate a meal dose for me.';

  @override
  String get wizardV2ProfileIcrGateChoose =>
      'No option is selected for ICR. Pick one — either enter the value, or confirm you do not have it yet.';

  @override
  String get wizardV2ProfileIcrGateValue =>
      'Please enter the ICR value, or pick the option that you do not have it right now.';

  @override
  String get wizardV2ProfileIcrGateAck =>
      'Please tick the confirmation that you understand what this means.';

  @override
  String get wizardV2ProfileIcrChoose =>
      'Pick one of the options. Until you enter ICR, the app will not calculate a meal dose.';

  @override
  String get wizardV2ProfileIcrNoValue =>
      'Understood. Until you add ICR, the app will NOT calculate a meal dose — you can still log the meal and enter the dose yourself. We never substitute a default value; someone else\'s ICR is worse than none. Add it any time in Menu → Patient profile.';

  @override
  String get wizardV2ProfileIsfChoose =>
      'Pick one of the options. Without ISF the app will not add a correction for your current glucose.';

  @override
  String get wizardV2ProfileIsfNoValue =>
      'Understood. Without ISF the app will not add a correction for your current glucose; the meal dose is still calculated. Add it any time in Menu → Patient profile.';

  @override
  String get wizardV2ProfileIsfHelpTitle => 'What is ISF?';

  @override
  String get wizardV2ProfileIsfHelpBody =>
      'ISF (insulin sensitivity factor) says how much your glucose drops after 1 unit of insulin. Your diabetologist has the value. The automatic estimate (rule of 100 / TDD) needs several weeks of your records — at the start the app has nothing to compute it from.';

  @override
  String get wizardV2ProfileIcrHelpTitle => 'What is ICR?';

  @override
  String get wizardV2ProfileIcrHelpBody =>
      'ICR (insulin-to-carb ratio) says how many grams of carbs are covered by 1 unit of insulin. Without it the app has nothing to compute a meal dose from. Your diabetologist has the value. The automatic estimate (rule of 500 / TDD) needs several weeks of your records — at the start it will not calculate a meal dose at all. Typical values are 8 to 15 g per unit, but copy your own; do not guess.';

  @override
  String get wizardV2RescueTitle => 'How you treat hypoglycaemia';

  @override
  String get wizardV2RescueHow =>
      'Pick what you carry for a low. During treatment two taps are then enough and the app records how many grams you ate.';

  @override
  String get wizardV2RescueWarn =>
      'Carbs from hypo treatment NEVER enter the suggested dose — they are only recorded.';

  @override
  String get wizardV2RescueOptional =>
      'Optional — you can add items later in Menu → What I treat hypoglycaemia with.';

  @override
  String get wizardV2RescueUnavailable =>
      'Suggestions could not be loaded right now. You can add items anytime in Menu → What I treat hypoglycaemia with.';

  @override
  String get wizardV2SensorLifeTitle => 'Sensor lifetime';

  @override
  String get wizardV2SensorLifeHow =>
      'Confirm when you applied the sensor and how long it lasts. The app then shows a countdown and reminds you to replace it in time.';

  @override
  String get wizardV2SensorLifeStart => 'Applied';

  @override
  String get wizardV2SensorLifeDays => 'Lifetime (days)';

  @override
  String get wizardV2SensorLifeSave => 'Record sensor';

  @override
  String get wizardV2SensorLifeSaved => 'Saved — the countdown is running.';

  @override
  String get wizardV2SensorLifeExisting =>
      'The sensor is already recorded and the countdown is running. No need to enter it again.';

  @override
  String get wizardV2SensorLifeOptional =>
      'Optional — you can enter it later on the sensor card.';

  @override
  String get wizardV2SensorLifeFailed => 'Could not save. Please try again.';

  @override
  String get wizardV2PenSubtypeLabel => 'Which rapid insulin is in your pen?';

  @override
  String get wizardV2PenSubtypeHow =>
      'Fiasp acts faster than NovoRapid. The app uses the type to compute how much insulin is still active in your body (IOB).';

  @override
  String get wizardV2PenSubtypeUnset => 'Not set';

  @override
  String get wizardV2NextTitle => 'What now?';

  @override
  String get wizardV2NextHow => 'All set. Here is what happens next.';

  @override
  String get wizardV2Next1 =>
      'Your first sensor reading shows up on the dashboard within a few minutes.';

  @override
  String get wizardV2Next2 =>
      'Log your first meal — the app learns from it and counts the carbs for you.';

  @override
  String get wizardV2Next3 =>
      'Doses are read from the pen by holding it to the phone, or you enter them manually.';

  @override
  String get wizardV2Next4 =>
      'Anything from this wizard can be changed in the Menu, and the wizard can be run again.';

  @override
  String get registerTitle => 'Create account';

  @override
  String get registerDesc =>
      'Enter your e-mail and password. After creating the account you\'ll sign in and go through the initial setup.';

  @override
  String get registerButton => 'Create account';

  @override
  String get registerLink => 'No account? Sign up';

  @override
  String get registerHaveAccount => 'I already have an account – sign in';

  @override
  String get registerSuccessTitle => 'Your account is ready';

  @override
  String get registerSuccessBody =>
      'If the e-mail is new, the account was created. Please sign in now.';

  @override
  String get registerFailed =>
      'Registration could not be completed. Please try again.';

  @override
  String get registerUnavailable => 'Registration is not available yet.';

  @override
  String get registerInvalidEmail => 'Enter a valid e-mail.';

  @override
  String get registerPasswordMinLength =>
      'Password must be at least 8 characters.';

  @override
  String get registerPasswordHelper =>
      'At least 8 characters. Common passwords (e.g. 12345678 or password1) are rejected by the server.';

  @override
  String get passwordConfirm => 'Confirm password';

  @override
  String get registerInviteCodeLabel => 'Invite code (study)';

  @override
  String get registerInviteCodeHelper =>
      'If you have an invite code for the study, enter it here.';

  @override
  String get logoutButton => 'Log out';

  @override
  String get logoutConfirmTitle => 'Log out?';

  @override
  String get logoutConfirmAlarms =>
      'Low and high glucose alarms will stop. Until you log in again, the app will not alert you — not even at night.';

  @override
  String get logoutConfirmListIntro => 'What else happens:';

  @override
  String get logoutConfirmBgOff =>
      'Background CGM monitoring turns off. It turns back on after your next login.';

  @override
  String get logoutConfirmPhotos =>
      'Photos of meals in the catalogue are deleted from this phone. Those already uploaded to the server come back after you log in; a photo taken offline that has not been uploaded yet is lost.';

  @override
  String get logoutConfirmDataStays =>
      'Your records (glucose, doses, meals) stay on this phone.';

  @override
  String get logoutConfirmCgmStays =>
      'Your Libre / Dexcom connection stays saved, you will not have to set it up again.';

  @override
  String get logoutConfirmNeedsInternet =>
      'You need an internet connection to log back in.';

  @override
  String get logoutConfirmOtherAccount =>
      'If you then log in with a DIFFERENT account, the current account\'s local data is deleted from this phone.';

  @override
  String get language => 'Language';

  @override
  String get darkMode => 'Dark mode';

  @override
  String get lightMode => 'Light mode';

  @override
  String get systemMode => 'System';

  @override
  String get noData => 'No data yet';

  @override
  String get fieldRequired => 'This field is required';

  @override
  String get loginFailed => 'Login failed. Please check your credentials.';

  @override
  String get loginServerNedostupny =>
      'The server is not responding. Check your internet connection and VPN (e.g. Tailscale) and try again. Your password is probably fine.';

  @override
  String get quickAddTitle => 'Add meal';

  @override
  String get historyTitle => 'History';

  @override
  String get selectMeal => 'Select meal';

  @override
  String get portion => 'Portion';

  @override
  String get time => 'Time';

  @override
  String get note => 'Note';

  @override
  String get noteOptional => 'optional...';

  @override
  String get save => 'Save';

  @override
  String get saved => 'Saved';

  @override
  String get allCategories => 'All';

  @override
  String get favorites => 'Favorites';

  @override
  String pendingSync(int count) {
    return '$count pending';
  }

  @override
  String get mealSaved => 'Meal saved';

  @override
  String get noMealsFound => 'No meals found';

  @override
  String get searchMeals => 'Search meals...';

  @override
  String get noHistory => 'No meal events yet';

  @override
  String get duplicateWarning => 'This meal was already added recently';

  @override
  String get syncing => 'Syncing…';

  @override
  String lastSyncAgo(String time) {
    return 'Sync: $time ago';
  }

  @override
  String get lastSyncNever => 'Not synced yet';

  @override
  String get currentGlucose => 'Current glucose';

  @override
  String get noCgmData => 'No CGM data';

  @override
  String get now => 'Now';

  @override
  String get tirInRange => 'In range';

  @override
  String get tirBelow => 'Below';

  @override
  String get tirAbove => 'Above';

  @override
  String get wizardWelcomeTitle => 'Welcome to GlucoBite';

  @override
  String get wizardWelcomeSubtitle => 'Let\'s set up the app in a few steps.';

  @override
  String get wizardLanguageLabel => 'Choose language';

  @override
  String get wizardBack => 'Back';

  @override
  String get wizardNext => 'Next';

  @override
  String get wizardSkip => 'Skip';

  @override
  String get wizardFinish => 'Finish';

  @override
  String get wizardGlucoseTitle => 'Glucose targets';

  @override
  String get wizardGlucoseSubtitle =>
      'Set your preferred units and target range.';

  @override
  String get wizardUnitLabel => 'Units';

  @override
  String wizardTargetLow(String value, String unit) {
    return 'Lower limit: $value $unit';
  }

  @override
  String wizardTargetHigh(String value, String unit) {
    return 'Upper limit: $value $unit';
  }

  @override
  String get wizardRangePreview => 'Target range preview';

  @override
  String get wizardPenTitle => 'Insulin pen';

  @override
  String get wizardPenSubtitle => 'Select your insulin pen type.';

  @override
  String get wizardSensorTitle => 'CGM sensor';

  @override
  String get wizardSensorSubtitle => 'Select your continuous glucose monitor.';

  @override
  String get wizardSensorComingSoon => 'Coming soon';

  @override
  String get wizardSensorNone => 'No sensor';

  @override
  String get wizardSensorNoneDesc => 'Manual glucose entry';

  @override
  String get wizardDoneTitle => 'All set!';

  @override
  String get wizardDoneSubtitle => 'You can change these settings anytime.';

  @override
  String get settingsProfileSection => 'Profile';

  @override
  String get settingsGlucoseSection => 'Glucose';

  @override
  String get settingsPenConfigAdd => 'Add pen';

  @override
  String get settingsPenConfigName => 'Name';

  @override
  String get settingsPenConfigTypeRapid => 'Rapid';

  @override
  String get settingsPenConfigTypeLong => 'Long-acting';

  @override
  String get settingsPenConfigDelete => 'Delete';

  @override
  String get settingsPenConfigPenId => 'Pen ID';

  @override
  String get settingsPrivacySection => 'Privacy';

  @override
  String get settingsTheme => 'Theme';

  @override
  String get settingsBiometricAuth => 'Biometric login';

  @override
  String get settingsBiometricAuthDesc => 'Use fingerprint or face to unlock';

  @override
  String get settingsRerunWizard => 'Re-run setup wizard';

  @override
  String get debugTitle => 'Developer';

  @override
  String get debugAppInfo => 'App info';

  @override
  String get debugConfigFlags => 'Config flags';

  @override
  String get debugSyncSection => 'Sync';

  @override
  String get debugPendingSync => 'Pending sync items';

  @override
  String get debugLastSync => 'Last successful sync';

  @override
  String get debugSyncNow => 'Sync Now';

  @override
  String get debugLocalDb => 'Local database';

  @override
  String get forgotPasswordLink => 'Forgot your password?';

  @override
  String get forgotPasswordTitle => 'Reset password';

  @override
  String get forgotPasswordDesc =>
      'Enter your email address and we will send you a reset link.';

  @override
  String get forgotPasswordSend => 'Send';

  @override
  String get forgotPasswordSent =>
      'If the email exists, a reset link has been sent.';

  @override
  String get recentRecords => 'Recent records';

  @override
  String get insulinAddDose => 'Add dose';

  @override
  String get insulinAmount => 'Amount';

  @override
  String get insulinType => 'Type';

  @override
  String get insulinTypeRapid => 'Rapid (bolus)';

  @override
  String get insulinTypeLong => 'Long (basal)';

  @override
  String get insulinName => 'Insulin name';

  @override
  String get insulinNoData => 'No insulin data yet';

  @override
  String get insulinDoseSaved => 'Insulin dose saved';

  @override
  String get aboutSection => 'About the app';

  @override
  String get aboutVersion => 'Version';

  @override
  String get aboutNewerVersionAvailable =>
      'A newer version is available. Ask your server administrator for the new APK.';

  @override
  String aboutNewerVersionDetail(String version) {
    return 'Latest version: $version';
  }

  @override
  String newerVersionNoticeTitle(String version) {
    return 'Version $version is available';
  }

  @override
  String get newerVersionNoticeDownload => 'Download';

  @override
  String get newerVersionNoticeDismiss => 'Dismiss';

  @override
  String p3ServerReleaseNotice(String version) {
    return 'A new GlucoBite server version $version is available. The server administrator installs updates.';
  }

  @override
  String get p3ServerReleaseNotes => 'What\'s new';

  @override
  String get newerVersionNoticeAskAuthor =>
      'Ask the author for the download link';

  @override
  String get aboutContact => 'Contact';

  @override
  String get aboutPrivacyPolicy => 'Privacy policy';

  @override
  String get wizardPenInfoNovoPen6 =>
      'Hold the pen against the phone to read doses. Supports NovoPen 6 and NovoPen Echo Plus.';

  @override
  String get debugSyncResult => 'Sync result';

  @override
  String get loginPasswordFallback => 'or log in with password';

  @override
  String get insulinApplicationTime => 'Application time';

  @override
  String get settingsAlertRisingThreshold => 'Alert when rising to';

  @override
  String get settingsAlertFallingThreshold => 'Alert when falling to';

  @override
  String get settingsDefaultChartRange => 'Default chart range';

  @override
  String get privacyPolicyText =>
      'The full privacy policy is published by the operator of the server the app is connected to. It could not be loaded right now — please try again once the server is reachable.\n\nYou can download a copy of your data at any time and delete your account including its data in Menu → Settings → My data and account.';

  @override
  String get resetPasswordTitle => 'Reset Password';

  @override
  String get resetPasswordDesc => 'Enter your new password.';

  @override
  String get resetPasswordNew => 'New password';

  @override
  String get resetPasswordConfirm => 'Confirm password';

  @override
  String get resetPasswordMismatch => 'Passwords do not match';

  @override
  String get resetPasswordMinLength =>
      'Password must be at least 8 characters.';

  @override
  String get resetPasswordSubmit => 'Set password';

  @override
  String get resetPasswordSuccess =>
      'Password successfully changed. You can now log in.';

  @override
  String get resetPasswordInvalidToken =>
      'The link is invalid or has expired. Request a new password reset.';

  @override
  String get resetPasswordFailed => 'Password reset failed. Please try again.';

  @override
  String get forgotPasswordHaveCode => 'I have a code';

  @override
  String get resetPasswordCodeDesc =>
      'Enter the password reset code (from the email or from your server administrator) and a new password.';

  @override
  String get resetPasswordCodeLabel => 'Password reset code';

  @override
  String get resetPasswordCodeHint =>
      'The code is long – paste it from the clipboard. You can also paste the whole link.';

  @override
  String get resetPasswordCodeInvalid =>
      'The code is invalid or has already been used. Check it, or request a new one.';

  @override
  String get resetPasswordCodeExpired =>
      'The code has expired. Request a new one (by email or from your server administrator).';

  @override
  String get mealsCatalogTitle => 'Meals Catalog';

  @override
  String get mealsCatalogSearch => 'Search meals…';

  @override
  String get mealsCatalogAdd => 'Add meal';

  @override
  String get mealsCatalogEdit => 'Edit';

  @override
  String get mealsCatalogDelete => 'Delete';

  @override
  String get mealsCatalogDeleteTitle => 'Delete meal';

  @override
  String mealsCatalogDeleteConfirm(String name) {
    return 'Are you sure you want to delete \"$name\"?';
  }

  @override
  String get mealRestoreTitle => 'Restore deleted meal?';

  @override
  String mealRestoreBody(String name) {
    return 'You deleted the meal »$name« earlier. Do you want to restore it?';
  }

  @override
  String get mealRestoreRestore => 'Restore';

  @override
  String get mealRestoreKeepDeleted => 'Keep deleted';

  @override
  String get mealsCatalogName => 'Meal name';

  @override
  String get mealsCatalogDefaultPortion => 'Default portion';

  @override
  String get mealsCatalogUnit => 'Unit';

  @override
  String get wizardThresholdsExplanation =>
      'The target range from the previous step tells the app when you are low or high. Trend thresholds warn you earlier — while you are still approaching the boundary. With the default target 3.9–10.0 mmol/L it makes sense to warn when falling to 4.5 and rising to 6.5.';

  @override
  String get settingsPenConfigColor => 'Pen color';

  @override
  String get settingsPenColorBlue => 'Blue';

  @override
  String get settingsPenColorGrey => 'Grey';

  @override
  String get wizardLluTitle => 'LibreLinkUp Connection';

  @override
  String get wizardLluSubtitle =>
      'Libre via LibreLinkUp (needs internet). GlucoBite receives glucose from the cloud through LibreLinkUp; your main alarms come from the sensor\'s app.';

  @override
  String get wizardLluWarning =>
      'LibreLinkUp requires a DIFFERENT email than your FreeStyle Libre account.\nTip: If you have Gmail, use:\n  Libre app: you@gmail.com\n  LibreLinkUp: you+libre@gmail.com\n  (emails go to the same inbox)';

  @override
  String get wizardLluEmail => 'LibreLinkUp email';

  @override
  String get wizardLluPassword => 'LibreLinkUp password';

  @override
  String get wizardLluLogin => 'Sign in to LibreLinkUp';

  @override
  String get wizardLluStatusNotLoggedIn => 'Not signed in';

  @override
  String get wizardLluStatusLoggedIn => 'Signed in';

  @override
  String get wizardLluStatusLoggingIn => 'Signing in...';

  @override
  String get wizardLluSkip => 'Skip — set up later';

  @override
  String get wizardLluLoginFailed => 'Sign in failed';

  @override
  String get dashboardEmptyTitle => 'No CGM data';

  @override
  String get dashboardEmptySubtitle => 'Connect a CGM source in Menu → Sensor';

  @override
  String get dashboardEmptySetupLlu => 'Set up LibreLinkUp';

  @override
  String get settingsCgmSection => 'CGM Connection';

  @override
  String get settingsConnectionMode => 'Connection mode';

  @override
  String get settingsLluCredentials => 'LibreLinkUp Sign-in';

  @override
  String get settingsLluEmail => 'Email';

  @override
  String get settingsLluPassword => 'Password';

  @override
  String get settingsLluLogin => 'Sign in';

  @override
  String get settingsLluLogout => 'Sign out';

  @override
  String get settingsLluConnected => 'Connected';

  @override
  String get settingsLluDisconnected => 'Not connected';

  @override
  String get cgmSourceLibreApi => 'Libre API';

  @override
  String get cgmSourceBle => 'BLE';

  @override
  String get cgmSourceNfc => 'NFC';

  @override
  String cgmAgo(int minutes) {
    return '$minutes min ago';
  }

  @override
  String get drawerManualGlucose => 'Enter glucose manually';

  @override
  String get drawerSensor => 'Sensor';

  @override
  String get drawerInsulinPens => 'Insulin Pens';

  @override
  String get insulinHistoryToday => 'Today';

  @override
  String get insulinHistoryYesterday => 'Yesterday';

  @override
  String get insulinStatsWeek => 'Week';

  @override
  String get insulinStatsMonth => 'Month';

  @override
  String get insulinStats3Months => '3 Months';

  @override
  String get insulinStatsRapidTitle => 'Rapid Insulin';

  @override
  String get insulinStatsLongTitle => 'Long-Acting Insulin';

  @override
  String get gmiPoznamkaMaloDat =>
      'GMI is calculated from 10 days with ≥ 70% data.';

  @override
  String gmiPoznamkaMaloDatDny(String days) {
    return 'GMI is calculated from 10 days with ≥ 70% data (now $days).';
  }

  @override
  String gmiPoznamkaOrientacni(String percent, String mmolmol) {
    return 'GMI $percent% ($mmolmol mmol/mol) is indicative — fewer than 14 days with ≥ 70% data.';
  }

  @override
  String gmiPoznamkaOk(String percent, String mmolmol) {
    return 'GMI $percent% ($mmolmol mmol/mol) — an estimate of HbA1c from CGM; compare it with the HbA1c target from your doctor.';
  }

  @override
  String get insulinStatsAvg => 'Average';

  @override
  String get insulinStatsTotal => 'Total';

  @override
  String get insulinStatsDay => 'day';

  @override
  String get insulinStatsPrimeNote =>
      'Doses marked as pen priming are excluded from calculations.';

  @override
  String get notificationsTitle => 'Notifications';

  @override
  String get nfcScanClose => 'Close';

  @override
  String get manualGlucoseSaved => 'Glucose saved';

  @override
  String get wizardSensorLibre2PlusBle =>
      'Libre via LibreLinkUp (needs internet)';

  @override
  String get wizardPenNovoPen6Desc => 'NFC smart pen with dose memory ✅';

  @override
  String get wizardPenEchoPlusComingSoon => 'Support being prepared';

  @override
  String get wizardPenNoneManual => 'No pen / manual entry';

  @override
  String get wizardPenNoneManualDesc =>
      'I will enter doses manually or set up pen later';

  @override
  String get penAddFirstMessage =>
      'Before scanning doses, you need to add a pen in settings. The app needs to know the insulin type (rapid/long) assigned to the pen.';

  @override
  String get penAddFirstAction => 'Add pen →';

  @override
  String get cancel => 'Cancel';

  @override
  String get nfcScanHoldPenExtended =>
      'Hold the pen against the back of the phone and keep it there until doses load.';

  @override
  String get errorGeneric => 'An error occurred. Please try again.';

  @override
  String get insulinPensInfo =>
      'Add your insulin pens. After adding, you can scan doses via NFC.';

  @override
  String get insulinPensEmpty => 'No pens configured';

  @override
  String get insulinTypeLabel => 'Insulin type';

  @override
  String get insulinPen => 'Pen';

  @override
  String get sensorSerial => 'Serial number';

  @override
  String get sensorConnectionStatus => 'Connection status';

  @override
  String get sensorDataSource => 'Data source';

  @override
  String get sensorNotConnected => 'Not connected';

  @override
  String get sensorPollingActive => 'Active';

  @override
  String get sensorPollingStopped => 'Stopped';

  @override
  String get sensorLifetime => 'Sensor lifetime';

  @override
  String get sensorActivated => 'Activated';

  @override
  String get sensorExpires => 'Expires';

  @override
  String get sensorCurrentValue => 'Current value';

  @override
  String get sensorUpdated => 'Updated';

  @override
  String get sensorStatsToday => 'Today\'s statistics';

  @override
  String get sensorAvg => 'Average';

  @override
  String get sensorRefresh => 'Refresh data';

  @override
  String get notifCgmAlarmsSection => 'CGM alerts';

  @override
  String get notifHighThreshold => 'High glucose';

  @override
  String get notifLowThreshold => 'Low glucose';

  @override
  String get notifSignalLoss => 'Signal loss';

  @override
  String get notifSignalLossDesc => 'Alert after >15 min without data';

  @override
  String get notifBgServiceRunning => '✅ Running';

  @override
  String get notifBgServiceStopped => '⏹️ Stopped';

  @override
  String get openSettings => 'Open settings';

  @override
  String get notifLowGlucose => 'Low glucose alarm';

  @override
  String get notifLowGlucoseDesc => 'Alert when glucose drops below threshold';

  @override
  String get notifHighGlucose => 'High glucose alarm';

  @override
  String get notifHighGlucoseDesc => 'Alert when glucose exceeds threshold';

  @override
  String get notifRising => 'Glucose above threshold and rising';

  @override
  String get notifRisingDesc => 'Glucose is rising';

  @override
  String get notifFalling => 'Glucose below threshold and falling';

  @override
  String get notifFallingDesc => 'Glucose is falling';

  @override
  String get notifRapidRise => 'Rapid rise';

  @override
  String get notifRapidRiseDesc => 'Glucose rising rapidly';

  @override
  String get notifThreshold => 'Threshold';

  @override
  String get notifDelay => 'Delay';

  @override
  String get backgroundMonitoring => 'Background monitoring';

  @override
  String get comingSoon => 'Coming soon';

  @override
  String get comingSoonDesc =>
      'This feature will be available in the next version of GlucoBite.';

  @override
  String get plannedIntegrations => 'Planned integrations:';

  @override
  String get notifRisingThreshold => 'Rising rate threshold';

  @override
  String get notifFallingThreshold => 'Falling rate threshold';

  @override
  String get notifRapidRiseThreshold => 'Rapid rise threshold';

  @override
  String get notifSlowFallThreshold => 'Slow fall threshold';

  @override
  String get notifRapidFall => 'Rapid fall';

  @override
  String get notifRapidFallDesc => 'Glucose falling rapidly';

  @override
  String get notifRapidFallThreshold => 'Rapid fall threshold';

  @override
  String get customColor => 'Custom';

  @override
  String get selectColor => 'Select color';

  @override
  String get settingsBackgroundSection => 'Background';

  @override
  String get addPenWizardTitle => 'Add pen';

  @override
  String get addPenStepName => 'Name your pen';

  @override
  String get addPenStepType => 'What type of insulin does this pen contain?';

  @override
  String get addPenTypeMixed => 'Mixed';

  @override
  String get addPenTypeMixedDesc => 'Combined insulin';

  @override
  String get addPenStepColor => 'Choose pen color';

  @override
  String get addPenStepScan => 'Scan pen via NFC';

  @override
  String get addPenStartScan => 'Start scanning';

  @override
  String get addPenScanDone => 'Loaded';

  @override
  String get addPenNewDoses => 'new doses';

  @override
  String get addPenScanNoDoses => 'No new doses';

  @override
  String get addPenDuplicateSkipped => 'duplicates skipped';

  @override
  String get addPenRetryScan => 'Try again';

  @override
  String get addPenBack => 'Back';

  @override
  String get addPenNext => 'Next';

  @override
  String get addPenSkipScan => 'Skip scan';

  @override
  String get addPenFinish => 'Done';

  @override
  String get iobTitle => 'Active Insulin (IOB)';

  @override
  String get iobDisclaimer => '⚠️ Estimate — rapid insulin only';

  @override
  String get navOverview => 'Overview';

  @override
  String get navStatistics => 'Statistics';

  @override
  String get navInsulin => 'Insulin';

  @override
  String get navScan => 'Scan';

  @override
  String get navFood => 'Food';

  @override
  String get appointmentReminderTitle => 'Doctor\'s appointment';

  @override
  String get appointmentReminder14Body =>
      'Your doctor\'s appointment is in 14 days.';

  @override
  String get appointmentReminder2Body =>
      'Your doctor\'s appointment is in 2 days.';

  @override
  String get appointmentCardTitle => 'Next appointment';

  @override
  String appointmentInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'in $count days',
      one: 'in $count day',
    );
    return '$_temp0';
  }

  @override
  String get appointmentToday => 'Today';

  @override
  String get appointmentTomorrow => 'Tomorrow';

  @override
  String get appointmentPast => 'Appointment has passed';

  @override
  String get appointmentSetLabel => 'Next appointment date';

  @override
  String get appointmentClear => 'Clear appointment';

  @override
  String get suppliesTitle => 'Supplies';

  @override
  String get supplyMenuSubtitle => 'Insulin · sensors';

  @override
  String get supplyInsulin => 'Insulin';

  @override
  String get supplySensor => 'Sensors';

  @override
  String get supplyAdd => 'Add supply';

  @override
  String get supplyNewTitle => 'New supply';

  @override
  String get supplyEditTitle => 'Edit supply';

  @override
  String get supplyLabel => 'Label (optional)';

  @override
  String get supplyLabelHint => 'e.g. Fiasp / Libre 2';

  @override
  String get supplyQuantity => 'Quantity in stock';

  @override
  String get supplyDaysPerSensor => 'Days per sensor';

  @override
  String get supplyUnitsPerPen => 'Units (IU) per pen';

  @override
  String get supplyThresholdSensor => 'Warn when count ≤';

  @override
  String get supplyThresholdInsulinDays => 'Warn when days left ≤';

  @override
  String get supplyUsedOne => '−1 · Used one';

  @override
  String get supplyDelete => 'Delete';

  @override
  String get supplySave => 'Save';

  @override
  String get supplyCancel => 'Cancel';

  @override
  String get supplyRunningLow => 'Running low';

  @override
  String get supplyEmpty =>
      'No supplies yet. Add insulin or sensors and the app will warn you before you run out.';

  @override
  String get supplyLoadError => 'Could not load supplies';

  @override
  String get supplyReserveUnknown => 'Insulin usage not known yet';

  @override
  String get supplyRemaining => 'Remaining';

  @override
  String supplySensorsCount(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count sensors',
      one: '$count sensor',
    );
    return '$_temp0';
  }

  @override
  String supplyLastsApprox(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'lasts ~$count days',
      one: 'lasts ~$count day',
    );
    return '$_temp0';
  }

  @override
  String get supplyLowNotifTitle => 'Supplies running low';

  @override
  String supplyLowNotifBody(String label, int count) {
    return 'Running low: $label ($count). Order more.';
  }

  @override
  String get supplyDashboardTitle => 'Supplies running low';

  @override
  String get rescueItemsTitle => 'What I treat hypoglycaemia with';

  @override
  String get rescueItemsMenuSub => 'Your supplies · grams · sugar type';

  @override
  String get rescueEduTitle => 'Why dextrose?';

  @override
  String get rescueEduBody =>
      'Dextrose (glucose) goes straight into the blood. Ordinary sugar (sucrose) has to be split by the body first, so it works later. When you can choose, reach for dextrose.';

  @override
  String get rescueItemsIntro =>
      'Set up what you treat hypoglycaemia with. Then you record it in two taps — you enter the number of pieces, the app works out the grams.';

  @override
  String get rescueItemsEmpty =>
      'Nothing here yet. Add what you treat hypoglycaemia with.';

  @override
  String get rescueSuggestionsLabel => 'Suggestions to add';

  @override
  String get rescueMyItemsLabel => 'My items';

  @override
  String get rescueAddCustom => 'Add your own item';

  @override
  String get rescueItemName => 'Name';

  @override
  String get rescueItemUnitLabel => 'Name of one piece';

  @override
  String get rescueItemUnitHint => 'cube · tablet · sweet · 100 ml';

  @override
  String get rescueItemGrams => 'Carbs per piece (g)';

  @override
  String get rescueItemGramsHint => 'copy from the packaging';

  @override
  String get rescueItemGramsMissing => 'Add the grams';

  @override
  String get rescueItemGramsUnverified => 'Check the packaging';

  @override
  String get rescueItemGramsVerify => 'I checked the grams on the packaging';

  @override
  String get rescueItemCarbType => 'Sugar type';

  @override
  String get rescueCarbGlucose => 'Dextrose (glucose)';

  @override
  String get rescueCarbSucrose => 'Ordinary sugar (sucrose)';

  @override
  String get rescueCarbMixed => 'Mixed (honey, juice)';

  @override
  String get rescueCarbOther => 'Other';

  @override
  String get rescueItemIsDefault => 'Default — offered first';

  @override
  String get rescueItemDefaultBadge => 'default';

  @override
  String get rescueItemDelete => 'Delete item';

  @override
  String rescueItemDeleteConfirm(String name) {
    return 'Delete “$name”? Earlier treatment records stay unchanged.';
  }

  @override
  String get rescueItemSave => 'Save';

  @override
  String get rescueItemNameRequired => 'Add a name';

  @override
  String rescuePerUnit(String grams, String unit) {
    return '$grams g / $unit';
  }

  @override
  String get rescueGramsUnknown => 'grams not set';

  @override
  String get rescueTitle => 'Hypoglycaemia treatment';

  @override
  String rescueTitleWithCgm(String value) {
    return 'Hypoglycaemia treatment ($value mmol/L)';
  }

  @override
  String get rescueHowMany => 'How many pieces?';

  @override
  String get rescueOtherAmount => 'Another amount';

  @override
  String get rescueOtherTreatment => 'Something else this time';

  @override
  String get rescueGramsTotal => 'Carbs in total (g)';

  @override
  String get rescueJustRecord => 'Record without an amount';

  @override
  String get rescueSetupPrompt => 'Set up what I treat with';

  @override
  String get rescueSaved => 'Treatment recorded';

  @override
  String get rescueSavedOffline =>
      'Saved offline — will be sent once connected';

  @override
  String rescueSaveError(String error) {
    return 'Saving failed: $error';
  }

  @override
  String get rescueTimeLabel => 'Time';

  @override
  String get rescueNoteLabel => 'Note (optional)';

  @override
  String get rescueNoteHint => 'e.g. juice · it sorted itself out';

  @override
  String get rescueNoteDialogTitle => 'Note about the treatment';

  @override
  String get rescueNoteSaved => 'Note saved';

  @override
  String get rescueCancel => 'Cancel';

  @override
  String get rescueSave => 'Save';

  @override
  String rescueRecentDisclaimer(int minutes) {
    return 'You treated hypoglycaemia $minutes min ago. The current rise may come from that — consider whether you really need a correction. (The app does not change the dose itself.)';
  }

  @override
  String get pizzaEffectSectionTitle => 'Pizza effect (second rise)';

  @override
  String get pizzaEffectIntro =>
      'Do you know this meal makes you correct again a while later? Enter it here and the app will remind you to check. It will not change the number of units — those are still calculated only from measured data.';

  @override
  String get pizzaEffectSwitch => 'This meal has a second rise';

  @override
  String get pizzaEffectDelayLabel => 'How long after the meal (min)';

  @override
  String get pizzaEffectDelayHint => '20–300 min, for example 60';

  @override
  String get pizzaEffectSourceDeclared => 'entered by you';

  @override
  String get pizzaEffectSourceDetected => 'measured by the app';

  @override
  String get pizzaEffectSourceBoth => 'your entry and the measurement';

  @override
  String pizzaEffectAgreement(int measured) {
    return 'Your estimate matches — the app measures ~$measured min in your data.';
  }

  @override
  String pizzaEffectConflictTiming(int declared, int measured) {
    return 'You say $declared min, the app measures ~$measured min in your data. Your value still applies — you decide what to do.';
  }

  @override
  String get pizzaEffectConflictAppSees =>
      'You say this meal has no second rise, but the app does see one in the measured data. Your setting still applies.';

  @override
  String get pizzaEffectConflictAppMisses =>
      'You say there is a second rise, but the app does not see one in the measured data. Your setting still applies.';

  @override
  String get pizzaEffectKeepMine => 'Keep mine';

  @override
  String get pizzaEffectAcceptMeasured => 'Accept measured';

  @override
  String get pizzaEffectDeclaredOnly =>
      'Your entry applies. The app does not have enough data to confirm it yet.';

  @override
  String pizzaEffectTransparencyPattern(
      int evaluated, int withDose, int needed) {
    return '$evaluated evaluated records, a second dose in $withDose of them. I need at least $needed for automatic detection.';
  }

  @override
  String pizzaEffectTransparencyFewRecords(int evaluated, int minimum) {
    return '$evaluated evaluated records so far. I need at least $minimum for automatic detection.';
  }

  @override
  String pizzaEffectTransparencyDetected(String frequency) {
    return 'Detected from measured data ($frequency).';
  }

  @override
  String get pizzaEffectSaved => 'Saved';

  @override
  String get pizzaEffectSaveError => 'Could not save. Please try again.';

  @override
  String get pizzaEffectClear => 'Clear my entry';

  @override
  String get pizzaEffectNotSet => 'Not set — the measurement decides';

  @override
  String get cgmPriorityIntro =>
      'When two sensors are measuring at once, decide which reading the app should trust.';

  @override
  String get cgmPriorityLatestTitle => 'Most recent reading';

  @override
  String get cgmPriorityLatestSubtitle =>
      'The reading that arrived last wins. Default setting.';

  @override
  String cgmPriorityPreferTitle(String source) {
    return 'Prefer $source';
  }

  @override
  String cgmPriorityPreferSubtitle(String source) {
    return 'The app shows the $source reading even when it is slightly older. If that sensor stops measuring, the app falls back to the other one.';
  }

  @override
  String get cgmPriorityAlarmsNote =>
      'GlucoBite is an add-on. Your main alarms come from your sensor\'s own app — keep them switched on. GlucoBite alarms follow the same reading as the screen: with a preferred sensor chosen, that sensor; if it has not measured for 15 minutes, the other one.';

  @override
  String cgmSourceFellBack(String source) {
    return '$source is not measuring right now — the value shown comes from the other sensor.';
  }

  @override
  String cgmSourceDisagreement(String lowerSource, String lowerValue,
      String higherSource, String higherValue) {
    return 'Sensors disagree: $lowerSource $lowerValue vs $higherSource $higherValue mmol/L.';
  }

  @override
  String get cgmSourceDisagreementHint =>
      'The gap is larger than ordinary sensor variation explains. Please confirm with a finger stick before dosing.';

  @override
  String get day1EmptyMealsTitle => 'Your food catalogue is still empty';

  @override
  String get day1EmptyMealsBody =>
      'Add the meals you actually eat. Take the carbs from the package or from the food database — the app never guesses them.';

  @override
  String get day1EmptyMealsAddOwn => 'Add your own meal';

  @override
  String get day1EmptyMealsSearchDb => 'Search the food database';

  @override
  String get day1NoSearchMatch =>
      'Nothing matched your search. Try a shorter term, or add the meal yourself.';

  @override
  String get day1EmptyHistoryTitle => 'Your log is still empty';

  @override
  String get day1EmptyHistoryBody =>
      'Glucose readings, meals and insulin doses will show up here. Start with the + button at the bottom.';

  @override
  String get day1FoodSearchHint =>
      'Type a food name (at least 2 characters). We search Open Food Facts — carbs come from the product label, they are not estimates.';

  @override
  String get day1NoCategoriesHint =>
      'Categories arrive with the first server sync. A meal can be saved without one.';

  @override
  String get day1ExportNoDataWarning =>
      'There is no data for the selected period — the report would be empty. Let the app collect at least a few days of glucose, meals and doses first.';

  @override
  String get day1EmptyPensBody =>
      'Add a pen so the app can track the cartridge and compute insulin on board. Without a pen, doses are entered manually.';

  @override
  String get dataSourcesTitle => 'My data sources';

  @override
  String get dataSourcesHelp =>
      'Tell us which devices you use. Sources you don\'t use aren\'t monitored, don\'t trigger alerts and don\'t appear in your overviews. You can turn them on anytime.';

  @override
  String get dataSourcesLoadError =>
      'The status of your sources couldn\'t be loaded right now.';

  @override
  String get dataSourcesRetry => 'Try again';

  @override
  String get dataSourcesSaveError =>
      'The change couldn\'t be saved. Please try again.';

  @override
  String get dataSourceIntentUse => 'I use it';

  @override
  String get dataSourceIntentPause => 'Pause monitoring';

  @override
  String get dataSourceIntentDontUse => 'I don\'t use it';

  @override
  String dataSourceStateOk(String ago) {
    return 'Connected · data is arriving ($ago)';
  }

  @override
  String dataSourceStateStale(String date) {
    return 'Connected · no data since $date';
  }

  @override
  String dataSourceStateNeverArrived(int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: 'Connected for $days days, no data has arrived yet',
      one: 'Connected for $days day, no data has arrived yet',
    );
    return '$_temp0';
  }

  @override
  String get dataSourceStatePending => 'Connected · waiting for the first data';

  @override
  String get dataSourceStateNotConnected =>
      'You use it, but it isn\'t connected yet';

  @override
  String get dataSourceStateNotUsed => 'Not in use';

  @override
  String get dataSourceStatePaused => 'Monitoring paused';

  @override
  String get dataSourceStateUnknown => 'Status can\'t be determined';

  @override
  String get dataSourceConnectCta => 'Connect';

  @override
  String get dataSourceHintCta => 'What can I do?';

  @override
  String get dataSourceHintOuraOpenApp =>
      'Your Oura ring is connected, but no data arrived for the tracked period — opening the Oura app usually helps (the ring uploads to the cloud only after the app is opened).';

  @override
  String get dataSourceHintGarminCheckWidget =>
      'Your Garmin watch is paired, but no data arrived for the tracked period — check that the GlucoBite widget is running on the watch and the phone has a connection.';

  @override
  String get dataSourceHintHealthConnectPullRefresh =>
      'Health Connect is enabled, but no data arrived for the tracked period — in GlucoBite open \"Data overview\" and pull down to refresh.';

  @override
  String dataSourceDontUseConfirmTitle(String label) {
    return 'Stop monitoring $label?';
  }

  @override
  String get dataSourceDontUseConfirmBody =>
      'The device stays connected and your data stays in place. We\'ll just stop monitoring it and it won\'t appear in your overviews.';

  @override
  String get dataSourceDontUseConfirmOk => 'Stop monitoring';

  @override
  String get dataSourceDontUseConfirmCancel => 'Cancel';

  @override
  String get wizardWearablesTitle => 'Do you have a watch or a ring?';

  @override
  String get wizardWearablesBody =>
      'GlucoBite can add data from a Garmin watch, an Oura ring or Health Connect. Tick what you use — or skip this step, you can set it up anytime in Menu → Health & wearables.';

  @override
  String get wizardWearablesNone => 'None of these';

  @override
  String get wizardWearablesSkip => 'Skip';

  @override
  String get wizardWearablesSaveError =>
      'Your choice couldn\'t be saved, but you can continue — you can set it up anytime in Menu → Health & wearables.';

  @override
  String get dataSourceReceivingWhileNotUsed =>
      'Data is arriving from this source, but it\'s set as not in use. Would you like to monitor it again?';

  @override
  String dataSourceReceivingWhilePaused(String label) {
    return '$label is sending data again. Would you like to resume monitoring?';
  }

  @override
  String get dataSourceReceivingCta => 'Turn on';

  @override
  String dataSourceReceivingSince(String ago) {
    return 'Last data: $ago';
  }

  @override
  String get exportUnusedSourcesTitle =>
      'Include data from devices you don\'t use?';

  @override
  String get exportUnusedSourcesBody =>
      'This period contains data from a device you have set as not in use in the app. Decide whether your doctor should see it in this report.';

  @override
  String exportUnusedSourcesItem(String label, int days) {
    String _temp0 = intl.Intl.pluralLogic(
      days,
      locale: localeName,
      other: '$label — $days days with data',
      one: '$label — $days day with data',
    );
    return '$_temp0';
  }

  @override
  String get exportUnusedSourcesNote =>
      'If you leave it out, the report will say so — your doctor won\'t see its contents, but will know that something is missing.';

  @override
  String get exportUnusedSourcesInclude => 'Include';

  @override
  String get exportUnusedSourcesExclude => 'Leave out';

  @override
  String get exportUnusedSourcesHint =>
      'To change this permanently, go to Menu → Health & wearables. This choice applies to this report only.';

  @override
  String sourceContradictionNotifTitle(String label) {
    return '$label: data is arriving, but you have it turned off';
  }

  @override
  String get sourceContradictionNotifBody =>
      'You marked this device as not in use, yet data is still arriving from it. Open Health & wearables and decide what to do.';

  @override
  String get notifSourcesTitle => 'Data sources';

  @override
  String get notifSourcesSubtitle =>
      'Which sources we watch and alert you about when they stop sending data is set in Menu → Health & wearables.';

  @override
  String get cgmTooOldTitle => 'No current glucose';

  @override
  String get cgmTooOldWhy =>
      'We are not showing a number — glucose can change completely in that time.';

  @override
  String cgmTooOldLast(String age, String source) {
    return 'Last value: $age · $source';
  }

  @override
  String cgmTooOldLastNoSource(String age) {
    return 'Last value: $age';
  }

  @override
  String get cgmTooOldUnknownAge => 'We do not know how old the last value is.';

  @override
  String get cgmTooOldAction =>
      'Please check the sensor and your CGM service login.';

  @override
  String get cgmTooOldAlarmsNote =>
      'Without sensor readings we cannot warn you about low or high glucose. Rely on your sensor app and its alarms.';

  @override
  String cgmAgeMinutes(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count minutes ago',
      one: '$count minute ago',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeHours(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count hours ago',
      one: '$count hour ago',
    );
    return '$_temp0';
  }

  @override
  String cgmAgeDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count days ago',
      one: '$count day ago',
    );
    return '$_temp0';
  }

  @override
  String get myDataTitle => 'My data and account';

  @override
  String get myDataSectionExport => 'Data export';

  @override
  String get myDataExportZipTitle => 'Download all my data (ZIP)';

  @override
  String get myDataExportZipSubtitle =>
      'A complete copy: glucose readings, insulin doses, meals, measurements, meal photos and uploaded medical documents.';

  @override
  String get myDataExportJsonTitle => 'Download as JSON (without photos)';

  @override
  String get myDataExportJsonSubtitle =>
      'A single text file — for further processing.';

  @override
  String get myDataExportNote =>
      'The export is built on the server; with a long history it can take several minutes. Keep the app open.';

  @override
  String myDataQuarantineNote(String size) {
    return 'There is also $size of old data on this phone that could not be opened. The app deletes it automatically 30 days after setting it aside — you do not have to do anything.';
  }

  @override
  String get myDataSectionAccount => 'Account';

  @override
  String get myDataDeactivateTileTitle => 'Temporarily deactivate account';

  @override
  String get myDataDeactivateTileSubtitle =>
      'Reversible. Sign-in and syncing stop, your data stays.';

  @override
  String get myDataDeleteTileTitle => 'Permanently delete account and all data';

  @override
  String get myDataDeleteTileSubtitle =>
      'Data disappears for good. It cannot be undone or restored from a backup.';

  @override
  String get myDataExportProgressBuilding =>
      'Building the export on the server…';

  @override
  String myDataExportProgressDownloading(String received) {
    return 'Downloading… $received MB';
  }

  @override
  String myDataExportProgressDownloadingOf(String received, String total) {
    return 'Downloading… $received MB of $total MB';
  }

  @override
  String get myDataExportShareSubject => 'Export of my GlucoBite data';

  @override
  String myDataExportDone(String size) {
    return 'Export finished ($size). Save it somewhere permanent — the file on the phone is only temporary.';
  }

  @override
  String get myDataExportNotSaved =>
      'Export not saved — the share sheet was closed without saving. If you want it, run the export again.';

  @override
  String myDataExportUnknown(String size) {
    return 'Export ready ($size), but we don\'t know whether it was saved — the phone didn\'t say. Check that you have the file.';
  }

  @override
  String myDataExportFailed(String error) {
    return 'Export failed: $error';
  }

  @override
  String get myDataDeactivateDialogTitle =>
      'Temporarily deactivate the account?';

  @override
  String get myDataDeactivateDialogBody =>
      'The account will be locked: signing in will not be possible and syncing with the server stops. YOUR DATA STAYS — your server\'s administrator can enable the account again.\n\nNote: notifications computed by the server (e.g. hypoglycaemia risk, night pattern) will stop too.';

  @override
  String get myDataDeactivateDialogConfirm => 'Deactivate';

  @override
  String myDataDeactivateFailed(String error) {
    return 'Deactivation failed: $error';
  }

  @override
  String get myDataDeleteProgress => 'Deleting the account and all data…';

  @override
  String myDataDeleteDone(int rows, int files) {
    return 'The account and all data have been deleted ($rows records, $files files).';
  }

  @override
  String get myDataDeleteErrorWrongPassword =>
      'Wrong password — the account was NOT deleted. Please try again.';

  @override
  String get myDataDeleteErrorTooManyAttempts =>
      'Too many attempts. Wait a minute and try again.';

  @override
  String get myDataDeleteErrorMissingConfirmation =>
      'Confirmation missing — the account was NOT deleted.';

  @override
  String myDataDeleteErrorGeneric(String error) {
    return 'Deletion failed ($error). The account is unchanged.';
  }

  @override
  String get myDataErrorConnection => 'connection error';

  @override
  String get myDataDeleteWarningTitle =>
      'What deleting will irreversibly destroy';

  @override
  String get myDataDeleteWarningIntro =>
      'This is not just closing an account. You will lose:';

  @override
  String get myDataDeleteWarningAlarmsTitle => 'Notifications and alarms';

  @override
  String get myDataDeleteWarningAlarmsBody =>
      'They will stop working — including night-time low glucose alarms.';

  @override
  String get myDataDeleteWarningHistoryTitle => 'Your whole history';

  @override
  String get myDataDeleteWarningHistoryBody =>
      'Glucose readings, insulin doses, meals, blood pressure, HbA1c, weight, photos and uploaded medical documents. It cannot be restored, not even from a backup.';

  @override
  String get myDataDeleteWarningDoctorTitle => 'Materials for your doctor';

  @override
  String get myDataDeleteWarningDoctorBody =>
      'Reports and statistics are calculated from your history — after deletion there is nothing to build them from.';

  @override
  String get myDataDeleteWarningLearnedTitle => 'Learned dosing';

  @override
  String get myDataDeleteWarningLearnedBody =>
      'The calculator learns from your meal history. After deletion it starts from scratch.';

  @override
  String get myDataDeleteWarningRecommendation =>
      'Recommendation: export your data first (on the previous screen, \"Download all my data\"). After deletion that is no longer possible.\n\nIf you only want to take a break, use TEMPORARY DEACTIVATION instead — that one is reversible.';

  @override
  String get myDataDeleteWarningContinue => 'I understand, continue';

  @override
  String get myDataDeleteConfirmTitle => 'Final step';

  @override
  String myDataDeleteConfirmPrompt(String word) {
    return 'To confirm, type the word $word in capital letters and enter your password.';
  }

  @override
  String myDataDeleteConfirmWordLabel(String word) {
    return 'Type: $word';
  }

  @override
  String get myDataDeleteConfirmPasswordLabel => 'Your password';

  @override
  String get myDataDeleteConfirmSubmit => 'Delete permanently';

  @override
  String get cgmSupplementNote =>
      'GlucoBite is an add-on. Your main alarms come from your sensor\'s own app — keep them switched on.';

  @override
  String get alarmChannelMutedTitle =>
      'The hypo alarm channel is muted in system settings';

  @override
  String get alarmNotificationsDisabledTitle =>
      'GlucoBite notifications are turned off in system settings';

  @override
  String get alarmChannelMutedBody =>
      'The low glucose alarm would sound quietly or not at all. GlucoBite does not change your settings — turn the channel\'s sound and importance back on in system settings.';

  @override
  String get alarmChannelMutedOpen => 'Open channel settings';

  @override
  String get sensorHubTitle => 'Sensors (CGM)';

  @override
  String get sensorHubCgmSection => 'CGM sensors';

  @override
  String get sensorHubPrioritySection => 'Source priority';

  @override
  String get sensorHubConnectedPolling => 'Connected · monitoring active';

  @override
  String get sensorCardTrackingTitle => 'Sensor lifetime tracking';

  @override
  String get sensorCardTrackingIntro =>
      'Record the replacement and the app will count how many days the sensor has left — so you know whether to take a spare on a trip.';

  @override
  String get sensorCardReplacedNow => 'Replaced now';

  @override
  String get sensorCardAddAnother => 'Add another sensor';

  @override
  String sensorCardDetected(String date) {
    return 'LibreLinkUp reports a sensor applied on $date.';
  }

  @override
  String sensorCardDetectedSerial(String date, String serial) {
    return 'LibreLinkUp reports a sensor applied on $date (No. $serial).';
  }

  @override
  String get sensorCardNotNow => 'Not now';

  @override
  String get sensorCardUse => 'Use';

  @override
  String sensorCardAppliedLifetime(String date, int days) {
    return 'Applied $date · lifetime $days days';
  }

  @override
  String get sensorCardEdit => 'Edit';

  @override
  String get sensorCardSaveFailed => 'Could not save the replacement';

  @override
  String get sensorCardSheetTitleEdit => 'Edit sensor';

  @override
  String get sensorCardSheetTitleAdd => 'Another sensor';

  @override
  String get sensorCardSheetTitleChange => 'Sensor replacement';

  @override
  String get sensorCardSheetAddHint =>
      'ANOTHER sensor will be added next to the one already running. Each keeps counting its own lifetime; the existing one will not be ended.';

  @override
  String get sensorCardSheetCheckHint =>
      'Check the application time and lifetime — the app uses them to count how many days are left.';

  @override
  String sensorCardAppliedAt(String date) {
    return 'Applied: $date';
  }

  @override
  String get sensorCardLifetimeDaysLabel => 'Lifetime (days)';

  @override
  String sensorCardEndsAt(String date) {
    return 'Ends $date';
  }

  @override
  String get sensorCardAddSensor => 'Add sensor';

  @override
  String get sensorCardRecordChange => 'Record replacement';

  @override
  String get sensorCardSupplyDeducted => '1 pc deducted from supplies';

  @override
  String get sensorCardSupplyDeductFailed => 'Deducting from supplies failed';

  @override
  String sensorCardSupplyStock(String name, int qty) {
    return '$name — $qty pcs in stock';
  }

  @override
  String get sensorCardSupplyDialogTitle => 'Deduct 1 sensor from supplies?';

  @override
  String get sensorCardSupplyDialogBody =>
      'If you have already deducted it from supplies manually, tap “No, thanks” — so it is not deducted twice.';

  @override
  String get sensorCardNoThanks => 'No, thanks';

  @override
  String get sensorCardDeductOne => 'Deduct 1';

  @override
  String get sensorSessionOverdueSuperseded =>
      'Lifetime expired — the sensor no longer reports data';

  @override
  String get sensorSessionOverdueForgot =>
      'Lifetime expired — you may have forgotten to record the replacement';

  @override
  String get sensorSessionEndsWithinHour => 'The sensor ends within an hour';

  @override
  String sensorSessionHoursLeft(int hours) {
    return '$hours h left on the sensor';
  }

  @override
  String sensorSessionExactDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Exactly $count days left on the sensor',
      one: 'Exactly $count day left on the sensor',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysHoursLeft(int count, int hours) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count days and $hours h left on the sensor',
      one: '$count day and $hours h left on the sensor',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionDaysLeft(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count days left on the sensor',
      one: '$count day left on the sensor',
    );
    return '$_temp0';
  }

  @override
  String sensorSessionEndsAt(int day, int month, String time) {
    return 'ends $day/$month at $time';
  }

  @override
  String sensorSessionEndedAt(int day, int month, String time) {
    return 'lifetime ended $day/$month at $time';
  }

  @override
  String sensorStatusAppliedEnds(String date, String ends) {
    return 'Applied $date · $ends';
  }

  @override
  String get cgmPriorityPendingUpload =>
      'The choice applies on this phone (including alarms). It will be sent to the server once there is a connection.';

  @override
  String get sensorDexcomRegion => 'Region';

  @override
  String get sensorDexcomRegionJapan => 'Japan';

  @override
  String get sensorDexcomRegionEu => 'EU (outside the USA)';

  @override
  String get sensorDexcomStatus => 'Status';

  @override
  String get sensorDexcomPollingActive => 'Monitoring active';

  @override
  String get sensorDexcomConnectedPollingStopped =>
      'Connected (monitoring stopped)';

  @override
  String get sensorDexcomSession => 'Session';

  @override
  String get sensorDexcomLoggedIn => 'Signed in';

  @override
  String get sensorDexcomRenewOnNextFetch =>
      'Will be renewed on the next download';

  @override
  String get sensorDexcomLastFetch => 'Last download';

  @override
  String get sensorDexcomNoneYet => 'None yet';

  @override
  String get sensorDexcomLastError => 'Last error';

  @override
  String get dexcomChybaUdaje =>
      'Dexcom rejected the login details. Check the Dexcom (Share) user name and password.';

  @override
  String get dexcomChybaRelace =>
      'The Dexcom login expired. The app will sign in again by itself.';

  @override
  String dexcomChybaServer(String code) {
    return 'The Dexcom server returned an error (HTTP $code). The app will try again shortly; if it persists, check the user name and password.';
  }

  @override
  String get dexcomChybaCasovac =>
      'The Dexcom server did not respond in time. The app will try again shortly.';

  @override
  String get dexcomChybaSit =>
      'Could not reach the Dexcom server (check the internet connection). The app will try again shortly.';

  @override
  String get dexcomChybaZmenaUctu =>
      'The Dexcom connection was interrupted by an account change. Connect Dexcom again.';

  @override
  String get dexcomChybaJina =>
      'The connection to Dexcom failed. The app will try again shortly.';

  @override
  String get sensorDexcomApplied => 'Applied';

  @override
  String get sensorDexcomEnd => 'End';

  @override
  String get sensorDexcomLastReadings => 'Latest readings';

  @override
  String get sensorDexcomStatsToday => 'Today\'s statistics (Dexcom)';

  @override
  String get sensorDexcomRefresh => 'Refresh';

  @override
  String get sensorDexcomShareInfo =>
      'Dexcom Share does not provide the sensor serial number or sensor activation/expiry (only Libre via NFC does). Share provides glucose, trend and measurement time — and GlucoBite polls these ~1× per minute from the Dexcom cloud. The lifetime countdown therefore runs from the recorded replacement (Sensors → Sensor lifetime), just like with Libre.';

  @override
  String get sensorLibreStatus => 'Status';

  @override
  String get sensorLibreOnePersonWarning =>
      'One LibreLinkUp account = one person. If the account follows more people, choose the right one — someone else\'s glucose would feed into alarms and doses.';

  @override
  String get sensorLibrePatientMissing =>
      'The followed person is no longer in the LibreLinkUp account — Libre data is not being used. Disconnect the account and connect it again, choosing the person.';

  @override
  String get sensorLibreServerPatientMissing =>
      'Server backup: the followed person is no longer in the LibreLinkUp account — data is not being used. Disconnect the account and connect it again, choosing the person.';

  @override
  String get sensorLibreServerSelectionRequired =>
      'Server backup: the LibreLinkUp account follows more people and nobody is selected — data is not being used. Disconnect the account and connect it again, choosing the person.';

  @override
  String get sensorLibreConfirmPatient =>
      'This LibreLinkUp account follows more people. Confirm who GlucoBite should follow.';

  @override
  String get sensorLibreServerDisconnectFailed =>
      'Could not disconnect on the server';

  @override
  String get sensorLibreRetry => 'Try again';

  @override
  String get sensorLibreChoosePerson => 'Choose person';

  @override
  String get sensorLibreNothingSaved =>
      'Nothing was saved — the account will not connect without choosing a person.';

  @override
  String get sensorLibreServerBackupDisconnected =>
      'Server backup disconnected.';

  @override
  String get sensorLibreWhoToFollow => 'Who should GlucoBite follow?';

  @override
  String get sensorLibrePatientNotFound =>
      'The chosen person is not in the account — choose again.';

  @override
  String get sensorLibreFollow => 'Follow';

  @override
  String get sensorLibreLoginFailed =>
      'Connecting LibreLinkUp failed — nothing has changed, try again.';

  @override
  String suppliesStatsDailyUse(String amount) {
    return '~$amount U/day';
  }

  @override
  String get suppliesStatsRapidInsulin => 'rapid-acting insulin';

  @override
  String get suppliesStatsLongInsulin => 'long-acting insulin';

  @override
  String get supplyStockSaveError => 'Could not save to supplies';

  @override
  String get supplyStockTitle => 'Add to supplies';

  @override
  String get supplyStockSensorQuestion =>
      'How many spare sensors do you have in stock (besides the one you are wearing)?';

  @override
  String get supplyStockInsulinQuestion =>
      'How many spare pens / cartridges do you have in stock?';

  @override
  String get supplyStockTypeRapid => 'Rapid-acting';

  @override
  String get supplyStockTypeLong => 'Long-acting';

  @override
  String get supplyStockSensorQuantity => 'Spare sensors';

  @override
  String get supplyStockInsulinQuantity => 'Spare pens / cartridges';

  @override
  String get supplyStockEmptyError =>
      'Without a quantity the supply cannot be tracked';

  @override
  String get supplyStockDaysPerSensor => 'Days per sensor';

  @override
  String get supplyStockUnitsPerPen => 'IU per pen';

  @override
  String get supplyStockThresholdCount => 'Alert at ≤ pcs';

  @override
  String get supplyStockThresholdDays => 'Alert at ≤ days';

  @override
  String get supplyStockEmptyNote =>
      'Without a quantity, no tracking will be set up.';

  @override
  String get supplyStockNotNow => 'Not now';

  @override
  String get supplyStockConfirm => 'Add to stock';

  @override
  String get suppliesRetry => 'Try again';

  @override
  String get suppliesRestockButton => 'Restocked';

  @override
  String suppliesDailyUse(String amount) {
    return 'usage ~$amount U/day';
  }

  @override
  String get suppliesTypeRapid => 'rapid-acting';

  @override
  String get suppliesTypeLong => 'long-acting';

  @override
  String get suppliesSensorType => 'Sensor type';

  @override
  String get suppliesSelectSensor => 'Select a sensor';

  @override
  String get suppliesPrefillFromPen => 'Prefill from pen (optional)';

  @override
  String get suppliesSelectInsulin => 'Select an insulin';

  @override
  String get suppliesRestockTitle => 'I restocked supplies';

  @override
  String get suppliesRestockQuestion => 'How many items did you add?';

  @override
  String get suppliesRestockConfirm => 'Restock';

  @override
  String get penScanTimeoutRetry => 'Timed out — please try again';

  @override
  String get penScanUnknownPen =>
      'Unknown pen — add it first so the doses are saved with the correct insulin type.';

  @override
  String get penScanTagLost =>
      'The pen disconnected during reading (the NFC connection was interrupted). Keep the pen against the phone until reading finishes. If there is no new dose on the pen, there is nothing to read.';

  @override
  String get penScanDialToZero =>
      'Set the dose dial on the pen to zero (0) and try again.';

  @override
  String get penScanReadFailed =>
      'Could not read the pen. Please check:\n• Hold the pen closer to the NFC reader\n• Set the dial to 0\n• Try rotating or moving the pen';

  @override
  String penScanLoadedDoses(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '✅ Loaded $count doses',
      one: '✅ Loaded $count dose',
    );
    return '$_temp0';
  }

  @override
  String get penScanNoDosesTip =>
      'Tip: Turn the dose dial to 0 and hold the pen closer to the NFC reader.';

  @override
  String penScanDuplicatesSkipped(int count) {
    return '($count skipped — duplicates)';
  }

  @override
  String get penScanPrimeHint =>
      'Two identical entries within a minute — one is most likely a pen priming shot, mark it.';

  @override
  String get insulinEntrySaveFailed =>
      'The dose could not be saved. Try again.';

  @override
  String get insulinEntrySavedSyncLater =>
      'Dose saved, it will be sent to the server later.';

  @override
  String get insulinEntryDateInFuture => 'The date cannot be in the future.';

  @override
  String insulinEntryDaysAgo(int days) {
    return '$days days ago';
  }

  @override
  String get insulinEntryNewNeedle => 'New needle';

  @override
  String get insulinEntryNewNeedleDesc =>
      'This dose is the first injection with a new needle.';

  @override
  String insulinStatsShortenedPeriod(int days) {
    return 'ℹ️ Only the last $days days — a longer period would clutter the chart and make it unreadable.';
  }

  @override
  String addPenSaveError(String error) {
    return 'Error saving the pen: $error';
  }

  @override
  String get addPenRapidSubtypeTitle =>
      'Select the type of rapid-acting insulin:';

  @override
  String get addPenRapidSubtypeHint =>
      'Affects the accuracy of the IOB calculation.';

  @override
  String get addPenSubtypeFiaspDesc => 'Fastest onset. DIA 4h, peak 55min';

  @override
  String get addPenSubtypeStandardDesc =>
      'Standard rapid-acting analogue. DIA 5h, peak 75min';

  @override
  String get addPenSubtypeOther => 'Other / I don\'t know';

  @override
  String get addPenSubtypeOtherDesc =>
      'Uses default parameters. DIA 5h, peak 75min';

  @override
  String get addPenThresholdHintLowData =>
      'Not enough data yet — default threshold of 50 U kept';

  @override
  String get addPenThresholdHintError =>
      'Cannot recommend — default threshold kept';

  @override
  String get addPenCartridgeNeedleTitle => 'Cartridge and needle';

  @override
  String get addPenCartridgeNeedleSubtitle =>
      'Optional — the app will then watch for running-low insulin and needle changes.';

  @override
  String get addPenCartridgeTracking => 'Track remaining insulin';

  @override
  String get addPenCartridgeTrackingDesc => 'Subtracts U after each dose';

  @override
  String get addPenCartridgeFull => 'Full cartridge volume (U)';

  @override
  String get addPenCartridgeFullHelper => 'NovoPen Penfill = 300 U (3 ml)';

  @override
  String get addPenCartridgeRemaining => 'Currently remaining (U)';

  @override
  String get addPenCartridgeRemainingHelper =>
      'New full cartridge = same as the volume above';

  @override
  String get addPenLowThreshold => 'Alert threshold (U)';

  @override
  String get addPenRecommend => 'Recommend';

  @override
  String get addPenNeedleTracking => 'Track needle changes';

  @override
  String get addPenNeedleTrackingDesc =>
      'Counts injections and reminds you to change it';

  @override
  String get addPenNeedleMax => 'Change after number of injections';

  @override
  String get addPenSeededDosesTitle => 'Doses from the scanned pen are ready';

  @override
  String get addPenSeededDosesDesc =>
      'Save them with the correct insulin type you selected above.';

  @override
  String addPenSaveSeededDoses(int count) {
    return 'Save doses ($count)';
  }

  @override
  String get insulinPensReviewTitle =>
      'Is the insulin type of your pens correct?';

  @override
  String get insulinPensReviewBody =>
      'The insulin type affects active insulin (IOB) and therefore the dose suggestion. Check it for each pen — if it is wrong, tap the pen and correct it.';

  @override
  String get insulinPensReviewNotSet => '⚠ not set';

  @override
  String get insulinPensReviewOk => 'Correct';

  @override
  String get insulinPensSubtypeSaved => 'Saved ✓';

  @override
  String get insulinPensSubtypeSyncFailed =>
      'Insulin type saved locally. Syncing with the server failed (the server may be starting up) — IOB will use auto-detection for now. Try again in a moment.';

  @override
  String get insulinPensSubtypeMissing => '⚠ Type not set';

  @override
  String get insulinPensDeductedTitle => 'Deducted from supplies';

  @override
  String get insulinPensDeductFailed =>
      'Could not deduct from the insulin supply';

  @override
  String insulinPensDeductMessage(int count, String amount) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: 'Cartridge deducted from supplies → $amount pens left',
      one: 'Cartridge deducted from supplies → $amount pen left',
    );
    return '$_temp0';
  }

  @override
  String insulinPensDeductDaysLeft(String base, int days) {
    return '$base → will last about $days days.';
  }

  @override
  String get insulinPensDoseNameForIob => 'Dose name for IOB';

  @override
  String get insulinPensSubtypeLabel => 'Insulin type (for IOB calculation)';

  @override
  String get insulinPensSubtypeUnset => 'Not set (auto-detection)';

  @override
  String get insulinPensSubtypeInfo =>
      'Affects the accuracy of IOB (active insulin). Fiasp DIA=240 min vs. NovoRapid DIA=300 min.';

  @override
  String get insulinPensSaveFailed =>
      'The pen could not be saved — nothing was changed, try again.';

  @override
  String insulinPensProjectionDoses(int count) {
    return '≈ $count doses';
  }

  @override
  String insulinPensProjectionDays(int count) {
    return '≈ $count days';
  }

  @override
  String get insulinPensTrackingOffHint =>
      'Turn on tracking and enter the cartridge volume (the “I changed the cartridge” button).';

  @override
  String insulinPensRemaining(String remaining, String full) {
    return 'Remaining: $remaining / $full U';
  }

  @override
  String get insulinPensAlertAt => 'Alert at: ';

  @override
  String insulinPensThresholdProjection(String projection) {
    return 'Threshold $projection';
  }

  @override
  String get insulinPensCartridgeChanged => 'I changed the cartridge';

  @override
  String get insulinPensCorrectRemaining => 'Adjust remaining';

  @override
  String insulinPensLastChange(String date) {
    return 'Last change: $date';
  }

  @override
  String get insulinPensChangeCartridgeTitle => 'Change cartridge';

  @override
  String get insulinPensCartridgeVolume => 'Cartridge volume (U)';

  @override
  String get insulinPensRemainingInsulin => 'Remaining insulin (U)';

  @override
  String insulinPensBadgeDays(int days) {
    return '(≈ $days days)';
  }

  @override
  String get insulinPensNeedleTracking => 'Track needle';

  @override
  String get insulinPensNeedleOffHint =>
      'Turn on tracking and the app will count injections. Once the limit is reached, it will gently remind you to change the needle.';

  @override
  String get insulinPensNeedleCount => 'Injections: ';

  @override
  String get insulinPensNeedleChangeAfter => 'Change after: ';

  @override
  String get insulinPensNeedleInjections => 'injections';

  @override
  String get insulinPensNeedleChanged => 'I changed the needle';

  @override
  String get catalogDiffFieldName => 'Name';

  @override
  String get catalogDiffFieldCarbs => 'Carbs';

  @override
  String get catalogDiffUnknown => 'don\'t know';

  @override
  String get catalogDiffYes => 'yes';

  @override
  String get catalogDiffNo => 'no';

  @override
  String catalogDiffRow(String field, String phone, String server) {
    return '$field: on the phone $phone, on the server $server';
  }

  @override
  String catalogDiffTitle(String name) {
    return '$name — which one is correct?';
  }

  @override
  String get catalogDiffBody =>
      'This catalogue item on the phone differs from the server. There is no way to tell which version is newer — you decide.';

  @override
  String get catalogDiffDecideLater => 'Decide later';

  @override
  String get catalogDiffServerWins => 'Server is correct';

  @override
  String get catalogDiffPhoneWins => 'Phone is correct';

  @override
  String nutritionSavedServerNotFound(String date) {
    return 'The server did not find the product just now — showing the value saved on the phone on $date. Check the label.';
  }

  @override
  String nutritionSavedNotVerified(String date) {
    return 'Value saved on the phone on $date — the server has not verified it just now. Check the label.';
  }

  @override
  String get nutritionConfVerified => 'Verified';

  @override
  String get nutritionConfLabel => 'From label';

  @override
  String get nutritionConfCommunity => 'Community';

  @override
  String get nutritionConfEstimate => 'Estimate';

  @override
  String get nutritionSourceRestaurant => 'Restaurant';

  @override
  String nutritionError(String error) {
    return 'Error: $error';
  }

  @override
  String nutritionAddedToCatalog(String name) {
    return '\"$name\" added to the catalogue';
  }

  @override
  String get nutritionPortionLabel => 'Portion:';

  @override
  String get nutritionPortionInvalid => 'Invalid';

  @override
  String get nutritionCarbs => 'Carbs';

  @override
  String get nutritionProtein => 'Protein';

  @override
  String get nutritionFat => 'Fat';

  @override
  String get nutritionEnergy => 'Energy';

  @override
  String nutritionRecordMealWithCarbs(String carbs) {
    return 'Log meal (${carbs}g carbs)';
  }

  @override
  String get nutritionRecordMeal => 'Log meal';

  @override
  String get nutritionSaving => 'Saving...';

  @override
  String get nutritionAddToCatalogOnly =>
      '⭐ Add to catalogue (without logging)';

  @override
  String get nutritionDisclaimer =>
      '⚠️ Accuracy depends on the data source. Check the label.';

  @override
  String barcodeOfflineNotCached(String code) {
    return 'No connection to the server — the product with code $code is not saved on the phone';
  }

  @override
  String barcodeNotFound(String code) {
    return 'Product with code $code not found';
  }

  @override
  String get barcodeEnterManually => 'Enter manually';

  @override
  String get barcodeTitle => 'Scan barcode';

  @override
  String get barcodeSearching => 'Looking up product...';

  @override
  String get barcodeHint => 'Point the camera at the product barcode';

  @override
  String foodSearchServerUnavailable(String reason) {
    return 'Server unavailable — showing only values saved on the phone ($reason).';
  }

  @override
  String get foodSearchOffline =>
      'No connection — showing only values saved on the phone.';

  @override
  String foodSearchBarcodeUnverified(String code) {
    return 'The product with code $code cannot be verified on the server right now. Try scanning it again later.';
  }

  @override
  String foodSearchBarcodeUnverifiedOffline(String code) {
    return 'The values of the product with code $code cannot be verified on the server right now (no connection). Scan it again later.';
  }

  @override
  String get foodSearchHint => 'Search food...';

  @override
  String foodSearchNoResults(String query) {
    return 'No results for \"$query\"';
  }

  @override
  String foodSearchSources(String sources) {
    return 'Sources: $sources';
  }

  @override
  String get foodSearchRecent => 'Recent';

  @override
  String foodSearchCarbsPer100g(String carbs) {
    return 'Carbs: ${carbs}g/100g';
  }

  @override
  String get mealDetailTitle => 'Meal detail';

  @override
  String mealDetailLoadError(String error) {
    return 'Error loading data: $error';
  }

  @override
  String get mealDetailChartTitle => 'CGM + IOB over time';

  @override
  String get mealDetailChartWindow => '1 h before the meal to 5 h after';

  @override
  String get mealDetailNoDoses => 'No doses in the meal window';

  @override
  String get mealDetailDosesTitle => 'Injected doses';

  @override
  String mealDetailPreBolus(int minutes) {
    return 'pre-bolus $minutes min before the meal';
  }

  @override
  String get mealDetailAtMeal => 'with the meal';

  @override
  String mealDetailAfterMeal(int minutes) {
    return '+$minutes min after the meal';
  }

  @override
  String get mealDetailRapid => 'Rapid';

  @override
  String get mealDetailLong => 'Long-acting';

  @override
  String get mealDetailPrime => 'pen priming';

  @override
  String get mealDetailLegendDose => 'dose';

  @override
  String get mealDetailNoData => 'No CGM data or IOB in this window';

  @override
  String get mealDetailMealMarker => 'meal';

  @override
  String get mealsCatalogSuccessNotEvaluated => 'Success: not evaluated';

  @override
  String mealsCatalogSuccessRate(int percent, int count) {
    return 'Success: $percent % (of $count evaluated)';
  }

  @override
  String mealsCatalogAvgFirstDose(String dose) {
    return 'Ø 1st dose: $dose U';
  }

  @override
  String get mealsCatalogPizzaDeclared => '🍕 Pizza effect (entered by you)';

  @override
  String get mealsCatalogPizzaBoth => '🍕 Pizza effect (entered and measured)';

  @override
  String get mealsCatalogPizza => '🍕 Pizza effect';

  @override
  String get mealsCatalogCarbsLabel => 'Carbs (g)';

  @override
  String get mealsCatalogCarbsHint => 'Optional — fill in if you know it';

  @override
  String mealsCatalogCarbsShort(String carbs) {
    return '$carbs g carbs';
  }

  @override
  String get mealsCatalogConfReliable => 'Reliable';

  @override
  String get mealsCatalogConfApproximate => 'Approximate';

  @override
  String get mealsCatalogConfNewMeal => 'New meal';

  @override
  String get mealsCatalogConfNoData => 'No data';

  @override
  String get foodDetailTakePhoto => 'Take a photo';

  @override
  String get foodDetailFromGallery => 'From gallery';

  @override
  String get foodDetailRemovePhoto => 'Remove photo';

  @override
  String foodDetailPhotoError(String error) {
    return 'Photo error: $error';
  }

  @override
  String get foodDetailNotFound => 'Meal not found';

  @override
  String get foodDetailMealCardTitle => 'Meal';

  @override
  String get foodDetailPhotoTapToAdd => 'Tap to add a photo';

  @override
  String get foodDetailPhotoTapToChange =>
      'Tap to change · long-press to remove';

  @override
  String get foodDetailType => 'Type';

  @override
  String get foodDetailHistorySubtitle => 'Past occurrences of this meal';

  @override
  String get foodDetailNoOccurrences => 'No occurrences yet';

  @override
  String get historieJidlaNedostupna =>
      'This meal\'s history isn\'t shown here: the meal has no unambiguous catalogue entry on this phone, so it can\'t be reliably told which earlier entries belong to it. You\'ll find them in your entry history.';

  @override
  String get historieJidlaPodleNazvu => 'by name';

  @override
  String get historieJidlaPodleNazvuVysvetleni =>
      'Entries marked “by name” only share the name — it may be a different food with the same name.';

  @override
  String get mealOccurrenceChartWindow => '1 h before the meal to 4 h after';

  @override
  String get mealOccurrenceTitle => 'Meal occurrence';

  @override
  String get mealOccurrenceThisMeal => 'this meal';

  @override
  String get mealOccurrenceSugarCubes => 'sugar cubes';

  @override
  String get mealOccurrenceHoneySpoons => 'teaspoons of honey';

  @override
  String get mealOccurrenceHypoTreatment => 'Hypo treatment';

  @override
  String get mealOccurrenceEventsTitle => 'Events in the window';

  @override
  String mealOccurrenceBeforeMeal(int minutes) {
    return '$minutes min before the meal';
  }

  @override
  String get mealOccurrenceOtherMeal => 'other meal';

  @override
  String get mealOccurrenceLegendHypo => 'hypo treatment';

  @override
  String get recordHistoryDoseEditMax => 'An edited dose can be at most 100 U';

  @override
  String get recordHistoryMealTimeFuture => 'Meal time cannot be in the future';

  @override
  String get recordHistoryDoseTimeFuture => 'Dose time cannot be in the future';

  @override
  String get recordHistoryTypeRapid => 'Rapid (bolus)';

  @override
  String get recordHistoryTypeLong => 'Long-acting (basal)';

  @override
  String get recordHistoryTypeMixed => 'Mix (original type)';

  @override
  String get recordHistoryTypeSlow => 'Long-acting – slow (original type)';

  @override
  String recordHistoryLinkedTo(String meal) {
    return 'Dose assigned to $meal. It will be sent to the server during sync (without signal it will wait).';
  }

  @override
  String get recordHistoryUnlinked =>
      'Dose unlinked. It will be sent to the server during sync (without signal it will wait).';

  @override
  String recordHistoryUnlinkedFrom(String meal) {
    return 'Dose unlinked from $meal. It will be sent to the server during sync (without signal it will wait).';
  }

  @override
  String get recordHistoryLinkPending =>
      '⏳ Assignment to the meal is waiting to be sent';

  @override
  String get recordHistoryUnlinkPending => '⏳ Unlinking is waiting to be sent';

  @override
  String get recordHistoryLinkRejected =>
      '⚠ The assignment could not be sent – enter it again';

  @override
  String recordHistoryPenPair(int count, String units) {
    return '⚠ $count× $units U within a minute — one is most likely a priming shot, mark it';
  }

  @override
  String get recordHistoryFilterInsulin => '💉 Insulin';

  @override
  String get recordHistoryFilterMeals => '🍽 Meals';

  @override
  String get recordHistoryFilterRescue => '🍬 Hypo treatment';

  @override
  String get recordHistoryFilterBloodPressure => '🩺 Blood pressure';

  @override
  String get recordHistoryFilterWeight => '⚖️ Weight';

  @override
  String get recordHistoryFilterNote => '📝 Note';

  @override
  String get recordHistoryEditRejected =>
      '⚠ The server rejected the edit – not sent';

  @override
  String get recordHistoryUnpairedDose => 'Standalone dose (correction)';

  @override
  String get recordHistoryAssignToMeal => 'Assign to meal';

  @override
  String get recordHistoryEditMeal => 'Edit meal';

  @override
  String get recordHistoryEditInsulin => 'Edit insulin';

  @override
  String get recordHistoryDoseLabel => 'Dose (U)';

  @override
  String get recordHistoryPrimeToggle => 'Pen priming';

  @override
  String get recordHistoryPrimeToggleHint =>
      'Excludes the dose from IOB and statistics.';

  @override
  String get recordHistoryDelete => 'Delete';

  @override
  String get menuTitle => 'Menu';

  @override
  String get menuSectionHealth => 'Health';

  @override
  String get menuPatientProfile => 'Patient profile';

  @override
  String get menuPatientProfileSub => 'Weight, height, targets, HbA1c';

  @override
  String get menuPatientCard => 'Patient card';

  @override
  String get menuPatientCardSub => 'Blood values · documents from your doctor';

  @override
  String get menuHealthWearables => 'Health & wearables';

  @override
  String get menuSectionRecords => 'Records & data';

  @override
  String get menuMealsCatalogSub => 'Your own food database';

  @override
  String get menuNotificationsSub => 'Glucose, trends, predictions';

  @override
  String get menuNotifHistorySub => 'Read what the app has sent you';

  @override
  String get menuExport => 'Export for your doctor';

  @override
  String get menuExportSub => 'TIR / AGP report';

  @override
  String get menuSectionApp => 'App';

  @override
  String get menuSettingsSub => 'Units, appearance, privacy';

  @override
  String get menuMyProfile => 'My profile';

  @override
  String get menuAccountSub => 'Account · identity · password';

  @override
  String get navDiary => 'Diary';

  @override
  String get navMenu => 'Menu';

  @override
  String get navBackAgainToExit => 'Press Back again to exit the app';

  @override
  String get navQuickAction => 'Quick action';

  @override
  String get navQuickActionPrompt => 'What would you like to record?';

  @override
  String get navActionHypo => 'Treat hypo';

  @override
  String get navActionHypoSub => 'Record hypoglycaemia';

  @override
  String get navActionBp => 'Pressure';

  @override
  String get navActionBpSub => 'Blood pressure';

  @override
  String get navActionGlucose => 'Glucose';

  @override
  String get navActionGlucoseSub => 'Manual reading';

  @override
  String get navActionInsulinSub => 'Dose (U)';

  @override
  String get navActionPenSub => 'NFC scan';

  @override
  String get navActionFoodSub => 'Bolus calculation';

  @override
  String get healthHubTitle => 'Health & wearables';

  @override
  String get ouraNotConfiguredOnServer =>
      'Oura is not set up on this server (the administrator needs to add access to the Oura API). The ring can\'t be connected right now.';

  @override
  String get healthHubSectionOverview => 'Overview';

  @override
  String get healthHubDataOverview =>
      'Data overview (steps, sleep, heart rate…)';

  @override
  String get healthHubDataOverviewSub => 'Summary from your watch and ring';

  @override
  String get healthHubSourcePriority => 'Data sources – priority';

  @override
  String get healthHubSourcePrioritySub =>
      'Which source for which value (Oura/Garmin/…)';

  @override
  String get healthHubSectionDevices => 'Connected devices';

  @override
  String get healthHubOuraSub => 'Ring — sleep, HRV, temperature';

  @override
  String get healthHubGarminPair => 'Connect a Garmin watch';

  @override
  String get healthHubGarminPairSub => 'Copy the code from the watch display';

  @override
  String get healthHubHealthConnectSub => 'Permissions (Android Health)';

  @override
  String get healthHubMoreDevices => 'More devices (coming soon)';

  @override
  String get wearableNoDataYet => 'No data from wearables yet';

  @override
  String get wearableConnectInvite =>
      'Connect a watch or ring in the Connected devices section. As soon as they send their first day, it will appear here.';

  @override
  String wearableValuesFor(String day) {
    return 'Values for $day';
  }

  @override
  String get wearableDayToday => 'today';

  @override
  String get wearableDayYesterday => 'yesterday';

  @override
  String get wearableDayUnknown => 'unknown date';

  @override
  String get wearableNotMeasuredValue => 'not measured';

  @override
  String get wearableHowComputed => 'How the value is calculated';

  @override
  String get wearableWhoDelivered => 'Who provided it';

  @override
  String get wearableSourcesNeverSummed =>
      'Sources are never added together — one source wins for each day. You can change the order in Data sources – priority.';

  @override
  String wearableBreakdownEntry(String source, int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count days',
      one: '$count day',
    );
    return '$source: $_temp0';
  }

  @override
  String get wearableNotMeasuredTitle => 'Not measured';

  @override
  String wearableNotMeasuredFooter(String labels) {
    return '$labels — your connected devices don\'t send these values. It\'s neither an error nor a zero.';
  }

  @override
  String get wearableLoadFailed =>
      'The daily overview could not be loaded. Check your connection and try again (pull the page down).';

  @override
  String get dataSourcePriorityIntro =>
      'If you wear several devices at once, some values are reported by each of them. Here you decide which device the app should trust more for each value.';

  @override
  String get dataSourcePriorityNotePrefer =>
      'Choosing a source only gives it priority — it doesn\'t switch anything off. If the chosen device sends nothing on a given day, the next one in order is used automatically. So you won\'t lose any values.';

  @override
  String get dataSourcePriorityNotePerValue =>
      'This is set for each value separately, not per device. Sleep from Oura and heart rate from Garmin is a common and correct combination.';

  @override
  String get dataSourcePriorityNoteAlarms =>
      'This has no effect on low or high glucose alerts — those come from the sensor through their own path.';

  @override
  String dataSourcePrioritySingleSource(String source) {
    return 'Only possible source: $source';
  }

  @override
  String get dataSourcePriorityAuto => 'Automatic (default)';

  @override
  String dataSourcePriorityAutoSub(String order, String reason) {
    return 'Order: $order. $reason';
  }

  @override
  String dataSourcePriorityPrefer(String source) {
    return 'Prefer $source';
  }

  @override
  String get dataSourcePrioritySameAsAuto => 'Same as automatic, but fixed.';

  @override
  String dataSourcePriorityFirstPlace(String source) {
    return '$source will go first; the others will remain as a backup.';
  }

  @override
  String get garminDashboardChangePriority =>
      'Change which source wins for each value';

  @override
  String get labsTitle => 'Patient card';

  @override
  String get labsTabValues => 'Values';

  @override
  String get labsTabDocuments => 'Documents';

  @override
  String get labsAddValue => 'Add value';

  @override
  String get labsUploadDocument => 'Upload document';

  @override
  String get notifHistoryTitle => 'Notification history';

  @override
  String get notifHistoryClearTitle => 'Delete history?';

  @override
  String get notifHistoryClearBody =>
      'Only this archive on the phone will be deleted. Displayed notifications and alarm settings will not be affected.';

  @override
  String get notifHistoryClearConfirm => 'Delete';

  @override
  String get notifHistoryClearTooltip => 'Delete history';

  @override
  String notifHistoryHeader(int count) {
    return 'Last $count notifications. Tap for the full text.';
  }

  @override
  String get notifHistoryEmptyTitle => 'No notifications yet';

  @override
  String get notifHistoryEmptyBody =>
      'As soon as the app sends you an alert, you will find it here, even after it has been cleared from the notification bar.';

  @override
  String get notifDetailHistory => 'History';

  @override
  String get notifDetailClose => 'Close';

  @override
  String get notificationsHistorySub => 'Read the full text, even afterwards';

  @override
  String get notificationsPostMealSavedLocally =>
      'Saved on the phone, the server has not confirmed yet. Sending will be retried automatically — until then the server keeps watching the previous threshold.';

  @override
  String get notificationsDiagnostics => 'Notification diagnostics';

  @override
  String get notificationsDiagnosticsHelp =>
      'Keep the app OPEN for 1 minute and watch:\n• The immediate one arrived, the scheduled one did NOT → the phone is killing alarms (Xiaomi, Huawei, Honor, Oppo, Vivo and others): turn on Autostart and set Battery to \"No restrictions\".\n• The immediate one did NOT arrive → turn on notifications for the „Připomínka dávky inzulínu\" (insulin dose reminder) channel.';

  @override
  String get notificationsClose => 'Close';

  @override
  String get notificationsPermTitle => 'System notification permission';

  @override
  String get notificationsPermChecking => 'Checking status…';

  @override
  String get notificationsPermGranted => 'Allowed by the system.';

  @override
  String get notificationsPermDenied =>
      'Blocked — alerts and reminders from GlucoBite will not be shown.';

  @override
  String get notificationsPermAllow => 'Allow';

  @override
  String get notificationsPermDeniedSettings =>
      'Blocked in the system — alerts and reminders from GlucoBite will not be shown. It can only be allowed in the phone settings.';

  @override
  String get notificationsPermUnknown =>
      'The status could not be determined — don\'t assume notifications are allowed. Check it in the phone settings.';

  @override
  String infoButtonSemantics(String title) {
    return 'Explanation: $title';
  }

  @override
  String get infoButtonIdealValues => '🎯 Ideal values:';

  @override
  String get infoButtonOk => 'Got it';

  @override
  String tirBarTitr(String pct) {
    return 'TITR 3.9–7.8: $pct%';
  }

  @override
  String get debugPenScanDisplayOnly =>
      '(The debug scan only displays doses — it saves nothing. To save them, use the regular pen scan.)';

  @override
  String get settingsMyDataSubtitle =>
      'Download a copy of your data, deactivate or delete your account';

  @override
  String get settingsBolusMethodTitle => 'Bolus calculation method';

  @override
  String get settingsBolusMethodSubtitle =>
      'MIDI (history) + ICR (grams/U) + ISF (correction)';

  @override
  String get settingsBolusMethodDialogTitle => 'ℹ️ Calculation method';

  @override
  String get settingsBolusMethodMidi =>
      'MIDI (Multi-dose Insulin Dosing Intelligence)\nLearns from your history how you respond to specific meals. Most accurate for repeated meals.';

  @override
  String get settingsBolusMethodClassic =>
      'Classic calculation (ICR + ISF)\nICR: grams of carbs / 1 U of insulin\nISF: 1 U lowers glucose by X mmol/L\nCorrection = (current - correction target) / ISF';

  @override
  String get settingsBolusMethodIsfPriority =>
      'ISF priority:\n1. Calculated from your corrections for this part of the day (at least 5 corrections)\n2. Calculated for the whole day (at least 10 corrections)\n3. Manual (from your doctor) — only if entered, otherwise skipped\n4. 100 ÷ total daily dose (at least 5 days of doses)\nAt night, your own ISF may only reduce the dose, never increase it.\nIf the manual and calculated values differ by more than 25 %, the app asks what to do.';

  @override
  String get settingsBolusMethodIcrPriority =>
      'ICR priority:\n1. Manual (from your doctor)\n2. Rule of 500 (500/TDD)';

  @override
  String get settingsBolusMethodOk => 'Got it';

  @override
  String get settingsCgmSmoothingTitle => 'Smooth the CGM curve';

  @override
  String get settingsCgmSmoothingSubtitle =>
      'Smooths the overview chart with a moving average (visual only, measured values stay unchanged).';

  @override
  String get settingsAgoJustNow => 'just now';

  @override
  String settingsAgoHours(int hours) {
    return '$hours h ago';
  }

  @override
  String settingsAgoDays(int days) {
    return '$days d ago';
  }

  @override
  String get settingsBgWaitingFirstData =>
      'Monitoring is running, waiting for the first data…';

  @override
  String get settingsBgLastCgmNone => 'Last CGM reading: — (none yet)';

  @override
  String settingsBgLastCgm(String ago) {
    return 'Last CGM reading: $ago';
  }

  @override
  String settingsBgLastCgmStale(String ago) {
    return 'Last CGM reading: $ago — the sensor is not delivering data';
  }

  @override
  String settingsBgCycles(String service, String backup, String app) {
    return 'Cycle — service: $service · safety net: $backup · app: $app';
  }

  @override
  String settingsBgLastPush(String ago) {
    return 'Last upload: $ago';
  }

  @override
  String settingsBgLastError(String error, String ago) {
    return 'Last error: $error ($ago)';
  }

  @override
  String get settingsTestNotificationTitle => 'Try a test notification';

  @override
  String get settingsTestNotificationSubtitle =>
      'Sends one test notification. If it does not arrive, an alarm will not arrive either.';

  @override
  String get settingsTestNotificationSent =>
      'Sent. If nothing arrived within a few seconds, check the notification permission above.';

  @override
  String settingsTestNotificationFailed(String error) {
    return 'Failed to send: $error';
  }

  @override
  String get settingsTestLowAlarmTitle => 'Test the low glucose alarm';

  @override
  String get settingsTestLowAlarmSubtitle =>
      'Sends a test alarm through the same channel and sound as a real low glucose alarm, including the Do Not Disturb override if you have it turned on and allowed above. It is not recorded as a real alarm.';

  @override
  String get settingsTestLowAlarmNotifTitle => 'TEST — low glucose alarm';

  @override
  String get settingsTestLowAlarmNotifBody =>
      'This is only a test of the alarm. No glucose was measured.';

  @override
  String get settingsTestLowAlarmSent =>
      'Test alarm sent. If you cannot hear it, check the notification permission and the Do Not Disturb override above, and the alarm volume and the low glucose alarm channel settings in the system.';

  @override
  String get settingsDndDialogTitle => '🔕 Allow overriding Do Not Disturb';

  @override
  String get settingsDndDialogBody =>
      'For the low glucose alarm to wake you even in Do Not Disturb mode, you must allow GlucoBite access to the system \"Do Not Disturb\" settings.\n\nIn the next step, find GlucoBite in the list and turn the switch on.';

  @override
  String get settingsLater => 'Later';

  @override
  String get settingsDndOff =>
      'Off — in Do Not Disturb mode, night-time hypoglycaemia will NOT wake you';

  @override
  String get settingsDndActive =>
      'The low glucose alarm will sound even in Do Not Disturb mode';

  @override
  String get settingsDndChecking => 'Checking status…';

  @override
  String get settingsDndMissingPermission =>
      'System permission missing — you will not hear the alarm in Do Not Disturb mode';

  @override
  String get settingsDndTitle => 'Hypo alarm overrides Do Not Disturb';

  @override
  String get settingsDndScope =>
      'Applies ONLY to low glucose. Dose reminders, check-up reminders and high glucose do not override Do Not Disturb.';

  @override
  String get lluOmezeniPrihlaseni =>
      'LibreLinkUp has temporarily limited sign-ins (too many attempts in a short time). Don\'t retry — wait about 15–30 minutes, the app will then try again by itself.';

  @override
  String get jednotkyJenCileAPrahy =>
      'Applies only to entering targets and thresholds. Elsewhere glucose is shown in mmol/L (in the setup wizard in the chosen unit — targets and the first sensor value).';

  @override
  String get loginUcetDeaktivovan =>
      'The account is deactivated (the data is kept). Your server\'s administrator can enable it again — contact them.';

  @override
  String get alarmDokolaTitle => 'Low glucose alarm keeps ringing';

  @override
  String alarmDokolaDesc(int minutes) {
    return 'The alarm sound repeats until you open or dismiss the notification, or start using the app (pulling down the notification shade while the app is open also silences it) — for at most $minutes minutes, then it goes quiet and, while glucose stays low, sounds again in 15 minutes. It keeps playing during a call (except in Do Not Disturb). In Do Not Disturb it plays through the system and another notification may interrupt it. Useful when a parent hears the alarm at night from another room. Default: off.';
  }

  @override
  String get alarmDokolaPotrebujeNerusit =>
      'Keeps ringing only with the switch above turned on (alarm through Do Not Disturb).';

  @override
  String get syncPanelTitle => 'Synchronization';

  @override
  String syncPanelPosledni(String when) {
    return 'Last synchronization: $when';
  }

  @override
  String get syncPanelVseOdeslano =>
      '✓ Everything sent — nothing is waiting in the phone.';

  @override
  String syncPanelCeka(String popis) {
    return 'Waiting to be sent: $popis. Nothing is deleted, the app keeps trying.';
  }

  @override
  String get syncPanelZjistuji => 'Checking what is waiting to be sent…';

  @override
  String get syncPanelNevime =>
      'Could not find out what is waiting to be sent. Try sending again.';

  @override
  String get syncPanelProbiha => 'Sending…';

  @override
  String get watchdogTitle => '⚠️ Background glucose monitoring is not running';

  @override
  String watchdogBody(int minutes) {
    return 'GlucoBite has not collected sensor data for $minutes minutes. Alarms (including the night hypo alarm) are NOT being evaluated now. Open the app. If this keeps happening, check Settings → Background monitoring and battery optimization; on Xiaomi, Huawei, Honor, Oppo, Realme, OnePlus and Vivo phones also Autostart.';
  }

  @override
  String get settingsDndNoAccessWarn =>
      'Without the \"Do Not Disturb access\" permission, Android will silence the alarm.';

  @override
  String get settingsAllow => 'Allow';

  @override
  String get exactAlarmDenied =>
      '⛔ The system has denied the app exact alarms — dose reminders and the monitoring safety net may come late';

  @override
  String get profileIsfHelpBody =>
      'Determines by how many mmol/L 1 U of insulin lowers glucose.\n\nWhere to find it:\n• From your diabetologist (most accurate)\n• The app estimates it from history (5+ corrections)\n• Or Rule of 100: ISF = 100 / TDD\n\nPriority: from history for the part of the day > from history for the whole day > manual (only if entered) > Rule of 100\nTypical values: 1.5 – 4.0 mmol/L/U';

  @override
  String get profileLoadErrorTitle => 'Could not load the profile';

  @override
  String get profileLoadErrorCheckConnection => 'Check your connection.';

  @override
  String get profileLoadErrorNothingSaved =>
      'Until the profile loads, nothing can be saved — nothing will be overwritten.';

  @override
  String get profileRetry => 'Try again';

  @override
  String get accountTitle => 'Account and identity';

  @override
  String get accountSaved => 'Account saved';

  @override
  String accountSaveFailed(String error) {
    return 'Could not save: $error';
  }

  @override
  String get accountIdentitySection => 'Identity';

  @override
  String get accountFirstNameHint => 'e.g. John';

  @override
  String get accountLastNameHint => 'e.g. Doe';

  @override
  String accountMaxChars(int max) {
    return 'Max. $max characters';
  }

  @override
  String get accountAddress => 'Address';

  @override
  String get accountAddressHint => 'Street, city, postcode';

  @override
  String get accountLoginSection => 'Login details';

  @override
  String get accountUnavailable => 'Unavailable';

  @override
  String get accountPrivacyNote =>
      '🔒 Your data is stored only on your server. It is not shared with third parties.';

  @override
  String get accountSave => 'Save account';

  @override
  String get accountPasswordChanged => 'Password has been changed';

  @override
  String get accountChangePasswordTitle => 'Change password';

  @override
  String get accountCurrentPassword => 'Current password';

  @override
  String get accountCurrentPasswordRequired => 'Enter your current password';

  @override
  String get accountPasswordMinHint => 'At least 8 characters';

  @override
  String get accountPasswordTooShort =>
      'Password must be at least 8 characters long';

  @override
  String get accountPasswordMustDiffer => 'The new password must be different';

  @override
  String get accountNewPasswordAgain => 'New password again';

  @override
  String get accountChangePasswordButton => 'Change password';

  @override
  String get loginForcedLogoutTitle => 'You have been logged out';

  @override
  String get loginForcedLogoutBody =>
      'The app lost its login to the server. Since then, alarms are NOT being evaluated — including the night-time hypo alarm. Please log in again; monitoring will then start on its own.';

  @override
  String get loginTemporaryError =>
      'Automatic login did not work just now (probably no network). You are still logged in on the phone — try again once you have a network, or log in below.';

  @override
  String get loginRetry => 'Try again';

  @override
  String get pendingSyncAttentionTitle => 'Needs attention';

  @override
  String pendingSyncAttentionCatalog(int count) {
    return 'Meals catalogue: $count — waiting for your decision (an edit or a phone × server difference).';
  }

  @override
  String pendingSyncAttentionHistory(int count) {
    return 'Record history: $count — the server did not accept the record, it stays on the phone.';
  }

  @override
  String pendingSyncAttentionStuck(int count, int days) {
    return '⚠ Cannot be sent: $count — waiting for more than $days days. Nothing is deleted, the app keeps trying.';
  }

  @override
  String pendingSyncAttentionDoses(int count) {
    return '⚠ Insulin doses: $count — the server did not accept them (e.g. amount out of range or a time in the future). They stay on the phone and in the history — correct or delete them.';
  }

  @override
  String pendingSyncAttentionGlucose(int count) {
    return '⚠ Glucose: $count — the server did not accept the value (out of range or an invalid time). It stays on the phone and is no longer sent to the server.';
  }

  @override
  String get pendingSyncOpenCatalog => 'Open meals catalogue';

  @override
  String get pendingSyncOpenHistory => 'Open record history';

  @override
  String get pendingSyncRetrySend => 'Try sending again';

  @override
  String pendingSyncAttentionLinks(int count, int hours) {
    return '⚠ Dose-to-meal link: $count — waiting for more than $hours h. Nothing is deleted, the app keeps trying; the reason is below.';
  }

  @override
  String get syncDuvodJidloOdmitnuto =>
      'the server did not accept the meal this dose belongs to — the link is waiting for it';

  @override
  String get syncDuvodJidloNeodeslano =>
      'the meal has not been sent to the server yet — the link will wait and go out on its own';

  @override
  String get syncDuvodDavkaNeodeslana =>
      'the dose has not been sent to the server yet — the link will wait and go out on its own';

  @override
  String get syncDuvodDavkaOdmitnuta =>
      'the server did not accept the dose — the link is waiting for it';

  @override
  String get syncDuvodDavkaBezId =>
      'the server has not confirmed the dose yet (the phone does not know its server number) — the app is looking it up itself';

  @override
  String get syncDuvodDavkaNaServeruNeni =>
      'the server does not have this dose (probably deleted earlier and read again from the pen) — the app cannot link it on its own';

  @override
  String get syncDuvodJidloSmazano =>
      'the meal was deleted on the phone — the link has nowhere to go';

  @override
  String syncDuvodServerOdmitl(String kod) {
    return 'the server rejected the record (error $kod)';
  }

  @override
  String get syncDuvodVypadek =>
      'connection or server outage — the app keeps trying';

  @override
  String get syncDuvodNeznamy => 'reason unknown (the app did not record it)';

  @override
  String syncCoUdelatJidlo(String cas) {
    return 'What to do: open the meal $cas in the record history, check it and save it again — or tap “Try sending again”.';
  }

  @override
  String syncCoUdelatDavka(String cas) {
    return 'What to do: open the dose $cas in the record history and check it (correct or delete it).';
  }

  @override
  String syncCoUdelatPriradit(String cas) {
    return 'What to do: open the dose $cas in the record history and link it to the right meal again.';
  }

  @override
  String get syncCoUdelatZnovu => 'What to do: tap “Try sending again”.';

  @override
  String get syncCoUdelatNahlasit =>
      'What to do: the dose stays on the phone; please report this to the app administrator — nothing was deleted.';

  @override
  String get syncCoUdelatPockat =>
      'What to do: nothing — it will go out on its own; if it takes long, tap “Try sending again”.';

  @override
  String syncPolozkaJidlo(String nazev, String cas, String duvod) {
    return 'Meal “$nazev” ($cas): $duvod.';
  }

  @override
  String syncPolozkaJidloBezNazvu(String cas, String duvod) {
    return 'Meal ($cas): $duvod.';
  }

  @override
  String syncPolozkaVazba(String cas, String duvod) {
    return 'Link of the dose from $cas to a meal: $duvod.';
  }

  @override
  String syncPolozkaJine(String cas, String duvod) {
    return 'Record ($cas): $duvod.';
  }

  @override
  String syncPolozkyDalsi(int count) {
    return '… and more: $count';
  }

  @override
  String get syncZnovuOdesilam => 'Sending again…';

  @override
  String get syncZnovuBezi =>
      'Sync is already running — wait a moment and then check the icon; if it is still lit, try again.';

  @override
  String syncZnovuOffline(int count) {
    return 'You are offline. Back in the queue: $count — it will be sent on its own once connected.';
  }

  @override
  String get syncZnovuChyba =>
      'Sync did not succeed right now (network or server). Nothing was deleted — try again later.';

  @override
  String syncZnovuOdeslano(int count) {
    return 'Sent: $count.';
  }

  @override
  String syncZnovuBlokovano(int count, String duvod) {
    return 'Still blocked: $count — $duvod.';
  }

  @override
  String syncZnovuCeka(int count, String duvod) {
    return 'Waiting: $count — $duvod.';
  }

  @override
  String get syncZnovuNicNevisi => 'Nothing else is pending.';

  @override
  String historieNenabiziSe(int pocet, int min) {
    return '📊 “From history” is not offered yet — only $pocet of the $min needed meals with their own dose were evaluated as successful.';
  }

  @override
  String get historieDuvodZadnyZaznam =>
      'This meal has no record in the history yet.';

  @override
  String historieDuvodCeka(int count) {
    return '⏳ Waiting for evaluation: $count — evaluated automatically, at the earliest 4 h after the meal.';
  }

  @override
  String historieDuvodNelzePosoudit(int count) {
    return '❔ Cannot be assessed: $count — data after the meal were missing (typically a CGM gap), so they do not count.';
  }

  @override
  String historieDuvodNeuspech(int count) {
    return '❌ Not successful: $count — glucose after the meal was not on target, so they are not used for the suggestion.';
  }

  @override
  String historieDuvodSdileny(int count) {
    return '👥 Shared bolus: $count — one dose for several meals, it cannot be split.';
  }

  @override
  String historieDuvodBezDavky(int count) {
    return '💉 Without its own dose: $count — no dose was linked to the meal (only a correction or a dose for another meal).';
  }

  @override
  String historieDuvodJinaSkupina(int count) {
    return '🔀 Different amount of active insulin: $count — the app now only uses meals with active insulin similar to what you have now.';
  }

  @override
  String historieDuvodPribude(int min) {
    return 'It will be offered automatically once there are $min successful meals with their own dose.';
  }

  @override
  String get historieDuvodBezMealId =>
      '📊 “From history” is not offered: the meal has no server number (it is not in the catalogue or has not been sent yet), so the app cannot find its history.';

  @override
  String historieDuvodServerNeposila(int pocet, int min) {
    return '📊 “From history” is not offered yet ($pocet of the $min needed meals counted). We do not know exactly why — the server does not send the reason (older server version).';
  }

  @override
  String historieDuvodNespocitano(int pocet, int min) {
    return '📊 “From history” is not offered yet ($pocet of the $min needed meals counted). We do not know exactly why right now — the server could not work out the reason this time; try again later.';
  }

  @override
  String get bloodPressureErrorBothRequired =>
      'Enter both systolic and diastolic pressure (whole numbers).';

  @override
  String bloodPressureErrorSysRange(int min, int max) {
    return 'Systolic must be $min–$max mmHg.';
  }

  @override
  String bloodPressureErrorDiaRange(int min, int max) {
    return 'Diastolic must be $min–$max mmHg.';
  }

  @override
  String get bloodPressureErrorSysNotAboveDia =>
      'Enter valid values (systolic > diastolic)';

  @override
  String bloodPressureErrorPulseRange(int min, int max) {
    return 'Pulse must be $min–$max beats/min.';
  }

  @override
  String bloodPressureErrorNoteTooLong(int max) {
    return 'The note is longer than $max characters.';
  }

  @override
  String bloodPressureSaveFailed(String error) {
    return 'The reading was not saved: $error';
  }

  @override
  String get bloodPressureSaved => 'Reading saved';

  @override
  String get bloodPressureTitle => '🩺 Blood pressure reading';

  @override
  String get bloodPressureSystolicLabel => 'Systolic (mmHg)';

  @override
  String get bloodPressureDiastolicLabel => 'Diastolic (mmHg)';

  @override
  String get bloodPressurePulseLabel => 'Pulse (bpm) — optional';

  @override
  String get bloodPressureNoteLabel => 'Note (optional)';

  @override
  String get bloodPressureClassNormal => '🟢 Normal (<120/80)';

  @override
  String get bloodPressureClassElevated => '🟡 Elevated (120-129/<80)';

  @override
  String get bloodPressureClassHyper1 =>
      '🟠 Hypertension stage 1 (130-139/80-89)';

  @override
  String get bloodPressureClassHyper2 => '🔴 Hypertension stage 2 (≥140/≥90)';

  @override
  String get bloodPressureReference =>
      'Normal: <120/80\nElevated: 120-129/<80\nHypertension stage 1: 130-139/80-89\nHypertension stage 2: ≥140/≥90\nADA 2025 target (T1D): <130/80';

  @override
  String get bloodPressureSave => 'Save reading';

  @override
  String settingsRestoreVaultNotSaved(String items) {
    return 'Alarm thresholds have been restored from the backup, but $items could not be saved to the phone (the phone\'s secure storage is not working). Check them in Settings.';
  }

  @override
  String get settingsRestoreNotVerified =>
      'Settings have not been verified against the server yet';

  @override
  String get settingsRestoreDownloadFailed =>
      'Settings could not be downloaded from the server';

  @override
  String get settingsRestoreMaybeDefaults =>
      '— the alarm thresholds below may be DEFAULTS, not yours';

  @override
  String get settingsRestoreRetryAuto => 'We will try again automatically.';

  @override
  String settingsRestoreFailuresInRow(int count) {
    return '$count× in a row';
  }

  @override
  String get settingsRestoreRetrying => 'Trying…';

  @override
  String get settingsRestoreRetryNow => 'Try now';

  @override
  String get settingsRestoreKeySensorType => 'sensor type';

  @override
  String get settingsRestoreKeyPenType => 'pen type';

  @override
  String get settingsRestoreKeyGlucoseUnit => 'glucose unit';

  @override
  String settingsRestoreListAnd(String list, String last) {
    return '$list and $last';
  }

  @override
  String get wizardV2TargetRestoreRecommended => 'Restore recommended';

  @override
  String get wizardV2ProfileSavePartial =>
      'Name and weight saved, ICR/ISF NOT yet — the profile could not be loaded. You can continue, but save ICR/ISF again.';

  @override
  String get bolusOfferNotOfferedOffline =>
      'Meal saved offline 💾 — it will sync once you\'re connected. A bolus recommendation is not available without a connection.';

  @override
  String get bolusOfferNotOfferedTooOld =>
      'Meal recorded retrospectively. A bolus recommendation is not available for meals older than 1 hour.';

  @override
  String get bolusOfferNotOfferedNoCarbs =>
      'Meal saved. I\'m not offering a dose recommendation — the meal has no carbs and the app has no history for it. Add the carbs in the catalogue.';

  @override
  String get quickAddMealNoCarbsSaved =>
      'Meal saved. It has 0 g of carbs, so I\'m not offering a meal dose.';

  @override
  String dashboardTirSection(int hours) {
    return 'Time in range — $hours h';
  }

  @override
  String get dashboardAppointmentSection => 'Doctor\'s appointment';

  @override
  String get dashboardAlarmsFollowThisSensor =>
      'GlucoBite alarms now follow this sensor.';

  @override
  String get dashboardLegendInsulin => 'Insulin';

  @override
  String get dashboardLegendMeal => 'Meal';

  @override
  String dashboardChartTarget(String low, String high, String mode) {
    return 'Target $low–$high · $mode';
  }

  @override
  String get dashboardChartSmoothed => 'Smoothed';

  @override
  String get dashboardChartRaw => 'Raw data';

  @override
  String get dashboardBothSensorsActive => 'Both sensors active';

  @override
  String dashboardStaleDataMinutes(int minutes) {
    return 'Old data · $minutes min ago · waiting for a new reading';
  }

  @override
  String dashboardStaleDataHours(int hours) {
    return 'Old data · $hours h ago · waiting for a new reading';
  }

  @override
  String dashboardStaleDataDays(int days) {
    return 'Old data · $days d ago · waiting for a new reading';
  }

  @override
  String cgmPriorityPromptQuestionTwo(String labels) {
    return 'I can see two sensors ($labels) — which one is your main one? Alarms, doses and the chart will follow it.';
  }

  @override
  String cgmPriorityPromptQuestionMany(String labels) {
    return 'I can see several sensors ($labels) — which one is your main one? Alarms, doses and the chart will follow it.';
  }

  @override
  String get cgmPriorityPromptInterim =>
      'Until you choose, GlucoBite alarms watch all sensors.';

  @override
  String get cgmPriorityPromptLater => 'Later';

  @override
  String get cgmPriorityPromptReminder =>
      'Alarms are watching both sensors — choose the priority one';

  @override
  String get dashboardPrimeDoseLabel => 'priming shot';

  @override
  String get dashboardDoseRapid => 'Rapid';

  @override
  String get dashboardDoseLong => 'Long-acting';

  @override
  String get morningStrainComponentTemperature => 'temperature';

  @override
  String get morningStrainComponentSleep => 'sleep';

  @override
  String get morningStrainComponentRestingHr => 'resting heart rate';

  @override
  String get morningStrainComponentReadiness => 'readiness';

  @override
  String morningStrainDataFrom(int day, int month) {
    return 'Data from $day/$month — not from last night';
  }

  @override
  String get morningStrainNightUnknown =>
      'We don\'t know which night the data is from';

  @override
  String get morningStrainRiskHigh => 'high risk';

  @override
  String get morningStrainRiskElevated => 'elevated risk';

  @override
  String get morningStrainRiskMild => 'mild risk';

  @override
  String get morningStrainRiskLow => 'low risk';

  @override
  String morningStrainTitle(int score) {
    return 'Morning prediction: $score/100';
  }

  @override
  String morningStrainMissing(String components) {
    return 'Missing: $components';
  }

  @override
  String get dashboardStatAvg => 'Avg';

  @override
  String rescueErrorMaxPieces(int max) {
    return 'At most $max pcs. More? Enter grams under “Something else this time”.';
  }

  @override
  String rescueErrorMaxGrams(int max) {
    return 'At most $max g.';
  }

  @override
  String rescueErrorMaxGramsTotal(int max) {
    return 'At most $max g in total.';
  }

  @override
  String get rescueTimeYesterday => 'yesterday';

  @override
  String get isfDisagreeTitle => 'Manual ISF × from history';

  @override
  String get isfDisagreeDeleteManual => 'Delete manual';

  @override
  String get isfDisagreeEdit => 'Edit';

  @override
  String get isfDisagreeKeep => 'Keep';

  @override
  String get isfDisagreeDeleted => 'Manual ISF deleted.';

  @override
  String get isfDisagreeKept => 'OK, I\'m keeping the manual ISF.';

  @override
  String get isfDisagreeSaveFailed =>
      'The choice could not be saved — I\'ll ask again next time.';

  @override
  String get cgmConnectAccountChanged =>
      'The account changed in the meantime — connect the sensor again.';

  @override
  String get insulinPensAutoPrimeTitle => 'Detect priming shots automatically';

  @override
  String insulinPensAutoPrimeInfo(String units, int minutes) {
    return 'The pen records a priming shot (flow test) as a dose. When on: an entry of up to $units U followed within $minutes min by another entry from this pen is marked as a priming shot — it does not count towards active insulin (it is still deducted from the pen supply). Applies only to doses read from the pen, not to manual entries.';
  }

  @override
  String get insulinPensAutoPrimeMaxLabel => 'Priming shot up to';

  @override
  String get insulinPensAutoPrimeWindowLabel => 'Next dose within';

  @override
  String insulinPensAutoPrimeWindowValue(int minutes) {
    return '$minutes min';
  }

  @override
  String get insulinPensAutoPrimeUndoHint =>
      'After a scan you will see what was marked and can undo it. The last entry with nothing after it yet is not marked — the next scan decides.';

  @override
  String penScanAutoPrimeMarked(String units, String time) {
    return 'First entry ($units U, $time) marked as a priming shot.';
  }

  @override
  String penScanAutoPrimeMarkedMany(int count) {
    return 'Marked as priming shots: $count.';
  }

  @override
  String get penScanAutoPrimeUndo => 'Undo';

  @override
  String penScanAutoPrimeUndone(String units) {
    return 'Undone — $units U counts as a dose.';
  }

  @override
  String get penScanAutoPrimeFootnote =>
      'A priming shot does not count towards active insulin. You can also change it in the record history.';

  @override
  String get penScanAutoPrimeUndoFailed =>
      'Undo failed — unmark it in the record history (Pen priming).';

  @override
  String get recordHistoryPrimeLabel => 'priming shot';

  @override
  String get recordHistoryPrimeAutoLabel => 'priming shot (automatic)';

  @override
  String get penReadEchoPlusWarning =>
      'Read the pen with the dial at 0, after the dose is finished, and not right after reading it with another app.';

  @override
  String get penReadTransferring =>
      'Reading the pen… keep it at the phone until it is done.';

  @override
  String get penReadTimeoutNoPen =>
      'The pen was not detected. Hold it to the phone and try again.';

  @override
  String penReadRetryIn(int seconds) {
    return 'Try again (in $seconds s)';
  }

  @override
  String penReadWaitBeforeNext(int seconds) {
    return 'Please wait a moment before the next pen reading ($seconds s)…';
  }

  @override
  String get penReadAlreadyRunning => 'A pen reading is already in progress.';

  @override
  String get penReadPenEnded =>
      'The pen ended the connection. Wait a moment and try again.';

  @override
  String penReadUnknownTitle(int count) {
    return 'Doses without size: $count';
  }

  @override
  String get penReadUnknownBody =>
      'The pen recorded the time of the dose but not the units. These doses are NOT counted in IOB — fill in the units if you know them. Do not repeat the dose, check your glucose.';

  @override
  String penReadUnknownItem(String time) {
    return 'Dose $time — size unknown';
  }

  @override
  String get penReadUnknownFill => 'Fill in';

  @override
  String get penReadUnknownDismiss => 'Not a dose';

  @override
  String penReadUnknownOld(int count) {
    return 'Older records without size (more than 14 days): $count — not transferred.';
  }

  @override
  String get penReadNoKnownSizeDoses => 'No new doses with a known size';

  @override
  String penReadIobUnknownWarning(int hours) {
    return 'There is a dose of unknown size in the last $hours h — IOB may be higher.';
  }

  @override
  String get penReadUnknownSectionTitle => 'Doses of unknown size';

  @override
  String get penReadModelLabel => 'Pen model';

  @override
  String get penReadModelUnknown => 'Not sure';

  @override
  String get penReadEchoPlusTileDesc =>
      'NFC smart pen with dose memory (0.5 U steps)';

  @override
  String get penReadAutoPrimeUndoAll => 'Undo the whole reading';

  @override
  String penReadAutoPrimeWizardMarked(int count) {
    return 'Automatically marked as priming: $count';
  }

  @override
  String get penReadAutoPrimeWizardUndone =>
      'Priming marks from this reading were undone — the records count as doses.';

  @override
  String get penReadAutoPrimeWizardHint =>
      'The rule also applies to this first reading. Every mark can be undone.';

  @override
  String get t1aRegisterInviteCodeTooLong =>
      'The invite code usually has 16 characters — paste only the code itself.';

  @override
  String get t1aCgmConsentTitle => 'Consent to connect your sensor';

  @override
  String get t1aCgmConsentWhy =>
      'We download your sensor glucose readings from the manufacturer\'s cloud (Dexcom Share or LibreLinkUp) — a third-party service. To connect to it, we need your explicit consent to connect with third-party services.';

  @override
  String get t1aCgmConsentWithout =>
      'You can continue the setup without consent, but the sensor will not be connected now, so sensor glucose readings (and low glucose alerts based on them) will not reach the app. You can give consent later in Settings → “Souhlasy a soukromí dat” (consents and data privacy).';

  @override
  String get t1aCgmConsentShowText => 'Full consent text';

  @override
  String get t1aCgmConsentCheckbox =>
      'I consent to connecting with third-party services';

  @override
  String get t1aCgmConsentGranted =>
      'Consent to connect is given — you can connect your sensor.';

  @override
  String get t1aCgmConsentLoadFailed =>
      'The consent text could not be loaded. Check your internet connection and try again. You can still continue the setup.';

  @override
  String get t1aCgmConsentRetry => 'Try again';

  @override
  String get t1aCgmConsentSaveFailed =>
      'The consent could not be saved. Check your connection and please try again.';

  @override
  String get t1aSupplyStockInsulinQuestion =>
      'How many spare cartridges (or disposable pens) do you have at home — not counting the one currently in your pen?';

  @override
  String get t1aSupplyStockInsulinQuantity =>
      'Spare cartridges / pens (not the one in use)';

  @override
  String get t1aChartSmoothingInfoTitle => 'Smoothed / Raw data';

  @override
  String get t1aChartSmoothingInfoBody =>
      'Smoothed: the chart line is smoothed for the eye only, using a weighted moving average of neighbouring readings. The newest and oldest points are not moved.\n\nRaw data: every reading exactly as it came from the sensor.\n\nThe current value at the top, stored data, statistics and alerts always use the measured values — smoothing only changes how the line looks. You can switch it in Settings → Smooth the CGM curve.';

  @override
  String t1fAccentSubtitle(String name) {
    return 'Accent colour: $name';
  }

  @override
  String get t1fAccentSheetTitle => 'Accent colour';

  @override
  String get t1fAccentSheetNote =>
      'Changes buttons, switches and highlights. Glucose, alarm and warning colours always stay the same.';

  @override
  String get t1fAccentCopper => 'Copper (default)';

  @override
  String get t1fAccentLavender => 'Lavender';

  @override
  String get t1fAccentBlue => 'Blue';

  @override
  String get t1fAccentTeal => 'Teal';

  @override
  String get t1fAccentRose => 'Rose';

  @override
  String get t2aDashEditTitle => 'Edit overview';

  @override
  String get t2aDashEditFixedTitle => 'Always at the top';

  @override
  String get t2aDashEditFixedBody =>
      'These parts cannot be hidden or moved: current glucose (including its warnings), hypoglycaemia treatment, the “app is not running fully” bar and the possible illness warning.';

  @override
  String get t2aDashEditCardsTitle => 'Cards — drag ☰ to change the order';

  @override
  String get t2aDashEditHidden => 'Hidden';

  @override
  String get t2aDashEditWarningNote =>
      'Shown even when hidden if there is a warning';

  @override
  String get t2aDashEditReset => 'Reset to default';

  @override
  String get t2aDashEditResetDone =>
      'The overview is back to its default layout.';

  @override
  String get t2aDashEditDragHandle => 'Move card';

  @override
  String get t2aDashCardIob => 'Insulin on board (IOB)';

  @override
  String get t2aDashCardCartridge => 'Insulin left in pen cartridge';

  @override
  String get t2aDashCardSensor => 'Sensor lifetime';

  @override
  String get t2aDashCardSupplies => 'Supplies running low';

  @override
  String get t2aDashCardGarmin => 'Garmin watch';

  @override
  String get t2aDashCardOura => 'Oura — readiness';

  @override
  String get t2aDashCardMorningStrain => 'Morning strain';

  @override
  String get t2aDashCardTir => 'Time in range (TIR)';

  @override
  String get t2aDashCardAppointment => 'Next doctor\'s appointment';

  @override
  String get t2aDashCardRecent => 'Recent records';

  @override
  String t2aDashFooterHidden(int count) {
    return 'Hidden cards: $count · Edit';
  }

  @override
  String get t2aDashHiddenShownWarning =>
      'Hidden card — shown because of a warning';

  @override
  String get t2aGarminTitle => 'Garmin watch';

  @override
  String get t2aGarminSlotsTitle => 'Garmin card — 4 values';

  @override
  String get t2aGarminSlotsHint =>
      'Choose which 4 values from your watch you want to see on the overview. If the watch did not send a value, “—” is shown.';

  @override
  String t2aGarminSlotLabel(int n) {
    return 'Slot $n';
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
    return '$ago ago';
  }

  @override
  String t2aGarminNoDataFor(String ago) {
    return '⚠ no data from the watch for $ago (not on your wrist?)';
  }

  @override
  String get t2aGarminYesterday => 'yesterday';

  @override
  String get t2aGarminMetricHeartRate => 'Heart rate';

  @override
  String get t2aGarminMetricBodyBattery => 'Body Battery (body energy)';

  @override
  String get t2aGarminMetricStress => 'Stress';

  @override
  String get t2aGarminMetricSteps => 'Steps';

  @override
  String get t2aGarminMetricRestingHr => 'Resting heart rate (7-day average)';

  @override
  String get t2aGarminMetricCalories => 'Calories';

  @override
  String get t2aGarminMetricFloors => 'Floors';

  @override
  String get t2aGarminMetricActiveMinutes => 'Active minutes';

  @override
  String get t2aGarminMetricRespiration => 'Respiration';

  @override
  String get t2aGarminMetricSpo2 => 'SpO₂';

  @override
  String get t2aGarminMetricDistance => 'Distance';

  @override
  String get t2aGarminStressCalm => 'Calm';

  @override
  String get t2aGarminStressLow => 'Low';

  @override
  String get t2aGarminStressMedium => 'Medium';

  @override
  String get t2aGarminStressHigh => 'High';

  @override
  String get t2aSettingsEditDashboard => 'Edit overview';

  @override
  String get t2aSettingsEditDashboardSub =>
      'Card order and visibility, Garmin watch values';

  @override
  String get t2cMenuImportAi => 'Import from AI';

  @override
  String get t2cMenuExport => 'Export catalogue';

  @override
  String get t2cNutritionSectionTitle => 'Nutrition (optional)';

  @override
  String get t2cNutritionSectionHint =>
      'Values per default portion. Empty field = unknown. Not used for the dose calculation.';

  @override
  String get t2cKcalLabel => 'Energy (kcal)';

  @override
  String get t2cProteinLabel => 'Protein (g)';

  @override
  String get t2cFatLabel => 'Fat (g)';

  @override
  String get t2cFiberLabel => 'Fibre (g)';

  @override
  String get t2cPortionGramsLabel => 'Portion weight (g)';

  @override
  String t2cNutritionMaxError(String max) {
    return 'At most $max';
  }

  @override
  String get t2cFromImportBadge => 'imported';

  @override
  String t2cKcalShort(String value) {
    return '$value kcal';
  }

  @override
  String t2cCarbsShort(String value) {
    return 'C $value g';
  }

  @override
  String t2cProteinShort(String value) {
    return 'P $value g';
  }

  @override
  String t2cFatShort(String value) {
    return 'F $value g';
  }

  @override
  String t2cFiberShort(String value) {
    return 'Fib $value g';
  }

  @override
  String get t2cImportTitle => 'Import catalogue from AI';

  @override
  String get t2cImportIntro =>
      'You can have an AI (e.g. ChatGPT) prepare your meal catalogue outside the app. 1) Copy the prompt and paste it into the AI together with a list of your meals. 2) Save the AI answer as a .json file, or copy it directly. 3) Pick the file or paste the text from the clipboard — the app checks it and shows a preview. Nothing is saved until you confirm the import.';

  @override
  String get t2cImportWarning =>
      '⚠️ Imported carbs are used in the dose suggestion like any other catalogue meal — so check the values in the preview. Photos are not imported.';

  @override
  String get t2cImportCopyPrompt => 'Copy prompt';

  @override
  String get t2cImportPromptCopied =>
      'The prompt is in the clipboard — paste it into the AI and add your meals.';

  @override
  String get t2cImportShareSample => 'Share sample file';

  @override
  String get t2cSampleSubject => 'GlucoBite — sample meal catalogue file';

  @override
  String get t2cImportPickFile => 'Pick file (.json)';

  @override
  String get t2cImportPaste => 'Paste from clipboard';

  @override
  String get t2cImportClipboardEmpty => 'There is no text in the clipboard.';

  @override
  String get t2cImportPickerUnavailable =>
      'File picking is not available in this app version. Open the file, copy its content and use “Paste from clipboard”.';

  @override
  String get t2cImportReadError => 'The file could not be read.';

  @override
  String get t2cImportNotJson => 'Pick a file with the .json extension.';

  @override
  String get t2cImportOfflineError =>
      'Import needs an internet connection. Nothing was changed — try again when you are online.';

  @override
  String get t2cFileErrJson =>
      'The text is not valid JSON. Check that it contains only JSON with no text around it.';

  @override
  String get t2cFileErrFormat =>
      'The file is not a GlucoBite catalogue (missing “format”: “glucobite-meal-catalog” or the “items” list).';

  @override
  String t2cFileErrUnknownField(String field) {
    return 'The file contains an unknown field “$field”.';
  }

  @override
  String get t2cFileErrVersion =>
      'Unsupported format version (the app only supports version 1).';

  @override
  String t2cFileErrTooMany(String count) {
    return 'The file has $count items, at most 500 are allowed at once.';
  }

  @override
  String get t2cFileErrTooLarge => 'The file is too large (1 MiB at most).';

  @override
  String get t2cFileErrRateLimited =>
      'Too many imports in a row. Try again in 10 minutes.';

  @override
  String get t2cFileErrServerOld =>
      'The server does not support import yet (it needs an update). Nothing was changed.';

  @override
  String get t2cFileErrServer =>
      'The server did not process the request. Nothing was changed — try again later.';

  @override
  String get t2cPreviewTitle => 'Import preview';

  @override
  String t2cPreviewCounts(String total, String selected) {
    return 'Items in file: $total · selected: $selected';
  }

  @override
  String t2cPreviewDuplicate(String name) {
    return '“$name” is already in the catalogue — skipped by default. Tick it to fill only the empty fields.';
  }

  @override
  String t2cPreviewRejected(String reason) {
    return 'Rejected: $reason';
  }

  @override
  String t2cPreviewImportButton(String count) {
    return 'Import selected ($count)';
  }

  @override
  String get t2cPreviewCancel => 'Back';

  @override
  String get t2cWarnMacrosOverGrams =>
      'Nutrients together weigh more than the whole portion — please check.';

  @override
  String get t2cWarnCarbsNearlyAll =>
      'Carbs make up almost the whole portion — is that right?';

  @override
  String get t2cWarnKcalMismatch =>
      'Calories do not match the nutrients (over 25 % difference) — please check.';

  @override
  String get t2cWarnNoGrams =>
      'Portion in pieces without a weight in grams — values cannot be checked.';

  @override
  String get t2cWarnNoCarbs =>
      'Carbs are missing — no dose from grams can be calculated for this meal.';

  @override
  String get t2cReasonItemInvalid => 'the item is not an object';

  @override
  String t2cReasonUnknownField(String field) {
    return 'unknown field “$field”';
  }

  @override
  String t2cReasonMissingField(String field) {
    return 'required field “$field” is missing';
  }

  @override
  String get t2cReasonNameInvalid => 'the name is not text';

  @override
  String get t2cReasonNameLength => 'the name must have 2–120 characters';

  @override
  String get t2cReasonNameForbidden =>
      'the name contains forbidden characters (HTML, a link or invisible characters)';

  @override
  String get t2cReasonUnit => 'the unit must be g, ml, ks or porce';

  @override
  String t2cReasonNumber(String field) {
    return 'field “$field” must be a number or null (not text)';
  }

  @override
  String t2cReasonRange(String field) {
    return 'field “$field” is out of the allowed range';
  }

  @override
  String t2cReasonExceeds(String field) {
    return '“$field” is more than the whole portion weighs';
  }

  @override
  String get t2cReasonMacrosExceed =>
      'carbs, protein and fat together weigh more than the portion';

  @override
  String get t2cReasonGramsMismatch =>
      'for the unit g the portion weight must match the portion size';

  @override
  String t2cReasonDupFile(String number) {
    return 'the same name is already in the file (item no. $number)';
  }

  @override
  String get t2cReasonDupExisting => 'already in the catalogue';

  @override
  String get t2cReasonDupUnsynced =>
      'the same meal on this phone is still waiting to sync — import after it syncs';

  @override
  String get t2cReasonNothingToFill =>
      'the existing item has no empty fields to fill';

  @override
  String get t2cReasonFillPortion =>
      'the catalogue portion is different — values cannot be filled';

  @override
  String get t2cReasonCarbsLimit => 'carbs exceed your safety limit';

  @override
  String get t2cReasonGeneric => 'the item could not be processed';

  @override
  String get t2cServerCheckTitle => 'Server check';

  @override
  String t2cServerCheckBody(String count) {
    return 'The server would not accept $count of the selected items (list below). Import the others?';
  }

  @override
  String get t2cServerCheckContinue => 'Import the others';

  @override
  String get t2cServerNothing =>
      'The server would not accept any of the selected items — nothing was imported.';

  @override
  String get t2cImportChecking => 'Checking on the server…';

  @override
  String get t2cImportRunning => 'Importing…';

  @override
  String get t2cSummaryTitle => 'Import result';

  @override
  String t2cSummaryCounts(
      String created, String filled, String skipped, String rejected) {
    return 'Created $created · filled $filled · skipped $skipped · rejected $rejected';
  }

  @override
  String get t2cSummarySyncNote =>
      'New meals appear in the catalogue after syncing (started automatically) and are marked “imported”.';

  @override
  String get t2cSummaryDone => 'Done';

  @override
  String get t2cStatusCreated => 'created';

  @override
  String t2cStatusFilled(String fields) {
    return 'filled: $fields';
  }

  @override
  String get t2cStatusSkipped => 'skipped';

  @override
  String get t2cStatusNotSelected => 'skipped (not selected)';

  @override
  String get t2cStatusRejected => 'rejected';

  @override
  String get t2cStatusUnknown =>
      '❔ unknown — the server returned nothing for this item';

  @override
  String get t2cImportUncertain =>
      'The connection dropped and we do not know whether the import finished. Check the catalogue after syncing. Importing again skips already created items as duplicates.';

  @override
  String get t2cExportRunning => 'Exporting catalogue…';

  @override
  String t2cExportError(String reason) {
    return 'Export failed: $reason';
  }

  @override
  String get t2cExportOffline => 'Export needs an internet connection.';

  @override
  String get t2cExportSubject => 'GlucoBite — meal catalogue';

  @override
  String get t2cStatsDay => 'Day';

  @override
  String get t2cDayPrev => 'Previous day';

  @override
  String get t2cDayNext => 'Next day';

  @override
  String get t2cDayToday => 'Today';

  @override
  String get t2cDayYesterday => 'Yesterday';

  @override
  String get t2cDayOtherStatsNote =>
      'Other statistics cover longer periods — see Week, Month or 3 months.';

  @override
  String get t2cNutritionCardTitle => 'Nutrition';

  @override
  String get t2cNutritionNoMeals => 'No meal is logged on this day.';

  @override
  String t2cNutritionIncomplete(String total, String known) {
    return '$known of $total meals have data.';
  }

  @override
  String t2cNutritionAtLeast(String value) {
    return 'at least $value';
  }

  @override
  String t2cNutritionMissingFor(String count) {
    return '$count without data';
  }

  @override
  String get t2cNutritionUnknown => 'unknown';

  @override
  String get t2cNutritionLocalSource =>
      'Calculated on the phone (the server was unavailable or does not have all meals yet).';

  @override
  String get t2cNutritionNotInDose =>
      'For overview only — not used for the dose calculation.';

  @override
  String get t2cNutritionLoadFailed =>
      'Nutrition for this day could not be loaded.';

  @override
  String get t2cNutrientKcal => 'Energy';

  @override
  String get t2cNutrientCarbs => 'Carbs';

  @override
  String get t2cNutrientProtein => 'Protein';

  @override
  String get t2cNutrientFat => 'Fat';

  @override
  String get t2cNutrientFiber => 'Fibre';

  @override
  String get b7SettingsInsulinSection => 'Insulin and pens';

  @override
  String get b7ShowPrimeTitle => 'Show pen priming shots';

  @override
  String get b7ShowPrimeSubtitle =>
      'Priming shot before a dose. Off: the Diary and Recent records show a grey line “N priming shots hidden” instead. Still counted in supplies, not in IOB.';

  @override
  String b7PrimesHidden(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other: '$count priming shots hidden',
      one: '$count priming shot hidden',
    );
    return '$_temp0';
  }

  @override
  String get b7PrimesShow => 'show';

  @override
  String get b7DayPickTooltip => 'Pick a day in the calendar';

  @override
  String get b7DayPickHelp => 'Select a day';

  @override
  String get b8FoodSourceBls => 'General food table (BLS)';

  @override
  String get b8FoodBlsAverageNote =>
      'Average value from a general food table, not from a product label. Check it against your portion, the label or your recipe.';

  @override
  String get b8FoodConfBlsTable => 'Table value';

  @override
  String get b8FoodConfBlsRecipe => 'Average (recipe)';

  @override
  String get b8FoodAttributionBls =>
      'Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut (blsdb.de) — licence CC BY 4.0 (creativecommons.org/licenses/by/4.0), modified, translated';

  @override
  String get upozorneniKorekceSekce => 'Correction';

  @override
  String get upozorneniKorekceNastaveni => 'Correction warnings';

  @override
  String get upozorneniKorekceNastaveniPopis =>
      'On the home screen and with the dose suggestion, warns when a correction now ends in a hypo more often: shortly after a meal, while glucose is falling or while insulin is still working. Text in the app only — no notification, the dose does not change.';

  @override
  String get upozorneniKorekceNadpis => 'Before you correct';

  @override
  String upozorneniKorekceN1(String cas) {
    return '🍽️ Your meal insulin is still working (meal at $cas). A correction now ends in a hypo more often — consider waiting.';
  }

  @override
  String get upozorneniKorekceN2 =>
      '📉 Glucose is falling. Wait with the correction until the fall stops.';

  @override
  String upozorneniKorekceN3(String iob) {
    return '💉 You still have $iob U of insulin working. A correction adds to it — take it into account.';
  }

  @override
  String get pizzaDotazNadpis => 'Was it a pizza dose?';

  @override
  String pizzaDotazText(
      String davka, String cas, String jidlo, String casJidla) {
    return 'Dose $davka U at $cas — was it a pizza dose for the meal $jidlo ($casJidla)?';
  }

  @override
  String get pizzaDotazAno => 'Yes, pizza dose';

  @override
  String get pizzaDotazNe => 'No, correction';

  @override
  String get pizzaDotazPozdeji => 'Not now';

  @override
  String get pizzaDotazUlozeno =>
      'Saved. You can change the answer in the dose detail.';

  @override
  String get pizzaDotazChyba =>
      'Could not save — try again later in the dose detail.';

  @override
  String get pizzaLabelDetail => 'Pizza dose?';

  @override
  String get pizzaLabelNeoznaceno => 'Not marked';

  @override
  String get pizzaLabelBezServeru =>
      'The answer can be set once the dose is synced.';

  @override
  String get penKrokLabel => 'Pen step (for “On the pen”)';

  @override
  String get penKrokPopis =>
      'How many units one click of the pen adds: NovoPen 6 = 1 U, Echo Plus = 0.5 U. Only for the “On the pen” line on the dose suggestion — it never changes the dose calculation.';

  @override
  String get korekceTlacitko => 'Correction';

  @override
  String get korekceTlacitkoPopis => 'Calculate a correction without a meal';

  @override
  String get upozorneniKorekceSkryt =>
      'Hide this tip (it comes back in a new situation)';

  @override
  String get korekceNadpis => 'Correction without a meal';

  @override
  String korekceGlykemieCil(String cgm, String cil) {
    return 'Glucose $cgm → correction target $cil';
  }

  @override
  String get korekceSlovoKorekce => 'correction';

  @override
  String get korekceSlovoAktivni => 'active';

  @override
  String get korekceSlovoTrend => 'trend';

  @override
  String get korekceSlovoStropAktivni => 'active insulin cap';

  @override
  String korekceSlovoStropAbs(String cap) {
    return 'cap $cap U';
  }

  @override
  String korekceZmirnena(String bez, String ted) {
    return 'Glucose is falling — correction reduced from $bez to $ted U.';
  }

  @override
  String korekcePrijmout(String davka) {
    return 'I\'ll take $davka U';
  }

  @override
  String get korekcePrijmoutPopis =>
      'Saves the suggestion and closes. The pen dose you inject within 10 minutes will be linked to this correction; without a pen, log it manually. How much you really take is your decision.';

  @override
  String get korekceZapamatovano =>
      'Remembered — I\'ll link a pen dose within 10 minutes to this correction. Without a pen, log it manually.';

  @override
  String korekceDavkaPrirazena(String davka, String cas) {
    return 'Dose $davka U ($cas) linked to the correction.';
  }

  @override
  String korekceDavkaNenalezena(String cas) {
    return 'No pen dose within 10 minutes of the correction from $cas — it stays without a linked dose. If you took it another way, log it manually.';
  }

  @override
  String get korekceZavrit => 'Close';

  @override
  String get korekceZnovu => 'Calculate again';

  @override
  String get korekceZadatGlykemii => 'Enter glucose manually';

  @override
  String get korekceNevimCgm =>
      '❔ I don\'t know — the sensor glucose is not fresh. Check your glucose with a meter and try again.';

  @override
  String get korekceNevimIob =>
      '❔ I don\'t know — a dose may not be synced yet. Wait for the doses to sync and try again.';

  @override
  String korekceHypo(String gramy) {
    return '🛑 Glucose below 3.9 — no insulin. Treat the hypo first (about $gramy g of fast carbohydrates).';
  }

  @override
  String korekceKonflikt(String cgm, String glukometr) {
    return 'The sensor shows $cgm, the meter $glukometr. Which value should I use?';
  }

  @override
  String get korekceZeSenzoru => 'From the sensor';

  @override
  String get korekceZGlukometru => 'From the meter';

  @override
  String get korekceStropUkazat => 'Show the calculated dose (without the cap)';

  @override
  String get korekceStropSchovat => 'Hide the calculated dose';

  @override
  String get korekceTrendChybi =>
      'Calculated from the meter — the trend is unknown.';

  @override
  String get iobParametryNenactene =>
      'Active insulin parameters are not loaded from the server — the app uses the previous values.';

  @override
  String get iobNastaveniTitulek => 'Active insulin (advanced)';

  @override
  String get iobNastaveniDlazdicePopis =>
      'Duration of action and peak of your insulin';

  @override
  String get iobNastaveniBfu =>
      'Active insulin = how much insulin from previous doses is still working. The app subtracts it from the next dose so you don\'t \'stack\' doses.\n• Duration of action — how long the app assumes a dose keeps working. Longer = the app is more careful and suggests a smaller correction after a recent dose. Shorter = the app allows another dose sooner, the risk of a hypo is higher.\n• Peak action — when the insulin works the most. A later peak = the app counts more active insulin in the first hours.\nNot sure? Keep the default values and discuss any change with your doctor.';

  @override
  String get iobNastaveniTypInzulinu => 'Insulin type in your pen';

  @override
  String get iobNastaveniVolbaLoop => 'Default (6 h)';

  @override
  String get iobNastaveniVolbaAaps => 'Shorter (5 h)';

  @override
  String get iobNastaveniVolbaVlastni => 'Custom';

  @override
  String get iobNastaveniVolbaPrevzato =>
      'Custom (taken over from an earlier version)';

  @override
  String get iobNastaveniPredvolbaProVsechny =>
      'A preset is used for all types of rapid insulin.';

  @override
  String get iobNastaveniVlastniJenTento =>
      'Custom values are saved only for the selected insulin type.';

  @override
  String iobNastaveniTed(String doba, String vrchol) {
    return 'Now: duration of action $doba, peak $vrchol min';
  }

  @override
  String iobNastaveniDoba(String doba) {
    return 'Duration of action: $doba';
  }

  @override
  String iobNastaveniVrchol(String vrchol) {
    return 'Peak action: $vrchol min';
  }

  @override
  String iobNastaveniPriklad(String x, String y) {
    return 'If you inject 4 U now, the app will count $x U of active insulin in 2 h and $y U in 3 h.';
  }

  @override
  String get iobNastaveniVarovaniPod5h =>
      '⚠️ Shorter than 5 h. At least 5 h is commonly used. The app then counts less active insulin and the risk of a hypo after corrections is higher.';

  @override
  String get iobNastaveniUlozit => 'Save';

  @override
  String get iobNastaveniVratitVychozi => 'Restore default (6 h)';

  @override
  String get iobNastaveniDialogTitulek => 'Change active insulin?';

  @override
  String iobNastaveniDialogZmena(String subtyp, String pred, String po) {
    return '$subtyp: $pred → $po';
  }

  @override
  String iobNastaveniDialogPriklad(
      String pred2, String po2, String pred3, String po3) {
    return 'If you inject 4 U, the app will count active insulin in 2 h: $pred2 U → $po2 U, in 3 h: $pred3 U → $po3 U.';
  }

  @override
  String get iobNastaveniDialogPlatnost =>
      'The new values apply from the moment you save. Earlier calculations are not recalculated.';

  @override
  String get iobNastaveniDialogPotvrdit => 'Save the change';

  @override
  String get iobNastaveniZrusit => 'Cancel';

  @override
  String get iobNastaveniUlozeno => 'Saved.';

  @override
  String get iobNastaveniBezZmeny => 'Nothing has changed.';

  @override
  String get iobNastaveniOffline =>
      'Not saved — the server cannot be reached. Try again when you are online.';

  @override
  String iobNastaveniOdmitnuto(String zprava) {
    return 'Not saved: $zprava';
  }

  @override
  String get iobNastaveniChybaNacteni =>
      'The settings could not be loaded from the server, so they cannot be changed now. Try again when you are online.';

  @override
  String get iobNastaveniZkusitZnovu => 'Try again';

  @override
  String get iobChybaNeznamySubtyp => 'Unknown insulin type.';

  @override
  String get iobChybaDiaMimoMeze => 'Duration of action must be 4–9 h.';

  @override
  String get iobChybaDiaKrok => 'Duration of action is set in 15-minute steps.';

  @override
  String iobChybaPeakMimoMeze(String od, String az) {
    return 'Peak action must be $od–$az min.';
  }

  @override
  String get iobChybaPeakKrok => 'Peak action is set in 5-minute steps.';

  @override
  String iobChybaPeakNadPolovinou(String max) {
    return 'Peak action must be at most half of the duration minus 5 min (now at most $max min).';
  }

  @override
  String get recoveryLowBanner =>
      'Recovery (HRV/readiness) is lower than usual today — check your glucose a bit more often. (The app does not change the dose.)';

  @override
  String get recordHistoryFilterManualGlucose => '🧪 Manual glucose';

  @override
  String get recordHistoryManualGlucoseLabel => 'manual reading';

  @override
  String get recordHistoryManualGlucoseSynced =>
      'The record has been sent to the server.';

  @override
  String get recordHistoryManualGlucosePending =>
      'The record is saved on the phone and waiting to be sent to the server.';

  @override
  String get recordHistoryManualGlucoseRejected =>
      'The server rejected the value — the record stays only on the phone.';

  @override
  String get recordHistoryManualGlucoseSyncUnknown =>
      'We don\'t know whether the record has been sent to the server.';

  @override
  String get statsTirBelowTarget => 'Below target';

  @override
  String sensorStatusDayMonth(int day, int month) {
    return '$day/$month';
  }

  @override
  String get manualGlucoseWhenMeasured => 'When did you measure?';

  @override
  String get manualGlucoseAtWhatTime => 'At what time?';

  @override
  String get manualGlucoseFutureTime =>
      'This time is in the future — a reading is saved only after it has been taken. Please choose a time that has already passed.';

  @override
  String manualGlucoseDate(int day, int month, int year) {
    return '$day/$month/$year';
  }

  @override
  String sensorDateTime(int day, int month, int year, String time) {
    return '$day/$month/$year $time';
  }

  @override
  String get statsTirCardTitle => 'Time in range';

  @override
  String statsTirBelow39(String percent) {
    return 'of which below 3.9: $percent %';
  }

  @override
  String get isfCardSubtitle => 'How much glucose drops per 1 U of insulin';

  @override
  String get isfCardMorning => 'Morning (6–12 h)';

  @override
  String get isfCardAfternoon => 'Afternoon (12–18 h)';

  @override
  String get isfCardEvening => 'Evening (18–24 h)';

  @override
  String get isfCardNight => 'Night (0–6 h)';

  @override
  String get isfCardConfidenceHigh => 'high';

  @override
  String get isfCardConfidenceMedium => 'medium';

  @override
  String get isfCardConfidenceLow => 'low';

  @override
  String get isfCardNotEnoughData => '— (not enough data)';

  @override
  String get isfCardDisclaimer => '⚕️ For guidance only. Consult your doctor.';

  @override
  String get t2cWarnAiEstimate =>
      'These values are an AI estimate — check them against the label or nutrition tables before dosing by them.';

  @override
  String get u5AiBadge => 'AI estimate';

  @override
  String get u5AiBadgeLong => 'Nutrition values estimated or found using AI';

  @override
  String get u5AiDetailHint =>
      'Check the values against the label or nutrition tables. The label disappears once you confirm them, or edit and save the nutrition values.';

  @override
  String get u5ConfirmValues => 'Confirm values';

  @override
  String get u5ConfirmSaveFirst =>
      'You have unsaved changes — save them first. Saving edited nutrition values also removes the AI label.';

  @override
  String get u5ConfirmValuesTitle => 'Confirm values?';

  @override
  String get u5ConfirmValuesBody =>
      'Have you checked the nutrition values against the label? After confirming, the “AI estimate” label disappears. The values stay the same.';

  @override
  String get u5ConfirmValuesYes => 'Yes, checked';

  @override
  String get u5ConfirmValuesDone => 'Values confirmed';

  @override
  String get u5PreviewAiBanner =>
      'All items were suggested by AI — check them against the label.';

  @override
  String get t2cWarnAiSource =>
      'This item was suggested by AI — check the values against the label or nutrition tables.';

  @override
  String get u5SettingsSectionTitle => '🤖 ChatGPT — meal catalog assistant';

  @override
  String get u5ContinueWithChatgpt => 'Continue with ChatGPT';

  @override
  String get u5SettingsExplain =>
      'The assistant only helps you look up and estimate nutrition values of foods for your meal catalog. Requests use your ChatGPT Plus or Pro subscription; GlucoBite charges nothing for it. Only the text you type and a photo you attach yourself (food or packaging only) are sent to ChatGPT; with “Meal with AI”, also the names of the meals in your catalog (names only), so the AI can recognise what you already have — never glucose values, doses or carbs from the catalog. Nothing is saved without your confirmation.';

  @override
  String get u5EstimateWarning =>
      'Values from AI are estimates. You check them before saving; do not dose based on unverified values.';

  @override
  String get u5SignInWaiting => 'Waiting for sign-in in the browser…';

  @override
  String get u5SignInCancelButton => 'Cancel sign-in';

  @override
  String u5SignedInAs(String email) {
    return 'Signed in as $email';
  }

  @override
  String get u5SignedInNoEmail => 'Signed in to ChatGPT';

  @override
  String u5PlanLabel(String plan) {
    return 'Plan: $plan';
  }

  @override
  String get u5UsingChatgptPlan => 'Using your ChatGPT plan';

  @override
  String get u5ManageUsage => 'Manage usage';

  @override
  String get u5SignOut => 'Sign out';

  @override
  String get u5SignOutDone => 'Signed out of ChatGPT.';

  @override
  String get u5RevokeNotConfirmed =>
      'Signed out on this phone, but revoking access could not be confirmed. You can disconnect it in ChatGPT → Settings.';

  @override
  String get u5ForgetAccount => 'Forget saved account';

  @override
  String u5ErrorCode(String code) {
    return 'Code: $code';
  }

  @override
  String get u5SiwcZrusenoVChatGpt =>
      'You declined the sign-in in ChatGPT. Nothing has changed.';

  @override
  String get u5SiwcZrusenoVAplikaci => 'You cancelled the sign-in.';

  @override
  String get u5SiwcCasovyLimit =>
      'Sign-in was not completed within 5 minutes. Please try again.';

  @override
  String get u5SiwcProhlizecNejde =>
      'Could not open a browser for sign-in. Make sure a browser (e.g. Chrome) is installed.';

  @override
  String get u5SiwcPosluchacNejde =>
      'The phone did not allow preparing the return from sign-in. Try again or restart the app.';

  @override
  String get u5SiwcChybiKod =>
      'Sign-in returned incomplete (code missing). Please try again.';

  @override
  String get u5SiwcChybiClientId =>
      'ChatGPT did not return an app identifier during first registration. Please try again.';

  @override
  String get u5SiwcJinyClientId =>
      'Sign-in returned for a different app registration. Please try again.';

  @override
  String get u5SiwcChybaOpenAi => 'ChatGPT rejected the sign-in.';

  @override
  String get u5SiwcVymenaKoduOdmitnuta =>
      'ChatGPT did not accept completing the sign-in. Please try again.';

  @override
  String get u5SiwcSit =>
      'No connection to ChatGPT. Check your internet and try again.';

  @override
  String get u5SiwcServerOpenAi =>
      'The ChatGPT service is not responding right now. Try again in a moment.';

  @override
  String get u5SiwcNeplatnyIdToken =>
      'The sign-in failed a security check and was not accepted. Check the date and time on your phone and try again.';

  @override
  String get u5SiwcJinyUcet =>
      'A different ChatGPT account signed in than the one saved on this phone. To switch accounts, forget the saved account first.';

  @override
  String get u5SiwcRelaceVyprsela =>
      'Your ChatGPT sign-in is no longer valid (expired or revoked). Please sign in again.';

  @override
  String get u5SiwcChybaKonfigurace =>
      'App configuration error with ChatGPT. Please report it.';

  @override
  String get u5SiwcUlozisteNecitelne =>
      'The saved ChatGPT sign-in could not be read on this phone (e.g. after restoring a backup), so it was deleted. Please sign in again.';

  @override
  String get u5SiwcNeprihlaseno => 'You are not signed in to ChatGPT.';

  @override
  String get u5SiwcChybiOpravneni =>
      'Using your ChatGPT plan was not allowed during sign-in, so the assistant is off — sign in again and allow it.';

  @override
  String get u5SiwcNeocekavanaOdpoved =>
      'The ChatGPT response during sign-in could not be read. Please try again.';

  @override
  String get u5WelcomeTitle => 'The assistant uses your ChatGPT plan';

  @override
  String get u5WelcomeBody =>
      'Each assistant request uses the limits of your ChatGPT subscription (Plus or Pro). You can monitor and manage usage in ChatGPT → Settings → Usage. Only the text you type and a photo you attach yourself (food or packaging only) are sent to ChatGPT; with “Meal with AI”, also the names of the meals in your catalog (names only), so the AI can recognise what you already have — never glucose values, doses or carbs from the catalog. Values from AI are estimates — you check them before saving to the catalog.';

  @override
  String get u5WelcomeOk => 'Got it';

  @override
  String get u5AskChatgptButton => '🤖 Ask ChatGPT';

  @override
  String get u5AssistantTitle => '🤖 Assistant';

  @override
  String get u5AssistantIntro =>
      'Type what you want to add to the catalog, or attach a photo of a nutrition label or a dish on a plate. The assistant finds or estimates the nutrition values and you check them before saving. Only the text you type and a photo you attach yourself are sent.';

  @override
  String get u5AssistantInputLabel => 'What do you want to add to the catalog?';

  @override
  String get u5AssistantInputHint =>
      'e.g. Snickers, bread roll, 200 g chicken breast';

  @override
  String get u5AssistantNoHealthData =>
      'Do not send glucose values or doses — the assistant does not need them.';

  @override
  String get u5AssistantSend => 'Send';

  @override
  String get u5AssistantStop => 'Stop';

  @override
  String get u5AssistantThinking => 'ChatGPT is answering…';

  @override
  String get u5AssistantYou => 'You';

  @override
  String get u5AssistantNeedsSignIn =>
      'The assistant needs a ChatGPT sign-in. You can sign in in Settings → ChatGPT.';

  @override
  String get u5OpenSettingsSignIn => 'Sign in in Settings';

  @override
  String get u5SignInAgain => 'Sign in again';

  @override
  String get u5TryAgain => 'Try again';

  @override
  String u5RemainingQueries(int count, int max) {
    return 'Requests left: $count of $max (per 24 hours)';
  }

  @override
  String u5NextQueryIn(String time) {
    return 'The next request will be possible in $time.';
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
      other: 'Review $count items',
      one: 'Review $count item',
    );
    return '$_temp0';
  }

  @override
  String u5TooManyItems(int total, int shown) {
    return 'Items suggested by AI: $total, showing the first $shown.';
  }

  @override
  String get u5WebSearchUnavailable =>
      'Web search is not available for your account or model — values come from the model\'s memory, check them against the label.';

  @override
  String u5RequestId(String id) {
    return 'Request ID: $id';
  }

  @override
  String u5SaveToCatalogButton(String count) {
    return 'Save to catalog ($count)';
  }

  @override
  String get u5ErrLimitPlanu =>
      'The limit ChatGPT allows for GlucoBite has been reached (the app\'s weekly limit or your plan\'s limit). We don\'t know when it resets. Nothing was saved.';

  @override
  String get u5ErrNemaNarok =>
      'Your ChatGPT account is not eligible to use its plan in apps (Plus or Pro required; business accounts may be blocked).';

  @override
  String get u5ErrNedostupne =>
      'ChatGPT cannot verify your limit right now. Try again in a moment. Nothing was saved.';

  @override
  String get u5ErrModelNedostupny =>
      'The selected ChatGPT model is not available for your account. The app will pick another one on the next try.';

  @override
  String get u5ErrNepodporovanaFunkce =>
      'Your ChatGPT account does not support this assistant feature.';

  @override
  String get u5ErrPrihlaseniNeplati =>
      'Your ChatGPT sign-in is no longer valid — please sign in again.';

  @override
  String get u5ErrNeprihlaseno =>
      'You are not signed in to ChatGPT. You can sign in in Settings → ChatGPT.';

  @override
  String get u5ErrChybiOpravneni =>
      'Using your ChatGPT plan was not allowed during sign-in. The assistant is off — sign in again and allow it.';

  @override
  String get u5ErrChybaNastaveni =>
      'App configuration error with ChatGPT. Please report it (with the code below).';

  @override
  String get u5ErrOdmitnuto =>
      'ChatGPT rejected the request (e.g. due to region or account rules).';

  @override
  String get u5ErrSit => 'No connection to ChatGPT — nothing was saved.';

  @override
  String get u5ErrCasovyLimit =>
      'ChatGPT did not answer within 2 minutes — nothing was saved.';

  @override
  String get u5ErrNedokonceno =>
      'The ChatGPT answer was not completed — nothing was saved.';

  @override
  String get u5ErrPreruseno =>
      'The connection to ChatGPT was interrupted — nothing was saved.';

  @override
  String get u5ErrChybaOpenAi =>
      'ChatGPT returned an error — nothing was saved.';

  @override
  String get u5ErrPrazdnyVysledek =>
      'ChatGPT suggested and wrote nothing. Try phrasing the request differently.';

  @override
  String get u5ErrNeplatnyVystup =>
      'ChatGPT returned data that is not a valid catalog — nothing will be offered for saving. Please try again.';

  @override
  String u5ErrMistniLimit(int max) {
    return 'You have used the app limit: $max requests per 24 hours.';
  }

  @override
  String get u5ErrZruseno => 'You stopped the request — nothing was saved.';

  @override
  String get u5ErrBezModelu =>
      'No suitable model is currently available for your ChatGPT account.';

  @override
  String get u5ErrJinyDotazBezi =>
      'Another request is already running. Wait for the answer or stop it.';

  @override
  String get u5ErrPrazdnyDotaz => 'Type what you want to add to the catalog.';

  @override
  String get u5ErrDlouhyDotaz =>
      'The request is too long (2000 characters max). Shorten or split it.';

  @override
  String get u6PhotoAttach => 'Attach a photo';

  @override
  String get u6PhotoSheetTitle => 'Photo of food or packaging';

  @override
  String get u6PhotoSheetNote =>
      'Only photograph food or packaging — not people or documents. The photo is sent to ChatGPT with this request only and is not saved anywhere.';

  @override
  String get u6PhotoCamera => 'Camera';

  @override
  String get u6PhotoGallery => 'Gallery';

  @override
  String get u6PhotoIntentLabel => '🏷️ Nutrition label';

  @override
  String get u6PhotoIntentDish => '🍝 Dish on a plate';

  @override
  String get u6PhotoRemove => 'Remove photo';

  @override
  String get u6PhotoInputHint =>
      'Text is optional — e.g. product name or portion size';

  @override
  String get u6PhotoBubbleLabel => '📷 Packaging photo';

  @override
  String get u6PhotoBubbleDish => '📷 Food photo';

  @override
  String get u6ErrFotkaFormat =>
      'This image format can\'t be read — try another photo or a screenshot.';

  @override
  String get u6ErrFotkaVelka =>
      'Even after resizing, the photo is larger than 1.5 MB, so it was not sent. Take a close-up of just the label or plate, or choose a smaller photo.';

  @override
  String get u6ErrFotkaNenactena =>
      'The photo could not be loaded — the camera or gallery is unavailable, or the app has no permission. Nothing was sent; you can type the name instead.';

  @override
  String get u6ErrFotkaNepodporovana =>
      'ChatGPT did not accept this photo (unsupported format or size, or photos are not available for your account). Try another photo or type the name instead.';

  @override
  String get u6BreakdownShow => 'Show calculation';

  @override
  String get u6BreakdownHide => 'Hide calculation';

  @override
  String get u6BreakdownSettingTitle =>
      'Dose calculation: show breakdown automatically';

  @override
  String get u6BreakdownSettingSubtitle =>
      'Off: the dose card shows the large number and all warnings; open the calculation breakdown with “Show calculation”.';

  @override
  String get barcodeDatabaseBusy =>
      'The product database is busy right now. Please try again in a minute, or enter the values manually.';

  @override
  String get u8FabAiMeal => 'Meal with AI';

  @override
  String get u8FabAiMealSub => 'Describe or photo';

  @override
  String get u8FabManualMeal => 'Meal without catalog';

  @override
  String get u8FabManualMealSub => 'Enter carbs yourself';

  @override
  String get u8AiTitle => '🤖 Meal with AI';

  @override
  String get u8AiIntro =>
      'Write what you are eating (e.g. “goulash, 4 dumplings”) or attach a photo of the plate or the label. ChatGPT estimates the carbs, you check them, and the app calculates the dose suggestion as usual. ChatGPT also receives the names of the meals in your catalog (names only), so it can find a match.';

  @override
  String get u8EnterCarbsManually => 'Enter carbs manually';

  @override
  String get u8CatalogMatchTitle => 'A similar meal is in your catalog';

  @override
  String get u8CatalogMatchBody =>
      'Use it? You will also see the dose history for this meal.';

  @override
  String u8CatalogMatchUse(String name) {
    return 'Use “$name”';
  }

  @override
  String get u8CatalogMatchAskAi => 'No, ask the AI';

  @override
  String get u8AiCatalogMatchTitle =>
      'The AI recognised a meal from your catalog';

  @override
  String u8AiCatalogMatchBody(String name) {
    return 'Is it “$name”? Use it from the catalog (with dose history), or check the AI estimate?';
  }

  @override
  String get u8AiCatalogMatchUse => 'Use from catalog';

  @override
  String get u8AiCatalogMatchReview => 'Check the AI estimate';

  @override
  String get u8ReviewTitle => '🤖 AI estimate — please check';

  @override
  String get u8ReviewIntro =>
      'Check the items and portions. The carbs are used for the dose suggestion only after you confirm them.';

  @override
  String get u8ReviewTotalLabel => 'Total carbs';

  @override
  String get u8ReviewEstimate => '(estimate)';

  @override
  String get u8ReviewEstimateNote =>
      'Estimate from a photo or without a verified source — compare it with what you are actually eating.';

  @override
  String u8ReviewItemCarbs(String carbs) {
    return '$carbs g carbs';
  }

  @override
  String get u8ReviewItemCarbsUnknown => 'carbs unknown';

  @override
  String get u8ReviewItemInvalid =>
      'This AI item has invalid values — it is not counted.';

  @override
  String get u8ReviewPortion => 'Portion';

  @override
  String u8ReviewMealTime(String time) {
    return 'Meal time: $time';
  }

  @override
  String get u8SaveToCatalog => 'Save to catalog for next time';

  @override
  String get u8SaveToCatalogNote =>
      'Next time you will find the meal in the catalog, with its dose history.';

  @override
  String get u8CarbsAgree => 'Carbs are correct → calculate dose';

  @override
  String get u8ErrUnknownItems =>
      'An included item has no carbs — untick it, or enter the carbs manually.';

  @override
  String get u8ErrNoItems => 'No item is included.';

  @override
  String get u8ErrCarbsRange => 'Carbs must be more than 0 and at most 500 g.';

  @override
  String get u8ErrCarbsMissing => 'Enter the carbs in grams.';

  @override
  String get u8NoItemsFromAi =>
      'The AI did not suggest any usable item. Try a more precise description, or enter the carbs manually.';

  @override
  String get u8ManualTitle => 'Meal without catalog';

  @override
  String get u8ManualIntro =>
      'Enter the carbs yourself — like on paper. The app calculates the dose suggestion the same way as for a catalog meal.';

  @override
  String get u8ManualName => 'Name (optional)';

  @override
  String u8DefaultMealName(String time) {
    return 'Meal $time';
  }

  @override
  String get u8ManualCarbs => 'Total carbs (g)';

  @override
  String get u8ManualPortion => 'Portion (optional)';

  @override
  String get u8ManualSaveButton => 'Save and calculate dose';

  @override
  String get u8ManualSaveToCatalogNote =>
      'Saved as your meal: the entered carbs for this portion.';

  @override
  String get u8ErrName =>
      'The name must have 2–120 characters, with no links and no < > characters.';

  @override
  String get u8CarbsAiConfirmed => '🍽️ Carbs: AI estimate, confirmed by you';

  @override
  String get u8CatalogSaved => 'The meal is also saved in the catalog.';

  @override
  String get u8CatalogExists =>
      'A meal with the same name is already in the catalog — not saved again. The meal entry is saved.';

  @override
  String u8CatalogRejected(String reason) {
    return 'Not saved to the catalog: $reason The meal entry is saved.';
  }

  @override
  String get u8CatalogFailed =>
      'Could not save to the catalog right now (no connection to the server). The meal entry is saved.';

  @override
  String get u8CatalogInvalid =>
      'Not saved to the catalog: the AI values did not pass the catalog check. The meal entry is saved.';

  @override
  String get u9ReloginTitle => 'Sign in to the server again';

  @override
  String u9LoginExpiresInDays(int count) {
    String _temp0 = intl.Intl.pluralLogic(
      count,
      locale: localeName,
      other:
          'Your sign-in to the server expires in $count days — please sign in again',
      one:
          'Your sign-in to the server expires in $count day — please sign in again',
    );
    return '$_temp0';
  }

  @override
  String get u9LoginExpiresToday =>
      'Your sign-in to the server expires today — please sign in again';

  @override
  String get u9LoginExpiresButton => 'Sign in';

  @override
  String get u10FabTip =>
      'Tip: press and hold a tile to change the order or hide tiles.';

  @override
  String get u10FabEdit => 'Edit';

  @override
  String get u10FabEditHint => 'Edit tile order and hiding';

  @override
  String get u10FabEditTitle => 'Edit menu';

  @override
  String get u10FabEditPrompt =>
      'Drag a tile to another place or use the arrows. The eye hides or shows a tile.';

  @override
  String get u10FabDone => 'Done';

  @override
  String get u10FabReset => 'Restore default';

  @override
  String get u10FabHiddenLabel => 'Hidden';

  @override
  String get u10FabCannotHide => 'Cannot be hidden';

  @override
  String get u10FabHypoLocked =>
      'Quick hypo help cannot be hidden, it must always be at hand. You can move it.';

  @override
  String u10FabHide(String name) {
    return 'Hide tile $name';
  }

  @override
  String u10FabShow(String name) {
    return 'Show tile $name';
  }

  @override
  String u10FabMoveUp(String name) {
    return 'Move up: $name';
  }

  @override
  String u10FabMoveDown(String name) {
    return 'Move down: $name';
  }

  @override
  String u10FabDrag(String name) {
    return 'Move tile $name';
  }

  @override
  String u10FabHiddenFooter(int count) {
    return 'Hidden tiles: $count · Edit';
  }

  @override
  String get u12FoodSearchSourceUnavailable =>
      'The food database is unavailable right now — please try again in a moment';

  @override
  String get u12BolusZapsatRucne => 'Record the dose manually';

  @override
  String get u12BolusZapsatRucneHint =>
      'Without a pen: after accepting, the manual entry opens with the value from the card — check it and save. Do not also enter a pen dose manually, it would be counted twice.';

  @override
  String get u12InsulinEntryPrefilledFromCard =>
      'Prefilled from the dose card — check the amount and time, then save.';

  @override
  String u12AgoHours(int hours) {
    return '$hours h ago';
  }

  @override
  String u12AgoDays(int days) {
    return '$days d ago';
  }

  @override
  String get u12WizardNextNoSensor =>
      'Without a sensor you enter glucose manually via “+”. You can connect a sensor any time in Menu → Sensor.';

  @override
  String get u12WizardNextNoPen =>
      'You record insulin doses manually via “+”. You can add a pen any time in Menu → Insulin Pens.';

  @override
  String get u12DataSourceStateNotConnectedNoIntent => 'Not connected';

  @override
  String get u14FoodSearchRateLimited =>
      'Too many searches at once — please try again in a minute.';

  @override
  String get u14DvojiZapisTitle => 'Possibly a dose recorded twice';

  @override
  String u14DvojiZapisOtazka(String time) {
    return 'Is this the same dose as the manual entry at $time?';
  }

  @override
  String u14DvojiZapisDetail(
      String manual, String manualTime, String pen, String penTime) {
    return 'Manual: $manual U at $manualTime · from the pen: $pen U at $penTime';
  }

  @override
  String get u14DvojiZapisVysvetleni =>
      'If yes, the app offers to delete the manual entry (you confirm the deletion) and the pen record stays — it has the exact time and amount. If no, both stay. Without a choice both stay and the history highlights the pair.';

  @override
  String get u14DvojiZapisAno => 'Yes, it is the same';

  @override
  String get u14DvojiZapisNe => 'No, these are two doses';

  @override
  String get u14DvojiZapisSmazano =>
      'Manual entry deleted — the pen record stays.';

  @override
  String get u14DvojiZapisSmazaniSelhalo =>
      'The manual entry could not be deleted — both stay, please check the history.';

  @override
  String get u14DvojiZapisHistorie =>
      '❔ Possibly the same dose entered manually and from the pen (within 30 min) — please check';

  @override
  String get u14Hba1cNejnovejsi => 'HbA1c — latest value';

  @override
  String get u14Hba1cZdrojKarta => 'from the patient card';

  @override
  String get u14Hba1cZdrojProfil => 'from the patient profile';

  @override
  String get u14Hba1cZadna =>
      '— · No HbA1c value yet (neither in the patient card nor in the patient profile).';

  @override
  String get u14Hba1cProfilNedostupny =>
      'HbA1c from the patient profile cannot be loaded right now — showing the patient card only.';

  @override
  String get u14KontaktNenastaven => 'Contact not set';

  @override
  String get u14KontaktNelzeNacist =>
      'The contact cannot be loaded right now (no connection to the server)';

  @override
  String get u15RejectedGlucoseAck => 'Got it';

  @override
  String get u15RejectedGlucoseAckHint =>
      'Hides ⚠ for these rejected glucose readings. The records stay on the phone; a new rejection will show again.';

  @override
  String get u15ImportMultipleBlocks =>
      'Paste only the AI\'s answer (without the whole conversation).';

  @override
  String get f9DlazdiceNazev => 'Donate data for research';

  @override
  String get f9DlazdicePodtitul => 'Voluntary, only with your consent';

  @override
  String get f9StavNadpis => 'Data donation';

  @override
  String get f9StavZapnuto => 'Donation is on';

  @override
  String get f9StavVypnuto => 'Donation is off';

  @override
  String get f9StavNedostupne => 'Donation is not available right now';

  @override
  String f9StavDuvod(String duvod) {
    return 'Why: $duvod';
  }

  @override
  String get f9ZkusitZnovu => 'Try again';

  @override
  String get f9TlacitkoZapnout => 'Turn on donation';

  @override
  String get f9PauzaPrepinac => 'Donation is running';

  @override
  String get f9PauzaPopis =>
      'Switching this off stops preparing and sending packages. Your consent and prepared packages stay.';

  @override
  String f9PosledniBalicek(String datum) {
    return 'Last package: $datum';
  }

  @override
  String get f9PosledniBalicekZadny => 'No package has been created yet.';

  @override
  String f9DalsiBalicek(String datum) {
    return 'Next package around $datum';
  }

  @override
  String get f9DalsiBalicekNevime =>
      'The server did not say when the next package will be made.';

  @override
  String get f9KodVTelefonu =>
      'Your withdrawal code is saved in the phone\'s secure storage.';

  @override
  String get f9BalickySeznamNadpis => 'Prepared packages';

  @override
  String get f9BalickyZadne => 'No package is waiting on the server.';

  @override
  String get f9VytvoritTed => 'Create a package now';

  @override
  String get f9VytvoritTedSpusteno =>
      'The package is being prepared. When it is ready, it will appear in the list (refresh the page).';

  @override
  String get f9Obnovit => 'Refresh';

  @override
  String get f9BalicekStavBuilding => 'Being prepared';

  @override
  String get f9BalicekStavReady => 'Ready to share';

  @override
  String get f9BalicekStavFailed => 'Failed';

  @override
  String get f9BalicekStavDeleted => 'Deleted';

  @override
  String get f9BalicekStavDeletedRevoked => 'Deleted after withdrawal';

  @override
  String f9BalicekStavNeznamy(String stav) {
    return 'Unknown state: $stav';
  }

  @override
  String get f9BalicekDruhData => 'Data package';

  @override
  String get f9BalicekDruhOdvolani => 'Withdrawal message';

  @override
  String f9BalicekVytvoren(String datum) {
    return 'Created: $datum';
  }

  @override
  String f9BalicekVelikost(String velikost) {
    return 'Size: $velikost';
  }

  @override
  String f9BalicekObdobi(String zacatek, String konec) {
    return 'Period (time-shifted for privacy): $zacatek – $konec';
  }

  @override
  String f9BalicekStazen(String datum) {
    return 'Downloaded: $datum';
  }

  @override
  String get f9BalicekSdilet => 'Download and share';

  @override
  String get f9BalicekNahled => 'Preview';

  @override
  String get f9BalicekSmazat => 'Delete';

  @override
  String get f9BalicekSmazatPotvrzeni =>
      'Delete this package from the server? Your data in the app stays.';

  @override
  String get f9Zrusit => 'Cancel';

  @override
  String get f9Zavrit => 'Close';

  @override
  String f9ChybaAkce(String duvod) {
    return 'It did not work: $duvod';
  }

  @override
  String get f9ZmenitKategorie => 'Change categories and interval';

  @override
  String get f9UlozitNastaveni => 'Save';

  @override
  String get f9NastaveniUlozeno => 'Donation settings saved.';

  @override
  String get f9OdvolatTlacitko => 'Withdraw donation';

  @override
  String get f9OdvolatDialogNadpis => 'Withdraw donation?';

  @override
  String get f9OdvolatDialogText =>
      'After withdrawal your consent is cancelled, no further package is created or sent and packages waiting on your server are deleted. The app prepares a withdrawal message for the recipient – send it to the drop box or share it as a file. Data already used in a finished model cannot be removed from it afterwards. Dose calculation and low and high glucose alerts do not change.';

  @override
  String get f9OdvolatPotvrdit => 'Withdraw';

  @override
  String f9OdvolanoHotovo(int pocet) {
    return 'Donation withdrawn. Packages deleted: $pocet.';
  }

  @override
  String get f9OdvolanoHotovoBezPoctu =>
      'Donation withdrawn. The server did not say how many packages were deleted.';

  @override
  String get f9OdvolaniSdiletZpravu => 'Share the withdrawal message';

  @override
  String get f9OdvolaniRucne =>
      'The withdrawal message could not be prepared automatically. Please send these two items to the recipient yourself:';

  @override
  String f9OdvolaniDonorId(String id) {
    return 'Donor ID: $id';
  }

  @override
  String f9OdvolaniKod(String kod) {
    return 'Withdrawal code: $kod';
  }

  @override
  String get f9ServerNezna =>
      'Your server does not know data donation yet (it is an older version). The app keeps working with it normally.';

  @override
  String get f9NikdyNeodchazi =>
      'Never included: names, e-mail, address, date of birth, notes, photos and serial numbers.';

  @override
  String get f9PrijemcePrepsan =>
      'Warning: the recipient on your server has been overridden by the server configuration. The data would go to a DIFFERENT recipient than the one published by the GlucoBite project. Continue only if you know why.';

  @override
  String get f9DuvodOk => 'Everything is fine.';

  @override
  String get f9DuvodServerDisabled =>
      'Data donation is not turned on on this server. The server operator turns it on; until then nothing is collected or sent.';

  @override
  String get f9DuvodNoRecipients =>
      'The server has no recipient to encrypt the package for. No package will be created.';

  @override
  String get f9DuvodRecipientsInvalid =>
      'The recipient key on the server is invalid. For safety reasons no package will be created.';

  @override
  String get f9DuvodEncryptionUnavailable =>
      'The server is missing the encryption library. Without encryption no package is created.';

  @override
  String get f9DuvodConsentMissing =>
      'Your consent to data donation is missing.';

  @override
  String get f9DuvodUserDisabled => 'You have paused donation.';

  @override
  String get f9DuvodRevoked => 'You have withdrawn donation.';

  @override
  String get f9DuvodIdentitySecretUnreadable =>
      'The server cannot read the secret key of your donation. For safety reasons no package is created – please contact the server administrator.';

  @override
  String get f9DuvodDiskLow => 'The server is running out of disk space.';

  @override
  String get f9DuvodOutboxUnwritable =>
      'The server cannot write to the package folder.';

  @override
  String get f9DuvodBuilding => 'A package is being prepared right now.';

  @override
  String get f9DuvodTimeout =>
      'Preparing the package took too long and was stopped.';

  @override
  String get f9DuvodTooLarge => 'The package would be too large.';

  @override
  String get f9DuvodRotace =>
      'The package was deleted because too many were prepared (the oldest are deleted first).';

  @override
  String get f9DuvodNevime => 'We do not know why. The server gave no reason.';

  @override
  String get f9DuvodSpojeni =>
      'The server is unreachable. Check your connection and try again.';

  @override
  String f9DuvodNeznamy(String kod) {
    return 'We do not know why (code $kod).';
  }

  @override
  String get f9KatGlucose => 'Sensor glucose';

  @override
  String get f9KatInsulin => 'Insulin doses';

  @override
  String get f9KatCarbs => 'Meals: carbohydrates and meal names';

  @override
  String get f9KatMacros => 'Fat, protein, fibre and energy';

  @override
  String get f9KatRescue => 'Rescue carbohydrates';

  @override
  String get f9KatProfile =>
      'Treatment settings (carb ratio, sensitivity, targets)';

  @override
  String get f9KatSensors => 'Sensor changes';

  @override
  String get f9KatBolusSuggestions =>
      'Dose suggestions and what you did with them';

  @override
  String get f9KatIob => 'Insulin on board (stored values)';

  @override
  String get f9KatAlerts => 'Alerts and their outcome';

  @override
  String get f9KatGarmin => 'Garmin (activities and daily data)';

  @override
  String get f9KatOura => 'Oura (sleep, readiness, heart rate)';

  @override
  String get f9KatHealthConnect => 'Health Connect (daily data, heart rate)';

  @override
  String get f9KatBody =>
      'Body: height rounded to 5 cm, weight to whole kg, HbA1c';

  @override
  String f9KatNeznama(String klic) {
    return 'Category $klic';
  }

  @override
  String get f9RizikoNizke => 'low risk';

  @override
  String get f9RizikoStredni => 'medium risk';

  @override
  String get f9RizikoVysoke => 'higher risk of identification';

  @override
  String get f9RizikoNezname => 'risk not stated';

  @override
  String get f9PruvodceNadpis => 'Donate data';

  @override
  String f9KrokZ(int krok, int celkem) {
    return 'Step $krok of $celkem';
  }

  @override
  String get f9Pokracovat => 'Continue';

  @override
  String get f9Zpet => 'Back';

  @override
  String get f9UcelNadpis => 'Why and to whom';

  @override
  String get f9UcelText =>
      'You can voluntarily donate your data to research led by the author of the GlucoBite project. It helps improve the app and understand diabetes better. Your server prepares an encrypted package and you see its preview. If a drop box is set up on the server, once you switch donation on a package is sent automatically once a day; otherwise you can download and share it yourself. You can switch it off at any time.';

  @override
  String get f9UcelPseudonym =>
      'The data are pseudonymised, not anonymous: your glucose curve is unique and together with other information it can lead to your identification. These are health data.';

  @override
  String get f9UcelBezDarovani =>
      'If you do not donate, you lose nothing. Dose calculation and low and high glucose alerts do not change.';

  @override
  String get f9UcelPrijemciNadpis => 'Recipient (key fingerprint):';

  @override
  String f9UcelPrijemce(String label, String otisk) {
    return '$label: $otisk';
  }

  @override
  String get f9UcelZadnyPrijemce => 'The server has no recipient yet.';

  @override
  String get f9UcelOtiskPorovnejte =>
      'You can compare the fingerprint with the one published on the GlucoBite website.';

  @override
  String get f9KategorieNadpis => 'What to donate';

  @override
  String get f9KategorieUvod =>
      'Choose what the package may contain. Optional categories stay off until you switch them on yourself.';

  @override
  String get f9KategorieZadnaData => 'no data yet';

  @override
  String get f9KategorieAsponJedna => 'Switch on at least one category.';

  @override
  String get f9IntervalNadpis => 'How often';

  @override
  String get f9IntervalUvod =>
      'Each package only contains data that is new since the last one.';

  @override
  String get f9IntervalDenne => 'Daily';

  @override
  String get f9IntervalTydne => 'Weekly';

  @override
  String get f9IntervalMesicne => 'Monthly';

  @override
  String f9IntervalDni(int pocet) {
    return 'Every $pocet days';
  }

  @override
  String get f9NahledNadpis => 'Preview';

  @override
  String get f9NahledUvod =>
      'This is what a package would look like with your choice. Counts cover the whole period, the content sample is from the last 24 hours.';

  @override
  String get f9NahledPripravuji => 'Preparing the preview…';

  @override
  String f9NahledChyba(String duvod) {
    return 'The preview could not be prepared: $duvod';
  }

  @override
  String f9NahledPocet(String soubor, int pocet) {
    return '$soubor: $pocet';
  }

  @override
  String f9NahledObdobi(String zacatek, String konec) {
    return 'Period (shifted): $zacatek – $konec';
  }

  @override
  String get f9NahledOdstraneno => 'Removed from the package:';

  @override
  String get f9NahledText => 'Exact content of the sample';

  @override
  String get f9NahledPrazdny => 'The server returned no counts.';

  @override
  String get f9SouhlasNadpis => 'Consent';

  @override
  String get f9SouhlasChybiText =>
      'The wording of this consent could not be loaded from the server. Donation cannot be turned on without it.';

  @override
  String get f9SouhlasCheckSouhlas => 'I agree to the text above.';

  @override
  String get f9SouhlasCheckDospely =>
      'I am 18 or older and I donate only my own data.';

  @override
  String get f9SouhlasZapnout => 'I agree, turn on donation';

  @override
  String f9SouhlasChyba(String duvod) {
    return 'Donation could not be turned on: $duvod';
  }

  @override
  String get f9KodNadpis => 'Withdrawal code';

  @override
  String get f9KodUvod =>
      'The code lets the recipient know that it is really you who withdraws the donation. The server will not show it again.';

  @override
  String get f9KodServerZna =>
      'Your server knows the code too and adds it itself when you withdraw. If you lose the server, only the copy in the phone and any copy you keep elsewhere remain.';

  @override
  String get f9KodKopirovat => 'Copy';

  @override
  String get f9KodZkopirovan => 'Code copied.';

  @override
  String get f9KodSdilet => 'Share';

  @override
  String get f9KodUlozit => 'Save to phone';

  @override
  String get f9KodUlozen => 'The code is saved in the phone\'s secure storage.';

  @override
  String get f9KodUlozitChyba =>
      'The code could not be saved to the phone. Please copy it.';

  @override
  String get f9KodUzUkazan =>
      'The server already showed you the withdrawal code earlier. It is not shown again.';

  @override
  String get f9KodChybi =>
      'The server did not send the withdrawal code and gave no reason. It adds it itself when you withdraw.';

  @override
  String get f9KodOdejitNadpis => 'Leave without saving the code?';

  @override
  String get f9KodOdejitText => 'You will not see the code again.';

  @override
  String get f9KodOdejit => 'Leave';

  @override
  String get f9KodSdiletPredmet => 'GlucoBite – data donation withdrawal code';

  @override
  String get f9HotovoNadpis => 'Done';

  @override
  String get f9HotovoText =>
      'Donation is on. If a drop box is set up on the server, a package is sent automatically once a day. You will find the packages in Menu → Donate data for research.';

  @override
  String get f9HotovoVytvorit => 'Create a package right away';

  @override
  String get f9NazvyJidel =>
      'The package also contains meal names (for example “chicken schnitzel with potatoes”) – they help to understand what you ate. Notes you write never leave.';

  @override
  String get f9KategoriePovinna => 'required';

  @override
  String get f9KategorieJadroVysvetleni =>
      'The core (sensor glucose, insulin doses, meals, rescue carbs, therapy settings and sensor changes) is part of every donation and cannot be switched off – without it the data would be useless for research. It also includes an age band (5 years, set once when you switch donation on), a diabetes duration band and sex, if filled in your profile. Your date of birth is not sent. If you do not want to donate the core, do not switch donation on.';

  @override
  String get f9KodZobrazit => 'Show the withdrawal code';

  @override
  String get f9KodNacistChyba => 'The code could not be read from the phone.';

  @override
  String get f9SchrankaOdeslat => 'Send now';

  @override
  String get f9SchrankaDialogNadpis => 'Send the package now?';

  @override
  String get f9SchrankaDialogText =>
      'This package is sent to the research drop box right away – it does not wait for the automatic daily sending. Its content is encrypted – the drop box cannot read it; only the recipient with the key can open it. Once sent, it can only be taken back by withdrawing the donation.';

  @override
  String get f9SchrankaDialogPotvrdit => 'Send';

  @override
  String get f9SchrankaOdeslano => 'Sent to the drop box.';

  @override
  String get f9SchrankaUzOdeslano =>
      'The package was already sent to the drop box earlier.';

  @override
  String f9BalicekOdeslan(String datum) {
    return 'Sent to the drop box: $datum';
  }

  @override
  String f9BalicekOdeslaniChyba(String duvod) {
    return 'The last sending attempt failed: $duvod';
  }

  @override
  String get f9SchrankaNenastavena =>
      'The drop box is not set up on the server – for now packages can only be downloaded and shared manually.';

  @override
  String get f9SchrankaServerNeumi =>
      'This server cannot send to the drop box yet (older version). Packages can be downloaded and shared manually.';

  @override
  String get f9OdvolaniOdeslatDoSchranky => 'Send withdrawal to the drop box';

  @override
  String get f9OdvolaniOdeslano =>
      'Withdrawal sent to the drop box. Keep your code – you may need it to check deletion.';

  @override
  String f9OdvolaniOdeslaniChyba(String duvod) {
    return 'The withdrawal could not be sent: $duvod You can share it as a file or send it manually (donor ID and code).';
  }

  @override
  String get f9DuvodDropboxNotConfigured =>
      'The drop box is not set up on the server.';

  @override
  String get f9DuvodDonationDisabled =>
      'Donation is switched off on the server; nothing is sent.';

  @override
  String get f9DuvodPackageNotReady =>
      'The package is not ready yet (or it was deleted).';

  @override
  String get f9DuvodPackageTooLarge =>
      'The package is too large for the drop box.';

  @override
  String get f9DuvodDropboxUnreachable =>
      'The drop box is not responding. Try later or share the package manually.';

  @override
  String get f9DuvodDropboxRejected =>
      'The drop box rejected the package. Try later or share it manually.';

  @override
  String get f9DokumentyTlacitko => 'Donation documents';

  @override
  String f9DokumentyVerze(String verze) {
    return 'Documents version: $verze';
  }

  @override
  String get f9DokumentyPrazdne => 'The server sent no documents.';

  @override
  String f9DokumentyChyba(String duvod) {
    return 'Documents could not be loaded: $duvod';
  }

  @override
  String get f9DokumentyServerNeumi =>
      'Your server cannot show the donation documents yet (older version).';

  @override
  String get f9VymazNadpis => 'You donated data for research';

  @override
  String get f9VymazText =>
      'Deleting your account does not delete data the research controller already received – it is deleted only after a withdrawal. Send them a withdrawal before deleting your account?';

  @override
  String get f9VymazSdiletSoubor => 'Share the withdrawal file';

  @override
  String get f9VymazPokracovatBez => 'Continue without withdrawal';

  @override
  String get f9VymazPokracovatBezPozn =>
      'The code is deleted with your account. Later withdrawal is only possible with a code you saved elsewhere.';

  @override
  String get f9SchrankaAutomaticky =>
      'A package is sent automatically once a day to the drop box. You can switch it off at any time with the switch below.';

  @override
  String f9PosledniOdeslani(String datum) {
    return 'Last sent: $datum';
  }

  @override
  String get f9ZatimNeodeslano => 'Nothing sent yet.';

  @override
  String get f9VolitelneNadpis => 'Optional: contact and household';

  @override
  String get f9KontaktVolba =>
      'Attach my email so you can contact me (e.g. about a questionnaire or research results)';

  @override
  String get f9KontaktVarovani =>
      'With an email the packages are no longer pseudonymous – the controller will know who you are. Optional, off by default. If you switch it off, the email is deleted on the server.';

  @override
  String get f9KontaktEmail => 'Email';

  @override
  String get f9KontaktEmailChyba => 'Enter a valid email.';

  @override
  String get f9DomacnostVolba => 'Mark that we are one household (no names)';

  @override
  String get f9DomacnostPopis =>
      'Packages of family members on this server will carry a shared random number. Optional, off by default.';

  @override
  String f9KontaktStav(String email) {
    return 'Contact email attached: $email';
  }

  @override
  String get f9DomacnostStav => 'Marked as one household.';

  @override
  String f9VolbyNeulozeny(String duvod) {
    return 'The contact and household options could not be saved: $duvod Donation is on; you can change the options later.';
  }

  @override
  String get f9KatCycle => 'Pregnancy and menstrual cycle';

  @override
  String get f9NahledZakladniUdaje =>
      'Basic details are also sent: an age band (5 years, set once when you switch donation on), a diabetes duration band and sex from your profile (if not filled in, “not stated” is sent). Your date of birth is not sent.';

  @override
  String get f9IntervalDenneInfo =>
      'A package is prepared and (if a drop box is set up) sent automatically once a day. It always contains only new data since the last one.';

  @override
  String get f9DuvodNotRevoked =>
      'The donation has not been withdrawn yet – the withdrawal message cannot be sent.';

  @override
  String get f9DuvodNoIdentity =>
      'The server has no donor identity for you (donation was probably never switched on).';

  @override
  String get f9DuvodDocumentsUnavailable =>
      'The donation documents are not available on the server right now.';

  @override
  String get f9DuvodCycleDataNotCollected =>
      'The app does not collect menstrual cycle data yet – the category only carries the pregnancy status from your profile.';

  @override
  String get f9BalicekStavSent => 'Sent to the drop box';

  @override
  String f9OdvolaniDropy(String smazano, String nenalezeno, String chyba) {
    return 'In the drop box: waiting packages deleted $smazano, already collected or not found $nenalezeno, could not delete $chyba.';
  }

  @override
  String get f9ProfilPohlavi => 'Sex';

  @override
  String get f9ProfilNeuvedeno => 'Not stated';

  @override
  String get f9ProfilPohlaviZena => 'Female';

  @override
  String get f9ProfilPohlaviMuz => 'Male';

  @override
  String get f9ProfilPohlaviJine => 'Other';

  @override
  String get f9ProfilNechciUvest => 'Prefer not to say';

  @override
  String get f9ProfilTehotenstvi => 'Pregnancy';

  @override
  String get f9ProfilTehotenstviAno => 'Yes, currently pregnant';

  @override
  String get f9ProfilTehotenstviNe => 'No';

  @override
  String get f9ProfilVysvetleni =>
      'Optional. Used only for donating data to research. It has no effect on dose calculation or alerts.';

  @override
  String get f9CyklusSouhlasNadpis => 'Consent: pregnancy and menstrual cycle';

  @override
  String get f9CyklusSouhlasCheck =>
      'I agree to donate pregnancy and menstrual cycle data as described above.';

  @override
  String get f9CyklusSouhlasPotvrdit => 'Agree and switch on';

  @override
  String get f9CyklusSouhlasChybi =>
      'The consent text could not be loaded – the category cannot be switched on.';

  @override
  String get f9DuvodCycleConsentMissing =>
      'The separate consent for donating pregnancy and cycle data is missing.';

  @override
  String get wizardV2CgmSyaiSub =>
      'Readings from the official Syai app on this phone';

  @override
  String get wizardV2CgmSyaiHow =>
      'Syai readings come straight from the official Syai app on this phone (no internet, no login). Confirm that you use it and turn on sharing in it as described below.';

  @override
  String get sensorSyaiTitle => 'Syai';

  @override
  String get sensorSyaiIntro =>
      'GlucoBite takes glucose readings from the official Syai app, which talks to the sensor over Bluetooth. Readings are shown, checked by alarms, sent to the server and shown on the watch just like Libre or Dexcom.';

  @override
  String get sensorSyaiPotvrzeni =>
      'I use Syai sensors, I have the official Syai app installed and the sensor is connected to it (Bluetooth)';

  @override
  String get sensorSyaiNavodTitle => 'How to turn on sharing in the Syai app';

  @override
  String get sensorSyaiNavodKroky =>
      '1. In the Syai app: Profile → Syai Health Ecosystem → Health Connect → connect and allow writing glucose.\n2. Come back here, turn Syai on and tap “Allow reading from Health Connect” (glucose and background reading).\n3. GlucoBite picks up the readings by itself; the first one should arrive within 5 minutes.\n\nTip: allow an exception from battery optimisation for both apps (Syai and GlucoBite).';

  @override
  String get sensorSyaiZapnout => 'Turn on Syai';

  @override
  String get sensorSyaiVypnout => 'Turn off Syai';

  @override
  String get sensorSyaiVypnoutInfo =>
      'Turning it off only stops receiving Syai readings. Alarms from other sensors (Libre, Dexcom) keep working unchanged.';

  @override
  String get sensorSyaiPotvrzeniChybi =>
      'Please tick the confirmation above first.';

  @override
  String sensorSyaiChybaZapnuti(String duvod) {
    return 'Could not turn on Syai: $duvod';
  }

  @override
  String get sensorSyaiStavVypnuto => 'Off';

  @override
  String get sensorSyaiStavCekam => 'Waiting for the first reading…';

  @override
  String get sensorSyaiStavPripojeno => 'Syai connected ✅';

  @override
  String get sensorSyaiStavNicNeprislo => 'No reading has arrived yet';

  @override
  String get sensorSyaiStavMlci =>
      'Syai is not sending data (for more than 15 minutes)';

  @override
  String get sensorSyaiCoZkontrolovat =>
      'Please check: the Syai app is running, the sensor is connected to it (Bluetooth), sharing is on (guide below) and both apps are exempt from battery optimisation. Until readings arrive, GlucoBite cannot check alarms from them.';

  @override
  String sensorSyaiPosledniHodnota(String hodnota, String cas) {
    return 'Last reading: $hodnota ($cas)';
  }

  @override
  String get sensorSyaiZadnaHodnota =>
      'There is no Syai reading on this phone yet.';

  @override
  String sensorSyaiOtisk(String otisk) {
    return 'Syai app signature fingerprint: $otisk';
  }

  @override
  String get sensorSyaiOtiskNeznamy =>
      'The Syai app signature fingerprint will be saved with the first received reading.';

  @override
  String get sensorSyaiVarovani =>
      'It looks like the CGM readings may not be coming entirely from the Syai app — please check. Readings are still shown and checked by alarms.';

  @override
  String get sensorSyaiJenAndroid =>
      'Receiving Syai readings currently works on Android only.';

  @override
  String get vsServerLabel => 'Server';

  @override
  String get vsServerHint => 'https://your-server-address';

  @override
  String get vsServerNapoveda =>
      'Type your server address and tap “Verify and save”. Only then log in or create an account.';

  @override
  String get vsServerNeznamy =>
      'The app does not know which server it belongs to — enter the address of your GlucoBite server.';

  @override
  String get vsServerZmenit => 'Change server';

  @override
  String get vsServerUlozit => 'Verify and save';

  @override
  String get vsServerNeplatna =>
      'This is not a valid server address (https://…, no path and no trailing slash).';

  @override
  String get vsServerNepovolena =>
      'The app may only connect to an https:// server.';

  @override
  String get vsServerNeniGlucoBite =>
      'No GlucoBite server is running at this address.';

  @override
  String get vsServerNedostupny =>
      'The server is not responding — check the address and your internet connection.';

  @override
  String get vsServerUlozeno => 'Server saved ✅';

  @override
  String vsNeodeslaneServer(String popis, String server) {
    return 'The server cannot be changed now: the phone holds unsent records ($popis) for server $server. Sign in to it and send them — or discard them deliberately.';
  }

  @override
  String vsNeodeslaneUcet(String popis, String server) {
    return 'You cannot sign in with this account now: the phone holds unsent records of the previous account ($popis) on server $server. Sign in with that account first and send them — or discard them deliberately.';
  }

  @override
  String get vsZahoditTlacitko => 'Discard unsent…';

  @override
  String get vsZahoditTitulek => 'Discard unsent records?';

  @override
  String vsZahoditText(String popis) {
    return 'This will be deleted permanently: $popis. It will never reach the server. To confirm, type the word ZAHODIT.';
  }

  @override
  String vsZahoditTelemetrie(int count) {
    return 'Diagnostic records ($count) will not be sent and will be discarded.';
  }

  @override
  String get vsZahoditPotvrdit => 'Discard';

  @override
  String get vsZahoditHotovo => 'Unsent records discarded.';

  @override
  String get vsRegistraceVypnuta =>
      'Registration is not enabled on this server — the administrator of your server will create your account.';

  @override
  String vsOdhlaseniNeodeslane(String popis) {
    return 'The phone holds unsent records: $popis. After signing out they can only be sent after signing in to the same server and account.';
  }

  @override
  String get vsOdhlaseniNejdrivOdeslat => 'Send first';

  @override
  String get vsOdhlaseniOdeslano => 'Sent — nothing else is waiting ✅';

  @override
  String vsOdhlaseniOdeslatSelhalo(String duvod) {
    return 'Not everything could be sent ($duvod). Try again when the server is reachable.';
  }

  @override
  String get vsNastaveniServer => 'Server';

  @override
  String get vsNastaveniServerNeznamy =>
      'unknown — the app does not know where it belongs';

  @override
  String get vsNastaveniServerZmena =>
      'The server is changed on the sign-in screen (after signing out).';

  @override
  String get vsPozadiBezAdresy =>
      'The background service does not know which server to send data to. Libre alarms keep running, but data is not being sent. Sign in to your server again.';

  @override
  String get vsNovejsiVerzeSpravce =>
      'A newer version is available — ask the administrator of your server for the new APK.';

  @override
  String get vsOdkazUSpravce => 'Ask your server administrator for the link';

  @override
  String get syaiZdrojDavkyNeovereny =>
      'Glucose source: Syai (unverified sender)';

  @override
  String get vs2ExportTlacitko => 'Save to a file…';

  @override
  String get vs2ExportTitulek => 'Save unsent records to a file';

  @override
  String vs2ExportCo(String popis) {
    return 'The file will contain: $popis.';
  }

  @override
  String get vs2ExportNicKUlozeni =>
      'There is nothing to save — none of the waiting records can be transferred.';

  @override
  String get vs2ExportZdravotni =>
      '⚠️ The file contains your health data. Only save it where no one else has access.';

  @override
  String vs2ExportFotky(int count) {
    return 'Meal photos waiting for upload are not transferred to the file (count: $count).';
  }

  @override
  String vs2ExportNeprenosne(int count) {
    return 'Unsent edits of earlier records and other waiting operations are not transferred (count: $count).';
  }

  @override
  String get vs2ExportUlozit => 'Save and verify';

  @override
  String vs2ExportOvereno(int count) {
    return 'Saved and verified ✅ (files: $count).';
  }

  @override
  String get vs2ExportNeovereno =>
      'The saved file could not be read back and verified — nothing was released. Try a different save location.';

  @override
  String get vs2ExportZruseno =>
      'Saving cancelled — nothing was released, the records stay in the phone.';

  @override
  String vs2ExportNadLimit(int count) {
    return 'There are so many records that they do not fit even into $count files of 1 MiB. No file was saved — the records stay in the phone.';
  }

  @override
  String vs2ExportNejde(String duvod) {
    return 'The file cannot be saved now ($duvod). The records stay in the phone.';
  }

  @override
  String get vs2ExportUvolnit => 'Release — the records are in the file';

  @override
  String get vs2ExportUvolnitText =>
      'After releasing, the unsent records are deleted from the phone (they stay only in the saved file) and the server or account can be changed. You can bring them to the new server via Settings → Import unsent records.';

  @override
  String get vs2ExportMezitimPribylo =>
      'New unsent records appeared in the meantime — save the file again.';

  @override
  String get vs2ExportUvolneno =>
      'Released — the records are now only in the saved file.';

  @override
  String get vs2Zavrit => 'Close';

  @override
  String get vs2NovyServerTlacitko => 'Send to the new server later…';

  @override
  String get vs2NovyServerTitulek =>
      'Send the records to the new server later?';

  @override
  String vs2NovyServerText(String popis, String server) {
    return 'The records ($popis) from server $server will be put aside (quarantine). Nothing is sent until, after signing in to the new server, you confirm that they belong to you — by typing the word MOJE. Until then they are not in the chart, in IOB or in the new account.';
  }

  @override
  String vs2NovyServerNeprenosne(int fotky, int operace) {
    return 'Not transferred and discarded: meal photos waiting for upload ($fotky), unsent edits and other operations ($operace). To confirm, type the word ZAHODIT.';
  }

  @override
  String get vs2NovyServerPotvrdit => 'Put aside and change server';

  @override
  String get vs2NovyServerHotovo =>
      'Records put aside. After signing in to the new server, the app will ask whether they belong to you.';

  @override
  String get vs2ImportTile => 'Import unsent records';

  @override
  String get vs2ImportTileSub =>
      'From a file saved when changing the server or account';

  @override
  String get vs2NahledTitulek => 'Import preview';

  @override
  String vs2NahledCo(String popis) {
    return 'Records: $popis.';
  }

  @override
  String vs2NahledRozsah(String od, String az) {
    return 'Period: $od – $az.';
  }

  @override
  String vs2NahledZdroj(String server, String ucet) {
    return 'From server $server, account no. $ucet.';
  }

  @override
  String vs2NahledNove(int count) {
    return 'New to import: $count.';
  }

  @override
  String vs2NahledExistuji(int count) {
    return 'Already in the phone (skipped): $count.';
  }

  @override
  String vs2NahledNeplatne(int count) {
    return 'Fail the check (out of range or in the future) and will not be imported: $count.';
  }

  @override
  String vs2NahledDuplicity(int count) {
    return '⚠️ Possible duplicates (same kind, time ±5 min, same amount): $count. A manually entered record has a different key, the server will not recognise it.';
  }

  @override
  String get vs2NahledVynechat => 'Skip possible duplicates';

  @override
  String get vs2NahledMojeOtazka =>
      'Do these records belong to you — the same person as the account you are signed in to now? To confirm, type the word MOJE.';

  @override
  String get vs2NahledImportovat => 'Import';

  @override
  String get vs2NahledNicNoveho => 'Nothing new to import.';

  @override
  String vs2ImportHotovo(int vlozeno, int preskoceno, int neplatne) {
    return 'Imported: $vlozeno, skipped: $preskoceno, invalid: $neplatne. They will be sent at the next sync.';
  }

  @override
  String vs2ImportChyba(String duvod) {
    return 'The file cannot be imported: $duvod.';
  }

  @override
  String get vs2ChybaFormat => 'it is not a GlucoBite unsent-records file';

  @override
  String get vs2ChybaVerze =>
      'the file comes from a newer app version — update the app';

  @override
  String get vs2ChybaVelky => 'the file is larger than 1 MiB';

  @override
  String get vs2ChybaNelze => 'the file cannot be read';

  @override
  String get vs2ImportBezUctu =>
      'The app does not know which account to add the records to — please sign in again.';

  @override
  String get vs2KarantenaTitulek => 'Records from another server';

  @override
  String vs2KarantenaOtazka(
      String popis, String od, String az, String server, String ucet) {
    return 'Unsent records are waiting in the phone ($popis, $od – $az) from server $server, account no. $ucet. Do they belong to you — the same person as the account you have just signed in to?';
  }

  @override
  String get vs2KarantenaAno => 'Yes, show the preview';

  @override
  String get vs2KarantenaNe => 'Not mine';

  @override
  String get vs2KarantenaOdmitnuto =>
      'Nothing will be sent. The records stay in the phone — in Settings you can save them to a file or discard them.';

  @override
  String vs2KarantenaPreneseno(int count) {
    return 'Transferred: $count. They will be sent to this server.';
  }

  @override
  String vs2KarantenaPruh(String popis) {
    return '⚠️ Records from another server are waiting in the phone ($popis). They are not sent until you decide about them.';
  }

  @override
  String vs2KarantenaPruhDavky(int count) {
    return 'Unsent doses are waiting for confirmation ($count) — IOB may not include them.';
  }

  @override
  String get vs2KarantenaPrenest => 'Transfer…';

  @override
  String get vs2KarantenaZahozeno => 'Records from another server discarded.';

  @override
  String vs2SmazaniKarantenaText(String popis) {
    return 'Records from another server are waiting in the phone ($popis) — they are not on any server. Before deleting the account you can save them to a file. Deleting the account does not remove them from the phone.';
  }

  @override
  String get vs2SmazaniPokracovat => 'Continue to deletion';

  @override
  String vzkSyaiHodnotaJenVeFronte(String cas) {
    return 'The latest Syai reading arrived at $cas. It will be copied to the phone history the next time you open the Overview.';
  }

  @override
  String get vzkSyaiOtiskNeznamyPoHodnote =>
      'Syai readings are arriving, but we do not know the Syai app signature — the Syai app (com.syai.tag) is not visible on this phone. Readings are still shown and watched by alarms; please check it.';

  @override
  String get vzkLoginObnovaDocasneSelhala =>
      'Sign-in could not be renewed right now (the network or server is not responding). You have not been signed out — the data in the phone stays and alarms from sensor readings in the phone keep running. Readings from the server will be downloaded once sign-in is renewed: try again, or sign in below.';

  @override
  String vzkZdrojGlykemie(String zdroj) {
    return 'Glucose source: $zdroj';
  }

  @override
  String get vzkZdrojGlykemieGlukometr =>
      'Glucose source: manual measurement (glucose meter)';

  @override
  String vzkZdrojGlykemieNeznamy(String kod) {
    return 'Glucose source: unknown source ($kod)';
  }

  @override
  String get vzkZdrojGlykemieNevime =>
      'Glucose source: unknown — the reading could not be found in the phone';

  @override
  String vzkKarantenaDavkyKarta(int count, int hodiny) {
    return 'Doses from the last $hodiny h from another server are waiting for confirmation ($count) — IOB does not include them, so active insulin may be higher. Decide about them in Settings.';
  }

  @override
  String vzkKarantenaDavkyNevime(int hodiny) {
    return 'We do not know whether doses from the last $hodiny h from another server are waiting for confirmation (could not be read) — active insulin may therefore be higher than IOB shows.';
  }

  @override
  String vzkSyaiFrontaNadLimit(int pocet) {
    return 'The Syai queue on this phone holds $pocet old parts (more than usual) — readings have not reached the server or the local database for a long time. Nothing is deleted. Please open the Overview and check the server connection.';
  }

  @override
  String get vzkSyaiFrontaNevime =>
      'The state of the Syai queue on this phone could not be determined.';

  @override
  String vzkSyaiZachrana(int pocet) {
    return 'This phone keeps a set-aside Syai queue from a previous account ($pocet readings). It is not sent anywhere or used. When you delete the account or export unsent records, the app offers to save it to a file.';
  }

  @override
  String get vzkSyaiPushServerBezSyai =>
      'The server does not support Syai yet (older version) — Syai readings are not sent to it and wait on this phone. Alarms from them keep working. They will be sent automatically after the server is updated.';

  @override
  String get vzkSyaiPushServerOdmitl =>
      'The server rejected Syai readings as an unknown source (older version) — they wait on this phone and alarms from them keep working. They will be sent automatically after the server is updated.';

  @override
  String get vzkSyaiPushNevime =>
      'Could not verify whether the server supports Syai — Syai readings are waiting on this phone for now. Alarms from them keep working.';

  @override
  String vzkZdrojGlykemieViceZdroju(String zdroje) {
    return 'Glucose source: several sources at the same time ($zdroje) — we do not know which one the value above comes from';
  }

  @override
  String get vzkKarantenaPruhNevime =>
      '⚠️ We do not know whether records from another server are waiting on this phone — they could not be read. Nothing is deleted. Try closing and reopening the app.';

  @override
  String get myDataDeleteWarningIrreversible =>
      'Deletion cannot be undone. Neither the account nor the data can be restored — not even from a backup.';

  @override
  String get myDataDeleteWarningPhoneTitle => 'Data on this phone';

  @override
  String get myDataDeleteWarningPhoneBody =>
      'History, settings and the sensor sign-in are deleted from the phone and the app signs out.';

  @override
  String get myDataDeleteWarningLocalTitle =>
      'On the phone and not yet on the server';

  @override
  String myDataDeleteWarningUnsent(String popis) {
    return 'Unsent records: $popis. After the account is deleted they can no longer be sent.';
  }

  @override
  String get myDataDeleteWarningUnsentNone => 'Unsent records: none.';

  @override
  String get myDataDeleteWarningUnsentUnknown =>
      'Unsent records: we do not know how many there are (they could not be counted). To be safe, save them to a file.';

  @override
  String myDataDeleteWarningQuarantine(int count) {
    return 'Records from another server (count: $count): they are not on any server. After the account is deleted, the app offers to save a copy or (after you confirm) delete them.';
  }

  @override
  String get myDataDeleteWarningQuarantineUnknown =>
      'Records from another server: we do not know how many there are (they could not be read).';

  @override
  String myDataDeleteWarningSyai(int count) {
    return 'Set-aside Syai queue (number of readings: $count): they are not on any server. After the account is deleted, the app offers to save a copy or (after you confirm) delete them.';
  }

  @override
  String get myDataDeleteWarningSyaiUnknown =>
      'Set-aside Syai queue: we do not know how many readings it holds (the Syai folder could not be found). Nothing is deleted from it.';

  @override
  String get myDataDeleteWarningExportHint =>
      'Before deleting, you can save your data:';

  @override
  String get myDataDeleteWarningExportUnsent =>
      'Save unsent records to a file…';

  @override
  String get vr1KodPozvankyLabel =>
      'Invite code (from your server\'s administrator)';

  @override
  String get vr1KodPozvankyHelper =>
      'Optional. The first administrator\'s one-time setup code also goes here: on a brand-new server, the first account copies it from the server record (log) and becomes the administrator. Everyone else needs a code from the server administrator (or a study invite code).';

  @override
  String get vr1ChybaKodNeplatny =>
      'The invite code is not valid — it has a typo, has expired (it is valid for 7 days), was already used, or was cancelled. Ask the server administrator for a new invite.';

  @override
  String get vr1ChybaBezKodu =>
      'You cannot register on this server without an invite. Ask the server administrator for an invite code and enter it above.';

  @override
  String get vr1ChybaSlabeHeslo =>
      'The password is too weak or too common. Choose a longer password (at least 8 characters) that you do not use anywhere else.';

  @override
  String get vr1ChybaLimit =>
      'Too many registration attempts. Wait a minute and try again.';

  @override
  String vr1OdkazServerJiny(String cil, String aktualni) {
    return 'The invite is for the server $cil. The app is currently set to $aktualni.';
  }

  @override
  String vr1OdkazServerZadny(String cil) {
    return 'The invite is for the server $cil. The app does not have a server set yet.';
  }

  @override
  String get vr1OdkazServerNeplatny =>
      'The server address in the link is not valid — the app will not use it. The invite code is filled in.';

  @override
  String get vr1OdkazServerPrihlaseno =>
      'The server can only be switched after signing out. Until you switch it, registration goes to the server that is set now.';

  @override
  String get vr1OdkazServerPrepnout => 'Switch to this server';

  @override
  String get vr1PrepnoutTitulek => 'Switch server?';

  @override
  String vr1PrepnoutText(String cil) {
    return 'The app will switch to the server $cil. We will first check that GlucoBite runs there. If there are unsent records on the phone, the switch will not happen and nothing will be deleted.';
  }

  @override
  String get vr1PrepnoutAno => 'Switch';

  @override
  String get vr1SekceDomacnost => 'Household';

  @override
  String get vr1PozvatTitulek => 'Invite a household member';

  @override
  String get vr1PozvatPopis =>
      'Every member has their own account and their own data — nothing is shared.';

  @override
  String get vr1NejsteSpravce =>
      'Household members are invited by the server administrator. If you need an invite for someone else, please contact them.';

  @override
  String get vr1ServerNeumi =>
      'Your server does not support household member invites — a newer server version is needed.';

  @override
  String get vr1ServerNezname =>
      'We could not find out whether your server supports household member invites. Please try again later.';

  @override
  String get vr1StrankaTitulek => 'Household invites';

  @override
  String get vr1StrankaPopis =>
      'An invite is a one-time code for one person and is valid for 7 days. The invited person uses it in the app to create their own account (their own e-mail, password and data).';

  @override
  String get vr1PoznamkaLabel => 'Who the invite is for (optional)';

  @override
  String get vr1PoznamkaHint => 'e.g. wife';

  @override
  String get vr1Vytvorit => 'Create invite';

  @override
  String get vr1KodJenTedTitulek => 'The invite is ready';

  @override
  String vr1KodJenTedText(String datum) {
    return 'You will see the code only now — once this window is closed, the app will not show it again. Send the invited person the code or the whole link. Valid until $datum.';
  }

  @override
  String get vr1DatumNezname => 'unknown';

  @override
  String get vr1KopirovatKod => 'Copy code';

  @override
  String get vr1KopirovatOdkaz => 'Copy link';

  @override
  String get vr1Sdilet => 'Share';

  @override
  String get vr1Zkopirovano => 'Copied.';

  @override
  String get vr1ZavritKod => 'Close — the code will not be shown again';

  @override
  String vr1SdiletText(String kod, String odkaz, String datum) {
    return 'GlucoBite invite: in the GlucoBite app choose “Create account” and enter the invite code $kod. Or open this link on your phone: $odkaz — The code is valid until $datum and can be used only once.';
  }

  @override
  String get vr1SdiletPredmet => 'GlucoBite invite';

  @override
  String get vr1SeznamNadpis => 'Issued invites';

  @override
  String get vr1SeznamPrazdny => 'No invites yet.';

  @override
  String get vr1BezPoznamky => 'Invite without a note';

  @override
  String vr1StavAktivni(String datum) {
    return 'Waiting to be used · valid until $datum';
  }

  @override
  String vr1StavPouzita(String datum) {
    return 'Used · $datum';
  }

  @override
  String vr1StavProsla(String datum) {
    return 'Expired · $datum';
  }

  @override
  String vr1StavZrusena(String datum) {
    return 'Cancelled · $datum';
  }

  @override
  String get vr1StavNeznamy =>
      'Status unknown — the server sent a status the app does not know.';

  @override
  String get vr1ZrusitTlacitko => 'Cancel invite';

  @override
  String get vr1ZrusitTitulek => 'Cancel the invite?';

  @override
  String vr1ZrusitText(String poznamka) {
    return 'The invite “$poznamka” will stop working and nobody will be able to register with it. This cannot be undone — you can create a new invite instead.';
  }

  @override
  String get vr1ZrusitAno => 'Cancel invite';

  @override
  String get vr1Ponechat => 'Keep';

  @override
  String get vr1Zruseno => 'The invite is cancelled.';

  @override
  String get vr1ChybaNeniSpravce =>
      'Only the server administrator can create invites.';

  @override
  String get vr1ChybaStrop =>
      'You have 20 active invites — cancel one first, or wait until one expires.';

  @override
  String get vr1ChybaUzPouzita =>
      'The invite has already been used — it cannot be cancelled.';

  @override
  String get vr1ChybaNeexistuje => 'The invite is no longer on the server.';

  @override
  String get vr1ChybaNacist =>
      'The invites could not be loaded. Check your connection and try again.';

  @override
  String get vr1ChybaVytvorit =>
      'The invite could not be created. Check your connection and try again.';

  @override
  String get vr1ChybaZrusit =>
      'The invite could not be cancelled. Check your connection and try again.';

  @override
  String get vr1ZkusitZnovu => 'Try again';

  @override
  String vzkSyaiDbZapisSelhava(String cas, int pocet) {
    return 'Since $cas, Syai readings cannot be saved to the database on this phone (readings waiting: $pocet). They stay in the queue and the app keeps retrying.';
  }

  @override
  String get barcodeCameraDenied =>
      'The app has no access to the camera, so the code cannot be scanned right now. Allow the camera in the phone settings, or enter the values manually.';

  @override
  String get barcodeCameraUnavailable =>
      'The camera did not start (the phone offered none or it did not respond in time), so the code cannot be scanned right now. Please enter the values manually.';

  @override
  String barcodeCameraError(String error) {
    return 'The camera did not start, so the code cannot be scanned right now. Please enter the values manually. (Reason: $error)';
  }

  @override
  String get barcodeOpenSettings => 'Open settings';

  @override
  String get tzZmenaTitulek => 'Your time zone has changed';

  @override
  String tzZmenaPasma(String z, String na) {
    return 'Your phone is now in the $na time zone (before: $z).';
  }

  @override
  String tzZmenaPosun(String posun) {
    return 'Clock shift: $posun';
  }

  @override
  String get tzZmenaDenniUseky =>
      'From now on the app counts the day, the night and the parts of the day (night, morning, afternoon, evening) in local time.';

  @override
  String get tzZmenaPomery =>
      'After a flight across time zones your body may react quite differently, and your ICR, ISF and other ratios may no longer fit. Please adjust them yourself (ideally with your doctor). The app does not change any ratios on its own.';

  @override
  String get tzZmenaRozumim => 'I understand';

  @override
  String run5IobPrirazenoOdecteno(String units) {
    return 'of which $units U belongs to the previous meal — the whole active insulin is subtracted';
  }

  @override
  String get run5RescueKatalogNenacten =>
      'Your items have not loaded yet — showing general ones. Logging works anyway.';

  @override
  String get run5BpSekce => 'Blood pressure reminder';

  @override
  String get run5BpTitulek => 'Blood pressure measurement reminder';

  @override
  String get run5BpPodtitulek =>
      'Regular reminder to measure your blood pressure';

  @override
  String get run5PeroBezNfc => 'added manually (no NFC)';

  @override
  String get run5NfcNedostupne =>
      'This phone has no NFC, so the pen cannot be read. You can add the pen without reading it and log doses manually.';

  @override
  String get run5NfcVypnute =>
      'NFC is turned off. Turn it on in the phone Settings (Connected devices → NFC) and try again.';

  @override
  String get run5NfcNespusteno =>
      'The NFC reader could not be started. Try again, or restart the phone.';

  @override
  String get run5DexcomPopis =>
      'Connect Dexcom Share — real-time glucose and alarms straight from the Dexcom cloud. Works on its own or next to another sensor.';

  @override
  String get run5WizardNextNepripojeno =>
      'The sensor is not connected yet, so no glucose will appear on the overview. Connect it in Menu → Sensor.';

  @override
  String get run5ShrnutiIsf => 'Insulin sensitivity (ISF)';

  @override
  String get run5ShrnutiLecbaHypo => 'What I treat hypoglycaemia with';

  @override
  String get run5ShrnutiZasoby => 'Supplies';

  @override
  String run5ShrnutiZasobyPocet(int pocet) {
    return 'Items: $pocet';
  }

  @override
  String get run5ShrnutiTermin => 'Next doctor\'s appointment';

  @override
  String get run5ShrnutiHodinky => 'Watch / ring';

  @override
  String get run5ShrnutiNevyplneno => 'not filled in';

  @override
  String get run5ShrnutiNezjisteno => 'unknown (check later in Settings)';

  @override
  String get run5WizardNavratUctu =>
      'This account is already set up — values are prefilled from the server. On this phone just go through the required steps (sensor, notifications, Do Not Disturb, target range) and then tap “Finish now”.';

  @override
  String run5ExportKompletnostDruhu(String pct) {
    return 'Data type completeness: $pct %';
  }

  @override
  String run5ExportDnySDaty(int dny, int celkem) {
    return 'Days with data: $dny of $celkem · completeness = whether glucose, insulin, meals and active insulin are in the report';
  }

  @override
  String get run5TzRestartHint =>
      'Times in the app will match the new zone only after the app is restarted (close it and open it again). Glucose alarms keep running.';

  @override
  String get posledniBolusTed => 'Last bolus: just now';

  @override
  String posledniBolusMin(int minuty) {
    return 'Last bolus $minuty min ago';
  }

  @override
  String posledniBolusHodMin(int hodiny, int minuty) {
    return 'Last bolus $hodiny h $minuty min ago';
  }

  @override
  String posledniBolusDny(int dny) {
    String _temp0 = intl.Intl.pluralLogic(
      dny,
      locale: localeName,
      other: '$dny days',
      one: '$dny day',
    );
    return 'Last bolus $_temp0 ago';
  }

  @override
  String get posledniBolusZadnyZaznam =>
      'Last bolus: unknown — no rapid insulin record on this phone';

  @override
  String get posledniBolusNelzeNacist =>
      'Last bolus: unknown — dose records can\'t be read';

  @override
  String get r39EmailNeovereny =>
      'The e-mail address is not verified yet. The app keeps working — verification does not block anything.';

  @override
  String get r39PoslatZnovu => 'Send the verification e-mail again';

  @override
  String get r39Odeslano =>
      'We sent a verification link to your e-mail (valid for 7 days). If it does not arrive, check your spam folder too.';

  @override
  String get r39UzOvereno => 'The e-mail address is already verified.';

  @override
  String get r39Limit => 'Too many attempts. Try again in a minute.';

  @override
  String get r39BezPosty =>
      'This server cannot send e-mails right now (outgoing mail is not set up). The server administrator can verify the address.';

  @override
  String get r39BezAdresy =>
      'This server has no public address set, so a verification link cannot be created. The server administrator can verify the address.';

  @override
  String get r39NelzePoslat =>
      'The server cannot send the verification e-mail right now. The server administrator can verify the address.';

  @override
  String get r39BezSpojeni =>
      'Could not reach the server — the verification e-mail was not sent. Check your connection and try again.';

  @override
  String get r39Neprihlasen =>
      'Your sign-in expired — the verification e-mail was not sent. Sign in again and then try again.';

  @override
  String get r39ServerNeumi =>
      'This server cannot resend the verification e-mail yet (older server version).';

  @override
  String r39ChybaKod(int kod) {
    return 'The verification e-mail could not be sent (server error $kod). Try again later.';
  }

  @override
  String get r39Nevime =>
      'We do not know whether the verification e-mail was sent — the server replied unexpectedly. Try again later.';

  @override
  String get vs2ExportSenzory =>
      'A sensor change (insertion / replacement / edit) that has not reached the server yet is not transferred to the file — sensors are backed up only to the server. To keep it, sign in with the previous account while online: the app sends it by itself. Otherwise it is discarded.';

  @override
  String get recordHistoryManualGlucoseEdit => 'Edit value';

  @override
  String get recordHistoryManualGlucoseDelete => 'Delete';

  @override
  String get recordHistoryManualGlucoseEditTitle => 'Edit manual glucose';

  @override
  String get recordHistoryManualGlucoseEditHint => 'Value in mmol/L (1.0–25.0)';

  @override
  String get recordHistoryManualGlucoseEditInvalid =>
      'Enter a number from 1.0 to 25.0 mmol/L.';

  @override
  String get recordHistoryManualGlucoseNoRecalc =>
      'Bolus suggestions that already used this value are not recalculated.';

  @override
  String get recordHistoryManualGlucoseDeleteTitle => 'Delete manual glucose?';

  @override
  String recordHistoryManualGlucoseDeleteBody(String value, String time) {
    return 'The value $value mmol/L from $time will be deleted — on this phone and on the server (sent once you are online).';
  }

  @override
  String get recordHistoryManualGlucoseUpdated => 'Value updated';

  @override
  String get recordHistoryManualGlucoseDeletedDone => 'Manual glucose deleted';

  @override
  String get recordHistoryManualGlucoseChangePending =>
      'The change is saved on this phone and waiting to be sent to the server.';

  @override
  String get recordHistoryManualGlucoseNotEditable =>
      'This record can no longer be edited (it was deleted or changed in the meantime).';

  @override
  String get poSmazaniZbytekTitulek => 'Data left on this phone';

  @override
  String poSmazaniZbytekText(String popis) {
    return 'The account is deleted. This phone still holds: $popis. They are not on any server. You can save them to a file, keep them on the phone, or delete them.';
  }

  @override
  String poSmazaniKarantena(int pocet) {
    return 'records from another server: $pocet';
  }

  @override
  String get poSmazaniKarantenaNevime =>
      'records from another server (count unknown)';

  @override
  String poSmazaniSyai(int pocet) {
    return 'saved Syai queue files: $pocet';
  }

  @override
  String poSmazaniSyaiNecitelne(int pocet) {
    return 'of which cannot be read or saved: $pocet';
  }

  @override
  String get poSmazaniUlozit => 'Save a copy';

  @override
  String get poSmazaniNechat => 'Keep on phone';

  @override
  String get poSmazaniSmazat => 'Delete…';

  @override
  String get poSmazaniPotvrzeniTitulek => 'Really delete?';

  @override
  String get poSmazaniPotvrzeniText =>
      'The data will be deleted from this phone for good. If you did not save a copy, you will not have them anywhere.';

  @override
  String get poSmazaniPotvrdit => 'Delete';

  @override
  String get poSmazaniHotovo => 'Data deleted from this phone';

  @override
  String poSmazaniNejdeSmazat(int pocet) {
    return 'Some data could not be deleted and remains on the phone (files: $pocet).';
  }

  @override
  String get vsServerQrTlacitko => 'Scan QR code';

  @override
  String get vsServerQrTitulek => 'Server QR code';

  @override
  String get vsServerQrNapoveda =>
      'Point the camera at the QR code with the server address (you get it from the server administrator).';

  @override
  String get vsServerQrPotvrzeniTitulek => 'Use this server address?';

  @override
  String vsServerQrPotvrzeniText(String origin) {
    return 'Scanned address: $origin\n\nThe address will be filled in. It is saved only with “Save” — the app checks the server first.';
  }

  @override
  String get vsServerQrPouzit => 'Use';

  @override
  String get vsServerQrNeniAdresa =>
      'The QR code does not contain a server address (https://…).';

  @override
  String get vsServerQrTajemstvi =>
      'The QR code contains more than the server address (a path, parameters or login details), so the app will not use it. Ask the administrator for a QR code with the address only.';

  @override
  String get b9RezimTitle => 'Dark / light mode';

  @override
  String get b9RezimTmavy => 'Dark (default)';

  @override
  String get b9RezimSvetly => 'Light';

  @override
  String get b9RezimSystem => 'Follow phone settings';

  @override
  String get b9RezimPoznamka =>
      'Glucose colours mean the same in both modes: low red, in range green, high yellow.';

  @override
  String get run9IdAplikaceNazev => 'App ID and signing fingerprint';

  @override
  String run9IdAplikaceId(String id) {
    return 'App ID: $id';
  }

  @override
  String run9IdAplikaceOtisk(String otisk) {
    return 'Signing fingerprint (SHA-256): $otisk';
  }

  @override
  String get run9IdAplikaceNevime => 'unknown (the app could not read it)';

  @override
  String get run9IdAplikaceNapoveda =>
      'Your server setup uses this fingerprint (password reset link). Tap to copy the ID and fingerprint.';

  @override
  String get run9IdAplikaceZkopirovano => 'App ID and fingerprint copied';

  @override
  String get p6Titulek => 'Report a problem';

  @override
  String get p6Popis =>
      'A technical package without health data – you review it and send it yourself';

  @override
  String get p6Uvod =>
      'The app prepares a technical package for reporting an error. Nothing is sent automatically: review the whole content below and then send it yourself by email or another app.';

  @override
  String get p6CoNeobsahuje =>
      'It contains only the app version, phone model, Android version and anonymized error lines. It contains no glucose values, doses, meals, names, emails, server address or access keys. Anonymization may not be perfect – that is why you see a preview.';

  @override
  String get p6Nahled => 'Preview of the whole content';

  @override
  String get p6Prohlednuto =>
      'I have reviewed the preview and it contains no personal or health data';

  @override
  String p6OdeslatEmailem(String email) {
    return 'Send by email to $email';
  }

  @override
  String get p6Sdilet => 'Share via another app';

  @override
  String get p6Predmet => 'GlucoBite – problem report';

  @override
  String get p6EmailUvod =>
      'Please describe what happened and when (without glucose values, doses and names):';

  @override
  String p6EmailNejde(String email) {
    return 'No email app opened. Choose an app in the share sheet, address: $email';
  }

  @override
  String get reportDosahNadpis => 'Your doctor probably can\'t open the link';

  @override
  String get reportDosahDuvodTailnet =>
      'The server address is in your Tailscale network. Only devices signed in to your Tailscale network can open the link — a doctor outside it cannot.';

  @override
  String get reportDosahDuvodTsNet =>
      'The server address ends with .ts.net (Tailscale network). A doctor outside your Tailscale network can\'t open the link — unless you have Tailscale Funnel turned on.';

  @override
  String get reportDosahDuvodDomaciSit =>
      'The server address is in a home or local network. Only devices on the same network can open the link — a doctor outside it cannot.';

  @override
  String get reportDosahDuvodBezAdresy =>
      'The link contains no server address (the server administrator hasn\'t set a public address), so your doctor can\'t open it on their own.';

  @override
  String get reportDosahPdfKroky =>
      'Send your doctor a PDF instead:\n1. Open the report in the browser (button below).\n2. In the report, tap “Tisknout / Uložit PDF” (Print / Save PDF), or in the browser menu Share → Print.\n3. Choose “Save as PDF” as the printer.\n4. Check that the PDF contains the charts and send it to your doctor by e-mail.\nThe PDF contains your health data — send it only to your doctor.';

  @override
  String get sensorSyaiHcTitle => 'Health Connect';

  @override
  String get sensorSyaiHcInfo =>
      'For now the Syai app sends readings directly only to another open-source insulin management system, so GlucoBite reads them from Health Connect. Syai writes them there with a delay of about 2–5 minutes. This is a temporary solution until Syai adds sharing with other apps.';

  @override
  String get sensorSyaiHcPovolit => 'Allow reading from Health Connect';

  @override
  String get sensorSyaiHcOk => 'Reading from Health Connect is allowed ✅';

  @override
  String get sensorSyaiHcChybiGlukoza =>
      'Permission to read glucose from Health Connect is missing — without it Syai readings will not arrive.';

  @override
  String get sensorSyaiHcChybiPozadi =>
      'Permission for background reading is missing — readings arrive only while the app is open, and alarms will not run from them while it is closed.';

  @override
  String get sensorSyaiHcPozadiNeumi =>
      'Health Connect on this phone cannot read in the background — Syai readings arrive only while the app is open, and alarms will not run from them while it is closed. Update Health Connect (Play Store) and come back here.';

  @override
  String get sensorSyaiHcNedostupne =>
      'Health Connect is not available on this phone — Syai readings will not arrive.';

  @override
  String get sensorSyaiHcNevime =>
      'The Health Connect status could not be determined.';

  @override
  String sensorSyaiHcPosledniCteni(String cas) {
    return 'Last read from Health Connect: $cas';
  }

  @override
  String sensorSyaiHcChybaCteni(String druh) {
    return 'The last read from Health Connect failed ($druh). It will be retried in 5 minutes.';
  }

  @override
  String get darovaniKartaTitulek =>
      'Would you like to help diabetes research?';

  @override
  String get darovaniKartaText =>
      'You can voluntarily donate your data for research. It is entirely up to you – the app works the same without it, and you can withdraw at any time.';

  @override
  String get darovaniKartaZjistit => 'Learn more';

  @override
  String get darovaniKartaTedNe => 'Not now';

  @override
  String get darovaniKartaNikdy => 'Don\'t ask again';

  @override
  String get f9BalicekOdeslanNaServeruNeni =>
      'The package is in the research drop box. It was deleted from your server after sending, so it can no longer be viewed or downloaded.';

  @override
  String get privacyLoading => 'Loading the policy from the server…';

  @override
  String get privacyErrorNotProvided =>
      'This server does not provide a privacy policy yet (older server version).';

  @override
  String get privacyErrorUnavailable =>
      'The policy could not be loaded from the server (no connection or server error).';

  @override
  String get privacyRetry => 'Try again';

  @override
  String get privacyController => 'Data controller';

  @override
  String privacyVersionUpdated(String version, String date) {
    return 'Version $version · updated $date';
  }

  @override
  String get mealBolusZeroDoseFallback => '0 U — no more insulin needed.';

  @override
  String mealKorekceRadek(String current, String target) {
    return 'Correction ($current → correction target $target)';
  }

  @override
  String get mealUsdaFiberText =>
      'Carbs including fibre (USDA) — check the label.';

  @override
  String mealGlucometerBox(String time, String value) {
    return '🩸 Calculated from the glucose meter ($time): $value mmol/L — no trend.\nWhether you are falling or rising cannot be told from a single reading — only the next reading will show.';
  }

  @override
  String mealInfoRowGlucometer(String glucose, String iob) {
    return 'Glucose meter: $glucose mmol/L  IOB: $iob U  Trend: none';
  }

  @override
  String mealHistoryInformative(String count) {
    return '📊 From history: only $count doses — for information only so far';
  }

  @override
  String get mealCapTitleCritical => 'The dose was cut by the safety cap';

  @override
  String get mealCapTitleWarning => 'Large dose — check your input';

  @override
  String get mealCapTitleAdjusted => 'Dose adjusted';

  @override
  String get mealHistoryNotEvaluated => 'not evaluated';

  @override
  String mealHistorySuccess(String pct) {
    return 'success rate $pct %';
  }

  @override
  String mealHistoryLine(String total, String success) {
    return 'History: $total×, $success';
  }

  @override
  String mealHistoryCannotAssess(String count) {
    return '($count× cannot be assessed)';
  }

  @override
  String mealHistoryNegative(String units) {
    return '📊 History would give $units U — for information only (few doses); the dose follows the calculation from grams.';
  }

  @override
  String mealIsfUsed(String desc) {
    return '📐 Calculated with $desc';
  }

  @override
  String get mealIobCapWarning =>
      '⚠️ You have a lot of active insulin on board — consider the dose carefully.';

  @override
  String mealIobCapWarningWithIob(String iob) {
    return '⚠️ You have a lot of active insulin on board ($iob U) — consider the dose carefully.';
  }

  @override
  String get mealIobCapPrefilled => 'The capped number is prefilled.';

  @override
  String mealIobCapPrefilledWithLimit(String cap) {
    return 'The capped number is prefilled (active insulin + dose at most $cap U = 40 % of the daily dose).';
  }

  @override
  String get mealIobCapHide => 'Hide the calculated dose';

  @override
  String get mealIobCapShow => 'Show the calculated dose (without cap)';

  @override
  String mealGuardrailHintCapButton(String hint) {
    return '$hint — the button above shows the calculated dose without the cap';
  }

  @override
  String mealNoDataGlucometerLine(String iob, String glucose) {
    return 'IOB: $iob U\nGlucose meter: $glucose mmol/L (no trend)';
  }

  @override
  String get mealConflictTitle => 'CGM and glucose meter differ';

  @override
  String mealConflictValues(
      String cgm, String cgmTime, String glu, String gluTime) {
    return 'CGM: $cgm mmol/L ($cgmTime)\nGlucose meter: $glu mmol/L ($gluTime)';
  }

  @override
  String get mealConflictChoose =>
      'Choose which value to calculate the dose from. Without a choice I will not suggest a dose.';

  @override
  String mealConflictUseGlucometer(String value) {
    return 'Use the glucose meter ($value) — no trend';
  }

  @override
  String mealConflictUseCgm(String value) {
    return 'Use CGM ($value)';
  }

  @override
  String get mealNoGlucoseMeasure =>
      'Measure your glucose with a meter and enter it manually — a reading from the last 15 minutes will then be used for the calculation (without trend). Without a current value we will not suggest a dose.';

  @override
  String get mealSavedOffline =>
      'Meal saved — it will sync once the server is available. No bolus suggestion is available.';

  @override
  String get mealHistoryOccurrencesButton => 'Past occurrences';

  @override
  String get mealNoHistoryOccurrences =>
      'There are no past occurrences of this meal yet.';

  @override
  String get mealHistoryOfThisMeal => 'History of this meal';

  @override
  String get mealNoOccurrencesYet => 'No occurrences of this meal yet.';

  @override
  String mealShowAllWithChart(String count) {
    return 'Show all ($count) with chart';
  }

  @override
  String get mealShowWithChart => 'Show with chart';

  @override
  String get profileCorrectionTargetTitle => 'Correction target';

  @override
  String get profileCorrectionTargetSource =>
      'Set the value according to your doctor\'s advice.';

  @override
  String profileCorrectionTargetDesc(String mid) {
    return 'The app calculates every correction towards this value — after meals, fasting and at night. If you do not set it, the middle of your target range is used (now $mid mmol/L).';
  }

  @override
  String get korekceNoServerResult =>
      'I cannot calculate the correction right now — the server sent no result. Try again or decide yourself.';

  @override
  String korekceCalcFailed(String reason) {
    return 'The correction could not be calculated ($reason). Try again.';
  }

  @override
  String get lluMissingCredentialsMessage =>
      'LibreLinkUp login details are missing.';

  @override
  String get lluPatientChoiceCancelledMessage =>
      'Nothing was saved — the account will not connect without choosing a person.';

  @override
  String get lluSelectionRequiredError =>
      'The LibreLinkUp account follows more people — choose whom GlucoBite should follow (Menu → Sensor → Libre).';

  @override
  String get lluPatientNotFoundError =>
      'The chosen person is not in this LibreLinkUp account.';

  @override
  String get lluPatientMissingError =>
      'The followed person is no longer in the LibreLinkUp account — data are not used. Connect the account again and choose the person.';

  @override
  String get invalidPositiveNumber => 'Enter a positive number, e.g. 0.5';

  @override
  String get rescueDeletedElsewhereTitle =>
      'A hypo treatment record was deleted elsewhere';

  @override
  String rescueDeletedElsewhereBody(String when, String grams) {
    return 'The hypoglycaemia treatment record from $when$grams was deleted on another device (e.g. on the web), so it also disappeared from the phone. If this was not your intention, record the treatment again.';
  }

  @override
  String get sensorGenericLabel => 'Sensor';

  @override
  String get sensorReminderWhatLastDay => 'last day left';

  @override
  String sensorReminderWhatDays(String days) {
    return '$days days left';
  }

  @override
  String sensorReminderTitleMulti(String label, String what) {
    return '🩹 $label — $what';
  }

  @override
  String get sensorReminderTitleLastDay => '🩹 Last day left on the sensor';

  @override
  String sensorReminderTitleDays(String days) {
    return '🩹 $days days left on the sensor';
  }

  @override
  String sensorReminderBody(String end) {
    return 'Ends $end. Going somewhere? Take a spare sensor with you.';
  }

  @override
  String get needleReminderTitle => '🪡 Consider changing the needle';

  @override
  String needleReminderBody(String pen, String count, String max) {
    return 'Pen “$pen”: $count injections (limit $max). A blunt needle hurts more and doses worse — consider changing it.';
  }

  @override
  String get cartridgeChangeNotSavedTitle =>
      '🛢 The cartridge change was NOT recorded';

  @override
  String get needleChangeNotSavedTitle =>
      '🪡 The needle change was NOT recorded';

  @override
  String cartridgeChangeNotSavedBody(String pen) {
    return 'The app no longer has the cartridge change button in the notification, so nothing changed for the pen$pen. If you changed the cartridge, confirm it on the pens screen — tap here.';
  }

  @override
  String needleChangeNotSavedBody(String pen) {
    return 'The app no longer has the needle change button in the notification, so nothing changed for the pen$pen. If you changed the needle, confirm it on the pens screen — tap here.';
  }

  @override
  String get doseSnoozeNotConvertedTitle =>
      '💉 The snoozed dose reminder was NOT carried over';

  @override
  String get doseSnoozeNotConvertedBody =>
      'Before the update you pressed “Snooze” in the notification, but more than 3 hours have passed since the planned time, so the app does not send the reminder again (there would be a risk of a double dose). Check whether your dose is recorded; tap to open dose entry.';

  @override
  String get doseFromNotificationNotSavedTitle =>
      '💉 The dose from the notification was NOT saved';

  @override
  String doseFromNotificationNotSavedBody(String when) {
    return 'The app no longer has the “Save dose” button in the notification$when, so nothing was recorded. If you injected the dose, please record it in the app — tap here.';
  }

  @override
  String get settingsConsentsTile => 'Consents and data privacy';

  @override
  String get settingsConsentsTileSub => 'Manage how your data is used';

  @override
  String get garminPairNeedWidget =>
      'The GlucoBite widget must be on your watch first. It is NOT in the Connect IQ store yet, so it cannot be downloaded — it is loaded onto the watch by cable from a computer, and only for selected models. So for now it is not for everyone. If nobody has loaded it for you, pairing will not work yet; write to us.';

  @override
  String get garminPairRestWorks =>
      'The rest of the app — glucose, insulin and alerts — works without a Garmin watch too.';

  @override
  String get garminPairStep1 => 'Open the GlucoBite widget on your watch.';

  @override
  String get garminPairStep2 =>
      'An eight-character code appears on the display.';

  @override
  String get garminPairStep3 => 'Type it into the field below and tap Pair.';

  @override
  String get garminPairCodeValidity =>
      'The code is valid for 5 minutes. When it expires, show a new one on the watch.';

  @override
  String get notifHypoRiskTitle => 'Hypoglycaemia risk';

  @override
  String get notifHypoRiskSubtitle => 'CGM + IOB + Body Battery + Stress';

  @override
  String get notifHypoRiskDesc =>
      'Combines several factors at once: CGM trend, insulin on board (IOB), Body Battery and stress. Alert at a score ≥ 70/100. At most once per 30 min.\n⚕️ This is not a medical tool.';

  @override
  String get notifNightHypoPatternTitle => 'Night-time hypo pattern';

  @override
  String get notifNightHypoPatternSubtitle =>
      'Evening bolus → night-time hypoglycaemia';

  @override
  String get notifNightHypoPatternDesc =>
      'Analyses 14 days of history: if an evening bolus (18–22 h) preceded night-time hypoglycaemia within 3 hours at least twice, it shows a warning. At most once per 24 h.\n⚕️ This is not a medical tool.';

  @override
  String get notifPizzaTitle => 'Pizza effect reminders';

  @override
  String get notifPizzaSubtitle =>
      'Second dose for meals with delayed absorption';

  @override
  String get notifPizzaDesc =>
      'After you confirm a meal with the pizza effect, it sets a reminder for the recommended second dose.\n⚠️ This is not a medical tool.';

  @override
  String get notifHypoPredictionTitle => 'Predictive hypo warning';

  @override
  String get notifHypoPredictionSubtitle =>
      'CGM trend + IOB → prediction 30 min ahead';

  @override
  String get notifHypoPredictionDesc =>
      'Alerts you if the CGM trend and insulin on board point to a risk of hypoglycaemia in the next 30 minutes. At most once per 30 min.\n⚠️ This is not a medical tool.';

  @override
  String get notifPostMealSection => 'Post-meal check';

  @override
  String get notifPostMealTitle => '🍽 CGM check 2 h after a meal';

  @override
  String get notifPostMealSubtitle =>
      'Alerts you if CGM after a meal is out of range (high, falling or hypo)';

  @override
  String get notifPostMealThresholdLabel => 'Alert threshold:';

  @override
  String notifPostMealThresholdDesc(String value) {
    return 'The alert comes 2 h after a meal if CGM > $value mmol/L.';
  }

  @override
  String get notifPostMealRecommendation =>
      'Recommendation: conservative 7.5 | standard 10.0';

  @override
  String get notifBpIntervalLabel => 'Interval:';

  @override
  String notifBpIntervalDays(int count) {
    return '$count days';
  }

  @override
  String get notifReminderTimeLabel => 'Reminder time:';

  @override
  String get notifDoseReminderSection => 'Insulin dose reminder';

  @override
  String get notifDoseReminderTitle => 'Daily dose reminder';

  @override
  String get notifDoseReminderSubtitle =>
      'Reminds you to inject insulin at the set time';

  @override
  String z6PruhInfo(String zdroje) {
    return 'No sensor is signed in on this phone ($zdroje) — readings come only from the server with a delay, and alarms are calculated from them. For real-time readings, sign in: Menu → Sensor';
  }

  @override
  String z6PruhPoplach(String zdroje) {
    return 'No sensor is signed in ($zdroje) — real-time readings and alarms are not working. Sign in: Menu → Sensor';
  }

  @override
  String z6NotifInfo(String zdroje) {
    return 'No sensor is signed in on this phone ($zdroje) — readings come only from the server with a delay, and alarms are calculated from them. For real-time readings, sign in: Menu → Sensor.';
  }

  @override
  String z6NotifPoplach(String zdroje) {
    return 'No sensor is signed in ($zdroje) — real-time readings and alarms are not working. Sign in: Menu → Sensor.';
  }

  @override
  String get z6ZdrojeSpojka => 'or';
}
