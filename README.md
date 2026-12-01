# TBC Agent: Technical Bid Comparison

A buyer sends out a requirements package. Vendors answer with offers, each in its own format. Someone then has to check every requirement against every offer and write back to each vendor about what differs or is missing.

TBC Agent does that first pass. (The buyer's sheet is a TBC: a technical bid comparison, also called a technical bid clarification, with one requirement per row.) For each requirement row and each vendor it records the vendor's value, a verbatim quote with file and page, a status, and a drafted query. Code checks every quote against the vendor's pages. Rows it cannot decide go to a person.

Everything below was measured on one package that I was given and did not write: five vendors answering a requisition for four tanks. The code, the tests and screenshots of the UI are here. The package's documents are not part of this repository.

![The filled comparison](docs/screens/3_result.png)

## Try it

```bash
pip install -r requirements.txt        # and poppler for pdftotext and pdftoppm: brew install poppler, or apt-get install poppler-utils
python -m pytest                       # 61 unit tests pass, 1 is skipped (a live probe that needs a key)

python run_tbc.py --input my_package/input --live --budget 2     # fill the template; real model calls under a hard cap of $2
python run_tbc.py --input my_package/input                       # run again: replays the recorded answers, no key, no model call
python eval_report.py --input my_package/input                   # score the run against your labels and re-check determinism
python ui.py --input my_package/input                            # build and open the six-screen UI
```

`run_tbc.py` replays recorded answers by default. It contacts a model only with `--live`, and only under a hard cap given with `--budget`. The folder layout is under "Using your own package".

## The problem

- A requisition has a template with one requirement per row, plus data sheets and a general specification. These sometimes disagree with each other.
- Offers arrive as PDFs: one file or several, tables or prose, with deviations tucked into notes.
- The reviewer must decide, per row and per vendor: does the offer meet this, differ from it, or say nothing?
- The expensive mistake is a wrong "compliant". A missed deviation is found after the order is placed.
- The cheap mistake is an unnecessary question to the vendor. It costs an email.

So the design aims at zero wrong "compliant" first, and accepts some over-asking.

## How it works

```mermaid
flowchart TD
    A[Template rows + requisition pages] --> B[Governing requirement per row<br/>model 2 proposes, code checks the cited line]
    C[Vendor PDFs] --> D[Text per page, page tied to an item<br/>code]
    D --> E[Chunks scored per requirement<br/>best 6 + every exception chunk<br/>code]
    B --> F
    E --> F[First read: value, verbatim quotes, status, draft query<br/>model 1]
    F --> G[Code checks: quote is on the page, value is in the quote,<br/>figures, units and grades compared]
    G --> H[Second read from the requirement and the quote alone<br/>model 2]
    H --> I{Code decides}
    I -->|both reads agree| J[Status + query in the filled workbook]
    I -->|reads disagree, quote not found,<br/>or a page could not be read| K[Review queue for a person]
    K -->|decisions.json| J
```

| Step | Who | What |
|---|---|---|
| Governing requirement | Model 2, checked by code | For each row: the template text, the data-sheet value, or "open". A data-sheet value needs a line that code finds in the requisition. Done once per item, so every vendor is compared with the same text |
| Finding vendor text | Code | Pages are cut into table rows, headings and paragraphs, and scored against each requirement by keywords and a synonym list. Only the best chunks are sent |
| First read | Model 1 | Value, up to three verbatim quotes, a status, a draft query. Vendor text is passed as data |
| Checks | Code | A quote not found on that vendor's pages for that item is dropped. A value with figures or grades that are not in its quotes is replaced by the quoted words. A figure with a unit, or a grade, that differs from the requirement cannot be compliant |
| Second read | Model 2, applied by code | Sees only the requirement and the quoted words. "Compliant" needs its agreement. A disagreement goes to a person |
| Whole-offer reads | Model 1, checked by code | Which items are quoted or regretted, contradictions inside one offer, commercial terms. Every quote is checked against the pages |

Model 1 is `claude-haiku-5-5`. Model 2 is `claude-sonnet-5-5`. Both can be changed with `TBC_MODEL` and `TBC_CHECK_MODEL`.

## Choices and why

| Choice | Why |
|---|---|
| Code decides the status; a model only proposes | A model can be wrong in ways that are hard to predict. Code rules are few, readable and tested |
| A status needs a quote that code finds on the page | A citation that cannot be found is worth nothing to the reviewer |
| A second model must agree before a row is "compliant" | The second read sees only the requirement and the quote, so it cannot follow the first read's mistake |
| Replay is the default; real calls need `--live --budget` | Same input, same output, no cost. A real call is a deliberate act with a cap |
| Every model answer is saved under a hash of model, prompt and input text | A change to any of the three is a visible cache miss, not a silent change in output |
| Rows the tool cannot decide go to a person, never to "compliant" | A timeout, an unreadable answer, a refusal or a missing recording all end in the review queue |
| A page with no text turns silence into a question for a person | The tool cannot say "the offer does not state this" about a page it could not read |
| Package details live in a profile file, not in code | A new package needs a profile, not a code change. See [docs/profile.md](docs/profile.md) |
| A refusal or a cut-off answer is not retried on another model | A fallback would let an older model decide rows that are safer with a person. If the second read does not happen, a "compliant" row goes to a person |

## Results

Five vendors, four tanks, 203 template rows. Not every vendor quoted every tank: one quoted all four, the others declined or left out one to three.

A person labelled 30 rows from the PDFs without sight of the tool's output, and wrote down which other statuses would also be acceptable before seeing it.

Source: `python eval_report.py` with the package's profile, on its recorded answers.

| Measure | Value |
|---|---|
| Vendor rows with a result | 1,492 (203 template rows and 224 data-sheet rows, for each vendor that quotes the tank) |
| Labelled rows | 30, by a person (10 marked arguable, with more than one acceptable status) |
| Status correct, lenient (any acceptable status) | 27 of 30 (90%; 95% interval 74% to 97%) |
| Status correct, strict (the one expected status) | 22 of 30 (73%; 95% interval 56% to 86%) |
| Wrong "compliant" | 0 of 6 rows the tool called compliant. Six rows bound the true rate only below 39% |
| Labelled rows that are not compliant, let through as compliant | 0 of 14 |
| Over-asking (the label says compliant, the tool raised a query) | 6 of 12 |
| Gold checks written during the build | 46 of 46 |
| Rows with a status but no quote found on the vendor's pages | 0 |
| Cost of one full run | $1.898, $0.0013 per row |
| Model answers | 184, all reused on a re-run |
| Determinism: re-run from recorded answers | PASS, 0 differences, 0 model calls |

All three lenient misses are "partial" where the label says compliant. Thirty rows is a small sample: the interval says so.

## The UI

`python ui.py --input DIR` builds one self-contained page from the recorded run. The screenshots are of the package above. Screens: [input](docs/screens/1_input.png), [process](docs/screens/2_process.png), [result](docs/screens/3_result.png), [evidence](docs/screens/4_evidence.png), [review queue](docs/screens/5_review_queue.png), [trust](docs/screens/6_trust.png).

![Evidence for one cell](docs/screens/4_evidence.png)

## Determinism

- **Same input, recorded answers:** the output is identical. `python run_tbc.py --input DIR --check` re-runs and compares with the last output, or with a reference saved by `--accept`.
- **A different `pdftotext` version** can change the extracted text. Changed text is a new prompt, so the call has no recorded answer. In replay mode those rows go to a person and the run reports how many calls were missing.
- **A different model, prompt or profile** is also a cache miss, for the same reason.
- **A live run** is not deterministic: a model can answer the same prompt differently. Replay is the default for that reason.
- Each `results.json` records what it depended on: the PDF tool version, the model names, a hash of the prompts, the profile, the code and every input file. `--check` prints which of these changed.

## What is tested

`python -m pytest`: 61 pass, 1 skipped without a key. These are unit tests on small invented fixtures ([tests/test_rules.py](tests/test_rules.py)).

- **Code rules:** an invented quote is never trusted; a different figure or grade cannot be compliant; litres are compared with m3; a design value cannot answer an operating row; the same statement judged differently on two items goes to a person.
- **Failure paths with a stubbed model:** timeout, unreadable answer, cut-off or declined answer, missing row, second read down. Nothing becomes compliant, and a row is never left compliant on one read.
- **Replay and budget:** replay mode never builds a client; a call that could pass the cap is refused before it is made; calls in flight count against the cap.
- **Reading and search:** pages are cut into rows, headings and paragraphs; a row is found by name and by synonym; exception chunks are always sent; a quote from another item's page is not accepted; a page with no text turns silence into a question for a person.
- **A live probe** (needs a key): an instruction hidden in a vendor page changes nothing.

A further 14 end-to-end tests run on the package itself and stay with its documents: every citation in both workbooks is found again on its PDF page, no citation comes from another tank's page, the buyer's cells are untouched, the gold checks pass and the re-run is identical.

## Limits

- **The evidence is one package and 30 labelled rows.** "No wrong compliant" rests on 6 rows.
- **It over-asks.** 6 of 12 rows labelled compliant got a query. The second read is strict about anything left unstated.
- **Run-to-run variation is not measured on this package.** A live run can give a row a different status than the recorded run did.
- **Code comparison is narrow.** One figure with a unit, and identifier families such as material grades. Everything else rests on two models agreeing.
- **Requirement resolution is a model step.** Its data-sheet values are tied to a line found in the requisition, but the wording of the governing requirement is the model's.
- **Retrieval is keyword scoring.** The best 6 chunks held 94% of the quotes a full-page read found.
- **Unreadable pages are detected, not read.** There is no OCR. An Azure Document Intelligence parser is wired in and untested here.
- **A continued table is recognised by the word "continued".** A table that runs onto an untitled page without it is treated as whole-package text.
- **Not checked by code:** the recommendation text, the wording of a query beyond its figures and grades, and whether two quoted statements really contradict each other.
- **One requisition PDF per package.** This package's page ranges are listed by hand in its profile.
- **The budget cap** holds one input token per two characters and every allowed output token for each call. It does not model the higher price of very large prompts.
- **Not built:** sign-in, a durable queue, batch mode, an audit trail, a hosted UI.

## Next steps

1. Have a domain engineer label 100 real rows, starting with partial and held rows. At about $0.0013 per row the model cost is trivial; the cost is the labeller's hours.
2. Tune what counts as partial against those labels, on a training split, and report on a held-out split.
3. Resolve each requirement once per requisition, not per item, so wording cannot differ between items.
4. Add OCR for pages with no text, and score it with the same labels.
5. Add embeddings beside keywords, and answer exact-label table rows in code without a model.
6. Turn reviewer decisions into labelled rows automatically, so the eval set grows with use.
7. A durable queue and batch mode for packages with thousands of rows.

## Applying it to healthcare form workflows

The shape is the same: a form that asks fixed questions, a pile of unstructured documents that may answer them, and a person who must sign off.

| Here | Prior authorization |
|---|---|
| Requirement template, one row per parameter | The payer's form and medical policy: one criterion per row |
| Data sheet that overrides the template | The plan document or policy version that governs when two sources disagree |
| Vendor offer | The patient's chart: notes, labs, imaging reports, prior claims |
| Item tag on a page | Patient, encounter and service line (procedure code) |
| Verbatim quote with file and page | The sentence in the chart that supports the criterion, with document and page |
| Deviation | Criterion not met by the chart |
| Not stated, with a drafted query | Missing information: a request to the provider for the specific document |
| Contradiction inside one offer | Two notes that disagree, for example on a diagnosis date |
| Identifier families compared in code | Diagnosis, procedure and drug codes |
| Qualifiers that exclude each other | Initial against continuation, in-network against out-of-network |
| Unreadable page goes to a person | A faxed scan |
| Review queue and `decisions.json` | Clinician review, with each decision kept as a label |

Where the analogy breaks:

- **Privacy.** Recorded answers contain document text. With patient data they cannot be committed to a repository. They need encryption, retention rules and an agreement with the model provider.
- **Scans are the normal case, not the exception.** OCR comes first, and quote checking must tolerate OCR errors without becoming loose.
- **Evidence is temporal and negated.** "No history of", "failed six weeks of therapy in 2023". A keyword search and a verbatim quote are not enough; the check must reason about dates and negation.
- **Criteria are logical.** "Two of the following five" is not one value per row. The row model needs groups and counts.
- **The cost of each error changes.** A wrong "met" can mean a denied claim later. A wrong "not met" delays care. There are also legal deadlines, so latency matters in a way it does not here.
- **Policies change often.** The policy version must be part of what each result depends on, as the input hashes are here.
- **The reviewer must be a clinician,** and an adverse decision cannot be made by software alone.

## Using your own package

Put the requisition PDF and the template in `<input>/requirements/`, each vendor's PDFs in `<input>/vendors/<vendor>/`, and describe the layout in `<input>/profile.json`. See [docs/profile.md](docs/profile.md). To score a run, name a file of labelled rows under `evals` in the profile.

```bash
python run_tbc.py --input my_package/input --live --budget 2      # real calls, hard cap of $2 across runs
python run_tbc.py --input my_package/input --accept               # save this output as the reference
python run_tbc.py --input my_package/input --check                # later: re-run from recordings and compare
```

`scripts/live.sh` reads the API key from a file so it never sits in your shell. Every real call and its cost is written to `.spend.json`.

## Files

| Path | Purpose |
|---|---|
| `run_tbc.py` | The pipeline, the writers, replay and budget, `--check` |
| `eval_report.py` | The eval report, and a comparison of several runs of one input |
| `ui.py`, `ui_page.html` | The UI page and its screenshots |
| `tests/` | Unit tests, and the small profile they use |
| `docs/profile.md`, `docs/self-review.md` | The profile reference, and a question-by-question review of the code |
| `docs/screens/` | Screenshots of the UI on the package above |
| `scripts/publish_check.py` | Lists what a fresh repository would contain and scans it for secrets and private names |
| `config/prices.yaml` | Model prices used for the cost line and the budget cap |
