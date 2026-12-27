# Compiler checks and lints

A check that stops the build should be right nearly every time it speaks. We let the compiler stop us for memory safety and plain correctness. Everything else is advice.

Here is the policy for a crate with no `unsafe` code. Copy it into your `Cargo.toml`:

```toml
[lints.rust]
unsafe_code = "forbid"
unused_must_use = "deny"
unreachable_patterns = "deny"

[lints.clippy]
all = { level = "allow", priority = -1 }
correctness = "deny"
```

Then run it in CI:

```sh
cargo clippy --all-targets --locked -- -D warnings
```

The lower priority on `all` lets `correctness` override it. A new Rust release can bring new opinions about style without breaking your build on a Tuesday morning.

## When a crate needs `unsafe`

Some crates must call the operating system or use special processor instructions. There we replace the first rule with `unsafe_op_in_unsafe_fn = "deny"`, which makes each dangerous operation stand in a visible block of its own.

Every such block carries a `// Sound:` comment explaining why it is safe, and a script rejects any block without one. The script can tell that a reason is present. Judging the reason is work for reviews and audits.

## Why these checks

**`unsafe` is where memory bugs live.** A [study of 186 Rust memory-safety bugs](https://arxiv.org/abs/2003.03296) found that all but one required `unsafe` code. The exception was a bug in the compiler. One line in a manifest closes that door for your own code. [Another study](https://arxiv.org/abs/2007.00752) found that more than half of crates still inherit `unsafe` through their dependencies, so the line works best beside a [short dependency list](03-supply-chain.md).

**People stop listening to noisy tools.** [Google's account of its static-analysis work](https://research.google/pubs/lessons-from-building-static-analysis-tools-at-google/) describes engineers reviewing 3,954 warnings from one tool and fixing 16 percent of them. Google came to reserve build-breaking checks for real correctness problems, with almost no false alarms. We borrowed the rule.

**A correct warning deserves to be loud.** In [RUSTSEC-2024-0018](https://rustsec.org/advisories/RUSTSEC-2024-0018.html), a graphics library created an uninitialized value in a way that was undefined behavior. Clippy had warned about it, and the warning had been silenced. When alarms are rare, people think twice before reaching for the switch.

## How a lint can make code worse

We once turned on a lint that objects to narrowing casts, such as this one:

```rust
let n = len as u8;
```

Before long, code like this appeared:

```rust
let n = len.to_le_bytes()[0];
```

The two lines do the same thing. Both throw away the high bits. The second satisfies the lint and hides the truncation from the next reader. A rule meant to expose a risk had taught us to disguise it, so we removed the rule and put the disguises back into plain clothes.

## Where we check everything else

**Narrowing casts** matter most where a length enters or leaves the program, as in a network message or a file format. We use checked conversions and dedicated types at those boundaries, and test them with values too large to fit.

**Command-line output** is tested by running the program, including what it does when the pipe it is writing to closes early.

**Style** belongs to the author and the reviewer. Run Clippy's other lints when you want a second opinion; many of the suggestions are good. Take the ones that make the code clearer.

**Logic errors**, which are most bugs, call for [causal testing](02-causal-testing.md), better types, [proofs](06-formal-verification.md), and [audits](05-preregistered-audits.md).

The [decision log](../guides/decisions.md) records the lints we tried and set aside.

*Next: [Chapter 5: Pre-registered audits](05-preregistered-audits.md)*
