import copy,json
from pathlib import Path
import sys,unittest
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'backend'))
from review_quality import validate_review,objection_references,audit_completed_reviews,looks_status_only

def objections(prefix='C'):
    claims=[
        ('Reddit traffic can deliver twenty paid template orders each month.','Subreddit membership does not establish purchase conversion; moderators can remove promotional links before visitors reach checkout.','No tracked clickthrough or paid-order counts are supplied; member totals are not purchase evidence.','Run an approved organic pilot using tracked links; record visitors, paid orders and owner minutes before projecting revenue.'),
        ('The advertised template price yields the stated net receipts after all platform fees.','Refunds and chargebacks reduce retained receipts, while a percentage fee and fixed transaction charge change the break-even calculation.','The supplied calculation does not show refund assumptions or a dated official transaction-fee source.','Recalculate receipts using dated official fee terms and explicit refund scenarios; keep revenue and cash reserves separate.'),
        ('Customer support and template maintenance can operate at ninety-five percent autonomy.','Notion formula failures and customer customization requests can require manual diagnosis that the proposed automation cannot perform reliably.','No support-ticket sample, intervention count or measured owner hours establish the claimed recurring autonomy.','Pilot a small template version with documented support categories; track actual owner hours and pause unsupported customizations.')]
    return [{'id':prefix+str(i),'claim':claim,'problem':problem,'severity':'high','evidence_or_uncertainty':evidence,'required_fix':fix} for i,(claim,problem,evidence,fix) in enumerate(claims,1)]

def review_result(stage,decision='revise'):
    result={'report':'Detailed assessment is recorded in the structured objection and response fields.'}
    if stage in ('critic','final'):result['objections']=objections('F' if stage=='final' else 'C')
    if stage=='revision':
        explanations=[
            ('Removed the twenty-order revenue forecast because paid conversion has not been measured for the proposed Reddit acquisition channel.','Keep launch blocked until an owner-approved tracked pilot records visitors and paid orders.'),
            ('Replaced the simplified receipt calculation with distinct percentage fees, fixed transaction charges and explicit refund sensitivity scenarios.','Verify official dated fee terms before accepting the cash break-even estimate or committing funds.'),
            ('Removed the ninety-five percent autonomy claim and documented that formula troubleshooting and customization require owner intervention.','Measure recurring support hours during a limited template pilot; pause categories that exceed the owner-time limit.')]
        result['responses']=[{'objection_id':'C'+str(i),'status':'resolved' if decision=='advance' else 'unresolved','explanation':explanation,'change_or_remaining_risk':risk} for i,(explanation,risk) in enumerate(explanations,1)]
    if stage=='final':result.update(decision=decision,decision_rationale='The revision removes unmeasured forecasts, separates transaction and refund costs, and defines a capped owner-approved pilot. Those changes support a conditional proposal, while actual demand and support hours remain validation questions.',resolved_ids=['C1','C2','C3','F1','F2','F3'] if decision=='advance' else [],unresolved_ids=[] if decision=='advance' else ['C1','C2','C3','F1','F2','F3'])
    return result

