import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/widgets.dart';
import 'package:flutter_localizations/flutter_localizations.dart';
import 'package:intl/intl.dart' as intl;

import 'app_localizations_cs.dart';
import 'app_localizations_en.dart';
import 'app_localizations_sk.dart';

// ignore_for_file: type=lint

/// Callers can lookup localized strings with an instance of AppLocalizations
/// returned by `AppLocalizations.of(context)`.
///
/// Applications need to include `AppLocalizations.delegate()` in their app's
/// `localizationDelegates` list, and the locales they support in the app's
/// `supportedLocales` list. For example:
///
/// ```dart
/// import 'l10n/app_localizations.dart';
///
/// return MaterialApp(
///   localizationsDelegates: AppLocalizations.localizationsDelegates,
///   supportedLocales: AppLocalizations.supportedLocales,
///   home: MyApplicationHome(),
/// );
/// ```
///
/// ## Update pubspec.yaml
///
/// Please make sure to update your pubspec.yaml to include the following
/// packages:
///
/// ```yaml
/// dependencies:
///   # Internationalization support.
///   flutter_localizations:
///     sdk: flutter
///   intl: any # Use the pinned version from flutter_localizations
///
///   # Rest of dependencies
/// ```
///
/// ## iOS Applications
///
/// iOS applications define key application metadata, including supported
/// locales, in an Info.plist file that is built into the application bundle.
/// To configure the locales supported by your app, you’ll need to edit this
/// file.
///
/// First, open your project’s ios/Runner.xcworkspace Xcode workspace file.
/// Then, in the Project Navigator, open the Info.plist file under the Runner
/// project’s Runner folder.
///
/// Next, select the Information Property List item, select Add Item from the
/// Editor menu, then select Localizations from the pop-up menu.
///
/// Select and expand the newly-created Localizations item then, for each
/// locale your application supports, add a new item and select the locale
/// you wish to add from the pop-up menu in the Value field. This list should
/// be consistent with the languages listed in the AppLocalizations.supportedLocales
/// property.
abstract class AppLocalizations {
  AppLocalizations(String locale)
      : localeName = intl.Intl.canonicalizedLocale(locale.toString());

  final String localeName;

  static AppLocalizations? of(BuildContext context) {
    return Localizations.of<AppLocalizations>(context, AppLocalizations);
  }

  static const LocalizationsDelegate<AppLocalizations> delegate =
      _AppLocalizationsDelegate();

  /// A list of this localizations delegate along with the default localizations
  /// delegates.
  ///
  /// Returns a list of localizations delegates containing this delegate along with
  /// GlobalMaterialLocalizations.delegate, GlobalCupertinoLocalizations.delegate,
  /// and GlobalWidgetsLocalizations.delegate.
  ///
  /// Additional delegates can be added by appending to this list in
  /// MaterialApp. This list does not have to be used at all if a custom list
  /// of delegates is preferred or required.
  static const List<LocalizationsDelegate<dynamic>> localizationsDelegates =
      <LocalizationsDelegate<dynamic>>[
    delegate,
    GlobalMaterialLocalizations.delegate,
    GlobalCupertinoLocalizations.delegate,
    GlobalWidgetsLocalizations.delegate,
  ];

  /// A list of this localizations delegate's supported locales.
  static const List<Locale> supportedLocales = <Locale>[
    Locale('cs'),
    Locale('en'),
    Locale('sk')
  ];

  /// No description provided for @appTitle.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite'**
  String get appTitle;

  /// No description provided for @dashboardTitle.
  ///
  /// In en, this message translates to:
  /// **'Dashboard'**
  String get dashboardTitle;

  /// No description provided for @loginTitle.
  ///
  /// In en, this message translates to:
  /// **'Login'**
  String get loginTitle;

  /// No description provided for @settingsTitle.
  ///
  /// In en, this message translates to:
  /// **'Settings'**
  String get settingsTitle;

  /// No description provided for @email.
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get email;

  /// No description provided for @password.
  ///
  /// In en, this message translates to:
  /// **'Password'**
  String get password;

  /// No description provided for @loginButton.
  ///
  /// In en, this message translates to:
  /// **'Log in'**
  String get loginButton;

  /// No description provided for @wizardV2Disclaimer.
  ///
  /// In en, this message translates to:
  /// **'⚕️ GlucoBite is a helper, not a doctor. Your diabetologist decides about treatment.'**
  String get wizardV2Disclaimer;

  /// No description provided for @wizardV2WelcomeTitle.
  ///
  /// In en, this message translates to:
  /// **'Welcome to GlucoBite'**
  String get wizardV2WelcomeTitle;

  /// No description provided for @wizardV2WelcomeHow.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite collects glucose from your CGM, insulin from your pen and meals — it computes time in range (TIR), insulin on board (IOB) and trends, and alerts you to lows and highs, even in the background and at night.'**
  String get wizardV2WelcomeHow;

  /// No description provided for @wizardV2WelcomeDont1.
  ///
  /// In en, this message translates to:
  /// **'Does not replace a doctor or a glucometer'**
  String get wizardV2WelcomeDont1;

  /// No description provided for @wizardV2WelcomeDont2.
  ///
  /// In en, this message translates to:
  /// **'Does not dose insulin — numbers are indicative, change treatment only with your doctor'**
  String get wizardV2WelcomeDont2;

  /// No description provided for @wizardV2WelcomeIntro.
  ///
  /// In en, this message translates to:
  /// **'We\'ll go through the setup together now. You can change anything later in the Menu.'**
  String get wizardV2WelcomeIntro;

  /// No description provided for @wizardV2CgmTitle.
  ///
  /// In en, this message translates to:
  /// **'Where do you get glucose from?'**
  String get wizardV2CgmTitle;

  /// No description provided for @wizardV2CgmHow.
  ///
  /// In en, this message translates to:
  /// **'A CGM (sensor) measures glucose automatically all the time. Without it the app works with manual entry, but you lose alarms and time in range (TIR).'**
  String get wizardV2CgmHow;

  /// No description provided for @wizardV2CgmLibreSub.
  ///
  /// In en, this message translates to:
  /// **'Libre via LibreLinkUp (needs internet)'**
  String get wizardV2CgmLibreSub;

  /// No description provided for @wizardV2CgmNone.
  ///
  /// In en, this message translates to:
  /// **'I don\'t have one yet / set up later'**
  String get wizardV2CgmNone;

  /// No description provided for @wizardV2CgmNoneSub.
  ///
  /// In en, this message translates to:
  /// **'You can add it anytime in Menu → Sensor'**
  String get wizardV2CgmNoneSub;

  /// No description provided for @wizardV2CgmConnectTitle.
  ///
  /// In en, this message translates to:
  /// **'Connect your sensor'**
  String get wizardV2CgmConnectTitle;

  /// No description provided for @wizardV2CgmConnectHow.
  ///
  /// In en, this message translates to:
  /// **'Libre via LibreLinkUp (needs internet): glucose arrives from the LibreLinkUp cloud. Without internet no new data arrives — so keep the main alarms switched on in your sensor\'s app.'**
  String get wizardV2CgmConnectHow;

  /// No description provided for @wizardV2CgmConnectWarn.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp needs a DIFFERENT e-mail than your main Libre account (tip: you+libre@gmail.com)'**
  String get wizardV2CgmConnectWarn;

  /// No description provided for @wizardV2CgmConnectLogin.
  ///
  /// In en, this message translates to:
  /// **'Sign in to LibreLinkUp'**
  String get wizardV2CgmConnectLogin;

  /// No description provided for @wizardV2CgmConnectDone.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp connected ✓'**
  String get wizardV2CgmConnectDone;

  /// No description provided for @wizardV2CgmConnectFailed.
  ///
  /// In en, this message translates to:
  /// **'Sign-in failed. Check your e-mail and password.'**
  String get wizardV2CgmConnectFailed;

  /// No description provided for @wizardV2CgmConnectSkip.
  ///
  /// In en, this message translates to:
  /// **'Once you have a sensor, connect it in Menu → Sensor. You can continue for now.'**
  String get wizardV2CgmConnectSkip;

  /// No description provided for @wizardV2CgmDexcomSub.
  ///
  /// In en, this message translates to:
  /// **'Via Dexcom Share (cloud) — Dexcom ONE / ONE+ / G6 / G7'**
  String get wizardV2CgmDexcomSub;

  /// No description provided for @wizardV2CgmDexcomHow.
  ///
  /// In en, this message translates to:
  /// **'You connect Dexcom right here — via Dexcom Share. The tile below also tells you what you need set up in the Dexcom app.'**
  String get wizardV2CgmDexcomHow;

  /// No description provided for @wizardV2BatteryWarn.
  ///
  /// In en, this message translates to:
  /// **'Without a battery optimization exception the system will sleep the app and you\'ll miss night hypo alarms'**
  String get wizardV2BatteryWarn;

  /// No description provided for @wizardV2BatteryAllow.
  ///
  /// In en, this message translates to:
  /// **'Allow background running'**
  String get wizardV2BatteryAllow;

  /// No description provided for @wizardV2BatteryGranted.
  ///
  /// In en, this message translates to:
  /// **'Background running is allowed ✓'**
  String get wizardV2BatteryGranted;

  /// No description provided for @wizardV2BatteryTipsTitle.
  ///
  /// In en, this message translates to:
  /// **'Tips for specific phones'**
  String get wizardV2BatteryTipsTitle;

  /// No description provided for @wizardV2TargetTitle.
  ///
  /// In en, this message translates to:
  /// **'Target glucose range'**
  String get wizardV2TargetTitle;

  /// No description provided for @wizardV2TargetHow.
  ///
  /// In en, this message translates to:
  /// **'The target is the range you want to be in as much as possible (TIR). Low/high glucose alerts are derived from it. Recommended: 3.9–10.0 mmol/L.'**
  String get wizardV2TargetHow;

  /// No description provided for @wizardV2TargetUnit.
  ///
  /// In en, this message translates to:
  /// **'Unit'**
  String get wizardV2TargetUnit;

  /// No description provided for @wizardV2TargetLow.
  ///
  /// In en, this message translates to:
  /// **'Lower bound (target)'**
  String get wizardV2TargetLow;

  /// No description provided for @wizardV2TargetHigh.
  ///
  /// In en, this message translates to:
  /// **'Upper bound (target)'**
  String get wizardV2TargetHigh;

  /// No description provided for @wizardV2TargetWarn.
  ///
  /// In en, this message translates to:
  /// **'Don\'t turn off the hypo alarm. Always confirm thresholds with your doctor.'**
  String get wizardV2TargetWarn;

  /// No description provided for @wizardV2ThresholdsTitle.
  ///
  /// In en, this message translates to:
  /// **'Trend thresholds'**
  String get wizardV2ThresholdsTitle;

  /// No description provided for @wizardV2ThresholdsWarn.
  ///
  /// In en, this message translates to:
  /// **'Trend thresholds are an early warning, not a replacement for the low/high alarm.'**
  String get wizardV2ThresholdsWarn;

  /// No description provided for @wizardV2PenHow.
  ///
  /// In en, this message translates to:
  /// **'With NovoPen 6 the app reads your dose over NFC — just tap the pen after injecting. Without a pen you log doses manually. Detailed setup (cartridge, needle change, long-acting insulin) is in Menu → Insulin Pens.'**
  String get wizardV2PenHow;

  /// No description provided for @wizardV2ProfileTitle.
  ///
  /// In en, this message translates to:
  /// **'Your profile'**
  String get wizardV2ProfileTitle;

  /// No description provided for @wizardV2ProfileHow.
  ///
  /// In en, this message translates to:
  /// **'Weight, height and diagnosis date make the report more accurate. ICR and ISF are values from your diabetologist — without ICR the app cannot calculate a meal dose. You can add everything later in Menu → Patient profile.'**
  String get wizardV2ProfileHow;

  /// No description provided for @wizardV2ProfileWeight.
  ///
  /// In en, this message translates to:
  /// **'Weight (kg)'**
  String get wizardV2ProfileWeight;

  /// No description provided for @wizardV2ProfileHeight.
  ///
  /// In en, this message translates to:
  /// **'Height (cm)'**
  String get wizardV2ProfileHeight;

  /// No description provided for @wizardV2ProfileOnset.
  ///
  /// In en, this message translates to:
  /// **'T1D diagnosis date'**
  String get wizardV2ProfileOnset;

  /// No description provided for @wizardV2ProfileIsfSection.
  ///
  /// In en, this message translates to:
  /// **'ISF — insulin sensitivity'**
  String get wizardV2ProfileIsfSection;

  /// No description provided for @wizardV2ProfileIsf.
  ///
  /// In en, this message translates to:
  /// **'Manual ISF (mmol/L per 1 U)'**
  String get wizardV2ProfileIsf;

  /// No description provided for @wizardV2ProfileOptional.
  ///
  /// In en, this message translates to:
  /// **'All optional — you can fill this later in Menu → Patient profile.'**
  String get wizardV2ProfileOptional;

  /// No description provided for @wizardV2SummaryTitle.
  ///
  /// In en, this message translates to:
  /// **'Summary'**
  String get wizardV2SummaryTitle;

  /// No description provided for @wizardV2SummaryHow.
  ///
  /// In en, this message translates to:
  /// **'Review your setup. Tap Done to finish onboarding — you can change everything later in the Menu.'**
  String get wizardV2SummaryHow;

  /// No description provided for @wizardV2SummaryTarget.
  ///
  /// In en, this message translates to:
  /// **'Target range'**
  String get wizardV2SummaryTarget;

  /// No description provided for @wizardV2SummaryThresholds.
  ///
  /// In en, this message translates to:
  /// **'Trend thresholds (rise / fall)'**
  String get wizardV2SummaryThresholds;

  /// No description provided for @wizardV2SummaryPen.
  ///
  /// In en, this message translates to:
  /// **'Pen'**
  String get wizardV2SummaryPen;

  /// No description provided for @wizardV2SummaryManual.
  ///
  /// In en, this message translates to:
  /// **'manual entry'**
  String get wizardV2SummaryManual;

  /// No description provided for @wizardV2ApptTitle.
  ///
  /// In en, this message translates to:
  /// **'Doctor appointment'**
  String get wizardV2ApptTitle;

  /// No description provided for @wizardV2ApptHow.
  ///
  /// In en, this message translates to:
  /// **'Set your next appointment and the app reminds you 14 and 2 days ahead. Optional — you can add it later in Menu → Patient profile.'**
  String get wizardV2ApptHow;

  /// No description provided for @wizardV2ApptNone.
  ///
  /// In en, this message translates to:
  /// **'No appointment set'**
  String get wizardV2ApptNone;

  /// No description provided for @wizardV2ApptReminders.
  ///
  /// In en, this message translates to:
  /// **'We\'ll remind you 14 and 2 days ahead'**
  String get wizardV2ApptReminders;

  /// No description provided for @wizardV2ApptPick.
  ///
  /// In en, this message translates to:
  /// **'Pick date'**
  String get wizardV2ApptPick;

  /// No description provided for @wizardV2ApptChange.
  ///
  /// In en, this message translates to:
  /// **'Change date'**
  String get wizardV2ApptChange;

  /// No description provided for @wizardV2ApptClear.
  ///
  /// In en, this message translates to:
  /// **'Clear appointment'**
  String get wizardV2ApptClear;

  /// No description provided for @wizardV2SuppliesTitle.
  ///
  /// In en, this message translates to:
  /// **'Supplies'**
  String get wizardV2SuppliesTitle;

  /// No description provided for @wizardV2SuppliesHow.
  ///
  /// In en, this message translates to:
  /// **'Enter how many sensors and insulin units you have in stock. The app tracks usage and warns you in time to reorder. Optional — you can add it in Menu → Supplies too.'**
  String get wizardV2SuppliesHow;

  /// No description provided for @wizardV2SuppliesEmpty.
  ///
  /// In en, this message translates to:
  /// **'No supplies yet.'**
  String get wizardV2SuppliesEmpty;

  /// No description provided for @wizardV2SuppliesAddSensor.
  ///
  /// In en, this message translates to:
  /// **'Sensors'**
  String get wizardV2SuppliesAddSensor;

  /// No description provided for @wizardV2SuppliesSensor.
  ///
  /// In en, this message translates to:
  /// **'Sensor'**
  String get wizardV2SuppliesSensor;

  /// No description provided for @wizardV2SuppliesInsulin.
  ///
  /// In en, this message translates to:
  /// **'Insulin'**
  String get wizardV2SuppliesInsulin;

  /// No description provided for @wizardV2BatteryTips.
  ///
  /// In en, this message translates to:
  /// **'Xiaomi / Redmi / POCO (MIUI, HyperOS): turn on Autostart and set Battery to \"No restrictions\". Samsung: turn off \"Put unused apps to sleep\" and don\'t add GlucoBite to sleeping apps. Huawei / Honor: App launch → manage manually, turn everything on. Oppo / Realme / OnePlus: allow Autostart and background activity, lock GlucoBite in recent apps. Vivo: allow Autostart and high background power use. Names differ by system version — exact steps for your phone: dontkillmyapp.com.'**
  String get wizardV2BatteryTips;

  /// No description provided for @wizardV2CgmLiveWaiting.
  ///
  /// In en, this message translates to:
  /// **'Waiting for the first reading from your sensor… It usually arrives within five minutes of connecting.'**
  String get wizardV2CgmLiveWaiting;

  /// No description provided for @wizardV2CgmLiveSeen.
  ///
  /// In en, this message translates to:
  /// **'✅ We can see you: {value} {unit}'**
  String wizardV2CgmLiveSeen(String value, String unit);

  /// No description provided for @wizardV2CgmLiveAt.
  ///
  /// In en, this message translates to:
  /// **'measured at {time}'**
  String wizardV2CgmLiveAt(String time);

  /// No description provided for @wizardV2CgmConnectMissing.
  ///
  /// In en, this message translates to:
  /// **'Please fill in both e-mail and password — sign-in needs them.'**
  String get wizardV2CgmConnectMissing;

  /// No description provided for @wizardV2PermTitle.
  ///
  /// In en, this message translates to:
  /// **'So the app can wake you at night'**
  String get wizardV2PermTitle;

  /// No description provided for @wizardV2PermHow.
  ///
  /// In en, this message translates to:
  /// **'An alarm can only sound if the app is allowed to send notifications and Android lets it run in the background. Please allow both.'**
  String get wizardV2PermHow;

  /// No description provided for @wizardV2PermNotifLabel.
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get wizardV2PermNotifLabel;

  /// No description provided for @wizardV2PermNotifGranted.
  ///
  /// In en, this message translates to:
  /// **'Allowed — alerts will reach you'**
  String get wizardV2PermNotifGranted;

  /// No description provided for @wizardV2PermNotifMissing.
  ///
  /// In en, this message translates to:
  /// **'Not allowed — no alert will reach you'**
  String get wizardV2PermNotifMissing;

  /// No description provided for @wizardV2PermNotifAllow.
  ///
  /// In en, this message translates to:
  /// **'Allow notifications'**
  String get wizardV2PermNotifAllow;

  /// No description provided for @wizardV2PermBatteryLabel.
  ///
  /// In en, this message translates to:
  /// **'Background running (battery)'**
  String get wizardV2PermBatteryLabel;

  /// No description provided for @wizardV2PermUnknown.
  ///
  /// In en, this message translates to:
  /// **'Could not determine the status'**
  String get wizardV2PermUnknown;

  /// No description provided for @wizardV2PermOptional.
  ///
  /// In en, this message translates to:
  /// **'You can continue without allowing this. We will remind you at the end of the wizard.'**
  String get wizardV2PermOptional;

  /// No description provided for @wizardV2DndTitle.
  ///
  /// In en, this message translates to:
  /// **'So Do Not Disturb cannot silence you'**
  String get wizardV2DndTitle;

  /// No description provided for @wizardV2DndHow.
  ///
  /// In en, this message translates to:
  /// **'When your phone has Do Not Disturb on (or a night or sleep mode), it also mutes the low glucose alarm. The app can push that one alarm through — but your phone has to allow it once.'**
  String get wizardV2DndHow;

  /// No description provided for @wizardV2DndLabel.
  ///
  /// In en, this message translates to:
  /// **'Night alarm even in Do Not Disturb'**
  String get wizardV2DndLabel;

  /// No description provided for @wizardV2DndGranted.
  ///
  /// In en, this message translates to:
  /// **'Allowed — a low glucose alarm will wake you even in Do Not Disturb'**
  String get wizardV2DndGranted;

  /// No description provided for @wizardV2DndMissing.
  ///
  /// In en, this message translates to:
  /// **'Not allowed yet — with Do Not Disturb on, your phone will not wake you at night'**
  String get wizardV2DndMissing;

  /// No description provided for @wizardV2DndAllow.
  ///
  /// In en, this message translates to:
  /// **'Open phone settings'**
  String get wizardV2DndAllow;

  /// No description provided for @wizardV2DndOff.
  ///
  /// In en, this message translates to:
  /// **'This is switched off — with Do Not Disturb on, a low glucose alarm will not wake you at night'**
  String get wizardV2DndOff;

  /// No description provided for @wizardV2DndEnable.
  ///
  /// In en, this message translates to:
  /// **'Switch on'**
  String get wizardV2DndEnable;

  /// No description provided for @wizardV2DndStepsTitle.
  ///
  /// In en, this message translates to:
  /// **'What you will see in the phone settings'**
  String get wizardV2DndStepsTitle;

  /// No description provided for @wizardV2DndSteps.
  ///
  /// In en, this message translates to:
  /// **'1. The system list “Do Not Disturb access” opens. 2. Find GlucoBite in it. 3. Switch it on. 4. Tap Back — the app checks the result itself and tells you how it went.'**
  String get wizardV2DndSteps;

  /// No description provided for @wizardV2DndNoScreen.
  ///
  /// In en, this message translates to:
  /// **'This phone cannot open that screen on its own. Find it by hand: phone Settings → Notifications → Do Not Disturb access → GlucoBite.'**
  String get wizardV2DndNoScreen;

  /// No description provided for @wizardV2DndOnlyLow.
  ///
  /// In en, this message translates to:
  /// **'Only a low glucose alarm gets through Do Not Disturb. High glucose and reminders will not wake you at night.'**
  String get wizardV2DndOnlyLow;

  /// No description provided for @wizardV2DndTimingWarn.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Best do it now. The app prepares the night alarm only once it has this permission — granting it later may require restarting the app.'**
  String get wizardV2DndTimingWarn;

  /// No description provided for @wizardV2TargetAlarmNote.
  ///
  /// In en, this message translates to:
  /// **'This range also sets your alarms: the app alerts you when you drop below the lower bound or rise above the upper one. The narrower the range, the more alarms.'**
  String get wizardV2TargetAlarmNote;

  /// No description provided for @wizardV2ProfileSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved'**
  String get wizardV2ProfileSaved;

  /// No description provided for @wizardV2ProfileSaving.
  ///
  /// In en, this message translates to:
  /// **'Saving…'**
  String get wizardV2ProfileSaving;

  /// No description provided for @wizardV2ProfileSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not save. Please check your connection.'**
  String get wizardV2ProfileSaveFailed;

  /// No description provided for @wizardV2ProfileRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get wizardV2ProfileRetry;

  /// No description provided for @wizardV2SummaryChecklist.
  ///
  /// In en, this message translates to:
  /// **'What is done'**
  String get wizardV2SummaryChecklist;

  /// No description provided for @wizardV2SummaryFix.
  ///
  /// In en, this message translates to:
  /// **'Finish it'**
  String get wizardV2SummaryFix;

  /// No description provided for @wizardV2SummaryCgmOk.
  ///
  /// In en, this message translates to:
  /// **'{sensor} — connected, data is arriving'**
  String wizardV2SummaryCgmOk(String sensor);

  /// No description provided for @wizardV2SummaryCgmChosenOnly.
  ///
  /// In en, this message translates to:
  /// **'{sensor} — only selected, the connection does not work yet'**
  String wizardV2SummaryCgmChosenOnly(String sensor);

  /// No description provided for @wizardV2SummaryCgmNone.
  ///
  /// In en, this message translates to:
  /// **'No sensor — you will enter glucose manually'**
  String get wizardV2SummaryCgmNone;

  /// No description provided for @wizardV2SummaryNotifOk.
  ///
  /// In en, this message translates to:
  /// **'Notifications are allowed'**
  String get wizardV2SummaryNotifOk;

  /// No description provided for @wizardV2SummaryNotifMissing.
  ///
  /// In en, this message translates to:
  /// **'Notifications are not allowed — no alert will reach you'**
  String get wizardV2SummaryNotifMissing;

  /// No description provided for @wizardV2SummaryBatteryOk.
  ///
  /// In en, this message translates to:
  /// **'Background running is allowed'**
  String get wizardV2SummaryBatteryOk;

  /// No description provided for @wizardV2SummaryBatteryMissing.
  ///
  /// In en, this message translates to:
  /// **'Background running is not allowed — the system will sleep the app at night'**
  String get wizardV2SummaryBatteryMissing;

  /// No description provided for @wizardV2SummaryUnknown.
  ///
  /// In en, this message translates to:
  /// **'Could not determine the status'**
  String get wizardV2SummaryUnknown;

  /// No description provided for @wizardV2SummaryIcrOk.
  ///
  /// In en, this message translates to:
  /// **'Dose calculator: ICR is filled in'**
  String get wizardV2SummaryIcrOk;

  /// No description provided for @wizardV2SummaryIcrMissing.
  ///
  /// In en, this message translates to:
  /// **'ICR is missing — the app cannot calculate a meal dose'**
  String get wizardV2SummaryIcrMissing;

  /// No description provided for @wizardV2SummaryDndOk.
  ///
  /// In en, this message translates to:
  /// **'Do Not Disturb: the night low glucose alarm will wake you'**
  String get wizardV2SummaryDndOk;

  /// No description provided for @wizardV2SummaryDndMissing.
  ///
  /// In en, this message translates to:
  /// **'Do Not Disturb will silence the night low glucose alarm'**
  String get wizardV2SummaryDndMissing;

  /// No description provided for @wizardV2SummaryWarnHint.
  ///
  /// In en, this message translates to:
  /// **'Items with a warning sign can be finished now with “Finish it”, or later in the Menu.'**
  String get wizardV2SummaryWarnHint;

  /// No description provided for @wizardV2SummarySettings.
  ///
  /// In en, this message translates to:
  /// **'Your settings'**
  String get wizardV2SummarySettings;

  /// No description provided for @wizardV2BackBlocked.
  ///
  /// In en, this message translates to:
  /// **'Please finish the setup, it is only a few steps. The Done button at the end takes you into the app.'**
  String get wizardV2BackBlocked;

  /// No description provided for @wizardV2StepCounter.
  ///
  /// In en, this message translates to:
  /// **'Step {current} of {total}'**
  String wizardV2StepCounter(int current, int total);

  /// No description provided for @wizardV2FinishEarly.
  ///
  /// In en, this message translates to:
  /// **'Finish now'**
  String get wizardV2FinishEarly;

  /// No description provided for @wizardV2FinishEarlyHint.
  ///
  /// In en, this message translates to:
  /// **'The remaining steps are optional — you can complete them anytime in the Menu.'**
  String get wizardV2FinishEarlyHint;

  /// No description provided for @wizardV2LanguageHow.
  ///
  /// In en, this message translates to:
  /// **'App language. You can change it anytime in Settings.'**
  String get wizardV2LanguageHow;

  /// No description provided for @wizardV2ThresholdsUnitHint.
  ///
  /// In en, this message translates to:
  /// **'Thresholds use the same unit you picked for the target range.'**
  String get wizardV2ThresholdsUnitHint;

  /// No description provided for @wizardV2ProfileFirstName.
  ///
  /// In en, this message translates to:
  /// **'First name'**
  String get wizardV2ProfileFirstName;

  /// No description provided for @wizardV2ProfileLastName.
  ///
  /// In en, this message translates to:
  /// **'Last name'**
  String get wizardV2ProfileLastName;

  /// No description provided for @wizardV2ProfileNameHow.
  ///
  /// In en, this message translates to:
  /// **'Your name is only used in the report for your doctor. Optional.'**
  String get wizardV2ProfileNameHow;

  /// No description provided for @wizardV2ProfileIcrSection.
  ///
  /// In en, this message translates to:
  /// **'ICR — insulin-to-carb ratio'**
  String get wizardV2ProfileIcrSection;

  /// No description provided for @wizardV2ProfileIcr.
  ///
  /// In en, this message translates to:
  /// **'ICR manually (g of carbs per 1 U)'**
  String get wizardV2ProfileIcr;

  /// No description provided for @wizardV2ProfileValueHave.
  ///
  /// In en, this message translates to:
  /// **'I have the value from my doctor — I will enter it'**
  String get wizardV2ProfileValueHave;

  /// No description provided for @wizardV2ProfileValueNotNow.
  ///
  /// In en, this message translates to:
  /// **'I do not have it right now'**
  String get wizardV2ProfileValueNotNow;

  /// No description provided for @wizardV2ProfileIcrAck.
  ///
  /// In en, this message translates to:
  /// **'I understand the app will not calculate a meal dose for me.'**
  String get wizardV2ProfileIcrAck;

  /// No description provided for @wizardV2ProfileIcrGateChoose.
  ///
  /// In en, this message translates to:
  /// **'No option is selected for ICR. Pick one — either enter the value, or confirm you do not have it yet.'**
  String get wizardV2ProfileIcrGateChoose;

  /// No description provided for @wizardV2ProfileIcrGateValue.
  ///
  /// In en, this message translates to:
  /// **'Please enter the ICR value, or pick the option that you do not have it right now.'**
  String get wizardV2ProfileIcrGateValue;

  /// No description provided for @wizardV2ProfileIcrGateAck.
  ///
  /// In en, this message translates to:
  /// **'Please tick the confirmation that you understand what this means.'**
  String get wizardV2ProfileIcrGateAck;

  /// No description provided for @wizardV2ProfileIcrChoose.
  ///
  /// In en, this message translates to:
  /// **'Pick one of the options. Until you enter ICR, the app will not calculate a meal dose.'**
  String get wizardV2ProfileIcrChoose;

  /// No description provided for @wizardV2ProfileIcrNoValue.
  ///
  /// In en, this message translates to:
  /// **'Understood. Until you add ICR, the app will NOT calculate a meal dose — you can still log the meal and enter the dose yourself. We never substitute a default value; someone else\'s ICR is worse than none. Add it any time in Menu → Patient profile.'**
  String get wizardV2ProfileIcrNoValue;

  /// No description provided for @wizardV2ProfileIsfChoose.
  ///
  /// In en, this message translates to:
  /// **'Pick one of the options. Without ISF the app will not add a correction for your current glucose.'**
  String get wizardV2ProfileIsfChoose;

  /// No description provided for @wizardV2ProfileIsfNoValue.
  ///
  /// In en, this message translates to:
  /// **'Understood. Without ISF the app will not add a correction for your current glucose; the meal dose is still calculated. Add it any time in Menu → Patient profile.'**
  String get wizardV2ProfileIsfNoValue;

  /// No description provided for @wizardV2ProfileIsfHelpTitle.
  ///
  /// In en, this message translates to:
  /// **'What is ISF?'**
  String get wizardV2ProfileIsfHelpTitle;

  /// No description provided for @wizardV2ProfileIsfHelpBody.
  ///
  /// In en, this message translates to:
  /// **'ISF (insulin sensitivity factor) says how much your glucose drops after 1 unit of insulin. Your diabetologist has the value. The automatic estimate (rule of 100 / TDD) needs several weeks of your records — at the start the app has nothing to compute it from.'**
  String get wizardV2ProfileIsfHelpBody;

  /// No description provided for @wizardV2ProfileIcrHelpTitle.
  ///
  /// In en, this message translates to:
  /// **'What is ICR?'**
  String get wizardV2ProfileIcrHelpTitle;

  /// No description provided for @wizardV2ProfileIcrHelpBody.
  ///
  /// In en, this message translates to:
  /// **'ICR (insulin-to-carb ratio) says how many grams of carbs are covered by 1 unit of insulin. Without it the app has nothing to compute a meal dose from. Your diabetologist has the value. The automatic estimate (rule of 500 / TDD) needs several weeks of your records — at the start it will not calculate a meal dose at all. Typical values are 8 to 15 g per unit, but copy your own; do not guess.'**
  String get wizardV2ProfileIcrHelpBody;

  /// No description provided for @wizardV2RescueTitle.
  ///
  /// In en, this message translates to:
  /// **'How you treat hypoglycaemia'**
  String get wizardV2RescueTitle;

  /// No description provided for @wizardV2RescueHow.
  ///
  /// In en, this message translates to:
  /// **'Pick what you carry for a low. During treatment two taps are then enough and the app records how many grams you ate.'**
  String get wizardV2RescueHow;

  /// No description provided for @wizardV2RescueWarn.
  ///
  /// In en, this message translates to:
  /// **'Carbs from hypo treatment NEVER enter the suggested dose — they are only recorded.'**
  String get wizardV2RescueWarn;

  /// No description provided for @wizardV2RescueOptional.
  ///
  /// In en, this message translates to:
  /// **'Optional — you can add items later in Menu → What I treat hypoglycaemia with.'**
  String get wizardV2RescueOptional;

  /// No description provided for @wizardV2RescueUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Suggestions could not be loaded right now. You can add items anytime in Menu → What I treat hypoglycaemia with.'**
  String get wizardV2RescueUnavailable;

  /// No description provided for @wizardV2SensorLifeTitle.
  ///
  /// In en, this message translates to:
  /// **'Sensor lifetime'**
  String get wizardV2SensorLifeTitle;

  /// No description provided for @wizardV2SensorLifeHow.
  ///
  /// In en, this message translates to:
  /// **'Confirm when you applied the sensor and how long it lasts. The app then shows a countdown and reminds you to replace it in time.'**
  String get wizardV2SensorLifeHow;

  /// No description provided for @wizardV2SensorLifeStart.
  ///
  /// In en, this message translates to:
  /// **'Applied'**
  String get wizardV2SensorLifeStart;

  /// No description provided for @wizardV2SensorLifeDays.
  ///
  /// In en, this message translates to:
  /// **'Lifetime (days)'**
  String get wizardV2SensorLifeDays;

  /// No description provided for @wizardV2SensorLifeSave.
  ///
  /// In en, this message translates to:
  /// **'Record sensor'**
  String get wizardV2SensorLifeSave;

  /// No description provided for @wizardV2SensorLifeSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved — the countdown is running.'**
  String get wizardV2SensorLifeSaved;

  /// No description provided for @wizardV2SensorLifeExisting.
  ///
  /// In en, this message translates to:
  /// **'The sensor is already recorded and the countdown is running. No need to enter it again.'**
  String get wizardV2SensorLifeExisting;

  /// No description provided for @wizardV2SensorLifeOptional.
  ///
  /// In en, this message translates to:
  /// **'Optional — you can enter it later on the sensor card.'**
  String get wizardV2SensorLifeOptional;

  /// No description provided for @wizardV2SensorLifeFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not save. Please try again.'**
  String get wizardV2SensorLifeFailed;

  /// No description provided for @wizardV2PenSubtypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Which rapid insulin is in your pen?'**
  String get wizardV2PenSubtypeLabel;

  /// No description provided for @wizardV2PenSubtypeHow.
  ///
  /// In en, this message translates to:
  /// **'Fiasp acts faster than NovoRapid. The app uses the type to compute how much insulin is still active in your body (IOB).'**
  String get wizardV2PenSubtypeHow;

  /// No description provided for @wizardV2PenSubtypeUnset.
  ///
  /// In en, this message translates to:
  /// **'Not set'**
  String get wizardV2PenSubtypeUnset;

  /// No description provided for @wizardV2NextTitle.
  ///
  /// In en, this message translates to:
  /// **'What now?'**
  String get wizardV2NextTitle;

  /// No description provided for @wizardV2NextHow.
  ///
  /// In en, this message translates to:
  /// **'All set. Here is what happens next.'**
  String get wizardV2NextHow;

  /// No description provided for @wizardV2Next1.
  ///
  /// In en, this message translates to:
  /// **'Your first sensor reading shows up on the dashboard within a few minutes.'**
  String get wizardV2Next1;

  /// No description provided for @wizardV2Next2.
  ///
  /// In en, this message translates to:
  /// **'Log your first meal — the app learns from it and counts the carbs for you.'**
  String get wizardV2Next2;

  /// No description provided for @wizardV2Next3.
  ///
  /// In en, this message translates to:
  /// **'Doses are read from the pen by holding it to the phone, or you enter them manually.'**
  String get wizardV2Next3;

  /// No description provided for @wizardV2Next4.
  ///
  /// In en, this message translates to:
  /// **'Anything from this wizard can be changed in the Menu, and the wizard can be run again.'**
  String get wizardV2Next4;

  /// No description provided for @registerTitle.
  ///
  /// In en, this message translates to:
  /// **'Create account'**
  String get registerTitle;

  /// No description provided for @registerDesc.
  ///
  /// In en, this message translates to:
  /// **'Enter your e-mail and password. After creating the account you\'ll sign in and go through the initial setup.'**
  String get registerDesc;

  /// No description provided for @registerButton.
  ///
  /// In en, this message translates to:
  /// **'Create account'**
  String get registerButton;

  /// No description provided for @registerLink.
  ///
  /// In en, this message translates to:
  /// **'No account? Sign up'**
  String get registerLink;

  /// No description provided for @registerHaveAccount.
  ///
  /// In en, this message translates to:
  /// **'I already have an account – sign in'**
  String get registerHaveAccount;

  /// No description provided for @registerSuccessTitle.
  ///
  /// In en, this message translates to:
  /// **'Your account is ready'**
  String get registerSuccessTitle;

  /// No description provided for @registerSuccessBody.
  ///
  /// In en, this message translates to:
  /// **'If the e-mail is new, the account was created. Please sign in now.'**
  String get registerSuccessBody;

  /// No description provided for @registerFailed.
  ///
  /// In en, this message translates to:
  /// **'Registration could not be completed. Please try again.'**
  String get registerFailed;

  /// No description provided for @registerUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Registration is not available yet.'**
  String get registerUnavailable;

  /// No description provided for @registerInvalidEmail.
  ///
  /// In en, this message translates to:
  /// **'Enter a valid e-mail.'**
  String get registerInvalidEmail;

  /// No description provided for @registerPasswordMinLength.
  ///
  /// In en, this message translates to:
  /// **'Password must be at least 8 characters.'**
  String get registerPasswordMinLength;

  /// No description provided for @registerPasswordHelper.
  ///
  /// In en, this message translates to:
  /// **'At least 8 characters. Common passwords (e.g. 12345678 or password1) are rejected by the server.'**
  String get registerPasswordHelper;

  /// No description provided for @passwordConfirm.
  ///
  /// In en, this message translates to:
  /// **'Confirm password'**
  String get passwordConfirm;

  /// No description provided for @registerInviteCodeLabel.
  ///
  /// In en, this message translates to:
  /// **'Invite code (study)'**
  String get registerInviteCodeLabel;

  /// No description provided for @registerInviteCodeHelper.
  ///
  /// In en, this message translates to:
  /// **'If you have an invite code for the study, enter it here.'**
  String get registerInviteCodeHelper;

  /// No description provided for @logoutButton.
  ///
  /// In en, this message translates to:
  /// **'Log out'**
  String get logoutButton;

  /// No description provided for @logoutConfirmTitle.
  ///
  /// In en, this message translates to:
  /// **'Log out?'**
  String get logoutConfirmTitle;

  /// No description provided for @logoutConfirmAlarms.
  ///
  /// In en, this message translates to:
  /// **'Low and high glucose alarms will stop. Until you log in again, the app will not alert you — not even at night.'**
  String get logoutConfirmAlarms;

  /// No description provided for @logoutConfirmListIntro.
  ///
  /// In en, this message translates to:
  /// **'What else happens:'**
  String get logoutConfirmListIntro;

  /// No description provided for @logoutConfirmBgOff.
  ///
  /// In en, this message translates to:
  /// **'Background CGM monitoring turns off. It turns back on after your next login.'**
  String get logoutConfirmBgOff;

  /// No description provided for @logoutConfirmPhotos.
  ///
  /// In en, this message translates to:
  /// **'Photos of meals in the catalogue are deleted from this phone. Those already uploaded to the server come back after you log in; a photo taken offline that has not been uploaded yet is lost.'**
  String get logoutConfirmPhotos;

  /// No description provided for @logoutConfirmDataStays.
  ///
  /// In en, this message translates to:
  /// **'Your records (glucose, doses, meals) stay on this phone.'**
  String get logoutConfirmDataStays;

  /// No description provided for @logoutConfirmCgmStays.
  ///
  /// In en, this message translates to:
  /// **'Your Libre / Dexcom connection stays saved, you will not have to set it up again.'**
  String get logoutConfirmCgmStays;

  /// No description provided for @logoutConfirmNeedsInternet.
  ///
  /// In en, this message translates to:
  /// **'You need an internet connection to log back in.'**
  String get logoutConfirmNeedsInternet;

  /// No description provided for @logoutConfirmOtherAccount.
  ///
  /// In en, this message translates to:
  /// **'If you then log in with a DIFFERENT account, the current account\'s local data is deleted from this phone.'**
  String get logoutConfirmOtherAccount;

  /// No description provided for @language.
  ///
  /// In en, this message translates to:
  /// **'Language'**
  String get language;

  /// No description provided for @darkMode.
  ///
  /// In en, this message translates to:
  /// **'Dark mode'**
  String get darkMode;

  /// No description provided for @lightMode.
  ///
  /// In en, this message translates to:
  /// **'Light mode'**
  String get lightMode;

  /// No description provided for @systemMode.
  ///
  /// In en, this message translates to:
  /// **'System'**
  String get systemMode;

  /// No description provided for @noData.
  ///
  /// In en, this message translates to:
  /// **'No data yet'**
  String get noData;

  /// No description provided for @fieldRequired.
  ///
  /// In en, this message translates to:
  /// **'This field is required'**
  String get fieldRequired;

  /// No description provided for @loginFailed.
  ///
  /// In en, this message translates to:
  /// **'Login failed. Please check your credentials.'**
  String get loginFailed;

  /// No description provided for @loginServerNedostupny.
  ///
  /// In en, this message translates to:
  /// **'The server is not responding. Check your internet connection and VPN (e.g. Tailscale) and try again. Your password is probably fine.'**
  String get loginServerNedostupny;

  /// No description provided for @quickAddTitle.
  ///
  /// In en, this message translates to:
  /// **'Add meal'**
  String get quickAddTitle;

  /// No description provided for @historyTitle.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get historyTitle;

  /// No description provided for @selectMeal.
  ///
  /// In en, this message translates to:
  /// **'Select meal'**
  String get selectMeal;

  /// No description provided for @portion.
  ///
  /// In en, this message translates to:
  /// **'Portion'**
  String get portion;

  /// No description provided for @time.
  ///
  /// In en, this message translates to:
  /// **'Time'**
  String get time;

  /// No description provided for @note.
  ///
  /// In en, this message translates to:
  /// **'Note'**
  String get note;

  /// No description provided for @noteOptional.
  ///
  /// In en, this message translates to:
  /// **'optional...'**
  String get noteOptional;

  /// No description provided for @save.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get save;

  /// No description provided for @saved.
  ///
  /// In en, this message translates to:
  /// **'Saved'**
  String get saved;

  /// No description provided for @allCategories.
  ///
  /// In en, this message translates to:
  /// **'All'**
  String get allCategories;

  /// No description provided for @favorites.
  ///
  /// In en, this message translates to:
  /// **'Favorites'**
  String get favorites;

  /// No description provided for @pendingSync.
  ///
  /// In en, this message translates to:
  /// **'{count} pending'**
  String pendingSync(int count);

  /// No description provided for @mealSaved.
  ///
  /// In en, this message translates to:
  /// **'Meal saved'**
  String get mealSaved;

  /// No description provided for @noMealsFound.
  ///
  /// In en, this message translates to:
  /// **'No meals found'**
  String get noMealsFound;

  /// No description provided for @searchMeals.
  ///
  /// In en, this message translates to:
  /// **'Search meals...'**
  String get searchMeals;

  /// No description provided for @noHistory.
  ///
  /// In en, this message translates to:
  /// **'No meal events yet'**
  String get noHistory;

  /// No description provided for @duplicateWarning.
  ///
  /// In en, this message translates to:
  /// **'This meal was already added recently'**
  String get duplicateWarning;

  /// No description provided for @syncing.
  ///
  /// In en, this message translates to:
  /// **'Syncing…'**
  String get syncing;

  /// No description provided for @lastSyncAgo.
  ///
  /// In en, this message translates to:
  /// **'Sync: {time} ago'**
  String lastSyncAgo(String time);

  /// No description provided for @lastSyncNever.
  ///
  /// In en, this message translates to:
  /// **'Not synced yet'**
  String get lastSyncNever;

  /// No description provided for @currentGlucose.
  ///
  /// In en, this message translates to:
  /// **'Current glucose'**
  String get currentGlucose;

  /// No description provided for @noCgmData.
  ///
  /// In en, this message translates to:
  /// **'No CGM data'**
  String get noCgmData;

  /// No description provided for @now.
  ///
  /// In en, this message translates to:
  /// **'Now'**
  String get now;

  /// No description provided for @tirInRange.
  ///
  /// In en, this message translates to:
  /// **'In range'**
  String get tirInRange;

  /// No description provided for @tirBelow.
  ///
  /// In en, this message translates to:
  /// **'Below'**
  String get tirBelow;

  /// No description provided for @tirAbove.
  ///
  /// In en, this message translates to:
  /// **'Above'**
  String get tirAbove;

  /// No description provided for @wizardWelcomeTitle.
  ///
  /// In en, this message translates to:
  /// **'Welcome to GlucoBite'**
  String get wizardWelcomeTitle;

  /// No description provided for @wizardWelcomeSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Let\'s set up the app in a few steps.'**
  String get wizardWelcomeSubtitle;

  /// No description provided for @wizardLanguageLabel.
  ///
  /// In en, this message translates to:
  /// **'Choose language'**
  String get wizardLanguageLabel;

  /// No description provided for @wizardBack.
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get wizardBack;

  /// No description provided for @wizardNext.
  ///
  /// In en, this message translates to:
  /// **'Next'**
  String get wizardNext;

  /// No description provided for @wizardSkip.
  ///
  /// In en, this message translates to:
  /// **'Skip'**
  String get wizardSkip;

  /// No description provided for @wizardFinish.
  ///
  /// In en, this message translates to:
  /// **'Finish'**
  String get wizardFinish;

  /// No description provided for @wizardGlucoseTitle.
  ///
  /// In en, this message translates to:
  /// **'Glucose targets'**
  String get wizardGlucoseTitle;

  /// No description provided for @wizardGlucoseSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Set your preferred units and target range.'**
  String get wizardGlucoseSubtitle;

  /// No description provided for @wizardUnitLabel.
  ///
  /// In en, this message translates to:
  /// **'Units'**
  String get wizardUnitLabel;

  /// No description provided for @wizardTargetLow.
  ///
  /// In en, this message translates to:
  /// **'Lower limit: {value} {unit}'**
  String wizardTargetLow(String value, String unit);

  /// No description provided for @wizardTargetHigh.
  ///
  /// In en, this message translates to:
  /// **'Upper limit: {value} {unit}'**
  String wizardTargetHigh(String value, String unit);

  /// No description provided for @wizardRangePreview.
  ///
  /// In en, this message translates to:
  /// **'Target range preview'**
  String get wizardRangePreview;

  /// No description provided for @wizardPenTitle.
  ///
  /// In en, this message translates to:
  /// **'Insulin pen'**
  String get wizardPenTitle;

  /// No description provided for @wizardPenSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Select your insulin pen type.'**
  String get wizardPenSubtitle;

  /// No description provided for @wizardSensorTitle.
  ///
  /// In en, this message translates to:
  /// **'CGM sensor'**
  String get wizardSensorTitle;

  /// No description provided for @wizardSensorSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Select your continuous glucose monitor.'**
  String get wizardSensorSubtitle;

  /// No description provided for @wizardSensorComingSoon.
  ///
  /// In en, this message translates to:
  /// **'Coming soon'**
  String get wizardSensorComingSoon;

  /// No description provided for @wizardSensorNone.
  ///
  /// In en, this message translates to:
  /// **'No sensor'**
  String get wizardSensorNone;

  /// No description provided for @wizardSensorNoneDesc.
  ///
  /// In en, this message translates to:
  /// **'Manual glucose entry'**
  String get wizardSensorNoneDesc;

  /// No description provided for @wizardDoneTitle.
  ///
  /// In en, this message translates to:
  /// **'All set!'**
  String get wizardDoneTitle;

  /// No description provided for @wizardDoneSubtitle.
  ///
  /// In en, this message translates to:
  /// **'You can change these settings anytime.'**
  String get wizardDoneSubtitle;

  /// No description provided for @settingsProfileSection.
  ///
  /// In en, this message translates to:
  /// **'Profile'**
  String get settingsProfileSection;

  /// No description provided for @settingsGlucoseSection.
  ///
  /// In en, this message translates to:
  /// **'Glucose'**
  String get settingsGlucoseSection;

  /// No description provided for @settingsPenConfigAdd.
  ///
  /// In en, this message translates to:
  /// **'Add pen'**
  String get settingsPenConfigAdd;

  /// No description provided for @settingsPenConfigName.
  ///
  /// In en, this message translates to:
  /// **'Name'**
  String get settingsPenConfigName;

  /// No description provided for @settingsPenConfigTypeRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid'**
  String get settingsPenConfigTypeRapid;

  /// No description provided for @settingsPenConfigTypeLong.
  ///
  /// In en, this message translates to:
  /// **'Long-acting'**
  String get settingsPenConfigTypeLong;

  /// No description provided for @settingsPenConfigDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get settingsPenConfigDelete;

  /// No description provided for @settingsPenConfigPenId.
  ///
  /// In en, this message translates to:
  /// **'Pen ID'**
  String get settingsPenConfigPenId;

  /// No description provided for @settingsPrivacySection.
  ///
  /// In en, this message translates to:
  /// **'Privacy'**
  String get settingsPrivacySection;

  /// No description provided for @settingsTheme.
  ///
  /// In en, this message translates to:
  /// **'Theme'**
  String get settingsTheme;

  /// No description provided for @settingsBiometricAuth.
  ///
  /// In en, this message translates to:
  /// **'Biometric login'**
  String get settingsBiometricAuth;

  /// No description provided for @settingsBiometricAuthDesc.
  ///
  /// In en, this message translates to:
  /// **'Use fingerprint or face to unlock'**
  String get settingsBiometricAuthDesc;

  /// No description provided for @settingsRerunWizard.
  ///
  /// In en, this message translates to:
  /// **'Re-run setup wizard'**
  String get settingsRerunWizard;

  /// No description provided for @debugTitle.
  ///
  /// In en, this message translates to:
  /// **'Developer'**
  String get debugTitle;

  /// No description provided for @debugAppInfo.
  ///
  /// In en, this message translates to:
  /// **'App info'**
  String get debugAppInfo;

  /// No description provided for @debugConfigFlags.
  ///
  /// In en, this message translates to:
  /// **'Config flags'**
  String get debugConfigFlags;

  /// No description provided for @debugSyncSection.
  ///
  /// In en, this message translates to:
  /// **'Sync'**
  String get debugSyncSection;

  /// No description provided for @debugPendingSync.
  ///
  /// In en, this message translates to:
  /// **'Pending sync items'**
  String get debugPendingSync;

  /// No description provided for @debugLastSync.
  ///
  /// In en, this message translates to:
  /// **'Last successful sync'**
  String get debugLastSync;

  /// No description provided for @debugSyncNow.
  ///
  /// In en, this message translates to:
  /// **'Sync Now'**
  String get debugSyncNow;

  /// No description provided for @debugLocalDb.
  ///
  /// In en, this message translates to:
  /// **'Local database'**
  String get debugLocalDb;

  /// No description provided for @forgotPasswordLink.
  ///
  /// In en, this message translates to:
  /// **'Forgot your password?'**
  String get forgotPasswordLink;

  /// No description provided for @forgotPasswordTitle.
  ///
  /// In en, this message translates to:
  /// **'Reset password'**
  String get forgotPasswordTitle;

  /// No description provided for @forgotPasswordDesc.
  ///
  /// In en, this message translates to:
  /// **'Enter your email address and we will send you a reset link.'**
  String get forgotPasswordDesc;

  /// No description provided for @forgotPasswordSend.
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get forgotPasswordSend;

  /// No description provided for @forgotPasswordSent.
  ///
  /// In en, this message translates to:
  /// **'If the email exists, a reset link has been sent.'**
  String get forgotPasswordSent;

  /// No description provided for @recentRecords.
  ///
  /// In en, this message translates to:
  /// **'Recent records'**
  String get recentRecords;

  /// No description provided for @insulinAddDose.
  ///
  /// In en, this message translates to:
  /// **'Add dose'**
  String get insulinAddDose;

  /// No description provided for @insulinAmount.
  ///
  /// In en, this message translates to:
  /// **'Amount'**
  String get insulinAmount;

  /// No description provided for @insulinType.
  ///
  /// In en, this message translates to:
  /// **'Type'**
  String get insulinType;

  /// No description provided for @insulinTypeRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid (bolus)'**
  String get insulinTypeRapid;

  /// No description provided for @insulinTypeLong.
  ///
  /// In en, this message translates to:
  /// **'Long (basal)'**
  String get insulinTypeLong;

  /// No description provided for @insulinName.
  ///
  /// In en, this message translates to:
  /// **'Insulin name'**
  String get insulinName;

  /// No description provided for @insulinNoData.
  ///
  /// In en, this message translates to:
  /// **'No insulin data yet'**
  String get insulinNoData;

  /// No description provided for @insulinDoseSaved.
  ///
  /// In en, this message translates to:
  /// **'Insulin dose saved'**
  String get insulinDoseSaved;

  /// No description provided for @aboutSection.
  ///
  /// In en, this message translates to:
  /// **'About the app'**
  String get aboutSection;

  /// No description provided for @aboutVersion.
  ///
  /// In en, this message translates to:
  /// **'Version'**
  String get aboutVersion;

  /// Non-blocking row in Settings shown when the server reports a newer APK. Must never become a dialog or notification; since 2026-09-24 a dismissible startup strip (newerVersionNotice*) exists alongside it.
  ///
  /// In en, this message translates to:
  /// **'A newer version is available. Ask your server administrator for the new APK.'**
  String get aboutNewerVersionAvailable;

  /// No description provided for @aboutNewerVersionDetail.
  ///
  /// In en, this message translates to:
  /// **'Latest version: {version}'**
  String aboutNewerVersionDetail(String version);

  /// Non-blocking strip at startup (2026-09-24): the server reports a newer APK and a download link. Dismissible; for the same version it comes back no sooner than 24 h later. Must never block.
  ///
  /// In en, this message translates to:
  /// **'Version {version} is available'**
  String newerVersionNoticeTitle(String version);

  /// No description provided for @newerVersionNoticeDownload.
  ///
  /// In en, this message translates to:
  /// **'Download'**
  String get newerVersionNoticeDownload;

  /// No description provided for @newerVersionNoticeDismiss.
  ///
  /// In en, this message translates to:
  /// **'Dismiss'**
  String get newerVersionNoticeDismiss;

  /// P3 RUN9b (2026-11-10): unobtrusive strip below the content — the server (public GitHub release list, at most once per 24 h) reports a newer SERVER version. Dismissible for that version for good. Never blocks or covers alarms.
  ///
  /// In en, this message translates to:
  /// **'A new GlucoBite server version {version} is available. The server administrator installs updates.'**
  String p3ServerReleaseNotice(String version);

  /// No description provided for @p3ServerReleaseNotes.
  ///
  /// In en, this message translates to:
  /// **'What\'s new'**
  String get p3ServerReleaseNotes;

  /// Text shown instead of the Download button in the new-version strip when the server sent no link (APP_UPDATE_URL empty). Owner decision 2026-09-24. Never a clickable button with no target.
  ///
  /// In en, this message translates to:
  /// **'Ask the author for the download link'**
  String get newerVersionNoticeAskAuthor;

  /// No description provided for @aboutContact.
  ///
  /// In en, this message translates to:
  /// **'Contact'**
  String get aboutContact;

  /// No description provided for @aboutPrivacyPolicy.
  ///
  /// In en, this message translates to:
  /// **'Privacy policy'**
  String get aboutPrivacyPolicy;

  /// No description provided for @wizardPenInfoNovoPen6.
  ///
  /// In en, this message translates to:
  /// **'Hold the pen against the phone to read doses. Supports NovoPen 6 and NovoPen Echo Plus.'**
  String get wizardPenInfoNovoPen6;

  /// No description provided for @debugSyncResult.
  ///
  /// In en, this message translates to:
  /// **'Sync result'**
  String get debugSyncResult;

  /// No description provided for @loginPasswordFallback.
  ///
  /// In en, this message translates to:
  /// **'or log in with password'**
  String get loginPasswordFallback;

  /// No description provided for @insulinApplicationTime.
  ///
  /// In en, this message translates to:
  /// **'Application time'**
  String get insulinApplicationTime;

  /// No description provided for @settingsAlertRisingThreshold.
  ///
  /// In en, this message translates to:
  /// **'Alert when rising to'**
  String get settingsAlertRisingThreshold;

  /// No description provided for @settingsAlertFallingThreshold.
  ///
  /// In en, this message translates to:
  /// **'Alert when falling to'**
  String get settingsAlertFallingThreshold;

  /// No description provided for @settingsDefaultChartRange.
  ///
  /// In en, this message translates to:
  /// **'Default chart range'**
  String get settingsDefaultChartRange;

  /// No description provided for @privacyPolicyText.
  ///
  /// In en, this message translates to:
  /// **'The full privacy policy is published by the operator of the server the app is connected to. It could not be loaded right now — please try again once the server is reachable.\n\nYou can download a copy of your data at any time and delete your account including its data in Menu → Settings → My data and account.'**
  String get privacyPolicyText;

  /// No description provided for @resetPasswordTitle.
  ///
  /// In en, this message translates to:
  /// **'Reset Password'**
  String get resetPasswordTitle;

  /// No description provided for @resetPasswordDesc.
  ///
  /// In en, this message translates to:
  /// **'Enter your new password.'**
  String get resetPasswordDesc;

  /// No description provided for @resetPasswordNew.
  ///
  /// In en, this message translates to:
  /// **'New password'**
  String get resetPasswordNew;

  /// No description provided for @resetPasswordConfirm.
  ///
  /// In en, this message translates to:
  /// **'Confirm password'**
  String get resetPasswordConfirm;

  /// No description provided for @resetPasswordMismatch.
  ///
  /// In en, this message translates to:
  /// **'Passwords do not match'**
  String get resetPasswordMismatch;

  /// No description provided for @resetPasswordMinLength.
  ///
  /// In en, this message translates to:
  /// **'Password must be at least 8 characters.'**
  String get resetPasswordMinLength;

  /// No description provided for @resetPasswordSubmit.
  ///
  /// In en, this message translates to:
  /// **'Set password'**
  String get resetPasswordSubmit;

  /// No description provided for @resetPasswordSuccess.
  ///
  /// In en, this message translates to:
  /// **'Password successfully changed. You can now log in.'**
  String get resetPasswordSuccess;

  /// No description provided for @resetPasswordInvalidToken.
  ///
  /// In en, this message translates to:
  /// **'The link is invalid or has expired. Request a new password reset.'**
  String get resetPasswordInvalidToken;

  /// No description provided for @resetPasswordFailed.
  ///
  /// In en, this message translates to:
  /// **'Password reset failed. Please try again.'**
  String get resetPasswordFailed;

  /// No description provided for @forgotPasswordHaveCode.
  ///
  /// In en, this message translates to:
  /// **'I have a code'**
  String get forgotPasswordHaveCode;

  /// No description provided for @resetPasswordCodeDesc.
  ///
  /// In en, this message translates to:
  /// **'Enter the password reset code (from the email or from your server administrator) and a new password.'**
  String get resetPasswordCodeDesc;

  /// No description provided for @resetPasswordCodeLabel.
  ///
  /// In en, this message translates to:
  /// **'Password reset code'**
  String get resetPasswordCodeLabel;

  /// No description provided for @resetPasswordCodeHint.
  ///
  /// In en, this message translates to:
  /// **'The code is long – paste it from the clipboard. You can also paste the whole link.'**
  String get resetPasswordCodeHint;

  /// No description provided for @resetPasswordCodeInvalid.
  ///
  /// In en, this message translates to:
  /// **'The code is invalid or has already been used. Check it, or request a new one.'**
  String get resetPasswordCodeInvalid;

  /// No description provided for @resetPasswordCodeExpired.
  ///
  /// In en, this message translates to:
  /// **'The code has expired. Request a new one (by email or from your server administrator).'**
  String get resetPasswordCodeExpired;

  /// No description provided for @mealsCatalogTitle.
  ///
  /// In en, this message translates to:
  /// **'Meals Catalog'**
  String get mealsCatalogTitle;

  /// No description provided for @mealsCatalogSearch.
  ///
  /// In en, this message translates to:
  /// **'Search meals…'**
  String get mealsCatalogSearch;

  /// No description provided for @mealsCatalogAdd.
  ///
  /// In en, this message translates to:
  /// **'Add meal'**
  String get mealsCatalogAdd;

  /// No description provided for @mealsCatalogEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get mealsCatalogEdit;

  /// No description provided for @mealsCatalogDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get mealsCatalogDelete;

  /// No description provided for @mealsCatalogDeleteTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete meal'**
  String get mealsCatalogDeleteTitle;

  /// No description provided for @mealsCatalogDeleteConfirm.
  ///
  /// In en, this message translates to:
  /// **'Are you sure you want to delete \"{name}\"?'**
  String mealsCatalogDeleteConfirm(String name);

  /// No description provided for @mealRestoreTitle.
  ///
  /// In en, this message translates to:
  /// **'Restore deleted meal?'**
  String get mealRestoreTitle;

  /// No description provided for @mealRestoreBody.
  ///
  /// In en, this message translates to:
  /// **'You deleted the meal »{name}« earlier. Do you want to restore it?'**
  String mealRestoreBody(String name);

  /// No description provided for @mealRestoreRestore.
  ///
  /// In en, this message translates to:
  /// **'Restore'**
  String get mealRestoreRestore;

  /// No description provided for @mealRestoreKeepDeleted.
  ///
  /// In en, this message translates to:
  /// **'Keep deleted'**
  String get mealRestoreKeepDeleted;

  /// No description provided for @mealsCatalogName.
  ///
  /// In en, this message translates to:
  /// **'Meal name'**
  String get mealsCatalogName;

  /// No description provided for @mealsCatalogDefaultPortion.
  ///
  /// In en, this message translates to:
  /// **'Default portion'**
  String get mealsCatalogDefaultPortion;

  /// No description provided for @mealsCatalogUnit.
  ///
  /// In en, this message translates to:
  /// **'Unit'**
  String get mealsCatalogUnit;

  /// No description provided for @wizardThresholdsExplanation.
  ///
  /// In en, this message translates to:
  /// **'The target range from the previous step tells the app when you are low or high. Trend thresholds warn you earlier — while you are still approaching the boundary. With the default target 3.9–10.0 mmol/L it makes sense to warn when falling to 4.5 and rising to 6.5.'**
  String get wizardThresholdsExplanation;

  /// No description provided for @settingsPenConfigColor.
  ///
  /// In en, this message translates to:
  /// **'Pen color'**
  String get settingsPenConfigColor;

  /// No description provided for @settingsPenColorBlue.
  ///
  /// In en, this message translates to:
  /// **'Blue'**
  String get settingsPenColorBlue;

  /// No description provided for @settingsPenColorGrey.
  ///
  /// In en, this message translates to:
  /// **'Grey'**
  String get settingsPenColorGrey;

  /// No description provided for @wizardLluTitle.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp Connection'**
  String get wizardLluTitle;

  /// No description provided for @wizardLluSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Libre via LibreLinkUp (needs internet). GlucoBite receives glucose from the cloud through LibreLinkUp; your main alarms come from the sensor\'s app.'**
  String get wizardLluSubtitle;

  /// No description provided for @wizardLluWarning.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp requires a DIFFERENT email than your FreeStyle Libre account.\nTip: If you have Gmail, use:\n  Libre app: you@gmail.com\n  LibreLinkUp: you+libre@gmail.com\n  (emails go to the same inbox)'**
  String get wizardLluWarning;

  /// No description provided for @wizardLluEmail.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp email'**
  String get wizardLluEmail;

  /// No description provided for @wizardLluPassword.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp password'**
  String get wizardLluPassword;

  /// No description provided for @wizardLluLogin.
  ///
  /// In en, this message translates to:
  /// **'Sign in to LibreLinkUp'**
  String get wizardLluLogin;

  /// No description provided for @wizardLluStatusNotLoggedIn.
  ///
  /// In en, this message translates to:
  /// **'Not signed in'**
  String get wizardLluStatusNotLoggedIn;

  /// No description provided for @wizardLluStatusLoggedIn.
  ///
  /// In en, this message translates to:
  /// **'Signed in'**
  String get wizardLluStatusLoggedIn;

  /// No description provided for @wizardLluStatusLoggingIn.
  ///
  /// In en, this message translates to:
  /// **'Signing in...'**
  String get wizardLluStatusLoggingIn;

  /// No description provided for @wizardLluSkip.
  ///
  /// In en, this message translates to:
  /// **'Skip — set up later'**
  String get wizardLluSkip;

  /// No description provided for @wizardLluLoginFailed.
  ///
  /// In en, this message translates to:
  /// **'Sign in failed'**
  String get wizardLluLoginFailed;

  /// No description provided for @dashboardEmptyTitle.
  ///
  /// In en, this message translates to:
  /// **'No CGM data'**
  String get dashboardEmptyTitle;

  /// No description provided for @dashboardEmptySubtitle.
  ///
  /// In en, this message translates to:
  /// **'Connect a CGM source in Menu → Sensor'**
  String get dashboardEmptySubtitle;

  /// No description provided for @dashboardEmptySetupLlu.
  ///
  /// In en, this message translates to:
  /// **'Set up LibreLinkUp'**
  String get dashboardEmptySetupLlu;

  /// No description provided for @settingsCgmSection.
  ///
  /// In en, this message translates to:
  /// **'CGM Connection'**
  String get settingsCgmSection;

  /// No description provided for @settingsConnectionMode.
  ///
  /// In en, this message translates to:
  /// **'Connection mode'**
  String get settingsConnectionMode;

  /// No description provided for @settingsLluCredentials.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp Sign-in'**
  String get settingsLluCredentials;

  /// No description provided for @settingsLluEmail.
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get settingsLluEmail;

  /// No description provided for @settingsLluPassword.
  ///
  /// In en, this message translates to:
  /// **'Password'**
  String get settingsLluPassword;

  /// No description provided for @settingsLluLogin.
  ///
  /// In en, this message translates to:
  /// **'Sign in'**
  String get settingsLluLogin;

  /// No description provided for @settingsLluLogout.
  ///
  /// In en, this message translates to:
  /// **'Sign out'**
  String get settingsLluLogout;

  /// No description provided for @settingsLluConnected.
  ///
  /// In en, this message translates to:
  /// **'Connected'**
  String get settingsLluConnected;

  /// No description provided for @settingsLluDisconnected.
  ///
  /// In en, this message translates to:
  /// **'Not connected'**
  String get settingsLluDisconnected;

  /// No description provided for @cgmSourceLibreApi.
  ///
  /// In en, this message translates to:
  /// **'Libre API'**
  String get cgmSourceLibreApi;

  /// No description provided for @cgmSourceBle.
  ///
  /// In en, this message translates to:
  /// **'BLE'**
  String get cgmSourceBle;

  /// No description provided for @cgmSourceNfc.
  ///
  /// In en, this message translates to:
  /// **'NFC'**
  String get cgmSourceNfc;

  /// No description provided for @cgmAgo.
  ///
  /// In en, this message translates to:
  /// **'{minutes} min ago'**
  String cgmAgo(int minutes);

  /// No description provided for @drawerManualGlucose.
  ///
  /// In en, this message translates to:
  /// **'Enter glucose manually'**
  String get drawerManualGlucose;

  /// No description provided for @drawerSensor.
  ///
  /// In en, this message translates to:
  /// **'Sensor'**
  String get drawerSensor;

  /// No description provided for @drawerInsulinPens.
  ///
  /// In en, this message translates to:
  /// **'Insulin Pens'**
  String get drawerInsulinPens;

  /// No description provided for @insulinHistoryToday.
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get insulinHistoryToday;

  /// No description provided for @insulinHistoryYesterday.
  ///
  /// In en, this message translates to:
  /// **'Yesterday'**
  String get insulinHistoryYesterday;

  /// No description provided for @insulinStatsWeek.
  ///
  /// In en, this message translates to:
  /// **'Week'**
  String get insulinStatsWeek;

  /// No description provided for @insulinStatsMonth.
  ///
  /// In en, this message translates to:
  /// **'Month'**
  String get insulinStatsMonth;

  /// No description provided for @insulinStats3Months.
  ///
  /// In en, this message translates to:
  /// **'3 Months'**
  String get insulinStats3Months;

  /// No description provided for @insulinStatsRapidTitle.
  ///
  /// In en, this message translates to:
  /// **'Rapid Insulin'**
  String get insulinStatsRapidTitle;

  /// No description provided for @insulinStatsLongTitle.
  ///
  /// In en, this message translates to:
  /// **'Long-Acting Insulin'**
  String get insulinStatsLongTitle;

  /// 1.51.0: note under GMI tile (was hard-coded Czech in statistics_models.dart).
  ///
  /// In en, this message translates to:
  /// **'GMI is calculated from 10 days with ≥ 70% data.'**
  String get gmiPoznamkaMaloDat;

  /// No description provided for @gmiPoznamkaMaloDatDny.
  ///
  /// In en, this message translates to:
  /// **'GMI is calculated from 10 days with ≥ 70% data (now {days}).'**
  String gmiPoznamkaMaloDatDny(String days);

  /// No description provided for @gmiPoznamkaOrientacni.
  ///
  /// In en, this message translates to:
  /// **'GMI {percent}% ({mmolmol} mmol/mol) is indicative — fewer than 14 days with ≥ 70% data.'**
  String gmiPoznamkaOrientacni(String percent, String mmolmol);

  /// No description provided for @gmiPoznamkaOk.
  ///
  /// In en, this message translates to:
  /// **'GMI {percent}% ({mmolmol} mmol/mol) — an estimate of HbA1c from CGM; compare it with the HbA1c target from your doctor.'**
  String gmiPoznamkaOk(String percent, String mmolmol);

  /// No description provided for @insulinStatsAvg.
  ///
  /// In en, this message translates to:
  /// **'Average'**
  String get insulinStatsAvg;

  /// No description provided for @insulinStatsTotal.
  ///
  /// In en, this message translates to:
  /// **'Total'**
  String get insulinStatsTotal;

  /// No description provided for @insulinStatsDay.
  ///
  /// In en, this message translates to:
  /// **'day'**
  String get insulinStatsDay;

  /// No description provided for @insulinStatsPrimeNote.
  ///
  /// In en, this message translates to:
  /// **'Doses marked as pen priming are excluded from calculations.'**
  String get insulinStatsPrimeNote;

  /// No description provided for @notificationsTitle.
  ///
  /// In en, this message translates to:
  /// **'Notifications'**
  String get notificationsTitle;

  /// No description provided for @nfcScanClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get nfcScanClose;

  /// No description provided for @manualGlucoseSaved.
  ///
  /// In en, this message translates to:
  /// **'Glucose saved'**
  String get manualGlucoseSaved;

  /// No description provided for @wizardSensorLibre2PlusBle.
  ///
  /// In en, this message translates to:
  /// **'Libre via LibreLinkUp (needs internet)'**
  String get wizardSensorLibre2PlusBle;

  /// No description provided for @wizardPenNovoPen6Desc.
  ///
  /// In en, this message translates to:
  /// **'NFC smart pen with dose memory ✅'**
  String get wizardPenNovoPen6Desc;

  /// No description provided for @wizardPenEchoPlusComingSoon.
  ///
  /// In en, this message translates to:
  /// **'Support being prepared'**
  String get wizardPenEchoPlusComingSoon;

  /// No description provided for @wizardPenNoneManual.
  ///
  /// In en, this message translates to:
  /// **'No pen / manual entry'**
  String get wizardPenNoneManual;

  /// No description provided for @wizardPenNoneManualDesc.
  ///
  /// In en, this message translates to:
  /// **'I will enter doses manually or set up pen later'**
  String get wizardPenNoneManualDesc;

  /// No description provided for @penAddFirstMessage.
  ///
  /// In en, this message translates to:
  /// **'Before scanning doses, you need to add a pen in settings. The app needs to know the insulin type (rapid/long) assigned to the pen.'**
  String get penAddFirstMessage;

  /// No description provided for @penAddFirstAction.
  ///
  /// In en, this message translates to:
  /// **'Add pen →'**
  String get penAddFirstAction;

  /// No description provided for @cancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get cancel;

  /// No description provided for @nfcScanHoldPenExtended.
  ///
  /// In en, this message translates to:
  /// **'Hold the pen against the back of the phone and keep it there until doses load.'**
  String get nfcScanHoldPenExtended;

  /// No description provided for @errorGeneric.
  ///
  /// In en, this message translates to:
  /// **'An error occurred. Please try again.'**
  String get errorGeneric;

  /// No description provided for @insulinPensInfo.
  ///
  /// In en, this message translates to:
  /// **'Add your insulin pens. After adding, you can scan doses via NFC.'**
  String get insulinPensInfo;

  /// No description provided for @insulinPensEmpty.
  ///
  /// In en, this message translates to:
  /// **'No pens configured'**
  String get insulinPensEmpty;

  /// No description provided for @insulinTypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Insulin type'**
  String get insulinTypeLabel;

  /// No description provided for @insulinPen.
  ///
  /// In en, this message translates to:
  /// **'Pen'**
  String get insulinPen;

  /// No description provided for @sensorSerial.
  ///
  /// In en, this message translates to:
  /// **'Serial number'**
  String get sensorSerial;

  /// No description provided for @sensorConnectionStatus.
  ///
  /// In en, this message translates to:
  /// **'Connection status'**
  String get sensorConnectionStatus;

  /// No description provided for @sensorDataSource.
  ///
  /// In en, this message translates to:
  /// **'Data source'**
  String get sensorDataSource;

  /// No description provided for @sensorNotConnected.
  ///
  /// In en, this message translates to:
  /// **'Not connected'**
  String get sensorNotConnected;

  /// No description provided for @sensorPollingActive.
  ///
  /// In en, this message translates to:
  /// **'Active'**
  String get sensorPollingActive;

  /// No description provided for @sensorPollingStopped.
  ///
  /// In en, this message translates to:
  /// **'Stopped'**
  String get sensorPollingStopped;

  /// No description provided for @sensorLifetime.
  ///
  /// In en, this message translates to:
  /// **'Sensor lifetime'**
  String get sensorLifetime;

  /// No description provided for @sensorActivated.
  ///
  /// In en, this message translates to:
  /// **'Activated'**
  String get sensorActivated;

  /// No description provided for @sensorExpires.
  ///
  /// In en, this message translates to:
  /// **'Expires'**
  String get sensorExpires;

  /// No description provided for @sensorCurrentValue.
  ///
  /// In en, this message translates to:
  /// **'Current value'**
  String get sensorCurrentValue;

  /// No description provided for @sensorUpdated.
  ///
  /// In en, this message translates to:
  /// **'Updated'**
  String get sensorUpdated;

  /// No description provided for @sensorStatsToday.
  ///
  /// In en, this message translates to:
  /// **'Today\'s statistics'**
  String get sensorStatsToday;

  /// No description provided for @sensorAvg.
  ///
  /// In en, this message translates to:
  /// **'Average'**
  String get sensorAvg;

  /// No description provided for @sensorRefresh.
  ///
  /// In en, this message translates to:
  /// **'Refresh data'**
  String get sensorRefresh;

  /// No description provided for @notifCgmAlarmsSection.
  ///
  /// In en, this message translates to:
  /// **'CGM alerts'**
  String get notifCgmAlarmsSection;

  /// No description provided for @notifHighThreshold.
  ///
  /// In en, this message translates to:
  /// **'High glucose'**
  String get notifHighThreshold;

  /// No description provided for @notifLowThreshold.
  ///
  /// In en, this message translates to:
  /// **'Low glucose'**
  String get notifLowThreshold;

  /// No description provided for @notifSignalLoss.
  ///
  /// In en, this message translates to:
  /// **'Signal loss'**
  String get notifSignalLoss;

  /// No description provided for @notifSignalLossDesc.
  ///
  /// In en, this message translates to:
  /// **'Alert after >15 min without data'**
  String get notifSignalLossDesc;

  /// No description provided for @notifBgServiceRunning.
  ///
  /// In en, this message translates to:
  /// **'✅ Running'**
  String get notifBgServiceRunning;

  /// No description provided for @notifBgServiceStopped.
  ///
  /// In en, this message translates to:
  /// **'⏹️ Stopped'**
  String get notifBgServiceStopped;

  /// No description provided for @openSettings.
  ///
  /// In en, this message translates to:
  /// **'Open settings'**
  String get openSettings;

  /// No description provided for @notifLowGlucose.
  ///
  /// In en, this message translates to:
  /// **'Low glucose alarm'**
  String get notifLowGlucose;

  /// No description provided for @notifLowGlucoseDesc.
  ///
  /// In en, this message translates to:
  /// **'Alert when glucose drops below threshold'**
  String get notifLowGlucoseDesc;

  /// No description provided for @notifHighGlucose.
  ///
  /// In en, this message translates to:
  /// **'High glucose alarm'**
  String get notifHighGlucose;

  /// No description provided for @notifHighGlucoseDesc.
  ///
  /// In en, this message translates to:
  /// **'Alert when glucose exceeds threshold'**
  String get notifHighGlucoseDesc;

  /// No description provided for @notifRising.
  ///
  /// In en, this message translates to:
  /// **'Glucose above threshold and rising'**
  String get notifRising;

  /// No description provided for @notifRisingDesc.
  ///
  /// In en, this message translates to:
  /// **'Glucose is rising'**
  String get notifRisingDesc;

  /// No description provided for @notifFalling.
  ///
  /// In en, this message translates to:
  /// **'Glucose below threshold and falling'**
  String get notifFalling;

  /// No description provided for @notifFallingDesc.
  ///
  /// In en, this message translates to:
  /// **'Glucose is falling'**
  String get notifFallingDesc;

  /// No description provided for @notifRapidRise.
  ///
  /// In en, this message translates to:
  /// **'Rapid rise'**
  String get notifRapidRise;

  /// No description provided for @notifRapidRiseDesc.
  ///
  /// In en, this message translates to:
  /// **'Glucose rising rapidly'**
  String get notifRapidRiseDesc;

  /// No description provided for @notifThreshold.
  ///
  /// In en, this message translates to:
  /// **'Threshold'**
  String get notifThreshold;

  /// No description provided for @notifDelay.
  ///
  /// In en, this message translates to:
  /// **'Delay'**
  String get notifDelay;

  /// No description provided for @backgroundMonitoring.
  ///
  /// In en, this message translates to:
  /// **'Background monitoring'**
  String get backgroundMonitoring;

  /// No description provided for @comingSoon.
  ///
  /// In en, this message translates to:
  /// **'Coming soon'**
  String get comingSoon;

  /// No description provided for @comingSoonDesc.
  ///
  /// In en, this message translates to:
  /// **'This feature will be available in the next version of GlucoBite.'**
  String get comingSoonDesc;

  /// No description provided for @plannedIntegrations.
  ///
  /// In en, this message translates to:
  /// **'Planned integrations:'**
  String get plannedIntegrations;

  /// No description provided for @notifRisingThreshold.
  ///
  /// In en, this message translates to:
  /// **'Rising rate threshold'**
  String get notifRisingThreshold;

  /// No description provided for @notifFallingThreshold.
  ///
  /// In en, this message translates to:
  /// **'Falling rate threshold'**
  String get notifFallingThreshold;

  /// No description provided for @notifRapidRiseThreshold.
  ///
  /// In en, this message translates to:
  /// **'Rapid rise threshold'**
  String get notifRapidRiseThreshold;

  /// No description provided for @notifSlowFallThreshold.
  ///
  /// In en, this message translates to:
  /// **'Slow fall threshold'**
  String get notifSlowFallThreshold;

  /// No description provided for @notifRapidFall.
  ///
  /// In en, this message translates to:
  /// **'Rapid fall'**
  String get notifRapidFall;

  /// No description provided for @notifRapidFallDesc.
  ///
  /// In en, this message translates to:
  /// **'Glucose falling rapidly'**
  String get notifRapidFallDesc;

  /// No description provided for @notifRapidFallThreshold.
  ///
  /// In en, this message translates to:
  /// **'Rapid fall threshold'**
  String get notifRapidFallThreshold;

  /// No description provided for @customColor.
  ///
  /// In en, this message translates to:
  /// **'Custom'**
  String get customColor;

  /// No description provided for @selectColor.
  ///
  /// In en, this message translates to:
  /// **'Select color'**
  String get selectColor;

  /// No description provided for @settingsBackgroundSection.
  ///
  /// In en, this message translates to:
  /// **'Background'**
  String get settingsBackgroundSection;

  /// No description provided for @addPenWizardTitle.
  ///
  /// In en, this message translates to:
  /// **'Add pen'**
  String get addPenWizardTitle;

  /// No description provided for @addPenStepName.
  ///
  /// In en, this message translates to:
  /// **'Name your pen'**
  String get addPenStepName;

  /// No description provided for @addPenStepType.
  ///
  /// In en, this message translates to:
  /// **'What type of insulin does this pen contain?'**
  String get addPenStepType;

  /// No description provided for @addPenTypeMixed.
  ///
  /// In en, this message translates to:
  /// **'Mixed'**
  String get addPenTypeMixed;

  /// No description provided for @addPenTypeMixedDesc.
  ///
  /// In en, this message translates to:
  /// **'Combined insulin'**
  String get addPenTypeMixedDesc;

  /// No description provided for @addPenStepColor.
  ///
  /// In en, this message translates to:
  /// **'Choose pen color'**
  String get addPenStepColor;

  /// No description provided for @addPenStepScan.
  ///
  /// In en, this message translates to:
  /// **'Scan pen via NFC'**
  String get addPenStepScan;

  /// No description provided for @addPenStartScan.
  ///
  /// In en, this message translates to:
  /// **'Start scanning'**
  String get addPenStartScan;

  /// No description provided for @addPenScanDone.
  ///
  /// In en, this message translates to:
  /// **'Loaded'**
  String get addPenScanDone;

  /// No description provided for @addPenNewDoses.
  ///
  /// In en, this message translates to:
  /// **'new doses'**
  String get addPenNewDoses;

  /// No description provided for @addPenScanNoDoses.
  ///
  /// In en, this message translates to:
  /// **'No new doses'**
  String get addPenScanNoDoses;

  /// No description provided for @addPenDuplicateSkipped.
  ///
  /// In en, this message translates to:
  /// **'duplicates skipped'**
  String get addPenDuplicateSkipped;

  /// No description provided for @addPenRetryScan.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get addPenRetryScan;

  /// No description provided for @addPenBack.
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get addPenBack;

  /// No description provided for @addPenNext.
  ///
  /// In en, this message translates to:
  /// **'Next'**
  String get addPenNext;

  /// No description provided for @addPenSkipScan.
  ///
  /// In en, this message translates to:
  /// **'Skip scan'**
  String get addPenSkipScan;

  /// No description provided for @addPenFinish.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get addPenFinish;

  /// No description provided for @iobTitle.
  ///
  /// In en, this message translates to:
  /// **'Active Insulin (IOB)'**
  String get iobTitle;

  /// No description provided for @iobDisclaimer.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Estimate — rapid insulin only'**
  String get iobDisclaimer;

  /// No description provided for @navOverview.
  ///
  /// In en, this message translates to:
  /// **'Overview'**
  String get navOverview;

  /// No description provided for @navStatistics.
  ///
  /// In en, this message translates to:
  /// **'Statistics'**
  String get navStatistics;

  /// No description provided for @navInsulin.
  ///
  /// In en, this message translates to:
  /// **'Insulin'**
  String get navInsulin;

  /// No description provided for @navScan.
  ///
  /// In en, this message translates to:
  /// **'Scan'**
  String get navScan;

  /// No description provided for @navFood.
  ///
  /// In en, this message translates to:
  /// **'Food'**
  String get navFood;

  /// No description provided for @appointmentReminderTitle.
  ///
  /// In en, this message translates to:
  /// **'Doctor\'s appointment'**
  String get appointmentReminderTitle;

  /// No description provided for @appointmentReminder14Body.
  ///
  /// In en, this message translates to:
  /// **'Your doctor\'s appointment is in 14 days.'**
  String get appointmentReminder14Body;

  /// No description provided for @appointmentReminder2Body.
  ///
  /// In en, this message translates to:
  /// **'Your doctor\'s appointment is in 2 days.'**
  String get appointmentReminder2Body;

  /// No description provided for @appointmentCardTitle.
  ///
  /// In en, this message translates to:
  /// **'Next appointment'**
  String get appointmentCardTitle;

  /// No description provided for @appointmentInDays.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{in {count} day} other{in {count} days}}'**
  String appointmentInDays(int count);

  /// No description provided for @appointmentToday.
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get appointmentToday;

  /// No description provided for @appointmentTomorrow.
  ///
  /// In en, this message translates to:
  /// **'Tomorrow'**
  String get appointmentTomorrow;

  /// No description provided for @appointmentPast.
  ///
  /// In en, this message translates to:
  /// **'Appointment has passed'**
  String get appointmentPast;

  /// No description provided for @appointmentSetLabel.
  ///
  /// In en, this message translates to:
  /// **'Next appointment date'**
  String get appointmentSetLabel;

  /// No description provided for @appointmentClear.
  ///
  /// In en, this message translates to:
  /// **'Clear appointment'**
  String get appointmentClear;

  /// No description provided for @suppliesTitle.
  ///
  /// In en, this message translates to:
  /// **'Supplies'**
  String get suppliesTitle;

  /// No description provided for @supplyMenuSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Insulin · sensors'**
  String get supplyMenuSubtitle;

  /// No description provided for @supplyInsulin.
  ///
  /// In en, this message translates to:
  /// **'Insulin'**
  String get supplyInsulin;

  /// No description provided for @supplySensor.
  ///
  /// In en, this message translates to:
  /// **'Sensors'**
  String get supplySensor;

  /// No description provided for @supplyAdd.
  ///
  /// In en, this message translates to:
  /// **'Add supply'**
  String get supplyAdd;

  /// No description provided for @supplyNewTitle.
  ///
  /// In en, this message translates to:
  /// **'New supply'**
  String get supplyNewTitle;

  /// No description provided for @supplyEditTitle.
  ///
  /// In en, this message translates to:
  /// **'Edit supply'**
  String get supplyEditTitle;

  /// No description provided for @supplyLabel.
  ///
  /// In en, this message translates to:
  /// **'Label (optional)'**
  String get supplyLabel;

  /// No description provided for @supplyLabelHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. Fiasp / Libre 2'**
  String get supplyLabelHint;

  /// No description provided for @supplyQuantity.
  ///
  /// In en, this message translates to:
  /// **'Quantity in stock'**
  String get supplyQuantity;

  /// No description provided for @supplyDaysPerSensor.
  ///
  /// In en, this message translates to:
  /// **'Days per sensor'**
  String get supplyDaysPerSensor;

  /// No description provided for @supplyUnitsPerPen.
  ///
  /// In en, this message translates to:
  /// **'Units (IU) per pen'**
  String get supplyUnitsPerPen;

  /// No description provided for @supplyThresholdSensor.
  ///
  /// In en, this message translates to:
  /// **'Warn when count ≤'**
  String get supplyThresholdSensor;

  /// No description provided for @supplyThresholdInsulinDays.
  ///
  /// In en, this message translates to:
  /// **'Warn when days left ≤'**
  String get supplyThresholdInsulinDays;

  /// No description provided for @supplyUsedOne.
  ///
  /// In en, this message translates to:
  /// **'−1 · Used one'**
  String get supplyUsedOne;

  /// No description provided for @supplyDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get supplyDelete;

  /// No description provided for @supplySave.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get supplySave;

  /// No description provided for @supplyCancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get supplyCancel;

  /// No description provided for @supplyRunningLow.
  ///
  /// In en, this message translates to:
  /// **'Running low'**
  String get supplyRunningLow;

  /// No description provided for @supplyEmpty.
  ///
  /// In en, this message translates to:
  /// **'No supplies yet. Add insulin or sensors and the app will warn you before you run out.'**
  String get supplyEmpty;

  /// No description provided for @supplyLoadError.
  ///
  /// In en, this message translates to:
  /// **'Could not load supplies'**
  String get supplyLoadError;

  /// No description provided for @supplyReserveUnknown.
  ///
  /// In en, this message translates to:
  /// **'Insulin usage not known yet'**
  String get supplyReserveUnknown;

  /// No description provided for @supplyRemaining.
  ///
  /// In en, this message translates to:
  /// **'Remaining'**
  String get supplyRemaining;

  /// No description provided for @supplySensorsCount.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} sensor} other{{count} sensors}}'**
  String supplySensorsCount(int count);

  /// No description provided for @supplyLastsApprox.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{lasts ~{count} day} other{lasts ~{count} days}}'**
  String supplyLastsApprox(int count);

  /// No description provided for @supplyLowNotifTitle.
  ///
  /// In en, this message translates to:
  /// **'Supplies running low'**
  String get supplyLowNotifTitle;

  /// No description provided for @supplyLowNotifBody.
  ///
  /// In en, this message translates to:
  /// **'Running low: {label} ({count}). Order more.'**
  String supplyLowNotifBody(String label, int count);

  /// No description provided for @supplyDashboardTitle.
  ///
  /// In en, this message translates to:
  /// **'Supplies running low'**
  String get supplyDashboardTitle;

  /// No description provided for @rescueItemsTitle.
  ///
  /// In en, this message translates to:
  /// **'What I treat hypoglycaemia with'**
  String get rescueItemsTitle;

  /// No description provided for @rescueItemsMenuSub.
  ///
  /// In en, this message translates to:
  /// **'Your supplies · grams · sugar type'**
  String get rescueItemsMenuSub;

  /// No description provided for @rescueEduTitle.
  ///
  /// In en, this message translates to:
  /// **'Why dextrose?'**
  String get rescueEduTitle;

  /// No description provided for @rescueEduBody.
  ///
  /// In en, this message translates to:
  /// **'Dextrose (glucose) goes straight into the blood. Ordinary sugar (sucrose) has to be split by the body first, so it works later. When you can choose, reach for dextrose.'**
  String get rescueEduBody;

  /// No description provided for @rescueItemsIntro.
  ///
  /// In en, this message translates to:
  /// **'Set up what you treat hypoglycaemia with. Then you record it in two taps — you enter the number of pieces, the app works out the grams.'**
  String get rescueItemsIntro;

  /// No description provided for @rescueItemsEmpty.
  ///
  /// In en, this message translates to:
  /// **'Nothing here yet. Add what you treat hypoglycaemia with.'**
  String get rescueItemsEmpty;

  /// No description provided for @rescueSuggestionsLabel.
  ///
  /// In en, this message translates to:
  /// **'Suggestions to add'**
  String get rescueSuggestionsLabel;

  /// No description provided for @rescueMyItemsLabel.
  ///
  /// In en, this message translates to:
  /// **'My items'**
  String get rescueMyItemsLabel;

  /// No description provided for @rescueAddCustom.
  ///
  /// In en, this message translates to:
  /// **'Add your own item'**
  String get rescueAddCustom;

  /// No description provided for @rescueItemName.
  ///
  /// In en, this message translates to:
  /// **'Name'**
  String get rescueItemName;

  /// No description provided for @rescueItemUnitLabel.
  ///
  /// In en, this message translates to:
  /// **'Name of one piece'**
  String get rescueItemUnitLabel;

  /// No description provided for @rescueItemUnitHint.
  ///
  /// In en, this message translates to:
  /// **'cube · tablet · sweet · 100 ml'**
  String get rescueItemUnitHint;

  /// No description provided for @rescueItemGrams.
  ///
  /// In en, this message translates to:
  /// **'Carbs per piece (g)'**
  String get rescueItemGrams;

  /// No description provided for @rescueItemGramsHint.
  ///
  /// In en, this message translates to:
  /// **'copy from the packaging'**
  String get rescueItemGramsHint;

  /// No description provided for @rescueItemGramsMissing.
  ///
  /// In en, this message translates to:
  /// **'Add the grams'**
  String get rescueItemGramsMissing;

  /// No description provided for @rescueItemGramsUnverified.
  ///
  /// In en, this message translates to:
  /// **'Check the packaging'**
  String get rescueItemGramsUnverified;

  /// No description provided for @rescueItemGramsVerify.
  ///
  /// In en, this message translates to:
  /// **'I checked the grams on the packaging'**
  String get rescueItemGramsVerify;

  /// No description provided for @rescueItemCarbType.
  ///
  /// In en, this message translates to:
  /// **'Sugar type'**
  String get rescueItemCarbType;

  /// No description provided for @rescueCarbGlucose.
  ///
  /// In en, this message translates to:
  /// **'Dextrose (glucose)'**
  String get rescueCarbGlucose;

  /// No description provided for @rescueCarbSucrose.
  ///
  /// In en, this message translates to:
  /// **'Ordinary sugar (sucrose)'**
  String get rescueCarbSucrose;

  /// No description provided for @rescueCarbMixed.
  ///
  /// In en, this message translates to:
  /// **'Mixed (honey, juice)'**
  String get rescueCarbMixed;

  /// No description provided for @rescueCarbOther.
  ///
  /// In en, this message translates to:
  /// **'Other'**
  String get rescueCarbOther;

  /// No description provided for @rescueItemIsDefault.
  ///
  /// In en, this message translates to:
  /// **'Default — offered first'**
  String get rescueItemIsDefault;

  /// No description provided for @rescueItemDefaultBadge.
  ///
  /// In en, this message translates to:
  /// **'default'**
  String get rescueItemDefaultBadge;

  /// No description provided for @rescueItemDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete item'**
  String get rescueItemDelete;

  /// No description provided for @rescueItemDeleteConfirm.
  ///
  /// In en, this message translates to:
  /// **'Delete “{name}”? Earlier treatment records stay unchanged.'**
  String rescueItemDeleteConfirm(String name);

  /// No description provided for @rescueItemSave.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get rescueItemSave;

  /// No description provided for @rescueItemNameRequired.
  ///
  /// In en, this message translates to:
  /// **'Add a name'**
  String get rescueItemNameRequired;

  /// No description provided for @rescuePerUnit.
  ///
  /// In en, this message translates to:
  /// **'{grams} g / {unit}'**
  String rescuePerUnit(String grams, String unit);

  /// No description provided for @rescueGramsUnknown.
  ///
  /// In en, this message translates to:
  /// **'grams not set'**
  String get rescueGramsUnknown;

  /// No description provided for @rescueTitle.
  ///
  /// In en, this message translates to:
  /// **'Hypoglycaemia treatment'**
  String get rescueTitle;

  /// No description provided for @rescueTitleWithCgm.
  ///
  /// In en, this message translates to:
  /// **'Hypoglycaemia treatment ({value} mmol/L)'**
  String rescueTitleWithCgm(String value);

  /// No description provided for @rescueHowMany.
  ///
  /// In en, this message translates to:
  /// **'How many pieces?'**
  String get rescueHowMany;

  /// No description provided for @rescueOtherAmount.
  ///
  /// In en, this message translates to:
  /// **'Another amount'**
  String get rescueOtherAmount;

  /// No description provided for @rescueOtherTreatment.
  ///
  /// In en, this message translates to:
  /// **'Something else this time'**
  String get rescueOtherTreatment;

  /// No description provided for @rescueGramsTotal.
  ///
  /// In en, this message translates to:
  /// **'Carbs in total (g)'**
  String get rescueGramsTotal;

  /// No description provided for @rescueJustRecord.
  ///
  /// In en, this message translates to:
  /// **'Record without an amount'**
  String get rescueJustRecord;

  /// No description provided for @rescueSetupPrompt.
  ///
  /// In en, this message translates to:
  /// **'Set up what I treat with'**
  String get rescueSetupPrompt;

  /// No description provided for @rescueSaved.
  ///
  /// In en, this message translates to:
  /// **'Treatment recorded'**
  String get rescueSaved;

  /// No description provided for @rescueSavedOffline.
  ///
  /// In en, this message translates to:
  /// **'Saved offline — will be sent once connected'**
  String get rescueSavedOffline;

  /// No description provided for @rescueSaveError.
  ///
  /// In en, this message translates to:
  /// **'Saving failed: {error}'**
  String rescueSaveError(String error);

  /// No description provided for @rescueTimeLabel.
  ///
  /// In en, this message translates to:
  /// **'Time'**
  String get rescueTimeLabel;

  /// No description provided for @rescueNoteLabel.
  ///
  /// In en, this message translates to:
  /// **'Note (optional)'**
  String get rescueNoteLabel;

  /// No description provided for @rescueNoteHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. juice · it sorted itself out'**
  String get rescueNoteHint;

  /// No description provided for @rescueNoteDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Note about the treatment'**
  String get rescueNoteDialogTitle;

  /// No description provided for @rescueNoteSaved.
  ///
  /// In en, this message translates to:
  /// **'Note saved'**
  String get rescueNoteSaved;

  /// No description provided for @rescueCancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get rescueCancel;

  /// No description provided for @rescueSave.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get rescueSave;

  /// No description provided for @rescueRecentDisclaimer.
  ///
  /// In en, this message translates to:
  /// **'You treated hypoglycaemia {minutes} min ago. The current rise may come from that — consider whether you really need a correction. (The app does not change the dose itself.)'**
  String rescueRecentDisclaimer(int minutes);

  /// No description provided for @pizzaEffectSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Pizza effect (second rise)'**
  String get pizzaEffectSectionTitle;

  /// No description provided for @pizzaEffectIntro.
  ///
  /// In en, this message translates to:
  /// **'Do you know this meal makes you correct again a while later? Enter it here and the app will remind you to check. It will not change the number of units — those are still calculated only from measured data.'**
  String get pizzaEffectIntro;

  /// No description provided for @pizzaEffectSwitch.
  ///
  /// In en, this message translates to:
  /// **'This meal has a second rise'**
  String get pizzaEffectSwitch;

  /// No description provided for @pizzaEffectDelayLabel.
  ///
  /// In en, this message translates to:
  /// **'How long after the meal (min)'**
  String get pizzaEffectDelayLabel;

  /// No description provided for @pizzaEffectDelayHint.
  ///
  /// In en, this message translates to:
  /// **'20–300 min, for example 60'**
  String get pizzaEffectDelayHint;

  /// No description provided for @pizzaEffectSourceDeclared.
  ///
  /// In en, this message translates to:
  /// **'entered by you'**
  String get pizzaEffectSourceDeclared;

  /// No description provided for @pizzaEffectSourceDetected.
  ///
  /// In en, this message translates to:
  /// **'measured by the app'**
  String get pizzaEffectSourceDetected;

  /// No description provided for @pizzaEffectSourceBoth.
  ///
  /// In en, this message translates to:
  /// **'your entry and the measurement'**
  String get pizzaEffectSourceBoth;

  /// No description provided for @pizzaEffectAgreement.
  ///
  /// In en, this message translates to:
  /// **'Your estimate matches — the app measures ~{measured} min in your data.'**
  String pizzaEffectAgreement(int measured);

  /// No description provided for @pizzaEffectConflictTiming.
  ///
  /// In en, this message translates to:
  /// **'You say {declared} min, the app measures ~{measured} min in your data. Your value still applies — you decide what to do.'**
  String pizzaEffectConflictTiming(int declared, int measured);

  /// No description provided for @pizzaEffectConflictAppSees.
  ///
  /// In en, this message translates to:
  /// **'You say this meal has no second rise, but the app does see one in the measured data. Your setting still applies.'**
  String get pizzaEffectConflictAppSees;

  /// No description provided for @pizzaEffectConflictAppMisses.
  ///
  /// In en, this message translates to:
  /// **'You say there is a second rise, but the app does not see one in the measured data. Your setting still applies.'**
  String get pizzaEffectConflictAppMisses;

  /// No description provided for @pizzaEffectKeepMine.
  ///
  /// In en, this message translates to:
  /// **'Keep mine'**
  String get pizzaEffectKeepMine;

  /// No description provided for @pizzaEffectAcceptMeasured.
  ///
  /// In en, this message translates to:
  /// **'Accept measured'**
  String get pizzaEffectAcceptMeasured;

  /// No description provided for @pizzaEffectDeclaredOnly.
  ///
  /// In en, this message translates to:
  /// **'Your entry applies. The app does not have enough data to confirm it yet.'**
  String get pizzaEffectDeclaredOnly;

  /// No description provided for @pizzaEffectTransparencyPattern.
  ///
  /// In en, this message translates to:
  /// **'{evaluated} evaluated records, a second dose in {withDose} of them. I need at least {needed} for automatic detection.'**
  String pizzaEffectTransparencyPattern(
      int evaluated, int withDose, int needed);

  /// No description provided for @pizzaEffectTransparencyFewRecords.
  ///
  /// In en, this message translates to:
  /// **'{evaluated} evaluated records so far. I need at least {minimum} for automatic detection.'**
  String pizzaEffectTransparencyFewRecords(int evaluated, int minimum);

  /// No description provided for @pizzaEffectTransparencyDetected.
  ///
  /// In en, this message translates to:
  /// **'Detected from measured data ({frequency}).'**
  String pizzaEffectTransparencyDetected(String frequency);

  /// No description provided for @pizzaEffectSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved'**
  String get pizzaEffectSaved;

  /// No description provided for @pizzaEffectSaveError.
  ///
  /// In en, this message translates to:
  /// **'Could not save. Please try again.'**
  String get pizzaEffectSaveError;

  /// No description provided for @pizzaEffectClear.
  ///
  /// In en, this message translates to:
  /// **'Clear my entry'**
  String get pizzaEffectClear;

  /// No description provided for @pizzaEffectNotSet.
  ///
  /// In en, this message translates to:
  /// **'Not set — the measurement decides'**
  String get pizzaEffectNotSet;

  /// No description provided for @cgmPriorityIntro.
  ///
  /// In en, this message translates to:
  /// **'When two sensors are measuring at once, decide which reading the app should trust.'**
  String get cgmPriorityIntro;

  /// No description provided for @cgmPriorityLatestTitle.
  ///
  /// In en, this message translates to:
  /// **'Most recent reading'**
  String get cgmPriorityLatestTitle;

  /// No description provided for @cgmPriorityLatestSubtitle.
  ///
  /// In en, this message translates to:
  /// **'The reading that arrived last wins. Default setting.'**
  String get cgmPriorityLatestSubtitle;

  /// No description provided for @cgmPriorityPreferTitle.
  ///
  /// In en, this message translates to:
  /// **'Prefer {source}'**
  String cgmPriorityPreferTitle(String source);

  /// No description provided for @cgmPriorityPreferSubtitle.
  ///
  /// In en, this message translates to:
  /// **'The app shows the {source} reading even when it is slightly older. If that sensor stops measuring, the app falls back to the other one.'**
  String cgmPriorityPreferSubtitle(String source);

  /// No description provided for @cgmPriorityAlarmsNote.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite is an add-on. Your main alarms come from your sensor\'s own app — keep them switched on. GlucoBite alarms follow the same reading as the screen: with a preferred sensor chosen, that sensor; if it has not measured for 15 minutes, the other one.'**
  String get cgmPriorityAlarmsNote;

  /// No description provided for @cgmSourceFellBack.
  ///
  /// In en, this message translates to:
  /// **'{source} is not measuring right now — the value shown comes from the other sensor.'**
  String cgmSourceFellBack(String source);

  /// No description provided for @cgmSourceDisagreement.
  ///
  /// In en, this message translates to:
  /// **'Sensors disagree: {lowerSource} {lowerValue} vs {higherSource} {higherValue} mmol/L.'**
  String cgmSourceDisagreement(String lowerSource, String lowerValue,
      String higherSource, String higherValue);

  /// No description provided for @cgmSourceDisagreementHint.
  ///
  /// In en, this message translates to:
  /// **'The gap is larger than ordinary sensor variation explains. Please confirm with a finger stick before dosing.'**
  String get cgmSourceDisagreementHint;

  /// No description provided for @day1EmptyMealsTitle.
  ///
  /// In en, this message translates to:
  /// **'Your food catalogue is still empty'**
  String get day1EmptyMealsTitle;

  /// No description provided for @day1EmptyMealsBody.
  ///
  /// In en, this message translates to:
  /// **'Add the meals you actually eat. Take the carbs from the package or from the food database — the app never guesses them.'**
  String get day1EmptyMealsBody;

  /// No description provided for @day1EmptyMealsAddOwn.
  ///
  /// In en, this message translates to:
  /// **'Add your own meal'**
  String get day1EmptyMealsAddOwn;

  /// No description provided for @day1EmptyMealsSearchDb.
  ///
  /// In en, this message translates to:
  /// **'Search the food database'**
  String get day1EmptyMealsSearchDb;

  /// No description provided for @day1NoSearchMatch.
  ///
  /// In en, this message translates to:
  /// **'Nothing matched your search. Try a shorter term, or add the meal yourself.'**
  String get day1NoSearchMatch;

  /// No description provided for @day1EmptyHistoryTitle.
  ///
  /// In en, this message translates to:
  /// **'Your log is still empty'**
  String get day1EmptyHistoryTitle;

  /// No description provided for @day1EmptyHistoryBody.
  ///
  /// In en, this message translates to:
  /// **'Glucose readings, meals and insulin doses will show up here. Start with the + button at the bottom.'**
  String get day1EmptyHistoryBody;

  /// No description provided for @day1FoodSearchHint.
  ///
  /// In en, this message translates to:
  /// **'Type a food name (at least 2 characters). We search Open Food Facts — carbs come from the product label, they are not estimates.'**
  String get day1FoodSearchHint;

  /// No description provided for @day1NoCategoriesHint.
  ///
  /// In en, this message translates to:
  /// **'Categories arrive with the first server sync. A meal can be saved without one.'**
  String get day1NoCategoriesHint;

  /// No description provided for @day1ExportNoDataWarning.
  ///
  /// In en, this message translates to:
  /// **'There is no data for the selected period — the report would be empty. Let the app collect at least a few days of glucose, meals and doses first.'**
  String get day1ExportNoDataWarning;

  /// No description provided for @day1EmptyPensBody.
  ///
  /// In en, this message translates to:
  /// **'Add a pen so the app can track the cartridge and compute insulin on board. Without a pen, doses are entered manually.'**
  String get day1EmptyPensBody;

  /// No description provided for @dataSourcesTitle.
  ///
  /// In en, this message translates to:
  /// **'My data sources'**
  String get dataSourcesTitle;

  /// No description provided for @dataSourcesHelp.
  ///
  /// In en, this message translates to:
  /// **'Tell us which devices you use. Sources you don\'t use aren\'t monitored, don\'t trigger alerts and don\'t appear in your overviews. You can turn them on anytime.'**
  String get dataSourcesHelp;

  /// No description provided for @dataSourcesLoadError.
  ///
  /// In en, this message translates to:
  /// **'The status of your sources couldn\'t be loaded right now.'**
  String get dataSourcesLoadError;

  /// No description provided for @dataSourcesRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get dataSourcesRetry;

  /// No description provided for @dataSourcesSaveError.
  ///
  /// In en, this message translates to:
  /// **'The change couldn\'t be saved. Please try again.'**
  String get dataSourcesSaveError;

  /// No description provided for @dataSourceIntentUse.
  ///
  /// In en, this message translates to:
  /// **'I use it'**
  String get dataSourceIntentUse;

  /// No description provided for @dataSourceIntentPause.
  ///
  /// In en, this message translates to:
  /// **'Pause monitoring'**
  String get dataSourceIntentPause;

  /// No description provided for @dataSourceIntentDontUse.
  ///
  /// In en, this message translates to:
  /// **'I don\'t use it'**
  String get dataSourceIntentDontUse;

  /// No description provided for @dataSourceStateOk.
  ///
  /// In en, this message translates to:
  /// **'Connected · data is arriving ({ago})'**
  String dataSourceStateOk(String ago);

  /// No description provided for @dataSourceStateStale.
  ///
  /// In en, this message translates to:
  /// **'Connected · no data since {date}'**
  String dataSourceStateStale(String date);

  /// No description provided for @dataSourceStateNeverArrived.
  ///
  /// In en, this message translates to:
  /// **'{days, plural, one{Connected for {days} day, no data has arrived yet} other{Connected for {days} days, no data has arrived yet}}'**
  String dataSourceStateNeverArrived(int days);

  /// No description provided for @dataSourceStatePending.
  ///
  /// In en, this message translates to:
  /// **'Connected · waiting for the first data'**
  String get dataSourceStatePending;

  /// No description provided for @dataSourceStateNotConnected.
  ///
  /// In en, this message translates to:
  /// **'You use it, but it isn\'t connected yet'**
  String get dataSourceStateNotConnected;

  /// No description provided for @dataSourceStateNotUsed.
  ///
  /// In en, this message translates to:
  /// **'Not in use'**
  String get dataSourceStateNotUsed;

  /// No description provided for @dataSourceStatePaused.
  ///
  /// In en, this message translates to:
  /// **'Monitoring paused'**
  String get dataSourceStatePaused;

  /// No description provided for @dataSourceStateUnknown.
  ///
  /// In en, this message translates to:
  /// **'Status can\'t be determined'**
  String get dataSourceStateUnknown;

  /// No description provided for @dataSourceConnectCta.
  ///
  /// In en, this message translates to:
  /// **'Connect'**
  String get dataSourceConnectCta;

  /// No description provided for @dataSourceHintCta.
  ///
  /// In en, this message translates to:
  /// **'What can I do?'**
  String get dataSourceHintCta;

  /// 'What can I do?' advice for server hint_key=oura_open_app (wearable registry). ARB key = dataSourceHint + CamelCase(hint_key); guarded by backend test test_data_sources_hint_i18n_2026_09_10.py.
  ///
  /// In en, this message translates to:
  /// **'Your Oura ring is connected, but no data arrived for the tracked period — opening the Oura app usually helps (the ring uploads to the cloud only after the app is opened).'**
  String get dataSourceHintOuraOpenApp;

  /// 'What can I do?' advice for server hint_key=garmin_check_widget.
  ///
  /// In en, this message translates to:
  /// **'Your Garmin watch is paired, but no data arrived for the tracked period — check that the GlucoBite widget is running on the watch and the phone has a connection.'**
  String get dataSourceHintGarminCheckWidget;

  /// 'What can I do?' advice for server hint_key=health_connect_pull_refresh.
  ///
  /// In en, this message translates to:
  /// **'Health Connect is enabled, but no data arrived for the tracked period — in GlucoBite open \"Data overview\" and pull down to refresh.'**
  String get dataSourceHintHealthConnectPullRefresh;

  /// No description provided for @dataSourceDontUseConfirmTitle.
  ///
  /// In en, this message translates to:
  /// **'Stop monitoring {label}?'**
  String dataSourceDontUseConfirmTitle(String label);

  /// No description provided for @dataSourceDontUseConfirmBody.
  ///
  /// In en, this message translates to:
  /// **'The device stays connected and your data stays in place. We\'ll just stop monitoring it and it won\'t appear in your overviews.'**
  String get dataSourceDontUseConfirmBody;

  /// No description provided for @dataSourceDontUseConfirmOk.
  ///
  /// In en, this message translates to:
  /// **'Stop monitoring'**
  String get dataSourceDontUseConfirmOk;

  /// No description provided for @dataSourceDontUseConfirmCancel.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get dataSourceDontUseConfirmCancel;

  /// No description provided for @wizardWearablesTitle.
  ///
  /// In en, this message translates to:
  /// **'Do you have a watch or a ring?'**
  String get wizardWearablesTitle;

  /// No description provided for @wizardWearablesBody.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite can add data from a Garmin watch, an Oura ring or Health Connect. Tick what you use — or skip this step, you can set it up anytime in Menu → Health & wearables.'**
  String get wizardWearablesBody;

  /// No description provided for @wizardWearablesNone.
  ///
  /// In en, this message translates to:
  /// **'None of these'**
  String get wizardWearablesNone;

  /// No description provided for @wizardWearablesSkip.
  ///
  /// In en, this message translates to:
  /// **'Skip'**
  String get wizardWearablesSkip;

  /// No description provided for @wizardWearablesSaveError.
  ///
  /// In en, this message translates to:
  /// **'Your choice couldn\'t be saved, but you can continue — you can set it up anytime in Menu → Health & wearables.'**
  String get wizardWearablesSaveError;

  /// No description provided for @dataSourceReceivingWhileNotUsed.
  ///
  /// In en, this message translates to:
  /// **'Data is arriving from this source, but it\'s set as not in use. Would you like to monitor it again?'**
  String get dataSourceReceivingWhileNotUsed;

  /// No description provided for @dataSourceReceivingWhilePaused.
  ///
  /// In en, this message translates to:
  /// **'{label} is sending data again. Would you like to resume monitoring?'**
  String dataSourceReceivingWhilePaused(String label);

  /// No description provided for @dataSourceReceivingCta.
  ///
  /// In en, this message translates to:
  /// **'Turn on'**
  String get dataSourceReceivingCta;

  /// No description provided for @dataSourceReceivingSince.
  ///
  /// In en, this message translates to:
  /// **'Last data: {ago}'**
  String dataSourceReceivingSince(String ago);

  /// No description provided for @exportUnusedSourcesTitle.
  ///
  /// In en, this message translates to:
  /// **'Include data from devices you don\'t use?'**
  String get exportUnusedSourcesTitle;

  /// No description provided for @exportUnusedSourcesBody.
  ///
  /// In en, this message translates to:
  /// **'This period contains data from a device you have set as not in use in the app. Decide whether your doctor should see it in this report.'**
  String get exportUnusedSourcesBody;

  /// No description provided for @exportUnusedSourcesItem.
  ///
  /// In en, this message translates to:
  /// **'{days, plural, one{{label} — {days} day with data} other{{label} — {days} days with data}}'**
  String exportUnusedSourcesItem(String label, int days);

  /// No description provided for @exportUnusedSourcesNote.
  ///
  /// In en, this message translates to:
  /// **'If you leave it out, the report will say so — your doctor won\'t see its contents, but will know that something is missing.'**
  String get exportUnusedSourcesNote;

  /// No description provided for @exportUnusedSourcesInclude.
  ///
  /// In en, this message translates to:
  /// **'Include'**
  String get exportUnusedSourcesInclude;

  /// No description provided for @exportUnusedSourcesExclude.
  ///
  /// In en, this message translates to:
  /// **'Leave out'**
  String get exportUnusedSourcesExclude;

  /// No description provided for @exportUnusedSourcesHint.
  ///
  /// In en, this message translates to:
  /// **'To change this permanently, go to Menu → Health & wearables. This choice applies to this report only.'**
  String get exportUnusedSourcesHint;

  /// No description provided for @sourceContradictionNotifTitle.
  ///
  /// In en, this message translates to:
  /// **'{label}: data is arriving, but you have it turned off'**
  String sourceContradictionNotifTitle(String label);

  /// No description provided for @sourceContradictionNotifBody.
  ///
  /// In en, this message translates to:
  /// **'You marked this device as not in use, yet data is still arriving from it. Open Health & wearables and decide what to do.'**
  String get sourceContradictionNotifBody;

  /// No description provided for @notifSourcesTitle.
  ///
  /// In en, this message translates to:
  /// **'Data sources'**
  String get notifSourcesTitle;

  /// No description provided for @notifSourcesSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Which sources we watch and alert you about when they stop sending data is set in Menu → Health & wearables.'**
  String get notifSourcesSubtitle;

  /// No description provided for @cgmTooOldTitle.
  ///
  /// In en, this message translates to:
  /// **'No current glucose'**
  String get cgmTooOldTitle;

  /// No description provided for @cgmTooOldWhy.
  ///
  /// In en, this message translates to:
  /// **'We are not showing a number — glucose can change completely in that time.'**
  String get cgmTooOldWhy;

  /// No description provided for @cgmTooOldLast.
  ///
  /// In en, this message translates to:
  /// **'Last value: {age} · {source}'**
  String cgmTooOldLast(String age, String source);

  /// No description provided for @cgmTooOldLastNoSource.
  ///
  /// In en, this message translates to:
  /// **'Last value: {age}'**
  String cgmTooOldLastNoSource(String age);

  /// No description provided for @cgmTooOldUnknownAge.
  ///
  /// In en, this message translates to:
  /// **'We do not know how old the last value is.'**
  String get cgmTooOldUnknownAge;

  /// No description provided for @cgmTooOldAction.
  ///
  /// In en, this message translates to:
  /// **'Please check the sensor and your CGM service login.'**
  String get cgmTooOldAction;

  /// No description provided for @cgmTooOldAlarmsNote.
  ///
  /// In en, this message translates to:
  /// **'Without sensor readings we cannot warn you about low or high glucose. Rely on your sensor app and its alarms.'**
  String get cgmTooOldAlarmsNote;

  /// No description provided for @cgmAgeMinutes.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} minute ago} other{{count} minutes ago}}'**
  String cgmAgeMinutes(int count);

  /// No description provided for @cgmAgeHours.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} hour ago} other{{count} hours ago}}'**
  String cgmAgeHours(int count);

  /// No description provided for @cgmAgeDays.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} day ago} other{{count} days ago}}'**
  String cgmAgeDays(int count);

  /// No description provided for @myDataTitle.
  ///
  /// In en, this message translates to:
  /// **'My data and account'**
  String get myDataTitle;

  /// No description provided for @myDataSectionExport.
  ///
  /// In en, this message translates to:
  /// **'Data export'**
  String get myDataSectionExport;

  /// No description provided for @myDataExportZipTitle.
  ///
  /// In en, this message translates to:
  /// **'Download all my data (ZIP)'**
  String get myDataExportZipTitle;

  /// No description provided for @myDataExportZipSubtitle.
  ///
  /// In en, this message translates to:
  /// **'A complete copy: glucose readings, insulin doses, meals, measurements, meal photos and uploaded medical documents.'**
  String get myDataExportZipSubtitle;

  /// No description provided for @myDataExportJsonTitle.
  ///
  /// In en, this message translates to:
  /// **'Download as JSON (without photos)'**
  String get myDataExportJsonTitle;

  /// No description provided for @myDataExportJsonSubtitle.
  ///
  /// In en, this message translates to:
  /// **'A single text file — for further processing.'**
  String get myDataExportJsonSubtitle;

  /// No description provided for @myDataExportNote.
  ///
  /// In en, this message translates to:
  /// **'The export is built on the server; with a long history it can take several minutes. Keep the app open.'**
  String get myDataExportNote;

  /// No description provided for @myDataQuarantineNote.
  ///
  /// In en, this message translates to:
  /// **'There is also {size} of old data on this phone that could not be opened. The app deletes it automatically 30 days after setting it aside — you do not have to do anything.'**
  String myDataQuarantineNote(String size);

  /// No description provided for @myDataSectionAccount.
  ///
  /// In en, this message translates to:
  /// **'Account'**
  String get myDataSectionAccount;

  /// No description provided for @myDataDeactivateTileTitle.
  ///
  /// In en, this message translates to:
  /// **'Temporarily deactivate account'**
  String get myDataDeactivateTileTitle;

  /// No description provided for @myDataDeactivateTileSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Reversible. Sign-in and syncing stop, your data stays.'**
  String get myDataDeactivateTileSubtitle;

  /// No description provided for @myDataDeleteTileTitle.
  ///
  /// In en, this message translates to:
  /// **'Permanently delete account and all data'**
  String get myDataDeleteTileTitle;

  /// No description provided for @myDataDeleteTileSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Data disappears for good. It cannot be undone or restored from a backup.'**
  String get myDataDeleteTileSubtitle;

  /// No description provided for @myDataExportProgressBuilding.
  ///
  /// In en, this message translates to:
  /// **'Building the export on the server…'**
  String get myDataExportProgressBuilding;

  /// No description provided for @myDataExportProgressDownloading.
  ///
  /// In en, this message translates to:
  /// **'Downloading… {received} MB'**
  String myDataExportProgressDownloading(String received);

  /// No description provided for @myDataExportProgressDownloadingOf.
  ///
  /// In en, this message translates to:
  /// **'Downloading… {received} MB of {total} MB'**
  String myDataExportProgressDownloadingOf(String received, String total);

  /// No description provided for @myDataExportShareSubject.
  ///
  /// In en, this message translates to:
  /// **'Export of my GlucoBite data'**
  String get myDataExportShareSubject;

  /// No description provided for @myDataExportDone.
  ///
  /// In en, this message translates to:
  /// **'Export finished ({size}). Save it somewhere permanent — the file on the phone is only temporary.'**
  String myDataExportDone(String size);

  /// No description provided for @myDataExportNotSaved.
  ///
  /// In en, this message translates to:
  /// **'Export not saved — the share sheet was closed without saving. If you want it, run the export again.'**
  String get myDataExportNotSaved;

  /// No description provided for @myDataExportUnknown.
  ///
  /// In en, this message translates to:
  /// **'Export ready ({size}), but we don\'t know whether it was saved — the phone didn\'t say. Check that you have the file.'**
  String myDataExportUnknown(String size);

  /// No description provided for @myDataExportFailed.
  ///
  /// In en, this message translates to:
  /// **'Export failed: {error}'**
  String myDataExportFailed(String error);

  /// No description provided for @myDataDeactivateDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Temporarily deactivate the account?'**
  String get myDataDeactivateDialogTitle;

  /// No description provided for @myDataDeactivateDialogBody.
  ///
  /// In en, this message translates to:
  /// **'The account will be locked: signing in will not be possible and syncing with the server stops. YOUR DATA STAYS — your server\'s administrator can enable the account again.\n\nNote: notifications computed by the server (e.g. hypoglycaemia risk, night pattern) will stop too.'**
  String get myDataDeactivateDialogBody;

  /// No description provided for @myDataDeactivateDialogConfirm.
  ///
  /// In en, this message translates to:
  /// **'Deactivate'**
  String get myDataDeactivateDialogConfirm;

  /// No description provided for @myDataDeactivateFailed.
  ///
  /// In en, this message translates to:
  /// **'Deactivation failed: {error}'**
  String myDataDeactivateFailed(String error);

  /// No description provided for @myDataDeleteProgress.
  ///
  /// In en, this message translates to:
  /// **'Deleting the account and all data…'**
  String get myDataDeleteProgress;

  /// No description provided for @myDataDeleteDone.
  ///
  /// In en, this message translates to:
  /// **'The account and all data have been deleted ({rows} records, {files} files).'**
  String myDataDeleteDone(int rows, int files);

  /// No description provided for @myDataDeleteErrorWrongPassword.
  ///
  /// In en, this message translates to:
  /// **'Wrong password — the account was NOT deleted. Please try again.'**
  String get myDataDeleteErrorWrongPassword;

  /// No description provided for @myDataDeleteErrorTooManyAttempts.
  ///
  /// In en, this message translates to:
  /// **'Too many attempts. Wait a minute and try again.'**
  String get myDataDeleteErrorTooManyAttempts;

  /// No description provided for @myDataDeleteErrorMissingConfirmation.
  ///
  /// In en, this message translates to:
  /// **'Confirmation missing — the account was NOT deleted.'**
  String get myDataDeleteErrorMissingConfirmation;

  /// No description provided for @myDataDeleteErrorGeneric.
  ///
  /// In en, this message translates to:
  /// **'Deletion failed ({error}). The account is unchanged.'**
  String myDataDeleteErrorGeneric(String error);

  /// No description provided for @myDataErrorConnection.
  ///
  /// In en, this message translates to:
  /// **'connection error'**
  String get myDataErrorConnection;

  /// No description provided for @myDataDeleteWarningTitle.
  ///
  /// In en, this message translates to:
  /// **'What deleting will irreversibly destroy'**
  String get myDataDeleteWarningTitle;

  /// No description provided for @myDataDeleteWarningIntro.
  ///
  /// In en, this message translates to:
  /// **'This is not just closing an account. You will lose:'**
  String get myDataDeleteWarningIntro;

  /// No description provided for @myDataDeleteWarningAlarmsTitle.
  ///
  /// In en, this message translates to:
  /// **'Notifications and alarms'**
  String get myDataDeleteWarningAlarmsTitle;

  /// No description provided for @myDataDeleteWarningAlarmsBody.
  ///
  /// In en, this message translates to:
  /// **'They will stop working — including night-time low glucose alarms.'**
  String get myDataDeleteWarningAlarmsBody;

  /// No description provided for @myDataDeleteWarningHistoryTitle.
  ///
  /// In en, this message translates to:
  /// **'Your whole history'**
  String get myDataDeleteWarningHistoryTitle;

  /// No description provided for @myDataDeleteWarningHistoryBody.
  ///
  /// In en, this message translates to:
  /// **'Glucose readings, insulin doses, meals, blood pressure, HbA1c, weight, photos and uploaded medical documents. It cannot be restored, not even from a backup.'**
  String get myDataDeleteWarningHistoryBody;

  /// No description provided for @myDataDeleteWarningDoctorTitle.
  ///
  /// In en, this message translates to:
  /// **'Materials for your doctor'**
  String get myDataDeleteWarningDoctorTitle;

  /// No description provided for @myDataDeleteWarningDoctorBody.
  ///
  /// In en, this message translates to:
  /// **'Reports and statistics are calculated from your history — after deletion there is nothing to build them from.'**
  String get myDataDeleteWarningDoctorBody;

  /// No description provided for @myDataDeleteWarningLearnedTitle.
  ///
  /// In en, this message translates to:
  /// **'Learned dosing'**
  String get myDataDeleteWarningLearnedTitle;

  /// No description provided for @myDataDeleteWarningLearnedBody.
  ///
  /// In en, this message translates to:
  /// **'The calculator learns from your meal history. After deletion it starts from scratch.'**
  String get myDataDeleteWarningLearnedBody;

  /// No description provided for @myDataDeleteWarningRecommendation.
  ///
  /// In en, this message translates to:
  /// **'Recommendation: export your data first (on the previous screen, \"Download all my data\"). After deletion that is no longer possible.\n\nIf you only want to take a break, use TEMPORARY DEACTIVATION instead — that one is reversible.'**
  String get myDataDeleteWarningRecommendation;

  /// No description provided for @myDataDeleteWarningContinue.
  ///
  /// In en, this message translates to:
  /// **'I understand, continue'**
  String get myDataDeleteWarningContinue;

  /// No description provided for @myDataDeleteConfirmTitle.
  ///
  /// In en, this message translates to:
  /// **'Final step'**
  String get myDataDeleteConfirmTitle;

  /// No description provided for @myDataDeleteConfirmPrompt.
  ///
  /// In en, this message translates to:
  /// **'To confirm, type the word {word} in capital letters and enter your password.'**
  String myDataDeleteConfirmPrompt(String word);

  /// No description provided for @myDataDeleteConfirmWordLabel.
  ///
  /// In en, this message translates to:
  /// **'Type: {word}'**
  String myDataDeleteConfirmWordLabel(String word);

  /// No description provided for @myDataDeleteConfirmPasswordLabel.
  ///
  /// In en, this message translates to:
  /// **'Your password'**
  String get myDataDeleteConfirmPasswordLabel;

  /// No description provided for @myDataDeleteConfirmSubmit.
  ///
  /// In en, this message translates to:
  /// **'Delete permanently'**
  String get myDataDeleteConfirmSubmit;

  /// No description provided for @cgmSupplementNote.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite is an add-on. Your main alarms come from your sensor\'s own app — keep them switched on.'**
  String get cgmSupplementNote;

  /// No description provided for @alarmChannelMutedTitle.
  ///
  /// In en, this message translates to:
  /// **'The hypo alarm channel is muted in system settings'**
  String get alarmChannelMutedTitle;

  /// No description provided for @alarmNotificationsDisabledTitle.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite notifications are turned off in system settings'**
  String get alarmNotificationsDisabledTitle;

  /// No description provided for @alarmChannelMutedBody.
  ///
  /// In en, this message translates to:
  /// **'The low glucose alarm would sound quietly or not at all. GlucoBite does not change your settings — turn the channel\'s sound and importance back on in system settings.'**
  String get alarmChannelMutedBody;

  /// No description provided for @alarmChannelMutedOpen.
  ///
  /// In en, this message translates to:
  /// **'Open channel settings'**
  String get alarmChannelMutedOpen;

  /// No description provided for @sensorHubTitle.
  ///
  /// In en, this message translates to:
  /// **'Sensors (CGM)'**
  String get sensorHubTitle;

  /// No description provided for @sensorHubCgmSection.
  ///
  /// In en, this message translates to:
  /// **'CGM sensors'**
  String get sensorHubCgmSection;

  /// No description provided for @sensorHubPrioritySection.
  ///
  /// In en, this message translates to:
  /// **'Source priority'**
  String get sensorHubPrioritySection;

  /// No description provided for @sensorHubConnectedPolling.
  ///
  /// In en, this message translates to:
  /// **'Connected · monitoring active'**
  String get sensorHubConnectedPolling;

  /// No description provided for @sensorCardTrackingTitle.
  ///
  /// In en, this message translates to:
  /// **'Sensor lifetime tracking'**
  String get sensorCardTrackingTitle;

  /// No description provided for @sensorCardTrackingIntro.
  ///
  /// In en, this message translates to:
  /// **'Record the replacement and the app will count how many days the sensor has left — so you know whether to take a spare on a trip.'**
  String get sensorCardTrackingIntro;

  /// No description provided for @sensorCardReplacedNow.
  ///
  /// In en, this message translates to:
  /// **'Replaced now'**
  String get sensorCardReplacedNow;

  /// No description provided for @sensorCardAddAnother.
  ///
  /// In en, this message translates to:
  /// **'Add another sensor'**
  String get sensorCardAddAnother;

  /// No description provided for @sensorCardDetected.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp reports a sensor applied on {date}.'**
  String sensorCardDetected(String date);

  /// No description provided for @sensorCardDetectedSerial.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp reports a sensor applied on {date} (No. {serial}).'**
  String sensorCardDetectedSerial(String date, String serial);

  /// No description provided for @sensorCardNotNow.
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get sensorCardNotNow;

  /// No description provided for @sensorCardUse.
  ///
  /// In en, this message translates to:
  /// **'Use'**
  String get sensorCardUse;

  /// No description provided for @sensorCardAppliedLifetime.
  ///
  /// In en, this message translates to:
  /// **'Applied {date} · lifetime {days} days'**
  String sensorCardAppliedLifetime(String date, int days);

  /// No description provided for @sensorCardEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get sensorCardEdit;

  /// No description provided for @sensorCardSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not save the replacement'**
  String get sensorCardSaveFailed;

  /// No description provided for @sensorCardSheetTitleEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit sensor'**
  String get sensorCardSheetTitleEdit;

  /// No description provided for @sensorCardSheetTitleAdd.
  ///
  /// In en, this message translates to:
  /// **'Another sensor'**
  String get sensorCardSheetTitleAdd;

  /// No description provided for @sensorCardSheetTitleChange.
  ///
  /// In en, this message translates to:
  /// **'Sensor replacement'**
  String get sensorCardSheetTitleChange;

  /// No description provided for @sensorCardSheetAddHint.
  ///
  /// In en, this message translates to:
  /// **'ANOTHER sensor will be added next to the one already running. Each keeps counting its own lifetime; the existing one will not be ended.'**
  String get sensorCardSheetAddHint;

  /// No description provided for @sensorCardSheetCheckHint.
  ///
  /// In en, this message translates to:
  /// **'Check the application time and lifetime — the app uses them to count how many days are left.'**
  String get sensorCardSheetCheckHint;

  /// No description provided for @sensorCardAppliedAt.
  ///
  /// In en, this message translates to:
  /// **'Applied: {date}'**
  String sensorCardAppliedAt(String date);

  /// No description provided for @sensorCardLifetimeDaysLabel.
  ///
  /// In en, this message translates to:
  /// **'Lifetime (days)'**
  String get sensorCardLifetimeDaysLabel;

  /// No description provided for @sensorCardEndsAt.
  ///
  /// In en, this message translates to:
  /// **'Ends {date}'**
  String sensorCardEndsAt(String date);

  /// No description provided for @sensorCardAddSensor.
  ///
  /// In en, this message translates to:
  /// **'Add sensor'**
  String get sensorCardAddSensor;

  /// No description provided for @sensorCardRecordChange.
  ///
  /// In en, this message translates to:
  /// **'Record replacement'**
  String get sensorCardRecordChange;

  /// No description provided for @sensorCardSupplyDeducted.
  ///
  /// In en, this message translates to:
  /// **'1 pc deducted from supplies'**
  String get sensorCardSupplyDeducted;

  /// No description provided for @sensorCardSupplyDeductFailed.
  ///
  /// In en, this message translates to:
  /// **'Deducting from supplies failed'**
  String get sensorCardSupplyDeductFailed;

  /// No description provided for @sensorCardSupplyStock.
  ///
  /// In en, this message translates to:
  /// **'{name} — {qty} pcs in stock'**
  String sensorCardSupplyStock(String name, int qty);

  /// No description provided for @sensorCardSupplyDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'Deduct 1 sensor from supplies?'**
  String get sensorCardSupplyDialogTitle;

  /// No description provided for @sensorCardSupplyDialogBody.
  ///
  /// In en, this message translates to:
  /// **'If you have already deducted it from supplies manually, tap “No, thanks” — so it is not deducted twice.'**
  String get sensorCardSupplyDialogBody;

  /// No description provided for @sensorCardNoThanks.
  ///
  /// In en, this message translates to:
  /// **'No, thanks'**
  String get sensorCardNoThanks;

  /// No description provided for @sensorCardDeductOne.
  ///
  /// In en, this message translates to:
  /// **'Deduct 1'**
  String get sensorCardDeductOne;

  /// No description provided for @sensorSessionOverdueSuperseded.
  ///
  /// In en, this message translates to:
  /// **'Lifetime expired — the sensor no longer reports data'**
  String get sensorSessionOverdueSuperseded;

  /// No description provided for @sensorSessionOverdueForgot.
  ///
  /// In en, this message translates to:
  /// **'Lifetime expired — you may have forgotten to record the replacement'**
  String get sensorSessionOverdueForgot;

  /// No description provided for @sensorSessionEndsWithinHour.
  ///
  /// In en, this message translates to:
  /// **'The sensor ends within an hour'**
  String get sensorSessionEndsWithinHour;

  /// No description provided for @sensorSessionHoursLeft.
  ///
  /// In en, this message translates to:
  /// **'{hours} h left on the sensor'**
  String sensorSessionHoursLeft(int hours);

  /// No description provided for @sensorSessionExactDaysLeft.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{Exactly {count} day left on the sensor} other{Exactly {count} days left on the sensor}}'**
  String sensorSessionExactDaysLeft(int count);

  /// No description provided for @sensorSessionDaysHoursLeft.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} day and {hours} h left on the sensor} other{{count} days and {hours} h left on the sensor}}'**
  String sensorSessionDaysHoursLeft(int count, int hours);

  /// No description provided for @sensorSessionDaysLeft.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} day left on the sensor} other{{count} days left on the sensor}}'**
  String sensorSessionDaysLeft(int count);

  /// No description provided for @sensorSessionEndsAt.
  ///
  /// In en, this message translates to:
  /// **'ends {day}/{month} at {time}'**
  String sensorSessionEndsAt(int day, int month, String time);

  /// No description provided for @sensorSessionEndedAt.
  ///
  /// In en, this message translates to:
  /// **'lifetime ended {day}/{month} at {time}'**
  String sensorSessionEndedAt(int day, int month, String time);

  /// No description provided for @sensorStatusAppliedEnds.
  ///
  /// In en, this message translates to:
  /// **'Applied {date} · {ends}'**
  String sensorStatusAppliedEnds(String date, String ends);

  /// No description provided for @cgmPriorityPendingUpload.
  ///
  /// In en, this message translates to:
  /// **'The choice applies on this phone (including alarms). It will be sent to the server once there is a connection.'**
  String get cgmPriorityPendingUpload;

  /// No description provided for @sensorDexcomRegion.
  ///
  /// In en, this message translates to:
  /// **'Region'**
  String get sensorDexcomRegion;

  /// No description provided for @sensorDexcomRegionJapan.
  ///
  /// In en, this message translates to:
  /// **'Japan'**
  String get sensorDexcomRegionJapan;

  /// No description provided for @sensorDexcomRegionEu.
  ///
  /// In en, this message translates to:
  /// **'EU (outside the USA)'**
  String get sensorDexcomRegionEu;

  /// No description provided for @sensorDexcomStatus.
  ///
  /// In en, this message translates to:
  /// **'Status'**
  String get sensorDexcomStatus;

  /// No description provided for @sensorDexcomPollingActive.
  ///
  /// In en, this message translates to:
  /// **'Monitoring active'**
  String get sensorDexcomPollingActive;

  /// No description provided for @sensorDexcomConnectedPollingStopped.
  ///
  /// In en, this message translates to:
  /// **'Connected (monitoring stopped)'**
  String get sensorDexcomConnectedPollingStopped;

  /// No description provided for @sensorDexcomSession.
  ///
  /// In en, this message translates to:
  /// **'Session'**
  String get sensorDexcomSession;

  /// No description provided for @sensorDexcomLoggedIn.
  ///
  /// In en, this message translates to:
  /// **'Signed in'**
  String get sensorDexcomLoggedIn;

  /// No description provided for @sensorDexcomRenewOnNextFetch.
  ///
  /// In en, this message translates to:
  /// **'Will be renewed on the next download'**
  String get sensorDexcomRenewOnNextFetch;

  /// No description provided for @sensorDexcomLastFetch.
  ///
  /// In en, this message translates to:
  /// **'Last download'**
  String get sensorDexcomLastFetch;

  /// No description provided for @sensorDexcomNoneYet.
  ///
  /// In en, this message translates to:
  /// **'None yet'**
  String get sensorDexcomNoneYet;

  /// No description provided for @sensorDexcomLastError.
  ///
  /// In en, this message translates to:
  /// **'Last error'**
  String get sensorDexcomLastError;

  /// 1.51.0: human sentence instead of raw library error on the Dexcom page (bad credentials).
  ///
  /// In en, this message translates to:
  /// **'Dexcom rejected the login details. Check the Dexcom (Share) user name and password.'**
  String get dexcomChybaUdaje;

  /// No description provided for @dexcomChybaRelace.
  ///
  /// In en, this message translates to:
  /// **'The Dexcom login expired. The app will sign in again by itself.'**
  String get dexcomChybaRelace;

  /// No description provided for @dexcomChybaServer.
  ///
  /// In en, this message translates to:
  /// **'The Dexcom server returned an error (HTTP {code}). The app will try again shortly; if it persists, check the user name and password.'**
  String dexcomChybaServer(String code);

  /// No description provided for @dexcomChybaCasovac.
  ///
  /// In en, this message translates to:
  /// **'The Dexcom server did not respond in time. The app will try again shortly.'**
  String get dexcomChybaCasovac;

  /// No description provided for @dexcomChybaSit.
  ///
  /// In en, this message translates to:
  /// **'Could not reach the Dexcom server (check the internet connection). The app will try again shortly.'**
  String get dexcomChybaSit;

  /// No description provided for @dexcomChybaZmenaUctu.
  ///
  /// In en, this message translates to:
  /// **'The Dexcom connection was interrupted by an account change. Connect Dexcom again.'**
  String get dexcomChybaZmenaUctu;

  /// No description provided for @dexcomChybaJina.
  ///
  /// In en, this message translates to:
  /// **'The connection to Dexcom failed. The app will try again shortly.'**
  String get dexcomChybaJina;

  /// No description provided for @sensorDexcomApplied.
  ///
  /// In en, this message translates to:
  /// **'Applied'**
  String get sensorDexcomApplied;

  /// No description provided for @sensorDexcomEnd.
  ///
  /// In en, this message translates to:
  /// **'End'**
  String get sensorDexcomEnd;

  /// No description provided for @sensorDexcomLastReadings.
  ///
  /// In en, this message translates to:
  /// **'Latest readings'**
  String get sensorDexcomLastReadings;

  /// No description provided for @sensorDexcomStatsToday.
  ///
  /// In en, this message translates to:
  /// **'Today\'s statistics (Dexcom)'**
  String get sensorDexcomStatsToday;

  /// No description provided for @sensorDexcomRefresh.
  ///
  /// In en, this message translates to:
  /// **'Refresh'**
  String get sensorDexcomRefresh;

  /// No description provided for @sensorDexcomShareInfo.
  ///
  /// In en, this message translates to:
  /// **'Dexcom Share does not provide the sensor serial number or sensor activation/expiry (only Libre via NFC does). Share provides glucose, trend and measurement time — and GlucoBite polls these ~1× per minute from the Dexcom cloud. The lifetime countdown therefore runs from the recorded replacement (Sensors → Sensor lifetime), just like with Libre.'**
  String get sensorDexcomShareInfo;

  /// No description provided for @sensorLibreStatus.
  ///
  /// In en, this message translates to:
  /// **'Status'**
  String get sensorLibreStatus;

  /// No description provided for @sensorLibreOnePersonWarning.
  ///
  /// In en, this message translates to:
  /// **'One LibreLinkUp account = one person. If the account follows more people, choose the right one — someone else\'s glucose would feed into alarms and doses.'**
  String get sensorLibreOnePersonWarning;

  /// No description provided for @sensorLibrePatientMissing.
  ///
  /// In en, this message translates to:
  /// **'The followed person is no longer in the LibreLinkUp account — Libre data is not being used. Disconnect the account and connect it again, choosing the person.'**
  String get sensorLibrePatientMissing;

  /// No description provided for @sensorLibreServerPatientMissing.
  ///
  /// In en, this message translates to:
  /// **'Server backup: the followed person is no longer in the LibreLinkUp account — data is not being used. Disconnect the account and connect it again, choosing the person.'**
  String get sensorLibreServerPatientMissing;

  /// No description provided for @sensorLibreServerSelectionRequired.
  ///
  /// In en, this message translates to:
  /// **'Server backup: the LibreLinkUp account follows more people and nobody is selected — data is not being used. Disconnect the account and connect it again, choosing the person.'**
  String get sensorLibreServerSelectionRequired;

  /// No description provided for @sensorLibreConfirmPatient.
  ///
  /// In en, this message translates to:
  /// **'This LibreLinkUp account follows more people. Confirm who GlucoBite should follow.'**
  String get sensorLibreConfirmPatient;

  /// No description provided for @sensorLibreServerDisconnectFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not disconnect on the server'**
  String get sensorLibreServerDisconnectFailed;

  /// No description provided for @sensorLibreRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get sensorLibreRetry;

  /// No description provided for @sensorLibreChoosePerson.
  ///
  /// In en, this message translates to:
  /// **'Choose person'**
  String get sensorLibreChoosePerson;

  /// No description provided for @sensorLibreNothingSaved.
  ///
  /// In en, this message translates to:
  /// **'Nothing was saved — the account will not connect without choosing a person.'**
  String get sensorLibreNothingSaved;

  /// No description provided for @sensorLibreServerBackupDisconnected.
  ///
  /// In en, this message translates to:
  /// **'Server backup disconnected.'**
  String get sensorLibreServerBackupDisconnected;

  /// No description provided for @sensorLibreWhoToFollow.
  ///
  /// In en, this message translates to:
  /// **'Who should GlucoBite follow?'**
  String get sensorLibreWhoToFollow;

  /// No description provided for @sensorLibrePatientNotFound.
  ///
  /// In en, this message translates to:
  /// **'The chosen person is not in the account — choose again.'**
  String get sensorLibrePatientNotFound;

  /// No description provided for @sensorLibreFollow.
  ///
  /// In en, this message translates to:
  /// **'Follow'**
  String get sensorLibreFollow;

  /// No description provided for @sensorLibreLoginFailed.
  ///
  /// In en, this message translates to:
  /// **'Connecting LibreLinkUp failed — nothing has changed, try again.'**
  String get sensorLibreLoginFailed;

  /// No description provided for @suppliesStatsDailyUse.
  ///
  /// In en, this message translates to:
  /// **'~{amount} U/day'**
  String suppliesStatsDailyUse(String amount);

  /// No description provided for @suppliesStatsRapidInsulin.
  ///
  /// In en, this message translates to:
  /// **'rapid-acting insulin'**
  String get suppliesStatsRapidInsulin;

  /// No description provided for @suppliesStatsLongInsulin.
  ///
  /// In en, this message translates to:
  /// **'long-acting insulin'**
  String get suppliesStatsLongInsulin;

  /// No description provided for @supplyStockSaveError.
  ///
  /// In en, this message translates to:
  /// **'Could not save to supplies'**
  String get supplyStockSaveError;

  /// No description provided for @supplyStockTitle.
  ///
  /// In en, this message translates to:
  /// **'Add to supplies'**
  String get supplyStockTitle;

  /// No description provided for @supplyStockSensorQuestion.
  ///
  /// In en, this message translates to:
  /// **'How many spare sensors do you have in stock (besides the one you are wearing)?'**
  String get supplyStockSensorQuestion;

  /// No description provided for @supplyStockInsulinQuestion.
  ///
  /// In en, this message translates to:
  /// **'How many spare pens / cartridges do you have in stock?'**
  String get supplyStockInsulinQuestion;

  /// No description provided for @supplyStockTypeRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid-acting'**
  String get supplyStockTypeRapid;

  /// No description provided for @supplyStockTypeLong.
  ///
  /// In en, this message translates to:
  /// **'Long-acting'**
  String get supplyStockTypeLong;

  /// No description provided for @supplyStockSensorQuantity.
  ///
  /// In en, this message translates to:
  /// **'Spare sensors'**
  String get supplyStockSensorQuantity;

  /// No description provided for @supplyStockInsulinQuantity.
  ///
  /// In en, this message translates to:
  /// **'Spare pens / cartridges'**
  String get supplyStockInsulinQuantity;

  /// No description provided for @supplyStockEmptyError.
  ///
  /// In en, this message translates to:
  /// **'Without a quantity the supply cannot be tracked'**
  String get supplyStockEmptyError;

  /// No description provided for @supplyStockDaysPerSensor.
  ///
  /// In en, this message translates to:
  /// **'Days per sensor'**
  String get supplyStockDaysPerSensor;

  /// No description provided for @supplyStockUnitsPerPen.
  ///
  /// In en, this message translates to:
  /// **'IU per pen'**
  String get supplyStockUnitsPerPen;

  /// No description provided for @supplyStockThresholdCount.
  ///
  /// In en, this message translates to:
  /// **'Alert at ≤ pcs'**
  String get supplyStockThresholdCount;

  /// No description provided for @supplyStockThresholdDays.
  ///
  /// In en, this message translates to:
  /// **'Alert at ≤ days'**
  String get supplyStockThresholdDays;

  /// No description provided for @supplyStockEmptyNote.
  ///
  /// In en, this message translates to:
  /// **'Without a quantity, no tracking will be set up.'**
  String get supplyStockEmptyNote;

  /// No description provided for @supplyStockNotNow.
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get supplyStockNotNow;

  /// No description provided for @supplyStockConfirm.
  ///
  /// In en, this message translates to:
  /// **'Add to stock'**
  String get supplyStockConfirm;

  /// No description provided for @suppliesRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get suppliesRetry;

  /// No description provided for @suppliesRestockButton.
  ///
  /// In en, this message translates to:
  /// **'Restocked'**
  String get suppliesRestockButton;

  /// No description provided for @suppliesDailyUse.
  ///
  /// In en, this message translates to:
  /// **'usage ~{amount} U/day'**
  String suppliesDailyUse(String amount);

  /// No description provided for @suppliesTypeRapid.
  ///
  /// In en, this message translates to:
  /// **'rapid-acting'**
  String get suppliesTypeRapid;

  /// No description provided for @suppliesTypeLong.
  ///
  /// In en, this message translates to:
  /// **'long-acting'**
  String get suppliesTypeLong;

  /// No description provided for @suppliesSensorType.
  ///
  /// In en, this message translates to:
  /// **'Sensor type'**
  String get suppliesSensorType;

  /// No description provided for @suppliesSelectSensor.
  ///
  /// In en, this message translates to:
  /// **'Select a sensor'**
  String get suppliesSelectSensor;

  /// No description provided for @suppliesPrefillFromPen.
  ///
  /// In en, this message translates to:
  /// **'Prefill from pen (optional)'**
  String get suppliesPrefillFromPen;

  /// No description provided for @suppliesSelectInsulin.
  ///
  /// In en, this message translates to:
  /// **'Select an insulin'**
  String get suppliesSelectInsulin;

  /// No description provided for @suppliesRestockTitle.
  ///
  /// In en, this message translates to:
  /// **'I restocked supplies'**
  String get suppliesRestockTitle;

  /// No description provided for @suppliesRestockQuestion.
  ///
  /// In en, this message translates to:
  /// **'How many items did you add?'**
  String get suppliesRestockQuestion;

  /// No description provided for @suppliesRestockConfirm.
  ///
  /// In en, this message translates to:
  /// **'Restock'**
  String get suppliesRestockConfirm;

  /// No description provided for @penScanTimeoutRetry.
  ///
  /// In en, this message translates to:
  /// **'Timed out — please try again'**
  String get penScanTimeoutRetry;

  /// No description provided for @penScanUnknownPen.
  ///
  /// In en, this message translates to:
  /// **'Unknown pen — add it first so the doses are saved with the correct insulin type.'**
  String get penScanUnknownPen;

  /// No description provided for @penScanTagLost.
  ///
  /// In en, this message translates to:
  /// **'The pen disconnected during reading (the NFC connection was interrupted). Keep the pen against the phone until reading finishes. If there is no new dose on the pen, there is nothing to read.'**
  String get penScanTagLost;

  /// No description provided for @penScanDialToZero.
  ///
  /// In en, this message translates to:
  /// **'Set the dose dial on the pen to zero (0) and try again.'**
  String get penScanDialToZero;

  /// No description provided for @penScanReadFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not read the pen. Please check:\n• Hold the pen closer to the NFC reader\n• Set the dial to 0\n• Try rotating or moving the pen'**
  String get penScanReadFailed;

  /// No description provided for @penScanLoadedDoses.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{✅ Loaded {count} dose} other{✅ Loaded {count} doses}}'**
  String penScanLoadedDoses(int count);

  /// No description provided for @penScanNoDosesTip.
  ///
  /// In en, this message translates to:
  /// **'Tip: Turn the dose dial to 0 and hold the pen closer to the NFC reader.'**
  String get penScanNoDosesTip;

  /// No description provided for @penScanDuplicatesSkipped.
  ///
  /// In en, this message translates to:
  /// **'({count} skipped — duplicates)'**
  String penScanDuplicatesSkipped(int count);

  /// No description provided for @penScanPrimeHint.
  ///
  /// In en, this message translates to:
  /// **'Two identical entries within a minute — one is most likely a pen priming shot, mark it.'**
  String get penScanPrimeHint;

  /// No description provided for @insulinEntrySaveFailed.
  ///
  /// In en, this message translates to:
  /// **'The dose could not be saved. Try again.'**
  String get insulinEntrySaveFailed;

  /// No description provided for @insulinEntrySavedSyncLater.
  ///
  /// In en, this message translates to:
  /// **'Dose saved, it will be sent to the server later.'**
  String get insulinEntrySavedSyncLater;

  /// No description provided for @insulinEntryDateInFuture.
  ///
  /// In en, this message translates to:
  /// **'The date cannot be in the future.'**
  String get insulinEntryDateInFuture;

  /// No description provided for @insulinEntryDaysAgo.
  ///
  /// In en, this message translates to:
  /// **'{days} days ago'**
  String insulinEntryDaysAgo(int days);

  /// No description provided for @insulinEntryNewNeedle.
  ///
  /// In en, this message translates to:
  /// **'New needle'**
  String get insulinEntryNewNeedle;

  /// No description provided for @insulinEntryNewNeedleDesc.
  ///
  /// In en, this message translates to:
  /// **'This dose is the first injection with a new needle.'**
  String get insulinEntryNewNeedleDesc;

  /// No description provided for @insulinStatsShortenedPeriod.
  ///
  /// In en, this message translates to:
  /// **'ℹ️ Only the last {days} days — a longer period would clutter the chart and make it unreadable.'**
  String insulinStatsShortenedPeriod(int days);

  /// No description provided for @addPenSaveError.
  ///
  /// In en, this message translates to:
  /// **'Error saving the pen: {error}'**
  String addPenSaveError(String error);

  /// No description provided for @addPenRapidSubtypeTitle.
  ///
  /// In en, this message translates to:
  /// **'Select the type of rapid-acting insulin:'**
  String get addPenRapidSubtypeTitle;

  /// No description provided for @addPenRapidSubtypeHint.
  ///
  /// In en, this message translates to:
  /// **'Affects the accuracy of the IOB calculation.'**
  String get addPenRapidSubtypeHint;

  /// No description provided for @addPenSubtypeFiaspDesc.
  ///
  /// In en, this message translates to:
  /// **'Fastest onset. DIA 4h, peak 55min'**
  String get addPenSubtypeFiaspDesc;

  /// No description provided for @addPenSubtypeStandardDesc.
  ///
  /// In en, this message translates to:
  /// **'Standard rapid-acting analogue. DIA 5h, peak 75min'**
  String get addPenSubtypeStandardDesc;

  /// No description provided for @addPenSubtypeOther.
  ///
  /// In en, this message translates to:
  /// **'Other / I don\'t know'**
  String get addPenSubtypeOther;

  /// No description provided for @addPenSubtypeOtherDesc.
  ///
  /// In en, this message translates to:
  /// **'Uses default parameters. DIA 5h, peak 75min'**
  String get addPenSubtypeOtherDesc;

  /// No description provided for @addPenThresholdHintLowData.
  ///
  /// In en, this message translates to:
  /// **'Not enough data yet — default threshold of 50 U kept'**
  String get addPenThresholdHintLowData;

  /// No description provided for @addPenThresholdHintError.
  ///
  /// In en, this message translates to:
  /// **'Cannot recommend — default threshold kept'**
  String get addPenThresholdHintError;

  /// No description provided for @addPenCartridgeNeedleTitle.
  ///
  /// In en, this message translates to:
  /// **'Cartridge and needle'**
  String get addPenCartridgeNeedleTitle;

  /// No description provided for @addPenCartridgeNeedleSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Optional — the app will then watch for running-low insulin and needle changes.'**
  String get addPenCartridgeNeedleSubtitle;

  /// No description provided for @addPenCartridgeTracking.
  ///
  /// In en, this message translates to:
  /// **'Track remaining insulin'**
  String get addPenCartridgeTracking;

  /// No description provided for @addPenCartridgeTrackingDesc.
  ///
  /// In en, this message translates to:
  /// **'Subtracts U after each dose'**
  String get addPenCartridgeTrackingDesc;

  /// No description provided for @addPenCartridgeFull.
  ///
  /// In en, this message translates to:
  /// **'Full cartridge volume (U)'**
  String get addPenCartridgeFull;

  /// No description provided for @addPenCartridgeFullHelper.
  ///
  /// In en, this message translates to:
  /// **'NovoPen Penfill = 300 U (3 ml)'**
  String get addPenCartridgeFullHelper;

  /// No description provided for @addPenCartridgeRemaining.
  ///
  /// In en, this message translates to:
  /// **'Currently remaining (U)'**
  String get addPenCartridgeRemaining;

  /// No description provided for @addPenCartridgeRemainingHelper.
  ///
  /// In en, this message translates to:
  /// **'New full cartridge = same as the volume above'**
  String get addPenCartridgeRemainingHelper;

  /// No description provided for @addPenLowThreshold.
  ///
  /// In en, this message translates to:
  /// **'Alert threshold (U)'**
  String get addPenLowThreshold;

  /// No description provided for @addPenRecommend.
  ///
  /// In en, this message translates to:
  /// **'Recommend'**
  String get addPenRecommend;

  /// No description provided for @addPenNeedleTracking.
  ///
  /// In en, this message translates to:
  /// **'Track needle changes'**
  String get addPenNeedleTracking;

  /// No description provided for @addPenNeedleTrackingDesc.
  ///
  /// In en, this message translates to:
  /// **'Counts injections and reminds you to change it'**
  String get addPenNeedleTrackingDesc;

  /// No description provided for @addPenNeedleMax.
  ///
  /// In en, this message translates to:
  /// **'Change after number of injections'**
  String get addPenNeedleMax;

  /// No description provided for @addPenSeededDosesTitle.
  ///
  /// In en, this message translates to:
  /// **'Doses from the scanned pen are ready'**
  String get addPenSeededDosesTitle;

  /// No description provided for @addPenSeededDosesDesc.
  ///
  /// In en, this message translates to:
  /// **'Save them with the correct insulin type you selected above.'**
  String get addPenSeededDosesDesc;

  /// No description provided for @addPenSaveSeededDoses.
  ///
  /// In en, this message translates to:
  /// **'Save doses ({count})'**
  String addPenSaveSeededDoses(int count);

  /// No description provided for @insulinPensReviewTitle.
  ///
  /// In en, this message translates to:
  /// **'Is the insulin type of your pens correct?'**
  String get insulinPensReviewTitle;

  /// No description provided for @insulinPensReviewBody.
  ///
  /// In en, this message translates to:
  /// **'The insulin type affects active insulin (IOB) and therefore the dose suggestion. Check it for each pen — if it is wrong, tap the pen and correct it.'**
  String get insulinPensReviewBody;

  /// No description provided for @insulinPensReviewNotSet.
  ///
  /// In en, this message translates to:
  /// **'⚠ not set'**
  String get insulinPensReviewNotSet;

  /// No description provided for @insulinPensReviewOk.
  ///
  /// In en, this message translates to:
  /// **'Correct'**
  String get insulinPensReviewOk;

  /// No description provided for @insulinPensSubtypeSaved.
  ///
  /// In en, this message translates to:
  /// **'Saved ✓'**
  String get insulinPensSubtypeSaved;

  /// No description provided for @insulinPensSubtypeSyncFailed.
  ///
  /// In en, this message translates to:
  /// **'Insulin type saved locally. Syncing with the server failed (the server may be starting up) — IOB will use auto-detection for now. Try again in a moment.'**
  String get insulinPensSubtypeSyncFailed;

  /// No description provided for @insulinPensSubtypeMissing.
  ///
  /// In en, this message translates to:
  /// **'⚠ Type not set'**
  String get insulinPensSubtypeMissing;

  /// No description provided for @insulinPensDeductedTitle.
  ///
  /// In en, this message translates to:
  /// **'Deducted from supplies'**
  String get insulinPensDeductedTitle;

  /// No description provided for @insulinPensDeductFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not deduct from the insulin supply'**
  String get insulinPensDeductFailed;

  /// No description provided for @insulinPensDeductMessage.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{Cartridge deducted from supplies → {amount} pen left} other{Cartridge deducted from supplies → {amount} pens left}}'**
  String insulinPensDeductMessage(int count, String amount);

  /// No description provided for @insulinPensDeductDaysLeft.
  ///
  /// In en, this message translates to:
  /// **'{base} → will last about {days} days.'**
  String insulinPensDeductDaysLeft(String base, int days);

  /// No description provided for @insulinPensDoseNameForIob.
  ///
  /// In en, this message translates to:
  /// **'Dose name for IOB'**
  String get insulinPensDoseNameForIob;

  /// No description provided for @insulinPensSubtypeLabel.
  ///
  /// In en, this message translates to:
  /// **'Insulin type (for IOB calculation)'**
  String get insulinPensSubtypeLabel;

  /// No description provided for @insulinPensSubtypeUnset.
  ///
  /// In en, this message translates to:
  /// **'Not set (auto-detection)'**
  String get insulinPensSubtypeUnset;

  /// No description provided for @insulinPensSubtypeInfo.
  ///
  /// In en, this message translates to:
  /// **'Affects the accuracy of IOB (active insulin). Fiasp DIA=240 min vs. NovoRapid DIA=300 min.'**
  String get insulinPensSubtypeInfo;

  /// No description provided for @insulinPensSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'The pen could not be saved — nothing was changed, try again.'**
  String get insulinPensSaveFailed;

  /// No description provided for @insulinPensProjectionDoses.
  ///
  /// In en, this message translates to:
  /// **'≈ {count} doses'**
  String insulinPensProjectionDoses(int count);

  /// No description provided for @insulinPensProjectionDays.
  ///
  /// In en, this message translates to:
  /// **'≈ {count} days'**
  String insulinPensProjectionDays(int count);

  /// No description provided for @insulinPensTrackingOffHint.
  ///
  /// In en, this message translates to:
  /// **'Turn on tracking and enter the cartridge volume (the “I changed the cartridge” button).'**
  String get insulinPensTrackingOffHint;

  /// No description provided for @insulinPensRemaining.
  ///
  /// In en, this message translates to:
  /// **'Remaining: {remaining} / {full} U'**
  String insulinPensRemaining(String remaining, String full);

  /// No description provided for @insulinPensAlertAt.
  ///
  /// In en, this message translates to:
  /// **'Alert at: '**
  String get insulinPensAlertAt;

  /// No description provided for @insulinPensThresholdProjection.
  ///
  /// In en, this message translates to:
  /// **'Threshold {projection}'**
  String insulinPensThresholdProjection(String projection);

  /// No description provided for @insulinPensCartridgeChanged.
  ///
  /// In en, this message translates to:
  /// **'I changed the cartridge'**
  String get insulinPensCartridgeChanged;

  /// No description provided for @insulinPensCorrectRemaining.
  ///
  /// In en, this message translates to:
  /// **'Adjust remaining'**
  String get insulinPensCorrectRemaining;

  /// No description provided for @insulinPensLastChange.
  ///
  /// In en, this message translates to:
  /// **'Last change: {date}'**
  String insulinPensLastChange(String date);

  /// No description provided for @insulinPensChangeCartridgeTitle.
  ///
  /// In en, this message translates to:
  /// **'Change cartridge'**
  String get insulinPensChangeCartridgeTitle;

  /// No description provided for @insulinPensCartridgeVolume.
  ///
  /// In en, this message translates to:
  /// **'Cartridge volume (U)'**
  String get insulinPensCartridgeVolume;

  /// No description provided for @insulinPensRemainingInsulin.
  ///
  /// In en, this message translates to:
  /// **'Remaining insulin (U)'**
  String get insulinPensRemainingInsulin;

  /// No description provided for @insulinPensBadgeDays.
  ///
  /// In en, this message translates to:
  /// **'(≈ {days} days)'**
  String insulinPensBadgeDays(int days);

  /// No description provided for @insulinPensNeedleTracking.
  ///
  /// In en, this message translates to:
  /// **'Track needle'**
  String get insulinPensNeedleTracking;

  /// No description provided for @insulinPensNeedleOffHint.
  ///
  /// In en, this message translates to:
  /// **'Turn on tracking and the app will count injections. Once the limit is reached, it will gently remind you to change the needle.'**
  String get insulinPensNeedleOffHint;

  /// No description provided for @insulinPensNeedleCount.
  ///
  /// In en, this message translates to:
  /// **'Injections: '**
  String get insulinPensNeedleCount;

  /// No description provided for @insulinPensNeedleChangeAfter.
  ///
  /// In en, this message translates to:
  /// **'Change after: '**
  String get insulinPensNeedleChangeAfter;

  /// No description provided for @insulinPensNeedleInjections.
  ///
  /// In en, this message translates to:
  /// **'injections'**
  String get insulinPensNeedleInjections;

  /// No description provided for @insulinPensNeedleChanged.
  ///
  /// In en, this message translates to:
  /// **'I changed the needle'**
  String get insulinPensNeedleChanged;

  /// No description provided for @catalogDiffFieldName.
  ///
  /// In en, this message translates to:
  /// **'Name'**
  String get catalogDiffFieldName;

  /// No description provided for @catalogDiffFieldCarbs.
  ///
  /// In en, this message translates to:
  /// **'Carbs'**
  String get catalogDiffFieldCarbs;

  /// No description provided for @catalogDiffUnknown.
  ///
  /// In en, this message translates to:
  /// **'don\'t know'**
  String get catalogDiffUnknown;

  /// No description provided for @catalogDiffYes.
  ///
  /// In en, this message translates to:
  /// **'yes'**
  String get catalogDiffYes;

  /// No description provided for @catalogDiffNo.
  ///
  /// In en, this message translates to:
  /// **'no'**
  String get catalogDiffNo;

  /// No description provided for @catalogDiffRow.
  ///
  /// In en, this message translates to:
  /// **'{field}: on the phone {phone}, on the server {server}'**
  String catalogDiffRow(String field, String phone, String server);

  /// No description provided for @catalogDiffTitle.
  ///
  /// In en, this message translates to:
  /// **'{name} — which one is correct?'**
  String catalogDiffTitle(String name);

  /// No description provided for @catalogDiffBody.
  ///
  /// In en, this message translates to:
  /// **'This catalogue item on the phone differs from the server. There is no way to tell which version is newer — you decide.'**
  String get catalogDiffBody;

  /// No description provided for @catalogDiffDecideLater.
  ///
  /// In en, this message translates to:
  /// **'Decide later'**
  String get catalogDiffDecideLater;

  /// No description provided for @catalogDiffServerWins.
  ///
  /// In en, this message translates to:
  /// **'Server is correct'**
  String get catalogDiffServerWins;

  /// No description provided for @catalogDiffPhoneWins.
  ///
  /// In en, this message translates to:
  /// **'Phone is correct'**
  String get catalogDiffPhoneWins;

  /// No description provided for @nutritionSavedServerNotFound.
  ///
  /// In en, this message translates to:
  /// **'The server did not find the product just now — showing the value saved on the phone on {date}. Check the label.'**
  String nutritionSavedServerNotFound(String date);

  /// No description provided for @nutritionSavedNotVerified.
  ///
  /// In en, this message translates to:
  /// **'Value saved on the phone on {date} — the server has not verified it just now. Check the label.'**
  String nutritionSavedNotVerified(String date);

  /// No description provided for @nutritionConfVerified.
  ///
  /// In en, this message translates to:
  /// **'Verified'**
  String get nutritionConfVerified;

  /// No description provided for @nutritionConfLabel.
  ///
  /// In en, this message translates to:
  /// **'From label'**
  String get nutritionConfLabel;

  /// No description provided for @nutritionConfCommunity.
  ///
  /// In en, this message translates to:
  /// **'Community'**
  String get nutritionConfCommunity;

  /// No description provided for @nutritionConfEstimate.
  ///
  /// In en, this message translates to:
  /// **'Estimate'**
  String get nutritionConfEstimate;

  /// No description provided for @nutritionSourceRestaurant.
  ///
  /// In en, this message translates to:
  /// **'Restaurant'**
  String get nutritionSourceRestaurant;

  /// No description provided for @nutritionError.
  ///
  /// In en, this message translates to:
  /// **'Error: {error}'**
  String nutritionError(String error);

  /// No description provided for @nutritionAddedToCatalog.
  ///
  /// In en, this message translates to:
  /// **'\"{name}\" added to the catalogue'**
  String nutritionAddedToCatalog(String name);

  /// No description provided for @nutritionPortionLabel.
  ///
  /// In en, this message translates to:
  /// **'Portion:'**
  String get nutritionPortionLabel;

  /// No description provided for @nutritionPortionInvalid.
  ///
  /// In en, this message translates to:
  /// **'Invalid'**
  String get nutritionPortionInvalid;

  /// No description provided for @nutritionCarbs.
  ///
  /// In en, this message translates to:
  /// **'Carbs'**
  String get nutritionCarbs;

  /// No description provided for @nutritionProtein.
  ///
  /// In en, this message translates to:
  /// **'Protein'**
  String get nutritionProtein;

  /// No description provided for @nutritionFat.
  ///
  /// In en, this message translates to:
  /// **'Fat'**
  String get nutritionFat;

  /// No description provided for @nutritionEnergy.
  ///
  /// In en, this message translates to:
  /// **'Energy'**
  String get nutritionEnergy;

  /// No description provided for @nutritionRecordMealWithCarbs.
  ///
  /// In en, this message translates to:
  /// **'Log meal ({carbs}g carbs)'**
  String nutritionRecordMealWithCarbs(String carbs);

  /// No description provided for @nutritionRecordMeal.
  ///
  /// In en, this message translates to:
  /// **'Log meal'**
  String get nutritionRecordMeal;

  /// No description provided for @nutritionSaving.
  ///
  /// In en, this message translates to:
  /// **'Saving...'**
  String get nutritionSaving;

  /// No description provided for @nutritionAddToCatalogOnly.
  ///
  /// In en, this message translates to:
  /// **'⭐ Add to catalogue (without logging)'**
  String get nutritionAddToCatalogOnly;

  /// No description provided for @nutritionDisclaimer.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Accuracy depends on the data source. Check the label.'**
  String get nutritionDisclaimer;

  /// No description provided for @barcodeOfflineNotCached.
  ///
  /// In en, this message translates to:
  /// **'No connection to the server — the product with code {code} is not saved on the phone'**
  String barcodeOfflineNotCached(String code);

  /// No description provided for @barcodeNotFound.
  ///
  /// In en, this message translates to:
  /// **'Product with code {code} not found'**
  String barcodeNotFound(String code);

  /// No description provided for @barcodeEnterManually.
  ///
  /// In en, this message translates to:
  /// **'Enter manually'**
  String get barcodeEnterManually;

  /// No description provided for @barcodeTitle.
  ///
  /// In en, this message translates to:
  /// **'Scan barcode'**
  String get barcodeTitle;

  /// No description provided for @barcodeSearching.
  ///
  /// In en, this message translates to:
  /// **'Looking up product...'**
  String get barcodeSearching;

  /// No description provided for @barcodeHint.
  ///
  /// In en, this message translates to:
  /// **'Point the camera at the product barcode'**
  String get barcodeHint;

  /// No description provided for @foodSearchServerUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Server unavailable — showing only values saved on the phone ({reason}).'**
  String foodSearchServerUnavailable(String reason);

  /// No description provided for @foodSearchOffline.
  ///
  /// In en, this message translates to:
  /// **'No connection — showing only values saved on the phone.'**
  String get foodSearchOffline;

  /// No description provided for @foodSearchBarcodeUnverified.
  ///
  /// In en, this message translates to:
  /// **'The product with code {code} cannot be verified on the server right now. Try scanning it again later.'**
  String foodSearchBarcodeUnverified(String code);

  /// No description provided for @foodSearchBarcodeUnverifiedOffline.
  ///
  /// In en, this message translates to:
  /// **'The values of the product with code {code} cannot be verified on the server right now (no connection). Scan it again later.'**
  String foodSearchBarcodeUnverifiedOffline(String code);

  /// No description provided for @foodSearchHint.
  ///
  /// In en, this message translates to:
  /// **'Search food...'**
  String get foodSearchHint;

  /// No description provided for @foodSearchNoResults.
  ///
  /// In en, this message translates to:
  /// **'No results for \"{query}\"'**
  String foodSearchNoResults(String query);

  /// No description provided for @foodSearchSources.
  ///
  /// In en, this message translates to:
  /// **'Sources: {sources}'**
  String foodSearchSources(String sources);

  /// No description provided for @foodSearchRecent.
  ///
  /// In en, this message translates to:
  /// **'Recent'**
  String get foodSearchRecent;

  /// No description provided for @foodSearchCarbsPer100g.
  ///
  /// In en, this message translates to:
  /// **'Carbs: {carbs}g/100g'**
  String foodSearchCarbsPer100g(String carbs);

  /// No description provided for @mealDetailTitle.
  ///
  /// In en, this message translates to:
  /// **'Meal detail'**
  String get mealDetailTitle;

  /// No description provided for @mealDetailLoadError.
  ///
  /// In en, this message translates to:
  /// **'Error loading data: {error}'**
  String mealDetailLoadError(String error);

  /// No description provided for @mealDetailChartTitle.
  ///
  /// In en, this message translates to:
  /// **'CGM + IOB over time'**
  String get mealDetailChartTitle;

  /// No description provided for @mealDetailChartWindow.
  ///
  /// In en, this message translates to:
  /// **'1 h before the meal to 5 h after'**
  String get mealDetailChartWindow;

  /// No description provided for @mealDetailNoDoses.
  ///
  /// In en, this message translates to:
  /// **'No doses in the meal window'**
  String get mealDetailNoDoses;

  /// No description provided for @mealDetailDosesTitle.
  ///
  /// In en, this message translates to:
  /// **'Injected doses'**
  String get mealDetailDosesTitle;

  /// No description provided for @mealDetailPreBolus.
  ///
  /// In en, this message translates to:
  /// **'pre-bolus {minutes} min before the meal'**
  String mealDetailPreBolus(int minutes);

  /// No description provided for @mealDetailAtMeal.
  ///
  /// In en, this message translates to:
  /// **'with the meal'**
  String get mealDetailAtMeal;

  /// No description provided for @mealDetailAfterMeal.
  ///
  /// In en, this message translates to:
  /// **'+{minutes} min after the meal'**
  String mealDetailAfterMeal(int minutes);

  /// No description provided for @mealDetailRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid'**
  String get mealDetailRapid;

  /// No description provided for @mealDetailLong.
  ///
  /// In en, this message translates to:
  /// **'Long-acting'**
  String get mealDetailLong;

  /// No description provided for @mealDetailPrime.
  ///
  /// In en, this message translates to:
  /// **'pen priming'**
  String get mealDetailPrime;

  /// No description provided for @mealDetailLegendDose.
  ///
  /// In en, this message translates to:
  /// **'dose'**
  String get mealDetailLegendDose;

  /// No description provided for @mealDetailNoData.
  ///
  /// In en, this message translates to:
  /// **'No CGM data or IOB in this window'**
  String get mealDetailNoData;

  /// No description provided for @mealDetailMealMarker.
  ///
  /// In en, this message translates to:
  /// **'meal'**
  String get mealDetailMealMarker;

  /// No description provided for @mealsCatalogSuccessNotEvaluated.
  ///
  /// In en, this message translates to:
  /// **'Success: not evaluated'**
  String get mealsCatalogSuccessNotEvaluated;

  /// No description provided for @mealsCatalogSuccessRate.
  ///
  /// In en, this message translates to:
  /// **'Success: {percent} % (of {count} evaluated)'**
  String mealsCatalogSuccessRate(int percent, int count);

  /// No description provided for @mealsCatalogAvgFirstDose.
  ///
  /// In en, this message translates to:
  /// **'Ø 1st dose: {dose} U'**
  String mealsCatalogAvgFirstDose(String dose);

  /// No description provided for @mealsCatalogPizzaDeclared.
  ///
  /// In en, this message translates to:
  /// **'🍕 Pizza effect (entered by you)'**
  String get mealsCatalogPizzaDeclared;

  /// No description provided for @mealsCatalogPizzaBoth.
  ///
  /// In en, this message translates to:
  /// **'🍕 Pizza effect (entered and measured)'**
  String get mealsCatalogPizzaBoth;

  /// No description provided for @mealsCatalogPizza.
  ///
  /// In en, this message translates to:
  /// **'🍕 Pizza effect'**
  String get mealsCatalogPizza;

  /// No description provided for @mealsCatalogCarbsLabel.
  ///
  /// In en, this message translates to:
  /// **'Carbs (g)'**
  String get mealsCatalogCarbsLabel;

  /// No description provided for @mealsCatalogCarbsHint.
  ///
  /// In en, this message translates to:
  /// **'Optional — fill in if you know it'**
  String get mealsCatalogCarbsHint;

  /// No description provided for @mealsCatalogCarbsShort.
  ///
  /// In en, this message translates to:
  /// **'{carbs} g carbs'**
  String mealsCatalogCarbsShort(String carbs);

  /// No description provided for @mealsCatalogConfReliable.
  ///
  /// In en, this message translates to:
  /// **'Reliable'**
  String get mealsCatalogConfReliable;

  /// No description provided for @mealsCatalogConfApproximate.
  ///
  /// In en, this message translates to:
  /// **'Approximate'**
  String get mealsCatalogConfApproximate;

  /// No description provided for @mealsCatalogConfNewMeal.
  ///
  /// In en, this message translates to:
  /// **'New meal'**
  String get mealsCatalogConfNewMeal;

  /// No description provided for @mealsCatalogConfNoData.
  ///
  /// In en, this message translates to:
  /// **'No data'**
  String get mealsCatalogConfNoData;

  /// No description provided for @foodDetailTakePhoto.
  ///
  /// In en, this message translates to:
  /// **'Take a photo'**
  String get foodDetailTakePhoto;

  /// No description provided for @foodDetailFromGallery.
  ///
  /// In en, this message translates to:
  /// **'From gallery'**
  String get foodDetailFromGallery;

  /// No description provided for @foodDetailRemovePhoto.
  ///
  /// In en, this message translates to:
  /// **'Remove photo'**
  String get foodDetailRemovePhoto;

  /// No description provided for @foodDetailPhotoError.
  ///
  /// In en, this message translates to:
  /// **'Photo error: {error}'**
  String foodDetailPhotoError(String error);

  /// No description provided for @foodDetailNotFound.
  ///
  /// In en, this message translates to:
  /// **'Meal not found'**
  String get foodDetailNotFound;

  /// No description provided for @foodDetailMealCardTitle.
  ///
  /// In en, this message translates to:
  /// **'Meal'**
  String get foodDetailMealCardTitle;

  /// No description provided for @foodDetailPhotoTapToAdd.
  ///
  /// In en, this message translates to:
  /// **'Tap to add a photo'**
  String get foodDetailPhotoTapToAdd;

  /// No description provided for @foodDetailPhotoTapToChange.
  ///
  /// In en, this message translates to:
  /// **'Tap to change · long-press to remove'**
  String get foodDetailPhotoTapToChange;

  /// No description provided for @foodDetailType.
  ///
  /// In en, this message translates to:
  /// **'Type'**
  String get foodDetailType;

  /// No description provided for @foodDetailHistorySubtitle.
  ///
  /// In en, this message translates to:
  /// **'Past occurrences of this meal'**
  String get foodDetailHistorySubtitle;

  /// No description provided for @foodDetailNoOccurrences.
  ///
  /// In en, this message translates to:
  /// **'No occurrences yet'**
  String get foodDetailNoOccurrences;

  /// No description provided for @historieJidlaNedostupna.
  ///
  /// In en, this message translates to:
  /// **'This meal\'s history isn\'t shown here: the meal has no unambiguous catalogue entry on this phone, so it can\'t be reliably told which earlier entries belong to it. You\'ll find them in your entry history.'**
  String get historieJidlaNedostupna;

  /// No description provided for @historieJidlaPodleNazvu.
  ///
  /// In en, this message translates to:
  /// **'by name'**
  String get historieJidlaPodleNazvu;

  /// No description provided for @historieJidlaPodleNazvuVysvetleni.
  ///
  /// In en, this message translates to:
  /// **'Entries marked “by name” only share the name — it may be a different food with the same name.'**
  String get historieJidlaPodleNazvuVysvetleni;

  /// No description provided for @mealOccurrenceChartWindow.
  ///
  /// In en, this message translates to:
  /// **'1 h before the meal to 4 h after'**
  String get mealOccurrenceChartWindow;

  /// No description provided for @mealOccurrenceTitle.
  ///
  /// In en, this message translates to:
  /// **'Meal occurrence'**
  String get mealOccurrenceTitle;

  /// No description provided for @mealOccurrenceThisMeal.
  ///
  /// In en, this message translates to:
  /// **'this meal'**
  String get mealOccurrenceThisMeal;

  /// No description provided for @mealOccurrenceSugarCubes.
  ///
  /// In en, this message translates to:
  /// **'sugar cubes'**
  String get mealOccurrenceSugarCubes;

  /// No description provided for @mealOccurrenceHoneySpoons.
  ///
  /// In en, this message translates to:
  /// **'teaspoons of honey'**
  String get mealOccurrenceHoneySpoons;

  /// No description provided for @mealOccurrenceHypoTreatment.
  ///
  /// In en, this message translates to:
  /// **'Hypo treatment'**
  String get mealOccurrenceHypoTreatment;

  /// No description provided for @mealOccurrenceEventsTitle.
  ///
  /// In en, this message translates to:
  /// **'Events in the window'**
  String get mealOccurrenceEventsTitle;

  /// No description provided for @mealOccurrenceBeforeMeal.
  ///
  /// In en, this message translates to:
  /// **'{minutes} min before the meal'**
  String mealOccurrenceBeforeMeal(int minutes);

  /// No description provided for @mealOccurrenceOtherMeal.
  ///
  /// In en, this message translates to:
  /// **'other meal'**
  String get mealOccurrenceOtherMeal;

  /// No description provided for @mealOccurrenceLegendHypo.
  ///
  /// In en, this message translates to:
  /// **'hypo treatment'**
  String get mealOccurrenceLegendHypo;

  /// No description provided for @recordHistoryDoseEditMax.
  ///
  /// In en, this message translates to:
  /// **'An edited dose can be at most 100 U'**
  String get recordHistoryDoseEditMax;

  /// No description provided for @recordHistoryMealTimeFuture.
  ///
  /// In en, this message translates to:
  /// **'Meal time cannot be in the future'**
  String get recordHistoryMealTimeFuture;

  /// No description provided for @recordHistoryDoseTimeFuture.
  ///
  /// In en, this message translates to:
  /// **'Dose time cannot be in the future'**
  String get recordHistoryDoseTimeFuture;

  /// No description provided for @recordHistoryTypeRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid (bolus)'**
  String get recordHistoryTypeRapid;

  /// No description provided for @recordHistoryTypeLong.
  ///
  /// In en, this message translates to:
  /// **'Long-acting (basal)'**
  String get recordHistoryTypeLong;

  /// No description provided for @recordHistoryTypeMixed.
  ///
  /// In en, this message translates to:
  /// **'Mix (original type)'**
  String get recordHistoryTypeMixed;

  /// No description provided for @recordHistoryTypeSlow.
  ///
  /// In en, this message translates to:
  /// **'Long-acting – slow (original type)'**
  String get recordHistoryTypeSlow;

  /// No description provided for @recordHistoryLinkedTo.
  ///
  /// In en, this message translates to:
  /// **'Dose assigned to {meal}. It will be sent to the server during sync (without signal it will wait).'**
  String recordHistoryLinkedTo(String meal);

  /// No description provided for @recordHistoryUnlinked.
  ///
  /// In en, this message translates to:
  /// **'Dose unlinked. It will be sent to the server during sync (without signal it will wait).'**
  String get recordHistoryUnlinked;

  /// No description provided for @recordHistoryUnlinkedFrom.
  ///
  /// In en, this message translates to:
  /// **'Dose unlinked from {meal}. It will be sent to the server during sync (without signal it will wait).'**
  String recordHistoryUnlinkedFrom(String meal);

  /// No description provided for @recordHistoryLinkPending.
  ///
  /// In en, this message translates to:
  /// **'⏳ Assignment to the meal is waiting to be sent'**
  String get recordHistoryLinkPending;

  /// No description provided for @recordHistoryUnlinkPending.
  ///
  /// In en, this message translates to:
  /// **'⏳ Unlinking is waiting to be sent'**
  String get recordHistoryUnlinkPending;

  /// No description provided for @recordHistoryLinkRejected.
  ///
  /// In en, this message translates to:
  /// **'⚠ The assignment could not be sent – enter it again'**
  String get recordHistoryLinkRejected;

  /// No description provided for @recordHistoryPenPair.
  ///
  /// In en, this message translates to:
  /// **'⚠ {count}× {units} U within a minute — one is most likely a priming shot, mark it'**
  String recordHistoryPenPair(int count, String units);

  /// No description provided for @recordHistoryFilterInsulin.
  ///
  /// In en, this message translates to:
  /// **'💉 Insulin'**
  String get recordHistoryFilterInsulin;

  /// No description provided for @recordHistoryFilterMeals.
  ///
  /// In en, this message translates to:
  /// **'🍽 Meals'**
  String get recordHistoryFilterMeals;

  /// No description provided for @recordHistoryFilterRescue.
  ///
  /// In en, this message translates to:
  /// **'🍬 Hypo treatment'**
  String get recordHistoryFilterRescue;

  /// No description provided for @recordHistoryFilterBloodPressure.
  ///
  /// In en, this message translates to:
  /// **'🩺 Blood pressure'**
  String get recordHistoryFilterBloodPressure;

  /// No description provided for @recordHistoryFilterWeight.
  ///
  /// In en, this message translates to:
  /// **'⚖️ Weight'**
  String get recordHistoryFilterWeight;

  /// No description provided for @recordHistoryFilterNote.
  ///
  /// In en, this message translates to:
  /// **'📝 Note'**
  String get recordHistoryFilterNote;

  /// No description provided for @recordHistoryEditRejected.
  ///
  /// In en, this message translates to:
  /// **'⚠ The server rejected the edit – not sent'**
  String get recordHistoryEditRejected;

  /// No description provided for @recordHistoryUnpairedDose.
  ///
  /// In en, this message translates to:
  /// **'Standalone dose (correction)'**
  String get recordHistoryUnpairedDose;

  /// No description provided for @recordHistoryAssignToMeal.
  ///
  /// In en, this message translates to:
  /// **'Assign to meal'**
  String get recordHistoryAssignToMeal;

  /// No description provided for @recordHistoryEditMeal.
  ///
  /// In en, this message translates to:
  /// **'Edit meal'**
  String get recordHistoryEditMeal;

  /// No description provided for @recordHistoryEditInsulin.
  ///
  /// In en, this message translates to:
  /// **'Edit insulin'**
  String get recordHistoryEditInsulin;

  /// No description provided for @recordHistoryDoseLabel.
  ///
  /// In en, this message translates to:
  /// **'Dose (U)'**
  String get recordHistoryDoseLabel;

  /// No description provided for @recordHistoryPrimeToggle.
  ///
  /// In en, this message translates to:
  /// **'Pen priming'**
  String get recordHistoryPrimeToggle;

  /// No description provided for @recordHistoryPrimeToggleHint.
  ///
  /// In en, this message translates to:
  /// **'Excludes the dose from IOB and statistics.'**
  String get recordHistoryPrimeToggleHint;

  /// No description provided for @recordHistoryDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get recordHistoryDelete;

  /// No description provided for @menuTitle.
  ///
  /// In en, this message translates to:
  /// **'Menu'**
  String get menuTitle;

  /// No description provided for @menuSectionHealth.
  ///
  /// In en, this message translates to:
  /// **'Health'**
  String get menuSectionHealth;

  /// No description provided for @menuPatientProfile.
  ///
  /// In en, this message translates to:
  /// **'Patient profile'**
  String get menuPatientProfile;

  /// No description provided for @menuPatientProfileSub.
  ///
  /// In en, this message translates to:
  /// **'Weight, height, targets, HbA1c'**
  String get menuPatientProfileSub;

  /// No description provided for @menuPatientCard.
  ///
  /// In en, this message translates to:
  /// **'Patient card'**
  String get menuPatientCard;

  /// No description provided for @menuPatientCardSub.
  ///
  /// In en, this message translates to:
  /// **'Blood values · documents from your doctor'**
  String get menuPatientCardSub;

  /// No description provided for @menuHealthWearables.
  ///
  /// In en, this message translates to:
  /// **'Health & wearables'**
  String get menuHealthWearables;

  /// No description provided for @menuSectionRecords.
  ///
  /// In en, this message translates to:
  /// **'Records & data'**
  String get menuSectionRecords;

  /// No description provided for @menuMealsCatalogSub.
  ///
  /// In en, this message translates to:
  /// **'Your own food database'**
  String get menuMealsCatalogSub;

  /// No description provided for @menuNotificationsSub.
  ///
  /// In en, this message translates to:
  /// **'Glucose, trends, predictions'**
  String get menuNotificationsSub;

  /// No description provided for @menuNotifHistorySub.
  ///
  /// In en, this message translates to:
  /// **'Read what the app has sent you'**
  String get menuNotifHistorySub;

  /// No description provided for @menuExport.
  ///
  /// In en, this message translates to:
  /// **'Export for your doctor'**
  String get menuExport;

  /// No description provided for @menuExportSub.
  ///
  /// In en, this message translates to:
  /// **'TIR / AGP report'**
  String get menuExportSub;

  /// No description provided for @menuSectionApp.
  ///
  /// In en, this message translates to:
  /// **'App'**
  String get menuSectionApp;

  /// No description provided for @menuSettingsSub.
  ///
  /// In en, this message translates to:
  /// **'Units, appearance, privacy'**
  String get menuSettingsSub;

  /// No description provided for @menuMyProfile.
  ///
  /// In en, this message translates to:
  /// **'My profile'**
  String get menuMyProfile;

  /// No description provided for @menuAccountSub.
  ///
  /// In en, this message translates to:
  /// **'Account · identity · password'**
  String get menuAccountSub;

  /// No description provided for @navDiary.
  ///
  /// In en, this message translates to:
  /// **'Diary'**
  String get navDiary;

  /// No description provided for @navMenu.
  ///
  /// In en, this message translates to:
  /// **'Menu'**
  String get navMenu;

  /// No description provided for @navBackAgainToExit.
  ///
  /// In en, this message translates to:
  /// **'Press Back again to exit the app'**
  String get navBackAgainToExit;

  /// No description provided for @navQuickAction.
  ///
  /// In en, this message translates to:
  /// **'Quick action'**
  String get navQuickAction;

  /// No description provided for @navQuickActionPrompt.
  ///
  /// In en, this message translates to:
  /// **'What would you like to record?'**
  String get navQuickActionPrompt;

  /// No description provided for @navActionHypo.
  ///
  /// In en, this message translates to:
  /// **'Treat hypo'**
  String get navActionHypo;

  /// No description provided for @navActionHypoSub.
  ///
  /// In en, this message translates to:
  /// **'Record hypoglycaemia'**
  String get navActionHypoSub;

  /// No description provided for @navActionBp.
  ///
  /// In en, this message translates to:
  /// **'Pressure'**
  String get navActionBp;

  /// No description provided for @navActionBpSub.
  ///
  /// In en, this message translates to:
  /// **'Blood pressure'**
  String get navActionBpSub;

  /// No description provided for @navActionGlucose.
  ///
  /// In en, this message translates to:
  /// **'Glucose'**
  String get navActionGlucose;

  /// No description provided for @navActionGlucoseSub.
  ///
  /// In en, this message translates to:
  /// **'Manual reading'**
  String get navActionGlucoseSub;

  /// No description provided for @navActionInsulinSub.
  ///
  /// In en, this message translates to:
  /// **'Dose (U)'**
  String get navActionInsulinSub;

  /// No description provided for @navActionPenSub.
  ///
  /// In en, this message translates to:
  /// **'NFC scan'**
  String get navActionPenSub;

  /// No description provided for @navActionFoodSub.
  ///
  /// In en, this message translates to:
  /// **'Bolus calculation'**
  String get navActionFoodSub;

  /// No description provided for @healthHubTitle.
  ///
  /// In en, this message translates to:
  /// **'Health & wearables'**
  String get healthHubTitle;

  /// No description provided for @ouraNotConfiguredOnServer.
  ///
  /// In en, this message translates to:
  /// **'Oura is not set up on this server (the administrator needs to add access to the Oura API). The ring can\'t be connected right now.'**
  String get ouraNotConfiguredOnServer;

  /// No description provided for @healthHubSectionOverview.
  ///
  /// In en, this message translates to:
  /// **'Overview'**
  String get healthHubSectionOverview;

  /// No description provided for @healthHubDataOverview.
  ///
  /// In en, this message translates to:
  /// **'Data overview (steps, sleep, heart rate…)'**
  String get healthHubDataOverview;

  /// No description provided for @healthHubDataOverviewSub.
  ///
  /// In en, this message translates to:
  /// **'Summary from your watch and ring'**
  String get healthHubDataOverviewSub;

  /// No description provided for @healthHubSourcePriority.
  ///
  /// In en, this message translates to:
  /// **'Data sources – priority'**
  String get healthHubSourcePriority;

  /// No description provided for @healthHubSourcePrioritySub.
  ///
  /// In en, this message translates to:
  /// **'Which source for which value (Oura/Garmin/…)'**
  String get healthHubSourcePrioritySub;

  /// No description provided for @healthHubSectionDevices.
  ///
  /// In en, this message translates to:
  /// **'Connected devices'**
  String get healthHubSectionDevices;

  /// No description provided for @healthHubOuraSub.
  ///
  /// In en, this message translates to:
  /// **'Ring — sleep, HRV, temperature'**
  String get healthHubOuraSub;

  /// No description provided for @healthHubGarminPair.
  ///
  /// In en, this message translates to:
  /// **'Connect a Garmin watch'**
  String get healthHubGarminPair;

  /// No description provided for @healthHubGarminPairSub.
  ///
  /// In en, this message translates to:
  /// **'Copy the code from the watch display'**
  String get healthHubGarminPairSub;

  /// No description provided for @healthHubHealthConnectSub.
  ///
  /// In en, this message translates to:
  /// **'Permissions (Android Health)'**
  String get healthHubHealthConnectSub;

  /// No description provided for @healthHubMoreDevices.
  ///
  /// In en, this message translates to:
  /// **'More devices (coming soon)'**
  String get healthHubMoreDevices;

  /// No description provided for @wearableNoDataYet.
  ///
  /// In en, this message translates to:
  /// **'No data from wearables yet'**
  String get wearableNoDataYet;

  /// No description provided for @wearableConnectInvite.
  ///
  /// In en, this message translates to:
  /// **'Connect a watch or ring in the Connected devices section. As soon as they send their first day, it will appear here.'**
  String get wearableConnectInvite;

  /// No description provided for @wearableValuesFor.
  ///
  /// In en, this message translates to:
  /// **'Values for {day}'**
  String wearableValuesFor(String day);

  /// No description provided for @wearableDayToday.
  ///
  /// In en, this message translates to:
  /// **'today'**
  String get wearableDayToday;

  /// No description provided for @wearableDayYesterday.
  ///
  /// In en, this message translates to:
  /// **'yesterday'**
  String get wearableDayYesterday;

  /// No description provided for @wearableDayUnknown.
  ///
  /// In en, this message translates to:
  /// **'unknown date'**
  String get wearableDayUnknown;

  /// No description provided for @wearableNotMeasuredValue.
  ///
  /// In en, this message translates to:
  /// **'not measured'**
  String get wearableNotMeasuredValue;

  /// No description provided for @wearableHowComputed.
  ///
  /// In en, this message translates to:
  /// **'How the value is calculated'**
  String get wearableHowComputed;

  /// No description provided for @wearableWhoDelivered.
  ///
  /// In en, this message translates to:
  /// **'Who provided it'**
  String get wearableWhoDelivered;

  /// No description provided for @wearableSourcesNeverSummed.
  ///
  /// In en, this message translates to:
  /// **'Sources are never added together — one source wins for each day. You can change the order in Data sources – priority.'**
  String get wearableSourcesNeverSummed;

  /// No description provided for @wearableBreakdownEntry.
  ///
  /// In en, this message translates to:
  /// **'{source}: {count, plural, one{{count} day} other{{count} days}}'**
  String wearableBreakdownEntry(String source, int count);

  /// No description provided for @wearableNotMeasuredTitle.
  ///
  /// In en, this message translates to:
  /// **'Not measured'**
  String get wearableNotMeasuredTitle;

  /// No description provided for @wearableNotMeasuredFooter.
  ///
  /// In en, this message translates to:
  /// **'{labels} — your connected devices don\'t send these values. It\'s neither an error nor a zero.'**
  String wearableNotMeasuredFooter(String labels);

  /// No description provided for @wearableLoadFailed.
  ///
  /// In en, this message translates to:
  /// **'The daily overview could not be loaded. Check your connection and try again (pull the page down).'**
  String get wearableLoadFailed;

  /// No description provided for @dataSourcePriorityIntro.
  ///
  /// In en, this message translates to:
  /// **'If you wear several devices at once, some values are reported by each of them. Here you decide which device the app should trust more for each value.'**
  String get dataSourcePriorityIntro;

  /// No description provided for @dataSourcePriorityNotePrefer.
  ///
  /// In en, this message translates to:
  /// **'Choosing a source only gives it priority — it doesn\'t switch anything off. If the chosen device sends nothing on a given day, the next one in order is used automatically. So you won\'t lose any values.'**
  String get dataSourcePriorityNotePrefer;

  /// No description provided for @dataSourcePriorityNotePerValue.
  ///
  /// In en, this message translates to:
  /// **'This is set for each value separately, not per device. Sleep from Oura and heart rate from Garmin is a common and correct combination.'**
  String get dataSourcePriorityNotePerValue;

  /// No description provided for @dataSourcePriorityNoteAlarms.
  ///
  /// In en, this message translates to:
  /// **'This has no effect on low or high glucose alerts — those come from the sensor through their own path.'**
  String get dataSourcePriorityNoteAlarms;

  /// No description provided for @dataSourcePrioritySingleSource.
  ///
  /// In en, this message translates to:
  /// **'Only possible source: {source}'**
  String dataSourcePrioritySingleSource(String source);

  /// No description provided for @dataSourcePriorityAuto.
  ///
  /// In en, this message translates to:
  /// **'Automatic (default)'**
  String get dataSourcePriorityAuto;

  /// No description provided for @dataSourcePriorityAutoSub.
  ///
  /// In en, this message translates to:
  /// **'Order: {order}. {reason}'**
  String dataSourcePriorityAutoSub(String order, String reason);

  /// No description provided for @dataSourcePriorityPrefer.
  ///
  /// In en, this message translates to:
  /// **'Prefer {source}'**
  String dataSourcePriorityPrefer(String source);

  /// No description provided for @dataSourcePrioritySameAsAuto.
  ///
  /// In en, this message translates to:
  /// **'Same as automatic, but fixed.'**
  String get dataSourcePrioritySameAsAuto;

  /// No description provided for @dataSourcePriorityFirstPlace.
  ///
  /// In en, this message translates to:
  /// **'{source} will go first; the others will remain as a backup.'**
  String dataSourcePriorityFirstPlace(String source);

  /// No description provided for @garminDashboardChangePriority.
  ///
  /// In en, this message translates to:
  /// **'Change which source wins for each value'**
  String get garminDashboardChangePriority;

  /// No description provided for @labsTitle.
  ///
  /// In en, this message translates to:
  /// **'Patient card'**
  String get labsTitle;

  /// No description provided for @labsTabValues.
  ///
  /// In en, this message translates to:
  /// **'Values'**
  String get labsTabValues;

  /// No description provided for @labsTabDocuments.
  ///
  /// In en, this message translates to:
  /// **'Documents'**
  String get labsTabDocuments;

  /// No description provided for @labsAddValue.
  ///
  /// In en, this message translates to:
  /// **'Add value'**
  String get labsAddValue;

  /// No description provided for @labsUploadDocument.
  ///
  /// In en, this message translates to:
  /// **'Upload document'**
  String get labsUploadDocument;

  /// No description provided for @notifHistoryTitle.
  ///
  /// In en, this message translates to:
  /// **'Notification history'**
  String get notifHistoryTitle;

  /// No description provided for @notifHistoryClearTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete history?'**
  String get notifHistoryClearTitle;

  /// No description provided for @notifHistoryClearBody.
  ///
  /// In en, this message translates to:
  /// **'Only this archive on the phone will be deleted. Displayed notifications and alarm settings will not be affected.'**
  String get notifHistoryClearBody;

  /// No description provided for @notifHistoryClearConfirm.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get notifHistoryClearConfirm;

  /// No description provided for @notifHistoryClearTooltip.
  ///
  /// In en, this message translates to:
  /// **'Delete history'**
  String get notifHistoryClearTooltip;

  /// No description provided for @notifHistoryHeader.
  ///
  /// In en, this message translates to:
  /// **'Last {count} notifications. Tap for the full text.'**
  String notifHistoryHeader(int count);

  /// No description provided for @notifHistoryEmptyTitle.
  ///
  /// In en, this message translates to:
  /// **'No notifications yet'**
  String get notifHistoryEmptyTitle;

  /// No description provided for @notifHistoryEmptyBody.
  ///
  /// In en, this message translates to:
  /// **'As soon as the app sends you an alert, you will find it here, even after it has been cleared from the notification bar.'**
  String get notifHistoryEmptyBody;

  /// No description provided for @notifDetailHistory.
  ///
  /// In en, this message translates to:
  /// **'History'**
  String get notifDetailHistory;

  /// No description provided for @notifDetailClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get notifDetailClose;

  /// No description provided for @notificationsHistorySub.
  ///
  /// In en, this message translates to:
  /// **'Read the full text, even afterwards'**
  String get notificationsHistorySub;

  /// No description provided for @notificationsPostMealSavedLocally.
  ///
  /// In en, this message translates to:
  /// **'Saved on the phone, the server has not confirmed yet. Sending will be retried automatically — until then the server keeps watching the previous threshold.'**
  String get notificationsPostMealSavedLocally;

  /// No description provided for @notificationsDiagnostics.
  ///
  /// In en, this message translates to:
  /// **'Notification diagnostics'**
  String get notificationsDiagnostics;

  /// No description provided for @notificationsDiagnosticsHelp.
  ///
  /// In en, this message translates to:
  /// **'Keep the app OPEN for 1 minute and watch:\n• The immediate one arrived, the scheduled one did NOT → the phone is killing alarms (Xiaomi, Huawei, Honor, Oppo, Vivo and others): turn on Autostart and set Battery to \"No restrictions\".\n• The immediate one did NOT arrive → turn on notifications for the „Připomínka dávky inzulínu\" (insulin dose reminder) channel.'**
  String get notificationsDiagnosticsHelp;

  /// No description provided for @notificationsClose.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get notificationsClose;

  /// No description provided for @notificationsPermTitle.
  ///
  /// In en, this message translates to:
  /// **'System notification permission'**
  String get notificationsPermTitle;

  /// No description provided for @notificationsPermChecking.
  ///
  /// In en, this message translates to:
  /// **'Checking status…'**
  String get notificationsPermChecking;

  /// No description provided for @notificationsPermGranted.
  ///
  /// In en, this message translates to:
  /// **'Allowed by the system.'**
  String get notificationsPermGranted;

  /// No description provided for @notificationsPermDenied.
  ///
  /// In en, this message translates to:
  /// **'Blocked — alerts and reminders from GlucoBite will not be shown.'**
  String get notificationsPermDenied;

  /// No description provided for @notificationsPermAllow.
  ///
  /// In en, this message translates to:
  /// **'Allow'**
  String get notificationsPermAllow;

  /// No description provided for @notificationsPermDeniedSettings.
  ///
  /// In en, this message translates to:
  /// **'Blocked in the system — alerts and reminders from GlucoBite will not be shown. It can only be allowed in the phone settings.'**
  String get notificationsPermDeniedSettings;

  /// No description provided for @notificationsPermUnknown.
  ///
  /// In en, this message translates to:
  /// **'The status could not be determined — don\'t assume notifications are allowed. Check it in the phone settings.'**
  String get notificationsPermUnknown;

  /// No description provided for @infoButtonSemantics.
  ///
  /// In en, this message translates to:
  /// **'Explanation: {title}'**
  String infoButtonSemantics(String title);

  /// No description provided for @infoButtonIdealValues.
  ///
  /// In en, this message translates to:
  /// **'🎯 Ideal values:'**
  String get infoButtonIdealValues;

  /// No description provided for @infoButtonOk.
  ///
  /// In en, this message translates to:
  /// **'Got it'**
  String get infoButtonOk;

  /// No description provided for @tirBarTitr.
  ///
  /// In en, this message translates to:
  /// **'TITR 3.9–7.8: {pct}%'**
  String tirBarTitr(String pct);

  /// No description provided for @debugPenScanDisplayOnly.
  ///
  /// In en, this message translates to:
  /// **'(The debug scan only displays doses — it saves nothing. To save them, use the regular pen scan.)'**
  String get debugPenScanDisplayOnly;

  /// No description provided for @settingsMyDataSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Download a copy of your data, deactivate or delete your account'**
  String get settingsMyDataSubtitle;

  /// No description provided for @settingsBolusMethodTitle.
  ///
  /// In en, this message translates to:
  /// **'Bolus calculation method'**
  String get settingsBolusMethodTitle;

  /// No description provided for @settingsBolusMethodSubtitle.
  ///
  /// In en, this message translates to:
  /// **'MIDI (history) + ICR (grams/U) + ISF (correction)'**
  String get settingsBolusMethodSubtitle;

  /// No description provided for @settingsBolusMethodDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'ℹ️ Calculation method'**
  String get settingsBolusMethodDialogTitle;

  /// No description provided for @settingsBolusMethodMidi.
  ///
  /// In en, this message translates to:
  /// **'MIDI (Multi-dose Insulin Dosing Intelligence)\nLearns from your history how you respond to specific meals. Most accurate for repeated meals.'**
  String get settingsBolusMethodMidi;

  /// No description provided for @settingsBolusMethodClassic.
  ///
  /// In en, this message translates to:
  /// **'Classic calculation (ICR + ISF)\nICR: grams of carbs / 1 U of insulin\nISF: 1 U lowers glucose by X mmol/L\nCorrection = (current - correction target) / ISF'**
  String get settingsBolusMethodClassic;

  /// No description provided for @settingsBolusMethodIsfPriority.
  ///
  /// In en, this message translates to:
  /// **'ISF priority:\n1. Calculated from your corrections for this part of the day (at least 5 corrections)\n2. Calculated for the whole day (at least 10 corrections)\n3. Manual (from your doctor) — only if entered, otherwise skipped\n4. 100 ÷ total daily dose (at least 5 days of doses)\nAt night, your own ISF may only reduce the dose, never increase it.\nIf the manual and calculated values differ by more than 25 %, the app asks what to do.'**
  String get settingsBolusMethodIsfPriority;

  /// No description provided for @settingsBolusMethodIcrPriority.
  ///
  /// In en, this message translates to:
  /// **'ICR priority:\n1. Manual (from your doctor)\n2. Rule of 500 (500/TDD)'**
  String get settingsBolusMethodIcrPriority;

  /// No description provided for @settingsBolusMethodOk.
  ///
  /// In en, this message translates to:
  /// **'Got it'**
  String get settingsBolusMethodOk;

  /// No description provided for @settingsCgmSmoothingTitle.
  ///
  /// In en, this message translates to:
  /// **'Smooth the CGM curve'**
  String get settingsCgmSmoothingTitle;

  /// No description provided for @settingsCgmSmoothingSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Smooths the overview chart with a moving average (visual only, measured values stay unchanged).'**
  String get settingsCgmSmoothingSubtitle;

  /// No description provided for @settingsAgoJustNow.
  ///
  /// In en, this message translates to:
  /// **'just now'**
  String get settingsAgoJustNow;

  /// No description provided for @settingsAgoHours.
  ///
  /// In en, this message translates to:
  /// **'{hours} h ago'**
  String settingsAgoHours(int hours);

  /// No description provided for @settingsAgoDays.
  ///
  /// In en, this message translates to:
  /// **'{days} d ago'**
  String settingsAgoDays(int days);

  /// No description provided for @settingsBgWaitingFirstData.
  ///
  /// In en, this message translates to:
  /// **'Monitoring is running, waiting for the first data…'**
  String get settingsBgWaitingFirstData;

  /// No description provided for @settingsBgLastCgmNone.
  ///
  /// In en, this message translates to:
  /// **'Last CGM reading: — (none yet)'**
  String get settingsBgLastCgmNone;

  /// No description provided for @settingsBgLastCgm.
  ///
  /// In en, this message translates to:
  /// **'Last CGM reading: {ago}'**
  String settingsBgLastCgm(String ago);

  /// No description provided for @settingsBgLastCgmStale.
  ///
  /// In en, this message translates to:
  /// **'Last CGM reading: {ago} — the sensor is not delivering data'**
  String settingsBgLastCgmStale(String ago);

  /// No description provided for @settingsBgCycles.
  ///
  /// In en, this message translates to:
  /// **'Cycle — service: {service} · safety net: {backup} · app: {app}'**
  String settingsBgCycles(String service, String backup, String app);

  /// No description provided for @settingsBgLastPush.
  ///
  /// In en, this message translates to:
  /// **'Last upload: {ago}'**
  String settingsBgLastPush(String ago);

  /// No description provided for @settingsBgLastError.
  ///
  /// In en, this message translates to:
  /// **'Last error: {error} ({ago})'**
  String settingsBgLastError(String error, String ago);

  /// No description provided for @settingsTestNotificationTitle.
  ///
  /// In en, this message translates to:
  /// **'Try a test notification'**
  String get settingsTestNotificationTitle;

  /// No description provided for @settingsTestNotificationSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Sends one test notification. If it does not arrive, an alarm will not arrive either.'**
  String get settingsTestNotificationSubtitle;

  /// No description provided for @settingsTestNotificationSent.
  ///
  /// In en, this message translates to:
  /// **'Sent. If nothing arrived within a few seconds, check the notification permission above.'**
  String get settingsTestNotificationSent;

  /// No description provided for @settingsTestNotificationFailed.
  ///
  /// In en, this message translates to:
  /// **'Failed to send: {error}'**
  String settingsTestNotificationFailed(String error);

  /// No description provided for @settingsTestLowAlarmTitle.
  ///
  /// In en, this message translates to:
  /// **'Test the low glucose alarm'**
  String get settingsTestLowAlarmTitle;

  /// No description provided for @settingsTestLowAlarmSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Sends a test alarm through the same channel and sound as a real low glucose alarm, including the Do Not Disturb override if you have it turned on and allowed above. It is not recorded as a real alarm.'**
  String get settingsTestLowAlarmSubtitle;

  /// No description provided for @settingsTestLowAlarmNotifTitle.
  ///
  /// In en, this message translates to:
  /// **'TEST — low glucose alarm'**
  String get settingsTestLowAlarmNotifTitle;

  /// No description provided for @settingsTestLowAlarmNotifBody.
  ///
  /// In en, this message translates to:
  /// **'This is only a test of the alarm. No glucose was measured.'**
  String get settingsTestLowAlarmNotifBody;

  /// No description provided for @settingsTestLowAlarmSent.
  ///
  /// In en, this message translates to:
  /// **'Test alarm sent. If you cannot hear it, check the notification permission and the Do Not Disturb override above, and the alarm volume and the low glucose alarm channel settings in the system.'**
  String get settingsTestLowAlarmSent;

  /// No description provided for @settingsDndDialogTitle.
  ///
  /// In en, this message translates to:
  /// **'🔕 Allow overriding Do Not Disturb'**
  String get settingsDndDialogTitle;

  /// No description provided for @settingsDndDialogBody.
  ///
  /// In en, this message translates to:
  /// **'For the low glucose alarm to wake you even in Do Not Disturb mode, you must allow GlucoBite access to the system \"Do Not Disturb\" settings.\n\nIn the next step, find GlucoBite in the list and turn the switch on.'**
  String get settingsDndDialogBody;

  /// No description provided for @settingsLater.
  ///
  /// In en, this message translates to:
  /// **'Later'**
  String get settingsLater;

  /// No description provided for @settingsDndOff.
  ///
  /// In en, this message translates to:
  /// **'Off — in Do Not Disturb mode, night-time hypoglycaemia will NOT wake you'**
  String get settingsDndOff;

  /// No description provided for @settingsDndActive.
  ///
  /// In en, this message translates to:
  /// **'The low glucose alarm will sound even in Do Not Disturb mode'**
  String get settingsDndActive;

  /// No description provided for @settingsDndChecking.
  ///
  /// In en, this message translates to:
  /// **'Checking status…'**
  String get settingsDndChecking;

  /// No description provided for @settingsDndMissingPermission.
  ///
  /// In en, this message translates to:
  /// **'System permission missing — you will not hear the alarm in Do Not Disturb mode'**
  String get settingsDndMissingPermission;

  /// No description provided for @settingsDndTitle.
  ///
  /// In en, this message translates to:
  /// **'Hypo alarm overrides Do Not Disturb'**
  String get settingsDndTitle;

  /// No description provided for @settingsDndScope.
  ///
  /// In en, this message translates to:
  /// **'Applies ONLY to low glucose. Dose reminders, check-up reminders and high glucose do not override Do Not Disturb.'**
  String get settingsDndScope;

  /// No description provided for @lluOmezeniPrihlaseni.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp has temporarily limited sign-ins (too many attempts in a short time). Don\'t retry — wait about 15–30 minutes, the app will then try again by itself.'**
  String get lluOmezeniPrihlaseni;

  /// No description provided for @jednotkyJenCileAPrahy.
  ///
  /// In en, this message translates to:
  /// **'Applies only to entering targets and thresholds. Elsewhere glucose is shown in mmol/L (in the setup wizard in the chosen unit — targets and the first sensor value).'**
  String get jednotkyJenCileAPrahy;

  /// No description provided for @loginUcetDeaktivovan.
  ///
  /// In en, this message translates to:
  /// **'The account is deactivated (the data is kept). Your server\'s administrator can enable it again — contact them.'**
  String get loginUcetDeaktivovan;

  /// No description provided for @alarmDokolaTitle.
  ///
  /// In en, this message translates to:
  /// **'Low glucose alarm keeps ringing'**
  String get alarmDokolaTitle;

  /// No description provided for @alarmDokolaDesc.
  ///
  /// In en, this message translates to:
  /// **'The alarm sound repeats until you open or dismiss the notification, or start using the app (pulling down the notification shade while the app is open also silences it) — for at most {minutes} minutes, then it goes quiet and, while glucose stays low, sounds again in 15 minutes. It keeps playing during a call (except in Do Not Disturb). In Do Not Disturb it plays through the system and another notification may interrupt it. Useful when a parent hears the alarm at night from another room. Default: off.'**
  String alarmDokolaDesc(int minutes);

  /// No description provided for @alarmDokolaPotrebujeNerusit.
  ///
  /// In en, this message translates to:
  /// **'Keeps ringing only with the switch above turned on (alarm through Do Not Disturb).'**
  String get alarmDokolaPotrebujeNerusit;

  /// No description provided for @syncPanelTitle.
  ///
  /// In en, this message translates to:
  /// **'Synchronization'**
  String get syncPanelTitle;

  /// No description provided for @syncPanelPosledni.
  ///
  /// In en, this message translates to:
  /// **'Last synchronization: {when}'**
  String syncPanelPosledni(String when);

  /// No description provided for @syncPanelVseOdeslano.
  ///
  /// In en, this message translates to:
  /// **'✓ Everything sent — nothing is waiting in the phone.'**
  String get syncPanelVseOdeslano;

  /// No description provided for @syncPanelCeka.
  ///
  /// In en, this message translates to:
  /// **'Waiting to be sent: {popis}. Nothing is deleted, the app keeps trying.'**
  String syncPanelCeka(String popis);

  /// No description provided for @syncPanelZjistuji.
  ///
  /// In en, this message translates to:
  /// **'Checking what is waiting to be sent…'**
  String get syncPanelZjistuji;

  /// No description provided for @syncPanelNevime.
  ///
  /// In en, this message translates to:
  /// **'Could not find out what is waiting to be sent. Try sending again.'**
  String get syncPanelNevime;

  /// No description provided for @syncPanelProbiha.
  ///
  /// In en, this message translates to:
  /// **'Sending…'**
  String get syncPanelProbiha;

  /// No description provided for @watchdogTitle.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Background glucose monitoring is not running'**
  String get watchdogTitle;

  /// No description provided for @watchdogBody.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite has not collected sensor data for {minutes} minutes. Alarms (including the night hypo alarm) are NOT being evaluated now. Open the app. If this keeps happening, check Settings → Background monitoring and battery optimization; on Xiaomi, Huawei, Honor, Oppo, Realme, OnePlus and Vivo phones also Autostart.'**
  String watchdogBody(int minutes);

  /// No description provided for @settingsDndNoAccessWarn.
  ///
  /// In en, this message translates to:
  /// **'Without the \"Do Not Disturb access\" permission, Android will silence the alarm.'**
  String get settingsDndNoAccessWarn;

  /// No description provided for @settingsAllow.
  ///
  /// In en, this message translates to:
  /// **'Allow'**
  String get settingsAllow;

  /// No description provided for @exactAlarmDenied.
  ///
  /// In en, this message translates to:
  /// **'⛔ The system has denied the app exact alarms — dose reminders and the monitoring safety net may come late'**
  String get exactAlarmDenied;

  /// No description provided for @profileIsfHelpBody.
  ///
  /// In en, this message translates to:
  /// **'Determines by how many mmol/L 1 U of insulin lowers glucose.\n\nWhere to find it:\n• From your diabetologist (most accurate)\n• The app estimates it from history (5+ corrections)\n• Or Rule of 100: ISF = 100 / TDD\n\nPriority: from history for the part of the day > from history for the whole day > manual (only if entered) > Rule of 100\nTypical values: 1.5 – 4.0 mmol/L/U'**
  String get profileIsfHelpBody;

  /// No description provided for @profileLoadErrorTitle.
  ///
  /// In en, this message translates to:
  /// **'Could not load the profile'**
  String get profileLoadErrorTitle;

  /// No description provided for @profileLoadErrorCheckConnection.
  ///
  /// In en, this message translates to:
  /// **'Check your connection.'**
  String get profileLoadErrorCheckConnection;

  /// No description provided for @profileLoadErrorNothingSaved.
  ///
  /// In en, this message translates to:
  /// **'Until the profile loads, nothing can be saved — nothing will be overwritten.'**
  String get profileLoadErrorNothingSaved;

  /// No description provided for @profileRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get profileRetry;

  /// No description provided for @accountTitle.
  ///
  /// In en, this message translates to:
  /// **'Account and identity'**
  String get accountTitle;

  /// No description provided for @accountSaved.
  ///
  /// In en, this message translates to:
  /// **'Account saved'**
  String get accountSaved;

  /// No description provided for @accountSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not save: {error}'**
  String accountSaveFailed(String error);

  /// No description provided for @accountIdentitySection.
  ///
  /// In en, this message translates to:
  /// **'Identity'**
  String get accountIdentitySection;

  /// No description provided for @accountFirstNameHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. John'**
  String get accountFirstNameHint;

  /// No description provided for @accountLastNameHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. Doe'**
  String get accountLastNameHint;

  /// No description provided for @accountMaxChars.
  ///
  /// In en, this message translates to:
  /// **'Max. {max} characters'**
  String accountMaxChars(int max);

  /// No description provided for @accountAddress.
  ///
  /// In en, this message translates to:
  /// **'Address'**
  String get accountAddress;

  /// No description provided for @accountAddressHint.
  ///
  /// In en, this message translates to:
  /// **'Street, city, postcode'**
  String get accountAddressHint;

  /// No description provided for @accountLoginSection.
  ///
  /// In en, this message translates to:
  /// **'Login details'**
  String get accountLoginSection;

  /// No description provided for @accountUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Unavailable'**
  String get accountUnavailable;

  /// No description provided for @accountPrivacyNote.
  ///
  /// In en, this message translates to:
  /// **'🔒 Your data is stored only on your server. It is not shared with third parties.'**
  String get accountPrivacyNote;

  /// No description provided for @accountSave.
  ///
  /// In en, this message translates to:
  /// **'Save account'**
  String get accountSave;

  /// No description provided for @accountPasswordChanged.
  ///
  /// In en, this message translates to:
  /// **'Password has been changed'**
  String get accountPasswordChanged;

  /// No description provided for @accountChangePasswordTitle.
  ///
  /// In en, this message translates to:
  /// **'Change password'**
  String get accountChangePasswordTitle;

  /// No description provided for @accountCurrentPassword.
  ///
  /// In en, this message translates to:
  /// **'Current password'**
  String get accountCurrentPassword;

  /// No description provided for @accountCurrentPasswordRequired.
  ///
  /// In en, this message translates to:
  /// **'Enter your current password'**
  String get accountCurrentPasswordRequired;

  /// No description provided for @accountPasswordMinHint.
  ///
  /// In en, this message translates to:
  /// **'At least 8 characters'**
  String get accountPasswordMinHint;

  /// No description provided for @accountPasswordTooShort.
  ///
  /// In en, this message translates to:
  /// **'Password must be at least 8 characters long'**
  String get accountPasswordTooShort;

  /// No description provided for @accountPasswordMustDiffer.
  ///
  /// In en, this message translates to:
  /// **'The new password must be different'**
  String get accountPasswordMustDiffer;

  /// No description provided for @accountNewPasswordAgain.
  ///
  /// In en, this message translates to:
  /// **'New password again'**
  String get accountNewPasswordAgain;

  /// No description provided for @accountChangePasswordButton.
  ///
  /// In en, this message translates to:
  /// **'Change password'**
  String get accountChangePasswordButton;

  /// No description provided for @loginForcedLogoutTitle.
  ///
  /// In en, this message translates to:
  /// **'You have been logged out'**
  String get loginForcedLogoutTitle;

  /// No description provided for @loginForcedLogoutBody.
  ///
  /// In en, this message translates to:
  /// **'The app lost its login to the server. Since then, alarms are NOT being evaluated — including the night-time hypo alarm. Please log in again; monitoring will then start on its own.'**
  String get loginForcedLogoutBody;

  /// No description provided for @loginTemporaryError.
  ///
  /// In en, this message translates to:
  /// **'Automatic login did not work just now (probably no network). You are still logged in on the phone — try again once you have a network, or log in below.'**
  String get loginTemporaryError;

  /// No description provided for @loginRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get loginRetry;

  /// No description provided for @pendingSyncAttentionTitle.
  ///
  /// In en, this message translates to:
  /// **'Needs attention'**
  String get pendingSyncAttentionTitle;

  /// No description provided for @pendingSyncAttentionCatalog.
  ///
  /// In en, this message translates to:
  /// **'Meals catalogue: {count} — waiting for your decision (an edit or a phone × server difference).'**
  String pendingSyncAttentionCatalog(int count);

  /// No description provided for @pendingSyncAttentionHistory.
  ///
  /// In en, this message translates to:
  /// **'Record history: {count} — the server did not accept the record, it stays on the phone.'**
  String pendingSyncAttentionHistory(int count);

  /// No description provided for @pendingSyncAttentionStuck.
  ///
  /// In en, this message translates to:
  /// **'⚠ Cannot be sent: {count} — waiting for more than {days} days. Nothing is deleted, the app keeps trying.'**
  String pendingSyncAttentionStuck(int count, int days);

  /// No description provided for @pendingSyncAttentionDoses.
  ///
  /// In en, this message translates to:
  /// **'⚠ Insulin doses: {count} — the server did not accept them (e.g. amount out of range or a time in the future). They stay on the phone and in the history — correct or delete them.'**
  String pendingSyncAttentionDoses(int count);

  /// No description provided for @pendingSyncAttentionGlucose.
  ///
  /// In en, this message translates to:
  /// **'⚠ Glucose: {count} — the server did not accept the value (out of range or an invalid time). It stays on the phone and is no longer sent to the server.'**
  String pendingSyncAttentionGlucose(int count);

  /// No description provided for @pendingSyncOpenCatalog.
  ///
  /// In en, this message translates to:
  /// **'Open meals catalogue'**
  String get pendingSyncOpenCatalog;

  /// No description provided for @pendingSyncOpenHistory.
  ///
  /// In en, this message translates to:
  /// **'Open record history'**
  String get pendingSyncOpenHistory;

  /// No description provided for @pendingSyncRetrySend.
  ///
  /// In en, this message translates to:
  /// **'Try sending again'**
  String get pendingSyncRetrySend;

  /// No description provided for @pendingSyncAttentionLinks.
  ///
  /// In en, this message translates to:
  /// **'⚠ Dose-to-meal link: {count} — waiting for more than {hours} h. Nothing is deleted, the app keeps trying; the reason is below.'**
  String pendingSyncAttentionLinks(int count, int hours);

  /// No description provided for @syncDuvodJidloOdmitnuto.
  ///
  /// In en, this message translates to:
  /// **'the server did not accept the meal this dose belongs to — the link is waiting for it'**
  String get syncDuvodJidloOdmitnuto;

  /// No description provided for @syncDuvodJidloNeodeslano.
  ///
  /// In en, this message translates to:
  /// **'the meal has not been sent to the server yet — the link will wait and go out on its own'**
  String get syncDuvodJidloNeodeslano;

  /// No description provided for @syncDuvodDavkaNeodeslana.
  ///
  /// In en, this message translates to:
  /// **'the dose has not been sent to the server yet — the link will wait and go out on its own'**
  String get syncDuvodDavkaNeodeslana;

  /// No description provided for @syncDuvodDavkaOdmitnuta.
  ///
  /// In en, this message translates to:
  /// **'the server did not accept the dose — the link is waiting for it'**
  String get syncDuvodDavkaOdmitnuta;

  /// No description provided for @syncDuvodDavkaBezId.
  ///
  /// In en, this message translates to:
  /// **'the server has not confirmed the dose yet (the phone does not know its server number) — the app is looking it up itself'**
  String get syncDuvodDavkaBezId;

  /// No description provided for @syncDuvodDavkaNaServeruNeni.
  ///
  /// In en, this message translates to:
  /// **'the server does not have this dose (probably deleted earlier and read again from the pen) — the app cannot link it on its own'**
  String get syncDuvodDavkaNaServeruNeni;

  /// No description provided for @syncDuvodJidloSmazano.
  ///
  /// In en, this message translates to:
  /// **'the meal was deleted on the phone — the link has nowhere to go'**
  String get syncDuvodJidloSmazano;

  /// No description provided for @syncDuvodServerOdmitl.
  ///
  /// In en, this message translates to:
  /// **'the server rejected the record (error {kod})'**
  String syncDuvodServerOdmitl(String kod);

  /// No description provided for @syncDuvodVypadek.
  ///
  /// In en, this message translates to:
  /// **'connection or server outage — the app keeps trying'**
  String get syncDuvodVypadek;

  /// No description provided for @syncDuvodNeznamy.
  ///
  /// In en, this message translates to:
  /// **'reason unknown (the app did not record it)'**
  String get syncDuvodNeznamy;

  /// No description provided for @syncCoUdelatJidlo.
  ///
  /// In en, this message translates to:
  /// **'What to do: open the meal {cas} in the record history, check it and save it again — or tap “Try sending again”.'**
  String syncCoUdelatJidlo(String cas);

  /// No description provided for @syncCoUdelatDavka.
  ///
  /// In en, this message translates to:
  /// **'What to do: open the dose {cas} in the record history and check it (correct or delete it).'**
  String syncCoUdelatDavka(String cas);

  /// No description provided for @syncCoUdelatPriradit.
  ///
  /// In en, this message translates to:
  /// **'What to do: open the dose {cas} in the record history and link it to the right meal again.'**
  String syncCoUdelatPriradit(String cas);

  /// No description provided for @syncCoUdelatZnovu.
  ///
  /// In en, this message translates to:
  /// **'What to do: tap “Try sending again”.'**
  String get syncCoUdelatZnovu;

  /// No description provided for @syncCoUdelatNahlasit.
  ///
  /// In en, this message translates to:
  /// **'What to do: the dose stays on the phone; please report this to the app administrator — nothing was deleted.'**
  String get syncCoUdelatNahlasit;

  /// No description provided for @syncCoUdelatPockat.
  ///
  /// In en, this message translates to:
  /// **'What to do: nothing — it will go out on its own; if it takes long, tap “Try sending again”.'**
  String get syncCoUdelatPockat;

  /// No description provided for @syncPolozkaJidlo.
  ///
  /// In en, this message translates to:
  /// **'Meal “{nazev}” ({cas}): {duvod}.'**
  String syncPolozkaJidlo(String nazev, String cas, String duvod);

  /// No description provided for @syncPolozkaJidloBezNazvu.
  ///
  /// In en, this message translates to:
  /// **'Meal ({cas}): {duvod}.'**
  String syncPolozkaJidloBezNazvu(String cas, String duvod);

  /// No description provided for @syncPolozkaVazba.
  ///
  /// In en, this message translates to:
  /// **'Link of the dose from {cas} to a meal: {duvod}.'**
  String syncPolozkaVazba(String cas, String duvod);

  /// No description provided for @syncPolozkaJine.
  ///
  /// In en, this message translates to:
  /// **'Record ({cas}): {duvod}.'**
  String syncPolozkaJine(String cas, String duvod);

  /// No description provided for @syncPolozkyDalsi.
  ///
  /// In en, this message translates to:
  /// **'… and more: {count}'**
  String syncPolozkyDalsi(int count);

  /// No description provided for @syncZnovuOdesilam.
  ///
  /// In en, this message translates to:
  /// **'Sending again…'**
  String get syncZnovuOdesilam;

  /// No description provided for @syncZnovuBezi.
  ///
  /// In en, this message translates to:
  /// **'Sync is already running — wait a moment and then check the icon; if it is still lit, try again.'**
  String get syncZnovuBezi;

  /// No description provided for @syncZnovuOffline.
  ///
  /// In en, this message translates to:
  /// **'You are offline. Back in the queue: {count} — it will be sent on its own once connected.'**
  String syncZnovuOffline(int count);

  /// No description provided for @syncZnovuChyba.
  ///
  /// In en, this message translates to:
  /// **'Sync did not succeed right now (network or server). Nothing was deleted — try again later.'**
  String get syncZnovuChyba;

  /// No description provided for @syncZnovuOdeslano.
  ///
  /// In en, this message translates to:
  /// **'Sent: {count}.'**
  String syncZnovuOdeslano(int count);

  /// No description provided for @syncZnovuBlokovano.
  ///
  /// In en, this message translates to:
  /// **'Still blocked: {count} — {duvod}.'**
  String syncZnovuBlokovano(int count, String duvod);

  /// No description provided for @syncZnovuCeka.
  ///
  /// In en, this message translates to:
  /// **'Waiting: {count} — {duvod}.'**
  String syncZnovuCeka(int count, String duvod);

  /// No description provided for @syncZnovuNicNevisi.
  ///
  /// In en, this message translates to:
  /// **'Nothing else is pending.'**
  String get syncZnovuNicNevisi;

  /// No description provided for @historieNenabiziSe.
  ///
  /// In en, this message translates to:
  /// **'📊 “From history” is not offered yet — only {pocet} of the {min} needed meals with their own dose were evaluated as successful.'**
  String historieNenabiziSe(int pocet, int min);

  /// No description provided for @historieDuvodZadnyZaznam.
  ///
  /// In en, this message translates to:
  /// **'This meal has no record in the history yet.'**
  String get historieDuvodZadnyZaznam;

  /// No description provided for @historieDuvodCeka.
  ///
  /// In en, this message translates to:
  /// **'⏳ Waiting for evaluation: {count} — evaluated automatically, at the earliest 4 h after the meal.'**
  String historieDuvodCeka(int count);

  /// No description provided for @historieDuvodNelzePosoudit.
  ///
  /// In en, this message translates to:
  /// **'❔ Cannot be assessed: {count} — data after the meal were missing (typically a CGM gap), so they do not count.'**
  String historieDuvodNelzePosoudit(int count);

  /// No description provided for @historieDuvodNeuspech.
  ///
  /// In en, this message translates to:
  /// **'❌ Not successful: {count} — glucose after the meal was not on target, so they are not used for the suggestion.'**
  String historieDuvodNeuspech(int count);

  /// No description provided for @historieDuvodSdileny.
  ///
  /// In en, this message translates to:
  /// **'👥 Shared bolus: {count} — one dose for several meals, it cannot be split.'**
  String historieDuvodSdileny(int count);

  /// No description provided for @historieDuvodBezDavky.
  ///
  /// In en, this message translates to:
  /// **'💉 Without its own dose: {count} — no dose was linked to the meal (only a correction or a dose for another meal).'**
  String historieDuvodBezDavky(int count);

  /// No description provided for @historieDuvodJinaSkupina.
  ///
  /// In en, this message translates to:
  /// **'🔀 Different amount of active insulin: {count} — the app now only uses meals with active insulin similar to what you have now.'**
  String historieDuvodJinaSkupina(int count);

  /// No description provided for @historieDuvodPribude.
  ///
  /// In en, this message translates to:
  /// **'It will be offered automatically once there are {min} successful meals with their own dose.'**
  String historieDuvodPribude(int min);

  /// No description provided for @historieDuvodBezMealId.
  ///
  /// In en, this message translates to:
  /// **'📊 “From history” is not offered: the meal has no server number (it is not in the catalogue or has not been sent yet), so the app cannot find its history.'**
  String get historieDuvodBezMealId;

  /// No description provided for @historieDuvodServerNeposila.
  ///
  /// In en, this message translates to:
  /// **'📊 “From history” is not offered yet ({pocet} of the {min} needed meals counted). We do not know exactly why — the server does not send the reason (older server version).'**
  String historieDuvodServerNeposila(int pocet, int min);

  /// No description provided for @historieDuvodNespocitano.
  ///
  /// In en, this message translates to:
  /// **'📊 “From history” is not offered yet ({pocet} of the {min} needed meals counted). We do not know exactly why right now — the server could not work out the reason this time; try again later.'**
  String historieDuvodNespocitano(int pocet, int min);

  /// No description provided for @bloodPressureErrorBothRequired.
  ///
  /// In en, this message translates to:
  /// **'Enter both systolic and diastolic pressure (whole numbers).'**
  String get bloodPressureErrorBothRequired;

  /// No description provided for @bloodPressureErrorSysRange.
  ///
  /// In en, this message translates to:
  /// **'Systolic must be {min}–{max} mmHg.'**
  String bloodPressureErrorSysRange(int min, int max);

  /// No description provided for @bloodPressureErrorDiaRange.
  ///
  /// In en, this message translates to:
  /// **'Diastolic must be {min}–{max} mmHg.'**
  String bloodPressureErrorDiaRange(int min, int max);

  /// No description provided for @bloodPressureErrorSysNotAboveDia.
  ///
  /// In en, this message translates to:
  /// **'Enter valid values (systolic > diastolic)'**
  String get bloodPressureErrorSysNotAboveDia;

  /// No description provided for @bloodPressureErrorPulseRange.
  ///
  /// In en, this message translates to:
  /// **'Pulse must be {min}–{max} beats/min.'**
  String bloodPressureErrorPulseRange(int min, int max);

  /// No description provided for @bloodPressureErrorNoteTooLong.
  ///
  /// In en, this message translates to:
  /// **'The note is longer than {max} characters.'**
  String bloodPressureErrorNoteTooLong(int max);

  /// No description provided for @bloodPressureSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'The reading was not saved: {error}'**
  String bloodPressureSaveFailed(String error);

  /// No description provided for @bloodPressureSaved.
  ///
  /// In en, this message translates to:
  /// **'Reading saved'**
  String get bloodPressureSaved;

  /// No description provided for @bloodPressureTitle.
  ///
  /// In en, this message translates to:
  /// **'🩺 Blood pressure reading'**
  String get bloodPressureTitle;

  /// No description provided for @bloodPressureSystolicLabel.
  ///
  /// In en, this message translates to:
  /// **'Systolic (mmHg)'**
  String get bloodPressureSystolicLabel;

  /// No description provided for @bloodPressureDiastolicLabel.
  ///
  /// In en, this message translates to:
  /// **'Diastolic (mmHg)'**
  String get bloodPressureDiastolicLabel;

  /// No description provided for @bloodPressurePulseLabel.
  ///
  /// In en, this message translates to:
  /// **'Pulse (bpm) — optional'**
  String get bloodPressurePulseLabel;

  /// No description provided for @bloodPressureNoteLabel.
  ///
  /// In en, this message translates to:
  /// **'Note (optional)'**
  String get bloodPressureNoteLabel;

  /// No description provided for @bloodPressureClassNormal.
  ///
  /// In en, this message translates to:
  /// **'🟢 Normal (<120/80)'**
  String get bloodPressureClassNormal;

  /// No description provided for @bloodPressureClassElevated.
  ///
  /// In en, this message translates to:
  /// **'🟡 Elevated (120-129/<80)'**
  String get bloodPressureClassElevated;

  /// No description provided for @bloodPressureClassHyper1.
  ///
  /// In en, this message translates to:
  /// **'🟠 Hypertension stage 1 (130-139/80-89)'**
  String get bloodPressureClassHyper1;

  /// No description provided for @bloodPressureClassHyper2.
  ///
  /// In en, this message translates to:
  /// **'🔴 Hypertension stage 2 (≥140/≥90)'**
  String get bloodPressureClassHyper2;

  /// No description provided for @bloodPressureReference.
  ///
  /// In en, this message translates to:
  /// **'Normal: <120/80\nElevated: 120-129/<80\nHypertension stage 1: 130-139/80-89\nHypertension stage 2: ≥140/≥90\nADA 2025 target (T1D): <130/80'**
  String get bloodPressureReference;

  /// No description provided for @bloodPressureSave.
  ///
  /// In en, this message translates to:
  /// **'Save reading'**
  String get bloodPressureSave;

  /// No description provided for @settingsRestoreVaultNotSaved.
  ///
  /// In en, this message translates to:
  /// **'Alarm thresholds have been restored from the backup, but {items} could not be saved to the phone (the phone\'s secure storage is not working). Check them in Settings.'**
  String settingsRestoreVaultNotSaved(String items);

  /// No description provided for @settingsRestoreNotVerified.
  ///
  /// In en, this message translates to:
  /// **'Settings have not been verified against the server yet'**
  String get settingsRestoreNotVerified;

  /// No description provided for @settingsRestoreDownloadFailed.
  ///
  /// In en, this message translates to:
  /// **'Settings could not be downloaded from the server'**
  String get settingsRestoreDownloadFailed;

  /// No description provided for @settingsRestoreMaybeDefaults.
  ///
  /// In en, this message translates to:
  /// **'— the alarm thresholds below may be DEFAULTS, not yours'**
  String get settingsRestoreMaybeDefaults;

  /// No description provided for @settingsRestoreRetryAuto.
  ///
  /// In en, this message translates to:
  /// **'We will try again automatically.'**
  String get settingsRestoreRetryAuto;

  /// No description provided for @settingsRestoreFailuresInRow.
  ///
  /// In en, this message translates to:
  /// **'{count}× in a row'**
  String settingsRestoreFailuresInRow(int count);

  /// No description provided for @settingsRestoreRetrying.
  ///
  /// In en, this message translates to:
  /// **'Trying…'**
  String get settingsRestoreRetrying;

  /// No description provided for @settingsRestoreRetryNow.
  ///
  /// In en, this message translates to:
  /// **'Try now'**
  String get settingsRestoreRetryNow;

  /// No description provided for @settingsRestoreKeySensorType.
  ///
  /// In en, this message translates to:
  /// **'sensor type'**
  String get settingsRestoreKeySensorType;

  /// No description provided for @settingsRestoreKeyPenType.
  ///
  /// In en, this message translates to:
  /// **'pen type'**
  String get settingsRestoreKeyPenType;

  /// No description provided for @settingsRestoreKeyGlucoseUnit.
  ///
  /// In en, this message translates to:
  /// **'glucose unit'**
  String get settingsRestoreKeyGlucoseUnit;

  /// No description provided for @settingsRestoreListAnd.
  ///
  /// In en, this message translates to:
  /// **'{list} and {last}'**
  String settingsRestoreListAnd(String list, String last);

  /// No description provided for @wizardV2TargetRestoreRecommended.
  ///
  /// In en, this message translates to:
  /// **'Restore recommended'**
  String get wizardV2TargetRestoreRecommended;

  /// No description provided for @wizardV2ProfileSavePartial.
  ///
  /// In en, this message translates to:
  /// **'Name and weight saved, ICR/ISF NOT yet — the profile could not be loaded. You can continue, but save ICR/ISF again.'**
  String get wizardV2ProfileSavePartial;

  /// No description provided for @bolusOfferNotOfferedOffline.
  ///
  /// In en, this message translates to:
  /// **'Meal saved offline 💾 — it will sync once you\'re connected. A bolus recommendation is not available without a connection.'**
  String get bolusOfferNotOfferedOffline;

  /// No description provided for @bolusOfferNotOfferedTooOld.
  ///
  /// In en, this message translates to:
  /// **'Meal recorded retrospectively. A bolus recommendation is not available for meals older than 1 hour.'**
  String get bolusOfferNotOfferedTooOld;

  /// No description provided for @bolusOfferNotOfferedNoCarbs.
  ///
  /// In en, this message translates to:
  /// **'Meal saved. I\'m not offering a dose recommendation — the meal has no carbs and the app has no history for it. Add the carbs in the catalogue.'**
  String get bolusOfferNotOfferedNoCarbs;

  /// No description provided for @quickAddMealNoCarbsSaved.
  ///
  /// In en, this message translates to:
  /// **'Meal saved. It has 0 g of carbs, so I\'m not offering a meal dose.'**
  String get quickAddMealNoCarbsSaved;

  /// No description provided for @dashboardTirSection.
  ///
  /// In en, this message translates to:
  /// **'Time in range — {hours} h'**
  String dashboardTirSection(int hours);

  /// No description provided for @dashboardAppointmentSection.
  ///
  /// In en, this message translates to:
  /// **'Doctor\'s appointment'**
  String get dashboardAppointmentSection;

  /// No description provided for @dashboardAlarmsFollowThisSensor.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite alarms now follow this sensor.'**
  String get dashboardAlarmsFollowThisSensor;

  /// No description provided for @dashboardLegendInsulin.
  ///
  /// In en, this message translates to:
  /// **'Insulin'**
  String get dashboardLegendInsulin;

  /// No description provided for @dashboardLegendMeal.
  ///
  /// In en, this message translates to:
  /// **'Meal'**
  String get dashboardLegendMeal;

  /// No description provided for @dashboardChartTarget.
  ///
  /// In en, this message translates to:
  /// **'Target {low}–{high} · {mode}'**
  String dashboardChartTarget(String low, String high, String mode);

  /// No description provided for @dashboardChartSmoothed.
  ///
  /// In en, this message translates to:
  /// **'Smoothed'**
  String get dashboardChartSmoothed;

  /// No description provided for @dashboardChartRaw.
  ///
  /// In en, this message translates to:
  /// **'Raw data'**
  String get dashboardChartRaw;

  /// No description provided for @dashboardBothSensorsActive.
  ///
  /// In en, this message translates to:
  /// **'Both sensors active'**
  String get dashboardBothSensorsActive;

  /// No description provided for @dashboardStaleDataMinutes.
  ///
  /// In en, this message translates to:
  /// **'Old data · {minutes} min ago · waiting for a new reading'**
  String dashboardStaleDataMinutes(int minutes);

  /// No description provided for @dashboardStaleDataHours.
  ///
  /// In en, this message translates to:
  /// **'Old data · {hours} h ago · waiting for a new reading'**
  String dashboardStaleDataHours(int hours);

  /// No description provided for @dashboardStaleDataDays.
  ///
  /// In en, this message translates to:
  /// **'Old data · {days} d ago · waiting for a new reading'**
  String dashboardStaleDataDays(int days);

  /// No description provided for @cgmPriorityPromptQuestionTwo.
  ///
  /// In en, this message translates to:
  /// **'I can see two sensors ({labels}) — which one is your main one? Alarms, doses and the chart will follow it.'**
  String cgmPriorityPromptQuestionTwo(String labels);

  /// No description provided for @cgmPriorityPromptQuestionMany.
  ///
  /// In en, this message translates to:
  /// **'I can see several sensors ({labels}) — which one is your main one? Alarms, doses and the chart will follow it.'**
  String cgmPriorityPromptQuestionMany(String labels);

  /// No description provided for @cgmPriorityPromptInterim.
  ///
  /// In en, this message translates to:
  /// **'Until you choose, GlucoBite alarms watch all sensors.'**
  String get cgmPriorityPromptInterim;

  /// No description provided for @cgmPriorityPromptLater.
  ///
  /// In en, this message translates to:
  /// **'Later'**
  String get cgmPriorityPromptLater;

  /// No description provided for @cgmPriorityPromptReminder.
  ///
  /// In en, this message translates to:
  /// **'Alarms are watching both sensors — choose the priority one'**
  String get cgmPriorityPromptReminder;

  /// No description provided for @dashboardPrimeDoseLabel.
  ///
  /// In en, this message translates to:
  /// **'priming shot'**
  String get dashboardPrimeDoseLabel;

  /// No description provided for @dashboardDoseRapid.
  ///
  /// In en, this message translates to:
  /// **'Rapid'**
  String get dashboardDoseRapid;

  /// No description provided for @dashboardDoseLong.
  ///
  /// In en, this message translates to:
  /// **'Long-acting'**
  String get dashboardDoseLong;

  /// No description provided for @morningStrainComponentTemperature.
  ///
  /// In en, this message translates to:
  /// **'temperature'**
  String get morningStrainComponentTemperature;

  /// No description provided for @morningStrainComponentSleep.
  ///
  /// In en, this message translates to:
  /// **'sleep'**
  String get morningStrainComponentSleep;

  /// No description provided for @morningStrainComponentRestingHr.
  ///
  /// In en, this message translates to:
  /// **'resting heart rate'**
  String get morningStrainComponentRestingHr;

  /// No description provided for @morningStrainComponentReadiness.
  ///
  /// In en, this message translates to:
  /// **'readiness'**
  String get morningStrainComponentReadiness;

  /// No description provided for @morningStrainDataFrom.
  ///
  /// In en, this message translates to:
  /// **'Data from {day}/{month} — not from last night'**
  String morningStrainDataFrom(int day, int month);

  /// No description provided for @morningStrainNightUnknown.
  ///
  /// In en, this message translates to:
  /// **'We don\'t know which night the data is from'**
  String get morningStrainNightUnknown;

  /// No description provided for @morningStrainRiskHigh.
  ///
  /// In en, this message translates to:
  /// **'high risk'**
  String get morningStrainRiskHigh;

  /// No description provided for @morningStrainRiskElevated.
  ///
  /// In en, this message translates to:
  /// **'elevated risk'**
  String get morningStrainRiskElevated;

  /// No description provided for @morningStrainRiskMild.
  ///
  /// In en, this message translates to:
  /// **'mild risk'**
  String get morningStrainRiskMild;

  /// No description provided for @morningStrainRiskLow.
  ///
  /// In en, this message translates to:
  /// **'low risk'**
  String get morningStrainRiskLow;

  /// No description provided for @morningStrainTitle.
  ///
  /// In en, this message translates to:
  /// **'Morning prediction: {score}/100'**
  String morningStrainTitle(int score);

  /// No description provided for @morningStrainMissing.
  ///
  /// In en, this message translates to:
  /// **'Missing: {components}'**
  String morningStrainMissing(String components);

  /// No description provided for @dashboardStatAvg.
  ///
  /// In en, this message translates to:
  /// **'Avg'**
  String get dashboardStatAvg;

  /// No description provided for @rescueErrorMaxPieces.
  ///
  /// In en, this message translates to:
  /// **'At most {max} pcs. More? Enter grams under “Something else this time”.'**
  String rescueErrorMaxPieces(int max);

  /// No description provided for @rescueErrorMaxGrams.
  ///
  /// In en, this message translates to:
  /// **'At most {max} g.'**
  String rescueErrorMaxGrams(int max);

  /// No description provided for @rescueErrorMaxGramsTotal.
  ///
  /// In en, this message translates to:
  /// **'At most {max} g in total.'**
  String rescueErrorMaxGramsTotal(int max);

  /// No description provided for @rescueTimeYesterday.
  ///
  /// In en, this message translates to:
  /// **'yesterday'**
  String get rescueTimeYesterday;

  /// No description provided for @isfDisagreeTitle.
  ///
  /// In en, this message translates to:
  /// **'Manual ISF × from history'**
  String get isfDisagreeTitle;

  /// No description provided for @isfDisagreeDeleteManual.
  ///
  /// In en, this message translates to:
  /// **'Delete manual'**
  String get isfDisagreeDeleteManual;

  /// No description provided for @isfDisagreeEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get isfDisagreeEdit;

  /// No description provided for @isfDisagreeKeep.
  ///
  /// In en, this message translates to:
  /// **'Keep'**
  String get isfDisagreeKeep;

  /// No description provided for @isfDisagreeDeleted.
  ///
  /// In en, this message translates to:
  /// **'Manual ISF deleted.'**
  String get isfDisagreeDeleted;

  /// No description provided for @isfDisagreeKept.
  ///
  /// In en, this message translates to:
  /// **'OK, I\'m keeping the manual ISF.'**
  String get isfDisagreeKept;

  /// No description provided for @isfDisagreeSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'The choice could not be saved — I\'ll ask again next time.'**
  String get isfDisagreeSaveFailed;

  /// No description provided for @cgmConnectAccountChanged.
  ///
  /// In en, this message translates to:
  /// **'The account changed in the meantime — connect the sensor again.'**
  String get cgmConnectAccountChanged;

  /// No description provided for @insulinPensAutoPrimeTitle.
  ///
  /// In en, this message translates to:
  /// **'Detect priming shots automatically'**
  String get insulinPensAutoPrimeTitle;

  /// No description provided for @insulinPensAutoPrimeInfo.
  ///
  /// In en, this message translates to:
  /// **'The pen records a priming shot (flow test) as a dose. When on: an entry of up to {units} U followed within {minutes} min by another entry from this pen is marked as a priming shot — it does not count towards active insulin (it is still deducted from the pen supply). Applies only to doses read from the pen, not to manual entries.'**
  String insulinPensAutoPrimeInfo(String units, int minutes);

  /// No description provided for @insulinPensAutoPrimeMaxLabel.
  ///
  /// In en, this message translates to:
  /// **'Priming shot up to'**
  String get insulinPensAutoPrimeMaxLabel;

  /// No description provided for @insulinPensAutoPrimeWindowLabel.
  ///
  /// In en, this message translates to:
  /// **'Next dose within'**
  String get insulinPensAutoPrimeWindowLabel;

  /// No description provided for @insulinPensAutoPrimeWindowValue.
  ///
  /// In en, this message translates to:
  /// **'{minutes} min'**
  String insulinPensAutoPrimeWindowValue(int minutes);

  /// No description provided for @insulinPensAutoPrimeUndoHint.
  ///
  /// In en, this message translates to:
  /// **'After a scan you will see what was marked and can undo it. The last entry with nothing after it yet is not marked — the next scan decides.'**
  String get insulinPensAutoPrimeUndoHint;

  /// No description provided for @penScanAutoPrimeMarked.
  ///
  /// In en, this message translates to:
  /// **'First entry ({units} U, {time}) marked as a priming shot.'**
  String penScanAutoPrimeMarked(String units, String time);

  /// No description provided for @penScanAutoPrimeMarkedMany.
  ///
  /// In en, this message translates to:
  /// **'Marked as priming shots: {count}.'**
  String penScanAutoPrimeMarkedMany(int count);

  /// No description provided for @penScanAutoPrimeUndo.
  ///
  /// In en, this message translates to:
  /// **'Undo'**
  String get penScanAutoPrimeUndo;

  /// No description provided for @penScanAutoPrimeUndone.
  ///
  /// In en, this message translates to:
  /// **'Undone — {units} U counts as a dose.'**
  String penScanAutoPrimeUndone(String units);

  /// No description provided for @penScanAutoPrimeFootnote.
  ///
  /// In en, this message translates to:
  /// **'A priming shot does not count towards active insulin. You can also change it in the record history.'**
  String get penScanAutoPrimeFootnote;

  /// No description provided for @penScanAutoPrimeUndoFailed.
  ///
  /// In en, this message translates to:
  /// **'Undo failed — unmark it in the record history (Pen priming).'**
  String get penScanAutoPrimeUndoFailed;

  /// No description provided for @recordHistoryPrimeLabel.
  ///
  /// In en, this message translates to:
  /// **'priming shot'**
  String get recordHistoryPrimeLabel;

  /// No description provided for @recordHistoryPrimeAutoLabel.
  ///
  /// In en, this message translates to:
  /// **'priming shot (automatic)'**
  String get recordHistoryPrimeAutoLabel;

  /// No description provided for @penReadEchoPlusWarning.
  ///
  /// In en, this message translates to:
  /// **'Read the pen with the dial at 0, after the dose is finished, and not right after reading it with another app.'**
  String get penReadEchoPlusWarning;

  /// No description provided for @penReadTransferring.
  ///
  /// In en, this message translates to:
  /// **'Reading the pen… keep it at the phone until it is done.'**
  String get penReadTransferring;

  /// No description provided for @penReadTimeoutNoPen.
  ///
  /// In en, this message translates to:
  /// **'The pen was not detected. Hold it to the phone and try again.'**
  String get penReadTimeoutNoPen;

  /// No description provided for @penReadRetryIn.
  ///
  /// In en, this message translates to:
  /// **'Try again (in {seconds} s)'**
  String penReadRetryIn(int seconds);

  /// No description provided for @penReadWaitBeforeNext.
  ///
  /// In en, this message translates to:
  /// **'Please wait a moment before the next pen reading ({seconds} s)…'**
  String penReadWaitBeforeNext(int seconds);

  /// No description provided for @penReadAlreadyRunning.
  ///
  /// In en, this message translates to:
  /// **'A pen reading is already in progress.'**
  String get penReadAlreadyRunning;

  /// No description provided for @penReadPenEnded.
  ///
  /// In en, this message translates to:
  /// **'The pen ended the connection. Wait a moment and try again.'**
  String get penReadPenEnded;

  /// No description provided for @penReadUnknownTitle.
  ///
  /// In en, this message translates to:
  /// **'Doses without size: {count}'**
  String penReadUnknownTitle(int count);

  /// No description provided for @penReadUnknownBody.
  ///
  /// In en, this message translates to:
  /// **'The pen recorded the time of the dose but not the units. These doses are NOT counted in IOB — fill in the units if you know them. Do not repeat the dose, check your glucose.'**
  String get penReadUnknownBody;

  /// No description provided for @penReadUnknownItem.
  ///
  /// In en, this message translates to:
  /// **'Dose {time} — size unknown'**
  String penReadUnknownItem(String time);

  /// No description provided for @penReadUnknownFill.
  ///
  /// In en, this message translates to:
  /// **'Fill in'**
  String get penReadUnknownFill;

  /// No description provided for @penReadUnknownDismiss.
  ///
  /// In en, this message translates to:
  /// **'Not a dose'**
  String get penReadUnknownDismiss;

  /// No description provided for @penReadUnknownOld.
  ///
  /// In en, this message translates to:
  /// **'Older records without size (more than 14 days): {count} — not transferred.'**
  String penReadUnknownOld(int count);

  /// No description provided for @penReadNoKnownSizeDoses.
  ///
  /// In en, this message translates to:
  /// **'No new doses with a known size'**
  String get penReadNoKnownSizeDoses;

  /// No description provided for @penReadIobUnknownWarning.
  ///
  /// In en, this message translates to:
  /// **'There is a dose of unknown size in the last {hours} h — IOB may be higher.'**
  String penReadIobUnknownWarning(int hours);

  /// No description provided for @penReadUnknownSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Doses of unknown size'**
  String get penReadUnknownSectionTitle;

  /// No description provided for @penReadModelLabel.
  ///
  /// In en, this message translates to:
  /// **'Pen model'**
  String get penReadModelLabel;

  /// No description provided for @penReadModelUnknown.
  ///
  /// In en, this message translates to:
  /// **'Not sure'**
  String get penReadModelUnknown;

  /// No description provided for @penReadEchoPlusTileDesc.
  ///
  /// In en, this message translates to:
  /// **'NFC smart pen with dose memory (0.5 U steps)'**
  String get penReadEchoPlusTileDesc;

  /// No description provided for @penReadAutoPrimeUndoAll.
  ///
  /// In en, this message translates to:
  /// **'Undo the whole reading'**
  String get penReadAutoPrimeUndoAll;

  /// No description provided for @penReadAutoPrimeWizardMarked.
  ///
  /// In en, this message translates to:
  /// **'Automatically marked as priming: {count}'**
  String penReadAutoPrimeWizardMarked(int count);

  /// No description provided for @penReadAutoPrimeWizardUndone.
  ///
  /// In en, this message translates to:
  /// **'Priming marks from this reading were undone — the records count as doses.'**
  String get penReadAutoPrimeWizardUndone;

  /// No description provided for @penReadAutoPrimeWizardHint.
  ///
  /// In en, this message translates to:
  /// **'The rule also applies to this first reading. Every mark can be undone.'**
  String get penReadAutoPrimeWizardHint;

  /// No description provided for @t1aRegisterInviteCodeTooLong.
  ///
  /// In en, this message translates to:
  /// **'The invite code usually has 16 characters — paste only the code itself.'**
  String get t1aRegisterInviteCodeTooLong;

  /// No description provided for @t1aCgmConsentTitle.
  ///
  /// In en, this message translates to:
  /// **'Consent to connect your sensor'**
  String get t1aCgmConsentTitle;

  /// No description provided for @t1aCgmConsentWhy.
  ///
  /// In en, this message translates to:
  /// **'We download your sensor glucose readings from the manufacturer\'s cloud (Dexcom Share or LibreLinkUp) — a third-party service. To connect to it, we need your explicit consent to connect with third-party services.'**
  String get t1aCgmConsentWhy;

  /// No description provided for @t1aCgmConsentWithout.
  ///
  /// In en, this message translates to:
  /// **'You can continue the setup without consent, but the sensor will not be connected now, so sensor glucose readings (and low glucose alerts based on them) will not reach the app. You can give consent later in Settings → “Souhlasy a soukromí dat” (consents and data privacy).'**
  String get t1aCgmConsentWithout;

  /// No description provided for @t1aCgmConsentShowText.
  ///
  /// In en, this message translates to:
  /// **'Full consent text'**
  String get t1aCgmConsentShowText;

  /// No description provided for @t1aCgmConsentCheckbox.
  ///
  /// In en, this message translates to:
  /// **'I consent to connecting with third-party services'**
  String get t1aCgmConsentCheckbox;

  /// No description provided for @t1aCgmConsentGranted.
  ///
  /// In en, this message translates to:
  /// **'Consent to connect is given — you can connect your sensor.'**
  String get t1aCgmConsentGranted;

  /// No description provided for @t1aCgmConsentLoadFailed.
  ///
  /// In en, this message translates to:
  /// **'The consent text could not be loaded. Check your internet connection and try again. You can still continue the setup.'**
  String get t1aCgmConsentLoadFailed;

  /// No description provided for @t1aCgmConsentRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get t1aCgmConsentRetry;

  /// No description provided for @t1aCgmConsentSaveFailed.
  ///
  /// In en, this message translates to:
  /// **'The consent could not be saved. Check your connection and please try again.'**
  String get t1aCgmConsentSaveFailed;

  /// No description provided for @t1aSupplyStockInsulinQuestion.
  ///
  /// In en, this message translates to:
  /// **'How many spare cartridges (or disposable pens) do you have at home — not counting the one currently in your pen?'**
  String get t1aSupplyStockInsulinQuestion;

  /// No description provided for @t1aSupplyStockInsulinQuantity.
  ///
  /// In en, this message translates to:
  /// **'Spare cartridges / pens (not the one in use)'**
  String get t1aSupplyStockInsulinQuantity;

  /// No description provided for @t1aChartSmoothingInfoTitle.
  ///
  /// In en, this message translates to:
  /// **'Smoothed / Raw data'**
  String get t1aChartSmoothingInfoTitle;

  /// No description provided for @t1aChartSmoothingInfoBody.
  ///
  /// In en, this message translates to:
  /// **'Smoothed: the chart line is smoothed for the eye only, using a weighted moving average of neighbouring readings. The newest and oldest points are not moved.\n\nRaw data: every reading exactly as it came from the sensor.\n\nThe current value at the top, stored data, statistics and alerts always use the measured values — smoothing only changes how the line looks. You can switch it in Settings → Smooth the CGM curve.'**
  String get t1aChartSmoothingInfoBody;

  /// No description provided for @t1fAccentSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Accent colour: {name}'**
  String t1fAccentSubtitle(String name);

  /// No description provided for @t1fAccentSheetTitle.
  ///
  /// In en, this message translates to:
  /// **'Accent colour'**
  String get t1fAccentSheetTitle;

  /// No description provided for @t1fAccentSheetNote.
  ///
  /// In en, this message translates to:
  /// **'Changes buttons, switches and highlights. Glucose, alarm and warning colours always stay the same.'**
  String get t1fAccentSheetNote;

  /// No description provided for @t1fAccentCopper.
  ///
  /// In en, this message translates to:
  /// **'Copper (default)'**
  String get t1fAccentCopper;

  /// No description provided for @t1fAccentLavender.
  ///
  /// In en, this message translates to:
  /// **'Lavender'**
  String get t1fAccentLavender;

  /// No description provided for @t1fAccentBlue.
  ///
  /// In en, this message translates to:
  /// **'Blue'**
  String get t1fAccentBlue;

  /// No description provided for @t1fAccentTeal.
  ///
  /// In en, this message translates to:
  /// **'Teal'**
  String get t1fAccentTeal;

  /// No description provided for @t1fAccentRose.
  ///
  /// In en, this message translates to:
  /// **'Rose'**
  String get t1fAccentRose;

  /// No description provided for @t2aDashEditTitle.
  ///
  /// In en, this message translates to:
  /// **'Edit overview'**
  String get t2aDashEditTitle;

  /// No description provided for @t2aDashEditFixedTitle.
  ///
  /// In en, this message translates to:
  /// **'Always at the top'**
  String get t2aDashEditFixedTitle;

  /// No description provided for @t2aDashEditFixedBody.
  ///
  /// In en, this message translates to:
  /// **'These parts cannot be hidden or moved: current glucose (including its warnings), hypoglycaemia treatment, the “app is not running fully” bar and the possible illness warning.'**
  String get t2aDashEditFixedBody;

  /// No description provided for @t2aDashEditCardsTitle.
  ///
  /// In en, this message translates to:
  /// **'Cards — drag ☰ to change the order'**
  String get t2aDashEditCardsTitle;

  /// No description provided for @t2aDashEditHidden.
  ///
  /// In en, this message translates to:
  /// **'Hidden'**
  String get t2aDashEditHidden;

  /// No description provided for @t2aDashEditWarningNote.
  ///
  /// In en, this message translates to:
  /// **'Shown even when hidden if there is a warning'**
  String get t2aDashEditWarningNote;

  /// No description provided for @t2aDashEditReset.
  ///
  /// In en, this message translates to:
  /// **'Reset to default'**
  String get t2aDashEditReset;

  /// No description provided for @t2aDashEditResetDone.
  ///
  /// In en, this message translates to:
  /// **'The overview is back to its default layout.'**
  String get t2aDashEditResetDone;

  /// No description provided for @t2aDashEditDragHandle.
  ///
  /// In en, this message translates to:
  /// **'Move card'**
  String get t2aDashEditDragHandle;

  /// No description provided for @t2aDashCardIob.
  ///
  /// In en, this message translates to:
  /// **'Insulin on board (IOB)'**
  String get t2aDashCardIob;

  /// No description provided for @t2aDashCardCartridge.
  ///
  /// In en, this message translates to:
  /// **'Insulin left in pen cartridge'**
  String get t2aDashCardCartridge;

  /// No description provided for @t2aDashCardSensor.
  ///
  /// In en, this message translates to:
  /// **'Sensor lifetime'**
  String get t2aDashCardSensor;

  /// No description provided for @t2aDashCardSupplies.
  ///
  /// In en, this message translates to:
  /// **'Supplies running low'**
  String get t2aDashCardSupplies;

  /// No description provided for @t2aDashCardGarmin.
  ///
  /// In en, this message translates to:
  /// **'Garmin watch'**
  String get t2aDashCardGarmin;

  /// No description provided for @t2aDashCardOura.
  ///
  /// In en, this message translates to:
  /// **'Oura — readiness'**
  String get t2aDashCardOura;

  /// No description provided for @t2aDashCardMorningStrain.
  ///
  /// In en, this message translates to:
  /// **'Morning strain'**
  String get t2aDashCardMorningStrain;

  /// No description provided for @t2aDashCardTir.
  ///
  /// In en, this message translates to:
  /// **'Time in range (TIR)'**
  String get t2aDashCardTir;

  /// No description provided for @t2aDashCardAppointment.
  ///
  /// In en, this message translates to:
  /// **'Next doctor\'s appointment'**
  String get t2aDashCardAppointment;

  /// No description provided for @t2aDashCardRecent.
  ///
  /// In en, this message translates to:
  /// **'Recent records'**
  String get t2aDashCardRecent;

  /// No description provided for @t2aDashFooterHidden.
  ///
  /// In en, this message translates to:
  /// **'Hidden cards: {count} · Edit'**
  String t2aDashFooterHidden(int count);

  /// No description provided for @t2aDashHiddenShownWarning.
  ///
  /// In en, this message translates to:
  /// **'Hidden card — shown because of a warning'**
  String get t2aDashHiddenShownWarning;

  /// No description provided for @t2aGarminTitle.
  ///
  /// In en, this message translates to:
  /// **'Garmin watch'**
  String get t2aGarminTitle;

  /// No description provided for @t2aGarminSlotsTitle.
  ///
  /// In en, this message translates to:
  /// **'Garmin card — 4 values'**
  String get t2aGarminSlotsTitle;

  /// No description provided for @t2aGarminSlotsHint.
  ///
  /// In en, this message translates to:
  /// **'Choose which 4 values from your watch you want to see on the overview. If the watch did not send a value, “—” is shown.'**
  String get t2aGarminSlotsHint;

  /// No description provided for @t2aGarminSlotLabel.
  ///
  /// In en, this message translates to:
  /// **'Slot {n}'**
  String t2aGarminSlotLabel(int n);

  /// No description provided for @t2aDurMinutes.
  ///
  /// In en, this message translates to:
  /// **'{n} min'**
  String t2aDurMinutes(int n);

  /// No description provided for @t2aDurHours.
  ///
  /// In en, this message translates to:
  /// **'{n} h'**
  String t2aDurHours(int n);

  /// No description provided for @t2aDurDays.
  ///
  /// In en, this message translates to:
  /// **'{n} d'**
  String t2aDurDays(int n);

  /// No description provided for @t2aAgo.
  ///
  /// In en, this message translates to:
  /// **'{ago} ago'**
  String t2aAgo(String ago);

  /// No description provided for @t2aGarminNoDataFor.
  ///
  /// In en, this message translates to:
  /// **'⚠ no data from the watch for {ago} (not on your wrist?)'**
  String t2aGarminNoDataFor(String ago);

  /// No description provided for @t2aGarminYesterday.
  ///
  /// In en, this message translates to:
  /// **'yesterday'**
  String get t2aGarminYesterday;

  /// No description provided for @t2aGarminMetricHeartRate.
  ///
  /// In en, this message translates to:
  /// **'Heart rate'**
  String get t2aGarminMetricHeartRate;

  /// No description provided for @t2aGarminMetricBodyBattery.
  ///
  /// In en, this message translates to:
  /// **'Body Battery (body energy)'**
  String get t2aGarminMetricBodyBattery;

  /// No description provided for @t2aGarminMetricStress.
  ///
  /// In en, this message translates to:
  /// **'Stress'**
  String get t2aGarminMetricStress;

  /// No description provided for @t2aGarminMetricSteps.
  ///
  /// In en, this message translates to:
  /// **'Steps'**
  String get t2aGarminMetricSteps;

  /// No description provided for @t2aGarminMetricRestingHr.
  ///
  /// In en, this message translates to:
  /// **'Resting heart rate (7-day average)'**
  String get t2aGarminMetricRestingHr;

  /// No description provided for @t2aGarminMetricCalories.
  ///
  /// In en, this message translates to:
  /// **'Calories'**
  String get t2aGarminMetricCalories;

  /// No description provided for @t2aGarminMetricFloors.
  ///
  /// In en, this message translates to:
  /// **'Floors'**
  String get t2aGarminMetricFloors;

  /// No description provided for @t2aGarminMetricActiveMinutes.
  ///
  /// In en, this message translates to:
  /// **'Active minutes'**
  String get t2aGarminMetricActiveMinutes;

  /// No description provided for @t2aGarminMetricRespiration.
  ///
  /// In en, this message translates to:
  /// **'Respiration'**
  String get t2aGarminMetricRespiration;

  /// No description provided for @t2aGarminMetricSpo2.
  ///
  /// In en, this message translates to:
  /// **'SpO₂'**
  String get t2aGarminMetricSpo2;

  /// No description provided for @t2aGarminMetricDistance.
  ///
  /// In en, this message translates to:
  /// **'Distance'**
  String get t2aGarminMetricDistance;

  /// No description provided for @t2aGarminStressCalm.
  ///
  /// In en, this message translates to:
  /// **'Calm'**
  String get t2aGarminStressCalm;

  /// No description provided for @t2aGarminStressLow.
  ///
  /// In en, this message translates to:
  /// **'Low'**
  String get t2aGarminStressLow;

  /// No description provided for @t2aGarminStressMedium.
  ///
  /// In en, this message translates to:
  /// **'Medium'**
  String get t2aGarminStressMedium;

  /// No description provided for @t2aGarminStressHigh.
  ///
  /// In en, this message translates to:
  /// **'High'**
  String get t2aGarminStressHigh;

  /// No description provided for @t2aSettingsEditDashboard.
  ///
  /// In en, this message translates to:
  /// **'Edit overview'**
  String get t2aSettingsEditDashboard;

  /// No description provided for @t2aSettingsEditDashboardSub.
  ///
  /// In en, this message translates to:
  /// **'Card order and visibility, Garmin watch values'**
  String get t2aSettingsEditDashboardSub;

  /// No description provided for @t2cMenuImportAi.
  ///
  /// In en, this message translates to:
  /// **'Import from AI'**
  String get t2cMenuImportAi;

  /// No description provided for @t2cMenuExport.
  ///
  /// In en, this message translates to:
  /// **'Export catalogue'**
  String get t2cMenuExport;

  /// No description provided for @t2cNutritionSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'Nutrition (optional)'**
  String get t2cNutritionSectionTitle;

  /// No description provided for @t2cNutritionSectionHint.
  ///
  /// In en, this message translates to:
  /// **'Values per default portion. Empty field = unknown. Not used for the dose calculation.'**
  String get t2cNutritionSectionHint;

  /// No description provided for @t2cKcalLabel.
  ///
  /// In en, this message translates to:
  /// **'Energy (kcal)'**
  String get t2cKcalLabel;

  /// No description provided for @t2cProteinLabel.
  ///
  /// In en, this message translates to:
  /// **'Protein (g)'**
  String get t2cProteinLabel;

  /// No description provided for @t2cFatLabel.
  ///
  /// In en, this message translates to:
  /// **'Fat (g)'**
  String get t2cFatLabel;

  /// No description provided for @t2cFiberLabel.
  ///
  /// In en, this message translates to:
  /// **'Fibre (g)'**
  String get t2cFiberLabel;

  /// No description provided for @t2cPortionGramsLabel.
  ///
  /// In en, this message translates to:
  /// **'Portion weight (g)'**
  String get t2cPortionGramsLabel;

  /// No description provided for @t2cNutritionMaxError.
  ///
  /// In en, this message translates to:
  /// **'At most {max}'**
  String t2cNutritionMaxError(String max);

  /// No description provided for @t2cFromImportBadge.
  ///
  /// In en, this message translates to:
  /// **'imported'**
  String get t2cFromImportBadge;

  /// No description provided for @t2cKcalShort.
  ///
  /// In en, this message translates to:
  /// **'{value} kcal'**
  String t2cKcalShort(String value);

  /// No description provided for @t2cCarbsShort.
  ///
  /// In en, this message translates to:
  /// **'C {value} g'**
  String t2cCarbsShort(String value);

  /// No description provided for @t2cProteinShort.
  ///
  /// In en, this message translates to:
  /// **'P {value} g'**
  String t2cProteinShort(String value);

  /// No description provided for @t2cFatShort.
  ///
  /// In en, this message translates to:
  /// **'F {value} g'**
  String t2cFatShort(String value);

  /// No description provided for @t2cFiberShort.
  ///
  /// In en, this message translates to:
  /// **'Fib {value} g'**
  String t2cFiberShort(String value);

  /// No description provided for @t2cImportTitle.
  ///
  /// In en, this message translates to:
  /// **'Import catalogue from AI'**
  String get t2cImportTitle;

  /// No description provided for @t2cImportIntro.
  ///
  /// In en, this message translates to:
  /// **'You can have an AI (e.g. ChatGPT) prepare your meal catalogue outside the app. 1) Copy the prompt and paste it into the AI together with a list of your meals. 2) Save the AI answer as a .json file, or copy it directly. 3) Pick the file or paste the text from the clipboard — the app checks it and shows a preview. Nothing is saved until you confirm the import.'**
  String get t2cImportIntro;

  /// No description provided for @t2cImportWarning.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Imported carbs are used in the dose suggestion like any other catalogue meal — so check the values in the preview. Photos are not imported.'**
  String get t2cImportWarning;

  /// No description provided for @t2cImportCopyPrompt.
  ///
  /// In en, this message translates to:
  /// **'Copy prompt'**
  String get t2cImportCopyPrompt;

  /// No description provided for @t2cImportPromptCopied.
  ///
  /// In en, this message translates to:
  /// **'The prompt is in the clipboard — paste it into the AI and add your meals.'**
  String get t2cImportPromptCopied;

  /// No description provided for @t2cImportShareSample.
  ///
  /// In en, this message translates to:
  /// **'Share sample file'**
  String get t2cImportShareSample;

  /// No description provided for @t2cSampleSubject.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite — sample meal catalogue file'**
  String get t2cSampleSubject;

  /// No description provided for @t2cImportPickFile.
  ///
  /// In en, this message translates to:
  /// **'Pick file (.json)'**
  String get t2cImportPickFile;

  /// No description provided for @t2cImportPaste.
  ///
  /// In en, this message translates to:
  /// **'Paste from clipboard'**
  String get t2cImportPaste;

  /// No description provided for @t2cImportClipboardEmpty.
  ///
  /// In en, this message translates to:
  /// **'There is no text in the clipboard.'**
  String get t2cImportClipboardEmpty;

  /// No description provided for @t2cImportPickerUnavailable.
  ///
  /// In en, this message translates to:
  /// **'File picking is not available in this app version. Open the file, copy its content and use “Paste from clipboard”.'**
  String get t2cImportPickerUnavailable;

  /// No description provided for @t2cImportReadError.
  ///
  /// In en, this message translates to:
  /// **'The file could not be read.'**
  String get t2cImportReadError;

  /// No description provided for @t2cImportNotJson.
  ///
  /// In en, this message translates to:
  /// **'Pick a file with the .json extension.'**
  String get t2cImportNotJson;

  /// No description provided for @t2cImportOfflineError.
  ///
  /// In en, this message translates to:
  /// **'Import needs an internet connection. Nothing was changed — try again when you are online.'**
  String get t2cImportOfflineError;

  /// No description provided for @t2cFileErrJson.
  ///
  /// In en, this message translates to:
  /// **'The text is not valid JSON. Check that it contains only JSON with no text around it.'**
  String get t2cFileErrJson;

  /// No description provided for @t2cFileErrFormat.
  ///
  /// In en, this message translates to:
  /// **'The file is not a GlucoBite catalogue (missing “format”: “glucobite-meal-catalog” or the “items” list).'**
  String get t2cFileErrFormat;

  /// No description provided for @t2cFileErrUnknownField.
  ///
  /// In en, this message translates to:
  /// **'The file contains an unknown field “{field}”.'**
  String t2cFileErrUnknownField(String field);

  /// No description provided for @t2cFileErrVersion.
  ///
  /// In en, this message translates to:
  /// **'Unsupported format version (the app only supports version 1).'**
  String get t2cFileErrVersion;

  /// No description provided for @t2cFileErrTooMany.
  ///
  /// In en, this message translates to:
  /// **'The file has {count} items, at most 500 are allowed at once.'**
  String t2cFileErrTooMany(String count);

  /// No description provided for @t2cFileErrTooLarge.
  ///
  /// In en, this message translates to:
  /// **'The file is too large (1 MiB at most).'**
  String get t2cFileErrTooLarge;

  /// No description provided for @t2cFileErrRateLimited.
  ///
  /// In en, this message translates to:
  /// **'Too many imports in a row. Try again in 10 minutes.'**
  String get t2cFileErrRateLimited;

  /// No description provided for @t2cFileErrServerOld.
  ///
  /// In en, this message translates to:
  /// **'The server does not support import yet (it needs an update). Nothing was changed.'**
  String get t2cFileErrServerOld;

  /// No description provided for @t2cFileErrServer.
  ///
  /// In en, this message translates to:
  /// **'The server did not process the request. Nothing was changed — try again later.'**
  String get t2cFileErrServer;

  /// No description provided for @t2cPreviewTitle.
  ///
  /// In en, this message translates to:
  /// **'Import preview'**
  String get t2cPreviewTitle;

  /// No description provided for @t2cPreviewCounts.
  ///
  /// In en, this message translates to:
  /// **'Items in file: {total} · selected: {selected}'**
  String t2cPreviewCounts(String total, String selected);

  /// No description provided for @t2cPreviewDuplicate.
  ///
  /// In en, this message translates to:
  /// **'“{name}” is already in the catalogue — skipped by default. Tick it to fill only the empty fields.'**
  String t2cPreviewDuplicate(String name);

  /// No description provided for @t2cPreviewRejected.
  ///
  /// In en, this message translates to:
  /// **'Rejected: {reason}'**
  String t2cPreviewRejected(String reason);

  /// No description provided for @t2cPreviewImportButton.
  ///
  /// In en, this message translates to:
  /// **'Import selected ({count})'**
  String t2cPreviewImportButton(String count);

  /// No description provided for @t2cPreviewCancel.
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get t2cPreviewCancel;

  /// No description provided for @t2cWarnMacrosOverGrams.
  ///
  /// In en, this message translates to:
  /// **'Nutrients together weigh more than the whole portion — please check.'**
  String get t2cWarnMacrosOverGrams;

  /// No description provided for @t2cWarnCarbsNearlyAll.
  ///
  /// In en, this message translates to:
  /// **'Carbs make up almost the whole portion — is that right?'**
  String get t2cWarnCarbsNearlyAll;

  /// No description provided for @t2cWarnKcalMismatch.
  ///
  /// In en, this message translates to:
  /// **'Calories do not match the nutrients (over 25 % difference) — please check.'**
  String get t2cWarnKcalMismatch;

  /// No description provided for @t2cWarnNoGrams.
  ///
  /// In en, this message translates to:
  /// **'Portion in pieces without a weight in grams — values cannot be checked.'**
  String get t2cWarnNoGrams;

  /// No description provided for @t2cWarnNoCarbs.
  ///
  /// In en, this message translates to:
  /// **'Carbs are missing — no dose from grams can be calculated for this meal.'**
  String get t2cWarnNoCarbs;

  /// No description provided for @t2cReasonItemInvalid.
  ///
  /// In en, this message translates to:
  /// **'the item is not an object'**
  String get t2cReasonItemInvalid;

  /// No description provided for @t2cReasonUnknownField.
  ///
  /// In en, this message translates to:
  /// **'unknown field “{field}”'**
  String t2cReasonUnknownField(String field);

  /// No description provided for @t2cReasonMissingField.
  ///
  /// In en, this message translates to:
  /// **'required field “{field}” is missing'**
  String t2cReasonMissingField(String field);

  /// No description provided for @t2cReasonNameInvalid.
  ///
  /// In en, this message translates to:
  /// **'the name is not text'**
  String get t2cReasonNameInvalid;

  /// No description provided for @t2cReasonNameLength.
  ///
  /// In en, this message translates to:
  /// **'the name must have 2–120 characters'**
  String get t2cReasonNameLength;

  /// No description provided for @t2cReasonNameForbidden.
  ///
  /// In en, this message translates to:
  /// **'the name contains forbidden characters (HTML, a link or invisible characters)'**
  String get t2cReasonNameForbidden;

  /// No description provided for @t2cReasonUnit.
  ///
  /// In en, this message translates to:
  /// **'the unit must be g, ml, ks or porce'**
  String get t2cReasonUnit;

  /// No description provided for @t2cReasonNumber.
  ///
  /// In en, this message translates to:
  /// **'field “{field}” must be a number or null (not text)'**
  String t2cReasonNumber(String field);

  /// No description provided for @t2cReasonRange.
  ///
  /// In en, this message translates to:
  /// **'field “{field}” is out of the allowed range'**
  String t2cReasonRange(String field);

  /// No description provided for @t2cReasonExceeds.
  ///
  /// In en, this message translates to:
  /// **'“{field}” is more than the whole portion weighs'**
  String t2cReasonExceeds(String field);

  /// No description provided for @t2cReasonMacrosExceed.
  ///
  /// In en, this message translates to:
  /// **'carbs, protein and fat together weigh more than the portion'**
  String get t2cReasonMacrosExceed;

  /// No description provided for @t2cReasonGramsMismatch.
  ///
  /// In en, this message translates to:
  /// **'for the unit g the portion weight must match the portion size'**
  String get t2cReasonGramsMismatch;

  /// No description provided for @t2cReasonDupFile.
  ///
  /// In en, this message translates to:
  /// **'the same name is already in the file (item no. {number})'**
  String t2cReasonDupFile(String number);

  /// No description provided for @t2cReasonDupExisting.
  ///
  /// In en, this message translates to:
  /// **'already in the catalogue'**
  String get t2cReasonDupExisting;

  /// No description provided for @t2cReasonDupUnsynced.
  ///
  /// In en, this message translates to:
  /// **'the same meal on this phone is still waiting to sync — import after it syncs'**
  String get t2cReasonDupUnsynced;

  /// No description provided for @t2cReasonNothingToFill.
  ///
  /// In en, this message translates to:
  /// **'the existing item has no empty fields to fill'**
  String get t2cReasonNothingToFill;

  /// No description provided for @t2cReasonFillPortion.
  ///
  /// In en, this message translates to:
  /// **'the catalogue portion is different — values cannot be filled'**
  String get t2cReasonFillPortion;

  /// No description provided for @t2cReasonCarbsLimit.
  ///
  /// In en, this message translates to:
  /// **'carbs exceed your safety limit'**
  String get t2cReasonCarbsLimit;

  /// No description provided for @t2cReasonGeneric.
  ///
  /// In en, this message translates to:
  /// **'the item could not be processed'**
  String get t2cReasonGeneric;

  /// No description provided for @t2cServerCheckTitle.
  ///
  /// In en, this message translates to:
  /// **'Server check'**
  String get t2cServerCheckTitle;

  /// No description provided for @t2cServerCheckBody.
  ///
  /// In en, this message translates to:
  /// **'The server would not accept {count} of the selected items (list below). Import the others?'**
  String t2cServerCheckBody(String count);

  /// No description provided for @t2cServerCheckContinue.
  ///
  /// In en, this message translates to:
  /// **'Import the others'**
  String get t2cServerCheckContinue;

  /// No description provided for @t2cServerNothing.
  ///
  /// In en, this message translates to:
  /// **'The server would not accept any of the selected items — nothing was imported.'**
  String get t2cServerNothing;

  /// No description provided for @t2cImportChecking.
  ///
  /// In en, this message translates to:
  /// **'Checking on the server…'**
  String get t2cImportChecking;

  /// No description provided for @t2cImportRunning.
  ///
  /// In en, this message translates to:
  /// **'Importing…'**
  String get t2cImportRunning;

  /// No description provided for @t2cSummaryTitle.
  ///
  /// In en, this message translates to:
  /// **'Import result'**
  String get t2cSummaryTitle;

  /// No description provided for @t2cSummaryCounts.
  ///
  /// In en, this message translates to:
  /// **'Created {created} · filled {filled} · skipped {skipped} · rejected {rejected}'**
  String t2cSummaryCounts(
      String created, String filled, String skipped, String rejected);

  /// No description provided for @t2cSummarySyncNote.
  ///
  /// In en, this message translates to:
  /// **'New meals appear in the catalogue after syncing (started automatically) and are marked “imported”.'**
  String get t2cSummarySyncNote;

  /// No description provided for @t2cSummaryDone.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get t2cSummaryDone;

  /// No description provided for @t2cStatusCreated.
  ///
  /// In en, this message translates to:
  /// **'created'**
  String get t2cStatusCreated;

  /// No description provided for @t2cStatusFilled.
  ///
  /// In en, this message translates to:
  /// **'filled: {fields}'**
  String t2cStatusFilled(String fields);

  /// No description provided for @t2cStatusSkipped.
  ///
  /// In en, this message translates to:
  /// **'skipped'**
  String get t2cStatusSkipped;

  /// No description provided for @t2cStatusNotSelected.
  ///
  /// In en, this message translates to:
  /// **'skipped (not selected)'**
  String get t2cStatusNotSelected;

  /// No description provided for @t2cStatusRejected.
  ///
  /// In en, this message translates to:
  /// **'rejected'**
  String get t2cStatusRejected;

  /// No description provided for @t2cStatusUnknown.
  ///
  /// In en, this message translates to:
  /// **'❔ unknown — the server returned nothing for this item'**
  String get t2cStatusUnknown;

  /// No description provided for @t2cImportUncertain.
  ///
  /// In en, this message translates to:
  /// **'The connection dropped and we do not know whether the import finished. Check the catalogue after syncing. Importing again skips already created items as duplicates.'**
  String get t2cImportUncertain;

  /// No description provided for @t2cExportRunning.
  ///
  /// In en, this message translates to:
  /// **'Exporting catalogue…'**
  String get t2cExportRunning;

  /// No description provided for @t2cExportError.
  ///
  /// In en, this message translates to:
  /// **'Export failed: {reason}'**
  String t2cExportError(String reason);

  /// No description provided for @t2cExportOffline.
  ///
  /// In en, this message translates to:
  /// **'Export needs an internet connection.'**
  String get t2cExportOffline;

  /// No description provided for @t2cExportSubject.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite — meal catalogue'**
  String get t2cExportSubject;

  /// No description provided for @t2cStatsDay.
  ///
  /// In en, this message translates to:
  /// **'Day'**
  String get t2cStatsDay;

  /// No description provided for @t2cDayPrev.
  ///
  /// In en, this message translates to:
  /// **'Previous day'**
  String get t2cDayPrev;

  /// No description provided for @t2cDayNext.
  ///
  /// In en, this message translates to:
  /// **'Next day'**
  String get t2cDayNext;

  /// No description provided for @t2cDayToday.
  ///
  /// In en, this message translates to:
  /// **'Today'**
  String get t2cDayToday;

  /// No description provided for @t2cDayYesterday.
  ///
  /// In en, this message translates to:
  /// **'Yesterday'**
  String get t2cDayYesterday;

  /// No description provided for @t2cDayOtherStatsNote.
  ///
  /// In en, this message translates to:
  /// **'Other statistics cover longer periods — see Week, Month or 3 months.'**
  String get t2cDayOtherStatsNote;

  /// No description provided for @t2cNutritionCardTitle.
  ///
  /// In en, this message translates to:
  /// **'Nutrition'**
  String get t2cNutritionCardTitle;

  /// No description provided for @t2cNutritionNoMeals.
  ///
  /// In en, this message translates to:
  /// **'No meal is logged on this day.'**
  String get t2cNutritionNoMeals;

  /// No description provided for @t2cNutritionIncomplete.
  ///
  /// In en, this message translates to:
  /// **'{known} of {total} meals have data.'**
  String t2cNutritionIncomplete(String total, String known);

  /// No description provided for @t2cNutritionAtLeast.
  ///
  /// In en, this message translates to:
  /// **'at least {value}'**
  String t2cNutritionAtLeast(String value);

  /// No description provided for @t2cNutritionMissingFor.
  ///
  /// In en, this message translates to:
  /// **'{count} without data'**
  String t2cNutritionMissingFor(String count);

  /// No description provided for @t2cNutritionUnknown.
  ///
  /// In en, this message translates to:
  /// **'unknown'**
  String get t2cNutritionUnknown;

  /// No description provided for @t2cNutritionLocalSource.
  ///
  /// In en, this message translates to:
  /// **'Calculated on the phone (the server was unavailable or does not have all meals yet).'**
  String get t2cNutritionLocalSource;

  /// No description provided for @t2cNutritionNotInDose.
  ///
  /// In en, this message translates to:
  /// **'For overview only — not used for the dose calculation.'**
  String get t2cNutritionNotInDose;

  /// No description provided for @t2cNutritionLoadFailed.
  ///
  /// In en, this message translates to:
  /// **'Nutrition for this day could not be loaded.'**
  String get t2cNutritionLoadFailed;

  /// No description provided for @t2cNutrientKcal.
  ///
  /// In en, this message translates to:
  /// **'Energy'**
  String get t2cNutrientKcal;

  /// No description provided for @t2cNutrientCarbs.
  ///
  /// In en, this message translates to:
  /// **'Carbs'**
  String get t2cNutrientCarbs;

  /// No description provided for @t2cNutrientProtein.
  ///
  /// In en, this message translates to:
  /// **'Protein'**
  String get t2cNutrientProtein;

  /// No description provided for @t2cNutrientFat.
  ///
  /// In en, this message translates to:
  /// **'Fat'**
  String get t2cNutrientFat;

  /// No description provided for @t2cNutrientFiber.
  ///
  /// In en, this message translates to:
  /// **'Fibre'**
  String get t2cNutrientFiber;

  /// No description provided for @b7SettingsInsulinSection.
  ///
  /// In en, this message translates to:
  /// **'Insulin and pens'**
  String get b7SettingsInsulinSection;

  /// No description provided for @b7ShowPrimeTitle.
  ///
  /// In en, this message translates to:
  /// **'Show pen priming shots'**
  String get b7ShowPrimeTitle;

  /// No description provided for @b7ShowPrimeSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Priming shot before a dose. Off: the Diary and Recent records show a grey line “N priming shots hidden” instead. Still counted in supplies, not in IOB.'**
  String get b7ShowPrimeSubtitle;

  /// No description provided for @b7PrimesHidden.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{{count} priming shot hidden} other{{count} priming shots hidden}}'**
  String b7PrimesHidden(int count);

  /// No description provided for @b7PrimesShow.
  ///
  /// In en, this message translates to:
  /// **'show'**
  String get b7PrimesShow;

  /// No description provided for @b7DayPickTooltip.
  ///
  /// In en, this message translates to:
  /// **'Pick a day in the calendar'**
  String get b7DayPickTooltip;

  /// No description provided for @b7DayPickHelp.
  ///
  /// In en, this message translates to:
  /// **'Select a day'**
  String get b7DayPickHelp;

  /// No description provided for @b8FoodSourceBls.
  ///
  /// In en, this message translates to:
  /// **'General food table (BLS)'**
  String get b8FoodSourceBls;

  /// No description provided for @b8FoodBlsAverageNote.
  ///
  /// In en, this message translates to:
  /// **'Average value from a general food table, not from a product label. Check it against your portion, the label or your recipe.'**
  String get b8FoodBlsAverageNote;

  /// No description provided for @b8FoodConfBlsTable.
  ///
  /// In en, this message translates to:
  /// **'Table value'**
  String get b8FoodConfBlsTable;

  /// No description provided for @b8FoodConfBlsRecipe.
  ///
  /// In en, this message translates to:
  /// **'Average (recipe)'**
  String get b8FoodConfBlsRecipe;

  /// No description provided for @b8FoodAttributionBls.
  ///
  /// In en, this message translates to:
  /// **'Bundeslebensmittelschlüssel (BLS) 4.0, Max Rubner-Institut (blsdb.de) — licence CC BY 4.0 (creativecommons.org/licenses/by/4.0), modified, translated'**
  String get b8FoodAttributionBls;

  /// No description provided for @upozorneniKorekceSekce.
  ///
  /// In en, this message translates to:
  /// **'Correction'**
  String get upozorneniKorekceSekce;

  /// No description provided for @upozorneniKorekceNastaveni.
  ///
  /// In en, this message translates to:
  /// **'Correction warnings'**
  String get upozorneniKorekceNastaveni;

  /// No description provided for @upozorneniKorekceNastaveniPopis.
  ///
  /// In en, this message translates to:
  /// **'On the home screen and with the dose suggestion, warns when a correction now ends in a hypo more often: shortly after a meal, while glucose is falling or while insulin is still working. Text in the app only — no notification, the dose does not change.'**
  String get upozorneniKorekceNastaveniPopis;

  /// No description provided for @upozorneniKorekceNadpis.
  ///
  /// In en, this message translates to:
  /// **'Before you correct'**
  String get upozorneniKorekceNadpis;

  /// No description provided for @upozorneniKorekceN1.
  ///
  /// In en, this message translates to:
  /// **'🍽️ Your meal insulin is still working (meal at {cas}). A correction now ends in a hypo more often — consider waiting.'**
  String upozorneniKorekceN1(String cas);

  /// No description provided for @upozorneniKorekceN2.
  ///
  /// In en, this message translates to:
  /// **'📉 Glucose is falling. Wait with the correction until the fall stops.'**
  String get upozorneniKorekceN2;

  /// No description provided for @upozorneniKorekceN3.
  ///
  /// In en, this message translates to:
  /// **'💉 You still have {iob} U of insulin working. A correction adds to it — take it into account.'**
  String upozorneniKorekceN3(String iob);

  /// No description provided for @pizzaDotazNadpis.
  ///
  /// In en, this message translates to:
  /// **'Was it a pizza dose?'**
  String get pizzaDotazNadpis;

  /// No description provided for @pizzaDotazText.
  ///
  /// In en, this message translates to:
  /// **'Dose {davka} U at {cas} — was it a pizza dose for the meal {jidlo} ({casJidla})?'**
  String pizzaDotazText(
      String davka, String cas, String jidlo, String casJidla);

  /// No description provided for @pizzaDotazAno.
  ///
  /// In en, this message translates to:
  /// **'Yes, pizza dose'**
  String get pizzaDotazAno;

  /// No description provided for @pizzaDotazNe.
  ///
  /// In en, this message translates to:
  /// **'No, correction'**
  String get pizzaDotazNe;

  /// No description provided for @pizzaDotazPozdeji.
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get pizzaDotazPozdeji;

  /// No description provided for @pizzaDotazUlozeno.
  ///
  /// In en, this message translates to:
  /// **'Saved. You can change the answer in the dose detail.'**
  String get pizzaDotazUlozeno;

  /// No description provided for @pizzaDotazChyba.
  ///
  /// In en, this message translates to:
  /// **'Could not save — try again later in the dose detail.'**
  String get pizzaDotazChyba;

  /// No description provided for @pizzaLabelDetail.
  ///
  /// In en, this message translates to:
  /// **'Pizza dose?'**
  String get pizzaLabelDetail;

  /// No description provided for @pizzaLabelNeoznaceno.
  ///
  /// In en, this message translates to:
  /// **'Not marked'**
  String get pizzaLabelNeoznaceno;

  /// No description provided for @pizzaLabelBezServeru.
  ///
  /// In en, this message translates to:
  /// **'The answer can be set once the dose is synced.'**
  String get pizzaLabelBezServeru;

  /// No description provided for @penKrokLabel.
  ///
  /// In en, this message translates to:
  /// **'Pen step (for “On the pen”)'**
  String get penKrokLabel;

  /// No description provided for @penKrokPopis.
  ///
  /// In en, this message translates to:
  /// **'How many units one click of the pen adds: NovoPen 6 = 1 U, Echo Plus = 0.5 U. Only for the “On the pen” line on the dose suggestion — it never changes the dose calculation.'**
  String get penKrokPopis;

  /// No description provided for @korekceTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Correction'**
  String get korekceTlacitko;

  /// No description provided for @korekceTlacitkoPopis.
  ///
  /// In en, this message translates to:
  /// **'Calculate a correction without a meal'**
  String get korekceTlacitkoPopis;

  /// No description provided for @upozorneniKorekceSkryt.
  ///
  /// In en, this message translates to:
  /// **'Hide this tip (it comes back in a new situation)'**
  String get upozorneniKorekceSkryt;

  /// No description provided for @korekceNadpis.
  ///
  /// In en, this message translates to:
  /// **'Correction without a meal'**
  String get korekceNadpis;

  /// No description provided for @korekceGlykemieCil.
  ///
  /// In en, this message translates to:
  /// **'Glucose {cgm} → correction target {cil}'**
  String korekceGlykemieCil(String cgm, String cil);

  /// No description provided for @korekceSlovoKorekce.
  ///
  /// In en, this message translates to:
  /// **'correction'**
  String get korekceSlovoKorekce;

  /// No description provided for @korekceSlovoAktivni.
  ///
  /// In en, this message translates to:
  /// **'active'**
  String get korekceSlovoAktivni;

  /// No description provided for @korekceSlovoTrend.
  ///
  /// In en, this message translates to:
  /// **'trend'**
  String get korekceSlovoTrend;

  /// No description provided for @korekceSlovoStropAktivni.
  ///
  /// In en, this message translates to:
  /// **'active insulin cap'**
  String get korekceSlovoStropAktivni;

  /// No description provided for @korekceSlovoStropAbs.
  ///
  /// In en, this message translates to:
  /// **'cap {cap} U'**
  String korekceSlovoStropAbs(String cap);

  /// No description provided for @korekceZmirnena.
  ///
  /// In en, this message translates to:
  /// **'Glucose is falling — correction reduced from {bez} to {ted} U.'**
  String korekceZmirnena(String bez, String ted);

  /// No description provided for @korekcePrijmout.
  ///
  /// In en, this message translates to:
  /// **'I\'ll take {davka} U'**
  String korekcePrijmout(String davka);

  /// No description provided for @korekcePrijmoutPopis.
  ///
  /// In en, this message translates to:
  /// **'Saves the suggestion and closes. The pen dose you inject within 10 minutes will be linked to this correction; without a pen, log it manually. How much you really take is your decision.'**
  String get korekcePrijmoutPopis;

  /// No description provided for @korekceZapamatovano.
  ///
  /// In en, this message translates to:
  /// **'Remembered — I\'ll link a pen dose within 10 minutes to this correction. Without a pen, log it manually.'**
  String get korekceZapamatovano;

  /// No description provided for @korekceDavkaPrirazena.
  ///
  /// In en, this message translates to:
  /// **'Dose {davka} U ({cas}) linked to the correction.'**
  String korekceDavkaPrirazena(String davka, String cas);

  /// No description provided for @korekceDavkaNenalezena.
  ///
  /// In en, this message translates to:
  /// **'No pen dose within 10 minutes of the correction from {cas} — it stays without a linked dose. If you took it another way, log it manually.'**
  String korekceDavkaNenalezena(String cas);

  /// No description provided for @korekceZavrit.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get korekceZavrit;

  /// No description provided for @korekceZnovu.
  ///
  /// In en, this message translates to:
  /// **'Calculate again'**
  String get korekceZnovu;

  /// No description provided for @korekceZadatGlykemii.
  ///
  /// In en, this message translates to:
  /// **'Enter glucose manually'**
  String get korekceZadatGlykemii;

  /// No description provided for @korekceNevimCgm.
  ///
  /// In en, this message translates to:
  /// **'❔ I don\'t know — the sensor glucose is not fresh. Check your glucose with a meter and try again.'**
  String get korekceNevimCgm;

  /// No description provided for @korekceNevimIob.
  ///
  /// In en, this message translates to:
  /// **'❔ I don\'t know — a dose may not be synced yet. Wait for the doses to sync and try again.'**
  String get korekceNevimIob;

  /// No description provided for @korekceHypo.
  ///
  /// In en, this message translates to:
  /// **'🛑 Glucose below 3.9 — no insulin. Treat the hypo first (about {gramy} g of fast carbohydrates).'**
  String korekceHypo(String gramy);

  /// No description provided for @korekceKonflikt.
  ///
  /// In en, this message translates to:
  /// **'The sensor shows {cgm}, the meter {glukometr}. Which value should I use?'**
  String korekceKonflikt(String cgm, String glukometr);

  /// No description provided for @korekceZeSenzoru.
  ///
  /// In en, this message translates to:
  /// **'From the sensor'**
  String get korekceZeSenzoru;

  /// No description provided for @korekceZGlukometru.
  ///
  /// In en, this message translates to:
  /// **'From the meter'**
  String get korekceZGlukometru;

  /// No description provided for @korekceStropUkazat.
  ///
  /// In en, this message translates to:
  /// **'Show the calculated dose (without the cap)'**
  String get korekceStropUkazat;

  /// No description provided for @korekceStropSchovat.
  ///
  /// In en, this message translates to:
  /// **'Hide the calculated dose'**
  String get korekceStropSchovat;

  /// No description provided for @korekceTrendChybi.
  ///
  /// In en, this message translates to:
  /// **'Calculated from the meter — the trend is unknown.'**
  String get korekceTrendChybi;

  /// No description provided for @iobParametryNenactene.
  ///
  /// In en, this message translates to:
  /// **'Active insulin parameters are not loaded from the server — the app uses the previous values.'**
  String get iobParametryNenactene;

  /// No description provided for @iobNastaveniTitulek.
  ///
  /// In en, this message translates to:
  /// **'Active insulin (advanced)'**
  String get iobNastaveniTitulek;

  /// No description provided for @iobNastaveniDlazdicePopis.
  ///
  /// In en, this message translates to:
  /// **'Duration of action and peak of your insulin'**
  String get iobNastaveniDlazdicePopis;

  /// No description provided for @iobNastaveniBfu.
  ///
  /// In en, this message translates to:
  /// **'Active insulin = how much insulin from previous doses is still working. The app subtracts it from the next dose so you don\'t \'stack\' doses.\n• Duration of action — how long the app assumes a dose keeps working. Longer = the app is more careful and suggests a smaller correction after a recent dose. Shorter = the app allows another dose sooner, the risk of a hypo is higher.\n• Peak action — when the insulin works the most. A later peak = the app counts more active insulin in the first hours.\nNot sure? Keep the default values and discuss any change with your doctor.'**
  String get iobNastaveniBfu;

  /// No description provided for @iobNastaveniTypInzulinu.
  ///
  /// In en, this message translates to:
  /// **'Insulin type in your pen'**
  String get iobNastaveniTypInzulinu;

  /// No description provided for @iobNastaveniVolbaLoop.
  ///
  /// In en, this message translates to:
  /// **'Default (6 h)'**
  String get iobNastaveniVolbaLoop;

  /// No description provided for @iobNastaveniVolbaAaps.
  ///
  /// In en, this message translates to:
  /// **'Shorter (5 h)'**
  String get iobNastaveniVolbaAaps;

  /// No description provided for @iobNastaveniVolbaVlastni.
  ///
  /// In en, this message translates to:
  /// **'Custom'**
  String get iobNastaveniVolbaVlastni;

  /// No description provided for @iobNastaveniVolbaPrevzato.
  ///
  /// In en, this message translates to:
  /// **'Custom (taken over from an earlier version)'**
  String get iobNastaveniVolbaPrevzato;

  /// No description provided for @iobNastaveniPredvolbaProVsechny.
  ///
  /// In en, this message translates to:
  /// **'A preset is used for all types of rapid insulin.'**
  String get iobNastaveniPredvolbaProVsechny;

  /// No description provided for @iobNastaveniVlastniJenTento.
  ///
  /// In en, this message translates to:
  /// **'Custom values are saved only for the selected insulin type.'**
  String get iobNastaveniVlastniJenTento;

  /// No description provided for @iobNastaveniTed.
  ///
  /// In en, this message translates to:
  /// **'Now: duration of action {doba}, peak {vrchol} min'**
  String iobNastaveniTed(String doba, String vrchol);

  /// No description provided for @iobNastaveniDoba.
  ///
  /// In en, this message translates to:
  /// **'Duration of action: {doba}'**
  String iobNastaveniDoba(String doba);

  /// No description provided for @iobNastaveniVrchol.
  ///
  /// In en, this message translates to:
  /// **'Peak action: {vrchol} min'**
  String iobNastaveniVrchol(String vrchol);

  /// No description provided for @iobNastaveniPriklad.
  ///
  /// In en, this message translates to:
  /// **'If you inject 4 U now, the app will count {x} U of active insulin in 2 h and {y} U in 3 h.'**
  String iobNastaveniPriklad(String x, String y);

  /// No description provided for @iobNastaveniVarovaniPod5h.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Shorter than 5 h. At least 5 h is commonly used. The app then counts less active insulin and the risk of a hypo after corrections is higher.'**
  String get iobNastaveniVarovaniPod5h;

  /// No description provided for @iobNastaveniUlozit.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get iobNastaveniUlozit;

  /// No description provided for @iobNastaveniVratitVychozi.
  ///
  /// In en, this message translates to:
  /// **'Restore default (6 h)'**
  String get iobNastaveniVratitVychozi;

  /// No description provided for @iobNastaveniDialogTitulek.
  ///
  /// In en, this message translates to:
  /// **'Change active insulin?'**
  String get iobNastaveniDialogTitulek;

  /// No description provided for @iobNastaveniDialogZmena.
  ///
  /// In en, this message translates to:
  /// **'{subtyp}: {pred} → {po}'**
  String iobNastaveniDialogZmena(String subtyp, String pred, String po);

  /// No description provided for @iobNastaveniDialogPriklad.
  ///
  /// In en, this message translates to:
  /// **'If you inject 4 U, the app will count active insulin in 2 h: {pred2} U → {po2} U, in 3 h: {pred3} U → {po3} U.'**
  String iobNastaveniDialogPriklad(
      String pred2, String po2, String pred3, String po3);

  /// No description provided for @iobNastaveniDialogPlatnost.
  ///
  /// In en, this message translates to:
  /// **'The new values apply from the moment you save. Earlier calculations are not recalculated.'**
  String get iobNastaveniDialogPlatnost;

  /// No description provided for @iobNastaveniDialogPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Save the change'**
  String get iobNastaveniDialogPotvrdit;

  /// No description provided for @iobNastaveniZrusit.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get iobNastaveniZrusit;

  /// No description provided for @iobNastaveniUlozeno.
  ///
  /// In en, this message translates to:
  /// **'Saved.'**
  String get iobNastaveniUlozeno;

  /// No description provided for @iobNastaveniBezZmeny.
  ///
  /// In en, this message translates to:
  /// **'Nothing has changed.'**
  String get iobNastaveniBezZmeny;

  /// No description provided for @iobNastaveniOffline.
  ///
  /// In en, this message translates to:
  /// **'Not saved — the server cannot be reached. Try again when you are online.'**
  String get iobNastaveniOffline;

  /// No description provided for @iobNastaveniOdmitnuto.
  ///
  /// In en, this message translates to:
  /// **'Not saved: {zprava}'**
  String iobNastaveniOdmitnuto(String zprava);

  /// No description provided for @iobNastaveniChybaNacteni.
  ///
  /// In en, this message translates to:
  /// **'The settings could not be loaded from the server, so they cannot be changed now. Try again when you are online.'**
  String get iobNastaveniChybaNacteni;

  /// No description provided for @iobNastaveniZkusitZnovu.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get iobNastaveniZkusitZnovu;

  /// No description provided for @iobChybaNeznamySubtyp.
  ///
  /// In en, this message translates to:
  /// **'Unknown insulin type.'**
  String get iobChybaNeznamySubtyp;

  /// No description provided for @iobChybaDiaMimoMeze.
  ///
  /// In en, this message translates to:
  /// **'Duration of action must be 4–9 h.'**
  String get iobChybaDiaMimoMeze;

  /// No description provided for @iobChybaDiaKrok.
  ///
  /// In en, this message translates to:
  /// **'Duration of action is set in 15-minute steps.'**
  String get iobChybaDiaKrok;

  /// No description provided for @iobChybaPeakMimoMeze.
  ///
  /// In en, this message translates to:
  /// **'Peak action must be {od}–{az} min.'**
  String iobChybaPeakMimoMeze(String od, String az);

  /// No description provided for @iobChybaPeakKrok.
  ///
  /// In en, this message translates to:
  /// **'Peak action is set in 5-minute steps.'**
  String get iobChybaPeakKrok;

  /// No description provided for @iobChybaPeakNadPolovinou.
  ///
  /// In en, this message translates to:
  /// **'Peak action must be at most half of the duration minus 5 min (now at most {max} min).'**
  String iobChybaPeakNadPolovinou(String max);

  /// B25.4 (3. 10. 2026): low-recovery banner in the bolus calculator — no dose-direction advice.
  ///
  /// In en, this message translates to:
  /// **'Recovery (HRV/readiness) is lower than usual today — check your glucose a bit more often. (The app does not change the dose.)'**
  String get recoveryLowBanner;

  /// No description provided for @recordHistoryFilterManualGlucose.
  ///
  /// In en, this message translates to:
  /// **'🧪 Manual glucose'**
  String get recordHistoryFilterManualGlucose;

  /// No description provided for @recordHistoryManualGlucoseLabel.
  ///
  /// In en, this message translates to:
  /// **'manual reading'**
  String get recordHistoryManualGlucoseLabel;

  /// No description provided for @recordHistoryManualGlucoseSynced.
  ///
  /// In en, this message translates to:
  /// **'The record has been sent to the server.'**
  String get recordHistoryManualGlucoseSynced;

  /// No description provided for @recordHistoryManualGlucosePending.
  ///
  /// In en, this message translates to:
  /// **'The record is saved on the phone and waiting to be sent to the server.'**
  String get recordHistoryManualGlucosePending;

  /// No description provided for @recordHistoryManualGlucoseRejected.
  ///
  /// In en, this message translates to:
  /// **'The server rejected the value — the record stays only on the phone.'**
  String get recordHistoryManualGlucoseRejected;

  /// No description provided for @recordHistoryManualGlucoseSyncUnknown.
  ///
  /// In en, this message translates to:
  /// **'We don\'t know whether the record has been sent to the server.'**
  String get recordHistoryManualGlucoseSyncUnknown;

  /// No description provided for @statsTirBelowTarget.
  ///
  /// In en, this message translates to:
  /// **'Below target'**
  String get statsTirBelowTarget;

  /// No description provided for @sensorStatusDayMonth.
  ///
  /// In en, this message translates to:
  /// **'{day}/{month}'**
  String sensorStatusDayMonth(int day, int month);

  /// No description provided for @manualGlucoseWhenMeasured.
  ///
  /// In en, this message translates to:
  /// **'When did you measure?'**
  String get manualGlucoseWhenMeasured;

  /// No description provided for @manualGlucoseAtWhatTime.
  ///
  /// In en, this message translates to:
  /// **'At what time?'**
  String get manualGlucoseAtWhatTime;

  /// No description provided for @manualGlucoseFutureTime.
  ///
  /// In en, this message translates to:
  /// **'This time is in the future — a reading is saved only after it has been taken. Please choose a time that has already passed.'**
  String get manualGlucoseFutureTime;

  /// No description provided for @manualGlucoseDate.
  ///
  /// In en, this message translates to:
  /// **'{day}/{month}/{year}'**
  String manualGlucoseDate(int day, int month, int year);

  /// No description provided for @sensorDateTime.
  ///
  /// In en, this message translates to:
  /// **'{day}/{month}/{year} {time}'**
  String sensorDateTime(int day, int month, int year, String time);

  /// No description provided for @statsTirCardTitle.
  ///
  /// In en, this message translates to:
  /// **'Time in range'**
  String get statsTirCardTitle;

  /// No description provided for @statsTirBelow39.
  ///
  /// In en, this message translates to:
  /// **'of which below 3.9: {percent} %'**
  String statsTirBelow39(String percent);

  /// No description provided for @isfCardSubtitle.
  ///
  /// In en, this message translates to:
  /// **'How much glucose drops per 1 U of insulin'**
  String get isfCardSubtitle;

  /// No description provided for @isfCardMorning.
  ///
  /// In en, this message translates to:
  /// **'Morning (6–12 h)'**
  String get isfCardMorning;

  /// No description provided for @isfCardAfternoon.
  ///
  /// In en, this message translates to:
  /// **'Afternoon (12–18 h)'**
  String get isfCardAfternoon;

  /// No description provided for @isfCardEvening.
  ///
  /// In en, this message translates to:
  /// **'Evening (18–24 h)'**
  String get isfCardEvening;

  /// No description provided for @isfCardNight.
  ///
  /// In en, this message translates to:
  /// **'Night (0–6 h)'**
  String get isfCardNight;

  /// No description provided for @isfCardConfidenceHigh.
  ///
  /// In en, this message translates to:
  /// **'high'**
  String get isfCardConfidenceHigh;

  /// No description provided for @isfCardConfidenceMedium.
  ///
  /// In en, this message translates to:
  /// **'medium'**
  String get isfCardConfidenceMedium;

  /// No description provided for @isfCardConfidenceLow.
  ///
  /// In en, this message translates to:
  /// **'low'**
  String get isfCardConfidenceLow;

  /// No description provided for @isfCardNotEnoughData.
  ///
  /// In en, this message translates to:
  /// **'— (not enough data)'**
  String get isfCardNotEnoughData;

  /// No description provided for @isfCardDisclaimer.
  ///
  /// In en, this message translates to:
  /// **'⚕️ For guidance only. Consult your doctor.'**
  String get isfCardDisclaimer;

  /// No description provided for @t2cWarnAiEstimate.
  ///
  /// In en, this message translates to:
  /// **'These values are an AI estimate — check them against the label or nutrition tables before dosing by them.'**
  String get t2cWarnAiEstimate;

  /// No description provided for @u5AiBadge.
  ///
  /// In en, this message translates to:
  /// **'AI estimate'**
  String get u5AiBadge;

  /// No description provided for @u5AiBadgeLong.
  ///
  /// In en, this message translates to:
  /// **'Nutrition values estimated or found using AI'**
  String get u5AiBadgeLong;

  /// No description provided for @u5AiDetailHint.
  ///
  /// In en, this message translates to:
  /// **'Check the values against the label or nutrition tables. The label disappears once you confirm them, or edit and save the nutrition values.'**
  String get u5AiDetailHint;

  /// No description provided for @u5ConfirmValues.
  ///
  /// In en, this message translates to:
  /// **'Confirm values'**
  String get u5ConfirmValues;

  /// No description provided for @u5ConfirmSaveFirst.
  ///
  /// In en, this message translates to:
  /// **'You have unsaved changes — save them first. Saving edited nutrition values also removes the AI label.'**
  String get u5ConfirmSaveFirst;

  /// No description provided for @u5ConfirmValuesTitle.
  ///
  /// In en, this message translates to:
  /// **'Confirm values?'**
  String get u5ConfirmValuesTitle;

  /// No description provided for @u5ConfirmValuesBody.
  ///
  /// In en, this message translates to:
  /// **'Have you checked the nutrition values against the label? After confirming, the “AI estimate” label disappears. The values stay the same.'**
  String get u5ConfirmValuesBody;

  /// No description provided for @u5ConfirmValuesYes.
  ///
  /// In en, this message translates to:
  /// **'Yes, checked'**
  String get u5ConfirmValuesYes;

  /// No description provided for @u5ConfirmValuesDone.
  ///
  /// In en, this message translates to:
  /// **'Values confirmed'**
  String get u5ConfirmValuesDone;

  /// No description provided for @u5PreviewAiBanner.
  ///
  /// In en, this message translates to:
  /// **'All items were suggested by AI — check them against the label.'**
  String get u5PreviewAiBanner;

  /// No description provided for @t2cWarnAiSource.
  ///
  /// In en, this message translates to:
  /// **'This item was suggested by AI — check the values against the label or nutrition tables.'**
  String get t2cWarnAiSource;

  /// No description provided for @u5SettingsSectionTitle.
  ///
  /// In en, this message translates to:
  /// **'🤖 ChatGPT — meal catalog assistant'**
  String get u5SettingsSectionTitle;

  /// No description provided for @u5ContinueWithChatgpt.
  ///
  /// In en, this message translates to:
  /// **'Continue with ChatGPT'**
  String get u5ContinueWithChatgpt;

  /// No description provided for @u5SettingsExplain.
  ///
  /// In en, this message translates to:
  /// **'The assistant only helps you look up and estimate nutrition values of foods for your meal catalog. Requests use your ChatGPT Plus or Pro subscription; GlucoBite charges nothing for it. Only the text you type and a photo you attach yourself (food or packaging only) are sent to ChatGPT; with “Meal with AI”, also the names of the meals in your catalog (names only), so the AI can recognise what you already have — never glucose values, doses or carbs from the catalog. Nothing is saved without your confirmation.'**
  String get u5SettingsExplain;

  /// No description provided for @u5EstimateWarning.
  ///
  /// In en, this message translates to:
  /// **'Values from AI are estimates. You check them before saving; do not dose based on unverified values.'**
  String get u5EstimateWarning;

  /// No description provided for @u5SignInWaiting.
  ///
  /// In en, this message translates to:
  /// **'Waiting for sign-in in the browser…'**
  String get u5SignInWaiting;

  /// No description provided for @u5SignInCancelButton.
  ///
  /// In en, this message translates to:
  /// **'Cancel sign-in'**
  String get u5SignInCancelButton;

  /// No description provided for @u5SignedInAs.
  ///
  /// In en, this message translates to:
  /// **'Signed in as {email}'**
  String u5SignedInAs(String email);

  /// No description provided for @u5SignedInNoEmail.
  ///
  /// In en, this message translates to:
  /// **'Signed in to ChatGPT'**
  String get u5SignedInNoEmail;

  /// No description provided for @u5PlanLabel.
  ///
  /// In en, this message translates to:
  /// **'Plan: {plan}'**
  String u5PlanLabel(String plan);

  /// No description provided for @u5UsingChatgptPlan.
  ///
  /// In en, this message translates to:
  /// **'Using your ChatGPT plan'**
  String get u5UsingChatgptPlan;

  /// No description provided for @u5ManageUsage.
  ///
  /// In en, this message translates to:
  /// **'Manage usage'**
  String get u5ManageUsage;

  /// No description provided for @u5SignOut.
  ///
  /// In en, this message translates to:
  /// **'Sign out'**
  String get u5SignOut;

  /// No description provided for @u5SignOutDone.
  ///
  /// In en, this message translates to:
  /// **'Signed out of ChatGPT.'**
  String get u5SignOutDone;

  /// No description provided for @u5RevokeNotConfirmed.
  ///
  /// In en, this message translates to:
  /// **'Signed out on this phone, but revoking access could not be confirmed. You can disconnect it in ChatGPT → Settings.'**
  String get u5RevokeNotConfirmed;

  /// No description provided for @u5ForgetAccount.
  ///
  /// In en, this message translates to:
  /// **'Forget saved account'**
  String get u5ForgetAccount;

  /// No description provided for @u5ErrorCode.
  ///
  /// In en, this message translates to:
  /// **'Code: {code}'**
  String u5ErrorCode(String code);

  /// No description provided for @u5SiwcZrusenoVChatGpt.
  ///
  /// In en, this message translates to:
  /// **'You declined the sign-in in ChatGPT. Nothing has changed.'**
  String get u5SiwcZrusenoVChatGpt;

  /// No description provided for @u5SiwcZrusenoVAplikaci.
  ///
  /// In en, this message translates to:
  /// **'You cancelled the sign-in.'**
  String get u5SiwcZrusenoVAplikaci;

  /// No description provided for @u5SiwcCasovyLimit.
  ///
  /// In en, this message translates to:
  /// **'Sign-in was not completed within 5 minutes. Please try again.'**
  String get u5SiwcCasovyLimit;

  /// No description provided for @u5SiwcProhlizecNejde.
  ///
  /// In en, this message translates to:
  /// **'Could not open a browser for sign-in. Make sure a browser (e.g. Chrome) is installed.'**
  String get u5SiwcProhlizecNejde;

  /// No description provided for @u5SiwcPosluchacNejde.
  ///
  /// In en, this message translates to:
  /// **'The phone did not allow preparing the return from sign-in. Try again or restart the app.'**
  String get u5SiwcPosluchacNejde;

  /// No description provided for @u5SiwcChybiKod.
  ///
  /// In en, this message translates to:
  /// **'Sign-in returned incomplete (code missing). Please try again.'**
  String get u5SiwcChybiKod;

  /// No description provided for @u5SiwcChybiClientId.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT did not return an app identifier during first registration. Please try again.'**
  String get u5SiwcChybiClientId;

  /// No description provided for @u5SiwcJinyClientId.
  ///
  /// In en, this message translates to:
  /// **'Sign-in returned for a different app registration. Please try again.'**
  String get u5SiwcJinyClientId;

  /// No description provided for @u5SiwcChybaOpenAi.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT rejected the sign-in.'**
  String get u5SiwcChybaOpenAi;

  /// No description provided for @u5SiwcVymenaKoduOdmitnuta.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT did not accept completing the sign-in. Please try again.'**
  String get u5SiwcVymenaKoduOdmitnuta;

  /// No description provided for @u5SiwcSit.
  ///
  /// In en, this message translates to:
  /// **'No connection to ChatGPT. Check your internet and try again.'**
  String get u5SiwcSit;

  /// No description provided for @u5SiwcServerOpenAi.
  ///
  /// In en, this message translates to:
  /// **'The ChatGPT service is not responding right now. Try again in a moment.'**
  String get u5SiwcServerOpenAi;

  /// No description provided for @u5SiwcNeplatnyIdToken.
  ///
  /// In en, this message translates to:
  /// **'The sign-in failed a security check and was not accepted. Check the date and time on your phone and try again.'**
  String get u5SiwcNeplatnyIdToken;

  /// No description provided for @u5SiwcJinyUcet.
  ///
  /// In en, this message translates to:
  /// **'A different ChatGPT account signed in than the one saved on this phone. To switch accounts, forget the saved account first.'**
  String get u5SiwcJinyUcet;

  /// No description provided for @u5SiwcRelaceVyprsela.
  ///
  /// In en, this message translates to:
  /// **'Your ChatGPT sign-in is no longer valid (expired or revoked). Please sign in again.'**
  String get u5SiwcRelaceVyprsela;

  /// No description provided for @u5SiwcChybaKonfigurace.
  ///
  /// In en, this message translates to:
  /// **'App configuration error with ChatGPT. Please report it.'**
  String get u5SiwcChybaKonfigurace;

  /// No description provided for @u5SiwcUlozisteNecitelne.
  ///
  /// In en, this message translates to:
  /// **'The saved ChatGPT sign-in could not be read on this phone (e.g. after restoring a backup), so it was deleted. Please sign in again.'**
  String get u5SiwcUlozisteNecitelne;

  /// No description provided for @u5SiwcNeprihlaseno.
  ///
  /// In en, this message translates to:
  /// **'You are not signed in to ChatGPT.'**
  String get u5SiwcNeprihlaseno;

  /// No description provided for @u5SiwcChybiOpravneni.
  ///
  /// In en, this message translates to:
  /// **'Using your ChatGPT plan was not allowed during sign-in, so the assistant is off — sign in again and allow it.'**
  String get u5SiwcChybiOpravneni;

  /// No description provided for @u5SiwcNeocekavanaOdpoved.
  ///
  /// In en, this message translates to:
  /// **'The ChatGPT response during sign-in could not be read. Please try again.'**
  String get u5SiwcNeocekavanaOdpoved;

  /// No description provided for @u5WelcomeTitle.
  ///
  /// In en, this message translates to:
  /// **'The assistant uses your ChatGPT plan'**
  String get u5WelcomeTitle;

  /// No description provided for @u5WelcomeBody.
  ///
  /// In en, this message translates to:
  /// **'Each assistant request uses the limits of your ChatGPT subscription (Plus or Pro). You can monitor and manage usage in ChatGPT → Settings → Usage. Only the text you type and a photo you attach yourself (food or packaging only) are sent to ChatGPT; with “Meal with AI”, also the names of the meals in your catalog (names only), so the AI can recognise what you already have — never glucose values, doses or carbs from the catalog. Values from AI are estimates — you check them before saving to the catalog.'**
  String get u5WelcomeBody;

  /// No description provided for @u5WelcomeOk.
  ///
  /// In en, this message translates to:
  /// **'Got it'**
  String get u5WelcomeOk;

  /// No description provided for @u5AskChatgptButton.
  ///
  /// In en, this message translates to:
  /// **'🤖 Ask ChatGPT'**
  String get u5AskChatgptButton;

  /// No description provided for @u5AssistantTitle.
  ///
  /// In en, this message translates to:
  /// **'🤖 Assistant'**
  String get u5AssistantTitle;

  /// No description provided for @u5AssistantIntro.
  ///
  /// In en, this message translates to:
  /// **'Type what you want to add to the catalog, or attach a photo of a nutrition label or a dish on a plate. The assistant finds or estimates the nutrition values and you check them before saving. Only the text you type and a photo you attach yourself are sent.'**
  String get u5AssistantIntro;

  /// No description provided for @u5AssistantInputLabel.
  ///
  /// In en, this message translates to:
  /// **'What do you want to add to the catalog?'**
  String get u5AssistantInputLabel;

  /// No description provided for @u5AssistantInputHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. Snickers, bread roll, 200 g chicken breast'**
  String get u5AssistantInputHint;

  /// No description provided for @u5AssistantNoHealthData.
  ///
  /// In en, this message translates to:
  /// **'Do not send glucose values or doses — the assistant does not need them.'**
  String get u5AssistantNoHealthData;

  /// No description provided for @u5AssistantSend.
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get u5AssistantSend;

  /// No description provided for @u5AssistantStop.
  ///
  /// In en, this message translates to:
  /// **'Stop'**
  String get u5AssistantStop;

  /// No description provided for @u5AssistantThinking.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT is answering…'**
  String get u5AssistantThinking;

  /// No description provided for @u5AssistantYou.
  ///
  /// In en, this message translates to:
  /// **'You'**
  String get u5AssistantYou;

  /// No description provided for @u5AssistantNeedsSignIn.
  ///
  /// In en, this message translates to:
  /// **'The assistant needs a ChatGPT sign-in. You can sign in in Settings → ChatGPT.'**
  String get u5AssistantNeedsSignIn;

  /// No description provided for @u5OpenSettingsSignIn.
  ///
  /// In en, this message translates to:
  /// **'Sign in in Settings'**
  String get u5OpenSettingsSignIn;

  /// No description provided for @u5SignInAgain.
  ///
  /// In en, this message translates to:
  /// **'Sign in again'**
  String get u5SignInAgain;

  /// No description provided for @u5TryAgain.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get u5TryAgain;

  /// No description provided for @u5RemainingQueries.
  ///
  /// In en, this message translates to:
  /// **'Requests left: {count} of {max} (per 24 hours)'**
  String u5RemainingQueries(int count, int max);

  /// No description provided for @u5NextQueryIn.
  ///
  /// In en, this message translates to:
  /// **'The next request will be possible in {time}.'**
  String u5NextQueryIn(String time);

  /// No description provided for @u5DurationHoursMinutes.
  ///
  /// In en, this message translates to:
  /// **'{hours} h {minutes} min'**
  String u5DurationHoursMinutes(int hours, int minutes);

  /// No description provided for @u5DurationMinutes.
  ///
  /// In en, this message translates to:
  /// **'{minutes} min'**
  String u5DurationMinutes(int minutes);

  /// No description provided for @u5ReviewItems.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{Review {count} item} other{Review {count} items}}'**
  String u5ReviewItems(int count);

  /// No description provided for @u5TooManyItems.
  ///
  /// In en, this message translates to:
  /// **'Items suggested by AI: {total}, showing the first {shown}.'**
  String u5TooManyItems(int total, int shown);

  /// No description provided for @u5WebSearchUnavailable.
  ///
  /// In en, this message translates to:
  /// **'Web search is not available for your account or model — values come from the model\'s memory, check them against the label.'**
  String get u5WebSearchUnavailable;

  /// No description provided for @u5RequestId.
  ///
  /// In en, this message translates to:
  /// **'Request ID: {id}'**
  String u5RequestId(String id);

  /// No description provided for @u5SaveToCatalogButton.
  ///
  /// In en, this message translates to:
  /// **'Save to catalog ({count})'**
  String u5SaveToCatalogButton(String count);

  /// No description provided for @u5ErrLimitPlanu.
  ///
  /// In en, this message translates to:
  /// **'The limit ChatGPT allows for GlucoBite has been reached (the app\'s weekly limit or your plan\'s limit). We don\'t know when it resets. Nothing was saved.'**
  String get u5ErrLimitPlanu;

  /// No description provided for @u5ErrNemaNarok.
  ///
  /// In en, this message translates to:
  /// **'Your ChatGPT account is not eligible to use its plan in apps (Plus or Pro required; business accounts may be blocked).'**
  String get u5ErrNemaNarok;

  /// No description provided for @u5ErrNedostupne.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT cannot verify your limit right now. Try again in a moment. Nothing was saved.'**
  String get u5ErrNedostupne;

  /// No description provided for @u5ErrModelNedostupny.
  ///
  /// In en, this message translates to:
  /// **'The selected ChatGPT model is not available for your account. The app will pick another one on the next try.'**
  String get u5ErrModelNedostupny;

  /// No description provided for @u5ErrNepodporovanaFunkce.
  ///
  /// In en, this message translates to:
  /// **'Your ChatGPT account does not support this assistant feature.'**
  String get u5ErrNepodporovanaFunkce;

  /// No description provided for @u5ErrPrihlaseniNeplati.
  ///
  /// In en, this message translates to:
  /// **'Your ChatGPT sign-in is no longer valid — please sign in again.'**
  String get u5ErrPrihlaseniNeplati;

  /// No description provided for @u5ErrNeprihlaseno.
  ///
  /// In en, this message translates to:
  /// **'You are not signed in to ChatGPT. You can sign in in Settings → ChatGPT.'**
  String get u5ErrNeprihlaseno;

  /// No description provided for @u5ErrChybiOpravneni.
  ///
  /// In en, this message translates to:
  /// **'Using your ChatGPT plan was not allowed during sign-in. The assistant is off — sign in again and allow it.'**
  String get u5ErrChybiOpravneni;

  /// No description provided for @u5ErrChybaNastaveni.
  ///
  /// In en, this message translates to:
  /// **'App configuration error with ChatGPT. Please report it (with the code below).'**
  String get u5ErrChybaNastaveni;

  /// No description provided for @u5ErrOdmitnuto.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT rejected the request (e.g. due to region or account rules).'**
  String get u5ErrOdmitnuto;

  /// No description provided for @u5ErrSit.
  ///
  /// In en, this message translates to:
  /// **'No connection to ChatGPT — nothing was saved.'**
  String get u5ErrSit;

  /// No description provided for @u5ErrCasovyLimit.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT did not answer within 2 minutes — nothing was saved.'**
  String get u5ErrCasovyLimit;

  /// No description provided for @u5ErrNedokonceno.
  ///
  /// In en, this message translates to:
  /// **'The ChatGPT answer was not completed — nothing was saved.'**
  String get u5ErrNedokonceno;

  /// No description provided for @u5ErrPreruseno.
  ///
  /// In en, this message translates to:
  /// **'The connection to ChatGPT was interrupted — nothing was saved.'**
  String get u5ErrPreruseno;

  /// No description provided for @u5ErrChybaOpenAi.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT returned an error — nothing was saved.'**
  String get u5ErrChybaOpenAi;

  /// No description provided for @u5ErrPrazdnyVysledek.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT suggested and wrote nothing. Try phrasing the request differently.'**
  String get u5ErrPrazdnyVysledek;

  /// No description provided for @u5ErrNeplatnyVystup.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT returned data that is not a valid catalog — nothing will be offered for saving. Please try again.'**
  String get u5ErrNeplatnyVystup;

  /// No description provided for @u5ErrMistniLimit.
  ///
  /// In en, this message translates to:
  /// **'You have used the app limit: {max} requests per 24 hours.'**
  String u5ErrMistniLimit(int max);

  /// No description provided for @u5ErrZruseno.
  ///
  /// In en, this message translates to:
  /// **'You stopped the request — nothing was saved.'**
  String get u5ErrZruseno;

  /// No description provided for @u5ErrBezModelu.
  ///
  /// In en, this message translates to:
  /// **'No suitable model is currently available for your ChatGPT account.'**
  String get u5ErrBezModelu;

  /// No description provided for @u5ErrJinyDotazBezi.
  ///
  /// In en, this message translates to:
  /// **'Another request is already running. Wait for the answer or stop it.'**
  String get u5ErrJinyDotazBezi;

  /// No description provided for @u5ErrPrazdnyDotaz.
  ///
  /// In en, this message translates to:
  /// **'Type what you want to add to the catalog.'**
  String get u5ErrPrazdnyDotaz;

  /// No description provided for @u5ErrDlouhyDotaz.
  ///
  /// In en, this message translates to:
  /// **'The request is too long (2000 characters max). Shorten or split it.'**
  String get u5ErrDlouhyDotaz;

  /// No description provided for @u6PhotoAttach.
  ///
  /// In en, this message translates to:
  /// **'Attach a photo'**
  String get u6PhotoAttach;

  /// No description provided for @u6PhotoSheetTitle.
  ///
  /// In en, this message translates to:
  /// **'Photo of food or packaging'**
  String get u6PhotoSheetTitle;

  /// No description provided for @u6PhotoSheetNote.
  ///
  /// In en, this message translates to:
  /// **'Only photograph food or packaging — not people or documents. The photo is sent to ChatGPT with this request only and is not saved anywhere.'**
  String get u6PhotoSheetNote;

  /// No description provided for @u6PhotoCamera.
  ///
  /// In en, this message translates to:
  /// **'Camera'**
  String get u6PhotoCamera;

  /// No description provided for @u6PhotoGallery.
  ///
  /// In en, this message translates to:
  /// **'Gallery'**
  String get u6PhotoGallery;

  /// No description provided for @u6PhotoIntentLabel.
  ///
  /// In en, this message translates to:
  /// **'🏷️ Nutrition label'**
  String get u6PhotoIntentLabel;

  /// No description provided for @u6PhotoIntentDish.
  ///
  /// In en, this message translates to:
  /// **'🍝 Dish on a plate'**
  String get u6PhotoIntentDish;

  /// No description provided for @u6PhotoRemove.
  ///
  /// In en, this message translates to:
  /// **'Remove photo'**
  String get u6PhotoRemove;

  /// No description provided for @u6PhotoInputHint.
  ///
  /// In en, this message translates to:
  /// **'Text is optional — e.g. product name or portion size'**
  String get u6PhotoInputHint;

  /// No description provided for @u6PhotoBubbleLabel.
  ///
  /// In en, this message translates to:
  /// **'📷 Packaging photo'**
  String get u6PhotoBubbleLabel;

  /// No description provided for @u6PhotoBubbleDish.
  ///
  /// In en, this message translates to:
  /// **'📷 Food photo'**
  String get u6PhotoBubbleDish;

  /// No description provided for @u6ErrFotkaFormat.
  ///
  /// In en, this message translates to:
  /// **'This image format can\'t be read — try another photo or a screenshot.'**
  String get u6ErrFotkaFormat;

  /// No description provided for @u6ErrFotkaVelka.
  ///
  /// In en, this message translates to:
  /// **'Even after resizing, the photo is larger than 1.5 MB, so it was not sent. Take a close-up of just the label or plate, or choose a smaller photo.'**
  String get u6ErrFotkaVelka;

  /// No description provided for @u6ErrFotkaNenactena.
  ///
  /// In en, this message translates to:
  /// **'The photo could not be loaded — the camera or gallery is unavailable, or the app has no permission. Nothing was sent; you can type the name instead.'**
  String get u6ErrFotkaNenactena;

  /// No description provided for @u6ErrFotkaNepodporovana.
  ///
  /// In en, this message translates to:
  /// **'ChatGPT did not accept this photo (unsupported format or size, or photos are not available for your account). Try another photo or type the name instead.'**
  String get u6ErrFotkaNepodporovana;

  /// No description provided for @u6BreakdownShow.
  ///
  /// In en, this message translates to:
  /// **'Show calculation'**
  String get u6BreakdownShow;

  /// No description provided for @u6BreakdownHide.
  ///
  /// In en, this message translates to:
  /// **'Hide calculation'**
  String get u6BreakdownHide;

  /// No description provided for @u6BreakdownSettingTitle.
  ///
  /// In en, this message translates to:
  /// **'Dose calculation: show breakdown automatically'**
  String get u6BreakdownSettingTitle;

  /// No description provided for @u6BreakdownSettingSubtitle.
  ///
  /// In en, this message translates to:
  /// **'Off: the dose card shows the large number and all warnings; open the calculation breakdown with “Show calculation”.'**
  String get u6BreakdownSettingSubtitle;

  /// No description provided for @barcodeDatabaseBusy.
  ///
  /// In en, this message translates to:
  /// **'The product database is busy right now. Please try again in a minute, or enter the values manually.'**
  String get barcodeDatabaseBusy;

  /// No description provided for @u8FabAiMeal.
  ///
  /// In en, this message translates to:
  /// **'Meal with AI'**
  String get u8FabAiMeal;

  /// No description provided for @u8FabAiMealSub.
  ///
  /// In en, this message translates to:
  /// **'Describe or photo'**
  String get u8FabAiMealSub;

  /// No description provided for @u8FabManualMeal.
  ///
  /// In en, this message translates to:
  /// **'Meal without catalog'**
  String get u8FabManualMeal;

  /// No description provided for @u8FabManualMealSub.
  ///
  /// In en, this message translates to:
  /// **'Enter carbs yourself'**
  String get u8FabManualMealSub;

  /// No description provided for @u8AiTitle.
  ///
  /// In en, this message translates to:
  /// **'🤖 Meal with AI'**
  String get u8AiTitle;

  /// No description provided for @u8AiIntro.
  ///
  /// In en, this message translates to:
  /// **'Write what you are eating (e.g. “goulash, 4 dumplings”) or attach a photo of the plate or the label. ChatGPT estimates the carbs, you check them, and the app calculates the dose suggestion as usual. ChatGPT also receives the names of the meals in your catalog (names only), so it can find a match.'**
  String get u8AiIntro;

  /// No description provided for @u8EnterCarbsManually.
  ///
  /// In en, this message translates to:
  /// **'Enter carbs manually'**
  String get u8EnterCarbsManually;

  /// No description provided for @u8CatalogMatchTitle.
  ///
  /// In en, this message translates to:
  /// **'A similar meal is in your catalog'**
  String get u8CatalogMatchTitle;

  /// No description provided for @u8CatalogMatchBody.
  ///
  /// In en, this message translates to:
  /// **'Use it? You will also see the dose history for this meal.'**
  String get u8CatalogMatchBody;

  /// No description provided for @u8CatalogMatchUse.
  ///
  /// In en, this message translates to:
  /// **'Use “{name}”'**
  String u8CatalogMatchUse(String name);

  /// No description provided for @u8CatalogMatchAskAi.
  ///
  /// In en, this message translates to:
  /// **'No, ask the AI'**
  String get u8CatalogMatchAskAi;

  /// No description provided for @u8AiCatalogMatchTitle.
  ///
  /// In en, this message translates to:
  /// **'The AI recognised a meal from your catalog'**
  String get u8AiCatalogMatchTitle;

  /// No description provided for @u8AiCatalogMatchBody.
  ///
  /// In en, this message translates to:
  /// **'Is it “{name}”? Use it from the catalog (with dose history), or check the AI estimate?'**
  String u8AiCatalogMatchBody(String name);

  /// No description provided for @u8AiCatalogMatchUse.
  ///
  /// In en, this message translates to:
  /// **'Use from catalog'**
  String get u8AiCatalogMatchUse;

  /// No description provided for @u8AiCatalogMatchReview.
  ///
  /// In en, this message translates to:
  /// **'Check the AI estimate'**
  String get u8AiCatalogMatchReview;

  /// No description provided for @u8ReviewTitle.
  ///
  /// In en, this message translates to:
  /// **'🤖 AI estimate — please check'**
  String get u8ReviewTitle;

  /// No description provided for @u8ReviewIntro.
  ///
  /// In en, this message translates to:
  /// **'Check the items and portions. The carbs are used for the dose suggestion only after you confirm them.'**
  String get u8ReviewIntro;

  /// No description provided for @u8ReviewTotalLabel.
  ///
  /// In en, this message translates to:
  /// **'Total carbs'**
  String get u8ReviewTotalLabel;

  /// No description provided for @u8ReviewEstimate.
  ///
  /// In en, this message translates to:
  /// **'(estimate)'**
  String get u8ReviewEstimate;

  /// No description provided for @u8ReviewEstimateNote.
  ///
  /// In en, this message translates to:
  /// **'Estimate from a photo or without a verified source — compare it with what you are actually eating.'**
  String get u8ReviewEstimateNote;

  /// No description provided for @u8ReviewItemCarbs.
  ///
  /// In en, this message translates to:
  /// **'{carbs} g carbs'**
  String u8ReviewItemCarbs(String carbs);

  /// No description provided for @u8ReviewItemCarbsUnknown.
  ///
  /// In en, this message translates to:
  /// **'carbs unknown'**
  String get u8ReviewItemCarbsUnknown;

  /// No description provided for @u8ReviewItemInvalid.
  ///
  /// In en, this message translates to:
  /// **'This AI item has invalid values — it is not counted.'**
  String get u8ReviewItemInvalid;

  /// No description provided for @u8ReviewPortion.
  ///
  /// In en, this message translates to:
  /// **'Portion'**
  String get u8ReviewPortion;

  /// No description provided for @u8ReviewMealTime.
  ///
  /// In en, this message translates to:
  /// **'Meal time: {time}'**
  String u8ReviewMealTime(String time);

  /// No description provided for @u8SaveToCatalog.
  ///
  /// In en, this message translates to:
  /// **'Save to catalog for next time'**
  String get u8SaveToCatalog;

  /// No description provided for @u8SaveToCatalogNote.
  ///
  /// In en, this message translates to:
  /// **'Next time you will find the meal in the catalog, with its dose history.'**
  String get u8SaveToCatalogNote;

  /// No description provided for @u8CarbsAgree.
  ///
  /// In en, this message translates to:
  /// **'Carbs are correct → calculate dose'**
  String get u8CarbsAgree;

  /// No description provided for @u8ErrUnknownItems.
  ///
  /// In en, this message translates to:
  /// **'An included item has no carbs — untick it, or enter the carbs manually.'**
  String get u8ErrUnknownItems;

  /// No description provided for @u8ErrNoItems.
  ///
  /// In en, this message translates to:
  /// **'No item is included.'**
  String get u8ErrNoItems;

  /// No description provided for @u8ErrCarbsRange.
  ///
  /// In en, this message translates to:
  /// **'Carbs must be more than 0 and at most 500 g.'**
  String get u8ErrCarbsRange;

  /// No description provided for @u8ErrCarbsMissing.
  ///
  /// In en, this message translates to:
  /// **'Enter the carbs in grams.'**
  String get u8ErrCarbsMissing;

  /// No description provided for @u8NoItemsFromAi.
  ///
  /// In en, this message translates to:
  /// **'The AI did not suggest any usable item. Try a more precise description, or enter the carbs manually.'**
  String get u8NoItemsFromAi;

  /// No description provided for @u8ManualTitle.
  ///
  /// In en, this message translates to:
  /// **'Meal without catalog'**
  String get u8ManualTitle;

  /// No description provided for @u8ManualIntro.
  ///
  /// In en, this message translates to:
  /// **'Enter the carbs yourself — like on paper. The app calculates the dose suggestion the same way as for a catalog meal.'**
  String get u8ManualIntro;

  /// No description provided for @u8ManualName.
  ///
  /// In en, this message translates to:
  /// **'Name (optional)'**
  String get u8ManualName;

  /// No description provided for @u8DefaultMealName.
  ///
  /// In en, this message translates to:
  /// **'Meal {time}'**
  String u8DefaultMealName(String time);

  /// No description provided for @u8ManualCarbs.
  ///
  /// In en, this message translates to:
  /// **'Total carbs (g)'**
  String get u8ManualCarbs;

  /// No description provided for @u8ManualPortion.
  ///
  /// In en, this message translates to:
  /// **'Portion (optional)'**
  String get u8ManualPortion;

  /// No description provided for @u8ManualSaveButton.
  ///
  /// In en, this message translates to:
  /// **'Save and calculate dose'**
  String get u8ManualSaveButton;

  /// No description provided for @u8ManualSaveToCatalogNote.
  ///
  /// In en, this message translates to:
  /// **'Saved as your meal: the entered carbs for this portion.'**
  String get u8ManualSaveToCatalogNote;

  /// No description provided for @u8ErrName.
  ///
  /// In en, this message translates to:
  /// **'The name must have 2–120 characters, with no links and no < > characters.'**
  String get u8ErrName;

  /// No description provided for @u8CarbsAiConfirmed.
  ///
  /// In en, this message translates to:
  /// **'🍽️ Carbs: AI estimate, confirmed by you'**
  String get u8CarbsAiConfirmed;

  /// No description provided for @u8CatalogSaved.
  ///
  /// In en, this message translates to:
  /// **'The meal is also saved in the catalog.'**
  String get u8CatalogSaved;

  /// No description provided for @u8CatalogExists.
  ///
  /// In en, this message translates to:
  /// **'A meal with the same name is already in the catalog — not saved again. The meal entry is saved.'**
  String get u8CatalogExists;

  /// No description provided for @u8CatalogRejected.
  ///
  /// In en, this message translates to:
  /// **'Not saved to the catalog: {reason} The meal entry is saved.'**
  String u8CatalogRejected(String reason);

  /// No description provided for @u8CatalogFailed.
  ///
  /// In en, this message translates to:
  /// **'Could not save to the catalog right now (no connection to the server). The meal entry is saved.'**
  String get u8CatalogFailed;

  /// No description provided for @u8CatalogInvalid.
  ///
  /// In en, this message translates to:
  /// **'Not saved to the catalog: the AI values did not pass the catalog check. The meal entry is saved.'**
  String get u8CatalogInvalid;

  /// No description provided for @u9ReloginTitle.
  ///
  /// In en, this message translates to:
  /// **'Sign in to the server again'**
  String get u9ReloginTitle;

  /// No description provided for @u9LoginExpiresInDays.
  ///
  /// In en, this message translates to:
  /// **'{count, plural, one{Your sign-in to the server expires in {count} day — please sign in again} other{Your sign-in to the server expires in {count} days — please sign in again}}'**
  String u9LoginExpiresInDays(int count);

  /// No description provided for @u9LoginExpiresToday.
  ///
  /// In en, this message translates to:
  /// **'Your sign-in to the server expires today — please sign in again'**
  String get u9LoginExpiresToday;

  /// No description provided for @u9LoginExpiresButton.
  ///
  /// In en, this message translates to:
  /// **'Sign in'**
  String get u9LoginExpiresButton;

  /// No description provided for @u10FabTip.
  ///
  /// In en, this message translates to:
  /// **'Tip: press and hold a tile to change the order or hide tiles.'**
  String get u10FabTip;

  /// No description provided for @u10FabEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit'**
  String get u10FabEdit;

  /// No description provided for @u10FabEditHint.
  ///
  /// In en, this message translates to:
  /// **'Edit tile order and hiding'**
  String get u10FabEditHint;

  /// No description provided for @u10FabEditTitle.
  ///
  /// In en, this message translates to:
  /// **'Edit menu'**
  String get u10FabEditTitle;

  /// No description provided for @u10FabEditPrompt.
  ///
  /// In en, this message translates to:
  /// **'Drag a tile to another place or use the arrows. The eye hides or shows a tile.'**
  String get u10FabEditPrompt;

  /// No description provided for @u10FabDone.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get u10FabDone;

  /// No description provided for @u10FabReset.
  ///
  /// In en, this message translates to:
  /// **'Restore default'**
  String get u10FabReset;

  /// No description provided for @u10FabHiddenLabel.
  ///
  /// In en, this message translates to:
  /// **'Hidden'**
  String get u10FabHiddenLabel;

  /// No description provided for @u10FabCannotHide.
  ///
  /// In en, this message translates to:
  /// **'Cannot be hidden'**
  String get u10FabCannotHide;

  /// No description provided for @u10FabHypoLocked.
  ///
  /// In en, this message translates to:
  /// **'Quick hypo help cannot be hidden, it must always be at hand. You can move it.'**
  String get u10FabHypoLocked;

  /// No description provided for @u10FabHide.
  ///
  /// In en, this message translates to:
  /// **'Hide tile {name}'**
  String u10FabHide(String name);

  /// No description provided for @u10FabShow.
  ///
  /// In en, this message translates to:
  /// **'Show tile {name}'**
  String u10FabShow(String name);

  /// No description provided for @u10FabMoveUp.
  ///
  /// In en, this message translates to:
  /// **'Move up: {name}'**
  String u10FabMoveUp(String name);

  /// No description provided for @u10FabMoveDown.
  ///
  /// In en, this message translates to:
  /// **'Move down: {name}'**
  String u10FabMoveDown(String name);

  /// No description provided for @u10FabDrag.
  ///
  /// In en, this message translates to:
  /// **'Move tile {name}'**
  String u10FabDrag(String name);

  /// No description provided for @u10FabHiddenFooter.
  ///
  /// In en, this message translates to:
  /// **'Hidden tiles: {count} · Edit'**
  String u10FabHiddenFooter(int count);

  /// No description provided for @u12FoodSearchSourceUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The food database is unavailable right now — please try again in a moment'**
  String get u12FoodSearchSourceUnavailable;

  /// No description provided for @u12BolusZapsatRucne.
  ///
  /// In en, this message translates to:
  /// **'Record the dose manually'**
  String get u12BolusZapsatRucne;

  /// No description provided for @u12BolusZapsatRucneHint.
  ///
  /// In en, this message translates to:
  /// **'Without a pen: after accepting, the manual entry opens with the value from the card — check it and save. Do not also enter a pen dose manually, it would be counted twice.'**
  String get u12BolusZapsatRucneHint;

  /// No description provided for @u12InsulinEntryPrefilledFromCard.
  ///
  /// In en, this message translates to:
  /// **'Prefilled from the dose card — check the amount and time, then save.'**
  String get u12InsulinEntryPrefilledFromCard;

  /// No description provided for @u12AgoHours.
  ///
  /// In en, this message translates to:
  /// **'{hours} h ago'**
  String u12AgoHours(int hours);

  /// No description provided for @u12AgoDays.
  ///
  /// In en, this message translates to:
  /// **'{days} d ago'**
  String u12AgoDays(int days);

  /// No description provided for @u12WizardNextNoSensor.
  ///
  /// In en, this message translates to:
  /// **'Without a sensor you enter glucose manually via “+”. You can connect a sensor any time in Menu → Sensor.'**
  String get u12WizardNextNoSensor;

  /// No description provided for @u12WizardNextNoPen.
  ///
  /// In en, this message translates to:
  /// **'You record insulin doses manually via “+”. You can add a pen any time in Menu → Insulin Pens.'**
  String get u12WizardNextNoPen;

  /// No description provided for @u12DataSourceStateNotConnectedNoIntent.
  ///
  /// In en, this message translates to:
  /// **'Not connected'**
  String get u12DataSourceStateNotConnectedNoIntent;

  /// No description provided for @u14FoodSearchRateLimited.
  ///
  /// In en, this message translates to:
  /// **'Too many searches at once — please try again in a minute.'**
  String get u14FoodSearchRateLimited;

  /// No description provided for @u14DvojiZapisTitle.
  ///
  /// In en, this message translates to:
  /// **'Possibly a dose recorded twice'**
  String get u14DvojiZapisTitle;

  /// No description provided for @u14DvojiZapisOtazka.
  ///
  /// In en, this message translates to:
  /// **'Is this the same dose as the manual entry at {time}?'**
  String u14DvojiZapisOtazka(String time);

  /// No description provided for @u14DvojiZapisDetail.
  ///
  /// In en, this message translates to:
  /// **'Manual: {manual} U at {manualTime} · from the pen: {pen} U at {penTime}'**
  String u14DvojiZapisDetail(
      String manual, String manualTime, String pen, String penTime);

  /// No description provided for @u14DvojiZapisVysvetleni.
  ///
  /// In en, this message translates to:
  /// **'If yes, the app offers to delete the manual entry (you confirm the deletion) and the pen record stays — it has the exact time and amount. If no, both stay. Without a choice both stay and the history highlights the pair.'**
  String get u14DvojiZapisVysvetleni;

  /// No description provided for @u14DvojiZapisAno.
  ///
  /// In en, this message translates to:
  /// **'Yes, it is the same'**
  String get u14DvojiZapisAno;

  /// No description provided for @u14DvojiZapisNe.
  ///
  /// In en, this message translates to:
  /// **'No, these are two doses'**
  String get u14DvojiZapisNe;

  /// No description provided for @u14DvojiZapisSmazano.
  ///
  /// In en, this message translates to:
  /// **'Manual entry deleted — the pen record stays.'**
  String get u14DvojiZapisSmazano;

  /// No description provided for @u14DvojiZapisSmazaniSelhalo.
  ///
  /// In en, this message translates to:
  /// **'The manual entry could not be deleted — both stay, please check the history.'**
  String get u14DvojiZapisSmazaniSelhalo;

  /// No description provided for @u14DvojiZapisHistorie.
  ///
  /// In en, this message translates to:
  /// **'❔ Possibly the same dose entered manually and from the pen (within 30 min) — please check'**
  String get u14DvojiZapisHistorie;

  /// No description provided for @u14Hba1cNejnovejsi.
  ///
  /// In en, this message translates to:
  /// **'HbA1c — latest value'**
  String get u14Hba1cNejnovejsi;

  /// No description provided for @u14Hba1cZdrojKarta.
  ///
  /// In en, this message translates to:
  /// **'from the patient card'**
  String get u14Hba1cZdrojKarta;

  /// No description provided for @u14Hba1cZdrojProfil.
  ///
  /// In en, this message translates to:
  /// **'from the patient profile'**
  String get u14Hba1cZdrojProfil;

  /// No description provided for @u14Hba1cZadna.
  ///
  /// In en, this message translates to:
  /// **'— · No HbA1c value yet (neither in the patient card nor in the patient profile).'**
  String get u14Hba1cZadna;

  /// No description provided for @u14Hba1cProfilNedostupny.
  ///
  /// In en, this message translates to:
  /// **'HbA1c from the patient profile cannot be loaded right now — showing the patient card only.'**
  String get u14Hba1cProfilNedostupny;

  /// No description provided for @u14KontaktNenastaven.
  ///
  /// In en, this message translates to:
  /// **'Contact not set'**
  String get u14KontaktNenastaven;

  /// No description provided for @u14KontaktNelzeNacist.
  ///
  /// In en, this message translates to:
  /// **'The contact cannot be loaded right now (no connection to the server)'**
  String get u14KontaktNelzeNacist;

  /// No description provided for @u15RejectedGlucoseAck.
  ///
  /// In en, this message translates to:
  /// **'Got it'**
  String get u15RejectedGlucoseAck;

  /// No description provided for @u15RejectedGlucoseAckHint.
  ///
  /// In en, this message translates to:
  /// **'Hides ⚠ for these rejected glucose readings. The records stay on the phone; a new rejection will show again.'**
  String get u15RejectedGlucoseAckHint;

  /// No description provided for @u15ImportMultipleBlocks.
  ///
  /// In en, this message translates to:
  /// **'Paste only the AI\'s answer (without the whole conversation).'**
  String get u15ImportMultipleBlocks;

  /// No description provided for @f9DlazdiceNazev.
  ///
  /// In en, this message translates to:
  /// **'Donate data for research'**
  String get f9DlazdiceNazev;

  /// No description provided for @f9DlazdicePodtitul.
  ///
  /// In en, this message translates to:
  /// **'Voluntary, only with your consent'**
  String get f9DlazdicePodtitul;

  /// No description provided for @f9StavNadpis.
  ///
  /// In en, this message translates to:
  /// **'Data donation'**
  String get f9StavNadpis;

  /// No description provided for @f9StavZapnuto.
  ///
  /// In en, this message translates to:
  /// **'Donation is on'**
  String get f9StavZapnuto;

  /// No description provided for @f9StavVypnuto.
  ///
  /// In en, this message translates to:
  /// **'Donation is off'**
  String get f9StavVypnuto;

  /// No description provided for @f9StavNedostupne.
  ///
  /// In en, this message translates to:
  /// **'Donation is not available right now'**
  String get f9StavNedostupne;

  /// No description provided for @f9StavDuvod.
  ///
  /// In en, this message translates to:
  /// **'Why: {duvod}'**
  String f9StavDuvod(String duvod);

  /// No description provided for @f9ZkusitZnovu.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get f9ZkusitZnovu;

  /// No description provided for @f9TlacitkoZapnout.
  ///
  /// In en, this message translates to:
  /// **'Turn on donation'**
  String get f9TlacitkoZapnout;

  /// No description provided for @f9PauzaPrepinac.
  ///
  /// In en, this message translates to:
  /// **'Donation is running'**
  String get f9PauzaPrepinac;

  /// No description provided for @f9PauzaPopis.
  ///
  /// In en, this message translates to:
  /// **'Switching this off stops preparing and sending packages. Your consent and prepared packages stay.'**
  String get f9PauzaPopis;

  /// No description provided for @f9PosledniBalicek.
  ///
  /// In en, this message translates to:
  /// **'Last package: {datum}'**
  String f9PosledniBalicek(String datum);

  /// No description provided for @f9PosledniBalicekZadny.
  ///
  /// In en, this message translates to:
  /// **'No package has been created yet.'**
  String get f9PosledniBalicekZadny;

  /// No description provided for @f9DalsiBalicek.
  ///
  /// In en, this message translates to:
  /// **'Next package around {datum}'**
  String f9DalsiBalicek(String datum);

  /// No description provided for @f9DalsiBalicekNevime.
  ///
  /// In en, this message translates to:
  /// **'The server did not say when the next package will be made.'**
  String get f9DalsiBalicekNevime;

  /// No description provided for @f9KodVTelefonu.
  ///
  /// In en, this message translates to:
  /// **'Your withdrawal code is saved in the phone\'s secure storage.'**
  String get f9KodVTelefonu;

  /// No description provided for @f9BalickySeznamNadpis.
  ///
  /// In en, this message translates to:
  /// **'Prepared packages'**
  String get f9BalickySeznamNadpis;

  /// No description provided for @f9BalickyZadne.
  ///
  /// In en, this message translates to:
  /// **'No package is waiting on the server.'**
  String get f9BalickyZadne;

  /// No description provided for @f9VytvoritTed.
  ///
  /// In en, this message translates to:
  /// **'Create a package now'**
  String get f9VytvoritTed;

  /// No description provided for @f9VytvoritTedSpusteno.
  ///
  /// In en, this message translates to:
  /// **'The package is being prepared. When it is ready, it will appear in the list (refresh the page).'**
  String get f9VytvoritTedSpusteno;

  /// No description provided for @f9Obnovit.
  ///
  /// In en, this message translates to:
  /// **'Refresh'**
  String get f9Obnovit;

  /// No description provided for @f9BalicekStavBuilding.
  ///
  /// In en, this message translates to:
  /// **'Being prepared'**
  String get f9BalicekStavBuilding;

  /// No description provided for @f9BalicekStavReady.
  ///
  /// In en, this message translates to:
  /// **'Ready to share'**
  String get f9BalicekStavReady;

  /// No description provided for @f9BalicekStavFailed.
  ///
  /// In en, this message translates to:
  /// **'Failed'**
  String get f9BalicekStavFailed;

  /// No description provided for @f9BalicekStavDeleted.
  ///
  /// In en, this message translates to:
  /// **'Deleted'**
  String get f9BalicekStavDeleted;

  /// No description provided for @f9BalicekStavDeletedRevoked.
  ///
  /// In en, this message translates to:
  /// **'Deleted after withdrawal'**
  String get f9BalicekStavDeletedRevoked;

  /// No description provided for @f9BalicekStavNeznamy.
  ///
  /// In en, this message translates to:
  /// **'Unknown state: {stav}'**
  String f9BalicekStavNeznamy(String stav);

  /// No description provided for @f9BalicekDruhData.
  ///
  /// In en, this message translates to:
  /// **'Data package'**
  String get f9BalicekDruhData;

  /// No description provided for @f9BalicekDruhOdvolani.
  ///
  /// In en, this message translates to:
  /// **'Withdrawal message'**
  String get f9BalicekDruhOdvolani;

  /// No description provided for @f9BalicekVytvoren.
  ///
  /// In en, this message translates to:
  /// **'Created: {datum}'**
  String f9BalicekVytvoren(String datum);

  /// No description provided for @f9BalicekVelikost.
  ///
  /// In en, this message translates to:
  /// **'Size: {velikost}'**
  String f9BalicekVelikost(String velikost);

  /// No description provided for @f9BalicekObdobi.
  ///
  /// In en, this message translates to:
  /// **'Period (time-shifted for privacy): {zacatek} – {konec}'**
  String f9BalicekObdobi(String zacatek, String konec);

  /// No description provided for @f9BalicekStazen.
  ///
  /// In en, this message translates to:
  /// **'Downloaded: {datum}'**
  String f9BalicekStazen(String datum);

  /// No description provided for @f9BalicekSdilet.
  ///
  /// In en, this message translates to:
  /// **'Download and share'**
  String get f9BalicekSdilet;

  /// No description provided for @f9BalicekNahled.
  ///
  /// In en, this message translates to:
  /// **'Preview'**
  String get f9BalicekNahled;

  /// No description provided for @f9BalicekSmazat.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get f9BalicekSmazat;

  /// No description provided for @f9BalicekSmazatPotvrzeni.
  ///
  /// In en, this message translates to:
  /// **'Delete this package from the server? Your data in the app stays.'**
  String get f9BalicekSmazatPotvrzeni;

  /// No description provided for @f9Zrusit.
  ///
  /// In en, this message translates to:
  /// **'Cancel'**
  String get f9Zrusit;

  /// No description provided for @f9Zavrit.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get f9Zavrit;

  /// No description provided for @f9ChybaAkce.
  ///
  /// In en, this message translates to:
  /// **'It did not work: {duvod}'**
  String f9ChybaAkce(String duvod);

  /// No description provided for @f9ZmenitKategorie.
  ///
  /// In en, this message translates to:
  /// **'Change categories and interval'**
  String get f9ZmenitKategorie;

  /// No description provided for @f9UlozitNastaveni.
  ///
  /// In en, this message translates to:
  /// **'Save'**
  String get f9UlozitNastaveni;

  /// No description provided for @f9NastaveniUlozeno.
  ///
  /// In en, this message translates to:
  /// **'Donation settings saved.'**
  String get f9NastaveniUlozeno;

  /// No description provided for @f9OdvolatTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Withdraw donation'**
  String get f9OdvolatTlacitko;

  /// No description provided for @f9OdvolatDialogNadpis.
  ///
  /// In en, this message translates to:
  /// **'Withdraw donation?'**
  String get f9OdvolatDialogNadpis;

  /// No description provided for @f9OdvolatDialogText.
  ///
  /// In en, this message translates to:
  /// **'After withdrawal your consent is cancelled, no further package is created or sent and packages waiting on your server are deleted. The app prepares a withdrawal message for the recipient – send it to the drop box or share it as a file. Data already used in a finished model cannot be removed from it afterwards. Dose calculation and low and high glucose alerts do not change.'**
  String get f9OdvolatDialogText;

  /// No description provided for @f9OdvolatPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Withdraw'**
  String get f9OdvolatPotvrdit;

  /// No description provided for @f9OdvolanoHotovo.
  ///
  /// In en, this message translates to:
  /// **'Donation withdrawn. Packages deleted: {pocet}.'**
  String f9OdvolanoHotovo(int pocet);

  /// No description provided for @f9OdvolanoHotovoBezPoctu.
  ///
  /// In en, this message translates to:
  /// **'Donation withdrawn. The server did not say how many packages were deleted.'**
  String get f9OdvolanoHotovoBezPoctu;

  /// No description provided for @f9OdvolaniSdiletZpravu.
  ///
  /// In en, this message translates to:
  /// **'Share the withdrawal message'**
  String get f9OdvolaniSdiletZpravu;

  /// No description provided for @f9OdvolaniRucne.
  ///
  /// In en, this message translates to:
  /// **'The withdrawal message could not be prepared automatically. Please send these two items to the recipient yourself:'**
  String get f9OdvolaniRucne;

  /// No description provided for @f9OdvolaniDonorId.
  ///
  /// In en, this message translates to:
  /// **'Donor ID: {id}'**
  String f9OdvolaniDonorId(String id);

  /// No description provided for @f9OdvolaniKod.
  ///
  /// In en, this message translates to:
  /// **'Withdrawal code: {kod}'**
  String f9OdvolaniKod(String kod);

  /// No description provided for @f9ServerNezna.
  ///
  /// In en, this message translates to:
  /// **'Your server does not know data donation yet (it is an older version). The app keeps working with it normally.'**
  String get f9ServerNezna;

  /// No description provided for @f9NikdyNeodchazi.
  ///
  /// In en, this message translates to:
  /// **'Never included: names, e-mail, address, date of birth, notes, photos and serial numbers.'**
  String get f9NikdyNeodchazi;

  /// No description provided for @f9PrijemcePrepsan.
  ///
  /// In en, this message translates to:
  /// **'Warning: the recipient on your server has been overridden by the server configuration. The data would go to a DIFFERENT recipient than the one published by the GlucoBite project. Continue only if you know why.'**
  String get f9PrijemcePrepsan;

  /// No description provided for @f9DuvodOk.
  ///
  /// In en, this message translates to:
  /// **'Everything is fine.'**
  String get f9DuvodOk;

  /// No description provided for @f9DuvodServerDisabled.
  ///
  /// In en, this message translates to:
  /// **'Data donation is not turned on on this server. The server operator turns it on; until then nothing is collected or sent.'**
  String get f9DuvodServerDisabled;

  /// No description provided for @f9DuvodNoRecipients.
  ///
  /// In en, this message translates to:
  /// **'The server has no recipient to encrypt the package for. No package will be created.'**
  String get f9DuvodNoRecipients;

  /// No description provided for @f9DuvodRecipientsInvalid.
  ///
  /// In en, this message translates to:
  /// **'The recipient key on the server is invalid. For safety reasons no package will be created.'**
  String get f9DuvodRecipientsInvalid;

  /// No description provided for @f9DuvodEncryptionUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The server is missing the encryption library. Without encryption no package is created.'**
  String get f9DuvodEncryptionUnavailable;

  /// No description provided for @f9DuvodConsentMissing.
  ///
  /// In en, this message translates to:
  /// **'Your consent to data donation is missing.'**
  String get f9DuvodConsentMissing;

  /// No description provided for @f9DuvodUserDisabled.
  ///
  /// In en, this message translates to:
  /// **'You have paused donation.'**
  String get f9DuvodUserDisabled;

  /// No description provided for @f9DuvodRevoked.
  ///
  /// In en, this message translates to:
  /// **'You have withdrawn donation.'**
  String get f9DuvodRevoked;

  /// No description provided for @f9DuvodIdentitySecretUnreadable.
  ///
  /// In en, this message translates to:
  /// **'The server cannot read the secret key of your donation. For safety reasons no package is created – please contact the server administrator.'**
  String get f9DuvodIdentitySecretUnreadable;

  /// No description provided for @f9DuvodDiskLow.
  ///
  /// In en, this message translates to:
  /// **'The server is running out of disk space.'**
  String get f9DuvodDiskLow;

  /// No description provided for @f9DuvodOutboxUnwritable.
  ///
  /// In en, this message translates to:
  /// **'The server cannot write to the package folder.'**
  String get f9DuvodOutboxUnwritable;

  /// No description provided for @f9DuvodBuilding.
  ///
  /// In en, this message translates to:
  /// **'A package is being prepared right now.'**
  String get f9DuvodBuilding;

  /// No description provided for @f9DuvodTimeout.
  ///
  /// In en, this message translates to:
  /// **'Preparing the package took too long and was stopped.'**
  String get f9DuvodTimeout;

  /// No description provided for @f9DuvodTooLarge.
  ///
  /// In en, this message translates to:
  /// **'The package would be too large.'**
  String get f9DuvodTooLarge;

  /// No description provided for @f9DuvodRotace.
  ///
  /// In en, this message translates to:
  /// **'The package was deleted because too many were prepared (the oldest are deleted first).'**
  String get f9DuvodRotace;

  /// No description provided for @f9DuvodNevime.
  ///
  /// In en, this message translates to:
  /// **'We do not know why. The server gave no reason.'**
  String get f9DuvodNevime;

  /// No description provided for @f9DuvodSpojeni.
  ///
  /// In en, this message translates to:
  /// **'The server is unreachable. Check your connection and try again.'**
  String get f9DuvodSpojeni;

  /// No description provided for @f9DuvodNeznamy.
  ///
  /// In en, this message translates to:
  /// **'We do not know why (code {kod}).'**
  String f9DuvodNeznamy(String kod);

  /// No description provided for @f9KatGlucose.
  ///
  /// In en, this message translates to:
  /// **'Sensor glucose'**
  String get f9KatGlucose;

  /// No description provided for @f9KatInsulin.
  ///
  /// In en, this message translates to:
  /// **'Insulin doses'**
  String get f9KatInsulin;

  /// No description provided for @f9KatCarbs.
  ///
  /// In en, this message translates to:
  /// **'Meals: carbohydrates and meal names'**
  String get f9KatCarbs;

  /// No description provided for @f9KatMacros.
  ///
  /// In en, this message translates to:
  /// **'Fat, protein, fibre and energy'**
  String get f9KatMacros;

  /// No description provided for @f9KatRescue.
  ///
  /// In en, this message translates to:
  /// **'Rescue carbohydrates'**
  String get f9KatRescue;

  /// No description provided for @f9KatProfile.
  ///
  /// In en, this message translates to:
  /// **'Treatment settings (carb ratio, sensitivity, targets)'**
  String get f9KatProfile;

  /// No description provided for @f9KatSensors.
  ///
  /// In en, this message translates to:
  /// **'Sensor changes'**
  String get f9KatSensors;

  /// No description provided for @f9KatBolusSuggestions.
  ///
  /// In en, this message translates to:
  /// **'Dose suggestions and what you did with them'**
  String get f9KatBolusSuggestions;

  /// No description provided for @f9KatIob.
  ///
  /// In en, this message translates to:
  /// **'Insulin on board (stored values)'**
  String get f9KatIob;

  /// No description provided for @f9KatAlerts.
  ///
  /// In en, this message translates to:
  /// **'Alerts and their outcome'**
  String get f9KatAlerts;

  /// No description provided for @f9KatGarmin.
  ///
  /// In en, this message translates to:
  /// **'Garmin (activities and daily data)'**
  String get f9KatGarmin;

  /// No description provided for @f9KatOura.
  ///
  /// In en, this message translates to:
  /// **'Oura (sleep, readiness, heart rate)'**
  String get f9KatOura;

  /// No description provided for @f9KatHealthConnect.
  ///
  /// In en, this message translates to:
  /// **'Health Connect (daily data, heart rate)'**
  String get f9KatHealthConnect;

  /// No description provided for @f9KatBody.
  ///
  /// In en, this message translates to:
  /// **'Body: height rounded to 5 cm, weight to whole kg, HbA1c'**
  String get f9KatBody;

  /// No description provided for @f9KatNeznama.
  ///
  /// In en, this message translates to:
  /// **'Category {klic}'**
  String f9KatNeznama(String klic);

  /// No description provided for @f9RizikoNizke.
  ///
  /// In en, this message translates to:
  /// **'low risk'**
  String get f9RizikoNizke;

  /// No description provided for @f9RizikoStredni.
  ///
  /// In en, this message translates to:
  /// **'medium risk'**
  String get f9RizikoStredni;

  /// No description provided for @f9RizikoVysoke.
  ///
  /// In en, this message translates to:
  /// **'higher risk of identification'**
  String get f9RizikoVysoke;

  /// No description provided for @f9RizikoNezname.
  ///
  /// In en, this message translates to:
  /// **'risk not stated'**
  String get f9RizikoNezname;

  /// No description provided for @f9PruvodceNadpis.
  ///
  /// In en, this message translates to:
  /// **'Donate data'**
  String get f9PruvodceNadpis;

  /// No description provided for @f9KrokZ.
  ///
  /// In en, this message translates to:
  /// **'Step {krok} of {celkem}'**
  String f9KrokZ(int krok, int celkem);

  /// No description provided for @f9Pokracovat.
  ///
  /// In en, this message translates to:
  /// **'Continue'**
  String get f9Pokracovat;

  /// No description provided for @f9Zpet.
  ///
  /// In en, this message translates to:
  /// **'Back'**
  String get f9Zpet;

  /// No description provided for @f9UcelNadpis.
  ///
  /// In en, this message translates to:
  /// **'Why and to whom'**
  String get f9UcelNadpis;

  /// No description provided for @f9UcelText.
  ///
  /// In en, this message translates to:
  /// **'You can voluntarily donate your data to research led by the author of the GlucoBite project. It helps improve the app and understand diabetes better. Your server prepares an encrypted package and you see its preview. If a drop box is set up on the server, once you switch donation on a package is sent automatically once a day; otherwise you can download and share it yourself. You can switch it off at any time.'**
  String get f9UcelText;

  /// No description provided for @f9UcelPseudonym.
  ///
  /// In en, this message translates to:
  /// **'The data are pseudonymised, not anonymous: your glucose curve is unique and together with other information it can lead to your identification. These are health data.'**
  String get f9UcelPseudonym;

  /// No description provided for @f9UcelBezDarovani.
  ///
  /// In en, this message translates to:
  /// **'If you do not donate, you lose nothing. Dose calculation and low and high glucose alerts do not change.'**
  String get f9UcelBezDarovani;

  /// No description provided for @f9UcelPrijemciNadpis.
  ///
  /// In en, this message translates to:
  /// **'Recipient (key fingerprint):'**
  String get f9UcelPrijemciNadpis;

  /// No description provided for @f9UcelPrijemce.
  ///
  /// In en, this message translates to:
  /// **'{label}: {otisk}'**
  String f9UcelPrijemce(String label, String otisk);

  /// No description provided for @f9UcelZadnyPrijemce.
  ///
  /// In en, this message translates to:
  /// **'The server has no recipient yet.'**
  String get f9UcelZadnyPrijemce;

  /// No description provided for @f9UcelOtiskPorovnejte.
  ///
  /// In en, this message translates to:
  /// **'You can compare the fingerprint with the one published on the GlucoBite website.'**
  String get f9UcelOtiskPorovnejte;

  /// No description provided for @f9KategorieNadpis.
  ///
  /// In en, this message translates to:
  /// **'What to donate'**
  String get f9KategorieNadpis;

  /// No description provided for @f9KategorieUvod.
  ///
  /// In en, this message translates to:
  /// **'Choose what the package may contain. Optional categories stay off until you switch them on yourself.'**
  String get f9KategorieUvod;

  /// No description provided for @f9KategorieZadnaData.
  ///
  /// In en, this message translates to:
  /// **'no data yet'**
  String get f9KategorieZadnaData;

  /// No description provided for @f9KategorieAsponJedna.
  ///
  /// In en, this message translates to:
  /// **'Switch on at least one category.'**
  String get f9KategorieAsponJedna;

  /// No description provided for @f9IntervalNadpis.
  ///
  /// In en, this message translates to:
  /// **'How often'**
  String get f9IntervalNadpis;

  /// No description provided for @f9IntervalUvod.
  ///
  /// In en, this message translates to:
  /// **'Each package only contains data that is new since the last one.'**
  String get f9IntervalUvod;

  /// No description provided for @f9IntervalDenne.
  ///
  /// In en, this message translates to:
  /// **'Daily'**
  String get f9IntervalDenne;

  /// No description provided for @f9IntervalTydne.
  ///
  /// In en, this message translates to:
  /// **'Weekly'**
  String get f9IntervalTydne;

  /// No description provided for @f9IntervalMesicne.
  ///
  /// In en, this message translates to:
  /// **'Monthly'**
  String get f9IntervalMesicne;

  /// No description provided for @f9IntervalDni.
  ///
  /// In en, this message translates to:
  /// **'Every {pocet} days'**
  String f9IntervalDni(int pocet);

  /// No description provided for @f9NahledNadpis.
  ///
  /// In en, this message translates to:
  /// **'Preview'**
  String get f9NahledNadpis;

  /// No description provided for @f9NahledUvod.
  ///
  /// In en, this message translates to:
  /// **'This is what a package would look like with your choice. Counts cover the whole period, the content sample is from the last 24 hours.'**
  String get f9NahledUvod;

  /// No description provided for @f9NahledPripravuji.
  ///
  /// In en, this message translates to:
  /// **'Preparing the preview…'**
  String get f9NahledPripravuji;

  /// No description provided for @f9NahledChyba.
  ///
  /// In en, this message translates to:
  /// **'The preview could not be prepared: {duvod}'**
  String f9NahledChyba(String duvod);

  /// No description provided for @f9NahledPocet.
  ///
  /// In en, this message translates to:
  /// **'{soubor}: {pocet}'**
  String f9NahledPocet(String soubor, int pocet);

  /// No description provided for @f9NahledObdobi.
  ///
  /// In en, this message translates to:
  /// **'Period (shifted): {zacatek} – {konec}'**
  String f9NahledObdobi(String zacatek, String konec);

  /// No description provided for @f9NahledOdstraneno.
  ///
  /// In en, this message translates to:
  /// **'Removed from the package:'**
  String get f9NahledOdstraneno;

  /// No description provided for @f9NahledText.
  ///
  /// In en, this message translates to:
  /// **'Exact content of the sample'**
  String get f9NahledText;

  /// No description provided for @f9NahledPrazdny.
  ///
  /// In en, this message translates to:
  /// **'The server returned no counts.'**
  String get f9NahledPrazdny;

  /// No description provided for @f9SouhlasNadpis.
  ///
  /// In en, this message translates to:
  /// **'Consent'**
  String get f9SouhlasNadpis;

  /// No description provided for @f9SouhlasChybiText.
  ///
  /// In en, this message translates to:
  /// **'The wording of this consent could not be loaded from the server. Donation cannot be turned on without it.'**
  String get f9SouhlasChybiText;

  /// No description provided for @f9SouhlasCheckSouhlas.
  ///
  /// In en, this message translates to:
  /// **'I agree to the text above.'**
  String get f9SouhlasCheckSouhlas;

  /// No description provided for @f9SouhlasCheckDospely.
  ///
  /// In en, this message translates to:
  /// **'I am 18 or older and I donate only my own data.'**
  String get f9SouhlasCheckDospely;

  /// No description provided for @f9SouhlasZapnout.
  ///
  /// In en, this message translates to:
  /// **'I agree, turn on donation'**
  String get f9SouhlasZapnout;

  /// No description provided for @f9SouhlasChyba.
  ///
  /// In en, this message translates to:
  /// **'Donation could not be turned on: {duvod}'**
  String f9SouhlasChyba(String duvod);

  /// No description provided for @f9KodNadpis.
  ///
  /// In en, this message translates to:
  /// **'Withdrawal code'**
  String get f9KodNadpis;

  /// No description provided for @f9KodUvod.
  ///
  /// In en, this message translates to:
  /// **'The code lets the recipient know that it is really you who withdraws the donation. The server will not show it again.'**
  String get f9KodUvod;

  /// No description provided for @f9KodServerZna.
  ///
  /// In en, this message translates to:
  /// **'Your server knows the code too and adds it itself when you withdraw. If you lose the server, only the copy in the phone and any copy you keep elsewhere remain.'**
  String get f9KodServerZna;

  /// No description provided for @f9KodKopirovat.
  ///
  /// In en, this message translates to:
  /// **'Copy'**
  String get f9KodKopirovat;

  /// No description provided for @f9KodZkopirovan.
  ///
  /// In en, this message translates to:
  /// **'Code copied.'**
  String get f9KodZkopirovan;

  /// No description provided for @f9KodSdilet.
  ///
  /// In en, this message translates to:
  /// **'Share'**
  String get f9KodSdilet;

  /// No description provided for @f9KodUlozit.
  ///
  /// In en, this message translates to:
  /// **'Save to phone'**
  String get f9KodUlozit;

  /// No description provided for @f9KodUlozen.
  ///
  /// In en, this message translates to:
  /// **'The code is saved in the phone\'s secure storage.'**
  String get f9KodUlozen;

  /// No description provided for @f9KodUlozitChyba.
  ///
  /// In en, this message translates to:
  /// **'The code could not be saved to the phone. Please copy it.'**
  String get f9KodUlozitChyba;

  /// No description provided for @f9KodUzUkazan.
  ///
  /// In en, this message translates to:
  /// **'The server already showed you the withdrawal code earlier. It is not shown again.'**
  String get f9KodUzUkazan;

  /// No description provided for @f9KodChybi.
  ///
  /// In en, this message translates to:
  /// **'The server did not send the withdrawal code and gave no reason. It adds it itself when you withdraw.'**
  String get f9KodChybi;

  /// No description provided for @f9KodOdejitNadpis.
  ///
  /// In en, this message translates to:
  /// **'Leave without saving the code?'**
  String get f9KodOdejitNadpis;

  /// No description provided for @f9KodOdejitText.
  ///
  /// In en, this message translates to:
  /// **'You will not see the code again.'**
  String get f9KodOdejitText;

  /// No description provided for @f9KodOdejit.
  ///
  /// In en, this message translates to:
  /// **'Leave'**
  String get f9KodOdejit;

  /// No description provided for @f9KodSdiletPredmet.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite – data donation withdrawal code'**
  String get f9KodSdiletPredmet;

  /// No description provided for @f9HotovoNadpis.
  ///
  /// In en, this message translates to:
  /// **'Done'**
  String get f9HotovoNadpis;

  /// No description provided for @f9HotovoText.
  ///
  /// In en, this message translates to:
  /// **'Donation is on. If a drop box is set up on the server, a package is sent automatically once a day. You will find the packages in Menu → Donate data for research.'**
  String get f9HotovoText;

  /// No description provided for @f9HotovoVytvorit.
  ///
  /// In en, this message translates to:
  /// **'Create a package right away'**
  String get f9HotovoVytvorit;

  /// No description provided for @f9NazvyJidel.
  ///
  /// In en, this message translates to:
  /// **'The package also contains meal names (for example “chicken schnitzel with potatoes”) – they help to understand what you ate. Notes you write never leave.'**
  String get f9NazvyJidel;

  /// No description provided for @f9KategoriePovinna.
  ///
  /// In en, this message translates to:
  /// **'required'**
  String get f9KategoriePovinna;

  /// No description provided for @f9KategorieJadroVysvetleni.
  ///
  /// In en, this message translates to:
  /// **'The core (sensor glucose, insulin doses, meals, rescue carbs, therapy settings and sensor changes) is part of every donation and cannot be switched off – without it the data would be useless for research. It also includes an age band (5 years, set once when you switch donation on), a diabetes duration band and sex, if filled in your profile. Your date of birth is not sent. If you do not want to donate the core, do not switch donation on.'**
  String get f9KategorieJadroVysvetleni;

  /// No description provided for @f9KodZobrazit.
  ///
  /// In en, this message translates to:
  /// **'Show the withdrawal code'**
  String get f9KodZobrazit;

  /// No description provided for @f9KodNacistChyba.
  ///
  /// In en, this message translates to:
  /// **'The code could not be read from the phone.'**
  String get f9KodNacistChyba;

  /// No description provided for @f9SchrankaOdeslat.
  ///
  /// In en, this message translates to:
  /// **'Send now'**
  String get f9SchrankaOdeslat;

  /// No description provided for @f9SchrankaDialogNadpis.
  ///
  /// In en, this message translates to:
  /// **'Send the package now?'**
  String get f9SchrankaDialogNadpis;

  /// No description provided for @f9SchrankaDialogText.
  ///
  /// In en, this message translates to:
  /// **'This package is sent to the research drop box right away – it does not wait for the automatic daily sending. Its content is encrypted – the drop box cannot read it; only the recipient with the key can open it. Once sent, it can only be taken back by withdrawing the donation.'**
  String get f9SchrankaDialogText;

  /// No description provided for @f9SchrankaDialogPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Send'**
  String get f9SchrankaDialogPotvrdit;

  /// No description provided for @f9SchrankaOdeslano.
  ///
  /// In en, this message translates to:
  /// **'Sent to the drop box.'**
  String get f9SchrankaOdeslano;

  /// No description provided for @f9SchrankaUzOdeslano.
  ///
  /// In en, this message translates to:
  /// **'The package was already sent to the drop box earlier.'**
  String get f9SchrankaUzOdeslano;

  /// No description provided for @f9BalicekOdeslan.
  ///
  /// In en, this message translates to:
  /// **'Sent to the drop box: {datum}'**
  String f9BalicekOdeslan(String datum);

  /// No description provided for @f9BalicekOdeslaniChyba.
  ///
  /// In en, this message translates to:
  /// **'The last sending attempt failed: {duvod}'**
  String f9BalicekOdeslaniChyba(String duvod);

  /// No description provided for @f9SchrankaNenastavena.
  ///
  /// In en, this message translates to:
  /// **'The drop box is not set up on the server – for now packages can only be downloaded and shared manually.'**
  String get f9SchrankaNenastavena;

  /// No description provided for @f9SchrankaServerNeumi.
  ///
  /// In en, this message translates to:
  /// **'This server cannot send to the drop box yet (older version). Packages can be downloaded and shared manually.'**
  String get f9SchrankaServerNeumi;

  /// No description provided for @f9OdvolaniOdeslatDoSchranky.
  ///
  /// In en, this message translates to:
  /// **'Send withdrawal to the drop box'**
  String get f9OdvolaniOdeslatDoSchranky;

  /// No description provided for @f9OdvolaniOdeslano.
  ///
  /// In en, this message translates to:
  /// **'Withdrawal sent to the drop box. Keep your code – you may need it to check deletion.'**
  String get f9OdvolaniOdeslano;

  /// No description provided for @f9OdvolaniOdeslaniChyba.
  ///
  /// In en, this message translates to:
  /// **'The withdrawal could not be sent: {duvod} You can share it as a file or send it manually (donor ID and code).'**
  String f9OdvolaniOdeslaniChyba(String duvod);

  /// No description provided for @f9DuvodDropboxNotConfigured.
  ///
  /// In en, this message translates to:
  /// **'The drop box is not set up on the server.'**
  String get f9DuvodDropboxNotConfigured;

  /// No description provided for @f9DuvodDonationDisabled.
  ///
  /// In en, this message translates to:
  /// **'Donation is switched off on the server; nothing is sent.'**
  String get f9DuvodDonationDisabled;

  /// No description provided for @f9DuvodPackageNotReady.
  ///
  /// In en, this message translates to:
  /// **'The package is not ready yet (or it was deleted).'**
  String get f9DuvodPackageNotReady;

  /// No description provided for @f9DuvodPackageTooLarge.
  ///
  /// In en, this message translates to:
  /// **'The package is too large for the drop box.'**
  String get f9DuvodPackageTooLarge;

  /// No description provided for @f9DuvodDropboxUnreachable.
  ///
  /// In en, this message translates to:
  /// **'The drop box is not responding. Try later or share the package manually.'**
  String get f9DuvodDropboxUnreachable;

  /// No description provided for @f9DuvodDropboxRejected.
  ///
  /// In en, this message translates to:
  /// **'The drop box rejected the package. Try later or share it manually.'**
  String get f9DuvodDropboxRejected;

  /// No description provided for @f9DokumentyTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Donation documents'**
  String get f9DokumentyTlacitko;

  /// No description provided for @f9DokumentyVerze.
  ///
  /// In en, this message translates to:
  /// **'Documents version: {verze}'**
  String f9DokumentyVerze(String verze);

  /// No description provided for @f9DokumentyPrazdne.
  ///
  /// In en, this message translates to:
  /// **'The server sent no documents.'**
  String get f9DokumentyPrazdne;

  /// No description provided for @f9DokumentyChyba.
  ///
  /// In en, this message translates to:
  /// **'Documents could not be loaded: {duvod}'**
  String f9DokumentyChyba(String duvod);

  /// No description provided for @f9DokumentyServerNeumi.
  ///
  /// In en, this message translates to:
  /// **'Your server cannot show the donation documents yet (older version).'**
  String get f9DokumentyServerNeumi;

  /// No description provided for @f9VymazNadpis.
  ///
  /// In en, this message translates to:
  /// **'You donated data for research'**
  String get f9VymazNadpis;

  /// No description provided for @f9VymazText.
  ///
  /// In en, this message translates to:
  /// **'Deleting your account does not delete data the research controller already received – it is deleted only after a withdrawal. Send them a withdrawal before deleting your account?'**
  String get f9VymazText;

  /// No description provided for @f9VymazSdiletSoubor.
  ///
  /// In en, this message translates to:
  /// **'Share the withdrawal file'**
  String get f9VymazSdiletSoubor;

  /// No description provided for @f9VymazPokracovatBez.
  ///
  /// In en, this message translates to:
  /// **'Continue without withdrawal'**
  String get f9VymazPokracovatBez;

  /// No description provided for @f9VymazPokracovatBezPozn.
  ///
  /// In en, this message translates to:
  /// **'The code is deleted with your account. Later withdrawal is only possible with a code you saved elsewhere.'**
  String get f9VymazPokracovatBezPozn;

  /// No description provided for @f9SchrankaAutomaticky.
  ///
  /// In en, this message translates to:
  /// **'A package is sent automatically once a day to the drop box. You can switch it off at any time with the switch below.'**
  String get f9SchrankaAutomaticky;

  /// No description provided for @f9PosledniOdeslani.
  ///
  /// In en, this message translates to:
  /// **'Last sent: {datum}'**
  String f9PosledniOdeslani(String datum);

  /// No description provided for @f9ZatimNeodeslano.
  ///
  /// In en, this message translates to:
  /// **'Nothing sent yet.'**
  String get f9ZatimNeodeslano;

  /// No description provided for @f9VolitelneNadpis.
  ///
  /// In en, this message translates to:
  /// **'Optional: contact and household'**
  String get f9VolitelneNadpis;

  /// No description provided for @f9KontaktVolba.
  ///
  /// In en, this message translates to:
  /// **'Attach my email so you can contact me (e.g. about a questionnaire or research results)'**
  String get f9KontaktVolba;

  /// No description provided for @f9KontaktVarovani.
  ///
  /// In en, this message translates to:
  /// **'With an email the packages are no longer pseudonymous – the controller will know who you are. Optional, off by default. If you switch it off, the email is deleted on the server.'**
  String get f9KontaktVarovani;

  /// No description provided for @f9KontaktEmail.
  ///
  /// In en, this message translates to:
  /// **'Email'**
  String get f9KontaktEmail;

  /// No description provided for @f9KontaktEmailChyba.
  ///
  /// In en, this message translates to:
  /// **'Enter a valid email.'**
  String get f9KontaktEmailChyba;

  /// No description provided for @f9DomacnostVolba.
  ///
  /// In en, this message translates to:
  /// **'Mark that we are one household (no names)'**
  String get f9DomacnostVolba;

  /// No description provided for @f9DomacnostPopis.
  ///
  /// In en, this message translates to:
  /// **'Packages of family members on this server will carry a shared random number. Optional, off by default.'**
  String get f9DomacnostPopis;

  /// No description provided for @f9KontaktStav.
  ///
  /// In en, this message translates to:
  /// **'Contact email attached: {email}'**
  String f9KontaktStav(String email);

  /// No description provided for @f9DomacnostStav.
  ///
  /// In en, this message translates to:
  /// **'Marked as one household.'**
  String get f9DomacnostStav;

  /// No description provided for @f9VolbyNeulozeny.
  ///
  /// In en, this message translates to:
  /// **'The contact and household options could not be saved: {duvod} Donation is on; you can change the options later.'**
  String f9VolbyNeulozeny(String duvod);

  /// No description provided for @f9KatCycle.
  ///
  /// In en, this message translates to:
  /// **'Pregnancy and menstrual cycle'**
  String get f9KatCycle;

  /// No description provided for @f9NahledZakladniUdaje.
  ///
  /// In en, this message translates to:
  /// **'Basic details are also sent: an age band (5 years, set once when you switch donation on), a diabetes duration band and sex from your profile (if not filled in, “not stated” is sent). Your date of birth is not sent.'**
  String get f9NahledZakladniUdaje;

  /// No description provided for @f9IntervalDenneInfo.
  ///
  /// In en, this message translates to:
  /// **'A package is prepared and (if a drop box is set up) sent automatically once a day. It always contains only new data since the last one.'**
  String get f9IntervalDenneInfo;

  /// No description provided for @f9DuvodNotRevoked.
  ///
  /// In en, this message translates to:
  /// **'The donation has not been withdrawn yet – the withdrawal message cannot be sent.'**
  String get f9DuvodNotRevoked;

  /// No description provided for @f9DuvodNoIdentity.
  ///
  /// In en, this message translates to:
  /// **'The server has no donor identity for you (donation was probably never switched on).'**
  String get f9DuvodNoIdentity;

  /// No description provided for @f9DuvodDocumentsUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The donation documents are not available on the server right now.'**
  String get f9DuvodDocumentsUnavailable;

  /// No description provided for @f9DuvodCycleDataNotCollected.
  ///
  /// In en, this message translates to:
  /// **'The app does not collect menstrual cycle data yet – the category only carries the pregnancy status from your profile.'**
  String get f9DuvodCycleDataNotCollected;

  /// No description provided for @f9BalicekStavSent.
  ///
  /// In en, this message translates to:
  /// **'Sent to the drop box'**
  String get f9BalicekStavSent;

  /// No description provided for @f9OdvolaniDropy.
  ///
  /// In en, this message translates to:
  /// **'In the drop box: waiting packages deleted {smazano}, already collected or not found {nenalezeno}, could not delete {chyba}.'**
  String f9OdvolaniDropy(String smazano, String nenalezeno, String chyba);

  /// No description provided for @f9ProfilPohlavi.
  ///
  /// In en, this message translates to:
  /// **'Sex'**
  String get f9ProfilPohlavi;

  /// No description provided for @f9ProfilNeuvedeno.
  ///
  /// In en, this message translates to:
  /// **'Not stated'**
  String get f9ProfilNeuvedeno;

  /// No description provided for @f9ProfilPohlaviZena.
  ///
  /// In en, this message translates to:
  /// **'Female'**
  String get f9ProfilPohlaviZena;

  /// No description provided for @f9ProfilPohlaviMuz.
  ///
  /// In en, this message translates to:
  /// **'Male'**
  String get f9ProfilPohlaviMuz;

  /// No description provided for @f9ProfilPohlaviJine.
  ///
  /// In en, this message translates to:
  /// **'Other'**
  String get f9ProfilPohlaviJine;

  /// No description provided for @f9ProfilNechciUvest.
  ///
  /// In en, this message translates to:
  /// **'Prefer not to say'**
  String get f9ProfilNechciUvest;

  /// No description provided for @f9ProfilTehotenstvi.
  ///
  /// In en, this message translates to:
  /// **'Pregnancy'**
  String get f9ProfilTehotenstvi;

  /// No description provided for @f9ProfilTehotenstviAno.
  ///
  /// In en, this message translates to:
  /// **'Yes, currently pregnant'**
  String get f9ProfilTehotenstviAno;

  /// No description provided for @f9ProfilTehotenstviNe.
  ///
  /// In en, this message translates to:
  /// **'No'**
  String get f9ProfilTehotenstviNe;

  /// No description provided for @f9ProfilVysvetleni.
  ///
  /// In en, this message translates to:
  /// **'Optional. Used only for donating data to research. It has no effect on dose calculation or alerts.'**
  String get f9ProfilVysvetleni;

  /// No description provided for @f9CyklusSouhlasNadpis.
  ///
  /// In en, this message translates to:
  /// **'Consent: pregnancy and menstrual cycle'**
  String get f9CyklusSouhlasNadpis;

  /// No description provided for @f9CyklusSouhlasCheck.
  ///
  /// In en, this message translates to:
  /// **'I agree to donate pregnancy and menstrual cycle data as described above.'**
  String get f9CyklusSouhlasCheck;

  /// No description provided for @f9CyklusSouhlasPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Agree and switch on'**
  String get f9CyklusSouhlasPotvrdit;

  /// No description provided for @f9CyklusSouhlasChybi.
  ///
  /// In en, this message translates to:
  /// **'The consent text could not be loaded – the category cannot be switched on.'**
  String get f9CyklusSouhlasChybi;

  /// No description provided for @f9DuvodCycleConsentMissing.
  ///
  /// In en, this message translates to:
  /// **'The separate consent for donating pregnancy and cycle data is missing.'**
  String get f9DuvodCycleConsentMissing;

  /// No description provided for @wizardV2CgmSyaiSub.
  ///
  /// In en, this message translates to:
  /// **'Readings from the official Syai app on this phone'**
  String get wizardV2CgmSyaiSub;

  /// No description provided for @wizardV2CgmSyaiHow.
  ///
  /// In en, this message translates to:
  /// **'Syai readings come straight from the official Syai app on this phone (no internet, no login). Confirm that you use it and turn on sharing in it as described below.'**
  String get wizardV2CgmSyaiHow;

  /// No description provided for @sensorSyaiTitle.
  ///
  /// In en, this message translates to:
  /// **'Syai'**
  String get sensorSyaiTitle;

  /// No description provided for @sensorSyaiIntro.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite takes glucose readings from the official Syai app, which talks to the sensor over Bluetooth. Readings are shown, checked by alarms, sent to the server and shown on the watch just like Libre or Dexcom.'**
  String get sensorSyaiIntro;

  /// No description provided for @sensorSyaiPotvrzeni.
  ///
  /// In en, this message translates to:
  /// **'I use Syai sensors, I have the official Syai app installed and the sensor is connected to it (Bluetooth)'**
  String get sensorSyaiPotvrzeni;

  /// No description provided for @sensorSyaiNavodTitle.
  ///
  /// In en, this message translates to:
  /// **'How to turn on sharing in the Syai app'**
  String get sensorSyaiNavodTitle;

  /// No description provided for @sensorSyaiNavodKroky.
  ///
  /// In en, this message translates to:
  /// **'1. In the Syai app: Profile → Syai Health Ecosystem → Health Connect → connect and allow writing glucose.\n2. Come back here, turn Syai on and tap “Allow reading from Health Connect” (glucose and background reading).\n3. GlucoBite picks up the readings by itself; the first one should arrive within 5 minutes.\n\nTip: allow an exception from battery optimisation for both apps (Syai and GlucoBite).'**
  String get sensorSyaiNavodKroky;

  /// No description provided for @sensorSyaiZapnout.
  ///
  /// In en, this message translates to:
  /// **'Turn on Syai'**
  String get sensorSyaiZapnout;

  /// No description provided for @sensorSyaiVypnout.
  ///
  /// In en, this message translates to:
  /// **'Turn off Syai'**
  String get sensorSyaiVypnout;

  /// No description provided for @sensorSyaiVypnoutInfo.
  ///
  /// In en, this message translates to:
  /// **'Turning it off only stops receiving Syai readings. Alarms from other sensors (Libre, Dexcom) keep working unchanged.'**
  String get sensorSyaiVypnoutInfo;

  /// No description provided for @sensorSyaiPotvrzeniChybi.
  ///
  /// In en, this message translates to:
  /// **'Please tick the confirmation above first.'**
  String get sensorSyaiPotvrzeniChybi;

  /// No description provided for @sensorSyaiChybaZapnuti.
  ///
  /// In en, this message translates to:
  /// **'Could not turn on Syai: {duvod}'**
  String sensorSyaiChybaZapnuti(String duvod);

  /// No description provided for @sensorSyaiStavVypnuto.
  ///
  /// In en, this message translates to:
  /// **'Off'**
  String get sensorSyaiStavVypnuto;

  /// No description provided for @sensorSyaiStavCekam.
  ///
  /// In en, this message translates to:
  /// **'Waiting for the first reading…'**
  String get sensorSyaiStavCekam;

  /// No description provided for @sensorSyaiStavPripojeno.
  ///
  /// In en, this message translates to:
  /// **'Syai connected ✅'**
  String get sensorSyaiStavPripojeno;

  /// No description provided for @sensorSyaiStavNicNeprislo.
  ///
  /// In en, this message translates to:
  /// **'No reading has arrived yet'**
  String get sensorSyaiStavNicNeprislo;

  /// No description provided for @sensorSyaiStavMlci.
  ///
  /// In en, this message translates to:
  /// **'Syai is not sending data (for more than 15 minutes)'**
  String get sensorSyaiStavMlci;

  /// No description provided for @sensorSyaiCoZkontrolovat.
  ///
  /// In en, this message translates to:
  /// **'Please check: the Syai app is running, the sensor is connected to it (Bluetooth), sharing is on (guide below) and both apps are exempt from battery optimisation. Until readings arrive, GlucoBite cannot check alarms from them.'**
  String get sensorSyaiCoZkontrolovat;

  /// No description provided for @sensorSyaiPosledniHodnota.
  ///
  /// In en, this message translates to:
  /// **'Last reading: {hodnota} ({cas})'**
  String sensorSyaiPosledniHodnota(String hodnota, String cas);

  /// No description provided for @sensorSyaiZadnaHodnota.
  ///
  /// In en, this message translates to:
  /// **'There is no Syai reading on this phone yet.'**
  String get sensorSyaiZadnaHodnota;

  /// No description provided for @sensorSyaiOtisk.
  ///
  /// In en, this message translates to:
  /// **'Syai app signature fingerprint: {otisk}'**
  String sensorSyaiOtisk(String otisk);

  /// No description provided for @sensorSyaiOtiskNeznamy.
  ///
  /// In en, this message translates to:
  /// **'The Syai app signature fingerprint will be saved with the first received reading.'**
  String get sensorSyaiOtiskNeznamy;

  /// No description provided for @sensorSyaiVarovani.
  ///
  /// In en, this message translates to:
  /// **'It looks like the CGM readings may not be coming entirely from the Syai app — please check. Readings are still shown and checked by alarms.'**
  String get sensorSyaiVarovani;

  /// No description provided for @sensorSyaiJenAndroid.
  ///
  /// In en, this message translates to:
  /// **'Receiving Syai readings currently works on Android only.'**
  String get sensorSyaiJenAndroid;

  /// No description provided for @vsServerLabel.
  ///
  /// In en, this message translates to:
  /// **'Server'**
  String get vsServerLabel;

  /// No description provided for @vsServerHint.
  ///
  /// In en, this message translates to:
  /// **'https://your-server-address'**
  String get vsServerHint;

  /// No description provided for @vsServerNapoveda.
  ///
  /// In en, this message translates to:
  /// **'Type your server address and tap “Verify and save”. Only then log in or create an account.'**
  String get vsServerNapoveda;

  /// No description provided for @vsServerNeznamy.
  ///
  /// In en, this message translates to:
  /// **'The app does not know which server it belongs to — enter the address of your GlucoBite server.'**
  String get vsServerNeznamy;

  /// No description provided for @vsServerZmenit.
  ///
  /// In en, this message translates to:
  /// **'Change server'**
  String get vsServerZmenit;

  /// No description provided for @vsServerUlozit.
  ///
  /// In en, this message translates to:
  /// **'Verify and save'**
  String get vsServerUlozit;

  /// No description provided for @vsServerNeplatna.
  ///
  /// In en, this message translates to:
  /// **'This is not a valid server address (https://…, no path and no trailing slash).'**
  String get vsServerNeplatna;

  /// No description provided for @vsServerNepovolena.
  ///
  /// In en, this message translates to:
  /// **'The app may only connect to an https:// server.'**
  String get vsServerNepovolena;

  /// No description provided for @vsServerNeniGlucoBite.
  ///
  /// In en, this message translates to:
  /// **'No GlucoBite server is running at this address.'**
  String get vsServerNeniGlucoBite;

  /// No description provided for @vsServerNedostupny.
  ///
  /// In en, this message translates to:
  /// **'The server is not responding — check the address and your internet connection.'**
  String get vsServerNedostupny;

  /// No description provided for @vsServerUlozeno.
  ///
  /// In en, this message translates to:
  /// **'Server saved ✅'**
  String get vsServerUlozeno;

  /// No description provided for @vsNeodeslaneServer.
  ///
  /// In en, this message translates to:
  /// **'The server cannot be changed now: the phone holds unsent records ({popis}) for server {server}. Sign in to it and send them — or discard them deliberately.'**
  String vsNeodeslaneServer(String popis, String server);

  /// No description provided for @vsNeodeslaneUcet.
  ///
  /// In en, this message translates to:
  /// **'You cannot sign in with this account now: the phone holds unsent records of the previous account ({popis}) on server {server}. Sign in with that account first and send them — or discard them deliberately.'**
  String vsNeodeslaneUcet(String popis, String server);

  /// No description provided for @vsZahoditTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Discard unsent…'**
  String get vsZahoditTlacitko;

  /// No description provided for @vsZahoditTitulek.
  ///
  /// In en, this message translates to:
  /// **'Discard unsent records?'**
  String get vsZahoditTitulek;

  /// No description provided for @vsZahoditText.
  ///
  /// In en, this message translates to:
  /// **'This will be deleted permanently: {popis}. It will never reach the server. To confirm, type the word ZAHODIT.'**
  String vsZahoditText(String popis);

  /// No description provided for @vsZahoditTelemetrie.
  ///
  /// In en, this message translates to:
  /// **'Diagnostic records ({count}) will not be sent and will be discarded.'**
  String vsZahoditTelemetrie(int count);

  /// No description provided for @vsZahoditPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Discard'**
  String get vsZahoditPotvrdit;

  /// No description provided for @vsZahoditHotovo.
  ///
  /// In en, this message translates to:
  /// **'Unsent records discarded.'**
  String get vsZahoditHotovo;

  /// No description provided for @vsRegistraceVypnuta.
  ///
  /// In en, this message translates to:
  /// **'Registration is not enabled on this server — the administrator of your server will create your account.'**
  String get vsRegistraceVypnuta;

  /// No description provided for @vsOdhlaseniNeodeslane.
  ///
  /// In en, this message translates to:
  /// **'The phone holds unsent records: {popis}. After signing out they can only be sent after signing in to the same server and account.'**
  String vsOdhlaseniNeodeslane(String popis);

  /// No description provided for @vsOdhlaseniNejdrivOdeslat.
  ///
  /// In en, this message translates to:
  /// **'Send first'**
  String get vsOdhlaseniNejdrivOdeslat;

  /// No description provided for @vsOdhlaseniOdeslano.
  ///
  /// In en, this message translates to:
  /// **'Sent — nothing else is waiting ✅'**
  String get vsOdhlaseniOdeslano;

  /// No description provided for @vsOdhlaseniOdeslatSelhalo.
  ///
  /// In en, this message translates to:
  /// **'Not everything could be sent ({duvod}). Try again when the server is reachable.'**
  String vsOdhlaseniOdeslatSelhalo(String duvod);

  /// No description provided for @vsNastaveniServer.
  ///
  /// In en, this message translates to:
  /// **'Server'**
  String get vsNastaveniServer;

  /// No description provided for @vsNastaveniServerNeznamy.
  ///
  /// In en, this message translates to:
  /// **'unknown — the app does not know where it belongs'**
  String get vsNastaveniServerNeznamy;

  /// No description provided for @vsNastaveniServerZmena.
  ///
  /// In en, this message translates to:
  /// **'The server is changed on the sign-in screen (after signing out).'**
  String get vsNastaveniServerZmena;

  /// No description provided for @vsPozadiBezAdresy.
  ///
  /// In en, this message translates to:
  /// **'The background service does not know which server to send data to. Libre alarms keep running, but data is not being sent. Sign in to your server again.'**
  String get vsPozadiBezAdresy;

  /// No description provided for @vsNovejsiVerzeSpravce.
  ///
  /// In en, this message translates to:
  /// **'A newer version is available — ask the administrator of your server for the new APK.'**
  String get vsNovejsiVerzeSpravce;

  /// No description provided for @vsOdkazUSpravce.
  ///
  /// In en, this message translates to:
  /// **'Ask your server administrator for the link'**
  String get vsOdkazUSpravce;

  /// No description provided for @syaiZdrojDavkyNeovereny.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: Syai (unverified sender)'**
  String get syaiZdrojDavkyNeovereny;

  /// No description provided for @vs2ExportTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Save to a file…'**
  String get vs2ExportTlacitko;

  /// No description provided for @vs2ExportTitulek.
  ///
  /// In en, this message translates to:
  /// **'Save unsent records to a file'**
  String get vs2ExportTitulek;

  /// No description provided for @vs2ExportCo.
  ///
  /// In en, this message translates to:
  /// **'The file will contain: {popis}.'**
  String vs2ExportCo(String popis);

  /// No description provided for @vs2ExportNicKUlozeni.
  ///
  /// In en, this message translates to:
  /// **'There is nothing to save — none of the waiting records can be transferred.'**
  String get vs2ExportNicKUlozeni;

  /// No description provided for @vs2ExportZdravotni.
  ///
  /// In en, this message translates to:
  /// **'⚠️ The file contains your health data. Only save it where no one else has access.'**
  String get vs2ExportZdravotni;

  /// No description provided for @vs2ExportFotky.
  ///
  /// In en, this message translates to:
  /// **'Meal photos waiting for upload are not transferred to the file (count: {count}).'**
  String vs2ExportFotky(int count);

  /// No description provided for @vs2ExportNeprenosne.
  ///
  /// In en, this message translates to:
  /// **'Unsent edits of earlier records and other waiting operations are not transferred (count: {count}).'**
  String vs2ExportNeprenosne(int count);

  /// No description provided for @vs2ExportUlozit.
  ///
  /// In en, this message translates to:
  /// **'Save and verify'**
  String get vs2ExportUlozit;

  /// No description provided for @vs2ExportOvereno.
  ///
  /// In en, this message translates to:
  /// **'Saved and verified ✅ (files: {count}).'**
  String vs2ExportOvereno(int count);

  /// No description provided for @vs2ExportNeovereno.
  ///
  /// In en, this message translates to:
  /// **'The saved file could not be read back and verified — nothing was released. Try a different save location.'**
  String get vs2ExportNeovereno;

  /// No description provided for @vs2ExportZruseno.
  ///
  /// In en, this message translates to:
  /// **'Saving cancelled — nothing was released, the records stay in the phone.'**
  String get vs2ExportZruseno;

  /// No description provided for @vs2ExportNadLimit.
  ///
  /// In en, this message translates to:
  /// **'There are so many records that they do not fit even into {count} files of 1 MiB. No file was saved — the records stay in the phone.'**
  String vs2ExportNadLimit(int count);

  /// No description provided for @vs2ExportNejde.
  ///
  /// In en, this message translates to:
  /// **'The file cannot be saved now ({duvod}). The records stay in the phone.'**
  String vs2ExportNejde(String duvod);

  /// No description provided for @vs2ExportUvolnit.
  ///
  /// In en, this message translates to:
  /// **'Release — the records are in the file'**
  String get vs2ExportUvolnit;

  /// No description provided for @vs2ExportUvolnitText.
  ///
  /// In en, this message translates to:
  /// **'After releasing, the unsent records are deleted from the phone (they stay only in the saved file) and the server or account can be changed. You can bring them to the new server via Settings → Import unsent records.'**
  String get vs2ExportUvolnitText;

  /// No description provided for @vs2ExportMezitimPribylo.
  ///
  /// In en, this message translates to:
  /// **'New unsent records appeared in the meantime — save the file again.'**
  String get vs2ExportMezitimPribylo;

  /// No description provided for @vs2ExportUvolneno.
  ///
  /// In en, this message translates to:
  /// **'Released — the records are now only in the saved file.'**
  String get vs2ExportUvolneno;

  /// No description provided for @vs2Zavrit.
  ///
  /// In en, this message translates to:
  /// **'Close'**
  String get vs2Zavrit;

  /// No description provided for @vs2NovyServerTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Send to the new server later…'**
  String get vs2NovyServerTlacitko;

  /// No description provided for @vs2NovyServerTitulek.
  ///
  /// In en, this message translates to:
  /// **'Send the records to the new server later?'**
  String get vs2NovyServerTitulek;

  /// No description provided for @vs2NovyServerText.
  ///
  /// In en, this message translates to:
  /// **'The records ({popis}) from server {server} will be put aside (quarantine). Nothing is sent until, after signing in to the new server, you confirm that they belong to you — by typing the word MOJE. Until then they are not in the chart, in IOB or in the new account.'**
  String vs2NovyServerText(String popis, String server);

  /// No description provided for @vs2NovyServerNeprenosne.
  ///
  /// In en, this message translates to:
  /// **'Not transferred and discarded: meal photos waiting for upload ({fotky}), unsent edits and other operations ({operace}). To confirm, type the word ZAHODIT.'**
  String vs2NovyServerNeprenosne(int fotky, int operace);

  /// No description provided for @vs2NovyServerPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Put aside and change server'**
  String get vs2NovyServerPotvrdit;

  /// No description provided for @vs2NovyServerHotovo.
  ///
  /// In en, this message translates to:
  /// **'Records put aside. After signing in to the new server, the app will ask whether they belong to you.'**
  String get vs2NovyServerHotovo;

  /// No description provided for @vs2ImportTile.
  ///
  /// In en, this message translates to:
  /// **'Import unsent records'**
  String get vs2ImportTile;

  /// No description provided for @vs2ImportTileSub.
  ///
  /// In en, this message translates to:
  /// **'From a file saved when changing the server or account'**
  String get vs2ImportTileSub;

  /// No description provided for @vs2NahledTitulek.
  ///
  /// In en, this message translates to:
  /// **'Import preview'**
  String get vs2NahledTitulek;

  /// No description provided for @vs2NahledCo.
  ///
  /// In en, this message translates to:
  /// **'Records: {popis}.'**
  String vs2NahledCo(String popis);

  /// No description provided for @vs2NahledRozsah.
  ///
  /// In en, this message translates to:
  /// **'Period: {od} – {az}.'**
  String vs2NahledRozsah(String od, String az);

  /// No description provided for @vs2NahledZdroj.
  ///
  /// In en, this message translates to:
  /// **'From server {server}, account no. {ucet}.'**
  String vs2NahledZdroj(String server, String ucet);

  /// No description provided for @vs2NahledNove.
  ///
  /// In en, this message translates to:
  /// **'New to import: {count}.'**
  String vs2NahledNove(int count);

  /// No description provided for @vs2NahledExistuji.
  ///
  /// In en, this message translates to:
  /// **'Already in the phone (skipped): {count}.'**
  String vs2NahledExistuji(int count);

  /// No description provided for @vs2NahledNeplatne.
  ///
  /// In en, this message translates to:
  /// **'Fail the check (out of range or in the future) and will not be imported: {count}.'**
  String vs2NahledNeplatne(int count);

  /// No description provided for @vs2NahledDuplicity.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Possible duplicates (same kind, time ±5 min, same amount): {count}. A manually entered record has a different key, the server will not recognise it.'**
  String vs2NahledDuplicity(int count);

  /// No description provided for @vs2NahledVynechat.
  ///
  /// In en, this message translates to:
  /// **'Skip possible duplicates'**
  String get vs2NahledVynechat;

  /// No description provided for @vs2NahledMojeOtazka.
  ///
  /// In en, this message translates to:
  /// **'Do these records belong to you — the same person as the account you are signed in to now? To confirm, type the word MOJE.'**
  String get vs2NahledMojeOtazka;

  /// No description provided for @vs2NahledImportovat.
  ///
  /// In en, this message translates to:
  /// **'Import'**
  String get vs2NahledImportovat;

  /// No description provided for @vs2NahledNicNoveho.
  ///
  /// In en, this message translates to:
  /// **'Nothing new to import.'**
  String get vs2NahledNicNoveho;

  /// No description provided for @vs2ImportHotovo.
  ///
  /// In en, this message translates to:
  /// **'Imported: {vlozeno}, skipped: {preskoceno}, invalid: {neplatne}. They will be sent at the next sync.'**
  String vs2ImportHotovo(int vlozeno, int preskoceno, int neplatne);

  /// No description provided for @vs2ImportChyba.
  ///
  /// In en, this message translates to:
  /// **'The file cannot be imported: {duvod}.'**
  String vs2ImportChyba(String duvod);

  /// No description provided for @vs2ChybaFormat.
  ///
  /// In en, this message translates to:
  /// **'it is not a GlucoBite unsent-records file'**
  String get vs2ChybaFormat;

  /// No description provided for @vs2ChybaVerze.
  ///
  /// In en, this message translates to:
  /// **'the file comes from a newer app version — update the app'**
  String get vs2ChybaVerze;

  /// No description provided for @vs2ChybaVelky.
  ///
  /// In en, this message translates to:
  /// **'the file is larger than 1 MiB'**
  String get vs2ChybaVelky;

  /// No description provided for @vs2ChybaNelze.
  ///
  /// In en, this message translates to:
  /// **'the file cannot be read'**
  String get vs2ChybaNelze;

  /// No description provided for @vs2ImportBezUctu.
  ///
  /// In en, this message translates to:
  /// **'The app does not know which account to add the records to — please sign in again.'**
  String get vs2ImportBezUctu;

  /// No description provided for @vs2KarantenaTitulek.
  ///
  /// In en, this message translates to:
  /// **'Records from another server'**
  String get vs2KarantenaTitulek;

  /// No description provided for @vs2KarantenaOtazka.
  ///
  /// In en, this message translates to:
  /// **'Unsent records are waiting in the phone ({popis}, {od} – {az}) from server {server}, account no. {ucet}. Do they belong to you — the same person as the account you have just signed in to?'**
  String vs2KarantenaOtazka(
      String popis, String od, String az, String server, String ucet);

  /// No description provided for @vs2KarantenaAno.
  ///
  /// In en, this message translates to:
  /// **'Yes, show the preview'**
  String get vs2KarantenaAno;

  /// No description provided for @vs2KarantenaNe.
  ///
  /// In en, this message translates to:
  /// **'Not mine'**
  String get vs2KarantenaNe;

  /// No description provided for @vs2KarantenaOdmitnuto.
  ///
  /// In en, this message translates to:
  /// **'Nothing will be sent. The records stay in the phone — in Settings you can save them to a file or discard them.'**
  String get vs2KarantenaOdmitnuto;

  /// No description provided for @vs2KarantenaPreneseno.
  ///
  /// In en, this message translates to:
  /// **'Transferred: {count}. They will be sent to this server.'**
  String vs2KarantenaPreneseno(int count);

  /// No description provided for @vs2KarantenaPruh.
  ///
  /// In en, this message translates to:
  /// **'⚠️ Records from another server are waiting in the phone ({popis}). They are not sent until you decide about them.'**
  String vs2KarantenaPruh(String popis);

  /// No description provided for @vs2KarantenaPruhDavky.
  ///
  /// In en, this message translates to:
  /// **'Unsent doses are waiting for confirmation ({count}) — IOB may not include them.'**
  String vs2KarantenaPruhDavky(int count);

  /// No description provided for @vs2KarantenaPrenest.
  ///
  /// In en, this message translates to:
  /// **'Transfer…'**
  String get vs2KarantenaPrenest;

  /// No description provided for @vs2KarantenaZahozeno.
  ///
  /// In en, this message translates to:
  /// **'Records from another server discarded.'**
  String get vs2KarantenaZahozeno;

  /// No description provided for @vs2SmazaniKarantenaText.
  ///
  /// In en, this message translates to:
  /// **'Records from another server are waiting in the phone ({popis}) — they are not on any server. Before deleting the account you can save them to a file. Deleting the account does not remove them from the phone.'**
  String vs2SmazaniKarantenaText(String popis);

  /// No description provided for @vs2SmazaniPokracovat.
  ///
  /// In en, this message translates to:
  /// **'Continue to deletion'**
  String get vs2SmazaniPokracovat;

  /// No description provided for @vzkSyaiHodnotaJenVeFronte.
  ///
  /// In en, this message translates to:
  /// **'The latest Syai reading arrived at {cas}. It will be copied to the phone history the next time you open the Overview.'**
  String vzkSyaiHodnotaJenVeFronte(String cas);

  /// No description provided for @vzkSyaiOtiskNeznamyPoHodnote.
  ///
  /// In en, this message translates to:
  /// **'Syai readings are arriving, but we do not know the Syai app signature — the Syai app (com.syai.tag) is not visible on this phone. Readings are still shown and watched by alarms; please check it.'**
  String get vzkSyaiOtiskNeznamyPoHodnote;

  /// No description provided for @vzkLoginObnovaDocasneSelhala.
  ///
  /// In en, this message translates to:
  /// **'Sign-in could not be renewed right now (the network or server is not responding). You have not been signed out — the data in the phone stays and alarms from sensor readings in the phone keep running. Readings from the server will be downloaded once sign-in is renewed: try again, or sign in below.'**
  String get vzkLoginObnovaDocasneSelhala;

  /// No description provided for @vzkZdrojGlykemie.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: {zdroj}'**
  String vzkZdrojGlykemie(String zdroj);

  /// No description provided for @vzkZdrojGlykemieGlukometr.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: manual measurement (glucose meter)'**
  String get vzkZdrojGlykemieGlukometr;

  /// No description provided for @vzkZdrojGlykemieNeznamy.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: unknown source ({kod})'**
  String vzkZdrojGlykemieNeznamy(String kod);

  /// No description provided for @vzkZdrojGlykemieNevime.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: unknown — the reading could not be found in the phone'**
  String get vzkZdrojGlykemieNevime;

  /// No description provided for @vzkKarantenaDavkyKarta.
  ///
  /// In en, this message translates to:
  /// **'Doses from the last {hodiny} h from another server are waiting for confirmation ({count}) — IOB does not include them, so active insulin may be higher. Decide about them in Settings.'**
  String vzkKarantenaDavkyKarta(int count, int hodiny);

  /// No description provided for @vzkKarantenaDavkyNevime.
  ///
  /// In en, this message translates to:
  /// **'We do not know whether doses from the last {hodiny} h from another server are waiting for confirmation (could not be read) — active insulin may therefore be higher than IOB shows.'**
  String vzkKarantenaDavkyNevime(int hodiny);

  /// No description provided for @vzkSyaiFrontaNadLimit.
  ///
  /// In en, this message translates to:
  /// **'The Syai queue on this phone holds {pocet} old parts (more than usual) — readings have not reached the server or the local database for a long time. Nothing is deleted. Please open the Overview and check the server connection.'**
  String vzkSyaiFrontaNadLimit(int pocet);

  /// No description provided for @vzkSyaiFrontaNevime.
  ///
  /// In en, this message translates to:
  /// **'The state of the Syai queue on this phone could not be determined.'**
  String get vzkSyaiFrontaNevime;

  /// No description provided for @vzkSyaiZachrana.
  ///
  /// In en, this message translates to:
  /// **'This phone keeps a set-aside Syai queue from a previous account ({pocet} readings). It is not sent anywhere or used. When you delete the account or export unsent records, the app offers to save it to a file.'**
  String vzkSyaiZachrana(int pocet);

  /// No description provided for @vzkSyaiPushServerBezSyai.
  ///
  /// In en, this message translates to:
  /// **'The server does not support Syai yet (older version) — Syai readings are not sent to it and wait on this phone. Alarms from them keep working. They will be sent automatically after the server is updated.'**
  String get vzkSyaiPushServerBezSyai;

  /// No description provided for @vzkSyaiPushServerOdmitl.
  ///
  /// In en, this message translates to:
  /// **'The server rejected Syai readings as an unknown source (older version) — they wait on this phone and alarms from them keep working. They will be sent automatically after the server is updated.'**
  String get vzkSyaiPushServerOdmitl;

  /// No description provided for @vzkSyaiPushNevime.
  ///
  /// In en, this message translates to:
  /// **'Could not verify whether the server supports Syai — Syai readings are waiting on this phone for now. Alarms from them keep working.'**
  String get vzkSyaiPushNevime;

  /// No description provided for @vzkZdrojGlykemieViceZdroju.
  ///
  /// In en, this message translates to:
  /// **'Glucose source: several sources at the same time ({zdroje}) — we do not know which one the value above comes from'**
  String vzkZdrojGlykemieViceZdroju(String zdroje);

  /// No description provided for @vzkKarantenaPruhNevime.
  ///
  /// In en, this message translates to:
  /// **'⚠️ We do not know whether records from another server are waiting on this phone — they could not be read. Nothing is deleted. Try closing and reopening the app.'**
  String get vzkKarantenaPruhNevime;

  /// No description provided for @myDataDeleteWarningIrreversible.
  ///
  /// In en, this message translates to:
  /// **'Deletion cannot be undone. Neither the account nor the data can be restored — not even from a backup.'**
  String get myDataDeleteWarningIrreversible;

  /// No description provided for @myDataDeleteWarningPhoneTitle.
  ///
  /// In en, this message translates to:
  /// **'Data on this phone'**
  String get myDataDeleteWarningPhoneTitle;

  /// No description provided for @myDataDeleteWarningPhoneBody.
  ///
  /// In en, this message translates to:
  /// **'History, settings and the sensor sign-in are deleted from the phone and the app signs out.'**
  String get myDataDeleteWarningPhoneBody;

  /// No description provided for @myDataDeleteWarningLocalTitle.
  ///
  /// In en, this message translates to:
  /// **'On the phone and not yet on the server'**
  String get myDataDeleteWarningLocalTitle;

  /// No description provided for @myDataDeleteWarningUnsent.
  ///
  /// In en, this message translates to:
  /// **'Unsent records: {popis}. After the account is deleted they can no longer be sent.'**
  String myDataDeleteWarningUnsent(String popis);

  /// No description provided for @myDataDeleteWarningUnsentNone.
  ///
  /// In en, this message translates to:
  /// **'Unsent records: none.'**
  String get myDataDeleteWarningUnsentNone;

  /// No description provided for @myDataDeleteWarningUnsentUnknown.
  ///
  /// In en, this message translates to:
  /// **'Unsent records: we do not know how many there are (they could not be counted). To be safe, save them to a file.'**
  String get myDataDeleteWarningUnsentUnknown;

  /// No description provided for @myDataDeleteWarningQuarantine.
  ///
  /// In en, this message translates to:
  /// **'Records from another server (count: {count}): they are not on any server. After the account is deleted, the app offers to save a copy or (after you confirm) delete them.'**
  String myDataDeleteWarningQuarantine(int count);

  /// No description provided for @myDataDeleteWarningQuarantineUnknown.
  ///
  /// In en, this message translates to:
  /// **'Records from another server: we do not know how many there are (they could not be read).'**
  String get myDataDeleteWarningQuarantineUnknown;

  /// No description provided for @myDataDeleteWarningSyai.
  ///
  /// In en, this message translates to:
  /// **'Set-aside Syai queue (number of readings: {count}): they are not on any server. After the account is deleted, the app offers to save a copy or (after you confirm) delete them.'**
  String myDataDeleteWarningSyai(int count);

  /// No description provided for @myDataDeleteWarningSyaiUnknown.
  ///
  /// In en, this message translates to:
  /// **'Set-aside Syai queue: we do not know how many readings it holds (the Syai folder could not be found). Nothing is deleted from it.'**
  String get myDataDeleteWarningSyaiUnknown;

  /// No description provided for @myDataDeleteWarningExportHint.
  ///
  /// In en, this message translates to:
  /// **'Before deleting, you can save your data:'**
  String get myDataDeleteWarningExportHint;

  /// No description provided for @myDataDeleteWarningExportUnsent.
  ///
  /// In en, this message translates to:
  /// **'Save unsent records to a file…'**
  String get myDataDeleteWarningExportUnsent;

  /// No description provided for @vr1KodPozvankyLabel.
  ///
  /// In en, this message translates to:
  /// **'Invite code (from your server\'s administrator)'**
  String get vr1KodPozvankyLabel;

  /// No description provided for @vr1KodPozvankyHelper.
  ///
  /// In en, this message translates to:
  /// **'Optional. The first administrator\'s one-time setup code also goes here: on a brand-new server, the first account copies it from the server record (log) and becomes the administrator. Everyone else needs a code from the server administrator (or a study invite code).'**
  String get vr1KodPozvankyHelper;

  /// No description provided for @vr1ChybaKodNeplatny.
  ///
  /// In en, this message translates to:
  /// **'The invite code is not valid — it has a typo, has expired (it is valid for 7 days), was already used, or was cancelled. Ask the server administrator for a new invite.'**
  String get vr1ChybaKodNeplatny;

  /// No description provided for @vr1ChybaBezKodu.
  ///
  /// In en, this message translates to:
  /// **'You cannot register on this server without an invite. Ask the server administrator for an invite code and enter it above.'**
  String get vr1ChybaBezKodu;

  /// No description provided for @vr1ChybaSlabeHeslo.
  ///
  /// In en, this message translates to:
  /// **'The password is too weak or too common. Choose a longer password (at least 8 characters) that you do not use anywhere else.'**
  String get vr1ChybaSlabeHeslo;

  /// No description provided for @vr1ChybaLimit.
  ///
  /// In en, this message translates to:
  /// **'Too many registration attempts. Wait a minute and try again.'**
  String get vr1ChybaLimit;

  /// No description provided for @vr1OdkazServerJiny.
  ///
  /// In en, this message translates to:
  /// **'The invite is for the server {cil}. The app is currently set to {aktualni}.'**
  String vr1OdkazServerJiny(String cil, String aktualni);

  /// No description provided for @vr1OdkazServerZadny.
  ///
  /// In en, this message translates to:
  /// **'The invite is for the server {cil}. The app does not have a server set yet.'**
  String vr1OdkazServerZadny(String cil);

  /// No description provided for @vr1OdkazServerNeplatny.
  ///
  /// In en, this message translates to:
  /// **'The server address in the link is not valid — the app will not use it. The invite code is filled in.'**
  String get vr1OdkazServerNeplatny;

  /// No description provided for @vr1OdkazServerPrihlaseno.
  ///
  /// In en, this message translates to:
  /// **'The server can only be switched after signing out. Until you switch it, registration goes to the server that is set now.'**
  String get vr1OdkazServerPrihlaseno;

  /// No description provided for @vr1OdkazServerPrepnout.
  ///
  /// In en, this message translates to:
  /// **'Switch to this server'**
  String get vr1OdkazServerPrepnout;

  /// No description provided for @vr1PrepnoutTitulek.
  ///
  /// In en, this message translates to:
  /// **'Switch server?'**
  String get vr1PrepnoutTitulek;

  /// No description provided for @vr1PrepnoutText.
  ///
  /// In en, this message translates to:
  /// **'The app will switch to the server {cil}. We will first check that GlucoBite runs there. If there are unsent records on the phone, the switch will not happen and nothing will be deleted.'**
  String vr1PrepnoutText(String cil);

  /// No description provided for @vr1PrepnoutAno.
  ///
  /// In en, this message translates to:
  /// **'Switch'**
  String get vr1PrepnoutAno;

  /// No description provided for @vr1SekceDomacnost.
  ///
  /// In en, this message translates to:
  /// **'Household'**
  String get vr1SekceDomacnost;

  /// No description provided for @vr1PozvatTitulek.
  ///
  /// In en, this message translates to:
  /// **'Invite a household member'**
  String get vr1PozvatTitulek;

  /// No description provided for @vr1PozvatPopis.
  ///
  /// In en, this message translates to:
  /// **'Every member has their own account and their own data — nothing is shared.'**
  String get vr1PozvatPopis;

  /// No description provided for @vr1NejsteSpravce.
  ///
  /// In en, this message translates to:
  /// **'Household members are invited by the server administrator. If you need an invite for someone else, please contact them.'**
  String get vr1NejsteSpravce;

  /// No description provided for @vr1ServerNeumi.
  ///
  /// In en, this message translates to:
  /// **'Your server does not support household member invites — a newer server version is needed.'**
  String get vr1ServerNeumi;

  /// No description provided for @vr1ServerNezname.
  ///
  /// In en, this message translates to:
  /// **'We could not find out whether your server supports household member invites. Please try again later.'**
  String get vr1ServerNezname;

  /// No description provided for @vr1StrankaTitulek.
  ///
  /// In en, this message translates to:
  /// **'Household invites'**
  String get vr1StrankaTitulek;

  /// No description provided for @vr1StrankaPopis.
  ///
  /// In en, this message translates to:
  /// **'An invite is a one-time code for one person and is valid for 7 days. The invited person uses it in the app to create their own account (their own e-mail, password and data).'**
  String get vr1StrankaPopis;

  /// No description provided for @vr1PoznamkaLabel.
  ///
  /// In en, this message translates to:
  /// **'Who the invite is for (optional)'**
  String get vr1PoznamkaLabel;

  /// No description provided for @vr1PoznamkaHint.
  ///
  /// In en, this message translates to:
  /// **'e.g. wife'**
  String get vr1PoznamkaHint;

  /// No description provided for @vr1Vytvorit.
  ///
  /// In en, this message translates to:
  /// **'Create invite'**
  String get vr1Vytvorit;

  /// No description provided for @vr1KodJenTedTitulek.
  ///
  /// In en, this message translates to:
  /// **'The invite is ready'**
  String get vr1KodJenTedTitulek;

  /// No description provided for @vr1KodJenTedText.
  ///
  /// In en, this message translates to:
  /// **'You will see the code only now — once this window is closed, the app will not show it again. Send the invited person the code or the whole link. Valid until {datum}.'**
  String vr1KodJenTedText(String datum);

  /// No description provided for @vr1DatumNezname.
  ///
  /// In en, this message translates to:
  /// **'unknown'**
  String get vr1DatumNezname;

  /// No description provided for @vr1KopirovatKod.
  ///
  /// In en, this message translates to:
  /// **'Copy code'**
  String get vr1KopirovatKod;

  /// No description provided for @vr1KopirovatOdkaz.
  ///
  /// In en, this message translates to:
  /// **'Copy link'**
  String get vr1KopirovatOdkaz;

  /// No description provided for @vr1Sdilet.
  ///
  /// In en, this message translates to:
  /// **'Share'**
  String get vr1Sdilet;

  /// No description provided for @vr1Zkopirovano.
  ///
  /// In en, this message translates to:
  /// **'Copied.'**
  String get vr1Zkopirovano;

  /// No description provided for @vr1ZavritKod.
  ///
  /// In en, this message translates to:
  /// **'Close — the code will not be shown again'**
  String get vr1ZavritKod;

  /// No description provided for @vr1SdiletText.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite invite: in the GlucoBite app choose “Create account” and enter the invite code {kod}. Or open this link on your phone: {odkaz} — The code is valid until {datum} and can be used only once.'**
  String vr1SdiletText(String kod, String odkaz, String datum);

  /// No description provided for @vr1SdiletPredmet.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite invite'**
  String get vr1SdiletPredmet;

  /// No description provided for @vr1SeznamNadpis.
  ///
  /// In en, this message translates to:
  /// **'Issued invites'**
  String get vr1SeznamNadpis;

  /// No description provided for @vr1SeznamPrazdny.
  ///
  /// In en, this message translates to:
  /// **'No invites yet.'**
  String get vr1SeznamPrazdny;

  /// No description provided for @vr1BezPoznamky.
  ///
  /// In en, this message translates to:
  /// **'Invite without a note'**
  String get vr1BezPoznamky;

  /// No description provided for @vr1StavAktivni.
  ///
  /// In en, this message translates to:
  /// **'Waiting to be used · valid until {datum}'**
  String vr1StavAktivni(String datum);

  /// No description provided for @vr1StavPouzita.
  ///
  /// In en, this message translates to:
  /// **'Used · {datum}'**
  String vr1StavPouzita(String datum);

  /// No description provided for @vr1StavProsla.
  ///
  /// In en, this message translates to:
  /// **'Expired · {datum}'**
  String vr1StavProsla(String datum);

  /// No description provided for @vr1StavZrusena.
  ///
  /// In en, this message translates to:
  /// **'Cancelled · {datum}'**
  String vr1StavZrusena(String datum);

  /// No description provided for @vr1StavNeznamy.
  ///
  /// In en, this message translates to:
  /// **'Status unknown — the server sent a status the app does not know.'**
  String get vr1StavNeznamy;

  /// No description provided for @vr1ZrusitTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Cancel invite'**
  String get vr1ZrusitTlacitko;

  /// No description provided for @vr1ZrusitTitulek.
  ///
  /// In en, this message translates to:
  /// **'Cancel the invite?'**
  String get vr1ZrusitTitulek;

  /// No description provided for @vr1ZrusitText.
  ///
  /// In en, this message translates to:
  /// **'The invite “{poznamka}” will stop working and nobody will be able to register with it. This cannot be undone — you can create a new invite instead.'**
  String vr1ZrusitText(String poznamka);

  /// No description provided for @vr1ZrusitAno.
  ///
  /// In en, this message translates to:
  /// **'Cancel invite'**
  String get vr1ZrusitAno;

  /// No description provided for @vr1Ponechat.
  ///
  /// In en, this message translates to:
  /// **'Keep'**
  String get vr1Ponechat;

  /// No description provided for @vr1Zruseno.
  ///
  /// In en, this message translates to:
  /// **'The invite is cancelled.'**
  String get vr1Zruseno;

  /// No description provided for @vr1ChybaNeniSpravce.
  ///
  /// In en, this message translates to:
  /// **'Only the server administrator can create invites.'**
  String get vr1ChybaNeniSpravce;

  /// No description provided for @vr1ChybaStrop.
  ///
  /// In en, this message translates to:
  /// **'You have 20 active invites — cancel one first, or wait until one expires.'**
  String get vr1ChybaStrop;

  /// No description provided for @vr1ChybaUzPouzita.
  ///
  /// In en, this message translates to:
  /// **'The invite has already been used — it cannot be cancelled.'**
  String get vr1ChybaUzPouzita;

  /// No description provided for @vr1ChybaNeexistuje.
  ///
  /// In en, this message translates to:
  /// **'The invite is no longer on the server.'**
  String get vr1ChybaNeexistuje;

  /// No description provided for @vr1ChybaNacist.
  ///
  /// In en, this message translates to:
  /// **'The invites could not be loaded. Check your connection and try again.'**
  String get vr1ChybaNacist;

  /// No description provided for @vr1ChybaVytvorit.
  ///
  /// In en, this message translates to:
  /// **'The invite could not be created. Check your connection and try again.'**
  String get vr1ChybaVytvorit;

  /// No description provided for @vr1ChybaZrusit.
  ///
  /// In en, this message translates to:
  /// **'The invite could not be cancelled. Check your connection and try again.'**
  String get vr1ChybaZrusit;

  /// No description provided for @vr1ZkusitZnovu.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get vr1ZkusitZnovu;

  /// No description provided for @vzkSyaiDbZapisSelhava.
  ///
  /// In en, this message translates to:
  /// **'Since {cas}, Syai readings cannot be saved to the database on this phone (readings waiting: {pocet}). They stay in the queue and the app keeps retrying.'**
  String vzkSyaiDbZapisSelhava(String cas, int pocet);

  /// No description provided for @barcodeCameraDenied.
  ///
  /// In en, this message translates to:
  /// **'The app has no access to the camera, so the code cannot be scanned right now. Allow the camera in the phone settings, or enter the values manually.'**
  String get barcodeCameraDenied;

  /// No description provided for @barcodeCameraUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The camera did not start (the phone offered none or it did not respond in time), so the code cannot be scanned right now. Please enter the values manually.'**
  String get barcodeCameraUnavailable;

  /// No description provided for @barcodeCameraError.
  ///
  /// In en, this message translates to:
  /// **'The camera did not start, so the code cannot be scanned right now. Please enter the values manually. (Reason: {error})'**
  String barcodeCameraError(String error);

  /// No description provided for @barcodeOpenSettings.
  ///
  /// In en, this message translates to:
  /// **'Open settings'**
  String get barcodeOpenSettings;

  /// No description provided for @tzZmenaTitulek.
  ///
  /// In en, this message translates to:
  /// **'Your time zone has changed'**
  String get tzZmenaTitulek;

  /// No description provided for @tzZmenaPasma.
  ///
  /// In en, this message translates to:
  /// **'Your phone is now in the {na} time zone (before: {z}).'**
  String tzZmenaPasma(String z, String na);

  /// No description provided for @tzZmenaPosun.
  ///
  /// In en, this message translates to:
  /// **'Clock shift: {posun}'**
  String tzZmenaPosun(String posun);

  /// No description provided for @tzZmenaDenniUseky.
  ///
  /// In en, this message translates to:
  /// **'From now on the app counts the day, the night and the parts of the day (night, morning, afternoon, evening) in local time.'**
  String get tzZmenaDenniUseky;

  /// No description provided for @tzZmenaPomery.
  ///
  /// In en, this message translates to:
  /// **'After a flight across time zones your body may react quite differently, and your ICR, ISF and other ratios may no longer fit. Please adjust them yourself (ideally with your doctor). The app does not change any ratios on its own.'**
  String get tzZmenaPomery;

  /// No description provided for @tzZmenaRozumim.
  ///
  /// In en, this message translates to:
  /// **'I understand'**
  String get tzZmenaRozumim;

  /// No description provided for @run5IobPrirazenoOdecteno.
  ///
  /// In en, this message translates to:
  /// **'of which {units} U belongs to the previous meal — the whole active insulin is subtracted'**
  String run5IobPrirazenoOdecteno(String units);

  /// No description provided for @run5RescueKatalogNenacten.
  ///
  /// In en, this message translates to:
  /// **'Your items have not loaded yet — showing general ones. Logging works anyway.'**
  String get run5RescueKatalogNenacten;

  /// No description provided for @run5BpSekce.
  ///
  /// In en, this message translates to:
  /// **'Blood pressure reminder'**
  String get run5BpSekce;

  /// No description provided for @run5BpTitulek.
  ///
  /// In en, this message translates to:
  /// **'Blood pressure measurement reminder'**
  String get run5BpTitulek;

  /// No description provided for @run5BpPodtitulek.
  ///
  /// In en, this message translates to:
  /// **'Regular reminder to measure your blood pressure'**
  String get run5BpPodtitulek;

  /// No description provided for @run5PeroBezNfc.
  ///
  /// In en, this message translates to:
  /// **'added manually (no NFC)'**
  String get run5PeroBezNfc;

  /// No description provided for @run5NfcNedostupne.
  ///
  /// In en, this message translates to:
  /// **'This phone has no NFC, so the pen cannot be read. You can add the pen without reading it and log doses manually.'**
  String get run5NfcNedostupne;

  /// No description provided for @run5NfcVypnute.
  ///
  /// In en, this message translates to:
  /// **'NFC is turned off. Turn it on in the phone Settings (Connected devices → NFC) and try again.'**
  String get run5NfcVypnute;

  /// No description provided for @run5NfcNespusteno.
  ///
  /// In en, this message translates to:
  /// **'The NFC reader could not be started. Try again, or restart the phone.'**
  String get run5NfcNespusteno;

  /// No description provided for @run5DexcomPopis.
  ///
  /// In en, this message translates to:
  /// **'Connect Dexcom Share — real-time glucose and alarms straight from the Dexcom cloud. Works on its own or next to another sensor.'**
  String get run5DexcomPopis;

  /// No description provided for @run5WizardNextNepripojeno.
  ///
  /// In en, this message translates to:
  /// **'The sensor is not connected yet, so no glucose will appear on the overview. Connect it in Menu → Sensor.'**
  String get run5WizardNextNepripojeno;

  /// No description provided for @run5ShrnutiIsf.
  ///
  /// In en, this message translates to:
  /// **'Insulin sensitivity (ISF)'**
  String get run5ShrnutiIsf;

  /// No description provided for @run5ShrnutiLecbaHypo.
  ///
  /// In en, this message translates to:
  /// **'What I treat hypoglycaemia with'**
  String get run5ShrnutiLecbaHypo;

  /// No description provided for @run5ShrnutiZasoby.
  ///
  /// In en, this message translates to:
  /// **'Supplies'**
  String get run5ShrnutiZasoby;

  /// No description provided for @run5ShrnutiZasobyPocet.
  ///
  /// In en, this message translates to:
  /// **'Items: {pocet}'**
  String run5ShrnutiZasobyPocet(int pocet);

  /// No description provided for @run5ShrnutiTermin.
  ///
  /// In en, this message translates to:
  /// **'Next doctor\'s appointment'**
  String get run5ShrnutiTermin;

  /// No description provided for @run5ShrnutiHodinky.
  ///
  /// In en, this message translates to:
  /// **'Watch / ring'**
  String get run5ShrnutiHodinky;

  /// No description provided for @run5ShrnutiNevyplneno.
  ///
  /// In en, this message translates to:
  /// **'not filled in'**
  String get run5ShrnutiNevyplneno;

  /// No description provided for @run5ShrnutiNezjisteno.
  ///
  /// In en, this message translates to:
  /// **'unknown (check later in Settings)'**
  String get run5ShrnutiNezjisteno;

  /// No description provided for @run5WizardNavratUctu.
  ///
  /// In en, this message translates to:
  /// **'This account is already set up — values are prefilled from the server. On this phone just go through the required steps (sensor, notifications, Do Not Disturb, target range) and then tap “Finish now”.'**
  String get run5WizardNavratUctu;

  /// No description provided for @run5ExportKompletnostDruhu.
  ///
  /// In en, this message translates to:
  /// **'Data type completeness: {pct} %'**
  String run5ExportKompletnostDruhu(String pct);

  /// No description provided for @run5ExportDnySDaty.
  ///
  /// In en, this message translates to:
  /// **'Days with data: {dny} of {celkem} · completeness = whether glucose, insulin, meals and active insulin are in the report'**
  String run5ExportDnySDaty(int dny, int celkem);

  /// No description provided for @run5TzRestartHint.
  ///
  /// In en, this message translates to:
  /// **'Times in the app will match the new zone only after the app is restarted (close it and open it again). Glucose alarms keep running.'**
  String get run5TzRestartHint;

  /// No description provided for @posledniBolusTed.
  ///
  /// In en, this message translates to:
  /// **'Last bolus: just now'**
  String get posledniBolusTed;

  /// No description provided for @posledniBolusMin.
  ///
  /// In en, this message translates to:
  /// **'Last bolus {minuty} min ago'**
  String posledniBolusMin(int minuty);

  /// No description provided for @posledniBolusHodMin.
  ///
  /// In en, this message translates to:
  /// **'Last bolus {hodiny} h {minuty} min ago'**
  String posledniBolusHodMin(int hodiny, int minuty);

  /// No description provided for @posledniBolusDny.
  ///
  /// In en, this message translates to:
  /// **'Last bolus {dny, plural, one{{dny} day} other{{dny} days}} ago'**
  String posledniBolusDny(int dny);

  /// No description provided for @posledniBolusZadnyZaznam.
  ///
  /// In en, this message translates to:
  /// **'Last bolus: unknown — no rapid insulin record on this phone'**
  String get posledniBolusZadnyZaznam;

  /// No description provided for @posledniBolusNelzeNacist.
  ///
  /// In en, this message translates to:
  /// **'Last bolus: unknown — dose records can\'t be read'**
  String get posledniBolusNelzeNacist;

  /// No description provided for @r39EmailNeovereny.
  ///
  /// In en, this message translates to:
  /// **'The e-mail address is not verified yet. The app keeps working — verification does not block anything.'**
  String get r39EmailNeovereny;

  /// No description provided for @r39PoslatZnovu.
  ///
  /// In en, this message translates to:
  /// **'Send the verification e-mail again'**
  String get r39PoslatZnovu;

  /// No description provided for @r39Odeslano.
  ///
  /// In en, this message translates to:
  /// **'We sent a verification link to your e-mail (valid for 7 days). If it does not arrive, check your spam folder too.'**
  String get r39Odeslano;

  /// No description provided for @r39UzOvereno.
  ///
  /// In en, this message translates to:
  /// **'The e-mail address is already verified.'**
  String get r39UzOvereno;

  /// No description provided for @r39Limit.
  ///
  /// In en, this message translates to:
  /// **'Too many attempts. Try again in a minute.'**
  String get r39Limit;

  /// No description provided for @r39BezPosty.
  ///
  /// In en, this message translates to:
  /// **'This server cannot send e-mails right now (outgoing mail is not set up). The server administrator can verify the address.'**
  String get r39BezPosty;

  /// No description provided for @r39BezAdresy.
  ///
  /// In en, this message translates to:
  /// **'This server has no public address set, so a verification link cannot be created. The server administrator can verify the address.'**
  String get r39BezAdresy;

  /// No description provided for @r39NelzePoslat.
  ///
  /// In en, this message translates to:
  /// **'The server cannot send the verification e-mail right now. The server administrator can verify the address.'**
  String get r39NelzePoslat;

  /// No description provided for @r39BezSpojeni.
  ///
  /// In en, this message translates to:
  /// **'Could not reach the server — the verification e-mail was not sent. Check your connection and try again.'**
  String get r39BezSpojeni;

  /// No description provided for @r39Neprihlasen.
  ///
  /// In en, this message translates to:
  /// **'Your sign-in expired — the verification e-mail was not sent. Sign in again and then try again.'**
  String get r39Neprihlasen;

  /// No description provided for @r39ServerNeumi.
  ///
  /// In en, this message translates to:
  /// **'This server cannot resend the verification e-mail yet (older server version).'**
  String get r39ServerNeumi;

  /// No description provided for @r39ChybaKod.
  ///
  /// In en, this message translates to:
  /// **'The verification e-mail could not be sent (server error {kod}). Try again later.'**
  String r39ChybaKod(int kod);

  /// No description provided for @r39Nevime.
  ///
  /// In en, this message translates to:
  /// **'We do not know whether the verification e-mail was sent — the server replied unexpectedly. Try again later.'**
  String get r39Nevime;

  /// No description provided for @vs2ExportSenzory.
  ///
  /// In en, this message translates to:
  /// **'A sensor change (insertion / replacement / edit) that has not reached the server yet is not transferred to the file — sensors are backed up only to the server. To keep it, sign in with the previous account while online: the app sends it by itself. Otherwise it is discarded.'**
  String get vs2ExportSenzory;

  /// No description provided for @recordHistoryManualGlucoseEdit.
  ///
  /// In en, this message translates to:
  /// **'Edit value'**
  String get recordHistoryManualGlucoseEdit;

  /// No description provided for @recordHistoryManualGlucoseDelete.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get recordHistoryManualGlucoseDelete;

  /// No description provided for @recordHistoryManualGlucoseEditTitle.
  ///
  /// In en, this message translates to:
  /// **'Edit manual glucose'**
  String get recordHistoryManualGlucoseEditTitle;

  /// No description provided for @recordHistoryManualGlucoseEditHint.
  ///
  /// In en, this message translates to:
  /// **'Value in mmol/L (1.0–25.0)'**
  String get recordHistoryManualGlucoseEditHint;

  /// No description provided for @recordHistoryManualGlucoseEditInvalid.
  ///
  /// In en, this message translates to:
  /// **'Enter a number from 1.0 to 25.0 mmol/L.'**
  String get recordHistoryManualGlucoseEditInvalid;

  /// No description provided for @recordHistoryManualGlucoseNoRecalc.
  ///
  /// In en, this message translates to:
  /// **'Bolus suggestions that already used this value are not recalculated.'**
  String get recordHistoryManualGlucoseNoRecalc;

  /// No description provided for @recordHistoryManualGlucoseDeleteTitle.
  ///
  /// In en, this message translates to:
  /// **'Delete manual glucose?'**
  String get recordHistoryManualGlucoseDeleteTitle;

  /// No description provided for @recordHistoryManualGlucoseDeleteBody.
  ///
  /// In en, this message translates to:
  /// **'The value {value} mmol/L from {time} will be deleted — on this phone and on the server (sent once you are online).'**
  String recordHistoryManualGlucoseDeleteBody(String value, String time);

  /// No description provided for @recordHistoryManualGlucoseUpdated.
  ///
  /// In en, this message translates to:
  /// **'Value updated'**
  String get recordHistoryManualGlucoseUpdated;

  /// No description provided for @recordHistoryManualGlucoseDeletedDone.
  ///
  /// In en, this message translates to:
  /// **'Manual glucose deleted'**
  String get recordHistoryManualGlucoseDeletedDone;

  /// No description provided for @recordHistoryManualGlucoseChangePending.
  ///
  /// In en, this message translates to:
  /// **'The change is saved on this phone and waiting to be sent to the server.'**
  String get recordHistoryManualGlucoseChangePending;

  /// No description provided for @recordHistoryManualGlucoseNotEditable.
  ///
  /// In en, this message translates to:
  /// **'This record can no longer be edited (it was deleted or changed in the meantime).'**
  String get recordHistoryManualGlucoseNotEditable;

  /// No description provided for @poSmazaniZbytekTitulek.
  ///
  /// In en, this message translates to:
  /// **'Data left on this phone'**
  String get poSmazaniZbytekTitulek;

  /// No description provided for @poSmazaniZbytekText.
  ///
  /// In en, this message translates to:
  /// **'The account is deleted. This phone still holds: {popis}. They are not on any server. You can save them to a file, keep them on the phone, or delete them.'**
  String poSmazaniZbytekText(String popis);

  /// No description provided for @poSmazaniKarantena.
  ///
  /// In en, this message translates to:
  /// **'records from another server: {pocet}'**
  String poSmazaniKarantena(int pocet);

  /// No description provided for @poSmazaniKarantenaNevime.
  ///
  /// In en, this message translates to:
  /// **'records from another server (count unknown)'**
  String get poSmazaniKarantenaNevime;

  /// No description provided for @poSmazaniSyai.
  ///
  /// In en, this message translates to:
  /// **'saved Syai queue files: {pocet}'**
  String poSmazaniSyai(int pocet);

  /// No description provided for @poSmazaniSyaiNecitelne.
  ///
  /// In en, this message translates to:
  /// **'of which cannot be read or saved: {pocet}'**
  String poSmazaniSyaiNecitelne(int pocet);

  /// No description provided for @poSmazaniUlozit.
  ///
  /// In en, this message translates to:
  /// **'Save a copy'**
  String get poSmazaniUlozit;

  /// No description provided for @poSmazaniNechat.
  ///
  /// In en, this message translates to:
  /// **'Keep on phone'**
  String get poSmazaniNechat;

  /// No description provided for @poSmazaniSmazat.
  ///
  /// In en, this message translates to:
  /// **'Delete…'**
  String get poSmazaniSmazat;

  /// No description provided for @poSmazaniPotvrzeniTitulek.
  ///
  /// In en, this message translates to:
  /// **'Really delete?'**
  String get poSmazaniPotvrzeniTitulek;

  /// No description provided for @poSmazaniPotvrzeniText.
  ///
  /// In en, this message translates to:
  /// **'The data will be deleted from this phone for good. If you did not save a copy, you will not have them anywhere.'**
  String get poSmazaniPotvrzeniText;

  /// No description provided for @poSmazaniPotvrdit.
  ///
  /// In en, this message translates to:
  /// **'Delete'**
  String get poSmazaniPotvrdit;

  /// No description provided for @poSmazaniHotovo.
  ///
  /// In en, this message translates to:
  /// **'Data deleted from this phone'**
  String get poSmazaniHotovo;

  /// No description provided for @poSmazaniNejdeSmazat.
  ///
  /// In en, this message translates to:
  /// **'Some data could not be deleted and remains on the phone (files: {pocet}).'**
  String poSmazaniNejdeSmazat(int pocet);

  /// No description provided for @vsServerQrTlacitko.
  ///
  /// In en, this message translates to:
  /// **'Scan QR code'**
  String get vsServerQrTlacitko;

  /// No description provided for @vsServerQrTitulek.
  ///
  /// In en, this message translates to:
  /// **'Server QR code'**
  String get vsServerQrTitulek;

  /// No description provided for @vsServerQrNapoveda.
  ///
  /// In en, this message translates to:
  /// **'Point the camera at the QR code with the server address (you get it from the server administrator).'**
  String get vsServerQrNapoveda;

  /// No description provided for @vsServerQrPotvrzeniTitulek.
  ///
  /// In en, this message translates to:
  /// **'Use this server address?'**
  String get vsServerQrPotvrzeniTitulek;

  /// No description provided for @vsServerQrPotvrzeniText.
  ///
  /// In en, this message translates to:
  /// **'Scanned address: {origin}\n\nThe address will be filled in. It is saved only with “Save” — the app checks the server first.'**
  String vsServerQrPotvrzeniText(String origin);

  /// No description provided for @vsServerQrPouzit.
  ///
  /// In en, this message translates to:
  /// **'Use'**
  String get vsServerQrPouzit;

  /// No description provided for @vsServerQrNeniAdresa.
  ///
  /// In en, this message translates to:
  /// **'The QR code does not contain a server address (https://…).'**
  String get vsServerQrNeniAdresa;

  /// No description provided for @vsServerQrTajemstvi.
  ///
  /// In en, this message translates to:
  /// **'The QR code contains more than the server address (a path, parameters or login details), so the app will not use it. Ask the administrator for a QR code with the address only.'**
  String get vsServerQrTajemstvi;

  /// No description provided for @b9RezimTitle.
  ///
  /// In en, this message translates to:
  /// **'Dark / light mode'**
  String get b9RezimTitle;

  /// No description provided for @b9RezimTmavy.
  ///
  /// In en, this message translates to:
  /// **'Dark (default)'**
  String get b9RezimTmavy;

  /// No description provided for @b9RezimSvetly.
  ///
  /// In en, this message translates to:
  /// **'Light'**
  String get b9RezimSvetly;

  /// No description provided for @b9RezimSystem.
  ///
  /// In en, this message translates to:
  /// **'Follow phone settings'**
  String get b9RezimSystem;

  /// No description provided for @b9RezimPoznamka.
  ///
  /// In en, this message translates to:
  /// **'Glucose colours mean the same in both modes: low red, in range green, high yellow.'**
  String get b9RezimPoznamka;

  /// No description provided for @run9IdAplikaceNazev.
  ///
  /// In en, this message translates to:
  /// **'App ID and signing fingerprint'**
  String get run9IdAplikaceNazev;

  /// No description provided for @run9IdAplikaceId.
  ///
  /// In en, this message translates to:
  /// **'App ID: {id}'**
  String run9IdAplikaceId(String id);

  /// No description provided for @run9IdAplikaceOtisk.
  ///
  /// In en, this message translates to:
  /// **'Signing fingerprint (SHA-256): {otisk}'**
  String run9IdAplikaceOtisk(String otisk);

  /// No description provided for @run9IdAplikaceNevime.
  ///
  /// In en, this message translates to:
  /// **'unknown (the app could not read it)'**
  String get run9IdAplikaceNevime;

  /// No description provided for @run9IdAplikaceNapoveda.
  ///
  /// In en, this message translates to:
  /// **'Your server setup uses this fingerprint (password reset link). Tap to copy the ID and fingerprint.'**
  String get run9IdAplikaceNapoveda;

  /// No description provided for @run9IdAplikaceZkopirovano.
  ///
  /// In en, this message translates to:
  /// **'App ID and fingerprint copied'**
  String get run9IdAplikaceZkopirovano;

  /// No description provided for @p6Titulek.
  ///
  /// In en, this message translates to:
  /// **'Report a problem'**
  String get p6Titulek;

  /// No description provided for @p6Popis.
  ///
  /// In en, this message translates to:
  /// **'A technical package without health data – you review it and send it yourself'**
  String get p6Popis;

  /// No description provided for @p6Uvod.
  ///
  /// In en, this message translates to:
  /// **'The app prepares a technical package for reporting an error. Nothing is sent automatically: review the whole content below and then send it yourself by email or another app.'**
  String get p6Uvod;

  /// No description provided for @p6CoNeobsahuje.
  ///
  /// In en, this message translates to:
  /// **'It contains only the app version, phone model, Android version and anonymized error lines. It contains no glucose values, doses, meals, names, emails, server address or access keys. Anonymization may not be perfect – that is why you see a preview.'**
  String get p6CoNeobsahuje;

  /// No description provided for @p6Nahled.
  ///
  /// In en, this message translates to:
  /// **'Preview of the whole content'**
  String get p6Nahled;

  /// No description provided for @p6Prohlednuto.
  ///
  /// In en, this message translates to:
  /// **'I have reviewed the preview and it contains no personal or health data'**
  String get p6Prohlednuto;

  /// No description provided for @p6OdeslatEmailem.
  ///
  /// In en, this message translates to:
  /// **'Send by email to {email}'**
  String p6OdeslatEmailem(String email);

  /// No description provided for @p6Sdilet.
  ///
  /// In en, this message translates to:
  /// **'Share via another app'**
  String get p6Sdilet;

  /// No description provided for @p6Predmet.
  ///
  /// In en, this message translates to:
  /// **'GlucoBite – problem report'**
  String get p6Predmet;

  /// No description provided for @p6EmailUvod.
  ///
  /// In en, this message translates to:
  /// **'Please describe what happened and when (without glucose values, doses and names):'**
  String get p6EmailUvod;

  /// No description provided for @p6EmailNejde.
  ///
  /// In en, this message translates to:
  /// **'No email app opened. Choose an app in the share sheet, address: {email}'**
  String p6EmailNejde(String email);

  /// No description provided for @reportDosahNadpis.
  ///
  /// In en, this message translates to:
  /// **'Your doctor probably can\'t open the link'**
  String get reportDosahNadpis;

  /// No description provided for @reportDosahDuvodTailnet.
  ///
  /// In en, this message translates to:
  /// **'The server address is in your Tailscale network. Only devices signed in to your Tailscale network can open the link — a doctor outside it cannot.'**
  String get reportDosahDuvodTailnet;

  /// No description provided for @reportDosahDuvodTsNet.
  ///
  /// In en, this message translates to:
  /// **'The server address ends with .ts.net (Tailscale network). A doctor outside your Tailscale network can\'t open the link — unless you have Tailscale Funnel turned on.'**
  String get reportDosahDuvodTsNet;

  /// No description provided for @reportDosahDuvodDomaciSit.
  ///
  /// In en, this message translates to:
  /// **'The server address is in a home or local network. Only devices on the same network can open the link — a doctor outside it cannot.'**
  String get reportDosahDuvodDomaciSit;

  /// No description provided for @reportDosahDuvodBezAdresy.
  ///
  /// In en, this message translates to:
  /// **'The link contains no server address (the server administrator hasn\'t set a public address), so your doctor can\'t open it on their own.'**
  String get reportDosahDuvodBezAdresy;

  /// No description provided for @reportDosahPdfKroky.
  ///
  /// In en, this message translates to:
  /// **'Send your doctor a PDF instead:\n1. Open the report in the browser (button below).\n2. In the report, tap “Tisknout / Uložit PDF” (Print / Save PDF), or in the browser menu Share → Print.\n3. Choose “Save as PDF” as the printer.\n4. Check that the PDF contains the charts and send it to your doctor by e-mail.\nThe PDF contains your health data — send it only to your doctor.'**
  String get reportDosahPdfKroky;

  /// No description provided for @sensorSyaiHcTitle.
  ///
  /// In en, this message translates to:
  /// **'Health Connect'**
  String get sensorSyaiHcTitle;

  /// No description provided for @sensorSyaiHcInfo.
  ///
  /// In en, this message translates to:
  /// **'For now the Syai app sends readings directly only to another open-source insulin management system, so GlucoBite reads them from Health Connect. Syai writes them there with a delay of about 2–5 minutes. This is a temporary solution until Syai adds sharing with other apps.'**
  String get sensorSyaiHcInfo;

  /// No description provided for @sensorSyaiHcPovolit.
  ///
  /// In en, this message translates to:
  /// **'Allow reading from Health Connect'**
  String get sensorSyaiHcPovolit;

  /// No description provided for @sensorSyaiHcOk.
  ///
  /// In en, this message translates to:
  /// **'Reading from Health Connect is allowed ✅'**
  String get sensorSyaiHcOk;

  /// No description provided for @sensorSyaiHcChybiGlukoza.
  ///
  /// In en, this message translates to:
  /// **'Permission to read glucose from Health Connect is missing — without it Syai readings will not arrive.'**
  String get sensorSyaiHcChybiGlukoza;

  /// No description provided for @sensorSyaiHcChybiPozadi.
  ///
  /// In en, this message translates to:
  /// **'Permission for background reading is missing — readings arrive only while the app is open, and alarms will not run from them while it is closed.'**
  String get sensorSyaiHcChybiPozadi;

  /// No description provided for @sensorSyaiHcPozadiNeumi.
  ///
  /// In en, this message translates to:
  /// **'Health Connect on this phone cannot read in the background — Syai readings arrive only while the app is open, and alarms will not run from them while it is closed. Update Health Connect (Play Store) and come back here.'**
  String get sensorSyaiHcPozadiNeumi;

  /// No description provided for @sensorSyaiHcNedostupne.
  ///
  /// In en, this message translates to:
  /// **'Health Connect is not available on this phone — Syai readings will not arrive.'**
  String get sensorSyaiHcNedostupne;

  /// No description provided for @sensorSyaiHcNevime.
  ///
  /// In en, this message translates to:
  /// **'The Health Connect status could not be determined.'**
  String get sensorSyaiHcNevime;

  /// No description provided for @sensorSyaiHcPosledniCteni.
  ///
  /// In en, this message translates to:
  /// **'Last read from Health Connect: {cas}'**
  String sensorSyaiHcPosledniCteni(String cas);

  /// No description provided for @sensorSyaiHcChybaCteni.
  ///
  /// In en, this message translates to:
  /// **'The last read from Health Connect failed ({druh}). It will be retried in 5 minutes.'**
  String sensorSyaiHcChybaCteni(String druh);

  /// No description provided for @darovaniKartaTitulek.
  ///
  /// In en, this message translates to:
  /// **'Would you like to help diabetes research?'**
  String get darovaniKartaTitulek;

  /// No description provided for @darovaniKartaText.
  ///
  /// In en, this message translates to:
  /// **'You can voluntarily donate your data for research. It is entirely up to you – the app works the same without it, and you can withdraw at any time.'**
  String get darovaniKartaText;

  /// No description provided for @darovaniKartaZjistit.
  ///
  /// In en, this message translates to:
  /// **'Learn more'**
  String get darovaniKartaZjistit;

  /// No description provided for @darovaniKartaTedNe.
  ///
  /// In en, this message translates to:
  /// **'Not now'**
  String get darovaniKartaTedNe;

  /// No description provided for @darovaniKartaNikdy.
  ///
  /// In en, this message translates to:
  /// **'Don\'t ask again'**
  String get darovaniKartaNikdy;

  /// No description provided for @f9BalicekOdeslanNaServeruNeni.
  ///
  /// In en, this message translates to:
  /// **'The package is in the research drop box. It was deleted from your server after sending, so it can no longer be viewed or downloaded.'**
  String get f9BalicekOdeslanNaServeruNeni;

  /// No description provided for @privacyLoading.
  ///
  /// In en, this message translates to:
  /// **'Loading the policy from the server…'**
  String get privacyLoading;

  /// No description provided for @privacyErrorNotProvided.
  ///
  /// In en, this message translates to:
  /// **'This server does not provide a privacy policy yet (older server version).'**
  String get privacyErrorNotProvided;

  /// No description provided for @privacyErrorUnavailable.
  ///
  /// In en, this message translates to:
  /// **'The policy could not be loaded from the server (no connection or server error).'**
  String get privacyErrorUnavailable;

  /// No description provided for @privacyRetry.
  ///
  /// In en, this message translates to:
  /// **'Try again'**
  String get privacyRetry;

  /// No description provided for @privacyController.
  ///
  /// In en, this message translates to:
  /// **'Data controller'**
  String get privacyController;

  /// No description provided for @privacyVersionUpdated.
  ///
  /// In en, this message translates to:
  /// **'Version {version} · updated {date}'**
  String privacyVersionUpdated(String version, String date);

  /// No description provided for @mealBolusZeroDoseFallback.
  ///
  /// In en, this message translates to:
  /// **'0 U — no more insulin needed.'**
  String get mealBolusZeroDoseFallback;

  /// No description provided for @mealKorekceRadek.
  ///
  /// In en, this message translates to:
  /// **'Correction ({current} → correction target {target})'**
  String mealKorekceRadek(String current, String target);

  /// No description provided for @mealUsdaFiberText.
  ///
  /// In en, this message translates to:
  /// **'Carbs including fibre (USDA) — check the label.'**
  String get mealUsdaFiberText;

  /// No description provided for @mealGlucometerBox.
  ///
  /// In en, this message translates to:
  /// **'🩸 Calculated from the glucose meter ({time}): {value} mmol/L — no trend.\nWhether you are falling or rising cannot be told from a single reading — only the next reading will show.'**
  String mealGlucometerBox(String time, String value);

  /// No description provided for @mealInfoRowGlucometer.
  ///
  /// In en, this message translates to:
  /// **'Glucose meter: {glucose} mmol/L  IOB: {iob} U  Trend: none'**
  String mealInfoRowGlucometer(String glucose, String iob);

  /// No description provided for @mealHistoryInformative.
  ///
  /// In en, this message translates to:
  /// **'📊 From history: only {count} doses — for information only so far'**
  String mealHistoryInformative(String count);

  /// No description provided for @mealCapTitleCritical.
  ///
  /// In en, this message translates to:
  /// **'The dose was cut by the safety cap'**
  String get mealCapTitleCritical;

  /// No description provided for @mealCapTitleWarning.
  ///
  /// In en, this message translates to:
  /// **'Large dose — check your input'**
  String get mealCapTitleWarning;

  /// No description provided for @mealCapTitleAdjusted.
  ///
  /// In en, this message translates to:
  /// **'Dose adjusted'**
  String get mealCapTitleAdjusted;

  /// No description provided for @mealHistoryNotEvaluated.
  ///
  /// In en, this message translates to:
  /// **'not evaluated'**
  String get mealHistoryNotEvaluated;

  /// No description provided for @mealHistorySuccess.
  ///
  /// In en, this message translates to:
  /// **'success rate {pct} %'**
  String mealHistorySuccess(String pct);

  /// No description provided for @mealHistoryLine.
  ///
  /// In en, this message translates to:
  /// **'History: {total}×, {success}'**
  String mealHistoryLine(String total, String success);

  /// No description provided for @mealHistoryCannotAssess.
  ///
  /// In en, this message translates to:
  /// **'({count}× cannot be assessed)'**
  String mealHistoryCannotAssess(String count);

  /// No description provided for @mealHistoryNegative.
  ///
  /// In en, this message translates to:
  /// **'📊 History would give {units} U — for information only (few doses); the dose follows the calculation from grams.'**
  String mealHistoryNegative(String units);

  /// No description provided for @mealIsfUsed.
  ///
  /// In en, this message translates to:
  /// **'📐 Calculated with {desc}'**
  String mealIsfUsed(String desc);

  /// No description provided for @mealIobCapWarning.
  ///
  /// In en, this message translates to:
  /// **'⚠️ You have a lot of active insulin on board — consider the dose carefully.'**
  String get mealIobCapWarning;

  /// No description provided for @mealIobCapWarningWithIob.
  ///
  /// In en, this message translates to:
  /// **'⚠️ You have a lot of active insulin on board ({iob} U) — consider the dose carefully.'**
  String mealIobCapWarningWithIob(String iob);

  /// No description provided for @mealIobCapPrefilled.
  ///
  /// In en, this message translates to:
  /// **'The capped number is prefilled.'**
  String get mealIobCapPrefilled;

  /// No description provided for @mealIobCapPrefilledWithLimit.
  ///
  /// In en, this message translates to:
  /// **'The capped number is prefilled (active insulin + dose at most {cap} U = 40 % of the daily dose).'**
  String mealIobCapPrefilledWithLimit(String cap);

  /// No description provided for @mealIobCapHide.
  ///
  /// In en, this message translates to:
  /// **'Hide the calculated dose'**
  String get mealIobCapHide;

  /// No description provided for @mealIobCapShow.
  ///
  /// In en, this message translates to:
  /// **'Show the calculated dose (without cap)'**
  String get mealIobCapShow;

  /// No description provided for @mealGuardrailHintCapButton.
  ///
  /// In en, this message translates to:
  /// **'{hint} — the button above shows the calculated dose without the cap'**
  String mealGuardrailHintCapButton(String hint);

  /// No description provided for @mealNoDataGlucometerLine.
  ///
  /// In en, this message translates to:
  /// **'IOB: {iob} U\nGlucose meter: {glucose} mmol/L (no trend)'**
  String mealNoDataGlucometerLine(String iob, String glucose);

  /// No description provided for @mealConflictTitle.
  ///
  /// In en, this message translates to:
  /// **'CGM and glucose meter differ'**
  String get mealConflictTitle;

  /// No description provided for @mealConflictValues.
  ///
  /// In en, this message translates to:
  /// **'CGM: {cgm} mmol/L ({cgmTime})\nGlucose meter: {glu} mmol/L ({gluTime})'**
  String mealConflictValues(
      String cgm, String cgmTime, String glu, String gluTime);

  /// No description provided for @mealConflictChoose.
  ///
  /// In en, this message translates to:
  /// **'Choose which value to calculate the dose from. Without a choice I will not suggest a dose.'**
  String get mealConflictChoose;

  /// No description provided for @mealConflictUseGlucometer.
  ///
  /// In en, this message translates to:
  /// **'Use the glucose meter ({value}) — no trend'**
  String mealConflictUseGlucometer(String value);

  /// No description provided for @mealConflictUseCgm.
  ///
  /// In en, this message translates to:
  /// **'Use CGM ({value})'**
  String mealConflictUseCgm(String value);

  /// No description provided for @mealNoGlucoseMeasure.
  ///
  /// In en, this message translates to:
  /// **'Measure your glucose with a meter and enter it manually — a reading from the last 15 minutes will then be used for the calculation (without trend). Without a current value we will not suggest a dose.'**
  String get mealNoGlucoseMeasure;

  /// No description provided for @mealSavedOffline.
  ///
  /// In en, this message translates to:
  /// **'Meal saved — it will sync once the server is available. No bolus suggestion is available.'**
  String get mealSavedOffline;

  /// No description provided for @mealHistoryOccurrencesButton.
  ///
  /// In en, this message translates to:
  /// **'Past occurrences'**
  String get mealHistoryOccurrencesButton;

  /// No description provided for @mealNoHistoryOccurrences.
  ///
  /// In en, this message translates to:
  /// **'There are no past occurrences of this meal yet.'**
  String get mealNoHistoryOccurrences;

  /// No description provided for @mealHistoryOfThisMeal.
  ///
  /// In en, this message translates to:
  /// **'History of this meal'**
  String get mealHistoryOfThisMeal;

  /// No description provided for @mealNoOccurrencesYet.
  ///
  /// In en, this message translates to:
  /// **'No occurrences of this meal yet.'**
  String get mealNoOccurrencesYet;

  /// No description provided for @mealShowAllWithChart.
  ///
  /// In en, this message translates to:
  /// **'Show all ({count}) with chart'**
  String mealShowAllWithChart(String count);

  /// No description provided for @mealShowWithChart.
  ///
  /// In en, this message translates to:
  /// **'Show with chart'**
  String get mealShowWithChart;

  /// No description provided for @profileCorrectionTargetTitle.
  ///
  /// In en, this message translates to:
  /// **'Correction target'**
  String get profileCorrectionTargetTitle;

  /// No description provided for @profileCorrectionTargetSource.
  ///
  /// In en, this message translates to:
  /// **'Set the value according to your doctor\'s advice.'**
  String get profileCorrectionTargetSource;

  /// No description provided for @profileCorrectionTargetDesc.
  ///
  /// In en, this message translates to:
  /// **'The app calculates every correction towards this value — after meals, fasting and at night. If you do not set it, the middle of your target range is used (now {mid} mmol/L).'**
  String profileCorrectionTargetDesc(String mid);

  /// No description provided for @korekceNoServerResult.
  ///
  /// In en, this message translates to:
  /// **'I cannot calculate the correction right now — the server sent no result. Try again or decide yourself.'**
  String get korekceNoServerResult;

  /// No description provided for @korekceCalcFailed.
  ///
  /// In en, this message translates to:
  /// **'The correction could not be calculated ({reason}). Try again.'**
  String korekceCalcFailed(String reason);

  /// No description provided for @lluMissingCredentialsMessage.
  ///
  /// In en, this message translates to:
  /// **'LibreLinkUp login details are missing.'**
  String get lluMissingCredentialsMessage;

  /// No description provided for @lluPatientChoiceCancelledMessage.
  ///
  /// In en, this message translates to:
  /// **'Nothing was saved — the account will not connect without choosing a person.'**
  String get lluPatientChoiceCancelledMessage;

  /// No description provided for @lluSelectionRequiredError.
  ///
  /// In en, this message translates to:
  /// **'The LibreLinkUp account follows more people — choose whom GlucoBite should follow (Menu → Sensor → Libre).'**
  String get lluSelectionRequiredError;

  /// No description provided for @lluPatientNotFoundError.
  ///
  /// In en, this message translates to:
  /// **'The chosen person is not in this LibreLinkUp account.'**
  String get lluPatientNotFoundError;

  /// No description provided for @lluPatientMissingError.
  ///
  /// In en, this message translates to:
  /// **'The followed person is no longer in the LibreLinkUp account — data are not used. Connect the account again and choose the person.'**
  String get lluPatientMissingError;

  /// No description provided for @invalidPositiveNumber.
  ///
  /// In en, this message translates to:
  /// **'Enter a positive number, e.g. 0.5'**
  String get invalidPositiveNumber;

  /// No description provided for @rescueDeletedElsewhereTitle.
  ///
  /// In en, this message translates to:
  /// **'A hypo treatment record was deleted elsewhere'**
  String get rescueDeletedElsewhereTitle;

  /// No description provided for @rescueDeletedElsewhereBody.
  ///
  /// In en, this message translates to:
  /// **'The hypoglycaemia treatment record from {when}{grams} was deleted on another device (e.g. on the web), so it also disappeared from the phone. If this was not your intention, record the treatment again.'**
  String rescueDeletedElsewhereBody(String when, String grams);

  /// No description provided for @sensorGenericLabel.
  ///
  /// In en, this message translates to:
  /// **'Sensor'**
  String get sensorGenericLabel;

  /// No description provided for @sensorReminderWhatLastDay.
  ///
  /// In en, this message translates to:
  /// **'last day left'**
  String get sensorReminderWhatLastDay;

  /// No description provided for @sensorReminderWhatDays.
  ///
  /// In en, this message translates to:
  /// **'{days} days left'**
  String sensorReminderWhatDays(String days);

  /// No description provided for @sensorReminderTitleMulti.
  ///
  /// In en, this message translates to:
  /// **'🩹 {label} — {what}'**
  String sensorReminderTitleMulti(String label, String what);

  /// No description provided for @sensorReminderTitleLastDay.
  ///
  /// In en, this message translates to:
  /// **'🩹 Last day left on the sensor'**
  String get sensorReminderTitleLastDay;

  /// No description provided for @sensorReminderTitleDays.
  ///
  /// In en, this message translates to:
  /// **'🩹 {days} days left on the sensor'**
  String sensorReminderTitleDays(String days);

  /// No description provided for @sensorReminderBody.
  ///
  /// In en, this message translates to:
  /// **'Ends {end}. Going somewhere? Take a spare sensor with you.'**
  String sensorReminderBody(String end);

  /// No description provided for @needleReminderTitle.
  ///
  /// In en, this message translates to:
  /// **'🪡 Consider changing the needle'**
  String get needleReminderTitle;

  /// No description provided for @needleReminderBody.
  ///
  /// In en, this message translates to:
  /// **'Pen “{pen}”: {count} injections (limit {max}). A blunt needle hurts more and doses worse — consider changing it.'**
  String needleReminderBody(String pen, String count, String max);

  /// No description provided for @cartridgeChangeNotSavedTitle.
  ///
  /// In en, this message translates to:
  /// **'🛢 The cartridge change was NOT recorded'**
  String get cartridgeChangeNotSavedTitle;

  /// No description provided for @needleChangeNotSavedTitle.
  ///
  /// In en, this message translates to:
  /// **'🪡 The needle change was NOT recorded'**
  String get needleChangeNotSavedTitle;

  /// No description provided for @cartridgeChangeNotSavedBody.
  ///
  /// In en, this message translates to:
  /// **'The app no longer has the cartridge change button in the notification, so nothing changed for the pen{pen}. If you changed the cartridge, confirm it on the pens screen — tap here.'**
  String cartridgeChangeNotSavedBody(String pen);

  /// No description provided for @needleChangeNotSavedBody.
  ///
  /// In en, this message translates to:
  /// **'The app no longer has the needle change button in the notification, so nothing changed for the pen{pen}. If you changed the needle, confirm it on the pens screen — tap here.'**
  String needleChangeNotSavedBody(String pen);

  /// No description provided for @doseSnoozeNotConvertedTitle.
  ///
  /// In en, this message translates to:
  /// **'💉 The snoozed dose reminder was NOT carried over'**
  String get doseSnoozeNotConvertedTitle;

  /// No description provided for @doseSnoozeNotConvertedBody.
  ///
  /// In en, this message translates to:
  /// **'Before the update you pressed “Snooze” in the notification, but more than 3 hours have passed since the planned time, so the app does not send the reminder again (there would be a risk of a double dose). Check whether your dose is recorded; tap to open dose entry.'**
  String get doseSnoozeNotConvertedBody;

  /// No description provided for @doseFromNotificationNotSavedTitle.
  ///
  /// In en, this message translates to:
  /// **'💉 The dose from the notification was NOT saved'**
  String get doseFromNotificationNotSavedTitle;

  /// No description provided for @doseFromNotificationNotSavedBody.
  ///
  /// In en, this message translates to:
  /// **'The app no longer has the “Save dose” button in the notification{when}, so nothing was recorded. If you injected the dose, please record it in the app — tap here.'**
  String doseFromNotificationNotSavedBody(String when);

  /// No description provided for @settingsConsentsTile.
  ///
  /// In en, this message translates to:
  /// **'Consents and data privacy'**
  String get settingsConsentsTile;

  /// No description provided for @settingsConsentsTileSub.
  ///
  /// In en, this message translates to:
  /// **'Manage how your data is used'**
  String get settingsConsentsTileSub;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'The GlucoBite widget must be on your watch first. It is NOT in the Connect IQ store yet, so it cannot be downloaded — it is loaded onto the watch by cable from a computer, and only for selected models. So for now it is not for everyone. If nobody has loaded it for you, pairing will not work yet; write to us.'**
  String get garminPairNeedWidget;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'The rest of the app — glucose, insulin and alerts — works without a Garmin watch too.'**
  String get garminPairRestWorks;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Open the GlucoBite widget on your watch.'**
  String get garminPairStep1;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'An eight-character code appears on the display.'**
  String get garminPairStep2;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Type it into the field below and tap Pair.'**
  String get garminPairStep3;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'The code is valid for 5 minutes. When it expires, show a new one on the watch.'**
  String get garminPairCodeValidity;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Hypoglycaemia risk'**
  String get notifHypoRiskTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'CGM + IOB + Body Battery + Stress'**
  String get notifHypoRiskSubtitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Combines several factors at once: CGM trend, insulin on board (IOB), Body Battery and stress. Alert at a score ≥ 70/100. At most once per 30 min.\n⚕️ This is not a medical tool.'**
  String get notifHypoRiskDesc;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Night-time hypo pattern'**
  String get notifNightHypoPatternTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Evening bolus → night-time hypoglycaemia'**
  String get notifNightHypoPatternSubtitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Analyses 14 days of history: if an evening bolus (18–22 h) preceded night-time hypoglycaemia within 3 hours at least twice, it shows a warning. At most once per 24 h.\n⚕️ This is not a medical tool.'**
  String get notifNightHypoPatternDesc;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Pizza effect reminders'**
  String get notifPizzaTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Second dose for meals with delayed absorption'**
  String get notifPizzaSubtitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'After you confirm a meal with the pizza effect, it sets a reminder for the recommended second dose.\n⚠️ This is not a medical tool.'**
  String get notifPizzaDesc;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Predictive hypo warning'**
  String get notifHypoPredictionTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'CGM trend + IOB → prediction 30 min ahead'**
  String get notifHypoPredictionSubtitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Alerts you if the CGM trend and insulin on board point to a risk of hypoglycaemia in the next 30 minutes. At most once per 30 min.\n⚠️ This is not a medical tool.'**
  String get notifHypoPredictionDesc;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Post-meal check'**
  String get notifPostMealSection;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'🍽 CGM check 2 h after a meal'**
  String get notifPostMealTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Alerts you if CGM after a meal is out of range (high, falling or hypo)'**
  String get notifPostMealSubtitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Alert threshold:'**
  String get notifPostMealThresholdLabel;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'The alert comes 2 h after a meal if CGM > {value} mmol/L.'**
  String notifPostMealThresholdDesc(String value);

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Recommendation: conservative 7.5 | standard 10.0'**
  String get notifPostMealRecommendation;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Interval:'**
  String get notifBpIntervalLabel;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'{count} days'**
  String notifBpIntervalDays(int count);

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Reminder time:'**
  String get notifReminderTimeLabel;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Insulin dose reminder'**
  String get notifDoseReminderSection;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Daily dose reminder'**
  String get notifDoseReminderTitle;

  /// APK 1.48.0 (19. 11. 2026, R2/R3 sladění s webem): dřív natvrdo v kódu.
  ///
  /// In en, this message translates to:
  /// **'Reminds you to inject insulin at the set time'**
  String get notifDoseReminderSubtitle;

  /// No description provided for @z6PruhInfo.
  ///
  /// In en, this message translates to:
  /// **'No sensor is signed in on this phone ({zdroje}) — readings come only from the server with a delay, and alarms are calculated from them. For real-time readings, sign in: Menu → Sensor'**
  String z6PruhInfo(String zdroje);

  /// No description provided for @z6PruhPoplach.
  ///
  /// In en, this message translates to:
  /// **'No sensor is signed in ({zdroje}) — real-time readings and alarms are not working. Sign in: Menu → Sensor'**
  String z6PruhPoplach(String zdroje);

  /// No description provided for @z6NotifInfo.
  ///
  /// In en, this message translates to:
  /// **'No sensor is signed in on this phone ({zdroje}) — readings come only from the server with a delay, and alarms are calculated from them. For real-time readings, sign in: Menu → Sensor.'**
  String z6NotifInfo(String zdroje);

  /// No description provided for @z6NotifPoplach.
  ///
  /// In en, this message translates to:
  /// **'No sensor is signed in ({zdroje}) — real-time readings and alarms are not working. Sign in: Menu → Sensor.'**
  String z6NotifPoplach(String zdroje);

  /// No description provided for @z6ZdrojeSpojka.
  ///
  /// In en, this message translates to:
  /// **'or'**
  String get z6ZdrojeSpojka;
}

class _AppLocalizationsDelegate
    extends LocalizationsDelegate<AppLocalizations> {
  const _AppLocalizationsDelegate();

  @override
  Future<AppLocalizations> load(Locale locale) {
    return SynchronousFuture<AppLocalizations>(lookupAppLocalizations(locale));
  }

  @override
  bool isSupported(Locale locale) =>
      <String>['cs', 'en', 'sk'].contains(locale.languageCode);

  @override
  bool shouldReload(_AppLocalizationsDelegate old) => false;
}

AppLocalizations lookupAppLocalizations(Locale locale) {
  // Lookup logic when only language code is specified.
  switch (locale.languageCode) {
    case 'cs':
      return AppLocalizationsCs();
    case 'en':
      return AppLocalizationsEn();
    case 'sk':
      return AppLocalizationsSk();
  }

  throw FlutterError(
      'AppLocalizations.delegate failed to load unsupported locale "$locale". This is likely '
      'an issue with the localizations generation tool. Please file an issue '
      'on GitHub with a reproducible sample app and the gen-l10n configuration '
      'that was used.');
}
