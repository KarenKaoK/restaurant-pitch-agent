# Restaurant Pitch Agent

A prototype that turns restaurant customer reviews into visit cards for sales reps: likely pain
points with supporting evidence, recommended DISH products, an opening pitch and discovery
questions.

The main purpose of this project is to show **spec-driven development (SDD)** in practice. The
feature was specified, planned, broken into tasks and implemented phase by phase with
[Spec Kit](https://github.com/github/spec-kit). All artifacts are in
[specs/001-visit-card-agent/](specs/001-visit-card-agent/).

## How it works

The language model handles the language work: it classifies reviews, extracts evidence and writes
the card text. Everything else is deterministic, test-driven Python.

```mermaid
flowchart TD
    A[Restaurant ID] --> B[Load restaurant, reviews and product catalog]
    B --> C{Closed or chain?}
    C -- yes --> D[Short card by rule<br/>no model call]
    C -- no --> E

    subgraph LLM["LLM"]
        E[Classify reviews into fixed pain-point categories<br/>Extract verbatim evidence quotes<br/>Write description, opening pitch and questions]
    end

    E --> F

    subgraph ENG["Engineering (deterministic rules)"]
        F[Merge pain points and score confidence]
        F --> G[Map pain points to candidate products]
        G --> H[Rank products and add prerequisites]
        H --> I[Decide: recommend / insufficient evidence]
    end

    I --> K[Visit card<br/>JSON + plain text]
    D --> K
    K -. pitch-agent eval only .-> J[Run deterministic checks<br/>e.g. quotes are verbatim, cited reviews exist]
```

- **The LLM never chooses products.** It only sees the pain-point categories, never product IDs.
  Products come from a fixed mapping table and catalog.
- **Model output is checked, not trusted.** The evaluation (`pitch-agent eval`) checks every card:
  each evidence quote must appear word for word in a cited review. Violations are reported, not
  silently repaired. `pitch-agent card` does not run the checks, so a single card can still
  contain a quote that is not verbatim.
- **A human stays in the loop.** The card is a hypothesis for the sales rep, not a decision.

## Example

Kasematten (R15), a restaurant on the Rhine promenade in Düsseldorf with 6 reviews in the data
set. The card is from a completed evaluation run with `granite4.2:8b` through Ollama.

### Input: the reviews

| Review | Text | Used for |
|---|---|---|
| R15-001 | Card payment was not possible, but the reviewer had cash. They criticized the fish quality and said they would not return. | Cash-only pain point |
| R15-002 | The guest alleged that an extra eight euros was added to their bill. After challenging it, they received ten euros back. | Billing pain point |
| R15-003 | The guest criticized the lukewarm fish, the mayonnaise-heavy potato salad and the service, but liked the Rhine views. | Food and view, no pain point |
| R15-004 | The reviewer advised to bring cash because card and electronic payments were not accepted. | Cash-only pain point |
| R15-005 | No card payment was accepted. The reviewer reported that card payment was refused in 2025 and that there was a six-euro fee to withdraw cash at an on-site ATM. | Cash-only pain point |
| R15-006 | The reviewer reported paying cash without receiving a receipt: you get no receipt. | Receipt pain point |

### Output: the visit card (shortened)

```text
2. RECOMMENDATION DECISION
   Decision: recommend

3. PAIN POINTS
   [PP1] cash_only — confidence: high
         - R15-001 (expanded): "Card payment was not possible"
         - R15-004 (expanded): "The restaurant does not accept cards"
         - R15-005 (expanded): "No card payment was accepted"
         - R15-005 (expanded): "had to withdraw cash because the venue accepts only cash"
   [PP2] receipt_issue — confidence: medium
         - R15-006 (expanded): "you get no receipt"
   [PP3] billing_error — confidence: medium
         - R15-002 (expanded): "an extra eight euros was added"

4. RECOMMENDED PRODUCTS
   Primary 1: dish-pay — DISH Pay / DISH Pay Now
         Confidence: high | Support: 4 reviews (R15-001, R15-004, R15-005, R15-006) | Addresses: PP1, PP2
   Primary 2: dish-pos — DISH POS
         Confidence: medium | Support: 1 review (R15-002) | Addresses: PP3
```

### Explanation of the example

In short: the model found the right pain points and the rules recommended matching products,
but two quotes have a small problem, which the checks caught.

- **Model:** found the pain points and quoted the reviews. R15-003 (food and view) is not a pain
  point.
- **Rules:** set the products, confidence levels and support counts.
- **Known weakness:** the quotes for R15-004 "The restaurant does not accept cards" and R15-005
  "had to withdraw cash because the venue accepts only cash" are reworded, not verbatim. The
  pain point itself is still right: both reviews do say that cards are not accepted.
- **How it was found:** `pitch-agent eval` runs code checks on every card, without a model.
  Check 3 tests each quote: after whitespace is normalised, it must appear in the review text
  exactly, with the same case and punctuation, and have at least 3 words. It flagged both
  quotes:

```text
Check 3: PP1: R15-004: quote is not a verbatim excerpt of the review text;
         PP1: R15-005: quote is not a verbatim excerpt of the review text
```

The checks report problems but do not fix them. This one is recorded as a known issue in
[evaluation-results.md](specs/001-visit-card-agent/evaluation-results.md), and any fix goes
through the spec first.

## Tech stack

| Area | Choice |
|---|---|
| Language | Python 3.12+, managed with `uv` |
| Runtime dependencies | None (standard library only) |
| Testing | `pytest`, test-first for all deterministic logic |
| Interface | Command-line tool (`pitch-agent`) |
| Data | CSV and Markdown/JSON files (`data/processed/`, `data/products/`) |
| LLM | Local model through [Ollama](https://ollama.com) (default `granite4.2:8b`), plus a mock provider for tests |

The local Ollama model is a simple example so the project runs without an API key or paid
service. The model sits behind a small provider-independent interface
([contracts/llm-interface.md](specs/001-visit-card-agent/contracts/llm-interface.md)), so the
provider and model can be swapped with `--provider` / `--model` or environment variables, and new
providers (e.g. OpenAI, Anthropic, Gemini) can be added without touching the business logic.

See [quickstart.md](specs/001-visit-card-agent/quickstart.md) to install and run it.

## What I learned

### Spec-driven development

Before any code was written, I worked out the spec together with Claude Code: what a card should
contain, when it should not recommend anything, and test cases for the edge cases. I made the
decisions, and Claude Code asked questions and wrote them down. After that, Claude Code
implemented the tasks from these documents. When I wanted to change a behavior halfway through,
we updated the spec first and added an entry to [docs/spec-changes.md](docs/spec-changes.md).

### Why Spec Kit

I looked at [Spec Kit](https://github.com/github/spec-kit),
[OpenSpec](https://github.com/openspec) and [Kiro](https://aws.amazon.com/kiro/).

OpenSpec is lighter and is mainly for making changes to an existing codebase. Kiro is an IDE from
AWS with the spec workflow built in, so you work inside Kiro. Spec Kit has the longest process
(constitution, spec, plan, tasks) and produces the most documents.

This was a new project and I wanted to go through every step at least once, so I picked Spec Kit.
It also works with different coding agents. I used Codex before and started using Claude Code
with this project.

### The workflow

1. **Constitution**: project principles that every later step is checked against (e.g.
   evidence-grounded output, catalog fidelity, human in the loop)
   ([constitution.md](.specify/memory/constitution.md))
2. **Specify**: what to build and why, without implementation details ([spec.md](specs/001-visit-card-agent/spec.md))
3. **Clarify**: targeted questions to resolve unclear parts of the spec
4. **Plan**: technical design, research decisions, data model and contracts ([plan.md](specs/001-visit-card-agent/plan.md))
5. **Tasks**: an ordered, dependency-aware task list, with tests before implementation ([tasks.md](specs/001-visit-card-agent/tasks.md))
6. **Analyze**: a consistency check across spec, plan and tasks
7. **Implement**: one phase at a time, each on its own branch and pull request, with tests and a
   code review at every checkpoint

## Known limitations and future improvements

- **Review sources.** v1 uses a fixed set of reviews, and some review dates are imputed, so
  recency is not considered. Reviews could later be collected through APIs such as Google
  Reviews. With more complete reviews and reliable dates, the analysis could, for example, give
  recent reviews more weight than old ones.
- **Data access.** v1 reads CSV files directly. A data-source interface could support sources
  such as Google Places or a CRM.
- **Model quality.** This prototype focuses on the engineering workflow, not on model quality.
  Because the model is pluggable, hosted models can be added and compared later.
- **Country availability.** v1 checks recommendations against product prerequisites and limits
  only, so a product that is not available in a restaurant's country (e.g. a pilot limited to
  certain countries) may still be recommended. Country availability could be added to the catalog
  and rules.

## Disclaimer

This is an independent portfolio project inspired by publicly available information about DISH
Digital Solutions.
