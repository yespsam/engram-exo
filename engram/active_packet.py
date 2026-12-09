"""ASEND v0 wire format for receiver outputs before feedback or scoring."""
from datetime import datetime
import json
import math
import re
import unicodedata


REQUIRED = frozenset("schema intent_label delivery_status confidence source model_version "
                     "subject_id session_id trial_id timestamp_utc".split())
OPTIONAL = {"sample_rate_hz", "window_ms", "controls", "notes"}
LABELS = ("yes", "no", "left", "right", "unknown")
SOURCES = ("active_send_eeg", "eog_control", "prestim_control", "report_button", "synthetic_fixture")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:@+-]{0,127}")
UTC = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z")

# Unambiguous scoring terms can occur in prose. Words such as "report" and
# "expected" also occur in audit notes, so check how they are used.
SCORING_NOTE = re.compile(r"""
    (?<![a-z0-9])(?:scor(?:e[sd]?|ing)|accuracy|correctness|ground[\s_-]?truth|
                    answer[\s_-]?key|gold[\s_-]?(?:label|standard))(?![a-z0-9])
  | (?<![a-z0-9])(?:studied|expected|key|intention|intended|report(?:ed)?|feedback|
                    confirm(?:ed|ation)?|objective|online|answer|truth|true|actual|gold|target|
                    (?:is[\s_-]?)?correct|incorrect|wrong|hits?|miss(?:es)?|result|outcome|response|label)
        (?:[\s_-]?(?:side|direction|label|answer|value|button|ms|at))?
        (?:["'”’]?\s*[:=]|\s+(?:(?:is|was)\s+)?["'“‘]?
           (?:yes|no|left|right|true|false|unknown|correct|incorrect|wrong|hit|miss|[+-]?\d+)\b)
  | ^\s*(?:studied|expected|key|intention|answer|truth|correct|incorrect|wrong|hit|miss)\s*[.!]?\s*$
  | \b(?:trial|answer|response)\s+(?:(?:is|was)\s+)?(?:correct|incorrect|wrong|hit|miss)\b
  | 评分|得分|正确率|正确性|答对|答错|真值|真实标签|标准答案|正确答案|事后确认
  | (?:答案|报告|预期|反馈|确认|对错)\s*["'”’]?\s*[:=]
  | (?:答案|报告|预期|反馈|确认|对错|作答|正确|错误|命中)\s*(?:为|是|[:=])\s*
        (?:[左右是否对错01]|yes\b|no\b|left\b|right\b|true\b|false\b)
""", re.IGNORECASE | re.VERBOSE)


def _finite(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def validate_timestamp(stamp):
    if not isinstance(stamp, str) or not UTC.fullmatch(stamp):
        raise ValueError("expected ISO UTC timestamp ending in Z")
    datetime.fromisoformat(stamp[:-1])


def validate_packet(packet):
    if not isinstance(packet, dict) or not REQUIRED <= packet.keys() <= REQUIRED | OPTIONAL:
        raise ValueError("unexpected or missing ASEND fields")
    if packet["schema"] != "asend.v0" or packet["source"] not in SOURCES:
        raise ValueError("unknown ASEND schema or source")
    label, status = packet["intent_label"], packet["delivery_status"]
    if label not in LABELS or status not in ("delivered", "retry", "unknown"):
        raise ValueError("invalid intent_label or delivery_status")
    if (status == "delivered") != (label != "unknown"):
        raise ValueError("only a delivered packet has a directional or binary label")
    for key in ("subject_id", "session_id", "trial_id", "model_version"):
        if not isinstance(packet[key], str) or not ID.fullmatch(packet[key]):
            raise ValueError(f"invalid {key}")
    validate_timestamp(packet["timestamp_utc"])
    confidence = packet["confidence"]
    if confidence is not None and not (_finite(confidence) and 0 <= confidence <= 1):
        raise ValueError("confidence outside [0,1]")
    rate = packet.get("sample_rate_hz")
    if rate is not None and not (_finite(rate) and rate > 0):
        raise ValueError("invalid sample rate")
    window = packet.get("window_ms")
    if window is not None and not (isinstance(window, dict) and window.keys() == {"start", "end"}
                                   and all(_finite(v) for v in window.values())
                                   and window["start"] < window["end"]):
        raise ValueError("invalid decoding window")
    controls = packet.get("controls")
    if controls is not None and not (isinstance(controls, dict)
                                     and controls.keys() <= {"eog_control", "prestim_control"}
                                     and all(v in LABELS for v in controls.values())):
        raise ValueError("invalid control summary")
    notes = packet.get("notes")
    if notes is not None and not (isinstance(notes, str) and len(notes) <= 240 and notes.isprintable()):
        raise ValueError("notes must be short printable text")
    if notes and SCORING_NOTE.search(unicodedata.normalize("NFKC", notes)):
        raise ValueError("scoring fields are not allowed in ASEND notes")


def encode_packet(packet):
    validate_packet(packet)
    return json.dumps(packet, ensure_ascii=False, allow_nan=False,
                      sort_keys=True, separators=(",", ":")).encode("utf-8")


def unique_json_fields(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate JSON field")
    return obj


def decode_packet(data):
    packet = json.loads(data.decode("utf-8"), object_pairs_hook=unique_json_fields)
    validate_packet(packet)
    return packet


def _check_identity(packet, seen):
    identity = tuple(packet[k] for k in ("subject_id", "session_id", "trial_id", "source"))
    if identity in seen:
        raise ValueError("duplicate trial/source in ASEND sidecar")
    seen.add(identity)


def encode_sidecar(packets):
    rows, seen = [], set()
    for packet in packets:
        rows.append(encode_packet(packet) + b"\n")
        _check_identity(packet, seen)
    if not rows:
        raise ValueError("empty ASEND sidecar")
    return b"".join(rows)


def decode_sidecar(data):
    if not data.endswith(b"\n"):
        raise ValueError("ASEND JSON Lines requires a final LF")
    packets, seen = [], set()
    for row in data[:-1].split(b"\n"):
        packet = decode_packet(row)
        _check_identity(packet, seen)
        packets.append(packet)
    return packets
