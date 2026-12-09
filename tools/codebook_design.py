"""Paired normal and biased channels for each of the three episode populations."""
BATCHES = {"initial": range(49101, 49109), "replication": range(49201, 49209)}
CONDITIONS = {f"{channel}_{profile}": (channel, profile)
              for channel in ("baseline", "bias") for profile in ("balanced", "left", "right")}
