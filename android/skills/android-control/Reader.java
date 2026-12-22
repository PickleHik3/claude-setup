import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.UiAutomation;
import android.graphics.Rect;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.accessibility.AccessibilityWindowInfo;

import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.OutputStream;
import java.lang.reflect.Constructor;
import java.lang.reflect.Method;
import java.math.BigInteger;
import java.net.InetAddress;
import java.net.ServerSocket;
import java.net.Socket;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Paths;
import java.security.SecureRandom;
import java.util.List;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Reads the screen for `ad` without starting uiautomator each time (AD_READER=1): one process keeps
 * the accessibility connection open and answers on a loopback port, then exits when nobody asks.
 * Requests are one line, "TOKEN dump" or "TOKEN find|gone MS TEXT"; the match is ui.py's --find --xy.
 *
 * app_process / Reader PORT IDLE_MS TOKEN_FILE
 */
public final class Reader {
    static UiAutomation ui;
    static final AtomicInteger busy = new AtomicInteger();
    static volatile long lastUse = SystemClock.elapsedRealtime();

    public static void main(String[] args) {
        Looper.prepareMainLooper(); // the accessibility client posts to it
        new Thread(() -> {
            try {
                serve(args);
            } catch (Throwable t) {
                t.printStackTrace(System.out);
                System.exit(1);
            }
        }).start();
        Looper.loop();
    }

    static void serve(String[] args) throws Exception {
        String name = args[0];
        final long idleMs = Long.parseLong(args[1]);
                ServerSocket server = new ServerSocket(Integer.parseInt(name), 4, InetAddress.getByName("127.0.0.1"));
        // Any app can reach a loopback port; only the shell can read the token. Written once the port
        // is ours, so a second start that loses the port leaves the first one's token alone.
        byte[] random = new byte[16];
        new SecureRandom().nextBytes(random);
        final String token = new BigInteger(1, random).toString(16);
        Files.write(Paths.get(args[2]), token.getBytes(StandardCharsets.UTF_8));
        HandlerThread thread = new HandlerThread("ui");
        thread.start();
        ui = connect(thread.getLooper());
        AccessibilityServiceInfo info = ui.getServiceInfo();
        info.flags |= AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
            | AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS
            | AccessibilityServiceInfo.FLAG_REPORT_VIEW_IDS;
        ui.setServiceInfo(info);
        Thread idle = new Thread(() -> {
            while (busy.get() > 0 || SystemClock.elapsedRealtime() - lastUse < idleMs) SystemClock.sleep(500);
            System.exit(0);
        });
        idle.setDaemon(true);
        idle.start();
        System.out.println("ready " + android.os.Process.myPid());
        System.out.flush();
        while (true) {
            Socket socket = server.accept();
            new Thread(() -> serve(socket, token)).start();
        }
    }

