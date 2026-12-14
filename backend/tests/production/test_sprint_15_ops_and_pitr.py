"""
Sprint 15 Continuous Security Operations, PITR, Automated Backups,
Monitoring/Alerting, Secrets Management, Chaos & Sustained Load Tests.
"""

import json
import os
import subprocess
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.app.auth.security import create_access_token, ensure_user_with_role
from backend.app.main import app
from backend.app.ops.backup_restore import verify_backup
from backend.app.ops.backup_scheduler import (
    OffHostObjectStoreAdapter,
    backup_scheduler,
    decrypt_bytes,
)
from backend.app.ops.secrets_provider import (
    EnvSecretsProvider,
    SecretNotFoundError,
    VaultKV2SecretsProvider,
    redact_secret,
)
from backend.db.postgres import get_db, init_db


@pytest.mark.e2e
def test_postgres_real_wal_pitr_recovery_docker(tmp_path):
    """
    Genuine PostgreSQL 16 WAL-archiving + pg_basebackup + recovery_target_time PITR drill
    using two isolated ephemeral Docker containers (never touches localhost-postgres).
    """
    suffix = uuid.uuid4().hex[:6]
    c1 = f"bastionx-pitr-src-{suffix}"
    c2 = f"bastionx-pitr-rec-{suffix}"
    pwd = f"PitrPass_{suffix}"
    bkp_archive = tmp_path / "pitr_bundle"
    bkp_archive.mkdir(parents=True, exist_ok=True)

    try:
        # 1. Start isolated primary Postgres 16 with WAL archiving enabled
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                c1,
                "-e",
                f"POSTGRES_PASSWORD={pwd}",
                "postgres:16-alpine",
                "-c",
                "wal_level=replica",
                "-c",
                "archive_mode=on",
                "-c",
                "archive_command=mkdir -p /var/lib/postgresql/wal_archive && cp %p /var/lib/postgresql/wal_archive/%f",
                "-c",
                "max_wal_senders=4",
            ],
            check=True,
            capture_output=True,
            text=True,
        )
        for _ in range(40):
            if (
                subprocess.run(
                    ["docker", "exec", c1, "psql", "-U", "postgres", "-tAc", "SELECT 1"],
                    capture_output=True,
                ).returncode
                == 0
            ):
                break
            time.sleep(0.5)
        else:
            raise RuntimeError("Primary PITR Postgres did not become ready")

        def _psql(cname: str, sql: str) -> str:
            res = subprocess.run(
                ["docker", "exec", cname, "psql", "-U", "postgres", "-tAc", sql],
                check=True,
                capture_output=True,
                text=True,
            )
            return res.stdout.strip()

        # 2. Take base backup BEFORE writes
        subprocess.run(
            ["docker", "exec", c1, "pg_basebackup", "-U", "postgres", "-D", "/tmp/basebackup", "-Ft", "-z", "-Xs"],
            check=True,
            capture_output=True,
        )

        # 3. Write 'before_pitr', switch WAL, record recovery target timestamp
        _psql(c1, "CREATE TABLE pitr_events (id INT PRIMARY KEY, label TEXT NOT NULL);")
        _psql(c1, "INSERT INTO pitr_events (id, label) VALUES (1, 'before_pitr');")
        _psql(c1, "SELECT pg_switch_wal();")
        target_ts = _psql(c1, "SELECT clock_timestamp()::text;")
        time.sleep(1.2)

        # 4. Write 'after_pitr' AFTER target_ts and archive WAL
        _psql(c1, "INSERT INTO pitr_events (id, label) VALUES (2, 'after_pitr');")
        _psql(c1, "SELECT pg_switch_wal();")
        time.sleep(0.5)

        # Copy basebackup and wal_archive out to host temp dir, then stop c1
        subprocess.run(
            ["docker", "cp", f"{c1}:/tmp/basebackup", str(bkp_archive / "basebackup")], check=True, capture_output=True
        )
        subprocess.run(
            ["docker", "cp", f"{c1}:/var/lib/postgresql/wal_archive", str(bkp_archive / "wal_archive")],
            check=True,
            capture_output=True,
        )
        subprocess.run(["docker", "rm", "-f", c1], check=True, capture_output=True)

        # 5. Start recovery Postgres container c2, restore basebackup + replay WAL to target_ts
        subprocess.run(
            [
                "docker",
                "run",
                "-d",
                "--name",
                c2,
                "--entrypoint",
                "sh",
                "postgres:16-alpine",
                "-c",
                "sleep 120",
            ],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["docker", "cp", str(bkp_archive / "basebackup"), f"{c2}:/basebackup"], check=True, capture_output=True
        )
        subprocess.run(
            ["docker", "cp", str(bkp_archive / "wal_archive"), f"{c2}:/wal_archive"], check=True, capture_output=True
        )

        rec_cmd = (
            "mkdir -p /pgdata && chmod 700 /pgdata && "
            "tar -xzf /basebackup/base.tar.gz -C /pgdata && "
            "mkdir -p /pgdata/pg_wal && "
            "tar -xzf /basebackup/pg_wal.tar.gz -C /pgdata/pg_wal && "
            "chown -R postgres:postgres /pgdata /wal_archive && "
            "touch /pgdata/recovery.signal && "
            "echo \"restore_command = 'cp /wal_archive/%f %p'\" >> /pgdata/postgresql.auto.conf && "
            f"echo \"recovery_target_time = '{target_ts}'\" >> /pgdata/postgresql.auto.conf && "
            "echo \"recovery_target_action = 'promote'\" >> /pgdata/postgresql.auto.conf && "
            "su-exec postgres pg_ctl -D /pgdata -l /tmp/pitr.log start"
        )
        subprocess.run(["docker", "exec", c2, "sh", "-c", rec_cmd], check=True, capture_output=True)

        for _ in range(30):
            if (
                subprocess.run(["docker", "exec", c2, "pg_isready", "-U", "postgres"], capture_output=True).returncode
                == 0
            ):
                break
            time.sleep(0.5)

        rows = _psql(c2, "SELECT id || ':' || label FROM pitr_events ORDER BY id;")
        assert "1:before_pitr" in rows
        assert "2:after_pitr" not in rows
    finally:
        subprocess.run(["docker", "rm", "-f", c1], capture_output=True)
        subprocess.run(["docker", "rm", "-f", c2], capture_output=True)


