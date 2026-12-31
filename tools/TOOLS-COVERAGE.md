# Tool coverage: what `shani-tools*` ships that nothing calls

The answer to "which of the tools these three packages ship does no skill
or sense invoke", computed by `tools/audit_tool_packages.py` rather than by
reading a package list.

Run it from the repo root:

```bash
python3 tools/audit_tool_packages.py .
```

It resolves argv[0] and `shutil.which()` arguments out of the **AST**, not
by tokenising text. Three earlier versions of this were wrong and each
reported a real tool as a gap: a `tr`-based tokenizer left `` `tldr` `` and
`[usb-devices,` as tokens; matching all string literals matched the
`capability.py` allow-list; and argv-only missed module constants like
`_WHOIS = "whois"`. It errs toward a false gap rather than a false "used",
because a false gap costs one look and a false "used" costs a shipped
reader that never runs.

**As of 2026-10-10: 86 shipped commands that nothing invokes.** Most of them
are *correctly* unused. The point of this file is that the next survey
should be a diff against it rather than a re-derivation, so the verdicts
below are the record.

## Measured as duplicates — leave them unused

Each of these is on the image, and each is answered by something that reads
the kernel directly and is therefore both faster and more informative. The
measurements are from a real `@blue` slot and this dev box.

| command | answered by | why the command is the worse reader |
|---|---|---|
| `sensors` | `temperatures` → the `hwmon` sense | the sense read **two** fans at 3100 RPM with a per-fan *stopped* flag and the PWM enable meaning (`pwm1: 100% (255/255), enable 2 - automatic`); `sensors -j` returned **one** fan (`{'fan1_input': 3300.0}`) and nothing about PWM |
| `ethtool` | the `network` sense | reads `speed` and `duplex` from `/sys/class/net/<if>/`, so no process spawn; `interface_counters`' own docstring already points at the sense for link-vs-traffic |
| `vnstat` | `data_usage` | already invoked |
| `nmap` | `scan_network` | already invoked |
| `tree`, `inxi`, `fastfetch`, `btop`, `nvtop`, `ncdu` | `directory_tree`, `system_info`, `disk_usage` | `/proc` and `df`/`du`, on purpose, because these binaries can be absent on a minimal image |

`sensors` is the sharpest of these: it is the one command whose *own* output
looks strictly better than what we use, and it is not.

## Deliberately not built

| command | why |
|---|---|
| `strace` | tracing a process is not the fixed-whitelist's job. Used once for measurement (`strace -p`) and never by a skill |
| `hdparm` | needs root, and its answers are SMART's job — `disk_health` reads that |
| `telnet`, `ftp` | cleartext credentials over a socket |
| `cloudflared`, `caddy` | they open an **inbound** connection from the internet to this machine. Nothing here should do that |
| `zsync`, `nbdkit`, `gobuster` | no question a desktop user asks |
| `socat` port-forward | every skill here is a bounded subprocess with a post-condition; a listener is a *persistent process*, which is a lifecycle decision belonging to a person — the same reasoning that left `sing` without a surface |

## Wiring traps found while measuring, worth keeping

- **`unar` is not the universal reader its packaging suggests.** `arj`,
  `unar` and `lsar` all have `_PACKAGE_HINTS` entries and **no caller**. On a
  real `.arj` created by `arj`: `7z l` 0, `arj l` 0, `lsar` 0, **`unar -l` 1**.
  A routing rule built on `unar` fails on exactly the inputs it was added for.
- **Every reader takes a different listing flag**, and the wrong spelling
  exits non-zero with *no output* — indistinguishable from "unreadable":
  `unzip -l`, `7z l` (bare subcommand), `bsdtar -tf`.
- **Only `zcat` reads gzip** in the decompressor family on the image:
  `lzcat`, `unlzma` and `xzcat` all exit 1 on a `.gz` and `bzcat` exits 2 —
  correctly, because it is the wrong format for them.
- **`inxi` is not getopt-style**: `--no-color` exits 22 with "Unsupported
  option"; the flag is `-C`.
- **`capinfos` is not on either image.** It comes from `wireshark-cli`, and
  the presence check reports it absent, so no reader should route to it.

## The asymmetry no slot run sees

