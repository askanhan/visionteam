-- =====================================================================
--  Vision Team: base schema (MySQL 8.0+ / MariaDB 10.6+)
--  Multi-tenant: every practice has its own users, rooms, blocks,
--  aanmeldingen and chat. A practice is recognised by the domain the
--  browser uses (anka.visionteam.be, ...) through `practice_domains`.
--
--  Do not run by hand: `python -m app.cli migrate` applies every file in
--  sql/ once, in order, and remembers what it applied.
--  Practices are created with scripts/new-tenant.sh.
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+00:00';

-- ---------------------------------------------------------------------
-- 1. Practices (tenants)
-- ---------------------------------------------------------------------
CREATE TABLE practices (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  slug            VARCHAR(60)  NOT NULL UNIQUE,
  name            VARCHAR(150) NOT NULL,
  short_name      VARCHAR(60)  NOT NULL,
  logo_url        VARCHAR(255) NULL,
  mark_url        VARCHAR(255) NULL,              -- small icon/bird for the header
  color_primary   CHAR(7)      NOT NULL DEFAULT '#1d6b66',
  color_accent    CHAR(7)      NOT NULL DEFAULT '#91d0cc',
  timezone        VARCHAR(40)  NOT NULL DEFAULT 'Europe/Brussels',
  default_lang    CHAR(2)      NOT NULL DEFAULT 'nl',
  notify_email    VARCHAR(190) NULL,              -- reply-to / sender name for mails
  intake_retention_days SMALLINT UNSIGNED NOT NULL DEFAULT 365,  -- GDPR: auto-delete closed aanmeldingen
  is_demo         TINYINT(1)   NOT NULL DEFAULT 0,
  plan            ENUM('trial','basic','pro') NOT NULL DEFAULT 'trial',
  active          TINYINT(1)   NOT NULL DEFAULT 1,
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

CREATE TABLE practice_domains (
  domain       VARCHAR(190) PRIMARY KEY,           -- e.g. agenda.praktijkanka.be
  practice_id  INT UNSIGNED NOT NULL,
  CONSTRAINT fk_dom_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 2. Users, sessions, security
-- ---------------------------------------------------------------------
CREATE TABLE users (
  id              INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id     INT UNSIGNED NOT NULL,
  username        VARCHAR(60)  NOT NULL,
  password_hash   VARCHAR(255) NOT NULL,           -- bcrypt / argon2, never plain text
  must_change_pw  TINYINT(1)   NOT NULL DEFAULT 1,
  full_name       VARCHAR(120) NOT NULL,
  initials        VARCHAR(4)   NOT NULL,
  color           CHAR(7)      NOT NULL DEFAULT '#1d6b66',
  email           VARCHAR(190) NULL,
  phone           VARCHAR(40)  NULL,
  languages       VARCHAR(60)  NULL,               -- e.g. 'nl,fr,tr' (used for routing calls later)
  role            ENUM('admin','member') NOT NULL DEFAULT 'member',
  ical_token      CHAR(40)     NOT NULL,           -- secret for webcal feed
  active          TINYINT(1)   NOT NULL DEFAULT 1,
  last_login_at   DATETIME     NULL,
  created_at      DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_user_practice (practice_id, username),
  UNIQUE KEY uq_ical (ical_token),
  CONSTRAINT fk_user_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE sessions (
  token_hash   CHAR(64)     PRIMARY KEY,           -- sha256 of the cookie token
  user_id      INT UNSIGNED NOT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_seen_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  expires_at   DATETIME     NOT NULL,
  ip           VARCHAR(45)  NULL,
  user_agent   VARCHAR(255) NULL,
  KEY ix_sess_user (user_id),
  CONSTRAINT fk_sess_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE login_attempts (                       -- rate limiting / brute-force protection
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NULL,
  username     VARCHAR(60)  NULL,
  ip           VARCHAR(45)  NOT NULL,
  success      TINYINT(1)   NOT NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_la_ip_time (ip, created_at),
  KEY ix_la_user_time (practice_id, username, created_at)
) ENGINE=InnoDB;

CREATE TABLE notification_prefs (
  user_id        INT UNSIGNED PRIMARY KEY,
  push_enabled   TINYINT(1) NOT NULL DEFAULT 1,
  email_chat     TINYINT(1) NOT NULL DEFAULT 1,
  email_request  TINYINT(1) NOT NULL DEFAULT 1,
  CONSTRAINT fk_np_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE push_subscriptions (
  id          INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  user_id     INT UNSIGNED NOT NULL,
  endpoint    VARCHAR(600) NOT NULL,
  p256dh      VARCHAR(200) NOT NULL,
  auth        VARCHAR(100) NOT NULL,
  user_agent  VARCHAR(255) NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_push_endpoint (endpoint(255)),
  CONSTRAINT fk_push_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 3. Agenda: rooms, time blocks, bookings
-- ---------------------------------------------------------------------
CREATE TABLE rooms (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  name         VARCHAR(60)  NOT NULL,
  sort_order   TINYINT UNSIGNED NOT NULL DEFAULT 0,
  active       TINYINT(1)   NOT NULL DEFAULT 1,
  KEY ix_room_practice (practice_id),
  CONSTRAINT fk_room_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- A slot is a row in the agenda (morning / afternoon / evening).
-- A slot can have several time options (evening: 16-20 or 17-21);
-- the user chooses one when booking.
CREATE TABLE time_blocks (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  slot_index   TINYINT UNSIGNED NOT NULL,         -- 0,1,2 ...
  label        VARCHAR(40)  NOT NULL,             -- 'Ochtend', 'Namiddag', 'Avond'
  start_time   TIME         NOT NULL,
  end_time     TIME         NOT NULL,
  is_default   TINYINT(1)   NOT NULL DEFAULT 1,   -- preselected option in this slot
  weekdays     VARCHAR(13)  NOT NULL DEFAULT '1,2,3,4,5,6',  -- ISO weekdays when available
  UNIQUE KEY uq_block (practice_id, slot_index, start_time, end_time),
  CONSTRAINT fk_block_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE bookings (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id   INT UNSIGNED NOT NULL,
  room_id       INT UNSIGNED NOT NULL,
  user_id       INT UNSIGNED NOT NULL,            -- who uses the room
  booking_date  DATE         NOT NULL,
  slot_index    TINYINT UNSIGNED NOT NULL,
  start_time    TIME         NOT NULL,            -- chosen option, e.g. 17:00
  end_time      TIME         NOT NULL,            -- e.g. 21:00
  note          VARCHAR(160) NULL,                -- no client names here (privacy)
  series_id     CHAR(36)     NULL,                -- weekly repeat group
  created_by    INT UNSIGNED NOT NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  UNIQUE KEY uq_room_slot (room_id, booking_date, slot_index),   -- no double booking
  KEY ix_book_practice_date (practice_id, booking_date),
  KEY ix_book_user_date (user_id, booking_date),
  KEY ix_book_series (series_id),
  CONSTRAINT fk_book_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_book_room FOREIGN KEY (room_id) REFERENCES rooms(id) ON DELETE CASCADE,
  CONSTRAINT fk_book_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
  CONSTRAINT fk_book_creator FOREIGN KEY (created_by) REFERENCES users(id)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 4. Aanmeldingen (intake requests)
-- ---------------------------------------------------------------------
CREATE TABLE request_sources (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id   INT UNSIGNED NOT NULL,
  code          VARCHAR(40)  NOT NULL,            -- 'site', 'turkpsikolog', 'phone'
  label         VARCHAR(80)  NOT NULL,            -- shown on the card
  kind          ENUM('website','directory','phone','manual') NOT NULL,
  api_key_hash  CHAR(64)     NULL,                -- sha256 of the key the website/phone agent sends
  active        TINYINT(1)   NOT NULL DEFAULT 1,
  UNIQUE KEY uq_source (practice_id, code),
  CONSTRAINT fk_src_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE intake_requests (
  id                 INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id        INT UNSIGNED NOT NULL,
  source_id          INT UNSIGNED NOT NULL,
  full_name          VARCHAR(120) NOT NULL,
  email              VARCHAR(190) NULL,
  phone              VARCHAR(40)  NULL,
  language           CHAR(2)      NULL,            -- nl, fr, en, tr ...
  preferred_user_id  INT UNSIGNED NULL,            -- 'Selecteer psycholoog' on the form
  message            TEXT         NULL,            -- hulpvraag (health data: keep minimal)
  status             ENUM('nieuw','toegewezen','gecontacteerd','ingepland','afgesloten') NOT NULL DEFAULT 'nieuw',
  assigned_to        INT UNSIGNED NULL,            -- NULL = visible to everyone under "Alle"
  assigned_by        INT UNSIGNED NULL,
  assigned_at        DATETIME     NULL,
  external_ref       VARCHAR(80)  NULL,            -- call id from the phone agent, form id ...
  created_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at         DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  closed_at          DATETIME     NULL,
  KEY ix_req_open (practice_id, assigned_to, status),
  KEY ix_req_created (practice_id, created_at),
  CONSTRAINT fk_req_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_req_source FOREIGN KEY (source_id) REFERENCES request_sources(id),
  CONSTRAINT fk_req_pref FOREIGN KEY (preferred_user_id) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT fk_req_assignee FOREIGN KEY (assigned_to) REFERENCES users(id) ON DELETE SET NULL,
  CONSTRAINT fk_req_assigner FOREIGN KEY (assigned_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 5. Team chat
-- ---------------------------------------------------------------------
CREATE TABLE chat_threads (
  id            INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id   INT UNSIGNED NOT NULL,
  title         VARCHAR(120) NOT NULL,
  email_notify  TINYINT(1)   NOT NULL DEFAULT 1,  -- mail colleagues on new message
  created_by    INT UNSIGNED NOT NULL,
  created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  last_message_at DATETIME   NULL,
  archived      TINYINT(1)   NOT NULL DEFAULT 0,
  KEY ix_thread_practice (practice_id, archived, last_message_at),
  CONSTRAINT fk_thread_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_thread_creator FOREIGN KEY (created_by) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE chat_messages (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  thread_id   INT UNSIGNED NOT NULL,
  user_id     INT UNSIGNED NOT NULL,
  body        TEXT         NULL,
  created_at  DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  edited_at   DATETIME     NULL,
  deleted_at  DATETIME     NULL,
  KEY ix_msg_thread (thread_id, id),
  CONSTRAINT fk_msg_thread FOREIGN KEY (thread_id) REFERENCES chat_threads(id) ON DELETE CASCADE,
  CONSTRAINT fk_msg_user FOREIGN KEY (user_id) REFERENCES users(id)
) ENGINE=InnoDB;

CREATE TABLE chat_attachments (
  id          BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  message_id  BIGINT UNSIGNED NOT NULL,
  file_key    VARCHAR(120) NOT NULL,              -- random file name on disk, served only after auth
  mime        VARCHAR(60)  NOT NULL,
  size_bytes  INT UNSIGNED NOT NULL,
  width       SMALLINT UNSIGNED NULL,
  height      SMALLINT UNSIGNED NULL,
  CONSTRAINT fk_att_msg FOREIGN KEY (message_id) REFERENCES chat_messages(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE chat_reads (
  thread_id            INT UNSIGNED NOT NULL,
  user_id              INT UNSIGNED NOT NULL,
  last_read_message_id BIGINT UNSIGNED NOT NULL DEFAULT 0,
  PRIMARY KEY (thread_id, user_id),
  CONSTRAINT fk_read_thread FOREIGN KEY (thread_id) REFERENCES chat_threads(id) ON DELETE CASCADE,
  CONSTRAINT fk_read_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
-- 6. Audit log (who did what; useful for GDPR questions)
-- ---------------------------------------------------------------------
CREATE TABLE audit_log (
  id           BIGINT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  user_id      INT UNSIGNED NULL,
  action       VARCHAR(40)  NOT NULL,             -- 'request.assign', 'booking.delete', 'user.login'
  entity       VARCHAR(30)  NULL,
  entity_id    BIGINT UNSIGNED NULL,
  detail       VARCHAR(255) NULL,
  ip           VARCHAR(45)  NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_audit (practice_id, created_at),
  CONSTRAINT fk_audit_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE
) ENGINE=InnoDB;


