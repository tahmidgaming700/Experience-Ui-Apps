"""Release workflow and forbidden-content checks for Experience UI Desktop Kit.

  python3 -m unittest discover -s tests/desktop -v

Stdlib only. Checks .github/workflows/experience-desktop-kit.yml (dispatch-only jobs, publish off by default,
least privilege per job, pre-release never "latest", signing rules, the exact release assets, and that it never
runs gbOS86's build, downloads from Google or uploads a disk image), the release notes, and guards every path
the Desktop Kit adds (app module, tools/desktop-kit, release notes, workflow, these tests) against gbOS86 or
Google files, Google branding in app resources, extra app permissions and system-property / identity changes.

GBOS86_CHECKOUT=/path/to/gbos-x86 also checks that none of our files copies a gbOS86 file or a long line of one.
"""
import os
import re
import shutil
import subprocess
import unittest
import xml.etree.ElementTree as ET

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
WORKFLOW_REL = ".github/workflows/experience-desktop-kit.yml"
WORKFLOW = os.path.join(REPO, WORKFLOW_REL)
NOTES_REL = "docs/releases/experience-desktop-kit-1.0.md"
NOTES = os.path.join(REPO, NOTES_REL)
APP_REL = "apps/experience-suite/desktopkit"
APP = os.path.join(REPO, APP_REL)
KIT_REL = "tools/desktop-kit"
KIT = os.path.join(REPO, KIT_REL)
MANIFEST = os.path.join(APP, "src", "main", "AndroidManifest.xml")
GRADLE = os.path.join(APP, "build.gradle.kts")
PUBLISH_SCRIPT = os.path.join(REPO, "scripts", "ci", "publish-release.sh")

PACKAGE = "com.experience.desktopkit"
VERSION = "1.0"
VERSION_CODE = "1"
TAG = "experience-desktop-kit-1.0"
APK = "ExperienceDesktopKit-1.0.apk"
PIN = "68f7b82084bf70b62e0d9629dcb76f712c6434ec"
ASSETS = {APK, "SHA256SUMS", "experience-desktop-kit-apply.sh", "experience-desktop-kit-private-build.yml"}
SECRETS = ("EXPERIENCE_DESKTOPKIT_KEYSTORE_B64", "EXPERIENCE_DESKTOPKIT_KEYSTORE_PASSWORD",
           "EXPERIENCE_DESKTOPKIT_KEY_ALIAS", "EXPERIENCE_DESKTOPKIT_KEY_PASSWORD")
ALLOWED_PERMISSIONS = {"android.permission.SET_WALLPAPER", "android.permission.WRITE_SECURE_SETTINGS"}

# Every path the Desktop Kit adds to this public repository.
OUR_PATHS = (APP_REL, KIT_REL, NOTES_REL, WORKFLOW_REL, "tests/desktop")
# gbOS86 internals and Google images that must never be present as files in those paths.
FORBIDDEN_NAMES = {"hook.sh", "stage0_init.sh", "sysupdate.sh", "sysupdate.pub", "libkm_compat.so",
                   "build_static_rro.py", "make_gbos86_image.sh", "apps_install.sh", "build.sh",
                   "bootx64.efi", "super.img", "recovery.zip"}
FORBIDDEN_EXTS = (".img", ".efi", ".zip", ".zst", ".xz", ".so", ".apk", ".jks", ".keystore", ".p12", ".pfx")
GOOGLE_WORDS = re.compile(r"googlebook|google|(?<!mono)chrome|lapis", re.I)  # ic_launcher_monochrome is fine
NEGATION = re.compile(r"\b(never|not|no|without|nothing|neither|nor)\b", re.I)
ANDROID_NS = "{http://schemas.android.com/apk/res/android}"
TOOLS_NS = "{http://schemas.android.com/tools}"


def slurp(path, mode="r"):
    with open(path, mode) as f:
        return f.read()


def our_files():
    """Repository-relative paths of the files under OUR_PATHS (tracked or new; not ignored build output)."""
    out = set()
    if shutil.which("git") and os.path.isdir(os.path.join(REPO, ".git")):
        r = subprocess.run(["git", "-C", REPO, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--",
                            *OUR_PATHS], capture_output=True)
        if r.returncode == 0:
            out = {p for p in r.stdout.decode().split("\0") if p and os.path.isfile(os.path.join(REPO, p))}
            return sorted(out)
    for rel in OUR_PATHS:
        top = os.path.join(REPO, rel)
        if os.path.isfile(top):
            out.add(rel)
        for root, dirs, files in os.walk(top):
            dirs[:] = [d for d in dirs if d not in ("build", ".gradle", ".kotlin", ".cxx", "__pycache__")]
            for f in files:
                out.add(os.path.relpath(os.path.join(root, f), REPO))
    return sorted(out)


