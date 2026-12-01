#!/usr/bin/env python3
"""Eval report: scores the last output of run_tbc.py against the labels named in the package profile.

Prints accuracy with a 95% interval, the confusion by status, every wrong "compliant", cost, latency, and the
determinism check. Every number in the README comes from this command.

Run:  python eval_report.py --input DIR          the package in DIR, with its profile, output and recorded answers in the default places
      python eval_report.py --input DIR --profile FILE --out DIR --cache DIR      the same, each place given
Add --markdown to print the README table, --no-check to skip the re-run.
"""
import argparse
import contextlib
import io
import json
import math

import run_tbc as t

STATUSES = ("compliant", "deviation", "contradiction", "partial", "not_evidenced", "needs_person", "info")


def wilson(k: int, n: int) -> tuple[float, float]:
    """95% interval for a proportion (Wilson score). With few rows it is wide, and the report says so by printing it."""
    if not n:
        return 0.0, 1.0
    z, p = 1.96, k / n
    centre, half = (p + z * z / (2 * n)) / (1 + z * z / n), z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / (1 + z * z / n)
    return max(0.0, centre - half), min(1.0, centre + half)


def upper_bound_when_none_seen(n: int) -> float:
    """If 0 of n were wrong, the true rate is below this with 95% confidence."""
    return 1 - 0.05 ** (1 / n) if n else 1.0


def labels() -> tuple[list[dict], dict, str]:
    """Labelled rows in one shape, whatever file they come from: vendor, sheet, row, expected, ok (every acceptable status)."""
    key, blind = t.eval_file("answer_key"), t.eval_file("blind")
    if key:
        data = json.loads(key.read_text())
        rows = [{**r, "ok": [r["expected"]] + r["also_ok"]} for r in data["rows"]]
        return rows, data, key.name
    if blind:
        rows = [{"vendor": r["vendor"], "sheet": r["tbc_sheet"], "row": r["tbc_row"], "field": r["field"], "expected": r["expected_status"],
                 "ok": r["acceptable_statuses"], "case": "", "why": r.get("reasoning", "")} for r in json.loads(blind.read_text())]
        return rows, {}, blind.name
    return [], {}, ""


def score(results: dict) -> dict:
    rows, key, source = labels()
    cases = []
    for g in rows:
        got_row = next((r for r in results["vendors"].get(g["vendor"], {}).get("sheets", {}).get(g["sheet"], []) if r["row"] == g["row"]), None)
        got = (got_row.get("machine_status") or got_row["status"]) if got_row else "row missing"      # the tool's own status, not a reviewer's
        cases.append({**g, "got": got, "strict": got == g["expected"], "lenient": got in g["ok"],
                      "held": got == "needs_person" and "needs_person" not in g["ok"],
                      "vendor_value": got_row["vendor_value"] if got_row else None, "citation": got_row["citation"] if got_row else ""})
    n = len(cases)
    said_compliant = [c for c in cases if c["got"] == "compliant"]
    wrong_compliant = [c for c in said_compliant if "compliant" not in c["ok"]]
    truly_compliant = [c for c in cases if c["expected"] == "compliant"]
    out = {"source": source, "n": n, "strict": sum(c["strict"] for c in cases), "lenient": sum(c["lenient"] for c in cases),
           "held": sum(c["held"] for c in cases), "arguable_rows": sum(len(c["ok"]) > 1 for c in cases),
           "said_compliant": len(said_compliant), "wrong_compliant": wrong_compliant,
           "truly_compliant": len(truly_compliant), "missed_compliant": [c for c in truly_compliant if c["got"] != "compliant"],
           "not_compliant_rows": sum("compliant" not in c["ok"] for c in cases),
           "confusion": {e: {g: sum(c["expected"] == e and c["got"] == g for c in cases) for g in STATUSES} for e in STATUSES},
           "wrong": [c for c in cases if not c["lenient"]], "by_case": {}, "other": []}
    for c in cases:
        if c["case"]:
            hit = out["by_case"].setdefault(c["case"], [0, 0])
            hit[0] += c["lenient"]
            hit[1] += 1
    v = results["vendors"]
    if key.get("scope"):
        ok = sum(v[g["vendor"]]["scope"][g["tag"]]["status"] == g["status"] for g in key["scope"])
        out["other"].append(("Which items each vendor quotes or regrets", ok, len(key["scope"])))
    if key.get("conflicts"):
        flagged = {(f["sheet"], f["row"]) for f in results["epc_flags"]}
        out["other"].append(("Rows where the buyer's own documents disagree, flagged", sum((g["sheet"], g["row"]) in flagged for g in key["conflicts"]), len(key["conflicts"])))
    if key.get("contradictions"):
        found = sum(any(g["pattern"].lower() in " ".join((c["topic"], c["a"], c["b"], c["tq"])).lower() for c in v[g["vendor"]]["contradictions"]) for g in key["contradictions"])
        out["other"].append(("Planted contradictions inside one vendor's offer, found", found, len(key["contradictions"])))
    if key.get("unreadable"):
        found = sum(any(p["file"] == g["file"] and p["page"] == g["page"] for p in v[g["vendor"]]["unreadable_pages"]) for g in key["unreadable"])
        out["other"].append(("Pages with no readable text, detected", found, len(key["unreadable"])))
    if results.get("eval"):
        out["other"].append(("Gold checks written during the build", sum(e["pass"] for e in results["eval"]), len(results["eval"])))
    allrows = [r for x in v.values() for k in ("sheets", "mds") for rs in x[k].values() for r in rs]
    out["rows_total"] = len(allrows)
    out["unverified"] = sum(r["status"] in ("compliant", "deviation", "partial", "contradiction") and not r["verified"] for r in allrows)
    out["status_counts"] = {s: sum(r["status"] == s for r in allrows) for s in STATUSES}
    return out


