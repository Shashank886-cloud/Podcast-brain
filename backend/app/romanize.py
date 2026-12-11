"""Captions in Roman-script Hinglish, never in Devanagari.

Shashank, 2026-12-11: "when the audio is in English, the captions are in English, but when the podcast is in Hinglish
the captions need to be in hinglish not in the devnagri script". The show's transcripts write every word in Devanagari,
English words included (ऑप्टिमिस्टिक), so caption text taken from them has to be turned into the Roman script people
type on YouTube and WhatsApp: English words spelled as English ("optimistic"), Hindi words in everyday spelling
("aur har saal").

Claude does that (one short call on the editor's plan, read-only), because only a reader of the language knows that
"ऑप्टिमिस्टिक" is "optimistic" and that "नहीं" is written "nahi". If Claude can't be reached, a built-in letter-by-letter
transliteration is used instead, so a video never goes out with Devanagari captions; the log says which was used.
"""
from __future__ import annotations

import hashlib
import json
import re
import tempfile
from pathlib import Path

DEVANAGARI = re.compile(r"[ऀ-ॿ]")


def has_devanagari(text: str) -> bool:
    return bool(DEVANAGARI.search(text or ""))


# ------------------------------------------------------------------ the built-in fallback

_VOWELS = {"अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ऋ": "ri", "ए": "e", "ऐ": "ai", "ओ": "o",
           "औ": "au", "ऑ": "o", "ऍ": "e"}
_SIGNS = {"ा": "aa", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "ृ": "ri", "े": "e", "ै": "ai", "ो": "o", "ौ": "au",
          "ॉ": "o", "ॅ": "e"}
_CONS = {"क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
         "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
         "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
         "ष": "sh", "स": "s", "ह": "h", "क़": "q", "ख़": "kh", "ग़": "g", "ज़": "z", "ड़": "d", "ढ़": "dh", "फ़": "f", "य़": "y"}
_NUKTA = {"क": "q", "ख": "kh", "ग": "g", "ज": "z", "ड": "d", "ढ": "dh", "फ": "f"}
_DIGITS = {chr(0x0966 + i): str(i) for i in range(10)}
_OTHER = {"।": ".", "॥": ".", "ं": "n", "ँ": "n", "ः": "h", "ऽ": "", "॰": "."}


def _word(w: str) -> str:
    """One Devanagari word in plain Roman letters, with the silent final and middle 'a' left out (Hindi schwa rule)."""
    units: list[list[str]] = []   # [consonant, vowel] pairs; vowel None = inherent a, "" = none (virama)
    i = 0
    while i < len(w):
        ch = w[i]
        if ch in _CONS:
            c = _CONS[ch]
            if i + 1 < len(w) and w[i + 1] == "़":
                c = _NUKTA.get(ch, c)
                i += 1
            units.append([c, None])
        elif ch in _SIGNS and units and units[-1][1] is None:
            units[-1][1] = _SIGNS[ch]
        elif ch == "्" and units:
            units[-1][1] = ""
        elif ch in _VOWELS:
            units.append(["", _VOWELS[ch]])
        elif ch in ("ं", "ँ"):
            if units:
                units[-1].append("n")
        elif ch in _DIGITS:
            units.append([_DIGITS[ch], ""])
        elif ch in _OTHER:
            units.append([_OTHER[ch], ""])
        else:
            units.append([ch, ""])
        i += 1
    cons = [k for k, u in enumerate(units) if u[0] and u[1] is None]
    for k in cons:
        last = k == len(units) - 1 or all(not u[0] or not u[0].isalpha() for u in units[k + 1:])
        if last and k > 0:
            units[k][1] = ""          # final schwa is silent: "kamal" not "kamala"
        elif (0 < k < len(units) - 1 and units[k - 1][1] != "" and units[k + 1][0]
              and units[k + 1][1] not in ("", None)):
            units[k][1] = ""          # a middle schwa between two sounded syllables: "samajhna" not "samajhana"
    out = ""
    for k, u in enumerate(units):
        v = "a" if u[1] is None else u[1]
        nasal = u[2] if len(u) > 2 else ""
        if nasal and k + 1 < len(units) and units[k + 1][0] in ("n", "m"):
            nasal = ""                # मैंने -> maine, not mainne
        out += u[0] + v + nasal
    # everyday Hinglish spelling: ee/oo as i/u, a long final aa as a (naya, ki, bhi, nahin, mujhe)
    out = out.replace("ee", "i").replace("oo", "u")
    return re.sub(r"aa$", "a", out)


