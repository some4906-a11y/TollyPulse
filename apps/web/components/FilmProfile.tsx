'use client';
import {useMemo,useState} from 'react';
import {ExternalLink,Users,Film,Clapperboard} from 'lucide-react';
import {dayLabel,money,params,Report,territoryNames,useApi} from '@/lib/data';
import {Empty,ErrorBox,Loading} from './UI';
type Profile={id:string;description:string|null;synopsis:string|null;cast_names:string[];directors:string[];producers:string[];production_companies:string[];genres:string[];runtime_minutes:number|null;text_license:string;text_language:string;source_url:string;source_name:string};
type Claim={id:string;metric:string;scope:string;scope_code:string;currency_code:string|null;amount_minor:string|null;amount_high_minor:string|null;rights_type:string|null;distributor:string|null;verdict:string|null;is_final:boolean;run_ended_on:string|null;published_on:string|null;quality:string;source_url:string;source_name:string;notes:string|null};
type Gross={id:string;amount_minor:string;currency_code:string;period_kind:string;period_end:string|null;published_on:string|null;quality:string;source_url:string;source_name:string};
const metricNames:Record<string,string>={production_budget:'Production budget',total_budget:'Production + promotion budget',theatrical_rights:'Theatrical rights',break_even_share:'Break-even share target',verdict:'Verdict'};
const human=(s:string)=>s.replaceAll('_',' ').replace(/^./,a=>a.toUpperCase());
function moneyIn(v:string|null|undefined,c:string|null|undefined){if(v==null||!c)return 'Undisclosed';if(c==='INR')return money(v);try{const digits=c==='JPY'?0:['KWD','BHD','OMR'].includes(c)?3:2;const n=BigInt(v),b=10n**BigInt(digits);return c+' '+(n/b).toLocaleString('en-US')+(digits?'.'+(n%b).toString().padStart(digits,'0'):'');}catch{return '—';}}
function Evidence({row}:{row:{source_name:string;source_url:string;quality?:string;published_on?:string|null}}){return <><a className="action inline-flex" href={row.source_url} target="_blank" rel="noreferrer">{row.source_name}<ExternalLink size={12}/></a>{row.quality&&<div className="panel-meta">{human(row.quality)}{row.published_on?' · '+dayLabel(row.published_on):''}</div>}</>}
function scopeLabel(c:Claim){return c.scope==='territory'?territoryNames[c.scope_code]??c.scope_code:human(c.scope)+(c.scope_code?' · '+c.scope_code:'');}
function CreditList({label,values}:{label:string;values:string[]}){if(!values.length)return null;return <div className="mb-4"><div className="panel-meta mb-1">{label}</div><div className="flex flex-wrap gap-2">{values.map(v=><span key={v} className="tag">{v}</span>)}</div></div>}
export default function FilmProfile({slug}:{slug:string}){
 const route='movies/'+encodeURIComponent(slug)+'/';
 const p=useApi<Report<Profile[]>>(route+'profile');
 const [metric,setMetric]=useState(''),[offset,setOffset]=useState(0),[budgetId,setBudgetId]=useState(''),[grossId,setGrossId]=useState('');
 const limit=25;
 const c=useApi<Report<Claim[]>>(route+'commercial?'+params({metric,limit,offset}));
 const budgetsQuery=useApi<Report<Claim[]>>(route+'commercial?'+params({metric:'total_budget',limit:100}));
 const productionQuery=useApi<Report<Claim[]>>(route+'commercial?'+params({metric:'production_budget',limit:100}));
 const verdictsQuery=useApi<Report<Claim[]>>(route+'commercial?'+params({metric:'verdict',limit:100}));
 const g=useApi<Report<Gross[]>>(route+'worldwide-gross-reports');
 const profiles=p.data?.data??[],claims=c.data?.data??[],gross=g.data?.data??[];
 const budgets=useMemo(()=>[...(budgetsQuery.data?.data??[]),...(productionQuery.data?.data??[])].filter(x=>x.amount_minor!==null&&x.amount_high_minor===null),[budgetsQuery.data,productionQuery.data]);
 const budget=budgets.find(x=>x.id===budgetId)??budgets[0];
 const compatible=gross.filter(x=>x.currency_code===budget?.currency_code);
 const actual=compatible.find(x=>x.id===grossId)??compatible[0];
 const b=BigInt(budget?.amount_minor??0),a=BigInt(actual?.amount_minor??0),max=a>b?a:b;
 const width=(n:bigint)=>max?Number(n*10000n/max)/100:0;
 return <>
 <section className="panel mb-6">
  <div className="panel-head"><h2 className="panel-title flex items-center gap-2"><Film size={19}/>Film profile</h2></div>
  {p.error?<div className="px-5 pb-5"><ErrorBox message={p.error}/></div>:p.loading&&!p.data?<Loading/>:!profiles.length?<Empty title="Profile not recorded" message="Description and cast appear when a sourced profile is imported."/>:<div className="px-5 pb-5 grid gap-4">
  {profiles.map(x=><div key={x.id} className="border-b border-line last:border-b-0 pb-4 last:pb-0">
   {x.description&&<p className="font-semibold text-base mb-2">{x.description}</p>}{x.synopsis&&<p className="sub leading-relaxed mb-4">{x.synopsis}</p>}
   <div className="grid sm:grid-cols-2 gap-3"><div><CreditList label="Cast" values={x.cast_names}/><CreditList label="Genres" values={x.genres}/></div><div><CreditList label="Director" values={x.directors}/><CreditList label="Producer" values={x.producers}/><CreditList label="Production company" values={x.production_companies}/>{x.runtime_minutes&&<p className="sub mb-3">Runtime: {x.runtime_minutes} min</p>}</div></div>
   <div className="panel-meta"><Evidence row={x}/> · {human(x.text_license)} · {x.text_language.toUpperCase()}</div>
  </div>)}</div>}
 </section>
 <section className="panel mb-6"><div className="panel-head"><div><h2 className="panel-title">Budget vs worldwide gross</h2><p className="panel-meta">Compare two source-reported claims in the same currency</p></div></div>
 {[budgetsQuery,productionQuery,g].some(x=>x.error)?<div className="px-5 pb-5"><ErrorBox message="Unable to load comparison data"/></div>:!budget||!actual?<Empty title="No comparable budget and gross yet" message="A single-value film budget and worldwide gross to date or lifetime, in the same source currency, are required."/>:<div className="px-5 pb-5">
 <div className="controls mb-5"><label className="label-control flex-1 min-w-0">Budget source<select aria-label="Budget source" value={budget.id} className="field w-full" onChange={e=>{setBudgetId(e.target.value);setGrossId('');}}>{budgets.map(x=><option key={x.id} value={x.id}>{metricNames[x.metric]} · {x.source_name} · {moneyIn(x.amount_minor,x.currency_code)}</option>)}</select></label><label className="label-control flex-1 min-w-0">Gross source<select aria-label="Gross source" value={actual.id} className="field w-full" onChange={e=>setGrossId(e.target.value)}>{compatible.map(x=><option key={x.id} value={x.id}>{x.source_name} · {moneyIn(x.amount_minor,x.currency_code)}</option>)}</select></label></div>
 <div className="mb-4"><div className="flex gap-2 justify-between"><span>{metricNames[budget.metric]}</span><strong>{moneyIn(budget.amount_minor,budget.currency_code)}</strong></div><div className="bar-base mt-2"><div className="bar-fill" style={{width:width(b)+'%',background:'#839ab7'}}/></div><div className="panel-meta mt-1"><Evidence row={budget}/></div></div>
 <div className="mb-4"><div className="flex gap-2 justify-between"><span>Worldwide gross {actual.period_end?'through '+dayLabel(actual.period_end):'(lifetime)'}</span><strong>{moneyIn(actual.amount_minor,actual.currency_code)}</strong></div><div className="bar-base mt-2"><div className="bar-fill gold" style={{width:width(a)+'%'}}/></div><div className="panel-meta mt-1"><Evidence row={actual}/></div></div>
 <p className="notice">Gross receipts compared with a budget do not equal profit or distributor recovery. No hit/flop verdict is inferred from this chart.</p>
 </div>}</section>
 <section className="panel mb-6"><div className="panel-head"><div><h2 className="panel-title">Reported theatrical verdict</h2><p className="panel-meta">Reported classifications; not audience ratings</p></div></div>
 {verdictsQuery.error?<div className="px-5 pb-5"><ErrorBox message={verdictsQuery.error}/></div>:!verdictsQuery.data?.data.length?<Empty title="Verdict not established" message="No source-attributed theatrical verdict is recorded. A verdict is not automatically computed."/>:<div className="px-5 pb-5 grid gap-3">{verdictsQuery.data.data.map(x=><div key={x.id} className="flex justify-between gap-4 items-center"><div><strong>{human(x.verdict??'pending')}{x.is_final?' · Final':''}</strong><div className="sub text-xs">{scopeLabel(x)}{x.run_ended_on?' · Run ended '+dayLabel(x.run_ended_on):''}{x.notes?' · '+x.notes:''}</div></div><Evidence row={x}/></div>)}</div>}
 </section>
 <section className="panel mb-6"><div className="panel-head"><div><h2 className="panel-title">Theatrical business &amp; rights</h2><p className="panel-meta">Separate source assertions; do not sum overlapping territorial values</p></div><select aria-label="Commercial metric" className="field" value={metric} onChange={e=>{setMetric(e.target.value);setOffset(0);}}><option value="">All commercial reports</option>{Object.entries(metricNames).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></div>
 {c.error?<div className="px-5 pb-5"><ErrorBox message={c.error}/></div>:c.loading&&!c.data?<Loading/>:!claims.length?<Empty title="No sourced commercial figures" message="Budget, distribution rights and verdicts are shown only when documented."/>:<div className="table-wrap"><table className="data-table"><thead><tr><th>Metric</th><th>Market</th><th>Distributor / terms</th><th className="num">Amount or verdict</th><th>Source</th></tr></thead><tbody>{claims.map(x=><tr key={x.id}><td>{metricNames[x.metric]}</td><td>{scopeLabel(x)}</td><td>{x.distributor??'—'}{x.rights_type&&<div className="panel-meta">{human(x.rights_type)}</div>}</td><td className="num font-semibold">{x.verdict?human(x.verdict):moneyIn(x.amount_minor,x.currency_code)}{x.amount_high_minor&&' – '+moneyIn(x.amount_high_minor,x.currency_code)}</td><td><Evidence row={x}/>{x.notes&&<div className="panel-meta whitespace-normal max-w-xs">{x.notes}</div>}</td></tr>)}</tbody></table></div>}
 <div className="controls justify-end p-4"><button className="btn" disabled={offset===0||c.loading} onClick={()=>setOffset(Math.max(0,offset-limit))}>Previous</button><button className="btn" disabled={claims.length<limit||c.loading} onClick={()=>setOffset(offset+limit)}>Next</button></div>
 </section>
 </>;
}
