/// 🤖 U5-6 (12. 10. 2026): konstanty AI asistenta katalogu (Responses API
/// přes plán ChatGPT uživatele). Návrh `docs/NAVRH-U5-AI-ASISTENT-SIWC-2026-10.md`
/// §2 + rozhodnutí majitele 11. 10. 2026 (50 položek na odpověď, web search
/// ano, model vybírá appka); limit dotazů 300 / 24 h (U6-3, majitel
/// 13. 10. 2026; dřív 50).
abstract final class AsistentKonstanty {
  static const String modelsUrl = 'https://api.openai.com/v1/models';
  static const String responsesUrl = 'https://api.openai.com/v1/responses';

  /// „Spravovat využití" — ChatGPT → Nastavení → Využití (✅ docs SIWC
  /// „Errors and recovery", 12. 10. 2026).
  static const String spravovatVyuzitiUrl =
      'https://chatgpt.com/settings/usage';

  /// Místní pojistka: max dotazů za klouzavé okno.
  /// 🔴 U6-3 (majitel 13. 10. 2026): 300 (dřív 50 — při přejímacím testu
  /// došel). Text hlášky bere číslo odsud (`u5ErrMistniLimit(max)`).
  static const int maxDotazu = 300;
  static const Duration oknoLimitu = Duration(hours: 24);

  /// Max položek z jedné odpovědi (zbytek ⇒ hláška „zobrazeno prvních 50").
  static const int maxPolozek = 50;

  /// Časový limit jedné odpovědi (celý stream).
  static const Duration limitOdpovedi = Duration(seconds: 120);

  /// Seznam modelů se kešuje (v paměti) na 24 h.
  static const Duration platnostModelu = Duration(hours: 24);

  /// Historie konverzace v `input` (jen text, jen v paměti obrazovky).
  static const int maxTahuHistorie = 6;

  static const int maxDelkaDotazu = 2000;

  /// 📸 U6-5: max velikost přiložené fotky (po zmenšení výběrem /
  /// převodu U6-8).
  /// Větší ⇒ `AsistentDuvod.fotkaVelka` (DK11), ⛔ nic se neodešle.
  static const int maxBajtuFotky = 1500000;

  /// 📸 U6-5: zmenšení při výběru (jako fotky katalogu).
  static const double maxStranaFotky = 1280;
  static const int kvalitaFotky = 85;

  /// 📸 U6-8: převod jiného formátu (HEIF/HEIC, BMP …) nebo příliš velké
  /// fotky na PNG — delší strana postupně, dokud se nevejde do
  /// [maxBajtuFotky].
  static const List<int> stranyPrevoduFotky = <int>[1280, 1024, 800, 640];

  /// 503 (limit nejde ověřit) ⇒ max 2 automatická opakování (návrh §2.7).
  static const List<Duration> cekaniPri503 = <Duration>[
    Duration(seconds: 2),
    Duration(seconds: 8),
  ];

  static const String jmenoNamespace = 'glucobite';
  static const String jmenoFunkce = 'navrhni_polozky';

  /// ❔ Upřednostněné modely (levný schopný). Přesné názvy modelů dostupných
  /// přes plán ChatGPT docs neuvádějí ⇒ ověří prototyp. Když žádný není
  /// v seznamu, vezme se první „mini" (ne codex / nano), jinak PRVNÍ model
  /// seznamu (pořadí serveru).
  static const List<String> preferovaneModely = <String>[
    'gpt-5.4-mini',
    'gpt-5.2-mini',
    'gpt-5.1-mini',
    'gpt-5-mini',
  ];

  /// ⛔ Pole, která trasa plánu ChatGPT odmítá (preview-limitations,
  /// 12. 10. 2026) + `previous_response_id`. Hlídá test těla požadavku.
  static const Set<String> zakazanaPole = <String>{
    'background',
    'conversation',
    'max_output_tokens',
    'max_tool_calls',
    'metadata',
    'moderation',
    'multi_agent',
    'prompt',
    'prompt_cache_retention',
    'safety_identifier',
    'temperature',
    'top_logprobs',
    'top_p',
    'truncation',
    'user',
    'previous_response_id',
  };
}
