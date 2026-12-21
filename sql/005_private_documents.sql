-- Documents are personal: every folder, tag and file belongs to one user and only that user sees it.
-- Tag names are therefore unique per user instead of per practice.
ALTER TABLE doc_tags ADD UNIQUE KEY uq_tag_user (practice_id, created_by, name);
ALTER TABLE doc_tags DROP INDEX uq_tag;