def transliterate(text: str) -> str:
    """Devanagari letters to Roman letters, word by word; anything else is left as it is."""
    return re.sub(r"[ऀ-ॿ]+", lambda m: _word(m.group(0)), text or "")


# ------------------------------------------------------------------ Claude, for real Hinglish spelling

PROMPT = """Rewrite each caption line below in Roman-script Hinglish, the way Indian YouTube captions are written:
- English words in normal English spelling (ऑप्टिमिस्टिक -> optimistic, गोल्स -> goals, रिसर्च -> research).
- Hindi words in everyday Roman spelling (और -> aur, नहीं -> nahi, क्योंकि -> kyunki, साल -> saal, हैं -> hain).
- Keep every word and the word order exactly as spoken. Never translate, never add or drop words, keep the punctuation.
- Lines already in Roman script stay as they are.
Answer with only one ```json block: a list of exactly {n} strings, one per line, in the same order.

The lines:
```json
{lines}
```"""


def _ask(lines: list[str]) -> list[str] | None:
    import os
    if os.environ.get("PB_ROMANIZE") == "builtin":   # tests: never call Claude
        return None
    from . import crossep
    folder = Path(tempfile.mkdtemp(prefix="pb_roman_"))
    try:
        reply = crossep.ask(folder, PROMPT.format(n=len(lines), lines=json.dumps(lines, ensure_ascii=False, indent=0)))
        m = re.findall(r"```json\s*\n(.*?)```", reply, re.S)
        out = json.loads(m[-1] if m else reply)
    except Exception:  # noqa: BLE001 - any failure falls back to the built-in transliteration
        return None
    if not isinstance(out, list) or len(out) != len(lines) or any(not isinstance(x, str) for x in out):
        return None
    return [transliterate(x) if has_devanagari(x) else x for x in out]


def lines(texts: list[str], cache: Path | None = None, log: Path | None = None) -> list[str]:
    """The same lines in Roman script. Lines without Devanagari come back unchanged; nothing is asked for them."""
    todo = sorted({t for t in texts if has_devanagari(t)})
    if not todo:
        return list(texts)
    key = hashlib.sha256("\n".join(todo).encode("utf-8")).hexdigest()[:16]
    saved = {}
    if cache and cache.exists():
        try:
            saved = json.loads(cache.read_text(encoding="utf-8"))
        except ValueError:
            saved = {}
    got = saved.get(key)
    how = "saved"
    if not got:
        got, how = _ask(todo), "Claude"
        if got is None:
            got, how = [transliterate(t) for t in todo], "built-in letter-by-letter transliteration (Claude wasn't reachable)"
        else:
            saved[key] = got
            if cache:
                cache.parent.mkdir(parents=True, exist_ok=True)
                cache.write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
    if log:
        with log.open("a", encoding="utf-8") as fh:
            fh.write(f"\n=== captions turned into Roman-script Hinglish ({len(todo)} lines, by {how}) ===\n")
    m = dict(zip(todo, got))
    return [m.get(t, t) for t in texts]


def srt(text: str, cache: Path | None = None, log: Path | None = None) -> str:
    """An SRT file with every caption line in Roman script; numbers and times untouched."""
    if not has_devanagari(text):
        return text
    rows = (text or "").replace("\r", "").split("\n")
    idx = [i for i, r in enumerate(rows) if has_devanagari(r)]
    new = lines([rows[i] for i in idx], cache, log)
    for i, r in zip(idx, new):
        rows[i] = r
    return "\n".join(rows)
