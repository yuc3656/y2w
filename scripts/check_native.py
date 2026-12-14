"""Verify the existing Windows data stores using the selected package's config."""
import sys
from pathlib import Path

import httpx
import pymysql

sys.path.insert(0, str(Path.cwd()))
from app.config import settings


def check(mysql_port, search_port, directory, idle=False):
    db, search = settings.database, settings.search
    if (mysql_port, search_port) == ("3306", "7700"):
        if (db.host, db.port) != ("127.0.0.1", 3306) or search.url.rstrip("/") != "http://127.0.0.1:7700":
            raise SystemExit("The selected package does not point to the native services")
    with pymysql.connect(host="127.0.0.1", port=int(mysql_port), user=db.username,
                         password=db.password, database=db.database, connect_timeout=5) as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT @@version_compile_os, @@datadir")
            platform, path = cur.fetchone()
            if platform != "Win64" or Path(path).resolve() != Path(directory).resolve():
                raise SystemExit("Unexpected MySQL data directory")
            if idle:
                cur.execute("SELECT COUNT(*) FROM transcribe_task WHERE status NOT IN ('COMPLETED','FAILED')")
                if cur.fetchone()[0]:
                    raise SystemExit("There are active tasks. Retry later.")
    with httpx.Client(base_url=f"http://127.0.0.1:{search_port}", timeout=8, trust_env=False) as client:
        client.get("/health").raise_for_status()
        client.get("/indexes/"+search.index_name+"/stats",
                   headers={"Authorization": "Bearer " + search.api_key}).raise_for_status()


if __name__ == "__main__":
    check(*sys.argv[1:])
