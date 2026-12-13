"""Product and customer feedback voice agent.

The package is split so the domain and use cases do not import Pipecat,
OpenAI, Krisp, FastAPI, or SQLite. Concrete adapters live under
``feedback_agent.adapters`` and are wired in ``feedback_agent.bootstrap``.
"""

__version__ = "0.1.0"
