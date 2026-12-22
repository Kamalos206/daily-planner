"""Diagnostic for the Gemini connection.  Run:  python check_gemini.py

1) lists the models your key can use with generateContent
2) sends one tiny request with the chosen model and times it
The API key is read from GEMINI_API_KEY and is never printed.
"""
import json
import os
import time
import urllib.error
import urllib.request

BASE = "https://generativelanguage.googleapis.com/v1beta"
KEY = os.environ.get("GEMINI_API_KEY")
MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.5-flash-lite")


def request(url, body=None, timeout=60):
    req = urllib.request.Request(
        url, method="POST" if body else "GET",
        data=json.dumps(body).encode() if body else None,
        headers={"x-goog-api-key": KEY, "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode())


def main():
    if not KEY:
        print("GEMINI_API_KEY is not set in this terminal.")
        return
    print("1) Listing models...")
    t = time.time()
    try:
        data = request(f"{BASE}/models?pageSize=200", timeout=30)
        names = [m["name"].removeprefix("models/") for m in data.get("models", [])
                 if "generateContent" in m.get("supportedGenerationMethods", [])]
        print(f"   OK in {time.time() - t:.1f}s, {len(names)} usable models. Flash models:")
        for n in names:
            if "flash" in n:
                print("   -", n)
    except urllib.error.HTTPError as e:
        print(f"   HTTP {e.code}: {e.read().decode(errors='replace')[:300]}")
    except OSError as e:
        print(f"   FAILED: {e}")

    print(f"\n2) Test request with model '{MODEL}'...")
    t = time.time()
    try:
        out = request(f"{BASE}/models/{MODEL}:generateContent",
                      {"contents": [{"parts": [{"text": "Reply with the word OK."}]}]})
        text = out["candidates"][0]["content"]["parts"][0].get("text", "")
        print(f"   OK in {time.time() - t:.1f}s -> {text.strip()[:60]}")
    except urllib.error.HTTPError as e:
        print(f"   HTTP {e.code}: {e.read().decode(errors='replace')[:300]}")
    except OSError as e:
        print(f"   FAILED after {time.time() - t:.1f}s: {e}")


if __name__ == "__main__":
    main()
