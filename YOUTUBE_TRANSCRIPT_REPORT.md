# YouTube Transcript Report

## Implemented

- HTTPS YouTube URL validation through the existing video ID parser.
- Manually-created captions preferred over generated captions.
- Language preference support (`en`, `hi`, `en-IN` by default).
- Timestamp-preserving segments.
- Timestamp-nearest segment lookup and YouTube timestamp URL.
- Explicit unavailable/dependency-missing status.

## Live verification

The first live search result for “Python official documentation” returned `TRANSCRIPT_RETRIEVED`, language `en`, and 164 segments. No transcript content is reproduced in this report.

## Limitations

Captions remain subject to YouTube availability, language, access, and service restrictions. No transcript is fabricated when unavailable. Chapter extraction and transcript-grounded Gemini summarization through the new structured path are not implemented.
