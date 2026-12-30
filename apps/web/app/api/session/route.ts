import { NextRequest, NextResponse } from 'next/server';
import { adminConfig, COOKIE, equalSecret, fail, sameOrigin, signSession, validSession, boundedText } from '@/lib/server';
export const dynamic='force-dynamic';
export async function GET(req:NextRequest){
  const cfg=adminConfig();
  return NextResponse.json({configured:!!cfg,authenticated:!!cfg&&validSession(req.cookies.get(COOKIE)?.value,cfg.secret)},{headers:{'Cache-Control':'no-store'}});
}
export async function POST(req:NextRequest){
  if(!sameOrigin(req))return fail('Origin not permitted',403);
  const cfg=adminConfig();
  if(!cfg)return fail('Admin access is not configured on the server.',503);
  let password:unknown;
  try{password=JSON.parse(await boundedText(req,4096)).password;}catch{return fail('Invalid login request',400);}
  if(typeof password!=='string'||password.length>1024||!equalSecret(password,cfg.password))return fail('Invalid owner password',401);
  const response=NextResponse.json({authenticated:true});
  response.cookies.set(COOKIE,signSession(cfg.secret),{httpOnly:true,sameSite:'strict',secure:process.env.NODE_ENV==='production'&&!['localhost','127.0.0.1'].includes(req.nextUrl.hostname),path:'/',maxAge:7200});
  return response;
}
export async function DELETE(req:NextRequest){
  if(!sameOrigin(req))return fail('Origin not permitted',403);
  const response=NextResponse.json({authenticated:false});
  response.cookies.delete(COOKIE);
  return response;
}
