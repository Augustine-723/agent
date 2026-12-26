"""Regime-disjoint deterministic RNG stream derivation (resolves RI-001 shared-RNG confound).

Replaces naive `seed + 999` reuse across regimes/splits with domain-separated SHA-256
seed derivation, recording verifiable per-episode seed manifests.
"""
import hashlib
import random


def derive_episode_seed(*, regime: str, split: str, policy_epoch: int, seed: int) -> int:
    """Derive an independent 64-bit integer seed unique to (regime, split, policy_epoch, seed)."""
    if not str(regime).strip() or not str(split).strip():
        raise ValueError("regime and split must be non-empty")
    if isinstance(policy_epoch, bool) or not isinstance(policy_epoch, int) or policy_epoch < 0:
        raise ValueError(f"invalid policy_epoch: {policy_epoch!r}")
    if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
        raise ValueError(f"invalid seed: {seed!r}")
    key = f"duo-eval-rng-v1|{regime}|{split}|{policy_epoch}|{seed}".encode("utf-8")
    digest = hashlib.sha256(key).digest()
    return int.from_bytes(digest[:8], "big")


def make_episode_rng(*, regime: str, split: str, policy_epoch: int, seed: int) -> tuple[random.Random, int]:
    ep_seed = derive_episode_seed(regime=regime, split=split, policy_epoch=policy_epoch, seed=seed)
    return random.Random(ep_seed), ep_seed
