-- =====================================================================
-- EduCycle - initial reference data
-- Safe to re-run: existing categories are updated, not duplicated.
-- No demo users or listings are inserted, so every statistic shown on
-- the site comes from real activity.
-- (The first admin account is created with:  flask create-admin)
-- =====================================================================

INSERT INTO categories (category_name, slug, icon, description, sort_order) VALUES
  ('Textbooks',                 'textbooks',   'book',             'Course textbooks, reference books and guides', 1),
  ('Notes and Study Materials', 'notes',       'journal-text',     'Handwritten or printed notes, question banks and study guides', 2),
  ('Laboratory Equipment',      'lab',         'eyedropper',       'Lab coats, kits, instruments and safety gear', 3),
  ('Stationery',                'stationery',  'pencil',           'Drawing instruments, calculators and general stationery', 4),
  ('Electronics',               'electronics', 'cpu',              'Development boards, components and academic electronics', 5),
  ('Other Academic Resources',  'other',       'grid',             'Anything else that helps with studies', 6)
AS new_row
ON DUPLICATE KEY UPDATE
  icon        = new_row.icon,
  description = new_row.description,
  sort_order  = new_row.sort_order;
