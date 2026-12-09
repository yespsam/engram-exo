"""Locked condition names, content profiles and independent batches for first-read screening."""
BATCHES = {"initial": range(48101, 48109), "replication": range(48201, 48209)}
PROFILE = {"baseline": "balanced", "bias": "balanced", "content_left": "left", "content_right": "right"}
HEALTHY = ("baseline", "content_left", "content_right")
