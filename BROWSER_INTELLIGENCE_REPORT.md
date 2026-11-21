# Browser Intelligence Report

The existing page-reading and research pipeline was reused. The new
CDP-first facade can read the active page's title, URL, body text, headings,
and bounded links, with an explicit retrieval timestamp and content status.

HTTP page extraction remains provided by `actions/fetch_webpage.py` and
`actions/web_research.py`, including source evidence and separate date fields.
No claim is made that dynamic browser content was live-read because CDP was
inactive during verification.

The facade distinguishes successful content retrieval, empty content, CDP
unavailability, and browser action failure. Authentication and CAPTCHA flows
are not bypassed.
