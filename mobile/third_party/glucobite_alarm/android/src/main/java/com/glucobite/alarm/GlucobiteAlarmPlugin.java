package com.glucobite.alarm;

import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.content.Context;
import android.media.AudioAttributes;
import android.media.AudioFocusRequest;
import android.media.AudioManager;
import android.media.MediaPlayer;
import android.net.Uri;
import android.os.Build;
import android.os.Handler;
import android.os.Looper;
import android.os.PowerManager;
import android.os.SystemClock;
import android.os.VibrationAttributes;
import android.os.VibrationEffect;
import android.os.Vibrator;
import android.os.VibratorManager;
import android.service.notification.StatusBarNotification;
import android.util.Log;


import io.flutter.embedding.engine.plugins.FlutterPlugin;
import io.flutter.plugin.common.MethodCall;
import io.flutter.plugin.common.MethodChannel;

/**
 * 1.50.0 (majitel 26. 11. 2026: "ano 1.50.0") - vlastni prehravac alarmu nizke glykemie ("hraje dokola").
 *
 * PROC: zvuk upozorneni hraje Android a v jednu chvili jen JEDEN. Kazde nove upozorneni se zvukem (i z cizi
 * aplikace) smycku FLAG_INSISTENT zastavilo (ostry telefon 26. 11.). Tady hraje zvuk budiku (USAGE_ALARM)
 * primo aplikace - cizi upozorneni ho neprerusi.
 *
 * KDY SKONCI: po maxMs (mez 5 min) | upozorneni zmizi z listy (klepnuti / odsunuti; kontrola kazde 2 s)
 * | stop() (aplikace v popredi) | dalsi start() (nove zobrazeni = nova mez).
 *
 * POJISTKY (smer "alarm je slyset"): start() vrati false, kdyz zvuk NEZACAL hrat - volajici pak ukaze
 * upozorneni POSTARU se zvukem. False i pri rezimu Nerusit (ten umi zakazat budiky; kanal alarmu ho
 * prebije spolehliveji), kdyz je kanal alarmu zablokovany nebo bez zvuku (respektujeme volbu uzivatele).
 *
 * Bez novych opravneni (VIBRATE a WAKE_LOCK ma aplikace). Jeden prehravac na proces (vsechny isolaty
 * Flutteru - aplikace i sluzba na pozadi - sdili tenhle staticky stav).
 */
public class GlucobiteAlarmPlugin implements FlutterPlugin, MethodChannel.MethodCallHandler {

    private static final String TAG = "GlucobiteAlarm";
    private static final String CHANNEL = "com.glucobite/alarm_player";
    /** Kanal upozorneni alarmu prebijejiciho Nerusit - stejne ID jako AlarmDndService.bypassLowChannelId. */
    private static final String KANAL_ALARMU = "cgm_alarm_low_dnd";
    private static final long KONTROLA_LISTY_MS = 2000;
    private static final long PRVNI_KONTROLA_MS = 4000; // upozorneni se zobrazi az po startu zvuku
    private static final long[] VZOR_VIBRACI = {0, 800, 700};

    private static final Object ZAMEK = new Object();
    private static final Handler HANDLER = new Handler(Looper.getMainLooper());
    private static MediaPlayer prehravac;
    private static Vibrator vibrator;
    private static AudioFocusRequest fokus;
    /** AP-5 (KONTROLA-NAVRH-1.50.0): vlastni wake lock S LIMITEM (mez + rezerva), uvolnen na kazde ceste stop. */
    private static PowerManager.WakeLock zamek;
    private static final long REZERVA_ZAMKU_MS = 30_000;
    private static Runnable konecPoMezi;
    private static Runnable kontrolaListy;
    private static int idUpozorneni = Integer.MIN_VALUE;
    /** KD-1 (KONTROLA-KOD-1.50.0): kdy prehravac zacal hrat (elapsedRealtime) - navrat appky ztisi az po minMs. */
    private static long startHrani = 0;
    /** KD-2: kolik kontrol PO SOBE upozorneni v liste nebylo (ticho az po 2). */
    private static int chybiVListe = 0;
    private static final int CHYBI_PO_SOBE = 2;

    private MethodChannel kanal;
    private Context kontext;

    @Override
    public void onAttachedToEngine(FlutterPluginBinding binding) {
        kontext = binding.getApplicationContext();
        kanal = new MethodChannel(binding.getBinaryMessenger(), CHANNEL);
        kanal.setMethodCallHandler(this);
    }

    @Override
    public void onDetachedFromEngine(FlutterPluginBinding binding) {
        if (kanal != null) {
            kanal.setMethodCallHandler(null);
            kanal = null;
        }
        // Zamerne NEzastavovat zvuk: isolat se muze odpojit (napr. zavreni aplikace), alarm ma hrat dal
        // do sve meze. Mez i kontrolu listy hlida HANDLER hlavniho vlakna procesu.
    }

