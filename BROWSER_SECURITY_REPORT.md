# Browser Security Report

## Controls verified

- New browser navigation accepts only HTTP(S) URLs.
- URLs containing credentials are rejected.
- JavaScript and file URLs are rejected.
- Localhost, internal names, private IPs, and non-global resolved addresses
  are rejected.
- CDP actions require an already-active localhost CDP endpoint.
- No cookies, passwords, tokens, API keys, or personal profile files are
  copied or logged.
- CAPTCHA/authentication boundaries are not bypassed.

The existing HTTP extraction SSRF checks remain in
`actions/fetch_webpage.py`. Security tests cover unsafe navigation inputs and
no-CDP no-start behavior. Live security testing against a connected browser
was not possible because CDP was inactive.
