# Hermes Control: Thinker, Hands and Dock

A self-hosted, multi-agent research system for macOS that runs entirely on a local model, with no paid API calls. I designed and built it on top of the open-source [Hermes Agent](https://github.com/NousResearch/hermes-agent) framework from Nous Research. It's three native Mac apps and a Python coordinator.

Its main job is a **business incubator**: AI workers brainstorm ideas, research them, criticize each other's drafts over several review rounds, and produce a pitch (PDF plus Markdown) for a person to review. Nothing gets launched, bought or sent without the owner approving it.

> **Status:** personal project, built for and run on my own Mac (Apple Silicon, 16 GB+ RAM). It isn't packaged for other machines. This repo is here so people can read the code and see how it's designed.

---

## The three apps

| App | Role | What it does |
|---|---|---|
| **Thinker** (Hermes Control) | The brain | Runs research workers through a staged workflow: brainstorm → research → critique → revise → final review → pitch. Start / Pause / Continue / Safe Shutdown, live worker logs, a plan queue and settings. Has a menu-bar **STOP AI** button. |
| **Hands** | The hands | A separate app for actions in the real world: open a website, fetch a page, open an app, run a Shortcut. It refuses to run unless Thinker is paused at a checkpoint and the local model is healthy, so thinking and acting never happen at the same time. |
| **Dock** | The switchboard | A small control panel for the Hermes server: Start / Pause / Safe Shutdown, server pairing status, and a **RAM Clear** that quits selected apps to free memory for the model. Its live Dock icon draws system RAM and GPU load, so you can see at a glance how hard the local model is working. |

## Screenshots

**Thinker (Hermes Control)**: two workers in the critique stage, with checkpointed logs, the memory guard and the "Safe to close" state.

![Thinker / Hermes Control main window](docs/screenshots/thinker.png)

**Hands**: actions wait in a queue until you review and run them.

![Hermes Hands action queue](docs/screenshots/hands.png)

**Dock**: server controls and the memory tool.

![Hermes Dock control panel](docs/screenshots/dock.png)

## Architecture

```
 ┌───────────── macOS (SwiftUI / AppKit) ─────────────┐
 │  Thinker app      Hands app        Dock icon        │
 │      │  file-based IPC (snapshots + command files)  │
 └──────┼──────────────────────────────────────────────┘
        ▼
 ┌──────────── Python coordinator (backend/) ───────────┐
 │ supervisor ─ workflow ─ planner ─ review_quality      │
 │ research_policy ─ memory_policy ─ runtime_profiles    │
 │ pitch_draft ─ pitch_pdf ─ pitch_notifications         │
 └──────┬───────────────────────────────────────────────┘
        ▼  native delegation (hermes_rpc / native_delegate)
 ┌──────────── Hermes Agent (Nous Research) ────────────┐
 │ worker agents with limited toolsets (research/web)    │
 └──────┬───────────────────────────────────────────────┘
        ▼  OpenAI-compatible API on 127.0.0.1:11434
 ┌──────────── Local inference (runtime/) ──────────────┐
 │ Ollama / llama.cpp (Metal), Qwen 3.5 9B (Q4_K_M),     │
 │ 64K context, under a memory guard (runtime_guard)     │
 └───────────────────────────────────────────────────────┘
```

**Design decisions worth reading the code for:**

- **The UI and the coordinator are separate.** The Swift apps talk to the Python supervisor through files, not sockets, so you can close and reopen the UI without losing a run. Every stage writes a checkpoint, and Continue never reissues a role that already finished (`workflow.py`, `supervisor.py`).
- **Critics have to give real criticism.** Reviews must list distinct, specific objections with IDs. Revisions must reference those IDs, and the final review has to account for every one. A review that only reports status gets rejected and retried once with its draft kept (`review_quality.py`).
- **Memory safety on a 16 GB laptop.** Workers are throttled against a measured system-memory budget. Runtime profiles pick cache size, batch size and thread count from the headroom actually available. A worker that stalls or uses too much memory is stopped and left retryable instead of crashing the machine (`memory_policy.py`, `runtime_profiles.py`, `runtime/runtime_guard.py`).
- **Emergency stop.** One click on the menu-bar button kills every managed AI process tree. It checks each process's identity first, so it never kills by name guesswork (`resource_roots.py`, `EmergencyStop.swift`).
- **Research only, by default.** Research workers get a limited set of tools with a capped number of web searches per stage, and no tools that act outside the computer. Plans you drop into a folder turn into real, ordered Hermes tasks, but adding a plan never grants permission to trade or execute (`research_policy.py`, `plans.py`).
- **Approval gates.** Pitch PDFs are the "ready for review" signal. Every pitch states plainly what work is still incomplete, and nothing goes from idea to action without a person deciding (`pitch_draft.py`, `pitch_notifications.py`).

## Repo layout

```
apps/
  Sources/            SwiftUI/AppKit source for Thinker, Hands and the live Dock icon
                      (the Dock control panel lives in a separate project, not included yet)
  HandsResources/     Hands session config and its guarded launcher script
  probes/             Small Swift probes used to test the icon, worker status and freeze alerts
  icons/              Role icons (.icns)
  build_icon.swift    Generates the app icon
  release.json        Current version (1.8.33, build 53)
backend/              Python coordinator (22 modules, about 3,000 lines)
runtime/
  runtime_guard.py    Memory guard around the local model server
  control.py          Start/stop controller for the guarded runtime
  ollama/             Modelfile, guarded Ollama launcher and smoke-test probes
notifications/        Notification policy tests and the release patch tooling
scripts/              Release patching, settings-UI patching and run observers
tests/                Unit tests (92), plus live/ integration tests that need the full stack
docs/screenshots/     App screenshots
```

## Running the tests

```bash
PYTHONPATH=backend python3 -m unittest discover -s tests -p 'test_*.py'
```

The unit tests don't need a model running. A few process-accounting tests call macOS's `libproc`, so they only pass on a Mac. The tests in `tests/live/` drive a real Hermes and Ollama stack.

## Stack

Swift 5 / SwiftUI / AppKit · Python 3 · Hermes Agent (Nous Research) · Ollama and llama.cpp (Metal) · Qwen 3.5 9B · Built with help from AI coding agents. I set the design, the safety rules and the acceptance tests, and checked each release against them.

## What I learned

- Running agents on a laptop is mostly about **resource and failure management**, not prompts. A large share of the code is checkpoints, memory budgets and safe shutdown.
- An agent that only reviews **structure** will approve confident nonsense. Making critics name specific, trackable objections did more for quality than switching models.
- Keeping **thinking and acting in separate apps**, with a hard gate between them, made the system much easier to trust.
