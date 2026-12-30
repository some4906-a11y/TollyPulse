import {Suspense} from 'react';
import MovieReport from '@/components/MovieReport';
import {CinemaIPMovie} from '@/components/CinemaIPReports';
export const dynamic='force-dynamic';
export const maxDuration=60;
export default async function Page({params}:{params:Promise<{slug:string}>}){
 const {slug}=await params;
 return <MovieReport slug={slug}><Suspense fallback={null}><CinemaIPMovie slug={slug}/></Suspense></MovieReport>;
}
