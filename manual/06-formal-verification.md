# Formal verification

A test tries some inputs. A proof covers every input its statement describes, which is a great comfort when a bug appears once in four billion tries.

But a proof never links code to reality directly. It links code to a specification. If the specification is wrong, the proof will faithfully confirm the mistake. Most of the craft, then, lies in writing down what the code is supposed to do.

## Write the specification first

A good specification is short and stands alone. It speaks of files, messages, and digests, and leaves the implementation's private machinery out of it. Someone who has never seen the code should be able to read it and say what would count as a violation.

We test a specification by handing it, with nothing else, to a fresh reader and asking whether a compatible implementation could be written from it. Wherever the reader has to guess, the specification has more to say.

## Keep it independent

If you translate a function line by line into a proof language, you can prove that the function agrees with itself. Its bugs will agree, too.

So we derive the specification from the published algorithm or from first principles, and check it against test vectors from a second implementation. For [BLAKE3-Servil](https://github.com/servil-software-factory/BLAKE3), the specification is written in Lean. We assemble the hand-written kernels, and the Z3 solver compares the resulting machine instructions with it — checking that the hash is right, that every read and write stays inside the caller's buffers, and that no branch or memory address depends on secret input.

## Go to the edges

Trouble lives at the edges: the empty input, the duplicate header, the history that stops short. A specification that says nothing about an edge yields a proof that says nothing about it either, and the silence is easy to miss. Name the edges, and say what should happen at each.

State the assumptions as well. A proof may take for granted that a hash function resists collisions, or that a kernel proved elsewhere is correct. Written down, an assumption is a boundary the reader can judge.

## Break the kernel on purpose

A proof tool that accepts everything looks just like one that is working. We plant bugs in the kernels, such as a wrong rotation or a read past the end of a buffer, and make sure the proof rejects each one. This is the habit of [causal testing](02-causal-testing.md), applied to a stricter judge.

The tool's picture of the processor needs checking, too. If we misunderstand an instruction, we may write the kernel and the proof with the same misunderstanding. So we run instructions on real processors or reference simulators, and compare the results with the model.

## Let anyone run it

A proof that runs only on its author's laptop is a rumor. We pin the tools, document the command, and run the proofs in CI when the code they cover changes. Tests also compare the shipped code with the specification's vectors, so that the two can't drift apart quietly.

The [BLAKE3 quality manual](https://github.com/servil-software-factory/BLAKE3/blob/next/docs/quality-manual.md) has the commands and the current list of what is proved.

## Know where the proof stops

Our kernel proofs cover the assembly, for the input shapes they state. The Rust around the kernels is held to account by types, tests, and [audits](05-preregistered-audits.md). Beneath everything sit the compiler and the hardware, which we rely on just as you do.

A proof makes the list of things you must rely on shorter. Write down what remains on the list, and put it where your readers will find it.

*Back to [Chapter 1: How we build software](01-philosophy.md) · [Organization profile](../profile/README.md)*
