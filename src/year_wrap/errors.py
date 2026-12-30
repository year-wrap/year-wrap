"""Errors the CLI reports.

Messages are built only from fixed phrases, the tool's own names for sheets and
columns, and row numbers. They never contain a value read from the export.
"""


class InputError(Exception):
    """The export cannot be used. Exit code 1."""


class UsageError(Exception):
    """The options cannot be used. Exit code 2."""
