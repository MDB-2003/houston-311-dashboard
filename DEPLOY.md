# Deploy H311 (static site)

This portfolio site is a static Vite build. There is **no automatic City scrape**.

## Build

```sh
cd city-signals-houston-311-template
npm install
npm run build
```

Output: `dist/`

## Host (free)

1. Push the repo to GitHub (keep `../data/raw` and `../data/silver` out of git).
2. Create a Cloudflare Pages or Netlify site from the repo.
3. Build command: `npm run build`
4. Publish directory: `dist`

## Custom domain (~$10/year)

1. Buy a domain (Namecheap, Cloudflare Registrar, Google Domains successor, etc.).
2. In Pages/Netlify, add the custom domain.
3. Point DNS as the host instructs (usually CNAME to the Pages/Netlify target, or their nameservers).
4. Wait for HTTPS certificate provisioning.

## Rebuild data (manual only)

```sh
# After placing raw exports under ../data/raw/year=YYYY/export.txt
warehouse/.venv/bin/python -m pipeline.build_all --years 2021 2022 2023 2024 2025
npm run build
```

Then redeploy `dist/`.
