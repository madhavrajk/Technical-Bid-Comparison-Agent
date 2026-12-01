# The package profile

Everything that is specific to one buyer's package lives in a profile file, not in code. A new package needs a new profile and no code change.

The pipeline looks for `<input>/profile.json`. Pass `--profile FILE` to use another file. Every field is optional. A small working example is [tests/profile.json](../tests/profile.json), the profile the unit tests use.

## Folder layout

```
<input>/
  profile.json
  requirements/
    <requisition>.pdf        one PDF: general specification plus a data sheet per item
    <template>.xlsx          one sheet per item, one requirement per row
  vendors/
    <vendor name>/           one folder per vendor
      *.pdf                  one file or several
<input>/../recorded/         recorded model answers (created by a --live run if the folder exists)
<input>/../expected/         the reference output for --check (created by --accept)
<input>/../review/decisions.json    a reviewer's decisions, applied on the next run
```

Output goes to `out/<package name>/` unless `--out` says otherwise.

## Fields

| Field | Default | Meaning |
|---|---|---|
| `name` | empty | Shown in reports |
| `item_word` | `"item"` | What one line item is called in prompts and sheets, for example `"vessel"` |
| `tag_pattern` | the tags found in the template | Regular expression for an item tag. Tags must be written the same way in every document |
| `requirements.document` | the only PDF in `requirements/` | The requisition, relative to the input folder |
| `requirements.items` | the template's sheets | `{"tag": "name"}`, when the item list should not come from the template |
| `requirements.items_pattern`, `items_pages` | none, `[1]` | A regular expression with named groups `name` and `tag`, read from the listed pages |
| `requirements.item_pages` | found by the tag in the page title | `{"tag": [page, ...]}`: the pages that are one item's data sheet |
| `requirements.common_pages` | every other page after `front_pages` | Pages that apply to every item |
| `requirements.front_pages` | `0` | Leading pages (cover, index) that are not sent as specification text |
| `template.file` | the only xlsx in `requirements/` | The requirement template |
| `template.first_row`, `field_col`, `requirement_col` | `2`, `1`, `2` | Where the requirement rows start and which columns hold the parameter and the requirement |
| `template.name_cell`, `name_prefix`, `tag_cell` | the sheet title | Cells that hold the item's name and tag on each sheet |
| `template.header_row` | `1` | The row of column headings. Vendor blocks are written from this row, to the right of the buyer's columns |
| `template.skip_prefixes` | none | Rows whose first cell starts with one of these are not requirements |
| `vendors_dir` | `"vendors"` | The folder of vendor folders |
| `vendor_pages.title_chars` | `700` | How much of a page counts as its title when looking for an item tag |
| `vendor_pages.continuation_pattern` | `continued`, `cont'd` | A page with no tag that matches this keeps the item of the page before it |
| `datasheet` | none | How to build a second requirement table from the data-sheet pages: `sections`, `notes_section`, `skip_pattern`, optional `tables` |
| `stop_words` | none | Extra words the chunk search ignores |
| `synonyms` | none | `[["pattern in the requirement", "extra words to search for"], ...]` |
| `identifier_families` | none | Codes that code compares, such as material grades: `{"family", "pattern", "loose_suffix"}` |
| `exclusive_qualifiers` | none | Qualifiers that cannot answer each other on matching fields, for example design against operating |
| `high_severity_pattern` | none | Fields whose differences are listed first |
| `verification_fields` | any field | Fields picked for the hand-check list |
| `email_subject` | a plain subject | Subject line of the drafted vendor emails |
| `prompts` | none | A full replacement for a system prompt, by step: `scope`, `resolve`, `extract`, `check`, `contradictions`, `commercial`, `recommendation` |
| `prompt_hints` | none | A sentence of domain notes added to a step's prompt |
| `evals` | none | Label files, relative to the profile: `answer_key`, or `gold`, `blind`, `retrieval_reference` |

## What a profile cannot change

- The set of statuses and the three columns written per vendor.
- The units that code converts (see `UNITS` in `run_tbc.py`).
- The words that mark an exception or a commercial term. They are English procurement terms.
- One requisition PDF and one xlsx template per package.

## Changing a prompt changes the cache key

A recorded answer is stored under a hash of the model name, the system prompt and the user prompt. Editing a prompt, a hint or anything else that reaches a prompt means the next replay reports missing answers for those calls. That is intended: no output changes without a visible reason.
