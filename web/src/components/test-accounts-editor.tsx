"use client";

import * as React from "react";

import { PlusIcon, Trash2Icon } from "lucide-react";

import { Button } from "@/components/ui/button";
import { Checkbox } from "@/components/ui/checkbox";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { Textarea } from "@/components/ui/textarea";
import type { TaskAccountSettings, TaskCredentialInput } from "@/lib/types";

export const MAIL_API_EXAMPLE = "https://mailbb.live/?action=restapi&address=example@mailbb.live";

export function emptyTestAccount(): TaskCredentialInput {
  return {
    label: "",
    target: "",
    username: "",
    email: "",
    phone: "",
    password: "",
    cookie: "",
    token: "",
    totp_secret: "",
    mail_api: "",
    notes: "",
  };
}

// hasIdentity mirrors the backend rule: label / scope / mail API / notes alone do not make an account.
export function testAccountHasIdentity(a: TaskCredentialInput): boolean {
  return [a.username, a.email, a.phone, a.password, a.cookie, a.token, a.totp_secret, a.headers].some(
    (v) => (v ?? "").trim() !== "",
  );
}

// cleanTestAccounts trims fields and drops rows left completely blank.
export function cleanTestAccounts(list: TaskCredentialInput[]): TaskCredentialInput[] {
  return list
    .map((a) => {
      const out: TaskCredentialInput = {};
      for (const [k, v] of Object.entries(a)) {
        const t = (v ?? "").trim();
        if (t !== "") out[k as keyof TaskCredentialInput] = t;
      }
      return out;
    })
    .filter((a) => Object.keys(a).length > 0);
}

function mailAPIForEmail(email: string): string {
  const e = email.trim();
  return e.includes("@") ? `https://mailbb.live/?action=restapi&address=${e}` : "";
}

