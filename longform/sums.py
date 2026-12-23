"""The arithmetic on screen: a receipt whose lines don't add up to its total, a split that shares out more than the whole,
a spreadsheet row whose formula doesn't give the value beside it. Viewers check these, so each one found is corrected once
by Claude, and a graphic that still doesn't add up is dropped for the line's own words (no Claude: dropped at once).

Only what can be worked out is judged: a figure or formula that can't be read is left alone, and figures are taken as
rounded the way they are printed ("$23.9B" is anything from 23.85 to 23.95 billion)."""
import ast
import json
import re

from . import llm, shots
from .episode import Episode, beat_id
from .segments import same_receipt

_SCALE = r"(thousand|million|billion|trillion|bn|mn|tn|[kmbt])\b"
_FIGURE = re.compile(r"[^\d.]*?(\d[\d,]*(?:\.\d+)?|\.\d+)\s*(?:" + _SCALE + r")?\s*([%¢]?)", re.I)
_SIZES = {"thousand": 1e3, "k": 1e3, "million": 1e6, "mn": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "b": 1e9,
          "trillion": 1e12, "tn": 1e12, "t": 1e12}


def figure(v) -> tuple | None:
    """(lowest, highest, unit of its last digit, "%", "¢", "size" or "" for how it is written) of a printed amount, or None
    when it isn't one plain amount (a range, a date, two figures, words around it)."""
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        v = f"{v:g}" if abs(v) < 1e6 else str(v)
    text = shots._signed(v).strip()
    m = _FIGURE.match(text)
    if not m or re.search(r"\d", text[m.end():]) or re.search(r"[A-Za-z]{2,}", text[m.end():]):
        return None
    head = text[:m.start(1)]
    if re.search(r"[A-Za-z]{4,}|[<>~≈]", head):   # ("about $3B", "over 40": not exact)
        return None
    digits = m[1].replace(",", "")
    scale = _SIZES.get((m[2] or "").lower(), 1.0) * (.01 if m[3] else 1.0)
    unit = 10.0 ** -len(digits.partition(".")[2]) * scale
    x = float(digits) * scale * (-1 if "-" in head or (text.startswith("(") and text.endswith(")")) else 1)
    return x - unit / 2, x + unit / 2, unit, m[3] or ("size" if m[2] else "")


def _calc(node, cells: list):
    """A formula's lowest and highest result, from each cell's; raises for anything but arithmetic."""
    if isinstance(node, ast.Expression):
        return _calc(node.body, cells)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value, node.value
    if isinstance(node, ast.Name):
        c = cells[int(node.id[1:]) - 1]
        return c[0], c[1]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        a, b = _calc(node.operand, cells)
        return (-b, -a) if isinstance(node.op, ast.USub) else (a, b)
    if isinstance(node, ast.BinOp):
        (a, b), (c, d) = _calc(node.left, cells), _calc(node.right, cells)
        if isinstance(node.op, ast.Add):
            return a + c, b + d
        if isinstance(node.op, ast.Sub):
            return a - d, b - c
        if isinstance(node.op, ast.Mult):
            every = [a * c, a * d, b * c, b * d]
        elif isinstance(node.op, ast.Div) and not c <= 0 <= d:
            every = [a / c, a / d, b / c, b / d]
        else:
            raise ValueError("not worked out")
        return min(every), max(every)
    raise ValueError("not worked out")


def _formula(text: str, cells: list, row: int) -> tuple:
    """The result of a row's formula, (lowest, highest, [the rows it uses, from 0]); raises when it can't be worked out."""
    f = str(text).lstrip("=").replace("$", "").replace("×", "*").replace("÷", "/").replace("−", "-").replace(",", ";").upper()

    def total(m):
        a, b = int(m[1]), int(m[2])
        return "(" + "+".join(f"B{k}" for k in range(a, b + 1)) + ")"
    f = re.sub(r"SUM\(B(\d+)\s*:\s*B(\d+)\)", total, f)
    f = re.sub(r"SUM\(([^()]*)\)", lambda m: "(" + m[1].replace(";", "+") + ")", f)
    f = re.sub(r"(\d+(?:\.\d+)?)%", r"(\1/100)", f)
    used = {int(n) for n in re.findall(r"\bB(\d+)\b", f)}
    if not used or ";" in f or not re.fullmatch(r"(?:B\d+|[\d.+\-*/() ])+", f) or max(used) >= row or min(used) < 1:
        raise ValueError("not a formula over the rows above")
    if any(cells[n - 1] is None for n in used):
        raise ValueError("a cell it uses isn't a plain figure")
    lo, hi = _calc(ast.parse(f, mode="eval"), cells)
    return lo, hi, sorted(n - 1 for n in used)


