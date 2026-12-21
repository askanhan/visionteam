-- Test fixtures only (pytest). Never load this on a server.
SET time_zone = '+00:00';
-- =====================================================================
--  DATA: Praktijk Anka (real tenant; users are created by the admins)
-- =====================================================================
INSERT INTO practices (slug, name, short_name, logo_url, mark_url, color_primary, color_accent, notify_email, plan)
VALUES ('anka', 'Groepspraktijk Anka', 'Praktijk Anka', '/img/logo.png', '/img/mark.png', '#1d6b66', '#91d0cc', 'info@praktijkanka.be', 'pro');
SET @anka = LAST_INSERT_ID();

INSERT INTO practice_domains (domain, practice_id) VALUES ('agenda.praktijkanka.be', @anka);

INSERT INTO rooms (practice_id, name, sort_order) VALUES
 (@anka, 'Kamer 1', 1), (@anka, 'Kamer 2', 2), (@anka, 'Kamer 3', 3);

INSERT INTO time_blocks (practice_id, slot_index, label, start_time, end_time, is_default) VALUES
 (@anka, 0, 'Ochtend',  '08:00', '12:00', 1),
 (@anka, 1, 'Namiddag', '12:00', '16:00', 1),
 (@anka, 2, 'Avond',    '16:00', '20:00', 1),
 (@anka, 2, 'Avond',    '17:00', '21:00', 0);

INSERT INTO request_sources (practice_id, code, label, kind) VALUES
 (@anka, 'site',         'praktijkanka.be',  'website'),
 (@anka, 'turkpsikolog', 'turkpsikolog.be',  'directory'),
 (@anka, 'phone',        'Telefoon',         'phone'),
 (@anka, 'manual',       'Manueel',          'manual');

-- Users for Praktijk Anka: create them with the backend command
--   python -m app.cli create-user --practice anka --username gokce --name "Gökçe Kumral" --admin
-- (it hashes the password and sets ical_token). Do not insert plain passwords here.


-- =====================================================================
--  DATA: DEMO practice (voorbeelddata for sales demos)
--  Login: demo-admin / demo   or   demo-psy / demo
-- =====================================================================
INSERT INTO practices (slug, name, short_name, logo_url, mark_url, color_primary, color_accent, is_demo, plan)
VALUES ('demo', 'Demo Groepspraktijk', 'Demo Praktijk', '/img/logo.png', '/img/mark.png', '#1d6b66', '#91d0cc', 1, 'trial');
SET @demo = LAST_INSERT_ID();

INSERT INTO practice_domains (domain, practice_id) VALUES ('demo.visiontree.be', @demo);

-- password for both demo users: demo  (bcrypt)
SET @pw = '$2b$12$wn10fx5l89dchRYOPx8g.uWLLEXSpU.Uk6GX/AYei7znSzSjaPuMq';
INSERT INTO users (practice_id, username, password_hash, must_change_pw, full_name, initials, color, email, languages, role, ical_token) VALUES
 (@demo, 'demo-admin', @pw, 0, 'Lies Peeters',     'LP', '#1d6b66', 'lies@demo.invalid',    'nl,en',    'admin',  SHA1(UUID())),
 (@demo, 'demo-psy',   @pw, 0, 'Yusuf Demir',      'YD', '#c4553d', 'yusuf@demo.invalid',   'tr,nl,fr', 'member', SHA1(UUID())),
 (@demo, 'camille',    @pw, 0, 'Camille Dubois',   'CD', '#6c4f96', 'camille@demo.invalid', 'fr,nl',    'member', SHA1(UUID())),
 (@demo, 'anna',       @pw, 0, 'Anna De Smet',     'AD', '#b07d1f', 'anna@demo.invalid',    'nl,en',    'member', SHA1(UUID()));
SET @u1 = (SELECT id FROM users WHERE practice_id=@demo AND username='demo-admin');
SET @u2 = (SELECT id FROM users WHERE practice_id=@demo AND username='demo-psy');
SET @u3 = (SELECT id FROM users WHERE practice_id=@demo AND username='camille');
SET @u4 = (SELECT id FROM users WHERE practice_id=@demo AND username='anna');

INSERT INTO notification_prefs (user_id) VALUES (@u1),(@u2),(@u3),(@u4);

