// Plays a gesture script for `ad play` in one process on the device, so fingers move at the panel's touch rate and
// waits are exact. `ad` has read the script already (play_check): every line here is a known step.
//
// On stdin: the packages that may be in front (commas; empty on a device nobody carries), the shell lines that say who
// has the screen (LOOK in `ad`), a line "--", then the script.
//
// On a phone someone carries it looks before every touch and key, and stops at one that is not ours to send: another
// app in front, an alarm or a call, a touch that was not ours. A look is good for LOOK_MS, and one that falls due after
// a wait is made inside it, so the wait keeps its length.
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.KeyCharacterMap;
import android.view.KeyEvent;
import android.view.MotionEvent;
import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.lang.reflect.Method;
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
    static List<String> apps = new ArrayList<>();
    static String look = "";
    static long lookedAt, lookTook = 300, sentAt, touchedAtStart = -1;
    static boolean fingerDown;
    static long downAt;
    static float x, y;

    public static void main(String[] a) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in));
        String packages = in.readLine();
        if (packages != null && !packages.trim().isEmpty()) apps = Arrays.asList(packages.trim().split(","));
        StringBuilder lines = new StringBuilder();
        String l;
        while ((l = in.readLine()) != null && !l.equals("--")) lines.append(l).append('\n');
        look = lines + "dumpsys power 2>/dev/null | sed -n 's/^ *lastUserActivityTime=\\([0-9]*\\).*/touched=\\1/p'\n";
        List<String> script = new ArrayList<>();
        while ((l = in.readLine()) != null) script.add(l.trim());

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
            for (; at < script.size(); at++) step(script, at);
        } catch (Stop e) {
            System.out.println("line " + (at + 1) + " and what follows was not sent: " + e.getMessage());
            System.exit(4);
        } finally {
            if (fingerDown) send(MotionEvent.ACTION_CANCEL);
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
            case "tap": check(); down(f(p[1]), f(p[2])); SystemClock.sleep(45); up(); break;
            case "hold": check(); down(f(p[1]), f(p[2])); SystemClock.sleep(Long.parseLong(p[3])); up(); break;
            case "swipe": check(); down(f(p[1]), f(p[2])); move(f(p[3]), f(p[4]), Long.parseLong(p[5]), true); up(); break;
            case "down": check(); down(f(p[1]), f(p[2])); break;
            case "move": move(f(p[1]), f(p[2]), Long.parseLong(p[3]), p.length > 4); break;
            case "up": up(); break;
            case "key": check(); key(p[1]); break;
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
        if (lookFirst && !apps.isEmpty() && ms > early) {
            SystemClock.sleep(ms - early);
            lookedAt = 0;
            check();
        }
        SystemClock.sleep(Math.max(0, end - SystemClock.uptimeMillis()));
    }

    /** Throws {@link Stop} when the next touch is not ours to send. */
    static void check() throws Exception {
        if (apps.isEmpty()) return;
        long now = SystemClock.uptimeMillis();
        if (lookedAt != 0 && now - lookedAt < LOOK_MS) return;
        String front = "";
        for (int tries = 0; tries < 3 && front.isEmpty(); tries++) {   // none for a moment while windows change
            if (tries > 0) SystemClock.sleep(300);
            long from = SystemClock.uptimeMillis();
            Process sh = new ProcessBuilder("sh", "-c", look).redirectErrorStream(true).start();
            BufferedReader out = new BufferedReader(new InputStreamReader(sh.getInputStream()));
            for (String l; (l = out.readLine()) != null; ) {
                if (l.startsWith("front=")) front = l.substring(6);
                else if (l.startsWith("ringing=")) throw new Stop("an alarm is going off or a call is there; it is the user's");
                else if (l.startsWith("touched=")) touched(Long.parseLong(l.substring(8)));
            }
            sh.waitFor();
            lookTook = SystemClock.uptimeMillis() - from;
        }
        if (front.isEmpty()) throw new Stop("nothing says who is in front (screen off or locked?)");
        if (!apps.contains(front)) throw new Stop(front + " is in front, not " + apps);
        lookedAt = SystemClock.uptimeMillis();
    }

    /** The phone's last activity: one that is later than ours, and than the script's start, is somebody else's. */
    static void touched(long at) throws Stop {
        if (touchedAtStart < 0) touchedAtStart = at;
        if (at > touchedAtStart && at > sentAt + OURS_MS) throw new Stop("somebody touched the phone");
    }

    /** Names a moment, in the output and as a slice in a system trace that has the view tag on. */
    static void mark(String name) throws Exception {
        traceBegin.invoke(null, 8L, "ad mark " + name);
        traceEnd.invoke(null, 8L);
        System.out.println(System.nanoTime() + " " + name);
    }

    static float f(String s) { return Float.parseFloat(s); }

    static void send(int action) throws Exception {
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

    static void key(String name) throws Exception {
        int code = name.matches("[0-9]+") ? Integer.parseInt(name) : KeyEvent.keyCodeFromString("KEYCODE_" + name.replaceFirst("^KEYCODE_", ""));
        if (code == KeyEvent.KEYCODE_UNKNOWN) throw new Stop("no key is called " + name);
        long now = SystemClock.uptimeMillis();
        for (int action : new int[] {KeyEvent.ACTION_DOWN, KeyEvent.ACTION_UP}) {
            sentAt = SystemClock.uptimeMillis();
            KeyEvent e = new KeyEvent(now, sentAt, action, code, 0, 0, KeyCharacterMap.VIRTUAL_KEYBOARD, 0, 0, InputDevice.SOURCE_KEYBOARD);
            inject.invoke(im, e, 0);
        }
    }
}
