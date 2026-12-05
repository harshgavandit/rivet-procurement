from contextlib import contextmanager

import psycopg
from psycopg import sql
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from .config import APP_DB_PASSWORD, BOOTSTRAP_URL, DATABASE_URL, ROOT


def jsonb(value):
    return Jsonb(value)


@contextmanager
def connection(org_id=None, *, bootstrap=False):
    with psycopg.connect(BOOTSTRAP_URL if bootstrap else DATABASE_URL, row_factory=dict_row,
                         options="-c timezone=UTC -c statement_timeout=15000", connect_timeout=5) as db:
        if org_id:
            set_scope(db, org_id)
        yield db


def set_scope(db, org_id):
    db.execute("select set_config('rivet.org_id', %s, true)", (str(org_id),))


def migrate():
    with connection(bootstrap=True) as db:
        db.execute("select pg_advisory_xact_lock(915552)")
        if not db.execute("select 1 from pg_roles where rolname='rivet_app'").fetchone():
            db.execute(sql.SQL("create role rivet_app login password {}").format(sql.Literal(APP_DB_PASSWORD)))
        db.execute((ROOT / "rivet/schema.sql").read_text(encoding="utf-8"))
        db.execute("grant usage on schema public to rivet_app")
        db.execute("grant select,insert,update,delete on all tables in schema public to rivet_app")
        db.execute("grant usage,select on all sequences in schema public to rivet_app")


if __name__ == "__main__":
    migrate()
    print("Rivet schema ready")
