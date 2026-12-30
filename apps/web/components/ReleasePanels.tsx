'use client';
import Link from 'next/link';
import {ArrowUpRight} from 'lucide-react';
import {Movie,Report,params,releaseLabel,useApi,trackingLabels,TrackingStatus} from '@/lib/data';
import {Empty,ErrorBox,Loading,MovieMark} from './UI';
function ReleasePanel({title,status}:{title:string;status:TrackingStatus}){
 const r=useApi<Report<Movie[]>>('movies?'+params({tracking_status:status,limit:6}),30000);
 const rows=r.data?.data??[];
 return <section className="panel"><div className="panel-head"><h2 className="panel-title">{title}</h2><Link href={'/movies?tracking_status='+status} className="action">Archive <ArrowUpRight size={15}/></Link></div>
 {r.error?<div className="px-4 pb-4"><ErrorBox message={r.error}/></div>:r.loading&&!r.data?<Loading/>:!rows.length?<Empty title={'No '+title.toLowerCase()+' records yet'} message="Appears as verified source data is collected."/>:<div className="grid gap-2 px-4 pb-4">{rows.map(m=><Link key={m.id} href={'/movies/'+m.slug} className="flex gap-3 items-center py-3 border-b border-line last:border-b-0"><MovieMark/><div className="min-w-0 flex-1"><div className="font-semibold break-words">{m.title}</div><div className="panel-meta">{releaseLabel(m)}</div></div><span className="tag">{m.final_verdict?m.final_verdict.replaceAll('_',' '):trackingLabels[m.tracking_status]}</span></Link>)}</div>}</section>;
}
export default function ReleasePanels(){return <div className="grid grid-cols-1 xl:grid-cols-3 gap-5 mt-6"><ReleasePanel title="Currently tracked" status="tracking"/><ReleasePanel title="Upcoming releases" status="upcoming"/><ReleasePanel title="Completed archive" status="archived"/></div>}
