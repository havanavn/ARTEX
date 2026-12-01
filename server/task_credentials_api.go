// task_credentials_api.go: test accounts of a task — CRUD API for the UI and the
// worker tools that use them (fetch_temp_mail, totp_code, save_test_account).
//
// Security stance: secrets flow one way — into the DB (AES-GCM) and into the
// worker system prompt. They are never echoed back to the browser: list returns
// masked values + has_* flags; on edit an omitted field keeps its value and an
// explicit empty string clears it.
package server

import (
	"context"
	"encoding/json"
	"fmt"
	"io"
	"log"
	"net/http"
	"net/url"
	"strconv"
	"strings"
	"time"

	"github.com/Autumn-27/artex/agent"
	"github.com/Autumn-27/artex/db"
	actool "github.com/Autumn-27/norma/tool"
)

// logTaskCredentialChange records a change by id only — never the contents.
func logTaskCredentialChange(taskID, action string, credID int64) {
	log.Printf("[task %s] test account %s #%d", taskID, action, credID)
}

// TaskCredentialDTO is one account as returned to the UI (secrets masked).
type TaskCredentialDTO struct {
	ID            string   `json:"id"`
	Label         string   `json:"label,omitempty"`
	Target        string   `json:"target,omitempty"`
	Username      string   `json:"username,omitempty"`
	Email         string   `json:"email,omitempty"`
	Phone         string   `json:"phone,omitempty"`
	MailAPI       string   `json:"mail_api,omitempty"`
	Notes         string   `json:"notes,omitempty"`
	Origin        string   `json:"origin"`
	PasswordMask  string   `json:"password_mask,omitempty"`
	TokenMask     string   `json:"token_mask,omitempty"`
	CookieMask    string   `json:"cookie_mask,omitempty"`
	TOTPMask      string   `json:"totp_secret_mask,omitempty"`
	HeadersMask   string   `json:"headers_mask,omitempty"`
	HasPassword   bool     `json:"has_password"`
	HasToken      bool     `json:"has_token"`
	HasCookie     bool     `json:"has_cookie"`
	HasTOTPSecret bool     `json:"has_totp_secret"`
	HasHeaders    bool     `json:"has_headers"`
	Kinds         []string `json:"kinds"`
	TS            string   `json:"ts"`
}

func maskHeaders(raw string) string {
	var out []string
	for _, line := range strings.Split(raw, "\n") {
		line = strings.TrimSpace(line)
		if line == "" {
			continue
		}
		if name, val, ok := strings.Cut(line, ":"); ok {
			out = append(out, strings.TrimSpace(name)+": "+db.MaskSecret(strings.TrimSpace(val)))
			continue
		}
		out = append(out, db.MaskSecret(line))
	}
	return strings.Join(out, "\n")
}

func taskCredentialDTOs(in []db.TaskCredential) []TaskCredentialDTO {
	out := make([]TaskCredentialDTO, 0, len(in))
	for _, c := range in {
		out = append(out, TaskCredentialDTO{
			ID: strconv.FormatInt(c.ID, 10), Label: c.Label, Target: c.Target,
			Username: c.Username, Email: c.Email, Phone: c.Phone, MailAPI: c.MailAPI,
			Notes: c.Notes, Origin: c.Origin,
			PasswordMask: db.MaskSecret(c.Password), TokenMask: db.MaskSecret(c.Token),
			CookieMask: db.MaskSecret(c.Cookie), TOTPMask: db.MaskSecret(c.TOTPSecret),
			HeadersMask: maskHeaders(c.Headers),
			HasPassword: c.Password != "", HasToken: c.Token != "",
			HasCookie: c.Cookie != "", HasTOTPSecret: c.TOTPSecret != "",
			HasHeaders: c.Headers != "",
			Kinds:      c.Kinds(), TS: rfc3339(c.CreatedAt),
		})
	}
	return out
}

// taskCredentialInput is shared by task creation and add/edit. Pointer
// semantics: nil = keep, "" = clear, value = replace. On create nil means empty.
type taskCredentialInput struct {
	Label      *string `json:"label,omitempty"`
	Target     *string `json:"target,omitempty"`
	Username   *string `json:"username,omitempty"`
	Email      *string `json:"email,omitempty"`
	Phone      *string `json:"phone,omitempty"`
	Password   *string `json:"password,omitempty"`
	Token      *string `json:"token,omitempty"`
	Cookie     *string `json:"cookie,omitempty"`
	TOTPSecret *string `json:"totp_secret,omitempty"`
	Headers    *string `json:"headers,omitempty"`
	MailAPI    *string `json:"mail_api,omitempty"`
	Notes      *string `json:"notes,omitempty"`
}

