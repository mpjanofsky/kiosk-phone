#!/usr/bin/env python3
"""Checks the Kiosk Satellite rules a script can check (the kit's RULES.md marks them [checked]).

Usage: rules-check.py [--root DIR] [--src DIR ...]. Source folders come from --src, else kit.json "sources", else
src/. Runs standalone in any plugin repo (the manifest must be at --root).

Prints failures and warnings only; exits 1 on a failure. A line that breaks a rule on purpose carries
`// ks-rules: allow <rule> <reason>` with the reason written down where the project records its decisions.
"""
import json, re, sys
from pathlib import Path

args, ROOT, src_dirs = sys.argv[1:], Path(__file__).resolve().parents[1], []
while args:
    if args[0] == "--root" and len(args) > 1:
        ROOT, args = Path(args[1]).resolve(), args[2:]
    elif args[0] == "--src" and len(args) > 1:
        src_dirs, args = src_dirs + [args[1]], args[2:]
    else:
        sys.exit(__doc__)
manifest = json.loads((ROOT / "kiosk-satellite-plugin.json").read_text())
if not src_dirs:
    kit_json = ROOT / "kit.json"
    src_dirs = json.loads(kit_json.read_text()).get("sources", ["src"]) if kit_json.exists() else ["src"]
sources = {p: p.read_text() for d in src_dirs for p in sorted((ROOT / d).rglob("*.java"))}
fails, warns = [], []


def lines(pattern, rule):
    for path, text in sources.items():
        for n, line in enumerate(text.splitlines(), 1):
            if re.search(pattern, line) and "ks-rules: allow" not in line:
                fails.append("%s:%d: %s: %s" % (path.relative_to(ROOT), n, rule, line.strip()[:100]))


# Only the SDK: no reflection, no KS internals, no microphone capture.
lines(r"java\.lang\.reflect|Class\.forName\(|getDeclared(Field|Method|Constructor)|setAccessible\(", "reflection (SDK only)")
# The documented Android broadcast actions (me.jxl.kiosk_satellite.event.*/action.*) are a public contract.
lines(r"\bme\.jxl\.(?!kiosk\.plugins\b|kiosk_satellite\.(event|action)\.)", "KS internal class (SDK only)")
lines(r"\b(AudioRecord|MediaRecorder)\b", "microphone capture (the SDK excludes it)")

# Own package.
for path, text in sources.items():
    m = re.search(r"^\s*package\s+([\w.]+)", text, re.M)
    if m and m.group(1).startswith("me.jxl"):
        fails.append("%s: package %s: use your own package, not me.jxl.*" % (path.relative_to(ROOT), m.group(1)))

# Capabilities: declared exactly when used.
uses = {
    "overlay": r"\.(showOverlay|hideOverlay)\(",
    "screensaver": r"\.(publishScreensaver|publishScreensaverAsset|removeScreensaver)\(",
    "entities": r"\.(publishSensor|publishTextSensor|publishBinarySensor|publishSwitch|publishSelect)\(",
    "shizuku": r"\.(executeShizuku|shizukuState)\(",
    "native": r"\.nativeLibraryPath\(",
    "ha": r"\.(haCall|haSubscribe|haUnsubscribe)\(",
    "camera": r"\.(openCamera|closeCamera)\(",
    "barcode": r"\.(scanBarcode|cancelBarcodeScan)\(",
}
code = "\n".join(sources.values())
declared = set(manifest.get("capabilities", []))
for cap, pattern in uses.items():
    used = re.search(pattern, code) is not None
    if used and cap not in declared:
        fails.append("capability '%s' is used but not declared in the manifest" % cap)
    if cap in declared and not used:
        fails.append("capability '%s' is declared but not used (request only what the plugin uses)" % cap)
# face.recognition: getFaceRecognition, the face.recognition / face.arrival events; needs host.read and KS 2026.11.32.
face_used = re.search(r'"(getFaceRecognition|face\.recognition|face\.arrival)"', code) is not None
if face_used and "face.recognition" not in declared:
    fails.append("face.recognition is used (getFaceRecognition / face.* events) but the capability is not declared")
if "face.recognition" in declared and not face_used:
    fails.append("capability 'face.recognition' is declared but not used")
if "face.recognition" in declared and "host.read" not in declared:
    fails.append("face.recognition needs host.read as well")
