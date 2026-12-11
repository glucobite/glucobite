import 'package:flutter_test/flutter_test.dart';
import 'package:mobile/core/utils/log_redaction.dart';

/// Diagnostická telemetrie (2026-08): PHI se NESMÍ dostat do odesílaných logů.
///
/// Zrcadlo serverové sady `backend/tests/test_app_error_telemetry_2026_08.py`
/// (sekce A). Server redaguje ještě jednou, ale první obranná linie je TADY —
/// co se nezredaguje na telefonu, to zařízení fyzicky opustí.
///
/// Projekt má čerstvou zkušenost (AUD8-024): do release logů se dostávala
/// sériová čísla pera a CGM hodnoty.
///
///     cd mobile && flutter test test/core/services/error_telemetry_redaction_test.dart
void main() {
  group('redactTechnical — PHI', () {
    test('glykémie s jednotkou i bez ní zmizí, důvod chyby zůstane', () {
      final out = redactTechnical(
        'HTTP 422: Glykémie 3.2 mmol/L je mimo povolený rozsah',
      );
      expect(out.contains('3.2'), isFalse);
      expect(out.contains('mimo povolený rozsah'), isTrue);

      final out2 = redactTechnical('Glykémii 3.2 nelze uložit');
      expect(out2.contains('3.2'), isFalse);
    });

    test('dávka inzulínu, sacharidy a mg/dl zmizí', () {
      final out = redactTechnical(
        'dávka 4,5 j. | 45 g sacharidů | 97 mg/dl | bolus=2.5',
      );
      expect(out.contains('4,5'), isFalse);
      expect(out.contains('45 g'), isFalse);
      expect(out.contains('97'), isFalse);
      expect(out.contains('2.5'), isFalse);
    });

    test('klinické klíč=hodnota (i české) zmizí', () {
      final out = redactTechnical(
        'glucose=3.2 iob=1.2 carbs=45 poznamka=cítím se blbě meal=Rizoto',
      );
      expect(out.contains('3.2'), isFalse);
      expect(out.contains('1.2'), isFalse);
      expect(out.contains('45'), isFalse);
      expect(out.contains('blbě'), isFalse);
    });

    test('bg_3.2 (krátký kód chyby) taky zmizí', () {
      expect(redactTechnical('code=bg_3.2').contains('3.2'), isFalse);
    });
  });

  group('redactTechnical — tajemství a identifikátory', () {
    test('e-mail, JWT, Bearer token a heslo zmizí', () {
      final out = redactTechnical(
        'user pacient-a@example.test Bearer eyJhbGciOiJIUzI1NiJ9.abcdefghijk.sig '
        'password=Tajne123',
      );
      expect(out.contains('pacient-a@example.test'), isFalse);
      expect(out.contains('eyJhbGciOiJIUzI1NiJ9'), isFalse);
      expect(out.contains('Tajne123'), isFalse);
    });

    test('sériové číslo pera se nahradí stabilním otiskem', () {
      final a = redactTechnical('pen serial=ABC123456789');
      final b = redactTechnical('pen serial=ABC123456789');
      final c = redactTechnical('pen serial=XYZ987654321');
      expect(a.contains('ABC123456789'), isFalse);
      expect(a.contains('sn#'), isTrue);
      expect(a, equals(b)); // stejné pero → stejný otisk
      expect(a, isNot(equals(c))); // jiné pero → jiný otisk
    });

    test('SQLCipher klíč DB se nikdy neobjeví', () {
      final out = redactTechnical("PRAGMA key = 'x-super-secret-key'");
      expect(out.contains('super-secret'), isFalse);
    });

    test('rodné číslo a telefon zmizí', () {
      final out = redactTechnical('rc 900101/1234, tel 776123456');
      expect(out.contains('900101/1234'), isFalse);
      expect(out.contains('776123456'), isFalse);
    });
  });

  group('redactTechnical — co se NESMÍ zredigovat', () {
    test('stack trace přežije (i u souborů s klinickým názvem)', () {
      const stack = '#0 InsulinDoseRepository.save '
          '(package:mobile/lib/data/insulin_dose_repository.dart:120:5)\n'
          '#1 GlucoseBloc._onLoad (package:mobile/lib/glucose_bloc.dart:42:11)';
      final out = redactTechnical(stack);
      expect(out.contains('insulin_dose_repository.dart:120:5'), isTrue);
      expect(out.contains('glucose_bloc.dart:42:11'), isTrue);
    });

    test('technická čísla (HTTP kód, errno, ms) zůstávají', () {
      final out = redactTechnical(
        'HTTP 500 at /api/v1/glucose/readings/ after 3 retries in 1200 ms, '
        'errno = 104',
      );
      expect(out.contains('500'), isTrue);
      expect(out.contains('1200 ms'), isTrue);
      expect(out.contains('104'), isTrue);
    });

    test('provozní klíče background smyčky zůstanou čitelné', () {
      final out = redactTechnical('bg_consecutive_failures 3, bg_last_error_at');
      expect(out.contains('bg_consecutive_failures'), isTrue);
      expect(out.contains('bg_last_error_at'), isTrue);
    });
  });

  group('sanitizeForTelemetry', () {
    test('ořízne na limit a prázdné vrátí null', () {
      expect(sanitizeForTelemetry('x' * 5000, 100)!.length, equals(100));
      expect(sanitizeForTelemetry('   ', 100), isNull);
      expect(sanitizeForTelemetry(null, 100), isNull);
    });

    test('redakce se aplikuje i tady (ne jen ořez)', () {
      final out = sanitizeForTelemetry('glucose=3.2 selhalo', 100);
      expect(out!.contains('3.2'), isFalse);
    });
  });
}
