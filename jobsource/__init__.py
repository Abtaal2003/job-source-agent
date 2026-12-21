"""LinkedIn Job Source agent: LinkedIn job URL -> the company's own job list page."""
from .pipeline import JobSourceAgent, Result

__all__ = ["JobSourceAgent", "Result"]
__version__ = "1.0.0"
