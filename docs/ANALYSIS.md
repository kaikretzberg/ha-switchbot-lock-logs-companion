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

Lock clocks can run behind Home Assistant. On an analyzed Lock Ultra Max the record
of an unlock carried a timestamp about 17 s before the lock entity changed state,
although it was readable 2 to 3 s after the change. The live access sync therefore
accepts records up to 60 s older than the state change (`LOCK_CLOCK_TOLERANCE`);
records known before the unlock are still excluded by the baseline.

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
