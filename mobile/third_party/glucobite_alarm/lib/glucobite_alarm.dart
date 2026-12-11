// ⭐ 1.50.0 (majitel 26. 11. 2026: „ano 1.50.0“): vlastní přehrávač alarmu
// nízké glykémie pro „hraje dokola“.
//
// PROČ: zvuk upozornění hraje Android a v jednu chvíli jen JEDEN — každé nové
// upozornění se zvukem (i z cizí aplikace) smyčku FLAG_INSISTENT zastavilo
// (ostrý telefon 26. 11.: „jakmile … přijde nějaká jiná i z jiné aplikace →
// tuhle to přeruší“). Tady hraje zvuk budíku (USAGE_ALARM) sama aplikace.
//
// ⛔ Nikdy nehází: chyba / chybějící platforma ⇒ `start` vrátí false a volající
//    zobrazí upozornění POSTARU (se zvukem) — alarm nesmí zmlknout kvůli chybě.
import 'package:flutter/services.dart';

class GlucobiteAlarm {
  GlucobiteAlarm._();

  static const MethodChannel _kanal = MethodChannel('com.glucobite/alarm_player');

  /// Spustí smyčku zvuku budíku + vibrace. Sama skončí po [mez], nebo když
  /// upozornění [idUpozorneni] zmizí z lišty (klepnutí / odsunutí).
  /// Vrací true jen když zvuk OPRAVDU hraje.
  static Future<bool> start({required int idUpozorneni, required Duration mez}) async {
    try {
      final hraje = await _kanal.invokeMethod<bool>('start', <String, dynamic>{
        'notificationId': idUpozorneni,
        'maxMs': mez.inMilliseconds,
      });
      return hraje ?? false;
    } catch (_) {
      return false;
    }
  }

  /// Zastaví zvuk i vibrace (nic nehraje ⇒ nic). Nikdy nehází.
  static Future<void> stop() async {
    try {
      await _kanal.invokeMethod<void>('stop');
    } catch (_) {}
  }

  /// KD-1 (KONTROLA-KOD-1.50.0): ztiší jen když hraje aspoň [min] — obrazovka,
  /// která se sama rozsvítí přímo do appky, alarm hned nevypne. Nikdy nehází.
  static Future<bool> stopPoNavratu({Duration min = const Duration(seconds: 5)}) async {
    try {
      return await _kanal.invokeMethod<bool>('stopPoNavratu', <String, dynamic>{
            'minMs': min.inMilliseconds,
          }) ??
          false;
    } catch (_) {
      return false;
    }
  }

  /// Hraje teď? (chyba ⇒ false)
  static Future<bool> hraje() async {
    try {
      return await _kanal.invokeMethod<bool>('isPlaying') ?? false;
    } catch (_) {
      return false;
    }
  }
}