class ReviewQualityTests(unittest.TestCase):
    def test_five_sentence_status_update_is_not_criticism(self):
        status='Current cycle status: viability research completed. Ready to proceed to Primary Critic stage. The next stage needs systematic challenge. Research is complete. Ready for primary criticism.'
        self.assertTrue(looks_status_only(status))
        with self.assertRaisesRegex(ValueError,'material objections'):validate_review('critic',{'report':status})
    def test_generic_or_empty_objections_are_rejected(self):
        result=review_result('critic')
        for item in result['objections']:item.update(claim='Needs more research',problem='Risk exists',evidence_or_uncertainty='Unknown',required_fix='Requires review')
        with self.assertRaisesRegex(ValueError,'generic or empty'):validate_review('critic',result)
    def test_repeated_claims_do_not_count_as_three_material_objections(self):
        result=review_result('critic');result['objections'][1]=dict(result['objections'][0],id='C2')
        with self.assertRaisesRegex(ValueError,'repeat'):validate_review('critic',result)
    def test_revision_requires_every_objection_once(self):
        result=review_result('revision');result['responses'].pop()
        with self.assertRaisesRegex(ValueError,'every primary'):validate_review('revision',result,review_result('critic'))
        result=review_result('revision');result['responses'][1]['objection_id']='C1'
        with self.assertRaisesRegex(ValueError,'IDs do not match'):validate_review('revision',result,review_result('critic'))
    def test_final_must_account_for_primary_and_new_objections(self):
        primary=review_result('critic');result=review_result('final','advance');result['resolved_ids'].remove('C2')
        with self.assertRaisesRegex(ValueError,'cover every'):validate_review('final',result,primary)
        result=review_result('final','advance');result['resolved_ids'].remove('C2');result['unresolved_ids']=['C2']
        with self.assertRaisesRegex(ValueError,'unresolved high'):validate_review('final',result,primary)
    def test_relabeling_primary_severity_cannot_bypass_advance_guard(self):
        primary=review_result('critic');result=review_result('final','advance');result['objections'][0]=dict(primary['objections'][0],severity='low');result['resolved_ids']=['C2','C3','F2','F3'];result['unresolved_ids']=['C1']
        with self.assertRaisesRegex(ValueError,'unresolved high'):validate_review('final',result,primary)
    def test_substantive_structure_accepts_brief_report_index(self):
        validate_review('critic',review_result('critic'))
        validate_review('revision',review_result('revision'),review_result('critic'))
        validate_review('final',review_result('final','advance'),review_result('critic'))
    def test_legacy_numbered_review_is_preserved_and_has_stable_response_ids(self):
        report='PRIMARY CRITIC REPORT\n'+''.join(f'#### {i}. {o["claim"]}\n**Claim**: {o["claim"]}\n**Challenge**: {o["problem"]}\n**Severity**: HIGH\n' for i,o in enumerate(objections(),1))
        refs=objection_references({'report':report});self.assertEqual([x['id'] for x in refs],['legacy-1','legacy-2','legacy-3'])
        data={'jobs':[{'id':'critic-2-r1','stage':'critic','status':'completed','idea_id':2,'round':1,'result':{'report':report}},
                      {'id':'critic-11-r1','stage':'critic','status':'completed','idea_id':11,'round':1,'result':{'report':'Current cycle status: research completed. Ready to proceed to Primary Critic stage.'}}]}
        before=copy.deepcopy(data);audit=audit_completed_reviews(data)
        self.assertEqual(data,before);self.assertEqual(audit['legacy_ids'],['critic-2-r1']);self.assertEqual(audit['rerun_ids'],['critic-11-r1'])
        self.assertEqual([x['verdict'] for x in audit['reviews']],['legacy_not_structured','obvious_status_only'])

if __name__=='__main__':unittest.main()

class IndividualResolutionTests(unittest.TestCase):
    def make_result(self):
        r=review_result('final');r.pop('resolved_ids');r.pop('unresolved_ids')
        r['primary_resolutions']={k:'unresolved' for k in ('C1','C2','C3')}
        for o in r['objections']:o['resolution']='unresolved'
        return r
    def test_lists_are_derived_without_losing_objections(self):
        r=self.make_result();validate_review('final',r,review_result('critic'))
        self.assertEqual(set(r['unresolved_ids']),{'C1','C2','C3','F1','F2','F3'})
        self.assertEqual(r['resolved_ids'],[])
    def test_missing_status_and_unsafe_advance_still_fail(self):
        r=self.make_result();r['primary_resolutions'].pop('C1')
        with self.assertRaises(ValueError):validate_review('final',r,review_result('critic'))
        r=self.make_result();r['decision']='advance'
        with self.assertRaisesRegex(ValueError,'Cannot advance'):validate_review('final',r,review_result('critic'))

class RoundPolicyTests(unittest.TestCase):
    def test_initial_two_and_later_one_allowed(self):
        r=review_result('critic');r['objections']=r['objections'][:2]
        validate_review('critic',r)
        r['objections']=r['objections'][:1]
        with self.assertRaises(ValueError):validate_review('critic',r)
        validate_review('critic',r,round_=2)
    def test_zero_later_requires_specific_resolution_explanation(self):
        r={'report':'Review','objections':[]}
        with self.assertRaises(ValueError):validate_review('critic',r,round_=2)
        r['resolution_summary']='Tracked paid conversion measurements replace membership estimates; refund receipts confirm fee deductions; support time records demonstrate the required autonomy threshold.'
        validate_review('critic',r,round_=2)
        with self.assertRaises(ValueError):validate_review('critic',r,round_=1)