def test_offhost_encrypted_backup_scheduler_and_retention(tmp_path):
    init_db()
    store = OffHostObjectStoreAdapter(tmp_path / "s3_offhost", bucket="bastionx-prod")
    hmac_key = f"s15-hmac-{uuid.uuid4().hex[:8]}"
    enc_key = f"s15-enc-{uuid.uuid4().hex[:8]}"

    db = next(get_db())
    active_engine = db.get_bind()
    try:
        r1 = backup_scheduler.run_scheduled_backup(
            engine=active_engine,
            staging_dir=tmp_path / "staging",
            offhost_store=store,
            hmac_key=hmac_key,
            encryption_key=enc_key,
            db_audit=db,
            retention_keep=2,
        )
        assert r1["status"] == "SUCCEEDED"

        enc_bytes = store.get_object(r1["object_key"])
        assert enc_bytes.startswith(b"BXENC1")
        dec_bytes = decrypt_bytes(enc_bytes, enc_key)
        dec_file = tmp_path / "decrypted.json.gz"
        dec_file.write_bytes(dec_bytes)
        meta_file = tmp_path / "decrypted.meta.json"
        meta_file.write_bytes(store.get_object(r1["meta_key"]))
        assert verify_backup(dec_file, hmac_key=hmac_key)["verified"] is True

        # Wrong encryption key fails MAC verification
        with pytest.raises(ValueError):
            decrypt_bytes(enc_bytes, "wrong-key")

        # Run 2 more backups with retention_keep=2 -> last_known_good_key preserved & total <= 2
        r2 = backup_scheduler.run_scheduled_backup(
            engine=active_engine,
            staging_dir=tmp_path / "staging",
            offhost_store=store,
            hmac_key=hmac_key,
            encryption_key=enc_key,
            retention_keep=2,
        )
        r3 = backup_scheduler.run_scheduled_backup(
            engine=active_engine,
            staging_dir=tmp_path / "staging",
            offhost_store=store,
            hmac_key=hmac_key,
            encryption_key=enc_key,
            retention_keep=2,
        )
        objs = [k for k in store.list_objects("postgres/") if k.endswith(".enc")]
        assert len(objs) <= 2
        assert r3["object_key"] in objs or r2["object_key"] in objs
        m = backup_scheduler.get_metrics()
        assert m["total_backups_succeeded"] >= 3
        assert m["last_backup_age_seconds"] is not None
    finally:
        db.close()


