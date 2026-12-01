// totp_mail.go: pure helpers for test accounts — RFC 6238 TOTP codes (Google
// Authenticator format: base32 seed or otpauth:// URI) and temp-mail API URL
// matching, so the fetch tool only ever reaches mail endpoints the operator
// configured for this task.
package db

import (
	"crypto/hmac"
	"crypto/sha1"
	"crypto/sha256"
	"crypto/sha512"
	"encoding/base32"
	"encoding/binary"
	"errors"
	"fmt"
	"hash"
	"net/url"
	"strconv"
	"strings"
	"time"
)

// TOTPParams describes one authenticator entry.
type TOTPParams struct {
	Secret    []byte
	Digits    int
	Period    int
	Algorithm string // SHA1 | SHA256 | SHA512
}

// ParseTOTPSecret accepts a base32 seed (spaces/dashes ignored, padding
// optional) or an otpauth://totp/... URI as exported by Google Authenticator.
func ParseTOTPSecret(raw string) (TOTPParams, error) {
	p := TOTPParams{Digits: 6, Period: 30, Algorithm: "SHA1"}
	raw = strings.TrimSpace(raw)
	seed := raw
	if strings.HasPrefix(strings.ToLower(raw), "otpauth://") {
		u, err := url.Parse(raw)
		if err != nil {
			return p, fmt.Errorf("bad otpauth URI: %w", err)
		}
		if !strings.EqualFold(u.Host, "totp") {
			return p, errors.New("only otpauth://totp/ URIs are supported")
		}
		q := u.Query()
		seed = q.Get("secret")
		if d := q.Get("digits"); d != "" {
			n, err := strconv.Atoi(d)
			if err != nil || n < 6 || n > 8 {
				return p, errors.New("digits must be 6-8")
			}
			p.Digits = n
		}
		if s := q.Get("period"); s != "" {
			n, err := strconv.Atoi(s)
			if err != nil || n < 1 || n > 300 {
				return p, errors.New("period must be 1-300 seconds")
			}
			p.Period = n
		}
		if a := strings.ToUpper(q.Get("algorithm")); a != "" {
			if a != "SHA1" && a != "SHA256" && a != "SHA512" {
				return p, errors.New("algorithm must be SHA1/SHA256/SHA512")
			}
			p.Algorithm = a
		}
	}
	seed = strings.ToUpper(strings.NewReplacer(" ", "", "-", "", "\t", "").Replace(seed))
	seed = strings.TrimRight(seed, "=")
	if seed == "" {
		return p, errors.New("empty secret")
	}
	key, err := base32.StdEncoding.WithPadding(base32.NoPadding).DecodeString(seed)
	if err != nil {
		return p, errors.New("secret is not valid base32")
	}
	if len(key) < 5 {
		return p, errors.New("secret too short")
	}
	p.Secret = key
	return p, nil
}

// Code returns the TOTP code at time t and the seconds left in its window.
func (p TOTPParams) Code(t time.Time) (string, int) {
	period := int64(p.Period)
	unix := t.Unix()
	counter := uint64(unix / period)
	var msg [8]byte
	binary.BigEndian.PutUint64(msg[:], counter)
	var h func() hash.Hash
	switch p.Algorithm {
	case "SHA256":
		h = sha256.New
	case "SHA512":
		h = sha512.New
	default:
		h = sha1.New
	}
	mac := hmac.New(h, p.Secret)
	mac.Write(msg[:])
	sum := mac.Sum(nil)
	off := sum[len(sum)-1] & 0x0f
	bin := binary.BigEndian.Uint32(sum[off:off+4]) & 0x7fffffff
	mod := uint32(1)
	for i := 0; i < p.Digits; i++ {
		mod *= 10
	}
	code := fmt.Sprintf("%0*d", p.Digits, bin%mod)
	return code, int(period - unix%period)
}

func looksLikeEmail(v string) bool {
	at := strings.LastIndex(v, "@")
	return at > 0 && at < len(v)-1 && !strings.ContainsAny(v, " /")
}

