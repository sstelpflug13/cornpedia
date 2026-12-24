"""The Cornpedia logo, drawn the same in the galaxy page and on every other page.

To change it, replace ``app/static/cornpedia-logo.svg`` (it includes the name)
and ``app/static/favicon.png``.
"""

from base64 import b64encode
from functools import lru_cache

from cornpedia.config import ROOT

LOGO_PATH = ROOT / "app" / "static" / "cornpedia-logo.svg"


@lru_cache(maxsize=1)
def logo_img() -> str:
    """The logo as an image tag that needs no second request."""
    data = b64encode(LOGO_PATH.read_bytes()).decode("ascii")
    return '<img src="data:image/svg+xml;base64,{}" alt="Cornpedia" height="34">'.format(data)
