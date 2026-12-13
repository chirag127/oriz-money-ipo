// @ts-check
import react from '@astrojs/react';
import tailwindcss from '@tailwindcss/vite';
import { defineConfig } from 'astro/config';

// ipo.oriz.in. Reads ../data/latest.json at build time (the scraper commits
// it daily). PAGES_BASE: '/' for Cloudflare Pages, '/oriz-ipo/' for GitHub Pages.
const base = process.env.PAGES_BASE || '/';

export default defineConfig({
  site: 'https://ipo.oriz.in',
  base,
  output: 'static',
  trailingSlash: 'ignore',
  integrations: [react()],
  vite: { plugins: [tailwindcss()], resolve: { dedupe: ['astro', 'react', 'react-dom'] }, ssr: { noExternal: ['@chirag127/oriz-shell', '@chirag127/oriz-design', 'radix-ui', /^@radix-ui\//, '@base-ui/react', 'cmdk', 'lucide-react'] } },
});
