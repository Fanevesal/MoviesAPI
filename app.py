
from fastapi import FastAPI, HTTPException, Query, Response
from bs4 import BeautifulSoup
from urllib.parse import urlencode
import httpx
import asyncio

app = FastAPI()

BASE_URL = "https://thenkiri.com"

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
}


async def scrape_page(client, page, query):
    url = f"{BASE_URL}/page/{page}/?{urlencode({'s': query})}"

    try:
        response = await client.get(url)
        response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")
        results = []

        for article in soup.select("article"):
            title_tag = article.select_one("h1, h2, h3")

            if not title_tag:
                continue

            link_tag = title_tag.find("a") or article.find("a", href=True)
            image_tag = article.find("img")

            content_tag = article.select_one(
                ".entry-summary, .entry-content, p"
            )

            results.append({
                "title": title_tag.get_text(" ", strip=True),
                "url": link_tag["href"] if link_tag else None,
                "image": (
                    image_tag.get("data-src")
                    or image_tag.get("src")
                    if image_tag else None
                ),
                "content": (
                    content_tag.get_text(" ", strip=True)
                    if content_tag else ""
                ),
                "page": page
            })

        return results

    except httpx.HTTPError:
        return []


@app.get("/")
def home():
    return {"message": "Nkiri scraper API is running"}


@app.get("/s")
async def search(
    q: str = Query(..., min_length=1),
    p: int = Query(1, ge=1, le=20)
):
    async with httpx.AsyncClient(
        headers=HEADERS,
        timeout=20,
        follow_redirects=True
    ) as client:

        tasks = [
            scrape_page(client, page, q)
            for page in range(1, p + 1)
        ]

        page_results = await asyncio.gather(*tasks)

    results = [
        item
        for page in page_results
        for item in page
    ]

    # Remove duplicate URLs
    unique_results = {}
    for item in results:
        key = item["url"] or item["title"]
        unique_results[key] = item

    results = list(unique_results.values())

    return {
        "query": q,
        "pages_requested": p,
        "pages_scraped": sum(bool(items) for items in page_results),
        "total": len(results),
        "results": results
    }

@app.head("/health")
def health_head():
    return Response(status_code=200)

@app.get("/health")
def health():
    return {"status": "ok"}

# if __name__ == "__main__":
#     import uvicorn
#     uvicorn.run(app, host="0.0.0.0", port=8000)
