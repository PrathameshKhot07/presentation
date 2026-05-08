# PRD: Autonomous Outbound Conversational AI Voice Agent
**Project Codename:** `voice-dialer`
**Status:** Draft v1.0
**Owner:** SherpaVector / Fidelitus Corp AI Engineering
**Prepared for:** Claude Code CLI session ingestion
**Methodology:** PDCA — one phase per session, checkpoint after each phase

---

## 1. Project Intent

Build a production-grade autonomous outbound voice AI agent that initiates calls from a database-driven lead queue, conducts multi-turn natural language conversations with sub-500ms perceived latency, handles interruptions gracefully, and writes structured post-call data back to the originating database.

This PRD is the single source of truth for Claude Code CLI, Cursor, or Copilot. All code generation must conform strictly to the architectural decisions recorded here. No deviations without an explicit `OVERRULE:` comment in the relevant source file.

---

## 2. Success Metrics

| KPI | Target |
|---|---|
| End-to-end voice latency (user stops → agent speaks) | ≤ 500ms perceived |
| First 5-second synthetic detection rate | < 20% |
| Structured output extraction success rate | ≥ 95% per campaign |
| DNC compliance miss rate | 0% (hard enforcement at DB layer) |
| CPS to SIP trunk | ≤ 1 call/second (never exceed) |
| Concurrent active calls | Configurable worker pool, default cap 10 |

---

## 3. Architecture Overview

```
PostgreSQL (leads, campaigns, dnc_registry, call_logs, call_transcripts)
        │
        ▼
Dialing Worker (Node.js)  ──── DNC check ──── timezone gate
        │
        ▼
Orchestration Middleware (LiveKit Agents — open source, self-hosted)
        │
   ┌────┴────┐
   ▼         ▼
 STT        TTS
(Whisper   (Kokoro /
 streaming) Coqui TTS)
        │
        ▼
      LLM
 (Ollama / vLLM local  OR  GPT-4o Realtime for prod voice)
        │
        ▼
Webhook Receiver (Express.js)
        │
        ▼
Post-call Analyser (GPT-5 High or local Qwen3 for offline batch)
        │
        ▼
PostgreSQL UPDATE (structured_data JSONB → call_transcripts)
```

---

## 4. Technology Stack Decisions

### 4.1 Orchestration Middleware

