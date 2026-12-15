"""Run unittest against fresh local Windows MySQL databases, then retire the instance."""
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

import pymysql


def run_tests(conn, port):
    env = os.environ.copy()
    env["PYTHONUTF8"] = "1"
    passwords = []
    with conn.cursor() as cursor:
        for key in ("Y2W_TEST_MYSQL_URL", "Y2W_TEST_MIGRATION_URL", "Y2W_TEST_STARTUP_URL"):
            db = "y2w_test_" + secrets.token_hex(6)
            password = secrets.token_hex(24)
            passwords.append(password)
            cursor.execute(f"CREATE DATABASE `{db}` CHARACTER SET utf8mb4")
            cursor.execute(f"CREATE USER '{db}'@'localhost' IDENTIFIED BY %s", (password,))
            cursor.execute(f"GRANT ALL ON `{db}`.* TO '{db}'@'localhost'")
            env[key] = f"mysql+pymysql://{db}:{password}@127.0.0.1:{port}/{db}?charset=utf8mb4"
    result = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-v"],
        cwd=Path(__file__).resolve().parents[1] / "backend", env=env, timeout=180,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
    )
    log = result.stdout.decode("utf-8", "replace")
    for password in passwords:
        log = log.replace(password, "***")
    print(log)
    return result.returncode


def run(exe, root):
    data = root / "data"
    flags = dict(cwd=root, creationflags=subprocess.CREATE_NO_WINDOW)
    base = [str(exe), "--no-defaults", f"--basedir={exe.parents[1]}", f"--datadir={data}",
            "--mysqlx=OFF", "--skip-log-bin", "--innodb-buffer-pool-size=32M", "--console"]
    with (root / "db.log").open("wb") as log:
        subprocess.run(base + ["--initialize-insecure"], **flags, stdout=log, stderr=log, check=True, timeout=90)
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            port = sock.getsockname()[1]
        if port <= 10240:
            raise RuntimeError("Expected an ephemeral test port")
        password = secrets.token_hex(24)
        setup = root / "setup.sql"
        setup.write_text(f"ALTER USER 'root'@'localhost' IDENTIFIED BY '{password}';\n", encoding="ascii")
        process = subprocess.Popen(
            base + ["--bind-address=127.0.0.1", f"--port={port}", f"--init-file={setup}"],
            **flags, stdout=log, stderr=log,
        )
        conn = None
        verified = False
        try:
            for _ in range(80):
                if process.poll() is not None:
                    raise RuntimeError("Temporary MySQL process exited")
                try:
                    conn = pymysql.connect(host="127.0.0.1", port=port, user="root", password=password,
                                           autocommit=True, connect_timeout=2)
                    break
                except pymysql.OperationalError:
                    time.sleep(0.4)
            if not conn:
                raise TimeoutError("Temporary MySQL did not start")
            with conn.cursor() as cursor:
                cursor.execute("SELECT @@datadir, @@port")
                directory, actual = cursor.fetchone()
                if Path(directory).resolve() != data or actual != port:
                    raise RuntimeError("Unexpected test instance")
                verified = True
            return run_tests(conn, port)
        finally:
            if conn:
                if verified:
                    try:
                        with conn.cursor() as cursor:
                            cursor.execute("SHUTDOWN")
                    except pymysql.Error:
                        pass
                conn.close()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.terminate()
                process.wait(timeout=10)


if __name__ == "__main__":
    binary = Path(sys.argv[1]).resolve(strict=True)
    if binary.name.lower() != "mysqld.exe":
        raise ValueError("Pass the path to mysqld.exe")
    with tempfile.TemporaryDirectory(prefix="y2w-mysql-") as folder:
        sys.exit(run(binary, Path(folder).resolve()))