def strip_kotlin_comments(src):
    """Kotlin/Java source without comments (string literals are kept)."""
    out, i, n = [], 0, len(src)
    while i < n:
        if src.startswith("/*", i):
            j = src.find("*/", i + 2)
            j = n if j < 0 else j + 2
            out.append("\n" * src.count("\n", i, j))
            i = j
        elif src.startswith("//", i):
            j = src.find("\n", i)
            i = n if j < 0 else j
        elif src[i] == '"':
            q = '"""' if src.startswith('"""', i) else '"'
            j = i + len(q)
            while j < n and not src.startswith(q, j):
                j += 2 if (q == '"' and src[j] == "\\") else 1
            j = min(n, j + len(q))
            out.append(src[i:j])
            i = j
        else:
            out.append(src[i])
            i += 1
    return "".join(out)


def _match_paren(s, i):
    """Index just after the ')' that closes the '(' at s[i] (quotes inside are skipped); len(s) if unclosed."""
    depth, j, n = 0, i, len(s)
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
            continue
        if c == "'":
            k = s.find("'", j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == '"':
            j = _scan_double_quoted(s, j)[0]
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def _scan_double_quoted(s, i):
    """(index after the closing quote, command substitutions inside) of the "..." string starting at s[i]."""
    j, n, subs = i + 1, len(s), []
    while j < n:
        c = s[j]
        if c == "\\":
            j += 2
        elif c == '"':
            return j + 1, subs
        elif s.startswith("$(", j):
            k = _match_paren(s, j + 1)
            subs.append(s[j:k])
            j = k
        elif c == "`":
            k = s.find("`", j + 1)
            k = n if k < 0 else k + 1
            subs.append(s[j:k])
            j = k
        else:
            j += 1
    return n, subs


def command_substitutions(text):
    """Every $( ... ) and `...` in text that is expanded as in an unquoted here-document (quotes are literal)."""
    out, j, n = [], 0, len(text)
    while j < n:
        if text[j] == "\\":
            j += 2
        elif text.startswith("$(", j):
            k = _match_paren(text, j + 1)
            out.append(text[j:k])
            j = k
        elif text[j] == "`":
            k = text.find("`", j + 1)
            k = n if k < 0 else k + 1
            out.append(text[j:k])
            j = k
        else:
            j += 1
    return out


HEREDOC = re.compile(r"(?<!<)<<(?!<)-?[ \t]*(\\|'|\")?([A-Za-z_][A-Za-z0-9_]*)")


def shell_code_lines(text):
    """(line number, line) of shell/YAML code: no full-line comments. The body of a quoted here-document
    (<<'EOF', <<"EOF", <<\\EOF) is user text and skipped; the body of an unquoted one still runs its command
    substitutions, so only those ($( ... ) and backticks) are kept from it."""
    lines, end, quoted = [], None, False
    for no, line in enumerate(text.splitlines(), 1):
        if end is not None:
            if line.strip() == end:
                end = None
            elif not quoted:
                subs = command_substitutions(line)
                if subs:
                    lines.append((no, " ".join(subs)))
            continue
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = HEREDOC.search(line)
        if m:
            end, quoted = m.group(2), m.group(1) is not None
        lines.append((no, line))
    return lines


MESSAGE_CMD = re.compile(r"\b(die|say|warn|echo|printf)\b[ \t]+")


def without_messages(line):
    """A shell line without the quoted text of a message to the user (die/say/warn/echo/printf "..."), which may
    give advice such as 'sudo chown ...' or mention a 'git checkout'. Only the quoted arguments are removed:
    command substitutions inside them and everything after them (`echo "x"; sudo y`) are kept."""
    out, j, n = [], 0, len(line)
    while True:
        m = MESSAGE_CMD.search(line, j)
        if not m:
            out.append(line[j:])
            return "".join(out)
        out.append(line[j:m.end()])
        k = m.end()
        while k < n and line[k] in "'\"":
            if line[k] == "'":
                e = line.find("'", k + 1)
                e, subs = (n if e < 0 else e + 1), []
            else:
                e, subs = _scan_double_quoted(line, k)
            out.append(" ".join(subs) if subs else "''")
            k = e
            ws = k
            while ws < n and line[ws] in " \t":
                ws += 1
            if ws > k and ws < n and line[ws] in "'\"":  # a further quoted argument of the same message
                out.append(line[k:ws])
                k = ws
        j = k


def paragraphs(text):
    """Markdown paragraphs and list items (a negation and the thing it negates may wrap across lines)."""
    return [p for p in re.split(r"\n\s*\n|\n(?=\s*(?:[-*]|\d+\.)\s)", text) if p.strip()]


class ScannerTest(unittest.TestCase):
    """The helpers the forbidden-content guards rely on do not hide live shell code."""

    def test_without_messages_keeps_code(self):
        self.assertEqual(without_messages('die "run sudo chown first"'), "die ''")
        self.assertIn("sudo y", without_messages('echo "x"; sudo y'))
        self.assertIn("sudo y", without_messages("echo 'x' 'z' && sudo y"))
        self.assertIn("$(sudo mount x)", without_messages('say "now $(sudo mount x) done"'))
        self.assertIn("`losetup -f`", without_messages('printf "%s\\n" "`losetup -f`"'))
        self.assertIn('>&2; bad=1', without_messages("printf '  CHANGED  %s\\n' \"$tok\" >&2; bad=1"))

    def test_heredoc_bodies(self):
        src = ("cat <<EOF\nadvice: never use sudo or --auto\nnow $(git -C \"$CHECKOUT\" checkout x)\nEOF\n"
               "cat <<'EOF'\n$(sudo literal text)\nEOF\n"
               "cat <<\"END\"\n`mount literal`\nEND\n"
               "done <<EOF\n$(printf '%s\\n' \"$dump\" | grep ' : start=')\nEOF\n"
               "grep -q x <<<\"$y\"\ntail\n")
        code = [l for _, l in shell_code_lines(src)]
        joined = "\n".join(code)
        self.assertIn('$(git -C "$CHECKOUT" checkout x)', joined)  # unquoted body: substitution scanned
        self.assertNotIn("advice", joined)                          # its plain text is not
        self.assertNotIn("sudo literal", joined)                    # quoted bodies are user text
        self.assertNotIn("mount literal", joined)
        self.assertIn("$(printf '%s\\n' \"$dump\" | grep ' : start=')", joined)
        self.assertIn("tail", code)                                 # a here-string opens no here-document
        self.assertEqual(command_substitutions("a $(b $(c) \"d)\") e `f` g"), ['$(b $(c) "d)")', "`f`"])


class WorkflowTest(unittest.TestCase):
    def setUp(self):
        self.text = slurp(WORKFLOW)
        self.test_job = self.text[self.text.index("\n  test:\n"):self.text.index("\n  publish:\n")]
        self.pub_job = self.text[self.text.index("\n  publish:\n"):]
        self.head = self.text[:self.text.index("\njobs:\n")]

    def test_dispatch_only_and_publish_off_by_default(self):
        self.assertRegex(self.text, r"\non:\n  push:\n    paths:\n      - \"\.github/workflows/experience-desktop-kit\.yml\"\n"
                                    r"  workflow_dispatch:\n    inputs:\n")
        for name, typ, default in (("publish", "boolean", "false"), ("tag", "string", TAG),
                                   ("allow_one_off_key", "boolean", "false")):
            m = re.search(r"\n      %s:\n((?:        .*\n)+)" % name, self.text)
            self.assertIsNotNone(m, name)
            self.assertIn("type: %s\n" % typ, m.group(1), name)
            self.assertIn("default: %s\n" % default, m.group(1), name)
        jobs = re.findall(r"\n  ([a-z_-]+):\n(?:    .*\n)*?    runs-on:", self.text)
        self.assertEqual(jobs, ["test", "publish"])
        self.assertIn("    if: ${{ github.event_name == 'workflow_dispatch' }}\n", self.test_job)
        self.assertIn("    if: ${{ github.event_name == 'workflow_dispatch' && inputs.publish }}\n", self.pub_job)
        self.assertIn("    needs: test\n", self.pub_job)
        # the tag from the dispatch form is validated before anything else, and must match VERSION
        self.assertIn('[[ "$TAG" == "experience-desktop-kit-$VERSION" ]]', self.test_job)
        self.assertIn('[[ "$TAG" == "experience-desktop-kit-$VERSION" ]]', self.pub_job)

    def test_least_privilege(self):
        self.assertRegex(self.head, r"\npermissions: \{\}\n")
        self.assertIn("    permissions:\n      contents: read\n", self.test_job)
        self.assertNotIn("write", re.sub(r"#.*", "", self.test_job.split("    steps:")[0]))
        self.assertIn("    permissions:\n      contents: write\n", self.pub_job)
        self.assertEqual(self.text.count("contents: write"), 1)
        self.assertEqual(self.text.count("GH_TOKEN"), 1)
        self.assertIn("GH_TOKEN: ${{ github.token }}", self.pub_job)
        # signing secrets only in the read-only test job; never in the job with the write token
        self.assertNotIn("secrets.", self.pub_job)
        for s in SECRETS:
            self.assertIn("secrets.%s" % s, self.test_job)
        checkouts = self.text.count("uses: actions/checkout@")
        self.assertEqual(checkouts, 2)
        self.assertEqual(self.text.count("persist-credentials: false"), checkouts)
        self.assertNotIn("pull_request_target", self.text)
        self.assertRegex(self.head, r"\nconcurrency:\n  group: experience-desktop-kit\n  cancel-in-progress: false\n")
        self.assertEqual(len(re.findall(r"\n    timeout-minutes: \d+\n", self.text)), 2)

    def test_actions_follow_repository_convention(self):
        # Third-party actions are referenced exactly as the other workflows of this repository reference them.
        others = ""
        wf_dir = os.path.dirname(WORKFLOW)
        for f in os.listdir(wf_dir):
            if f.endswith((".yml", ".yaml")) and f != os.path.basename(WORKFLOW):
                others += slurp(os.path.join(wf_dir, f))
        known = set(re.findall(r"uses: (\S+)", others))
        for ref in re.findall(r"uses: (\S+)", self.text):
            self.assertTrue(re.search(r"@[0-9a-f]{40}$", ref) or ref in known, ref)

    def test_pre_release_never_latest(self):
        calls = re.findall(r"bash scripts/ci/publish-release\.sh ((?:[^\n]*\\\n)*[^\n]*)", self.pub_job)
        self.assertEqual(len(calls), 1)
        self.assertRegex(calls[0], r'"\$OUT" true false\s*$')  # prerelease=true, latest=false
        self.assertNotRegex(self.text, r"make_latest:\s*true|--latest\b(?!=false)|prerelease:\s*false")
        self.assertNotIn("gh release create", self.text)  # only through publish-release.sh
        script = slurp(PUBLISH_SCRIPT)
        self.assertIn("if [[ $pre == true ]]; then flags=(--prerelease --latest=false);", script)

    def test_test_job_steps(self):
        t = self.test_job
        self.assertIn("sudo apt-get install -y -qq mtools dosfstools fdisk", t)
        self.assertIn("python3 -m unittest discover -s tests/desktop -v", t)
        self.assertIn("-Probolectric.dependency.dir=$RUNNER_TEMP/robolectric", t)
        for task in (":desktopkit:testDebugUnitTest", ":desktopkit:lintRelease", ":desktopkit:assembleRelease"):
            self.assertIn(task, t)
        self.assertIn("apksigner\" verify --print-certs", t)
        self.assertIn("certificate SHA-256 digest", t)
        self.assertIn("aapt2\" dump badging", t)
        self.assertIn("versionName='$VERSION'", t)
        self.assertIn("aapt2\" dump permissions", t)
        self.assertIn("android.permission.INTERNET", t)
        self.assertIn("SET_WALLPAPER|WRITE_SECURE_SETTINGS", t)
        self.assertRegex(self.head, r'\n  VERSION: "%s"\n' % re.escape(VERSION))
        self.assertRegex(self.head, r'\n  VERSION_CODE: "%s"\n' % VERSION_CODE)
        self.assertRegex(self.head, r"\n  PACKAGE: %s\n" % re.escape(PACKAGE))
        self.assertRegex(self.head, r"\n  APK: %s\n" % re.escape(APK))
        self.assertRegex(self.head, r"\n  NOTES: %s\n" % re.escape(NOTES_REL))
        self.assertTrue(os.path.isfile(NOTES))

    def test_signing_rules(self):
        t = self.test_job
        self.assertIn('if [[ $n != 0 && $n != 3 ]]; then', t)  # partial secrets fail
        self.assertIn('if [[ $n == 0 && "$PUBLISH" == true && "$ALLOW_ONE_OFF_KEY" != true ]]; then', t)
        self.assertIn("ALLOW_ONE_OFF_KEY: ${{ inputs.allow_one_off_key }}", t)
        self.assertIn("keytool -genkeypair", t)
        self.assertIn('rm -f out/aligned.apk "$ks"', t)  # no keystore left behind for the artifact
        self.assertIn("Signing certificate SHA-256:", t)
        self.assertIn("one-off key", t)
        # a re-publish signed by another certificate is refused
        self.assertIn('[[ -n "$old" && "$old" == "$SIGN_CERT" ]] ||', self.pub_job)
        self.assertIn("Refusing to replace it.", self.pub_job)
        # the guard fails closed: "asset absent" is decided from the release's asset list, and a failed download
        # of a released APK stops the publish (never a silent `if gh release download ... 2>/dev/null`)
        self.assertIn("--jq '.assets[].name'", self.pub_job)
        self.assertIn('grep -qxF -- "$APK" <<<"$assets"', self.pub_job)
        dl = re.findall(r"[^\n]*gh release download[^\n]*\n[^\n]*", self.pub_job)
        self.assertEqual(len(dl), 1, dl)
        self.assertNotRegex(dl[0], r"\bif\s+gh release download|2>\s*/dev/null|\|\|\s*true")
        self.assertRegex(dl[0], r"\n\s*\|\| \{ echo \"::error::cannot download the released \$APK[^\n]*; exit 1; \}")
        self.assertIn('[[ -n "$cert" && "$cert" == "$SIGN_CERT" ]]', self.pub_job)

    def test_assets(self):
        t = self.test_job
        self.assertIn("cp tools/desktop-kit/apply.sh out/experience-desktop-kit-apply.sh", t)
        self.assertIn("cp tools/desktop-kit/private-build.yml out/experience-desktop-kit-private-build.yml", t)
        self.assertIn('sha256sum "$APK" experience-desktop-kit-apply.sh experience-desktop-kit-private-build.yml > SHA256SUMS', t)
        self.assertTrue(os.path.isfile(os.path.join(KIT, "apply.sh")))
        self.assertTrue(os.path.isfile(os.path.join(KIT, "private-build.yml")))
        m = re.search(r"want=\"\$\(printf '%s\\n' (.*) \| sort\)\"", self.pub_job)
        self.assertIsNotNone(m)
        self.assertEqual(set(m.group(1).replace('"$APK"', APK).split()), ASSETS)
        self.assertIn('( cd "$OUT" && sha256sum -c SHA256SUMS )', self.pub_job)
        # uploads: only out/ and the notes (the assets), and the optional design previews
        paths = []
        for block in re.findall(r"uses: actions/upload-artifact@\S+\n        with:\n((?:          .*\n)+)", self.text):
            m = re.search(r"\n?          path: (\|\n((?:            .*\n)+)|.*\n)", block)
            self.assertIsNotNone(m, block)
            paths += m.group(2).split() if m.group(2) else [m.group(1).strip()]
        self.assertEqual(sorted(set(paths)), sorted({"out/", "release-notes.md", "${{ runner.temp }}/previews/"}))
        self.assertIn('cat "$NOTES"', t)

    def test_never_builds_or_downloads_gbos86_or_google(self):
        low = self.text.lower()
        for word in ("build.sh", "dl.google.com", "super.img", "lapis", "recovery.zip", "gbos-x86.git",
                     "git clone", "./build", "make_gbos86_image", "resetprop", "setprop", "--auto",
                     "device_model", "device_serial", "zstd", "split -b"):
            self.assertNotIn(word, low, word)
        self.assertNotRegex(self.text, r"\n\s+repository:")  # never checks out another repository
        # every download is the Robolectric runtime from Maven Central (or its Google Cloud mirror)
        for url in re.findall(r"https?://[^\s\"']+", re.sub(r"(?m)^\s*#.*$", "", self.text)):
            self.assertRegex(url, r"^https://(maven-central\.storage-download\.googleapis\.com|repo1\.maven\.org)/maven2/", url)
        self.assertNotRegex(self.text, r"\.img\b(?!\|)")  # no image file is named (only the APK content guard)

    def test_yaml_parses(self):
        try:
            import yaml
        except ImportError:
            self.skipTest("PyYAML not installed")
        for path in (WORKFLOW, os.path.join(KIT, "private-build.yml")):
            if not os.path.isfile(path):
                continue
            doc = yaml.safe_load(slurp(path))
            self.assertIn("jobs", doc, path)
        doc = yaml.safe_load(self.text)
        self.assertEqual(set(doc["jobs"]), {"test", "publish"})
        self.assertEqual(doc["permissions"], {})
        self.assertEqual(doc["jobs"]["test"]["permissions"], {"contents": "read"})
        self.assertEqual(doc["jobs"]["publish"]["permissions"], {"contents": "write"})
        self.assertEqual(set(doc[True]), {"push", "workflow_dispatch"})  # "on" parses as True in YAML 1.1


class ReleaseNotesTest(unittest.TestCase):
    def setUp(self):
        self.text = slurp(NOTES)

    def test_house_style_and_honesty(self):
        t = self.text
        flat = " ".join(t.split())
        self.assertTrue(t.startswith("# Experience UI Desktop Kit 1.0 (pre-release)"))
        self.assertIn("Not tested on a device", t)
        self.assertIn(PIN, t)
        self.assertIn("https://github.com/linuxkid473/gbos-x86", t)
        self.assertIn("licence", t)
        self.assertNotRegex(t, r"\blicen[sc]e[sd]? under\b|\blicense\b")  # British spelling, no licence claim
        self.assertIn("Google's terms", t)
        self.assertRegex(t, r"(?i)keep your self-built images private")
        self.assertIn("adb shell pm grant com.experience.desktopkit android.permission.WRITE_SECURE_SETTINGS", t)
        self.assertIn("adb uninstall com.experience.desktopkit", t)
        for word in ("Haswell", "AVX2", "AMD Zen", "experimental", "Secure Boot off", "Settings.Global device_name",
                     "theme_customization_overlay_packages", "one-off key", "::/gbos/apps/ExperienceDesktopKit.apk",
                     "GBOS", "GBOSSYS", APK, "SHA256SUMS", "experience-desktop-kit-apply.sh",
                     "experience-desktop-kit-private-build.yml"):
            self.assertIn(word, flat, word)
        # never a claim of hardware testing: every "tested on a device/laptop/..." is negated
        for m in re.finditer(r"(?i)\btested on (?:a|the|my|real|your) (?:device|laptop|hardware|computer)", flat):
            self.assertRegex(flat[max(0, m.start() - 12):m.start()], r"(?i)\bnot\b|\bnever\b|unit-", m.group(0))

    def test_identity_advice_is_only_negative(self):
        for p in paragraphs(slurp(NOTES)) + paragraphs(slurp(os.path.join(KIT, "README.md"))
                                                       if os.path.isfile(os.path.join(KIT, "README.md")) else ""):
            if re.search(r"--auto|DEVICE_MODEL|DEVICE_SERIAL|resetprop|setprop", p):
                self.assertRegex(p, NEGATION, p)

    def test_build_mode_is_named(self):
        # gbOS86's menu default (Enter) is "Auto-tailored", the same as --auto: the notes name the build mode and
        # warn against the default in a negated sentence; the checksum check works with a partial download.
        flat = " ".join(self.text.split())
        for cmd in ("./build.sh --standard", "./build.sh --looper", "dist/gbOS86-YYYYMMDD.img",
                    "dist/gbOS86-looper-YYYYMMDD.img", "sha256sum -c --ignore-missing SHA256SUMS"):
            self.assertIn(cmd, flat, cmd)
        self.assertNotRegex(flat, r"sha256sum -c SHA256SUMS")
        warned = [p for p in paragraphs(self.text) if re.search(r"(?i)auto-tailored", p)]
        self.assertTrue(warned)
        for p in warned:
            self.assertRegex(p, r"(?i)\bdo not run `\./build\.sh` without a mode\b", p)
            self.assertIn("--auto", p)
        self.assertRegex(flat, r"(?i)dualboot install \(menu options 2 and 5[^)]*\) makes no image")


class ForbiddenContentTest(unittest.TestCase):
    def setUp(self):
        self.files = our_files()

    def test_no_gbos86_or_google_files(self):
        self.assertIn(WORKFLOW_REL, self.files)
        for rel in self.files:
            base = os.path.basename(rel).lower()
            self.assertNotIn(base, FORBIDDEN_NAMES, rel)
            self.assertFalse(base.endswith(FORBIDDEN_EXTS), rel)
            self.assertNotRegex(rel.lower(), r"(^|/)(lapis|usb/patched|gbos-x86)(/|$)", rel)
            self.assertLess(os.path.getsize(os.path.join(REPO, rel)), 2 * 1024 * 1024, rel)  # no blobs

    def test_no_google_branding_in_app_resources(self):
        for rel in self.files:
            if not rel.startswith(APP_REL + "/"):
                continue
            # resource / asset names: no Googlebook, Google, Chrome or lapis artwork
            if "/res/" in rel or "/assets/" in rel or rel.lower().endswith((".png", ".webp", ".jpg", ".jpeg", ".svg", ".gif")):
                self.assertNotRegex(rel, GOOGLE_WORDS, rel)
            if "/res/" in rel and rel.endswith(".xml"):
                self.assertNotRegex(slurp(os.path.join(REPO, rel)), r"(?i)googlebook|google logo|(?<!mono)chrome", rel)
        if os.path.isfile(MANIFEST):
            m = slurp(MANIFEST)
            self.assertNotRegex(re.sub(r"<!--.*?-->", "", m, flags=re.S), GOOGLE_WORDS)

    def test_manifest_permissions(self):
        if not os.path.isfile(MANIFEST):
            self.skipTest("app manifest not written yet")
        root = ET.parse(MANIFEST).getroot()
        self.assertIsNone(root.get(ANDROID_NS + "sharedUserId"))
        self.assertIsNone(root.get("coreApp"))
        used = {e.get(ANDROID_NS + "name") for e in root.iter("uses-permission")
                if e.get(TOOLS_NS + "node") != "remove"}
        self.assertNotIn("android.permission.INTERNET", used)
        self.assertTrue(used <= ALLOWED_PERMISSIONS, used - ALLOWED_PERMISSIONS)
        self.assertEqual(list(root.iter("uses-permission-sdk-23")), [])
        declared = [e for e in root.iter("permission") if e.get(TOOLS_NS + "node") != "remove"]
        self.assertEqual(declared, [])
        # removed library permissions are only our own package's
        for e in root.iter("uses-permission"):
            if e.get(TOOLS_NS + "node") == "remove":
                self.assertTrue(e.get(ANDROID_NS + "name").startswith("${applicationId}."))
        app = root.find("application")
        self.assertIsNotNone(app)
        self.assertNotEqual(app.get(ANDROID_NS + "persistent"), "true")

    def test_gradle_constants(self):
        if not os.path.isfile(GRADLE):
            self.skipTest("app module not written yet")
        g = slurp(GRADLE)
        self.assertRegex(g, r'applicationId = "%s"' % re.escape(PACKAGE))
        self.assertRegex(g, r'namespace = "%s"' % re.escape(PACKAGE))
        self.assertRegex(g, r"versionCode = %s\b" % VERSION_CODE)
        self.assertRegex(g, r'versionName = "%s"' % re.escape(VERSION))
        self.assertNotRegex(strip_kotlin_comments(g), r"(?i)signingConfig|keystore|storePassword")
        settings = slurp(os.path.join(REPO, "apps", "experience-suite", "settings.gradle.kts"))
        self.assertRegex(settings, r'experienceStandaloneApps = listOf\([^)]*"desktopkit"')

    def test_no_system_property_or_identity_code_in_app(self):
        sources = [r for r in self.files if r.startswith(APP_REL + "/") and r.endswith((".kt", ".java", ".kts"))]
        bad = re.compile(r"\bresetprop\b|\bsetprop\b|SystemProperties|Build\.SERIAL|\bgetSerial\(|"
                         r"\"(ro|persist)\.[a-z]|ro\.build\.fingerprint|ro\.product\.|ro\.serialno|"
                         r"android\.os\.SystemProperties|PlayIntegrity|KeyAttestation|\"/system/|\"/vendor/")
        spawn = re.compile(r"ProcessBuilder|Runtime\.getRuntime\(\)|\.exec\(")
        for rel in sources:
            code = strip_kotlin_comments(slurp(os.path.join(REPO, rel)))
            for no, line in enumerate(code.splitlines(), 1):
                if bad.search(line):
                    # only user-facing text that says it is NOT done ("ro.product.* properties are not changed")
                    self.assertRegex(line, NEGATION, "%s:%d: %s" % (rel, no, line.strip()))
                    self.assertNotRegex(line, r"\"(ro|persist)\.[a-z]|setprop|resetprop|SystemProperties",
                                        "%s:%d: %s" % (rel, no, line.strip()))
                if spawn.search(line) and "/src/main/" in rel:
                    # the one process the app may start is RootGrant's su -c "pm grant ..."
                    self.assertTrue(rel.endswith("/logic/RootGrant.kt"), "%s:%d: %s" % (rel, no, line.strip()))
        root_grant = os.path.join(APP, "src", "main", "java", "com", "experience", "desktopkit", "logic", "RootGrant.kt")
        if os.path.isfile(root_grant):
            code = strip_kotlin_comments(slurp(root_grant))
            self.assertIn('"pm grant $PACKAGE $PERMISSION"', code)
            self.assertIn('listOf("su", "-c", GRANT_COMMAND)', code)
            self.assertIn('"android.permission.WRITE_SECURE_SETTINGS"', code)

    def test_no_system_property_or_identity_code_in_tools(self):
        scripts = [r for r in self.files if r.startswith(KIT_REL + "/") and r.endswith((".sh", ".yml", ".yaml", ".py"))]
        self.assertIn(KIT_REL + "/apply.sh", scripts)
        # every script, the private-build template included: no property or identity change, never --auto
        identity = re.compile(r"\bresetprop\b|\bsetprop\b|ro\.(product|build|serialno|boot)|--auto\b|DEVICE_MODEL|"
                              r"DEVICE_SERIAL|\bKEEP_ZIP\b")
        # apply.sh, run on the user's own computer: no root, no mounting, no raw writes, no device access
        local = re.compile(r"\bmount\b|\bsudo\b|\bdd\b|\blosetup\b|\bkpartx\b|\bpm grant\b|\badb\b|\bcurl\b|\bwget\b")
        for rel in scripts:
            for no, line in shell_code_lines(slurp(os.path.join(REPO, rel))):
                self.assertNotRegex(line, identity, "%s:%d: %s" % (rel, no, line.strip()))
                if rel.endswith(".sh"):
                    self.assertNotRegex(without_messages(line), local, "%s:%d: %s" % (rel, no, line.strip()))
        # apply.sh never changes the user's gbOS86 checkout (only reads it with git and grep)
        code = "\n".join(without_messages(l) for _, l in shell_code_lines(slurp(os.path.join(KIT, "apply.sh"))))
        self.assertNotRegex(code, r"git\s+(-C\s+\S+\s+)?(checkout|reset|apply|am|commit|stash|clean|pull|merge|rebase)\b")
        self.assertNotRegex(code, r"\$CHECKOUT[^\s\"]*\"?\s*$|>\s*\"?\$\{?CHECKOUT")
        self.assertNotRegex(code, r"\bsed\s+-i\b|\bperl\s+-pi\b")

    def test_no_google_downloads_in_our_code(self):
        # Only the private template (for the user's own private repository) runs gbOS86's build, which downloads
        # Google's image itself; nothing of ours names a Google download URL.
        for rel in self.files:
            if rel.endswith((".kt", ".java", ".kts", ".sh", ".py", ".xml", ".yml", ".yaml")) and not rel.startswith("tests/"):
                code = slurp(os.path.join(REPO, rel))
                if rel.endswith((".sh", ".yml", ".yaml")):
                    code = "\n".join(l for _, l in shell_code_lines(code))
                self.assertNotIn("dl.google.com", code, rel)

    def test_readme_paragraph(self):
        readme = slurp(os.path.join(REPO, "README.md"))
        if "Desktop Kit" not in readme:
            self.skipTest("README has no Desktop Kit paragraph")
        p = readme[readme.index("Desktop Kit") - 200:readme.index("Desktop Kit") + 1500]
        self.assertIn(NOTES_REL, p)
        self.assertIn("not tested on a device", p.lower())


@unittest.skipUnless(os.environ.get("GBOS86_CHECKOUT"), "set GBOS86_CHECKOUT to a gbOS86 checkout")
class NoCopiedUpstreamTest(unittest.TestCase):
    """None of our files is a gbOS86 file, and none repeats a long line of one (short grep patterns only)."""

    def test_no_copies(self):
        import hashlib
        up = os.environ["GBOS86_CHECKOUT"]
        r = subprocess.run(["git", "-C", up, "ls-files", "-z"], capture_output=True, check=True)
        up_hashes, up_lines = set(), set()
        for rel in r.stdout.decode().split("\0"):
            p = os.path.join(up, rel)
            if not rel or not os.path.isfile(p) or os.path.getsize(p) > 4 * 1024 * 1024:
                continue
            data = slurp(p, "rb")
            up_hashes.add(hashlib.sha256(data).hexdigest())
            if b"\0" not in data[:4096]:
                for line in data.decode("utf-8", "replace").splitlines():
                    s = line.strip()
                    if len(s) >= 60:
                        up_lines.add(s)
        # boilerplate shared with the rest of this repository (an XML namespace line, a Gradle plugin line) is
        # not a copy: only lines that appear in gbOS86 and in no other file of ours count
        ours = set(our_files())
        r = subprocess.run(["git", "-C", REPO, "ls-files", "-z"], capture_output=True, check=True)
        for rel in r.stdout.decode().split("\0"):
            p = os.path.join(REPO, rel)
            if rel in ours or not up_lines or not os.path.isfile(p) or os.path.getsize(p) > 1024 * 1024:
                continue
            up_lines -= {l.strip() for l in slurp(p, "rb").decode("utf-8", "replace").splitlines()}
        hits = []
        for rel in sorted(ours):
            data = slurp(os.path.join(REPO, rel), "rb")
            self.assertFalse(hashlib.sha256(data).hexdigest() in up_hashes, "%s is a copy of a gbOS86 file" % rel)
            for no, line in enumerate(data.decode("utf-8", "replace").splitlines(), 1):
                if line.strip() in up_lines:
                    hits.append("%s:%d: %s" % (rel, no, line.strip()))
        self.assertEqual(hits, [], "lines repeated from gbOS86")


if __name__ == "__main__":
    unittest.main()
