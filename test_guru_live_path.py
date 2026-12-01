"""full-journey (owner, 1 Dec): Guru's live OpenAI path. Reasoning effort low by default
(DHASHU_GURU_REASONING_EFFORT), max_output_tokens 500, 20 s timeout, the answer read from the
output_text item (reasoning items skipped), an empty or cut-off answer counted as a failure, the
first message greeted with the member's first name (never sent to OpenAI), and a plain "Guru is
busy" note with the built-in answer when the AI fails. OpenAI is mocked."""
import io
import json
import os
import unittest
from unittest import mock

import guru_navigator
import guru_provider

ON = {'DHASHU_GURU_AI_ENABLED': '1', 'OPENAI_API_KEY': 'sk-test-not-a-key', 'DHASHU_GURU_MODEL': 'gpt-5.4-mini'}


class Response(io.BytesIO):
    def __enter__(self): return self
    def __exit__(self, *a): return False


def answer(body):
    return Response(json.dumps(body).encode())


class LivePathTests(unittest.TestCase):
    def call(self, body, env=None):
        sent = {}
        def fake(req, timeout):
            sent['payload'] = json.loads(req.data); sent['timeout'] = timeout
            return answer(body)
        with mock.patch.dict(os.environ, {**ON, **(env or {})}), mock.patch('guru_provider.urlopen', side_effect=fake):
            out = guru_provider.reply('How do I start?', 'values', [], [], {'topic_stage': 'matching'})
        return out, sent

    def test_low_effort_500_tokens_20_seconds_and_no_storage(self):
        out, sent = self.call({'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'Start small.'}]}]})
        self.assertEqual(out, 'Start small.')
        self.assertEqual(sent['payload']['reasoning'], {'effort': 'low'})
        self.assertEqual(sent['payload']['max_output_tokens'], 500)
        self.assertIs(sent['payload']['store'], False)
        self.assertEqual(sent['timeout'], 20)

    def test_effort_is_configurable_and_bad_values_fall_back_to_low(self):
        ok = {'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'x'}]}]}
        self.assertEqual(self.call(ok, {'DHASHU_GURU_REASONING_EFFORT': 'medium'})[1]['payload']['reasoning'], {'effort': 'medium'})
        self.assertEqual(self.call(ok, {'DHASHU_GURU_REASONING_EFFORT': 'extreme'})[1]['payload']['reasoning'], {'effort': 'low'})

    def test_reasoning_items_are_skipped_and_the_output_text_is_read(self):
        body = {'status': 'completed', 'output': [{'type': 'reasoning', 'summary': []},
                                                  {'type': 'message', 'content': [{'type': 'output_text', 'text': 'Ask one gentle question.'}]}]}
        self.assertEqual(self.call(body)[0], 'Ask one gentle question.')

    def test_an_empty_or_cut_off_answer_is_a_failure(self):
        self.assertIsNone(self.call({'status': 'incomplete', 'incomplete_details': {'reason': 'max_output_tokens'},
                                     'output': [{'type': 'reasoning', 'summary': []}]})[0])
        self.assertIsNone(self.call({'status': 'completed', 'output': [{'type': 'reasoning', 'summary': []}]})[0])

    def test_first_message_greeting_and_busy_note(self):
        with mock.patch.object(guru_navigator, 'first_name', return_value='Asha'):
            self.assertEqual(guru_navigator.compose(None, 'u1', [], 'An answer.', 'Built-in.', True), 'Hi Asha, welcome to Guru. An answer.')
            later = [{'role': 'guru', 'text': 'earlier'}]
            self.assertEqual(guru_navigator.compose(None, 'u1', later, None, 'Built-in.', True), guru_navigator.BUSY_NOTE + 'Built-in.')
            self.assertEqual(guru_navigator.compose(None, 'u1', later, None, 'Built-in.', False), 'Built-in.')   # AI not wanted: no busy note

    def test_the_first_name_is_never_sent_to_openai(self):
        out, sent = self.call({'status': 'completed', 'output': [{'type': 'message', 'content': [{'type': 'output_text', 'text': 'ok'}]}]})
        self.assertNotIn('Asha', json.dumps(sent['payload']))


if __name__ == '__main__':
    unittest.main()
