"""Safety actions exercise real API ownership, exclusion and owner inbox; no providers."""
import uuid
import db
import member_safety
import member_support
import planning_service
import discovery
from api_contract import ApiError
import test_date_cycle_api as fixtures

_Base = type('_Base', (fixtures.DateCycleApiTests,), {k:None for k in dir(fixtures.DateCycleApiTests) if k.startswith('test_')})

class MemberSafetyTests(_Base):
    def send(self, action='report', who='owner', **updates):
        body={'context':'date','context_id':'plan:lock-1','action':action,'reason':'consent','details':'Felt pressured during the date.','request_id':uuid.uuid4().hex}
        body.update(updates)
        return self.request('/safety/actions',uid=who,method='POST',body=body)

    def test_report_is_private_and_does_not_end_pair(self):
        r=self.send()
        self.assertEqual(r.status_code,200,r.json)
        self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['status'],'active')
        self.assertFalse(member_safety.blocked_ids(self.conn,'owner'))
        row=member_support.report_listing(self.conn)[0]
        self.assertEqual(row['safety']['target_user_id'],'partner')
        self.assertIn('Felt pressured',row['message'])
        # No report text is copied into the other member's debrief.
        r=self.request(self.path+'/debrief',uid='partner')
        self.assertNotIn('Felt pressured',str(r.json))

    def test_block_ends_pair_cancels_plan_and_excludes_both_directions(self):
        r=self.send('report_block')
        self.assertEqual(r.status_code,200,r.json)
        self.assertTrue(r.json['data']['blocked'])
        self.assertEqual(db.fetch_one(self.conn,'LockIn',id='lock-1')['status'],'released')
        self.assertEqual(db.fetch_one(self.conn,'DatePlan',id='plan:lock-1')['status'],'cancelled')
        for a,b in [('owner','partner'),('partner','owner')]:
            self.assertIn(b,member_safety.blocked_ids(self.conn,a))
            self.assertTrue(discovery.excluded(self.conn,a,b))
            with self.assertRaises(ApiError): planning_service.pair(self.conn,a,'lock-1')
            self.assertEqual(self.flags(a).status_code,409)
        self.assertIn('refund',member_support.report_listing(self.conn)[0]['message'])

    def test_stranger_and_invalid_reason_cannot_report(self):
        self.assertEqual(self.send(who='stranger').status_code,404)
        self.assertEqual(self.send(reason='invented').status_code,400)
        self.assertEqual(db.fetch_all(self.conn,'MemberSafetyAction'),[])

    def test_retry_is_idempotent_and_changes_are_rejected(self):
        rid=uuid.uuid4().hex
        a=self.send('report_block',request_id=rid)
        b=self.send('report_block',request_id=rid)
        self.assertEqual(a.status_code,200,a.json)
        self.assertEqual(a.json['data']['id'],b.json['data']['id'])
        self.assertEqual(len(db.fetch_all(self.conn,'ProblemReport')),1)
        self.assertEqual(self.send('report_block',request_id=rid,details='Changed').status_code,409)

    def test_reporting_after_a_previous_block_and_without_green_flags(self):
        self.assertEqual(self.send('block',reason='',details='').status_code,200)
        self.assertEqual(self.send().status_code,200)
        self.assertEqual(db.fetch_all(self.conn,'DateFeedback'),[])

    def test_report_requires_authentication(self):
        self.assertEqual(self.client.post('/api/v1/safety/actions',json={},headers={'Authorization':'Bearer invalid'}).status_code,401)

    def test_old_pair_reactivation_does_not_bypass_block(self):
        self.send('block',reason='',details='')
        self.conn.execute('UPDATE "LockIn" SET status=? WHERE id=?',('active','lock-1'))
        self.conn.commit()
        with self.assertRaises(ApiError): planning_service.pair(self.conn,'partner','lock-1')

    def test_unexposed_discovery_profile_is_not_reportable(self):
        self.assertEqual(self.send(context='discovery',context_id='stranger').status_code,404)

    def test_block_is_available_after_report_limit(self):
        for _ in range(10): self.assertEqual(self.send().status_code,200)
        self.assertEqual(self.send().status_code,429)
        self.assertEqual(self.send('block',reason='',details='').status_code,200)

    def test_weekly_choices_and_reach_exclude_blocked_pair(self):
        import week_service
        from test_segment_efg_routes import app_module
        self.send('block',reason='',details='')
        rows=[{'candidate_id':'partner','slot':1,'week':1},{'candidate_id':'stranger','slot':2,'week':1}]
        self.assertEqual([r['candidate_id'] for r in week_service.visible_matches(self.conn,'owner',rows)],['stranger'])
        with app_module.app.test_request_context():
            user=app_module.load_user('owner')
            self.assertNotIn('partner',{r['user_id'] for r in app_module._reach_everyone(user)})
