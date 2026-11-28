# Reference Implementation Blueprints: Self-Healing & Self-Evolving Apps

Companion engineering schemas, OpenHands headless orchestration snippets, Two-Patch ambiguity detection, Slack morning digest payloads, and Layer 4/5/6 memory integration code for **[Why Self-Healing Apps Shouldn’t Guess in the Dark](https://analyticsrepo01.github.io/self-healing-application/)**.

---

## 1. PostgreSQL Schema: Fingerprint Deduplication + Layer 4 Case Diary + Layer 5 Rulebook

```sql
-- Canonical night-shift case table wired directly to Part 1's Layer 4 Living Case Diary
CREATE TABLE IF NOT EXISTS night_shift_cases (
    case_id              TEXT PRIMARY KEY,
    fingerprint_hash     TEXT UNIQUE NOT NULL,
    service              TEXT NOT NULL,
    route                TEXT NOT NULL,
    signal_kind          TEXT NOT NULL CHECK (signal_kind IN ('CRASH_5XX', 'FRICTION_4XX')),
    deployed_sha         TEXT NOT NULL,
    sample_count         INTEGER NOT NULL DEFAULT 1,
    affected_users       INTEGER NOT NULL DEFAULT 1,
    status               TEXT NOT NULL CHECK (status IN (
                             'QUEUED', 'REPRODUCING', 'WAITING_CLARIFICATION',
                             'RESUMING', 'PR_OPEN', 'RESOLVED', 'EXPIRED', 'UNREPRODUCIBLE'
                         )),
    reproduction_test    TEXT,
    checkpoint_uri       TEXT,
    clarification_json   JSONB,
    chosen_option        TEXT,
    pr_url               TEXT,
    first_seen_at        TIMESTAMPTZ NOT NULL,
    last_seen_at         TIMESTAMPTZ NOT NULL,
    updated_at           TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Atomic 30-minute batch upsert (never spawns duplicate sandboxes for open/waiting cases)
INSERT INTO night_shift_cases
  (case_id, fingerprint_hash, service, route, signal_kind, deployed_sha,
   sample_count, affected_users, status, first_seen_at, last_seen_at)
VALUES
  (:case_id, :hash, :service, :route, :kind, :sha,
   :batch_count, :user_count, 'QUEUED', :win_start, :win_end)
ON CONFLICT (fingerprint_hash) DO UPDATE
  SET sample_count   = night_shift_cases.sample_count + EXCLUDED.sample_count,
      affected_users = GREATEST(night_shift_cases.affected_users, EXCLUDED.affected_users),
      last_seen_at   = EXCLUDED.last_seen_at,
      updated_at     = NOW()
WHERE night_shift_cases.status NOT IN ('PR_OPEN', 'WAITING_CLARIFICATION', 'RESOLVED');

-- Atomic Layer 5 Bi-Temporal Rulebook write after PR merge (never asks the same question twice!)
BEGIN;
  UPDATE semantic_rules
     SET valid_to = NOW()
   WHERE scope = 'product:checkout'
     AND subject = 'promo_code'
     AND predicate = 'midnight_grace_minutes'
     AND valid_to IS NULL;

  INSERT INTO semantic_rules
    (scope, subject, predicate, rule_value, source_case_id, valid_from, valid_to, recorded_at)
  VALUES
    ('product:checkout', 'promo_code', 'midnight_grace_minutes', '15',
     'case_2026_11_28_coupon_midnight', NOW(), NULL, NOW());
COMMIT;
```

---

## 2. Deterministic Log Fingerprinting & PII Scrubbing (Stage 1)

```python
import hashlib
import re
from typing import Iterable

PII_PATTERNS = [
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "<EMAIL>"),
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I), "<UUID>"),
    (re.compile(r"\b\d{4,}\b"), "<NUM>"),
]


def scrub_log_message(raw: str) -> str:
    cleaned = raw[:2000]
    for pattern, token in PII_PATTERNS:
        cleaned = pattern.sub(token, cleaned)
    return cleaned


def compute_fingerprint(service: str, exc_class: str, route: str, app_frames: Iterable[str]) -> str:
    top_frames = "|".join(list(app_frames)[:3])
    canonical = f"{service}::{exc_class}::{route}::{top_frames}"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:24]
```

---

## 3. Headless OpenHands Sandbox Runner + Zero-Cost Hibernation (Stages 2–4)

```python
from dataclasses import dataclass
from typing import List, Optional


@dataclass
class AmbiguityDecision:
    mode: str  # "CLEAR_BUG" | "HIBERNATE_AND_ASK" | "UNREPRODUCIBLE"
    winning_patch: Optional[str] = None
    options: Optional[List[dict]] = None
    checkpoint_uri: Optional[str] = None


def run_night_shift_case(orchestrator, case, layer5_rules, layer6_playbooks) -> AmbiguityDecision:
    """Boot an isolated, no-egress OpenHands container pinned to deployed_sha."""
    sandbox = orchestrator.start_container(
        repo_sha=case.deployed_sha,
        network_mode="none",          # Zero outbound internet access
        secrets={},                   # Zero production credentials
        microagents=layer6_playbooks, # Layer 6 coding & safety rules
        timeout_seconds=480,          # Hard 8-minute wall-clock cap
    )
    try:
        # Step 1: Reproduce Before Thinking (mandatory failing test)
        repro = sandbox.write_failing_reproduction_test(
            scrubbed_logs=case.scrubbed_samples,
            active_rules=layer5_rules,
        )
        if not repro.failed_as_expected:
            return AmbiguityDecision(mode="UNREPRODUCIBLE")

        # Step 2: Two-Patch Differential Ambiguity Gate (ClarifyGPT / CONTRA pattern)
        patch_a = sandbox.synthesize_passing_patch(strategy="strict_validation")
        patch_b = sandbox.synthesize_passing_patch(strategy="graceful_ux_fallback")

        probes = sandbox.generate_boundary_inputs(repro.test_node)
        out_a = sandbox.run_probes(patch_a, probes)
        out_b = sandbox.run_probes(patch_b, probes)

        if out_a == out_b:
            return AmbiguityDecision(mode="CLEAR_BUG", winning_patch=patch_a)

        # Step 3: Persist CodeAct Event Stream to object storage & exit -> $0/hr cost!
        uri = sandbox.export_event_stream(f"s3://night-shift-state/{case.case_id}/events.jsonl")
        options = sandbox.summarize_behavioral_choices(out_a, out_b, max_options=3)
        return AmbiguityDecision(mode="HIBERNATE_AND_ASK", options=options, checkpoint_uri=uri)
    finally:
        # Always destroy container immediately when done or hibernating
        sandbox.destroy()
```

---

## 4. Calm 9:00 AM Slack Block Kit Clarification Card Payload

```json
{
  "blocks": [
    {
      "type": "header",
      "text": {
        "type": "plain_text",
        "text": "Morning Night-Shift Digest — 1 Product Rule Needs Your Click"
      }
    },
    {
      "type": "section",
      "text": {
        "type": "mrkdwn",
        "text": "*Incident:* `CouponExpiredError` on `POST /checkout/apply-promo` (*187 shoppers affected* 00:00–00:14 UTC)\n*Status:* Reproduced in `test_midnight_utc_expiry` · Sandbox sleeping at *$0.00/hr*\n*Why asking:* Two valid fixes pass CI but produce different shopper UX."
      }
    },
    {
      "type": "actions",
      "block_id": "case_2026_11_28_coupon_midnight",
      "elements": [
        {
          "type": "button",
          "text": {"type": "plain_text", "text": "A · Clearer Expiry Banner"},
          "value": "A"
        },
        {
          "type": "button",
          "style": "primary",
          "text": {"type": "plain_text", "text": "B · 15-Min Grace Window"},
          "value": "B"
        },
        {
          "type": "button",
          "text": {"type": "plain_text", "text": "C · Auto-Swap Fallback Promo"},
          "value": "C"
        },
        {
          "type": "button",
          "text": {"type": "plain_text", "text": "Snooze 7d"},
          "value": "SNOOZE"
        }
      ]
    }
  ]
}
```

---

## 5. Layer 6 Repo Microagent Playbook (`.openhands/microagents/night_shift_safety.md`)

```markdown
---
name: night_shift_safety
type: repo
triggers:
  - "checkout"
  - "importer"
  - "error"
---

# Night-Shift Coding Agent Safety Rules (Layer 6 Procedural Memory)

1. **Reproduce Before Editing:** Never modify application source files until a failing unit or integration test reproduces the logged error cleanly.
2. **Zero Silent Band-Aids:** Never add bare `except Exception: pass` or silent `return None` fallbacks around checkout, billing, or user-facing validation errors.
3. **Consult Layer 5 Rules First:** Check `docs/active_product_rules.json` (synced from Layer 5 bi-temporal memory) before flagging ambiguity.
   - Active rule (`2026-11-28+`): Checkout promo codes honor a **15-minute grace window** for carts created before UTC expiration.
4. **Human Owns the Merge Key:** Open draft or ready-for-review pull requests with passing unit tests only; never push directly to `main`.
```
