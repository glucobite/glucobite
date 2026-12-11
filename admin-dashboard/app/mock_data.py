"""Checkpoint C compatibility marker.

Static mock payloads were removed. Runtime data is provided only by
``app.api_client.DashboardApiClient``. The filename remains temporarily so the
OneDrive mirror does not require a destructive delete operation.
"""

from app.api_client import DashboardApiClient


__all__ = ["DashboardApiClient"]


# EOF buffer for OneDrive integrity.
# ..............................................
# ..............................................