_LOSS = re.compile(r"\b(?:loss|losses|lost|loses|losing|shortfall|short|gap|deficit|debt|drop|dropped|fall|fell|down|decline|cut|less|fewer|behind|"
                   r"owed|owes|burned|hole|difference)\b", re.I)


_IN_SIZES = re.compile(r"\b(?:thousands?|millions?|billions?|trillions?|bn|mn|[kmbt])\b", re.I)
_IN_SHARES = re.compile(r"%|¢|\b(?:percent|per cent|percentage|cents?|share|rate|margin|interest|tax|growth|commission|cut|off|discount|increase|"
                        r"rise|change|fee)\b", re.I)


def _round_spare(value, unit: float) -> float:
    """How far a result may be from a big figure printed in round numbers: "$220M" can be anything from 215 to 225. None
    for one below a thousand, or with only one digit before its zeros."""
    digits = re.sub(r"\D", "", (re.search(r"\d[\d,]*(?:\.\d+)?", str(value)) or [""])[0]).lstrip("0")
    zeros = len(digits) - len(digits.rstrip("0"))
    return unit * 10 ** zeros / 2 if "." not in str(value) and len(digits) - zeros >= 2 and unit * int(digits or 0) >= 1000 else 0.0


def _sheet(shot: dict) -> list:
    rows = [r for r in shot.get("rows") or [] if isinstance(r, dict)]
    cells, bad = [figure(r.get("value")) for r in rows], []
    for k, r in enumerate(rows):
        if not r.get("formula") or cells[k] is None:
            continue
        try:
            lo, hi, used = _formula(r["formula"], cells, k + 1)
        except (ValueError, SyntaxError, ZeroDivisionError, IndexError, RecursionError):
            continue
        a, b, unit, how = cells[k]
        # the sign or size of a figure printed without one is sometimes in its label or the title ("percent of visitors",
        # "in millions"): then only the digits are judged. Said nowhere, it is a sum a thousand times out
        kinds = {cells[u][3] for u in used} | {how}
        bare = " ".join([str(shot.get("title") or "")] + [str(rows[u].get("label") or "") for u in used + [k] if not cells[u][3]])
        # (or the formula itself turns a share into a percent, "=B1/B2*100")
        factors = [1.0] + ([100.0, .01] if len(kinds & {"%", "¢"}) == 2 or ("" in kinds and _IN_SHARES.search(bare)) or re.search(r"[*/×÷]\s*100\b", str(r["formula"])) else []) \
            + ([1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9] if "size" in kinds and "" in kinds and _IN_SIZES.search(bare) else [])
        if a >= 0 and _LOSS.search(str(r.get("label") or "")):   # "Loss  $4.3B" is shown without its minus
            factors += [-f for f in factors]
        spare = max(unit / 2, _round_spare(r.get("value"), unit))
        if not any(min(lo * f, hi * f) <= b + spare and max(lo * f, hi * f) >= a - spare for f in factors):   # (cut short rather than rounded: fine)
            bad.append(f"row {k + 1} {r.get('label', '')!r} shows {r.get('value')} but {r['formula']} gives about "
                       f"{(lo + hi) / 2:,.6g}")
    return bad


_SUBTOTAL = re.compile(r"\bsub[\s-]?total\b", re.I)
_OFF = re.compile(r"\b(?:discount|coupon|refund|refunded|rebate|credit|savings|saved|less|minus|off)\b", re.I)


