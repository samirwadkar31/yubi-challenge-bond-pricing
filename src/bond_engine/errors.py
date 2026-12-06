"""Typed failures. A bad bond becomes a structured error, not a wrong price."""

from __future__ import annotations


class BondEngineError(Exception):
    """Base class for every expected engine failure."""


class ConventionError(BondEngineError):
    """Term sheet or day-count input violates a stated convention."""


class MarketDataError(BondEngineError):
    """Curve or demand observations cannot be used."""


class SolverError(BondEngineError):
    """No yield or spread is consistent with the quoted price."""
