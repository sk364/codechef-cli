import os
from getpass import getpass

from requests_html import HTMLSession

from codechefcli.decorators import login_required
from codechefcli.helpers import (COOKIES_FILE_PATH, CSRF_TOKEN_INPUT_ID, get_csrf_token,
                                 init_session_cookie, request, set_session_cookies)

CSRF_TOKEN_MISSING = 'No CSRF Token found'
SESSION_LIMIT_FORM_ID = '#session-limit-page'
LOGIN_FORM_ID = 'ajax_login_form'
LOGOUT_BUTTON_CLASS = '.logout-link'
EMPTY_AUTH_DATA_MSG = 'Username/Password field cannot be left blank.'
SESSION_LIMIT_MSG = 'Session limit exceeded!'
INCORRECT_CREDS_MSG = 'Incorrect Credentials!'
LOGIN_SUCCESS_MSG = 'Successfully logged in!'
LOGOUT_SUCCESS_MSG = 'Successfully logged out!'
LOGIN_URL = "https://www.codechef.com/api/codechef/login"


def is_logged_in(resp):
    return not bool(resp.html.find(LOGIN_FORM_ID))


def get_form_url(rhtml):
    form = rhtml.find(SESSION_LIMIT_FORM_ID, first=True)
    return form and form.element.action


def get_other_active_sessions(rhtml):
    form = rhtml.find(SESSION_LIMIT_FORM_ID, first=True)
    inputs = form.find('input')
    inputs = inputs[:-5] + inputs[-4:]
    return {inp.element.name: dict(inp.element.items()).get('value', '') for inp in inputs}


def disconnect_active_sessions(session, login_resp_html):
    token = get_csrf_token(login_resp_html, CSRF_TOKEN_INPUT_ID)
    post_url = get_form_url(login_resp_html)
    other_active_sessions = get_other_active_sessions(login_resp_html)

    resp = request(
        session=session, method='POST', url=post_url, data=other_active_sessions, token=token)
    if resp and hasattr(resp, 'status_code') and resp.status_code == 200:
        return [{'data': LOGIN_SUCCESS_MSG}]
    return [{'code': 503}]


def save_session_cookies(session, username):
    session.cookies.set_cookie(init_session_cookie("username", username))
    session.cookies.save(ignore_expires=True, ignore_discard=True)


def make_login_req(username, password, disconnect_sessions):
    with HTMLSession() as session:
        set_session_cookies(session)

        # Fetch a page first so the session gets its cookies and we can
        # extract the CSRF token CodeChef expects on the login POST.
        # Without this the login POST is rejected / has no token to send.
        resp = request(session=session)
        token = resp and get_csrf_token(resp.html, CSRF_TOKEN_INPUT_ID)
        if not token:
            return [{'data': CSRF_TOKEN_MISSING, 'code': 500}]

        data = {
            'name': username,
            'pass': password,
            'form_id': LOGIN_FORM_ID,
            'csrfToken': token,
        }

        resp = request(
            url=LOGIN_URL, session=session, method='POST', data=data, token=token)

        if resp.status_code != 200:
            return [{'code': 503}]

        # Current login endpoint answers with JSON; older/HTML responses
        # (session-limit page, logout button) are handled below.
        try:
            resp_json = resp.json()
        except (TypeError, ValueError):
            resp_json = None

        if isinstance(resp_json, dict) and 'status' in resp_json:
            if resp_json.get('status') == "success":
                save_session_cookies(session, username)
                return [{'data': LOGIN_SUCCESS_MSG}]
            return [{'data': INCORRECT_CREDS_MSG, 'code': 400}]

        resp_html = resp.html
        if resp_html.find(SESSION_LIMIT_FORM_ID):
            if disconnect_sessions:
                resps = disconnect_active_sessions(session, resp_html)
                save_session_cookies(session, username)
                return resps
            logout(session=session)
            return [{'data': SESSION_LIMIT_MSG, 'code': 400}]
        elif resp_html.find(LOGOUT_BUTTON_CLASS):
            save_session_cookies(session, username)
            return [{'data': LOGIN_SUCCESS_MSG}]
        return [{'data': INCORRECT_CREDS_MSG, 'code': 400}]


def login(username=None, password=None, disconnect_sessions=False):
    if username is None:
        username = input('Username: ')
    if password is None:
        password = getpass()

    if username and password:
        return make_login_req(username, password, disconnect_sessions)
    return [{'data': EMPTY_AUTH_DATA_MSG, 'code': 400}]


@login_required
def logout(session=None):
    resp = request(session=session, url='/logout')
    if resp.status_code == 200:
        if os.path.exists(COOKIES_FILE_PATH):
            os.remove(COOKIES_FILE_PATH)
        return [{'data': LOGOUT_SUCCESS_MSG}]
    return [{'code': 503}]