host_used = re.search(r"\.(executeCommand|subscribe)\(", code) is not None
host_declared = declared & {"host.read", "host.control"}
if host_used and not host_declared:
    fails.append("executeCommand/subscribe used but neither host.read nor host.control is declared")
if host_declared and not host_used:
    fails.append("%s declared but no executeCommand/subscribe call" % ", ".join(sorted(host_declared)))

# No host calls in stop(): access is already revoked.
for path, text in sources.items():
    m = re.search(r"void\s+stop\s*\(\s*\)[^{]*\{", text)
    if not m:
        continue
    depth, i = 1, m.end()
    while i < len(text) and depth:
        depth += {"{": 1, "}": -1}.get(text[i], 0)
        i += 1
    body = text[m.end():i]
    if re.search(r"\bhost\s*\.\s*\w+\(", body) and "ks-rules: allow" not in body:
        warns.append("%s: stop() calls the host; KS has already revoked access (RULES.md Lifecycle)" % path.relative_to(ROOT))

# Icon: Community Plugins refuses a listed icon that is missing or not a 256 by 256 PNG of at most 256 KB.
icon = manifest.get("icon")
if icon is not None:
    path = ROOT / "assets" / str(icon)
    if not isinstance(icon, str) or not icon.endswith(".png") or ".." in icon or not path.is_file():
        fails.append("manifest icon must name a PNG under assets/ (got %r)" % icon)
    else:
        data = path.read_bytes()
        size = (int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")) if data[:8] == b"\x89PNG\r\n\x1a\n" else None
        if size != (256, 256) or len(data) > 256 * 1024:
            fails.append("assets/%s must be a 256 by 256 PNG of at most 256 KB" % icon)

# minAppVersion: the oldest KS release the plugin works on. KS 2026.10.40+ refuses a plugin that needs a newer one;
# Community Plugins requires it on new submissions and checks it names a published KS release.
min_app = manifest.get("minAppVersion")
if min_app is None:
    warns.append("manifest has no minAppVersion (Community Plugins requires it; set the oldest KS release the plugin works on)")
elif not isinstance(min_app, str) or not re.fullmatch(r"[0-9]{4}\.(?:[1-9]|1[0-2])\.(?:0|[1-9][0-9]{0,3})", min_app):
    fails.append("manifest minAppVersion must be a KS release such as 2026.10.40 (got %r)" % (min_app,))

# Setting types newer than 2026.10.40 need a matching minAppVersion (older KS reject the manifest).
NEWER_TYPES = {"action": (2026, 10, 42)}
def setting_types(items):
    for it in items or []:
        if isinstance(it, dict):
            yield it.get("type")
            if it.get("type") == "action" and it.get("default") != {}:
                fails.append("action setting '%s' must default to {}" % it.get("key"))
            yield from setting_types(it.get("fields"))
def release_tuple(v):
    return tuple(int(x) for x in v.split("."))
if isinstance(min_app, str) and re.fullmatch(r"[0-9]{4}\.[0-9]+\.[0-9]+", min_app):
    for t in sorted(set(setting_types(manifest.get("settings"))) & set(NEWER_TYPES)):
        if release_tuple(min_app) < NEWER_TYPES[t]:
            fails.append("setting type '%s' needs minAppVersion %s or later (got %s)" % (t, ".".join(map(str, NEWER_TYPES[t])), min_app))

# Capabilities and calls that older KS refuse or throw on: the minAppVersion must cover them.
if isinstance(min_app, str) and re.fullmatch(r"[0-9]{4}\.[0-9]+\.[0-9]+", min_app):
    if "face.recognition" in declared and release_tuple(min_app) < (2026, 11, 32):
        fails.append("face.recognition needs minAppVersion 2026.11.32 or later (older KS refuse the manifest; got %s)" % min_app)
if re.search(r"\.dataDirectory\(", code):
    warns.append("dataDirectory() (plugin storage) is in no KS release as of 2026.11.38: set minAppVersion to the release that has it "
                 "(KS-FACTS), and catch UnsupportedOperationException")

# README: size and the not-affiliated line.
readme = ROOT / "README.md"
if readme.exists():
    text = readme.read_text()
    if len(text.encode()) > 128 * 1024:
        fails.append("README.md is over 128 KB")
    if not re.search(r"not affiliated", text, re.I):
        warns.append("README.md has no 'not affiliated with or endorsed by Kiosk Satellite' line")

for f in fails:
    print("RULES: " + f)
for w in warns:
    print("RULES (warning): " + w)
sys.exit(1 if fails else 0)
