"""Pigeon package — the target module layout described in the 2026-09-17 plan.

This package is added *alongside* the legacy `pigeon.py`. Nothing imports it
yet; the legacy entry point keeps working untouched. Day 1 only lands the
display layer and the price model so both can be verified against captured
golden output before anything is switched over.
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
