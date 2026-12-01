"""signup-pay (owner, 1 Dec): DigiLocker always asks for Aadhaar + PAN + the Aadhaar photo for a
new session (consent digilocker-screening-v3); older consent versions never start a new session.
When the member's DigiLocker has no PAN document, the app shows one clear screen with Try again,
which reads the same consent session again: no new link, so none of the 5 daily tries is used.
All provider calls are mocked (no Signzy, no UIDAI)."""
import json
import uuid
from unittest.mock import patch

import bgv_app
import bgv_bundle
import db
import digilocker_signup as service
from api_contract import ApiError
import test_bgv_bundle
import test_digilocker_signup

# Fixtures only: the parent classes' own tests run in their own files.
_Signup = type('_Signup', (test_digilocker_signup.DigiLockerSignupTests,),
               {k: None for k in dir(test_digilocker_signup.DigiLockerSignupTests) if k.startswith('test_')})
_Bundle = type('_Bundle', (test_bgv_bundle.BundleTests,),
               {k: None for k in dir(test_bgv_bundle.BundleTests) if k.startswith('test_')})


class NewSessionPayloadTests(_Signup):
    def test_a_new_session_requests_aadhaar_pan_and_the_aadhaar_photo(self):
        call = self.provider({'result': {'requestId': 'request_12345678', 'url': 'https://api.digitallocker.gov.in/public/oauth2/1/authorize'}})
        service.create(self.conn, 'u1', self.body)
        sent = json.loads(call.call_args.args[0].data)
        self.assertEqual(sent['docType'], ['ADHAR', 'PANCR'])
        self.assertIs(sent['getEAadhaarJpeg'], True)
        stored = self.conn.execute('SELECT consent_version FROM "DigiLockerSession"').fetchone()[0]
        self.assertEqual(stored, 'digilocker-screening-v3')

    def test_an_older_consent_never_starts_a_new_session(self):
        for old in (service.VERSION, 'digilocker-identity-v1'):
            body = {**self.body, 'request_id': str(uuid.uuid4()), 'consent_version': old}
            with patch('signzy.client.Client.execute', side_effect=AssertionError('no provider call for an old consent')):
                with self.assertRaises(ApiError) as caught:
                    service.create(self.conn, 'u1', body)
            self.assertIn(caught.exception.code, {'agreement_changed', 'validation_error'})
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "DigiLockerSession"').fetchone()[0], 0)

    def test_the_offered_consent_is_always_v3(self):
        self.assertEqual(service.view(self.conn, 'u1')['consent_version'], 'digilocker-screening-v3')


class PanMissingTests(_Bundle):
    def finish_without_pan(self):
        self.session(); bgv_bundle.schedule(self.conn)
        with patch('bgv_app.Client.execute', side_effect=lambda op, values, **kw: self.missing_details(op, values, kw)):
            for _ in range(6):
                bgv_app.work_one(self.conn); bgv_bundle.schedule(self.conn)

    def test_no_pan_in_digilocker_offers_try_again_and_it_reads_the_session_again(self):
        self.finish_without_pan()
        view = bgv_bundle.view(self.conn, 'u1')
        self.assertEqual(view['pan_state'], 'not_shared')
        self.assertTrue(view['pan_retry_available'])
        sessions_before = self.conn.execute('SELECT COUNT(*) FROM "DigiLockerSession"').fetchone()[0]
        with patch('auth_sessions.throttle', return_value=True):
            bgv_bundle.pan_retry(self.conn, 'u1')
        detail = db.fetch_one(self.conn, 'BgvRequest', operation='digilocker_details')
        self.assertEqual(detail['state'], 'queued')                          # the same session is read again
        self.assertEqual(bgv_bundle.view(self.conn, 'u1')['pan_state'], 'pending')
        # No new DigiLocker link: none of the 5 daily tries is used.
        self.assertEqual(self.conn.execute('SELECT COUNT(*) FROM "DigiLockerSession"').fetchone()[0], sessions_before)
        # The member added PAN in DigiLocker: the next read finds it.
        with patch('bgv_app.Client.execute', side_effect=lambda op, values, **kw: self.execute(op, values, **kw)):
            for _ in range(4):
                bgv_app.work_one(self.conn); bgv_bundle.schedule(self.conn)
        after = bgv_bundle.view(self.conn, 'u1')
        self.assertEqual(after['pan_state'], 'received')
        self.assertFalse(after.get('pan_retry_available'))

    def test_try_again_only_when_pan_was_missing_and_is_rate_limited(self):
        self.session(); bgv_bundle.schedule(self.conn)
        with patch('bgv_app.Client.execute', side_effect=lambda op, values, **kw: self.execute(op, values, **kw)):
            for _ in range(6):
                bgv_app.work_one(self.conn); bgv_bundle.schedule(self.conn)
        with self.assertRaises(ApiError) as caught:                          # PAN already received
            bgv_bundle.pan_retry(self.conn, 'u1')
        self.assertEqual(caught.exception.code, 'not_pending')
        with self.assertRaises(ApiError):                                    # another member: nothing to retry
            bgv_bundle.pan_retry(self.conn, 'u2')

    def test_try_again_respects_the_rate_limit(self):
        self.finish_without_pan()
        with patch('auth_sessions.throttle', return_value=False):
            with self.assertRaises(ApiError) as caught:
                bgv_bundle.pan_retry(self.conn, 'u1')
        self.assertEqual(caught.exception.code, 'rate_limited')
        self.assertNotEqual(db.fetch_one(self.conn, 'BgvRequest', operation='digilocker_details')['state'], 'queued')


if __name__ == '__main__':
    import unittest
    unittest.main()


class EmploymentNoRecordTests(_Bundle):
    """full-journey (owner, 1 Dec live check): Signzy employment "No record(s) found" is a valid
    outcome (the same as an empty record list), never "could not run, we will try again" (unavailable)."""
    def test_no_records_found_is_a_reviewable_result(self):
        self.session(); bgv_bundle.schedule(self.conn)
        def execute(op, values, **kw):
            if op != 'employment_history':
                return self.execute(op, values, **kw)
            kw['evidence_sink']({'receipt_id': str(uuid.uuid4()), 'provider_response': {'http_status': 404, 'json': {'error': {'message': 'No record(s) found'}}}})
            return {'http_status': 404, 'error_code': 'no_records_found'}
        with patch('bgv_app.Client.execute', side_effect=execute):
            for _ in range(12):
                bgv_bundle.schedule(self.conn)
                bgv_app.work_one(self.conn)
        employer = db.fetch_one(self.conn, 'BgvRequest', operation='current_employer')
        self.assertIsNotNone(employer)
        # The existing rule for an empty record list: not confirmed, and it does not establish unemployment.
        self.assertEqual(employer['state'], 'not_confirmed')
        self.assertNotEqual(employer['state'], 'unavailable')
        self.assertIn('does not establish unemployment', employer['summary_json'])
