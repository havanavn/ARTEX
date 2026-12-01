// task_credentials.go holds operator-supplied test accounts for a task: the
// username / email / phone, password, cookie, token, 2FA (TOTP) seed and the
// per-account temp-mail API an operator types in when creating a task, so the
// agent can reach authenticated surfaces of an authorised target.
//
// It also holds the task-level account settings: a temp-mail API template the
// worker may use to sign up brand-new test accounts.
//
// Secret fields are encrypted at rest with AES-GCM under a key derived from
// jwt.key (installed once at startup by SetTaskCredentialKey). Until the key is
// installed, writes fail rather than persisting plaintext.
package db

import (
	"crypto/aes"
	"crypto/cipher"
	"crypto/rand"
	"crypto/sha256"
	"database/sql"
	"encoding/base64"
	"errors"
	"fmt"
	"io"
	"net/mail"
	"net/url"
	"strings"
	"sync"
	"time"
	"unicode/utf8"
)

const (
	// MaxTaskCredentials caps how many entries one task may carry so a task
	// cannot grow the worker system prompt without bound.
	MaxTaskCredentials = 30
	// MaxTaskCredentialField caps a single field. JWTs and cookie jars are often
	// long, so this is generous while still bounding the prompt.
	MaxTaskCredentialField = 16384

	// Origins of a credential row.
	CredentialOriginOperator = "operator"
	CredentialOriginAgent    = "agent"

	taskSecretPrefix = "gcm1:"
)

var (
	taskCredKeyMu sync.RWMutex
	taskCredKey   []byte
)

// SetTaskCredentialKey installs the at-rest key for task credentials, derived
// from the master key (jwt.key contents) under its own domain label.
func SetTaskCredentialKey(master []byte) {
	if len(master) == 0 {
		return
	}
	sum := sha256.Sum256(append([]byte("artex/task-credentials/v1\x00"), master...))
	taskCredKeyMu.Lock()
	taskCredKey = sum[:]
	taskCredKeyMu.Unlock()
}

// TaskCredentialKeyReady reports whether secrets can be stored.
func TaskCredentialKeyReady() bool {
	taskCredKeyMu.RLock()
	defer taskCredKeyMu.RUnlock()
	return len(taskCredKey) == 32
}

func taskGCM() (cipher.AEAD, error) {
	taskCredKeyMu.RLock()
	key := taskCredKey
	taskCredKeyMu.RUnlock()
	if len(key) != 32 {
		return nil, errors.New("task credential encryption key is not initialized; refusing to store plaintext")
	}
	block, err := aes.NewCipher(key)
	if err != nil {
		return nil, err
	}
	return cipher.NewGCM(block)
}

func sealTaskSecret(plain string) (string, error) {
	if plain == "" {
		return "", nil
	}
	gcm, err := taskGCM()
	if err != nil {
		return "", err
	}
	nonce := make([]byte, gcm.NonceSize())
	if _, err := io.ReadFull(rand.Reader, nonce); err != nil {
		return "", err
	}
	return taskSecretPrefix + base64.StdEncoding.EncodeToString(gcm.Seal(nonce, nonce, []byte(plain), nil)), nil
}

func openTaskSecret(stored string) (string, error) {
	if stored == "" {
		return "", nil
	}
	if !strings.HasPrefix(stored, taskSecretPrefix) {
		return "", errors.New("unknown credential format (missing gcm1: prefix); refusing to read as plaintext")
	}
	gcm, err := taskGCM()
	if err != nil {
		return "", err
	}
	raw, err := base64.StdEncoding.DecodeString(stored[len(taskSecretPrefix):])
	if err != nil {
		return "", fmt.Errorf("credential base64 decode failed: %w", err)
	}
	if len(raw) < gcm.NonceSize() {
		return "", errors.New("credential ciphertext too short")
	}
	plain, err := gcm.Open(nil, raw[:gcm.NonceSize()], raw[gcm.NonceSize():], nil)
	if err != nil {
		return "", fmt.Errorf("credential decrypt failed (wrong key or tampered data): %w", err)
	}
	return string(plain), nil
}

// MaskSecret keeps the first and last two characters of a secret so an operator
// can tell entries apart without being able to read them.
func MaskSecret(v string) string {
	if v == "" {
		return ""
	}
	n := utf8.RuneCountInString(v)
	if n <= 6 {
		return strings.Repeat("*", n)
	}
	r := []rune(v)
	return string(r[:2]) + strings.Repeat("*", min(n-4, 8)) + string(r[n-2:])
}