# What code did to the model's proposals, counted from the note every changed row carries.
ACTIONS = (("Quotes dropped because they are not on the vendor's pages", "was not found on the vendor's pages"),
           ("Citations moved to the page that really has the quote", "citation corrected"),
           ("Values replaced by the quoted words (the value had figures or grades not in the quote)", "the quoted words are shown instead"),
           ("Drafted queries replaced by a plain one (a figure or grade came from nowhere)", "a plain TQ replaced it"),
           ("\"Compliant\" changed to deviation by the figure and grade comparison", "code changed compliant to deviation"),
           ("Rows found only on the wider search", "Found on the wider search"),
           ("Quotes removed as unrelated by the second read", "found the quoted words unrelated"),
           ("\"Compliant\" lowered to partial by the second read", "found the requirement only partly met"),
           ("Partial raised to compliant (second read says it meets; code finds no differing figure or grade)", "The first read hedged"),
           ("Rows sent to a person because the two reads disagree", "Sent to a person"),
           ("Rows sent to a person because the same statement was judged differently on another item", "The same vendor statement was judged"),
           ("Quotes removed because they carry the excluded qualifier (design against operating)", "about the other of"),
           ("Silent rows sent to a person because a page could not be read", "No readable text on"),
           ("Queries dropped on rows the buyer has not fixed yet", "has not fixed this row yet"))


def code_actions(results: dict) -> list[tuple[str, int]]:
    rows = [r for x in results["vendors"].values() for k in ("sheets", "mds") for rs in x[k].values() for r in rs]
    out = [("Rows where the final status differs from the first read's status", sum(bool(r.get("model_status")) and r["model_status"] != (r.get("machine_status") or r["status"]) for r in rows))]
    return out + [(name, sum(r["story"].count(mark) for r in rows)) for name, mark in ACTIONS]


def pct(k: int, n: int) -> str:
    lo, hi = wilson(k, n)
    return f"{k} of {n} ({k / n:.0%}; 95% interval {lo:.0%} to {hi:.0%})" if n else "no rows"


