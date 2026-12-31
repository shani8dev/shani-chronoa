<p align="center">
  <img src="usr/share/icons/hicolor/scalable/apps/shani-chronoa.svg" width="112" alt="Chronoa">
</p>

<h1 align="center">Chronoa</h1>

<p align="center"><b>Hand your computer a job. It does it — on your machine, not someone else's.</b><br>
Fix the failing test. Tidy the screen for focus. Transcribe the call and write the notes.<br>
Pair the phone, read the watch, keep your rules running while you're away.<br>
With a local model your data never leaves the desk, every action can be undone, and it asks before anything risky.</p>

<p align="center">
  <a href="CAPABILITIES.md">190 skills</a> ·
  free (GPL-3.0) ·
  runs offline ·
  no account, no telemetry ·
  GTK4 + libadwaita ·
  <a href="https://shani.dev">part of Shani OS</a>
</p>

<p align="center">
  <img src="docs/screenshots/main.png" width="720" alt="Chronoa's main window">
</p>

## Why Chronoa

Most assistants are a chat box in front of someone else's computer. Chronoa is
the other way round: the model runs **here** (llama.cpp by default), your voice
is transcribed **here** (whisper.cpp), and what it does to your machine happens
through skills you can read, switch off, and undo.

- 🗣️ **Talk or type.** Wake word, push-to-talk, dictation, barge-in, a natural
  voice (Kokoro or Piper) that you pick and preview in the app.
- 🛠️ **It does things, not just chats.** Files, apps, windows, settings,
  calendar, reminders, network, Bluetooth, screenshots, documents, images,
  git — [190 skills](CAPABILITIES.md), each a small, typed, auditable module.
- 💻 **Builds with you.** Point it at a project folder: it edits with inline
  diffs, runs your tests in a sandbox, commits, and reverts a whole turn with
  one click. Plan mode, subagents, and MCP servers in both directions.
- 📱 **Phone and watch (via skills).** Calls, texts, contacts and files over
  plain Bluetooth or KDE Connect; Android over USB or Wi-Fi (QR pairing);
  MoYoung/Da Fit watches with steps, sleep, stress and heart rate. The full
  Phone, Watch and Devices pages live in the Shani Link app
  (`shani-link-app`); Chronoa drives them through its skills.
- 🎙️ **Meetings and transcription.** Record a meeting or capture what an app
  is playing — who said what, then notes, all on this computer.
- 🖱️ **It drives your desktop - and you can watch it.** Opens apps and waits
  for their windows, types (in any script - Devanagari included, through
  IBus), presses keys, moves and clicks, presses buttons by name through the
  accessibility tree. On GNOME it does this from inside the shell, with
  Chronoa's extension as the permission; it will not type into its own window.
- 🔔 **In the top bar, not just a window.** A status dot (listening, thinking,
  speaking) and its main actions one click away; an approval it needs while
  its window is hidden arrives as a notification you can answer.
- 🔁 **It keeps going.** In Build mode it writes a plan, works through it,
  and does not stop while a step is open — a step counts as
  done when it was seen working, and one that cannot be done is marked
  blocked, with the reason. Goals park when they need you and pick up later;
  background mode keeps your rules running with the window closed and asks
  for approval by notification.
- 📊 **See what it sees.** Your watch, battery, disks, what Chronoa did and
  where your data went — as charts, not log lines.

<table>
  <tr>
    <td><img src="docs/screenshots/watch.png" alt="Watch dashboard"></td>
    <td><img src="docs/screenshots/voice.png" alt="Choosing a voice"></td>
  </tr>
  <tr>
    <td align="center"><sub>Your watch: steps, sleep stages, stress, heart rate</sub></td>
    <td align="center"><sub>Pick and preview the voice it speaks with</sub></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/dialer.png" alt="Phone dialer"></td>
    <td><img src="docs/screenshots/transcribe.png" alt="Transcribe what's playing"></td>
  </tr>
  <tr>
    <td align="center"><sub>Calls through your phone, from the desktop</sub></td>
    <td align="center"><sub>Transcribe a call, a video or a podcast</sub></td>
  </tr>
</table>

## Chronoa and the cloud agents

Cloud assistants that act for you are arriving — booking, shopping, sending
mail, running in a "private" machine in someone's data centre, on a monthly
plan. Chronoa is a different bet:

| | Chronoa | A typical cloud agent |
|---|---|---|
| Where your data and the agent live | **Your computer** | The vendor's servers |
| Account, telemetry, training on your chats | **None** | Account required; training is opt-out |
| Works offline | **Yes**, local model by default | No |
| Price | **Free**, GPL-3.0 | Free tier, then paid plans |
| What it may do | 190 typed skills you can read and switch off | Whatever the vendor's integrations allow |
| Risky actions | Asks first, **sandboxed** (bubblewrap, Landlock, seccomp) | Asks first |
| Undo | **Revert a file or a whole turn** | — |
| Code | Edits, tests, diffs and revert in Build mode | Usually not the focus |
| Your phone and watch | Bluetooth, KDE Connect, ADB, MoYoung watches | Through vendor apps |
| Keeps working | Background rules, parked goals, Build-mode turns that finish their plan | Tasks run in the cloud after you close the app |
| Payments, bookings, sending email for you | **Not done** | Yes |

