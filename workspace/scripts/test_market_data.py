"""重要统计边界与日期测试；合成数据只用于测试，不送入行情页面。"""
import copy
from datetime import datetime
import unittest
from unittest.mock import Mock, patch

from market_data import analytics, eligible, expected_date, fetch_pool, parse_quotes, read_json, ROOT, TZ, Store

DAY, PREV = '2026-11-04', '2026-11-03'


def stock(code, height=1, industry='电池'):
    return {'code':code, 'name':'测试股票', 'height':height, 'industry':industry, 'breaks':0}


def quote(code, pct):
    return {'code':code, 'pct':pct, 'as_of':DAY+'T10:00:00+08:00', 'open_pct':1, 'drawdown':-1, 'one_price':False}


def fixture():
    return {'previous':{'status':'ok','date':PREV,'items':[stock('600001'),stock('600002'),stock('600003'),stock('600004',2)]},
            'up':{'status':'ok','date':DAY,'items':[stock('600001',2),stock('600010',4),stock('600011')]},
            'broken':{'status':'ok','date':DAY,'items':[stock('600003')]},
            'quotes':{'status':'ok','date':DAY,'items':{'600001':quote('600001',10), '600002':quote('600002',-6)}}}


class HistoricPoolTests(unittest.TestCase):
    early = {'c': '600001', 'n': '示例甲', 'fbt': 93300, 'lbc': 1}
    late = {'c': '600002', 'n': '示例乙', 'fbt': 142100, 'lbc': 2}

    def response(self, *rows, total=2):
        result = Mock()
        result.json.return_value = {'rc': 0, 'data': {'tc': total, 'pool': list(rows)}}
        return result

    def setUp(self):
        self.get = self.enterContext(patch('market_data.get'))
        self.save = self.enterContext(patch('market_data.atomic_json'))
        self.enterContext(patch('market_data.read_json', return_value=None))
        self.store = Store.__new__(Store)

    def test_duplicate_recovered_then_cross_checked(self):
        self.get.side_effect = [self.response(self.early, self.early),
                                self.response(self.late, self.early),
                                self.response(self.early, self.late)]
        result = self.store.yesterday(DAY, PREV)
        self.assertEqual(result['date'], PREV)
        self.assertEqual(result['verified_for'], DAY)
        self.assertEqual([row['code'] for row in result['items']], ['600001', '600002'])
        requests = [(call.args[1]['date'], call.args[1]['sort']) for call in self.get.call_args_list]
        self.assertEqual(requests, [('20261103', 'fbt:asc'), ('20261103', 'fbt:desc'), ('20261104', 'zs:desc')])
        self.save.assert_called_once()

    def test_two_bad_responses_do_not_create_partial_or_merged_pool(self):
        self.get.side_effect = [self.response(self.early), self.response(self.late, self.late)]
        with self.assertRaisesRegex(ValueError, '股池不完整'):
            self.store.yesterday(DAY, PREV)
        self.assertEqual(self.get.call_count, 2)
        self.save.assert_not_called()

    def test_descending_result_still_requires_matching_reference_heights(self):
        self.get.side_effect = [self.response(self.early), self.response(self.late, self.early),
                                self.response(self.early, dict(self.late, lbc=3))]
        with self.assertRaisesRegex(ValueError, '不一致'):
            self.store.yesterday(DAY, PREV)
        self.assertEqual(self.get.call_count, 3)
        self.save.assert_not_called()

    def test_never_retries_current_pool_or_reference(self):
        self.get.return_value = self.response(self.early)
        for kind in ('up', 'broken', 'down', 'previous'):
            with self.assertRaisesRegex(ValueError, '股池不完整'):
                fetch_pool(kind, DAY)
        self.assertEqual(self.get.call_count, 4)

    def test_valid_first_result_does_not_trigger_extra_request(self):
        self.get.return_value = self.response(self.early, self.late)
        self.store.yesterday(DAY, PREV)
        self.assertEqual(self.get.call_count, 2)
        self.save.assert_called_once()


