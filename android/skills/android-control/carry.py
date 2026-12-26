#!/usr/bin/env python3
"""What a script needs to run on another host (`ad there`), packed into one tar.

    carry.py OUT.tgz KITDIR TARGET SERIAL [--with PATH]... -- CMD [ARG...]

The tar holds fs/<path>, every file under the path it has here, so a script keeps its own paths:
the command, each argument that is a file, each --with, and the files those scripts name, as far as
the names can be read (NAME=value lines, `cd`, the environment). A folder goes along empty, as a place
to write; only --with sends what is in it. Of $OUT the small text files go too, as a script may add to
them, and what a script compares; for each other file there goes a token, a small file with its number, so
that what a script clears, moves, copies or writes over there can be done here. Beside them: ad itself
with its built helpers, a targets file in which TARGET is a plain adb serial, and the environment the
scripts use.
Prints the files too big for the tar, one a line; OUT.tgz.sent names what went whole; notes go to stderr.

On the host, around the run in RUNDIR:
    carry.py start RUNDIR       notes what is there
    carry.py back RUNDIR        list: what is new or changed; and moved, gone: what became of the tokens
"""
import glob
import hashlib
import io
import json
import os
import re
import shlex
import stat
import sys
import tarfile

BIG = 2 << 20             # an APK, a recording: these go apart, as the difference to the last one
MOST = 40 << 20           # of small files together
HOME = os.path.expanduser("~")
STATE = "/tmp/ad-there"   # ad's own files over there; never brought back
KEEP = {"PATH", "HOME", "USER", "LOGNAME", "SHELL", "PWD", "OLDPWD", "TERM", "TMPDIR", "SHLVL", "_", "LANG", "DISPLAY"}
SECRET = re.compile(r"TOKEN|SECRET|PASSW|PASSPHRASE|CREDENTIAL|APIKEY|(^|_)(PASS|AUTH|PAT|KEYS?|COOKIES?)(_|$)", re.I)
READS = re.compile(r"(^|[\s;&(])(cmp|diff|compare) ")
TOKEN = "ad-there: earlier file %d\n"      # pictures.py knows it too
TEXT = re.compile(r"\.(txt|tsv|csv|jsonl?|log|md)$")
ALWAYS = ("SLOT", "OUT", "PKG", "APK", "AD_RUNAS_PRELUDE", "AD_READER", "AD_RUN")
SCRIPT = re.compile(r"\.(sh|bash|py|awk|sed|g)$")
ASSIGN = re.compile(r"(?:^|[\s;&(])([A-Za-z_]\w*)=(\"[^\"]*\"|'[^']*'|[^\s;&|)]*)")
VAR = re.compile(r"\$(?:\{(\w+)\}|(\w+))")
WORD = re.compile(r"[^\s;&|()<>`,=\[\]]+")


def note(*words):
    print("ad:", *words, file=sys.stderr)


