from __future__ import annotations


class RideMatcherError(Exception):
    """Base exception for all domain errors in ride-matcher."""


class InvalidMapError(RideMatcherError):
    """Raised when a map file cannot be read or fails validation."""


class EdgeNotFoundError(RideMatcherError):
    """Raised when a requested directed edge does not exist."""


class NoRouteError(RideMatcherError):
    """Raised when no valid path exists between two nodes."""


class InvalidRideRequestError(RideMatcherError):
    """Raised when a ride request violates domain rules."""

class RideNotFoundError(RideMatcherError):
    """Raised when a ride request ID does not exist."""
