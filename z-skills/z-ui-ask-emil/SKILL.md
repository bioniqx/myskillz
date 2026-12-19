---
name: z-ui-ask-emil
description: Ask which skill or flow fits your situation. A router over the skills in this repo.
disable-model-invocation: true
---

# Ask Emil

Before stating what a skill does or recommending one, read that skill's SKILL.md: the summaries here are for orientation only. Then recommend **one** skill (or one short sequence) for the user's situation, say why in a sentence, and name the skill they'd reach for next. Don't list the whole map back at them.

A **flow** is a path through the skills. Most UI work travels one **main flow**, from idea to shipped. Some skills are **upkeep** you run on a codebase that already exists, some are **references** that sit underneath everything, and a few stand alone.

## The main flow: idea → ship

1. **Not sure what it should look or feel like?** If you don't know how good products solve it, start with **`/z-ui-research`**: it opens the best references, measures what they do, and ends in one recommendation, or a handoff prompt for another agent if you ask for one. If you know the options but can't choose, detour through **`/z-ui-prototype`**. It builds several genuinely different versions behind a live picker, then promotes the one you pick into the real code. Reach for it whenever a design question is hard to settle in words.

2. **Build it.** Pick the builder by what's moving:
   - **`/z-ui-pick-library`** first if the task needs a dependency (dropdown, dialog, toast, drawer, command menu, drag and drop, charts). Don't let the agent hand-roll a toast.
   - **`/z-ui-animate`** for one animation on the web: whether to animate at all, then tool, properties, curve, duration, interruption, exit.
   - **`/z-ui-choreograph`** when several elements move together: staggers, hero entrances, view swaps, an item leaving while siblings close the gap.
   - **`/z-ui-gestures`** when the user's finger drives it: drag, swipe, sheets, snap points, swipe-to-dismiss.
   - **`/z-ui-animate-expo`** for any of the above in React Native or Expo.
   - **`/z-ui-ask-sonner`** when the work is toasts with Sonner.

3. **Try to break it.** Before calling it done:
   - **`/z-ui-break-test`** feeds it worst-case data (long names, empty lists, huge counts, emoji, non-Latin text) behind a toggle and reports what broke.
   - **`/z-ui-review-animations`** reviews the motion in the diff against a strict bar. Default to flagging; approval is earned.
   - **`/z-ui-mobile-native`** if it runs on a phone as a web app: sticky hover, the 100vh bug, inputs that zoom, safe areas.
   - **`/z-ui-animation-performance`** if anything drops frames.
   - **`/z-ui-fix-layout-shift`** if anything jumps while the page loads or after a click: late fonts, images, data, banners, buttons that move right before you tap them. It records a before and after video of every fix.
   - **`/z-ui-interrupt`** if anything opens and closes: it interrupts every animation halfway and fixes the ones that jump, restart, or ignore clicks.

4. **Learn from the session.** **`/z-ui-learn-taste`** closes the loop. Run it at the end, in the same session, before you clear: it collects every design correction you made (including edits you made yourself) and turns each into a rule with its why, so the next agent doesn't repeat the mistake.

## Upkeep: a codebase that already exists

Not feature work. Run these when you have a spare moment, or when the app "feels off".

- **The motion needs work across the app** → **`/z-ui-improve-animations`**. Read-only: it audits every animation and writes prioritized, self-contained plans another agent (or a cheaper model) can execute.
- **It feels static** → **`/z-ui-find-animation-opportunities`**. Read-only: it proposes motion with exact values, and rejects everything that shouldn't move. Build the ones you accept with `/z-ui-animate`.
- **It feels slow or over-animated** → **`/z-ui-remove-animations`**. Edits code, but only to subtract: motion on keyboard actions, high-frequency surfaces, decoration with no purpose.

These three cover different questions. If the user isn't sure which, ask whether the problem is *bad* motion, *missing* motion, or *too much* motion.

## References underneath

Model-invoked skills the others lean on. Reach for them directly when the **knowledge**, not a process, is what's missing.

- **`/z-ui-emil-design-eng`**: the core philosophy for UI polish, component interactions, and the invisible details. The fallback when no narrower skill fits.
- **`/z-ui-apple-design`**: Apple's principles for interface design and fluid, physical motion, translated for the web.
- **`/z-ui-animation-vocabulary`**: when the problem is the **word**. "What's it called when…" turns a vague description into the exact term to prompt with.

## Standalone

- **`/z-write-swift`**: modern Swift, Swift 6 concurrency, and native iOS code. Off the web flow entirely.

## Common situations

| You say | Reach for |
| --- | --- |
| "Animate this" | `/z-ui-animate` |
| "These should come in one after another" | `/z-ui-choreograph` |
| "It doesn't follow my finger" | `/z-ui-gestures` |
| "It stutters" / "it's janky" | `/z-ui-animation-performance` |
| "Does this animation feel right?" | `/z-ui-review-animations` |
| "Make the app feel better" | `/z-ui-improve-animations` |
| "What could animate here?" | `/z-ui-find-animation-opportunities` |
| "Too much is moving" | `/z-ui-remove-animations` |
| "How do the best apps do this?" | `/z-ui-research` |
| "Give me a few options" | `/z-ui-prototype` |
| "Which library should I use?" | `/z-ui-pick-library` |
| "Works in Chrome, feels wrong on my phone" | `/z-ui-mobile-native` |
| "Try the worst case" | `/z-ui-break-test` |
| "The page jumps while it loads" / "the button moved as I clicked" | `/z-ui-fix-layout-shift` |
| "It jumps when I click quickly" | `/z-ui-interrupt` |
| "What's that bouncy thing called?" | `/z-ui-animation-vocabulary` |
| "Stop making that mistake" | `/z-ui-learn-taste` |

---

Before/after examples and docs for this skill: https://aiforui.dev/skills/ask-emil
