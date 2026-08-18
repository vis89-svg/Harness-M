"""Observability models.

The UsageRecord model is defined in observability/services.py.
This module re-exports it so Django's model auto-discovery works.
"""

from .services import UsageRecord

__all__ = ["UsageRecord"]