def test_prometheus_metrics_alert_webhook_and_ops_incidents():
    with TestClient(app) as client:
        # 1. Prometheus /metrics scrape
        m = client.get("/metrics")
        assert m.status_code == 200
        assert "bastionx_up 1" in m.text
        assert "bastionx_db_up 1" in m.text
        assert "bastionx_outbox_backlog" in m.text

        # 2. Alertmanager firing -> resolved webhook
        wh_fire = client.post(
            "/api/v1/ops/alerts/webhook",
            json={"alerts": [{"status": "firing", "labels": {"alertname": "BastionXTestAlert", "severity": "high"}}]},
        )
        assert wh_fire.status_code == 200 and wh_fire.json()["open_incidents"] >= 1

        wh_res = client.post(
            "/api/v1/ops/alerts/webhook",
            json={"alerts": [{"status": "resolved", "labels": {"alertname": "BastionXTestAlert", "severity": "high"}}]},
        )
        assert wh_res.status_code == 200

        # 3. RBAC on operational incidents
        db = next(get_db())
        suffix = uuid.uuid4().hex[:6]
        adm_u = f"s15_adm_{suffix}"
        view_u = f"s15_view_{suffix}"
        try:
            adm_user = ensure_user_with_role(db, adm_u, f"{adm_u}@bastionx.local", "Sprint15Ops!1", "ADMIN")
            view_user = ensure_user_with_role(db, view_u, f"{view_u}@bastionx.local", "Sprint15Ops!1", "VIEWER")
            adm_tok = create_access_token(str(adm_user.user_id), adm_u, ["ADMIN"])
            view_tok = create_access_token(str(view_user.user_id), view_u, ["VIEWER"])
        finally:
            db.close()
        adm_h = {"Authorization": f"Bearer {adm_tok}"}
        view_h = {"Authorization": f"Bearer {view_tok}"}

        assert (
            client.post(
                "/api/v1/ops/incidents",
                json={"title": "Viewer test", "severity": "LOW", "runbook_ref": "RB-1"},
                headers=view_h,
            ).status_code
            == 403
        )
        inc = client.post(
            "/api/v1/ops/incidents",
            json={
                "title": "Postgres pool spike",
                "severity": "HIGH",
                "runbook_ref": "INCIDENT_RESPONSE_RUNBOOKS.md#pg",
            },
            headers=adm_h,
        )
        assert inc.status_code == 200
        inc_id = inc.json()["incident_id"]
        assert client.post(f"/api/v1/ops/incidents/{inc_id}/resolve", headers=adm_h).status_code == 200


