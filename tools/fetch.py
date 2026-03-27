from scrapling.fetchers import AsyncFetcher


async def fetch_url(url: str, max_chars: int = 8000) -> str:
    """Fetch a URL and return clean text content using Scrapling."""
    try:
        response = await AsyncFetcher.get(
            url,
            stealthy_headers=True,
            follow_redirects=True,
            timeout=30,
        )
        text = response.get_all_text(separator="\n", strip=True)
        if not text:
            text = response.body.get_all_text(separator="\n", strip=True) if response.body else ""
        if not text:
            text = response.text or ""
        text = "\n".join(line for line in text.splitlines() if line.strip())
        return text[:max_chars] if text else "No readable content found on this page."
    except Exception as e:
        return f"Error fetching {url}: {e}"


async def scrape_page(url: str, selectors: list[str] | None = None, max_chars: int = 8000) -> str:
    """Fetch a URL and extract content using CSS selectors for structured data."""
    try:
        response = await AsyncFetcher.get(
            url,
            stealthy_headers=True,
            follow_redirects=True,
            timeout=30,
        )

        if not selectors:
            text = response.get_all_text(separator="\n", strip=True)
            if not text:
                text = response.text or ""
            text = "\n".join(line for line in text.splitlines() if line.strip())
            return text[:max_chars] if text else "No readable content found."

        results = {}
        for sel in selectors:
            elements = response.css(sel)
            if elements:
                texts = []
                for el in elements:
                    t = el.text if hasattr(el, "text") else str(el)
                    if t and t.strip():
                        texts.append(t.strip())
                results[sel] = texts[:50]
            else:
                results[sel] = []

        output_parts = []
        for sel, texts in results.items():
            output_parts.append(f"--- {sel} ({len(texts)} matches) ---")
            for t in texts[:20]:
                output_parts.append(t)
            output_parts.append("")

        output = "\n".join(output_parts)
        return output[:max_chars] if output else "No matches found for the given selectors."
    except Exception as e:
        return f"Error scraping {url}: {e}"
