"""
QGIS Server OAuth Plugin

.. note:: This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.
"""

import importlib
import os
import sys

# noqa: F405
from PyQt5.QtCore import *
from PyQt5.QtGui import *
from qgis.core import *
from qgis.server import *

from .oauth_settings import *

sys.path.append(os.path.join(os.path.dirname(__file__)))


class OAuthQgisService(QgsService):
    # Just to avoid to execute WMS requests when auth is not valid yet

    def name(self):
        return "OAUTH"

    def version(self):
        return "1.0.0"

    def executeRequest(self, request, response, project):
        try:
            QgsMessageLog.logMessage("OAuthQgisService receive a request!")
            response.setHeader("Content-Type", "plain/text")
            response.setStatusCode(200)
            response.clear()
            response.write("Fake")
        except Exception as e:  # noqa: BLE001
            QgsMessageLog.logMessage(f"OAuthQgisService FAILED: {e}")


class OAuthServer:
    def __init__(self, serverIface):
        # Get selected filter from settings
        QgsMessageLog.logMessage("OAuthServer STARting!\n")
        try:
            module = importlib.import_module(
                f"filters.{OAUTH2_AUTHORIZATION_SERVICE_PROVIDER}",
            )
            klass_name = f"OAuth2Filter{OAUTH2_AUTHORIZATION_SERVICE_PROVIDER.title()}"
            klass = getattr(module, klass_name)
            serverIface.registerFilter(klass(serverIface), 100)
            QgsMessageLog.logMessage("OAuthServer STARTED!\n")

            serverIface.serviceRegistry().registerService(OAuthQgisService())
            QgsMessageLog.logMessage("OAuthQgisService STARTED!\n")
        except (ImportError, AttributeError) as e:
            QgsMessageLog.logMessage(f"[OAUTH2] ERROR importing provider {OAUTH2_AUTHORIZATION_SERVICE_PROVIDER} {e}")


class FakeOAuthServer:
    def __init__(self, iface):
        # Save reference to the QGIS interface
        self.iface = iface

    def initGui(self):
        # Create action that will start plugin
        self.action = QAction(QIcon(":/plugins/"), "About OAuth Server plugin", self.iface.mainWindow())
        # Add toolbar button and menu item
        self.iface.addPluginToMenu("OAuth Server plugin", self.action)
        # connect the action to the run method
        QObject.connect(self.action, SIGNAL("activated()"), self.about)

    def unload(self):
        # Remove the plugin menu item and icon
        self.iface.removePluginMenu("OAuth Server plugin", self.action)

    # run
    def about(self):
        QMessageBox.information(
            self.iface.mainWindow(),
            QCoreApplication.translate(" OAuth Server plugin", " OAuth Server plugin"),
            QCoreApplication.translate(
                " OAuth Server plugin",
                ' OAuth Server plugin is a simple OAuth implementation for QGIS Server. See the <a href="https://github.com/boundlessgeo/qgis-server-oauth2-auth-plugin/blob/master/README.rst">README</a> for more information.',
            ),
        )


if __name__ == "__main__":
    pass