INSERT INTO rooms (practice_id, name, sort_order) VALUES
 (@demo, 'Kamer 1', 1), (@demo, 'Kamer 2', 2), (@demo, 'Kamer 3', 3);
SET @r1 = (SELECT id FROM rooms WHERE practice_id=@demo AND sort_order=1);
SET @r2 = (SELECT id FROM rooms WHERE practice_id=@demo AND sort_order=2);
SET @r3 = (SELECT id FROM rooms WHERE practice_id=@demo AND sort_order=3);

INSERT INTO time_blocks (practice_id, slot_index, label, start_time, end_time, is_default) VALUES
 (@demo, 0, 'Ochtend',  '08:00', '12:00', 1),
 (@demo, 1, 'Namiddag', '12:00', '16:00', 1),
 (@demo, 2, 'Avond',    '16:00', '20:00', 1),
 (@demo, 2, 'Avond',    '17:00', '21:00', 0);

-- Bookings: this week and next week, relative to the day you run the script
SET @mon = DATE_SUB(CURDATE(), INTERVAL WEEKDAY(CURDATE()) DAY);
INSERT INTO bookings (practice_id, room_id, user_id, booking_date, slot_index, start_time, end_time, note, created_by)
SELECT @demo, r, u, DATE_ADD(@mon, INTERVAL d + w DAY), s, st, et, n, @u1
FROM (
  SELECT 0 d, @r1 r, 0 s, @u1 u, '08:00' st, '12:00' et, 'Intakes' n UNION ALL
  SELECT 0, @r2, 1, @u2, '12:00', '16:00', NULL UNION ALL
  SELECT 0, @r1, 2, @u3, '17:00', '21:00', 'FR groep' UNION ALL
  SELECT 1, @r1, 0, @u4, '08:00', '12:00', NULL UNION ALL
  SELECT 1, @r3, 1, @u1, '12:00', '16:00', 'Supervisie' UNION ALL
  SELECT 2, @r2, 0, @u2, '08:00', '12:00', NULL UNION ALL
  SELECT 2, @r1, 1, @u1, '12:00', '16:00', NULL UNION ALL
  SELECT 2, @r3, 2, @u2, '16:00', '20:00', 'Avondconsult' UNION ALL
  SELECT 3, @r1, 0, @u3, '08:00', '12:00', NULL UNION ALL
  SELECT 3, @r2, 0, @u4, '08:00', '12:00', NULL UNION ALL
  SELECT 3, @r1, 2, @u1, '17:00', '21:00', NULL UNION ALL
  SELECT 4, @r3, 0, @u2, '08:00', '12:00', NULL UNION ALL
  SELECT 4, @r1, 1, @u3, '12:00', '16:00', NULL UNION ALL
  SELECT 5, @r1, 0, @u1, '08:00', '12:00', 'Zaterdag'
) b
CROSS JOIN (SELECT 0 w UNION ALL SELECT 7) weeks;

INSERT INTO request_sources (practice_id, code, label, kind) VALUES
 (@demo, 'site',      'demopraktijk.be', 'website'),
 (@demo, 'directory', 'Gids',            'directory'),
 (@demo, 'phone',     'Telefoon',        'phone');
SET @s_site  = (SELECT id FROM request_sources WHERE practice_id=@demo AND code='site');
SET @s_dir   = (SELECT id FROM request_sources WHERE practice_id=@demo AND code='directory');
SET @s_phone = (SELECT id FROM request_sources WHERE practice_id=@demo AND code='phone');

