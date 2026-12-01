"use client";

import * as React from "react";

import { PencilIcon, PlusIcon, Trash2Icon } from "lucide-react";
import { toast } from "sonner";

import { emptyTestAccount, TestAccountsEditor, testAccountHasIdentity } from "@/components/test-accounts-editor";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Spinner } from "@/components/ui/spinner";
import { api } from "@/lib/api";
import type { TaskAccountSettings, TaskCredential, TaskCredentialInput } from "@/lib/types";

const SECRET_KEYS = ["password", "token", "cookie", "totp_secret", "headers"] as const;

// toEditInput prefills the editor with the plain fields; secrets start empty (= keep current value).
function toEditInput(c: TaskCredential): TaskCredentialInput {
  return {
    ...emptyTestAccount(),
    label: c.label ?? "",
    target: c.target ?? "",
    username: c.username ?? "",
    email: c.email ?? "",
    phone: c.phone ?? "",
    mail_api: c.mail_api ?? "",
    notes: c.notes ?? "",
  };
}

// toPatch sends plain fields as-is (so they can be cleared) and secrets only when typed.
function toPatch(a: TaskCredentialInput): TaskCredentialInput {
  const out: TaskCredentialInput = {};
  for (const [k, v] of Object.entries(a)) {
    const key = k as keyof TaskCredentialInput;
    const t = (v ?? "").trim();
    if ((SECRET_KEYS as readonly string[]).includes(key)) {
      if (t !== "") out[key] = t;
    } else {
      out[key] = t;
    }
  }
  return out;
}

function Masked({ label, value }: { label: string; value?: string }) {
  if (!value) return null;
  return (
    <div className="flex gap-2 text-xs">
      <span className="text-muted-foreground w-24 shrink-0">{label}</span>
      <span className="font-mono break-all">{value}</span>
    </div>
  );
}

