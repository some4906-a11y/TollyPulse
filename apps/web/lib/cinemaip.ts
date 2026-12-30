import 'server-only';

export type SourceDaily = {
  business_date:string; day_number:number|null; gross_paise:string|null; net_paise:string|null;
  shows:number|null; theatres:number|null; tickets_sold:number|null; seats:number|null;
  occupancy_pct:number|null; net_coverage_pct:number|null; source_as_of:string; observed_at:string;
};
export type SourceAggregate = {
  days:number; gross_paise:string|null; net_paise:string|null; shows:number|null;
  tickets_sold:number|null; occupancy_pct:number|null; occupancy_days:number;
  gross_paise_days:number; net_paise_days:number; shows_days:number; tickets_sold_days:number;
};
export type SourcePeriod=SourceAggregate&{label:string;from:string;to:string};
export type SourceBoard={day:string|null;source_as_of?:string;updated_at:string|null;data:{
  slug:string;title:string;gross_paise:string|null;net_paise:string|null;tickets_sold:number|null;occupancy_pct:number|null;shows:number|null;
}[]};
export type SourceMovie={daily:SourceDaily[];weekly:SourcePeriod[];monthly:SourcePeriod[];
  total:SourceAggregate|null;first_day?:string;last_day?:string;source_as_of?:string;updated_at?:string;
  release_date?:string;release_confirmed?:boolean};

export async function cinemaipPresentation<T>(path:'board'|'movie',slug?:string):Promise<T|null>{
  const base=process.env.API_BASE_URL,token=process.env.ADMIN_TOKEN;
  if(!base||!token||token.length<32)return null;
  if(path==='movie'&&(!slug||! /^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(slug)))return null;
  try{
    const url=new URL('/internal/cinemaip/'+path+(slug?'/'+encodeURIComponent(slug):''),base);
    if(!['https:','http:'].includes(url.protocol))return null;
    const r=await fetch(url,{headers:{Accept:'application/json','X-Admin-Token':token},
      cache:'no-store',redirect:'error',signal:AbortSignal.timeout(20000)});
    if(!r.ok)return null;
    return await r.json() as T;
  }catch{return null;}
}
export function rupees(v:string|null|undefined){
  if(v==null)return '—';
  try{
    const n=BigInt(v);
    if(n>=1000000000n){
      const rounded=(n+5000000n)/10000000n;
      return '₹'+(rounded/100n).toLocaleString('en-IN')+'.'+(rounded%100n).toString().padStart(2,'0')+' Cr';
    }
    if(n>=10000000n){
      const rounded=(n+50000n)/100000n;
      return '₹'+(rounded/100n).toLocaleString('en-IN')+'.'+(rounded%100n).toString().padStart(2,'0')+' L';
    }
    return '₹'+(n/100n).toLocaleString('en-IN')+'.'+(n%100n).toString().padStart(2,'0');
  }catch{return '—';}
}
export const number=(value:number|null|undefined)=>value==null?'—':value.toLocaleString('en-IN');
export const pct=(value:number|null|undefined)=>value==null?'—':value.toFixed(2)+'%';
export function dayLabel(v:string|undefined|null){return v?new Date(v+'T00:00:00Z').toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'}):'—';}
export function updateLabel(v:string|undefined|null){return v?new Date(v).toLocaleString('en-IN',{timeZone:'Asia/Kolkata',day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'})+' IST':'—';}
