#!/usr/bin/env python3
"""The Internet Recovery guide contract (format 1): one validator for pack, tests and the website.

  guide_contract.py FILE [--base URL]     prints "ok" or every problem, exit 1 on problems

The recovery's Help pages read a small JSON guide: the copy built into the image
(/inetrec/etc/guide.json = twrp/inetrec/ramdisk/inetrec/etc/guide.json) and, when connected,
the live one on the website (the url= of /inetrec/etc/help.conf). Both must pass these rules;
the engine checks the same rules with jq (twrp/inetrec/ramdisk/inetrec/lib/guide.jq), so a
guide this script accepts is accepted on the phone and the other way round.

  {"format": 1, "title": "...", "updated": "YYYY-MM-DD", "web": "<base URL>",
   "topics": [{"id": "...", "title": "...", "summary": "...", "text": "...", "web": "..."}]}

  * the file is at most 96 KiB of ASCII JSON (bytes 0x20-0x7E, tab, CR, LF; other characters
    only as \\u escapes inside strings that the recovery does not read), exactly one object (no
    second document after it); unknown extra keys are ignored, but nothing is nested deeper than
    64 levels and every number is finite and at most 1e300 in size (no NaN or Infinity);
  * format is the number 1 (anything else: the recovery keeps its built-in copy);
  * title: 1..80 characters; updated: YYYY-MM-DD; web: exactly the base URL;
  * topics: 1..24 objects, ids unique;
    id [a-z0-9-]{1,32}; title 1..48 characters; summary 0..80; text 1..6000 characters,
    paragraphs separated by a blank line, list items as "- item"; web: a string of at most 300
    characters (the recovery opens it only when it is the base URL followed by letters, digits
    and "-._#", else the base URL);
  * every string is printable ASCII (0x20-0x7E); "text" may also hold "\\n". The recovery's
    font is a Latin subset, so other characters could be missing on the phone.
"""
import json
import re
import sys

BASE_URL = "https://tahmidgaming700.github.io/lineageos-web-hub/recovery/"
GUIDE_URL = BASE_URL + "guide.json"
MAX_BYTES = 96 * 1024
MAX_TOPICS = 24
MAX_DEPTH = 64                 # [paths | length] | max in jq; the phone's jq refuses deep files
LIMITS = {"title": (1, 48), "summary": (0, 80), "text": (1, 6000)}
ID_RE = re.compile(r"[a-z0-9-]{1,32}")
DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FILE_BYTES = re.compile(rb"[\x20-\x7e\t\r\n]*")
PRINTABLE = re.compile(r"[\x20-\x7e]*")
PRINTABLE_NL = re.compile(r"[\x20-\x7e\n]*")
# what the recovery accepts after the base URL of a topic's "web" (else it opens the base URL)
WEB_TAIL_RE = re.compile(r"[a-z0-9._#-]{0,80}")


def _is_one(v):
    # the number 1 (jq's ".format == 1" accepts 1 and 1.0, never true or "1")
    return type(v) in (int, float) and v == 1


def _shape_problems(g):
    """Nesting deeper than MAX_DEPTH, or a number jq and Python would read differently."""
    out = []
    deepest, bad_number = 0, False
    stack = [(g, 0)]
    while stack:                      # no recursion: a deep file must not overflow the stack
        v, d = stack.pop()
        deepest = max(deepest, d)
        if isinstance(v, dict):
            stack.extend((c, d + 1) for c in v.values())
        elif isinstance(v, list):
            stack.extend((c, d + 1) for c in v)
        elif isinstance(v, (int, float)) and not isinstance(v, bool) and (v != v or abs(v) > 1e300):
            bad_number = True
    if deepest > MAX_DEPTH:
        out.append(f"it is nested deeper than {MAX_DEPTH} levels")
    if bad_number:
        out.append("a number is not finite or larger than 1e300")
    return out


def _no_constant(name):
    raise ValueError(f"{name} is not JSON")


def problems(data, base=BASE_URL):
    """bytes (the file) -> list of problems; empty when the guide is valid."""
    out = []
    if len(data) > MAX_BYTES:
        return [f"the file has {len(data)} bytes, more than {MAX_BYTES}"]
    if not FILE_BYTES.fullmatch(data):
        return ["the file has bytes other than printable ASCII, tab and line breaks"]
    try:
        g = json.loads(data.decode("ascii"), parse_constant=_no_constant)
    except (ValueError, RecursionError) as e:
        return [f"not valid JSON ({e})"]
    if not isinstance(g, dict):
        return ["not a JSON object"]
    if not _is_one(g.get("format")):
        return ["format is not 1"]
    out.extend(_shape_problems(g))

    def text(where, v, lo, hi, nl=False):
        if not isinstance(v, str):
            out.append(f"{where} is not a string")
        elif not (PRINTABLE_NL if nl else PRINTABLE).fullmatch(v):
            out.append(f"{where} has characters other than printable ASCII" + (" and line breaks" if nl else ""))
        elif not lo <= len(v) <= hi:
            out.append(f"{where} has {len(v)} characters (allowed {lo}..{hi})")

    text("title", g.get("title"), 1, 80)
    if not (isinstance(g.get("updated"), str) and DATE_RE.fullmatch(g["updated"])):
        out.append("updated is not YYYY-MM-DD")
    if g.get("web") != base:
        out.append(f"web is not {base}")
    topics = g.get("topics")
    if not isinstance(topics, list) or not 1 <= len(topics) <= MAX_TOPICS:
        out.append(f"topics is not a list of 1..{MAX_TOPICS} topics")
        return out
    seen = set()
    for i, t in enumerate(topics, 1):
        if not isinstance(t, dict):
            out.append(f"topic {i} is not an object")
            continue
        tid = t.get("id")
        if not (isinstance(tid, str) and ID_RE.fullmatch(tid)):
            out.append(f"topic {i}: id is not [a-z0-9-]{{1,32}}")
        elif tid in seen:
            out.append(f"topic {i}: id {tid!r} is used twice")
        else:
            seen.add(tid)
        for k, (lo, hi) in LIMITS.items():
            text(f"topic {i} {k}", t.get(k), lo, hi, nl=(k == "text"))
        text(f"topic {i} web", t.get("web"), 1, 300)
    return out


def web_for(topic_web, base=BASE_URL):
    """The address the recovery opens for a topic's "web" (same rule as guide.jq)."""
    if isinstance(topic_web, str) and topic_web.startswith(base) and ".." not in topic_web \
            and WEB_TAIL_RE.fullmatch(topic_web[len(base):]):
        return topic_web
    return base


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    base = BASE_URL
    if "--base" in argv:
        i = argv.index("--base")
        base = argv[i + 1]
        del argv[i:i + 2]
    if len(argv) != 1:
        sys.exit(__doc__)
    with open(argv[0], "rb") as f:
        probs = problems(f.read(), base)
    for p in probs:
        print("FAIL: " + p)
    if not probs:
        print("ok")
    return 1 if probs else 0


if __name__ == "__main__":
    sys.exit(main())
