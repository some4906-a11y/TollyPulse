'use client';
import { useEffect, useState } from 'react';

export type Aggregate={
  scheduled_shows:number; tracked_shows:number; untracked_shows:number; scheduled_cities:number; tracked_cities:number;
  booking_observed_shows:number;availability_only_shows:number;occupancy_inventory_seats:number|null;
  total_seats:number|null;booked_seats:number|null;available_seats:number|null;blocked_seats:number|null;unknown_seats:number|null;
  occupancy_pct:number|null;sellable_occupancy_pct:number|null;gross_paise:string|null;net_paise:string|null;
  raw_gross_paise:string|null;raw_net_paise:string|null;gross_known_shows:number;net_known_shows:number;
  gross_estimated_shows:number;gross_source_reported_shows:number;overridden_shows:number;walkup_estimated_shows:number;
  oldest_observation_at:string|null;latest_observation_at:string|null;
};
export type BoardRow=Aggregate&{movie_id:string;movie_slug:string;movie_title:string};
export type Daily=Aggregate&{business_date:string;day_number:number|null;is_pre_release_day:boolean};
export type Breakdown=Aggregate&{key:string;label:string};
export type TrackingStatus="tracking"|"upcoming"|"announced"|"awaiting_verdict"|"archived"|"catalogued";
export const trackingLabels:Record<TrackingStatus,string>={tracking:"Tracking",upcoming:"Upcoming",announced:"Announced",awaiting_verdict:"Awaiting final verdict",archived:"Archived",catalogued:"Catalogued"};
export type Movie={tracking_status:TrackingStatus;first_show_date:string|null;last_show_date:string|null;archived_on:string|null;final_verdict:string|null;verdict_source_url:string|null;release_hint_date:string|null;id:string;slug:string;title:string;india_release_date:string|null;release_year:number|null;catalog_source_url:string|null;original_language_code:string;versions?:{language_code:string;title:string;india_release_date:string|null}[]};
export type Report<T>={data:T;as_of:string;date_from?:string;date_to?:string;day?:string;advance_date_from?:string;advance_date_to?:string};
export type Dashboard={daily:BoardRow[];advance:BoardRow[];occupancy:BoardRow[];day_totals:Aggregate};
export type City={id:string;name:string;state_code:string;state_name:string;coverage_tier:number;tracking_enabled:boolean;active_venues:number;active_single_screen_venues:number;registered_screens:number};
export type Show={show_id:string;venue_id:string;venue_name:string;city_name:string;state_code:string;territory_code:string;language_code:string;starts_at:string;business_date:string;show_kind:string;format:string;gross_paise:string|null;net_paise:string|null;gross_method:string;booked_seats:number|null;total_seats:number|null};
export type Tier={tier_key:string;tier_name:string;total_seats:number;booked_seats:number|null;available_seats:number;blocked_seats:number;unknown_seats:number;quoted_price_paise:string|null;gst_bps:number|null};
export type Snapshot={show_id:string;snapshot_id:string|null;observed_at:string|null;status:string;observation_kind:"confirmed_sales"|"availability_only"|null;evidence_url:string|null;tiers:Tier[]};
export const languages:Record<string,string>={te:'Telugu',hi:'Hindi',ta:'Tamil',kn:'Kannada',ml:'Malayalam',en:'English'};
export const states:Record<string,string>={AP:'Andhra Pradesh',TG:'Telangana',KA:'Karnataka',TN:'Tamil Nadu',MH:'Maharashtra',DL:'Delhi',HR:'Haryana',UP:'Uttar Pradesh',WB:'West Bengal',GJ:'Gujarat',KL:'Kerala',OD:'Odisha'};
export function istToday(){const parts=new Intl.DateTimeFormat('en-CA',{timeZone:'Asia/Kolkata',year:'numeric',month:'2-digit',day:'2-digit'}).formatToParts(new Date());const get=(key:string)=>parts.find(p=>p.type===key)?.value;return get('year')+'-'+get('month')+'-'+get('day');}
export function addDays(day:string,n:number){const d=new Date(day+'T00:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
export function dayLabel(date:string){return new Date(date+'T00:00:00Z').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'});}
export function timeLabel(date:string|null|undefined){return date?new Date(date).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit',hour12:true})+' IST':'—';}
export function money(value:string|null|undefined,compact=true){
  if(value==null)return '—';
  try{
    const p=BigInt(value), sign=p<0n?'-':'', n=p<0n?-p:p;
    const fmt=(base:bigint,suffix:string)=>{const scaled=(n*100n+base/2n)/base;return sign+'₹'+(scaled/100n).toLocaleString('en-IN')+'.'+(scaled%100n).toString().padStart(2,'0')+suffix;};
    if(compact&&n>=1_000_000_000n)return fmt(1_000_000_000n,' Cr');
    if(compact&&n>=10_000_000n)return fmt(10_000_000n,' L');
    return sign+'₹'+(n/100n).toLocaleString('en-IN')+(n%100n?'.'+(n%100n).toString().padStart(2,'0'):'');
  }catch{return '—';}
}
export function count(v:number|null|undefined){return v==null?'—':v.toLocaleString('en-IN');}
export function pct(v:number|null|undefined){return v==null?'—':v.toFixed(1)+'%';}
export function params(values:Record<string,string|number|undefined|null>){const q=new URLSearchParams();for(const [k,v] of Object.entries(values))if(v!=null&&v!=='')q.set(k,String(v));return q.toString();}
export function errorText(x:unknown):string{if(typeof x==='string')return x;if(Array.isArray(x))return x.map(e=>e?.msg||'Invalid field').join('; ');return 'Request failed. Try again.';}
export async function requestJSON<T>(url:string,init?:RequestInit):Promise<T>{
  const r=await fetch(url,{cache:'no-store',...init}); const body=await r.json().catch(()=>({detail:'Unexpected response'}));
  if(!r.ok)throw new Error(errorText(body.detail));return body as T;
}
export function useApi<T>(path:string|null,poll=0){
  const [state,setState]=useState<{key:string|null,data:T|null,error:string|null,loading:boolean}>({key:null,data:null,error:null,loading:true});
  const [revision,setRevision]=useState(0);
  useEffect(()=>{
    if(!path)return;
    let active=true,running=false;const ctrl=new AbortController();
    setState(s=>s.key===path?{...s,loading:true,error:null}:{key:path,data:null,error:null,loading:true});
    const load=async()=>{if(running)return;running=true;try{const data=await requestJSON<T>('/api/public/'+path,{signal:ctrl.signal});if(active)setState({key:path,data,error:null,loading:false});}
      catch(e){if(active)setState(s=>({key:path,data:s.key===path?s.data:null,error:e instanceof Error?e.message:'Connection failed',loading:false}));}finally{running=false;}};
    void load();const timer=poll?setInterval(load,poll):undefined;
    return()=>{active=false;ctrl.abort();if(timer)clearInterval(timer);};
  },[path,poll,revision]);
  return {...(state.key===path?state:{key:path,data:null,error:null,loading:!!path}),refresh:()=>setRevision(x=>x+1)};
}

export type PublishedRow={id:string;movie_slug:string;movie_title:string;release_year:number|null;scope:string;scope_code:string;language_code:string|null;metric:string;currency_code:string;amount_minor:string;period_kind:string;period_start:string|null;period_end:string|null;published_on:string|null;quality:string;source_url:string;source_name:string;notes:string|null;ingested_at:string};
export function releaseLabel(m:Movie){return m.india_release_date?'India release · '+dayLabel(m.india_release_date):m.release_hint_date?'Catalogue date (unconfirmed) · '+dayLabel(m.release_hint_date):m.release_year?'Release year · '+m.release_year:'Release date not recorded';}
export const territoryNames:Record<string,string>={NIZAM:'Nizam',CEDED:'Ceded',ANDHRA:'Andhra (aggregate)',UTTARANDHRA:'Uttarandhra',EAST_GODAVARI:'East Godavari',WEST_GODAVARI:'West Godavari',KRISHNA:'Krishna',GUNTUR:'Guntur',NELLORE:'Nellore',AP_TG:'AP & Telangana',ROI:'Rest of India',OVERSEAS:'Overseas'};
export function reportedAmount(r:PublishedRow){
 if(r.currency_code==='INR')return money(r.amount_minor);
 try{const digits=r.currency_code==='JPY'?0:['KWD','BHD','OMR'].includes(r.currency_code)?3:2;const n=BigInt(r.amount_minor),base=10n**BigInt(digits);return r.currency_code+' '+(n/base).toLocaleString('en-US')+(digits?'.'+(n%base).toString().padStart(digits,'0'):'');}catch{return '—';}
}