INSERT INTO intake_requests (practice_id, source_id, full_name, email, phone, language, preferred_user_id, message, status, assigned_to, assigned_by, assigned_at, created_at) VALUES
 (@demo, @s_dir,   'Selin A.', 'selin@example.com', '+32 470 00 00 01', 'tr', @u2,  'Ik zoek begeleiding rond stress op het werk en slaapproblemen, liefst in het Turks.', 'nieuw', NULL, NULL, NULL, NOW() - INTERVAL 2 HOUR),
 (@demo, @s_site,  'Marc D.',  'marc@example.com',  '+32 470 00 00 02', 'fr', NULL, 'Mon fils de 16 ans a des crises d''angoisse avant les examens.', 'nieuw', NULL, NULL, NULL, NOW() - INTERVAL 5 HOUR),
 (@demo, @s_phone, 'Ahmet K.', NULL,                '+32 470 00 00 03', 'tr', NULL, 'Via telefoonlijn: wil graag een eerste gesprek rond relatieproblemen. Terugbellen na 17u.', 'nieuw', NULL, NULL, NULL, NOW() - INTERVAL 9 HOUR),
 (@demo, @s_site,  'Lotte V.', 'lotte@example.com', '+32 470 00 00 04', 'nl', @u4,  'Na een burn-out wil ik opnieuw structuur vinden. Voorkeur voor avondconsultaties.', 'toegewezen', @u4, @u1, NOW() - INTERVAL 20 HOUR, NOW() - INTERVAL 26 HOUR),
 (@demo, @s_site,  'Emma R.',  'emma@example.com',  '+32 470 00 00 05', 'en', NULL, 'Expat, feeling isolated since moving to Brussels, looking for therapy in English.', 'toegewezen', @u1, @u1, NOW() - INTERVAL 2 DAY, NOW() - INTERVAL 3 DAY),
 (@demo, @s_dir,   'Murat Y.', 'murat@example.com', '+32 470 00 00 06', 'tr', @u2,  'Rouwverwerking na het overlijden van mijn vader.', 'gecontacteerd', @u2, @u1, NOW() - INTERVAL 3 DAY, NOW() - INTERVAL 4 DAY),
 (@demo, @s_site,  'Julie M.', 'julie@example.com', '+32 470 00 00 07', 'fr', @u3,  'Je cherche un suivi pour de l''anxiété sociale.', 'ingepland', @u3, @u1, NOW() - INTERVAL 5 DAY, NOW() - INTERVAL 6 DAY);

INSERT INTO chat_threads (practice_id, title, email_notify, created_by, last_message_at) VALUES
 (@demo, 'Algemeen',         1, @u1, NOW() - INTERVAL 1 HOUR),
 (@demo, 'Planning januari', 1, @u1, NOW() - INTERVAL 1 DAY),
 (@demo, 'Nieuwe locatie',   0, @u1, NOW() - INTERVAL 3 DAY);
SET @t1 = (SELECT id FROM chat_threads WHERE practice_id=@demo AND title='Algemeen');
SET @t2 = (SELECT id FROM chat_threads WHERE practice_id=@demo AND title='Planning januari');
SET @t3 = (SELECT id FROM chat_threads WHERE practice_id=@demo AND title='Nieuwe locatie');

INSERT INTO chat_messages (thread_id, user_id, body, created_at) VALUES
 (@t1, @u1, 'Goedemorgen allemaal! Vergeet niet de kamers voor januari te reserveren.', NOW() - INTERVAL 3 HOUR),
 (@t1, @u3, 'Merci, ik neem kamer 1 op maandagavond.', NOW() - INTERVAL 2 HOUR),
 (@t1, @u4, 'De printer in kamer 2 is weer leeg.', NOW() - INTERVAL 1 HOUR),
 (@t2, @u2, 'Kan iemand donderdagnamiddag met mij ruilen?', NOW() - INTERVAL 1 DAY),
 (@t3, @u1, 'De sleutels van de nieuwe locatie zijn er vanaf 2 januari.', NOW() - INTERVAL 3 DAY);

-- everyone has read everything except the last message in 'Algemeen'
INSERT INTO chat_reads (thread_id, user_id, last_read_message_id)
SELECT t.id, u.id, COALESCE((SELECT MAX(m.id) FROM chat_messages m WHERE m.thread_id = t.id), 0) - IF(t.id = @t1, 1, 0)
FROM chat_threads t CROSS JOIN users u
WHERE t.practice_id = @demo AND u.practice_id = @demo;

-- =====================================================================
--  Useful queries for the backend (reference)
-- ---------------------------------------------------------------------
--  "Alle" tab   : SELECT * FROM intake_requests WHERE practice_id=? AND assigned_to IS NULL AND status<>'afgesloten';
--  "Mijn" tab   : SELECT * FROM intake_requests WHERE practice_id=? AND assigned_to=? AND status<>'afgesloten';
--  GDPR cleanup : DELETE r FROM intake_requests r JOIN practices p ON p.id=r.practice_id
--                 WHERE r.status='afgesloten' AND r.closed_at < NOW() - INTERVAL p.intake_retention_days DAY;
-- =====================================================================
