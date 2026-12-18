---
name: estonian
description: Check, correct and inflect Estonian with EstNLTK and Vabamorf, offline. Spell-check, morphology, lemmas, full inflection paradigms, case government, compounds, commas, numbers, capitalization, translationese, officialese, register, synonyms and terminology consistency, as JSON from a local CLI (a port of the estonian-mcp server, no MCP needed).
when_to_use: Writing, translating, reviewing or proofreading Estonian (app string catalogs, i18n dictionaries, web pages, legal texts, emails, documentation, prompts); asking which case form, plural or verb form of an Estonian word is right; choosing between Estonian words; keeping Estonian terms consistent with a glossary.
---

# Estonian

Ground truth for Estonian instead of guessing. Never state an Estonian case form, conjugation, lemma or spelling from memory: run the tool.

`E` below is `scripts/estonian.py` in this skill's base directory, as an absolute path, so commands run from any working directory. Output is compact JSON on stdout; errors are `{"error": ...}` on stderr with exit 1. Text comes from the argument, or from stdin when omitted or `-`:

```bash
E=<skill base directory>/scripts/estonian.py
uv run $E spell_check "Beebidele, väikelastele ja teile."
uv run $E check_officialese < draft.md
uv run $E <tool> --help   # parameters and upstream's notes
```

The first run installs Python 3.11-3.13 and the pinned dependencies (`scripts/estonian.py.lock`, about a minute, then cached). Each later call takes about 3 s, so batch with `proofread`.

## Setup, once per machine

```bash
uv run $E setup          # ~60 MB into ~/.cache/estnltk-mcp
uv run $E setup --check  # what is installed, no network
```

Downloads NLTK `punkt_tab`, Estonian WordNet and the fastText model. Tools never touch the network: one missing a resource fails with an error naming `setup`. No secrets are needed.

## Proofreading app strings and documents

After writing or changing Estonian text, proofread it. `--placeholders` swaps `%@`, `%1$@`, `%lld`, `%.1f` and `{name}` for a name or a number so the checks read a sentence. `--ignore WORD` and `--ignore-file PATH` drop spell hits for brand and product names and their case forms (`Apple`, `Apple'i`):

```bash
uv run $E proofread --placeholders "Pange {name} voodisse enne, kui ta magama jääb."
# iOS string catalog: every Estonian value, keyed by the English source string
jq '.strings | with_entries(.value = (.value.localizations.et.stringUnit.value // empty))' \
  Localizable.xcstrings | uv run $E proofread --json --placeholders --ignore iPhone
# Any JSON (i18n dictionaries, content files): every string, keyed by its dotted path
uv run $E proofread --json --placeholders < et.json
uv run $E proofread --json <<< '["Liigu sisu juurde", "Lülita ööteema sisse"]'
# Long text against a glossary (--glossary-lemmas matches terms listed in the plural)
uv run $E check_term_consistency --glossary-file terms.txt --glossary-lemmas < chapter.md
```

`proofread` runs, in one process, `spell_check`, `check_translationese`, `check_capitalization`, `check_compounds`, `check_punctuation`, `check_numbers`, `check_abbreviation_hyphenation`, `check_object_case` and `check_redundancy`, and lists only the checks that found something. `--checks a,b` picks others that take only text. With `--placeholders`, `checked_as` is the text the checks read, and `position` offsets refer to it.

## Reading results

- A `check_*` hit is a candidate, not a verdict; an empty list means nothing was found in that check's scope. Verify each hit before changing copy, and change only what is wrong.
- Known false alarms: `check_numbers` flags a time without `kell` (`19.30` → `19,30`): keep it or write `kell 19.30`. `check_object_case` misreads a genitive before a `-mise` noun (`vajab teie beebi kuulamiseks`) and fixed phrases (`isegi mitte üks kord`).
- `spell_check` passing proves only that a word is well formed: Vabamorf accepts invented compounds. Check a compound you coined with `check_compound_familiarity`.
- When replying in Estonian, quote `rule_estonian`, `form_estonian` and `summary_estonian` verbatim.

## Tools

| Tool | Input | Use it to |
| --- | --- | --- |
| `spell_check` | text, `--no-suggestions` | List misspelled words with suggestions |
| `lemmatize`, `pos_tag`, `tokenize` | text | Dictionary forms; part of speech; sentences and words |
| `analyze_morphology` | text, `--all-analyses` | Read each word's case, number, root, ending, compound parts |
| `paradigm` | word | Get every case form of a noun (or ~39 verb forms) instead of guessing |
| `syllabify`, `check_hyphenation` | word | Syllables with quantity and stress; line-break points |
| `named_entities` | text | People, places, organisations with offsets |
| `synonyms` | word (lemma), `--max-synsets` | Same-meaning words from WordNet; read each `definition` to judge fit |
| `find_related_words` | word, `--n` | Words used in similar contexts (fastText), not synonyms |
| `check_translationese` | text | English structure: `teie andmed` for `oma andmed`, `saab olema`, `Hea Mari,` |
| `check_capitalization` | text | Capitalised weekdays, months, nationalities, `Eesti keel` |
| `check_compounds` | text | Wrongly split compounds (`kooli maja` → `koolimaja`) |
| `check_punctuation` | text | Missing comma before `et`, `sest`, `kui`, or after an embedded clause |
| `check_numbers` | text | Decimal and thousands separators, `~50`, `2020 - 2024`, `20%-line` |
| `check_abbreviation_hyphenation` | text | `OÜle` → `OÜ-le` |
| `check_object_case` | text | Object case after negation and partitive verbs; `teavitama` vs `teatama` |
| `check_redundancy` | text | Pleonasms (`samuti ka`, `kõige optimaalsem`) |
| `check_officialese` | text | Kantseliit in reports and business prose: `läbi viima`, `-mine` nouns, letter calques |
| `check_style` | text | Repetition, impersonal voice, sentence length, hedging |
| `classify_register` | text | Formal or colloquial score, mixed register |
| `check_term_consistency` | text, glossary | One thing named several ways in a document |
| `check_compound_familiarity` | text | Whether each compound is attested (crawl, fastText, WordNet) |
| `check_domain_terms` | text, glossary, `--suggest-cutoff` | Unattested compounds that are not glossary terms, with look-alikes |
| `check_legalese`, `check_defined_terms`, `common_legal_usage` | text / word | Legal texts: plain-language hints, defined terms, statute collocations |

Glossary options: `--glossary TERM` (repeatable), `--glossary-file PATH` (one term per line), `--glossary-lemmas`.

## Maintenance

`scripts/estonian_core.py` is generated: regenerate it instead of editing. Clone upstream into a new empty directory, run `python3 -I scripts/port_upstream.py <clone>`, update the pins in `estonian.py` from upstream's `pyproject.toml`, then `uv lock --script scripts/estonian.py`. Upstream: https://github.com/silly-geese/estonian-mcp (Apache-2.0; data licenses in `NOTICE`).
