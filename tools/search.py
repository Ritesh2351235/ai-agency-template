import urllib.parse
from scrapling.fetchers import AsyncFetcher


async def search_web(query: str, count: int = 5) -> list[dict]:
    """Search the web using DuckDuckGo HTML (no API key needed)."""
    try:
        encoded = urllib.parse.quote_plus(query)
        url = f"https://html.duckduckgo.com/html/?q={encoded}"

        response = await AsyncFetcher.get(
            url,
            stealthy_headers=True,
            follow_redirects=True,
            timeout=30,
        )

        results = []

        result_blocks = response.css(".result")
        if not result_blocks:
            result_blocks = response.css(".results_links")

        for block in result_blocks[:count]:
            title = ""
            link = ""
            description = ""

            a_tag = block.css(".result__a")
            if a_tag:
                a = a_tag[0]
                title = a.text.strip() if hasattr(a, "text") else ""
                href = a.attrib.get("href", "") if hasattr(a, "attrib") else ""
                if "uddg=" in href:
                    link = urllib.parse.unquote(href.split("uddg=")[-1].split("&")[0])
                elif href.startswith("http"):
                    link = href

            snippet = block.css(".result__snippet")
            if snippet:
                description = snippet[0].text.strip() if hasattr(snippet[0], "text") else ""

            if title and link:
                results.append({
                    "title": title,
                    "url": link,
                    "description": description,
                })

        if not results:
            return [{"error": "No results found. DuckDuckGo may be rate-limiting. Try a different query."}]

        return results

    except Exception as e:
        return [{"error": f"Search failed: {e}"}]
