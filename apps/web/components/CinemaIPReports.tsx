import Link from 'next/link';
import {cinemaipPresentation,dayLabel,number,pct,rupees,updateLabel,type SourceBoard,type SourceMovie,type SourcePeriod} from '@/lib/cinemaip';

function Credit(){
  return <p className="panel-meta"><a href="https://cinemaip.ai/data-api" target="_blank" rel="noreferrer" className="action">Data: CinemaIP ↗</a> · Provider estimates. Coverage is not a complete census of theatres.</p>;
}
export async function CinemaIPBoard(){
  const report=await cinemaipPresentation<SourceBoard>('board');
  return <section className="panel mb-6">
    <div className="panel-head"><div><h2 className="panel-title">Reported India box office</h2><p className="panel-meta">{report?.day?dayLabel(report.day)+' · Matched Telugu-origin films':'Awaiting first matched source reports'}{report?.updated_at?' · Last sync '+updateLabel(report.updated_at):''}</p><Credit/></div></div>
    {report?.data?.length?<div className="table-wrap"><table className="data-table"><thead><tr><th>Movie</th><th className="num">Gross</th><th className="num">Net</th><th className="num">Tickets</th><th className="num">Occupancy</th><th className="num">Shows</th></tr></thead><tbody>{report.data.map(r=><tr key={r.slug}><td><Link className="font-semibold action" href={'/movies/'+r.slug}>{r.title}</Link></td><td className="num font-bold">{rupees(r.gross_paise)}</td><td className="num">{rupees(r.net_paise)}</td><td className="num">{number(r.tickets_sold)}</td><td className="num">{pct(r.occupancy_pct)}</td><td className="num">{number(r.shows)}</td></tr>)}</tbody></table></div>:<div className="px-5 pb-5 panel-meta">Daily imports use the available top chart and a limited recent Telugu catalogue page. No source values are estimated by TollyPulse.</div>}
  </section>;
}
function PeriodTable({title,rows}:{title:string;rows:SourcePeriod[]}){
  if(!rows.length)return null;
  return <details className="border-t border-line px-5 py-4"><summary className="cursor-pointer font-semibold">{title}</summary>
    <div className="table-wrap mt-3"><table className="data-table"><thead><tr><th>Period</th><th>Reported days</th><th className="num">Gross</th><th className="num">Net</th><th className="num">Tickets</th><th className="num">Occupancy</th></tr></thead><tbody>{rows.map(r=><tr key={r.label}><td>{r.label}<div className="panel-meta">{dayLabel(r.from)} – {dayLabel(r.to)}</div></td><td>{r.days}</td><td className="num">{rupees(r.gross_paise)}<div className="panel-meta">{r.gross_paise_days}/{r.days} days</div></td><td className="num">{rupees(r.net_paise)}<div className="panel-meta">{r.net_paise_days}/{r.days} days</div></td><td className="num">{number(r.tickets_sold)}</td><td className="num">{pct(r.occupancy_pct)}</td></tr>)}</tbody></table></div>
  </details>;
}
export async function CinemaIPMovie({slug}:{slug:string}){
  const report=await cinemaipPresentation<SourceMovie>('movie',slug);
  if(!report?.daily?.length||!report.total)return null;
  const t=report.total;
  return <section className="panel mb-6">
    <div className="panel-head"><div><h2 className="panel-title">Reported India collections</h2><p className="panel-meta">{dayLabel(report.first_day)} – {dayLabel(report.last_day)} · Latest retained daily revisions</p><Credit/></div></div>
    <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 px-5 pb-4">
      {[["Covered gross",rupees(t.gross_paise),t.gross_paise_days+'/'+t.days+' reported days'],["Covered net",rupees(t.net_paise),t.net_paise_days+'/'+t.days+' reported days'],["Tickets",number(t.tickets_sold),t.tickets_sold_days+'/'+t.days+' reported days'],["Occupancy",pct(t.occupancy_pct),'Weighted over '+t.occupancy_days+' days']].map(([label,value,foot])=><div key={label} className="p-3 border border-line rounded-lg"><p className="panel-meta">{label}</p><p className="text-xl font-bold my-1">{value}</p><p className="panel-meta">{foot}</p></div>)}
    </div>
    <p className="px-5 pb-3 panel-meta">Totals are only for captured dates, not full theatrical lifetime. Net may have partial provider coverage. Day numbering uses {report.release_confirmed?'the registered India release date':'the provider release date (unconfirmed)'}.</p>
    <div className="table-wrap"><table className="data-table"><thead><tr><th>Date</th><th>Day</th><th className="num">Gross</th><th className="num">Net</th><th className="num">Tickets</th><th className="num">Seats</th><th className="num">Occupancy</th><th className="num">Shows</th></tr></thead>
    <tbody>{report.daily.map(r=><tr key={r.business_date}><td>{dayLabel(r.business_date)}</td><td>{r.day_number??'Preview'}</td><td className="num font-semibold">{rupees(r.gross_paise)}</td><td className="num">{rupees(r.net_paise)}{r.net_coverage_pct!=null&&r.net_coverage_pct<100&&<div className="panel-meta">{pct(r.net_coverage_pct)} coverage</div>}</td><td className="num">{number(r.tickets_sold)}</td><td className="num">{number(r.seats)}</td><td className="num">{pct(r.occupancy_pct)}</td><td className="num">{number(r.shows)}</td></tr>)}</tbody></table></div>
    <PeriodTable title="Week-wise reported collections" rows={report.weekly}/><PeriodTable title="Month-wise reported collections" rows={report.monthly}/>
  </section>;
}
