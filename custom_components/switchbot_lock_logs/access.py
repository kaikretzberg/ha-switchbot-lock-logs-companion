"""Access views over the complete, unchanged raw archive.

fingerprint_accesses keeps its name for compatibility; it covers every source
in CREDENTIAL_SOURCES (fingerprint, and face, palm vein, PIN, NFC on Ultra Max).
openings covers openings without a person (button, knob, app on Ultra Max).
"""

from bisect import bisect_left
from collections.abc import Callable, Hashable

from .lock_logs.models import CREDENTIAL_SOURCES, OPENING_SOURCES, LogEntry


def fingerprint_accesses(records: list[LogEntry]) -> list[LogEntry]:
    """Keep unlocks, using an unpaired unlatch as a fallback access event."""
    return _one_per_opening(
        [
            record
            for record in records
            if record.user_id is not None
            and record.as_dict({})["source_name"] in CREDENTIAL_SOURCES
            and record.as_dict({})["action_name"] in ("unlock", "unlatch")
        ],
        lambda record: record.user_id,
    )


def is_opening(record: LogEntry) -> bool:
    """An unlock or unlatch that names no person, e.g. from inside."""
    values = record.as_dict({})
    return (
        record.user_id is None
        and values["source_name"] in OPENING_SOURCES
        and values["action_name"] in ("unlock", "unlatch")
    )


def openings(records: list[LogEntry]) -> list[LogEntry]:
    """Openings without a person, one per unlock and unlatch sequence."""
    return _one_per_opening(
        [record for record in records if is_opening(record)],
        lambda record: record.as_dict({})["source_name"],
    )


def _one_per_opening(
    candidates: list[LogEntry], key: Callable[[LogEntry], Hashable]
) -> list[LogEntry]:
    """Drop an unlatch within 15 s of an unlock with the same key."""
    times: dict[Hashable, list[int]] = {}
    for record in candidates:
        if record.as_dict({})["action_name"] == "unlock":
            times.setdefault(key(record), []).append(record.timestamp)
    for values in times.values():
        values.sort()
    result = []
    for record in candidates:
        if record.as_dict({})["action_name"] == "unlock":
            result.append(record)
            continue
        values = times.get(key(record), [])
        index = bisect_left(values, record.timestamp - 15)
        if index == len(values) or values[index] > record.timestamp + 15:
            result.append(record)
    return result
