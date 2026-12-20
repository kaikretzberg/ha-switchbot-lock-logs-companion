# Protocol and dependencies

The integration uses the official SwitchBot device instance and encryption.
PySwitchbot supplies Bluetooth connection, command retries and AES handling.
The encrypted send transaction and disconnect/reset methods were compared in
2.4.1, 2.9.0 and 3.0.0 and have identical syntax trees. Their AST hashes are checked
once per runtime class in the Home Assistant executor, alongside required runtime
capabilities. Future versions with the same transaction contract are accepted
without a version allowlist. Changes to that contract stop history requests before
any command is sent and identify the incompatible method. This does not guarantee
compatibility with arbitrary future library or Home Assistant changes.
An integration-level lock serializes history downloads; the device operation
lock protects the cursor transaction. A complete request has a 180-second timeout.

The history transaction sets a uint32 base-time cursor using `57001401`, then
reads records individually using `57001405`. Empty records terminate a request;
a request makes at most 100 reads. Records are deduplicated by raw payload and
merged into the Home Assistant Store archive before publishing entity updates.

Lock Pro fingerprint records use source/action/value combinations `(2, 15, 0)`
and `(1, 15, 64)`, with credential IDs in the payload. Unknown combinations remain
raw events and do not become fingerprint accesses. The access view pairs
unlock/unlatch records for the same user within 15 seconds; separate unlocks remain.

Protocol provenance: [original integration](https://github.com/hacker-home-chile/ha-switchbot-lock-logs)
and [PySwitchbot reference](https://github.com/hacker-home-chile/pySwitchbot).
License notices remain in LICENSE and PYSWITCHBOT_LICENSE.

Lock Ultra uses the same `(2, 15, 0)` / `(1, 15, 64)` opening sequence with
six-byte payloads beginning `99 03`. A supplied app event confirmed this pattern
as a fingerprint opening. Bytes 2–3 are preserved together as an opaque mapping
key encoded little-endian: `0e00` maps to 14, `0b01` maps to 267. These mapping keys
are not asserted to equal the IDs displayed by the SwitchBot app; use timestamps
to identify names. `credential_hex` exposes the original two bytes. Other payload
prefixes, actions 19/22 and records without credentials remain unknown and are
excluded from the access view. Old Ultra archive records are redecoded from their
unchanged raw bytes when loaded, so another full download is not required.

Lock Ultra Max with Keypad Vision Pro uses the same opening sequence. Its six-byte
payload is `<keypad byte> <credential type> <ID low> <ID high> 00 00`. The first
byte was constant on the analyzed lock but differs on every analyzed model, so it
is preserved in `raw` and not required. Credential types: 1 PIN, 2 NFC,
3 fingerprint, 4 duress PIN, 5 duress fingerprint, 6 face, 8 palm vein. Types 3
and 6 were correlated with presence history of two people over several days (two
face IDs, two fingerprint IDs, ID 0 included), type 8 with a palm vein opening by a
known person. The order of PySwitchbot's keypad_vision password count command would
put palm vein at 7. Types 1, 2, 4 and 5 follow that order and are labelled as
predicted until an app event confirms them; type 7 is not named. The mapping key is
type × 10000 + ID, and `credential_type`, `credential_id` and `credential_hex`
expose the parts.

Ultra Max openings without a credential use the same sequence with an all-zero
payload; the action byte names the source. They carry no user, stay out of the
access view and fire `switchbot_lock_logs_opening` instead. "SwitchBot app" marks
meanings shown in the app's event log for the same record:

| source, action, value | meaning | source name |
| --- | --- | --- |
| `2, 22, 0` then `1, 22, 64` | unlock and unlatch with the lock's own button (SwitchBot app) | `button` |
| `2, 16, 0` / `1, 16, 64` | unlock and unlatch with the knob (assumed) | `manual` |
| `2, 1, 0` / `1, 1, 64` | unlock and unlatch from the app or Home Assistant (assumed) | `app` |

Other Ultra Max records observed without credentials, kept as unknown raw events:

| source, action, value | observed meaning |
| --- | --- |
| `3, 128, 0` / `3, 0, 0` | door opened / door closed |
| `1, 18, 32` | partly locked by auto lock after the door closed (SwitchBot app) |
| `1, 19, 32` | timed lock |
| `1, 19, 0` | locked again by relock (SwitchBot app) |
| `1, 12, 0` | lock command while already locked |
| `1, 16, 32`, `1, 22, 32`, `1, 22, 0`, `1, 1, 0`, `1, 1, 32` | lock or partial lock with knob, button or app |

Responses to `57001405` are returned newest first.
