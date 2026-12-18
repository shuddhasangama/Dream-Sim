"""DigiLocker callback: the page the member lands on after Allow or Cancel, plus the
sandbox notification acknowledgement. Neither is an identity approval endpoint.

GET  (payments-verify B4): Signzy sends the member's browser here after DigiLocker, on both
     Allow and Cancel. The page only sends them back into the app (dhashu://verify/digilocker,
     with a web fallback); the app then asks our server for the result. Nothing in the URL
     or the request is read, stored or trusted.
POST (sandbox only): the private tester retrieves results by requestId after human consent.
     No callback payload, URL parameter or notification is trusted as identity/consent evidence.
"""
import os
import re
from flask import jsonify, render_template, request

APP_LINK = 'dhashu://verify/digilocker'
FACE_LINK = 'dhashu://verify/face'
PACKAGE = 'com.dhashu.app'
LIVENESS_RETURN = '/public/signzy/liveness/return/'
AGREEMENT_RETURN = '/public/signzy/agreement/return/'
AGREEMENT_LINK = 'dhashu://agreement/face'


def intent_link(app_link, fallback):
    """bgv-results 6c: Android Chrome / Custom Tabs open an installed app from an intent:// link even
    after a redirect, and send the browser to the fallback (this page, ?app=missing) when it is not
    installed. Fixed values only: nothing from the request is placed in the link."""
    from urllib.parse import quote
    path = app_link.split('://', 1)[1]
    package = PACKAGE + '.simulation' if app_link == AGREEMENT_LINK else PACKAGE
    return f'intent://{path}#Intent;scheme=dhashu;package={package};S.browser_fallback_url={quote(fallback, safe="")};end'


def android_browser():
    """Only a yes/no from the User-Agent: is this an Android browser (Chrome Custom Tab)? Nothing is stored."""
    return 'android' in (request.headers.get('User-Agent') or '').lower()


def return_page(app, app_link, title, status):
    missing = request.args.get('app') == 'missing'          # the only value read, and only as a yes/no
    fallback = request.base_url + '?app=missing'
    # dec3 phone fixes B (owner, 3 Dec phone test): after DigiLocker / the live face check the member was left on
    # this page (or a white page) in the Custom Tab. Root cause: the page's timed jump to intent:// is a script
    # navigation without a user tap, and Chrome Custom Tabs block external-app navigation without one. A server
    # redirect that continues the member's own tap in DigiLocker / Signzy is allowed, so Android browsers get a 302
    # straight to the intent:// link (the app opens, closes the tab and fetches the result). The intent's fallback is
    # this page with ?app=missing, which never redirects, so there is no loop. Other browsers (iOS) keep the page.
    if not missing and android_browser():
        response = app.make_response(('', 302))
        response.headers['Location'] = intent_link(app_link, fallback)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Referrer-Policy'] = 'no-referrer'
        return response
    response = app.make_response(render_template('app_return.html', app_link=app_link, intent_link=intent_link(app_link, fallback),
                                                 title=title, status=status, missing=missing))
    response.headers['Cache-Control'] = 'no-store'
    response.headers['Referrer-Policy'] = 'no-referrer'
    return response


def register(app):
    @app.route('/public/signzy/digilocker/callback/<nonce>', methods=['GET', 'POST'])
    def signzy_digilocker_callback(nonce):
        if request.method == 'GET':
            if not re.fullmatch(r'[a-f0-9]{32}', nonce):
                return jsonify(error='Not found'), 404
            return return_page(app, APP_LINK, 'DigiLocker step finished', 'Taking you back to the DhaShu app. Your details arrive there on their own.')
        if (os.getenv('SIGNZY_DIGILOCKER_SANDBOX_CALLBACK_ENABLED') != '1'
                or os.getenv('SIGNZY_ENV', 'preproduction') != 'preproduction'
                or not re.fullmatch(r'[a-f0-9]{32}', nonce)):
            return jsonify(error='Not found'), 404
        if request.content_length and request.content_length > 1024 * 1024:
            return jsonify(error='Notification too large'), 413
        # Deliberately do not parse, echo, persist or act on provider data here.
        response = jsonify(received=True)
        response.headers['Cache-Control'] = 'no-store'
        return response

    # dec3 (P0): the stable return page for SIGNZY_DIGILOCKER_RETURN_URL (https://<api host>/public/digilocker/return).
    # Same page as the callback GET: opens dhashu://verify/digilocker, "Open DhaShu app" fallback; nothing read or stored.
    @app.get('/public/digilocker/return')
    def digilocker_return():
        return return_page(app, APP_LINK, 'DigiLocker step finished', 'Taking you back to the DhaShu app. Your details arrive there on their own.')

    # bgv-results 6c: where Signzy's live face check sends the member at the end (redirectUrl).
    # Same rules as the DigiLocker page: fixed app link, nothing read or stored, no personal data.
    @app.get(LIVENESS_RETURN + '<nonce>')
    def signzy_liveness_return(nonce):
        if not re.fullmatch(r'[a-f0-9]{32}', nonce):
            return jsonify(error='Not found'), 404
        return return_page(app, FACE_LINK, 'Face check finished', 'Taking you back to the app to check your live face result…')

    @app.get(AGREEMENT_RETURN + '<nonce>')
    def agreement_liveness_return(nonce):
        if not re.fullmatch(r'[a-f0-9]{32}', nonce):
            return jsonify(error='Not found'), 404
        return return_page(app, AGREEMENT_LINK, 'Return to your agreement', 'DhaShu will check your result.')