    static void serve(Socket socket, String token) {
        busy.incrementAndGet();
        try (Socket s = socket) {
            s.setSoTimeout(2000);
            String line = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8)).readLine();
            if (line != null && line.startsWith(token + " ")) answer(s, line.substring(token.length() + 1));
        } catch (Throwable t) {
            System.out.println(t);
        } finally {
            lastUse = SystemClock.elapsedRealtime();
            busy.decrementAndGet();
        }
    }

    static UiAutomation connect(Looper looper) throws Exception {
        Class<?> impl = Class.forName("android.app.UiAutomationConnection");
        Class<?> face = Class.forName("android.app.IUiAutomationConnection");
        Constructor<UiAutomation> make = UiAutomation.class.getDeclaredConstructor(Looper.class, face);
        make.setAccessible(true);
        Constructor<?> conn = impl.getDeclaredConstructor();
        conn.setAccessible(true);
        UiAutomation made = make.newInstance(looper, conn.newInstance());
        // Without this flag the user's own accessibility services stop while this is connected.
        Method connect = UiAutomation.class.getDeclaredMethod("connect", int.class);
        connect.setAccessible(true);
        connect.invoke(made, UiAutomation.FLAG_DONT_SUPPRESS_ACCESSIBILITY_SERVICES);
        return made;
    }

    static void answer(Socket socket, String line) throws Exception {
        String[] ask = line.split(" ", 3);
        String reply = "";
        if (ask[0].equals("dump")) {
            reply = dump();
        } else {
            // Polled here, so a wait costs the caller one round trip and ends as the text appears.
            boolean gone = ask[0].equals("gone");
            String text = ask[2].toLowerCase();
            long end = SystemClock.elapsedRealtime() + Long.parseLong(ask[1]);
            while (true) {
                int[] at = find(text);
                if (at != null != gone) { reply = gone ? "gone" : at[0] + " " + at[1]; break; }
                if (SystemClock.elapsedRealtime() >= end) break;
                SystemClock.sleep(80);
            }
        }
        OutputStream out = socket.getOutputStream();
        out.write(("ok\n" + reply + "\n").getBytes(StandardCharsets.UTF_8));
        out.flush();
        socket.shutdownOutput();
    }

    /** The centre of the first clickable node that has {@code text}, else of the first that has it. */
    static int[] find(String text) {
        long t = SystemClock.elapsedRealtime();
        ui.setServiceInfo(ui.getServiceInfo());
        int[][] best = new int[2][];
        for (AccessibilityWindowInfo window : ui.getWindows()) {
            if (window.getType() == AccessibilityWindowInfo.TYPE_APPLICATION) find(window.getRoot(), text, best);
        }
        t = SystemClock.elapsedRealtime() - t;
        if (t > 300) System.out.println("slow read: " + t + " ms");
        return best[0] != null ? best[0] : best[1];
    }

    static void find(AccessibilityNodeInfo n, String text, int[][] best) {
        if (n == null || best[0] != null || !n.isVisibleToUser()) return;
        String all = str(n.getText()) + " " + str(n.getContentDescription()) + " " + str(n.getViewIdResourceName());
        if (all.toLowerCase().contains(text)) {
            Rect r = new Rect();
            n.getBoundsInScreen(r);
            int kind = n.isClickable() ? 0 : 1;
            if (best[kind] == null) best[kind] = new int[]{(r.left + r.right) / 2, (r.top + r.bottom) / 2};
        }
        for (int i = 0; i < n.getChildCount(); i++) find(n.getChild(i), text, best);
    }

    static String str(CharSequence value) {
        return value == null ? "" : value.toString();
    }

    static String dump() {
        ui.setServiceInfo(ui.getServiceInfo()); // drops the node cache: a custom view may change without an event
        StringBuilder out = new StringBuilder("<hierarchy rotation=\"0\">");
        List<AccessibilityWindowInfo> windows = ui.getWindows();
        for (AccessibilityWindowInfo window : windows) {
            if (window.getType() != AccessibilityWindowInfo.TYPE_APPLICATION) continue;
            AccessibilityNodeInfo root = window.getRoot();
            if (root != null) node(out, root, 0);
        }
        return out.append("</hierarchy>").toString();
    }

    static void node(StringBuilder out, AccessibilityNodeInfo n, int index) {
        if (!n.isVisibleToUser()) return;
        Rect r = new Rect();
        n.getBoundsInScreen(r);
        out.append("<node index=\"").append(index).append('"');
        attr(out, "text", n.getText()); attr(out, "resource-id", n.getViewIdResourceName());
        attr(out, "class", n.getClassName()); attr(out, "package", n.getPackageName());
        attr(out, "content-desc", n.getContentDescription());
        flag(out, "checkable", n.isCheckable()); flag(out, "checked", n.isChecked());
        flag(out, "clickable", n.isClickable()); flag(out, "enabled", n.isEnabled());
        flag(out, "focusable", n.isFocusable()); flag(out, "focused", n.isFocused());
        flag(out, "scrollable", n.isScrollable()); flag(out, "long-clickable", n.isLongClickable());
        flag(out, "password", n.isPassword()); flag(out, "selected", n.isSelected());
        out.append(" bounds=\"[").append(r.left).append(',').append(r.top).append("][")
            .append(r.right).append(',').append(r.bottom).append("]\">");
        for (int i = 0; i < n.getChildCount(); i++) {
            AccessibilityNodeInfo c = n.getChild(i);
            if (c != null) node(out, c, i);
        }
        out.append("</node>");
    }

    static void flag(StringBuilder out, String name, boolean on) {
        out.append(' ').append(name).append("=\"").append(on).append('"');
    }

    static void attr(StringBuilder out, String name, CharSequence value) {
        out.append(' ').append(name).append("=\"");
        if (value != null) for (int i = 0; i < value.length(); i++) {
            char c = value.charAt(i);
            if (c == '&') out.append("&amp;"); else if (c == '<') out.append("&lt;");
            else if (c == '>') out.append("&gt;"); else if (c == '"') out.append("&quot;");
            else if (c == '\n') out.append("&#10;");
            else if (c < 32 || Character.isSurrogate(c) || c >= 0xFFFE) out.append('.');
            else out.append(c);
        }
        out.append('"');
    }
}