class MetricsTests(unittest.TestCase):
    def test_fixed_denominator_includes_missing_and_losers(self):
        a=analytics(fixture(),DAY,PREV)
        self.assertEqual(a['summary']['total'],3)
        self.assertEqual(a['summary']['quoted'],2)
        self.assertEqual(a['summary']['missing'],1)
        self.assertAlmostEqual(a['summary']['promotion_rate'],100/3)
        self.assertEqual(a['summary']['deep_loss'],1)
        self.assertEqual(a['summary']['nonsealed_mean'],-6)

    def test_previous_multiboard_never_enters_cohort(self):
        a=analytics(fixture(),DAY,PREV)
        self.assertNotIn('600004',[r['code'] for r in a['candidates']])

    def test_stale_up_not_zero_and_does_not_compute_nonsealed(self):
        s=fixture();s['up']['status']='stale'
        a=analytics(s,DAY,PREV)['summary']
        for k in ('promotion_rate','height','up','nonsealed_mean','break_rate'):
            self.assertIsNone(a[k])

    def test_wrong_day_quote_is_missing(self):
        s=fixture();s['quotes']['items']['600001']['as_of']=PREV+'T15:00:00+08:00'
        a=analytics(s,DAY,PREV)['summary']
        self.assertEqual(a['quoted'],1)
        self.assertEqual(a['mean_pct'],-6)

    def test_zero_sample_rate_is_null(self):
        s=fixture();s['previous']['items']=[]
        a=analytics(s,DAY,PREV)['summary']
        self.assertEqual(a['total'],0)
        self.assertIsNone(a['promotion_rate'])
        self.assertIsNone(a['mean_pct'])
        self.assertIsNone(a['deep_loss'])
        self.assertIsNone(a['red'])

    def test_cohort_failure_does_not_hide_independent_ladder(self):
        s=fixture();s['previous']['status']='unavailable'
        a=analytics(s,DAY,PREV)
        self.assertFalse(a['available'])
        self.assertEqual(a['summary']['height'],4)
        self.assertIsNone(a['summary']['total'])
        self.assertEqual(a['summary']['today_first'],1)

    def test_broken_rate_uses_stock_union(self):
        s=fixture();s['broken']['items'].append(stock('600001'))
        a=analytics(s,DAY,PREV)['summary']
        self.assertEqual(a['break_rate'],50)

    def test_mainboard_scope(self):
        for code in ('600001','601001','603001','605001','000001','001001','002001','003001'):
            self.assertTrue(eligible(code,'测试股份'))
        for code,name in [('300001','测试'),('688001','测试'),('920001','测试'),('600001','*ST测试'),('600001','N测试'),('600001','测试退')]:
            self.assertFalse(eligible(code,name))

    def test_industry_unique_prefix_only(self):
        s=fixture()
        for section in ('previous','up','broken'):
            for r in s[section]['items']: r['industry']='汽车零部'
        s['industries']={'status':'ok','date':DAY,'items':[{'name':'汽车零部件','pct':1}]}
        a=analytics(s,DAY,PREV)
        self.assertEqual(a['sectors'][0]['quote']['pct'],1)
        s['industries']['items'].append({'name':'汽车零部其他','pct':2})
        self.assertIsNone(analytics(s,DAY,PREV)['sectors'][0]['quote'])

    def test_calendar_weekends_holidays_and_preopen(self):
        h=read_json(ROOT/'workspace/data/exchange_holidays.json')
        for date,want in [('2026-11-09T09:00','2026-11-06'),('2026-10-05T10:00','2026-09-30'),('2026-11-04T10:00',DAY)]:
            self.assertEqual(expected_date(datetime.fromisoformat(date).replace(tzinfo=TZ),h),want)
        self.assertIsNone(expected_date(datetime(2027,1,4,10,tzinfo=TZ),h))

    def test_incomplete_pool_rejected(self):
        class Response:
            def json(self): return {'rc':0,'data':{'tc':2,'pool':[{'c':'600001','n':'测试'}]}}
        with patch('market_data.get',return_value=Response()),self.assertRaises(ValueError):
            fetch_pool('up',DAY)

    def test_quote_conversion_and_units(self):
        f=['']*52
        for i,v in {1:'测试',2:'600001',3:'11',4:'10',5:'10.5',30:'20261104100000',32:'10',33:'11.5',34:'10',37:'10000',38:'2.5',44:'20',47:'11',48:'9',49:'1.8'}.items():f[i]=v
        q=parse_quotes('v_sh600001="'+'~'.join(f)+'";')['sh600001']
        self.assertAlmostEqual(q['open_pct'],5)
        self.assertAlmostEqual(q['drawdown'],(11/11.5-1)*100)
        self.assertEqual(q['amount'],1e8)
        self.assertEqual(q['float_cap'],2e9)

    def test_snapshot_rollover_suppresses_old_statistics(self):
        st=Store();st.state={'sections':fixture(),'trade_date':DAY,'previous_date':PREV}
        with patch('market_data.now',return_value=datetime(2026,11,5,10,tzinfo=TZ)):
            snap=st.snapshot()
        self.assertFalse(snap['analytics']['available'])
        self.assertIsNone(snap['analytics']['summary']['promotion_rate'])
        self.assertIn('2026-11-05',snap['error'])

    def test_failed_request_retains_original_time_and_status(self):
        st=Store();st.state={'sections':{'up':{'items':[stock('600001')],'status':'ok','date':DAY,'retrieved_at':DAY+'T10:00:00+08:00'}}}
        def fail(): raise RuntimeError('offline')
        st.put('up',fail)
        self.assertEqual(st.state['sections']['up']['status'],'stale')
        self.assertEqual(st.state['sections']['up']['retrieved_at'],DAY+'T10:00:00+08:00')


if __name__=='__main__':unittest.main()
