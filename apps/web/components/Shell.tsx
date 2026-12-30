'use client';
import { Activity, BarChart3, CalendarClock, Globe2, Film, MapPinned, ShieldCheck, LayoutDashboard } from 'lucide-react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
const links=[{href:'/',label:'Overview',icon:LayoutDashboard},{href:'/movies',label:'Movie archive',icon:Film},{href:'/reports',label:'Worldwide reports',icon:Globe2},{href:'/advance',label:'Advance bookings',icon:CalendarClock},{href:'/coverage',label:'Market coverage',icon:MapPinned},{href:'/admin',label:'Admin console',icon:ShieldCheck}];
export default function Shell({children}:{children:React.ReactNode}){
 const pathname=usePathname();
 return <div className="shell"><aside className="sidebar"><Link href="/" className="brand"><span className="brand-mark"><BarChart3 size={25} strokeWidth={2.5}/></span><span>Telugu<br/>Box Office<small>Global film archive</small></span></Link><nav className="nav-list flex flex-col gap-1.5 max-[740px]:flex-row" aria-label="Main navigation">{links.map(({href,label,icon:Icon})=><Link href={href} key={href} className={'nav-item '+((href==='/'?pathname==='/':pathname.startsWith(href))?'active':'')}><Icon size={19}/>{label}</Link>)}</nav><div className="nav-foot"><div className="flex items-center gap-2 text-[#adbdcd] mb-1"><Activity size={14}/>Data transparency</div>Coverage is limited to registered shows and authorized reports.</div></aside><main className="main">{children}<footer className="mt-12 text-xs muted border-t border-line pt-5">Telugu Box Office · Tracked shows in INR · Reported figures in source currency · India Standard Time</footer></main></div>;
}
