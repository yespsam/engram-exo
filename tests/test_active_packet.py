import json
import unittest

from engram.active_packet import decode_packet, decode_sidecar, encode_packet, encode_sidecar


def sample(**fields):
    packet = dict(schema="asend.v0", intent_label="yes", delivery_status="delivered",
                  confidence=0.75, source="synthetic_fixture", model_version="fixture-1",
                  subject_id="simulation", session_id="bench", trial_id="t1",
                  timestamp_utc="2026-12-09T00:00:00Z")
    return dict(packet, **fields)


class ActivePacketTests(unittest.TestCase):
    def test_roundtrip_preserves_optional_values_and_unknown_status(self):
        p = sample(controls={"eog_control": "no"}, notes="合成", window_ms={"start": -200, "end": 0},
                   sample_rate_hz=250, confidence=None)
        self.assertEqual(decode_packet(encode_packet(p)), p)
        for status in ("unknown", "retry"):
            p = sample(intent_label="unknown", delivery_status=status)
            self.assertEqual(decode_packet(encode_packet(p)), p)

    def test_all_required_fields_and_strict_keys(self):
        p = sample()
        for key in p:
            with self.subTest(key=key), self.assertRaises(ValueError):
                encode_packet({k: v for k, v in p.items() if k != key})
        for extra in ({"studied": "left"}, {"controls": {"key": "left"}},
                      {"controls": {"eog_control": {"expected": "yes"}}},
                      {"window_ms": {"start": 0, "end": 1, "key": 1}}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                encode_packet(sample(**extra))
        raw = encode_packet(p)
        for invalid in (b'{"schema":"other",' + raw[1:], b'\xff', raw[:-1]):
            with self.assertRaises(ValueError):
                decode_packet(invalid)

    def test_scoring_notes_rejected_by_writer_and_reader(self):
        for note in (
            "score=1", "SCORED: true", "scoring complete", "accuracy: 0.75", "result: incorrect",
            '{"objective":true,"online":0}', "feedback_ms=125", "report_ms=96", "studied_at=12",
            '“groundTruth”：右', "expectedLabel was right", "reported_side: left", "is_correct = 0",
            "target_label=no", "true label: yes", "truth=left", "answer key was 1", "isCorrect=false",
            "the answer is no", "trial was incorrect, replayed", "actual_side=right", "key", "miss",
            "确认答案是左", "答案是yes", "正确：1", "评分：1", "答错", "ＳＣＯＲＥ＝１", '{"expected":"yes"}',
        ):
            with self.subTest(note=note):
                packet = sample(notes=note)
                with self.assertRaisesRegex(ValueError, "scoring"):
                    encode_packet(packet)
                with self.assertRaisesRegex(ValueError, "scoring"):
                    decode_packet(json.dumps(packet, ensure_ascii=False).encode())

    def test_audit_notes_roundtrip_verbatim(self):
        for note in (None, "keyboard checked", "ground electrode replaced", "report generated",
                     "no feedback shown", "cache miss", "online acquisition", "trigger arrived as expected",
                     "clock corrected", "underscored channel name", "错误：连接超时", "合成台架：已核对电极"):
            with self.subTest(note=note):
                packet = sample(notes=note)
                self.assertEqual(decode_packet(encode_packet(packet)), packet)

    def test_invalid_values_are_rejected(self):
        for values in (dict(schema="asend.v1"), dict(confidence=False), dict(confidence=1.01),
                       dict(confidence=float("nan")), dict(sample_rate_hz=float("inf")),
                       dict(sample_rate_hz=0), dict(window_ms={"start": True, "end": 2}),
                       dict(window_ms={"start": 0, "end": 0}), dict(source="answer_key"),
                       dict(subject_id=""), dict(timestamp_utc="2026-02-31T01:01:01Z"),
                       dict(timestamp_utc="2026-12-09T01:01:01"), dict(intent_label="unknown"),
                       dict(delivery_status="retry"), dict(notes="x" * 241)):
            with self.subTest(values=values), self.assertRaises(ValueError):
                encode_packet(sample(**values))

    def test_sidecar_identity_and_line_framing(self):
        rows = [sample(), sample(source="eog_control")]
        blob = encode_sidecar(rows)
        self.assertEqual(decode_sidecar(blob), rows)
        for rows in ([], [sample(), sample()]):
            with self.assertRaises(ValueError):
                encode_sidecar(rows)
        for invalid in (b"", blob[:-1], blob + blob, blob + b"\n"):
            with self.assertRaises(ValueError):
                decode_sidecar(invalid)
