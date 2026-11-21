# Stage 7.1.1 Microphone Live Report

## Result

**PARTIALLY VERIFIED**

Actual device:

- Device index: `1`
- Name: `Microphone Array (Realtek(R) Audio)`
- Native default rate: 44,100 Hz
- Test stream: 16,000 Hz, mono, signed 16-bit, blocksize 1024

Five-second non-persistent capture:

- Stream open: **PASS**
- Callback blocks: **77**
- Status errors: **none**
- Peak sample: `6195`
- RMS range: `0.461401` to `60.84566`
- Non-zero blocks: `77`
- No recording was written to disk.

The existing callback/VAD/reconnect path was used; no second microphone
pipeline was created. Controlled speech, disconnect/reconnect timing and
long-duration stability were not verified.
