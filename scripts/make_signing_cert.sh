#!/usr/bin/env bash
# Membuat sertifikat self-signed "MenoClipper Local Signing" di login keychain.
#
# Dipakai supaya tanda tangan app tetap sama antar build. Tanpa ini, build
# memakai tanda tangan ad-hoc yang hash-nya berubah setiap kali, sehingga izin
# macOS (Screen Recording dll.) dianggap hilang dan harus dicentang ulang.
#
# Jalankan sekali saja:
#   ./scripts/make_signing_cert.sh
#
# Menghapusnya:
#   security delete-identity -c "MenoClipper Local Signing"

set -euo pipefail

NAME="MenoClipper Local Signing"
KEYCHAIN="${MENOCLIPPER_KEYCHAIN:-$HOME/Library/Keychains/login.keychain-db}"
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

if security find-identity -v -p codesigning 2>/dev/null | grep -F "\"$NAME\"" >/dev/null; then
  echo "Sertifikat \"$NAME\" sudah ada. Tidak ada yang diubah."
  exit 0
fi

echo "==> Membuat sertifikat (10 tahun)"
cat > "$TMP/cert.cnf" <<'EOF'
[req]
distinguished_name = dn
x509_extensions = ext
prompt = no
[dn]
CN = MenoClipper Local Signing
O = MenoClipper
[ext]
basicConstraints = critical, CA:false
keyUsage = critical, digitalSignature
extendedKeyUsage = critical, codeSigning
EOF

openssl req -x509 -newkey rsa:2048 -nodes \
  -keyout "$TMP/key.pem" -out "$TMP/cert.pem" \
  -days 3650 -config "$TMP/cert.cnf" >/dev/null 2>&1

# macOS `security import` tidak membaca PKCS#12 modern (AES/PBES2).
# Pakai enkripsi lama + password sementara.
PASS="menoclipper-import"
openssl pkcs12 -export -out "$TMP/id.p12" \
  -inkey "$TMP/key.pem" -in "$TMP/cert.pem" \
  -passout "pass:$PASS" \
  -certpbe PBE-SHA1-3DES -keypbe PBE-SHA1-3DES -macalg sha1 >/dev/null 2>&1

echo "==> Mengimpor ke login keychain"
security import "$TMP/id.p12" -k "$KEYCHAIN" -P "$PASS" -T /usr/bin/codesign >/dev/null

echo "==> Mempercayai sertifikat untuk code signing"
security add-trusted-cert -r trustRoot -p codeSign -k "$KEYCHAIN" "$TMP/cert.pem"

echo
security find-identity -v -p codesigning | grep -F "\"$NAME\"" || {
  echo "GAGAL: sertifikat tidak muncul sebagai identity yang valid." >&2
  exit 1
}
echo
echo "Selesai. Build berikutnya akan otomatis memakai sertifikat ini."
