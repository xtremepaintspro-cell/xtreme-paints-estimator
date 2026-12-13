# Xtreme Paints estimator (Gemini version)

Photos in, Gemini paints each photo in up to 4 Sherwin-Williams palettes, then scope of work, estimate and a branded PDF.

- `index.html`, `app.css`, `js/` : the app (plain HTML/JS, no build step)
- `api/` : small PHP backend: passcode, saved jobs, and the Gemini proxy (the API key stays on the server)
- Data is stored in `api/data/` (created at runtime, never committed)

Runs on the VPS with the official `php:8.3-apache` image; the container downloads these files from this branch at start-up.
