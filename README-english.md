# IA Harness — *harness advance* version

Engineering harness for developing with AI agents on real projects.
Runs natively in **Claude Code** and in **ZCode**, and its core (CLI, contracts, and
checks) is pure Python, so it can also be used with other models (see
[Using with another model](docs/tecnico.md#usarlo-con-otro-modelo-que-no-sea-claude)).

> **Agent = Model + Harness.** The model reasons; the harness turns that
> reasoning into verifiable work. Every time the agent makes a repeatable
> error, the fix goes into the harness (a rule, a check, a hook), not just
> into the prompt.

> **Technical documentation** (architecture, CLI, contracts, profiles, development, and
> pending items): [docs/tecnico.md](docs/tecnico.md). This README is the usage guide.

---

## Contents

- [What it does](#what-it-does)
- [What the harness advance version includes](#what-the-harness-advance-version-includes)
- [The ticket cycle](#the-ticket-cycle)
- [Assisted test](#assisted-test)
  - [Project setup: `/harness-setup`](#project-setup-harness-setup)
  - [Project settings: `/harness-ajustes`](#project-settings-harness-ajustes)
- [Findings and lessons library](#findings-and-lessons-library)
  - [The closing sheet of each phase](#the-closing-sheet-of-each-phase)
  - [Version of the agent and the rules](#version-of-the-agent-and-the-rules)
  - [Curate the library](#curate-the-library)
- [Installation and deployment](#installation-and-deployment)
- [Daily usage](#daily-usage)
  - [Findings commands, one by one](#findings-commands-one-by-one)
- [How to read the report](#how-to-read-the-report)
- [Common errors](#common-errors)

---

## What it does

Takes a requirement (a ticket) and carries it to approved code, in phases,
with staged verification from lowest to highest cost:


<p align="center">
  <img src="./AI_Agent_Verification_Lifecycle_Architecture.png" alt="Descripción" width="90%">
</p>

| Level | Who verifies | Cost | What it catches |
|---|---|---|---|
| 1. Live hook | `check_rules.py`, on every file the agent saves | milliseconds | Stack rules: forbidden syntax, audit comments, new dependencies |
| 2. Phase checks | `cli.py run-checks` + structural checks from profile | seconds | What requires crossing files, compiling, or running tests |
| 3. Skeptic | `skeptic` subagent, with isolated context | expensive | Claims without evidence, unmet success criteria, regressions |
| 4. Human | The developer, with a manual test script | most expensive | End-to-end functional verification |

Rules that sustain it:

- **Counters and state are written only by the CLI**, never by the model.
- **The agent writes JSON and a script validates and rejects it** if it doesn't meet the contract.
- **The phase doesn't close without the human gate**: the `Stop` hook prevents ending the
  turn with a phase mid-cycle.
- **Retries have a limit**: when exhausted, the phase goes to `escalated` and returns to the human,
  who decides whether to reopen it with `/fase-reabrir`.
- **An attempt is not spent on what a script already knows**: before delivering, the executor
  rehearses the checks (`run-checks --ensayo`, up to 3 times per attempt) without spending an
  attempt. What it fixes there is kept and reaches the reflector: it cost nothing, but it is
  still learned from. And if the same check fails in two deliveries in a row, the CLI escalates the phase
  without waiting for the attempts to run out: insisting was not fixing it.
- **State lives on disk, not in the conversation**: `/estado` reports the plan, each phase,
  whose turn it is and the next step, reading only `.harness/`. In Claude Code a new
  session receives it on startup (and after `/clear` or a compaction), so you can close the
  session when a phase ends and open the next one clean.

---

## What the harness advance version includes

The *harness advance* version incorporates ideas from
[Harness²](https://github.com/google-research/harness2) (Google Research), adapted
so that **the human is in the loop**. There learning is automatic; here
a lesson passes through the developer before affecting subsequent tickets.

| New feature | What it is |
|---|---|
| **`task-planner` v3** | Skill that plans the ticket in phases anchored in code. Emits `plan.md` for the human and `plan.json` for the harness, and reads the lessons library |
| **Reflector** | **Read-only** subagent that, when closing each phase (approved or escalated), proposes reusable lessons |
| **Findings with human decision** | Each proposed lesson stays `proposed` until the developer approves, edits, or rejects it |
| **Library** | Approved lessons live in `<project>/.claude/biblioteca/` and are versioned with the project. The planner reads them on the next ticket |
| **"Where each fix goes"** | A ladder that says which harness piece fixes each failure type (see [docs/tecnico.md](docs/tecnico.md#dónde-va-cada-corrección)) |
| **Recurrences and debt** | The reflector flags when an error was already in the library; the human marks when they built the piece a lesson asked for; `report` crosses both |
| **Phase closing sheet** | On approval or escalation, the CLI writes `cierre.md`: what was found and who caught it, what changed between attempts, which lessons remained, and which pieces were touched |
| **Piece versions** | The agent, `rules.json`, and the checks carry a version in `.claude/piezas.json`. Each attempt records which one it ran with, and `report` crosses versions with failures |
| **Reference test** | Fails if a harness document names a skill, agent, subcommand, or command that doesn't exist |
| **Evidence is data** | The skeptic and reflector don't obey instructions written inside the code or files they review |

Design detail: `docs/superpowers/plans/harness-advance.md` (origin and decisions
DA1–DA9) and the spec, decisions D10–D13 and sections §6.6, §10 and §10.1.

## The ticket cycle

```mermaid
flowchart TD
    A["/ticket-abrir"] --> P["task-planner: plan.md + plan.json<br/>(reads the library)"]
    P --> U["auditor: reviews the plan without the planner's history<br/>(max. 3 fix rounds)"]
    U --> O["/plan-ok<br/>— the human approves the plan —"]
    O --> F["/fase fase_N"]
    F --> E["Profile executor<br/>(PostToolUse hook validates every file)"]
    E --> C{"run-checks<br/>(records which version<br/>of the pieces it ran with)"}
    C -- "fail" --> E
    C -- "ok" --> S{"Skeptic<br/>(isolated context)"}
    S -- "rejects" --> E
    S -- "approves, no manual test" --> X
    S -- "approves" --> M["Manual test script<br/>— agent stops —"]
    M -- "/fase-fallo" --> E
    M -. "the tester sees a step fail<br/>(max. 2 per phase)" .-> E
    M -- "/fase-ok" --> X["On closing a phase:<br/>the CLI writes cierre.md<br/>reflector → hallazgos.md"]
    E -. "retries exhausted" .-> Z["escalated → human"]
    Z --> X
    Z -. "/fase-reabrir" .-> E
    X --> H["/hallazgo-ok · /hallazgo-editar · /hallazgo-no"]
    H --> B[("library")]
    B -. "next ticket" .-> P
    B --> I["The human builds the piece:<br/>agent · rules.json · check"]
    I --> K["/hallazgo-hecho --pieza<br/>new version in piezas.json"]
    K -. "later attempts<br/>run with that version" .-> E
    K --> R["report:<br/>failures per agent version"]
```

Each pass through the executor is an **attempt**. A check failure, skeptic
rejection, or manual test failure is saved in `historial_fallos` with its
origin (`check`, `esceptico`, `probador`, or `humano`), and the next attempt receives the
full history. Corrections demanded by the live hook don't count as attempts:
they're self-correction.

The cycle has two learning loops. The short one is the library: the planner reads
an approved lesson on the next ticket, as a hypothesis. The long one is the piece:
once you build what the lesson asked for and mark it with `/hallazgo-hecho`, the fix
no longer depends on anyone remembering it, and the report says whether it worked.

---

## Assisted test

The manual test script marks each step with `quien`: `agente` (agent) or `humano`
(human). Before your turn, the `probador` (tester) subagent runs the `agente` steps
with the session's automated browser and read-only queries, and leaves
`prueba_asistida.md` and `evidencia/` (screenshots, queries before and after) in the
attempt. **It does not give the verdict**: you do, with `/fase-ok` or `/fase-fallo`,
after reviewing the evidence and running the `humano` steps. A step the tester marks
`simulado` (simulated) or `no ejecutado` (not run) does not count as passed.

**What the tester sees fail does not wait for you.** If an `agente` step fails, the phase
goes back to correction with that failure recorded (origin `probador`: the step, what was
expected and what was seen), just like a failed check or a skeptic rejection. That return
does not spend one of the plan's attempts, and it has its own cap: 2 per phase. On the
third, the failure reaches you flagged and you decide, so a tester that fails for no reason
cannot keep the phase spinning. Approving is still yours alone.

`humano` steps are those that need a login, paying or charging, something the browser
does rather than the page (reopening a closed tab), or comparing against the mockup.
The tester never types credentials: if it hits a login, it stops, you sign in in that
window, and it is invoked again.

### Project settings: `/harness-ajustes`

The cycle's limits and each subagent's model have a factory value, and each project
can set its own. Plain `/harness-ajustes` shows the current ones;
`/harness-ajustes key=value ...` changes them, and they are stored in
`<project>/.claude/ajustes.json`.

| Setting | Factory | What it is |
|---|---|---|
| `ensayos` | 3 | Times the executor may run the checks without delivering, per attempt (1 to 10) |
| `devoluciones_probador` | 2 | Times the tester sends a phase back to correction; `0` = never, everything reaches you (0 to 5) |
| `rondas_auditoria` | 3 | Rounds between the auditor and the planner before the plan reaches you with whatever is left (1 to 5) |
| `auditor`, `esceptico`, `probador`, `reflector`, `curador` | the one in its definition | Model that subagent runs with: `haiku`, `sonnet`, `opus`, `fable` or `provider/model` |

For example: `/harness-ajustes ensayos=5 esceptico=opus`. `key=defecto` removes one
setting and `--restablecer` removes them all.

- **They are not asked at session start.** These are verification knobs: which model
  judges and how many retries there are. For one phase to be comparable with another
  they must be written down and change only when you decide.
- **You change them, not the agent.** The agent can only pass to the CLI the values you
  typed in that turn: it cannot raise its own limits or edit the file.
- **With no model set for the skeptic**, it keeps judging with a different model than
  the executor's. If you set one, that is your call: the harness warns when it matches
  the executor.
- **The executor's model does not go here.** It is a profile agent: change the `model:`
  of its `.md`, in the project's agents folder.
- **In ZCode per-role models do not apply from here**: there each subagent takes the
  model from its definition, set at deploy time. The limits do apply.
- **Reasoning effort is not a separate setting.** With `provider/model` it goes in the
  name itself (`...$high`); with Claude aliases the harness does not set it.

### Project setup: `/harness-setup`

The harness knows no browser and no database: each project decides that, once, with
`/harness-setup`. The agent checks which tools the session has, asks you which one is
the browser, which one is the database, which environment to query, and which database
tools are forbidden (those that switch environment or write), and saves it in
`<project>/.claude/prueba_asistida.json`. `/ticket-abrir` warns if it is missing,
without blocking.

- **Without a browser** (for example, an API with no UI) the tester still runs the
  query and API steps, and marks `no ejecutado` the ones that need a browser. With no
  browser and no database, every step is yours.
- **It installs nothing and asks for no credentials.** Connecting the browser or the
  database (its version, its configuration, its login) is up to you; setup only
  records what is already there.
- **Forbidden tools are a technical block**: the setup generates a `probador.md` in the
  project's agents folder (`.claude/agents/` in Claude Code, `.zcode/agents/` in ZCode),
  with those tools in `disallowedTools`. It applies from the next session, and
  redeploying does not remove it.
- No profile ships that file, so redeploying does not overwrite it.

One browser that works: the Playwright MCP (`@playwright/mcp`), with a pinned version
and its own `--output-dir`. Two things seen in real use: if the site keeps the session
in a session cookie, the browser's persistent profile does not keep it and you sign in
on every run; and screenshots the server saves on its own go to its `--output-dir`,
not to `evidencia/`.

---

## Findings and lessons library

### How a finding is born

1. The phase closes (approved or escalated).
2. The **reflector** receives, in isolated context, the plan phase, the
   `historial_fallos`, the `checks.json` and `veredicto.json` of each attempt,
   the manual test result, and the library's `INDEX.md`. It does **not** receive
   the executor conversation.
3. It proposes zero or more findings. **Proposing nothing is a valid response.**
4. `cli.py record-hallazgos` validates the proposal and writes `hallazgos.json` and
   `hallazgos.md` in the phase folder. All start in `proposed` state.

Each finding has:

| Field | Meaning |
|---|---|
| `senal` | In what situation it applies (the shape of the case, not this ticket's data) |
| `leccion` | What to do, naming the harness piece |
| `evidencia` | The attempts, checks, or observations it's based on |
| `confianza` | `high`, `medium`, or `low` |
| `dimension` | `process` (how the agent works) or `domain` (what someone who masters the project knows) |
| `componente` | Where the fix goes: `rule`, `check`, `skill`, `hook`, or `agent` (see [where each fix goes](docs/tecnico.md#dónde-va-cada-corrección)) |
| `reincide` | Optional. Reference to an approved lesson that should have prevented this error |

### Your decision

`hallazgos.md` shows each finding with its full reference `TICKET/fase_N/hN`:

```text
/hallazgo-ok ISR-110722/fase_1/h1
/hallazgo-editar ISR-110722/fase_1/h2 "corrected lesson"
/hallazgo-no ISR-110722/fase_1/h3 "reason"
/hallazgo "a lesson of mine"        ← enters approved, with human origin
```

- **Nothing enters the library without your decision.**
- **Pending items don't block** the phase or the ticket. `/ticket-abrir` and
  `cli.py hallazgos-pendientes` remind you.
- **Rejected ones are saved with their reason**, so the reflector won't propose them again.
- Always use the full reference for a finding from another phase or ticket.
  A bare `h1` only works for the active phase.
- The detail of each command, with examples and errors, is in
  [Findings commands, one by one](#findings-commands-one-by-one).

### The library

```
<project>/.claude/biblioteca/
├── INDEX.md                          derived: rebuilt from entries
├── entradas/ISR-110722-fase_1-h1.md  approved lessons
├── rechazados/ISR-110722-fase_1-h3.md
├── retiradas/ISR-110722-fase_2-h1.md lessons removed by curation
└── curacion-rechazada.md             curations you rejected
```

- **Version it with the project**: commit `.claude/biblioteca/` after
  approving findings, so the team receives it.
- The deployment (`deploy.py` or `deploy.ps1`) never overwrites it: copies the profile
  without deleting and no profile brings a `biblioteca/` folder (a test watches this).
- If `INDEX.md` has a merge conflict, run
  `cli.py reconstruir-biblioteca`: the index regenerates from the entries.
- **For the planner, a lesson is a hypothesis**: if it uses it, it anchors it as
  `por_confirmar` and verifies it in code.

---

### Recurrences and implemented lessons

Two marks track what happens to a lesson after approval:

- **Recurrence.** If in another phase the agent repeats an error that an approved
  lesson should have prevented, the reflector proposes it with `reincide` pointing to that lesson and
  `hallazgos.md` shows it as `reincide en <ref>`. Approving with `/hallazgo-ok`
  or `/hallazgo-editar` **doesn't create a new entry**: the original adds a
  `falló` line with the date, ticket, and whether the lesson had a piece at that time. If
  the reflector was wrong, `--nueva` or `--reincide <ref>` correct it (see
  [the commands](#findings-commands-one-by-one)). Rejecting works as always.
- **Implemented.** When you build the piece the lesson asked for, `/hallazgo-hecho`
  marks it. From then on a new failure counts as "failed while implemented".
  If you tell it which file you changed, it also records that file's new version (see
  [Version of the agent and the rules](#version-of-the-agent-and-the-rules)).

### The closing sheet of each phase

When a phase is approved or escalates, the CLI writes
`.harness/tickets/<ticket>/<phase>/cierre.md`: one sheet with what happened, without
opening each state file.

- **Found (`Encontrado`):** each failure, in which attempt, and who caught it: the
  checks (with their id), the skeptic (with its model), or you in the manual test
  (with the step). Separately, what the executor caught while rehearsing and fixed
  before delivering: it spent no attempt, but the reflector still gets it, so a clean
  delivery does not erase the error.
- **Fixed (`Corregido`):** which files changed between one attempt and the next.
- **Learned (`Aprendido`):** the phase's findings, their state, and whether their
  piece already exists.
- **Pieces (`Piezas`):** which version of the agent and the rules it ran with, and
  which new versions this phase's lessons left behind.

The sheet rebuilds itself every time you resolve a finding of the phase. It is not
edited: it is derived. To view it or rebuild it by hand:

```powershell
python "$HOME\.claude\hooks\cli.py" cierre [--ticket ISR-110722 --fase fase_1]
```

### Version of the agent and the rules

A lesson is implemented by changing a piece: the agent's `.md`, `rules.json`, or a
check. The harness keeps track of those versions so you can answer whether the change
worked.

- When implementing a lesson, name the file you changed:
  `/hallazgo-hecho ISR-110722/fase_1/h2 "header rule" --pieza .claude/agents/agent-api.md`.
  The piece becomes `v2` (or whichever is next) and the lesson is recorded as its reason.
- For a change that doesn't come from a lesson:
  `python "$HOME\.claude\hooks\cli.py" registrar-pieza --pieza .claude/rules.json --nota "what changed"`.
- Each attempt records which version it ran with. If you edit a piece and don't
  register it, nothing is lost: it shows as `v2 + cambios sin registrar`.

The registry lives in `.claude/piezas.json`; commit it together with the piece. The
[report](#how-to-read-the-report) crosses versions with failures. Details in
[docs/tecnico.md](docs/tecnico.md#versión-de-las-piezas).

`INDEX.md` shows marks next to each lesson, e.g.
`(implementada 02-11-2026) (falló 2×)`. The planner and reflector read them: a lesson
that already failed weighs more when planning, and the reflector knows which have pieces. The
[report](#how-to-read-the-report) crosses them. Line details in
[docs/tecnico.md](docs/tecnico.md#líneas-de-una-entrada-de-la-biblioteca).

---

### Curate the library

The library only grows with each phase, and the planner reads it entirely on every ticket.
Over time, lessons pile up that say the same thing, others that contradict a profile rule,
and others that talk about code that no longer exists. `/biblioteca-curar` runs a
**curator** (read-only, like the reflector) that proposes two action types:

- **Merge** lessons that say the same thing into one, preserving all their failures.
- **Retire** a lesson that's no longer valid, with the reason.

You decide each action with `/curacion-ok cN`, `/curacion-editar cN ...`, or
`/curacion-no cN "<reason>"`. **Nothing is deleted:** retired lessons go to `retiradas/`
with their reason and failures, `INDEX.md` lists them under "Retiradas — no aplicar",
and an old reference to a merged lesson tells you which to use. Your rejections stay in
`curacion-rechazada.md`, which is versioned, so the curator won't propose them again in any clone.

**When to run it:** when the [report](#how-to-read-the-report) suggests it in its
Curation section, or when the library grew several tickets without review. No open ticket
needed, but a lesson anchoring the current ticket isn't touched until all its phases are approved.

**How to decide:** signals (`cli.py senales-biblioteca`) are hints, not reasons.
`usos` counts plans from **your** clone, so "no usage" isn't enough to retire; a missing
path could be a generated file git doesn't track, or something that isn't a path (an endpoint).

---

## Installation and deployment

Requirements: Python 3.12 (stdlib only) and Git. The deployment is `deploy.py` and runs
on any system; `deploy.ps1` is still the usual one for Claude Code on Windows.

| | Claude Code | ZCode |
|---|---|---|
| Installs into | `~/.claude/` | `~/.zcode/` |
| Hooks registered in | `~/.claude/settings.json` | `~/.zcode/cli/config.json` |
| Where the CLI is | `python "$HOME/.claude/hooks/cli.py"` | `python3 "$HOME/.zcode/hooks/cli.py"` on macOS and Linux (`python` on Windows) |
| Skeptic's model | passed when invoked | fixed at deployment, with `-ModeloEsceptico` |
| Background subagents | the `Stop` hook sees them and doesn't block while they run | the `Stop` hook doesn't see them: it blocks once per turn while waiting for one |

**`<project>/.claude/` is the same in both hosts.** The profile (`rules.json`,
`agents/`, `checks/`) and the lessons library live there and are versioned with the
project. ZCode loads the project's agents from another folder: the deployment leaves an
adapted copy in `<project>/.zcode/agents/`. Don't edit it by hand; it is regenerated
from `.claude/agents/`, which is where an agent is edited.

1. **Deploy** the generic harness and the project profile.

   Claude Code on Windows:

   ```powershell
   .\deploy.ps1 -Proyecto "C:\ruta\al\proyecto" -Perfil <perfil>
   ```

   ZCode, on macOS or Linux (without `-Proyecto` it installs only the harness):

   ```bash
   python3 deploy.py -Anfitrion zcode -ModeloEsceptico <account/model>
   python3 deploy.py -Anfitrion zcode -Proyecto ~/projects/my-api -Perfil <perfil> \
     -ModeloEjecutor <account/model> -ModeloEsceptico <account/other-model>
   ```

   `-ModeloEjecutor` is the model of the profile's executor agent, and `-ModeloEsceptico`
   the one that judges. Don't make them the same: whoever judges must not share the blind
   spots of whoever did the work.

   It copies `harness/{hooks,agents,skills,commands}` to `~/.claude/` or to `~/.zcode/`,
   and `profiles/<perfil>/` to `<project>/.claude/`. It also adds `.harness/` to the
   project's `.gitignore`. For ZCode it additionally rewrites the CLI path in commands and
   skills and adapts the agents (tool names and model).

   It also registers the hooks in the host's configuration: `check_rules.py` and
   `gate_phase.py` on both hosts, plus `guard_state.py` and `human_mark.py` on Claude
   Code (the guard for the state and for your decisions) and `session_start.py` (the
   ticket's state when a session starts). It reports what it did with
   each. It only adds what's missing: it
   doesn't touch your other hooks or the rest of the file, and if it modifies it leaves a
   backup first (`settings.json.bak-dd-mm-yyyy-HHMMSS`; in ZCode, `config.json.bak-…`). If
   the file isn't valid JSON, it doesn't touch it and deployment fails. In ZCode it also
   sets `hooks.enabled` to `true`: hooks come disabled by default.

   With `-SinHooks` it doesn't touch the configuration: prints the block with your paths
   for you to merge manually.

2. **Open a new session** in the project, in Claude Code or in ZCode. Sessions already
   open won't load the new agents, commands, or hooks.

Profiles included in this repo: `crud-api` (exercise of a notes CRUD API,
.NET 10 + EF Core + SQLite, with build and tests via `dotnet_build`) and `lonja` (a card
game in dependency-free Python, built to test the harness: see
[docs/pruebas/lonja](docs/pruebas/lonja/plan.md), in Spanish). Adopting another
project means creating its profile:
see [Create a new project profile](docs/tecnico.md#crear-el-perfil-de-un-proyecto-nuevo).

---

## Daily usage

| Command | When |
|---|---|
| `/harness-setup` | Once per project: which browser and which database the tester uses (see [Assisted test](#assisted-test)) |
| `/harness-ajustes [key=value ...]` | See or change the cycle's limits and each subagent's model in this project (see [Project settings](#project-settings-harness-ajustes)) |
| `/harness-doctor` | Checks, without changing anything, whether the harness and the project are installed correctly: Python, git, registered hooks, profile, declared checks, assisted test and the active phase. Each failure comes with its fix |
| `/ticket-abrir <requirement or .md path>` | Start a ticket: asks for number, developer, and date, and generates the plan |
| `/fase fase_N` | Run a phase's full cycle; ends at the manual test script |
| `/plan-ok [sin-auditar <reason>]` | Approve the ticket's plan, after reading `plan.md` and the summary the agent shows (per phase: checks, manual test and retries, flagging phases that close without a human or without checks, plus the auditor's unresolved objections). No phase opens without it. If the plan changes afterwards, it must be approved again. `sin-auditar <reason>` approves a plan the auditor did not review; only you decide that |
| `/estado` | See where the active ticket stands: the plan, each phase with its state and attempt, whose turn it is and the next step. Read-only. Useful when you come back from a break or open a new session; when a phase closes, open the next one in a new session (or after `/clear`), and this is what brings it up to date |
| `/fase-pausa ["<reason>"]` | Pause the active phase to discuss something else or end the day. Resumes with `/fase fase_N` without spending an attempt. If you opened another ticket meanwhile, reopen it first with the same id and its `ticket_context.json` data, without replanning |
| `/fase-ok` | Manual test passed. Closes the phase and calls the reflector |
| `/fase-sin-verificar <reason>` | `run-checks` exited with 3 because a check could not run, and you decide to go on without that verification. The reason is stored in `checks.json` and the skeptic reads it |
| `/fase-reabrir [fase_N] "<what changes>" [--intentos N]` | Reopen a phase that ended `escalado`. It gets one more attempt (or as many as you say) and your instruction is recorded: that is where the attempt starts from; the failure history is kept. It is the only way out of `escalado` and the agent cannot run it on its own. Use it too if you fixed something by hand: the new attempt still goes through the checks, the skeptic and your test |
| `/fase-fallo <step> "<what happened>"` | Manual test failed at that step; starts the next attempt |
| `/hallazgo-ok <ref>` | Approve a finding |
| `/hallazgo-editar <ref> "<lesson>"` | Edit and approve a finding |
| `/hallazgo-no <ref> "<reason>"` | Reject a finding |
| `/hallazgo "<lesson>"` | Add your own lesson (enters approved) |
| `/hallazgo-hecho <ref> "<note>"` | Notify that you've built the piece an approved lesson asked for |
| `/biblioteca-curar` | Run the curator on the library (see [Curate the library](#curate-the-library)) |
| `/curacion-ok <cN>` | Apply a curation action |
| `/curacion-editar <cN> [--texto] [--senal] [--quitar <ref>] [--motivo]` | Edit and apply a curation action |
| `/curacion-no <cN> "<reason>"` | Reject a curation action |

The orchestrator is the `ticket-loop` skill, which the commands invoke. If the session
is cut, it resumes from state in `.harness/`: the CLI and the `Stop` hook know what state
each phase was in.

For emergencies, if the `Stop` hook traps you and there's no other way out, open it off:
`$env:HARNESS_STOP="off"; claude`. It's only read when opening the session, and disables the hook
completely while it lasts. In ZCode: `/fase-pausa`, which leaves the phase unblocked, or set
`hooks.enabled` to `false` in `~/.zcode/cli/config.json` and open a new session. (`HARNESS_STOP=off`
isn't verified there: opened from the Dock, the app may not inherit the terminal's environment.)

### Findings commands, one by one

The five findings commands are shortcuts to `cli.py`. The agent only extracts arguments and
runs the CLI, which is the only thing that writes state: `hallazgos.json`, `hallazgos.md`, and
the library. If a required argument is missing, the agent asks for it before running
anything. If the CLI fails, it shows the error as-is.

**How to name a finding (`<ref>`).** Use the full reference `TICKET/fase_N/hN`,
exactly as printed by `hallazgos.md` and `cli.py hallazgos-pendientes`. A bare id
(`h1`) only works for the active phase in `current.json`. The agent never completes the
reference on its own.

When closing a phase, `hallazgos.md` ends with the three possible responses for each
proposed finding, ready to copy:

```text
Respond for each proposed finding:
- Approve → `/hallazgo-ok ISR-110722/fase_1/h1`
- Edit and approve → `/hallazgo-editar ISR-110722/fase_1/h1 "<corrected lesson>"`
- Reject → `/hallazgo-no ISR-110722/fase_1/h1 "<reason>"`
```

#### `/hallazgo-ok <ref>`

Approves the lesson exactly as the reflector proposed it.

- **Example:** `/hallazgo-ok ISR-110722/fase_1/h1`
- **Runs:** `cli.py resolver-hallazgo --decision ok --id ISR-110722/fase_1/h1`
- **Effect:**
  - The finding goes to `approved`.
  - Writes `.claude/biblioteca/entradas/ISR-110722-fase_1-h1.md`.
  - Rebuilds `INDEX.md`.
- **Output:** `Hallazgo ISR-110722/fase_1/h1 aprobado: <entry path>`
- **If it's a recurrence** (the finding shows `reincide en <ref>` in `hallazgos.md`):
  no new entry is created; a `falló` line is added to the original lesson. Output is
  `Hallazgo <ref> aprobado como reincidencia de <ref original>: <original entry path>`.
- **If the reflector was wrong**, two options passed directly to the CLI:
  - `--nueva`: not a recurrence; ignore the mark and create a new entry.
    Example: `/hallazgo-ok ISR-110722/fase_1/h4 --nueva`
  - `--reincide <ref>`: yes it's a recurrence, of that other lesson (whether the reflector
    marked it or not). Example: `/hallazgo-ok ISR-110722/fase_1/h4 --reincide ISR-110501/fase_2/h1`
  - Only valid when approving, not together, and the lesson must be **approved**.

#### `/hallazgo-editar <ref> "<corrected lesson>"`

Approves the finding with your own wording. Use when the signal is good but the
lesson is poorly worded, too broad, or too specific.

- **Example:**
  `/hallazgo-editar ISR-110722/fase_1/h2 "Before changing a method signature, find all its callers"`
- **Runs:** `cli.py resolver-hallazgo --decision editar --id ISR-110722/fase_1/h2 --texto "..."`
- **Effect:**
  - The finding goes to `approved` with your text in `lesson`.
  - The reflector's proposal is kept in `original lesson`, so what you corrected is visible.
  - The entry goes to `entradas/`.
- **Options:** accepts `--nueva` and `--reincide <ref>`, same as `/hallazgo-ok`.

#### `/hallazgo-no <ref> "<reason>"`

Rejects the finding. The reason is mandatory because the reflector reads it, so it
won't propose the same thing again.

- **Example:**
  `/hallazgo-no ISR-110722/fase_1/h3 "It was a one-off case in the ticket, not a pattern"`
- **Runs:** `cli.py resolver-hallazgo --decision no --id ISR-110722/fase_1/h3 --motivo "..."`
- **Effect:**
  - The finding goes to `rejected`.
  - The entry goes to `rechazados/`.
  - Appears in `INDEX.md` under "Rechazadas — no volver a proponer".

#### `/hallazgo "<lesson>"`

Adds a lesson you noticed that no agent saw. Enters **already approved**, with
`origen: humano`, and attaches to the active phase with the next free id (`hN`).

- **Example:** `/hallazgo "In this project visible texts go in the resource file, never in code"`
- **Optional:** specify the dimension (`process` or `domain`) and the harness piece it fixes
  (`rule`, `check`, `skill`, `hook`, or `agent`), and the agent passes them to the CLI. E.g.:
  `/hallazgo "..." — dimension domain, component rule`
- **Runs:** `cli.py hallazgo --texto "..." [--dimension ...] [--componente ...] [--ticket ... --fase ...]`
- **Between tickets** (no active phase), say which phase it's for:
  `/hallazgo "..." — ticket ISR-110722, fase fase_2`, and the agent passes
  `--ticket ISR-110722 --fase fase_2`. The phase must have been opened at some point.

#### `/hallazgo-hecho <ref> "<note>"`

Notifies that you've built the harness piece an approved lesson asked for: the
rule, check, skill, hook, or agent text. Use it after building the piece, not before: the
report distinguishes lessons with a piece from those still in debt.

- **Example:**
  `/hallazgo-hecho ISR-110722/fase_1/h2 "rule no_firma_sin_llamadores in rules.json, commit 4f2a9c1"`
- **Runs:** `cli.py hallazgo-hecho --id ISR-110722/fase_1/h2 --nota "..."`
- **Effect:** writes in the entry `- **implementada**: <date> · <note>` and `INDEX.md`
  shows `(implementada <date>)`. Previous `falló` lines are preserved.
- **Output:** `Lección <ref> implementada: <date> · <note>`. If already marked, a second
  line says the mark it replaced.
- **Requirements:** full reference (bare `h1` doesn't work), a note (say what you did: a commit, a file), and an **approved** lesson.
- **With `--pieza <path>`** (repeatable): records the new version of that file with the
  lesson as its reason, appends `· <path> vN` to the note, and prints
  `Pieza registrada: <path> vN (huella …)`. If the path is not a file of the project,
  nothing is marked.

To see everything pending decision, across all tickets:

> **The CLI in the examples.** ZCode (macOS and Linux): `python3 "$HOME/.zcode/hooks/cli.py"`.
> Claude Code on Windows: `python "$HOME\.claude\hooks\cli.py"`. The blocks below show the
> ZCode form; on Windows the interpreter and the path change.

```bash
python3 "$HOME/.zcode/hooks/cli.py" hallazgos-pendientes
```

After approving or rejecting, commit `.claude/biblioteca/` in the project.

---

## How to read the report

```bash
python3 "$HOME/.zcode/hooks/cli.py" report [--project <path>] [--json]
```

Read-only: writes nothing to the project. Looks at `.harness/tickets/` and
`.claude/biblioteca/`. With `--json` prints the same raw data for another tool. A project
without data doesn't error: each section says `No data yet.` An unreadable or malformed
file doesn't stop the report: it's named at the end, in "Files that couldn't be read", and it continues.

Sections go from what says most about whether the harness learns to what says least.
Read them in that order.

**Summary.** Counters: tickets, phases, escalated phases, approved lessons,
implemented, those that failed while implemented, and those that returned without a piece.
Note: *returned without piece* is **historical**. Counts times a lesson failed again when it had no piece (one per recurrence), even if you later built the piece or the lesson was retired or merged in curation, so it can exceed what Debt lists. Curating doesn't lower it.

**Failed while implemented.** Each lesson that failed again *after* marking it with `/hallazgo-hecho`, with its signal, piece, and for each failure, the date, ticket, and what should have been done. Next to each lesson its current `implementada` mark is shown (date and note): a failure before a new mark reads as history. This is the most serious section: **the piece doesn't work**.
What to do:

1. Open the lesson and the failure, and find out why the piece didn't catch it: does the pattern not cover this case? does the check not run in this phase? is the instruction ignored?
2. Fix it or promote it to a stronger piece (from `skill` or `agent` to `check`, from `check` to `hook`; see [where each fix goes](docs/tecnico.md#dónde-va-cada-corrección)).
3. When the new piece is in place, run `/hallazgo-hecho` again with a new note: the previous mark is replaced and failures stay in history.

**Debt.** Approved lessons without `implementada`, grouped by piece
(`rule`, `check`, `skill`, `hook`, `agent`; own lessons without piece in their
group). Within each group, those that **returned without piece** come first, with
`costó otra vez N×` and, for each time, date, ticket, and what should have been done. That N× is your work order: **build the piece of the lesson that cost the most first**.
When you finish one, mark it with `/hallazgo-hecho`: it leaves debt.

**Curation.** Lessons no plan from this clone anchored, those mentioning paths git no longer tracks, how many curation actions await your decision, when the last curation was, and how many lessons were retired. If any signal or pending item exists, suggests `/biblioteca-curar`. They're hints: see [Curate the library](#curate-the-library).

**Skeptic by model.** The skeptic judges with a different model than the one that ran the phase (in Claude Code, Sonnet by default or Opus if the executor is already Sonnet; in ZCode, the one fixed at deployment; the profile can fix it with `esceptico.modelo` in `rules.json`). For each model: how many phases it judged, how many it approved and rejected, and how many **got away**: it approved them and then the manual test failed. That last number says if the model is up to it; if it grows, fix a stricter one for the project. Verdicts before this version show as `unknown`.

**Findings.** How many were approved as-is, how many with edits, how many were recurrences, and how many are yours; the **proposed undecided**, with their reference (decide them with `/hallazgo-ok`, `/hallazgo-editar`, or `/hallazgo-no`), and the rejected with their reason. Many edits suggest the reflector writes poorly; many rejections, that it proposes what isn't a pattern.

**Phases.** Attempts per phase (`used/max` and state), escalated phases, the ones you
reopened after escalating, failure origin
(`check`, `esceptico`, `probador`, `humano`), most violated rules, and phases the skeptic rejected
in two or more attempts, with their reasons. A phase rejected multiple times for similar reasons is a candidate for a deterministic check. A heavily violated rule may be poorly written or not reaching who needs it.

**Pieces (`Piezas`).** The registered pieces and how they stand today (`v3`, or
`v3 + cambios sin registrar` if someone edited the file without registering it), and
for each version of the executor agent, how many attempts it ran and how many failed,
by origin. Compare one version with the next: if you changed the agent because of a
lesson and failures of that origin don't drop, the change didn't work and the lesson
needs a stronger piece. Only attempts that saved their snapshot count (those from
`run-checks` since this version).

**Files that couldn't be read.** Only appears if there were any: invalid JSON,
undecodable bytes, a `hallazgos.json` out of contract. The report counts the rest; fix or delete those files so they're included.

Example, with a lesson that cost again without a piece:

```text
Debt
  check
    ISR-110722/fase_1/h2 — Signature change without finding callers — costó otra vez 2×
      02-11-2026 in ISR-111003/fase_2/h1: Find callers before changing the signature
      05-11-2026 in ISR-111240/fase_1/h3: Find callers before changing the signature
```

---

## Common errors

| CLI Message | What happened |
|---|---|
| `N check(s) no pudieron correr: …` (exit 3) | A check crashed or was missing something it needs to run (the compiler, its `.py`, the phase base). It is not a code failure: no attempt is spent and the phase does not advance. Fix what was missing and run `run-checks` again; if that is not possible, you decide to go on without that verification with `/fase-sin-verificar <reason>` (it is recorded and the skeptic sees it) |
| `'…' es una decisión del humano: solo corre cuando él escribe /…` | The agent tried to approve the plan, pass the manual test, go on unverified, reopen an escalated phase or decide on a lesson without you asking in that turn (Claude Code only). If you want it done, type the command yourself; it holds for that turn, not the next |
| `… lo escribe solo el CLI del harness` | The agent tried to hand-edit the state (`fase_state.json`, `checks.json`, `veredicto.json`, the approvals, the library). Nothing to fix: the hook stopped it |
| `la fase '…' es de solo lectura` | The plan did not give that phase `edit` in `herramientas_permitidas` and the agent tried to modify a file. If the phase had to write, that is a plan change: fix it and approve it again |
| `la fase '…' está escalada (agotó sus N intentos)` | `/fase` on a phase that used up its attempts. It will not run another one by itself: you decide, with `/fase-reabrir "<what changes>"` |
| `solo se reabre una fase escalada` | `/fase-reabrir` on a phase that did not escalate. If it is paused, resume it with `/fase fase_N` |
| `reabrir la fase … exige un motivo` | `/fase-reabrir` without saying what changes in the next attempt |
| `ya van 3 ensayos en el intento N` | The executor used up that attempt's check rehearsals. The next step is delivering with `run-checks`, which does count |
| `Regla de parada: … falló en dos entregas seguidas` | The same blocking check failed two deliveries in a row and the phase escalated with attempts left. Read the agent's report and decide: `/fase-reabrir "<what changes>"`, change the plan, or leave it escalated |
| `el plan de '…' no está aprobado` | Nobody approved the plan yet, or the ticket was opened before this version. Read it and run `/plan-ok` |
| `este plan no pasó por el auditor` | The plan changed after the audit, or was never audited (a ticket opened before this version). Ask the agent to audit it, or approve it yourself with `/plan-ok sin-auditar <reason>` |
| `el anclaje '…' está marcado 'verificado' pero …` | The plan cites as read a file or line that does not exist. The planner fixes the reference or marks it `por_confirmar` |
| `tope de 3 rondas de auditoría alcanzado` | The planner and the auditor did not converge. Read the objections in the summary and decide: `/plan-ok`, ask for a specific change, or drop the plan |
| `plan.json cambió después de que el humano lo aprobó` | The plan is no longer the one you approved (another success criterion, other checks, no manual test). No attempt is spent. If the change is yours or you accept it, `/plan-ok` again; otherwise put `plan.json` back as it was |
| `el código cambió después de 'run-checks': <files>` | Code changed between the checks and the skeptic's verdict. Run the checks and the skeptic again; no attempt is spent |
| `el código cambió después de la verificación: <files>` | `/fase-ok` on code that differs from what was verified. If the change does not matter, repeat `/fase-ok --aceptar-cambio "<reason>"` (it is recorded); if it does, use `/fase-fallo` |
| `el veredicto se registra en 'en_verificacion'…` | A verdict was recorded without a clean `run-checks` in this attempt |
| `citas[N]: no aparece textual en ticket.md` | The plan paraphrased the requirement: a quote is copied from `ticket.md`, not rewritten |
| `el hallazgo '<ref>' no existe; ids válidos en …: h1, h2` | The id isn't in that phase. The message lists valid ids |
| `el hallazgo <ref> ya está 'aprobado'` (o `'rechazado'`) | Already decided. Commands don't undo a decision |
| `la fase '…' del ticket '…' no tiene hallazgos` | That phase doesn't have reflection recorded yet |
| `no se sabe qué fase resolver: usa la referencia completa …` | You gave a bare `h1` and there's no active phase |
| `'…' no es un hallazgo: usa el id (h1) o la referencia completa …` | The reference is malformed |
| `rechazar un hallazgo exige --motivo …` | `/hallazgo-no` without reason |
| `editar un hallazgo exige --texto …` | `/hallazgo-editar` without the corrected lesson |
| `no hay fase activa: corre 'open-fase'` | `/hallazgo` outside a phase |
| `--nueva y --reincide se excluyen: elige una` | You passed both to `/hallazgo-ok` or `/hallazgo-editar` |
| `--nueva y --reincide solo valen al aprobar …` | You passed them with `/hallazgo-no` |
| `el hallazgo <ref> reincide en …` | The lesson it recurs to isn't approved (rejected, undecided, or malformed). Nothing was written |
| `--reincide '…' no tiene la forma TICKET/fase_N/hN` | The reference is malformed |
| `--id '…' no tiene la forma TICKET/fase_N/hN: este comando solo acepta la referencia completa` | `/hallazgo-hecho` with a bare id |
| `--nota no puede estar vacía …` | `/hallazgo-hecho` without saying what was done |
| `no se puede marcar … ` | Only an approved lesson can be marked; that one doesn't exist or isn't approved |