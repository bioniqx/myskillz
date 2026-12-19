#!/usr/bin/env python3
"""Route a z-* skill to a sibling, or keep the work here.

GLM-5.3 drops rules that sit in the middle of a long skill file, follows the
last copy it saw, and treats a soft "ok" as approval. This script is the
binding copy: every skill runs it, and the printed NEXT and GUARD lines win
over the model's guess.

  handoff.py route --self NAME     stdin: the user request. Always exit 0.
  handoff.py next  --self NAME --event EVENT
                                   stdin ignored. Always exit 0.
  handoff.py call  --self NAME --to SKILL [--why TEXT]
                                   explicit hand-off inside the seven-skill ring.
  handoff.py agents                list borrowable agents and engine-only agents.
  handoff.py borrow --self NAME --agent AGENT
                                   AGENT: dispatch that subagent. HANDOFF: the
                                   agent needs its owner skill. Always exit 0.
  handoff.py open  --self NAME [--spec FILE] [--cmd TEXT] [--base REF]
                                   stdin: the user request. route, then the
                                   skill's local prelude, in this process.
                                   Always exit 0 except usage (exit 2).
  handoff.py fast-done [--check CMD] --message-file MSG --gitlab-file NOTE -- PATHS
                                   Commit PATHS when they are still dirty, and
                                   only when --check exits 0. Never pushes.
                                   Prints COMMIT and GITLAB.
  handoff.py slow-done --summary-file MD [--check CMD] [--message-file MSG
                 --gitlab-file NOTE] [-- PATHS]
                                   The SLOW ending: run the check, file the
                                   summary under .done-slow, then commit like
                                   fast-done. Never pushes. Prints SUMMARY,
                                   COMMIT and GITLAB.

A line "From: z-a,z-b" at the start of stdin is the chain so far. The
script refuses a cycle and stops at 3 skills. Exit 2 is a usage error.
route, next, call, agents, and borrow are stdlib only: no network, no writes.
open may run that skill's existing local scripts, which can write their own
state (mode.json, .audit) or fetch a git base. It never calls a model itself.
"""
from __future__ import annotations

import argparse
import bisect
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata

SKILLS = (
    "z-idea-to-spec",
    "z-systematic-debugging",
    "z-requirements-code-audit",
    "z-doc-generator",
    "z-git-diff-summary",
    "z-writing-plans",
    "z-dev-team",
    "z-brainstorming",
    "z-find-skills",
    "z-ui-frontend-design",
    "z-game-dev-router",
    "z-video-shotcraft",
    "z-viral-video-studio",
    "z-ui-ux-pro-max",
)

# Skills check.py send accepts as a brainstorming hand-off target.
HANDOFF_TARGETS = tuple(name for name in SKILLS if name != "z-brainstorming")

_BAD_COMMIT = re.compile(
    r"(?im)^(co-authored-by|signed-off-by|generated-by)\b|generated with|made-with:")
_SECRET_PATH = re.compile(
    r"(?i)(^|/)\.env$|(^|/)credentials|id_rsa|\.pem$|\.key$")


# The check a task names for fast-done: the one that proves the change works
# for real. Nothing is committed until it exited 0 in the session that commits.
REAL_CHECK = ("<the command that proves the change works for real: the test "
              "command, and the app, CLI or page when the change has one>")
NOT_DONE = ("Written code is not done until that check passed in this session. "
            "One that fails or cannot run means NOT DONE: fix it, or stop and say "
            "so on the first line; never commit it or call it done.")


def _ship(when):
    """Binding ending for a FAST task that edits the repo."""
    return (
        " %s, run this handoff.py fast-done --check "
        "%s --message-file <msg> --gitlab-file <note> -- <paths this task changed>. "
        "fast-done runs the check and commits nothing when it does not pass. "
        "%s Both files are English. Show COMMIT and GITLAB in the chat. "
        "Do not push. Do not commit any other path."
        % (when, REAL_CHECK, NOT_DONE)
    )


_HOLD = (
    " Do not commit in this step. The last skill commits after its own check."
)


def fast_slice_order(devteam_py):
    """The FAST build step. The spec and the plan skill do not change the test the engine re-runs."""
    return (
        "Do not write the eight-heading spec. Do not call z-writing-plans. "
        "Do not launch a design lane. A design-only request stops after a "
        "short answer. A request that asks to build: in this same turn write "
        "dev-team/plan.md with one json fence. The fence holds "
        "request, \"profile\": \"balanced\", commands.test and "
        "commands.test_file copied from the repo. Do not write none, and do "
        "not set profile to turbo or spike: FAST is not the no-test profile. "
        "One slice for "
        "one behavior. At most 3 slices, and only when their files do not "
        "overlap. Each code slice has id, title, files with one source path "
        "and one test path, criteria as testable lines, and risk. Then run "
        "python3 %s start dev-team/plan.md and follow the printed "
        "LAUNCH and WATCH. Tests stay first, and the engine re-runs them. "
        "Do not re-run open."
        % devteam_py
    )


# One sentence, printed at the end of every FAST brainstorming NEXT line.
# "Do not ask" left an open design choice with no owner, so the skill body's
# classify-ask-approve flow claimed it and the run stopped for a design
# approval. FAST names the owner: the model, on what it read.
FAST_DECIDES = (
    "FAST decides, nobody is asked: a wish is a request to build, and a design "
    "choice the request leaves open is yours. Weigh the options on what you "
    "read, take the best one, and say the pick and its assumptions in one line "
    "each. A money, auth or legal risk takes the safest option that still "
    "delivers, named in the final report. On the default branch, cut a working "
    "branch first: fast-done commits there and never pushes.")


def _fast_upgrade(devteam):
    """The way out of a too-small pace: the PACE fast route, in the same turn."""
    return ("Only a change that outgrows this pace, or a wish instead of a "
            "named edit, leaves it: that is neither a stop nor a misroute. "
            "Take the PACE fast route in this same turn; it ends the same way "
            "at fast-done. " + fast_slice_order(devteam))


MAX_CHAIN = 3

FEATURE_RE = re.compile(r"\b(add|build|implement|create|design)\b")
FIX_RE = re.compile(r"\b(fix|implement|patch|sua loi|sua)\b")
FROM_RE = re.compile(r"(?m)^[ \t>*-]*From:\s*([a-z0-9,.-]+)\s*$", re.I)

# A short request must not enter the lane chain. Heavy words stay on the full
# pipeline. Model ids and thoughtLevel are not a speed dial; this classifier is.
HEAVY_RE = re.compile(
    r"architect|migrat|redesign|rewrite|greenfield|from scratch|"
    r"new (?:system|service|project|subsystem|app)|"
    r"\bauth(?:entication|orization)?\b|\blogin\b|\bpayment\b|\bbilling\b|"
    r"\bconcurren|across the (?:repo|codebase)|whole (?:repo|codebase)|"
    r"every module|kien truc|chuyen doi|he thong moi|toan bo",
    re.I)
PATH_RE = re.compile(
    r"(?:^|[\s'\"`(])((?:[\w.-]+/)+[\w.-]+\.[A-Za-z0-9]{1,6}|"
    r"[\w.-]+\.(?:py|ts|tsx|js|jsx|go|rs|rb|java|kt|swift|sh|css|html|vue|sql|"
    r"json|yml|yaml|toml))")
README_RE = re.compile(r"\breadme(?:\.md)?\b", re.I)

# Order is priority. The first match wins. Feature words suppress the two
# skills a feature request mentions only in passing (docs, commit message).
ROUTE_RULES = (
    ("z-idea-to-spec", re.compile(
        r"\b(is (?:it|this)(?: \w+){0,4} viable|business model|make money|product idea|y tuong san pham)\b")),
    ("z-systematic-debugging", re.compile(
        r"\b(traceback|stack ?trace|stacktrace|failing tests?|tests? fails?|flaky|regression|bugs?|bi loi)\b")),
    ("z-requirements-code-audit", re.compile(
        r"\b(match the spec|match this spec|requirements traceability|gaps between spec|doi chieu spec)\b")),
    ("z-doc-generator", re.compile(
        r"\b(write|update|draft) (the |a )?(readme|api reference|api docs|user guide|onboarding guide)\b"
        r"|\b(document (this|the) (repo|code|codebase|project)|write docs)\b")),
    ("z-find-skills", re.compile(
        r"\b(?:find|install|add|them|tim) (?:a |the |mot )?skills?\b"
        r"|\bskill (?:cho|for) \w+")),
    ("z-ui-frontend-design", re.compile(
        r"\b(?:ui|visual|frontend) design\b|\bmake the ui\b|\bui look\b"
        r"|\bthiet ke giao dien\b|\bgiao dien\b")),
    ("z-ui-ux-pro-max", re.compile(
        r"\bdesign systems?\b|\bux (?:audit|guidelines?|review)\b|\bui ux\b"
        r"|\btypography\b|\bfont pairings?\b|\bcolor palettes?\b"
        r"|\bresponsive layout\b|\baccessib\w+\b|he thong thiet ke")),
    ("z-game-dev-router", re.compile(
        r"\b(?:make|build|create|lam|choi) (?:a |an |mot )?(?:[\w-]+ )?games?\b"
        r"|\bgames? dev(?:elopment)?\b|\bplatformer\b|\bshader\b|\bsprite\b"
        r"|\bgameplay\b|\bnpc\b")),
    ("z-video-shotcraft", re.compile(
        r"\bpromo video\b|\bproduct (?:promo|video)\b|\bremotion\b"
        r"|\bshot recipe\b|\binto a video\b")),
    ("z-viral-video-studio", re.compile(
        r"\btiktok\b|\byoutube shorts?\b|\bviral video\b|\bvideo script\b"
        r"|\bthumbnail\b")),
    ("z-git-diff-summary", re.compile(
        r"\b(commit message|pr message|pull request message|what did this branch|"
        r"summarize (the |this )?branch|tom tat thay doi|so sanh voi main)\b")),
    ("z-writing-plans", re.compile(
        r"\b(write the (implementation )?plan|approved design|design is approved|thiet ke da duyet|viet plan)\b")),
    ("z-dev-team", re.compile(
        r"\b(implement the (approved )?plan|plan is approved|just implement)\b")),
)
SUPPRESS_IF_FEATURE = {"z-doc-generator", "z-git-diff-summary"}

BECAUSE = {
    "z-idea-to-spec": "the request is a product idea or a viability question",
    "z-systematic-debugging": "the request is a bug, failing test, or unexpected behavior",
    "z-requirements-code-audit": "the request asks whether the code matches a spec",
    "z-doc-generator": "the request asks for documentation of existing code",
    "z-find-skills": "the request asks to find or install a skill",
    "z-ui-frontend-design": "the request is a UI or visual design change",
    "z-ui-ux-pro-max": "the request is UI/UX system work: design systems, typography, accessibility, or ux review",
    "z-game-dev-router": "the request is game development work",
    "z-video-shotcraft": "the request is a product promo video",
    "z-viral-video-studio": "the request is a viral short video",
    "z-git-diff-summary": "the request asks for a branch summary or a commit message",
    "z-writing-plans": "an approved design needs an implementation plan",
    "z-dev-team": "an approved plan needs implementation",
    "z-brainstorming": "the request is a feature or design change and no plan is approved yet",
}

# A feature request ("add X") is design work. These skills do not own it.
FEATURE_BOUNCE = {
    "z-doc-generator",
    "z-git-diff-summary",
    "z-requirements-code-audit",
    "z-systematic-debugging",
}

EXITS = {
    "z-idea-to-spec": (
        ("spec-ready", "z-brainstorming", "the spec is approved and the build shape is not settled"),
        ("plan", "z-writing-plans", "the user wants an implementation plan from the spec"),
        ("implement", "z-dev-team", "the user wants the approved spec built"),
    ),
    "z-brainstorming": (
        ("architectural-approved", "z-writing-plans", "the architectural design was approved"),
        ("bounded-large", "z-dev-team", "the approved change needs more than 3 files or parallel slices"),
        ("commit-message", "z-git-diff-summary", "the user wants a commit or PR message"),
        ("find-skill", "z-find-skills", "the user wants to find or install a sibling skill"),
        ("ui-design", "z-ui-frontend-design", "the request is a UI or visual design pass"),
        ("ui-ux", "z-ui-ux-pro-max", "the request is UI/UX system work"),
        ("game-dev", "z-game-dev-router", "the request is game development work"),
        ("product-video", "z-video-shotcraft", "the request is a product promo video"),
        ("viral-video", "z-viral-video-studio", "the request is a viral short video"),
    ),
    "z-writing-plans": (
        ("plan-ready", "z-dev-team", "the plan is assembled and the user wants it implemented"),
        ("design-missing", "z-brainstorming", "there is no approved design to plan from"),
        ("bug", "z-systematic-debugging", "the request is a failure, not a plan"),
    ),
    "z-dev-team": (
        ("root-cause", "z-systematic-debugging", "the cause is not obvious"),
        ("needs-plan", "z-writing-plans", "the work needs a written plan before slices"),
        ("needs-design", "z-brainstorming", "the approach is not settled"),
        ("audit", "z-requirements-code-audit", "the user wants the result checked against a spec"),
        ("docs", "z-doc-generator", "the user wants docs for the code that now exists"),
        ("commit-message", "z-git-diff-summary", "the user wants a commit or PR message"),
    ),
    "z-systematic-debugging": (
        ("fix-large", "z-dev-team", "the root cause is known and the fix is multi-file work"),
        ("fix-needs-plan", "z-writing-plans", "the fix needs a plan before code"),
        ("design", "z-brainstorming", "the symptom is a design choice, not a defect"),
    ),
    "z-requirements-code-audit": (
        ("fix-gaps", "z-writing-plans", "the gaps need a plan before implementation"),
        ("implement-gaps", "z-dev-team", "the user asked to implement the fix plan"),
        ("bug", "z-systematic-debugging", "a requirement fails because of a defect"),
    ),
    "z-doc-generator": (
        ("commit-message", "z-git-diff-summary", "the user wants a commit message for the docs"),
        ("code-wrong", "z-systematic-debugging", "the docs turned up a defect to investigate"),
    ),
    "z-git-diff-summary": (
        ("bug", "z-systematic-debugging", "the diff review found a regression to investigate"),
        ("implement", "z-dev-team", "the user wants the reviewed changes built or fixed"),
    ),
    "z-find-skills": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
    "z-ui-frontend-design": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
    "z-ui-ux-pro-max": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
    "z-game-dev-router": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
    "z-video-shotcraft": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
    "z-viral-video-studio": (
        ("design", "z-brainstorming", "the approach is not settled"),
        ("implement", "z-dev-team", "the design is settled and the work is implementation"),
        ("bug", "z-systematic-debugging", "the failure is a defect to root-cause"),
    ),
}

