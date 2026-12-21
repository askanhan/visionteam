-- Shared documents per practice: folders (nested), tags, files on disk in UPLOAD_DIR/<practice>/docs/.
CREATE TABLE doc_folders (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  parent_id    INT UNSIGNED NULL,
  name         VARCHAR(80)  NOT NULL,
  created_by   INT UNSIGNED NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  KEY ix_folder_parent (practice_id, parent_id),
  CONSTRAINT fk_folder_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_folder_parent FOREIGN KEY (parent_id) REFERENCES doc_folders(id),
  CONSTRAINT fk_folder_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE doc_tags (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  name         VARCHAR(40)  NOT NULL,
  color        CHAR(7)      NOT NULL DEFAULT '#5d716f',
  created_by   INT UNSIGNED NULL,
  UNIQUE KEY uq_tag (practice_id, name),
  CONSTRAINT fk_tag_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_tag_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE documents (
  id           INT UNSIGNED AUTO_INCREMENT PRIMARY KEY,
  practice_id  INT UNSIGNED NOT NULL,
  folder_id    INT UNSIGNED NULL,
  title        VARCHAR(160) NOT NULL,
  file_name    VARCHAR(200) NOT NULL,
  file_key     CHAR(32)     NOT NULL UNIQUE,
  ext          VARCHAR(8)   NOT NULL,
  size_bytes   INT UNSIGNED NOT NULL,
  uploaded_by  INT UNSIGNED NULL,
  created_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at   DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
  KEY ix_doc_folder (practice_id, folder_id),
  CONSTRAINT fk_doc_practice FOREIGN KEY (practice_id) REFERENCES practices(id) ON DELETE CASCADE,
  CONSTRAINT fk_doc_folder FOREIGN KEY (folder_id) REFERENCES doc_folders(id),
  CONSTRAINT fk_doc_user FOREIGN KEY (uploaded_by) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE document_tags (
  document_id  INT UNSIGNED NOT NULL,
  tag_id       INT UNSIGNED NOT NULL,
  PRIMARY KEY (document_id, tag_id),
  KEY ix_dt_tag (tag_id),
  CONSTRAINT fk_dt_doc FOREIGN KEY (document_id) REFERENCES documents(id) ON DELETE CASCADE,
  CONSTRAINT fk_dt_tag FOREIGN KEY (tag_id) REFERENCES doc_tags(id) ON DELETE CASCADE
) ENGINE=InnoDB;