class Load:
    def __init__(self, kit):
        self.files, self.dirs, self.big, self.used, self.left = {}, set(), [], set(), set()
        self.kits = {os.path.realpath(kit), os.path.join(HOME, ".claude/skills/android-control"), os.path.abspath(kit)}
        self.out = os.path.abspath(os.environ["OUT"]) if os.environ.get("OUT") else None

    def reachable(self, path):
        return path.startswith((HOME + "/", "/tmp/")) and not path.startswith(STATE)

    def named(self, path):
        """May a path go along because a script names it? A dot folder (keys, settings) only by --with."""
        inside = path[len(HOME) + 1:] if path.startswith(HOME + "/") else path
        inside = inside.removeprefix(".cache/")
        return self.reachable(path) and not re.search(r"(^|/)\.[^/.]", inside)

    def kit(self, path):
        return any(path == k or path.startswith(k + "/") for k in self.kits)

    def add(self, path, given, seen):
        """A file, or a folder: all of a given one, only the empty folder of a named one."""
        path = os.path.normpath(path)
        if self.kit(path) or path in self.files or path in self.big:
            return
        if not (self.reachable(path) if given else self.named(path)):
            if given:
                sys.exit(f"ad: there: {path} is not under {HOME} or /tmp, so it cannot go along")
            if self.reachable(path) and os.path.isfile(path):
                self.left.add(path)
            return
        if os.path.isdir(path):
            self.dirs.add(path)
            if given:
                for top, dirs, names in os.walk(path):
                    self.left.update(os.path.join(top, d) for d in dirs if d[0] == "." and d not in (".git", ".gradle"))
                    dirs[:] = [d for d in dirs if d[0] != "." and d not in ("build", "node_modules")]
                    self.dirs.add(top)
                    for n in names:
                        if n[0] == ".":     # .env and its like, unless asked for by name
                            self.left.add(os.path.join(top, n))
                        else:
                            self.add(os.path.join(top, n), given, seen)
            return
        if not os.path.isfile(path) or (not given and self.out and path.startswith(self.out + "/")):
            return      # what an earlier run left in $OUT is not an input
        if os.path.getsize(path) >= BIG:
            self.big.append(path)
            return
        self.files[path] = True
        if self.is_script(path):
            self.read(open(path, errors="replace").read(), path, dict(seen))

    def earlier(self):
        """What is in $OUT by now: the text files a script may add to, and the names of the others."""
        names = []
        for top, dirs, found in os.walk(self.out or "/none"):
            dirs[:] = [d for d in dirs if d[0] != "."]
            names += [os.path.join(top, n) for n in found if n[0] != "." and "\n" not in n]
            if len(names) > 5000:       # not a folder for pictures
                return []
        names = [n for n in names if self.reachable(n) and os.path.isfile(n) and not os.path.islink(n)]
        for n in names:
            if TEXT.search(n) and os.path.getsize(n) < BIG // 4:
                self.files.setdefault(n, True)
        return names

    @staticmethod
    def is_script(path):
        if os.path.getsize(path) > 300_000:
            return False
        if SCRIPT.search(path):
            return True
        with open(path, "rb") as f:
            return f.read(2) == b"#!"

    def read(self, text, path, seen):
        """Follows a script's text for the files it names. seen: the values of its variables so far."""
        here = os.path.dirname(path)
        bases = [os.getcwd(), here]

        def value(word):
            word = VAR.sub(lambda m: seen.get(m[1] or m[2], m[0]), word)
            return HOME + word[1:] if word == "~" or word.startswith("~/") else word

        for line in text.split("\n"):
            if line.lstrip().startswith("#") and not line.startswith("#!"):
                continue
            self.used.update(m[1] or m[2] for m in VAR.finditer(line))
            self.used.update(re.findall(r"environ(?:\.get\(|\[)['\"](\w+)", line))
            for name, v in ASSIGN.findall(line):
                if "dirname" in line and ("$0" in line or "BASH_SOURCE" in line) and v.lstrip('"').startswith("$("):
                    up = re.search(r"/(\.\.(?:/\.\.)*)", line)
                    seen[name] = os.path.normpath(os.path.join(here, up[1] if up else "."))
                elif "$(" not in v and "`" not in v:
                    seen[name] = value(v.strip("\"'"))
            plain = re.sub(r"\$\(dirname \"?\$\{?(0|BASH_SOURCE\S*?)\}?\"?\)", here, line).replace('"', "").replace("'", "")
            for m in re.finditer(r"(?:^|[\s;&(])cd +(\S+)", plain):
                to = value(m[1].rstrip(";"))
                for b in list(bases):
                    if os.path.isdir(os.path.join(b, to)):
                        bases.append(os.path.join(b, to))
                        self.add(os.path.join(b, to), False, seen)
                        break
            for word in WORD.findall(plain):
                word = value(word)
                if "$" in word or not re.search(r"/|\.\w+$", word) or "://" in word:
                    continue
                for b in dict.fromkeys(bases):
                    full = os.path.normpath(os.path.join(b, word))
                    found = sorted(glob.glob(full))[:60] if "*" in full else [full] if os.path.exists(full) else []
                    for f in found:
                        if self.out and f.startswith(self.out + "/") and READS.search(line) and os.path.isfile(f):
                            self.add(f, True, seen)
                        self.add(f, False, seen)
                    if found:
                        break
                    if word.startswith("/"):
                        if os.path.isdir(os.path.dirname(full)):
                            self.add(os.path.dirname(full), False, seen)
                        break


