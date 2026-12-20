"""Stable log model, independent of Bluetooth and Home Assistant."""

from dataclasses import asdict, dataclass
from typing import Any

# Lock Ultra Max with Keypad Vision Pro: payload byte 1 names the credential
# type. Fingerprint (3) and face (6) were correlated with presence history and
# palm vein (8) with an observed opening. The order of PySwitchbot's
# keypad_vision password count command would put palm vein at 7; types 1, 2, 4
# and 5 follow that order and still need an app or live confirmation. Type 7
# is not named.
ULTRA_MAX_METHODS = {
    1: "pin",
    2: "nfc",
    3: "fingerprint",
    4: "duress_pin",
    5: "duress_fingerprint",
    6: "face",
    8: "palm_vein",
}
ULTRA_MAX_CORRELATED = frozenset({3, 6, 8})
# Mapping key = credential type * 10000 + credential ID, so face 0 and
# fingerprint 0 never share one name.
ULTRA_MAX_KEY_FACTOR = 10000
MAX_USER_ID = max(ULTRA_MAX_METHODS) * ULTRA_MAX_KEY_FACTOR + ULTRA_MAX_KEY_FACTOR - 1
# Source names that identify a person; everything else stays a raw event.
CREDENTIAL_SOURCES = frozenset({"fingerprint", *ULTRA_MAX_METHODS.values()})
# Lock Ultra Max openings without a credential, named by the action byte on the
# same (2, x, 0) unlock and (1, x, 64) unlatch sequence. The SwitchBot app shows
# 22 as the lock's own button; the knob (16) and app or Home Assistant (1)
# are predicted from the surrounding lock records.
ULTRA_MAX_OPENINGS = {22: "button", 16: "manual", 1: "app"}
ULTRA_MAX_APP_CONFIRMED_OPENINGS = frozenset({22})
# Source names of openings that carry no person, e.g. from inside.
OPENING_SOURCES = frozenset({"button", "manual", "app"})


@dataclass(frozen=True, slots=True)
class LogEntry:
    """One decoded reference-protocol record, with original bytes preserved."""

    timestamp: int
    index: int
    source: int
    action: int
    value: int
    payload: str
    raw: str
    device_id: str
    user_id: int | None
    model: str = ""

    def as_dict(self, users: dict[str, str]) -> dict[str, Any]:
        """Serialize; numeric codes remain authoritative."""
        result = asdict(self)
        result["user_name"] = (
            users.get(str(self.user_id), f"User {self.user_id}")
            if self.user_id is not None
            else None
        )
        if self.model == "lock_pro":
            return self._lock_pro_labels(result)
        if self.model == "lock_ultra":
            return self._lock_ultra_labels(result)
        if self.model == "lock_ultra_max":
            return self._lock_ultra_max_labels(result)
        # Labels are from the reference fork, not independent protocol validation.
        result["action_name"] = ACTION_NAMES.get(self.action, f"unknown_{self.action}")
        result["source_name"] = SOURCE_NAMES.get(self.source, f"unknown_{self.source}")
        result["result"] = {
            0: "success",
            1: "success",
            2: "jammed",
            3: "failed",
            4: "failed",
        }.get(self.action)
        result["interpretation"] = "reference_fork"
        return result

    def _lock_ultra_max_labels(self, result: dict[str, Any]) -> dict[str, Any]:
        """Label the Ultra Max openings, with and without a keypad credential."""
        step = {(2, 0): "unlock", (1, 64): "unlatch"}.get((self.source, self.value))
        if (
            step is not None
            and self.action in ULTRA_MAX_OPENINGS
            and self.user_id is None
            and not self.payload.strip("0")
        ):
            result.update(
                action_name=step,
                source_name=ULTRA_MAX_OPENINGS[self.action],
                result="success",
                interpretation="lock_ultra_max_app_confirmed"
                if self.action in ULTRA_MAX_APP_CONFIRMED_OPENINGS
                else "lock_ultra_max_predicted",
                user_id_interpretation=None,
                credential_type=None,
                credential_id=None,
                credential_hex=None,
            )
            return result
        action = {
            (2, 15, 0): "unlock",
            (1, 15, 64): "unlatch",
        }.get((self.source, self.action, self.value))
        method = self.user_id // ULTRA_MAX_KEY_FACTOR if self.user_id is not None else 0
        source = ULTRA_MAX_METHODS.get(method)
        known = action is not None and source is not None
        result.update(
            action_name=action
            if known
            else f"unknown_event_{self.source}_{self.action}_{self.value}",
            source_name=source if known else f"unknown_{self.action}",
            result="success" if known else None,
            interpretation=(
                "lock_ultra_max_presence_correlated"
                if method in ULTRA_MAX_CORRELATED
                else "lock_ultra_max_predicted"
            )
            if known
            else "lock_ultra_max_unverified",
            user_id_interpretation="keypad_credential_type_and_id" if known else None,
            credential_type=method if known else None,
            credential_id=self.user_id % ULTRA_MAX_KEY_FACTOR
            if known and self.user_id is not None
            else None,
            credential_hex=self.payload[4:8] if known else None,
        )
        return result

    def _lock_ultra_labels(self, result: dict[str, Any]) -> dict[str, Any]:
        """Label the credential-backed Ultra fingerprint sequence only."""
        action = {
            (2, 15, 0): "unlock",
            (1, 15, 64): "unlatch",
        }.get((self.source, self.action, self.value))
        known = action is not None and self.user_id is not None
        result.update(
            action_name=action
            if known
            else f"unknown_event_{self.source}_{self.action}_{self.value}",
            source_name="fingerprint" if known else f"unknown_{self.action}",
            result="success" if known else None,
            interpretation="lock_ultra_app_correlated"
            if known
            else "lock_ultra_unverified",
            user_id_interpretation="opaque_keypad_credential" if known else None,
            credential_hex=self.payload[4:8] if known else None,
        )
        return result

    def _lock_pro_labels(self, result: dict[str, Any]) -> dict[str, Any]:
        """Interpret only combinations correlated with the supplied app history.

        Legacy source/action field names remain for response compatibility;
        they are raw bytes, not independent enums on this model.
        """
        fingerprint = self.user_id is not None and self.action == 15
        key = (self.source, self.action, self.value)
        labels = {
            (1, 1, 0): ("lock", "app"),
            (2, 15, 0): ("unlock", "fingerprint"),
            (1, 15, 64): ("unlatch", "fingerprint"),
        }
        known = key in labels and (self.action != 15 or fingerprint)
        action, source = (
            labels[key]
            if known
            else (
                f"unknown_event_{self.source}_{self.action}_{self.value}",
                f"unknown_{self.action}",
            )
        )
        result.update(
            action_name=action,
            source_name=source,
            result="success" if known else None,
            interpretation="lock_pro_app_correlated"
            if known
            else "lock_pro_unverified",
            user_id_interpretation="observed_keypad_credential"
            if fingerprint
            else None,
        )
        return result


ACTION_NAMES = {
    0: "lock",
    1: "unlock",
    2: "jammed",
    3: "unlock_failed",
    4: "lock_failed",
}
SOURCE_NAMES = {
    0: "app",
    1: "keypad",
    2: "manual",
    3: "auto_lock",
    4: "nfc",
    5: "remote",
    6: "fingerprint",
}