func emailDomain(v string) string {
	return strings.ToLower(v[strings.LastIndex(v, "@")+1:])
}

// matchEmailPart compares one URL component of the configured API against the
// candidate. Components holding an email address may vary in local part when
// anyLocal is true (same mail domain required); everything else must be equal.
func matchEmailPart(conf, cand string, anyLocal bool) bool {
	if looksLikeEmail(conf) {
		if !looksLikeEmail(cand) {
			return false
		}
		if anyLocal {
			return emailDomain(conf) == emailDomain(cand)
		}
		return strings.EqualFold(conf, cand)
	}
	return conf == cand
}

// MailAPIMatches reports whether candidate targets the same temp-mail endpoint
// as configured: same scheme, host and path shape, every configured query
// parameter kept. Email-valued components must equal the configured address,
// or — with anyLocal (the signup template) — any address on the same domain.
// Extra query parameters on the candidate (e.g. a message id) are allowed.
func MailAPIMatches(configured, candidate string, anyLocal bool) bool {
	cu, err1 := url.Parse(strings.TrimSpace(configured))
	xu, err2 := url.Parse(strings.TrimSpace(candidate))
	if err1 != nil || err2 != nil || xu.User != nil {
		return false
	}
	if !strings.EqualFold(cu.Scheme, xu.Scheme) || !strings.EqualFold(cu.Host, xu.Host) {
		return false
	}
	cp := strings.Split(strings.Trim(cu.Path, "/"), "/")
	xp := strings.Split(strings.Trim(xu.Path, "/"), "/")
	if len(cp) != len(xp) {
		return false
	}
	for i := range cp {
		a, _ := url.PathUnescape(cp[i])
		b, _ := url.PathUnescape(xp[i])
		if !matchEmailPart(a, b, anyLocal) {
			return false
		}
	}
	cq, xq := cu.Query(), xu.Query()
	for k, vals := range cq {
		got, ok := xq[k]
		if !ok || len(got) != len(vals) {
			return false
		}
		for i := range vals {
			if !matchEmailPart(vals[i], got[i], anyLocal) {
				return false
			}
		}
	}
	return true
}

// MailAPIForAddress rewrites the email-valued components of a mail API URL to
// address (used to derive a new inbox URL from the signup template).
func MailAPIForAddress(api, address string) (string, error) {
	u, err := url.Parse(strings.TrimSpace(api))
	if err != nil {
		return "", err
	}
	if !looksLikeEmail(address) {
		return "", fmt.Errorf("invalid email %q", address)
	}
	replaced := false
	q := u.Query()
	for k, vals := range q {
		for i, v := range vals {
			if looksLikeEmail(v) {
				if emailDomain(v) != emailDomain(address) {
					return "", fmt.Errorf("address must use the mail domain @%s", emailDomain(v))
				}
				vals[i], replaced = address, true
			}
		}
		q[k] = vals
	}
	segs := strings.Split(u.Path, "/")
	for i, s := range segs {
		if d, _ := url.PathUnescape(s); looksLikeEmail(d) {
			if emailDomain(d) != emailDomain(address) {
				return "", fmt.Errorf("address must use the mail domain @%s", emailDomain(d))
			}
			segs[i], replaced = address, true
		}
	}
	if !replaced {
		return "", errors.New("mail API has no email address component to substitute")
	}
	u.Path = strings.Join(segs, "/")
	u.RawPath = ""
	u.RawQuery = q.Encode()
	return u.String(), nil
}

// MailAPIDomain returns the mail domain of the address embedded in a mail API
// URL, or "" when there is none.
func MailAPIDomain(api string) string {
	u, err := url.Parse(strings.TrimSpace(api))
	if err != nil {
		return ""
	}
	for _, vals := range u.Query() {
		for _, v := range vals {
			if looksLikeEmail(v) {
				return emailDomain(v)
			}
		}
	}
	for _, s := range strings.Split(u.Path, "/") {
		if d, _ := url.PathUnescape(s); looksLikeEmail(d) {
			return emailDomain(d)
		}
	}
	return ""
}