func (in taskCredentialInput) apply(base db.TaskCredential) db.TaskCredential {
	for _, p := range []struct{ src, dst *string }{
		{in.Label, &base.Label}, {in.Target, &base.Target}, {in.Username, &base.Username},
		{in.Email, &base.Email}, {in.Phone, &base.Phone}, {in.Password, &base.Password},
		{in.Token, &base.Token}, {in.Cookie, &base.Cookie}, {in.TOTPSecret, &base.TOTPSecret},
		{in.Headers, &base.Headers}, {in.MailAPI, &base.MailAPI}, {in.Notes, &base.Notes},
	} {
		if p.src != nil {
			*p.dst = *p.src
		}
	}
	return base
}

// validateCreateAccounts checks the create-task payload before the task exists,
// so a bad account never leaves a half-created task behind.
func validateCreateAccounts(creds []taskCredentialInput, settings *db.TaskAccountSettings) ([]db.TaskCredential, error) {
	if len(creds) > db.MaxTaskCredentials {
		return nil, fmt.Errorf("at most %d test accounts per task", db.MaxTaskCredentials)
	}
	out := make([]db.TaskCredential, 0, len(creds))
	for i, in := range creds {
		c := in.apply(db.TaskCredential{})
		if err := c.Normalize(); err != nil {
			return nil, fmt.Errorf("test account #%d: %w", i+1, err)
		}
		out = append(out, c)
	}
	if settings != nil {
		if err := settings.Normalize(); err != nil {
			return nil, err
		}
	}
	if (len(out) > 0 || settings != nil) && !db.TaskCredentialKeyReady() {
		return nil, fmt.Errorf("test-account encryption key is not initialized")
	}
	return out, nil
}

func (s *Server) listTaskCredentials(w http.ResponseWriter, r *http.Request) {
	t, ok := s.m.Task(r.PathValue("id"))
	if !ok {
		writeErr(w, 404, "task not found")
		return
	}
	rows, err := t.Store.ListTaskCredentials()
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	settings, err := t.Store.TaskAccountSettings()
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"credentials": taskCredentialDTOs(rows), "settings": settings})
}

func (s *Server) addTaskCredential(w http.ResponseWriter, r *http.Request) {
	t, ok := s.m.Task(r.PathValue("id"))
	if !ok {
		writeErr(w, 404, "task not found")
		return
	}
	if !s.engine.beginTaskOperation(t.ID) {
		writeErr(w, 409, "task is being deleted")
		return
	}
	defer s.engine.decInflight(t.ID)
	var in taskCredentialInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeErr(w, 400, "invalid JSON")
		return
	}
	id, err := t.Store.AddTaskCredential(in.apply(db.TaskCredential{}))
	if err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	logTaskCredentialChange(t.ID, "added", id)
	writeJSON(w, 201, map[string]any{"id": strconv.FormatInt(id, 10)})
}

func (s *Server) editTaskCredential(w http.ResponseWriter, r *http.Request) {
	t, ok := s.m.Task(r.PathValue("id"))
	if !ok {
		writeErr(w, 404, "task not found")
		return
	}
	cid, err := strconv.ParseInt(r.PathValue("cid"), 10, 64)
	if err != nil || cid <= 0 {
		writeErr(w, 400, "invalid credential id")
		return
	}
	if !s.engine.beginTaskOperation(t.ID) {
		writeErr(w, 409, "task is being deleted")
		return
	}
	defer s.engine.decInflight(t.ID)
	var in taskCredentialInput
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeErr(w, 400, "invalid JSON")
		return
	}
	rows, err := t.Store.ListTaskCredentials()
	if err != nil {
		writeErr(w, 500, err.Error())
		return
	}
	for _, c := range rows {
		if c.ID == cid {
			if err := t.Store.UpdateTaskCredential(cid, in.apply(c)); err != nil {
				writeErr(w, 400, err.Error())
				return
			}
			logTaskCredentialChange(t.ID, "updated", cid)
			writeJSON(w, 200, map[string]any{"ok": true})
			return
		}
	}
	writeErr(w, 404, "credential not found")
}

