import MovieReport from '@/components/MovieReport';
export default async function Page({params}:{params:Promise<{slug:string}>}){const {slug}=await params;return <MovieReport slug={slug}/>;}
