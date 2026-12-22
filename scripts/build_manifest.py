"""Collect the files placed in files/ and prepare them for the app.

Rules used to recognise a file from its name:
  - .html / .htm            -> mock test
  - .pdf with key/ans/solution in the name (or named like k01.pdf) -> answer key
  - any other .pdf          -> question paper
  - set number = the first 1-2 digit number found in the file name
    (e.g. "VP AIR 4 Question Paper.pdf", "Test-07 key.pdf", "p03.pdf")

Files are copied to www/files/ with clean names (p01.pdf, k01.pdf, m01.html)
and www/files/manifest.json is written for the app.
"""
import json
import os
import re
import shutil
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "files")
OUT = os.path.join(ROOT, "www", "files")
PREFIX = {"paper": "p", "key": "k", "mock": "m"}


def classify(name):
    base, ext = os.path.splitext(name)
    ext = ext.lower()
    low = base.lower()
    if ext in (".html", ".htm"):
        kind = "mock"
    elif ext == ".pdf":
        if (
            re.search(r"key|ans|solution", low)
            or re.search(r"(?:^|[^a-z])(?:ak|sol)(?:[^a-z]|$)", low)
            or re.match(r"^k[\s_\-]*\d", low)
        ):
            kind = "key"
        else:
            kind = "paper"
    else:
        return None
    # prefer a number written right after test/part/set/air (e.g. test01, Part Test-04, AIR 4)
    m = re.search(r"(?:test|part|set|air)[\s_\-]*0*(\d{1,2})(?!\d)", low)
    if m:
        n = int(m.group(1))
    else:
        nums = [int(x) for x in re.findall(r"\d+", base) if len(x) <= 2]
        if not nums:
            return None
        n = nums[0]
    return n, kind, ".html" if kind == "mock" else ".pdf"


# All mock tests use the same template. A small patch is added at the start of three of its
# functions so that record_hook.js can save the result (see record_hook.js).
MUST = [r"app-data-holder", r"const userAns = ", r"const subjectRanges = ", r"const qTime\b|\bqTime\s*="]
PATCHES = [
    # real submit / time over only (reopening a finished test does not come through here)
    (r"function finishTest\s*\(\s*\)\s*\{",
     "if(!done) __vpCapture(DATA.answers.map(function(a,i){var r=subjectRanges.filter(function(x){return i>=x.start&&i<x.end;})[0];"
     "return {id:i+1,subject:r?r.name:'',answer:a};}), function(i){return userAns[i];}, 0, qTime.reduce(function(a,b){return a+b;},0));"),
    (r"function showResults\s*\(\s*\)\s*\{", "__vpHome();"),
    (r"function doRestart\s*\(\s*\)\s*\{", "__vpReset();"),
]


def patch_submit(html):
    """Return (patched_html, True) or (html, False) if the layout is not recognised."""
    if not all(re.search(p, html) for p in MUST):
        return html, False
    out = html
    for anchor, js in PATCHES:
        m = re.search(anchor, out)
        if not m:
            return html, False
        out = out[: m.end()] + "\n" + js + "\n" + out[m.end():]
    return out, True


def copy_mock(src, dst):
    """Copy a mock test, patch its submit function and add the result-saving hook."""
    with open(os.path.join(ROOT, "scripts", "record_hook.js"), encoding="utf-8") as f:
        hook = f.read()
    with open(src, "r", encoding="utf-8", errors="surrogateescape", newline="") as f:
        html = f.read()
    html, ok = patch_submit(html)
    if ok:
        tag = '\n<script id="vpair-hook">\n' + hook + "\n</script>\n"
        m = re.search(r"<head[^>]*>", html, re.I)
        i = m.end() if m else 0
        html = html[:i] + tag + html[i:]
    with open(dst, "w", encoding="utf-8", errors="surrogateescape", newline="") as f:
        f.write(html)
    return ok


def main():
    if not os.path.isdir(SRC):
        print("ERROR: 'files/' folder not found. Put your PDFs and HTML files in it.")
        sys.exit(1)

    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)

    found = {}
    patched = {}
    skipped = []
    conflicts = []

    for name in sorted(os.listdir(SRC)):
        path = os.path.join(SRC, name)
        if not os.path.isfile(path):
            continue
        res = classify(name)
        if not res:
            skipped.append(name)
            continue
        n, kind, ext = res
        if (n, kind) in found:
            conflicts.append("Set %d %s: '%s' and '%s'" % (n, kind, found[(n, kind)], name))
            continue
        found[(n, kind)] = name
        dest = os.path.join(OUT, "%s%02d%s" % (PREFIX[kind], n, ext))
        if kind == "mock":
            patched[(n, kind)] = copy_mock(path, dest)
        else:
            shutil.copyfile(path, dest)

    manifest = {}
    for (n, kind), name in sorted(found.items()):
        ext = ".html" if kind == "mock" else ".pdf"
        manifest.setdefault(str(n), {})[kind] = "files/%s%02d%s" % (PREFIX[kind], n, ext)
        print("set %02d  %-6s <- %s" % (n, kind, name))

    with open(os.path.join(OUT, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)

    for (n, kind), ok in sorted(patched.items()):
        if ok:
            print("record hook ok  set %02d" % n)
        else:
            print("WARNING: set %02d mock test is a new layout, its result will NOT be saved in Test Records" % n)

    for s in sorted(manifest, key=int):
        missing = [k for k in ("paper", "key", "mock") if k not in manifest[s]]
        if missing:
            print("WARNING: set %s has no %s" % (s, ", ".join(missing)))
    for name in skipped:
        print("skipped (not recognised): " + name)

    if conflicts:
        print("\nERROR: two files match the same slot, rename one of them:")
        for c in conflicts:
            print("  - " + c)
        sys.exit(1)
    if not manifest:
        print("ERROR: no usable files found in files/")
        sys.exit(1)
    print("\n%d sets ready." % len(manifest))


if __name__ == "__main__":
    main()