# The seven skills that may call each other and borrow each other's agents.
# z-idea-to-spec stays on route/next only.
RING = (
    "z-brainstorming",
    "z-dev-team",
    "z-doc-generator",
    "z-git-diff-summary",
    "z-requirements-code-audit",
    "z-systematic-debugging",
    "z-writing-plans",
    "z-find-skills",
    "z-ui-frontend-design",
    "z-game-dev-router",
    "z-video-shotcraft",
    "z-viral-video-studio",
    "z-ui-ux-pro-max",
)

# Direct Agent dispatch. The agent file holds the rules. prompt is the user
# message, with [BRACKETS] for the caller to fill. write "none" means no file.
# agent, owner, write, job, prompt
BORROW = (
    ("z-explorer", "z-brainstorming", "none",
     "read-only code question in one repo slice",
     "Task: [ONE LINE]. Root: [ROOT]. Today: [DATE].\n"
     "Slice: [SLICE]. Siblings cover (stay out): [SIBLINGS].\n"
     "Question: [ONE precise question]"),
    ("z-researcher", "z-brainstorming", "none",
     "cited web evidence for one question",
     "Task: [ONE LINE]. Today: [DATE].\n"
     "Our stack and versions: [STACK].\n"
     "Angle: [ANGLE]. Sibling angles (skip): [SIBLINGS].\n"
     "Question: [ONE precise question]"),
    ("z-drafter", "z-brainstorming", "none",
     "one approach draft for one lens, no repo writes",
     "Lens: [ONE LENS].\n"
     "Facts: [cited facts only].\n"
     "Question: [draft one approach for this lens]"),
    ("z-design-breaker", "z-brainstorming", "none",
     "attack one option; counterexample or NO-BREAK",
     "Option: [option text].\n"
     "Facts: [fact ids and atoms].\n"
     "Question: break this option, or reply NO-BREAK"),
    ("z-debug-worker", "z-systematic-debugging", "none",
     "one hypothesis, one command, 12-line verdict, no edits",
     "Hypothesis: [ONE].\n"
     "Command: [exact command].\n"
     "FIX: n/a"),
    ("z-investigator", "z-dev-team", "dev-team/research/",
     "read-only survey or one root-cause angle",
     "Briefing: [PATH under dev-team/research/]. Read it first.\n"
     "Question: [ONE]. Angle: [ANGLE]. Sibling angles (stay out): [SIBLINGS].\n"
     "Report: [same directory]/[slug].md"),
    ("z-spot-reviewer", "z-dev-team", "dev-team/reviews/",
     "read-only correctness and security review of a diff",
     "Briefing: [PATH under dev-team/reviews/]. Read it first.\n"
     "It names the request, acceptance criteria, file scope, git diff command, "
     "test command, and the report path in that same directory."),
    ("z-code-reviewer", "z-dev-team", "dev-team/reviews/",
     "read-only full review of a diff against acceptance criteria",
     "Briefing: [PATH under dev-team/reviews/]. Read it first.\n"
     "It names the request, acceptance criteria, file scope, git diff command, "
     "test command, and the report path in that same directory."),
    ("z-doc-writer", "z-doc-generator", "the one markdown path in the prompt",
     "one markdown file from facts inlined in the prompt",
     "ROLE: Technical writer.\n"
     "GOAL: Write [PATH] - [TITLE] for [AUDIENCE].\n"
     "FACTS: [inlined facts]. SCOPE: [paths].\n"
     "Return exactly 5 lines: title, path, tier, todos, risk."),
    ("z-doc-reviewer", "z-doc-generator", "the one target markdown file",
     "fact-check one markdown file and fix it in place",
     "ROLE: Technical fact-checker with edit rights.\n"
     "TARGET: [PATH]. FACTS: [same slice]. CODE TO CHECK AGAINST: [paths].\n"
     "Return exactly 5 lines: path, verdict, fixes, unresolved, human."),
)

# These agents need the owner skill's engine. Dispatching them raw skips
# worktrees, claim, or script-built briefs. agent, owner, job
ENGINE = (
    ("z-programmer-lite", "z-dev-team",
     "one slice in a git worktree; devteam.py claims it"),
    ("z-programmer-strong", "z-dev-team",
     "a high-risk slice in a git worktree; devteam.py claims it"),
    ("z-team-leader", "z-dev-team",
     "planning writes plan.md through the dev-team engine"),
    ("z-plan-task-writer", "z-writing-plans",
     "plan_tool.py builds the writer brief"),
    ("z-plan-task-writer-deep", "z-writing-plans",
     "plan_tool.py builds the deep writer brief"),
    ("z-plan-reviewer", "z-writing-plans",
     "plan_tool.py builds the review brief"),
    ("z-rca-investigator", "z-requirements-code-audit",
     "audit.py builds the evidence batch"),
    ("z-rca-verifier", "z-requirements-code-audit",
     "audit.py builds the verifier batch"),
)

GUARDS = (
    "GUARD cite: do not state a path, line, number, URL, version, or command result you did not see in a tool result this session. Label the rest unverified or delete it.",
    "GUARD batch: if you planned several independent tool calls and only 1 or 2 ran, re-issue the rest in one message. Do not continue one call per turn.",
    "GUARD approve: ok, sounds good, and a reply to a side question are not approval. Do not write code, a spec, or a plan the user has not explicitly approved when this skill requires approval.",
    "GUARD tests: do not edit a test, a gate, or an assertion so that wrong code passes.",
    "GUARD done: say done only when this skill's own script printed its success line. A confident summary is not evidence.",
    "GUARD flash: the session model is GLM-5.3-Flash, DeepSeek V4.1 Flash (deepseek-flash), GLM 5.3, GLM 5.4, DeepSeek V4 Pro, or Claude Sonnet 5.5. Do not switch models and never promote a lane to another model.",
    "GUARD effort: keep high or max. low and disabled invent APIs and citations. Leave DeepSeek thinking enabled.",
    "GUARD tools: when NEXT names a script or a shell command, run that command this turn. When NEXT says to write the answer, write it and do not add a tool call. Send every independent call in one message.",
    "GUARD schema: do not set response_format or JSON schema mode. A JSONL file or labeled lines the script asked for are still required.",
    "GUARD last: the HANDOFF, STAY, STOP, NEXT, and GUARD lines are binding. Do not override them with a guess.",
)


def fold_ascii(text):
    text = text.replace("\u0111", "d").replace("\u0110", "D")
    text = unicodedata.normalize("NFD", text)
    text = "".join(c for c in text if unicodedata.category(c) != "Mn")
    return text.lower()


def opening_hits(text):
    """Skill names the request clearly belongs to, highest priority first.

    Empty means the brainstorming feature path: nothing more specific matched.
    Same decisions as the historical check.py route table.
    """
    folded = fold_ascii(text)
    feature = FEATURE_RE.search(folded)
    strong_debug = re.compile(
        r"\b(traceback|stack ?trace|stacktrace|failing tests?|tests? fails?|flaky|regression|bi loi)\b")
    # "no bug" in English and in Vietnamese ("khong co bug", "khong con bug") is a
    # denial, not a report.
    denied = re.search(r"\b(?:no|khong (?:co|con))\b.{0,24}\bbugs?\b", folded)
    bug_denied = denied and not strong_debug.search(folded)
    hits = []
    for name, rx in ROUTE_RULES:
        if name in SUPPRESS_IF_FEATURE and feature:
            continue
        if name == "z-systematic-debugging" and bug_denied:
            continue
        if rx.search(folded):
            hits.append(name)
    return hits


def chain_from(text, extra):
    found = []
    for match in FROM_RE.finditer(text or ""):
        for part in match.group(1).split(","):
            name = part.strip().lower()
            if name in SKILLS and name not in found:
                found.append(name)
    for part in extra or []:
        name = part.strip().lower()
        if name in SKILLS and name not in found:
            found.append(name)
    return found


def _with_self(chain, self_name):
    if self_name in chain:
        return list(chain)
    return list(chain) + [self_name]


def decide(text, self_name, seen=None):
    """Return (action, name, because, seen_out).

    action is stay, handoff, or stop. seen_out includes self and, on a
    handoff, the target.
    """
    if self_name not in SKILLS:
        return "stop", "usage", "unknown skill", []
    chain = list(seen or [])
    owned = _with_self(chain, self_name)
    hits = opening_hits(text)
    target = hits[0] if hits else None
    because = BECAUSE.get(target, "")
    folded = fold_ascii(text or "")

    # Dev-team already owns a fix. A bare failure still belongs to debugging.
    if (self_name == "z-dev-team" and target == "z-systematic-debugging"
            and FIX_RE.search(folded)):
        target = None
        because = ""

    if target is None and self_name in FEATURE_BOUNCE and FEATURE_RE.search(folded):
        target = "z-brainstorming"
        because = BECAUSE["z-brainstorming"]

    if target is None or target == self_name:
        return "stay", self_name, "this skill owns the request", owned

    if target in owned:
        return ("stay", self_name,
                "%s is already in this chain" % target, owned)

    if len(owned) >= MAX_CHAIN:
        return "stop", "cap", "three skills already ran in this task", owned

    return "handoff", target, because, owned + [target]


def exit_target(self_name, event):
    """Return (event, target, because) or None when the event is not legal."""
    for name, target, because in EXITS.get(self_name, ()):
        if name == event:
            return name, target, because
    return None


def exits_line(self_name):
    pairs = ["%s=%s" % (event, target) for event, target, _why in EXITS.get(self_name, ())]
    return "EXITS: " + (" ".join(pairs) if pairs else "none")


def advance_block(self_name, event, seen=None, extra=""):
    """The handoff lines `next` would print, for a gate script to print on pass.

    Returning [] (unknown event, a loop, or the chain cap) means the caller
    prints nothing and the model keeps its own `next` call. `seen` defaults to
    [self_name]; a caller that knows the chain passes the skills that ran.
    """
    found = exit_target(self_name, event)
    if found is None:
        return []
    _event, target, because = found
    chain = list(seen) if seen else [self_name]
    if target == self_name or target in chain or len(chain) >= MAX_CHAIN:
        return []
    lines = emit("handoff", target, because, chain + [target], self_name)
    lines[-1] = "RESULT next action=handoff name=%s" % target
    if extra:
        lines.insert(len(lines) - 1, "NEXT-EXTRA: %s" % extra)
    return lines


def one_line(text):
    text = " ".join((text or "").split())
    text = "".join(c for c in text if 32 <= ord(c) < 127)
    return text[:160]


def borrow_row(agent):
    for row in BORROW:
        if row[0] == agent:
            return row
    return None


def engine_row(agent):
    for row in ENGINE:
        if row[0] == agent:
            return row
    return None


def _ring_handoff(self_name, target, because, seen):
    """Explicit hand-off. Returns (action, name, because, seen_out)."""
    owned = _with_self(seen, self_name)
    if target == self_name or target in owned:
        why = ("%s is already in this chain" % target) if target != self_name else (
            "you are already running %s" % self_name)
        return "stay", self_name, why, owned
    if len(owned) >= MAX_CHAIN:
        return "stop", "cap", "three skills already ran in this task", owned
    return "handoff", target, because, owned + [target]


def read_hint(name):
    # The sibling skill next to this file's own skill root comes first: that is the
    # tree the caller actually runs from (ZCode, WorkBuddy AI, or a custom data dir).
    here = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    root = os.path.dirname(here)
    # _shared/ holds this file one level above a skill folder in the source tree.
    if not os.path.isdir(os.path.join(root, name)) and os.path.isdir(os.path.join(here, name)):
        root = here
    roots = (
        os.path.join(root, name, "SKILL.md"),
        "~/.zcode/skills/%s/SKILL.md" % name,
        ".zcode/skills/%s/SKILL.md" % name,
        "~/.workbuddy-ai/skills/%s/SKILL.md" % name,
        ".workbuddy-ai/skills/%s/SKILL.md" % name,
        ".agents/skills/%s/SKILL.md" % name,
        "~/.agents/skills/%s/SKILL.md" % name,
    )
    paths = ", ".join(roots)
    return (
        "stop this skill. Read the first of these files that exists and follow it from the top: %s. "
        "Its rules replace this skill. On that skill's handoff command, stdin starts with the "
        "FROM-LINE printed below, then the user request. Show the user one line that contains $%s. "
        "Subagents do not load skills."
    ) % (paths, name)


