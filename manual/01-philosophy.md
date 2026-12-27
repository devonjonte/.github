# How we build software

Be optimistic, and be positive. This helps you do better work, and it helps those around you do better work, too.

The quickest way to explain how we work is to follow one small change through the shop.

Suppose a function gives the wrong answer when its input is exactly one block long. The author, who may be a person or an AI agent, begins with a test that catches the mistake on the old code. Until a test has caught a real mistake, we don't know that it can.

Next comes a look around. Does this code need to exist? Often a bug lives in a special case that a simpler design wouldn't have, and the best repair is a deletion. If the code must stay, perhaps a type can be reshaped so that the mistake no longer compiles. A bug nobody can write is one nobody has to find.

Now the fix goes in and the test passes. It caught the mistake on the old code and passes on the new, so we know what the change accomplished.

Then a reviewer tries to fool us. This is an AI model from a different family than the one that wrote the code. It plants a few believable bugs and runs the tests. A bug that slips through shows us the test we forgot to write.

If the change touches assembly, a solver compares the machine code with a written specification. If it touches a hot path, we time it, because to us a slowdown is a bug.

The work lands whole, and the code it replaced leaves in the same commit.

The rest of this chapter takes up the habits behind that story.

## Delete first

Every type, flag, file, and mode asks something of everyone who reads the code after you. Before adding one, see whether the problem goes away when something else does. Before repairing an old mechanism, ask what would happen if it were gone.

Read your own diff as an inventory, and make each item account for itself. When two pieces of code do the same job, keep one and give it two callers. When a new path replaces an old one, remove the old one while you still remember how it worked.

Rely on your eye, too. Code that looks beautiful to a fresh reader is usually code that has been understood.

## Make mistakes hard to write

A comment that says "caller must" is a request. A type is a rule, and the compiler enforces it at every hour of the day.

We put invariants behind private fields and checked constructors, and let guard objects clean up after themselves. Our own code goes through the same checked doors as everyone else's. After we rebuilt the stateful types in BLAKE3-Servil this way, we ran twelve blinded audits comparing the old code with the new. Findings fell from 168 to 29.

Some conditions can only be checked while the program runs. Where a broken one could mean a wrong answer or damaged memory, the check stays on in release builds, and the program stops. We build [crash-only software](https://www.usenix.org/conference/hotos-ix/crash-only-software): a clean stop is easier to reason about than a clever recovery that nobody has practiced.

## Stop cleanly on faults, and skip best-effort memory zeroing

Cryptographic codebases often accumulate `wipe_bytes`, `Drop`-time secret zeroing, `black_box` scrubbing loops, and pre-panic buffer wipes. Unless normal execution continues and the functional contract requires clearing a buffer, we leave them out:

- **Abort on detected faults.** When an internal self-check fails — a corrupted cache, a failed pre-release signature self-check, a glitch-hardening mismatch, or a broken invariant — either the hardware is malfunctioning or the code has a bug. Stop immediately via un-catchable termination (`std::process::abort()` on host OSes, hardware trap or `panic = "abort"` on bare-metal `#![no_std]`) rather than scrubbing buffers and unwinding into corrupted state.
- **State the post-fault contract plainly.** Promising to wipe every caller buffer before any panic breaks silently on a single missed `assert!` and encourages unsafe `catch_unwind` recovery. Tell callers the real contract instead: build production binaries with `panic = "abort"`, never wrap fault-sensitive cryptographic calls in `catch_unwind`, and treat caller-owned output buffers as unspecified after abnormal termination.
- **Skip best-effort secret zeroization.** Source-level zeroing cannot erase CPU or SIMD registers, compiler stack spills, or caller frames, and scrubbing derived scratch while long-lived root keys remain in memory adds no real protection. Meanwhile it costs hot-loop barriers, `Drop` glue and unwind metadata, and extra formal-verification boilerplate (where panics model aborts anyway).
- **Clear state only when execution genuinely continues.** Resetting a reusable hasher or clearing a buffer on a normal `Result::Err` that the caller legitimately reuses is part of the functional contract — distinct from aborting on a fault or performing memory-forensics theater.

## Rely on a check after you have seen it catch a mistake

A smoke alarm that has never gone off may be working perfectly, or it may have no battery. Press the test button.

We press it everywhere. A regression test must catch the bug on the old code. A proof tool must reject a kernel we have broken on purpose. A dependency gate must turn away a forbidden crate. [Chapter 2](02-causal-testing.md) shows how to do this for ordinary tests, and it is the easiest of our habits to borrow.

## Treat speed as part of the job

A hash function that returns the right answer slowly has let its caller down, and so has a thread that spins when nobody has asked it for anything.

We measure on quiet, dedicated machines, alternating the old build with the new, using [`bench-hashes`](https://github.com/servil-software-factory/bench-hashes). When a result surprises us, we count cache lines, page faults, and traffic between cores, since that is usually where the time went.

## Say which platforms you stand behind

We sort supported platforms into two tiers. Both meet the same standard of correctness.

**Tier 1** is proved, and tuned on dedicated native hardware: Linux x86-64, Windows x86-64, macOS AArch64, and Linux AArch64, along with bare-metal `*-unknown-none` targets that share those kernels.

**Tier 2** is proved to the same standard and tested in CI or emulation, with best-effort speed: 64-bit RISC-V and Arm Cortex-M. Quirks of a particular chip or board come to us through reports from the people who own one.

A target outside both tiers gets a clear refusal at build time.

## Hold audits that look only for deletions

Complexity arrives in small, reasonable pieces. Each change makes sense on the day it lands, and a year later there are three ways to walk the same tree. No single diff will show you this. You have to read the whole module at once.

So we hold simplicity audits, apart from the hunt for bugs. A reviewer asked for both will chase the bugs and forget the clutter. We give AI models from three families the entire module, a free hand, and one question: what could be simpler, or gone? The [prompt](simplicity-audit-prompt.md) is yours to use.

Each proposal names the lines, the simpler replacement, and the cost. We then weigh it against the promises we have made to users. Whatever keeps those promises and shortens the code is a candidate to land now, even when it is disruptive, and it passes the same tests and review as any other change.

## Write for one reader at a time

Decide who a document is for, and write to that person. These chapters are for people; [AGENTS.md](../AGENTS.md) speaks to AI agents. Say what to do. Link to a number that changes, and spare yourself the chore of correcting copies.

## The rest of the manual

- [Chapter 2: Causal testing](02-causal-testing.md) — tests that prove a change did something
- [Chapter 3: Supply chain](03-supply-chain.md) — relying on less, and pinning the rest
- [Chapter 4: Compiler checks and lints](04-compiler-checks-and-lints.md) — what should break a build
- [Chapter 5: Pre-registered audits](05-preregistered-audits.md) — publishing the question before the answer
- [Chapter 6: Formal verification](06-formal-verification.md) — proofs, and the specifications they lean on

The [organization profile](../profile/README.md) describes the projects themselves.
