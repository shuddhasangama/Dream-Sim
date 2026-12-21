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
    def test_independent_optional_selection_and_mutual_counts(self):
        a=dict(user_id='a',gender='female',visions=[],city='Bangalore',stats={'neighbourhoods':['hsr-layout']},preferences={'fixed':{},'adjustable':{}})
        b=dict(a,user_id='b',gender='male',stats={'neighbourhoods':['whitefield','kr-puram']})
        self.assertTrue(matching.mutual_open(a,b))
        self.assertGreater(meeting_area.priority(a,b),meeting_area.priority(a,dict(b,stats=a['stats'])))
        choice=lambda user,values: preferences.update(user,'neighbourhoods',values)
        filtered=choice(a,['jayanagar','jp-nagar'])
        self.assertEqual(filtered['stats'],a['stats'])
        self.assertFalse(matching.mutual_open(filtered,b))
        with patch.object(areas, 'enabled_ids', return_value=frozenset()), patch.object(areas,'choices',return_value=[]):
            self.assertFalse(matching.mutual_open(filtered,b))
            self.assertTrue(preferences.view(filtered)[-1]['unavailable'])
            self.assertFalse(preferences.view(filtered)[-1]['ignored'])
        self.assertEqual(matching.reciprocity_counts(filtered,[b])['mutual_open'],0)
        self.assertTrue(matching.mutual_open(choice(a,['kr-puram','yelahanka']),b))
        self.assertFalse(matching.mutual_open(a,choice(b,['mg-road'])))
        self.assertTrue(matching.mutual_open(choice(filtered,[]),b))
        self.assertTrue(matching.mutual_open(matching.set_ignored_all(filtered,True),b))
        self.assertFalse(matching.mutual_open(matching.set_ignored_all(filtered,False),b))
        for wrong in [['saket'],['mg-road']*2,['indiranagar','whitefield','mg-road','koramangala']]:
            with self.assertRaises(ApiError):choice(a,wrong)


def move(conn,uid,ids):
    row=db.fetch_one(conn,'User',id=uid)
    row['stats_json']=json.dumps({**json.loads(row['stats_json']),'neighbourhoods':ids})
    db.insert_row(conn,'User',row)


class Weekly(test_week_api.WeekApiTests):
    locals().update({k:None for k in dir(test_week_api.WeekApiTests) if k.startswith('test_')})

    def test_different_areas_require_explicit_agreement(self):
        move(self.conn,'owner',['whitefield'])
        move(self.conn,'partner',['electronic-city'])
        a=self.match('owner','partner')
        b=self.match('partner','owner')
        state=self.request('/matches/'+a).json['data']['meeting_area']
        self.assertIsNone(state['proposed'])
        self.assertEqual(len(state['options']),10)
        self.assertEqual(self.action('owner',a,'interest').status_code,409)
        self.assertEqual(self.action('owner',a,'interest',meeting_area='saket').status_code,409)
        self.assertEqual(self.action('owner',a,'interest',meeting_area='whitefield').status_code,200)
        self.assertEqual(self.action('partner',b,'interest',meeting_area='bellandur').status_code,200)
        self.assertFalse(db.fetch_all(self.conn,'LockIn'))
        state=self.request('/matches/'+a).json['data']
        self.assertEqual(state['meeting_area']['proposed'],'bellandur')
        self.assertIn('interest',state['allowed_actions'])
        self.assertEqual(self.action('owner',a,'interest',meeting_area='bellandur').status_code,200)
        active=db.fetch_all(self.conn,'LockIn')[0]
        self.assertEqual(active['meeting_area'],'bellandur')
        base='/lock-ins/'+active['id']
        calendar=self.request(base+'/calendar').json['data']
        self.assertEqual(calendar['date_neighbourhoods']['mine'],['bellandur'])
        options=calendar['alignment']['options']
        body={k:v[0] if k=='diet' else [v[0]] for k,v in options.items()}
        self.assertEqual(self.request(base+'/alignment',method='PUT',body=dict(body,neighbourhoods=['whitefield'])).status_code,409)
        self.assertEqual(self.request(base+'/alignment',method='PUT',body=dict(body,neighbourhoods=['bellandur'])).status_code,200)
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['whitefield'])

    def test_catalogue_and_reach_api(self):
        result=self.request('/catalog/signup-options')
        self.assertEqual(result.status_code,200,result.json)
        self.assertEqual(len(result.json['data']['neighbourhoods_by_city']['Bangalore']),21)
        self.assertEqual(self.request('/profile/stats').json['data']['neighbourhood_labels']['jp-nagar'],'JP Nagar')
        for values,expected in [(['saket'],400),(['bellandur'],200),([],200)]:
            reply=self.request('/reach/set-choices',method='POST',body={'field':'neighbourhoods','selected_values':values})
            self.assertEqual(reply.status_code,expected,reply.json)
            if expected==200:
                selected=next(f for f in reply.json['data']['partner_choices'] if f['field']=='neighbourhoods')
                self.assertEqual(selected['selected'],values)
                self.assertEqual(selected['ignored'],not values)


class Daily(test_discovery_release.DiscoveryTests):
    locals().update({k:None for k in dir(test_discovery_release.DiscoveryTests) if k.startswith('test_')})

    def test_counterproposal_clears_previous_confirmation(self):
        move(self.conn,'partner',['electronic-city'])
        pid=self.mutual()['id']
        clock=SimulationClock.at(1,'Mon',12)
        with self.assertRaises(ApiError): discovery.confirm(self.conn,'owner',pid,clock)
        self.assertFalse(discovery.confirm(self.conn,'owner',pid,clock,'indiranagar')['confirmed'])
        self.assertFalse(discovery.confirm(self.conn,'partner',pid,clock,'bellandur')['confirmed'])
        proposal=discovery.snapshot(self.conn,'owner',1)['proposals'][0]
        self.assertFalse(proposal['confirmed'])
        self.assertEqual(proposal['meeting_area']['proposed'],'bellandur')
        self.assertTrue(discovery.confirm(self.conn,'owner',pid,clock,'bellandur')['confirmed'])
        self.assertEqual(db.fetch_all(self.conn,'LockIn')[0]['meeting_area'],'bellandur')
