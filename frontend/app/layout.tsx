import type { Metadata } from 'next';
import '@fontsource/ibm-plex-sans/400.css';
import '@fontsource/ibm-plex-sans/500.css';
import '@fontsource/ibm-plex-sans/600.css';
import '@fontsource/kalam/400.css';
import '@fontsource/kalam/700.css';
import 'katex/dist/katex.min.css';
import './globals.css';

const description = 'An AI professor that teaches any topic on a live whiteboard: drawn stroke by stroke, explained out loud in English or Hinglish. Pause the class and ask a doubt any time.';

// absolute URL for share previews: set NEXT_PUBLIC_SITE_URL, or let the host provide it (Render / Vercel build env)
const site = process.env.NEXT_PUBLIC_SITE_URL || process.env.RENDER_EXTERNAL_URL
  || (process.env.VERCEL_PROJECT_PRODUCTION_URL ? `https://${process.env.VERCEL_PROJECT_PRODUCTION_URL}` : 'http://localhost:3000');

export const metadata: Metadata = {
  metadataBase: new URL(site),
  title: { default: 'Brofessor: learn on a live whiteboard', template: '%s · Brofessor' },
  description,
  openGraph: { title: 'Brofessor', description, type: 'website', images: [{ url: '/og.png', width: 1200, height: 630, alt: 'A Brofessor class answering a doubt on the whiteboard' }] },
  twitter: { card: 'summary_large_image', title: 'Brofessor', description, images: ['/og.png'] },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
