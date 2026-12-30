# Next.js frontend
Next.js App Router, TypeScript and Tailwind CSS. Public reports proxy only whitelisted GET routes through the server-side API_BASE_URL. The owner admin uses a separate password and a short-lived signed HttpOnly cookie, then proxies only explicitly listed backend admin routes with a server-side ADMIN_TOKEN.

Copy .env.example to .env.local, set server-side values, run npm ci and npm run dev. Do not use NEXT_PUBLIC_ for secrets. Deploy apps/web as Vercel's root directory. See the root deployment guide.
