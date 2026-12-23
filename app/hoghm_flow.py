"""Conditions of a plan: 'STEP is WORD', joined with 'and'. The controller and the plan maker read them here."""
import json
import re

TERM = re.compile(r"\s*([A-Za-z][A-Za-z0-9._\-]*)\s+is(\s+not)?\s+")
WORD = re.compile(r"[A-Za-z][A-Za-z0-9_\-]{0,39}")


def parse_condition(text):
    """'verify is ["PASS"] and size is not big' -> [(step, negated, [words])]. All parts must hold. ValueError if it isn't one."""
    terms, at = [], 0
    while True:
        m = TERM.match(text, at)
        if not m:
            raise ValueError(text)
        at = m.end()
        if text[at:at + 1] == "[":
            words, at = json.JSONDecoder().raw_decode(text, at)
            if not words or not all(isinstance(w, str) and w for w in words):
                raise ValueError(text)
        else:
            w = WORD.match(text, at)
            if not w:
                raise ValueError(text)
            words, at = [w[0]], w.end()
        terms.append((m[1], bool(m[2]), words))
        rest = re.compile(r"\s+and\s+|\s*$").match(text, at)
        if not rest:
            raise ValueError(text)
        if rest.end() == len(text):
            if text[at:].strip():
                raise ValueError(text)
            return terms
        at = rest.end()


def condition_text(text):
    """The same condition for people: verify is PASS or WARN."""
    try:
        return " and ".join("%s is%s %s" % (n, " not" if no else "", " or ".join(words)) for n, no, words in parse_condition(text))
    except ValueError:
        return text
