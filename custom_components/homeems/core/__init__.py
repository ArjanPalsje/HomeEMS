"""HomeEMS core: pure-Python building blocks without Home Assistant imports.

Every module in this package works on plain numbers and epoch timestamps
(seconds, UTC), so it can be unit-tested and reused outside Home Assistant.
The Home Assistant glue (reading entities, writing setpoints) lives in the
``adapters`` package and in ``coordinator.py``.
"""