The last row is honest on purpose: Chronoa does not spend your money or
speak for you by email. When it does something, it does it on a machine you
own, and you can see — and undo — what it did.

## Security: an assistant you can let near your computer

An assistant that can act is only as good as the walls around it. Chronoa's are
real, layered, and tested by running them:

| Layer | What it does |
|---|---|
| **Named skills, not a shell** | The model can only call typed skills from a whitelist. The single command runner (`run_command`, for your tests and builds) is on by the person's decision, takes one program per call — no pipes, no `$(…)` — and asks every time. |
| **bubblewrap** | Each command runs in fresh PID, IPC, UTS and network namespaces, with a private `/tmp` and runtime dir and a read-only system. Your project is writable; files in the rest of your home — `~/.ssh`, keyrings, browser profiles — cannot be opened (their names can still be listed). |
| **Landlock (ABI up to 8)** | Kernel-enforced file rules pinned to file descriptors, plus scoping that blocks abstract-socket and signal escapes — and it still applies where user namespaces are unavailable. |
| **seccomp** | An optional filter denying 28 syscalls (mount, kexec, bpf, ptrace, io_uring, unshare, …); with it on, a machine that cannot install it runs nothing. Under bubblewrap it is skipped, because bubblewrap's own setup needs `mount` — there the namespaces stand in. |
| **Containers and VMs** | Run a project's commands in a rootless podman container with no network, or in a systemd-nspawn / vmspawn machine. |
| **Consent per switch, per action** | 64 skills sit behind a named switch in `capabilities.GATED`; the 14 destructive consent keys ask first, showing the exact command or the diff it will apply. "Allow for this turn" covers one turn, never a session. |
| **Remote turns need the desk** | A message from your phone or a chat app can ask, but cannot edit, delete or run commands unless someone at the computer approves it. |
| **Undo** | Every file Chronoa writes is snapshotted; revert one file or a whole turn. |
| **Limits you set** | Memory, time limit and CPU for project commands, and whether they run at low priority (on by default: nice 10, idle disk), on the Sandbox page. |
| **See it hold** | The **Sandbox** page lists the layers this machine provides and has a **Test the sandbox** button: it runs a probe inside the same sandbox your commands use and shows whether your files stayed closed, the network was cut and the system stayed read-only. |
| **Nothing leaves silently** | Every outbound request is logged with its destination. Privacy mode is local-only, and a request that breaks it raises an alarm. |