def emit(action, name, because, seen, self_name, include_next=True):
    lines = []
    if action == "handoff":
        lines.append("HANDOFF %s" % name)
        lines.append("BECAUSE: %s" % because)
        lines.append("TELL: $%s" % name)
        if include_next:
            lines.append("NEXT: %s" % read_hint(name))
    elif action == "stop":
        lines.append("STOP cap")
        lines.append("BECAUSE: %s" % because)
        if include_next:
            lines.append("NEXT: three skills already ran. Finish in this skill. Do not load another skill.")
    else:
        lines.append("STAY %s" % name)
        lines.append("BECAUSE: %s" % because)
        if include_next:
            lines.append("NEXT: this skill owns the request. Continue its own procedure.")
    lines.append("FROM-LINE: From: %s" % ",".join(seen))
    lines.append("SEEN: %s" % ",".join(seen))
    lines.append(exits_line(self_name if action != "handoff" else name))
    lines.extend(GUARDS)
    lines.append("RESULT route action=%s name=%s" % (action, name))
    return lines


BASE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]*$")


def _skill_scripts(self_name):
    """Directory of this skill's scripts.

    The installed copy lives at <skill>/scripts/handoff.py. The canonical
    file lives in _shared/, next to the skill folders.
    """
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.basename(os.path.dirname(here)) == self_name:
        return here
    sibling = os.path.normpath(os.path.join(here, "..", self_name, "scripts"))
    if os.path.isdir(sibling):
        return sibling
    return here


def _run_local(argv, stdin="", timeout=30, cwd=None):
    try:
        proc = subprocess.run(
            argv, input=stdin, capture_output=True, text=True, timeout=timeout, cwd=cwd)
    except subprocess.TimeoutExpired as exc:
        out = exc.stdout or ""
        err = exc.stderr or ""
        if isinstance(out, bytes):
            out = out.decode("utf-8", "replace")
        if isinstance(err, bytes):
            err = err.decode("utf-8", "replace")
        return 124, out + err + "PRELUDE-TIMEOUT %ss\n" % timeout
    except OSError as exc:
        return 127, "PRELUDE-SKIP %s\n" % exc
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def _request_body(text):
    lines = []
    for line in (text or "").splitlines():
        if FROM_RE.match(line):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def pace_of(text):
    """direct: one named file. short: a small request. full: everything else.

    direct and short are the cases that were spending an hour in lanes.
    """
    body = _request_body(text)
    if not body or HEAVY_RE.search(body):
        return "full"
    # A question is not an edit. Treating it as short would start the engine.
    if body.rstrip().endswith("?"):
        return "full"
    found = []
    for path in PATH_RE.findall(body):
        if path not in found:
            found.append(path)
    if len(found) > 3:
        return "full"
    if len(found) == 1 and len(body) <= 1600:
        return "direct"
    if README_RE.search(body) and len(body) <= 600 and len(found) <= 1:
        return "direct"
    if len(body) <= 320 and len(found) <= 3:
        return "short"
    return "full"


# One named document is written on the main thread. "document this repo"
# is the full catalog; a short sentence must not silently drop the rest.
NAMED_DOC_RE = re.compile(
    r"\b(readme(?:\.md)?|overview(?:\.md)?|setup-guide(?:\.md)?|"
    r"api-reference(?:\.md)?|architecture(?:\.md)?|user-guide(?:\.md)?|"
    r"data-model(?:\.md)?|configuration(?:\.md)?|[\w.-]+\.md)\b",
    re.I)


def _doc_pace(text):
    body = _request_body(text)
    if not body or HEAVY_RE.search(body) or body.rstrip().endswith("?"):
        return "full"
    names = []
    for name in NAMED_DOC_RE.findall(body):
        key = name.lower()
        if key not in names:
            names.append(key)
    if len(names) == 1 or pace_of(text) == "direct":
        return "direct"
    return "full"


# --- mode classifier: FAST is the default; SLOW only when the user says so ----
# One classifier, shared by every prelude and by ask.py. The return is always
# "fast" or "slow": there is no ask result and no normal mode.

_FAST_PHRASE = re.compile(
    r"(\bfast[\s-]*mode\b"
    r"|\bmode\s*[:=]?\s*fast\b"
    r"|che\s*do\s*fast)")
_SLOW_PHRASE = re.compile(
    r"(\bslow[\s-]*mode\b"
    r"|\bmode\s*[:=]?\s*slow\b"
    r"|che\s*do\s*slow"
    r"|che\s*do\s+chat\s*luong"
    r"|uu\s*tien\s+chat\s*luong"
    r"|\bquality\s+mode\b)")
_FAST_CAPS = re.compile(r"(?<![A-Za-z])FAST(?![A-Za-z])")
_SLOW_CAPS = re.compile(r"(?<![A-Za-z])SLOW(?![A-Za-z])")
# A lone lowercase token is a candidate only behind an imperative or a
# correction lead-in; on its own ("make the search fast") it is a mention.
_FAST_TOKEN = re.compile(r"\bfast\b")
_SLOW_TOKEN = re.compile(r"\bslow\b")
_FLAG_FAST = re.compile(r"--fast\b|/fast\b")
_FLAG_SLOW = re.compile(r"--slow\b|/slow\b")

# A quoted, backticked or fenced span quotes a mode, it does not request one.
_MENTION_RE = re.compile(
    r"`{3}.*?`{3}"
    r"|\"[^\n]*\""
    r"|\u201c[^\u201d\n]*\u201d"
    r"|\u2018[^\u2019\n]*\u2019"
    r"|`[^`\n]*`",
    re.S)

# What may follow a BARE match before the next sentence boundary.
_BARE_TAIL = re.compile(
    r"[\s,.!?;:\"\u201d'()\[\]-]*"
    r"(?:(?:di|nhe|nha|anh|a|o|um|please|pls|go)"
    r"[\s,.!?;:\"\u201d'()\[\]-]*)*$")
# An imperative lead-in fills the whole span from the sentence start to the
# match: [polite subject] verb [che do/mode].
_IMPERATIVE = re.compile(
    r"\s*(?:(?:anh|em|hay|lam\s*on|please|pls)\s+)?"
    r"(?:dung(?:\s*lai)?|chay|bat|chon|doi\s*sang|chuyen\s*sang|"
    r"chuyen\s*qua|kich\s*hoat|set|use|run|enable|switch\s*to|"
    r"turn\s*on|go\s*with)"
    r"\s+(?:(?:che\s*do|mode)\s+)?")
# A verb that reads as a request only for the default mode: "Lam fast di" asks
# FAST, while "Lam SLOW mode ..." is as often a complaint as a request.
_FAST_ONLY_IMPERATIVE = re.compile(
    r"\s*(?:(?:anh|em|hay|lam\s*on|please|pls)\s+)?(?:lam|using)\s+"
    r"(?:(?:che\s*do|mode)\s+)?")
# A correction lead-in sits right before the match, anywhere in the sentence.
_CORRECTION = re.compile(
    r"(?:^|[\s,.!?;:])(?:but\s+actually|actually|in\s+fact|thuc\s+ra|"
    r"that\s+ra|nhung\s+ma|hay\s+la|or\s+rather|instead)\s*$")


def _refuses_mode(folded, word):
    """khong/no/without/do not within 30 characters blocks that mode."""
    return re.compile(
        r"(\b(?:khong|no|without|don't|dont|do\s+not)\b.{0,30}\b%s\b"
        r"|\bnot\s+%s\b"
        r"|\bno\s*%s\b)" % (word, word, word)).search(folded) is not None


def _to_folded(idx, offset):
    """Folded index of an original offset; idx[i] is folded char i's offset."""
    return max(0, bisect.bisect_right(idx, offset) - 1)


def _fold_with_index(text):
    """fold_ascii plus idx, where idx[i] is the original offset of folded char i.

    The index lets a caps match on the original text report its position in
    the folded text, so every shape check runs on one coordinate system.
    """
    out, idx = [], []
    for i, ch in enumerate(text):
        if ch in ("\u0110", "\u0111"):
            out.append("d")
            idx.append(i)
            continue
        for part in unicodedata.normalize("NFD", ch):
            if unicodedata.category(part) == "Mn":
                continue
            out.append(part)
            idx.append(i)
    return "".join(out).lower(), idx


def _strip_mentions(text):
    """Drop quoted, curly-quoted, backticked and fenced spans.

    A mode word inside them is something the user referred to, not a request.
    """
    return _MENTION_RE.sub(" ", text or "")


def _sentence_starts(text):
    """Offsets where a sentence begins: the start, after a newline, or after
    one of .!?;: plus optional closing quotes and spaces."""
    starts = {0}
    for i, ch in enumerate(text):
        if ch in ".!?;:\n":
            j = i + 1
            while j < len(text) and text[j] in " \t\"'\u201d\u2019)":
                j += 1
            starts.add(j)
    return starts


def _mode_candidates(folded, idx, body):
    """Every mode mention as (start, end, mode, kind) in folded coordinates.

    kind: "flag" counts anywhere, "shaped" may be BARE, "token" (a lone
    lowercase word) never is.
    """
    found = []
    for pattern, mode, kind, source in (
            (_FAST_PHRASE, "fast", "shaped", folded),
            (_SLOW_PHRASE, "slow", "shaped", folded),
            (_FAST_CAPS, "fast", "shaped", body),
            (_SLOW_CAPS, "slow", "shaped", body),
            (_FAST_TOKEN, "fast", "token", folded),
            (_SLOW_TOKEN, "slow", "token", folded),
            (_FLAG_FAST, "fast", "flag", folded),
            (_FLAG_SLOW, "slow", "flag", folded)):
        for m in pattern.finditer(source):
            if source is body:
                found.append((_to_folded(idx, m.start()),
                              _to_folded(idx, m.end() - 1) + 1, mode, kind))
            else:
                found.append((m.start(), m.end(), mode, kind))
    return found


def _is_directive(kind, mode, starts, start, end, tail_end, prefix_start, folded):
    """True for BARE, IMPERATIVE, or CORRECTION; a flag is always one."""
    if kind == "flag":
        return True
    prefix = folded[prefix_start:start]
    if (_IMPERATIVE.fullmatch(prefix) or _CORRECTION.search(prefix)
            or (mode == "fast" and _FAST_ONLY_IMPERATIVE.fullmatch(prefix))):
        return True
    return (kind == "shaped" and start in starts
            and _BARE_TAIL.fullmatch(folded[end:tail_end]))


def mode_of(text, stamped=""):
    """fast or slow. Only a directive moves the mode; a mention never does.

    A directive is the mode phrase alone in its sentence (SLOW. Fast mode),
    an imperative lead-in at the sentence start (Dung SLOW mode cho phan
    refactor, use FAST mode), or a correction lead-in right before the match
    (SLOW please, but actually FAST). --slow/--fast and /slow//fast count
    anywhere. Questions, complaints and rule statements only mention a mode,
    so they keep the stamp. A refusal blocks that mode; with a directive on
    each side the later one wins. Blank text is fast.
    """
    if not (text or "").strip():
        return "fast"
    body = _strip_mentions(text)
    folded, idx = _fold_with_index(body)
    starts = _sentence_starts(folded)
    fast_at = slow_at = -1
    for start, end, mode, kind in _mode_candidates(folded, idx, body):
        tail_end = min((pos for pos in starts if pos > start),
                       default=len(folded))
        prefix_start = max(pos for pos in starts if pos <= start)
        if not _is_directive(kind, mode, starts, start, end, tail_end,
                             prefix_start, folded):
            continue
        if mode == "fast":
            fast_at = max(fast_at, start)
        else:
            slow_at = max(slow_at, start)
    if _refuses_mode(folded, "fast"):
        fast_at = -1
    if _refuses_mode(folded, "slow"):
        slow_at = -1
    if fast_at < 0 and slow_at < 0:
        return stamped if stamped in ("fast", "slow") else "fast"
    if fast_at < 0:
        return "slow"
    if slow_at < 0:
        return "fast"
    return "slow" if slow_at > fast_at else "fast"


# --- stamps: a stored mode is session-scoped and expires ----------------------
# The prelude writes the mode it chose so follow-up messages keep it. A SLOW
# choice must never leak into another conversation: the stamp carries the
# session id and the unix time, and a reader drops a SLOW stamp that is stale
# or was written by another session, then names the drop in LAST_IGNORED_STAMP
# so the prelude can say it out loud instead of switching modes silently.

SLOW_STAMP_TTL_S = 6 * 3600
CHAIN_TTL_S = 24 * 3600
CHAIN_TTL_NO_SESSION_S = 6 * 3600
LAST_IGNORED_STAMP = ""

_SESSION_VARS = ("ZCODE_SESSION_ID", "CLAUDE_CODE_SESSION_ID", "CLAUDE_SESSION_ID")


def session_id():
    """The harness session id, or empty when the harness has none."""
    for name in _SESSION_VARS:
        value = (os.environ.get(name) or "").strip()
        if value:
            return value
    return ""


def _as_number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return None
    try:
        return float(value)
    except ValueError:
        return None


def _fresh(ts, session, ttl, now):
    """True when a stamp's time and session still bind the current run.

    A stamp without a session counts only in a harness that has none; next
    to a harness with session ids it is old format and is dropped.
    """
    seconds = _as_number(ts)
    if seconds is None:
        return False
    if now is None:
        now = time.time()
    if not 0 <= now - seconds <= ttl:
        return False
    here = session_id()
    if session:
        return session == here
    return not here


