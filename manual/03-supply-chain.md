# Supply chain

Software often fails outside the code its authors wrote. A crate deep in the dependency tree changes hands. A build script downloads a tool that is no longer the tool it was last week. The tests pass, the proofs hold, and the thing you ship is still wrong.

We follow one rule: **remove attack surface first, then cryptographically bind every remaining input and output.**

## The threats and our answers

| What can go wrong | What we do about it |
|---|---|
| A dependency is malicious or compromised | Use few or none; lock and vet the rest |
| A build tool or CI action changes underneath us | Pin each one to an exact commit or digest |
| Repository history is forged or rewritten | Bind commits and tags to 256-bit BLAKE3 hashes |
| A published package differs from its source | Rebuild it and compare every byte |
| A publishing credential leaks | Make it narrow and brief, then revoke it |
| A safeguard quietly stops working | Break the rule on purpose and see that it objects |

## Import less

The safest dependency is the one you never added. It has no maintainer to impersonate and no update to read at midnight.

The BLAKE3-Servil libraries have no third-party runtime or build dependencies. Our command-line tools stay close to that: `b3sum` depends only on `libc`, and `git-bolt` only on our own BLAKE3 core. Often a small piece of code we own and understand can do the work of a large one we would have to watch.

Development and testing still call for outside crates, and those we lock and examine. `Cargo.lock` is committed, and builds run with `--locked`, so a new version enters only when somebody brings it in. `cargo-deny` blocks known vulnerabilities, unwanted licenses, and unfamiliar sources. `cargo-vet` asks for a recorded audit of each third-party crate, and we work to shrink its list of exemptions.

Then we test the gate. We hand it an unvetted crate, a forbidden registry, a loosened lockfile, and make sure each is refused. A guard who has never turned anyone away may only be standing there.

## Pin what remains

Anything that runs during a build can change what the build produces. That includes the CI actions, the container, the compiler, and every downloaded tool.

A tag such as `@v4` is a name, and names can be moved. We pin each GitHub Action to a full commit hash and keep the readable version beside it in a comment. Release containers are pinned by digest. Downloaded tools must match a recorded SHA-256 or BLAKE3 digest before they run.

## Know which history you have

Most Git repositories still name their commits, trees, and files with SHA-1. Researchers showed a practical SHA-1 collision in 2017: two different files with the same hash. Git now watches for the known attacks, which is sensible. We would rather have a hash that doesn't need watching. A pinned commit is only as good as the hash that names it.

[`git-bolt`](https://github.com/servil-software-factory/git-bolt), or [`jj-bolt`](https://github.com/servil-software-factory/jj-bolt) for people who use Jujutsu, adds an independent 256-bit BLAKE3 identity to every commit. It notices when a remote rewrites history, and it lets a release tag carry the hash of the commit it names, so a tag pointing at the wrong commit gives itself away. Our repositories require these hashes on every commit, enforce rebase-safe single-commit PRs before merge ([`require-git-bolt.yml`](../.github/workflows/require-git-bolt.yml)), and verify every push to protected branches afterward ([`verify-branch-bolt.yml`](../.github/workflows/verify-branch-bolt.yml)). The [contributor guide](../guides/git-bolt-contributors.md) covers setup and landing.

## Finish the release

A release is not finished when `cargo publish` exits zero. It is finished when the files served to users match a clean rebuild, byte for byte.

**Build it the same way every time.** Packages come from a clean checkout with fixed tools and normalized timestamps. Each crate records the commit it came from.

**Build it more than once.** Separate x86-64 and AArch64 machines build the crates independently, and their outputs must be identical. A tampered builder would have to fool its neighbor too.

**Check before publishing.** Automated checks confirm that the version numbers agree, the tag matches its commit, the digests are correct, and the [pre-release audits](05-preregistered-audits.md) are complete. Any failure stops the release.

**Keep credentials brief.** We create a narrow publishing token just before the upload and revoke it just after, whether or not the upload succeeded.

**Check again after publishing.** We download the live files and compare them with a clean rebuild. A single differing byte halts the release.

You can make that last comparison yourself. From a checkout of [BLAKE3-Servil](https://github.com/servil-software-factory/BLAKE3):

```sh
python3 tools/release_artifacts.py <TAG> --published --rebuilt
```

A reproducible build lets a stranger check our work without asking us for anything.

## Where these defenses stop

**Compilers, operating systems, and hardware.** A malicious compiler or processor can subvert any program built or run on it. Our [machine-code proofs](06-formal-verification.md) check assembled kernels directly, which narrows what we ask of the assembler. The surrounding Rust still relies on the compiler.

**Registries and code hosts.** Pinned digests and rebuilds detect a substituted file. They help the person who checks, so check.

**Signatures.** Our prebuilt binaries ship with SHA-256 and BLAKE3 digests rather than Authenticode or Apple codesign signatures. Compare the digest with the one published for the release before you run the file.

**Our own mistakes.** Owning the code means owning its bugs. We look for those with [causal testing](02-causal-testing.md), proofs, and audits.

## Where to start

Go through your dependency list and remove one thing you can do without. Pin your CI actions to commit hashes. Then download your latest release, rebuild it from source, and compare the two. If they differ, you have learned something worth an afternoon.

*Next: [Chapter 4: Compiler checks and lints](04-compiler-checks-and-lints.md)*