// TaskCredential is one test account. Every field is optional; the entry is
// meaningful as long as HasIdentity reports true.
type TaskCredential struct {
	ID         int64  `json:"id"`
	Label      string `json:"label,omitempty"`  // memo name, e.g. "admin account"
	Target     string `json:"target,omitempty"` // where it applies, e.g. admin.example.com
	Username   string `json:"username,omitempty"`
	Email      string `json:"email,omitempty"`
	Phone      string `json:"phone,omitempty"`
	Password   string `json:"password,omitempty"`
	Token      string `json:"token,omitempty"`       // bearer / API token
	Cookie     string `json:"cookie,omitempty"`      // raw Cookie header value
	TOTPSecret string `json:"totp_secret,omitempty"` // base32 seed or otpauth:// URI
	Headers    string `json:"headers,omitempty"`     // extra request headers, one "Name: value" per line
	// MailAPI is the temp-mail REST endpoint for this account's inbox, used to
	// read OTP / verification mail, e.g.
	// https://mailbb.live/?action=restapi&address=user@mailbb.live
	// Stored in clear so the operator can read it back and check it.
	MailAPI   string    `json:"mail_api,omitempty"`
	Notes     string    `json:"notes,omitempty"`
	Origin    string    `json:"origin,omitempty"`
	CreatedAt time.Time `json:"created_at"`
}

// HasIdentity reports whether the entry carries something the agent could log
// in or authenticate with. Label, target, notes and mail API alone do not.
func (c TaskCredential) HasIdentity() bool {
	return c.Username != "" || c.Email != "" || c.Phone != "" || c.Password != "" ||
		c.Token != "" || c.Cookie != "" || c.TOTPSecret != "" || c.Headers != ""
}

// Kinds names the material this entry carries, for the planner-side summary that
// deliberately omits the values themselves.
func (c TaskCredential) Kinds() []string {
	var out []string
	for _, p := range []struct{ v, name string }{
		{c.Username, "username"}, {c.Email, "email"}, {c.Phone, "phone"},
		{c.Password, "password"}, {c.Token, "token"}, {c.Cookie, "cookie"},
		{c.TOTPSecret, "2FA seed"}, {c.Headers, "custom headers"}, {c.MailAPI, "mail API (OTP)"},
	} {
		if p.v != "" {
			out = append(out, p.name)
		}
	}
	return out
}

// Normalize trims every field, enforces length caps and validates formats.
func (c *TaskCredential) Normalize() error {
	for _, p := range []*string{
		&c.Label, &c.Target, &c.Username, &c.Email, &c.Phone, &c.Password,
		&c.Token, &c.Cookie, &c.TOTPSecret, &c.Headers, &c.MailAPI, &c.Notes,
	} {
		*p = strings.TrimSpace(*p)
		if len(*p) > MaxTaskCredentialField {
			return fmt.Errorf("credential field too long: at most %d characters per field", MaxTaskCredentialField)
		}
	}
	if c.Origin == "" {
		c.Origin = CredentialOriginOperator
	}
	if c.Origin != CredentialOriginOperator && c.Origin != CredentialOriginAgent {
		return fmt.Errorf("invalid credential origin %q", c.Origin)
	}
	if c.Email != "" {
		if _, err := mail.ParseAddress(c.Email); err != nil || strings.ContainsAny(c.Email, " <>") {
			return fmt.Errorf("invalid email %q", c.Email)
		}
	}
	if c.MailAPI != "" {
		if err := ValidateMailAPI(c.MailAPI); err != nil {
			return err
		}
	}
	if c.TOTPSecret != "" {
		if _, err := ParseTOTPSecret(c.TOTPSecret); err != nil {
			return fmt.Errorf("invalid 2FA secret: %w", err)
		}
	}
	if !c.HasIdentity() {
		return errors.New("a test account needs at least one of username / email / phone / password / token / cookie / 2FA secret / custom headers (label, scope, mail API and notes alone are only descriptions)")
	}
	return nil
}

// ValidateMailAPI checks that a temp-mail API is an absolute http(s) URL.
func ValidateMailAPI(raw string) error {
	u, err := url.Parse(strings.TrimSpace(raw))
	if err != nil || (u.Scheme != "http" && u.Scheme != "https") || u.Host == "" {
		return fmt.Errorf("mail API must be an absolute http(s) URL, got %q", raw)
	}
	return nil
}

func (c *TaskCredential) secretFields() []*string {
	return []*string{&c.Password, &c.Token, &c.Cookie, &c.TOTPSecret, &c.Headers}
}

const taskCredentialCols = `id, label, target, username, email, phone, password, token, cookie, totp_secret, headers, mail_api, notes, origin, created_at`

// ListTaskCredentials returns this exploration's credentials (decrypted), oldest
// first: the order the operator entered them and the order the prompt renders.
func (s *ExplorationStore) ListTaskCredentials() ([]TaskCredential, error) {
	rows, err := s.db.Query(`SELECT `+taskCredentialCols+`
FROM task_credentials WHERE exploration_id=$1 ORDER BY id`, s.expID)
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	var out []TaskCredential
	for rows.Next() {
		var c TaskCredential
		if err := rows.Scan(&c.ID, &c.Label, &c.Target, &c.Username, &c.Email, &c.Phone, &c.Password,
			&c.Token, &c.Cookie, &c.TOTPSecret, &c.Headers, &c.MailAPI, &c.Notes, &c.Origin, &c.CreatedAt); err != nil {
			return nil, err
		}
		for _, f := range c.secretFields() {
			plain, err := openTaskSecret(*f)
			if err != nil {
				return nil, fmt.Errorf("credential #%d: %w", c.ID, err)
			}
			*f = plain
		}
		out = append(out, c)
	}
	return out, rows.Err()
}

