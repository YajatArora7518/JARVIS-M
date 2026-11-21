# YouTube Pytest Process Crash Report

## Historical evidence

Earlier YouTube-first combined runs passed their selected tests and exited `-1073741819` (`0xC0000005`); reverse ordering passed with exit 0.

## Latest six runs

Original order:

```text
PYTHONFAULTHANDLER=1 pytest -q tests/test_youtube_stage5_intelligence.py tests/test_study_media_contacts.py -k "youtube or caption"
```

Three runs: **20 passed, 0 failures, 0 timeouts, exit 0** each.

Reverse order:

```text
PYTHONFAULTHANDLER=1 pytest -q tests/test_study_media_contacts.py tests/test_youtube_stage5_intelligence.py -k "youtube or caption"
```

Three runs: **20 passed, 0 failures, 0 timeouts, exit 0** each.

## Classification

**INTERMITTENT — NOT REPRODUCED IN LATEST SIX RUNS; ROOT CAUSE UNKNOWN**

The historical access violation remains a documented residual stability risk. It is not claimed permanently fixed, reproducible, or root-cause-fixed.
