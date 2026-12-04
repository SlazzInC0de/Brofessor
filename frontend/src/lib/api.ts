/** Base URL of the FastAPI backend. Set NEXT_PUBLIC_API_URL (frontend/.env.local, or the host's build settings).
 *  A bare host name (as Render's blueprint passes it) is taken as https. */
const raw = (process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000').trim().replace(/\/$/, '');
export const API_URL = /^https?:\/\//.test(raw) ? raw : `https://${raw}`;
