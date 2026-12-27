# Pre-registered audits

Before each stable release, we publish the exact code, models, and prompts we are about to use for our security and correctness audit. Then we run the models, fix what they find, and publish every report word for word alongside the fixes. Anyone can verify the prompts, read the raw output, and trace every finding straight to the commit that addressed it.

## Publish the plan

The plan is a file called `PREREGISTRATION.md`, committed and pushed before we spend a token. It names the commit under audit, the models and their settings, and the files each model will read. It gives a digest of every assembled prompt, so anyone can rebuild the prompts and confirm that they match. It also says how we will judge the findings.

We post the plan's permanent link publicly and send a copy to an outside archive, such as the Internet Archive. The date then rests on somebody else's clock.

Every audit uses models from at least two independent families. Models trained by different companies on different recipes tend to have different blind spots. One may dwell on pointer rules while another worries about what the operating system will do. We divide the code into small partitions, so that each gets close attention.

## Run it, and repair what it finds

A small program, [`audit_run.py`](../tools/audit_run.py), checks each prompt against its published digest before sending it. It saves the reply word for word, along with the time, tokens, and cost. A run that fails or is cut short is kept and counted too.

We treat each finding as a hypothesis and take it to the source. It leaves with one of three labels:

- **`FIXED`**: the defect is real. We repair it, add a regression test, and link the commit.
- **`REFUTED-AT-SOURCE`**: the claim is mistaken. We cite the code or platform behavior that shows why.
- **`ACCEPTED-LIMIT`**: the boundary is real and outside the present scope. We document it where users will see it.

If a finding could endanger people using a released version, we hold the reports until those people have a patch or an advisory. During that embargo, we commit the hash of each raw report as soon as it is complete. When the reports appear, anyone can check that the words are the original ones.

## Publish everything

The finished record holds the plan, the raw reports, the cost of every run, and a ledger that accounts for each finding. If a report describes an unpatched flaw in someone else's software, we withhold that detail alone and mark the place.

## One audit, start to finish

Here is the audit of BLAKE3-Servil v0.21.0.

The [plan](https://github.com/servil-software-factory/BLAKE3/blob/d71ec847ec12a3312f5e5355934bc924f4c61dda/audits/v0.21.0/PREREGISTRATION.md) reached the Internet Archive 22 seconds before the first API call. It set out 27 partitions across two model families, `openai/gpt-6.3-astra` and `anthropic/claude-fable-5.2` (54 runs in all). The audit cost $55.70 and found nothing Critical and nothing High. What it did find was worth the money.

**A pointer with too narrow a claim.** `Blocks::from_parts` made its pointer from `&blocks[0]`. The address was right, but under Stacked Borrows, a model of Rust's aliasing rules, a pointer made from one block carries permission for only that block. The slice could hold several. The pointer now comes from the whole range:

```rust
NonNull::from(&blocks[..used]).cast::<Block>()
```

The repair is commit `362e8b83` in [pull request 771](https://github.com/servil-software-factory/BLAKE3/pull/771). Label: `FIXED`.

**A question asked of the wrong party.** On RISC-V Linux, our vector detection asked `SYS_riscv_hwprobe` what the processor could do. Linux can also turn vectors off for a single thread, and we hadn't asked about that. The code now queries `PR_RISCV_V_GET_CONTROL` through `prctl` as well, and leaves vectors alone unless the answer is a clear yes. Label: `FIXED`.

**A false alarm.** `Pipeline::poll_wait` looked as though it might miss a wakeup on AArch64. We read `threads/src/waker.rs` and found that it already issues the needed `Ordering::SeqCst` before returning. We also checked it under [Shuttle](https://github.com/awslabs/shuttle), which runs concurrent code through many thread schedules. Label: `REFUTED-AT-SOURCE`.

The [full report](https://github.com/servil-software-factory/BLAKE3/blob/next/audits/v0.21.0/REPORT.md) has the rest.

## What an audit can tell you

An audit is a search. It shows what these models found in this code with these prompts, and a quiet result leaves room for bugs that nobody noticed. That is why it works alongside [causal tests](02-causal-testing.md) and [proofs](06-formal-verification.md).

You can check our work at any point. Rebuild a prompt and compare its digest. Read a raw report beside the ledger and see whether we answered it fairly. Or give the same prompt to a model we didn't use, and tell us what it finds.

*Next: [Chapter 6: Formal verification](06-formal-verification.md)*
