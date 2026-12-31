import copy
from datetime import datetime
import unittest
from market_data import analytics, TZ
from opening_data import build_opening_frame
from theme_data import parse_inventory, parse_memberships
from test_market_data import fixture, DAY, PREV


def themed_fixture():
    s=fixture()
    rows={c:{'retrieved_at':DAY+'T09:20:00+08:00','themes':[{'code':'BK1000','name':'机器人'}]} for c in ['600001','600002','600003','600010','600011']}
    rows['600001']['themes'].append({'code':'BK1001','name':'算力'})
    s['theme_memberships']={'status':'ok','date':DAY,'items':rows}
    s['theme_quotes']={'status':'ok','date':DAY,'as_of':DAY+'T10:00:00+08:00','items':[{'code':'BK1000','name':'机器人','pct':2,'up':60,'down':40,'as_of':DAY+'T10:00:00+08:00'}]}
    return s


class ThemeTests(unittest.TestCase):
    def test_overlapping_members_not_added_to_denominator(self):
        result=analytics(themed_fixture(),DAY,PREV)
        theme=next(r for r in result['themes']['items'] if r['code']=='BK1000')
        self.assertEqual(result['summary']['total'],3)
        self.assertEqual(theme['yesterday'],3)
        self.assertEqual(theme['quoted'],2)
        self.assertEqual(theme['promoted'],1)
        self.assertAlmostEqual(theme['promotion_rate'],100/3)
        self.assertEqual(theme['median_pct'],2)
        self.assertEqual(theme['deep_loss'],1)
        self.assertEqual(theme['breadth'],60)

    def test_missing_membership_suppresses_partial_denominator(self):
        s=themed_fixture();del s['theme_memberships']['items']['600002']
        t=analytics(s,DAY,PREV)['themes']
        self.assertEqual(t['coverage']['missing'],['600002'])
        self.assertTrue(all(r['yesterday'] is None and r['promotion_rate'] is None for r in t['items']))

    def test_stale_quotes_do_not_erase_members_or_fake_strength(self):
        s=themed_fixture();s['theme_quotes']['status']='stale'
        theme=analytics(s,DAY,PREV)['themes']['items'][0]
        self.assertIsNone(theme['quote'])
        self.assertEqual(theme['yesterday'],3)

    def test_cached_style_labels_stay_out_of_theme_list(self):
        s=themed_fixture()
        s['theme_quotes']['items'].append({'code':'BK9999','name':'连续亏损','pct':1,'as_of':DAY+'T10:00:00+08:00'})
        s['theme_memberships']['items']['600001']['themes'].append({'code':'BK9999','name':'连续亏损'})
        result=analytics(s,DAY,PREV)['themes']
        self.assertNotIn('BK9999',[r['code'] for r in result['items']])
        self.assertNotIn('BK9999',result['memberships']['600001'])

    def test_broken_membership_missing_suppresses_seal_rate(self):
        s=themed_fixture();del s['theme_memberships']['items']['600003']
        self.assertTrue(all(r['seal_rate'] is None for r in analytics(s,DAY,PREV)['themes']['items']))

    def test_only_verified_concept_codes_join(self):
        rows=[{'SECURITY_CODE':'600001','NEW_BOARD_CODE':'BK0001','BOARD_NAME':'名字不能替代代码'},
              {'SECURITY_CODE':'600001','NEW_BOARD_CODE':'BK0002'},
              {'SECURITY_CODE':'600009','NEW_BOARD_CODE':'BK0001'}]
        result=parse_memberships(rows,['600001','600002'],{'BK0001':'机器人'})
        self.assertEqual(result['600001'][0]['name'],'机器人')
        self.assertNotIn('600002',result)
        self.assertNotIn('600009',result)

    def test_inventory_separates_concepts_and_excludes_style(self):
        concepts=''.join(f'<a href="/bkzj/BK{i:04}.html">技术{i}</a>' for i in range(20))
        html='<div class="bkselectorpop"><ul class="pop_slider"><li>行业</li><li>概念</li></ul><div class="pop-cont"><a href="/bkzj/BK9999.html">电池</a></div><div class="pop-cont">'+concepts+'<a href="/bkzj/BK9998.html">融资融券</a></div></div>'
        result=parse_inventory(html)
        self.assertNotIn('BK9999',result);self.assertNotIn('BK9998',result)

    def test_opening_excludes_future_memberships_but_keeps_preopen(self):
        s=themed_fixture();at=datetime(2026,11,4,9,30,tzinfo=TZ)
        for key,section in s.items():
            if key not in ('previous','theme_memberships'):
                section['as_of']=at.isoformat()
        for q in s['quotes']['items'].values():q['as_of']=at.isoformat()
        s['theme_quotes']['items'][0]['as_of']=at.isoformat()
        s['theme_memberships']['items']['600002']['retrieved_at']=DAY+'T15:00:00+08:00'
        frame=build_opening_frame({'sections':s,'trade_date':DAY,'previous_date':PREV},at)
        self.assertIsNotNone(frame)
        self.assertIn('600001',frame['analytics']['themes']['memberships'])
        self.assertNotIn('600002',frame['analytics']['themes']['memberships'])
        self.assertFalse(frame['analytics']['themes']['coverage']['prior_complete'])

    def test_opening_excludes_future_theme_quote_within_mixed_batch(self):
        s=themed_fixture();at=datetime(2026,11,4,9,30,tzinfo=TZ)
        for key,section in s.items():
            if key not in ('previous','theme_memberships'):section['as_of']=at.isoformat()
        for q in s['quotes']['items'].values():q['as_of']=at.isoformat()
        s['theme_quotes']['items'][0]['as_of']=DAY+'T09:31:00+08:00'
        frame=build_opening_frame({'sections':s,'trade_date':DAY,'previous_date':PREV},at)
        self.assertTrue(all(r['quote'] is None for r in frame['analytics']['themes']['items']))


if __name__=='__main__':unittest.main()
