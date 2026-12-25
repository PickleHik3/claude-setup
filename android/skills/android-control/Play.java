// Plays a gesture script for `ad play` in one process on the device, so fingers move at the panel's touch rate and
// waits are exact. `ad` has read the script already (play_check): every line here is a known step.
//
// On stdin: the packages that may be in front (commas; "*" for any; empty on a device nobody carries), the shell lines
// that say who has the screen (LOOK in `ad`), a line "--", the script, and "--" again. It then stays open while the
// script may go on: closed, `ad` was stopped or the user wants the phone back.
//
// On a phone someone carries nothing is sent once
//  - the phone was touched, or a key of it pressed: the touchscreen itself is read all along, where our own events
//    never show; another program's are told by the time of the phone's last activity;
//  - another app is in front: Android is asked at every touch and key;
//  - something else has the screen (a panel, the lock screen), an alarm goes off or a call is there. That look takes
//    a moment, so one is good for the taps of LOOK_MS, never past a key or a drag, which may open a panel. One that
//    falls due after a wait is made inside it: the wait keeps its length.
import android.content.ComponentName;
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;
import java.io.BufferedReader;
import java.io.DataInputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class Play {
    static final long LOOK_MS = 1000;
    /** An event of ours counts as the phone's last activity this long after it was sent. */
    static final long OURS_MS = 400;
    static final long STEP_NS = 1_000_000_000L / 120;

    static Object im;
    static Method inject, traceBegin, traceEnd;
    static boolean carried;
    /** The packages that may be in front; null for any. */
    static List<String> apps;
    static String look = "";
    static long lookedAt, lookTook = 300, sentAt, activeAtStart = -1;
    static boolean fingerDown;
    static long downAt;
    static float x, y;

    public static void main(String[] a) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
        String packages = in.readLine().trim();
        carried = !packages.isEmpty();
        if (!packages.equals("*")) apps = Arrays.asList(packages.split(","));
        StringBuilder lines = new StringBuilder();
        String l;
        while ((l = in.readLine()) != null && !l.equals("--")) lines.append(l).append('\n');
        // Android 10 and 11 write it with an m; there is one for each group of displays.
        look = lines + "dumpsys power 2>/dev/null | sed -n 's/^ *m\\{0,1\\}[lL]astUserActivityTime=\\([0-9]*\\).*/active=\\1/p'\n";
        List<String> script = new ArrayList<>();
        while ((l = in.readLine()) != null && !l.equals("--")) script.add(l.trim());
        Thread caller = new Thread(() -> {
            try { while (in.readLine() != null) { } } catch (IOException e) { }
            stop("ad was stopped, or the user wants the phone back");
        });
        caller.setDaemon(true);
        caller.start();

        Class<?> c;
        try { c = Class.forName("android.hardware.input.InputManagerGlobal"); }   // Android 14+
        catch (ClassNotFoundException e) { c = Class.forName("android.hardware.input.InputManager"); }
        im = c.getDeclaredMethod("getInstance").invoke(null);
        inject = c.getMethod("injectInputEvent", InputEvent.class, int.class);
        Class<?> t = Class.forName("android.os.Trace");
        traceBegin = t.getMethod("traceBegin", long.class, String.class);
        traceEnd = t.getMethod("traceEnd", long.class);

        int at = 0;
        try {
            for (; at < script.size(); at++) if (script.get(at).startsWith("key")) keyCode(script.get(at).split("\\s+")[1]);
            at = 0;
            if (carried) watchTouches();
            for (; at < script.size(); at++) step(script, at);
        } catch (Stop e) {
            if (fingerDown) inject(MotionEvent.ACTION_CANCEL);
            System.out.println("stopped at line " + (at + 1) + ": " + e.getMessage());
            System.exit(4);
        }
        System.exit(0);
    }

    static class Stop extends Exception {
        Stop(String why) { super(why); }
    }

    static void step(List<String> script, int at) throws Exception {
        String line = script.get(at);
        if (line.isEmpty() || line.startsWith("#")) return;
        String[] p = line.split("\\s+");
        switch (p[0]) {
            case "mark": mark(p[1]); break;
            case "wait": pause(Long.parseLong(p[1]), touchesNext(script, at)); break;
            case "tap": check(); down(f(p[1]), f(p[2])); rest(45); up(); break;
            case "hold": check(); down(f(p[1]), f(p[2])); rest(Long.parseLong(p[3])); up(); break;
            case "swipe": check(); down(f(p[1]), f(p[2])); move(f(p[3]), f(p[4]), Long.parseLong(p[5]), true); up(); lookedAt = 0; break;
            case "down": check(); down(f(p[1]), f(p[2])); break;
            case "move": move(f(p[1]), f(p[2]), Long.parseLong(p[3]), p.length > 4); lookedAt = 0; break;
            case "up": up(); break;
            case "key": check(); key(keyCode(p[1])); lookedAt = 0; break;
            default: throw new Stop("not a step: " + line);
        }
    }

    /** Whether the step after line {@code at} starts a touch or a key. */
    static boolean touchesNext(List<String> script, int at) {
        for (int i = at + 1; i < script.size(); i++) {
            String s = script.get(i);
            if (s.isEmpty() || s.startsWith("#") || s.startsWith("mark")) continue;
            return s.matches("(tap|hold|swipe|down|key)\\b.*");
        }
        return false;
    }

    static void pause(long ms, boolean lookFirst) throws Exception {
        long end = SystemClock.uptimeMillis() + ms;
        long early = lookTook * 3 / 2;
        if (lookFirst && carried && ms > early) {
            rest(ms - early);
            lookedAt = 0;
            check();
        }
        rest(end - SystemClock.uptimeMillis());
    }

    // --- whose the phone is ---

    static final Object TOLD = new Object();
    /** Why nothing more may be sent, told by a thread that watches; null while nothing is wrong. */
    static String stopped;

    static void stop(String why) {
        synchronized (TOLD) {
            if (stopped == null) stopped = why;
            TOLD.notifyAll();
        }
    }

    /** Reads every input device of the phone from now on: a finger on the glass or a key is somebody's. */
    static void watchTouches() throws Stop {
        int read = 0;
        File[] devices = new File("/dev/input").listFiles();
        if (devices != null) for (File device : devices) {
            if (!device.getName().startsWith("event")) continue;
            DataInputStream events;
            try { events = new DataInputStream(new FileInputStream(device)); } catch (IOException e) { continue; }
            read++;
            Thread reader = new Thread(() -> {
                // struct input_event: a time of two longs, then type, code and value.
                byte[] event = new byte[android.os.Process.is64Bit() ? 24 : 16];
                try {
                    while (true) {
                        events.readFully(event);
                        ByteBuffer b = ByteBuffer.wrap(event).order(ByteOrder.nativeOrder());
                        int type = b.getShort(event.length - 8), code = b.getShort(event.length - 6);
                        boolean finger = type == 3 && code >= 0x2f && code <= 0x3d;   // EV_ABS, ABS_MT_*
                        if (type != 1 && !finger) continue;                           // EV_KEY
                        stop("somebody touched the phone");
                        return;
                    }
                } catch (IOException gone) { }   // unplugged
            });
            reader.setDaemon(true);
            reader.start();
        }
        if (read == 0) throw new Stop("the touchscreen cannot be read, so nobody would see you take the phone");
    }

    static void goOn() throws Stop {
        synchronized (TOLD) { if (stopped != null) throw new Stop(stopped); }
    }

    /** Sleeps {@code ms}, or until a thread that watches says stop. */
    static void rest(long ms) throws Exception {
        long end = SystemClock.uptimeMillis() + ms;
        synchronized (TOLD) {
            for (long left; stopped == null && (left = end - SystemClock.uptimeMillis()) > 0; ) TOLD.wait(left);
        }
        goOn();
    }

    /** Throws {@link Stop} when the next touch is not ours to send. */
    static void check() throws Exception {
        if (!carried) return;
        goOn();
        if (apps != null) {
            String app = appInFront();
            if (app == null) lookedAt = 0;
            else allowed(app);
        }
        long now = SystemClock.uptimeMillis();
        if (lookedAt != 0 && now - lookedAt < LOOK_MS) return;
        String front = "";
        for (int tries = 0; tries < 3 && front.isEmpty(); tries++) {   // none for a moment while windows change
            if (tries > 0) rest(300);
            long from = SystemClock.uptimeMillis(), active = -1;
            Process sh = new ProcessBuilder("sh", "-c", look).redirectErrorStream(true).start();
            BufferedReader out = new BufferedReader(new InputStreamReader(sh.getInputStream()));
            for (String l; (l = out.readLine()) != null; ) {
                if (l.startsWith("front=")) front = l.substring(6);
                else if (l.startsWith("ringing=")) throw new Stop("an alarm is going off or a call is there; it is the user's");
                else if (l.startsWith("active=")) active = Math.max(active, Long.parseLong(l.substring(7)));
            }
            sh.waitFor();
            // Later than the last of ours, and than the script's start: another program's.
            if (activeAtStart < 0) activeAtStart = active;
            if (active > activeAtStart && active > sentAt + OURS_MS) throw new Stop("somebody touched the phone");
            lookTook = SystemClock.uptimeMillis() - from;
        }
        if (front.isEmpty()) throw new Stop("nothing says who is in front (screen off or locked?)");
        if (apps != null) allowed(front);
        lookedAt = SystemClock.uptimeMillis();
        goOn();
    }

    static void allowed(String app) throws Stop {
        if (!apps.contains(app)) throw new Stop(app + " is in front, not " + apps);
    }

    /** The package of the activity in front, asked in about a millisecond; null where this Android has no such question. */
    static String appInFront() {
        try {
            Object tasks = Class.forName("android.app.ActivityTaskManager").getMethod("getService").invoke(null);
            Object task;
            try { task = tasks.getClass().getMethod("getFocusedRootTaskInfo").invoke(tasks); }    // Android 12+
            catch (NoSuchMethodException e) { task = tasks.getClass().getMethod("getFocusedStackInfo").invoke(tasks); }
            return ((ComponentName) task.getClass().getField("topActivity").get(task)).getPackageName();
        } catch (ReflectiveOperationException | RuntimeException e) {
            return null;
        }
    }

    /** Names a moment, in the output and as a slice in a system trace that has the view tag on. */
    static void mark(String name) throws Exception {
        traceBegin.invoke(null, 8L, "ad mark " + name);
        traceEnd.invoke(null, 8L);
        System.out.println(System.nanoTime() + " " + name);
    }

    // --- touches and keys ---

    static float f(String s) { return Float.parseFloat(s); }

    static void send(int action) throws Exception {
        goOn();
        inject(action);
    }

    static void inject(int action) throws Exception {
        sentAt = SystemClock.uptimeMillis();
        if (action == MotionEvent.ACTION_DOWN) downAt = sentAt;
        fingerDown = action != MotionEvent.ACTION_UP && action != MotionEvent.ACTION_CANCEL;
        MotionEvent e = MotionEvent.obtain(downAt, sentAt, action, x, y, 1f, 1f, 0, 1f, 1f, 0, 0);
        e.setSource(InputDevice.SOURCE_TOUCHSCREEN);
        inject.invoke(im, e, 0);   // 0: do not wait for the app, whose slow frame would bend the path
        e.recycle();
    }

    static void down(float toX, float toY) throws Exception {
        x = toX;
        y = toY;
        send(MotionEvent.ACTION_DOWN);
    }

    static void up() throws Exception { send(MotionEvent.ACTION_UP); }

    /** Eased in and out unless flat: a flat move keeps its speed to the end, so lifting there is a fling. */
    static void move(float toX, float toY, long ms, boolean flat) throws Exception {
        float fromX = x, fromY = y;
        long start = System.nanoTime(), length = Math.max(1, ms) * 1_000_000L;
        for (long n = 1; ; n++) {
            long left = start + n * STEP_NS - System.nanoTime();
            if (left > 0) Thread.sleep(left / 1_000_000L, (int) (left % 1_000_000L));
            float t = Math.min(1f, (System.nanoTime() - start) / (float) length);
            float k = flat ? t : t * t * (3 - 2 * t);
            x = fromX + (toX - fromX) * k;
            y = fromY + (toY - fromY) * k;
            send(MotionEvent.ACTION_MOVE);
            if (t >= 1f) return;
        }
    }

    static int keyCode(String name) throws Stop {
        int code = name.matches("[0-9]+") ? Integer.parseInt(name) : KeyEvent.keyCodeFromString("KEYCODE_" + name.replaceFirst("^KEYCODE_", ""));
        if (code == KeyEvent.KEYCODE_UNKNOWN) throw new Stop("no key is called " + name + "; nothing was sent");
        return code;
    }

    static void key(int code) throws Exception {
        goOn();
        long now = SystemClock.uptimeMillis();
        for (int action : new int[] {KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP}) {
            sentAt = SystemClock.uptimeMillis();
            KeyEvent e = new KeyEvent(now, sentAt, action, code, 0, 0, KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0, InputDevice.SOURCE_KEYBOARD);
            inject.invoke(im, e, 0);
        }
    }
}
