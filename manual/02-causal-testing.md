# Causal testing

**Ordinary testing asks:** Are the tests green?

**Coverage asks:** Did the line run?

**Mutation testing asks:** Does a random edit break a test?

**Causal testing asks:** Did *this change* turn these tests from red to green, and would they catch a believable mistake in the new code?

The last question is the one you care about when you fix a bug. You can answer it in two steps. The first is mechanical and takes seconds. The second takes some imagination.

## A small example

Here is a function, invented for this page, with a bug in it. It reports how many 64-byte blocks an input will fill. An empty input still takes one block.

```rust
pub fn blocks_needed(len: usize) -> usize {
    len / 64 + 1
}
```

It is right for 0 bytes, for 63, and for 65. At exactly 64 it answers 2, and the answer should be 1. A test that tried 10 and 100 would pass for years.

So we write a test that stands on the boundary and looks both ways:

```rust
#[test]
fn full_block_needs_no_second() {
    assert_eq!(blocks_needed(0), 1);
    assert_eq!(blocks_needed(63), 1);
    assert_eq!(blocks_needed(64), 1);
    assert_eq!(blocks_needed(65), 2);
}
```

The test catches the wrong answer at 64. Now we repair the function:

```rust
pub fn blocks_needed(len: usize) -> usize {
    len.div_ceil(64).max(1)
}
```

The test passes. We commit both, and ask for the evidence.

## Step one: red, then green

```sh
cargo causal --base origin/main --mode fix
```

[`cargo-causal`](https://github.com/servil-software-factory/cargo-causal) separates your change into tests and code. It checks out the old code in a scratch directory, adds only the new tests, and runs them. At least one must catch the bug and turn red. Then it runs the same tests on the finished change, where all of them must pass.

For our example, the new test meets the old function, gets 2 where it wanted 1, and turns red. It meets the new function and passes. The test noticed the bug, and the change fixed it.

If the new tests pass on the old code, stop and find out why. Either the bug is somewhere else or the test is looking the other way.

You can do all this by hand in any language with `git worktree` and a little patience. The tool, still experimental, does it for Rust with no dependencies of its own.

## Step two: plant a believable bug

A test can catch yesterday's mistake and miss tomorrow's. So before a change lands, it gets a cross-family landing review: an AI model from a different family than the author reads the change, invents three to five realistic faults, plants each in a scratch copy, and runs the tests.

In our example the reviewer might drop `.max(1)`, a tidy-looking edit that makes an empty input need no blocks at all. The first line of the test catches it. Had we left that line out, the fault would have survived, and we would have known exactly which test to add.

Good faults are the ones a tired programmer might commit: a missing length check, a stale value returned in place of an error, two operations in the wrong order.

## Ask each change for the right evidence

A refactoring that turns a test red has changed something it promised to leave alone. Different work calls for different evidence.

| Change | On the old code | What shows it worked |
|---|---|---|
| Bug fix or new behavior | A new test catches the bug (red) | The same test passes (green) |
| New API | The new tests don't compile | Every new line runs, and planted bugs are caught |
| Speedup | Output tests pass | A work count falls, or a native timing improves |
| Refactoring | Tests pass | The same tests still pass |

The second row holds a trap. A test that fails to compile has told you nothing about behavior, since an empty test would fail the same way. New APIs need planted bugs for that reason.

We tried the check on 24 commits from BLAKE3-Servil. The median run took 7.8 seconds. Nine commits gave a clean red-to-green result, and another nine did not compile against the old code. Several of those nine were real fixes whose tests called a newly added private helper. Test through the public interface when you can, and the old code will be able to answer.

## Five ways a green test can fool you

**It stays away from the edges.** Try zero, one, the threshold, the values on either side of it, and the maximum. The difference between `<` and `<=` is invisible from the middle of the range.

**It asks the code to grade itself.** We once had a test asserting that `turn.is_sme2()` equaled `Platform::detect().is_sme2()`. It passed even when we forced `Platform::is_sme2()` to return `false`, because both sides asked the same broken function. Compare with a known answer or a separate implementation.

**It tries only good input.** If the code promises to panic on a short buffer, hand it one. Check that it stopped before writing anything.

**It fails for the wrong reason.** A `compile_fail` test for a retired function will also pass if you misspell the import. Put a similar example beside it that must compile.

**It can't tell which path ran.** When a fast path and its fallback give the same answer, a broken selector goes unnoticed. Count the kernel calls or allocations, and check the count.

## Keep the suite lean

A slow suite is one people avoid running. If several new tests cover the same ground, keep the clearest. Shrink old tests that repeat faster ones.

Keep regression tests for old bugs even though they are green every day. Being green is their job. To see whether one still works, bring back the bug it guards against.

## Where it fits

Use causal testing alongside [proofs](06-formal-verification.md), [schedule checking](https://github.com/awslabs/shuttle), and guard pages, which catch the rare bugs that tests seldom meet. It replaced automated mutation testing in our shop, and the [decision log](../guides/decisions.md) has the numbers.

To begin, take the next bug you fix. Write the test first, and run it before you touch the code.

*Next: [Chapter 3: Supply chain](03-supply-chain.md)*
