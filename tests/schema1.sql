-- The database as version 1 of its layout had it, to test upgrading.
CREATE TABLE key_values (
    "key" VARCHAR NOT NULL,
    value TEXT NOT NULL,
    PRIMARY KEY ("key")
);
CREATE TABLE users (
    id INTEGER NOT NULL,
    username VARCHAR NOT NULL,
    domain VARCHAR NOT NULL,
    local BOOLEAN NOT NULL,
    ap_id VARCHAR NOT NULL,
    display_name VARCHAR NOT NULL,
    inbox VARCHAR,
    public_key_pem TEXT,
    private_key_pem TEXT,
    password_hash VARCHAR,
    session_version INTEGER NOT NULL,
    is_admin BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (username, domain),
    UNIQUE (ap_id)
);
CREATE TABLE clubs (
    id INTEGER NOT NULL,
    name VARCHAR NOT NULL,
    domain VARCHAR NOT NULL,
    local BOOLEAN NOT NULL,
    ap_id VARCHAR NOT NULL,
    title VARCHAR NOT NULL,
    description TEXT NOT NULL,
    inbox VARCHAR,
    public_key_pem TEXT,
    private_key_pem TEXT,
    preset JSON,
    created_by_id INTEGER,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (name, domain),
    UNIQUE (ap_id),
    FOREIGN KEY(created_by_id) REFERENCES users (id)
);
CREATE TABLE roles (
    id INTEGER NOT NULL,
    club_id INTEGER NOT NULL,
    user_id INTEGER NOT NULL,
    role VARCHAR NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (club_id, user_id),
    FOREIGN KEY(club_id) REFERENCES clubs (id),
    FOREIGN KEY(user_id) REFERENCES users (id)
);
CREATE INDEX ix_roles_user_id ON roles (user_id);
CREATE TABLE tournaments (
    id INTEGER NOT NULL,
    club_id INTEGER NOT NULL,
    name VARCHAR NOT NULL,
    date VARCHAR NOT NULL,
    place VARCHAR NOT NULL,
    ruleset VARCHAR NOT NULL,
    rounds_planned INTEGER NOT NULL,
    hands INTEGER NOT NULL,
    minutes INTEGER,
    seating VARCHAR NOT NULL,
    score_entry VARCHAR NOT NULL,
    scoring JSON NOT NULL,
    ranking JSON NOT NULL,
    created_by_id INTEGER,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(club_id) REFERENCES clubs (id),
    FOREIGN KEY(created_by_id) REFERENCES users (id)
);
CREATE INDEX ix_tournaments_club_id ON tournaments (club_id);
CREATE TABLE entries (
    id INTEGER NOT NULL,
    tournament_id INTEGER NOT NULL,
    number INTEGER NOT NULL,
    name VARCHAR NOT NULL,
    kind VARCHAR NOT NULL,
    PRIMARY KEY (id),
    UNIQUE (tournament_id, number),
    FOREIGN KEY(tournament_id) REFERENCES tournaments (id)
);
CREATE TABLE rounds (
    id INTEGER NOT NULL,
    tournament_id INTEGER NOT NULL,
    number INTEGER NOT NULL,
    seating VARCHAR NOT NULL,
    started_at DATETIME,
    PRIMARY KEY (id),
    UNIQUE (tournament_id, number),
    FOREIGN KEY(tournament_id) REFERENCES tournaments (id)
);
CREATE TABLE seats (
    id INTEGER NOT NULL,
    round_id INTEGER NOT NULL,
    entry_id INTEGER NOT NULL,
    "table" INTEGER NOT NULL,
    seat INTEGER NOT NULL,
    points INTEGER,
    PRIMARY KEY (id),
    UNIQUE (round_id, entry_id),
    FOREIGN KEY(round_id) REFERENCES rounds (id),
    FOREIGN KEY(entry_id) REFERENCES entries (id)
);
CREATE INDEX ix_seats_entry_id ON seats (entry_id);
