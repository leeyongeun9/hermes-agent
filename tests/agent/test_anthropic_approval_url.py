"""Regression: an obsolete authorize/callback pair rejected a remote login link.

Only run the installed generator up to its first input prompt. No browser,
credential read, token exchange, or persistence is permitted.
"""
import ast
import contextlib
import io
import json
from pathlib import Path
import secrets
import sys
import types
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit


def generate_without_auth(source):
    tree = ast.parse(source)
    names = {"_OAUTH_CLIENT_ID", "_OAUTH_REDIRECT_URI", "_OAUTH_SCOPES"}
    nodes: list[ast.stmt] = [n for n in tree.body if
             (isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id in names for t in n.targets))
             or (isinstance(n, ast.FunctionDef) and n.name == "run_hermes_oauth_login_pure")]
    namespace = dict(Optional=__import__('typing').Optional, Any=__import__('typing').Any,
                     secrets=types.SimpleNamespace(token_urlsafe=lambda _: 'test-state'),
                     contextlib=contextlib, json=json,
                     _generate_pkce=lambda: ('test-verifier', 'test-challenge'))
    exec(compile(ast.Module(body=nodes, type_ignores=[]), '<approval-generator>', 'exec'), namespace)
    auth = types.ModuleType('hermes_cli.auth')
    setattr(auth, '_can_open_graphical_browser', lambda: False)
    output = io.StringIO()
    with patch.dict(sys.modules, {'hermes_cli.auth': auth}), patch('builtins.input', side_effect=EOFError), contextlib.redirect_stdout(output):
        assert namespace['run_hermes_oauth_login_pure']() is None
    url = next(line.strip() for line in output.getvalue().splitlines() if line.strip().startswith('https://'))
    return urlsplit(url), parse_qs(urlsplit(url).query)


class TestApprovalURL(unittest.TestCase):
    def test_remote_login_uses_current_cli_endpoint_pair(self):
        source = (Path(__file__).resolve().parents[2] / 'agent/anthropic_credentials.py').read_text()
        url, query = generate_without_auth(source)
        self.assertEqual((url.hostname, url.path), ('claude.com', '/cai/oauth/authorize'))
        self.assertEqual(query['redirect_uri'], ['https://platform.claude.com/oauth/code/callback'])
        self.assertEqual(set(query), {'code', 'client_id', 'response_type', 'redirect_uri', 'scope', 'code_challenge', 'code_challenge_method', 'state'})
        self.assertEqual(query['code_challenge_method'], ['S256'])
        self.assertEqual(query['state'], ['test-state'])


if __name__ == '__main__':
    unittest.main()
