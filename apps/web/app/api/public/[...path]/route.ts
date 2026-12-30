import { NextRequest } from 'next/server';
import { fail, proxy } from '@/lib/server';
export const dynamic='force-dynamic';
export const maxDuration=60;
export async function GET(req:NextRequest,ctx:{params:Promise<{path:string[]}>}){
  const {path}=await ctx.params;
  const joined=path.join('/');
  const allowed=/^(dashboard|coverage|reported-collections|movies|leaderboards\/(daily|advance)|movies\/[a-z0-9]+(?:-[a-z0-9]+)*(?:\/(daily|totals|advance|breakdown|shows|profile|commercial|worldwide-gross-reports|historical-finance|periods|lifetime|reported-periods))?|shows\/[0-9]+\/snapshot)$/;
  if(!allowed.test(joined)||req.nextUrl.search.length>2048)return fail('Unknown API route',404);
  return proxy(joined,req.nextUrl.search);
}