    @Override
    public void onMethodCall(MethodCall call, MethodChannel.Result result) {
        try {
            switch (call.method) {
                case "start": {
                    Integer id = call.argument("notificationId");
                    Number max = call.argument("maxMs");
                    if (id == null || max == null || max.longValue() <= 0) {
                        result.success(false);
                        return;
                    }
                    result.success(start(kontext, id, max.longValue()));
                    return;
                }
                case "stopPoNavratu": {
                    // KD-1: navrat appky do popredi ztisi jen tehdy, kdyz uz hraje aspon minMs. Obrazovka, ktera se
                    // sama rozsviti primo do appky (bez zamku / "rozsvitit pri upozorneni"), alarm hned nevypne.
                    Number min = call.argument("minMs");
                    result.success(stopPoNavratu(kontext, min == null ? 0 : min.longValue()));
                    return;
                }
                case "stop":
                    stop(kontext);
                    result.success(null);
                    return;
                case "isPlaying":
                    synchronized (ZAMEK) {
                        result.success(prehravac != null);
                    }
                    return;
                default:
                    result.notImplemented();
            }
        } catch (Throwable t) {
            Log.w(TAG, "onMethodCall selhalo: " + t.getMessage(), t);
            result.success("start".equals(call.method) ? Boolean.FALSE : null);
        }
    }

    // ------------------------------------------------------------------ jadro

    static boolean start(Context ctx, int id, long maxMs) {
        synchronized (ZAMEK) {
            zastavInterne(ctx);
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return false;
            // Nerusit muze zakazat i budiky => radeji kanal (ten Nerusit prebije), tedy postaru.
            if (nm.getCurrentInterruptionFilter() != NotificationManager.INTERRUPTION_FILTER_ALL) {
                Log.i(TAG, "Nerusit zapnute - prehravac nepoustim (postaru pres kanal)");
                return false;
            }
            NotificationChannel kanalAlarmu = nm.getNotificationChannel(KANAL_ALARMU);
            if (kanalAlarmu == null || kanalAlarmu.getImportance() == NotificationManager.IMPORTANCE_NONE) {
                return false;
            }
            Uri zvuk = kanalAlarmu.getSound();
            if (zvuk == null) {
                Log.i(TAG, "Kanal alarmu je bez zvuku (volba uzivatele) - nehraju");
                return false;
            }
            MediaPlayer mp = new MediaPlayer();
            try {
                AudioAttributes atributy = new AudioAttributes.Builder()
                        .setUsage(AudioAttributes.USAGE_ALARM)
                        .setContentType(AudioAttributes.CONTENT_TYPE_SONIFICATION)
                        .build();
                mp.setAudioAttributes(atributy);
                mp.setDataSource(ctx, zvuk);
                mp.setLooping(true);
                mp.prepare();
                vezmiFokus(ctx, atributy);
                mp.start();
            } catch (Throwable t) {
                Log.w(TAG, "Zvuk alarmu nejde spustit: " + t.getMessage(), t);
                try { mp.release(); } catch (Throwable ignored) { }
                pustFokus(ctx);
                return false;
            }
            prehravac = mp;
            startHrani = SystemClock.elapsedRealtime();
            chybiVListe = 0;
            idUpozorneni = id;
            if (kanalAlarmu.shouldVibrate()) vibruj(ctx);

            konecPoMezi = () -> {
                Log.i(TAG, "Mez vyprsela - ticho (upozorneni v liste zustava)");
                stop(ctx);
            };
            HANDLER.postDelayed(konecPoMezi, maxMs);
            drzZamek(ctx, maxMs + REZERVA_ZAMKU_MS);
            kontrolaListy = new Runnable() {
                @Override
                public void run() {
                    synchronized (ZAMEK) {
                        if (prehravac == null) return;
                        if (upozorneniVListe(ctx, idUpozorneni)) {
                            chybiVListe = 0;
                        } else if (++chybiVListe >= CHYBI_PO_SOBE) {
                            Log.i(TAG, "Upozorneni zmizelo z listy - ticho");
                            zastavInterne(ctx);
                            return;
                        }
                    }
                    HANDLER.postDelayed(this, KONTROLA_LISTY_MS);
                }
            };
            HANDLER.postDelayed(kontrolaListy, PRVNI_KONTROLA_MS);
            Log.i(TAG, "Alarm hraje (id " + id + ", mez " + maxMs + " ms)");
            return true;
        }
    }

