import os
from unittest.mock import patch
from cryptography.fernet import Fernet
import ceremony
import db
import test_date_cycle_api as dates
import test_evolution_api as helpers


class ExchangeTests(dates.DateCycleFixture):
    base = '/lock-ins/lock-1'
    post = helpers.EvolutionApiTests.post
    sign = helpers.EvolutionApiTests.sign

    def setUp(self):
        super().setUp()
        keys = patch.dict(os.environ, DHASHU_DATA_ENCRYPTION_KEY=Fernet.generate_key().decode())
        keys.start()
        self.addCleanup(keys.stop)
        self.url = self.base+'/sharing'

    def unlock(self):
        for who in ['owner','partner']:
            self.assertEqual(self.flags(who).status_code,200)
            self.assertEqual(self.decision(who).status_code,200)
        self.assertEqual(self.request('/guidance').json['data']['date_context']['sharing_pair_id'],'lock-1')

    def read(self,uid='owner',channel='instagram'):
        response = self.request(self.url,uid=uid)
        self.assertEqual(response.status_code,200,response.json)
        self.assertIn('no-store',response.headers['Cache-Control'])
        return response.json['data']['choices'][channel]

    def change(self,action,uid='owner',channel='instagram',**fields):
        revision = self.read(uid,channel)['revision']
        return self.post(self.url,dict(action=action,channel=channel,reference=revision,**fields),uid)

    def test_confirmation_binds_private_detail_and_action_across_signing(self):
        self.unlock()
        self.assertEqual(self.change('save',contact_value='mira.demo').status_code,200)
        intent=self.read()['confirmation']
        self.sign(ceremony.CONTACT_SHARE,'owner')
        self.assertEqual(self.read()['confirmation'],intent)
        self.assertEqual(self.change('request',contact_value='other',confirmation=intent).status_code,409)
        self.assertEqual(self.change('request',contact_value='@mira.demo',confirmation=intent).status_code,200)
        self.assertEqual(self.change('request',contact_value='@mira.demo',confirmation=intent).status_code,409)
        self.assertEqual(self.change('save','partner',contact_value='demo2').status_code,200)
        accept=self.read('partner')['confirmation']
        self.sign(ceremony.CONTACT_SHARE,'partner')
        self.assertEqual(self.change('withdraw').status_code,200)
        self.assertEqual(self.change('accept','partner',contact_value='@demo2',confirmation=accept).status_code,409)
        self.assertFalse(self.read('partner')['mine'])

    def test_relationship_preserves_only_the_original_pair_and_requires_consent(self):
        self.unlock()
        helpers.EvolutionApiTests.prepare_gate(self)
        self.assertEqual(self.request('/guidance').json['data']['date_context']['sharing_pair_id'],'lock-1')
        self.assertEqual(self.post(self.base+'/gate/enter-relationship',{'round':1}).status_code,200)
        for uid in ('owner','partner'):
            self.assertEqual(self.request('/guidance',uid=uid).json['data']['sharing_pair_id'],'lock-1')
            self.assertEqual(self.request('/journey/status',uid=uid).json['data']['next_action']['sharing_pair_id'],'lock-1')
            self.assertFalse(self.read(uid)['shared'])
            self.sign(ceremony.CONTACT_SHARE,uid)
        self.assertEqual(self.change('request',contact_value='first').status_code,200)
        self.assertNotIn('contact',self.read('partner'))
        self.assertEqual(self.change('accept','partner',contact_value='second').status_code,200)
        self.assertTrue(self.read()['shared'])
        self.assertEqual(self.request(self.url,uid='stranger').status_code,404)
        self.assertEqual(self.post('/safety/actions',dict(context='pair',context_id='lock-1',
                         action='report',reason='unsafe',details='',request_id='test-report-01')).status_code,200)
        for uid in ('owner','partner'):
            self.assertEqual(self.request(self.url,uid=uid).status_code,409)
            self.assertNotIn('sharing_pair_id',self.request('/guidance',uid=uid).json['data'])

    def test_release_closes_sharing_and_pending_requests(self):
        self.unlock()
        self.conn.execute("UPDATE LockIn SET status='released'")
        self.conn.commit()
        self.assertEqual(self.request(self.url).status_code,409)
        self.assertEqual(self.post(self.url,dict(action='accept',channel='instagram',reference='new'),'partner').status_code,409)

    def test_require_mutual_continue_on_same_date(self):
        self.assertEqual(self.request(self.url,uid='stranger').status_code,404)
        self.flags('owner')
        self.decision('owner')
        self.flags('partner')
        self.assertFalse(self.request(self.url).json['data']['available'])
        self.assertEqual(self.post(self.url,dict(action='request',channel='phone',reference='new')).status_code,409)
        self.decision('partner','relationship')
        self.assertFalse(self.request(self.url).json['data']['available'])

    def test_private_save_reciprocal_sharing_withdrawal_and_block(self):
        self.unlock()
        self.assertEqual(self.change('save',contact_value='<script>').status_code,400)
        before = self.read('partner')
        self.assertEqual(self.change('save',contact_value='mira.demo').status_code,200)
        self.assertEqual(before, self.read('partner'))
        self.assertEqual(self.read()['own'],'@mira.demo')
        self.assertNotIn('mira.demo',str(db.fetch_all(self.conn,'GuruExchange')))
        self.assertNotIn('mira.demo',str(self.read('partner')))
        self.assertEqual(self.change('request',contact_value='mira.demo').status_code,409)
        self.sign(ceremony.CONTACT_SHARE,'owner')
        self.assertEqual(self.change('request',contact_value='mira.demo').status_code,200)
        self.assertTrue(self.read('partner')['other'])
        self.assertNotIn('mira.demo',str(self.read('partner')))
        self.assertEqual(self.change('accept','partner',contact_value='arjun.demo').status_code,409)
        self.sign(ceremony.CONTACT_SHARE,'partner')
        self.assertEqual(self.change('accept','partner',contact_value='arjun.demo').status_code,200)
        self.assertEqual(self.read()['contact'],'@arjun.demo')
        self.assertEqual(self.read('partner')['contact'],'@mira.demo')
        self.assertNotIn('arjun.demo',str(self.request('/guidance').json))
        self.assertEqual(self.change('save',contact_value='replace').status_code,409)
        self.assertEqual(self.change('withdraw','partner').status_code,200)
        self.assertNotIn('contact',self.read())
        self.assertNotIn('contact',self.read('partner'))
        self.assertEqual(self.change('request',contact_value='mira.demo').status_code,409)
        self.assertEqual(self.post('/safety/actions',dict(context='date',context_id='plan:lock-1',
                         action='block',reason='',details='',request_id='test-block-01')).status_code,200)
        self.assertEqual(self.request(self.url,uid='partner').status_code,409)

    def test_unanswered_withdrawal_reopens_each_choice_and_invalidates_old_replies(self):
        self.unlock()
        for who, phone in [('owner','+919000000001'), ('partner','+919000000002')]:
            self.sign(ceremony.CONTACT_SHARE, who)
            self.conn.execute('UPDATE Account SET verified_phone=1, phone=? WHERE user_id=?', (phone, who))
            self.conn.commit()
        for channel in ('phone', 'whatsapp', 'instagram', 'linkedin', 'facebook', 'snapchat', 'invitation'):
            with self.subTest(channel=channel):
                fields = {} if channel in ('phone', 'whatsapp') else {'contact_value':'demo'}
                if channel == 'invitation':
                    fields = {'when':'2026-01-11T17:00', 'activity':'Walk in the park'}
                def send():
                    return self.change('request', 'partner', channel, **fields)
                self.assertEqual(send().status_code, 200)
                old = self.read('owner', channel)['revision']
                self.assertEqual(send().status_code, 409)
                withdrawn = self.change('withdraw', 'partner', channel)
                self.assertEqual(withdrawn.status_code, 200)
                self.assertFalse(withdrawn.json['data']['choices'][channel]['limited'])
                self.assertFalse(self.read('partner', channel)['limited'])
                self.assertFalse(self.read('owner', channel)['other'])
                self.assertEqual(send().status_code, 200)
                stale = self.post(self.url, dict(action='accept', channel=channel, reference=old), 'owner')
                self.assertEqual(stale.json['error']['code'], 'sharing_changed')
                fresh = self.read('owner', channel)
                self.assertTrue(fresh['other'])
                self.assertFalse(fresh['shared'])
                self.assertNotIn('contact', fresh)

    def test_declined_then_withdrawn_stays_limited_through_sunday(self):
        self.unlock()
        for who in ('owner', 'partner'):
            self.sign(ceremony.CONTACT_SHARE, who)
        self.assertEqual(self.change('request', contact_value='demo').status_code, 200)
        before = self.read()
        self.assertEqual(self.change('decline', 'partner').status_code, 200)
        self.assertEqual(self.read(), before)
        self.assertEqual(self.change('withdraw').status_code, 200)
        self.set_clock(day='Sun', hour=23)
        for who in ('owner', 'partner'):
            self.assertTrue(self.read(who)['limited'])
            retry = self.change('request', who, contact_value='demo')
            self.assertEqual(retry.json['error']['code'], 'request_limit')
        self.assertEqual(self.change('request', channel='linkedin', contact_value='demo').status_code, 200)
        self.set_clock(week=2, day='Mon', hour=0)
        self.assertFalse(self.read()['limited'])
        self.assertEqual(self.change('request', contact_value='demo').status_code, 200)
        self.assertNotIn('contact', self.read('partner'))

    def test_invitation_expiry_replay_and_no_contact_release(self):
        self.unlock()
        when='2026-01-11T17:00'
        self.assertEqual(self.change('request',channel='invitation',when=when,activity='message').status_code,400)
        self.assertEqual(self.change('request',channel='invitation',when=when,activity='Walk in the park').status_code,200)
        self.assertEqual(self.read('partner','invitation')['when'],when)
        self.assertEqual(self.post(self.url,dict(action='accept',channel='invitation',reference='new'),'partner').status_code,409)
        self.assertEqual(self.change('accept','partner','invitation').status_code,200)
        self.assertTrue(self.read(channel='invitation')['shared'])
        self.assertFalse(self.read(channel='phone')['shared'])
        self.set_clock(day='Sun',hour=18)
        self.assertNotIn('when',self.read(channel='invitation'))

    def test_phone_requires_verified_account_and_each_channel_is_independent(self):
        self.unlock()
        for who in ['owner','partner']:
            self.sign(ceremony.CONTACT_SHARE,who)
        self.assertEqual(self.change('request',channel='phone').status_code,409)
        for who,phone in [('owner','+919000000001'),('partner','+919000000002')]:
            self.conn.execute('UPDATE Account SET verified_phone=1, phone=? WHERE user_id=?',(phone,who))
        self.conn.commit()
        self.assertEqual(self.change('request',channel='phone',contact_value='fake').status_code,409)
        self.assertEqual(self.change('request',channel='phone').status_code,200)
        self.assertNotIn('+919000000001',str(self.read('partner','phone')))
        self.assertEqual(self.change('accept','partner','phone').status_code,200)
        self.assertEqual(self.read(channel='phone')['contact'],'+919000000002')
        self.assertFalse(self.read(channel='whatsapp')['shared'])
        self.assertEqual(self.change('request',channel='whatsapp').status_code,200)
        self.assertEqual(self.change('decline','partner','whatsapp').status_code,200)
        self.assertTrue(self.read(channel='whatsapp')['mine'])
        self.assertFalse(self.read('partner','whatsapp')['other'])
        self.assertEqual(self.change('accept','partner','whatsapp').status_code,409)
        self.conn.execute("UPDATE Account SET phone='+919000000003' WHERE user_id='owner'")
        self.conn.commit()
        self.assertNotIn('contact',self.read('partner','phone'))
