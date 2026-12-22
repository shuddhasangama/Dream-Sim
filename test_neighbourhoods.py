"""Cross-service contracts for the editable directory and optional meeting choices."""
import json
import unittest
from unittest.mock import patch
import booking_markets
import db
import discovery
import matching
import meeting_area
import neighbourhood_catalog as areas
import partner_preferences as preferences
import test_admin_markets
import test_discovery_release
import test_week_api
import waitlist_service
from api_contract import ApiError
from clock import SimulationClock


class AreaAdmin(test_admin_markets.Base):
    url = '/api/markets/BLR/neighbourhoods'

    def post(self, area, revision):
        return self.client.post(self.url,json=dict(area=area,revision=revision),
            headers={'Origin':'http://localhost','X-CSRF-Token':self.csrf()})

    def test_owner_edit_and_activation_across_services(self):
        self.login()
        data = self.client.get(self.url).json
        self.assertEqual(len(data['areas']),21)
        new = dict(data['areas'][0],id='',name='Test Hub',landmark='Test Campus')
        self.assertEqual(self.post(dict(new,lat=94),data['revision']).status_code,400)
        self.assertEqual(self.post(dict(new,id='new'),data['revision']).status_code,400)
        saved = self.post(new,data['revision'])
        self.assertEqual(saved.status_code,200,saved.json)
        self.assertEqual(self.post(new,data['revision']).status_code,409)
        self.assertEqual(self.post(new,saved.json['revision']).status_code,400)
        created=saved.json['areas'][-1]
        self.assertEqual(created['id'],'test-hub')
        self.assertIn('test-hub',[x['id'] for x in waitlist_service.markets(self.conn)[0]['neighbourhoods']])
        with self.client.application.app_context():
            from flask import g
            g.db=self.conn
            for channel in ('signup','reach','booking','waitlist'):
                self.assertIn('test-hub',[p['id'] for p in areas.choices('Bengaluru',channel)])
            self.assertEqual(booking_markets.for_city('Bangalore')['neighbourhoods'][-1]['name'],'Test Hub')
        edit=self.post(dict(created,name='Updated Hub',booking=False),saved.json['revision'])
        self.assertEqual(edit.status_code,200,edit.json)
        self.assertEqual(areas.choices('BLR','signup',self.conn)[-1]['name'],'Updated Hub')
        self.assertNotIn('test-hub',[p['id'] for p in areas.choices('BLR','booking',self.conn)])
        off=self.post(dict(edit.json['areas'][-1],active=False),edit.json['revision'])
        self.assertEqual(off.status_code,200)
        for channel in ('signup','reach','booking','waitlist'):
            self.assertNotIn('test-hub',[p['id'] for p in areas.choices('BLR',channel,self.conn)])
        self.assertEqual(self.conn.execute('SELECT count(*) FROM "AppSettingHistory" WHERE key=?',('neighbourhoods.BLR',)).fetchone()[0],3)

    def test_non_geocoded_existing_area_can_be_paused(self):
        self.login()
        self.url='/api/markets/DEL/neighbourhoods'
        data=self.client.get(self.url).json
        saved=self.post(dict(data['areas'][0],active=False),data['revision'])
        self.assertEqual(saved.status_code,200,saved.json)
        self.assertFalse(saved.json['areas'][0]['active'])

    def test_support_and_missing_csrf(self):
        self.login()
        self.assertEqual(self.client.post(self.url,json={},headers={'Origin':'http://localhost'}).status_code,403)
        self.conn.execute('UPDATE "AdminIdentity" SET role=?',('support',))
        self.conn.commit()
        self.assertEqual(self.client.get(self.url).status_code,403)
        self.assertEqual(self.post({},'').status_code,403)