def _adds_up(lines: list, total: dict, what: str) -> list:
    """A receipt's printed lines against its total. A subtotal is not one more amount, and money off may be printed
    without its minus."""
    lines = [x for x in lines if not _SUBTOTAL.search(str(x.get("text") or ""))]
    amounts, tot = [figure(x.get("amount")) for x in lines], figure((total or {}).get("amount"))
    if not tot or not amounts or None in amounts or any((a[3] == "%") != (tot[3] == "%") for a in amounts):   # ("Tax  13%": not an amount to add)
        return []
    lo, hi = sum(a[0] for a in amounts), sum(a[1] for a in amounts)
    off = [(-a[1], -a[0]) if a[0] > 0 and _OFF.search(str(x.get("text") or "")) else a[:2] for x, a in zip(lines, amounts)]
    if sum(a[0] for a in off) <= tot[1] + tot[2] / 2 and sum(a[1] for a in off) >= tot[0] - tot[2] / 2:
        return []
    short = hi < tot[0] - tot[2] / 2 and len(amounts) > 1   # (one line alone is an example from a longer receipt)
    if lo > tot[1] + tot[2] / 2 or short:
        return [f"{what}: the lines add up to about {(lo + hi) / 2:,.6g} but the total shows {total.get('amount')}"]
    return []


def _shares(split: dict, total: dict) -> list:
    """A split's parts: none shown with another figure than it is drawn at, and together no more than the whole."""
    parts = [p for p in (split or {}).get("parts") or [] if isinstance(p, dict)]
    shown = [figure(p.get("text")) for p in parts]
    if not parts or None in shown:
        return []
    out, tot = [], figure((total or {}).get("amount"))
    if all(s[3] in ("%", "¢") for s in shown):
        if sum(s[0] for s in shown) > 1.005:
            out.append(f"the parts share out {sum((s[0] + s[1]) / 2 for s in shown):.0%} of each dollar")
    elif tot and not any(s[3] in ("%", "¢") for s in shown) and sum(s[0] for s in shown) > tot[1] + tot[2] / 2:
        out.append(f"the parts add up to more than the total, {total.get('amount')}")
    for p, s in zip(parts, shown):
        v, x = shots._amount(p.get("value")), (s[0] + s[1]) / 2
        if v and x and not any(abs(v / f - x) <= max(s[2], .01 * abs(x)) for f in (1, 100, 1e3, 1e6, 1e9, 1e-3, 1e-6, 1e-9)):   # (3.2 for "$3.2B")
            if not tot or abs(v / 100 * (tot[0] + tot[1]) / 2 - x) > max(s[2], .02 * abs(x)):   # (a percent beside dollars is fine)
                out.append(f"part {p.get('label', '')!r} is drawn at {v} but says {p.get('text')}")
    return out


def faults(shot: dict, before: list = ()) -> list:
    """_faults, for a shot of any shape: one too odd to be read is left alone, never a reason to stop the episode."""
    try:
        return _faults(shot, before)
    except Exception as e:
        print(f"  sums check: a graphic could not be read ({type(e).__name__}); left as it is", flush=True)
        return []


def _faults(shot: dict, before: list = ()) -> list:
    """What doesn't add up in a shot ([] when it all does, or can't be worked out). before: the receipt's lines already
    printed by the beats before it, which stay on the paper."""
    shot = shot if isinstance(shot, dict) else {}
    if shot.get("kind") == "sheet":
        return _sheet(shot)
    if shot.get("kind") == "split":
        said = {(x.get("text"), x.get("amount")) for x in shot.get("items") or []}
        lines = [x for x in before if (x.get("text"), x.get("amount")) not in said] + list(shot.get("items") or [])
        return _adds_up(lines, shot.get("total"), "the receipt") + _shares(shot.get("split"), shot.get("total"))
    if shot.get("kind") == "document" and shot.get("style") == "receipt":
        return _adds_up([x for x in shot.get("lines") or [] if x.get("amount")], shot.get("total"), "the receipt")
    return []


def wrong(sc: dict) -> list:
    """[(chapter, beat number, beat, faults)] for every graphic in the script that doesn't add up."""
    out = []
    for ci, ch in enumerate(sc.get("chapters", [])):
        prev, printed = None, []
        for bi, b in enumerate(ch.get("beats", [])):
            shot = b.get("shot") if isinstance(b.get("shot"), dict) else {}
            if shot.get("kind") == "split":
                printed = printed if prev and same_receipt(prev, shot) else []
                bad = faults(shot, printed)
                printed = printed + [x for x in shot.get("items") or [] if x not in printed]
                prev = shot
            else:
                prev, bad = None, faults(shot)
            if bad:
                out.append((ci, bi, b, bad))
    return out


