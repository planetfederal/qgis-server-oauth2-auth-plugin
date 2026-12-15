"""
This script initializes the plugin, making it known to QGIS.
"""

# import os
# import site

from qgis.core import *

# site.addsitedir(os.path.abspath(os.path.dirname(__file__) + "/ext-libs"))


def serverClassFactory(serverIface):
    from .oauth_server import OAuthServer

    return OAuthServer(serverIface)


def classFactory(iface):
    from .oauth_server import FakeOAuthServer

    return FakeOAuthServer(iface)