def test_secrets_provider_env_and_vault_fail_closed():
    assert redact_secret("super-secret-value") == "su***ue"
    assert redact_secret(None) == "[UNSET]"

    env_p = EnvSecretsProvider()
    with pytest.raises(SecretNotFoundError):
        env_p.get_secret("DEFINITELY_MISSING_SECRET_XYZ", required=True)

    # Local Vault KV v2 HTTP test server (testing retrieval, 403, rotation, and outage)
    state = {"secret": "v1-secret-value", "deny": False}

    class _VaultHandler(BaseHTTPRequestHandler):
        def do_GET(self):
            if state["deny"]:
                self.send_response(403)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps({"data": {"data": {"BASTIONX_AUTH_SECRET": state["secret"]}}}).encode())

        def log_message(self, *args):
            return

    srv = HTTPServer(("127.0.0.1", 0), _VaultHandler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    try:
        vp = VaultKV2SecretsProvider(vault_addr=f"http://127.0.0.1:{port}", vault_token="root-test-tok")
        assert vp.get_secret("BASTIONX_AUTH_SECRET") == "v1-secret-value"
        # Rotation via refresh()
        state["secret"] = "v2-rotated-value"
        vp.refresh()
        assert vp.get_secret("BASTIONX_AUTH_SECRET") == "v2-rotated-value"
        # Auth denial fails closed
        state["deny"] = True
        with pytest.raises(SecretNotFoundError):
            vp.refresh()
    finally:
        srv.shutdown()
        srv.server_close()

    # Provider outage fails closed
    down_vp = VaultKV2SecretsProvider(vault_addr=f"http://127.0.0.1:{port}", vault_token="tok", timeout_s=0.3)
    with pytest.raises(SecretNotFoundError):
        down_vp.get_secret("BASTIONX_AUTH_SECRET")


@pytest.mark.e2e
def test_sustained_mixed_load_and_chaos_resilience():
    init_db()
    suffix = uuid.uuid4().hex[:6]
    secret = f"s15-chaos-secret-{suffix}-0123456789"
    uname = f"s15_chaos_{suffix}"
    db = next(get_db())
    try:
        ensure_user_with_role(db, uname, f"{uname}@bastionx.local", "Sprint15Chaos!1", "ANALYST")
    finally:
        db.close()

    p1 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8061"],
        env={**os.environ, "BASTIONX_INSTANCE_ID": "chaos-1", "BASTIONX_AUTH_SECRET": secret},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    p2 = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "backend.app.main:app", "--host", "127.0.0.1", "--port", "8062"],
        env={**os.environ, "BASTIONX_INSTANCE_ID": "chaos-2", "BASTIONX_AUTH_SECRET": secret},
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        for u in ("http://127.0.0.1:8061", "http://127.0.0.1:8062"):
            for _ in range(40):
                try:
                    if httpx.get(f"{u}/api/v1/health/ready", timeout=1.5).status_code == 200:
                        break
                except Exception:
                    pass
                time.sleep(0.3)

        tok = httpx.post(
            "http://127.0.0.1:8061/api/v1/auth/login", json={"username": uname, "password": "Sprint15Chaos!1"}
        ).json()["access_token"]
        hdrs = {"Authorization": f"Bearer {tok}"}

        # 100 mixed concurrent requests across both instances
        latencies: list[float] = []

        def _mixed(i: int) -> int:
            base = "http://127.0.0.1:8061" if i % 2 == 0 else "http://127.0.0.1:8062"
            path = ["/api/v1/health/ready", "/api/v1/distributed/metrics", "/api/v1/ops/incidents", "/metrics"][i % 4]
            t0 = time.perf_counter()
            r = httpx.get(f"{base}{path}", headers=hdrs, timeout=10.0)
            latencies.append((time.perf_counter() - t0) * 1000.0)
            return r.status_code

        t_start = time.perf_counter()
        with ThreadPoolExecutor(max_workers=25) as pool:
            codes = list(pool.map(_mixed, range(100)))
        dur = time.perf_counter() - t_start
        assert sum(1 for c in codes if c != 200) == 0
        latencies.sort()
        print(
            f"S15_MIXED_LOAD n=100 errs=0 rps={100 / dur:.1f} "
            f"p50={latencies[50]:.1f}ms p95={latencies[94]:.1f}ms p99={latencies[98]:.1f}ms"
        )

        # Chaos: terminate instance 2, verify instance 1 continues serving
        p2.terminate()
        p2.wait(timeout=5)
        assert httpx.get("http://127.0.0.1:8061/api/v1/health/ready", timeout=3.0).status_code == 200
    finally:
        for p in (p1, p2):
            p.terminate()
        for p in (p1, p2):
            try:
                p.wait(timeout=5)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait(timeout=3)
