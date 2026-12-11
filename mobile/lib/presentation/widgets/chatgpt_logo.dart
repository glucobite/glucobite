import 'package:flutter/widgets.dart';

// ════════════════════════════════════════════════════════════════════════
// 🤖 U5-7 (12. 10. 2026): oficiální logo ChatGPT pro tlačítko
// „Continue with ChatGPT" (Sign in with ChatGPT).
//
// 📁 Původ: oficiální asset OpenAI podle pravidel SIWC (website / UI-UX
//    guidelines), staženo s „ano" majitele 11. 10. 2026:
//    https://developers.openai.com/assets/siwc/sign-in-buttons/chatgpt-logo-white.svg
//    https://developers.openai.com/assets/siwc/sign-in-buttons/chatgpt-logo-black.svg
//    Kopie leží v `mobile/assets/siwc/` (jen kvůli doložení původu; obě mají
//    STEJNOU cestu, liší se jen barvou výplně).
// ⭐ Bez nového balíku (`flutter_svg` nemáme): data cesty `d` z SVG
//    (viewBox 21×21, jen absolutní M / C / L / V / Z) jsou 1 : 1 převedená
//    na `Path` (skript v pracovní složce běhu U5-7). ⛔ Tvar neupravovat —
//    pravidla OpenAI logo měnit nedovolují; jen barva černá / bílá.
// ════════════════════════════════════════════════════════════════════════

/// Velikost viewBoxu oficiálního SVG.
const double kChatGptLogoViewBox = 21;

