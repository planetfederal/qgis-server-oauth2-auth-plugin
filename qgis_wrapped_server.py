"""
QGIS Server HTTP wrapper (OAuth 2 edition)

This is a slightly modified version of a generic QGIS Server test script,
because it also loads the OAuth plugin and filter specified in the env
var OAUTH2_AUTHORIZATION_SERVICE_PROVIDER

This script launches a QGIS Server listening on port 8081 or on the port
specified on the environment variable QGIS_SERVER_DEFAULT_PORT


.. note:: This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.
"""

import importlib
import os
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

from qgis.server import QgsServer

from oauth_settings import *

try:
    QGIS_SERVER_DEFAULT_PORT = int(os.environ["QGIS_SERVER_DEFAULT_PORT"])
except KeyError:
    QGIS_SERVER_DEFAULT_PORT = 8081
try:
    QGIS_SERVER_DEFAULT_SERVERNAME = os.environ["QGIS_SERVER_DEFAULT_SERVERNAME"]
except KeyError:
    QGIS_SERVER_DEFAULT_SERVERNAME = "localhost"


qgs_server = QgsServer()

# OAuth 2 plugin loading start
serverIface = qgs_server.serverInterface()

module = importlib.import_module(f"filters.{OAUTH2_AUTHORIZATION_SERVICE_PROVIDER}")
klass_name = f"OAuth2Filter{OAUTH2_AUTHORIZATION_SERVICE_PROVIDER.title()}"
klass = getattr(module, klass_name)
serverIface.registerFilter(klass(serverIface), 100)
# OAuth 2 plugin loading End


class Handler(BaseHTTPRequestHandler):
    def __init__(self, request, client_address, server):
        BaseHTTPRequestHandler.__init__(self, request, client_address, server)

    def do_GET(self):
        # CGI vars:
        for k, v in self.headers.dict.items():
            qgs_server.putenv(
                "HTTP_{}".format(k.replace(" ", "-").replace("-", "_").replace(" ", "-").upper()),
                v,
            )
            print(
                "Environment {}: {}".format(
                    "HTTP_{}".format(k.replace(" ", "-").replace("-", "_").replace(" ", "-").upper()),
                    v,
                )
            )
        qgs_server.putenv("SERVER_PORT", str(self.server.server_port))
        qgs_server.putenv("SERVER_NAME", self.server.server_name)
        qgs_server.putenv("REQUEST_URI", self.path)
        parsed_path = urllib.parse.urlparse(self.path)
        headers, body = qgs_server.handleRequest(parsed_path.query)
        headers_dict = dict(h.split(": ", 1) for h in headers.decode().split("\n") if h)
        try:
            self.send_response(int(headers_dict["Status"].split(" ")[0]))
        except:  # noqa: E722
            self.send_response(200)
        for k, v in headers_dict.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        content_len = int(self.headers.get("content-length", 0))
        post_body = self.rfile.read(content_len).decode()
        request = post_body[1 : post_body.find(" ")]
        self.path = self.path + "&REQUEST_BODY=" + post_body.replace("&amp;", "") + "&REQUEST=" + request
        return self.do_GET()


if __name__ == "__main__":
    server = HTTPServer((QGIS_SERVER_DEFAULT_SERVERNAME, QGIS_SERVER_DEFAULT_PORT), Handler)
    print(f"Starting server on {QGIS_SERVER_DEFAULT_SERVERNAME}:{QGIS_SERVER_DEFAULT_PORT}, use <Ctrl-C> to stop")
    server.serve_forever()