class Reach(unittest.TestCase):
    def test_shared_areas_only_and_explicit_any(self):
        a=dict(user_id='a',gender='female',visions=[],city='Bangalore',stats={'neighbourhoods':['hsr-layout']},preferences={'fixed':{},'adjustable':{}})
        b=dict(a,user_id='b',gender='male',stats={'neighbourhoods':['whitefield','kr-puram']})
        choice=lambda user,values: preferences.update(user,'neighbourhoods',values)
        self.assertFalse(matching.mutual_open(a,b))
        self.assertTrue(matching.mutual_open(matching.set_ignored_all(a,True),b))
        self.assertEqual(matching.reciprocity_counts(a,[b])['mutual_open'],0)
        for selected in (['whitefield'], ['Any']):
            flexible = choice(a,selected)
            self.assertTrue(matching.mutual_open(flexible,b))
            self.assertEqual(meeting_area.pick(flexible,b),'whitefield')
            self.assertEqual(matching.reciprocity_counts(flexible,[b])['mutual_open'],1)
            self.assertFalse(matching.mutual_open(flexible,dict(b,city='Delhi')))
            self.assertFalse(matching.mutual_open(flexible,dict(b,stats={'neighbourhoods':[]})))
        any_a,any_b=choice(a,['Any']),choice(b,['Any'])
        self.assertIn(meeting_area.pick(any_a,any_b),areas.date_ids('BLR'))
        self.assertEqual(meeting_area.pick(any_a,any_b),meeting_area.pick(any_b,any_a))
        self.assertFalse(matching.mutual_open(any_a,dict(b,stats={'neighbourhoods':['kr-puram']})))
        self.assertFalse(matching.mutual_open(dict(any_a,stats={**any_a['stats'],'kids_intent':'want'}),
                                              dict(any_b,stats={**any_b['stats'],'kids_intent':'no'})))
        self.assertEqual(a['stats']['neighbourhoods'],['hsr-layout'])
        for wrong in [[],['saket'],['mg-road']*2,['Any','whitefield'],['jp-nagar']]:
            with self.assertRaises(ApiError):choice(a,wrong)

    def test_any_profile_is_explicit_city_wide_consent_until_reach_is_set(self):
        a = dict(user_id='a', city='Bangalore', stats={'neighbourhoods':['Any']}, preferences={})
        b = dict(a, user_id='b', stats={'neighbourhoods':['whitefield', 'jp-nagar']})
        self.assertEqual(meeting_area.shared(a, b), {'whitefield'})
        self.assertEqual(meeting_area.shared(a, dict(b, stats=a['stats'])), areas.date_ids('BLR'))
        self.assertFalse(meeting_area.shared(a, dict(b, city='Delhi')))
        self.assertFalse(meeting_area.shared(a, dict(b, stats={})))
        limited = preferences.update(a, 'neighbourhoods', ['bellandur'])
        self.assertFalse(meeting_area.shared(limited, b))
        self.assertEqual(limited['stats']['neighbourhoods'], ['Any'])
        with self.assertRaises(ApiError):
            areas.validate('Bangalore', ['Any'], 'booking')

    def test_legacy_partner_choice_never_silently_expands_travel(self):
        user=dict(stats={'neighbourhoods':['whitefield']},city='Bangalore',
                  preferences={'partner_choices':{'neighbourhoods':['bellandur']}})
        self.assertEqual(meeting_area.saved(user),[])
        self.assertTrue(preferences.view(user)[-1]['unavailable'])
        user['preferences']['ignored']=['neighbourhoods']
        self.assertEqual(meeting_area.saved(user),['whitefield'])
        self.assertIsNone(meeting_area.saved(matching.set_ignored_all(user,True)))
        saved = preferences.update(user,'neighbourhoods',['bellandur'])
        wide = matching.set_ignored_all(matching.set_ignored_all(saved,True),True)
        self.assertIsNone(meeting_area.saved(wide))
        self.assertEqual(meeting_area.saved(matching.set_ignored_all(wide,False)),['bellandur'])
        self.assertEqual(saved['stats']['neighbourhoods'], ['whitefield'])
        changed = preferences.update(wide,'neighbourhoods',['indiranagar'])
        self.assertEqual(meeting_area.saved(matching.set_ignored_all(changed,False)),['indiranagar'])


def move(conn,uid,ids):
    row=db.fetch_one(conn,'User',id=uid)
    row['stats_json']=json.dumps({**json.loads(row['stats_json']),'neighbourhoods':ids})
    db.insert_row(conn,'User',row)


