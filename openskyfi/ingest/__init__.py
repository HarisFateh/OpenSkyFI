"""Data acquisition and normalisation.

``helsinki_wfs`` is the bounded, fail-closed Helsinki building acquisition (pilot). ``fetchers`` covers the
other Finnish sources; ``normalise`` turns raw files into standard layers.
"""

from .helsinki_wfs import (  # noqa: F401  (public API kept for backwards compatibility)
    ATTRIBUTION,
    CATALOGUE,
    LAYER,
    URL,
    acquire_tiles,
    download_helsinki,
    make_session,
    split_bbox,
    validate_bbox,
    write_json,
)