def stamped_mode(kind, ts, session, now=None):
    """fast, slow, or empty for a stored stamp.

    fast always stays fast. slow holds only while it is fresh and it was
    written for this session.
    """
    if kind == "fast":
        return "fast"
    if kind != "slow":
        return ""
    return "slow" if _fresh(ts, session or "", SLOW_STAMP_TTL_S, now) else ""


def chain_is_fresh(body, now=None):
    """True when chain.json still carries a live FAST chain for this session.

    The fast chain hands the plan on without another question; it expires
    after a day in the session that wrote it, or after six hours when no
    session ids exist. A chain without a timestamp is old format and is
    never fresh.
    """
    if not isinstance(body, dict):
        return False
    if body.get("continue") is not True or body.get("mode") != "fast":
        return False
    session = body.get("session") or ""
    ttl = CHAIN_TTL_S if session else CHAIN_TTL_NO_SESSION_S
    return _fresh(body.get("ts"), session, ttl, now)


def _age_text(ts, now):
    """Human age of a stamp past the TTL, or empty while it is fresh."""
    seconds = _as_number(ts)
    if seconds is None:
        return ""
    if now is None:
        now = time.time()
    age = now - seconds
    if age <= SLOW_STAMP_TTL_S:
        return ""
    if age < 2 * 3600:
        return "%d minutes old" % max(int(age // 60), 1)
    if age < 48 * 3600:
        return "%d hours old" % int(age // 3600)
    return "%d days old" % int(age // 86400)


def stamp_drop_note(kind, ts, session, now=None):
    """One line on why a stored stamp was dropped; empty when it was kept."""
    if kind != "slow":
        return ""
    if _fresh(ts, session or "", SLOW_STAMP_TTL_S, now):
        return ""
    why = []
    if session:
        if session != session_id():
            why.append("from another session")
    elif session_id():
        why.append("written before session tracking (old format)")
    age = _age_text(ts, now)
    if age:
        why.append(age)
    if not why:
        why.append("without a readable timestamp" if _as_number(ts) is None
                   else "with an impossible timestamp")
    return ("a SLOW stamp %s was not carried over; say SLOW mode to resume SLOW"
            % ", ".join(why))


def _note_dropped_stamp(mode):
    """Print and clear the drop reason once, so a mode never changes silently."""
    global LAST_IGNORED_STAMP
    if LAST_IGNORED_STAMP and mode != "slow":
        print("NOTE: %s" % LAST_IGNORED_STAMP)
    LAST_IGNORED_STAMP = ""


def _mode_stamp_path():
    return os.path.join(_repo_root(), ".claude", "dev-team", "mode")


def read_mode_stamp():
    """The stored mode: fast, slow, or empty.

    A dropped SLOW stamp (stale, or written by another session) is reported
    in LAST_IGNORED_STAMP.
    """
    global LAST_IGNORED_STAMP
    try:
        with open(_mode_stamp_path(), encoding="utf-8") as fh:
            parts = fh.readline().split()
    except OSError:
        return ""
    if not parts:
        return ""
    kind = parts[0]
    ts = parts[1] if len(parts) > 1 else ""
    session = parts[2] if len(parts) > 2 else ""
    mode = stamped_mode(kind, ts, session)
    if kind == "slow" and mode != "slow":
        LAST_IGNORED_STAMP = stamp_drop_note(kind, ts, session)
    return mode


# Subagent waves. ZCode wakes the conductor only when an Agent notifies, so a
# silent lane never reaches a stall check and a wide wave sits for hours.
# Width is disjoint work: a second copy of the same job does not raise
# accuracy and spends a full context. Two concurrent agents on FAST leave a
# slot for the conductor; three on SLOW is one wave of distinct oracles
# (code, web, attack), not a fourth copy. HTTP fan-out inside one process
# stays at zai_client.MAX_PARALLEL; these numbers are Agent calls only.
FAST_AGENT_CAP = 2
SLOW_AGENT_CAP = 3
# Kill clock for a lane that claimed and then went silent. The first sleep
# is WATCH_POLL_S, and it reaps only a lane that never claimed. After that
# the conductor sleeps the remaining stall in one piece. Polling every 120s
# for the whole run keeps the conductor thinking and the lane never finishes.
FAST_STALL_MIN = 20
SLOW_STALL_MIN = 45
WATCH_POLL_S = 120


def lane_policy(mode):
    """(cap, stall_minutes). Missing and fast are the default. Slow is wider by one."""
    if mode == "slow":
        return SLOW_AGENT_CAP, SLOW_STALL_MIN
    return FAST_AGENT_CAP, FAST_STALL_MIN


def watch_line(stall_min):
    """First sleep only. A working lane then gets one stall-length sleep."""
    return (
        "WATCH: sleep %d && echo LANE-WATCH. "
        "On LANE-WATCH, TaskStop only a lane that never started, then retry "
        "that one once. A lane that has started stays: start one sleep of "
        "%d minutes, not another %d second sleep. On that later LANE-WATCH, "
        "TaskStop a lane that is still silent, retry once, and finish the "
        "unit on the main thread. Do not poll every %d seconds. The next "
        "wave starts when a lane returns or is stopped, not on a poll."
        % (WATCH_POLL_S, int(stall_min), WATCH_POLL_S, WATCH_POLL_S)
    )


def lane_banner(mode):
    """Three lines. The last NEXT still wins; these say how wide and when to reap."""
    cap, stall = lane_policy(mode)
    kind = "slow" if mode == "slow" else "fast"
    if kind == "slow":
        how = ("Quality first: the oracle is the quality (attack, mutant, "
               "falsifier, cited quote, review until clean). Do not add a "
               "second copy of the same lane. A lane that never started is "
               "stopped at the poll so a dead slot does not sit out the stall. "
               "Speed is not the goal. SLOW starts only when the user asks.")
    else:
        how = ("FAST is the default. It is correct because one lane does the "
               "slice and the engine re-runs the check. A second copy of the "
               "same lane does not raise accuracy. Do not skip the check to "
               "go faster. A lane that never started is stopped at the first "
               "poll. Do not wake every 2 minutes while it is working.")
    return (
        "LANES: cap=%d stall=%dm poll=%ds mode=%s" % (cap, stall, WATCH_POLL_S, kind),
        watch_line(stall),
        "MODE-RULE: " + how,
    )


def write_mode_stamp(kind):
    """One line: the mode, the unix time, and this session's id when there is one."""
    if kind not in ("fast", "slow"):
        return
    path = _mode_stamp_path()
    session = session_id()
    line = ("%s %d %s\n" % (kind, int(time.time()), session) if session
            else "%s %d\n" % (kind, int(time.time())))
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(line)
    except OSError:
        pass


def _brainstorm_stamped():
    """Brainstorming keeps its stamp in .brainstorm/drafts/mode.json.

    The file carries mode, ts and session; a stale or foreign SLOW stamp is
    dropped and named in LAST_IGNORED_STAMP.
    """
    global LAST_IGNORED_STAMP
    path = os.path.join(_repo_root(), ".brainstorm", "drafts", "mode.json")
    try:
        with open(path, encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(body, dict):
        return ""
    kind = body.get("mode")
    if not isinstance(kind, str):
        return ""
    session = body.get("session") or ""
    mode = stamped_mode(kind, body.get("ts"), session)
    if kind == "slow" and mode != "slow":
        LAST_IGNORED_STAMP = stamp_drop_note(kind, body.get("ts"), session)
    return mode


def _line_count(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return sum(1 for _ in fh)
    except OSError:
        return 10 ** 9


def _repo_root():
    """init reads the pace file from the git toplevel, which may not be cwd."""
    try:
        proc = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            capture_output=True, text=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return os.getcwd()
    if proc.returncode != 0:
        return os.getcwd()
    root = (proc.stdout or "").strip()
    return root or os.getcwd()


def _chain_is_fast():
    """True when brainstorming's fresh chain still says continue as FAST."""
    seen = []
    for root in (_repo_root(), os.getcwd()):
        if root in seen:
            continue
        seen.append(root)
        path = os.path.join(root, ".brainstorm", "drafts", "chain.json")
        try:
            with open(path, encoding="utf-8") as fh:
                body = json.load(fh)
        except (OSError, json.JSONDecodeError):
            continue
        if chain_is_fresh(body):
            return True
    return False


def _set_pace_file(pace):
    """dev-team init reads this once. `short` and `fast` are written; anything else clears it."""
    path = os.path.join(_repo_root(), ".claude", "dev-team", "pace")
    if pace not in ("short", "fast"):
        try:
            os.remove(path)
        except OSError:
            pass
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("%s %d\n" % (pace, int(time.time())))
    except OSError:
        pass


def _line_prefix(text, prefix):
    """True when a script marker is its own line. A diff body must not count."""
    for line in (text or "").splitlines():
        if line.startswith(prefix):
            return True
    return False


def _last_next(text):
    found = ""
    for line in (text or "").splitlines():
        if line.startswith("NEXT:"):
            found = line
    return found


def _print_block(text):
    if not text:
        return
    sys.stdout.write(text)
    if not text.endswith("\n"):
        sys.stdout.write("\n")


FAIL_NEXT = (
    "NEXT: the prelude failed. See PRELUDE-RC. Do not draft, brief, or "
    "summarize from a partial prelude. Re-run open once."
)


def _ok_next(code, out, success, keep=False):
    """A failed prelude must not keep a success NEXT that was already printed.

    keep=True uses `success` even when the prelude printed its own NEXT.
    The caller prints that line last, so it wins.
    """
    if code or "brief partial:" in (out or ""):
        return code or 1, FAIL_NEXT
    if not keep:
        last = _last_next(out)
        if last:
            return 0, last + " Do not re-run open."
    return 0, success


def _sibling_scripts(scripts, skill):
    """Scripts dir of a sibling skill: <skills>/<skill>/scripts."""
    return os.path.normpath(
        os.path.join(os.path.dirname(scripts), "..", skill, "scripts"))


# --- SLOW contract: quality first, nobody is asked -----------------------------
# One sentence, printed at the end of every SLOW NEXT line the prelude returns.
SLOW_AUTO = ("SLOW decides: quality first, nobody is asked. Read the code, and research a "
             "load-bearing fact on primary sources before trusting it. Weigh the "
             "approaches, choose the best one and continue the chain without approval. "
             "z-brainstorming checks the decision in z-arena before it implements and skips "
             "its later reviewer passes when that check passed; other SLOW paths review the "
             "whole change, fix every finding, and repeat until a review is clean; a cap the "
             "engine reaches is finished on the main thread, not handed to the user. Lanes "
             "have no budget: dispatch every lane you will cite, in batches. Three stops "
             "only, one line each: a second dirty-checkout refusal after one stash, agents "
             "installed this session, an irreversible action.")

# The closing review loop, the same words in every SLOW NEXT line that builds something.
_SLOW_REVIEW = ("After the build, one reviewer pass on the whole final diff; fix every "
                "BLOCKER or MAJOR on the main thread, tests first, and run the pass again "
                "on the new delta until a review is clean, three rounds at most; name what "
                "is left in the summary. ")


def slow_next(text):
    """A SLOW NEXT line ends with SLOW_AUTO. FAST lines never pass through here."""
    return "%s %s" % (text, SLOW_AUTO)


def _slow_ship(when, check=True):
    """Binding ending for a SLOW task: the summary is filed, then the commit.

    check=False is a task that only reads (a summary, an audit report): nothing
    can be dirty, so no check and no commit notes are named.
    """
    if check:
        gates = (" --check %s, --message-file <msg> and --gitlab-file <note> "
                 "when the task changed files -- <paths this task changed>. slow-done runs "
                 "the check, files the summary under .done-slow and commits those paths with "
                 "it. %s Both note files are English. Show SUMMARY, COMMIT and GITLAB in the chat."
                 % (REAL_CHECK, NOT_DONE))
    else:
        gates = (" -- <paths this task changed>. slow-done files the summary under .done-slow "
                 "and commits nothing. Show the summary table in the chat.")
    return (
        " %s, write the summary table in Vietnamese (columns: the idea, what was done, what "
        "verified it; then a Leftovers line and a Rollback line) and run this handoff.py "
        "slow-done --summary-file <md>%s Do not push. Do not commit any other path."
        % (when, gates))


def brainstorm_mode():
    """The brainstorming stamp: fast, slow, or empty.

    mode.json wins over the repo stamp, the order the mode subcommand of
    ask.py reads them in.
    """
    kind = _brainstorm_stamped() or read_mode_stamp()
    return kind if kind in ("fast", "slow") else ""


def _arena_chain():
    """True when the SLOW chain came from a z-arena validated decision."""
    path = os.path.join(_repo_root(), ".brainstorm", "drafts", "chain.json")
    try:
        with open(path, encoding="utf-8") as fh:
            body = json.load(fh)
    except (OSError, ValueError):
        return False
    return isinstance(body, dict) and body.get("arena") is True


def _slow_fit_next(width, scripts, self_name):
    """The fitted-width SLOW row: the edit stays small, the oracle still runs."""
    decide = os.path.join(scripts, "decide.py")
    mutant = os.path.join(_sibling_scripts(scripts, "z-dev-team"), "devteam.py")
    arena = os.path.join(scripts, "arena.py")
    head = ("NEXT: PACE: slow. Width %s. Run python3 %s atoms on this request "
            "first. " % (width, decide))
    if self_name == "z-brainstorming" and width == "short":
        body = ("Read arena-slow.md once. Then python3 %s prepare --agents 4, launch python3 %s run --dir "
                ".brainstorm/drafts/arena with run_in_background: true, and when it "
                "finishes run python3 %s result. The arena champion is the decision; "
                "implement at most 3 files in this session, tests first. "
                "Do not start the chain: this line is the SLOW approval. "
                % (arena, arena, arena))
        tail = ("A load-bearing fact gets one web lane. The arena check replaces the "
                "attacker, the z-spot-reviewer pass and the later spec self-review. "
                "After the tests pass, bind each new assertion: CLAIM <assertion "
                "text> :: <file>:<line> lines on stdin to python3 %s claim --root "
                "., then run the mutant gate: python3 %s mutant --file <the test "
                "file> --cmd <the test command>. MUTANT weak: strengthen the test "
                "on the main thread and run the gate again, twice at most; a "
                "leftover is named in the summary.%s Do not re-run open."
                % (decide, mutant, _slow_ship(
                    "After that mutant gate passes, and not before")))
        return head + body + tail
    if width == "direct":
        body = ("One named file, tests first, in this session. No design lane, "
                "no plan, no dev-team. ")
    else:
        body = ("At most 3 files, in this session, tests first. One attacker: "
                "handoff.py borrow --self %s --agent z-design-breaker; its "
                "prompt shows the contract and the diff, and decide.py break "
                "re-runs its command. " % self_name)
    if self_name == "z-brainstorming":
        body += "Do not start the chain: this line is the SLOW approval. "
        reviewer = "handoff.py borrow --self z-brainstorming --agent z-spot-reviewer"
    else:
        reviewer = "one lane, briefed under dev-team/reviews/"
    tail = ("A load-bearing fact gets one web lane. "
            "After the tests pass, bind each new assertion: CLAIM <assertion "
            "text> :: <file>:<line> lines on stdin to python3 %s claim --root "
            "., then run the mutant gate: python3 %s mutant --file <the test "
            "file> --cmd <the test command>. MUTANT weak: strengthen the test "
            "on the main thread and run the gate again, twice at most; a "
            "leftover is named in the summary. Then one z-spot-reviewer pass "
            "on the diff (%s). %sDo not re-run open."
            % (decide, mutant, reviewer, _SLOW_REVIEW))
    return head + body + tail + _slow_ship("After that review is clean, and not before")


def _slow_brainstorm_next(pace, scripts):
    decide = os.path.join(scripts, "decide.py")
    arena = os.path.join(scripts, "arena.py")
    if pace in ("direct", "short"):
        return _slow_fit_next(pace, scripts, "z-brainstorming")
    return ("NEXT: PACE: slow. fast.md stays unread. Read arena-slow.md once. "
            "Round 1: one message, python3 %s atoms on this same request, plus "
            "the fact lanes: code lanes, and one web lane per load-bearing "
            "fact, at most %d agents in that message. Freeze the atoms into "
            ".brainstorm/drafts/ledger.json with decide.py atoms-check --source "
            ".brainstorm/drafts/request.txt --ledger .brainstorm/drafts/ledger.json. "
            "When the lanes return, run check.py intake on their findings and claims, decide.py add "
            "once per kept finding, and python3 %s prove --cap 8 --ledger "
            ".brainstorm/drafts/ledger.json on the load-bearing web facts. "
            "Then run python3 %s prepare --agents 6 (2-7 allowed; under 8) and "
            "launch python3 %s run --dir .brainstorm/drafts/arena with "
            "run_in_background: true: z-arena checks the decision in that "
            "parallel branch, so end the turn and do not poll. If it prints "
            "ARENA-NO-KEY, run the z-arena Agent lane with the same agents and "
            "wave=agents as arena-slow.md says. When it finishes, run python3 "
            "%s result; the champion is the decision. Run python3 %s chain "
            "--ledger .brainstorm/drafts/ledger.json --arena "
            ".brainstorm/drafts/arena-result.json: it picks the champion and "
            "prints RESULT approve yes. A Spike or a design-only request stops "
            "after its answer or its spec and takes no chain. When the request "
            "asks to build, write the design note from the champion and run "
            "check.py send --ledger .brainstorm/drafts/ledger.json --pick <the "
            "champion id> until it prints fail=0, write the spec, run check.py "
            "spec (the arena check replaces the five-lens self-review and the "
            "later extra reviewer passes), then handoff.py next --self "
            "z-brainstorming --event architectural-approved; that chain does "
            "not commit in this step. Do not re-run open."
            % (decide, SLOW_AGENT_CAP, decide, arena, arena, arena,
               os.path.join(scripts, "ask.py"))
            ) + _slow_ship("For a Spike or a design-only request, once the spec or the "
                           "answer is written")


def _prelude(args, text):
    """Run the deterministic opening. Return (rc, binding NEXT line)."""
    scripts = _skill_scripts(args.self)
    name = args.self
    chunks = []

    # The seven ring skills classify the mode before anything else. FAST keeps
    # today's branches byte-for-byte. SLOW writes the stamp, clears a stale
    # short/fast pace file, and never falls through into a FAST branch.
    mode = "fast"
    if name in RING:
        stamped = (read_mode_stamp() if name != "z-brainstorming"
                   else (_brainstorm_stamped() or read_mode_stamp()))
        mode = mode_of(text, stamped)
        _note_dropped_stamp(mode)
        write_mode_stamp(mode)
        if mode == "slow":
            _set_pace_file("slow")

    if name == "z-brainstorming":
        pace = pace_of(text)
        ctx = os.path.join(scripts, "context.sh")
        ask = os.path.join(scripts, "ask.py")
        if mode == "slow":
            # SLOW keeps the repo context block: the fact lanes need the same
            # tree, manifests and deps the FAST prelude prints.
            ctx_code = 0
            out = ""
            if os.path.isfile(ctx):
                ctx_code, out = _run_local(["sh", ctx], timeout=45)
                _print_block(out)
            else:
                _print_block("PRELUDE-SKIP context.sh missing\n")
                ctx_code = 1
            ask_code = 0
            if os.path.isfile(ask):
                # ask.py mode writes the .brainstorm/drafts/mode.json stamp.
                ask_code, mode_out = _run_local(
                    [sys.executable, ask, "mode"], stdin=text, timeout=15)
                _print_block(mode_out)
            else:
                _print_block("PRELUDE-SKIP ask.py missing\n")
                ask_code = 1
            # z-arena prepare reads these inputs; drafts are the allowed
            # pre-approval write space.
            try:
                os.makedirs(os.path.join(_repo_root(), ".brainstorm", "drafts"),
                            exist_ok=True)
                with open(os.path.join(_repo_root(), ".brainstorm", "drafts",
                                       "request.txt"), "w", encoding="utf-8") as fh:
                    fh.write(text)
                with open(os.path.join(_repo_root(), ".brainstorm", "drafts",
                                       "context.txt"), "w", encoding="utf-8") as fh:
                    fh.write(out if isinstance(out, str) else "")
            except OSError as exc:
                print("NOTE: could not save draft request/context (%s)" % exc)
            print("PACE: slow")
            if ctx_code or ask_code:
                return ctx_code or ask_code, (
                    "NEXT: context or mode did not finish. Re-run open once. "
                    "Do not launch lanes.")
            return 0, _slow_brainstorm_next(pace, scripts)
        ctx_code = 0
        if os.path.isfile(ctx):
            ctx_code, out = _run_local(["sh", ctx], timeout=45)
            chunks.append(out)
        else:
            chunks.append("PRELUDE-SKIP context.sh missing\n")
            ctx_code = 1
        ask_code = 0
        mode_out = ""
        fast_ran = False
        # A short request that stops to ask FAST, then chains plan and dev-team,
        # is the hour-long path. Skip that question unless the work is heavy.
        if pace == "full" and os.path.isfile(ask):
            ask_code, mode_out = _run_local(
                [sys.executable, ask, "mode"], stdin=text, timeout=15)
            chunks.append(mode_out)
            if (ask_code == 0 and "MODE fast" in mode_out
                    and (text or "").strip()):
                # FAST already knows its single option: the request. Picking,
                # approving and chaining inside open saves the model the
                # options write, the fast call and the approve call.
                fast_code, fast_out = _run_local(
                    [sys.executable, ask, "fast",
                     "--ledger", ".brainstorm/drafts/ledger.json",
                     "--options", ".brainstorm/drafts/options.json",
                     "--request", _request_body(text)],
                    timeout=60)
                chunks.append(fast_out)
                if fast_code == 0:
                    fast_ran = True
        elif pace == "full":
            chunks.append("PRELUDE-SKIP ask.py missing\n")
            ask_code = 1
        fast_pace = "MODE fast" in mode_out
        _print_block("".join(chunks))
        # The skill keys its lane chain on `PACE: full` (R14). A FAST run prints
        # its own label, so that chain cannot start under FAST.
        print("PACE: %s" % ("fast" if fast_pace else pace))
        if ctx_code or ask_code:
            return ctx_code or ask_code, (
                "NEXT: context or mode did not finish. Re-run open once. "
                "Do not launch lanes.")
        devteam = os.path.join(
            _sibling_scripts(scripts, "z-dev-team"), "devteam.py")
        decides = " " + FAST_DECIDES + " " + _fast_upgrade(devteam)
        if pace == "direct":
            nxt = ("NEXT: PACE direct. One obvious edit. Do not launch a lane. "
                   "Do not read fast.md. Do not write a spec. Do not call "
                   "z-writing-plans or z-dev-team. Implement the named "
                   "file, tests first, then stop. Do not re-run open."
                   ) + _ship("After the real check passes, and not before") + decides
        elif pace == "short":
            nxt = ("NEXT: PACE short. Do not launch explorer or researcher. "
                   "Do not read fast.md. Do not write a multi-task plan. "
                   "Implement in this session, tests first, at most 3 files, "
                   "then stop. Do not re-run open."
                   ) + _ship("After the real check passes, and not before") + decides
        elif fast_pace:
            print("DEVTEAM: python3 %s" % devteam)
            order = fast_slice_order(devteam)
            if fast_ran:
                nxt = ("NEXT: PACE fast. ask.py fast already ran above: the "
                       "pick, its approval and chain.json are recorded. "
                       "Do not read architectural.md or fast.md. Do not ask. "
                       "Three stops only, one line each: a second "
                       "dirty-checkout refusal after one stash, agents "
                       "installed this session, or an irreversible action. "
                       ) + FAST_DECIDES + " " + order + _HOLD
            else:
                nxt = ("NEXT: PACE fast. Do not read architectural.md or "
                       "fast.md. In this message run ask.py fast --ledger "
                       ".brainstorm/drafts/ledger.json --options "
                       ".brainstorm/drafts/options.json --request <the "
                       "request>. On DECISION pick and RESULT approve yes, "
                       ) + order + " Do not ask. " + FAST_DECIDES + _HOLD
        else:
            nxt = ("NEXT: one message: decide.py atoms on this same request, "
                   "plus the fact lanes. Do not re-run open.")
        return 0, nxt

    if name == "z-git-diff-summary":
        if args.base and not BASE_RE.match(args.base):
            print("WARN_BASE_ARG_IGNORED=%s" % args.base)
            if mode == "slow":
                # SLOW decides: the default base, said by the WARN line above.
                args.base = ""
            else:
                return 0, ("NEXT: that base is not a branch, tag, or sha. "
                           "Ask for a different base. Do not run gather.")
        gather = os.path.join(scripts, "gather.sh")
        if not os.path.isfile(gather):
            print("PRELUDE-SKIP gather.sh missing")
            return 1, FAIL_NEXT
        argv = ["bash", gather]
        if args.base:
            argv.append(args.base)
        code, out = _run_local(argv, timeout=120)
        _print_block(out)
        if code or "brief partial:" in (out or ""):
            return _ok_next(code, out, FAIL_NEXT)
        if mode == "slow":
            claims = os.path.join(scripts, "claims.py")
            how = ("Filter every behavioral sentence through python3 %s "
                   "--root . with CLAIM <quote> :: <chunk file> lines on "
                   "stdin. Delete every DROP sentence; cap 2 re-binds, then "
                   "the sentence goes. Do not re-run open." % claims
                   ) + _slow_ship("After the answer is written", check=False)
            if any(_line_prefix(out, mark) for mark in (
                    "NOT_A_REPO", "GATHER_FAILED", "NO_BASE", "NO_MERGE_BASE",
                    "EMPTY_DIFF")):
                print("PACE: slow")
                return 0, ("NEXT: PACE: slow. Say that marker in one line and "
                           "stop. Zero more tool calls. Do not re-run open.")
            if _line_prefix(out, "MODE=INLINE") or _line_prefix(out, "ONLY_NOISE"):
                print("PACE: slow")
                return 0, ("NEXT: PACE: slow, width INLINE. Write Part 1 and "
                           "Part 2 now, then " + how)
            if _line_prefix(out, "MODE=READ"):
                print("PACE: slow")
                return 0, ("NEXT: PACE: slow, width READ. One message, Read "
                           "every chunk path in parallel, then write the "
                           "answer, then " + how)
            if _line_prefix(out, "MODE=FAN_OUT"):
                print("PACE: slow")
                slow_cap, slow_stall = lane_policy("slow")
                return 0, ("NEXT: PACE: slow, width FAN_OUT. Dispatch at most "
                           "%d agents per wave. The next wave starts when a "
                           "lane returns or is stopped past stall=%dm, not on "
                           "a poll. %s Each agent returns its section plus "
                           "CLAIM <quote> :: <chunk file> lines. Do not Read "
                           "the chunks yourself. Filter every CLAIM through "
                           "python3 %s --root .; a chunk with zero surviving "
                           "claims is re-dispatched once, then that chunk is "
                           "UNVERIFIED, not a guess. Do not re-run open."
                           % (slow_cap, slow_stall, watch_line(slow_stall), claims)
                           ) + _slow_ship("After the answer is written", check=False)
            return _ok_next(code, out, (
                "NEXT: PACE: slow. Act on the marker in the prelude "
                "(NOT_A_REPO, EMPTY_DIFF, NO_BASE, MODE=INLINE, MODE=READ, "
                "MODE=FAN_OUT), then " + how))
        if any(_line_prefix(out, mark) for mark in (
                "NOT_A_REPO", "GATHER_FAILED", "NO_BASE", "NO_MERGE_BASE",
                "EMPTY_DIFF")):
            print("PACE: direct")
            return 0, ("NEXT: PACE direct. Say that marker in one line and "
                       "stop. Zero more tool calls. Do not re-run open.")
        if _line_prefix(out, "MODE=INLINE") or _line_prefix(out, "ONLY_NOISE"):
            print("PACE: direct")
            return 0, ("NEXT: PACE direct. Write Part 1 and Part 2 now. "
                       "Zero more tool calls. Do not re-run open.")
        if _line_prefix(out, "MODE=READ"):
            print("PACE: short")
            return 0, ("NEXT: PACE short. One message, Read every chunk path "
                       "in parallel, then write the answer. No subagents. "
                       "Do not re-run open.")
        if _line_prefix(out, "MODE=FAN_OUT"):
            print("PACE: full")
            fast_cap, fast_stall = lane_policy("fast")
            return 0, ("NEXT: PACE full. One message, at most %d agents. %s "
                       "Do not Read the chunks yourself. Do not re-run open."
                       % (fast_cap, watch_line(fast_stall)))
        return _ok_next(code, out, (
            "NEXT: act on the marker in the prelude "
            "(NOT_A_REPO, EMPTY_DIFF, NO_BASE, MODE=INLINE, MODE=READ, "
            "MODE=FAN_OUT). Do not re-run open."))

    if name == "z-writing-plans":
        tool = os.path.join(scripts, "plan_tool.py")
        print("TOOL: python3 %s" % tool)
        if not os.path.isfile(tool):
            print("PRELUDE-SKIP plan_tool.py missing")
            return 1, FAIL_NEXT
        if not args.spec:
            return 0, ("NEXT: re-run open --spec=<file> with the real spec path. "
                       "Do not brief until that file exists.")
        if not os.path.isfile(args.spec):
            print("spec not found: %s" % args.spec)
            if mode == "slow":
                return 2, ("NEXT: that spec path is not a file. Find the spec this "
                           "request names and re-run open --spec=<that path>. Do not ask.")
            return 2, "NEXT: that spec path is not a file. Ask for the path."
        code, out = _run_local(
            [sys.executable, tool, "brief", args.spec], timeout=180)
        _print_block(out)
        if mode == "slow":
            success = ("NEXT: PACE: slow. Write the contracts from this brief, "
                       "then one build call. Repairs are 3, read from the mode "
                       "stamp inside plan_tool.py. The wide-contract split "
                       "always runs. A task body that quotes an atom needs an "
                       "assertion-shaped token (assert, expect, CHECK, or the "
                       "atom inside a Run or Expected fence) or build prints "
                       "ERR. Nobody is asked: an open point in the spec is "
                       "settled from the code or one web lane and written into "
                       "the task. When the plan passes its check, run "
                       "handoff.py next --self z-writing-plans --event "
                       "plan-ready in that same turn and do not commit in this "
                       "step: the last skill commits after its own review. "
                       "Do not take the inline path. Do not re-run open. "
                       "If this plan file is the finished task, "
                       ) + _slow_ship("after its check passes, and not before")
            rc, nxt = _ok_next(code, out, success, keep=True)
            if rc == 0:
                print("PACE: slow")
            return rc, nxt
        fast = _chain_is_fast()
        short = fast or _line_count(args.spec) <= 80
        if fast:
            success = ("NEXT: PACE fast. Inline path: one write of the plan "
                       "including every task body, then check. One slice for "
                       "one behavior. At most 3 slices, and only when their "
                       "files do not overlap. Every extra slice is another "
                       "full agent. Do not call build. When check passes it "
                       "prints HANDOFF z-dev-team naming the start command - "
                       "follow that block in the same turn. Do not re-run open.") + _HOLD
        elif short:
            success = ("NEXT: PACE short. The spec is short. Use the inline "
                       "path: one write of the plan including every task body, "
                       "then check. Do not call build. If chain.json contains "
                       "continue true, or the user asked to implement this "
                       "plan, run handoff.py next --self z-writing-plans "
                       "--event plan-ready and follow that NEXT. "
                       "Do not re-run open. If you hand off, do not commit. "
                       "If this plan file is the finished task, "
                       ) + _ship("after check passes, and not before")
        else:
            success = ("NEXT: write the contracts from this brief. "
                       "Do not re-run open.")
        rc, nxt = _ok_next(code, out, success, keep=short)
        if rc == 0:
            print("PACE: %s" % ("fast" if fast else ("short" if short else "full")))
        return rc, nxt

    if name == "z-dev-team":
        pace = pace_of(text)
        if mode == "slow":
            print("D=%s" % scripts)
            print("PACE: slow")
            if pace in ("direct", "short"):
                return 0, _slow_fit_next(pace, scripts, "z-dev-team")
            review_tail = ("" if _arena_chain() else
                           "After devteam finish, one z-code-reviewer pass on the "
                           "final delta, briefed under dev-team/reviews/. "
                           + _SLOW_REVIEW)
            return 0, ("NEXT: PACE: slow. One engine call using that D= path. "
                       "The first call is the route-first rule (start, "
                       "brief-debug, or review-pr). Profile is strict: every "
                       "code slice is RED then GREEN with the mutant gate "
                       "before review; the conductor prints PROFILE and "
                       "MUTANT lines. Nobody is asked: answer every blocking "
                       "question and every plan assumption yourself, from the "
                       "code or one web lane, and SendMessage the answer. Do "
                       "not call next until a lane has finished. %s"
                       "Do not re-run open." % review_tail
                       ) + _slow_ship("After that review is clean, and not before")
        if mode == "fast" and pace == "full":
            # Default FAST used to fall through into RED, GREEN, and a reviewer.
            # That is two long agents per slice, which is the half-day run.
            pace = "fast"
        elif pace != "direct" and _chain_is_fast():
            pace = "fast"
        _set_pace_file(pace)
        print("D=%s" % scripts)
        print("PACE: %s" % pace)
        if pace == "direct":
            nxt = ("NEXT: PACE direct. One obvious edit in the named file. "
                   "Tests first, run that test, stop. Do not call devteam "
                   "start. Do not re-run open."
                   ) + _ship("After the real check passes, and not before")
        elif pace == "short":
            nxt = ("NEXT: PACE short. Write a one-slice plan, at most two "
                   "files, risk low, size small. Then one devteam start. "
                   "Do not launch z-team-leader. Do not re-run open."
                   ) + _ship("After devteam finish succeeds, and not before")
        elif pace == "fast":
            nxt = ("NEXT: PACE fast. One devteam start on the plan. "
                   "Do not launch z-team-leader. Do not ask. "
                   "Each code slice is one lite lane, ceiling 10 turns. "
                   "A retry stays on lite. The second miss is the main thread, "
                   "not z-programmer-strong. A high-risk slice stays on that "
                   "same lane. Do not add a reviewer and do not split RED and "
                   "GREEN. The first WATCH "
                   "is 120s and stops only a lane that never started. Then one "
                   "stall sleep, not a 2-minute poll loop. Do not re-run open."
                   ) + _ship("After devteam finish succeeds, and not before")
        else:
            nxt = ("NEXT: one engine call using that D= path. "
                   "The first call is the route-first rule "
                   "(start, brief-debug, or review-pr). "
                   "Do not call next until a lane has finished. "
                   "Do not re-run open.")
        return 0, nxt

    if name == "z-systematic-debugging":
        print("S=%s" % scripts)
        tool = os.path.join(scripts, "debug_tool.py")
        if not args.probe_cmd:
            if mode == "slow":
                print("PACE: slow")
                return 0, ("NEXT: PACE: slow. One probe call, python3 %s "
                           "probe, with --cmd or --error-file. Two "
                           "hypotheses, a control and a treatment, then "
                           "close. Diagnose from the current code only; git "
                           "history is not read. An unfamiliar error or "
                           "library behaviour gets one web lane, generic "
                           "terms only. Flaky measures use stress.sh -n 200. "
                           "close prints ROOT CAUSE only when its falsifier "
                           "command was re-run and exited non-zero. Nobody "
                           "is asked: a cap the engine reaches is finished "
                           "on the main thread. After the fix test passes, "
                           "one z-spot-reviewer pass on the fix diff "
                           "(handoff.py borrow --self z-systematic-debugging "
                           "--agent z-spot-reviewer). %sDo not re-run open."
                           % (tool, _SLOW_REVIEW)) + _slow_ship(
                               "After that review is clean, and not before")
        pace = pace_of(text)
        print("PACE: %s" % pace)
        return 0, ("NEXT: PACE %s. One probe call, python3 %s probe, "
                   "with --cmd or --error-file. Do not re-run open."
                   % (pace, tool))
        if not os.path.isfile(tool):
            print("PRELUDE-SKIP debug_tool.py missing")
            return 1, FAIL_NEXT
        code, out = _run_local(
            [sys.executable, tool, "probe", "--cmd", args.probe_cmd], timeout=600)
        _print_block(out)
        if mode == "slow":
            print("PACE: slow")
            swarm = "LANE: SWARM" in (out or "")
            return _ok_next(
                code, out,
                ("NEXT: PACE: slow. Follow the == NEXT == block. Two "
                 "hypotheses, a control and a treatment, then close%s. Flaky "
                 "measures use stress.sh -n 200. close prints ROOT CAUSE only "
                 "when its falsifier command was re-run and exited non-zero. "
                 "Nobody is asked: a cap the engine reaches is finished on the "
                 "main thread. After the fix test passes, one z-spot-reviewer "
                 "pass on the fix diff (handoff.py borrow --self "
                 "z-systematic-debugging --agent z-spot-reviewer). "
                 "%sDo not re-run open or probe."
                 % ("" if swarm else ", one experiment call", _SLOW_REVIEW))
                + _slow_ship("After that review is clean, and not before"),
                keep=True)
        if "LANE: FAST" in (out or ""):
            print("PACE: direct")
            success = ("NEXT: PACE direct. Follow the == NEXT == block. "
                       "One experiment, then close on the next wake. "
                       "Do not open a reference. Do not scan. "
                       "Do not re-run open or probe."
                       ) + _ship(
                           "After close names the root cause and the fix test passes, and not before")
        elif "LANE: SWARM" in (out or ""):
            print("PACE: full")
            success = ("NEXT: PACE full. Follow the == NEXT == block. "
                       "Do not re-run open or probe.")
        else:
            print("PACE: short")
            success = ("NEXT: PACE short. Follow the == NEXT == block. "
                       "Two hypotheses, one experiment call. "
                       "Do not re-run open or probe.")
        return _ok_next(code, out, success)

    if name == "z-requirements-code-audit":
        tool = os.path.join(scripts, "audit.py")
        print("A=python3 %s" % tool)
        if not os.path.isfile(tool):
            print("PRELUDE-SKIP audit.py missing")
            return 1, FAIL_NEXT
        if not args.spec:
            return 0, ("NEXT: re-run open --spec=<file> when the requirements "
                       "file is known. Do not brief without it.")
        if not os.path.isfile(args.spec):
            print("spec not found: %s" % args.spec)
            if mode == "slow":
                return 2, ("NEXT: that spec path is not a file. Find the spec this "
                           "request names and re-run open --spec=<that path>. Do not ask.")
            return 2, "NEXT: that spec path is not a file. Ask for the path."
        code, out = _run_local(
            [sys.executable, tool, "brief", "--spec", args.spec], timeout=180)
        _print_block(out)
        if mode == "slow":
            success = ("NEXT: PACE: slow. Write the checklist from this brief "
                       "in this turn. Then one run call. A closing MATCHED or "
                       "CONFLICT needs a quote that is a substring of the "
                       "cited lines; a second judge runs in the same fan-out "
                       "wave and the engine re-runs its counterexample "
                       "command. Nobody is asked. After the report, a request "
                       "that also asks for the fix runs handoff.py next --self "
                       "z-requirements-code-audit --event fix-gaps or "
                       "implement-gaps, and that skill ends the run. "
                       "Do not re-read the spec. Do not re-run open.") + _slow_ship(
                           "For an audit-only request, after the report is written",
                           check=False)
            rc, nxt = _ok_next(code, out, success, keep=True)
            if rc == 0:
                print("PACE: slow")
            return rc, nxt
        short = _line_count(args.spec) <= 120
        # The brief pads its label ("lane      agent"), so match the line, not one spacing.
        agent_lane = re.search(r"(?m)^lane\s+agent\b", out or "") is not None
        if short and agent_lane:
            success = ("NEXT: PACE short. Write the checklist from this brief "
                       "in this turn. Then one run call. The brief says lane "
                       "agent, so dispatch every printed batch in one message, "
                       "then status. Do not re-read the spec. Do not re-run open."
                       ) + _ship("After finalize succeeds, and not before")
        elif short:
            success = ("NEXT: PACE short. Write the checklist from this brief "
                       "in this turn. Then one run call. Do not re-read the "
                       "spec. Do not dispatch a subagent. Do not read code "
                       "until queue prints path:lines. Do not re-run open."
                       ) + _ship("After finalize succeeds, and not before")
        else:
            success = ("NEXT: write the checklist from this brief. "
                       "Do not re-run open.")
        rc, nxt = _ok_next(code, out, success, keep=short)
        if rc == 0:
            print("PACE: %s" % ("short" if short else "full"))
        return rc, nxt

    if name == "z-doc-generator":
        recon = os.path.join(scripts, "recon.sh")
        if not os.path.isfile(recon):
            print("PRELUDE-SKIP recon.sh missing")
            return 1, FAIL_NEXT
        code, out = _run_local(["bash", recon], timeout=180)
        _print_block(out)
        if mode == "slow":
            claims = os.path.join(scripts, "claims.py")
            success = ("NEXT: PACE: slow. Skip the Gate: nobody answers it. "
                       "Use the star set or the set the request already named, "
                       "say so in one line, and launch writers only after the "
                       "set is known; each writer returns its document plus "
                       "CLAIM <quote> :: <file>:<line> lines for every "
                       "behavioral sentence. Filter all CLAIM lines through "
                       "python3 %s --root . and delete every sentence whose "
                       "claim prints DROP; cap 2 re-binds, then the sentence "
                       "goes. Then one z-doc-reviewer pass per document, in "
                       "batches; the pass sees the document and the recon map, "
                       "and the engine checks its counterexample as a CLAIM. "
                       "Reviewer agents are not limited to api-reference, "
                       "data-model, and configuration. %sThen one finish bash. "
                       "Do not re-run open or recon."
                       % (claims, _SLOW_REVIEW)) + _slow_ship(
                           "After that finish bash passes, and not before")
            rc, nxt = _ok_next(code, out, success, keep=True)
            if rc == 0:
                print("PACE: slow")
            return rc, nxt
        pace = _doc_pace(text)
        if pace == "direct":
            success = ("NEXT: PACE direct. Write the one named document "
                       "yourself from this recon. No writer agent. No reviewer "
                       "agent. No Gate. Then one finish bash. "
                       "Do not re-run open or recon."
                       ) + _ship("After that finish bash passes, and not before")
        else:
            success = ("NEXT: PACE full. Do not speculate writers. Launch "
                       "writers only after the set is known. Reviewer agents "
                       "only for api-reference, data-model, and configuration. "
                       "Do not re-run open or recon.")
        rc, nxt = _ok_next(code, out, success)
        if rc == 0:
            print("PACE: %s" % pace)
        return rc, nxt

    return 0, "NEXT: this skill owns the request. Continue its own procedure."


def cmd_open(args):
    if args.self not in SKILLS:
        print("RESULT open action=stop name=usage")
        return 2
    text = sys.stdin.read()
    if not text.strip():
        print("OPEN: empty")
        print("NEXT: re-run open with the user request on stdin. "
              "An empty stdin does not route. Do not continue.")
        print("RESULT open action=stop name=empty")
        return 0
    extra = [p for p in (args.seen or "").split(",") if p]
    seen = chain_from(text, extra)
    action, name, because, seen_out = decide(text, args.self, seen)
    for line in emit(action, name, because, seen_out, args.self,
                     include_next=(action != "stay")):
        print(line)
    if action != "stay":
        print("OPEN: routed")
        print("RESULT open action=%s name=%s" % (action, name))
        return 0
    print("=== PRELUDE ===")
    rc, nxt = _prelude(args, text)
    if args.self in RING and read_mode_stamp() == "slow":
        nxt = slow_next(nxt)
    print("PRELUDE-RC %d" % rc)
    print("OPEN: stay")
    stamped = read_mode_stamp()
    for line in lane_banner(stamped if stamped in ("fast", "slow") else "fast"):
        print(line)
    print(nxt)
    print("RESULT open action=stay name=%s" % args.self)
    return 0


def cmd_route(args):
    if args.self not in SKILLS:
        print("RESULT route action=stop name=usage")
        return 2
    text = sys.stdin.read()
    extra = [p for p in (args.seen or "").split(",") if p]
    seen = chain_from(text, extra)
    action, name, because, seen_out = decide(text, args.self, seen)
    for line in emit(action, name, because, seen_out, args.self):
        print(line)
    return 0


def cmd_next(args):
    if args.self not in SKILLS:
        print("RESULT next action=stop name=usage")
        return 2
    text = sys.stdin.read()
    extra = [p for p in (args.seen or "").split(",") if p]
    seen = chain_from(text, extra)
    found = exit_target(args.self, args.event)
    if found is None:
        legal = " ".join(event for event, _target, _why in EXITS.get(args.self, ())) or "none"
        print("STAY %s" % args.self)
        print("BECAUSE: unknown event %s" % (args.event or ""))
        print("EVENTS: %s" % legal)
        print("NEXT: stay. Pick an event from EVENTS and run next again, or finish here.")
        print("FROM-LINE: From: %s" % ",".join(_with_self(seen, args.self)))
        print(exits_line(args.self))
        lines_guard = list(GUARDS)
        for line in lines_guard:
            print(line)
        print("RESULT next action=stay name=%s" % args.self)
        return 0
    _event, target, because = found
    # The event table picks the target. The chain can still refuse it.
    if target in _with_self(seen, args.self):
        action, name, because2, seen_out = (
            "stay", args.self, "%s is already in this chain" % target,
            _with_self(seen, args.self))
    elif len(_with_self(seen, args.self)) >= MAX_CHAIN:
        action, name, because2, seen_out = (
            "stop", "cap", "three skills already ran in this task",
            _with_self(seen, args.self))
    else:
        action, name, because2, seen_out = (
            "handoff", target, because, _with_self(seen, args.self) + [target])
    # Reuse the route wording, but mark the result as next.
    lines = emit(action, name, because2, seen_out, args.self)
    lines[-1] = "RESULT next action=%s name=%s" % (action, name)
    for line in lines:
        print(line)
    return 0


def _print_emit(action, name, because, seen_out, self_name, result_prefix):
    lines = emit(action, name, because, seen_out, self_name)
    lines[-1] = "RESULT %s action=%s name=%s" % (result_prefix, action, name)
    for line in lines:
        print(line)


def cmd_call(args):
    if args.self not in RING:
        print("RESULT call action=stop name=usage")
        return 2
    text = sys.stdin.read()
    extra = [p for p in (args.seen or "").split(",") if p]
    seen = chain_from(text, extra)
    if args.to not in RING:
        print("STAY %s" % args.self)
        print("BECAUSE: %s is outside the seven-skill ring" % (args.to or ""))
        print("RING: %s" % " ".join(RING))
        print("NEXT: pick a skill from RING and run call again, or finish here.")
        print("FROM-LINE: From: %s" % ",".join(_with_self(seen, args.self)))
        print(exits_line(args.self))
        for line in GUARDS:
            print(line)
        print("RESULT call action=stay name=%s" % args.self)
        return 0
    because = one_line(args.why) or "this skill needs that skill's procedure"
    action, name, because, seen_out = _ring_handoff(args.self, args.to, because, seen)
    _print_emit(action, name, because, seen_out, args.self, "call")
    return 0


def cmd_agents(_args):
    for agent, owner, write, job, _prompt in BORROW:
        print("BORROW %s owner=%s write=%s job=%s" % (agent, owner, write, job))
    for agent, owner, job in ENGINE:
        print("ENGINE %s owner=%s job=%s" % (agent, owner, job))
    print("NEXT: borrow --agent NAME prints the Agent prompt. "
          "An ENGINE row is a skill call, not an Agent call.")
    print("RESULT agents borrow=%d engine=%d" % (len(BORROW), len(ENGINE)))
    return 0


def cmd_borrow(args):
    if args.self not in RING:
        print("RESULT borrow action=stop name=usage")
        return 2
    brow = borrow_row(args.agent)
    erow = engine_row(args.agent)
    if brow is None and erow is None:
        names = " ".join([row[0] for row in BORROW] + [row[0] for row in ENGINE])
        print("STAY %s" % args.self)
        print("BECAUSE: unknown agent %s" % (args.agent or ""))
        print("AGENTS: %s" % names)
        print("NEXT: pick a name from AGENTS and run borrow again, or finish here.")
        print("RESULT borrow action=stay name=%s" % args.self)
        return 0
    owner = brow[1] if brow else erow[1]
    if owner == args.self:
        print("STAY %s" % args.self)
        print("BECAUSE: you own %s. Dispatch it with this skill's own procedure." % args.agent)
        print("NEXT: do not switch skills.")
        print("RESULT borrow action=stay name=%s" % args.self)
        return 0
    if brow:
        _agent, owner, write, job, prompt = brow
        print("AGENT %s" % _agent)
        print("OWNER %s" % owner)
        print("SUBAGENT_TYPE %s" % _agent)
        print("WRITE %s" % write)
        print("BECAUSE: %s" % job)
        print("PROMPT:")
        print(prompt)
        print("NEXT: one Agent call. subagent_type is SUBAGENT_TYPE. "
              "The user message is the PROMPT block with the brackets filled. "
              "Do not add a model parameter. Do not load the owner skill. "
              "If WRITE is not none, the caller writes only that path and names it in the prompt. "
              "Subagents do not load skills and do not borrow.")
        for line in GUARDS:
            print(line)
        print("RESULT borrow action=agent name=%s" % _agent)
        return 0
    text = sys.stdin.read()
    extra = [p for p in (args.seen or "").split(",") if p]
    seen = chain_from(text, extra)
    _agent, owner, job = erow
    action, name, because, seen_out = _ring_handoff(args.self, owner, job, seen)
    _print_emit(action, name, because, seen_out, args.self, "borrow")
    return 0


def _git(argv, cwd):
    try:
        return subprocess.run(
            ["git"] + argv, cwd=cwd, capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        return subprocess.CompletedProcess(argv, 1, "", "git timed out\n")


def _load_note(path, kind, limit):
    if not path:
        return "", "FAIL %s: missing path" % kind
    try:
        text = open(path, encoding="utf-8").read().strip()
    except OSError as exc:
        return "", "FAIL %s: %s" % (kind, exc)
    if not text:
        return "", "FAIL %s: empty" % kind
    if not text.isascii():
        return "", "FAIL %s: English ASCII only" % kind
    if _BAD_COMMIT.search(text):
        return "", "FAIL %s: trailer is not allowed" % kind
    if len(text) > limit:
        return "", "FAIL %s: longer than %d characters" % (kind, limit)
    return text + "\n", ""


def _check_message(text):
    line = text.strip().splitlines()[0]
    if len(line) < 8 or len(line) > 72:
        return "FAIL message: subject must be 8 to 72 characters"
    return ""


def _check_gitlab(text):
    body = text.strip()
    if len(body) < 40:
        return "FAIL gitlab: note is too short"
    if len(body.splitlines()) > 12:
        return "FAIL gitlab: note is longer than 12 lines"
    return ""


def _print_notes(msg, note):
    print("COMMIT:")
    sys.stdout.write(msg if msg.endswith("\n") else msg + "\n")
    print("GITLAB:")
    sys.stdout.write(note if note.endswith("\n") else note + "\n")


def _dirty_paths(root):
    """Dirty paths under their exact names: -z never quotes a name, so a
    non-ASCII file is not escaped and a rename's two paths are told apart."""
    proc = _git(["status", "--porcelain", "-z", "--untracked-files=all"], root)
    found = set()
    skip = False
    for field in (proc.stdout or "").split("\0"):
        if skip:
            skip = False       # the path a rename or a copy came from
            continue
        if len(field) < 4:
            continue
        skip = field[0] in "RC"
        found.add(field[3:])
    return found


def _safe_rel(root, raw):
    if not raw or raw.startswith("-") or os.path.isabs(raw):
        return ""
    rel = raw.replace("\\", "/").strip()
    if rel.startswith("./"):
        rel = rel[2:]
    parts = [part for part in rel.split("/") if part]
    if not parts or ".." in parts:
        return ""
    rel = "/".join(parts)
    root_real = os.path.realpath(root)
    full = os.path.realpath(os.path.join(root, rel))
    if full != root_real and not full.startswith(root_real + os.sep):
        return ""
    return rel


def _fail_note(err, name="fast-done"):
    print(err)
    print("NEXT: fix that file and run %s again. Do not push." % name)
    return 2


def _ignored_new(root, rel):
    """True when git ignores rel and no commit tracks it."""
    ignored = _git(["check-ignore", "-q", "--", rel], root)
    tracked = _git(["ls-files", "--error-unmatch", "--", rel], root)
    return ignored.returncode == 0 and tracked.returncode != 0


def _check_gate(args, root, name, left):
    """0 once the check passed, 2 when none was named, 1 when it did not pass.

    The check runs from the repo root with a 1800 second limit. `left` says what
    a failed check left behind, in the NEXT line.
    """
    if not (args.check or "").strip():
        print("FAIL check - files changed and no --check was given")
        print("NEXT: pass --check %s and run %s again. Do not push." % (REAL_CHECK, name))
        return 2
    code, out = _run_local(["sh", "-c", args.check], timeout=1800, cwd=root)
    if code:
        print("FAIL check - exit %s%s" % (
            code, " (timed out after 1800 seconds)" if code == 124 else ""))
        for line in out.splitlines()[-31:]:
            if not line.startswith("PRELUDE-TIMEOUT"):
                print("  " + line)
        print("NEXT: fix every failure and run %s again. %s Do not push." % (name, left))
        return 1
    return 0


def cmd_fast_done(args, name="fast-done", rides=None, show="COMMIT and GITLAB"):
    """Commit only the paths this task still has dirty. Never push.

    fast-done itself stages nothing until --check exits 0. slow-done reuses this
    with its own check already run: `name` labels the output, `rides` is one new
    file that joins the commit when there is one.
    """
    label = name.upper()
    msg, err = _load_note(args.message_file, "message", 2000)
    if err:
        return _fail_note(err, name)
    err = _check_message(msg)
    if err:
        return _fail_note(err, name)
    note, err = _load_note(args.gitlab_file, "gitlab", 800)
    if err:
        return _fail_note(err, name)
    err = _check_gitlab(note)
    if err:
        return _fail_note(err, name)
    top = _git(["rev-parse", "--show-toplevel"], os.getcwd())
    if top.returncode != 0:
        print("FAIL %s: not a git repository" % name)
        _print_notes(msg, note)
        print("NEXT: Show %s in the chat. Do not push." % show)
        return 2
    root = (top.stdout or "").strip()
    raw_paths = [item for item in (args.paths or []) if item != "--"]
    if not raw_paths:
        print("%s clean" % label)
        _print_notes(msg, note)
        print("NEXT: Nothing to commit. Show %s in the chat. "
              "Do not commit unrelated files. Do not push." % show)
        return 0
    dirty = _dirty_paths(root)
    commit_paths = []
    already = []
    for raw in raw_paths:
        rel = _safe_rel(root, raw)
        if not rel:
            print("FAIL path: %s" % raw)
            print("NEXT: pass paths relative to the repo. Do not push.")
            return 2
        if _SECRET_PATH.search("/" + rel):
            print("FAIL secret: %s" % rel)
            print("NEXT: remove that path and run %s again. Do not push." % name)
            return 2
        if rel in dirty:
            if _ignored_new(root, rel):
                print("SKIP ignored %s" % rel)
                continue
            commit_paths.append(rel)
            continue
        known = _git(["ls-files", "--error-unmatch", "--", rel], root)
        if known.returncode != 0 and not os.path.exists(os.path.join(root, rel)):
            print("FAIL path: %s is not in this repo" % rel)
            print("NEXT: name only files this task changed. Do not push.")
            return 2
        already.append(rel)
    if not commit_paths:
        print("%s already-committed" % label)
        if already:
            print("ALREADY %s" % " ".join(already))
        _print_notes(msg, note)
        print("NEXT: No new commit. Show %s in the chat. "
              "Do not push. Do not amend." % show)
        return 0
    if name == "fast-done":
        # slow-done ran its own check before it filed anything.
        gate = _check_gate(args, root, name, "Nothing was committed.")
        if gate:
            return gate
    if rides:
        if _ignored_new(root, rides):
            print("SKIP ignored %s" % rides)
        else:
            commit_paths.insert(0, rides)
    added = _git(["add", "--"] + commit_paths, root)
    if added.returncode != 0:
        print("FAIL git add")
        sys.stderr.write(added.stderr or "")
        print("NEXT: fix the git error and run %s again. Do not push." % name)
        return 1
    committed = _git(
        ["commit", "-F", os.path.abspath(args.message_file), "--"] + commit_paths,
        root)
    if committed.returncode != 0:
        print("FAIL git commit")
        sys.stderr.write(committed.stderr or "")
        print("NEXT: the commit did not happen. Fix the git error. "
              "Do not push. Do not amend.")
        return 1
    sha = _git(["rev-parse", "--short", "HEAD"], root)
    print("%s committed %s" % (label, (sha.stdout or "").strip()))
    if already:
        print("ALREADY %s" % " ".join(already))
    _print_notes(msg, note)
    print("NEXT: Show %s in the chat, each in its own fence. "
          "Do not push. Do not amend." % show)
    return 0


_SUMMARY_LABELS = ("Leftovers:", "Rollback:")


def _summary_problems(text):
    """What a SLOW summary lacks: one table with a data row, both labels.

    The summary is Vietnamese, so UTF-8 (checked when the file is read)
    replaces the old ASCII gate.
    """
    problems = []
    rows = []
    for line in text.splitlines():
        if line.lstrip().startswith("|"):
            rows.append(line)
        elif rows:
            break
    if len(rows) < 3 or not re.fullmatch(r"\|?[\s:|-]*-{3,}[\s:|-]*\|?", rows[1].strip()):
        problems.append("no markdown table with a header, a separator and one data row")
    for label in _SUMMARY_LABELS:
        if not re.search(r"(?m)^[ \t]*(?:[-*][ \t]*)?%s[ \t]*\S" % re.escape(label), text):
            problems.append("no '%s' line with text after it" % label)
    return problems


def _summary_dest(root, text):
    """<root>/.done-slow/<date>-<time>-<slug>.md; -2, -3 on a name collision."""
    title = next((line.lstrip("#").strip() for line in text.splitlines()
                  if line.startswith("#")), "summary")
    # Vietnamese titles keep readable slugs: drop the tone marks, đ stays a d.
    plain = unicodedata.normalize("NFD", title.lower())
    plain = "".join(ch for ch in plain if not unicodedata.combining(ch))
    slug = re.sub(r"[^a-z0-9]+", "-", plain.replace("\u0111", "d"))
    slug = slug.strip("-")[:48].rstrip("-")
    base = os.path.join(root, ".done-slow",
                        "%s-%s" % (time.strftime("%Y-%m-%d-%H%M"), slug or "summary"))
    dest, count = base + ".md", 1
    while os.path.exists(dest):
        count += 1
        dest = "%s-%d.md" % (base, count)
    return dest


def _dirty_named(root, raw_paths):
    """(dirty paths the named cover, named paths that are clean, an unusable one, why).

    A named path covers itself and, as a folder, every dirty file under it. A
    named path with nothing dirty under it is clean when it is tracked or on
    disk: code the engine already committed. `why` is "unsafe" for a path
    that leaves the repo, "missing" for one that is neither tracked nor on disk.
    """
    dirty = _dirty_paths(root)
    found, clean = [], []
    for raw in raw_paths:
        rel = _safe_rel(root, raw)
        if not rel:
            return [], [], raw, "unsafe"
        hits = [path for path in dirty
                if path == rel or path.startswith(rel + "/")]
        if hits:
            found.extend(hits)
            continue
        known = _git(["ls-files", "--error-unmatch", "--", rel], root)
        if known.returncode != 0 and not os.path.exists(os.path.join(root, rel)):
            return [], [], raw, "missing"
        clean.append(rel)
    return sorted(set(found)), clean, None, ""


def _note_problem(args):
    """The first problem with the two note files, or '' when both may commit."""
    msg, err = _load_note(args.message_file, "message", 2000)
    if not err:
        err = _check_message(msg)
    if not err:
        note, err = _load_note(args.gitlab_file, "gitlab", 800)
        if not err:
            err = _check_gitlab(note)
    return err


def _summary_rel(root, summary_file):
    """The summary's path from the repo root, or '' when it sits outside the repo.

    Both sides are real paths: git names the toplevel without a symlink, and
    the caller's path may still carry one.
    """
    rel = os.path.relpath(os.path.realpath(summary_file),
                          os.path.realpath(root)).replace(os.sep, "/")
    return "" if rel == ".." or rel.startswith("../") else rel


def _fail_path(bad, why):
    """FAIL path or FAIL secret for slow-done, each with the repair it needs."""
    print(("FAIL secret: %s" if why == "secret" else "FAIL path: %s") % bad)
    print("NEXT: %s Do not push." % {
        "secret": "remove that path and run slow-done again.",
        "missing": "name only files this task changed.",
        }.get(why, "pass paths relative to the repo."))
    return 2


def cmd_slow_done(args):
    """The SLOW ending: run the check, file the summary under .done-slow, commit.

    Nothing is filed and nothing is committed until the summary is valid, the
    named paths may commit, the notes may commit and the check exits 0. A task
    that changed nothing leaves its summary untracked; code the engine already
    committed gets the summary as its own commit. Never pushes.
    """
    root = _repo_root()
    try:
        with open(args.summary_file, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        print("FAIL summary: cannot read it (%s)" % exc)
        print("NEXT: write the summary file as UTF-8 Vietnamese and run "
              "slow-done again. Do not push.")
        return 2
    problems = _summary_problems(text)
    if problems:
        for problem in problems:
            print("FAIL summary - %s" % problem)
        print("NEXT: fix the summary file and run slow-done again. Do not push.")
        return 2
    mine = _summary_rel(root, args.summary_file)
    filed = mine.startswith(".done-slow/")
    if mine and not filed and _git(
            ["ls-files", "--error-unmatch", "--", mine], root).returncode == 0:
        # Filing moves the summary away; over a tracked file that would delete it.
        print("FAIL summary: %s is a tracked file; write the summary to a new file" % mine)
        print("NEXT: write the summary to a new file and run slow-done again. Do not push.")
        return 2
    raw_paths = [item for item in (args.paths or []) if item != "--"]

    def named():
        """(dirty, clean) named paths. The summary itself is left out; a secret stops it."""
        changed, clean, bad, why = _dirty_named(root, raw_paths)
        if bad is not None:
            return [], [], bad, why
        changed = [path for path in changed if path != mine]
        clean = [path for path in clean if path != mine]
        for path in changed + clean:
            if _SECRET_PATH.search("/" + path):
                return [], [], path, "secret"
        return changed, clean, None, ""

    changed, clean, bad, why = named()
    if bad is not None:
        return _fail_path(bad, why)
    notes_ok = False
    if changed or clean:
        err = _note_problem(args)
        if err:
            return _fail_note(err, "slow-done")
        notes_ok = True
        if changed and not (args.check or "").strip():
            return _check_gate(args, root, "slow-done",
                               "Nothing was filed or committed.")
    if (args.check or "").strip():
        gate = _check_gate(args, root, "slow-done",
                           "Nothing was filed or committed.")
        if gate:
            return gate
        # The check may itself change the tree: name the paths once more, before
        # anything is filed.
        changed, clean, bad, why = named()
        if bad is not None:
            return _fail_path(bad, why)
        if (changed or clean) and not notes_ok:
            err = _note_problem(args)
            if err:
                return _fail_note(err, "slow-done")
    dest = os.path.join(root, mine) if filed else _summary_dest(root, text)
    try:
        os.makedirs(os.path.dirname(dest), exist_ok=True)
        if os.path.realpath(args.summary_file) != os.path.realpath(dest):
            shutil.move(args.summary_file, dest)
    except OSError as exc:
        print("FAIL summary: cannot file it under .done-slow (%s)" % exc)
        return 2
    rel = os.path.relpath(dest, root)
    print("SUMMARY %s" % rel)
    if changed:
        args.paths = ["--"] + changed
        return cmd_fast_done(args, name="slow-done", rides=rel,
                             show="SUMMARY, COMMIT and GITLAB")
    if clean:
        # The engine already committed the code (a z-dev-team run merges its
        # slices itself): the summary is the one commit left.
        args.paths = ["--"] + clean + [rel]
        return cmd_fast_done(args, name="slow-done", show="SUMMARY, COMMIT and GITLAB")
    print("SLOW-DONE clean")
    print("NEXT: Show the summary table in the chat. Nothing to commit. "
          "Do not push.")
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="handoff.py")
    sub = parser.add_subparsers(dest="cmd")
    route = sub.add_parser("route")
    route.add_argument("--self", required=True)
    route.add_argument("--seen", default="")
    nxt = sub.add_parser("next")
    nxt.add_argument("--self", required=True)
    nxt.add_argument("--event", required=True)
    nxt.add_argument("--seen", default="")
    call = sub.add_parser("call")
    call.add_argument("--self", required=True)
    call.add_argument("--to", required=True)
    call.add_argument("--why", default="")
    call.add_argument("--seen", default="")
    sub.add_parser("agents")
    borrow = sub.add_parser("borrow")
    borrow.add_argument("--self", required=True)
    borrow.add_argument("--agent", required=True)
    borrow.add_argument("--seen", default="")
    opened = sub.add_parser("open")
    opened.add_argument("--self", required=True)
    opened.add_argument("--seen", default="")
    opened.add_argument("--spec", default="")
    opened.add_argument("--cmd", dest="probe_cmd", default="")
    opened.add_argument("--base", default="")
    done = sub.add_parser("fast-done")
    done.add_argument("--message-file", required=True)
    done.add_argument("--gitlab-file", required=True)
    done.add_argument("--check", default="")
    done.add_argument("paths", nargs=argparse.REMAINDER)
    slow = sub.add_parser("slow-done")
    slow.add_argument("--summary-file", required=True)
    slow.add_argument("--check", default="")
    slow.add_argument("--message-file", default="")
    slow.add_argument("--gitlab-file", default="")
    slow.add_argument("paths", nargs=argparse.REMAINDER)
    args = parser.parse_args(argv)
    if args.cmd == "route":
        return cmd_route(args)
    if args.cmd == "open":
        return cmd_open(args)
    if args.cmd == "next":
        return cmd_next(args)
    if args.cmd == "call":
        return cmd_call(args)
    if args.cmd == "agents":
        return cmd_agents(args)
    if args.cmd == "borrow":
        return cmd_borrow(args)
    if args.cmd == "fast-done":
        return cmd_fast_done(args)
    if args.cmd == "slow-done":
        return cmd_slow_done(args)
    parser.print_help(sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
