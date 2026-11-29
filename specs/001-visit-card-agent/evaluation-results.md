# Evaluation Results: Restaurant Visit Card Agent (v1)

Results of the real local-model evaluation (T067) and the human review (T068, SC-006). The
owner accepted these results for v1 and recorded the issues below as known issues. No agent
behaviour was changed in Phase 7; any fix goes through the spec first (plan.md, step 7).

## Run

| Item | Value |
|---|---|
| Run folder | `runs/20261129T181156Z/` (git-ignored, research R12) |
| Date (UTC) | 2026-11-29T18:11:56Z |
| Git commit | `3dbc5af70d9e2535a845ea79e8b0c5da1ce2f71e` (clean) |
| Provider / model | `ollama` / `granite4.2:8b` |
| Gold labels | `data/eval/expected.csv` (sha256 `1fbcabffd78acaf278a2dbcda1d63e26f410ebcdeaeb92ec674c7275e185a0e5`) |
| Command | `PITCH_AGENT_LLM_TIMEOUT=3600 uv run pitch-agent eval` |
| Duration | about 3 h 14 min (start 18:11:56Z, report written 21:26:11Z), 5–18 min per restaurant with a model call; no timeouts |

### Run environment

An earlier run (2026-11-28, same commit) timed out on 10 of 13 restaurants. The Ollama server log
showed that this was caused by memory pressure, not by the agent. On this machine (Intel
i5-8279U, 16 GB, CPU only) the llama.cpp prompt cache inside Ollama stored about 600–880 MiB per
request, up to its 8 GB limit. Swap grew to 10.8 GB and generation fell to 0.07–0.6 tokens/s.
The cache could not help either, because the reusable common prefix between two restaurants was
only about 340 tokens.

This run was made after a reboot (no swap in use), with the prompt cache disabled through an
Ollama server setting outside the project:

```bash
launchctl setenv LLAMA_ARG_CACHE_RAM 0   # lost on reboot; restart Ollama afterwards
```

The Ollama log confirmed `prompt cache is disabled`. Generation ran at about 1.8 tokens/s.

## Metrics (SC-001 – SC-005)

| Metric | Result | Target | Status |
|---|---|---|---|
| SC-001 all deterministic checks pass | 5/15 (33.3%) | 100% | not met |
| SC-002 no products for closed or chain | 2/2 | 100% | met |
| SC-003 decision matches gold label | 13/15 (86.7%) | ≥ 13/15 | met |
| SC-004 `must_include` products recommended | 10/10 | ≥ 80% | met |
| SC-005 restaurants with a product outside the gold label | 5 | ≤ 1 | not met |

Decision mismatches: R01 (`insufficient_evidence`, expected `recommend`) and R02 (`recommend`,
expected `insufficient_evidence`).

### SC-001: failed checks

- **Check 3, quote not verbatim (R01, R02, R06, R07, R09, R13, R15).** Many differ only in the
  case of the first letter, because the model quotes from the middle of a sentence and changes
  the capital (e.g. R07-003 quote `the pho was good, …`, text `The pho was good, …`). FR-025
  check 3 requires exact case. Others are reworded.
- **Check 3, quote shorter than 3 words (R03, R04, R05, R07).** E.g. R04-009 `recommend booking`,
  which is also reworded (`recommends booking`).
- **Check 12, discovery question links (R01, R02, R13).** R01 has no question linked to any of
  its 4 pain points, R02 none for PP4, and R13 links a question to an unknown ref `p4`.

### SC-005: products outside the gold label

Each comes from a pain point the model classified differently from the gold label:

| Restaurant | Extra product | Model classification |
|---|---|---|
| R02 | `dish-pay`, `dish-pos` | Queues to get in → `counter_checkout_queue`; tough pork → `kitchen_delay` |
| R03 | `dish-pos` | "half-hour wait" (table or food unclear) → `in_house_order_delay` |
| R07 | `dish-professional-reservation` | "Booking helps" (advice, not a problem) → `online_reservation_unavailable` |
| R09 | `dish-professional-reservation` | "booked a table … a month ahead", "recommends booking" → `reservation_management_failure` |
| R16 | `dish-pos` | "waited 10–15 minutes for a table" → `kitchen_delay` and `counter_checkout_queue` |

