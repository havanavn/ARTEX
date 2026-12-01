package db

import (
	"testing"
	"time"
)

func TestTOTPRFC6238Vectors(t *testing.T) {
	// RFC 6238 Appendix B, SHA1 seed "12345678901234567890" (base32 below), 8 digits.
	p, err := ParseTOTPSecret("otpauth://totp/x?secret=GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ&digits=8")
	if err != nil {
		t.Fatal(err)
	}
	for unix, want := range map[int64]string{59: "94287082", 1111111109: "07081804", 2000000000: "69279037"} {
		if got, _ := p.Code(time.Unix(unix, 0)); got != want {
			t.Errorf("t=%d got %s want %s", unix, got, want)
		}
	}
}

func TestParseTOTPSecretGoogleFormat(t *testing.T) {
	p, err := ParseTOTPSecret("jbsw y3dp ehpk 3pxp")
	if err != nil {
		t.Fatal(err)
	}
	code, left := p.Code(time.Unix(30, 0))
	if len(code) != 6 || left != 30 {
		t.Fatalf("code=%q left=%d", code, left)
	}
	if _, err := ParseTOTPSecret("not base32!!"); err == nil {
		t.Fatal("want error for invalid seed")
	}
}

func TestMailAPIMatches(t *testing.T) {
	acct := "https://mailbb.live/?action=restapi&address=havannam@mailbb.live"
	tpl := "https://mailbb.live/?action=restapi&address=example@mailbb.live"
	cases := []struct {
		conf, cand string
		any, want  bool
	}{
		{acct, acct, false, true},
		{acct, "https://mailbb.live/?address=HaVanNam@mailbb.live&action=restapi", false, true},
		{acct, "https://mailbb.live/?action=restapi&address=other@mailbb.live", false, false},
		{tpl, "https://mailbb.live/?action=restapi&address=qa-01@mailbb.live", true, true},
		{tpl, "https://mailbb.live/?action=restapi&address=qa-01@evil.com", true, false},
		{tpl, "https://evil.com/?action=restapi&address=qa-01@mailbb.live", true, false},
		{tpl, "https://mailbb.live/?action=other&address=qa-01@mailbb.live", true, false},
		{tpl, "https://mailbb.live/x?action=restapi&address=qa-01@mailbb.live", true, false},
		{tpl, "https://mailbb.live/?action=restapi&address=qa-01@mailbb.live&id=5", true, true},
		{"https://m.io/api/inbox/a@m.io", "https://m.io/api/inbox/b@m.io", true, true},
	}
	for i, c := range cases {
		if got := MailAPIMatches(c.conf, c.cand, c.any); got != c.want {
			t.Errorf("case %d: got %v want %v (%s)", i, got, c.want, c.cand)
		}
	}
}

func TestMailAPIForAddress(t *testing.T) {
	got, err := MailAPIForAddress("https://mailbb.live/?action=restapi&address=example@mailbb.live", "qa1@mailbb.live")
	if err != nil {
		t.Fatal(err)
	}
	if !MailAPIMatches("https://mailbb.live/?action=restapi&address=qa1@mailbb.live", got, false) {
		t.Fatalf("unexpected %s", got)
	}
	if _, err := MailAPIForAddress("https://mailbb.live/?action=restapi&address=example@mailbb.live", "x@gmail.com"); err == nil {
		t.Fatal("want domain mismatch error")
	}
	if d := MailAPIDomain("https://mailbb.live/?action=restapi&address=example@mailbb.live"); d != "mailbb.live" {
		t.Fatalf("domain %q", d)
	}
}

func TestTaskCredentialNormalize(t *testing.T) {
	c := TaskCredential{Label: "only label"}
	if err := c.Normalize(); err == nil {
		t.Fatal("label-only entry must be rejected")
	}
	c = TaskCredential{Email: "a@b.co", MailAPI: "ftp://x"}
	if err := c.Normalize(); err == nil {
		t.Fatal("non-http mail API must be rejected")
	}
	c = TaskCredential{Phone: " 0901234567 ", TOTPSecret: "JBSWY3DPEHPK3PXP"}
	if err := c.Normalize(); err != nil || c.Phone != "0901234567" || c.Origin != CredentialOriginOperator {
		t.Fatalf("err=%v c=%+v", err, c)
	}
}

func TestTaskSecretRoundTrip(t *testing.T) {
	SetTaskCredentialKey([]byte("unit-test-master-key"))
	sealed, err := sealTaskSecret("p@ss")
	if err != nil || sealed == "p@ss" {
		t.Fatalf("seal: %v %q", err, sealed)
	}
	plain, err := openTaskSecret(sealed)
	if err != nil || plain != "p@ss" {
		t.Fatalf("open: %v %q", err, plain)
	}
	if MaskSecret("abcdefghij") != "ab******ij" {
		t.Fatalf("mask %q", MaskSecret("abcdefghij"))
	}
}
