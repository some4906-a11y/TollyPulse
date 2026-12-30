import type {Metadata} from 'next';
import './globals.css';
import Shell from '@/components/Shell';
export const metadata:Metadata={title:{default:'Telugu Box Office | India Tracker',template:'%s | Telugu Box Office'},description:'Telugu-origin theatrical box office data, advance bookings and registered market coverage.'};
export default function RootLayout({children}:{children:React.ReactNode}){return <html lang="en"><body><Shell>{children}</Shell></body></html>;}
