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


def register(app):
    @app.route('/public/signzy/digilocker/callback/<nonce>', methods=['GET', 'POST'])
    def signzy_digilocker_callback(nonce):
        if request.method == 'GET':
            if not re.fullmatch(r'[a-f0-9]{32}', nonce):
                return jsonify(error='Not found'), 404
            response = app.make_response(render_template('digilocker_return.html', app_link=APP_LINK))
            response.headers['Cache-Control'] = 'no-store'
            response.headers['Referrer-Policy'] = 'no-referrer'
            return response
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
