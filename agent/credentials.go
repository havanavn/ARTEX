package agent

import (
	"fmt"
	"strings"

	"github.com/Autumn-27/artex/db"
)

// taskCredentialBlock renders the task's test accounts (task_credentials) and
// sign-up settings (task_account_settings) as a block appended to the
// planner/worker system prompt.
//
// The worker executes, so it gets the real values. The planner only decides
// directions, so it gets the inventory — which accounts exist, where they apply,
// what material they carry — never the secrets. Empty string when the task has
// neither accounts nor sign-up settings, so the prompt is untouched otherwise.
func taskCredentialBlock(ts *db.ExplorationStore, withValues bool) string {
	if ts == nil {
		return ""
	}
	rows, err := ts.ListTaskCredentials()
	if err != nil {
		rows = nil
	}
	settings, _ := ts.TaskAccountSettings()
	signup := settings.AllowSignup || settings.SignupMailAPI != ""
	if len(rows) == 0 && !signup {
		return ""
	}
	var b strings.Builder
	if withValues {
		b.WriteString("\n\n[Test accounts (supplied by the operator for this authorized test only)]:")
		if len(rows) > 0 {
			b.WriteString("\nWhen a target needs a logged-in session, use the accounts below; do not guess or brute-force accounts that were already given.")
			b.WriteString("\nAn account with a scope may only be used against targets in that scope; do not replay it elsewhere.")
			b.WriteString("\n\nAUTHENTICATION PROCEDURE — follow these steps in order for every authenticated request:")
			b.WriteString("\nStep 1 — Reuse the existing session: if the account has a cookie and/or token, send it on the first request (token → `Authorization: Bearer <token>`, or as-is if it already carries a scheme such as Bearer/Basic; cookie → `Cookie: <value>`; custom headers → each `Name: value` line as-is). Do NOT log in again while it works.")
			b.WriteString("\nStep 2 — Verify it with one cheap authenticated request (profile / account / \"me\" endpoint or a logged-in page). The session is EXPIRED / UNUSABLE only on evidence: 401/403, redirect to the login page, an explicit \"session expired / invalid token\" message, or an anonymous response where a logged-in one is expected. Try the token's refresh flow first if one exists.")
			b.WriteString("\nStep 3 — Log in with the credentials when there is no cookie/token or Step 2 proved it unusable: use username / email / phone + password on the target's own login form or API (or Basic auth).")
			b.WriteString("\n  - 2FA / authenticator prompt: call totp_code(credential=<account #>) for the current Google-Authenticator code; if it has < 5 s left, wait for the next window.")
			b.WriteString("\n  - OTP / magic link / verification by email: trigger the send, then call fetch_temp_mail(url=<the account's mail API>) and extract the newest code or link. An empty inbox means it has not arrived yet — wait ~5 s and retry (about 5 tries / 30 s).")
			b.WriteString("\n  - OTP required but the account has neither a 2FA secret nor a mail API (SMS, real mailbox): stop and tell the operator exactly which account and step is blocked; never invent a code or claim to be logged in.")
			b.WriteString("\nStep 4 — After a successful login, call update_test_account_session(credential=<account #>, cookie=..., token=...) with the fresh session so other workers reuse it instead of logging in again.")
			b.WriteString("\nStep 5 — If login fails (wrong password, account locked/disabled, account does not exist) and sign-up is allowed below, create a new account (see sign-up section) instead of retrying or brute-forcing. Never brute-force or guess passwords of the supplied accounts.")
		}
		if signup {
			b.WriteString("\n\n[Account sign-up is allowed for this task]:")
			if settings.SignupMailAPI != "" {
				domain := db.MailAPIDomain(settings.SignupMailAPI)
				b.WriteString("\nSign-up temp-mail API template: " + settings.SignupMailAPI)
				if domain != "" {
					b.WriteString(fmt.Sprintf("\nTo create an account, pick a fresh address @%s (any local part, e.g. artex-<random>@%s), register it on the target, then read its inbox with fetch_temp_mail(address=<that address>) — or pass the full URL with the address substituted — to get the OTP / verification link.", domain, domain))
				} else {
					b.WriteString("\nTo create an account, register on the target and read OTP / verification mail through fetch_temp_mail with this API.")
				}
			} else {
				b.WriteString("\nNo sign-up mail API is configured: you may register with any email address, but you will not be able to read mail sent to it; prefer flows that do not need email verification.")
			}
			if len(rows) == 0 {
				b.WriteString("\nNo existing account was supplied: if a target needs authentication, create a test account first.")
			} else {
				b.WriteString("\nYou may create additional accounts when a test needs them (e.g. a second user for IDOR / access-control checks).")
			}
			b.WriteString("\nSign-up procedure: (1) check the accounts listed here first — reuse one if it fits; (2) choose a fresh address on the sign-up mail domain; (3) register on the target with a strong random password; (4) read the verification code / link with fetch_temp_mail(address=<new address>) and complete verification; (5) log in and capture the session cookie/token.")
			b.WriteString("\nAfter a successful sign-up, ALWAYS call save_test_account with the email/username/password (and cookie/token/mail API if any) so other workers reuse it instead of registering again. Check the accounts listed here before creating a new one.")
		}
		b.WriteString("\nDiscipline: account data is sensitive — in facts / findings / reports, refer to accounts by their # / label and use placeholders (e.g. <account #1 password>) instead of real passwords, tokens and cookies.")
	} else {
		b.WriteString("\n\n[Test accounts (values are visible to workers only)]:")
		if len(rows) > 0 {
			b.WriteString("\nThis task already has the login material below; you can plan authenticated directions (admin panel, access control, API auth, IDOR between accounts) without first dispatching an intent to obtain credentials. In intents, write \"use test account #N\" — never repeat the values.")
		}
		if signup {
			b.WriteString("\nWorkers are allowed to sign up new test accounts on the target")
			if settings.SignupMailAPI != "" {
				b.WriteString(" with a temp-mail inbox (OTP / verification readable)")
			}
			b.WriteString("; plan it when an authenticated surface needs an account (or a second one) that is not listed.")
		}
	}
	for i, c := range rows {
		head := fmt.Sprintf("\nAccount #%d", i+1)
		if c.Label != "" {
			head += " \"" + c.Label + "\""
		}
		if c.Origin == db.CredentialOriginAgent {
			head += " (created by agent)"
		}
		if c.Target != "" {
			head += " | scope: " + c.Target
		}
		if !withValues {
			if kinds := c.Kinds(); len(kinds) > 0 {
				head += " | has: " + strings.Join(kinds, ", ")
			}
			b.WriteString(head)
			continue
		}
		b.WriteString(head)
		for _, f := range []struct{ name, val string }{
			{"username", c.Username}, {"email", c.Email}, {"phone", c.Phone},
			{"password", c.Password}, {"token", c.Token}, {"cookie", c.Cookie},
			{"mail API (OTP inbox)", c.MailAPI},
		} {
			if f.val != "" {
				b.WriteString("\n  - " + f.name + ": " + f.val)
			}
		}
		if c.TOTPSecret != "" {
			b.WriteString(fmt.Sprintf("\n  - 2FA: configured (Google Authenticator) — call totp_code(credential=%d)", i+1))
		}
		if c.Headers != "" {
			b.WriteString("\n  - custom headers:")
			for _, line := range strings.Split(c.Headers, "\n") {
				if line = strings.TrimSpace(line); line != "" {
					b.WriteString("\n      " + line)
				}
			}
		}
		if c.Notes != "" {
			b.WriteString("\n  - notes: " + c.Notes)
		}
	}
	return b.String()
}
