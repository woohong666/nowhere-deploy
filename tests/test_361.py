#!/usr/bin/env python3
import importlib.util
import pathlib
import struct
import unittest

spec = importlib.util.spec_from_file_location('fixes', pathlib.Path(__file__).with_name('test_fixes.py'))
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class Core361(unittest.TestCase):
    def setUp(self):
        m.Fixes.setUp(self)
        self.key = 'a' * 32
        self.pin = 'b' * 64
        (self.d / 'etc/url.conf').write_text(f'portal://{self.key}@127.0.0.1:2083?morph=1&grade=core&cipher=aes\n')

    tearDown = m.Fixes.tearDown
    runsh = m.Fixes.runsh

    def test_defaults_bumped_to_180_and_361(self):
        r = self.runsh(3, 'printf "%s|%s\\n" "$SCRIPT_VERSION" "$DEFAULT_CORE_VERSION"')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(r.stdout.strip(), '1.8.0|v3.6.1')

    def test_explicit_full_and_chacha_preserved_on_v360_plus(self):
        # On v3.6.0+, defaults flipped to core+aes; explicit full+chacha MUST be preserved!
        r = self.runsh(3, f'v3_url build portal {self.key} "*:2083" 1 egress 127.0.0.1:1083 "" "" "" "" chacha full')
        self.assertEqual(r.returncode, 0, r.stderr)
        u = r.stdout.strip()
        self.assertIn('grade=full', u)
        self.assertIn('cipher=chacha', u)

        for op, extra in [
            ('fingerprint-link', ''),
            ('probe-link', f'example.com {self.pin}'),
            ('shares', 'example.com NodeA'),
            ('links', f'example.com {self.pin} v3.6.1'),
        ]:
            res = self.runsh(3, f'v3_url {op} "{u}" {extra}')
            self.assertEqual(res.returncode, 0, res.stderr)
            self.assertIn('grade=full', res.stdout, op)
            self.assertIn('cipher=chacha', res.stdout, op)

    def test_compact_share_links_v360(self):
        u_def = f'portal://{self.key}@*:2083?morph=1&grade=core&cipher=aes'
        r = self.runsh(3, f'v3_url shares "{u_def}" example.com NodeA 1')
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.strip().splitlines()
        self.assertEqual(lines[0], f'nowhere://{self.key}@example.com:2083#NodeA')
        self.assertEqual(lines[1], f'nowhere://{self.key}@example.com:2083?net=udp#NodeA')

        u_leg = f'portal://{self.key}@*:2083?morph=1&grade=full&cipher=chacha'
        r2 = self.runsh(3, f'v3_url shares "{u_leg}" example.com NodeA 1')
        self.assertEqual(r2.returncode, 0, r2.stderr)
        lines2 = r2.stdout.strip().splitlines()
        self.assertEqual(lines2[0], f'nowhere://{self.key}@example.com:2083?grade=full&cipher=chacha#NodeA')
        self.assertEqual(lines2[1], f'nowhere://{self.key}@example.com:2083?net=udp&grade=full&cipher=chacha#NodeA')

        u_off = f'portal://{self.key}@*:2083?morph=0'
        r3 = self.runsh(3, f'v3_url shares "{u_off}" example.com NodeA 1')
        self.assertEqual(r3.returncode, 0, r3.stderr)
        lines3 = r3.stdout.strip().splitlines()
        self.assertEqual(lines3[0], f'nowhere://{self.key}@example.com:2083?morph=0#NodeA')
        self.assertEqual(lines3[1], f'nowhere://{self.key}@example.com:2083?net=udp&morph=0#NodeA')

    def test_v360_default_change_warning(self):
        u_implicit = f'portal://{self.key}@*:2083?morph=1'
        r1 = self.runsh(3, f'VERSION=v3.6.1; warn_core_upgrade "{u_implicit}"')
        self.assertEqual(r1.returncode, 0)
        self.assertIn('3.6.0', r1.stderr)

        u_explicit = f'portal://{self.key}@*:2083?morph=1&grade=core&cipher=aes'
        r2 = self.runsh(3, f'VERSION=v3.6.1; warn_core_upgrade "{u_explicit}"')
        self.assertEqual(r2.returncode, 0)
        self.assertNotIn('3.6.0', r2.stderr)

    def test_runtime_buffer_and_udp_idle_tuning(self):
        r = self.runsh(3, '''
            systemctl() { return 0; }
            mkdir -p "$(dirname "$UNIT_FILE")"
            QUIC_UDP_QUEUE_BYTES=8388608
            UDP_IDLE_TIMEOUT=180s
            TCP_DATA_BUF_SIZE=65536
            write_unit
            cat "$UNIT_FILE"
        ''')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('Environment=NOW_QUIC_UDP_QUEUE_BYTES=8388608', r.stdout)
        self.assertIn('Environment=NOW_UDP_IDLE_TIMEOUT=180s', r.stdout)
        self.assertIn('Environment=NOW_TCP_DATA_BUF_SIZE=65536', r.stdout)

        self.assertNotEqual(self.runsh(3, 'validate_runtime_setting QUIC_UDP_QUEUE_BYTES 0').returncode, 0)
        self.assertNotEqual(self.runsh(3, 'validate_runtime_setting UDP_IDLE_TIMEOUT 120x').returncode, 0)
        self.assertNotEqual(self.runsh(3, 'validate_runtime_setting TCP_DATA_BUF_SIZE -1').returncode, 0)

    def test_compat_legacy_morph_flag(self):
        r = self.runsh(3, f'''
            main validate --compat-legacy-morph --version v3.6.1 --url "portal://{self.key}@*:2083?morph=1&grade=full&cipher=chacha"
            printf "STATE:%s|%s|%s\\n" "$MORPH" "$GRADE" "$CIPHER"
        ''')
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn('STATE:1|full|chacha', r.stdout)

    def test_elf_preflight_check(self):
        def make_elf(path, machine):
            hdr = b'\x7fELF' + bytes([2, 1, 1, 0]) + b'\x00' * 8 + struct.pack('<HH', 2, machine) + b'\x00' * 44
            path.write_bytes(hdr)

        x86 = self.d / 'nowhere_x86'
        arm = self.d / 'nowhere_arm'
        txt = self.d / 'not_elf'
        make_elf(x86, 62)
        make_elf(arm, 183)
        txt.write_text('#!/bin/sh\necho fake\n')

        self.assertEqual(self.runsh(3, f'verify_elf_binary "{x86}" x86_64-unknown-linux-gnu').returncode, 0)
        self.assertEqual(self.runsh(3, f'verify_elf_binary "{arm}" aarch64-unknown-linux-musl').returncode, 0)
        self.assertNotEqual(self.runsh(3, f'verify_elf_binary "{arm}" x86_64-unknown-linux-gnu').returncode, 0)
        self.assertNotEqual(self.runsh(3, f'verify_elf_binary "{txt}" x86_64-unknown-linux-gnu').returncode, 0)

    def test_curl_github_hides_token_from_argv(self):
        secret = 'ghp_SUPERSECRETTOKEN123456'
        r = self.runsh(3, f'''
            GITHUB_TOKEN="{secret}"
            curl() {{
                printf 'ARGV:%s\\n' "$*"
                local prev="" cfg=""
                for a in "$@"; do
                    if [[ "$prev" == "-K" ]]; then cfg="$a"; fi
                    prev="$a"
                done
                [[ -n "$cfg" && -f "$cfg" ]] && cat "$cfg"
                return 0
            }}
            curl_github "https://api.github.com/repos/NodePassProject/Nowhere/releases" "{self.d}/out.json"
        ''')
        self.assertEqual(r.returncode, 0, r.stderr)
        lines = r.stdout.splitlines()
        argv_line = next(l for l in lines if l.startswith('ARGV:'))
        self.assertNotIn(secret, argv_line)
        self.assertIn('-K', argv_line)
        self.assertIn(f'Authorization: Bearer {secret}', r.stdout)

    def test_ensure_user_refuses_root_uid(self):
        r = self.runsh(3, '''
            RUN_USER=root; RUN_GROUP=root
            getent() { return 0; }
            id() { if [[ "$1" == -u ]]; then echo 0; else return 0; fi; }
            ensure_user
        ''')
        self.assertNotEqual(r.returncode, 0)


if __name__ == '__main__':
    unittest.main(verbosity=2)
