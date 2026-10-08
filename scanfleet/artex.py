"""Thin ARTEX HTTP client: just the endpoints the fleet runner needs."""

import json
import os
import time

import requests


class ArtexError(RuntimeError):
    pass


class Artex:
    def __init__(self, base_url, username="ARTEX", password=None, timeout=60):
        self.base = base_url.rstrip("/")
        self.username = username
        self.password = password
        self.timeout = timeout
        self.token = None
        self.s = requests.Session()

    # ---- plumbing -------------------------------------------------------
    def login(self):
        if not self.password:
            raise ArtexError(
                "no password: set ARTEX_PASSWORD, or put it in scanfleet/.secret"
            )
        r = self.s.post(
            f"{self.base}/api/auth/login",
            json={"username": self.username, "password": self.password},
            timeout=self.timeout,
        )
        if r.status_code != 200:
            raise ArtexError(f"login failed: HTTP {r.status_code} {r.text[:200]}")
        self.token = r.json().get("token")
        if not self.token:
            raise ArtexError("login returned no token")
        return self.token

    def _req(self, method, path, **kw):
        if self.token is None:
            self.login()
        url = f"{self.base}{path}"
        headers = kw.pop("headers", {})
        headers["Authorization"] = f"Bearer {self.token}"
        for attempt in range(3):
            r = self.s.request(method, url, headers=headers, timeout=self.timeout, **kw)
            if r.status_code == 401 and attempt == 0:
                self.login()  # token expired mid-run
                headers["Authorization"] = f"Bearer {self.token}"
                continue
            if r.status_code >= 500 and attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise ArtexError(f"{method} {path} -> HTTP {r.status_code}: {r.text[:300]}")
            return r.json() if r.content else None
        raise ArtexError(f"{method} {path} failed after retries")

    # ---- settings -------------------------------------------------------
    def get_settings(self):
        return self._req("GET", "/api/settings")

    def set_concurrency(self, enabled, limit):
        return self._req(
            "PUT", "/api/settings",
            json={"task_concurrency_enabled": enabled, "task_concurrency_limit": limit},
        )

    # ---- companies ------------------------------------------------------
    def list_companies(self):
        out = self._req("GET", "/api/companies")
        return out if isinstance(out, list) else (out or {}).get("companies", []) or []

    def create_company(self, name):
        return self._req("POST", "/api/companies", json={"name": name})

    def add_company_scope(self, company_id, kind, value):
        return self._req(
            "POST", f"/api/companies/{company_id}/scope",
            json={"kind": kind, "value": value},
        )

    # ---- task categories -------------------------------------------------
    def list_categories(self):
        out = self._req("GET", "/api/task-categories")
        return out if isinstance(out, list) else (out or {}).get("categories", []) or []

    def create_category(self, name):
        return self._req("POST", "/api/task-categories", json={"name": name})

    # ---- tasks ----------------------------------------------------------
    def list_tasks(self):
        out = self._req("GET", "/api/tasks")
        return out if isinstance(out, list) else (out or {}).get("tasks", []) or []

    def create_task(self, name, description, goal, category_id=None,
                    timeout_seconds=0, plan_heartbeat_seconds=0, company_ids=None):
        body = {
            "name": name,
            "description": description,
            "goal": goal,
            "timeout_seconds": int(timeout_seconds),
            "plan_heartbeat_seconds": int(plan_heartbeat_seconds),
        }
        if category_id:
            body["category_id"] = int(category_id)
        if company_ids:
            body["company_ids"] = [int(c) for c in company_ids]
        return self._req("POST", "/api/tasks", json=body)

    def get_task(self, task_id):
        return self._req("GET", f"/api/tasks/{task_id}")

    def control(self, task_id, action):
        """action is 'pause' or 'resume'. A pause/resume pair re-triggers the
        engine for a task that holds a concurrency slot but never started."""
        return self._req("POST", f"/api/tasks/{task_id}/control", json={"action": action})

    def insert_assets(self, task_id, assets):
        """Bulk-insert assets. Passing task_id also derives the task's scope,
        so subdomains inserted here become the task's authorised boundary.

        The endpoint answers 200 with a per-item {results, errors} body, so a
        rejected asset is NOT an HTTP error. Returning the error list lets the
        caller notice a subdomain that never made it into the task's scope.
        """
        out = self._req(
            "POST", "/api/assets",
            json={"task_id": int(task_id), "assets": assets},
        ) or {}
        return out.get("errors") or []


def load_password(cfg_dir):
    pw = os.environ.get("ARTEX_PASSWORD")
    if pw:
        return pw.strip()
    secret = os.path.join(cfg_dir, ".secret")
    if os.path.exists(secret):
        return open(secret, encoding="utf-8").read().strip()
    return None
