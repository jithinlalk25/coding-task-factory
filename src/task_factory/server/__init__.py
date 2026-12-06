"""Local web UI for the task factory (FastAPI + a prebuilt React bundle in static/)."""

from .app import create_app, serve

__all__ = ["create_app", "serve"]
