# Infra native RSI

A deterministic source-pinned proposal removes redundant short-lived list copies from the `portfolio_receipt.build` repository-selection path. It preserves the existing ACTIVE set, missing-checkout classification, checks, hashes, and all report fields. No candidate is applied. Benchmarks use 100% synthetic checkout directories and stubbed Git/CI commands, with 11 paired runs of 200 iterations each, and seven semantic holdouts including empty lists, tuples, subsets and missing repositories.

The native runner independently tests source revisions, deduplication, unsafe paths, normal Git apply/reverse and existing portfolio regressions. The mocked benchmark does not measure real end-to-end Git/CI runtime and cannot justify production promotion without representative validation.

The generator binds the registry, generator source, candidate source, benchmark
and regression scripts to regular Git blobs at the exact source revision.
Checkout bytes must match; duplicate registry keys, unsafe paths, missing or
ambiguous anchors and revision drift fail closed. Only an exactly recognized
applied transformation is classified as ineligible. Benchmark reconstruction
must match the complete generated candidate. These checks do not authenticate
the runner or establish execution isolation or production performance.

Benchmark receipts retain all paired samples, signed median paired latency gain
in ns/op, median paired relative gain, per-arm observed operation count,
environment, source/candidate/patch/benchmark digests and a self-excluding
canonical receipt SHA-256. The legacy `gain_percentage` is 100 times the
baseline-minus-candidate median difference divided by the baseline median.
`paired_relative_gain_percentage` retains the median of per-pair relative
gains in percent. A positive status requires both the paired absolute median
and legacy gain to be positive; both nonpositive yields nonpositive status,
and disagreement yields `MIXED_OR_NONPOSITIVE`.
Multiple applicable candidates are unsupported by this benchmark and block
measurement rather than implying exhaustion. Positive synthetic gain is
measurement evidence only, not promotion authority or production ROI.
