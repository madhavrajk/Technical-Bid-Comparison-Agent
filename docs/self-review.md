# Self-review: the questions a skeptical reviewer would ask

Each question is answered from the code, with the place to look. Where the code could not answer and was changed, the change is named. Where only the author can answer, it says so.

Numbers are from `python eval_report.py` on the package described in the README: five vendors, four tanks. Its documents are not part of this repository.

## 1. Ground truth

| Question | Answer |
|---|---|
| How were the labels made? | A person labelled 30 rows from the PDFs without sight of the output, and wrote the acceptable statuses before seeing it. The rows cover 6 per vendor over 10 fields; how they were picked is not recorded |
| What is the interval? | Printed with every accuracy figure, as a Wilson 95% interval ([eval_report.py:22](../eval_report.py#L22)). 27 of 30, 74% to 97% |
| How strong is "no wrong compliant"? | 0 of 6, which only bounds it below 39% ([eval_report.py:31](../eval_report.py#L31)) |
| What would 100 labelled rows cost? | Model cost is about $0.13 at $0.0013 per row. The real cost is the labeller's time, which the code cannot know |

## 2. Determinism

| Question | Answer |
|---|---|
| Same input, same output? | Yes, in replay mode. Every model answer is stored under a hash of model, system prompt and user prompt ([run_tbc.py:613](../run_tbc.py#L613)). Replay is the default and never builds a client ([run_tbc.py:623](../run_tbc.py#L623)) |
| One command that re-runs and diffs? | `python run_tbc.py --input DIR --check` ([run_tbc.py:1698](../run_tbc.py#L1698)). Added in this hardening pass |
| What changes with another `pdftotext` version? | The extracted text, so the prompt, so the cache key. Replay reports the calls with no recorded answer and sends their rows to a person. The run's provenance block names the tool version ([run_tbc.py:1604](../run_tbc.py#L1604)) |
| Another model version? | The model name is part of the key. A new name is a miss on every call |
| A live run? | Not deterministic, and the variation is not measured on this package. Replay is the default for that reason |

## 3. Failure modes

| Case | State | Where |
|---|---|---|
| Scanned PDF or image page | Detected, tested. Silent rows go to a person. No OCR | [run_tbc.py:396](../run_tbc.py#L396), [tests/test_rules.py:211](../tests/test_rules.py#L211) |
| Table split across pages | Handled when the next page says "continued". Not handled without that word. No test in this repository | [run_tbc.py:232](../run_tbc.py#L232) |
| Units: m3 against litres | Handled in code, tested. Added in this pass. Other conversions (bar against kg/cm2) are left to the models | [run_tbc.py:760](../run_tbc.py#L760), [tests/test_rules.py:144](../tests/test_rules.py#L144) |
| A vendor contradicting itself | Handled. Both statements must be found on the pages. No test in this repository | [run_tbc.py:1118](../run_tbc.py#L1118) |
| A requirement stated in two places | Handled, tested. The data sheet governs when the line it cites is found in the requisition; the conflict is flagged for the buyer | [run_tbc.py:952](../run_tbc.py#L952), [tests/test_rules.py:329](../tests/test_rules.py#L329) |
| Prompt injection in a vendor PDF | Tested by a live probe, which needs a key | [tests/test_rules.py:455](../tests/test_rules.py#L455) |
| Model timeout, unreadable or cut-off answer, refusal | Handled, tested. Rows go to a person | [run_tbc.py:608](../run_tbc.py#L608), [tests/test_rules.py:277](../tests/test_rules.py#L277) |
| Handwriting, drawings, rotated or merged-cell tables | Not handled | |
| A vendor's revised offer that replaces an earlier one | Not handled. Both files would be read as one offer | |

## 4. Verification

**What code checks**

- A quote must be found on that vendor's pages for that item, or it is dropped ([run_tbc.py:828](../run_tbc.py#L828)).
- A value must be made of figures and grades that are in its quotes ([run_tbc.py:795](../run_tbc.py#L795)).
- A single figure with a unit, or an identifier such as a grade, that differs from the requirement cannot be compliant ([run_tbc.py:800](../run_tbc.py#L800)).
- A drafted query may only use figures and grades from the requirement or the quotes ([run_tbc.py:851](../run_tbc.py#L851)).
- "Compliant" needs the second model's "meets" ([run_tbc.py:1018](../run_tbc.py#L1018)). If the second read does not run, a compliant row goes to a person ([run_tbc.py:1040](../run_tbc.py#L1040)).
- The same vendor statement must get the same status on every item ([run_tbc.py:1074](../run_tbc.py#L1074)).

**What it trusts the models on**

- Whether a text-only requirement is met, when there is no figure or grade to compare.
- The line between partial and compliant.
- The wording of the governing requirement.
- Whether two quoted statements really contradict each other.
- The recommendation text.

**Where a wrong "compliant" can still slip through**

1. Both models agree, wrongly, on a text-only requirement.
2. A deviation sits in a chunk the search does not send, phrased in words the exception pattern does not know ([run_tbc.py:438](../run_tbc.py#L438)).
3. The governing requirement itself was resolved wrongly, so the row is compared with the wrong text.
4. A page is tied to the wrong item.
5. A scanned page yields a little garbled text, enough to pass as readable.

## 5. Human in the loop

Rows go to a person when:

- the model returns a status the code does not know ([run_tbc.py:891](../run_tbc.py#L891));
- a value has no quote that code can find ([run_tbc.py:905](../run_tbc.py#L905));
- the two reads disagree ([run_tbc.py:1037](../run_tbc.py#L1037));
- the first read says compliant and the second read did not run ([run_tbc.py:1040](../run_tbc.py#L1040));
- the same statement was judged differently on another item ([run_tbc.py:1074](../run_tbc.py#L1074));
- a call failed, had no recorded answer, or was refused by the budget cap ([run_tbc.py:1002](../run_tbc.py#L1002));
- a regret cannot be backed by a quote ([run_tbc.py:1110](../run_tbc.py#L1110));
- a page of the offer could not be read and the row has no evidence ([run_tbc.py:401](../run_tbc.py#L401)).

A reviewer's decision feeds back through `review/decisions.json`. Code applies it, keeps the tool's own status beside it, and the eval keeps scoring the tool ([run_tbc.py:417](../run_tbc.py#L417)). Added in this pass. The UI exports the file; it does not write it back by itself.

## 6. Cost and latency

| Measure | Value |
|---|---|
| Cost of one full run | $1.898 |
| Cost per row | $0.0013 |
| Wall clock for a full live run | not recorded |
| Model time, sum of calls | 2,915 s |
| Reuse on a re-run | 100% |

Cheaper and dearer model configurations have not been compared on this package.

## 7. Deployment

Hardcoded before this pass, now in the profile: file names, item tags, template cells and rows, item names, synonyms, grade families, severity fields, prompts ([docs/profile.md](profile.md)).

Still fixed in code: the status set, three columns per vendor, the unit list, the English words that mark an exception, one requisition PDF and one xlsx per package.

A new customer's template needs: the cells for item name and tag, the first requirement row, the two columns, and a tag pattern.

## 8. Transfer to a prior-authorization workflow

See the README section "Applying it to healthcare form workflows", including where the analogy breaks.

## Ranked weak points

| # | Weak point | State |
|---|---|---|
| 1 | "No wrong compliant" rests on 6 rows | Disclose. Needs more labels |
| 2 | The rows were labelled by a person, but how the 30 were picked is not recorded | Disclose |
| 3 | Over-asking: 6 of 12 compliant rows got a query | Disclose. Defer tuning until there are more labels |
| 4 | A live run is not repeatable, and the variation is not measured | Disclose. Replay is now the default |
| 5 | Package details were in code | Fixed: profile file |
| 6 | No mock mode and no budget cap | Fixed: replay by default, `--live --budget`, ledger |
| 7 | No single command to re-run and diff | Fixed: `--check` |
| 8 | Litres against m3, thousands separators | Fixed. Other conversions deferred |
| 9 | Scanned pages silently became "not stated" | Fixed: detected, rows held. OCR deferred |
| 10 | A query was drafted on rows the buyer left open | Fixed, with a test |
| 11 | No way for a reviewer's correction to come back | Fixed in a minimal form. Write-back from the UI deferred |
| 11b | A compliant row could stay compliant when its second read failed | Fixed, with a test. It had not happened in any recorded run |
| 12 | Retrieval is keyword-only | Disclose. Defer embeddings |
| 13 | Requirement wording can differ between items | Disclose. Defer |
| 14 | The recommendation is not checked by code | Disclose |
| 15 | The evidence is one package | Disclose. Needs a second package |
| 16 | The pipeline is one 1,750-line file | Defer: split into modules |
| 17 | The Azure parser is untested here | Disclose |
