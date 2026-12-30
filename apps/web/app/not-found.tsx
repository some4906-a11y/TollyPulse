import Link from 'next/link';
export default function NotFound(){return <div className="panel p-8"><h1 className="heading">Page not found</h1><p className="sub mb-5">The requested page does not exist.</p><Link href="/" className="btn primary">Back to dashboard</Link></div>;}
