-- Every explorer that reached a screen, not only the first: each explorer's own count of
-- screens, and the hint that tells an explorer another one has already been there.
alter table exploration_screens add column if not exists visitors integer[] not null default '{}';

update exploration_screens set visitors = array[explorer]
 where state = 'visited' and visitors = '{}';