**Primary (Open Source — preferred):** [LiveKit Agents](https://github.com/livekit/agents) (Apache 2.0)

Rationale: Full-duplex streaming WebRTC, stateful per-call worker process, self-hostable, zero platform per-minute fee, direct SIP trunk control via LiveKit CLI. Compute requirement: 8GB+ RAM per worker node if local models are used; 4GB RAM if routing to API endpoints.

**Fallback (Paid — only if self-hosted latency proves unacceptable in prod):** Retell AI at ~$0.07/min. Decision gate: if p95 latency > 650ms after Phase 4 load testing, switch to Retell.

### 4.2 Speech-to-Text (STT)

**Primary (Open Source):** [Whisper.cpp](https://github.com/ggerganov/whisper.cpp) — streaming mode via `whisper-stream` binary, `base.en` model for <100ms partial transcripts on CPU, `medium.en` on GPU.

**Fallback (Paid):** Deepgram Nova-3 streaming API if Whisper latency degrades under concurrent load.

### 4.3 Text-to-Speech (TTS)

**Primary (Open Source):** [Kokoro-82M](https://github.com/thewh1teagle/kokoro-rs) or [Coqui TTS](https://github.com/coqui-ai/TTS) — XTTS-v2 voice cloning model. TTFA target: <80ms on GPU, <200ms on CPU.

**Fallback (Paid):** ElevenLabs v3 Turbo streaming at ~75ms TTFA. Use only if open-source detection rate exceeds 35% in live testing (Phase 5 QA). Cost: usage-based, no seat fee.

### 4.4 LLM — Voice (Real-Time)

**Primary (Open Source):** [Ollama](https://ollama.ai/) serving `llama3.1:8b-instruct` or `mistral-nemo:12b` locally. Target: <200ms TTFT on GPU.

**Fallback (Paid):** `gpt-4o-realtime-preview` via OpenAI API — mandated for paid production deployments where latency SLA must be met. TTFA: ~530ms. Use only if local GPU is unavailable or TTFT > 300ms.

### 4.5 LLM — Post-Call Analytics

**Primary (Open Source):** [vLLM](https://github.com/vllm-project/vllm) serving `Qwen3-14B` or `Mistral-Small-3.1`. Runs as a batch job triggered by webhook after call ends.

**Fallback (Paid):** `gpt-5-high` via OpenAI API. Superior 400K context window for long transcripts. 61% cheaper than GPT-4o per token. Use when transcript length > 50K tokens or Qwen3 extraction accuracy < 92%.

### 4.6 Database

**Engine:** PostgreSQL 16 (open source, mandatory)
**ORM:** Prisma (parameterised queries only — no raw string interpolation)
**Vector extension:** `pgvector` (reserved for future intent clustering — install now, use later)

### 4.7 SIP Trunking

**Primary (Paid — no viable open source alternative):** [Telnyx](https://telnyx.com) — direct carrier, private edge network, minimises pre-middleware latency. E.164 number format mandatory.

**Fallback (Paid):** Twilio — 1 CPS default, must request CPS increase for scale.

### 4.8 Dialing Worker / Queue

**Primary (Open Source):** Node.js worker with [BullMQ](https://github.com/taskforcesh/bullmq) + Redis for job queue. Implements exponential backoff and respects 1 CPS ceiling.

**Fallback:** n8n self-hosted (Apache 2.0) for teams preferring no-code orchestration of the batch loop.

### 4.9 Webhook Receiver

**Stack:** Express.js (Node.js). HMAC-SHA256 signature verification on every inbound webhook (`x-retell-signature` or LiveKit equivalent). Reject unsigned payloads with 401.

---

## 5. VAD State Machine Specification

The Voice Activity Detection module is the latency-critical path. Implement exactly as follows:

| State | Condition | Action |
|---|---|---|
| `QUIET` | Acoustic confidence < baseline threshold | Discard audio frame |
| `STARTING` | Audio onset detected | Wait 200ms sustained audio before confirming |
| `SPEAKING` | 200ms threshold met | Begin streaming to STT; feed partials to LLM |
| `STOPPING` | 800ms sustained silence after last phoneme | Signal LLM to generate response; flush TTS |

**Barge-in (interruption) handling:** On STARTING state during agent TTS playback:
1. Issue halt to TTS audio stream (network level, not file level)
2. Truncate LLM context to tokens actually synthesised and transmitted
3. Reset to SPEAKING state and process new user input

This behaviour must be unit-tested with a mock audio stream before Phase 3 integration.

---

## 6. Database Schema

```sql
-- Run under: CREATE SCHEMA agent_operations;
-- LLM role has SELECT/INSERT/UPDATE on agent_operations ONLY
-- No DROP, no public schema access, no credential tables

CREATE TABLE agent_operations.campaigns (
  campaign_id   UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  name          VARCHAR(255) NOT NULL,
  status        VARCHAR(50) DEFAULT 'draft', -- draft | active | paused | completed
  prompt_template JSONB,
  llm_config    JSONB,
  created_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE agent_operations.leads (
  lead_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone_number  VARCHAR(20) NOT NULL,
  first_name    VARCHAR(100),
  last_name     VARCHAR(100),
  company_name  VARCHAR(255),
  timezone      VARCHAR(50) NOT NULL, -- e.g. "Asia/Kolkata", "America/New_York"
  status        VARCHAR(50) DEFAULT 'pending', -- pending | calling | completed | failed | failed_dnc
  campaign_id   UUID REFERENCES agent_operations.campaigns(campaign_id),
  metadata      JSONB, -- arbitrary per-campaign fields
  created_at    TIMESTAMPTZ DEFAULT now(),
  updated_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE agent_operations.dnc_registry (
  dnc_id        UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  phone_number  VARCHAR(20) UNIQUE NOT NULL,
  added_at      TIMESTAMPTZ DEFAULT now(),
  source        VARCHAR(100) -- "national_dnc" | "internal_opt_out" | "litigator_list"
);

CREATE TABLE agent_operations.call_logs (
  call_id       UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  lead_id       UUID REFERENCES agent_operations.leads(lead_id),
  start_time    TIMESTAMPTZ,
  end_time      TIMESTAMPTZ,
  duration_sec  INTEGER,
  recording_url VARCHAR(500),
  disconnect_reason VARCHAR(100),
  created_at    TIMESTAMPTZ DEFAULT now()
);

CREATE TABLE agent_operations.call_transcripts (
  transcript_id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  call_id       UUID REFERENCES agent_operations.call_logs(call_id),
  raw_transcript TEXT,
  structured_data JSONB, -- post-call LLM extraction output
  created_at    TIMESTAMPTZ DEFAULT now()
);

-- Restricted role for LLM/agent access
CREATE ROLE agent_role NOLOGIN;
GRANT USAGE ON SCHEMA agent_operations TO agent_role;
GRANT SELECT, INSERT, UPDATE ON ALL TABLES IN SCHEMA agent_operations TO agent_role;
REVOKE DELETE ON ALL TABLES IN SCHEMA agent_operations FROM agent_role;
```

**DNC pre-dial check (must be atomic, run inside dialing worker before every call):**

```sql
SELECT 1 FROM agent_operations.dnc_registry
WHERE phone_number = $1 LIMIT 1;
-- If row returned: SET lead status = 'failed_dnc', abort dial
```

---

## 7. Compliance Requirements (Non-negotiable)

These are engineering constraints, not policy guidelines. Code that violates these must not be merged.

- **DNC scrub:** Every lead checked against `dnc_registry` + National DNC API before dial. Hardcoded at DB layer, not application layer.
- **Timezone gate:** No calls outside 08:00–21:00 local time for the lead's timezone. Worker calculates local time from `leads.timezone` using `date-fns-tz` before dispatch.
- **Consent log:** Store consent timestamp, disclosure text hash, originating IP, and consent event UUID in a `consent_log` table (add to schema in Phase 1).
- **Litigator scrub:** Integrate PossibleNOW or equivalent API in Phase 6 before any live campaign over 500 leads.
- **Recording disclosure:** TTS agent must state call-recording disclosure in the opening utterance. This is part of the system prompt template — not optional.

---

## 8. Structured Output Schema (Post-Call)

The post-call LLM must return JSON conforming to this schema. Strict mode enforced.

```json
{
  "call_outcome": "interested | not_interested | callback_requested | voicemail | no_answer",
  "lead_qualified": true,
  "budget_approved": false,
  "callback_datetime": "2026-05-10T14:00:00+05:30",
  "objections_raised": ["too busy", "already have a provider"],
  "key_facts_extracted": {
    "company_size": "50-100",
    "decision_maker": true
  },
  "sentiment": "neutral | positive | negative",
  "summary": "One paragraph plain English summary of the call."
}
```

Any field that could not be extracted must be `null`, not omitted. Schema validation (Zod) runs in the webhook receiver before DB write.

---

## 9. System Prompt Template (Voice Agent)

```
You are [AGENT_NAME], a professional assistant at [COMPANY_NAME].

PERSONA:
- Friendly, calm, concise. Never robotic.
- Use natural fillers: "got it", "sure", "let me check that".
- Maximum sentence length: 15 words. No bullet lists. No acronyms unless phonetically spelled out.

OBJECTIVE (Step-by-step — wait for user response before advancing):
1. Confirm you are speaking with [LEAD_FIRST_NAME].
2. State the purpose of the call in one sentence.
3. Ask your qualifying question.
4. Handle objection or confirm interest.
5. If interested: offer next step (meeting link / callback).
6. If not interested: thank them, note their preference, end call.

RECORDING DISCLOSURE (mandatory, first utterance):
"Just to let you know, this call may be recorded for quality purposes."

ESCAPE HATCHES:
- If user says they are busy: "No problem — when would be a better time to call back?"
- If user is hostile: "I understand, I'll take you off our list right away. Have a great day."
- If user asks to speak to a human: transfer or offer callback — never argue.

OUTPUT FORMAT (for TTS):
Plain sentences only. No special characters. No markdown. No lists.
```

---

## 10. Build Phases

Follow PDCA. One phase per Claude Code session. Commit and checkpoint after each phase.

| Phase | Deliverable | Session Tag |
|---|---|---|
| 0 | Repo scaffold, `CLAUDE.md`, `docker-compose.yml` (Postgres + Redis + LiveKit) | `ck00` |
| 1 | Prisma schema, migrations, seed data, DNC pre-check function | `ck01` |
| 2 | VAD module (whisper.cpp integration, state machine unit tests) | `ck02` |
| 3 | LiveKit Agent worker: STT → LLM → TTS pipeline, barge-in handling | `ck03` |
| 4 | Dialing worker: BullMQ + timezone gate + DNC gate + 1 CPS rate limiter | `ck04` |
| 5 | Webhook receiver: Express.js + HMAC verification + Zod validation | `ck05` |
| 6 | Post-call analyser: vLLM / Qwen3 batch job + structured output DB write | `ck06` |
| 7 | QA suite: simulated call load test, CPS ceiling validation, latency profiling | `ck07` |
| 8 | Observability: KPI dashboard (Grafana + Postgres datasource), alerting | `ck08` |

---

## 11. Repository Structure

```
voice-dialer/
├── CLAUDE.md                    # Agent context file — read first, every session
├── docker-compose.yml           # Postgres, Redis, LiveKit, Ollama
├── prisma/
│   └── schema.prisma
├── src/
│   ├── dialing-worker/          # BullMQ jobs, DNC check, timezone gate
│   ├── livekit-agent/           # VAD, STT, LLM, TTS pipeline
│   ├── webhook-receiver/        # Express.js, HMAC, Zod, DB write
│   ├── post-call-analyser/      # vLLM / OpenAI batch job
│   └── shared/                  # DB client, logger, config
├── tests/
│   ├── unit/                    # VAD state machine, DNC logic
│   ├── integration/             # Webhook payload parsing
│   └── load/                    # CPS ceiling stress test
├── .checkpoints/
│   ├── ck00.md
│   └── ...
└── PRD_sample.md                # This file
```

---

## 12. CLAUDE.md Stub (copy to repo root)

```markdown
# CLAUDE.md — voice-dialer

## Stack
- Language: TypeScript (Node.js 22)
- DB: PostgreSQL 16 via Prisma ORM (parameterised queries only, never raw string SQL)
- Queue: BullMQ + Redis
- Voice orchestration: LiveKit Agents (Python worker) OR Retell AI API
- STT: whisper.cpp streaming | fallback: Deepgram Nova-3
- TTS: Kokoro-82M / Coqui XTTS-v2 | fallback: ElevenLabs v3 Turbo
- LLM (voice): Ollama llama3.1:8b | fallback: gpt-4o-realtime-preview
- LLM (analytics): vLLM Qwen3-14B | fallback: gpt-5-high
- SIP trunk: Telnyx (E.164 format mandatory)

## Coding Rules
1. All DB access through Prisma client inside `agent_operations` schema only.
2. The agent_role must never access the public schema.
3. DNC check is a hard gate — no call initiation without a cleared DNC query.
4. Webhook endpoints must verify HMAC signature before processing payload.
5. No sequential voice pipeline architectures. Streaming + stateful only.
6. All SIP numbers in E.164 format.
7. Rate limit: never exceed 1 CPS to Telnyx trunk. Use BullMQ rate limiter.
8. Timezone gate: use date-fns-tz. Calls only between 08:00–21:00 lead local time.
9. Error handling required for HTTP 429, SIP 503, and webhook signature failure.
10. One phase per session. Checkpoint file written before session ends.

## Active Phase
<!-- UPDATE THIS EACH SESSION -->
Phase: 0 — Repo scaffold
Checkpoint: .checkpoints/ck00.md
```

---

## 13. Open Questions (resolve before Phase 3)

- [ ] GPU availability for local Whisper + Kokoro — confirm with infra team. If CPU-only, pre-approve ElevenLabs fallback budget.
- [ ] Telnyx account provisioned? DID pool size for Caller ID rotation?
- [ ] Campaign vertical for MVP — real estate lead qualification assumed. Confirm structured output schema fields.
- [ ] National DNC API subscription — confirm provider (Telnyx DNC Compliance or PossibleNOW).
- [ ] Data residency constraints — India (Fidelitus) vs US (Telnyx numbers)? Impacts hosting region.

---

*Jai Jagannath*
*Generated: 2026-05-04 | SherpaVector AI Engineering*