def lines(results: dict, s: dict, check: str, label: str) -> list[tuple[str, str]]:
    """The report as (measure, value) pairs. The README table is these pairs."""
    u = results["usage"]
    cost, rows = results["cost_usd_all_answers"], s["rows_total"]
    seconds = sum(x.get("seconds", 0) for x in u["steps"].values())
    out = [("Data set", label), ("Vendor rows with a result", f"{rows} ({sum(len(x['rows']) for x in results['sheets'])} template rows and "
                                                              f"{sum(len(x['rows']) for x in results['mds'])} data-sheet rows, each answered for {len(results['vendors'])} vendors where the vendor quotes the item)")]
    if s["n"]:
        out += [("Labelled rows", f"{s['n']} (from {s['source']}; {s['arguable_rows']} are marked arguable, with more than one acceptable status)"),
                ("Status correct, strict (the one expected status)", pct(s["strict"], s["n"])),
                ("Status correct, lenient (any acceptable status)", pct(s["lenient"], s["n"])),
                ("Wrong \"compliant\" (the tool says compliant, the label does not allow it)",
                 f"{len(s['wrong_compliant'])} of {s['said_compliant']} rows the tool called compliant"
                 + (f"; with none seen, the true rate is below {upper_bound_when_none_seen(s['said_compliant']):.0%} with 95% confidence" if not s["wrong_compliant"] and s["said_compliant"] else "")),
                ("Labelled rows that are not compliant, and how many the tool let through as compliant", f"{len(s['wrong_compliant'])} of {s['not_compliant_rows']}"),
                ("Over-asking (the label says compliant, the tool raised a query or held the row)", f"{len(s['missed_compliant'])} of {s['truly_compliant']}"),
                ("Labelled rows sent to a person where the label expects a status", str(s["held"]))]
    out += [(name, f"{k} of {n}") for name, k, n in s["other"]]
    out += [("Rows with a status but no quote found on the vendor's pages", str(s["unverified"])),
            ("Cost of one full run (all model answers, at config/prices.yaml)", f"${cost:.3f}" + (f", ${cost / rows:.4f} per row" if rows else "")),
            ("Model answers used / recorded answers reused on the last run", f"{u['cached'] + u['calls']} / {u['cached']} ({u['cached'] / max(u['cached'] + u['calls'], 1):.0%} reuse)"),
            ("Model time (sum of all calls, as recorded when they were made)", f"{seconds:.0f} s, {seconds / max(u['cached'] + u['calls'], 1):.1f} s per call")]
    log = t.CACHE / "live_runs.json"
    if log.exists():
        last = max(json.loads(log.read_text()), key=lambda r: r["calls"])              # the fullest run: the one that made the most calls
        out.append(("Largest live run (wall clock)", f"{last['wall_seconds']} s for {last['calls']} calls with {t.WORKERS} in parallel, ${last['usd']:.3f}, on {last['when']}"))
    out.append(("Determinism: re-run from recorded answers, compared with the last output", check))
    return out


