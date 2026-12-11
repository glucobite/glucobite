import 'package:flutter_local_notifications/flutter_local_notifications.dart';

/// 🍽️ U12 / D1 A (majitel 18. 10. 2026, nález B14 zkušebny U11): JEDINÝ
/// zdroj kanálů upozornění „po jídle" pro OBĚ cesty — popředí
/// (`NotificationService.showPostMealAlert`) i pozadí (`BackgroundCgmService`).
///
/// PROČ: pozadí do 18. 10. posílalo upozornění po jídle (i úroveň `hypo`!) na
/// kanál trvalé notifikace služby `cgm_foreground` (Importance.low ⇒ bez
/// zvuku). Android navíc vlastnosti kanálu zafixuje podle toho, KDO ho založí
/// první — dvě různé definice téhož ID by tichý stav mohly zakonzervovat.
/// ⇒ Obě cesty berou kanál odsud, takže ID, název, popis, důležitost
/// i priorita jsou vždy stejné.
///
/// ⛔ Texty upozornění (titulek, tělo) se tu neřeší (B13 = rozhodnutí
/// majitele). ⛔ Opožděné záznamy mají vlastní tichý kanál `post_meal_late`
/// (beze změny, mimo tenhle soubor).
/// Čistá data bez I/O ⇒ bezpečné v jakémkoli isolátu.
class PostMealKanal {
  const PostMealKanal({
    required this.id,
    required this.nazev,
    required this.popis,
    required this.importance,
    required this.priority,
    required this.vibrace,
  });

  final String id;
  final String nazev;
  final String popis;
  final Importance importance;
  final Priority priority;

  /// Vibrace jako v popředí (jen u `hypo`).
  final bool vibrace;

  /// Definice kanálu pro `createNotificationChannel`.
  AndroidNotificationChannel get androidKanal => AndroidNotificationChannel(
        id,
        nazev,
        description: popis,
        importance: importance,
      );
}

const PostMealKanal kPostMealKanalHypo = PostMealKanal(
  id: 'post_meal_hypo',
  nazev: 'Po jídle — hypoglykémie',
  popis: 'Kritické upozornění když je CGM pod 3.9 mmol/L '
      'po jídle',
  importance: Importance.high,
  priority: Priority.high,
  vibrace: true,
);

const PostMealKanal kPostMealKanalLow = PostMealKanal(
  id: 'post_meal_low',
  nazev: 'Po jídle — blíží se hypo',
  popis: 'Upozornění když CGM klesá pod 4.5 mmol/L '
      'po jídle',
  importance: Importance.defaultImportance,
  priority: Priority.defaultPriority,
  vibrace: false,
);

const PostMealKanal kPostMealKanalHigh = PostMealKanal(
  id: 'post_meal_high',
  nazev: 'Po jídle — vysoká glykémie',
  popis: 'Upozornění 2h po jídle když je CGM nad '
      '10 mmol/L',
  importance: Importance.defaultImportance,
  priority: Priority.defaultPriority,
  vibrace: false,
);

/// Kanál podle úrovně ze serveru (`hypo` / `low` / `high`). Neznámá úroveň
/// ⇒ `high` — stejně jako `default` větev v popředí.
PostMealKanal postMealKanal(String alertLevel) => switch (alertLevel) {
      'hypo' => kPostMealKanalHypo,
      'low' => kPostMealKanalLow,
      _ => kPostMealKanalHigh,
    };