func (s *Server) deleteTaskCredential(w http.ResponseWriter, r *http.Request) {
	t, ok := s.m.Task(r.PathValue("id"))
	if !ok {
		writeErr(w, 404, "task not found")
		return
	}
	cid, err := strconv.ParseInt(r.PathValue("cid"), 10, 64)
	if err != nil || cid <= 0 {
		writeErr(w, 400, "invalid credential id")
		return
	}
	if !s.engine.beginTaskOperation(t.ID) {
		writeErr(w, 409, "task is being deleted")
		return
	}
	defer s.engine.decInflight(t.ID)
	if err := t.Store.DeleteTaskCredential(cid); err != nil {
		writeErr(w, 404, err.Error())
		return
	}
	logTaskCredentialChange(t.ID, "deleted", cid)
	writeJSON(w, 200, map[string]any{"ok": true})
}

func (s *Server) putTaskAccountSettings(w http.ResponseWriter, r *http.Request) {
	t, ok := s.m.Task(r.PathValue("id"))
	if !ok {
		writeErr(w, 404, "task not found")
		return
	}
	if !s.engine.beginTaskOperation(t.ID) {
		writeErr(w, 409, "task is being deleted")
		return
	}
	defer s.engine.decInflight(t.ID)
	var in db.TaskAccountSettings
	if err := json.NewDecoder(r.Body).Decode(&in); err != nil {
		writeErr(w, 400, "invalid JSON")
		return
	}
	if err := t.Store.SetTaskAccountSettings(in); err != nil {
		writeErr(w, 400, err.Error())
		return
	}
	writeJSON(w, 200, map[string]any{"ok": true})
}

// ---- worker tools ----

// accountToolKeys are the test-account tools, bound to the worker by default.
var accountToolKeys = []string{"fetch_temp_mail", "totp_code", "save_test_account", "update_test_account_session"}

func (s *Server) accountTools() []actool.CoreTool {
	return []actool.CoreTool{s.fetchTempMailTool(), s.totpCodeTool(), s.saveTestAccountTool(), s.updateTestAccountSessionTool()}
}

// seedAccountTools seeds the account tools into the tools table bound to the
// worker (first-insert only, user edits survive restarts).
func (s *Server) seedAccountTools() {
	workerAgents, _ := json.Marshal([]string{"worker"})
	for _, t := range s.accountTools() {
		schema, _ := json.Marshal(t.InputSchema())
		if err := s.m.PG().SeedTool(t.Name(), t.Description(), schema, workerAgents); err != nil {
			log.Printf("[tools] seed %s: %v", t.Name(), err)
		}
	}
}

// runTaskStore resolves the calling run's exploration store.
func (s *Server) runTaskStore(ctx context.Context) (*db.ExplorationStore, error) {
	ri := agent.RunInfoFrom(ctx)
	if ri.ExplorationID <= 0 || s.m.pg == nil {
		return nil, fmt.Errorf("this tool only works inside a task run")
	}
	return s.m.pg.Exploration(ri.ExplorationID), nil
}

const tempMailMaxBody = 64 << 10

