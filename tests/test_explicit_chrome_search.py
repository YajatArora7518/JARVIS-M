from core.intent_router import classify_intent


def test_google_search_preserves_cpp():
    route = classify_intent("Jarvis, Google search C++ DSA roadmap.")
    assert route["tool"] == "chrome_profile"
    assert route["url"] == "https://www.google.com/search?q=C%2B%2B+DSA+roadmap"


def test_hinglish_browser_search_preserves_terms():
    route = classify_intent("Jarvis, Chrome mein GitHub search karo.")
    assert route["action"] == "navigate"
    assert route["query"] == "GitHub"


def test_information_search_uses_provider():
    route = classify_intent("Jarvis, search the web for latest AI news.")
    assert (route["tool"], route["query"]) == ("web_search", "latest AI news")
