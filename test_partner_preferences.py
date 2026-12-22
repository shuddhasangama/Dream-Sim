import copy
import json
from unittest import TestCase, mock
import matching
import partner_preferences as pp
import onboarding
import db
from test_api import ApiTests
from test_segment_efg_routes import app_module

class ChoiceMatchingTests(TestCase):
    def test_explicit_choices_override_legacy_and_are_or_within_and_across(self):
        a={'user_id':'a','gender':'Male','visions':[], 'city':'Bangalore','stats':{},'preferences':{'fixed':{'dealbreakers':['veg_only','non_smoker']},'adjustable':{},'partner_choices':{'diet':['Everything','Vegan'],'smoking':['Occasionally']}}}
        b={'user_id':'b','gender':'Female','visions':[], 'city':'Bangalore','stats':{'diet':'Everything','smoking':'Occasionally'},'preferences':{'fixed':{'dealbreakers':[]},'adjustable':{}}}
        self.assertTrue(matching.fits_filters(a,b))
        b['stats']['diet']='Vegan';self.assertTrue(matching.fits_filters(a,b))
        b['stats']['smoking']=None;self.assertFalse(matching.fits_filters(a,b))
        a['preferences']['ignored']=['non_smoker'];self.assertTrue(matching.fits_filters(a,b))
        a['preferences']['partner_choices']['religion']=['Hindu','Jain']
        b['stats']['religion']=['Jain'];self.assertTrue(matching.fits_filters(a,b))
        b['stats']['religion']=['Christian'];self.assertFalse(matching.fits_filters(a,b))
    def test_marital_filter_excludes_missing_status_and_respects_bulk_any(self):
        me={'gender':'female','user_id':'me','visions':[],'stats':{},'preferences':{'fixed':{},'adjustable':{}}}
        other={**me,'gender':'male','user_id':'other'}
        selected=pp.update(me,'marital_history',['Widowed'])
        self.assertFalse(matching.fits_filters(selected,other))
        wide=matching.set_ignored_all(selected,True)
        self.assertTrue(matching.fits_filters(wide,other))
        self.assertFalse(matching.fits_filters(matching.set_ignored_all(wide,False),other))
        self.assertTrue(matching.fits_filters(selected,{**other,'stats':{'marital_history':'Widowed'}}))

    def test_update_does_not_change_own_stats_and_empty_means_any(self):
        a={'stats':{'diet':'Vegan'},'preferences':{'fixed':{},'adjustable':{}}}
        updated=pp.update(a,'diet',['Everything'])
        self.assertEqual(updated['stats'],a['stats']);self.assertNotIn('partner_choices',a['preferences'])
        self.assertTrue(pp.view(pp.update(updated,'diet',[]))[3]['ignored'])
        with self.assertRaises(ValueError): pp.update(a,'religion',['not-listed'])

class ChoiceApiTests(ApiTests):
    locals().update({name:None for name in dir(ApiTests) if name.startswith('test_')})
    def test_persist_choices_and_reject_locked_update(self):
        url='/api/v1/reach/set-choices'
        values=onboarding.STAT_OPTIONS['education'][:2]
        r=self.client.post(url,json={'field':'education','selected_values':values})
        self.assertEqual(r.status_code,200,r.json)
        prefs=json.loads(db.fetch_one(self.conn,'User',id='owner')['preferences_json'])
        self.assertEqual(prefs['partner_choices']['education'],values)
        with mock.patch('reach_access.state',return_value={'locked':True,'reason':'locked'}):
            r=self.client.post(url,json={'field':'education','selected_values':[]})
            self.assertEqual(r.status_code,403,r.json)
        self.assertEqual(self.client.post(url,json={'field':'education','selected_values':['fake']}).status_code,400)
    def test_city_switch_clears_neighbourhoods_and_obeys_lock(self):
        url='/api/v1/profile/date-preferences'
        before=db.fetch_one(self.conn,'User',id='owner')
        city='Mumbai' if json.loads(before['stats_json']).get('city')!='Mumbai' else 'Delhi'
        with mock.patch('reach_access.state',return_value={'locked':False,'reason':None}):
            r=self.client.put(url,json={'city':city})
            self.assertEqual(r.status_code,200,r.json)
        row=db.fetch_one(self.conn,'User',id='owner');stats=json.loads(row['stats_json'])
        self.assertEqual(stats['city'],city);self.assertEqual(stats['neighbourhoods'],[])
        with mock.patch('reach_access.state',return_value={'locked':True,'reason':'locked'}):
            self.assertEqual(self.client.put(url,json={'city':'Bangalore'}).status_code,409)
        self.assertEqual(self.client.put(url,json={'city':'Atlantis'}).status_code,400)

    def test_neighbourhood_edit_rejected_when_reach_locked(self):
        row=db.fetch_one(self.conn,'User',id='owner')
        stats=json.loads(row['stats_json']);stats.update(city='Bangalore',neighbourhoods=['indiranagar'])
        row['stats_json']=json.dumps(stats);db.insert_row(self.conn,'User',row);self.conn.commit()
        with mock.patch('reach_access.state',return_value={'locked':True,'reason':'locked'}):
            r=self.client.put('/api/v1/profile/date-preferences',json={'neighbourhoods':[]})
            self.assertEqual(r.status_code,409,r.json)
        self.assertEqual(json.loads(db.fetch_one(self.conn,'User',id='owner')['stats_json'])['neighbourhoods'],['indiranagar'])