def main():
    out, kit, target, serial, *rest = sys.argv[1:]
    cut = rest.index("--")
    extra, cmd = rest[1:cut:2], rest[cut + 1:]
    load = Load(kit)
    load.dirs.update({HOME, "/tmp", os.getcwd()})
    if load.out:
        load.dirs.add(load.out)
    for path in [*extra, *cmd]:
        full = os.path.abspath(path)
        if os.path.isdir(full) and path not in extra:
            if load.reachable(full):
                load.dirs.add(full)
                if full != load.out and os.listdir(full):
                    load.left.add(full + "/")
        elif os.path.exists(full):
            load.add(full, True, os.environ)
        elif path in extra:
            sys.exit(f"ad: there: no such file: {path}")
    for name in ("APK",):       # a file handed over by name in the environment
        if os.path.isfile(os.environ.get(name, "")):
            load.add(os.path.abspath(os.environ[name]), True, os.environ)

    earlier = load.earlier()
    for n in sorted(load.used):
        if n in os.environ and n not in KEEP and SECRET.search(n):
            note(f"not sent: the variable {n}, as its name sounds like a secret")
    env = [f"export {n}={shlex.quote(os.environ[n])}" for n in sorted(load.used | set(ALWAYS))
           if n in os.environ and n not in KEEP and not SECRET.search(n)]
    real = os.path.realpath(kit)
    env += [f"export AD={shlex.quote(real + '/ad')} AD_TARGETS={STATE}/targets AD_LOG={STATE}/log.jsonl",
            f"export AD_NO_LEASE=1 AD_THERE=there TMPDIR={STATE}/tmp"]

    size = sum(os.path.getsize(f) for f in load.files)
    if size > MOST:
        sys.exit(f"ad: there: {size >> 20} MB of files to send; name fewer")
    with tarfile.open(out, "w:gz", compresslevel=3, dereference=True) as tar:
        def text(name, body):
            info = tarfile.TarInfo("fs" + name)
            info.size, info.mode, info.mtime = len(body), 0o644, 1
            tar.addfile(info, io.BytesIO(body))

        def folder(path):
            info = tarfile.TarInfo("fs" + path)
            info.type, info.mode = tarfile.DIRTYPE, 0o755
            tar.addfile(info)

        for path in sorted(load.dirs | {STATE + "/tmp"}):
            folder(path)
        for path in load.files:
            tar.add(path, "fs" + path, recursive=False)
        for number, path in enumerate(earlier):
            if path not in load.files and path not in load.big:
                text(path, (TOKEN % number).encode())
        text(STATE + "/out", "".join(n + "\n" for n in earlier).encode())
        text(STATE + "/targets", f"{target} {serial}\n".encode())
        text(STATE + "/env", ("\n".join(env) + "\n").encode())
        tar.add(__file__, f"fs{STATE}/carry.py")
        for name in sorted(os.listdir(real)):
            if name == "ad" or name.endswith((".py", ".java")) and os.path.isfile(os.path.join(real, name)):
                tar.add(os.path.join(real, name), f"fs{real}/{name}", recursive=False)
            if name.endswith(".java"):      # its helper, built here: another host may have no SDK
                tag = hashlib.sha256(open(os.path.join(real, name), "rb").read()).hexdigest()[:12]
                jar = os.path.join(os.environ.get("XDG_CACHE_HOME", HOME + "/.cache"), "ad", f"{name[:-5].lower()}-{tag}.jar")
                if os.path.isfile(jar):
                    tar.add(jar, f"fs{HOME}/.cache/ad/{os.path.basename(jar)}", recursive=False)
        for link in sorted(load.kits - {real}):
            if link.startswith((HOME + "/", "/tmp/")):
                info = tarfile.TarInfo("fs" + link)
                info.type, info.linkname = tarfile.SYMTYPE, real
                tar.addfile(info)
    for path in sorted(load.left):
        note(f"not sent: {path} (add --with {path} if the script needs it)")
    with open(out + ".sent", "w") as f:
        f.write("".join(n + "\n" for n in [*load.files, *load.big]))
    print("\n".join(load.big))


def there(root):
    """Each file of the run's home, but for ad's own and what tools leave behind."""
    for top, dirs, names in os.walk(root + "/fs"):
        at = top[len(root) + 3:]
        dirs[:] = [d for d in dirs if at + "/" + d != STATE and d not in ("__pycache__", ".android") and not (d == "ad" and at.endswith("/.cache"))]
        for n in names + [d for d in dirs if os.path.islink(os.path.join(top, d))]:
            yield f"{at}/{n}", os.path.join(top, n)


def start(root):
    with open(root + "/before", "w") as f:
        json.dump({path: os.lstat(full).st_ino for path, full in there(root)}, f)
    open(root + "/start", "w").close()


def back(root):
    state = root + "/fs" + STATE
    before = json.load(open(root + "/before"))
    since = os.stat(root + "/start").st_mtime_ns
    earlier = open(state + "/out").read().splitlines()
    new, moved = [], []
    for path, full in there(root):
        st = os.lstat(full)
        if not (stat.S_ISREG(st.st_mode) or stat.S_ISLNK(st.st_mode)):
            continue        # a pipe or a socket
        if st.st_size < 50 and stat.S_ISREG(st.st_mode):
            token = re.fullmatch(TOKEN.replace("%d", r"(\d+)").encode(), open(full, "rb").read())
            if token:
                was = earlier[int(token[1])]
                moved += [was, path] if was != path else []
                continue
        # Renaming changes a file's ctime; renaming its folder changes neither, only which file is at that path.
        if st.st_ctime_ns > since or before.get(path) != st.st_ino:
            new.append("." + path)
    with open(state + "/moved", "w") as f:
        f.write("".join(m + "\n" for m in moved))
    with open(state + "/gone", "w") as f:
        f.write("".join(p + "\n" for p in earlier if not os.path.lexists(root + "/fs" + p)))
    with open(root + "/list", "wb") as f:
        f.write(b"".join(os.fsencode(n) + b"\0" for n in new))


if len(sys.argv) == 3 and sys.argv[1] in ("start", "back"):
    {"start": start, "back": back}[sys.argv[1]](sys.argv[2])
else:
    main()
