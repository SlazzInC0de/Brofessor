/** Static export: the player is a client-side app; lessons are JSON files in /public/lessons. */
// A hosted build without the API's public URL would silently call http://localhost:8000 from every visitor's browser.
if ((process.env.RENDER || process.env.VERCEL) && !process.env.NEXT_PUBLIC_API_URL) {
  throw new Error('Set NEXT_PUBLIC_API_URL to the API\'s public https URL (see docs/deploy.md).');
}

const nextConfig = {
  output: 'export',
  trailingSlash: true,
  images: { unoptimized: true },
  reactStrictMode: true,
};
export default nextConfig;
