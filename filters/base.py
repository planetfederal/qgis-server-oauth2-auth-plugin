"""
QGIS Server OAuth 2 Base filter

.. note:: This program is free software; you can redistribute it and/or modify
it under the terms of the GNU General Public License as published by
the Free Software Foundation; either version 2 of the License, or
(at your option) any later version.
"""

import hashlib
import os
import traceback
from time import time
from urllib import parse as urlparser

import jwt
from qgis.core import *
from qgis.server import *

from oauth_settings import *

from .cache import SqliteCache
from .oauth_client import OAuthClient


class OAuthException(Exception):
  def __init__(self, error_code, msg):
    super().__init__(msg)
    self.error_code = error_code


def str2bool(string: str):
  return string.lower() == "true" or string.lower() == "1" or string.lower() == "on" or string.lower() == "yes"


class OAuth2FilterBase(QgsServerFilter):
  """
  Base class for OAuth 2, standard implementations just need to
  define class properties:

  access_token_url = 'https://www.googleapis.com/oauth2/v4/token'
  authenticate_url = 'https://accounts.google.com/o/oauth2/v2/auth'

  And optionally:

  scope = 'some_scope'

  """

  def __init__(self, serverIface):
    super().__init__(serverIface)
    # Configuration variables
    self.access_token_url = OAUTH2_ACCESS_TOKEN_URL
    self.authenticate_url = OAUTH2_AUTHENTICATE_URL
    self.verify_tls = str2bool(OAUTH2_VERIFY_TLS)
    self.debug = str2bool(OAUTH2_DEBUG)
    self.force_https = str2bool(OAUTH2_FORCE_HTTPS)

    self.scope = OAUTH2_SCOPE

    # Store request_token -> dicts of request_token information
    self.request_storage = SqliteCache("/tmp/outh2_request_storage")
    # Store oauth_token -> dict of oauth token information
    self.token_storage = SqliteCache("/tmp/outh2_token_storage")

    self.log(f"init: access_token_url:{self.access_token_url}")
    self.log(f"init: authenticate_url:{self.authenticate_url}")
    self.log(f"init: scope:{self.scope}")
    self.log(f"init: verify_tls:{self.verify_tls}")
    self.log(f"init: force_https:{self.force_https}")
    self.log(f"init: debug:{self.debug}")

  def log(self, msg):
    QgsMessageLog.logMessage(f"[OAUTH2] {msg}")

  def logDebug(self, msg):
    if self.debug:
      QgsMessageLog.logMessage(f"[OAUTH2/DEBUG] {msg}")

  def get_current_url(self):
    iface = self.serverInterface()
    is_https = str2bool(iface.getEnv("HTTPS")) or self.force_https
    url = "http{}://{}".format(
      "s" if is_https else "",
      os.environ.get("QGIS_SERVER_NAME"),
    )
    if iface.getEnv("SERVER_PORT") != "80":
      url = "{}:{}".format(url, iface.getEnv("SERVER_PORT"))
    url = "{}{}".format(url, iface.getEnv("REQUEST_URI"))
    return url

  def get_callback_url(self):
    """Some oauth implementations might need a particular callback: overrideable"""
    # scheme, domain, path, params, query, fragment = urlparser.urlparse(self.get_current_url())
    self.logDebug(f"get_callback_url: server name={os.environ.get('QGIS_SERVER_NAME')}")
    # parsed = urlparser.urlparse(self.get_current_url())
    is_https = str2bool(self.serverInterface().getEnv("HTTPS")) or self.force_https
    return urlparser.urlunparse(("https" if is_https else "http", os.environ.get("QGIS_SERVER_NAME"), "callback/", "", "", ""))

  def redirect(self, url):
    self.log(f"Redirecting: {self.redirect_url}")
    request = self.serverInterface().requestHandler()
    request.clear()
    request.setResponseHeader("Status", "302 Found")
    request.setResponseHeader("Location", self.redirect_url)
    request.setStatusCode(302)

    request.appendBody("Redirecting...".encode())  # noqa: UP012

  def error(self):
    request = self.serverInterface().requestHandler()
    request.clear()
    request.setStatusCode(self.exception.error_code)
    if self.exception.error_code == 401:
      resp_code = f"401 Unauthorized '{self.exception}'"
      request.setResponseHeader(" WWW-Authenticate", 'Bearer realm="QGIS Server"')
    else:
      resp_code = f"500 Internal Server Error '{self.exception}'"
    self.log("Sending error: ")
    for line in traceback.format_exception(self.exception):
      self.log(f"   {line}")
    request.setResponseHeader("Status", resp_code)

    request.appendBody(f"401 Unauthorized: {self.exception}".encode())

  def login(self):
    self.logDebug("login: STARTING")
    try:
      request_token = self.request_storage["request_token"]
    except KeyError:
      # Step 1. Get (build) an authorization code
      request_token = hashlib.md5(str(time()).encode("utf-8")).hexdigest()

      # Step 2. Store the request token and the current URL in a session for later use.
      url = self.get_current_url()
      self.request_storage[request_token] = url
      self.log(f"login: saved in cache: {request_token} = {url}")

    # Step 3. Redirect the user to the authentication URL.
    client = OAuthClient(
      OAUTH2_CLIENT_ID,
      OAUTH2_CLIENT_SECRET,
      self.get_callback_url(),
      self.authenticate_url,
      self.access_token_url,
      self.verify_tls,
    )
    self.redirect_url = client.get_authorization_code_uri(state=request_token)
    if self.scope is not None:
      self.redirect_url += f"&scope={self.scope}"

    self.logDebug(f"login DONE url:{self.redirect_url}")

  def authenticated(self, request_token, verifier_token):
    """
    Call OAuth endpoint to verify the request tokens.
    Return the access_token and the real (original) callback_url
    Raise OAuthException on error.
    """
    # Check the verifier_token (state)
    self.logDebug("authenticated: STARTING")
    try:
      real_callback_url = self.request_storage[request_token]
    except KeyError as e:
      raise OAuthException(401, f"Invalid request_token {request_token}!") from e
    iface = self.serverInterface()
    request = iface.requestHandler()

    # Step 1. Use the request token in the session to build a new client.
    callback_url = self.get_callback_url()
    self.logDebug(f"authenticated: will create client with callback_url:{callback_url} / access_token_url:{self.access_token_url}")
    client = OAuthClient(
      OAUTH2_CLIENT_ID,
      OAUTH2_CLIENT_SECRET,
      callback_url,
      self.authenticate_url,
      self.access_token_url,
      self.verify_tls,
    )

    # Step 2. Request the authorized access token from Github.
    self.logDebug(f"authenticated: Calling client.get_token with verifier_token:{verifier_token}")
    content = client.get_token(verifier_token)
    """
        You get back something like this:
        u'access_token=a9f2e579db08e3883a24c46f2eaa55a67995ade6&scope=&token_type=bearer'

        or a json dict:

        {u'access_token': u'ya29.Ci8ZAw0tufxVB_lWgrwmP-TGPg5mlNkCH9cWDXDwqO-hxpV8Bv8jySkQQxX2jy-JoA',
         u'token_type': u'Bearer',
         u'expires_in': 3600,
         u'id_token': u'uG6K7zS0F4VUsaQmZSE4h81Q'}
        """
    self.log(f"authenticated: Got content: {content}")
    del self.request_storage[request_token]
    try:
      access_token = dict(urlparser.parse_qsl(content))
    except (AttributeError, TypeError):
      access_token = content
      try:
        claims = jwt.decode(
          str(access_token["access_token"]).encode("utf-8"),
          options={"verify_signature": False},
        )
        self.log(f"authenticated: claims: {claims}")
      except Exception as e:
        self.log(f"authenticated: unable to read claims: {e}")
    self.token_storage[access_token["access_token"]] = str(access_token).encode("utf-8")
    self.log(f"authenticated: Storing access_token {access_token}")

    # Clear the parameterMap
    request.removeParameter("ACCESS_TOKEN")
    request.removeParameter("SCOPE")
    request.removeParameter("TOKEN_TYPE")

    self.logDebug(f"authenticated: DONE token:{access_token['access_token']} / url:{real_callback_url}")
    return access_token["access_token"], real_callback_url

  def verify_access_token(self, access_token):
    """
    This is not implemented by all providers (Google and Auth0 do)
    The RFC is: https://tools.ietf.org/html/rfc7662
    Default implementation return False
    OAUTH2_VERIFY_URL env var can be used to specify the verify URL
    """
    return False

  def get_access_token(self):
    """
    Implements the logic to obtain a valid access_token.
    Raise OAuthException on error.
    """
    self.logDebug("get_access_token: STARTING")
    request = self.serverInterface().requestHandler()
    params = request.parameterMap()
    access_token = None
    # 1: search in the bearer
    auth_header = params.get("HTTP_AUTHORIZATION", "")
    if not auth_header:
      auth_header = self.serverInterface().getEnv("HTTP_AUTHORIZATION")
    if auth_header.find("Bearer ") == 0:
      access_token = auth_header[6:]
      self.log(f"get_access_token: got HTTP_AUTHORIZATION bearer: {access_token}")

    # 2: search in the query string ...
    #    or search in the POST body
    if not access_token:
      access_token = params.get("ACCESS_TOKEN", None)
      if access_token:
        self.log(f"get_access_token: got access_token from requests: {access_token}")

    # 3: verify the access_token we have found in header or request
    if access_token:
      # Search in cache
      if self.token_storage.get(access_token):
        self.log("get_access_token: access_token is verified!")
        return access_token  # is valid!
      else:
        self.logDebug("get_access_token: access_token is NOT verified, checking profile...")
        # Check verify_url
        profile = self.verify_access_token(access_token)
        if profile:
          self.token_storage[access_token] = profile
          self.log(f"get_access_token: access_token is verified with profile:{profile}!")
          return access_token  # is valid!
        raise OAuthException(401, "get_access_token: access_token is NOT verified!")

    # 4: Search for token from verify step
    #    NOTE: this is not the access_token but a request_token!
    verifier_token = params.get("CODE", None)
    request_token = params.get("STATE", None)
    if verifier_token is not None and request_token is not None:
      try:
        self.logDebug("get_access_token: will check auth")
        access_token, real_callback_url = self.authenticated(request_token, verifier_token)
        self.logDebug("get_access_token: will compute redirect")
        # Redirect
        url = real_callback_url
        scheme, domain, path, params, query, fragment = urlparser.urlparse(url)
        query_params = dict(urlparser.parse_qsl(query))
        # Add access_token to the url
        query_params["access_token"] = access_token
        query = "&".join([f"{k}={v}" for k, v in query_params.items()])
        url = urlparser.urlunparse((scheme, domain, path, params, query, fragment))
        self.log(f"get_access_token: set redirect_url = {url}")
        self.redirect_url = url
        return access_token
      except Exception as e:
        raise OAuthException(500, "Cannot verify access_token!") from e

    self.logDebug("get_access_token: DONE")
    return None

  # def onRequestReady(self):
  #     self.requestReady()

  def requestReady(self):
    self.logDebug("requestReady: STARTING")
    self.redirect_url = None
    self.access_token = None
    self.exception = None
    request = self.serverInterface().requestHandler()

    params = request.parameterMap()
    for k, v in params.items():
      self.logDebug(f"requestReady: Request parameters: {k}: {v}")

    def should_handle_auth(request):
      request.setParameter("SERVICE", "OAUTH")
      request.setParameter("REQUEST", "LOGIN")
      request.setParameter("VERSION", "1.0.0")

    # Check settings:
    if not OAUTH2_CLIENT_ID or not OAUTH2_CLIENT_SECRET:
      self.exception = OAuthException(500, "Configuration error: OAUTH2_CLIENT_ID or OAUTH2_CLIENT_SECRET are not set!")
      request.setParameter("DENIED", "Bad_conf")
      should_handle_auth(request)

    else:
      # Try to get a valid access_token
      try:
        self.access_token = self.get_access_token()
        self.logDebug(f"requestReady: access_token: {self.access_token}")
        if self.access_token is None:
          # We need to login: skip the core server processing
          self.logDebug("requestReady: receive a NON authenticated request, skip the core server processing for login")
          should_handle_auth(request)
        else:
          if request.parameterMap().get("SERVICE") is None:
            self.logDebug("requestReady: receive a callback request, skip the core server processing for redirect")
            should_handle_auth(request)
          else:
            self.logDebug("requestReady: receive a VALIDATED request for qgis-server")
            request.removeParameter("ACCESS_TOKEN")

      except OAuthException as e:
        self.exception = e
        self.log(f"requestReady: we failed with {e}")
        request.setParameter("DENIED", "Bad_token")
        should_handle_auth(request)

    self.logDebug("requestReady: DONE")

  def responseComplete(self):
    self.logDebug("responseComplete: START")
    request = self.serverInterface().requestHandler()
    params = request.parameterMap()

    for k, v in params.items():
      self.logDebug(f"responseComplete: Request parameters: {k}: {v}")

    # REQUEST is OAUTH2: we need to login
    if request.parameterMap().get("REQUEST") == "LOGIN" and request.parameterMap().get("SERVICE") == "OAUTH" and not self.redirect_url:
      self.logDebug("responseComplete: end of skip, should login")
      try:
        # Check if the auth was denied
        if request.parameterMap().get("DENIED"):
          if self.exception is None:
            raise OAuthException(500, f"Authorization denied by the user! {request.parameterMap().get('DENIED')}")
          else:
            raise self.exception
        self.logDebug("responseComplete: will login")
        self.login()
      except OAuthException as e:
        # Set an error
        self.exception = e

    # Handle redirects, can be set by login() or authenticated()
    if self.redirect_url:
      self.logDebug("responseComplete: will redirect")
      self.redirect(self.redirect_url)

    # Handle errors
    if self.exception is not None:
      self.error()

    self.logDebug("responseComplete: DONE")
