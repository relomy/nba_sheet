import logging
import logging.config
import os
import pickle
import time

import requests
import requests.cookies


class EtrService:
    COOKIE_FILE = "cookies_etr.pkl"
    COOKIE_EXPIRATION = 24 * 60 * 60  # 24 hours in seconds

    def __init__(
        self, username, password, logger: logging.Logger | None = None
    ) -> None:
        self.logger = logger or logging.getLogger(__name__)
        self.session = requests.Session()
        self.login_url = "https://establishtherun.com/wp-login.php"
        self.account_url = "https://establishtherun.com/my-account/"
        self.username = username
        self.password = password
        self.is_logged_in = False

    def login(self):
        # Attempt to load cookies from file if available
        if self.load_cookies() and self.is_logged_in:
            if self.logger:
                self.logger.info("Session loaded from cookies.")
            return

        # Payload for the login form
        payload = {
            "log": self.username,
            "pwd": self.password,
            "rememberme": "forever",
            "wp-submit": "Log In",
            "redirect_to": "https://establishtherun.com/wp-admin/",
            "testcookie": "1",
        }

        # Send the login request
        _ = self.session.post(self.login_url, data=payload, allow_redirects=True)
        account_response = self.session.get(self.account_url)

        # Check if login was successful by inspecting the response
        if "You are logged in to" in account_response.text:
            self.is_logged_in = True
            self.save_cookies()  # Save cookies after successful login
            self.logger.info("Logged in successfully.")
        else:
            self.logger.warning("Login failed.")

    def save_cookies(self):
        try:
            with open(self.COOKIE_FILE, "wb") as fp:
                pickle.dump((self.session.cookies, time.time()), fp)
            if self.logger:
                self.logger.info("Cookies saved successfully.")
        except Exception as ex:
            if self.logger:
                self.logger.error(f"Failed to save cookies: {ex}")

    def load_cookies(self):
        if os.path.exists(self.COOKIE_FILE):
            # Check if the file size is greater than 0
            if os.path.getsize(self.COOKIE_FILE) == 0:
                if self.logger:
                    self.logger.info("Cookie file is empty. Deleting it.")
                os.remove(self.COOKIE_FILE)
                return False

            try:
                with open(self.COOKIE_FILE, "rb") as fp:
                    cookies, timestamp = pickle.load(fp)

                    # Validate the loaded data
                    if not isinstance(
                        cookies, requests.cookies.RequestsCookieJar
                    ) or not isinstance(timestamp, float):
                        raise ValueError("Invalid cookie file format.")

                    # Check if the cookies are still valid within the 24-hour window
                    if time.time() - timestamp < self.COOKIE_EXPIRATION:
                        self.session.cookies.update(cookies)
                        # Verify that the cookies are valid by checking account page
                        if self.verify_login():
                            self.is_logged_in = True
                            return True
                    else:
                        if self.logger:
                            self.logger.info("Cookies have expired.")
            except (pickle.UnpicklingError, ValueError, EOFError) as ex:
                self.logger.error(f"Error loading cookies: {ex}")
                if self.logger:
                    self.logger.warning(
                        "Cookie file is invalid or corrupted. It will be ignored."
                    )
                # Optionally delete the corrupted cookie file
                os.remove(self.COOKIE_FILE)
        return False

    def verify_login(self):
        # Check if the current session is logged in by requesting the account page
        account_response = self.session.get(self.account_url)
        return "You are logged in to" in account_response.text

    def get(self, url):
        # Perform a GET request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.get(url)
        return response

    def post(self, url, data=None):
        # Perform a POST request to the specified URL with stored session cookies
        if not self.is_logged_in:
            self.login()
        response = self.session.post(url, data=data)
        return response
