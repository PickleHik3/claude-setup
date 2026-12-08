// Multi-finger touch gestures for `ad pinch` and `ad fingers`. `input` can only move one finger,
// so this runs on the device as the shell user (app_process) and injects MotionEvents with several
// pointers through InputManager, the way scrcpy does. `ad` builds it into a dex jar on first use.
//
//   Gesture MS PATH [PATH ...]      PATH = x,y:x,y[:x,y ...]   one finger per PATH
//
// All fingers go down together, move along their paths over MS milliseconds, and lift together.
import android.os.SystemClock;
import android.view.InputDevice;
import android.view.InputEvent;
import android.view.MotionEvent;
import java.lang.reflect.Method;

public class Gesture {
    static Object im;
    static Method inject;

    public static void main(String[] a) throws Exception {
        if (a.length < 2) { System.err.println("usage: Gesture MS x,y:x,y [x,y:x,y ...]"); System.exit(2); }
        long ms = Math.max(1, Long.parseLong(a[0]));
        int n = a.length - 1;
        float[][][] paths = new float[n][][];
        for (int f = 0; f < n; f++) {
            String[] pts = a[f + 1].split(":");
            if (pts.length < 2) { System.err.println("a path needs two points or more: " + a[f + 1]); System.exit(2); }
            paths[f] = new float[pts.length][2];
            for (int i = 0; i < pts.length; i++) {
                String[] xy = pts[i].split(",");
                paths[f][i][0] = Float.parseFloat(xy[0]);
                paths[f][i][1] = Float.parseFloat(xy[1]);
            }
        }

        Class<?> c;
        try { c = Class.forName("android.hardware.input.InputManagerGlobal"); }   // Android 14+
        catch (ClassNotFoundException e) { c = Class.forName("android.hardware.input.InputManager"); }
        im = c.getDeclaredMethod("getInstance").invoke(null);
        inject = c.getMethod("injectInputEvent", InputEvent.class, int.class);

        MotionEvent.PointerProperties[] props = new MotionEvent.PointerProperties[n];
        MotionEvent.PointerCoords[] coords = new MotionEvent.PointerCoords[n];
        for (int f = 0; f < n; f++) {
            props[f] = new MotionEvent.PointerProperties();
            props[f].id = f;
            props[f].toolType = MotionEvent.TOOL_TYPE_FINGER;
            coords[f] = new MotionEvent.PointerCoords();
            coords[f].pressure = 1f;
            coords[f].size = 1f;
        }

        long down = SystemClock.uptimeMillis();
        place(paths, coords, 0f);
        for (int f = 0; f < n; f++) {   // fingers land one after another within the same instant
            int action = f == 0 ? MotionEvent.ACTION_DOWN
                    : MotionEvent.ACTION_POINTER_DOWN | (f << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
            send(down, down, action, f + 1, props, coords);
        }
        long now;
        while ((now = SystemClock.uptimeMillis()) - down < ms) {
            place(paths, coords, (now - down) / (float) ms);
            send(down, now, MotionEvent.ACTION_MOVE, n, props, coords);
            Thread.sleep(8);
        }
        place(paths, coords, 1f);
        now = SystemClock.uptimeMillis();
        send(down, now, MotionEvent.ACTION_MOVE, n, props, coords);
        Thread.sleep(40);   // rest at the end point, so the gesture ends without a fling
        for (int f = n - 1; f >= 0; f--) {
            int action = f == 0 ? MotionEvent.ACTION_UP
                    : MotionEvent.ACTION_POINTER_UP | (f << MotionEvent.ACTION_POINTER_INDEX_SHIFT);
            send(down, SystemClock.uptimeMillis(), action, f + 1, props, coords);
        }
    }

    // Each finger's position at fraction t of its path, by distance along the path.
    static void place(float[][][] paths, MotionEvent.PointerCoords[] coords, float t) {
        for (int f = 0; f < paths.length; f++) {
            float[][] p = paths[f];
            float total = 0;
            for (int i = 1; i < p.length; i++) total += (float) Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
            float want = total * Math.min(1f, Math.max(0f, t));
            float x = p[p.length - 1][0], y = p[p.length - 1][1];
            for (int i = 1; i < p.length; i++) {
                float seg = (float) Math.hypot(p[i][0] - p[i - 1][0], p[i][1] - p[i - 1][1]);
                if (want <= seg && seg > 0) {
                    float k = want / seg;
                    x = p[i - 1][0] + (p[i][0] - p[i - 1][0]) * k;
                    y = p[i - 1][1] + (p[i][1] - p[i - 1][1]) * k;
                    break;
                }
                want -= seg;
            }
            if (total == 0) { x = p[0][0]; y = p[0][1]; }
            coords[f].x = x;
            coords[f].y = y;
        }
    }

    static void send(long down, long when, int action, int count,
                     MotionEvent.PointerProperties[] props, MotionEvent.PointerCoords[] coords) throws Exception {
        MotionEvent e = MotionEvent.obtain(down, when, action, count, props, coords, 0, 0, 1f, 1f, 0, 0,
                InputDevice.SOURCE_TOUCHSCREEN, 0);
        inject.invoke(im, e, 2);   // 2: wait until the event was handled
        e.recycle();
    }
}