// TestAccountsEditor is a controlled editor for task test accounts and sign-up settings;
// the parent decides when to submit.
export function TestAccountsEditor({
  value,
  onChange,
  settings,
  onSettingsChange,
  idPrefix = "acct",
  hideSignup = false,
  hideAdd = false,
}: {
  value: TaskCredentialInput[];
  onChange: (v: TaskCredentialInput[]) => void;
  settings: TaskAccountSettings;
  onSettingsChange: (v: TaskAccountSettings) => void;
  idPrefix?: string;
  hideSignup?: boolean; // the parent renders the sign-up settings itself
  hideAdd?: boolean; // single-row edit mode
}) {
  function update(i: number, patch: Partial<TaskCredentialInput>) {
    onChange(value.map((a, idx) => (idx === i ? { ...a, ...patch } : a)));
  }
  return (
    <div className="grid gap-4">
      {value.map((a, i) => {
        const p = `${idPrefix}-${i}`;
        const mailbb = (a.email ?? "").trim().toLowerCase().endsWith("@mailbb.live");
        return (
          // biome-ignore lint/suspicious/noArrayIndexKey: rows have no stable id; controlled by index
          <div key={i} className="grid gap-3 rounded-md border p-3">
            <div className="flex items-center gap-2">
              <span className="text-sm font-medium">Account #{i + 1}</span>
              <Input
                className="h-8 flex-1"
                placeholder="Label (optional), e.g. normal user / admin"
                value={a.label ?? ""}
                onChange={(e) => update(i, { label: e.target.value })}
              />
              <Button
                type="button"
                variant="ghost"
                size="icon"
                aria-label={`Remove account #${i + 1}`}
                onClick={() => onChange(value.filter((_, idx) => idx !== i))}
              >
                <Trash2Icon />
              </Button>
            </div>
            <div className="grid gap-3 sm:grid-cols-3">
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-username`}>Username</Label>
                <Input
                  id={`${p}-username`}
                  autoComplete="off"
                  value={a.username ?? ""}
                  onChange={(e) => update(i, { username: e.target.value })}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-email`}>Email</Label>
                <Input
                  id={`${p}-email`}
                  type="email"
                  autoComplete="off"
                  placeholder="user@mailbb.live"
                  value={a.email ?? ""}
                  onChange={(e) => update(i, { email: e.target.value })}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-phone`}>Phone</Label>
                <Input
                  id={`${p}-phone`}
                  type="tel"
                  autoComplete="off"
                  value={a.phone ?? ""}
                  onChange={(e) => update(i, { phone: e.target.value })}
                />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-password`}>Password</Label>
                <Input
                  id={`${p}-password`}
                  type="password"
                  autoComplete="new-password"
                  value={a.password ?? ""}
                  onChange={(e) => update(i, { password: e.target.value })}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-totp`}>2FA secret (Google Authenticator)</Label>
                <Input
                  id={`${p}-totp`}
                  type="password"
                  autoComplete="off"
                  placeholder="Base32 seed or otpauth://totp/..."
                  value={a.totp_secret ?? ""}
                  onChange={(e) => update(i, { totp_secret: e.target.value })}
                />
              </div>
            </div>
            <div className="grid gap-1.5">
              <Label htmlFor={`${p}-mail`}>Temp mail API (to read OTP)</Label>
              <div className="flex gap-2">
                <Input
                  id={`${p}-mail`}
                  className="flex-1"
                  placeholder="https://mailbb.live/?action=restapi&address=user@mailbb.live"
                  value={a.mail_api ?? ""}
                  onChange={(e) => update(i, { mail_api: e.target.value })}
                />
                {mailbb && !(a.mail_api ?? "").trim() && (
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => update(i, { mail_api: mailAPIForEmail(a.email ?? "") })}
                  >
                    Use email
                  </Button>
                )}
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-cookie`}>Cookie</Label>
                <Textarea
                  id={`${p}-cookie`}
                  className="min-h-16 font-mono text-xs"
                  placeholder="session=...; csrftoken=..."
                  value={a.cookie ?? ""}
                  onChange={(e) => update(i, { cookie: e.target.value })}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-token`}>Token</Label>
                <Textarea
                  id={`${p}-token`}
                  className="min-h-16 font-mono text-xs"
                  placeholder="Bearer / API token (raw value)"
                  value={a.token ?? ""}
                  onChange={(e) => update(i, { token: e.target.value })}
                />
              </div>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-target`}>Scope (optional)</Label>
                <Input
                  id={`${p}-target`}
                  placeholder="app.example.com"
                  value={a.target ?? ""}
                  onChange={(e) => update(i, { target: e.target.value })}
                />
              </div>
              <div className="grid gap-1.5">
                <Label htmlFor={`${p}-notes`}>Notes (optional)</Label>
                <Input
                  id={`${p}-notes`}
                  placeholder="Role, tenant, limits..."
                  value={a.notes ?? ""}
                  onChange={(e) => update(i, { notes: e.target.value })}
                />
              </div>
            </div>
          </div>
        );
      })}
      {!hideAdd && (
        <div>
          <Button type="button" variant="outline" size="sm" onClick={() => onChange([...value, emptyTestAccount()])}>
            <PlusIcon /> Add test account
          </Button>
        </div>
      )}

      {!hideSignup && (
        <div className="grid gap-3 rounded-md border border-dashed p-3">
          <label htmlFor={`${idPrefix}-allow-signup`} className="flex items-center gap-2 text-sm font-medium">
            <Checkbox
              id={`${idPrefix}-allow-signup`}
              checked={settings.allow_signup}
              onCheckedChange={(v) => onSettingsChange({ ...settings, allow_signup: !!v })}
            />
            Allow the agent to create new test accounts
          </label>
          <div className="grid gap-1.5">
            <Label htmlFor={`${idPrefix}-signup-mail`}>Temp mail API for sign-up (optional)</Label>
            <Input
              id={`${idPrefix}-signup-mail`}
              placeholder={MAIL_API_EXAMPLE}
              value={settings.signup_mail_api}
              onChange={(e) =>
                onSettingsChange({
                  signup_mail_api: e.target.value,
                  allow_signup: settings.allow_signup || e.target.value.trim() !== "",
                })
              }
            />
            <p className="text-muted-foreground text-xs">
              The address in the URL is only an example: the agent may register with any name on the same mail domain
              (e.g. qa-123@mailbb.live), read its OTP through this API, and save the new account for other workers.
              Without a mail API it may sign up with any email but cannot read verification mail.
            </p>
          </div>
        </div>
      )}
    </div>
  );
}
