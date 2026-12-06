package secexamples

import (
	"crypto/ecdsa"
	"crypto/elliptic"
	"crypto/rand"
	"crypto/tls"
	"crypto/x509"
	"crypto/x509/pkix"
	"errors"
	"math/big"
	"net"
	"os"
	"strings"
	"syscall"
	"testing"
	"time"
)

// TLS handshakes over a socket pair: no listener, no network.

const tlsHost = "app.example"

type testPKI struct {
	roots    *x509.CertPool // trusts ca
	trusted  tls.Certificate
	attacker tls.Certificate // self-signed for the same host name: what a MITM presents
}

func newKey(t *testing.T) *ecdsa.PrivateKey {
	t.Helper()
	k, err := ecdsa.GenerateKey(elliptic.P256(), rand.Reader)
	if err != nil {
		t.Fatal(err)
	}
	return k
}

func newPKI(t *testing.T) testPKI {
	t.Helper()
	now := time.Now()
	caKey := newKey(t)
	caTmpl := &x509.Certificate{
		SerialNumber: big.NewInt(1), Subject: pkix.Name{CommonName: "test CA"},
		NotBefore: now.Add(-time.Hour), NotAfter: now.Add(time.Hour),
		IsCA: true, BasicConstraintsValid: true, KeyUsage: x509.KeyUsageCertSign,
	}
	caDER, err := x509.CreateCertificate(rand.Reader, caTmpl, caTmpl, &caKey.PublicKey, caKey)
	if err != nil {
		t.Fatal(err)
	}
	ca, err := x509.ParseCertificate(caDER)
	if err != nil {
		t.Fatal(err)
	}
	leaf := func(serial int64, parent *x509.Certificate, parentKey *ecdsa.PrivateKey) tls.Certificate {
		key := newKey(t)
		tmpl := &x509.Certificate{
			SerialNumber: big.NewInt(serial), Subject: pkix.Name{CommonName: tlsHost},
			DNSNames: []string{tlsHost}, NotBefore: now.Add(-time.Hour), NotAfter: now.Add(time.Hour),
			KeyUsage: x509.KeyUsageDigitalSignature, ExtKeyUsage: []x509.ExtKeyUsage{x509.ExtKeyUsageServerAuth},
		}
		if parent == nil {
			parent, parentKey = tmpl, key
		}
		der, err := x509.CreateCertificate(rand.Reader, tmpl, parent, &key.PublicKey, parentKey)
		if err != nil {
			t.Fatal(err)
		}
		return tls.Certificate{Certificate: [][]byte{der}, PrivateKey: key}
	}
	roots := x509.NewCertPool()
	roots.AddCert(ca)
	return testPKI{roots: roots, trusted: leaf(2, ca, caKey), attacker: leaf(3, nil, nil)}
}

// connPair returns the two ends of a kernel socket pair: buffered like TCP, but created
// without binding or listening on anything. (net.Pipe is unbuffered, so a TLS peer that
// aborts mid-flight blocks writing its alert to a side that is still writing too.)
func connPair(t *testing.T) (net.Conn, net.Conn) {
	t.Helper()
	fds, err := syscall.Socketpair(syscall.AF_UNIX, syscall.SOCK_STREAM, 0)
	if err != nil {
		t.Skipf("socketpair unavailable: %v", err)
	}
	conn := func(fd int) net.Conn {
		f := os.NewFile(uintptr(fd), "socketpair")
		defer f.Close() // FileConn holds its own duplicate
		c, err := net.FileConn(f)
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { c.Close() })
		return c
	}
	return conn(fds[0]), conn(fds[1])
}

// handshake runs a client and a server over a socket pair and returns the client's error
// and the negotiated version.
func handshake(t *testing.T, client, server *tls.Config) (uint16, error) {
	t.Helper()
	c, s := connPair(t)
	deadline := time.Now().Add(10 * time.Second)
	c.SetDeadline(deadline)
	s.SetDeadline(deadline)
	srv := tls.Server(s, server)
	done := make(chan struct{})
	go func() {
		defer close(done)
		_ = srv.Handshake()
	}()
	cl := tls.Client(c, client)
	err := cl.Handshake()
	version := cl.ConnectionState().Version
	cl.Close()
	<-done
	srv.Close()
	return version, err
}

// asHTTPClient clones a config the way net/http's Transport does before dialing: it fills
// in ServerName from the URL. roots stands in for the system pool in the legitimate case.
func asHTTPClient(cfg *tls.Config, roots *x509.CertPool) *tls.Config {
	c := cfg.Clone()
	c.ServerName = tlsHost
	c.RootCAs = roots
	return c
}

func TestInsecureSkipVerifyAcceptsAMITM(t *testing.T) {
	pki := newPKI(t)
	bad, good := clientTLSConfigs()
	mitm := &tls.Config{Certificates: []tls.Certificate{pki.attacker}}

	if _, err := handshake(t, asHTTPClient(bad, pki.roots), mitm); err != nil {
		t.Fatalf("BAD: expected the self-signed MITM certificate to be accepted, got %v", err)
	}
	_, err := handshake(t, asHTTPClient(good, pki.roots), mitm)
	var verr *tls.CertificateVerificationError
	if !errors.As(err, &verr) {
		t.Fatalf("GOOD: expected a certificate verification error from the MITM, got %v", err)
	}
}

func TestGoodConfigConnectsToATrustedServer(t *testing.T) {
	pki := newPKI(t)
	_, good := clientTLSConfigs()
	version, err := handshake(t, asHTTPClient(good, pki.roots), &tls.Config{Certificates: []tls.Certificate{pki.trusted}})
	if err != nil {
		t.Fatalf("GOOD refused a server whose certificate chains to a trusted root: %v", err)
	}
	if version < tls.VersionTLS12 {
		t.Fatalf("negotiated %x, below TLS 1.2", version)
	}
}

// TestTLS12FloorIsAlsoTheDefault pins the Domain 5 prose: the explicit MinVersion refuses a
// TLS 1.1-only server, and so does a config that leaves MinVersion unset — client side and
// (since Go 1.22, tls10server) server side. The control handshake proves the old server
// works at all, so the refusals are about the version floor.
func TestTLS12FloorIsAlsoTheDefault(t *testing.T) {
	pki := newPKI(t)
	_, good := clientTLSConfigs()
	oldServer := &tls.Config{Certificates: []tls.Certificate{pki.trusted},
		MinVersion: tls.VersionTLS10, MaxVersion: tls.VersionTLS11}
	oldClient := asHTTPClient(&tls.Config{MinVersion: tls.VersionTLS10, MaxVersion: tls.VersionTLS11}, pki.roots)

	if v, err := handshake(t, oldClient, oldServer); err != nil || v != tls.VersionTLS11 {
		t.Fatalf("control: TLS 1.1 client and server did not negotiate TLS 1.1 (v=%x, err=%v)", v, err)
	}
	for name, client := range map[string]*tls.Config{
		"explicit MinVersion": asHTTPClient(good, pki.roots),
		"unset MinVersion":    asHTTPClient(&tls.Config{}, pki.roots),
	} {
		if _, err := handshake(t, client, oldServer); err == nil || !strings.Contains(err.Error(), "version") {
			t.Errorf("client with %s: expected a protocol-version failure against a TLS 1.1 server, got %v", name, err)
		}
	}
	defaultServer := &tls.Config{Certificates: []tls.Certificate{pki.trusted}}
	if _, err := handshake(t, oldClient, defaultServer); err == nil {
		t.Error("a server with MinVersion unset accepted a TLS 1.1 client")
	}
}
