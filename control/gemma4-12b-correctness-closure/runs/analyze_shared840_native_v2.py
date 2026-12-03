#!/usr/bin/env python3
"""Paired shared-840 accuracy and protocol/termination analysis."""
import argparse, collections, json, math, pathlib, random

p=argparse.ArgumentParser(); p.add_argument('--a',required=True); p.add_argument('--c',required=True); p.add_argument('--cases',required=True); p.add_argument('--out',required=True); a=p.parse_args()
A=json.load(open(a.a))['rows']; C=json.load(open(a.c))['rows']; cases=json.load(open(a.cases))['cases']
assert len(A)==len(C)==len(cases)==840
idxA={r['key']:r for r in A}; idxC={r['key']:r for r in C}; ci={r['key']:r for r in cases}
assert len(idxA)==len(idxC)==840 and set(idxA)==set(idxC)==set(ci)
for k in idxA:
 x,y=idxA[k],idxC[k]
 assert x['prompt_ids']==y['prompt_ids']==ci[k]['prompt_ids_off']
 assert x['thinking']==y['thinking']=='off' and x['budget']==y['budget']==4096
 assert len(x['output_ids'])==x['generated_token_count'] and len(y['output_ids'])==y['generated_token_count']
 assert x['target']==y['target']==ci[k]['target']

def metrics(keys):
 rows=[]
 for k in keys:
  x,y=idxA[k],idxC[k]
  ax=x['official_regex_letter']; cy=y['official_regex_letter']; target=x['target']
  rows.append((k,x,y,ax==target,cy==target,ax,cy,target))
 n=len(rows); ac=sum(z[3] for z in rows); cc=sum(z[4] for z in rows); both=sum(z[3] and z[4] for z in rows); aonly=sum(z[3] and not z[4] for z in rows); conly=sum(not z[3] and z[4] for z in rows)
 rng=random.Random(20261203); diffs=[]; vals=[int(z[4])-int(z[3]) for z in rows]
 # paired nonparametric item bootstrap
 for _ in range(30000): diffs.append(sum(vals[rng.randrange(n)] for _ in range(n))/n)
 diffs.sort(); delta=(cc-ac)/n
 ci95=[diffs[int(.025*len(diffs))],diffs[min(len(diffs)-1,int(.975*len(diffs)))]]
 letters_equal=sum(z[5]==z[6] for z in rows); bothletters=sum(z[5] is not None and z[6] is not None for z in rows)
 out={'n':n,'A_correct':ac,'C_correct':cc,'A_accuracy':ac/n,'C_accuracy':cc/n,'C_minus_A_pp':100*delta,'paired_bootstrap_95ci_pp':[100*v for v in ci95], 'A_only_correct_C_wrong':aonly,'C_only_correct_A_wrong':conly,'both_correct':both,'both_wrong':n-both-aonly-conly,'letter_disagreements':sum(z[5]!=z[6] for z in rows),'extract_fail_A':sum(z[5] is None for z in rows),'extract_fail_C':sum(z[6] is None for z in rows),'letters_equal':letters_equal,'both_extracted':bothletters,'A_budget_finish':sum(z[1]['generated_token_count']>=4096 for z in rows),'C_budget_finish':sum(z[2]['generated_token_count']>=4096 for z in rows),'A_end_ids':dict(collections.Counter(str(z[1]['output_ids'][-1] if z[1]['output_ids'] else None) for z in rows)),'C_end_ids':dict(collections.Counter(str(z[2]['output_ids'][-1] if z[2]['output_ids'] else None) for z in rows)),'A_finish':dict(collections.Counter(str(z[1]['finish'].get('finish_reason')) for z in rows)),'C_finish':dict(collections.Counter(str(z[2]['finish'].get('finish_reason')) for z in rows)),'identical_token_sequences':sum(z[1]['output_ids']==z[2]['output_ids'] for z in rows)}
 # exact two-sided McNemar binomial test under equal discordance probability
 m=aonly+conly
 if m:
  tail=sum(math.comb(m,i) for i in range(min(aonly,conly)+1))/2**m
  out['mcnemar_exact_two_sided_p']=min(1.0,2*tail)
 else: out['mcnemar_exact_two_sided_p']=1.0
 return out,rows
allm,allrows=metrics(sorted(idxA))
audit=json.load(open('/data/sglang-hicache/gemma4-12b/runs/t0212/shared840-extraction-cross-tab.json'))
missing=[k for k,v in audit['items'].items() if v['strict_pair']==[True,False] and v['C']['terminal_letter'] is None]
assert len(missing)==136
missm,missrows=metrics(sorted(missing))
def reason(r):
 x=r['finish'].get('finish_reason'); n=r['generated_token_count']; letter=r['official_regex_letter']
 if n>=4096 or x=='length' or x=='limit': return 'length_limit'
 if letter is None: return 'finished_no_strict_match'
 return 'finished_with_strict_match'
missing_detail=[]
for k,x,y,ac,cc,la,lc,t in missrows:
 missing_detail.append({'key':k,'target':t,'A_letter':la,'C_letter':lc,'A_correct':ac,'C_correct':cc,'A_tokens':x['generated_token_count'],'C_tokens':y['generated_token_count'],'A_finish':x['finish'],'C_finish':y['finish'],'A_class':reason(x),'C_class':reason(y),'same_ids':x['output_ids']==y['output_ids']})
out={'protocol':{'cases':a.cases,'n':840,'mode':'OFF','budget':4096,'greedy':True,'stops':['Question:','<eos>'],'regex':r'answer is \(?([ABCDEFGHIJ])\)?','tokenized_prompts_exactly_equal':True,'token_ids_and_finish_metadata_present':True},'shared840':allm,'original136_subset':missm,'original136_case_classification':{f'{a_class} -> {c_class}':count for (a_class,c_class),count in collections.Counter((z['A_class'],z['C_class']) for z in missing_detail).items()},'original136_items':missing_detail,'important_limitation':'Neither answer-score parity nor statistical non-significance establishes model-quality equivalence; generated token paths may differ. The historical 136 original completions lack actual token IDs/count/finish/matched-stop/EOS metadata and cannot be reconstructed.'}
pathlib.Path(a.out).write_text(json.dumps(out,indent=2)+'\n'); print(json.dumps({k:v for k,v in out.items() if k!='original136_items'},indent=2))