**Three of the four parser bugs found on 2026-10-10 came from reading lsof's
output as an unprivileged user, which a slot never does.** A slot runs as root
inside `systemd-nspawn`, so every `lsof` there returns readable paths and rc=0
with no warnings - measured, 3,893 lines and an empty stderr. Here, as a user:

    COMMAND PID USER   FD      TYPE DEVICE SIZE/OFF NODE NAME
    systemd   1 root  cwd   unknown        /proc/1/cwd (readlink: Permission denied)

Four rows, every one with the real name replaced by the unreadable path, and
**the gap between `PID` and `USER` collapsed to a single space** because pid 1
is short. Two shapes the slot cannot produce, and both changed the answer.

The same asymmetry is why `timestamps` differ: the `@blue` `sar` header is
24-hour (`06:40:39 CPU`), this box is 12-hour (`12:55:13 PM CPU`), so a column
alignment fixed on one distribution broke on the other while the slot-shaped
test suite stayed green. **`tools/probe_skills_on_host.py` is the thing that
closes this gap** - it dispatches each shipped skill here, as a user, and a
green run there is not evidence about here.

Rule worth keeping: **a test fixture captured from a root session is a fixture
that cannot see what an unprivileged read produces.**

## Built from this survey

| skill | command | what the current one could not answer |
|---|---|---|
| `backup_status` | `restic` | whether there is an off-machine backup at all |
| `bandwidth_to_host` | `iperf3` | speed to *another* machine, not the internet |
| `open_files` | `lsof` | which program has a **file** open — `/proc/net/tcp` has no answer for a file |
| `system_history` | `sar` | what the machine was doing *earlier*, which no live reading can say |
| `dns_lookup` | `delv` | the DNSSEC verdict (", fully validated") |
| `disk_layout` | `lsblk --json` | **how the disk is partitioned** — see below |
| `binary_hardening` | `readelf -W` | **whether a binary is hardened** — see below |
| `autostart_entries` | `.desktop` files, `systemctl --user`, `crontab` | **what starts by itself** — see below |
| `disk_activity`, `cpu_per_core`, `cpu_frequency`, `inspect_binary`, `process_detail`, `download_file`, `sync_folder`, `check_port`, `list_archive`, `extract_archive`, `vcs_status` | `iostat`, `mpstat`, `cpupower`, `readelf`, `/proc`, `curl`, `rsync`, `nc`, stdlib+7z, stdlib+7z, `git`/`svn`/`hg` | — |

### `disk_layout`, and why `lsblk` and not the partition tools (2026-10-11)

`storage` reads `/sys/block` and **deliberately discards partitions**
(`_is_physical()` drops anything with a parent). That filter is right for "how
many disks and how are they wearing" and it left one question with no answer
anywhere: **"how is my disk partitioned?"** `filesystems` answers what is
*mounted*, `storage` answers what is *wearing*, and on a blue-green machine the
layout itself — which partition holds the slots — is the question somebody has.

**`sgdisk`/`gdisk` are the partition-table tools and both need root.** Measured
here: `sudo -n sgdisk -p /dev/nvme0n1` answers `sudo: interactive
authentication is required` and, being under `sudo`, **still exits 0**. An exit
code of 0 with a refusal on stderr is exactly the contract this file refuses to
reason about, and the GPT table is the one thing a desktop user cannot read
unprivileged anyway. `lsblk --json` reads the same kernel tree, needs no
privilege, and returns the *nested* tree.

Three measurements decided the shape, and each is a thing reading would have got
wrong:

- **The tree is four levels deep, not three.** Real: `nvme0n1` → `p3`
  (`crypto_LUKS`) → `dm_crypt-0` → `ubuntu--vg-ubuntu--lv` → `/`. A parser
  assuming disk → partition → mount reports the root filesystem as *unmounted*.
- **32 of 33 block devices here are `loop`** (the immutable snap images), so
  `lsblk`'s raw output buries the answer. They are hidden and **counted** — "1
  disk" and "1 disk plus 32 loops I did not print" are different claims.
- **A partition's GPT type GUID is what it was *created* as, not what it holds.**
  Measured: `nvme0n1p3` carries `0fc63daf-…` — which genuinely **is** "Linux
  filesystem" — while its `fstype` is `crypto_LUKS`. Printing the GUID beside
  that reads as a contradiction and is not one, so a disagreeing pair is reported
  as both, and an *unknown* GUID is printed as the GUID rather than guessed at.
  Every name in the table was checked against
  `https://en.wikipedia.org/wiki/GUID_Partition_Table`, and the test asserts the
  shape of every entry — which caught a genuine transcription error
  (`…bfd50179dac`, 11 characters where 12 were required).

