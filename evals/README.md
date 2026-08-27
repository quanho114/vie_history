# Evals

Evaluation assets for retrieval quality, groundedness, and answer faithfulness.

The canonical retrieval protocol is `../scripts/eval_retrieval_v3.py` for the
96-case aggregate report. Benchmark v4 is the leakage-resistant split runner
and scores frozen document-ID qrels separately on dev and test.

```bash
GIT_COMMIT=$(git rev-parse HEAD) \\
  ../.venv/bin/python ../scripts/eval_retrieval_v3.py \\
  --output /tmp/historiai-retrieval-v3.json
```

It evaluates the 96 corpus-grounded questions in `golden_dataset_v2.json` at
document level. Expected titles are exact-normalized **silver qrels** (not
independently human reviewed), and each report includes dataset hash, model
metadata, per-category metrics, errors, cold/warm latency, and deterministic
bootstrap intervals.

Build and run v4:

```bash
../.venv/bin/python ../scripts/build_benchmark_v4.py
../.venv/bin/python ../scripts/eval_retrieval_v4.py --split test \\
  --output /tmp/historiai-retrieval-v4-test.json
```

The current draft v4 test result is **80.0% Hit@5 (16/20)** and dev is
**84.2% (64/76)**. This is a post-hoc split because earlier v3 tuning used the
aggregate source set; it is not a clean held-out estimate. The manifest remains
`draft_silver_qrels` until independent human review completes; these values
must not be labeled SOTA.

`run_real_ragas_9router.py` is retained as a custom LLM-judge harness; it is
not the official `ragas` package and must not be presented as such.
