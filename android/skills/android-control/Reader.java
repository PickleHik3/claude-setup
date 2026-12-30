import android.accessibilityservice.AccessibilityServiceInfo;
import android.app.UiAutomation;
import android.graphics.Rect;
import android.os.HandlerThread;
import android.os.Looper;
import android.os.SystemClock;
import android.view.accessibility.AccessibilityNodeInfo;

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
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.TimeoutException;
import java.util.concurrent.atomic.AtomicInteger;

/**
 * Reads the screen for `ad` without starting uiautomator each time: one process keeps
 * the accessibility connection open and answers on a loopback port, then exits when nobody asks.
 * Requests are one line, "TOKEN dump", "TOKEN quit" or "TOKEN find|still|gone MS TEXT"; the match is ui.py's
 * --find --xy, and still is a find on a screen at rest, for a tap. The token file holds "TOKEN PROOF": the first shows who asks, the second who answers.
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
        final String token = secret(), proof = secret();
        Files.write(Paths.get(args[2]), (token + " " + proof + "\n").getBytes(StandardCharsets.UTF_8));
        HandlerThread thread = new HandlerThread("ui");
        thread.start();
        ui = connect(thread.getLooper());
        AccessibilityServiceInfo info = ui.getServiceInfo();
        info.flags |= AccessibilityServiceInfo.FLAG_INCLUDE_NOT_IMPORTANT_VIEWS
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
            new Thread(() -> serve(socket, token, proof)).start();
        }
    }

    static void serve(Socket socket, String token, String proof) {
        boolean ours = false;
        try (Socket s = socket) {
            s.setSoTimeout(2000);
            String line = new BufferedReader(new InputStreamReader(s.getInputStream(), StandardCharsets.UTF_8)).readLine();
            // Checked first: another app's connections must not keep this running.
            ours = line != null && line.startsWith(token + " ");
            if (!ours) return;
            busy.incrementAndGet();
            answer(s, proof, line.substring(token.length() + 1));
        } catch (Throwable t) {
            System.out.println(t);
        } finally {
            if (ours) {
                lastUse = SystemClock.elapsedRealtime();
                busy.decrementAndGet();
            }
        }
    }

    static String secret() {
        byte[] random = new byte[16];
        new SecureRandom().nextBytes(random);
        return new BigInteger(1, random).toString(16);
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

    /** Every reply opens with the proof, so an app sitting on the port cannot pass for this. */
    static void answer(Socket socket, String proof, String line) throws Exception {
        String[] ask = line.split(" ", 3);
        if (ask[0].equals("still")) rest();
        String reply = ask[0].equals("quit") ? "" : ask[0].equals("dump") ? dump()
            : seek(ask[0].equals("gone"), Long.parseLong(ask[1]), ask[2].toLowerCase());
        OutputStream out = socket.getOutputStream();
        out.write((proof + (reply == null ? " unread" : " ok\n" + reply) + "\n").getBytes(StandardCharsets.UTF_8));
        out.flush();
        socket.shutdownOutput();
        // A screen that cannot be read may be a dead connection, and uiautomator needs its place.
        if (reply == null || ask[0].equals("quit")) System.exit(0);
    }

    static final long QUIET_MS = 300;

    /** How long a screen with no readable window, or a match that keeps moving, is given at least. */
    static final long SETTLE_MS = 2000;

    /**
     * "X Y" of the match, with those of other places after it (see also()), or "gone"; "" when the time is up,
     * null when no window could be read.
     * Polled here, so a wait costs the caller one round trip and ends as the text appears. A match
     * counts once two reads agree on where it is: a tap on something sliding in would miss it.
     */
    static String seek(boolean gone, long ms, String text) {
        long end = SystemClock.elapsedRealtime() + ms, settled = 0; // settled: when to stop waiting for that
        Match last = null;
        while (true) {
            AccessibilityNodeInfo root = root();
            Match[] best = new Match[2];
            find(root, text, best);
            Match at = best[0] != null ? best[0] : best[1];
            if (gone && root != null && at == null) return "gone";
            boolean settling = root == null || !gone && at != null;
            long now = SystemClock.elapsedRealtime();
            if (!settling) settled = 0; else if (settled == 0 || at != null && last == null) settled = now + SETTLE_MS;
            boolean over = now >= (settling ? Math.max(end, settled) : end);
            if (root == null && over) return null;
            if (!gone && at != null && (over || last != null && at.toString().equals(last.toString()))) {
                List<Match> found = new ArrayList<>();
                found.add(at);
                also(root, text, found);
                StringBuilder all = new StringBuilder();
                for (Match m : found) all.append(all.length() == 0 ? "" : " ").append(m);
                return all.toString();
            }
            if (over) return "";
            last = at;
            SystemClock.sleep(80);
        }
    }

    /** The active window's root, as uiautomator dumps it; null while there is none to read. */
    static AccessibilityNodeInfo root() {
        ui.setServiceInfo(ui.getServiceInfo()); // drops the node cache: a custom view may change without an event
        return ui.getRootInActiveWindow();
    }

    /** A node that has the text: where it is, and whether the text is all it says. */
    static final class Match {
        final Rect at = new Rect();
        final boolean whole;

        private Match(AccessibilityNodeInfo n, String text) {
            n.getBoundsInScreen(at);
            whole = str(n.getText()).equalsIgnoreCase(text) || str(n.getContentDescription()).equalsIgnoreCase(text);
        }

        /** Null when {@code n} does not have it. */
        static Match of(AccessibilityNodeInfo n, String text) {
            String all = str(n.getText()) + " " + str(n.getContentDescription()) + " " + str(n.getViewIdResourceName());
            return all.toLowerCase().contains(text) ? new Match(n, text) : null;
        }

        /** Its centre, "X Y". */
        @Override public String toString() {
            return (at.left + at.right) / 2 + " " + (at.top + at.bottom) / 2;
        }
    }

    /** Fills {@code best} with the first clickable node that has {@code text}, and the first other. */
    static void find(AccessibilityNodeInfo n, String text, Match[] best) {
        if (n == null || best[0] != null || !n.isVisibleToUser()) return;
        Match m = Match.of(n, text);
        int kind = n.isClickable() ? 0 : 1;
        if (m != null && best[kind] == null) best[kind] = m;
        for (int i = 0; i < n.getChildCount(); i++) find(n.getChild(i), text, best);
    }

    /**
     * Adds up to three other places a person could have meant to {@code found}, which holds the match. A card and
     * the screen behind it are read alike, so the match may be under the card. Not one that only contains the
     * text when the match is the text, nor a node inside one that is counted, or around it.
     */
    static void also(AccessibilityNodeInfo n, String text, List<Match> found) {
        if (n == null || found.size() == 4 || !n.isVisibleToUser()) return;
        Match m = Match.of(n, text);
        boolean other = m != null && !m.at.isEmpty() && (m.whole || !found.get(0).whole);
        if (other) for (Match f : found) if (f.at.contains(m.at) || m.at.contains(f.at)) other = false;
        if (other) found.add(m);
        for (int i = 0; i < n.getChildCount(); i++) also(n.getChild(i), text, found);
    }

    static String str(CharSequence value) {
        return value == null ? "" : value.toString();
    }

    /**
     * Until the screen is still: right after a tap it is the one before it. The first pause is for
     * the tap's own effect to begin; then up to 2 s for the events to stop.
     */
    static void rest() {
        SystemClock.sleep(QUIET_MS);
        try {
            ui.waitForIdle(QUIET_MS, SETTLE_MS);
        } catch (TimeoutException e) {
            // Something on it never rests: as it is, then.
        }
    }

    /** The window as XML, once it is still. */
    static String dump() {
        rest();
        AccessibilityNodeInfo root = root();
        for (long t = 0; root == null && t < SETTLE_MS; t += 80) {
            SystemClock.sleep(80);
            root = root();
        }
        if (root == null) return null;
        StringBuilder out = new StringBuilder("<hierarchy rotation=\"0\">");
        node(out, root, 0);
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