def check(ep: Episode) -> list:
    """Correct the graphics that don't add up (one Claude call for all of them); drop those that still don't. Returns what
    was done, also saved to sums.json. Runs after the shot check and the fact check."""
    sc = ep.load("script.json")
    bad, report = wrong(sc), []
    if not bad:
        print("  sums check: every sum on screen adds up", flush=True)
        ep.save("sums.json", report)
        return report
    cast = sc.get("cast") if isinstance(sc.get("cast"), dict) else {}
    titles = {"episode": sc.get("title", ""), "chapters": [c.get("title", "") for c in sc.get("chapters", [])]}
    fixed = {}
    if llm.available():
        llm.STAGE["name"] = "sums check"
        ask = [{"id": beat_id(ci, bi, b), "say": b.get("say", ""), "facts": b.get("facts", []), "shot": b["shot"], "wrong": why}
               for ci, bi, b, why in bad]
        sheet = ep.load("research.json") if ep.has("research.json") else {}
        try:
            reply = llm.ask_json(
                "You correct the arithmetic on a documentary's on-screen graphics.",
                f"Fact sheet:\n{json.dumps(sheet, ensure_ascii=False)}\n\nThese graphics don't add up:\n"
                f"{json.dumps(ask, ensure_ascii=False)}\n\n"
                "Correct each one so that it does: a receipt's lines add up to its total, a split's parts add up to the whole, a "
                "formula gives the value in its row. Use only figures from the fact sheet, the narration (which stays as it is "
                "and must still match the graphic) or arithmetic on them; never invent an amount to make it fit. If a part of "
                "the total is unknown, add a line such as \"Everything else\" for the remainder. Keep the same kind and the same "
                'fields. Reply with JSON: {"shots":[{"id":"beat id","shot":{the whole corrected shot}}]}. Leave out one that '
                "can't be corrected honestly.")
            fixed = {str(x.get("id")): x["shot"] for x in (reply or {}).get("shots") or []
                     if isinstance(x, dict) and isinstance(x.get("shot"), dict)}
        except Exception as e:
            print(f"  sums check: Claude could not correct them ({str(e)[:160]})", flush=True)
    was = {id(b): b["shot"] for _, _, b, _ in bad}
    for ci, bi, b, _ in bad:
        new = fixed.get(beat_id(ci, bi, b))
        if new and new.get("kind", b["shot"]["kind"]) == b["shot"]["kind"]:
            try:
                b["shot"] = shots.fix_shot(dict(new, kind=b["shot"]["kind"]), cast, titles, ci)[0]
            except Exception as e:   # (its old sum is still wrong, so it is dropped below)
                print(f"  sums check: the correction could not be used ({str(e)[:120]})", flush=True)
    # dropped one at a time, then looked at again: a receipt prints on over several beats, so a beat dropped (or corrected)
    # can leave the next one short of its lines, or right on its own
    dropped = set()
    def drop(b):   # noqa: E306
        b["shot"] = shots.fallback({"kind": "board"}, b.get("say", ""), cast)
        dropped.add(id(b))
    for _, _, b, _ in bad:
        if shots.empty(b["shot"]):
            drop(b)
    while left := [x for x in wrong(sc) if id(x[2]) not in dropped]:
        if id(left[0][2]) not in was:   # (right until the beat before it changed)
            bad.append(left[0])
        drop(left[0][2])
    for ci, bi, b, why in sorted(bad, key=lambda x: x[:2]):
        done = "dropped" if id(b) in dropped else "corrected" if b["shot"] != was[id(b)] else "adds up now"
        report.append({"beat": beat_id(ci, bi, b), "wrong": why, "result": done})
        print(f"  sums check: {report[-1]['beat']} {done}: {'; '.join(why)}", flush=True)
    ep.save("script.json", sc)
    ep.save("sums.json", report)
    return report
