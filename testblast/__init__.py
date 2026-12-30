"""testblast: see which tests your change can break."""

from .graph import Analysis, AnalysisError, analyze

__all__ = ["Analysis", "AnalysisError", "__version__", "analyze"]
__version__ = "1.0.0"
