'use client';
import { useEffect,useState,type ReactNode } from 'react';
import { Activity, CalendarDays, CircleGauge, IndianRupee, Ticket, ArrowUpRight } from 'lucide-react';
import Link from 'next/link';
import ReleasePanels from '@/components/ReleasePanels';
import {count,Dashboard,istToday,money,params,pct,Report,useApi} from '@/lib/data';
import {Empty,ErrorBox,GrossBars,Leaderboard,Loading,Metric,Status} from '@/components/UI';
export default function DashboardPage({children}:{children:ReactNode}){
  const [day,setDay]=useState('');
  useEffect(()=>setDay(istToday()),[]);
  const {data,error,loading,refresh}=useApi<Report<Dashboard>>(day?'dashboard?'+params({day,limit:20}):null,day===istToday()?20000:0);
  const total=data?.data.day_totals;
  return <>
    <div className="topline"><div className="kicker"><Activity size={16}/>India theatrical intelligence</div><Status asOf={data?.as_of} loading={loading} refresh={refresh}/></div>
    <div className="hero mb-6"><div><h1 className="heading">Box office overview</h1><p className="sub">Track Telugu-origin movies across languages, cities and territories, with observed collections and advance bookings.</p></div><label className="label-control">Business date<div className="controls"><CalendarDays size={18} color="#b4c4d4"/><input className="field" type="date" value={day} onChange={e=>e.target.value&&setDay(e.target.value)}/></div></label></div>
    {children}
    {error&&<div className="mb-4"><ErrorBox message={error} retry={refresh}/></div>}
    <div className="grid grid-cols-2 xl:grid-cols-4 gap-3 mb-6">
      <Metric label="India gross" value={money(total?.gross_paise)} foot={total?count(total.gross_known_shows)+' shows with known gross':'Awaiting data'} icon={IndianRupee} accent/>
      <Metric label="India net" value={money(total?.net_paise)} foot={total?count(total.net_known_shows)+' shows with known net':'After reported or applicable GST'} icon={IndianRupee}/>
      <Metric label="Observed occupancy" value={pct(total?.occupancy_pct)} foot={total?count(total.booked_seats)+' confirmed bookings':'Seat inventory not yet observed'} icon={CircleGauge}/>
      <Metric label="Tracked shows" value={count(total?.tracked_shows)} foot={total?count(total.scheduled_shows)+' registered shows • '+count(total.tracked_cities)+' tracked cities':'Registered markets only'} icon={Ticket}/>
    </div>
    {loading&&!data?<section className="panel"><Loading/></section>:<>
      {total&&total.scheduled_shows>0&&total.gross_known_shows<total.scheduled_shows&&<div className="notice mb-5">Gross is partial: {total.gross_known_shows} of {total.scheduled_shows} scheduled shows have complete known or estimated gross. Missing figures are not treated as zero.</div>}
      <div className="grid grid-cols-1 2xl:grid-cols-[1.65fr_1fr] gap-5 mb-5">
        <Leaderboard title="Daily collection leaderboard" subtitle="All language versions · Selected business date" rows={data?.data.daily??[]} href="/movies"/>
        <section className="panel"><div className="panel-head"><div><h2 className="panel-title">Gross by movie</h2><p className="panel-meta">Top five movies with known gross</p></div></div><GrossBars rows={data?.data.daily??[]}/><div className="border-t border-line mx-5 pt-4 pb-5"><p className="sub text-xs">Figures from registered shows only. Estimated prices and operator corrections are included when applicable.</p></div></section>
      </div>
      <div className="grid grid-cols-1 2xl:grid-cols-2 gap-5">
        <Leaderboard title="Advance bookings" subtitle={data?.advance_date_from&&data?.advance_date_to?data.advance_date_from+' – '+data.advance_date_to+' · Future shows only':'Next seven days · Future shows only'} rows={data?.data.advance??[]} href="/advance"/>
        <Leaderboard title="Occupancy leaderboard" subtitle="Confirmed booked seats / known inventory" rows={data?.data.occupancy??[]} metric="occupancy"/>
      </div>
    </>}
    <ReleasePanels/>
    <div className="panel px-5 py-4 mt-6 flex justify-between items-center gap-3 flex-wrap"><div><h2 className="panel-title">Market coverage</h2><p className="sub text-xs">AP &amp; Telangana core markets and configured rest-of-India cities.</p></div><Link href="/coverage" className="action">View registered markets <ArrowUpRight size={15}/></Link></div>
  </>;
}
