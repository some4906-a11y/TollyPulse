'use client';
import {useEffect,useState} from 'react';
import {addDays,istToday,BoardRow,languages,states,params,Report,useApi} from '@/lib/data';
import {ErrorBox,Header,Leaderboard,Loading,Status} from '@/components/UI';
export default function AdvancePage(){
 const [from,setFrom]=useState(''),[to,setTo]=useState(''),[language,setLanguage]=useState(''),[state,setState]=useState('');
 useEffect(()=>{const today=istToday();setFrom(today);setTo(addDays(today,6));},[]);
 const valid=!!from&&!!to&&from<=to&&to<=addDays(from,30);
 const {data,error,loading,refresh}=useApi<Report<BoardRow[]>>(valid?'leaderboards/advance?'+params({date_from:from,date_to:to,language,state,limit:100}):null,20000);
 return <><Header title="Advance bookings" desc="Estimated or reported ticket sales for shows that have not started."><Status asOf={data?.as_of} loading={loading} refresh={refresh}/></Header>
 <div className="panel p-4 mb-5 controls"><label className="label-control">From<input type="date" className="field" value={from} onChange={e=>setFrom(e.target.value)}/></label><label className="label-control">To<input type="date" className="field" value={to} onChange={e=>setTo(e.target.value)}/></label><label className="label-control">Language<select className="field" value={language} onChange={e=>setLanguage(e.target.value)}><option value="">All languages</option>{Object.entries(languages).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label><label className="label-control">State<select className="field" value={state} onChange={e=>setState(e.target.value)}><option value="">All states</option>{Object.entries(states).map(([k,v])=><option value={k} key={k}>{v}</option>)}</select></label></div>
 {from&&to&&!valid&&<div className="notice">Choose an ordered date range of at most 31 days.</div>}{error&&<div className="mb-5"><ErrorBox message={error} retry={refresh}/></div>}
 {valid&&(loading&&!data?<div className="panel"><Loading/></div>:<Leaderboard title="Advance booking leaderboard" subtitle="Started shows, walk-up estimates and overrides are excluded." rows={data?.data??[]}/>)}
 </>;
}