func (s *Server) fetchTempMailTool() actool.CoreTool {
	return roTool("fetch_temp_mail",
		"Read a temp-mail inbox through the task's configured mail API (to get OTP codes / verification links for test accounts).\n"+
			"Pass either url (an account's mail API, or the sign-up template with the address replaced by your new address) or address (an email: resolved from the matching account's mail API, or from the sign-up template's mail domain).\n"+
			"Only mail APIs configured on this task are reachable. Empty result = mail not arrived yet: wait a few seconds and retry (about 5 tries / 30 s).",
		objSchema(map[string]any{
			"url":     strParam("Full mail API URL, e.g. https://mailbb.live/?action=restapi&address=user@mailbb.live"),
			"address": strParam("Email address whose inbox to read (alternative to url)"),
		}),
		func(ctx context.Context, in json.RawMessage) (actool.Result, error) {
			var a struct{ URL, Address string }
			_ = json.Unmarshal(in, &a)
			ts, err := s.runTaskStore(ctx)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			creds, err := ts.ListTaskCredentials()
			if err != nil {
				return actool.Errorf("read accounts: " + err.Error()), nil
			}
			settings, _ := ts.TaskAccountSettings()
			target := strings.TrimSpace(a.URL)
			if target == "" {
				addr := strings.TrimSpace(a.Address)
				if addr == "" {
					return actool.Errorf("pass url or address"), nil
				}
				for _, c := range creds {
					if c.MailAPI != "" && (strings.EqualFold(c.Email, addr) || strings.EqualFold(c.Username, addr)) {
						target = c.MailAPI
						break
					}
				}
				if target == "" && settings.SignupMailAPI != "" {
					if target, err = db.MailAPIForAddress(settings.SignupMailAPI, addr); err != nil {
						return actool.Errorf(err.Error()), nil
					}
				}
				if target == "" {
					return actool.Errorf("no mail API configured for " + addr), nil
				}
			}
			allowed := settings.SignupMailAPI != "" && db.MailAPIMatches(settings.SignupMailAPI, target, true)
			for _, c := range creds {
				if !allowed && c.MailAPI != "" && db.MailAPIMatches(c.MailAPI, target, false) {
					allowed = true
				}
			}
			if !allowed {
				return actool.Errorf("url does not match any mail API configured on this task"), nil
			}
			body, status, err := s.httpGetLimited(ctx, target)
			if err != nil {
				return actool.Errorf("fetch failed: " + err.Error()), nil
			}
			return jsonResult(map[string]any{"url": target, "status": status, "body": body})
		})
}

// httpGetLimited fetches a mail API through the global egress proxy (when set),
// with a timeout and a body cap.
func (s *Server) httpGetLimited(ctx context.Context, target string) (string, int, error) {
	tr := http.DefaultTransport.(*http.Transport).Clone()
	if p := s.m.GlobalProxy(); p != "" {
		if pu, err := url.Parse(p); err == nil {
			tr.Proxy = http.ProxyURL(pu)
		}
	}
	client := &http.Client{Timeout: 20 * time.Second, Transport: tr,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse }}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, target, nil)
	if err != nil {
		return "", 0, err
	}
	req.Header.Set("Accept", "application/json, text/plain, */*")
	resp, err := client.Do(req)
	if err != nil {
		return "", 0, err
	}
	defer resp.Body.Close()
	raw, err := io.ReadAll(io.LimitReader(resp.Body, tempMailMaxBody+1))
	if err != nil {
		return "", resp.StatusCode, err
	}
	body := string(raw)
	if len(raw) > tempMailMaxBody {
		body = string(raw[:tempMailMaxBody]) + "\n…[truncated]"
	}
	return body, resp.StatusCode, nil
}

func (s *Server) totpCodeTool() actool.CoreTool {
	return roTool("totp_code",
		"Generate the current 2FA code (TOTP, Google Authenticator format) for a test account.\n"+
			"Pass credential = the account # shown in your system prompt (1-based). Returns the code and seconds left in its window; if fewer than 5 s remain, call again after the window rolls over.",
		objSchema(map[string]any{
			"credential": map[string]any{"type": "integer", "description": "Account # from the test-account list (1-based)"},
		}, "credential"),
		func(ctx context.Context, in json.RawMessage) (actool.Result, error) {
			var a struct {
				Credential int `json:"credential"`
			}
			_ = json.Unmarshal(in, &a)
			ts, err := s.runTaskStore(ctx)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			creds, err := ts.ListTaskCredentials()
			if err != nil {
				return actool.Errorf("read accounts: " + err.Error()), nil
			}
			if a.Credential < 1 || a.Credential > len(creds) {
				return actool.Errorf(fmt.Sprintf("account #%d does not exist (this task has %d)", a.Credential, len(creds))), nil
			}
			c := creds[a.Credential-1]
			if c.TOTPSecret == "" {
				return actool.Errorf(fmt.Sprintf("account #%d has no 2FA secret configured", a.Credential)), nil
			}
			p, err := db.ParseTOTPSecret(c.TOTPSecret)
			if err != nil {
				return actool.Errorf("invalid 2FA secret: " + err.Error()), nil
			}
			code, left := p.Code(time.Now())
			return jsonResult(map[string]any{"code": code, "seconds_left": left, "digits": p.Digits, "period": p.Period})
		})
}

