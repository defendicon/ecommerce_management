"""Private CLI-only smoke test from a trusted local v16 database backup."""
import argparse
import gzip
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

APP = Path(__file__).resolve().parents[1]
SITE = "ec-stage.localhost"


def prepare(bench, backup, root):
    if not (bench / "env/bin/python").is_file() or not (bench / "sites/apps.txt").is_file():
        raise SystemExit("Expected a Bench folder with env and sites.")
    if root.exists() or root.is_relative_to(bench):
        raise SystemExit("Use a new private staging directory outside the source bench.")
    if not backup.is_file() or not backup.name.endswith("-database.sql.gz"):
        raise SystemExit("Expected a local Frappe database.sql.gz backup.")
    for binary in ["redis-server", "gzip"]:
        if not shutil.which(binary):
            raise SystemExit(f"Missing {binary}")
    with gzip.open(backup) as stream:
        size = sum(len(chunk) for chunk in iter(lambda: stream.read(1024**2), b""))
    if not size or shutil.disk_usage(root.parent).free < size * 5 + 1024**3:
        raise SystemExit("Check backup or free disk space.")
    root.mkdir(mode=0o700)
    sites = root / "sites"
    sites.mkdir()
    (root / "logs").mkdir()
    (root / "config").mkdir()
    apps = (bench / "sites/apps.txt").read_text().splitlines()
    if "ecommerce_management" not in apps:
        apps.append("ecommerce_management")
    (sites / "apps.txt").write_text("\n".join(apps) + "\n")
    socket = root / "cache.sock"
    url = "unix://" + str(socket)
    settings = dict(pause_scheduler=1, mute_emails=1, disable_scheduler=1,
                    redis_cache=url+"?db=0", redis_queue=url+"?db=1",
                    redis_socketio=url+"?db=2", host_name="http://" + SITE)
    (sites / "common_site_config.json").write_text(json.dumps(settings))
    return sites, socket


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bench", type=Path)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--root", type=Path, default=Path.home() / "ec-stage-v16")
    args = parser.parse_args()
    os.umask(0o077)
    bench, backup, root = [x.resolve() for x in (args.bench, args.backup, args.root)]
    env = {k: os.environ[k] for k in ("HOME","PATH","LANG","USER","TERM") if k in os.environ}
    env.update(PYTHONPATH=str(APP), PYTHONDONTWRITEBYTECODE="1")
    py = str(bench / "env/bin/python")
    subprocess.run([py, "-c", "import frappe, erpnext, openpyxl; "
                    "assert frappe.__version__.startswith('16.') and erpnext.__version__.startswith('16.')"],
                   cwd=APP, env=env, check=True)
    subprocess.run([py, "-m", "unittest", "discover", "-s", "tests"], cwd=APP, env=env, check=True)
    sites, socket = prepare(bench, backup, root)
    redis = subprocess.Popen(["redis-server", "--port", "0", "--unixsocket", str(socket),
                              "--unixsocketperm", "700", "--save", "", "--appendonly", "no",
                              "--logfile", str(root / "redis.log")], cwd=root, env=env)
    try:
        for _ in range(100):
            if socket.is_socket() and redis.poll() is None:
                break
            time.sleep(.05)
        else:
            raise SystemExit("Private Redis failed. Check redis.log.")
        def run(*argv):
            subprocess.run([py, *argv], cwd=sites, env=env, check=True)
        def cli(*argv):
            run("-m", "frappe.utils.bench_helper", "frappe", *argv)
        run("-c", """
import frappe
frappe.init(site='ec-stage.localhost', new_site=True)
assert frappe.conf.pause_scheduler and frappe.conf.mute_emails
assert frappe.conf.redis_queue.startswith('unix://') and frappe.conf.redis_cache.startswith('unix://')
assert not frappe.conf.get('db_name')
""")
        print("Creating separate staging database. Enter MariaDB credentials only in this terminal.", flush=True)
        cli("new-site", SITE, "--source-sql", str(backup))
        test_config = json.loads((sites / SITE / "site_config.json").read_text())
        db = test_config["db_name"]
        for path in (bench / "sites").glob("*/site_config.json"):
            if db == json.loads(path.read_text()).get("db_name"):
                raise SystemExit("Database overlap. Stopping.")
        cli("--site", SITE, "list-apps")
        cli("--site", SITE, "install-app", "ecommerce_management")
        run("-c", """
import frappe
frappe.init(site='ec-stage.localhost')
frappe.connect()
try:
    assert frappe.conf.pause_scheduler and frappe.conf.mute_emails
    assert 'ecommerce_management' in frappe.get_installed_apps()
    for name in ['EC Shipment','EC Settings','EC Booking Review','EC Settlement','EC COD Line','EC Cutting Line']:
        assert frappe.get_meta(name).fields, name
        frappe.new_doc(name)
    for field in ('order','buyer','phone','cn','fee','terms'):
        assert frappe.get_meta('Sales Invoice').has_field('custom_ec_'+field), field
    assert frappe.db.exists('Report','EC COD Overview')
    assert frappe.db.exists('Workspace','Ecommerce Management')
    from ecommerce_management.ecommerce_management.report.ec_cod_overview.ec_cod_overview import execute
    execute()
    print('PASS: staging install, controllers, invoice fields, workspace and overview')
finally:
    frappe.db.rollback()
    frappe.destroy()
""")
    finally:
        redis.terminate()
        redis.wait(timeout=15)
        print("Private Redis stopped. Staging files and any created database remain for review.")


if __name__ == "__main__":
    main()
