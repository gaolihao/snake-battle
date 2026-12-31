-- Runs once, on an empty database. The server looks for the last index to tell.

create table players (
    id          uuid primary key,
    token_hash  bytea not null unique,
    name        text not null check (char_length(name) between 1 and 14),
    rating      integer not null default 1000,
    runs        integer not null default 0,
    best        integer not null default 0,   -- longest ever
    caught      integer not null default 0,   -- snakes that crashed into this player
    created_at  timestamptz not null default now()
);

create index players_by_rating on players (rating desc) where runs > 0;
create index players_by_best on players (best desc) where runs > 0;

-- One run is one life, from joining the arena to crashing or leaving.
create table runs (
    id             uuid primary key,
    player_id      uuid not null references players on delete cascade,
    length         integer not null,
    caught         integer not null,
    seconds        integer not null,
    ending         text not null check (ending in ('snake', 'self', 'edge', 'left')),
    ended_by       text,                       -- the other snake's name
    rating_before  integer not null,
    rating_after   integer not null,
    ended_at       timestamptz not null default now()
);

create index runs_by_player on runs (player_id, ended_at desc);
