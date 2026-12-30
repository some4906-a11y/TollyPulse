'use client';
import {useState} from 'react';
import Link from 'next/link';
import {ChevronLeft,ChevronRight,ExternalLink} from 'lucide-react';
import {dayLabel,languages,params,PublishedRow,Report,reportedAmount,territoryNames,useApi} from '@/lib/data';
import {Empty,ErrorBox,Loading} from '@/components/UI';
const scopes={worldwide:'Worldwide',india:'India',overseas:'Overseas',country:'Country',state:'Indian state',territory:'Trade territory'};
const periods={daily:'Daily',period:'Date range',cumulative:'Cumulative',lifetime:'Lifetime',unspecified:'Unknown period'};
const metrics={gross:'Gross',net:'Net',distributor_share:'Distributor share'};
function scopeLabel(r:PublishedRow){return r.scope==='territory'?(territoryNames[r.scope_code]??r.scope_code):r.scope_code?((scopes as Record<string,string>)[r.scope]??r.scope)+' · '+r.scope_code:(scopes as Record<string,string>)[r.scope]??r.scope;}
export default function PublishedCollections({movieSlug}:{movieSlug?:string}){
 const [scope,setScope]=useState(''),[territory,setTerritory]=useState(''),[metric,setMetric]=useState(''),[period,setPeriod]=useState(''),[search,setSearch]=useState(''),[year,setYear]=useState(''),[offset,setOffset]=useState(0);
 const limit=25;
 const r=useApi<Report<PublishedRow[]>>('reported-collections?'+params({movie_slug:movieSlug,scope,scope_code:scope==='territory'?territory:'',metric,period_kind:period,search,year,limit,offset}));
 const items=r.data?.data??[];
 return <section className="panel mb-6">
 <div className="panel-head"><div><h2 className="panel-title">{movieSlug?'Worldwide & territory collections':'Historical collection reports'}</h2><p className="panel-meta">Source-reported claims and trade estimates · separate from tracked show revenue</p></div></div>
 <div className="controls px-5 pb-4">
 {!movieSlug&&<><label className="label-control">Movie<input className="field" placeholder="Film title" maxLength={100} value={search} onChange={e=>{setSearch(e.target.value);setOffset(0);}}/></label><label className="label-control">Release year<input className="field w-28" type="number" min={1900} max={2200} placeholder="All" value={year} onChange={e=>{setYear(e.target.value);setOffset(0);}}/></label></>}
 <label className="label-control">Market<select className="field" value={scope} onChange={e=>{setScope(e.target.value);setTerritory('');setOffset(0);}}><option value="">All markets</option>{Object.entries(scopes).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 {scope==='territory'&&<label className="label-control">Territory<select className="field" value={territory} onChange={e=>{setTerritory(e.target.value);setOffset(0);}}><option value="">All territories</option>{Object.entries(territoryNames).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label>}
 <label className="label-control">Metric<select className="field" value={metric} onChange={e=>{setMetric(e.target.value);setOffset(0);}}><option value="">All metrics</option>{Object.entries(metrics).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 <label className="label-control">Period<select className="field" value={period} onChange={e=>{setPeriod(e.target.value);setOffset(0);}}><option value="">All periods</option>{Object.entries(periods).map(([k,v])=><option key={k} value={k}>{v}</option>)}</select></label>
 </div>
 <div className="mx-5 mb-4 notice">Reports can overlap or disagree, so they are never added together. Unknown collections remain unreported. Amounts retain the reported currency.</div>
 {r.error?<div className="p-5"><ErrorBox message={r.error} retry={r.refresh}/></div>:r.loading&&!r.data?<Loading/>:!items.length?<Empty title="No sourced figures for this selection" message="Historical collections appear when a permitted, referenced report is imported. Missing does not mean zero."/>:<div className="table-wrap"><table className="data-table"><thead><tr>{!movieSlug&&<th>Film</th>}<th>Market / language</th><th>Period</th><th>Metric</th><th className="num">Amount</th><th>Evidence</th></tr></thead><tbody>{items.map(x=><tr key={x.id}>{!movieSlug&&<td><Link className="action" href={'/movies/'+x.movie_slug}>{x.movie_title}</Link><div className="panel-meta">{x.release_year??'Year unknown'}</div></td>}<td>{scopeLabel(x)}<div className="panel-meta">{x.language_code?languages[x.language_code]??x.language_code:'Language not separately specified'}</div></td><td>{(periods as Record<string,string>)[x.period_kind]}<div className="panel-meta">{x.period_start?dayLabel(x.period_start):''}{x.period_end?' → '+dayLabel(x.period_end):''}</div></td><td>{(metrics as Record<string,string>)[x.metric]}</td><td className="num font-semibold">{reportedAmount(x)}</td><td><a className="action" href={x.source_url} target="_blank" rel="noreferrer">{x.source_name}<ExternalLink size={13}/></a><div className="panel-meta">{x.quality.replaceAll('_',' ')} · {x.published_on?dayLabel(x.published_on):'Undated source'}</div>{x.notes&&<div className="panel-meta whitespace-normal max-w-xs">{x.notes}</div>}</td></tr>)}</tbody></table></div>}
 <div className="controls justify-end p-4"><button className="btn" disabled={!offset||r.loading} onClick={()=>setOffset(Math.max(0,offset-limit))}><ChevronLeft size={15}/>Previous</button><span className="sub">Page {offset/limit+1}</span><button className="btn" disabled={items.length<limit||r.loading} onClick={()=>setOffset(offset+limit)}>Next<ChevronRight size={15}/></button></div>
 </section>;
}
