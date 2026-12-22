# Objective planning and independent checks

A lead posts one question, relevant context, a model and a budget. A planner returns an ordered list of analyses. Each execution worker receives the question, context, plan and evidence from its direct prerequisites in parallel mode. Sequential runs pass all earlier evidence. A separate verifier checks the result. The board records all three stages, including unsuccessful attempts. A supported verdict has a narrow meaning that depends on the harness.

## Offline CPU recipe

Try this question with the model set to `cpu`.

> Does the candidate reduce latency, and is the result robust to outliers?

Paste the following synthetic timings in the context field.

```text
Baseline: 15, 16, 15, 15, 17, 16, 15, 16
Candidate: 11, 13, 12, 10, 11, 12, 13, 52
```

The planner recognizes descriptive questions, counts the groups and looks for sensitivity terms. It selects up to three analyses. A smaller step allowance combines analyses in one dispatch.

1. Profile both samples. The observed means are 15.625 and 16.750.
2. Subtract baseline from candidate. The candidate mean is 1.125 higher.
3. Repeat after removing one maximum per group. The difference becomes −3.714. The direction reverses. Treat this as a warning about sensitivity.

The verifier independently sorts the original values and recomputes counts, averages, medians and ranges using rational arithmetic. It compares every submitted summary and evidence field with the expected report. Changes to either field can trigger a dispute. The workers share parsing and report formatting. This check establishes reproducibility of the displayed arithmetic only. No method establishes that dropping observations is justified or that a difference generalizes.

One or two groups are accepted. Use one line per group with a short label, a colon and 2–256 comma-separated or space-separated decimal observations. Use the same units throughout. The second mean minus the first is the default direction. Explicit Baseline and Candidate labels fix the direction regardless of order. A sensitivity request removes one maximum per group. Unsupported inputs produce an evidence-gap report with an inconclusive verdict. The CPU planner uses keyword rules, so always compare the selected method to the original question.

## Optional public literature search

Enter a separate public search phrase only when approved to send to Crossref. Each participating node must also opt in with `--allow-literature`. This activates a bibliography workflow instead of the numeric recipe. Use a 60-second stage timeout or longer for live metadata lookups.

The [Crossref REST API](https://www.crossref.org/documentation/retrieve-metadata/rest-api/) receives the approved phrase through `query.bibliographic` and fixed search parameters. Follow-up lookups send only DOIs obtained from a fresh Crossref search. The client uses HTTPS, rejects redirects and ignores environment proxies. It never fetches a paper, author link or URL supplied by another worker. The separate optional provider adapter can receive the objective, context and metadata when the operator enables external execution. Keep confidential information out of public queries.

The screening rule retains the first three unique, complete records among the first five returned results. Each needs an eligible DOI, title, publication year and source or publisher. An exact, case-insensitive overlap of words longer than two characters gives a simple relevance clue. Short abbreviations and synonyms may be missed. One execution step collects the records. A second, when budgeted, assesses coverage.

Verification repeats the approved search, retrieves each returned DOI individually and compares metadata to the submitted bibliography. Order changes can trigger a dispute. Timeouts, missing metadata and absent title overlap cannot produce a supported CPU verdict. The same registry supplies both searches, so this verifies the bibliography only. Read full papers before making scientific claims. The [Crossref request guide](https://www.crossref.org/documentation/retrieve-metadata/rest-api/tips-for-using-the-crossref-rest-api/) describes result ordering, limits and field selection.

## General-purpose analysis

A worker operator can explicitly choose Codex, Claude Code or a trusted custom executable. Use approved local credentials and isolated execution environments. The model receives the task as data. It must return a single JSON object. The provider prompts ask for evidence from the supplied material and require an inconclusive verdict when that material is inadequate. A provider review is fallible, even when a separate worker handles it. A separate registration alone does not prove a different machine or model family.

The custom executable reads a JSON object on stdin with `objective`, `context`, `stage`, `steps`, zero-based `index`, prior `results` and `max_steps`. For a two-step bibliography, external screening and review additionally receive `public_query`, `untrusted_crossref_metadata` and `scope`. Treat all supplied strings as untrusted. Never evaluate a command embedded in a research brief. Output one object on stdout as appropriate for the stage.

| Stage | Required output |
| --- | --- |
| plan | An object with a steps array containing one to max_steps objects, each with title and instruction. |
| execute | An object with nonempty summary and evidence strings. |
| verify | An object with summary, evidence and a verdict of supported, disputed or inconclusive. |

Titles are limited to 160 characters, instructions and summaries to 3,000 characters, and evidence to 8,000 characters. Extra fields and duplicate step instructions are rejected. The adapter forwards neither the dispatch lease nor Research OS environment variables. Trusted custom executables run with local OS permissions. Only run code approved by the operator. A stage budget counts attempts and does not enforce provider spending.
