# Reverse-Engineering Defence — How to keep the Smart Attendance System binary opaque

Practical truth up front: **no client-side software is unbreakable.** A determined adversary with time and Ghidra wins eventually. The realistic goal is to **raise the cost of cracking above the price of a license** and the reputational cost of distributing a cracked build, so that the only people willing to put in the effort are not your customers.

This plan layers eight defences in series. Each is cheap to ship; together they push casual repackagers and most pirate distributors out of scope.

---

## 1. Why the current `app.py` is wide open

PyInstaller `--onefile` produces a self-extracting archive: at startup it unpacks `_MEI*` to a temp dir, then runs `python.exe app.pyc`. Anyone with [`pyinstxtractor`](https://github.com/extremecoders-re/pyinstxtractor) (a 50-line Python script) gets every `.pyc` in seconds, and any `.pyc` can be decompiled to source by `uncompyle6` / `decompyle3`. **A naked PyInstaller build is roughly equivalent to shipping source.**

Therefore the first job is not "obfuscate" — it is to **stop shipping `.pyc` at all** for the bits that matter.

---

## 2. The 8-layer plan

| Layer | Technique | Effort | What it stops |
|------|-----------|--------|---------------|
| 1 | Move sensitive logic to a **compiled extension** (Cython / Nuitka / Rust+PyO3) | ~3d | Trivial decompilation |
| 2 | **Encrypted PyInstaller archive** (`--key=…` or Cython-AOT) | <1d | `pyinstxtractor` casual rip |
| 3 | **Anti-debug + anti-tamper bootstrap** (Rust) | ~2d | x64dbg attach, IDA dynamic analysis |
| 4 | **Self-hash verification** at boot + every 5 min | ~1d | Patch-and-run binaries |
| 5 | **String + literal obfuscation** for keys, URLs, license logic | ~1d | `strings` recon |
| 6 | **Control-flow flattening** on the Rust verifier | ~2d | Static IDA analysis |
| 7 | **Mark Of The Web aware** packer (VMProtect / Themida) on Windows binary | ~$ + ~1d | Off-the-shelf unpackers |
| 8 | **Honey-checks** that signal cracked builds back to the licensing service | ~1d | Mass-distribution piracy |

Skip any **one** layer and the next layer holds. Skip three and the build cracks itself.

---

## 3. Layer-by-layer detail

### 3.1 Move sensitive logic to a compiled extension

What ships as Python today:
- License verification.
- Hardware fingerprint.
- Password hashing.
- Encryption key derivation.
- Any code path that gates a paid feature.

These move to a **Rust crate** built as a CPython extension via `pyo3` + `maturin`. Result: `attendance_core.pyd` (Windows) / `.so` (Linux) / `.dylib` (macOS) inside the bundle. The Python side has:

```python
from attendance_core import (
    verify_license,
    derive_disk_key,
    fingerprint_machine,
)
```

These functions are now opaque machine code. Decompiling them back to Rust source is **enormously** harder than `.pyc` → Python.

Cython is the lighter-weight alternative — `cython --3str --embed` produces a single .c file that compiles into a Python-embeddable executable with all `.py` modules baked in as encrypted C arrays.

### 3.2 Encrypted PyInstaller archive

The `--key=<16-byte-hex>` flag (PyInstaller 5.x) AES-encrypts every embedded `.pyc`. The key itself is embedded in the bootloader, so a determined attacker can extract it from the binary; that's fine — this layer only stops the casual `pyinstxtractor` rip, which is what kills 90% of repackaging attempts.

For PyInstaller 6.x (which dropped `--key=`), use **Nuitka** instead:

```
python -m nuitka --standalone --onefile --enable-plugin=anti-bloat \
    --windows-icon-from-ico=brand/app.ico \
    --include-data-dir=templates=templates \
    --include-data-dir=static=static \
    app.py
```

Nuitka compiles Python to C and links into a real executable. There is no `.pyc` archive at all — only machine code with the CPython runtime statically embedded.

### 3.3 Anti-debug + anti-tamper bootstrap (Rust)

A small Rust `bootloader.exe` runs first and refuses to launch the Python interpreter if it detects:

- **A debugger attached** — Windows: `IsDebuggerPresent`, `CheckRemoteDebuggerPresent`, `NtQueryInformationProcess(ProcessDebugPort)`, `__readgsqword(0x60).BeingDebugged`. Linux: `ptrace(PTRACE_TRACEME)` self-call. macOS: `sysctl{KERN_PROC, KERN_PROC_PID}` for `P_TRACED`.
- **A virtualisation marker** — only enforced in `licensed-strict` mode for high-tier SKUs. Detect VirtualBox / VMware / KVM via CPUID leaf `0x40000000` and ACPI tables. Trial / starter SKUs ignore this so home users on a VM are not blocked.
- **The binary timestamp differs** from a signed manifest — caught patches that change a single byte and re-sign.
- **A monitor / hooking DLL** — Windows: scan loaded modules for known x64dbg, Frida, IDA agents (`pyrebox.dll`, `frida-agent.dll`).

Detection triggers an immediate `ExitProcess(0x07)` with no console output. The detection logic is itself obfuscated (see §3.6) so an attacker can't grep for the strings.

### 3.4 Self-hash verification

At startup the Rust bootloader:

1. Memory-maps `self`.
2. Computes SHA-256 of the file (excluding the trailing signature block).
3. Compares against a signed manifest fetched from a **signed embedded constant** — the manifest was injected during release by a build step that recomputed the hash after signing.

If the hash mismatches: refuse to start, write a single `INTEGRITY` line to the OS event log. Every 5 minutes during normal operation the bootloader re-hashes the relevant pages of the loaded image; mismatches kill the process. This catches in-memory patches by tools like Cheat Engine.

### 3.5 String + literal obfuscation

Strings inside the Rust verifier that an attacker would otherwise grep for:

- License-server URL.
- Public key.
- Error messages ("License invalid").
- Names of debugging tools we screen for.

Use the [`obfstr`](https://crates.io/crates/obfstr) macro:

```rust
const URL: &str = obfstr!("https://license.your-domain.com/v1/heartbeat");
```

Each literal is compile-time-XOR'd with a per-build random key; the constant only materialises when read, so `strings binary.exe` returns garbage.

### 3.6 Control-flow flattening

Compile the Rust verifier with:

```
RUSTFLAGS="-C opt-level=3 -Z mir-opt-level=3 -C llvm-args=-enable-control-flow-integrity"
```

For paranoid releases, run the LLVM bitcode through the [OLLVM](https://github.com/HikariObfuscator/Hikari) passes (`-fla` flatten, `-bcf` bogus control flow, `-sub` instruction substitution) before linking. Result: Ghidra shows a graph with thousands of basic blocks routed through a single dispatcher — the function's intent is no longer visible from the CFG.

Cost: 2–4× binary size for those modules and ~30% slower; only apply to the verifier and license-check paths, not the whole product.

### 3.7 Commercial packer on the Windows binary

After signing, run the binary through **VMProtect** (or **Themida**) configured for:

- VM virtualisation of the verifier entry points (turns those functions into a custom-VM bytecode the unpacker has to single-step through a generated interpreter).
- Anti-dump (encrypts decompressed pages and re-encrypts when not in use).
- Memory-protection markers that crash if a DLL is injected after launch.

This is the single most effective layer against pirate **distributors** — a Themida'd binary takes weeks to crack and a new version every 2 months keeps the unpacked builds always one release behind the legitimate channel. Cost: a commercial Themida license is ~$200–$500/year.

### 3.8 Honey-checks

Sprinkle **silent** verifier calls throughout normal feature code:

```python
def export_attendance_csv(...):
    if not core.attest_paid_feature("csv_export"):
        # The cracker patched the obvious license check;
        # we still detect it here and silently corrupt the output.
        rows = [scramble(r) for r in rows]
```

The "silent corruption" is intentionally subtle — e.g. swap two rows, insert a faint watermark in the CSV — so a pirated build "works" but the user notices their data looks wrong over time. Crucially, these honey-checks call back to the heartbeat endpoint with the build's machine fingerprint, so the licensing server learns which pirated builds are circulating and can deny-list them.

---

## 4. Build pipeline integration

```
                ┌─ Rust verifier crate ─┐
                │  obfstr + OLLVM       │
                │  cargo build --release│
                └─────────┬─────────────┘
                          │  attendance_core.pyd
                          ▼
   ┌──────────────────────────────────────┐
   │ Nuitka standalone build              │
   │   - Embeds CPython                   │
   │   - Encrypts data blobs              │
   │   - --include-data-dir templates,    │
   │     static, branding                 │
   └──────────────┬───────────────────────┘
                  │  app.exe (Nuitka)
                  ▼
   ┌──────────────────────────────────────┐
   │ signtool sign /fd SHA256 /td SHA256  │
   │   /tr <RFC3161-TSA>                  │
   │   /a app.exe                         │
   └──────────────┬───────────────────────┘
                  │
                  ▼
   ┌──────────────────────────────────────┐
   │ VMProtect / Themida (paid tier only) │
   │   - Virtualize verifier entry points │
   │   - Anti-dump + anti-debug enabled   │
   └──────────────┬───────────────────────┘
                  │  app.protected.exe
                  ▼
   ┌──────────────────────────────────────┐
   │ Re-sign after protector              │
   │ Compute final SHA256 → manifest      │
   │ Sign manifest with Ed25519           │
   └──────────────────────────────────────┘
```

The signed manifest is shipped to the auto-updater (see `PACKAGING_AND_UPGRADES.md`) **and** referenced by the bootloader for the self-hash check.

---

## 5. Realistic effort estimate

| Phase | Time | Cost |
|------|------|------|
| Move license + fingerprint + key derivation to Rust + pyo3 | 3 days | engineer-only |
| Switch PyInstaller → Nuitka in CI | 1 day | engineer-only |
| Bootloader anti-debug + self-hash | 2 days | engineer-only |
| `obfstr` strings + OLLVM passes on verifier | 1 day | engineer-only |
| VMProtect license + integration | 1 day | $400/yr |
| Honey-checks + denylist sync | 1 day | engineer-only |
| Pen-test by independent firm | 1 week | $5–10k |
| **Total** | **~3 calendar weeks** | **~$10k one-off + $400/yr** |

That is roughly the price of two paid pen-test engagements and is recoverable on a handful of customers.

---

## 6. What we deliberately do NOT do

- **DRM that "phones home" on every action.** It is hostile to legitimate operators in low-connectivity schools and drives them off to cracked builds. Heartbeat is daily, not per-keystroke.
- **Online-only license validation as the only check.** Schools lose internet routinely. Combine offline verify + occasional heartbeat instead.
- **Hardware dongles.** Modern laptops have no spare USB ports; users hate them. Hardware fingerprinting gives 90% of the same protection at 0% of the hassle.
- **Fingerprint browsers.** Privacy nightmare and pen-testers will publish it. Stick to the server-license model.

---

## 7. Definition of done

- [ ] Verifier moved to Rust + pyo3; all license-related Python code now calls `core.*`.
- [ ] CI produces a Nuitka onefile build for Win/macOS/Linux with no `.pyc` archive.
- [ ] Bootloader detects debugger, dumps with `ExitProcess(0x07)` and writes one event-log line.
- [ ] Self-hash check passes on a clean build and fails when a single byte is patched (test).
- [ ] `strings app.exe | grep license.your-domain.com` returns empty.
- [ ] OLLVM-flattened verifier confirmed by Ghidra screenshot (no recognizable CFG).
- [ ] VMProtect license purchased, CI step added to the release workflow, signed re-sign confirmed.
- [ ] Honey-checks present in at least 3 paid-feature code paths.
- [ ] Independent pen-test report on file showing "no trivial bypass" (anything < 4h attacker time).
- [ ] Runbook for emergency Themida config rotation (≤ 24h).