class Weekly(test_week_api.WeekApiTests):
    locals().update({k:None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})

    def test_existing_members_resume_after_startup_without_rewriting_progress(self):
        # Pre-update locks can have no agreed area, even across different neighbourhoods.
        move(self.conn,'owner',['whitefield'])
        move(self.conn,'partner',['indiranagar'])
        self.make_lockin('owner','partner')
        self.make_plan('lock-1',status='confirmed')
        mid = self.match('stranger','partner')
        self.conn.execute('UPDATE "Match" SET action=? WHERE id=?',('interest',mid))
        self.conn.commit()
        before = self.domain_snapshot()
        db.init_db(self.conn)
        for uid in ('owner','partner'):
            state = self.request('/week',uid=uid).json['data']
            self.assertEqual(state['mode'],'locked_in')
            self.assertEqual(state['lock_in']['id'],'lock-1')
            self.assertEqual(state['date_plan']['status'],'confirmed')
        self.assertEqual(self.request('/week',uid='stranger').status_code,200)
        self.assertEqual(before,self.domain_snapshot())

    def test_preview_to_generated_week_to_first_calendar(self):
        for uid, gender, ids in [('owner','female',['whitefield']), ('partner','male',['bellandur','mg-road'])]:
            row = db.fetch_one(self.conn,'User',id=uid)
            row['stats_json'] = json.dumps({**json.loads(row['stats_json']), 'gender':gender, 'neighbourhoods':ids})
            row['vision_json'] = json.dumps([{'key':'Intimacy','stance':['Emotional']}])
            db.insert_row(self.conn,'User',row)
        self.assertEqual(self.request('/reach').json['data']['counts']['mutual_open'],0)
        old = self.request('/reach/show-all',method='POST',body={'ignore':True}).json['data']
        self.assertEqual(old['counts']['mutual_open'],0)
        wide = self.request('/reach/show-all',method='POST',body={'ignore':True,'include_neighbourhoods':True}).json['data']
        self.assertTrue(wide['all_ignored'])
        self.assertTrue(next(p for p in wide['partner_choices'] if p['field']=='neighbourhoods')['ignored'])
        self.assertEqual(wide['counts']['mutual_open'],1)
        restored = self.request('/reach/show-all',method='POST',body={'ignore':False,'include_neighbourhoods':True}).json['data']
        self.assertEqual(restored['counts']['mutual_open'],0)
        payload = {'selected_values':['Any']}
        preview = self.request('/reach/preview-areas',method='POST',body=payload)
        self.assertEqual(preview.json['data']['counts']['mutual_open'],1)
        self.assertEqual(self.request('/reach').json['data']['counts']['mutual_open'],0)
        applied = self.request('/reach/set-choices',method='POST',body=dict(payload,field='neighbourhoods'))
        self.assertEqual(applied.json['data']['counts']['mutual_open'],1)
        self.assertEqual(self.request('/week/prepare',method='POST',body={}).status_code,200)
        cards = db.fetch_all(self.conn,'Match')
        self.assertEqual(len(cards),2)
        chosen = None
        for card in cards:
            uid, mid = card['user_id'],card['id']
            area = self.request('/matches/'+mid,uid=uid).json['data']['date_area']['id']
            self.assertIn(area,['bellandur','mg-road'])
            if chosen:
                self.assertEqual(chosen,area)
            chosen = area
            result = self.action(uid,mid,'interest',meeting_area=area)
            self.assertEqual(result.status_code,200,result.json)
        lock, = db.fetch_all(self.conn,'LockIn')
        base = '/lock-ins/'+lock['id']
        slot = {'day':'Sat','meal_slot':'dinner'}
        self.set_clock(day='Wed',hour=18)
        for uid in ('owner','partner'):
            cal = self.request(base+'/calendar',uid=uid).json['data']
            self.assertEqual(cal['date_neighbourhoods']['mine'],[chosen])
            body = {k:v[0] if k=='diet' else [v[0]] for k,v in cal['alignment']['options'].items()}
            update = self.request(base+'/alignment',uid=uid,method='PUT',body=dict(body,neighbourhoods=[chosen]))
            self.assertEqual(update.status_code,200,update.json)
            available = self.request(base+'/availability',uid=uid,method='PUT',body={'slots':[slot]})
            self.assertEqual(available.status_code,200,available.json)
        offer = self.request(base+'/date-plan',method='POST',body=slot).json['data']['time_proposal']
        plan = self.request(base+'/date-plan',uid='partner',method='POST',body={**slot,'proposal_id':offer['id']})
        self.assertEqual(plan.status_code,200,plan.json)
        self.assertEqual(len(db.fetch_all(self.conn,'DatePlan')),1)
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['whitefield'])

    def test_disjoint_areas_never_generate_and_stale_cards_cannot_lock(self):
        row = db.fetch_one(self.conn, 'User', id='partner')
        row['stats_json'] = json.dumps({**json.loads(row['stats_json']), 'gender':'male'})
        db.insert_row(self.conn, 'User', row)
        move(self.conn,'owner',['whitefield'])
        move(self.conn,'partner',['electronic-city'])
        self.assertEqual(self.request('/week/prepare',method='POST',body={}).json['data']['matches'],[])
        self.assertFalse(db.fetch_all(self.conn,'Match'))
        a=self.match('owner','partner')
        self.assertEqual(self.request('/week').json['data']['matches'],[])
        self.assertEqual(self.request('/matches/'+a).status_code,404)
        self.assertEqual(self.action('owner',a,'interest').status_code,409)
        self.assertFalse(db.fetch_all(self.conn,'LockIn'))
        self.assertEqual(self.request('/reach').status_code,200)

    def test_shared_area_automatically_locks_and_carries_into_planning(self):
        move(self.conn,'owner',['whitefield','bellandur'])
        move(self.conn,'partner',['electronic-city','bellandur'])
        a=self.match('owner','partner')
        b=self.match('partner','owner')
        state=self.request('/matches/'+a).json['data']
        self.assertNotIn('meeting_area',state)
        self.assertEqual(state['date_area'],{'id':'bellandur','name':'Bellandur'})
        self.assertEqual(self.action('owner',a,'interest',meeting_area='whitefield').status_code,409)
        self.assertEqual(self.action('owner',a,'interest').status_code,200)
        self.assertFalse(db.fetch_all(self.conn,'LockIn'))
        self.assertEqual(self.action('partner',b,'interest').status_code,200)
        active=db.fetch_all(self.conn,'LockIn')[0]
        self.assertEqual(active['meeting_area'],'bellandur')
        self.assertEqual(self.request('/week').json['data']['lock_in']['date_area'],'Bellandur')
        base='/lock-ins/'+active['id']
        calendar=self.request(base+'/calendar').json['data']
        self.assertEqual(calendar['date_neighbourhoods']['mine'],['bellandur'])
        options=calendar['alignment']['options']
        body={k:v[0] if k=='diet' else [v[0]] for k,v in options.items()}
        self.assertEqual(self.request(base+'/alignment',method='PUT',body=dict(body,neighbourhoods=['whitefield'])).status_code,409)
        self.assertEqual(self.request(base+'/alignment',method='PUT',body=dict(body,neighbourhoods=['bellandur'])).status_code,200)
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['whitefield','bellandur'])

    def test_profile_any_gives_a_real_area_for_lock_without_changing_profile(self):
        move(self.conn,'owner',['Any'])
        move(self.conn,'partner',['bellandur','jp-nagar'])
        a = self.match('owner','partner')
        b = self.match('partner','owner')
        self.assertEqual(self.action('owner',a,'interest').status_code,200)
        self.assertEqual(self.action('partner',b,'interest').status_code,200)
        self.assertEqual(db.fetch_all(self.conn,'LockIn')[0]['meeting_area'],'bellandur')
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['Any'])

    def test_unrestricted_profile_can_offer_specific_areas_for_a_single_date(self):
        import manual_restaurants
        move(self.conn, 'owner', ['Any'])
        self.make_lockin('owner','partner')
        base = '/lock-ins/lock-1'
        calendar = self.request(base+'/calendar').json['data']
        self.assertEqual(calendar['date_neighbourhoods']['mine'], [])
        body = {k:v[0] if k=='diet' else [v[0]] for k,v in calendar['alignment']['options'].items()}
        response = self.request(base+'/alignment', method='PUT', body=dict(body, neighbourhoods=['bellandur']))
        self.assertEqual(response.status_code, 200, response.json)
        self.assertEqual(self.request(base+'/calendar').json['data']['date_neighbourhoods']['mine'], ['bellandur'])
        active = db.fetch_all(self.conn,'LockIn')[0]
        self.assertEqual(manual_restaurants.pair_preferences(self.conn, active)[0]['neighbourhoods'], ['bellandur'])
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['Any'])

    def test_any_and_multiple_areas_are_symmetric_and_immediate(self):
        self.request('/reach/set-choices',method='POST',body={'field':'neighbourhoods','selected_values':['Any']})
        move(self.conn,'partner',['whitefield','bellandur'])
        a=self.match('owner','partner')
        b=self.match('partner','owner')
        area=self.request('/matches/'+a).json['data']['date_area']
        self.assertIn(area['id'],['whitefield','bellandur'])
        self.assertEqual(self.request('/matches/'+b,uid='partner').json['data']['date_area'],area)
        self.assertEqual(self.action('partner',b,'interest').status_code,200)
        self.assertEqual(self.action('owner',a,'interest').status_code,200)
        self.assertEqual(db.fetch_all(self.conn,'LockIn')[0]['meeting_area'],area['id'])

    def test_reach_choice_works_when_signup_areas_were_skipped(self):
        move(self.conn,'owner',[])
        result=self.request('/reach/set-choices',method='POST',body={'field':'neighbourhoods','selected_values':['Any']})
        self.assertEqual(result.status_code,200,result.json)
        self.assertNotIn('neighbourhoods',self.request('/profile/date-preferences').json['data']['missing'])
        self.assertEqual(self.action('owner',self.match('owner','partner'),'interest').status_code,200)

    def test_independent_filter_overrides_profile_only_for_matching(self):
        move(self.conn,'owner',['jp-nagar'])
        move(self.conn,'partner',['bellandur'])
        before = db.fetch_one(self.conn,'User',id='owner')['stats_json']
        areas = ['bellandur','whitefield','koramangala','mg-road','marathahalli',
                 'indiranagar','hsr-layout','nagavara','jayanagar','electronic-city']
        result = self.request('/reach/set-choices',method='POST',body={'field':'neighbourhoods','selected_values':areas})
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(db.fetch_one(self.conn,'User',id='owner')['stats_json'],before)
        self.assertEqual(self.request('/reach').json['data']['partner_choices'][-1]['selected'],areas)
        a = self.match('owner','partner')
        self.assertEqual(self.request('/matches/'+a).json['data']['date_area']['id'],'bellandur')

    def test_catalogue_and_reach_api(self):
        result=self.request('/catalog/signup-options')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(len(result.json['data']['neighbourhoods_by_city']['Bangalore']),21)
        before=self.domain_snapshot()
        self.assertEqual(self.request('/reach/preview-areas',method='POST',body={'selected_values':[]}).status_code,400)
        preview=self.request('/reach/preview-areas',method='POST',body={'selected_values':['bellandur']})
        self.assertEqual(preview.status_code,200,preview.json)
        self.assertIn('mutual_open',preview.json['data']['counts'])
        self.assertEqual(before,self.domain_snapshot())
        self.assertEqual(self.request('/profile/stats').json['data']['neighbourhood_labels']['jp-nagar'],'JP Nagar')
        for values,expected in [(['saket'],400),(['bellandur'],200),(['indiranagar','whitefield','mg-road','koramangala'],200),([],400),(['Any'],200)]:
            reply=self.request('/reach/set-choices',method='POST',body={'field':'neighbourhoods','selected_values':values})
            self.assertEqual(reply.status_code,expected,reply.json)
            if expected==200:
                selected=next(f for f in reply.json['data']['partner_choices'] if f['field']=='neighbourhoods')
                self.assertEqual(selected['selected'],[] if values == ['Any'] else values)
                self.assertEqual(selected['ignored'],values == ['Any'])
                self.assertEqual(len(selected['unavailable_names']),11)
                self.assertEqual(self.request('/profile/date-preferences').json['data']['values']['neighbourhoods'],['indiranagar'])


class Daily(test_discovery_release.DiscoveryTests):
    locals().update({k:None for k in dir(test_discovery_release.DiscoveryTests) if k.startswith('test_')})

    def test_discovery_uses_same_area_and_preserves_both_confirmations(self):
        move(self.conn,'partner',['bellandur','indiranagar'])
        pid=self.mutual()['id']
        clock=SimulationClock.at(1,'Mon',12)
        with self.assertRaises(ApiError): discovery.confirm(self.conn,'owner',pid,clock,'whitefield')
        self.assertFalse(discovery.confirm(self.conn,'owner',pid,clock)['confirmed'])
        proposal=discovery.snapshot(self.conn,'partner',1)['proposals'][0]
        self.assertEqual(proposal['date_area']['id'],'indiranagar')
        self.assertTrue(discovery.confirm(self.conn,'partner',pid,clock)['confirmed'])
        self.assertEqual(db.fetch_all(self.conn,'LockIn')[0]['meeting_area'],'indiranagar')
