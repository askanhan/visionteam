-- Open on Sundays too: every block is available seven days a week (ISO 1 = Monday ... 7 = Sunday).
UPDATE time_blocks SET weekdays = '1,2,3,4,5,6,7' WHERE weekdays = '1,2,3,4,5,6';
ALTER TABLE time_blocks ALTER COLUMN weekdays SET DEFAULT '1,2,3,4,5,6,7';