/// Cesta loga v souřadnicích viewBoxu 21×21.
Path chatGptLogoPath() {
  return Path()
    ..moveTo(11.8102, 19.1625)
    ..cubicTo(11.2327, 19.1625, 10.6841, 19.0528, 10.1643, 18.8334)
    ..cubicTo(9.64459, 18.6139, 9.18259, 18.3078, 8.77834, 17.9151)
    ..cubicTo(8.33944, 18.0653, 7.88322, 18.1404, 7.40967, 18.1404)
    ..cubicTo(6.63582, 18.1404, 5.91972, 17.9498, 5.26137, 17.5686)
    ..cubicTo(4.60302, 17.1875, 4.07172, 16.6677, 3.66747, 16.0094)
    ..cubicTo(3.27477, 15.351, 3.07842, 14.6176, 3.07842, 13.8091)
    ..cubicTo(3.07842, 13.4742, 3.12462, 13.1103, 3.21702, 12.7176)
    ..cubicTo(2.75502, 12.2903, 2.39697, 11.7994, 2.14287, 11.245)
    ..cubicTo(1.88877, 10.679, 1.76172, 10.09, 1.76172, 9.47785)
    ..cubicTo(1.76172, 8.85415, 1.89454, 8.25355, 2.16019, 7.67605)
    ..cubicTo(2.42584, 7.09855, 2.79544, 6.6019, 3.26899, 6.1861)
    ..cubicTo(3.75409, 5.75875, 4.31427, 5.46422, 4.94952, 5.30252)
    ..cubicTo(5.07657, 4.64417, 5.34222, 4.05512, 5.74647, 3.53537)
    ..cubicTo(6.16227, 3.00407, 6.67047, 2.58827, 7.27107, 2.28797)
    ..cubicTo(7.87167, 1.98767, 8.51269, 1.83752, 9.19414, 1.83752)
    ..cubicTo(9.77164, 1.83752, 10.3203, 1.94725, 10.84, 2.1667)
    ..cubicTo(11.3598, 2.38615, 11.8218, 2.69222, 12.226, 3.08492)
    ..cubicTo(12.6649, 2.93477, 13.1211, 2.8597, 13.5947, 2.8597)
    ..cubicTo(14.3685, 2.8597, 15.0846, 3.05027, 15.743, 3.43142)
    ..cubicTo(16.4013, 3.81257, 16.9269, 4.33232, 17.3196, 4.99067)
    ..cubicTo(17.7238, 5.64902, 17.9259, 6.38245, 17.9259, 7.19095)
    ..cubicTo(17.9259, 7.5259, 17.8797, 7.88973, 17.7873, 8.28242)
    ..cubicTo(18.2493, 8.70977, 18.6074, 9.20643, 18.8615, 9.77238)
    ..cubicTo(19.1156, 10.3268, 19.2426, 10.91, 19.2426, 11.5222)
    ..cubicTo(19.2426, 12.1459, 19.1098, 12.7465, 18.8442, 13.324)
    ..cubicTo(18.5785, 13.9015, 18.2031, 14.4039, 17.718, 14.8313)
    ..cubicTo(17.2445, 15.2471, 16.6901, 15.5358, 16.0548, 15.6975)
    ..cubicTo(15.9278, 16.3559, 15.6564, 16.9449, 15.2406, 17.4647)
    ..cubicTo(14.8363, 17.996, 14.3339, 18.4118, 13.7333, 18.7121)
    ..cubicTo(13.1327, 19.0124, 12.4917, 19.1625, 11.8102, 19.1625)
    ..close()
    ..moveTo(7.53094, 16.9969)
    ..cubicTo(8.10844, 16.9969, 8.61087, 16.8756, 9.03822, 16.6331)
    ..lineTo(12.2953, 14.762)
    ..cubicTo(12.4108, 14.6811, 12.4686, 14.5714, 12.4686, 14.4328)
    ..lineTo(12.4686, 12.9429)
    ..lineTo(8.27592, 15.351)
    ..cubicTo(8.02182, 15.5012, 7.76772, 15.5012, 7.51362, 15.351)
    ..lineTo(4.23919, 13.4626)
    ..cubicTo(4.23919, 13.4973, 4.23342, 13.5377, 4.22187, 13.5839)
    ..cubicTo(4.22187, 13.6301, 4.22187, 13.6994, 4.22187, 13.7918)
    ..cubicTo(4.22187, 14.3808, 4.36047, 14.9237, 4.63767, 15.4203)
    ..cubicTo(4.92642, 15.9054, 5.32489, 16.2866, 5.83309, 16.5638)
    ..cubicTo(6.34129, 16.8525, 6.90724, 16.9969, 7.53094, 16.9969)
    ..close()
    ..moveTo(7.70419, 14.1729)
    ..cubicTo(7.77349, 14.2076, 7.83702, 14.2249, 7.89477, 14.2249)
    ..cubicTo(7.95252, 14.2249, 8.01027, 14.2076, 8.06802, 14.1729)
    ..lineTo(9.36739, 13.4279)
    ..lineTo(5.19207, 11.0024)
    ..cubicTo(4.93797, 10.8523, 4.81092, 10.6271, 4.81092, 10.3268)
    ..lineTo(4.81092, 6.56725)
    ..cubicTo(4.23342, 6.82135, 3.77142, 7.21405, 3.42492, 7.74535)
    ..cubicTo(3.07842, 8.2651, 2.90517, 8.8426, 2.90517, 9.47785)
    ..cubicTo(2.90517, 10.0438, 3.04954, 10.5866, 3.33829, 11.1064)
    ..cubicTo(3.62704, 11.6261, 4.00242, 12.0189, 4.46442, 12.2845)
    ..lineTo(7.70419, 14.1729)
    ..close()
    ..moveTo(11.8102, 18.0191)
    ..cubicTo(12.4224, 18.0191, 12.9768, 17.8805, 13.4734, 17.6033)
    ..cubicTo(13.9701, 17.3261, 14.3628, 16.9449, 14.6515, 16.4598)
    ..cubicTo(14.9403, 15.9747, 15.0846, 15.4319, 15.0846, 14.8313)
    ..lineTo(15.0846, 11.0891)
    ..cubicTo(15.0846, 10.9505, 15.0269, 10.8465, 14.9114, 10.7772)
    ..lineTo(13.5947, 10.0149)
    ..lineTo(13.5947, 14.8486)
    ..cubicTo(13.5947, 15.1489, 13.4676, 15.3741, 13.2135, 15.5243)
    ..lineTo(9.93912, 17.4127)
    ..cubicTo(10.5051, 17.817, 11.1288, 18.0191, 11.8102, 18.0191)
    ..close()
    ..moveTo(12.4686, 11.6781)
    ..lineTo(12.4686, 9.32192)
    ..lineTo(10.5108, 8.21312)
    ..lineTo(8.53579, 9.32192)
    ..lineTo(8.53579, 11.6781)
    ..lineTo(10.5108, 12.7869)
    ..lineTo(12.4686, 11.6781)
    ..close()
    ..moveTo(7.40967, 6.15145)
    ..cubicTo(7.40967, 5.85115, 7.53672, 5.62592, 7.79082, 5.47577)
    ..lineTo(11.0652, 3.58735)
    ..cubicTo(10.4993, 3.1831, 9.87559, 2.98097, 9.19414, 2.98097)
    ..cubicTo(8.58199, 2.98097, 8.02759, 3.11957, 7.53094, 3.39677)
    ..cubicTo(7.03429, 3.67397, 6.64159, 4.05512, 6.35284, 4.54022)
    ..cubicTo(6.07564, 5.02532, 5.93704, 5.56817, 5.93704, 6.16878)
    ..lineTo(5.93704, 9.89365)
    ..cubicTo(5.93704, 10.0323, 5.99479, 10.142, 6.11029, 10.2228)
    ..lineTo(7.40967, 10.9851)
    ..lineTo(7.40967, 6.15145)
    ..close()
    ..moveTo(16.2108, 14.4328)
    ..cubicTo(16.7883, 14.1787, 17.2445, 13.786, 17.5794, 13.2547)
    ..cubicTo(17.9259, 12.7234, 18.0992, 12.1459, 18.0992, 11.5222)
    ..cubicTo(18.0992, 10.9562, 17.9548, 10.4134, 17.6661, 9.89365)
    ..cubicTo(17.3773, 9.3739, 17.0019, 8.9812, 16.5399, 8.71555)
    ..lineTo(13.3002, 6.84445)
    ..cubicTo(13.2309, 6.79825, 13.1673, 6.78092, 13.1096, 6.79248)
    ..cubicTo(13.0518, 6.79248, 12.9941, 6.8098, 12.9363, 6.84445)
    ..lineTo(11.637, 7.5721)
    ..lineTo(15.8296, 10.0149)
    ..cubicTo(15.9567, 10.0842, 16.0491, 10.1766, 16.1068, 10.2921)
    ..cubicTo(16.1761, 10.3961, 16.2108, 10.5231, 16.2108, 10.6733)
    ..lineTo(16.2108, 14.4328)
    ..close()
    ..moveTo(12.7284, 5.6317)
    ..cubicTo(12.9825, 5.47, 13.2366, 5.47, 13.4907, 5.6317)
    ..lineTo(16.7825, 7.55477)
    ..cubicTo(16.7825, 7.47393, 16.7825, 7.36997, 16.7825, 7.24292)
    ..cubicTo(16.7825, 6.68852, 16.6439, 6.163, 16.3667, 5.66635)
    ..cubicTo(16.101, 5.15815, 15.7141, 4.7539, 15.2059, 4.4536)
    ..cubicTo(14.7093, 4.1533, 14.1318, 4.00315, 13.4734, 4.00315)
    ..cubicTo(12.8959, 4.00315, 12.3935, 4.12442, 11.9661, 4.36697)
    ..lineTo(8.70904, 6.23808)
    ..cubicTo(8.59354, 6.31892, 8.53579, 6.42865, 8.53579, 6.56725)
    ..lineTo(8.53579, 8.0572)
    ..lineTo(12.7284, 5.6317)
    ..close();
}

