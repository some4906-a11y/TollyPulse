import 'server-only';
import { NextResponse } from 'next/server';
import { createHash, createHmac, randomBytes, timingSafeEqual } from 'node:crypto';

export function equalSecret(a:string,b:string){
  return timingSafeEqual(createHash('sha256').update(a).digest(),createHash('sha256').update(b).digest());
}
export function adminConfig(){
  const password=process.env.ADMIN_ACCESS_PASSWORD||'', secret=process.env.ADMIN_SESSION_SECRET||'', token=process.env.ADMIN_TOKEN||'';
  return password.length>=16&&secret.length>=32&&token.length>=32 ? {password,secret,token}:null;
}
export const COOKIE='tbo_owner_session';
export function signSession(secret:string){
  const payload=`${Math.floor(Date.now()/1000)+7200}.${randomBytes(18).toString("hex")}`;
  return payload+'.'+createHmac('sha256',secret).update(payload).digest('hex');
}
export function validSession(value:string|undefined,secret:string){
  if(!value)return false;
  const [exp,nonce,mac,...rest]=value.split('.');
  if(rest.length||!exp||!nonce||!mac||!/^\d+$/.test(exp)||Number(exp)<=Date.now()/1000||!/^[a-f0-9]{36}$/.test(nonce))return false;
  return equalSecret(mac,createHmac('sha256',secret).update(exp+'.'+nonce).digest('hex'));
}
export function sameOrigin(req:Request){
  const origin=req.headers.get('origin');
  if(!origin)return false;
  try{
    const configured=process.env.PUBLIC_SITE_URL;
    return new URL(origin).origin===(configured?new URL(configured).origin:new URL(req.url).origin);
  }catch{return false;}
}
export function fail(detail:string,status:number){return NextResponse.json({detail},{status,headers:{'Cache-Control':'no-store'}});}
export async function proxy(path:string,search:string,method='GET',body?:string,token?:string){
  const base=process.env.API_BASE_URL;
  if(!base)return fail('API_BASE_URL is not configured on the frontend server.',503);
  try{
    const url=new URL('/v1/'+path,base);
    if(!['http:','https:'].includes(url.protocol))return fail('Invalid API configuration.',503);
    url.search=search;
    const response=await fetch(url,{method,body,headers:{Accept:'application/json',...(body?{'Content-Type':'application/json'}:{}),...(token?{'X-Admin-Token':token}:{})},cache:'no-store',signal:AbortSignal.timeout(40000)});
    const text=await response.text();
    if(!response.headers.get('content-type')?.includes('application/json'))return fail('API is starting or temporarily unavailable. Try again shortly.',503);
    return new NextResponse(text,{status:response.status,headers:{'Content-Type':'application/json','Cache-Control':'no-store'}});
  }catch{return fail('Unable to reach the API. Check the server configuration or retry after the backend starts.',503);}
}
export async function boundedText(req:Request,max=1_500_000){
  if(Number(req.headers.get('content-length')||0)>max)throw new Error('Import is too large');
  const reader=req.body?.getReader();
  if(!reader)throw new Error('Missing request body');
  const decoder=new TextDecoder(); let text='',bytes=0;
  for(;;){const {done,value}=await reader.read();if(done)break;
    bytes+=value.byteLength;if(bytes>max){await reader.cancel();throw new Error('Import is too large');}
    text+=decoder.decode(value,{stream:true});
  }
  return text+decoder.decode();
}