def compare_runs(paths: list[str]) -> int:
    """Several runs of the same input, each made live with an empty cache: how often do they give a row the same status?"""
    runs = [json.loads(open(p).read()) for p in paths]
    scores = [score(r) for r in runs]

    def statuses(r: dict) -> dict:
        return {(v, k, title, x["row"]): x.get("machine_status") or x["status"] for v, d in r["vendors"].items() for k in ("sheets", "mds")
                for title, rows in d[k].items() for x in rows}
    maps = [statuses(r) for r in runs]
    keys = sorted(set(maps[0]).intersection(*maps[1:]))
    same = [k for k in keys if len({m[k] for m in maps}) == 1]
    labelled = {(c["vendor"], "sheets", c["sheet"], c["row"]) for c in labels()[0]}
    lab_same = [k for k in keys if k in labelled and len({m[k] for m in maps}) == 1]
    print(f"{len(runs)} runs of the same input, each with its own model answers")
    print(f"Rows with the same status in every run: {len(same)} of {len(keys)} ({len(same) / len(keys):.0%}); on the labelled rows {len(lab_same)} of {len(labelled)} ({len(lab_same) / max(len(labelled), 1):.0%})")
    for p, s, r in zip(paths, scores, runs):
        print(f"  {p}: lenient {s['lenient']} of {s['n']}, strict {s['strict']} of {s['n']}, wrong compliant {len(s['wrong_compliant'])} of {s['said_compliant']}, "
              f"over-asking {len(s['missed_compliant'])} of {s['truly_compliant']}, cost ${r['cost_usd_all_answers']}")
    moved = [k for k in keys if k in labelled and k not in lab_same]
    if moved:
        print("Labelled rows that changed between runs:")
    for v, _, title, n in moved:
        print(f"  {v} {title} row {n}: " + " / ".join(m[(v, 'sheets', title, n)] for m in maps))
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score the last output against the labels named in the profile.")
    for name in ("input", "profile", "out", "cache"):
        ap.add_argument(f"--{name}")
    ap.add_argument("--label", help="how to name the data set in the report (default: the profile's name)")
    ap.add_argument("--markdown", action="store_true", help="print the table in markdown, for the README")
    ap.add_argument("--no-check", action="store_true", help="skip the determinism re-run")
    ap.add_argument("--runs", nargs="+", metavar="RESULTS", help="compare several results.json files of the same input (run-to-run variation)")
    args = ap.parse_args(argv)
    t.configure(args.input, None, args.out, args.cache, args.profile)
    if args.runs:
        return compare_runs(args.runs)
    path = t.OUT / "results.json"
    if not path.exists():
        ap.error(f"{path} not found: run run_tbc.py first")
    results = json.loads(path.read_text())
    check = "not run"
    if not args.no_check:
        with contextlib.redirect_stdout(io.StringIO()) as text:
            ok = t.check(path) == 0
        check = next((x for x in text.getvalue().splitlines() if x.startswith("DETERMINISM")), "").replace("DETERMINISM CHECK: ", "") + f", {t.USAGE['calls']} model calls made"
        check = check if ok else "FAIL: " + check
    s = score(results)
    table = lines(results, s, check, args.label or t.PROFILE["name"] or str(t.IN))
    if args.markdown:
        print("| Measure | Value |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in table))
    else:
        width = max(len(a) for a, _ in table)
        print("\n".join(f"{a:<{width}}  {b}" for a, b in table))
    if not s["n"] and not args.markdown:
        print("\nWhat code did to the model's proposals on this run")
        for name, k in code_actions(results):
            print(f"  {k:>4}  {name}")
    if s["n"] and not args.markdown:
        print("\nConfusion: rows are the label, columns are what the tool said")
        cols = [g for g in STATUSES if any(s["confusion"][e][g] for e in STATUSES)]
        print(f"{'':<15}" + "".join(f"{g[:13]:>14}" for g in cols))
        for e in STATUSES:
            if any(s["confusion"][e].values()):
                print(f"{e:<15}" + "".join(f"{s['confusion'][e][g] or '.':>14}" for g in cols))
        print("\nWhat code did to the model's proposals on this run")
        for name, k in code_actions(results):
            print(f"  {k:>4}  {name}")
        if s["by_case"]:
            print("\nPlanted cases (rows with an acceptable status / rows): " + "; ".join(f"{k} {a}/{b}" for k, (a, b) in sorted(s["by_case"].items())))
        for title, group in (("WRONG COMPLIANT", s["wrong_compliant"]), ("OTHER ROWS OUTSIDE THE ACCEPTABLE STATUSES", [c for c in s["wrong"] if c not in s["wrong_compliant"]])):
            if group:
                print(f"\n{title}")
            for c in group:
                print(f"  {c['vendor']} {c['sheet']} row {c['row']} {c['field'].strip()}: label {'/'.join(c['ok'])}, tool {c['got']}"
                      + (f" | tool's value: {str(c['vendor_value'])[:70]}" if c["vendor_value"] else "") + (f" | label note: {c['why'][:90]}" if c["why"] else ""))
    (t.OUT / "eval_report.json").write_text(json.dumps({"table": table, "score": s, "code_actions": code_actions(results)}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