export function AccountsTab({ taskId }: { taskId: string }) {
  const [rows, setRows] = React.useState<TaskCredential[]>([]);
  const [settings, setSettings] = React.useState<TaskAccountSettings>({ signup_mail_api: "", allow_signup: false });
  const [loading, setLoading] = React.useState(true);
  const [drafts, setDrafts] = React.useState<TaskCredentialInput[]>([]);
  const [editing, setEditing] = React.useState<{ id: string; value: TaskCredentialInput } | null>(null);
  const [saving, setSaving] = React.useState(false);

  const load = React.useCallback(async () => {
    try {
      const r = await api.taskCredentials(taskId);
      setRows(r.credentials);
      setSettings(r.settings);
    } catch (e) {
      toast.error("Failed to load test accounts: " + (e as Error).message);
    } finally {
      setLoading(false);
    }
  }, [taskId]);

  React.useEffect(() => {
    void load();
  }, [load]);

  async function saveDrafts() {
    const list = drafts.map(toPatch).filter((a) => Object.values(a).some((v) => v !== ""));
    const bad = list.findIndex((a) => !testAccountHasIdentity(a));
    if (bad >= 0) {
      toast.error(`New account #${bad + 1} needs a username, email, phone, password, cookie, token or 2FA secret`);
      return;
    }
    setSaving(true);
    try {
      for (const a of list) await api.addTaskCredential(taskId, a);
      await api.updateTaskAccountSettings(taskId, {
        signup_mail_api: settings.signup_mail_api.trim(),
        allow_signup: settings.allow_signup || settings.signup_mail_api.trim() !== "",
      });
      toast.success("Saved — the next planner/worker round will use it");
      setDrafts([]);
      await load();
    } catch (e) {
      toast.error("Save failed: " + (e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function saveEdit() {
    if (!editing) return;
    setSaving(true);
    try {
      await api.updateTaskCredential(taskId, editing.id, toPatch(editing.value));
      toast.success("Account updated");
      setEditing(null);
      await load();
    } catch (e) {
      toast.error("Update failed: " + (e as Error).message);
    } finally {
      setSaving(false);
    }
  }

  async function remove(c: TaskCredential) {
    try {
      await api.deleteTaskCredential(taskId, c.id);
      toast.success("Account deleted");
      await load();
    } catch (e) {
      toast.error("Delete failed: " + (e as Error).message);
    }
  }

  if (loading) {
    return (
      <div className="flex justify-center p-8">
        <Spinner />
      </div>
    );
  }

  return (
    <div className="grid gap-4">
      {rows.length === 0 && <p className="text-muted-foreground text-sm">This task has no test accounts yet.</p>}
      {rows.map((c, i) =>
        editing?.id === c.id ? (
          <Card key={c.id}>
            <CardContent className="grid gap-3 pt-6">
              <p className="text-muted-foreground text-xs">
                Leave password / cookie / token / 2FA empty to keep the current value.
              </p>
              <TestAccountsEditor
                value={[editing.value]}
                onChange={(v) => (v.length === 0 ? setEditing(null) : setEditing({ id: c.id, value: v[0] }))}
                settings={settings}
                onSettingsChange={setSettings}
                idPrefix={`edit-${c.id}`}
                hideSignup
                hideAdd
              />
              <div className="flex justify-end gap-2">
                <Button variant="outline" onClick={() => setEditing(null)}>
                  Cancel
                </Button>
                <Button onClick={saveEdit} disabled={saving}>
                  {saving && <Spinner data-icon="inline-start" />}Save
                </Button>
              </div>
            </CardContent>
          </Card>
        ) : (
          <Card key={c.id}>
            <CardContent className="grid gap-2 pt-6">
              <div className="flex items-center gap-2">
                <span className="font-medium">
                  Account #{i + 1}
                  {c.label ? ` · ${c.label}` : ""}
                </span>
                {c.origin === "agent" && <Badge variant="secondary">created by agent</Badge>}
                {c.target && <Badge variant="outline">{c.target}</Badge>}
                <div className="ml-auto flex gap-1">
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Edit"
                    onClick={() => setEditing({ id: c.id, value: toEditInput(c) })}
                  >
                    <PencilIcon />
                  </Button>
                  <Button variant="ghost" size="icon" aria-label="Delete" onClick={() => void remove(c)}>
                    <Trash2Icon />
                  </Button>
                </div>
              </div>
              <Masked label="Username" value={c.username} />
              <Masked label="Email" value={c.email} />
              <Masked label="Phone" value={c.phone} />
              <Masked label="Password" value={c.password_mask} />
              <Masked label="2FA secret" value={c.totp_secret_mask} />
              <Masked label="Mail API" value={c.mail_api} />
              <Masked label="Cookie" value={c.cookie_mask} />
              <Masked label="Token" value={c.token_mask} />
              <Masked label="Headers" value={c.headers_mask} />
              <Masked label="Notes" value={c.notes} />
            </CardContent>
          </Card>
        ),
      )}

      <Card>
        <CardContent className="grid gap-3 pt-6">
          {drafts.length > 0 && (
            <TestAccountsEditor
              value={drafts}
              onChange={setDrafts}
              settings={settings}
              onSettingsChange={setSettings}
              idPrefix="new-acct"
              hideSignup
            />
          )}
          {drafts.length === 0 && (
            <div>
              <Button variant="outline" size="sm" onClick={() => setDrafts([emptyTestAccount()])}>
                <PlusIcon /> Add test account
              </Button>
            </div>
          )}
          <div className="grid gap-3 rounded-md border border-dashed p-3">
            <label htmlFor="tab-allow-signup" className="flex items-center gap-2 text-sm font-medium">
              <Checkbox
                id="tab-allow-signup"
                checked={settings.allow_signup}
                onCheckedChange={(v) => setSettings({ ...settings, allow_signup: !!v })}
              />
              Allow the agent to create new test accounts
            </label>
            <div className="grid gap-1.5">
              <Label htmlFor="tab-signup-mail">Temp mail API for sign-up</Label>
              <Input
                id="tab-signup-mail"
                placeholder="https://mailbb.live/?action=restapi&address=example@mailbb.live"
                value={settings.signup_mail_api}
                onChange={(e) => setSettings({ ...settings, signup_mail_api: e.target.value })}
              />
            </div>
          </div>
          <div className="flex justify-end">
            <Button onClick={saveDrafts} disabled={saving}>
              {saving && <Spinner data-icon="inline-start" />}Save
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}