func (s *Server) saveTestAccountTool() actool.CoreTool {
	return wrTool("save_test_account",
		"Save a test account you just created (signed up) on the target, so other workers reuse it instead of registering again.\n"+
			"Fill what you have: email / username / phone, password, and cookie / token / mail_api (the inbox URL for its email) / totp_secret if set up. Only call after the sign-up actually succeeded.",
		objSchema(map[string]any{
			"label":       strParam("Short name, e.g. \"signup user A\""),
			"target":      strParam("Where it applies, e.g. app.example.com"),
			"username":    strParam("Username"),
			"email":       strParam("Email"),
			"phone":       strParam("Phone number"),
			"password":    strParam("Password"),
			"cookie":      strParam("Session cookie (k=v; k2=v2)"),
			"token":       strParam("Bearer / API token"),
			"totp_secret": strParam("2FA base32 seed or otpauth:// URI, if you enabled 2FA"),
			"mail_api":    strParam("Temp-mail API URL for this account's inbox"),
			"notes":       strParam("Notes, e.g. role / how it was created"),
		}),
		func(ctx context.Context, in json.RawMessage) (actool.Result, error) {
			var c db.TaskCredential
			if err := json.Unmarshal(in, &c); err != nil {
				return actool.Errorf("invalid input"), nil
			}
			c.ID, c.Headers, c.Origin = 0, "", db.CredentialOriginAgent
			ts, err := s.runTaskStore(ctx)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			settings, _ := ts.TaskAccountSettings()
			if !settings.AllowSignup && settings.SignupMailAPI == "" {
				return actool.Errorf("account sign-up is not enabled for this task"), nil
			}
			if c.MailAPI != "" && (settings.SignupMailAPI == "" || !db.MailAPIMatches(settings.SignupMailAPI, c.MailAPI, true)) {
				return actool.Errorf("mail_api must follow this task's sign-up mail API"), nil
			}
			id, err := ts.AddTaskCredential(c)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			n, _ := ts.CountTaskCredentials()
			log.Printf("[exp %d] agent saved test account #%d", ts.ID(), id)
			return jsonResult(map[string]any{"saved": true, "account_number": n})
		})
}

// updateTestAccountSessionTool stores a fresh cookie/token after a re-login so
// the next worker reuses the session instead of logging in again.
func (s *Server) updateTestAccountSessionTool() actool.CoreTool {
	return wrTool("update_test_account_session",
		"Store the fresh session of a test account after you logged in again (its old cookie/token was missing or expired), so other workers reuse it.\n"+
			"Pass credential = the account # from your system prompt (1-based) and the new cookie and/or token. Only call after the login actually succeeded.",
		objSchema(map[string]any{
			"credential": map[string]any{"type": "integer", "description": "Account # from the test-account list (1-based)"},
			"cookie":     strParam("New session cookie (k=v; k2=v2)"),
			"token":      strParam("New bearer / API token"),
		}, "credential"),
		func(ctx context.Context, in json.RawMessage) (actool.Result, error) {
			var a struct {
				Credential int    `json:"credential"`
				Cookie     string `json:"cookie"`
				Token      string `json:"token"`
			}
			_ = json.Unmarshal(in, &a)
			a.Cookie, a.Token = strings.TrimSpace(a.Cookie), strings.TrimSpace(a.Token)
			if a.Cookie == "" && a.Token == "" {
				return actool.Errorf("pass cookie and/or token"), nil
			}
			ts, err := s.runTaskStore(ctx)
			if err != nil {
				return actool.Errorf(err.Error()), nil
			}
			creds, err := ts.ListTaskCredentials()
			if err != nil {
				return actool.Errorf("read accounts: " + err.Error()), nil
			}
			if a.Credential < 1 || a.Credential > len(creds) {
				return actool.Errorf(fmt.Sprintf("account #%d does not exist (this task has %d)", a.Credential, len(creds))), nil
			}
			c := creds[a.Credential-1]
			if a.Cookie != "" {
				c.Cookie = a.Cookie
			}
			if a.Token != "" {
				c.Token = a.Token
			}
			if err := ts.UpdateTaskCredential(c.ID, c); err != nil {
				return actool.Errorf(err.Error()), nil
			}
			log.Printf("[exp %d] agent refreshed session of test account #%d", ts.ID(), c.ID)
			return jsonResult(map[string]any{"updated": true, "account_number": a.Credential})
		})
}