/// Vykreslí logo ChatGPT v barvě [color] (bílá na tmavém / černá na světlém
/// tlačítku), zmenšené na velikost plátna.
class ChatGptLogoPainter extends CustomPainter {
  ChatGptLogoPainter(this.color);

  final Color color;
  static final Path _cesta = chatGptLogoPath();

  /// 🔴 U6-2 (13. 10. 2026): STEJNÉ měřítko v obou osách (dřív `sx` / `sy`
  /// zvlášť ⇒ na nečtvercovém plátně se logo roztáhlo — pravidla OpenAI
  /// tvar loga měnit nedovolují). Logo je na plátně vycentrované.
  @override
  void paint(Canvas canvas, Size size) {
    final kratsi = size.width < size.height ? size.width : size.height;
    final s = kratsi / kChatGptLogoViewBox;
    final dx = (size.width - kChatGptLogoViewBox * s) / 2;
    final dy = (size.height - kChatGptLogoViewBox * s) / 2;
    canvas
      ..save()
      ..translate(dx, dy)
      ..scale(s, s)
      ..drawPath(_cesta, Paint()..color = color)
      ..restore();
  }

  @override
  bool shouldRepaint(ChatGptLogoPainter oldDelegate) =>
      oldDelegate.color != color;
}

/// Logo ChatGPT jako widget (čtverec [size]).
///
/// 🔴 U6-2 (13. 10. 2026): `AlertDialog.icon` (a jiní rodiče s
/// `CrossAxisAlignment.stretch`) vnutí PEVNOU šířku ⇒ samotný `SizedBox`
/// se roztáhl a logo s ním. `Center(widthFactor: 1, heightFactor: 1)`
/// pevné rozměry pohltí a logo nechá čtvercové [size] × [size]; při volném
/// prostoru se chová jako dřív (velikost = [size]).
class ChatGptLogo extends StatelessWidget {
  const ChatGptLogo({super.key, required this.color, this.size = 21});

  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) => Center(
        widthFactor: 1,
        heightFactor: 1,
        child: SizedBox.square(
          dimension: size,
          child: CustomPaint(painter: ChatGptLogoPainter(color)),
        ),
      );
}