Details: [Confinement](#confinement) · [What leaves this machine](#what-leaves-this-machine) · [Untrusted text](#untrusted-text).

## Quick start

**On Shani OS** Chronoa is already installed — open it from the app grid.
**On Arch**, build it from [shani-pkgbuilds](https://github.com/shani8dev/shani-pkgbuilds)
(see [Installation](#installation); Debian too). Then:

```bash
shani-chronoa          # first run opens Setup: pick a model, a voice, and extras
```

Setup downloads only what you choose, shows every size first, and asks once.
Anything you skip can be added later — every page that needs a model shows
its own **Download** button.

## Features

- **Wake phrase** — optional hands-free activation: say "hey chronoa" (or
  any phrase you set). whisper.cpp transcribes each short utterance locally,
  biased toward the phrase, and the phrase must begin what you said; the
  utterance is discarded. Needs only what speech input needs (`whisper-cpp`
  and a model) - no wake-word engine and nothing to train.
- **Local speech-to-text** — whisper.cpp; runs on CPU or CUDA.
- **On-device LLM** — tool-calling via llama.cpp `llama-server` by default
  (the `ollama` package is also supported), so Chronoa can act on your machine
  rather than just chatting about it. **190 callable
  skills**, every one a named, schema-typed module under `skills/`. The
  whitelist is the design; the one command runner (`run_command`, for a
  project's tests and builds) is sandboxed, on by the person's decision, and
  asks each time.
  **They are all listed in [`CAPABILITIES.md`](CAPABILITIES.md)**, grouped by
  what they are for, each with the consent switch it needs and whether the
  assistant asks before running it — 64 are consent-gated and 14 are
  destructive (the counts from `capabilities.GATED` and
  `DESTRUCTIVE_CONSENT_KEYS`). The generated `CAPABILITIES.md` also counts
  skills that gate themselves, so its line reads 73 of 190 consent-gated and
  13 destructive. That file is generated from `capabilities._GROUPS`, the same
  table the Help window renders, so it cannot drift from what the build does;
  `tests/check_capabilities_doc.py` fails if it does. The deep system,
  network, forensics and developer diagnostics are **not** in this list any
  more: they moved to the `shani-sysadmin` app (the `shani-chronoa-extras` repo) and are run deliberately from
  its CLI. The plain questions a person asks an assistant stay here — disk
  full, what is running and why it is slow, who logged in, is the internet
  working, what is my IP, what this machine is, how much data I have used —
  along with `run_command`, the documented sandbox exception, and the git and
  file-edit tools that Chronoa's own Work chip and Build mode read directly.
- **Local text-to-speech** — espeak-ng by default; a Piper voice is used
  verbatim when one is provisioned — the voice directory, down to the voice
  name, is configurable.
- **Barge-in support** — interrupt a long reply mid-sentence.
- **Senses** — a perception layer beside `skills/`. **52 senses** deposit
  *percepts* the assistant can reason about: **46 default on, 6 default
  off**. The split is deliberate and machine-readable, see
  [the table below](#senses-percepts-and-consent).

  Those two numbers are about the **52 senses that are modules today**, which is
  what the table lists. The shipped settings table holds **70**
  `<name>-sense-enabled` keys: the 52 senses plus **19 *trigger event* types**
  minus `git`, which is both a sense module and an event type (70, not 71 — one
  name is counted twice by that sum). The seven **retired** keys (`camera`,
  `contention`, `cooling`, `link`, `monitors`, `smart`, `thermal`) are gone from
  the table; a grant made under one still reaches its successor through
  `config._SENSE_CONSENT_ALIASES`, so a rename does not silently revoke a
  permission. Measured: **62 of the 70 default on** — 45 senses and 17 of the
  18 event-only names (all but `sound`). Stating both once here rather than
  leaving a reader to work out which one a given number describes.

  These numbers are read out of the tree, not trusted from prose:
  `python3 tests/check_readme_numbers.py` re-derives every one of them from
  `discover_senses()` and the shipped settings table, and fails if they drift.
  It reported **five problems** when it was last run by hand, four of them
  counts like these and one serious: **`monitoring`, `polkitpolicy` and `ups` were
  absent from the table entirely**, so `ups` defaulted on with nothing on the
  page saying so. `kernellog` used to be listed here too; it moved to the
  `shani-sysadmin` app with the rest of the kernel-level tooling.
- **Actuators** — the outbound side, as ordinary whitelisted skills:
  `speak`, `notify`, `clipboard`, `screenshot`, plus pointer/click/type
  behind their own `input-control-enabled` key. There is deliberately no
  generic "run this shell command" tool; each action is a narrow, named,
  schema-typed skill.
- **Triggers** — arm a rule like *"when a hearing percept contains
  'doorbell', send a notification"*. A rule can only name a whitelisted
  skill with fixed arguments, consent is checked on both the sensing and
  the acting side, and every unattended action is logged with
  `origin="unattended"` so it is distinguishable from something you asked
  for.
- **MCP server** — Chronoa *exposes* its own skills as a Model Context
  Protocol server (`shani-chronoa-mcp`), so Claude Desktop, Claude Code or
  Cursor can call them. It is deliberately **not** an MCP *client*: consuming
  external servers would hand third parties a way to propose actions against
  a fixed whitelist, which conflicts with the whole safety rationale and
  needs its own trust story before it can be built. That is a property, not
  a gap.
- **GTK4 native UI** — integrates into the Shani OS shell alongside
  shani-cassini.
- **Local-first, honest about the cloud** — once a local model is installed,
  everything runs on this machine. Until then, a fresh install answers through a
  free cloud gateway (LLM7, Kilo, BlockRun) because `privacy-mode` is off and
  `cloud-fallback-enabled` is on by default, and every cloud turn is announced in
  the transcript. Turn privacy mode on to keep every prompt on the machine,
  whatever else is configured.
- **Learning from outcomes** — every skill call is recorded with the verdict
  its post-condition produced, and two models are fitted from that record.
  Both are deliberately conservative about what they are allowed to claim, and
  both numbers below were measured on a real machine's own log rather than
  argued:
  - **A routing student, distilled from a teacher.** `distill.py` asks the
    configured model which skill answers a request, keeps only the answers a
    human already agreed with, and fits a small router on those. Against
    llama.cpp/Qwen3-0.6B on a booted Shani OS slot: the teacher agreed with
    the human label on **47 of 54 requests (87%)**, and the student scored
    **62% on held-out requests against a 12% majority baseline**. The student
    can only *reorder and narrow* skills that were already on offer and
    checked the whitelist at call time; it cannot add one, and it cannot run
    one. Run it yourself with `tools/distill_run.py`.
  - **An outcome model that predicts what happened.** It is a flag, not a
    predictor: on 5-fold cross-validation over feature vectors it finds
    calls that will verify **33× more often than chance on recall and 5.9×
    on precision**, and finds **nothing at all** in failures. It will say so,
    and the report prints both lifts next to the accuracy, because a 94%
    accuracy on this data is what a model that learned nothing also scores.

  The refusals are part of the behaviour, not gaps in it. Distilling from the
  bundled `tools/eval_cases.json` **declines to produce a student** and says
  why: that file asks one request per skill, so any held-out request names a
  skill the training half never saw. The outcome model will not write a file
  unless it finds a verdict above chance on both recall *and* precision —
  flagging everything as the 3% class scores 33× on recall alone and is
  worthless.

## Senses, percepts and consent

A **sense** perceives; a **skill** acts. `senses/` is inbound and deposits
**percepts**; `skills/` is outbound and is the whitelist the LLM can call.
Neither is a "tool" in the shell-exec sense. The one command runner,
`run_command`, exists for a project's tests and builds: on by the person's
decision, but one program per call with no shell syntax, sandboxed, and asked
about every time.

**The default split is a decision, not a derived rule.** By the person's
choice almost every local sense, event source and reversible helper starts on —
including `sessions`, `git`, `capture`, `listeners`, `containers` and `stale`.
What stays off is what captures a person's own words, image or position:
`hearing`, `heard-sound`, `vision`, `location`, `rfsense`, and `web`.
`filesystem` is on alongside `memory`, and the `kind` column below is what
separates them. Turning any switch off denies immediately.

| Sense | Kind | Default |
|---|---|---|
| Sense | Kind | Default |
|---|---|---|
| `audio` | machine-state | on |
| `boots` | machine-state | on |
| `cgroup` | machine-state | on |
| `coredumps` | machine-state | on |
| `cpu` | machine-state | on |
| `devices` | machine-state | on |
| `display` | machine-state | on |
| `faults` | machine-state | on |
| `filesystems` | machine-state | on |
| `firewall` | machine-state | on |
| `gpu` | machine-state | on |
| `hardware` | machine-state | on |
| `kernel` | machine-state | on |
| `memory` | fact (durable) | on |
| `network` | machine-state | on |
| `power` | machine-state | on |
| `resources` | machine-state | on |
| `security` | machine-state | on |
| `services` | machine-state | on |
| `snapshots` | machine-state | on |
| `storage` | machine-state | on |
| `timebase` | machine-state | on |
| `updates` | machine-state | on |
| `usb` | machine-state | on |
| `accessibility` | machine-state | on |
| `bluetooth` | machine-state | on |
| `capture` | machine-state | on |
| `containers` | machine-state | on |
| `dnsresolvers` | machine-state | on |
| `filesystem` | text-file | on |
| `git` | machine-state | on |
| `heard-sound` | machine-state | off |
| `hearing` | utterance | off |
| `hwmon` | machine-state | on |
| `idle` | machine-state | on |
| `labnetworks` | machine-state | on |
| `listeners` | machine-state | on |
| `location` | machine-state | off |
| `modelfit` | machine-state | on |
| `monitoring` | machine-state | on |
| `ocr` | image_text | on |
| `polkitpolicy` | machine-state | on |
| `printing` | machine-state | on |
| `privilege` | machine-state | on |
| `rfsense` | machine-state | off |
| `sessions` | machine-state | on |
| `stale` | machine-state | on |
| `thermalgrid` | machine-state | off |
| `vision` | image_description | off |
| `web` | page | on |
| `ups` | machine-state | on |
| `wirelesslink` | machine-state | on |

**The table is generated, and the numbers in the prose above are checked against it.** The 52 rows are `senses.discover_senses()`; the Default column is each `<name>-sense-enabled` key's `default` in the shipped settings table (`usr/share/shani-chronoa/settings.json`), not a reading of intent. A row here that disagrees with the table is a bug in the documentation, which is why the two are compared rather than trusted.


`filesystem` (one named text file, confined to `$HOME`) and `filesystems`
(what is mounted, and real room per filesystem) are **not** duplicates. The
names differ by one letter, the settings labels are deliberately distinct
("Files and folders" against "Filesystems and room"), and neither may be
renamed: the consent key is derived from the name, so a rename silently makes
a sense permanently ungrantable.

**Percepts are not conversation.** They are rebuilt fresh each turn and are
never appended to the chat history, because history is trimmed to
`MAX_HISTORY_MESSAGES` (40) and a percept that got trimmed away would
silently stop informing the assistant. Consent is re-checked when a percept is
*sent*, not only when it was recorded, and revoking consent **withholds**
rather than deletes — the percept stays in the local store and reappears if
you grant the key again.

**Two lifetimes.** `ttl_seconds is None` means durable and is exclusive to
`memory`; everything else is transient and expires. So the assistant can
forget a screenshot the moment it is no longer relevant, while a fact you
asked it to remember survives across sessions. That durable tier carries more
than the string you asked for. A fact is a value object of `text`, `span`,
`key`, `source`, `confidence` and `valid_until`: `text` is what the model
reads back, `span` is your original wording (keyword search needs it), `key`
**supersedes** an earlier fact about the same subject, `valid_until` is an
absolute instant at which the claim itself stops being true and is
orthogonal to how long the record is kept, and `confidence` breaks ties
between two records that both match. Both tiers are **bounded** — a capped
in-memory deque in front of the on-disk file — so the memory sense has a size
you can state rather than one that grows with your session.

**Consent is per-sense and fail-closed.** A missing key **denies**, so an
older installed schema cannot silently switch a sense on. The shipped settings
table carries **218 keys**: 70 `<sense>-sense-enabled` (52 live senses, 46 on
and 6 off; the rest are event types), plus the non-consent settings. **Retired
sense aliases are still honoured** — when a sense was merged away its old key
keeps granting the successor through `config._SENSE_CONSENT_ALIASES`, because a
rename that silently revokes a grant is a permission revocation wearing a
refactor's clothes.

`web` is additionally denied while privacy mode is on, because it is the only
sense that reaches off the machine. Pointer and keyboard control sit behind
`input-control-enabled`, kept deliberately separate from `vision`: seeing a
screen and controlling it are different risks, and together they would let any
prompt injection in a web page reach the machine.

Try the senses without the GUI:

```bash
# what is available, and what is currently permitted
shani-chronoa-sense list

# consent is explicit; ask before anything perceives
shani-chronoa-sense enable ocr
shani-chronoa-sense run ocr path=~/screenshot.png

# durable memory, readable from a later process
shani-chronoa-sense run memory operation=remember fact="I prefer flat white"
shani-chronoa-sense run memory operation=recall query=coffee

# what has actually left this machine, and what stayed on loopback
shani-chronoa-sense egress
```

## Triggers

There are two kinds, and they are gated the same way.

**Sense rules** match something a sense perceived. **Event rules** fire on one of
**19 event types** — `audiodevice`, `btconnect`, `calendar`, `containerrun`,
`dbusprop`, `expiry`, `failure`, `fswatch`, `git`, `journalmatch`, `netstate`,
`phone`, `powerstate`, `schedule`, `screenlock`, `sleepwake`, `sound`,
`unithealth`, `usbplug` — each with its own `<type>-sense-enabled` consent key.
The names are deliberately different from the machine-state *senses* above, so
one switch is never shared between "the desktop is locked" and "something in
the user's world changed". Both kinds are built by
`triggers.build_rule`, which validates the rule's shape and refuses one that
names a skill outside the whitelist. Arming either kind requires
`trigger-control-enabled`, so a rule cannot act through a switch that is off.
All event types but
`sound` default on, and `trigger-control-enabled` does too: on a fresh install
these are visible switches, not a barrier, and turning one off denies at once.

## What leaves this machine

Local-first is a claim, so it gets checked rather than asserted. Every outbound
request is appended to a local log with its destination, classified as *local*
(loopback, `.local`, `.internal`) or *remote*, and readable with one command:

```bash
shani-chronoa-sense egress
```

On a machine with no recorded traffic, that is the whole output:

```
no outbound requests recorded
(log: /home/you/.local/share/shani-chronoa/egress.jsonl)
```

Once something has been sent, it reads like this. **(Illustrative — this is
the shape, not this machine's current numbers.)**

```
5 request(s): 2 stayed local, 3 left this machine
bytes sent: 15439
remote destinations:
  api.llm7.io
  en.wikipedia.org
!! 1 request(s) left the machine while privacy mode was ON
```

The distinction is the whole point: to `httpx` a call to `127.0.0.1:11434` and
a call to a cloud LLM provider look identical, and that difference is what a
user of a local-first tool actually needs to see. Classification is
**conservative** — an unparseable or schemeless target counts as remote, so a
malformed URL can never be mistaken for a safe one.

Two further properties:

- **A remote call while privacy mode is on is an alarm, not a log line.** Privacy
  mode is Chronoa's documented local-only guarantee, so a request that breaks it
  is logged at `ERROR` and counted as a violation in the summary above.
- **The log holds metadata, never payloads.** Destination, method, status and
  byte count only, at mode `600`. An audit log that captured bodies would
  become the very leak it exists to prevent — `test_the_log_never_stores_a_payload`
  pins that.

A request that was sent and then failed still counts as having left the machine,
and is still recorded.

The README's architecture section, refreshed against the tree.

*Every number is read out of the code rather than typed, and
`tests/check_readme_numbers.py` re-derives all of them - so these cannot
rot the way the previous set did.*

## Architecture

The app is one process; the only daemon is optional and off by default
(`shani-chronoa-daemon.service`, "Background mode", which runs your rules with
the window closed and never listens). `app/` is a package whose `application.py` defines
`ChronoaApplication(Gtk.Application)`, so the UI, the assistant and its tool
loop, and the senses scheduler are all one process with one main loop.
Anything that needs another process is an external engine, and each of those is
optional:

```
┌──────────────────────────────────────────────────────────┐
│  shani-chronoa — one GTK4 process, one main loop         │
├──────────────────────────────────────────────────────────┤
│                                                          │
│    GTK4 UI   ·   assistant + tool loop  ·   senses       │
│    settings  ·   consent checks         scheduler        │
│    transcript ·  tool dispatch           percepts        │
│    distilled router (prior only) ·  outcome model (flag) │
│                                                          │
└───────────────────────┬──────────────────────────────────┘
                          │ subprocess IPC — every skill is a child
                          │ process, so a bad one cannot take the
                          │ assistant down with it
       ┌──────────────────┴──────────────────┐
                          ▼                  ▼
           whisper.cpp        llama-server / Ollama   Piper TTS
              (STT)              (LLM)                  (TTS)
```

A turn is audio → whisper.cpp transcribes → the local LLM generates a response
(possibly calling skills) → espeak-ng or Piper speaks the reply.

**The tool loop is what the small model depends on, and it is measured.** All
190 schemas sent with every request is ~51,000 tokens — measured, by
serialising `tools.TOOLS` and dividing by `local_llm.CHARS_PER_TOKEN`, the 3
the tree actually uses — so the request is rejected before the model reads a
word.
`tool_select` narrows the offer to what a request could plausibly use. Measured
on llama.cpp/Qwen3-1.7B over the 68-case `tools/eval_cases.json`:

| config | score |
|---|---|
| every schema | **0/68** — the request overflows the context |
| `tool_select` | **67/68**, 12.6 s mean |

The single miss is instructive rather than a bug: *"explain what a black hole is
in two sentences"* once failed because the harness read `two` as arithmetic and
offered `web_search`. A length instruction is not a sum.

Three layers exist because each was measured earning its place, and two of them
are deliberately *not* defaults:

- **`select` beats `select+recover`** on both accuracy and speed, so recovering
  a call a model wrote as text is a fallback, not the main path.
- **Shrinking the schemas further made it worse** (52/62 against 56/62), so
  `COMPACT_TOOLS` is off. The obvious guess was wrong and the measurement
  overrode it.
- **An arriving cloud turn is announced** in the transcript. Privacy mode
  existing is not the same as a person knowing their sentence left.

`llama-server` and Ollama are interchangeable behind one `chat_message()`
interface, and a cloud provider (Anthropic, OpenAI, Gemini, Groq, OpenRouter,
opencode-zen, and keyless gateways) is reachable behind the same interface
**only** when privacy mode is off *and* `cloud-fallback-enabled` is on - which
are both the defaults, so a fresh install with no local model answers from the
cloud until one is installed or privacy mode is turned on. The MCP
server is a *second entry point to the same skill set*, started on demand by
`shani-chronoa-mcp`; it is not a service the running app depends on.

## Confinement

Every skill command goes through the sandbox executor, which takes `argv` and
inspects the resolved program rather than scanning a command string. That
ordering is load-bearing: `shlex.quote` wraps a program in single quotes but
does not strip `$`, a backtick or `\` out of the payload, so a blocklist that
matched on command *text* was defeated by argument data it never saw. On top
of it sit four layers:

- **Landlock (kernel 5.13+), fd-pinned.** This is the confinement that
  actually applies on hosts where bubblewrap cannot create user namespaces,
  and it is pinned to file descriptors rather than paths so a swapped symlink
  cannot redirect a rule to a different inode between the check and the open.
- **bubblewrap** is a declared dependency and does the filesystem isolation
  wherever user namespaces are available.
- **Per-origin profiles with enforced rlimits.** An unattended trigger action
  gets a stricter ceiling than a user-initiated one. No profile field can
  loosen a guard: the ceiling only tightens, no allowlist widens, and
  `RLIMIT_CPU`/`RLIMIT_AS` are applied with `setrlimit` rather than left as
  decorative config.
- **A seccomp filter, on by the person's decision** behind
  `sandbox-seccomp-enabled`, denying **28 syscalls** — the mount and new-mount
  API, `memfd_create`, the module and kexec calls, `bpf`, `perf_event_open`,
  `io_uring`, `ptrace` onto another process, `process_vm_readv`/`writev`,
  `pidfd_getfd`, `unshare`, `setns`, and `seccomp`/`prctl(PR_SET_SECCOMP)` so a
  command cannot widen or replace its own filter. The switch is there because a
  filter that denies one syscall too many breaks skills with no visible cause;
  a machine that cannot install the filter **refuses every command** rather
  than running it unfiltered.

An explicit `sh -c` stays reachable as a visible opt-in, and one containing
`$(`, a backtick or `${` is refused rather than guessed at.

## Channels

`shani-chronoa-bridge` carries messages from a chat channel to the assistant's
inbound gateway and prints the reply back. Two channels are implemented:
**Telegram** (Bot API long polling - the bridge dials out, so no public URL is
needed) and **WhatsApp** (a Cloud API webhook, the one adapter with a port,
looping back on `127.0.0.1` by default, every POST checked against
`X-Hub-Signature-256` before it is believed).

The bridge is a separate process with its own credentials
(`CHRONOA_TELEGRAM_TOKEN`, `CHRONOA_WHATSAPP_TOKEN`,
`CHRONOA_WHATSAPP_PHONE_NUMBER_ID`, `CHRONOA_WHATSAPP_VERIFY_TOKEN`,
`CHRONOA_WHATSAPP_APP_SECRET`); Chronoa never sees a token. A channel cannot
lower a gate: the text it submits goes through the window's own `_submit`, so
the same consent keys, whitelist and post-conditions apply, and each channel
is bounded (4,000 characters, 20 messages a minute) and ask-only unless it is
marked `:execute` in the `gateways` setting.

```
shani-chronoa-bridge telegram [--gateway NAME] [--once]
shani-chronoa-bridge whatsapp [--host 127.0.0.1] [--port 8765]
```

## Untrusted text

Everything the model reads or emits is treated as hostile, because most of it
arrived from somewhere the model does not control. Two passes run over the
messages on their way to a backend, and they are both transport savings, never
record that something was lost: `_history` and the transcript keep every byte.

- **Tool output is bounded, with spill-to-file.** `compression.compress()`
  elides an oversized tool result into a note that names the original size and
  writes the untruncated text under `<state dir>/tool-output/`, so an elision
  is recoverable. Every elision reports the size of the *original* result, so
  compressing a message twice cannot quietly under-report what it replaced.
  Past 8 MiB it stops spilling rather than trading a bounded context problem
  for an unbounded disk one, and degrades to "no path in the note" — which is
  still honest.
- **History is repaired before every request, and repair runs first.**
  `history_repair.clean_history()` runs before compression, and the order is
  not arbitrary: compression elides by position against the last
  `KEEP_RECENT_MESSAGES` (6), while a repair *adds* a message, so compressing
  first would charge a repair against a window it is about to invalidate.
  It sits in the assistant rather than in a backend because it is a property
  of the conversation, which means the cloud fallbacks get it too.
- **Approval is three stages, not a yes/no** — `permission`, `always`,
  `reject`. Each exists because the stage before it leaves something specific
  unsaid: what is about to happen, exactly what "always" would persist and for
  how long, and the fact that declining can carry a reason the model can act
  on. The reason travels beside the decision rather than inside it, and
  anything unrecognised is a rejection — including the empty answer that a
  dismissal, a timeout, or the absence of a presenter all produce. Escape
  takes the same path as pressing "no", and that mapping exists in exactly
  one place.
- **Secrets are redacted before any provider call.** Configured cloud keys are
  registered into the in-memory sanitiser at startup. The vault file itself
  stays absent from disk, because GSettings remains the single source of
  truth — a second copy would be a second thing to leak.

## Dependencies

See [`PKGBUILD`](PKGBUILD) for the full dependency list.

### Required

- `gtk4`, `python-gobject` — native UI
- `bubblewrap` — the skill sandbox, a hard `depends` in both manifests, and
  used wherever user namespaces are available. Without it a skill that
  promises isolation has no way to be isolated, and Chronoa refuses to run
  such a command rather than pretending it was confined; Landlock (kernel
  5.13+) is what confines on hosts where bubblewrap cannot create user
  namespaces.
- `tesseract` + `tesseract-data-eng` — the `ocr` sense, a hard `depends`
  on both sides. Both halves are required: the binary without language data
  cannot read anything, and `ocr` reports itself unavailable rather than
  returning empty text.

### Speech and language model

- **STT** — `whisper.cpp` on Debian (`DEBIAN/control` `Depends`), and
  `whisper-cpp` as an *optdepend* on Arch, absent from the in-repo
  `PKGBUILD` entirely.
- **TTS** — `piper-tts` on Debian. Declared nowhere on the Arch side, which
  ships `espeak-ng` as a hard `depends` and offers `rhvoice-language-english`
  as an optdepend instead.

> Piper TTS (like sherpa-onnx/kokoro) is a pinned download provisioned by the
> setup wizard, not a system package, so it is intentionally absent from both
> packaging manifests: `espeak-ng` (and `rhvoice-language-english` on Arch) is
> the always-present floor, and a chosen Piper voice layered on top of that
> floor. The `piper-voice` gsetting holds the one we reach for, once a voice
> has been provisioned; empty means "the default floor is enough".

- `llama-server` (via the `local_llm` user unit, port 8765) — the default
  local LLM runtime. `ollama` is also supported as an optdepend on Arch and
  undeclared on the Debian side. Default model is Qwen3: `qwen3:4b` on capable
  hardware, `qwen3:1.7b` on the lowest tier.
  `config.model` and `config.whisper_model` both default to `""`, which means
  auto-detect rather than pinning a name.
- `python-mcp` — needed only to run `shani-chronoa-mcp`; the MCP server is an
  optional second entry point, not part of the assistant itself
- a local **vision** model — a llama.cpp vision model with its projector,
  served by `local_vision` on `127.0.0.1:8767`. Chosen independently of the
  text model, because a text model has no vision tower; see
  `chronoa-config set vision-model`.

## Installation

Chronoa is packaged for both Arch (PKGBUILD) and Debian (DEBIAN)
within this repository.

### Arch

```bash
# The PKGBUILD lives in shani-pkgbuilds, not in this repository.
git clone https://github.com/shani8dev/shani-pkgbuilds
cd shani-pkgbuilds/shani-chronoa
makepkg -si
```

### Debian

```bash
# usr/ and DEBIAN/ are the package; dpkg-deb builds it (notes: docs/packaging-debian.md)
mkdir -p build/deb && cp -r usr DEBIAN build/deb/
find build/deb -name __pycache__ -prune -exec rm -rf {} +
dpkg-deb --root-owner-group --build build/deb shani-chronoa.deb
sudo apt install ./shani-chronoa.deb
```

## Configuration

Chronoa is configured through GSettings (dconf), consistent with the
rest of Shani OS. The schema id is `org.shani.chronoa`:

```bash
# List all Chronoa keys
dconf dump /org/shani/chronoa/

# Example: change the wake phrase
gsettings set org.shani.chronoa wake-phrase "hey computer"

# Example: select a Piper voice
gsettings set org.shani.chronoa piper-voice "en_US-lessac-medium"
```

Both key names above (`wake-phrase`, `piper-voice`) exist in the schema,
and so do the three that let you override the models (`model`,
`whisper-model`, `vision-model`), all defaulting to `""`.

### Consent keys

Each sense is granted separately, so "may I remember things?" and "may I
look at your screen?" stay independent questions. The key is always
`<sense-name>-sense-enabled`:

| Key | Default | Grants |
|---|---|---|
| `memory-sense-enabled` | `true` | keeping durable notes across sessions |
| `vision-sense-enabled` | `false` | capturing and describing the screen |
| `hearing-sense-enabled` | `false` | turning an utterance into a percept |
| `ocr-sense-enabled` | `true` | reading text out of images |
| `filesystem-sense-enabled` | `true` | reading files you name, inside `$HOME` |
| `web-sense-enabled` | `false` | fetching pages (also needs privacy mode off) |
| `input-control-enabled` | `true` | pointer, clicks and typing |
| `vision-model` | `""` | pins the local vision model; empty auto-selects by hardware |

```bash
# the same keys, without a GUI
shani-chronoa-sense enable vision
shani-chronoa-sense disable web
shani-chronoa-sense list          # shows what is permitted and why not
```

## Development

Chronoa is packaged for Arch (PKGBUILD) and Debian (DEBIAN) — there is
no pip-installable `setup.py`/`pyproject.toml` in this repo. To run from
source:

```bash
cd usr/lib/shani-chronoa
PYTHONPATH=. python3 -m shani_chronoa.app
```

**Do not run bare `pytest`.** Without `XDG_STATE_HOME` set, a full run writes
fixture data into your real `~/.local/state` and `~/.local/share`, because
`skills/timer.py` resolves its store from `XDG_STATE_HOME` and falls back to
`~/.local/state`. Use temp dirs:

```bash
XDG_STATE_HOME=$(mktemp -d) XDG_DATA_HOME=$(mktemp -d) PYTHONDONTWRITEBYTECODE=1 pytest
```

`PYTHONDONTWRITEBYTECODE=1` is not optional either: a stray `.pyc` in the
package tree fails `test_no_pycache_in_packaged_payload` on the *next* run,
and it is the previous run that put it there. If a packaging test goes red,
check whether the bytecode is yours before assuming the repo is broken.

Current state: **4911 passed, 36 skipped, 11 failed** (2026-10-04). All 11 are
outside the learning and routing layers: four read a `PKGBUILD` path that lives
in `shani-pkgbuilds/` rather than this repo, two assert dependencies the
in-repo manifest is not the source of, one reads `solve_math.sp` after the
`sympy`→`symengine` swap, two are timer notifications, and two are environment
(`mtr` needs privileges the dev box lacks, and the GTK clipboard is empty in a
headless session). Numbers here are from a real run — if you change one, run it.

## Verifying the learning layers for real

The unit suite cannot answer "does it learn", so two things exist that can:

```bash
# Distil whatever model is configured and print what was learned.
# No model? It says so, and says why, rather than training from nothing.
XDG_STATE_HOME=$(mktemp -d) python3 tools/distill_run.py --fresh

# The real thing, on a booted Shani OS slot against a real local model.
# Needs --repo-pkg=llama-cpp and the model cache bound at /mnt/llm-models;
# slot-tests/chronoa-distill.sh in shani-testbed prints the invocation.
```

The second one is the only place the distillation question can be answered,
because a stubbed teacher cannot. It also runs the *negative* control — the
one-request-per-skill corpus — and requires that corpus to be **refused**, so a
gate that can no longer say no shows up as a failure rather than as a pass.

For the outcome model, the numbers are printed rather than asserted:

```bash
PYTHONPATH=usr/lib/shani-chronoa python3 -c \
  "from shani_chronoa import learning; print(learning.render_outcome(learning.train_and_report()))"
```

It reports accuracy *and* each verdict's recall lift and precision lift against
its own base rate, because the majority class is 94% and a model that learned
nothing scores 94%.

## Verification

Per the Shani OS contribution guide, changes are verified by running the
real thing, not by reading the diff:

```bash
# Syntax-check every module you touched
python3 -m py_compile usr/lib/shani-chronoa/shani_chronoa/*.py usr/lib/shani-chronoa/shani_chronoa/skills/*.py

# Run the test suite (tests/ covers config/GSettings, the sandbox argv
# policy, the senses registry and scheduler, the percept store, triggers,
# the egress privacy alarm, history repair, and packaging)
XDG_STATE_HOME=$(mktemp -d) XDG_DATA_HOME=$(mktemp -d) PYTHONDONTWRITEBYTECODE=1 pytest
```

`py_compile` catches syntax and import-time errors but is not sufficient
alone — the chat pipeline has shipped dead code that only a real run
surfaced. For anything touching the STT/LLM/TTS pipeline, run Chronoa for
real with a microphone and speakers rather than trusting the unit tests.

Constructing a GTK widget is not the same as it being legible: three separate
bugs in this UI (`hwmon` and `thermalgrid` shown to users as module names,
reply markdown rendered as literal `**38G**`, body text too close to the
background on a light theme) all passed a suite that built the widgets and
walked the tree. `render_ui.py` in the repo root renders the main, empty,
settings and help windows to a PNG — measure the pixels, don't trust a
description of them. The measurements behind those fixes are in
[`AGENTS.md`](AGENTS.md).

## License

[`LICENSE`](LICENSE) is present.