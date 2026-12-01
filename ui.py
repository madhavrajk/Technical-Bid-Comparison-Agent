#!/usr/bin/env python3
"""The UI for one package.

One command replays the package from its recorded model answers (no key, no model call), builds one self-contained
page (the page images are embedded in it) and opens it:  Input -> Process -> Result -> Evidence -> Review queue -> Trust.

Run:  python ui.py                 build <out>/ui/index.html and open it
      python ui.py --input DIR --profile FILE --out DIR --cache DIR      another package (the same options as run_tbc.py)
      python ui.py --no-open       build only
      python ui.py --screens DIR   also save a screenshot of each screen (needs Google Chrome)
"""
import argparse
import base64
import contextlib
import io
import json
import re
import subprocess
import tempfile
import webbrowser
from pathlib import Path
from urllib.parse import quote

import eval_report
import run_tbc as t

LEGEND = [("compliant", "Compliant", "The offer states the required value, and a second read agrees."),
          ("deviation", "Deviation", "The offer states a different value, or excludes the item."),
          ("contradiction", "Contradiction", "The offer says two different things about this row."),
          ("partial", "Partial", "The offer meets part of the requirement and leaves a part unstated."),
          ("not_evidenced", "Not stated", "The offer says nothing on this row. A query is drafted."),
          ("needs_person", "For a person", "The tool does not decide: the reads disagree, or a page could not be read."),
          ("info", "Open row", "The buyer has not fixed this row. The vendor's value is recorded and nothing is asked."),
          ("regret", "Regret", "The vendor declined to quote this item. Not chased."),
          ("not_quoted", "Not quoted", "The offer does not mention this item.")]
SCREENS = [("input", "1_input", 1000), ("process", "2_process", 1250), ("result", "3_result", 1000), ("evidence", "4_evidence", 1250), ("review", "5_review_queue", 1000), ("trust", "6_trust", 1000)]
EXAMPLE = ""            # the record the Evidence screenshot shows: set by build()


