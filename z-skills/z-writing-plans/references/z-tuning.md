# Running this skill on the six session models

Read this only when the skill misbehaves or you are tuning it. The skill itself
does not need it.

## Session models

Six display names cover the three tiers a session can run on. The
flash tier carries every lane and the main thread, the pro tier runs
only when the session is pinned to it, and the Claude tier is the
harness default when no GLM model is configured.

| Model | Tier |
| --- | --- |
| GLM-5.3-Flash | flash tier |
| DeepSeek V4.1 Flash | flash tier |
| GLM 5.3 | pro tier |
| GLM 5.4 | pro tier |
| DeepSeek V4 Pro | pro tier |
| Claude Sonnet 5.5 | Claude tier |

No speed or price numbers are claimed for GLM 5.4, the DeepSeek models or Claude Sonnet 5.5.

GLM 5.4 (api id glm-5.4), from the vendor model page read on
2026-11-25: 1M context, 128K max output, thinking mode, tool calling,
JSON output, image and video input; the general Model API was still
pending at that date. Nothing else is claimed for it here.

## Contents

Session models · Model facts the design is built on · Tier routing · Lanes · Environment · Harness notes · Failure modes seen in practice

## Model facts the design is built on

| | GLM-5.3 | GLM-5.3-Flash |
|---|---|---|
| Context / max output | 1M / 128K | 1M / 128K |
| Throughput, TTFT | ~63 tok/s, ~3.4 s | ~114 tok/s, ~2.3 s |
| Coding-plan credits in/out | 6.9x / 24x | 2.3x / 8x |
| Coding-plan quota | 1x | 3x |

Speed and TTFT were measured in 2026-08 (sources in z-brainstorming/z-tuning.md
section 4); the credit and quota multipliers carry no date. Re-check both before tuning.

- Thinking is always on. `thinking.type` accepts only `enabled`; a request for
  `disabled` is silently downgraded to the `low` effort level.
- `reasoning_effort` is `low | high | max`, default `max`. Effort, not model
  choice, is the real latency dial - which is why every contract carries a
  `Tier`.
- Parallel tool calls are supported but GLM emits far fewer per turn than
  Claude does (2 is a commonly observed ceiling in the wild). Any design that
  needs 20+ tool calls in one assistant message will quietly serialize. That is
  the reason the fan-out lives inside the script, not in the model's turn.
- Prefix caching is by exact prefix. Every writer request in one build shares a
  byte-identical system block (rules + plan header + Global Constraints +
  References + inlined reference files) so the cache hits from the second
  request onward.
- GLM is trained toward brevity and handles numbered plain-text rules better
  than XML ceremony or behavior tables. Flash is more verbose than median, so
  the writer prompt caps output shape explicitly with start and end markers.
- Long-horizon chains accumulate error. Three orchestrator turns is not just a
  speed choice; it is an accuracy choice.

## Tier routing

Every tier is GLM-5.3-Flash, or deepseek-flash when `~/.zcode/z-flash` says deepseek (`GLM_FLASH` overrides one process); a pro pin word (glm-5.3, glm-5.4, deepseek-v4-pro) sends every tier to that model. Api-lane model and effort live only in the `GLM`
dict; agent lanes do not set a model id and follow the session model. `deep`
is max effort on Flash, not a bigger model; `build` raises a tier when the
spec range names auth, payment or concurrency work.

The z.ai Anthropic-compatible route maps the `haiku` alias to Flash and both
`sonnet` and `opus` to GLM-5.3, so never ask for `opus`: it costs the same as
`sonnet`. The provider cap on parallel requests is a stated limit of this
route, not a design goal. Width stays the product you are designing. The alias
map is the z.ai route as this file was written; re-check it before relying on it.

Override with `PLAN_MODEL_STD` and `PLAN_MODEL_DEEP` (a `deep` id other than
`glm-5.3-flash` prints `OUT OF BAR` — that run sits outside this skill's bar).

## Lanes

1. **api** (default when a key is found). One `build` call opens up to 8
   threads, one request per task, no subagent, no per-writer system prompt, no
   tool round trips. Lint and repair happen in Python. This is the fast path.
2. **agent** (fallback). The script writes one brief per writer and prints a
   DISPATCH table. On ZCode, foreground subagents launched together run in
   parallel and this lane is respectable: dispatch each row as one `Agent`
   call in a single message. The agent lane starts at most the mode cap
   (2 on FAST, 3 on SLOW) in ONE message (`PLAN_LANE_WIDTH` can only lower
   it, ceiling 3; the api lane keeps 8 threads), plus the WATCH sleep, and
   each writer takes up to 4 tasks, because batching beats more workers.

Force a lane with `build --lane api|agent`.

## Environment

```bash
export ZAI_API_KEY=<GLM Coding Plan key>          # or ANTHROPIC_AUTH_TOKEN; glm pin
export DEEPSEEK_API_KEY=<DeepSeek key>            # when the pin file says deepseek
# China / BigModel: https://open.bigmodel.cn/api/paas/v4  (protocol auto-detects as openai)
export PLAN_MAX_WORKERS=8         # optional, 8 is the default and the cap (provider limit)
export PLAN_PROTOCOL=anthropic    # optional override: anthropic | openai
```

Under a `glm` pin the script also reads keys out of `~/.claude/settings.json`,
`~/.claude/settings.local.json`, `~/.zcode/v2/credentials.json` (its `api-key` field),
`~/.zcode/settings.json`, `~/.zcode/auth.json` and `~/.zcode/config.json` when no
environment variable is set. Under a `deepseek` pin it reads `DEEPSEEK_API_KEY`,
`DEEPSEEK_KEY` or the deepseek block of `~/.zcode/v2/provider_config.json`, never
a Z.ai key. `doctor` prints which source won; `doctor --ping` sends a one-token probe.

The coding endpoint is for coding scenarios only and is not interchangeable
with the general endpoint.

## Harness notes

**ZCode.** Skills live in `~/.zcode/skills/<name>/SKILL.md` and are invoked with
`$z-writing-plans`. The description is capped at 1024 characters; the body is truncated at 100KB (docs/skill-criteria.md section 1).
Subagents live in `~/.zcode/agents/` (user level only, created from
Settings), cannot spawn further subagents, and run in parallel in the
foreground. ZCode can import a Claude- or Codex-format skill directory directly
from Settings, by symlink or copy.

## Failure modes seen in practice

| Symptom | Cause | Fix |
|---|---|---|
| `LANE agent` when you expected api | no key found | `doctor`, then export the key the pin names: `DEEPSEEK_API_KEY` or `ZAI_API_KEY` |
| Many `LINT` rows after the fan-out | contracts too vague - signatures or Files under-specified | tighten `Produces` and `Files`, re-run with `--resume` |
| Writers invent symbols | `Spec` ranges miss the section | widen the ranges from the heading map |
| Bodies truncated mid-code | `--max-tokens` too low for a huge task | raise it, or split the contract |
| Slow despite the api lane | most tasks marked `deep` | reserve `deep` for genuinely hard work |
