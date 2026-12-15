"""
QGIS Server OAuth Auth0 filter

.. note:: This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.
"""

import json

import requests

from oauth_settings import *

from .base import OAuth2FilterBase


class OAuth2FilterAuth0(OAuth2FilterBase):
    verify_url = bool(OAUTH2_VERIFY_URL)

    def verify_access_token(self, access_token):
        """
        This is not implemented by all providers (Google and auth0 do)
        Returns the user profile as returned by the verify endpoint
        """
        if not self.verify_url:
            return False
        response = requests.get(self.verify_url, headers={"Authorization", f"Bearer {access_token}"})
        # Invalid token returns 400
        if response.status_code != 200:
            return False
        try:
            profile = json.loads(response.text)
            if profile.get("clientID", "") == OAUTH2_CLIENT_ID:
                return profile
        except:  # noqa: E722
            return False
