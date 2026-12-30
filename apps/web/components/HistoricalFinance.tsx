'use client';
import {useState} from 'react';
import {ExternalLink} from 'lucide-react';
import {money,Report,timeLabel,useApi} from '@/lib/data';
import {Empty,ErrorBox,Loading} from './UI';

type Claim={claim_id:string;property:'P2130'|'P2142';currency:string;amount_minor:string;lower_minor:string|null;upper_minor:string|null;market:string;rank:string;reference_count:number;qualifier_properties:string[]};
type Snapshot={qid:string;source_revision:string;observed_at:string;claims:Claim[]};
type Row=Claim&{qid:string;observed_at:string};
const marketNames:Record<string,string>={unspecified:'Market unspecified',worldwide:'Worldwide',india:'India',united_states:'United States',united_kingdom:'United Kingdom',australia:'Australia',canada:'Canada',andhra_pradesh:'Andhra Pradesh',telangana:'Telangana'};
const label=(r:Row)=>r.property==='P2130'?'Production cost':'Box office takings';
const market=(r:Row)=>r.property==='P2130'?'Film cost claim':marketNames[r.market]??'Market unspecified';
const amount=(n:string,c:string)=>{if(c==='INR')return money(n);try{const v=BigInt(n),b=c==='JPY'?1n:100n;return c+' '+(v/b).toLocaleString('en-US')+(b===100n?'.'+(v%b).toString().padStart(2,'0'):'');}catch{return '—';}};
const source=(r:Row)=>'https://www.wikidata.org/wiki/'+r.qid+'#'+r.property;
function Evidence({r}:{r:Row}){return <><a className="action inline-flex" href={source(r)} target="_blank" rel="noreferrer">Wikidata <ExternalLink size={12}/></a><div className="panel-meta">{r.reference_count} cited reference(s) · {r.rank==='preferred'?'Preferred rank':'Normal rank'}</div></>;}
export default function HistoricalFinance({slug}:{slug:string}){
 const queries=useApi<Report<Snapshot[]>>('movies/'+encodeURIComponent(slug)+'/historical-finance');
 const [budgetId,setBudgetId]=useState(''),[boxId,setBoxId]=useState('');
 const rows:Row[]=(queries.data?.data??[]).flatMap(x=>x.claims.map(c=>({...c,qid:x.qid,observed_at:x.observed_at})));
 // Production cost must be unqualified and single-valued. For a collection
 // claim only a known geographic qualifier is allowed in a comparison.
 const costs=rows.filter(r=>r.property==='P2130'&&!r.qualifier_properties.length&&r.lower_minor===null);
 const takings=rows.filter(r=>r.property==='P2142'&&r.lower_minor===null&&r.qualifier_properties.every(p=>['P276','P1001'].includes(p))&&(!r.qualifier_properties.length||r.market!=='unspecified'));
 const budgets=costs.filter(c=>takings.some(t=>t.currency===c.currency));
 const b=budgets.find(r=>r.claim_id===budgetId)??budgets[0];
 const compatible=takings.filter(r=>r.currency===b?.currency);
 const g=compatible.find(r=>r.claim_id===boxId)??compatible[0];
 const max=b&&g?(BigInt(b.amount_minor)>BigInt(g.amount_minor)?BigInt(b.amount_minor):BigInt(g.amount_minor)):0n;
 const width=(r:Row)=>max?Number(BigInt(r.amount_minor)*10000n/max)/100:0;
 return <section className="panel mb-6">
 <div className="panel-head"><div><h2 className="panel-title">Historical financial records</h2><p className="panel-meta">Wikidata · independently sourced claims, not audited collections</p></div></div>
 {queries.error?<div className="px-5 pb-5"><ErrorBox message={queries.error} retry={queries.refresh}/></div>:queries.loading?<Loading/>:!rows.length?<Empty title="No referenced open financial records" message="The historical import will populate this section when referenced figures exist."/>:<>
 {b&&g&&<div className="px-5 pb-5">
 <h3 className="font-bold mb-3">Production cost vs reported box office</h3>
 <div className="controls mb-4">
 <label className="label-control flex-1 min-w-0">Production cost claim<select className="field w-full" value={b.claim_id} onChange={e=>{setBudgetId(e.target.value);setBoxId('');}}>{budgets.map(r=><option key={r.claim_id} value={r.claim_id}>{amount(r.amount_minor,r.currency)}</option>)}</select></label>
 <label className="label-control flex-1 min-w-0">Box office claim<select className="field w-full" value={g.claim_id} onChange={e=>setBoxId(e.target.value)}>{compatible.map(r=><option key={r.claim_id} value={r.claim_id}>{market(r)} · {amount(r.amount_minor,r.currency)}</option>)}</select></label></div>
 {[b,g].map((r,i)=><div className="mb-4" key={r.claim_id}><div className="flex justify-between gap-3"><span>{label(r)} {i===1?'· '+market(r):''}</span><strong>{amount(r.amount_minor,r.currency)}</strong></div><div className="bar-base mt-2"><div className={'bar-fill '+(i?'gold':'')} style={{width:width(r)+'%',...(!i?{background:'#839ab7'}:{})}}/></div><Evidence r={r}/></div>)}
 <p className="notice">Comparison of two reported amounts in the same currency. Collection period, tax treatment and actual producer/distributor recovery may be unknown. This is not a profit or hit/flop calculation.</p>
 </div>}
 <div className="table-wrap"><table className="data-table"><thead><tr><th>Claim</th><th>Market / context</th><th className="num">Reported amount</th><th>Evidence</th></tr></thead><tbody>
 {rows.map(r=><tr key={r.claim_id}><td>{label(r)}</td><td>{market(r)}<div className="panel-meta">{r.qualifier_properties.length?'Qualified statement — check source details':'No qualifiers recorded'}{r.property==='P2142'?' · period/tax basis not established':''}</div></td><td className="num font-semibold">{amount(r.amount_minor,r.currency)}{r.lower_minor!==null&&r.upper_minor!==null&&<div className="panel-meta">Source bounds: {amount(r.lower_minor,r.currency)} – {amount(r.upper_minor,r.currency)}</div>}</td><td><Evidence r={r}/><div className="panel-meta">Retrieved {timeLabel(r.observed_at)}</div></td></tr>)}
 </tbody></table></div><p className="panel-meta px-5 pb-4 mt-3">Separate claims may disagree or overlap. They are never summed, converted into day-wise data, or mixed with CinemaIP.</p></>}
 </section>;
}
