import { NextRequest } from 'next/server';
import { adminConfig, boundedText, COOKIE, fail, proxy, sameOrigin, validSession } from '@/lib/server';
export const dynamic='force-dynamic';
export const maxDuration=60;
const routes=['import','discover','import-catalog','import-published','import-profiles','import-commercial','show-overrides','walkup-rules','show-status'];
async function handler(req:NextRequest,ctx:{params:Promise<{path:string[]}>}){
  const cfg=adminConfig(), {path}=await ctx.params;
  if(!cfg)return fail('Admin is not configured.',503);
  if(!validSession(req.cookies.get(COOKIE)?.value,cfg.secret))return fail('Owner sign-in required',401);
  if(path.length!==1||!routes.includes(path[0]))return fail('Unknown admin route',404);
  if(req.method==='GET'&&(path[0].startsWith('import')||path[0]==='discover'))return fail('Method not allowed',405);
  let body:string|undefined;
  if(req.method==='POST'){
    if(!sameOrigin(req))return fail('Origin not permitted',403);
    try{body=await boundedText(req);JSON.parse(body);}catch{return fail('Invalid JSON or request too large',400);}
  }
  if(req.nextUrl.search.length>2048)return fail('Query too long',400);
  return proxy('admin/'+path[0],req.nextUrl.search,req.method,body,cfg.token);
}
export const GET=handler;
export const POST=handler;
