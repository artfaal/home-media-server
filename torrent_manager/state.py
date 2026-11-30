import sqlite3
from uuid import uuid4


LABEL_PREFIX = 'torrent-manager:'


class State:
    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS requests (
                id TEXT PRIMARY KEY,
                message_id INTEGER NOT NULL UNIQUE,
                kind TEXT NOT NULL,
                source TEXT,
                destination TEXT,
                torrent_hash TEXT,
                added INTEGER
            );
            CREATE TABLE IF NOT EXISTS delivered (
                request_id TEXT NOT NULL,
                event TEXT NOT NULL,
                PRIMARY KEY (request_id, event)
            );
        """)

    def close(self):
        self.db.close()

    def draft(self, message_id, kind, source):
        with self.db:
            self.db.execute(
                'INSERT OR IGNORE INTO requests (id, message_id, kind, source) VALUES (?, ?, ?, ?)',
                (uuid4().hex, message_id, kind, source),
            )
        return self.db.execute('SELECT id FROM requests WHERE message_id = ?', (message_id,)).fetchone()['id']

    def request(self, request_id):
        return self.db.execute('SELECT * FROM requests WHERE id = ?', (request_id,)).fetchone()

    def submitted(self, request_id, destination):
        with self.db:
            self.db.execute('UPDATE requests SET destination = ? WHERE id = ?', (destination, request_id))

    def confirm(self, request_id, torrent_hash, added):
        with self.db:
            self.db.execute(
                'UPDATE requests SET torrent_hash = ?, added = ?, source = NULL WHERE id = ?',
                (torrent_hash, added, request_id),
            )

    def tracking(self):
        rows = self.db.execute('SELECT * FROM requests WHERE destination IS NOT NULL AND added IS NOT 0')
        return {LABEL_PREFIX + row['id']: row for row in rows}

    def was_delivered(self, request_id, event):
        return self.db.execute(
            'SELECT 1 FROM delivered WHERE request_id = ? AND event = ?', (request_id, event),
        ).fetchone() is not None

    def delivered(self, request_id, event):
        with self.db:
            self.db.execute('INSERT INTO delivered VALUES (?, ?)', (request_id, event))
