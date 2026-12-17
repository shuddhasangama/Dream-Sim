"""guru-batch: date-prep checklist (C), reply feedback (F), delete-all purge, partner
privacy, the provider's "Test Guru AI" diagnose() for every outcome, and the owner-only
admin Guru report and test action. Never calls OpenAI: urlopen is faked."""
import io
import json
import logging
import os
import socket
import unittest
from unittest import mock
from urllib.error import HTTPError

import db
import guru_extras
import guru_provider
import test_admin_dashboard
import test_guru_navigator

_Guru = type('_Guru', (test_guru_navigator.GuruNavigatorTests,),
             {k: None for k in dir(test_guru_navigator.GuruNavigatorTests) if k.startswith('test_')})
_Admin = type('_Admin', (test_admin_dashboard.AdminDashboardTests,),
              {k: None for k in dir(test_admin_dashboard.AdminDashboardTests) if k.startswith('test_')})
AI_ON = {'DHASHU_GURU_AI_ENABLED': '1', 'OPENAI_API_KEY': 'sk-test-only-NEVER-LOGGED', 'DHASHU_GURU_MODEL': 'small-test-model'}


def fake_response(body):
    cm = mock.MagicMock()
    cm.__enter__.return_value.read.return_value = json.dumps(body).encode()
    return cm


class ChecklistAndFeedbackTests(_Guru):
    def put(self, path, body, uid='owner'):
        return self.request('/guru/' + path, uid=uid, method='PUT', body=body)

    def test_checklist_is_private_saved_on_the_server_and_scoped_to_the_current_date(self):
        state = self.req('checklist').json['data']
        self.assertTrue(state['available'])
        self.assertEqual([i['key'] for i in state['items']], list(guru_extras.CHECKLIST_KEYS))
        saved = self.put('checklist', {'ticks': {'arrive': True, 'phone': True}}).json['data']
        self.assertEqual({i['key'] for i in saved['items'] if i['done']}, {'arrive', 'phone'})
        self.assertEqual({i['key'] for i in self.req('checklist').json['data']['items'] if i['done']}, {'arrive', 'phone'})
        # The partner sees only their own (empty) checklist, never the owner's ticks.
        self.assertFalse(any(i['done'] for i in self.req('checklist', uid='partner').json['data']['items']))
        self.assertNotIn('"arrive": true', self.req('state', uid='partner').get_data(as_text=True))
        for body in ({'ticks': {'unknown': True}}, {'ticks': {'arrive': 'yes'}}, {'ticks': []}, {}):
            self.assertEqual(self.put('checklist', body).status_code, 400, body)

    def test_checklist_unavailable_without_a_current_date(self):
        pair = db.fetch_one(self.conn, 'LockIn', id='lock-1'); pair['status'] = 'released'; db.insert_row(self.conn, 'LockIn', pair)
        self.assertFalse(self.req('checklist').json['data']['available'])
        r = self.put('checklist', {'ticks': {'arrive': True}})
        self.assertEqual((r.status_code, r.json['error']['code']), (409, 'unavailable'))

    def test_feedback_references_a_reply_without_copying_text_and_stays_private(self):
        topic = self.topic()
        history = self.req('private', {'action': 'message', 'topic': topic, 'text': 'my private worry', 'request_id': 'f1'}).json['data']['history']
        reply = next(m for m in history if m['role'] == 'guru')
        r = self.req('feedback', {'message_at': reply['at'], 'rating': 'down', 'reason': 'Too general'})
        self.assertEqual(r.status_code, 200, r.json)
        self.req('feedback', {'message_at': reply['at'], 'rating': 'up'})            # second tap updates, never duplicates
        rows = db.fetch_all(self.conn, 'GuruFeedback')
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]['rating'], rows[0]['topic'], rows[0]['user_id']), ('up', topic, 'owner'))
        self.assertNotIn('my private worry', json.dumps(rows))
        self.assertNotIn(reply['text'], json.dumps(rows))
        self.assertEqual(self.req('state').json['data']['feedback'], {reply['at']: 'up'})
        self.assertEqual(self.req('state', uid='partner').json['data']['feedback'], {})
        # A partner cannot rate the owner's reply (it is not in their history).
        self.assertEqual(self.req('feedback', {'message_at': reply['at'], 'rating': 'up'}, uid='partner').status_code, 404)
        for body in ({'message_at': reply['at'], 'rating': 'meh'}, {'message_at': reply['at'], 'rating': 'up', 'reason': 'x' * 141}, {'rating': 'up'}):
            self.assertEqual(self.req('feedback', body).status_code, 400, body)

    def test_delete_all_guru_data_removes_checklist_and_feedback(self):
        topic = self.topic()
        history = self.req('private', {'action': 'message', 'topic': topic, 'text': 'hello there', 'request_id': 'd1'}).json['data']['history']
        self.req('feedback', {'message_at': history[-1]['at'], 'rating': 'up'})
        self.put('checklist', {'ticks': {'venue': True}})
        self.put('checklist', {'ticks': {'venue': True}}, uid='partner')
        state = self.req('private', {'action': 'delete_private'}).json['data']
        self.assertEqual((state['history'], state['memories'], state['feedback']), ([], [], {}))
        self.assertEqual(db.fetch_all(self.conn, 'GuruFeedback', user_id='owner'), [])
        self.assertEqual(db.fetch_all(self.conn, 'GuruChecklist', user_id='owner'), [])
        self.assertEqual(len(db.fetch_all(self.conn, 'GuruChecklist', user_id='partner')), 1)   # the partner's own data stays

    def test_clear_chat_deletes_the_conversation_on_the_server(self):
        topic = self.topic()
        self.req('private', {'action': 'message', 'topic': topic, 'text': 'clear me', 'request_id': 'c1'})
        self.assertEqual(self.req('private', {'action': 'clear_history'}).json['data']['history'], [])
        self.assertEqual(self.req('state').json['data']['history'], [])

    def test_state_reports_ai_availability(self):
        self.assertFalse(self.req('state').json['data']['ai_available'])
        with mock.patch.dict(os.environ, AI_ON):
            self.assertTrue(self.req('state').json['data']['ai_available'])


