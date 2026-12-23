"""Start menu search ranking. Pure Python."""
import math
import unicodedata


def normalise(text):
    text = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in text if not unicodedata.combining(ch)).casefold().strip()


def _words(text):
    out, cur = [], []
    for ch in text:
        if ch.isalnum():
            cur.append(ch)
        elif cur:
            out.append("".join(cur))
            cur = []
    if cur:
        out.append("".join(cur))
    return out


def _subsequence_score(query, text):
    """0..1 for a fuzzy in-order character match (compact matches score higher), 0 if no match."""
    if not query:
        return 0.0
    pos, first, last = 0, None, None
    for ch in query:
        idx = text.find(ch, pos)
        if idx < 0:
            return 0.0
        if first is None:
            first = idx
        last = idx
        pos = idx + 1
    span = last - first + 1
    return len(query) / span


def _camel_words(text):
    """Words of the original text, also split at camelCase boundaries ('UXTerm' -> ux, term)."""
    out = []
    for word in _words(text or ""):
        cur = word[0]
        for i in range(1, len(word)):
            prev, ch = word[i - 1], word[i]
            nxt = word[i + 1] if i + 1 < len(word) else ""
            if (prev.islower() and ch.isupper()) or (prev.isupper() and ch.isupper() and nxt.islower()):
                out.append(cur)
                cur = ch
            else:
                cur += ch
        out.append(cur)
        if len(out) > 1 and out[-1] != word:
            out.append(word)
    return [normalise(w) for w in out]


def token_score(entry, token):
    """Score one normalised token against an entry. Higher is better; 0 = no match."""
    name = normalise(entry.name)
    if not token:
        return 0.0
    if name == token:
        return 100.0
    if name.startswith(token):
        return 90.0
    if any(w.startswith(token) for w in _camel_words(entry.name)):
        return 80.0
    exec_name = normalise(getattr(entry, "exec_name", "") or "")
    if exec_name and exec_name.startswith(token):
        return 70.0
    generic = normalise(entry.generic_name or "")
    keywords = [normalise(k) for k in (entry.keywords or [])]
    if any(w.startswith(token) for w in _words(generic)) or any(k.startswith(token) for k in keywords):
        return 60.0
    if token in name:
        return 50.0
    if token in generic or any(token in k for k in keywords):
        return 40.0
    if len(token) >= 2:
        comment = normalise(entry.comment or "")
        cats = [normalise(c) for c in (entry.categories or [])]
        if any(w.startswith(token) for w in _words(comment)) or any(c.startswith(token) for c in cats):
            return 20.0
        fuzzy = _subsequence_score(token, name)
        if fuzzy >= 0.5:
            return 10.0 * fuzzy
    return 0.0


def score(entry, query, usage_count=0):
    tokens = _words(normalise(query)) or ([normalise(query)] if normalise(query) else [])
    if not tokens:
        return 0.0
    total = 0.0
    for tok in tokens:
        s = token_score(entry, tok)
        if s <= 0:
            return 0.0
        total += s
    base = total / len(tokens)
    if usage_count > 0:
        base += min(8.0, 2.0 * math.log2(1 + usage_count))
    return base


def rank(entries, query, usage=None, limit=None):
    """Entries matching query, best first; ties broken by name then id."""
    usage = usage or {}
    scored = []
    for e in entries:
        s = score(e, query, usage.get(e.id, 0))
        if s > 0:
            scored.append((-s, normalise(e.name), e.id, e))
    scored.sort(key=lambda t: t[:3])
    out = [t[3] for t in scored]
    return out[:limit] if limit else out