    /** KD-1: ztisi jen kdyz hraje aspon minMs. Vraci true, kdyz zastavil. */
    static boolean stopPoNavratu(Context ctx, long minMs) {
        synchronized (ZAMEK) {
            if (prehravac == null) return false;
            if (SystemClock.elapsedRealtime() - startHrani < minMs) {
                Log.i(TAG, "Navrat appky hned po startu alarmu - hraje dal (KD-1)");
                return false;
            }
            zastavInterne(ctx);
            return true;
        }
    }

    static void stop(Context ctx) {
        synchronized (ZAMEK) {
            zastavInterne(ctx);
        }
    }

    private static void zastavInterne(Context ctx) {
        if (konecPoMezi != null) HANDLER.removeCallbacks(konecPoMezi);
        if (kontrolaListy != null) HANDLER.removeCallbacks(kontrolaListy);
        konecPoMezi = null;
        kontrolaListy = null;
        if (prehravac != null) {
            try { prehravac.stop(); } catch (Throwable ignored) { }
            try { prehravac.release(); } catch (Throwable ignored) { }
            prehravac = null;
        }
        if (vibrator != null) {
            try { vibrator.cancel(); } catch (Throwable ignored) { }
            vibrator = null;
        }
        idUpozorneni = Integer.MIN_VALUE;
        startHrani = 0;
        chybiVListe = 0;
        pustFokus(ctx);
        pustZamek();
    }

    private static boolean upozorneniVListe(Context ctx, int id) {
        try {
            NotificationManager nm = (NotificationManager) ctx.getSystemService(Context.NOTIFICATION_SERVICE);
            if (nm == null) return true; // nevime => hrat dal (do meze)
            for (StatusBarNotification sbn : nm.getActiveNotifications()) {
                if (sbn.getId() == id) return true;
            }
            return false;
        } catch (Throwable t) {
            return true; // nevime => hrat dal (do meze)
        }
    }

    private static void vibruj(Context ctx) {
        try {
            Vibrator v;
            if (Build.VERSION.SDK_INT >= 31) {
                VibratorManager vm = (VibratorManager) ctx.getSystemService(Context.VIBRATOR_MANAGER_SERVICE);
                v = vm != null ? vm.getDefaultVibrator() : null;
            } else {
                v = (Vibrator) ctx.getSystemService(Context.VIBRATOR_SERVICE);
            }
            if (v == null || !v.hasVibrator()) return;
            VibrationEffect efekt = VibrationEffect.createWaveform(VZOR_VIBRACI, 0);
            if (Build.VERSION.SDK_INT >= 33) {
                v.vibrate(efekt, VibrationAttributes.createForUsage(VibrationAttributes.USAGE_ALARM));
            } else {
                v.vibrate(efekt, new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build());
            }
            vibrator = v;
        } catch (Throwable t) {
            Log.w(TAG, "Vibrace nejdou: " + t.getMessage());
        }
    }

    private static void drzZamek(Context ctx, long limitMs) {
        try {
            PowerManager pm = (PowerManager) ctx.getSystemService(Context.POWER_SERVICE);
            if (pm == null) return;
            zamek = pm.newWakeLock(PowerManager.PARTIAL_WAKE_LOCK, "glucobite:alarm-dokola");
            zamek.setReferenceCounted(false);
            zamek.acquire(limitMs); // i kdyby stop nikdy neprisel, system zamek po limitu pusti sam
        } catch (Throwable t) {
            zamek = null; // bez zamku hraje dal (sluzba na popredi drzi proces)
        }
    }

    private static void pustZamek() {
        try {
            if (zamek != null && zamek.isHeld()) zamek.release();
        } catch (Throwable ignored) {
        } finally {
            zamek = null;
        }
    }

    private static void vezmiFokus(Context ctx, AudioAttributes atributy) {
        try {
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am == null) return;
            // Hudba / video se na dobu alarmu ztisi. Ztratu fokusu ZAMERNE ignorujeme - alarm hraje dal,
            // i behem telefonniho hovoru (majitel 26. 11.: "lepsi behem hovoru resit cukr nez zkolabovat").
            fokus = new AudioFocusRequest.Builder(AudioManager.AUDIOFOCUS_GAIN_TRANSIENT)
                    .setAudioAttributes(atributy)
                    .setOnAudioFocusChangeListener(zmena -> { })
                    .build();
            am.requestAudioFocus(fokus);
        } catch (Throwable ignored) {
            fokus = null;
        }
    }

    private static void pustFokus(Context ctx) {
        try {
            if (fokus == null) return;
            AudioManager am = (AudioManager) ctx.getSystemService(Context.AUDIO_SERVICE);
            if (am != null) am.abandonAudioFocusRequest(fokus);
        } catch (Throwable ignored) {
        } finally {
            fokus = null;
        }
    }
}
