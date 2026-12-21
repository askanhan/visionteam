-- Per-practice branding: CSS colour variables and options as JSON.
-- Logo, mark and app icons live on disk in BRAND_DIR/<slug>/ (see app/brandgen.py).
ALTER TABLE practices ADD COLUMN theme_json TEXT NULL AFTER color_accent;
