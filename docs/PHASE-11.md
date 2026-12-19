# Phase 11 · Assistant-first Studio

**Plan approved. 11A is implemented on the branch of [PR #32](https://github.com/dkylepeppers-alt/Visual-novel-studio/pull/32) and is not merged. 11B and 11C are not started.** See the roadmap for what 11A ships and what remains. Track delivery in the [integration roadmap](INTEGRATION-PLAN.md#11-assistant-first-studio).

Deliver three implementation PRs (11A, 11B, 11C) after this plan is approved. Each PR updates the roadmap, README, START-HERE and TOOLS, bumps the offline cache and runs the README checks.

## Why

Phase 10 added the Assistant on top of an app that was laid out for manual work. The result is hard to use:

- **The Assistant is an afterthought.** It is a separate page under **More**, it works only after a disk save, and it has no provider choice of its own. It silently uses the *Manuscript analysis* text profile. The header shows raw IDs such as `nano · default model`.
- **Claude, ChatGPT and Grok are hard to find.** They exist only in **More → Settings → Provider settings → Text**, split between CLI logins (`Claude · Claude Code`) and API entries named *Anthropic API*, *OpenAI API* and *xAI API*.
- **Analysis has four overlapping paths.** *Structured analysis* is a collapsed panel with depth, gap, context, segment and response-format settings, followed by draft, preview and commit. *Analyze manuscript* writes free text into a notes box. *Suggest beats* in the storyboard planner runs its own extraction. The Assistant's Review mode is a fourth path. Each has its own draft and commit steps.
- **Navigation is scattered.** There are five main tabs, plus a **More** menu holding Queue, History, Diagnostics, Assistant, Settings and two exports. Settings and Provider settings are separate screens. Story has six sub-tabs, and each storyboard card has eight to ten buttons.

## Goals

1. Make the Assistant the main way to work. The other views show, and let the writer hand-edit, what the Assistant and the writer produce.
2. Give the Assistant its own provider and model picker, listing Claude, ChatGPT and Grok first.
3. Replace the standalone analysis pipeline with Assistant requests that return reviewable proposals.
4. Put every setting in one place and remove the **More** menu.

Keep every Phase 10 safety rule: Ask, Review and Agent; scoped reads; no implicit approval; no rendering without explicit generation intent; explicit image transfer choices; revision checks; undo; persistent queue recovery. Keep browser-only mode working for manual editing, reading and export.

## Layout

### Phone (below 900 CSS pixels)

Bottom navigation: **Assistant · Story · Assets · Storyboard · Reader**. Opening a project lands on **Assistant**. The header holds the project switcher (title menu, which also opens the Library), a Queue badge with the count of running and unresolved jobs, and a Settings button.

### Desktop (900 CSS pixels and wider)

Two columns. The workspace (Story, Assets, Storyboard, Reader tabs) is on the left. The Assistant is docked on the right at about 420 pixels and can be collapsed to a rail. The header matches the phone.

### The Assistant follows the workspace

The scope chip above the composer follows what the writer is looking at: the open chapter, the selected frames, or the open reference. Tapping it opens the existing scope picker (chapters, frames, references, Whole project, Only frames without masters). Opening the Assistant from a chapter, frame or reference keeps working as it does now.

### Assistant panel

- **Top bar:** provider and model chip (opens the picker), mode switch **Ask · Review · Agent**, conversation menu (new, switch, delete, load older).
- **Empty state:** quick actions that fill in the request: *Analyze the story*, *Plan illustrations*, *Check continuity*, *Write missing prompts*, *Generate missing references*. Each starts in the current mode and scope. None of them sends anything until **Send**.
- **Composer:** request text, an image button that shows thumbnails of masters and takes in scope (still opt-in per image and per turn), and a **Permissions** sheet for Agent fields and operations. The Phase 10 storyboard density and guidance options move into this sheet.
- **Results:** proposals render as cards with **Accept** and **Reject**, plus *Accept all eligible*. Each card links to its record, passage or frame in the workspace. Progress, Stop, usage, receipts and undo stay as they are.
- **Local tools** (*Check production*, *Find reference use*) become quick actions that need no model call.

### Workspace views

- **Story:** sub-tabs **Manuscript · Story bible · Timeline · Issues**. *Story bible* merges Overview and Chapters. The *Analysis* tab is removed (see below). Frame problems from Diagnostics show in **Issues**.
- **Assets:** unchanged tabs. Reference generation controls stay.
- **Storyboard:** each card has one primary action (**Edit**) and a **⋯** menu for Read, Takes, Move, Split, Merge and Lock. Takes history (the old **History** view) becomes a Storyboard segment next to **Editor**. **Plan illustrations** keeps the manual planner. **Suggest beats** is removed.
- **Reader:** unchanged.

### Settings

One page, reached from the header, with these sections:

1. **Connections:** cards for **Claude**, **ChatGPT**, **Grok**, **NanoGPT**, **SpicyAPI** and **Custom endpoint**. Each card shows how it is connected (*Subscription*, *API key*, *Not connected*) and offers **Test**, plus the login command or key field.
2. **Assistant and text:** the Assistant profile (the same picker as the panel) and the prompt-rewrite profile, which defaults to *Same as Assistant*.
3. **Images:** the reference and scene profiles and reference defaults.
4. **Jobs:** concurrency and retry limit.
5. **Project:** render preference, Save to disk or Save revision, production directory, disk storage, Export project, Export reading copy.
6. **Appearance:** theme. This moves out of the header.

The Queue opens from the header badge as a sheet with the current Queue content.

## Provider picker

Brand first, then how it connects:

| Brand | Subscription | API key |
| --- | --- | --- |
| Claude | Claude Code CLI (`claude`) | Anthropic API |
| ChatGPT | Codex CLI (`codex`) | OpenAI API |
| Grok | Grok CLI (`grok`) | xAI API |
| Other | — | NanoGPT, SpicyAPI, Custom endpoint |

These map onto the existing provider IDs (`claude`, `anthropic`, `chatgpt`, `openai`, `grok`, `xai`, `nano`, `spicy`, `custom_text`). No transport changes are needed. Unconnected options show **Connect…**, which opens that card in Settings. Choosing a provider loads its model list automatically, with successful results cached per settings revision. Reselecting retries a failed lookup. API selections require a model ID. Changing models preserves the draft, scope, mode and permissions, and resets image sharing. A capability line under the chip shows *Reads images* and *Tool use* before dispatch. CLI subscriptions are text-only, so the image button is disabled with that reason instead of failing at send time.

**Settings data.** Add `defaults.assistant` (a text profile). The analysis run uses the Assistant profile. On load, a settings file without `assistant` copies `analysis` into it, so existing servers keep their current model. The `analysis` field stays readable for one release and then becomes the prompt-rewrite fallback only. The revision rule (*Provider settings changed. Reopen Assistant.*) still applies.

## Analysis through the Assistant

The segmented extraction engine (`studio_analysis.py`), drafts, fingerprints and commit-to-production stay. Only the entry point and review UI change.

1. Add Assistant tools: **analyze** (scope, categories, detail) and **analysis status**. The tool starts the existing resumable run on the selected passages, reports progress in the conversation and survives reconnects like other Phase 10 runs.
2. When a run finishes, the Assistant shows the draft as proposals grouped by kind: characters, locations, wardrobe, objects, relationships, events, beats and anchors, and continuity issues. Each item shows its source evidence and links to the passage.
3. **Ask** and **Review** never commit. Accepting proposals commits only the accepted records through the existing preview-and-commit path, with the same revision checks. **Agent** commits extracted records only when the request asks for it and the writer allowed *Story records* in Permissions.
4. *Plan illustrations* runs beats extraction on the scope, then opens the existing Storyboard plan preview. The plan is applied only from there, as today.
5. Detail, missing-detail handling and custom instructions come from the request text or quick action. Context size, segment budget and response format move to **Settings → Assistant and text → Advanced**, with values detected per model where the provider reports them.

**Removed:** the Story → Analysis tab, *Analyze manuscript* free-text notes and *Suggest beats*. Existing production notes (`project.analysis`) stay in the project. They show read-only in **Story bible → Notes** when they are not empty. A saved `productionDraft` from an earlier version opens as Assistant proposals in a new conversation.

## Disk projects and browser-only mode

The Assistant needs the local server. In browser-only mode the Assistant tab shows how to start the server, and manual editing, reading and export keep working.

With the server connected, the first **Send** on a project that is not yet on disk saves it as a new disk project. The composer says so before sending. That save makes no provider request.

## Delivery

| PR | Scope |
| --- | --- |
| 11A | Assistant profile and brand-first picker in the panel and in Settings, settings migration, capability line, single Settings page with Connections cards, theme moved into Settings. |
| 11B | Layout: bottom navigation with Assistant as home, desktop docked panel, header project switcher, Queue badge and sheet, More menu removed, Story sub-tabs merged, Storyboard card ⋯ menus, History and Diagnostics folded in, scope chip that follows the workspace, quick actions, auto disk save on first Send. |
| 11C | Analysis tools in the Assistant, proposal cards with Accept and Reject, plan handoff to the Storyboard preview, removal of the Analysis tab, Analyze manuscript and Suggest beats, legacy draft and notes handling. |

## Acceptance criteria

- [ ] 11A: an existing settings file loads with its analysis model copied to the Assistant. Each of the nine text providers can be selected from the panel. Unconnected brands open their Connections card. CLI profiles disable image inspection with a visible reason. Changing the profile mid-conversation still requires reopening, as in Phase 10.
- [ ] 11B: every former **More** destination is reachable in at most two taps. Mobile widths 320, 360, 390 and 412 and desktop have no horizontal scroll. The Assistant panel scope follows chapter, frame and reference navigation. Auto disk save happens once, makes no provider request and is shown before Send.
- [ ] 11C: an analysis run from the Assistant produces the same records as the current engine on the synthetic fixtures. Ask and Review never commit. Partial acceptance commits only accepted records. Stale revisions are rejected. A run survives worker restart and browser reload. Legacy drafts and notes still load.
- [ ] All Phase 10 regression suites still pass, including payload inspection for scope and image transfer.
- [ ] Roadmap, README, START-HERE and TOOLS are updated with each PR. The offline cache is bumped. CI is verified on each PR and on main after merge.
