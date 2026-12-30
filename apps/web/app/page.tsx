import {Suspense} from 'react';
import DashboardPage from '@/components/DashboardPage';
import {CinemaIPBoard} from '@/components/CinemaIPReports';
export const dynamic='force-dynamic';
export const maxDuration=60;
export default function Page(){return <DashboardPage><Suspense fallback={<div className="panel p-5 mb-5">Loading reported box office…</div>}><CinemaIPBoard/></Suspense></DashboardPage>;}