class ProviderDiagnoseTests(unittest.TestCase):
    def run_with(self, **kw):
        with mock.patch.dict(os.environ, AI_ON), mock.patch('guru_provider.urlopen', **kw) as call:
            return guru_provider.diagnose(), call

    def test_not_configured_names_what_is_missing_and_sends_nothing(self):
        with mock.patch.dict(os.environ, {'DHASHU_GURU_AI_ENABLED': '0', 'OPENAI_API_KEY': '', 'DHASHU_GURU_MODEL': ''}), mock.patch('guru_provider.urlopen') as call:
            out = guru_provider.diagnose()
        call.assert_not_called()
        self.assertEqual((out['configured'], out['result']), (False, 'not_configured'))
        self.assertIn('DHASHU_GURU_AI_ENABLED', out['detail'])

    def test_completed_reply(self):
        out, call = self.run_with(return_value=fake_response({'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Welcome to DhaShu!'}]}]}))
        self.assertEqual((out['result'], out['reply'], out['model']), ('ok', 'Welcome to DhaShu!', 'small-test-model'))
        self.assertIsInstance(out['latency_ms'], int)
        sent = json.loads(call.call_args.args[0].data)
        self.assertIn(guru_provider.TEST_PROMPT, sent['input'])            # only the fixed prompt
        self.assertEqual(json.loads(sent['input'])['private_history'], [])
        self.assertFalse(sent['store'])

    def test_incomplete_refusal_timeout_http_error(self):
        out, _ = self.run_with(return_value=fake_response({'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'}, 'output': []}))
        self.assertEqual(out['result'], 'incomplete'); self.assertIn('max_output_tokens', out['detail'])
        out, _ = self.run_with(return_value=fake_response({'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'refusal', 'refusal': 'no'}]}]}))
        self.assertEqual(out['result'], 'refused')
        out, _ = self.run_with(side_effect=socket.timeout('slow'))
        self.assertEqual((out['result'], out['detail']), ('failed', 'Timed out'))
        out, _ = self.run_with(side_effect=HTTPError('https://api.openai.com/v1/responses', 401, 'bad key sk-test-only-NEVER-LOGGED', {}, io.BytesIO(b'')))
        self.assertEqual((out['result'], out['detail']), ('failed', 'HTTP 401'))
        self.assertNotIn('sk-test', json.dumps(out))

    def test_reply_falls_back_on_incomplete_refusal_and_errors(self):
        for kw in ({'return_value': fake_response({'status': 'incomplete', 'output': []})},
                   {'side_effect': socket.timeout('slow')},
                   {'side_effect': HTTPError('u', 500, 'x', {}, io.BytesIO(b''))}):
            with mock.patch.dict(os.environ, AI_ON), mock.patch('guru_provider.urlopen', **kw):
                self.assertIsNone(guru_provider.reply('hi', 'values', [], [], {}))

    def test_no_key_or_private_text_is_logged(self):
        with self.assertLogs(level='DEBUG') as logs:
            logging.getLogger('test').debug('start')
            with mock.patch.dict(os.environ, AI_ON), mock.patch('guru_provider.urlopen', side_effect=OSError('private member words')):
                guru_provider.reply('my very private words', 'values', [{'role': 'user', 'text': 'secret history'}], [], {})
                guru_provider.diagnose()
        joined = '\n'.join(logs.output)
        for secret in ('sk-test-only-NEVER-LOGGED', 'my very private words', 'secret history', 'private member words'):
            self.assertNotIn(secret, joined)


@mock.patch('launch_controls.GUIDED_GURU', False)
class GuruAdminTests(_Admin):
    def headers(self):
        return {'Origin': 'http://localhost', 'X-CSRF-Token': self.csrf()}

    def test_owner_sees_counts_only_and_tests_ai_without_seeing_the_key(self):
        db.insert_row(self.conn, 'GuruFeedback', {'id': 'f1', 'user_id': 'u1', 'topic': 'values', 'mode': 'guided', 'message_at': 't1', 'rating': 'up', 'reason': 'private reason text', 'created_at': 1})
        db.insert_row(self.conn, 'GuruFeedback', {'id': 'f2', 'user_id': 'u2', 'topic': 'values', 'mode': 'guided', 'message_at': 't2', 'rating': 'down', 'reason': None, 'created_at': 2})
        self.conn.commit()
        self.login()
        report = self.client.get('/api/reports/guru').get_json()
        self.assertEqual(report['rows'], [{'topic': 'values', 'mode': 'guided', 'helpful': 1, 'not_helpful': 1}])
        self.assertNotIn('private reason text', json.dumps(report))
        self.assertNotIn('u1', json.dumps(report))
        with mock.patch.dict(os.environ, AI_ON), mock.patch('guru_provider.urlopen', return_value=fake_response(
                {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Hello and welcome.'}]}]})):
            r = self.client.post('/api/guru/test-ai', json={}, headers=self.headers())
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.get_json()['result'], r.get_json()['reply']), ('ok', 'Hello and welcome.'))
        self.assertNotIn('sk-test', r.get_data(as_text=True))
        actions = {row['action'] for row in self.conn.execute('SELECT action FROM "AdminAudit"').fetchall()}
        self.assertTrue({'report_view', 'guru_ai_test_ok'} <= actions)

    def test_test_ai_is_owner_only_and_rate_limited(self):
        self.login()
        headers = self.headers()
        with mock.patch.dict(os.environ, {'DHASHU_GURU_AI_ENABLED': '0'}):
            codes = [self.client.post('/api/guru/test-ai', json={}, headers=headers).status_code for _ in range(6)]
        self.assertEqual(codes[:5], [200] * 5)
        self.assertEqual(codes[5], 429)
        self.conn.execute('UPDATE "AdminIdentity" SET role = ?', ('support',)); self.conn.commit()
        self.assertEqual(self.client.get('/api/reports/guru').status_code, 403)
        self.assertEqual(self.client.post('/api/guru/test-ai', json={}, headers=headers).status_code, 403)
