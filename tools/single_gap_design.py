"""Predeclared scene roster for the paired single-gap retest experiment."""
from engram.probe_reader import SINGLE_GAP
from tools.codebook_design import CONDITIONS

BATCHES = {"initial": range(51101, 51109), "replication": range(51201, 51209)}
ARMS = ("A", SINGLE_GAP)