// CountTaskCredentials reports how many entries this task already has.
func (s *ExplorationStore) CountTaskCredentials() (int, error) {
	var n int
	err := s.db.QueryRow(`SELECT count(*) FROM task_credentials WHERE exploration_id=$1`, s.expID).Scan(&n)
	return n, err
}

// AddTaskCredential normalizes, encrypts and inserts one entry, returning its id.
func (s *ExplorationStore) AddTaskCredential(c TaskCredential) (int64, error) {
	if err := c.Normalize(); err != nil {
		return 0, err
	}
	n, err := s.CountTaskCredentials()
	if err != nil {
		return 0, err
	}
	if n >= MaxTaskCredentials {
		return 0, fmt.Errorf("credential limit reached (%d per task)", MaxTaskCredentials)
	}
	for _, f := range c.secretFields() {
		sealed, err := sealTaskSecret(*f)
		if err != nil {
			return 0, err
		}
		*f = sealed
	}
	var id int64
	err = s.db.QueryRow(`
INSERT INTO task_credentials(exploration_id, label, target, username, email, phone, password, token, cookie, totp_secret, headers, mail_api, notes, origin)
VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14) RETURNING id`,
		s.expID, c.Label, c.Target, c.Username, c.Email, c.Phone, c.Password,
		c.Token, c.Cookie, c.TOTPSecret, c.Headers, c.MailAPI, c.Notes, c.Origin).Scan(&id)
	return id, err
}

// UpdateTaskCredential rewrites one entry; scoped to this exploration. Origin is
// preserved from the stored row.
func (s *ExplorationStore) UpdateTaskCredential(id int64, c TaskCredential) error {
	if err := c.Normalize(); err != nil {
		return err
	}
	for _, f := range c.secretFields() {
		sealed, err := sealTaskSecret(*f)
		if err != nil {
			return err
		}
		*f = sealed
	}
	res, err := s.db.Exec(`
UPDATE task_credentials
SET label=$1, target=$2, username=$3, email=$4, phone=$5, password=$6, token=$7, cookie=$8,
    totp_secret=$9, headers=$10, mail_api=$11, notes=$12, updated_at=now()
WHERE id=$13 AND exploration_id=$14`,
		c.Label, c.Target, c.Username, c.Email, c.Phone, c.Password, c.Token, c.Cookie,
		c.TOTPSecret, c.Headers, c.MailAPI, c.Notes, id, s.expID)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return errors.New("credential not found")
	}
	return nil
}

// DeleteTaskCredential removes one entry; scoped to this exploration.
func (s *ExplorationStore) DeleteTaskCredential(id int64) error {
	res, err := s.db.Exec(`DELETE FROM task_credentials WHERE id=$1 AND exploration_id=$2`, id, s.expID)
	if err != nil {
		return err
	}
	if n, _ := res.RowsAffected(); n == 0 {
		return errors.New("credential not found")
	}
	return nil
}

// TaskAccountSettings is the task-level sign-up configuration.
type TaskAccountSettings struct {
	// SignupMailAPI is a temp-mail REST URL whose address parameter is an
	// example; the worker may substitute any local part on the same mail domain
	// to create and verify new accounts.
	SignupMailAPI string `json:"signup_mail_api"`
	// AllowSignup lets the worker register new test accounts on the target
	// (with the signup mail domain, or any email when no mail API is set).
	AllowSignup bool `json:"allow_signup"`
}

// Normalize trims and validates the settings.
func (a *TaskAccountSettings) Normalize() error {
	a.SignupMailAPI = strings.TrimSpace(a.SignupMailAPI)
	if len(a.SignupMailAPI) > MaxTaskCredentialField {
		return fmt.Errorf("signup mail API too long")
	}
	if a.SignupMailAPI != "" {
		if err := ValidateMailAPI(a.SignupMailAPI); err != nil {
			return err
		}
	}
	return nil
}

// TaskAccountSettings returns this task's sign-up settings (zero value if unset).
func (s *ExplorationStore) TaskAccountSettings() (TaskAccountSettings, error) {
	var a TaskAccountSettings
	err := s.db.QueryRow(`SELECT signup_mail_api, allow_signup FROM task_account_settings WHERE exploration_id=$1`, s.expID).
		Scan(&a.SignupMailAPI, &a.AllowSignup)
	if errors.Is(err, sql.ErrNoRows) {
		return TaskAccountSettings{}, nil
	}
	return a, err
}

// SetTaskAccountSettings upserts this task's sign-up settings.
func (s *ExplorationStore) SetTaskAccountSettings(a TaskAccountSettings) error {
	if err := a.Normalize(); err != nil {
		return err
	}
	_, err := s.db.Exec(`
INSERT INTO task_account_settings(exploration_id, signup_mail_api, allow_signup, updated_at)
VALUES ($1,$2,$3,now())
ON CONFLICT (exploration_id) DO UPDATE SET signup_mail_api=EXCLUDED.signup_mail_api,
    allow_signup=EXCLUDED.allow_signup, updated_at=now()`,
		s.expID, a.SignupMailAPI, a.AllowSignup)
	return err
}