def page_images(pdf: Path) -> list[str]:
    """One small PNG per page, made with pdftoppm (part of poppler, like pdftotext). Each is returned as a data URI and
    embedded in the page, so the page shows its images however it is opened and needs no file beside it."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["pdftoppm", "-png", "-r", "60", str(pdf), str(Path(tmp) / "page")], check=True, capture_output=True)
        return ["data:image/png;base64," + base64.b64encode(p.read_bytes()).decode() for p in sorted(Path(tmp).glob("page-*.png"))]


def files_block() -> dict:
    mr = t.read_mr()
    owner = {int(re.match(r"\[.*? page (\d+)\]", b).group(1)): tag for tag, blocks in mr["by_tag"].items() for b in blocks}
    doc = t.req_doc()
    imgs = page_images(doc)
    buyer = {"file": doc.name, "pages": [{"n": i, "img": img, "text": text, "item": owner.get(i)} for i, (img, text) in enumerate(zip(imgs, t.pdf_pages(doc)), 1)]}
    vendors = {}
    for v in sorted(p for p in t.vendors_dir().iterdir() if p.is_dir()):
        docs, vendors[v.name] = t.read_vendor(v), []
        blank = {(p["file"], p["page"]) for p in t.unreadable_pages(docs)}
        for pdf in sorted(v.glob("*.pdf")):
            imgs = page_images(pdf)
            pages = [{"n": d["page"], "img": img, "text": d["text"], "item": d["item"], "unreadable": (d["file"], d["page"]) in blank}
                     for d, img in zip([d for d in docs if d["file"] == pdf.name], imgs)]
            vendors[v.name].append({"file": pdf.name, "pages": pages, "chunks": len(t.chunk_docs([d for d in docs if d["file"] == pdf.name]))})
    template = {"file": t.template_path().name, "sheets": [{"title": s["title"], "name": s["name"], "rows": [{"field": r["field"], "requirement": r["requirement"]} for r in s["rows"]]}
                                                             for s in t.template_sheets()]}
    return {"buyer": buyer, "template": template, "vendors": vendors}


def stages(results: dict, files: dict, actions: list) -> list[dict]:
    u, sheets, v = results["usage"]["steps"], results["sheets"], results["vendors"]
    rows = [r for x in v.values() for k in ("sheets", "mds") for rs in x[k].values() for r in rs]
    tbc = [r for s in sheets for r in s["rows"]]
    act = dict(actions)

    def cost(*names) -> str:
        used = [u[n] for n in names if n in u]
        usd = sum(t.price_of(s["model"], s["in"], s["out"]) for s in used)
        return f"{sum(s['answers'] for s in used)} model answers, {sum(s.get('seconds', 0) for s in used):.0f} s of model time, ${usd:.3f}" if used else "no model answers"
    pages = sum(len(f["pages"]) for fs in files["vendors"].values() for f in fs)
    chunks = sum(f["chunks"] for fs in files["vendors"].values() for f in fs)
    blank = sum(len(x["unreadable_pages"]) for x in v.values())
    checked = [r for r in rows if r["check"] in ("meets", "differs", "partial", "unrelated")]
    return [
        {"title": "Read the buyer's documents", "who": "code", "what": "The template rows and the requisition pages are read from the files. A profile file says where things are: "
         "which cells hold the item name and tag, where the rows start, which pages belong to which item.",
         "facts": [f"{len(tbc)} template rows on {len(sheets)} sheets", f"{sum(len(s['rows']) for s in results['mds'])} extra rows built from the data-sheet pages",
                   requisition_pages(files["buyer"]["pages"])]},
        {"title": "Settle the governing requirement for each row", "who": "model 2, then code", "what": "The stronger model proposes, per template row: the template text, the data-sheet value, or \"open\". "
         "Code accepts a data-sheet value only when the line it cites is found in the requisition. This runs once per item, so every vendor is compared with the same text.",
         "facts": [f"{sum(r['basis'].startswith('MDS') for r in tbc)} rows governed by the data sheet", f"{sum(r['conflict'] for r in tbc)} rows where the template and the data sheet disagree (flagged for the buyer)",
                   f"{sum(r['basis'].startswith('open') for r in tbc)} open rows", cost("resolve")]},
        {"title": "Read the vendor offers", "who": "code", "what": "Text is taken per page. A page belongs to one item when that item's tag is in the page title; a continuation page keeps the item of the page before; "
         "every other page applies to the whole package. A page with no text is recorded as unreadable.",
         "facts": [f"{pages} pages in {sum(len(fs) for fs in files['vendors'].values())} files from {len(files['vendors'])} vendors", f"{chunks} chunks (table rows, headings, paragraphs)", f"{blank} page with no readable text"]},
        {"title": "Find the text that answers each row", "who": "code", "what": f"Chunks are scored against each requirement by keywords and a synonym list. The best {t.K} per row are sent, plus every chunk that reads like "
         "an exception (deviation, exclusion, \"in lieu\"). The whole offer is never sent for a row.",
         "facts": [f"rows are sent in jobs of up to {t.BATCH}: one vendor, one item", f"a row with no value gets one wider search (best {t.K_WIDE} chunks and their neighbours)"]},
        {"title": "First read", "who": "model 1", "what": "The fast model returns, per row: the vendor's value, up to three verbatim quotes with file and page, a status and a draft query. "
         "The vendor's text is passed as data, never as instructions.",
         "facts": [f"{len(rows)} rows read", cost("extract", "widen")]},
        {"title": "Checks in code", "who": "code", "what": "Code decides what the model's proposal is worth. A quote must be found on that vendor's pages for that item. A value must be made of the quoted words. "
         "A figure with a unit, or a material grade, that differs from the requirement cannot be compliant. A query may only use figures from the requirement or the quotes.",
         "facts": [f"{k} x {name[0].lower() + name[1:]}" for name, k in actions[1:7] if k] or ["no proposal needed a correction on this run"]},
        {"title": "Second read", "who": "model 2, then code", "what": "A different, stronger model sees only the requirement and the quoted words, not the first status. "
         "Code applies its verdict: \"compliant\" needs its \"meets\"; a disagreement goes to a person; unrelated quotes are removed.",
         "facts": [f"{len(checked)} rows judged: " + ", ".join(f"{sum(r['check'] == c for r in checked)} {c}" for c in ("meets", "differs", "partial", "unrelated")),
                   f"{actions[0][1]} rows ended with a status other than the first read's", cost("check")]},
        {"title": "Whole-offer reads", "who": "model 1, then code", "what": "Three questions need the whole offer: which items are quoted or regretted, where the offer contradicts itself, and the commercial terms. "
         "Every quote that comes back is checked against the pages in code.",
         "facts": [f"{sum(len(x['contradictions']) for x in v.values())} contradictions quoted on both sides", f"{sum(s['status'] == 'regret' for x in v.values() for s in x['scope'].values())} regret", cost("scope", "contradictions", "commercial")]},
        {"title": "Write, then score", "who": "code", "what": "The filled workbook keeps the buyer's cells untouched. Rows that could not be decided go to the review queue. The run is then scored against the labelled rows.",
         "facts": [f"{sum(r['status'] == 'needs_person' for r in rows)} rows sent to a person, {act.get('Silent rows sent to a person because a page could not be read', 0)} of them because a page could not be read",
                   f"a recommendation drafted by model 2 from counted facts ({cost('recommendation')})"]},
    ]


def requisition_pages(pages: list[dict]) -> str:
    """Which requisition pages belong to which item: listed page by page when short, counted when long."""
    if len(pages) <= 8:
        return f"{len(pages)} requisition pages: " + ", ".join(f"page {p['n']} is {p['item'] or 'common'}" for p in pages[1:])
    owned = {}
    for p in pages:
        owned[p["item"] or "common"] = owned.get(p["item"] or "common", 0) + 1
    return f"{len(pages)} requisition pages: " + ", ".join(f"{n} for {tag}" if tag != "common" else f"{n} common to every {t.ITEM}" for tag, n in owned.items())


def build(input_dir: str | None = None, profile: str | None = None, out_dir: str | None = None, cache_dir: str | None = None) -> Path:
    global EXAMPLE
    t.configure(input_dir, None, out_dir, cache_dir, profile)
    if not t.IN.is_dir():
        raise SystemExit(f"no package at {t.IN}: pass --input DIR, the folder that holds the requirements, the template and vendors/")
    t.LIVE = False
    results = json.loads(json.dumps(t.execute()[0]))
    ui = t.OUT / "ui"
    reference = t.expected_file() if t.expected_file().exists() else t.OUT / "results.json"     # the same choice as run_tbc.py --check
    passed, text = None, io.StringIO()
    if reference.exists():
        with contextlib.redirect_stdout(text):
            passed = t.check(reference) == 0
    check = next((x for x in text.getvalue().splitlines() if x.startswith("DETERMINISM")), "")
    score = eval_report.score(results)
    actions = eval_report.code_actions(results)
    label = {(c["vendor"], c["sheet"], c["row"]): c for c in eval_report.labels()[0]}
    files = files_block()
    sheets = []
    for s in results["sheets"]:
        rows = []
        for r in s["rows"]:
            cells = {}
            for vendor, v in results["vendors"].items():
                sc = v["scope"][s["mr_tag"]]["status"]
                x = next((q for q in v["sheets"][s["title"]] if q["row"] == r["row"]), None)
                if sc != "quoted" or not x:
                    cells[vendor] = {"status": sc if sc in ("regret", "not_quoted") else "needs_person", "value": "", "quotes": [], "tq": "", "story": "", "check": "", "first": None, "severity": "", "label": None}
                    continue
                g = label.get((vendor, s["title"], r["row"]))
                cells[vendor] = {"status": x["status"], "value": x["vendor_value"] or "", "quotes": x["quotes"], "tq": x["tq"], "story": x["story"], "check": x["check"], "first": x.get("model_status"),
                                 "severity": x.get("severity", ""), "wide": x.get("pass") == 2,
                                 "label": {"expected": g["expected"], "ok": g["ok"], "case": g["case"], "why": g["why"], "hit": x["status"] in g["ok"]} if g else None}
            rows.append({"row": r["row"], "field": r["field"], "requirement": r["requirement"], "governing": r["governing"], "basis": r["basis"], "conflict": r["conflict"],
                         "note": r["note"], "mr_quote": r["mr_quote"], "cells": cells})
        sheets.append({"title": s["title"], "name": s["name"], "tag": s["mr_tag"], "rows": rows})
    runs = []
    for path, what in (("recorded_run", "Recorded run (the one this page replays)"), ("live_run_1", "Fresh live run 1"), ("live_run_2", "Fresh live run 2"), ("live_run_3", "Fresh live run 3"),
                       ("haiku_only_run", "Cheaper: fast model in both roles"), ("sonnet_only_run", "Dearer: stronger model in both roles")):
        file = t.IN.parent / "variance" / f"{path}.json"
        if file.exists():
            r = json.loads(file.read_text())
            s = eval_report.score(r)
            runs.append({"what": what, "models": f"{r['model']} reads, {r['check_model']} checks", "lenient": s["lenient"], "strict": s["strict"], "n": s["n"], "wrong": len(s["wrong_compliant"]),
                         "said": s["said_compliant"], "over": len(s["missed_compliant"]), "cost": r["cost_usd_all_answers"], "same_config": "only" not in path})
    cells = [(s["title"], r["row"], v, c) for s in sheets for r in s["rows"] for v, c in r["cells"].items()]
    shown = next((x for x in cells if x[3]["status"] == "deviation" and x[3]["quotes"] and x[3]["label"]), None) or next((x for x in cells if x[3]["quotes"]), None)
    EXAMPLE = f"evidence/{shown[2]}/{shown[0]}/{shown[1]}" if shown else "evidence"
    data = {
        "labels": "key" if t.eval_file("answer_key") else "blind" if t.eval_file("blind") else "",
        "name": t.PROFILE["name"], "item": t.ITEM, "vendors": list(results["vendors"]), "files": files, "sheets": sheets,
        "scope": {v: {tag: x["scope"][tag] for tag in x["scope"]} for v, x in results["vendors"].items()},
        "contradictions": [{"vendor": v, **c} for v, x in results["vendors"].items() for c in x["contradictions"]],
        "unreadable": [{"vendor": v, **p} for v, x in results["vendors"].items() for p in x["unreadable_pages"]],
        "flags": results["epc_flags"], "recommendation": [line for line in results["recommendation"].get("text", "").splitlines() if line.strip()],
        "stages": stages(results, files, actions), "legend": LEGEND, "models": {"read": results["model"], "check": results["check_model"]},
        "usage": {k: results["usage"][k] for k in ("calls", "cached", "missing")},
        "trust": {"table": eval_report.lines(results, score, check.replace("DETERMINISM CHECK: ", ""), t.PROFILE["name"]), "check": passed, "n": score["n"], "lenient": score["lenient"], "strict": score["strict"],
                  "interval": [round(x * 100) for x in eval_report.wilson(score["lenient"], score["n"])], "said": score["said_compliant"], "wrong": len(score["wrong_compliant"]),
                  "bound": round(eval_report.upper_bound_when_none_seen(score["said_compliant"]) * 100), "over": len(score["missed_compliant"]), "truly": score["truly_compliant"],
                  "confusion": score["confusion"], "statuses": list(eval_report.STATUSES), "misses": [{k: c[k] for k in ("vendor", "sheet", "row", "field", "ok", "got", "why")} for c in score["wrong"]],
                  "cost": results["cost_usd_all_answers"], "rows": score["rows_total"], "unverified": score["unverified"], "runs": runs, "actions": actions, "other": score["other"]},
    }
    html = (Path(__file__).parent / "ui_page.html").read_text().replace("__DATA__", json.dumps(data).replace("</", "<\\/"))
    ui.mkdir(parents=True, exist_ok=True)
    (ui / "index.html").write_text(html)
    return ui / "index.html"


def screenshots(page: Path, folder: Path) -> None:
    chrome = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
    folder.mkdir(parents=True, exist_ok=True)
    for route, name, height in SCREENS:
        route = EXAMPLE if route == "evidence" else route
        subprocess.run([chrome, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size=1600,{height}", "--virtual-time-budget=3000",
                        f"--screenshot={folder / (name + '.png')}", f"{page.as_uri()}#{quote(route)}"], check=True, capture_output=True)
        print(f"Saved {folder / (name + '.png')}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build and open the UI for one package, from its recorded model answers.")
    for name, what in (("input", "folder holding the requirements, the template and vendors/"), ("profile", "profile file for this package"),
                       ("out", "where the output goes; the page is written to <out>/ui/index.html"), ("cache", "where the recorded model answers are")):
        ap.add_argument(f"--{name}", help=what + " (as in run_tbc.py)")
    ap.add_argument("--no-open", action="store_true", help="build the page and do not open a browser")
    ap.add_argument("--screens", metavar="DIR", help="save a screenshot of each screen into DIR (needs Google Chrome)")
    args = ap.parse_args(argv)
    with contextlib.redirect_stdout(io.StringIO()):
        page = build(args.input, args.profile, args.out, args.cache)
    print(f"Built {page} from recorded answers: {t.USAGE['cached']} reused, {t.USAGE['calls']} model calls.")
    if args.screens:
        screenshots(page, Path(args.screens))
    if not args.no_open and not args.screens:
        webbrowser.open(page.as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