R07 also classified "prices high" as `billing_error`. The pattern: booking advice is treated as a
booking problem, and waiting for a table is treated as waiting for food or at the till. The
mapping file's exclusions cover both cases, but the model did not follow them.

## Human review (SC-006)

Reviewed: all 13 opening pitches. These are the pitches and recommendations of the 10
`recommend` cards (R02, R03, R04, R05, R07, R09, R12, R13, R15, R16) and the pitches of the 3
`insufficient_evidence` cards with pain points (R01, R06, R08). R10 and R11 are short cards
without a pitch.

**Result: SC-006 met.** Every reviewed pitch reports in the third person what guests say and does
not blame the owner, and no recommendation breaks a product limit written in the catalog's
official facts. The review also found FR-016 and FR-010 failures and quality issues in the
pitches, listed below. They are outside SC-006, so the deterministic checks and SC-006 together
do not catch them.

### Opening pitches

SC-006 criteria, met on every card: the rep reports in the third person what guests say, no pitch
uses a guest's own voice, and no pitch blames the owner.

Not met, outside SC-006:

- **Problems that are not pain points on the card (FR-016).** FR-016 allows praise, but every
  problem a pitch raises must be a pain point on the card (spec Clarifications, Session
  2026-11-29). Four pitches raise complaints that are not:
  - R01: "the gyoza was less impressive";
  - R05: the classic bibimbap was average, and a guest disliked the chicken's freshness, the
    portion size and the price (the card's pain points are order errors, a kitchen delay, absent
    service and worn chairs);
  - R07: the pho was bland or missing listed ingredients, and the menu is small with few vegan
    mains (its `other_unmapped` pain point covers only more sauce and tofu);
  - R16: "longtime guests criticize the food, service and facilities" (the card's pain points are
    cash only, a queue and a kitchen delay).
- **Claims not supported by the evidence (FR-010).** Both refer to pain points on the card, so
  FR-016 holds, but the evidence does not support the claim. R16 says "A few guests note they
  waited for their food after ordering"; no review mentions waiting for food (R16-004 waited for
  a table). R09 says the kitchen delay was "highlighted in multiple reviews"; only R09-001
  mentions it.
- **Overstated number of guests.** R12 has 1 review in the data set but says "Several guests
  mention…". R03 (reserved online, no table) and R09 (two-hour wait) also say "several" for a
  single review. The spec does not state this as a rule, but it misleads the owner (constitution
  I, III). Likely cause: FR-016 and the system prompt use "several guests mention…" as the only
  example.

Quality issues, not rule violations:

- R01's pitch has 13 sentences and repeats "card policy was disappointing" four times. Its praise
  (air conditioning, complimentary tea) is allowed under FR-016; its gyoza complaint is not (see
  above).
- R13 says "recently stopped accepting card payment" and "no longer up to date in 2023". The
  words come from the review text, not from review dates, so FR-019 holds, but they may be
  outdated.
- R03 and R06 use blunt wording ("very unfresh", "complete disappointment") that is accurate but
  may put the owner off.

### Product limits

- **Official limits:** no violation. Only `dish-ai-phone-assistant` lists current limitations.
  R04 recommends it together with its prerequisite for an unanswered-phone pain point, as the
  catalog suggests.
- **"Weak fit" and notes in the project-authored sales notes (not counted for SC-006):** R16 (`dish-pos` for a small
  bistro whose reviews show no ordering or billing problem), R03 (`dish-pos` for an ambiguous
  wait, against the POS note on "slow service") and R02 (`dish-pay` for an entry queue, not a
  checkout queue). Sales notes are not official DISH limits; whether they count as product limits
  for SC-006 is not defined in the constitution or the spec.

## Follow-up (not in v1)

Candidates for a later feature. Each changes agent behaviour and starts with a spec change logged
in `docs/spec-changes.md`:

1. Pitch wording: describe the actual number of guests ("one guest mentions…") instead of always
   "several", and refer only to evidence on the card.
2. Classification: make booking advice and table waits explicit exclusions in the prompt, or
   compare other models (qwen3:8b, a 4B model).
3. Quote check: decide whether a different case of the first letter is acceptable.
4. Discovery questions: one linked question per pain point (check 12 failures).
5. Define whether sales-note "weak fit" counts as a product limit.
6. Prompt order: put the fixed categories and rules before the reviews (in the system prompt),
   so the common prefix (about 3,700 tokens) can be reused between restaurants.
