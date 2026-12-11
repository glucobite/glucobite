# Third-party notices — GlucoBite

GlucoBite's own code is licensed under **AGPL-3.0-or-later** (see [LICENSE](LICENSE) and [LICENSE-PLAN.md](LICENSE-PLAN.md)).
GlucoBite includes or is derived from the third-party works listed below, each under its own licence.
Licence texts of the third-party works are linked below or shipped with the bundled files.
This list describes **Sestava 1.0.0** (app 1.52.0, server 1.56.11, admin dashboard 1.18.11); exact versions of all
dependencies are in `mobile/pubspec.lock`, `backend/requirements*.txt` and `admin-dashboard/requirements*.lock`.

## 1. Source code adapted (translated) into GlucoBite

- **OpenAPS oref0** — MIT License — <https://github.com/openaps/oref0>
  Exponential insulin activity curve (IOB) — `backend/services/iob_service.py`.
- **pydexcom** — MIT License — <https://github.com/gagebenne/pydexcom>
  The mobile Dexcom Share client follows its request flow (`mobile/lib/core/services/dexcom_share_service.dart`);
  the backend uses it as a dependency.

Libre readings in this repository come only through the LibreLinkUp cloud; it contains no direct Libre sensor
drivers over NFC / BLE.

## 2. Bundled / vendored components

- **health 13.3.1** (Flutter plugin, modified) — Copyright 2020 the Technical University of Denmark (DTU) — MIT License —
  `mobile/third_party/health/` (licence in `LICENSE`, changes described in `README-GLUCOBITE-FORK.md`).
- **Chart.js 4.4.0** — (c) 2023 Chart.js Contributors — MIT — `backend/static/vendor/` (see `LICENSE-VENDOR.md`).
- **chartjs-plugin-annotation 3.0.1** — (c) 2023 chartjs-plugin-annotation Contributors — MIT — `backend/static/vendor/`.
- **Hanken Grotesk** font — Copyright 2021 The Hanken Grotesk Project Authors — SIL Open Font License 1.1 —
  `mobile/assets/fonts/` (`OFL.txt`).
- **NovoPen test capture** from nov-open-reader `nvplib/core/nvp_datatest.txt` — Copyright Leo Cacheux — Apache-2.0 —
  `mobile/android/app/src/test/kotlin/com/glucobite/mobile/CapturedPen.kt` (full licence text in
  `LICENSES/Apache-2.0.txt`).

`mobile/third_party/glucobite_alarm/` is GlucoBite's own plugin (not a third-party work).

## 3. Data

- **Bundeslebensmittelschlüssel (BLS), Version 4.0** — Max Rubner-Institut (2025): Bundeslebensmittelschlüssel (BLS),
  Version 4.0. Deutsche Nährstoffdatenbank. Karlsruhe. DOI 10.25826/Data20251217-134202-0 — CC BY 4.0 — selection adapted
  and translated to Czech (`backend/services/data_bls/`).
- **Open Food Facts** — © Open Food Facts contributors — ODbL 1.0 (database), DbCL (contents) — queried at runtime;
  locally cached records remain under ODbL.
- **USDA FoodData Central** — U.S. Department of Agriculture — public domain / CC0.

## 4. Runtime dependencies (not modified)

### Mobile (Flutter/Dart)

Licences checked against the `LICENSE` file of every hosted package version pinned in `mobile/pubspec.lock`
(the Flutter SDK packages themselves are BSD-3-Clause):

- **flutter_zxing** 3.1.0 (barcode scanner) — MIT, Copyright (c) 2022 Khoren Markosyan. It bundles **zxing-cpp**
  (Apache-2.0) and parts of **zint** (BSD-3-Clause), built from source into the app.
- Direct dependencies under **Apache-2.0**: `image_picker`, `pdf`, `printing`, `sqlcipher_flutter_libs`.
- Direct dependencies under **BSD-2-Clause**: `timezone`.
- All other direct dependencies are under **MIT** or **BSD-3-Clause**; transitive dependencies are under MIT,
  BSD-2-Clause, BSD-3-Clause or Apache-2.0.
- **MPL-2.0:** `bluez`, `dbus` and `nm` appear in `pubspec.lock` only as Linux desktop implementations of
  `flutter_blue_plus`, `connectivity_plus` and `flutter_local_notifications`; they are not part of the Android app.

### Android native

- **nvplib-core / nvplib-nfc-android 0.2.0** (NovoPen reading over NFC, from nov-open-reader) — Copyright Leo Cacheux —
  Apache-2.0 — <https://github.com/lcacheux/nov-open-reader>.
- **Bouncy Castle** (bcprov-jdk18on 1.78.1) — The Legion of the Bouncy Castle Inc. — Bouncy Castle Licence (MIT).
- AndroidX (appcompat, fragment), Material Components, Health Connect client — The Android Open Source Project —
  Apache-2.0.

### Backend (Python)

- Runtime dependencies (`backend/requirements.txt`) are under MIT, BSD-2/3-Clause, Apache-2.0, ISC, PSF-2.0, HPND / MIT-CMU (Pillow),
  CC0-1.0 (email-validator) or MPL-2.0 (certifi).
- **pyphen** (hyphenation, a dependency of WeasyPrint for the PDF report) — tri-licensed GPL-2.0-or-later /
  LGPL-2.1-or-later / MPL-1.1; used under LGPL-2.1-or-later.
- **psycopg2-binary** (LGPL-3.0-or-later with exceptions) — tests only (`backend/requirements-dev.txt`).
- **pyrage** 1.4.0 (Python bindings for age encryption of donated data packages, `backend/services/donation/`) — MIT,
  Copyright (c) 2022 William Woodruff — <https://github.com/woodruffw/pyrage>. It bundles the Rust **age** library
  (age 0.12.1, age-core 0.12.0) — MIT OR Apache-2.0 — <https://github.com/str4d/rage>.

### Admin dashboard

- fastapi (MIT), jinja2 (BSD-3-Clause), uvicorn (BSD-3-Clause); httpx (BSD-3-Clause) for tests only.
- **Chart.js 4.4.0** (MIT) is loaded by the browser from the jsDelivr CDN (pinned with a Subresource Integrity hash),
  not bundled.

## 5. Not covered by GlucoBite's licence

- The **ChatGPT / OpenAI** logo drawn in `mobile/lib/presentation/widgets/chatgpt_logo.dart` (shown on the optional
  "Continue with ChatGPT" button of the food-catalogue assistant) is a trademark of OpenAI and is used under OpenAI's
  brand guidelines; it is not covered by GlucoBite's licence.
- Names of sensor, pen and watch vendors (Abbott / FreeStyle Libre, Dexcom, Syai, Novo Nordisk, Garmin, Oura) are
  trademarks of their owners and are used only to describe compatibility.
- The GlucoBite name, logo and app icon — see [TRADEMARK.md](TRADEMARK.md).
