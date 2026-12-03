"""flowreview - static algorithm-flow extraction and review store.

Standard library only. Target projects are parsed with ``ast``; they are never
imported or executed by anything in this package except ``recorder`` (which is
an optional tool the user runs explicitly in their own environment).
"""

from .model import VERSION as __version__  # noqa: F401
