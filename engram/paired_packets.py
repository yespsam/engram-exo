"""Translate a completed blind paired-send ledger into one ASEND packet per trial."""
from .active_packet import encode_sidecar

MODELS = {"ten": "paired-ten-v1", "agreement": "paired-agree4x2-v1"}
DIRECTIONS = ("left", "right", None)


def readout(row, policy):
    if row["decoded"] not in DIRECTIONS:
        raise ValueError("invalid ten-flash direction")
    if policy == "ten":
        direction = row["decoded"]
    elif policy == "agreement":
        pair = row.get("readings")
        if (not isinstance(pair, dict) or pair.keys() != {"first", "last"}
                or any(x not in DIRECTIONS for x in pair.values())):
            raise ValueError("expected two frozen four-flash readings")
        first, last = pair["first"], pair["last"]
        if any((d is None) != (row["decoded"] is None) for d in (first, last)):
            raise ValueError("missing signal must cover all EEG readings")
        if first != last:
            return "unknown", "retry"
        direction = first
    else:
        raise ValueError("unknown delivery policy")
    return ("unknown", "unknown") if direction is None else (direction, "delivered")


def paired_sidecar(blind, subject_id, timestamp_utc, policy, *, test_count=12):
    if (set(blind) != {"protocol", "session", "origin", "status", "trials"}
            or blind["protocol"] != "exo-paired-send/1" or blind["status"] != "complete"
            or blind["origin"] not in ("recorded", "synthetic", "behavior_only")
            or not 1 <= test_count <= 12 or len(blind["trials"]) != test_count):
        raise ValueError(f"expected a completed {test_count}-trial blind paired-send ledger")
    packets = []
    for row in blind["trials"]:
        if not {"trial", "decoded"} <= row.keys() <= {"trial", "decoded", "controls", "readings"}:
            raise ValueError("unexpected fields in blind trial")
        label, status = readout(row, policy)
        if blind["origin"] == "behavior_only" and status != "unknown":
            raise ValueError("no EEG available for behavioral rehearsal")
        packet = dict(schema="asend.v0", session_id=blind["session"], trial_id=row["trial"],
                      subject_id=subject_id, timestamp_utc=timestamp_utc, confidence=None,
                      source="synthetic_fixture" if blind["origin"] == "synthetic" else "active_send_eeg",
                      model_version=MODELS[policy], intent_label=label, delivery_status=status)
        if blind["origin"] != "behavior_only":
            packet.update(sample_rate_hz=250, window_ms={"start": 120, "end": 360})
        if "controls" in row:
            controls = row["controls"]
            if (not isinstance(controls, dict) or controls.keys() != {"eye", "pre"}
                    or any(d not in DIRECTIONS or (d is None) != (row["decoded"] is None)
                           for d in controls.values())):
                raise ValueError("invalid paired control coverage")
            packet["controls"] = {"eog_control": controls["eye"] or "unknown",
                                  "prestim_control": controls["pre"] or "unknown"}
        packets.append(packet)
    return encode_sidecar(packets)