**Verified on real Shani OS and on a real firmware boot, separately.** On `@blue`
through `execute_tool_outcome` (the sandboxed child a model's call uses):
**10 pass, 0 fail**. The consent grant is confirmed **in a second process**,
because a grant the writer reads back as `true` and a child does not is
indistinguishable from one never made — and the probe hit exactly that: the
check's own first version passed a Python `True` where `ChronoaConfig.set()`
takes the **string** `"true"` (`value == "true"`), so it wrote `false` and read
back `False`. The gate was working; the check was writing the opposite of what
it asked for.

**What nspawn cannot show, stated rather than guessed:** the partition labels.
Measured on the slot, `nvme0n1` and its three partitions exist while every
`fstype`, `partlabel` and `parttype` is `None` — the slot's `/dev` is a
loop-attached image, so the btrfs subvolumes are invisible until a real boot.
`vmspawn` boots OVMF for real but is **console-only**, so it cannot run `lsblk`
in the guest. What a real boot *does* settle: the firmware menu reports
`shanios-blue (Active)` and `shanios-green (Candidate)`, agreeing with what
`boot_report` independently reads from the slot's own `bootctl list`. Two
systems, one answer. **`vmspawn`'s TPM does not come up on this dev box**
(`swtpm: Could not send response: Permission denied`, QMP dropped in feature
probing, VM exits in 3 s), so the measurement to take is `--tpm=no`; this skill
needs no TPM.

`38 tests`, **13/13 mutations confirmed to fail** — and one of them exposed a
test that could not fail: the "no size prints `0 B`" guard asserted the absence
of `"0 B"` and `"0.0B"` while `_human(0)` renders **`0B`**, so restoring the
defect left the suite green. The assertion now tests what the function actually
renders. `shani-testbed`'s `tests/chronoa-disk-layout-results.sh` proves the
slot-test can go red (5/5), and its first version reported four greens that
could not have gone red — the probe had no compiled schema, so consent was
permanently shut and every output assertion was unreachable.

**One honest caveat about the audit number.** `audit_tool_packages.py` counts
only what the three `shani-tools*` packages ship, and this skill uses **none**
of them: `lsblk` is `util-linux`, on every image, with no relationship to those
packages. So the count is unchanged at **79** and this work is invisible to it
— which is the correct shape of the report rather than a gap in it. The survey's
question is "what do *these three packages* ship that nothing calls", and the
honest way to answer it when the gap is elsewhere is to say so here instead of
letting a skill appear to have closed a shipped-command gap when it did not.

### `binary_hardening`, and the four ways a PIE answer goes wrong (2026-10-11)

`inspect_binary` answers architecture, libraries and interpreter — the
questions a *broken* executable raises. Nothing answered the one that decides
whether an unknown download is worth running: **is it hardened?** Five
properties, each of which turns a class of exploit off: PIE, RELRO, full RELRO
(`BIND_NOW`), stack canary, no-execute stack.

`eu-elflint` (elfutils) is on the unused list and is the purpose-built tool, but
it is **absent from this dev box** — so the reader is `readelf -W`, which is
present on both images and is what the skill's own module docstring names as the
alternative. Four parsing traps, each measured on a real binary rather than
inferred, and each of which a parser written from the common case gets wrong:

- **A PIE executable and a shared object are both `DYN`.** Measured:
  `/bin/ls` is `DYN (Position-Independent Executable file)` and `libc.so.6` is
  `DYN (Shared object file)`; only the parenthesised text separates them.
  Asking "is the header word DYN" calls every library a position-independent
  *executable*.
- **`Type: EXEC` is the no-PIE case**, and it is common: measured on
  `/usr/bin/python3` and `/usr/bin/gcc` here. `not PIE` is a real, frequent
  answer, so the property needs to be able to say no.
- **A missing `GNU_STACK` segment is not an executable stack.** A `gcc -c`
  object has no program headers at all; measured, that is `Type: REL` with
  zero `GNU_STACK` lines. Reporting "NX off" about a file that is not executed
  yet — and whose next link step sets it — is the confident wrong answer, so
  "no segment" and "segment without `E`" are kept as different verdicts.
- **The canary is an UNDEFINED import.** `/bin/ls` carries
  `__stack_chk_fail@GLIBC_2.4` as `UND`, because the check lives in libc. The
  obvious `.symtab` route (or requiring a *defined* symbol) misses every
  dynamically linked binary on Arch.

**Verified on real Shani OS, through the real dispatch path: 5 pass, 0 fail,
rc=0**, with each property cross-checked against `readelf` run on that image —
so the skill cannot agree with itself while being wrong about the machine. The
three **compiled controls** (`-no-pie`, `-z execstack`, `-c`) SKIP there, for an
honest named reason: **Shani OS ships no C compiler**, the same fact
`chronoa-driver-tools.sh` already measures, and a control that cannot be built is
a SKIP naming its cause rather than a silent pass.

`27 tests`, **13/13 mutations caught** — two of which had to be re-aimed, and
both re-aimings are the lesson rather than an inconvenience. A check can only
fail on a value the data actually takes: the first two targets were aimed at
`/usr/bin/env`, which measures as **fully hardened**, so a build that decides PIE
from the header word reaches the same answer and there is nothing to disagree
with. The controls exist precisely because they are the other value. And the
relocatable check looked only for the absence of the words "NOT hardened" — a
crash inside the sandboxed child arrives as a **traceback**, carrying neither
those words nor a `(dispatch raised` prefix, so a build that could not answer a
`.o` file *at all* scored as a PASS.

`tests/chronoa-binary-hardening-results.sh` (6/6, each a real discrimination)
also found a harness defect worth its own note: a probe that raised used to
**leave the mutated file in place**, so the next scenario mutated an
already-broken build and reported a `TypeError` as though it were a defect in
the shipped skill. The restore is now unconditional and happens *before* the
verdict is judged.
## The matrices predate the last depends change (measured 2026-10-10)

**Five commands in `shani-tools-extra` are declared by the PKGBUILD but the
matrices on disk cannot say whether they land, because the images they describe
were built before they were added.**

| image | `image_version` | matrix generated |
|---|---|---|
| GNOME  | `20260925` | 2026-10-09T17:30:53Z |
| Plasma | `20260922` | 2026-10-09T18:21:55Z |

`shani-pkgbuilds` commit `173a759` landed at **2026-10-08T23:22Z** - roughly two
weeks *after* both images - and its diff to `shani-tools-extra/PKGBUILD` is:

    -pkgrel=13
    +pkgrel=15
    +    playerctl
    +    brightnessctl
    +    wl-clipboard
    +    grim
    +    slurp

So the matrix is recent in *file* mtime and stale in *content*: it was copied on
2026-10-09 but generated from an image whose package set predates the commit.
**A matrix's `generated` timestamp is not evidence about which packages the
current PKGBUILDs ship - `image_version` is.**

The 16 packages absent from both matrices, and what each case actually is:

| package | declared in | verdict |
|---|---|---|
| `playerctl`, `brightnessctl`, `wl-clipboard`, `grim`, `slurp` | `shani-tools-extra` (added 2026-10-08) | **unmeasurable from these matrices** - added after both images were built |
| `gptfdisk`, `btop`, `NVTOP`, `iotop`, `hdparm`, `cabextract` | `shani-tools-extra` | absent from images older than the current PKGBUILD; needs a fresh image to judge |
| `bsd-games` | `shani-tools` | not a question a desktop user asks |
| `nbd`, `wireshark-cli`, `gobuster` | `shani-tools-network` | `capinfos`/`editcap` absent for this reason - already recorded above |

**What survives the staleness: `grim` is a downgrade regardless of whether it
ships, and the reason is a fact about compositors rather than about which box it
was measured on.** `grim` implements `wlr-screencopy-unstable-v1`, which only
wlroots compositors (Sway, Hyprland, river) provide. Neither GNOME's Mutter nor
KDE's KWin is wlroots, so `grim` fails on both images by construction - measured
here as `compositor doesn't support wlr-screencopy-unstable-v1` (rc=1), which is
the same answer a real desktop gives. **The verdict holds on a stronger basis
than the matrix that was first used to reach it.**

The GNOME screenshot path was measured properly rather than assumed, and it is
the interesting half of this:

- `gnome-screenshot -f out.png` - **rc=124, no file**, after
  `Unable to use GNOME Shell's builtin screenshot interface, resorting to
  fallback X11` and `Unable to capture a screenshot of any window`.
- `org.gnome.Shell.Screenshot` on the session bus - **`AccessDenied: Screenshot
  is not allowed`**, because that service is behind a *bus-name allowlist*
  (`checkInvocation` throws `ACCESS_DENIED` for a sender not in it). Read out of
  `libshell-18.so`; the guard is a `_isSenderAllowed` check against watched
  well-known names, so a shell spawned by an assistant is not on it.
- `org.freedesktop.portal.Desktop` Screenshot - **works**: response
  `(0, {'uri': 'file:///.../Pictures/Screenshot.png'})`, and the file is a real
  1920x1080 RGBA PNG of 207,949 bytes. It is asynchronous (a request handle,
  then the `Request::Response` signal), so a caller must run a main loop.
- **But `xdg-desktop-portal` is on neither matrix either**, so this cannot be
  assumed to ship.

`screenshot` and `qr_code` already delegate to `screengrab.capture_screen()`,
which has its own backend chain (`grim`, then `gnome-screenshot`, then
`spectacle`, then XWD) - so there is **no gap to fill here** and the measurement
above is the reason to leave it alone. Building a second capture skill against
a portal that is not on the image would have been the confidently-wrong answer.

### `autostart_entries`: three of the four ways a machine runs something unasked (2026-10-11)

`list_services` covers systemd **system** units. The other three surfaces had no
answer anywhere in the tree, and the question behind them is the one a person
asks when something is running that they did not start.

**It is also the gap Chronoa caused itself.** `application.py`'s `_sync_autostart()`
creates and removes an entry in `~/.config/autostart` when the auto-start setting
is toggled — so the app *wrote* autostart entries and nothing here could *read one
back*. The setting and its effect were never visible together.

Four measured facts off a real `@blue` slot, each of which is a way a confident
wrong answer gets produced:

- **`OnlyShowIn=GNOME;Unity;` is a list.** Read as a boolean it matches the
  desktops it excludes. `NotShowIn=KDE;GNOME;Cinnamon;` is the opt-out the first
  is not, and both present together suppresses everywhere.
- **`Hidden=true`** is a fact *in the file*, so it is decidable with no outside
  information — which is exactly why it must not be lumped with the entries that
  need the desktop.
- **`Type=Link` has no `Exec` of its own**, and **Chronoa's own autostart entry is
  a `Type=Link` symlink**. A row built from `Exec` prints an empty column for the
  single entry a person most wants to see.
- **`XDG_CURRENT_DESKTOP` is unset in a slot**, so the filter cannot be applied.
  Measured on `@blue`: **7 start, 0 suppressed, 9 cannot be told** — a third
  verdict, because guessing the desktop would produce 16 confident wrong answers.

**One thing deliberately *not* parsed.** Timers were going to come from
`systemctl --user list-timers`, whose first column is a *timestamp* — column 0
reads `Mon` as a timer's name. It could not be measured (a slot has no user
session bus to produce a row at all), so rather than pick a column index without
seeing the output, both halves read `list-unit-files`, whose `NAME STATE PRESET`
shape *was* measured. A timer that exists only as a scheduled trigger and not as
an enabled unit file is therefore not listed; that limit is stated in the module
rather than hidden behind a parser nobody ran.

**The user directory is resolved through `files.config_home()`** — the same
function the app uses, not a literal `~/.config/autostart`. They agree today, but
the app honours `XDG_CONFIG_HOME` and a literal does not, so a user whose config
lives elsewhere would be shown an empty directory while the entry Chronoa wrote
sat in it. Verified on the image with `XDG_CONFIG_HOME` pointed elsewhere.

34 tests, 10 mutations caught. One survivor was a test that could not fail: the
`Type=Link` row test recomputed the fallback string itself, so it asserted on its
own expression while the mutated line in `_describe()` stayed green. `_what_for()`
is now the one place that decides, and the test calls it.

**The audit count is unchanged at 79, and honestly so:** this skill reads
`.desktop` files and `systemctl`, neither of which any `shani-tools*` package
ships. The survey asks what those three packages provide that nothing calls.
