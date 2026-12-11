import os
import secrets
import smtplib
import traceback
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.image import MIMEImage
from pydantic import BaseModel, EmailStr

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse, StreamingResponse
from fastapi.middleware.cors import CORSMiddleware
from bs4 import BeautifulSoup
from urllib.parse import urlencode, urljoin, urlparse, quote
import httpx
import asyncio
import requests
import re

app = FastAPI(title="Nkiri Scraper API")
origins = ["*"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"]
)

SENDER_EMAIL = "envro.world@gmail.com"
SENDER_PASSWORD = "hrxi ysrz vqcr zqly"
SMTP_SERVER = "smtp.gmail.com"
SMTP_PORT = 587

LOGO_URL = "https://www.envro.world/E05406BD-ECAF-457F-B678-B687D6D33EA9.png"

class OTPRequest(BaseModel):
    email: EmailStr

BASE_URL = "https://thenkiri.com"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 Chrome/120.0.0.0 Safari/537.36"
    )
}


# Validate Nkiri movie URLs
def validate_url(url):
    parsed = urlparse(url)

    if (
        parsed.scheme not in ("http", "https")
        or parsed.hostname not in ("thenkiri.com", "www.thenkiri.com")
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid Nkiri URL"
        )

#Get Download url.
def get_download_url(link, session):
    first = session.get(link, timeout=30)
    first.raise_for_status()

    soup = BeautifulSoup(first.text, "html.parser")
    form = soup.find("form")

    if not form:
        raise HTTPException(404, "Form not found")

    # 2. Prepare form submission
    action = urljoin(
        first.url,
        form.get("action") or first.url
    )

    method = form.get("method", "GET").upper()

    data = {
        field.get("name"): field.get("value", "")
        for field in form.select("input[name], button[name]")
        if field.get("name")
    }

    headers = {"Referer": first.url}

    # 3. Submit form, preserving cookies
    if method == "POST":
        submitted = session.post(
            action,
            data=data,
            headers=headers,
            timeout=30
        )
    else:
        submitted = session.get(
            action,
            params=data,
            headers=headers,
            timeout=30
        )

    submitted.raise_for_status()

    # 4. Extract links from redirected page
    soup = BeautifulSoup(submitted.text, "html.parser")
    links = soup.select(".contentPanel a[href]")

    if len(links) <= 13:
        raise HTTPException(
            status_code=404,
            detail=f"Expected link at index 13, found only {len(links)} links"
        )

    # 5. Get the exact 14th link
    download_url = urljoin(
        submitted.url,
        links[13]["href"]
    )

    return {
        "success": True,
        "download_url": download_url,
        "redirected_url": submitted.url
    }



# -----------------------------
# SCRAPE SEARCH PAGE
# -----------------------------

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

            link_tag = (
                title_tag.find("a", href=True)
                or article.find("a", href=True)
            )

            if not link_tag:
                continue

            movie_url = urljoin(url, link_tag["href"])

            image_tag = article.find("img")

            content_tag = article.select_one(
                ".entry-summary, .entry-content, p"
            )

            results.append({
                "title": title_tag.get_text(" ", strip=True),
                "movie_url": movie_url,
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

def get_soup(url):
    response = requests.get(url, headers=HEADERS, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.text, "html.parser")


# -----------------------------
# SEARCH ENDPOINT
# -----------------------------

@app.get("/s")
async def search(
    request: Request,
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

    # Remove duplicate movies
    unique_results = {}

    for item in results:
        unique_results[item["movie_url"]] = item

    results = list(unique_results.values())

    # Attach the download API URL to each result
    for item in results:

        item["url"] = str(request.url_for("get_download_links")) + "?" + urlencode({
            "url": item["movie_url"]
        })

    return {
        "query": q,
        "pages_requested": p,
        "pages_scraped": sum(bool(x) for x in page_results),
        "total": len(results),
        "results": results
    }


# -----------------------------
# SCRAPE DOWNLOAD LINKS
# -----------------------------

@app.get("/download", name="get_download_links")
async def get_download_links(
    url: str = Query(..., description="Nkiri movie or series URL")
):

    validate_url(url)

    try:
        async with httpx.AsyncClient(
            headers=HEADERS,
            timeout=25,
            follow_redirects=True
        ) as client:

            response = await client.get(url)
            response.raise_for_status()

        soup = BeautifulSoup(response.text, "html.parser")

        downloads = []
        seen = set()

        keywords = [
            "download",
            "google drive",
            "mega",
            "mediafire",
            "pixeldrain",
            "streamtape",
            "mixdrop",
            "1fichier",
            "rapidgator",
            "doodstream",
            "download link"
        ]

        # Find download buttons and links
        for link in soup.select("a[href]"):

            href = link.get("href", "").strip()

            if not href:
                continue

            download_url = urljoin(url, href)

            if urlparse(download_url).scheme not in ("http", "https"):
                continue

            label = (
                link.get_text(" ", strip=True)
                or link.get("title")
                or link.get("aria-label")
                or "Download"
            )

            classes = " ".join(link.get("class", []))

            parent_classes = " ".join(
                link.parent.get("class", [])
            ) if link.parent else ""

            searchable = (
                label + " " +
                href + " " +
                classes + " " +
                parent_classes
            ).lower()

            is_download = any(
                keyword in searchable
                for keyword in keywords
            )

            if not is_download:
                continue

            if download_url in seen:
                continue

            seen.add(download_url)

            downloads.append({
                "title": label,
                "url": download_url
            })

        return {
            "movie_url": url,
            "total_downloads": len(downloads),
            "downloads": downloads
        }

    except httpx.HTTPError as e:
        raise HTTPException(
            status_code=502,
            detail=f"Failed to scrape movie page: {str(e)}"
        )


# -----------------------------
# SIMPLE BROWSER INTERFACE
# -----------------------------

@app.get("/", response_class=HTMLResponse)
def home():

    return """
    <!DOCTYPE html>
    <html>
    <head>
        <title>Nkiri Scraper</title>
        <meta name="viewport" content="width=device-width, initial-scale=1">

        <style>
            body {
                font-family: Arial, sans-serif;
                max-width: 800px;
                margin: 40px auto;
                padding: 20px;
                background: #f7f7f7;
                color: #222;
            }

            input, button {
                padding: 12px;
                border: 1px solid #ddd;
                border-radius: 6px;
            }

            input {
                width: 60%;
            }

            button {
                cursor: pointer;
                background: #111;
                color: white;
            }

            .movie {
                background: white;
                padding: 16px;
                margin: 12px 0;
                border-radius: 8px;
            }

            .downloads {
                margin-top: 12px;
                padding: 12px;
                background: #f1f1f1;
                overflow-wrap: anywhere;
            }

            .downloads a {
                display: block;
                margin: 10px 0;
                color: #075dcc;
            }

            pre {
                white-space: pre-wrap;
                overflow-wrap: anywhere;
            }
        </style>
    </head>

    <body>

        <h2>Nkiri Search</h2>

        <form id="searchForm">
            <input id="query" placeholder="Search movies..." required>
            <input id="pages" type="number" value="1" min="1" max="20">
            <button>Search</button>
        </form>

        <div id="results"></div>

        <script>
            const form = document.getElementById("searchForm");
            const results = document.getElementById("results");

            form.addEventListener("submit", async (e) => {
                e.preventDefault();

                results.textContent = "Searching...";

                const q = document.getElementById("query").value;
                const pages = document.getElementById("pages").value;

                try {
                    const response = await fetch(
                        `/search?q=${encodeURIComponent(q)}&pages=${pages}`
                    );

                    const data = await response.json();

                    results.replaceChildren();

                    data.results.forEach(movie => {

                        const card = document.createElement("div");
                        card.className = "movie";

                        const title = document.createElement("h3");
                        title.textContent = movie.title;

                        const content = document.createElement("p");
                        content.textContent = movie.content;

                        const button = document.createElement("button");
                        button.textContent = "Show downloads";

                        const output = document.createElement("div");
                        output.className = "downloads";

                        button.addEventListener("click", async () => {

                            output.textContent = "Loading downloads...";

                            try {
                                const response = await fetch(movie.url);
                                const data = await response.json();

                                output.replaceChildren();

                                const heading = document.createElement("h4");
                                heading.textContent =
                                    `${data.total_downloads} Download links`;

                                output.appendChild(heading);

                                const pre = document.createElement("pre");
                                pre.textContent = JSON.stringify(data, null, 2);

                                output.appendChild(pre);

                            } catch (error) {
                                output.textContent = "Failed to load downloads.";
                            }
                        });

                        card.append(title, content, button, output);
                        results.appendChild(card);
                    });

                    if (!data.results.length) {
                        results.textContent = "No results found.";
                    }

                } catch (error) {
                    results.textContent = "Search failed.";
                }
            });
        </script>

    </body>
    </html>
    """


@app.get("/extract")
def extract_download(link: str = Query(...)):
    session = requests.Session()

    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    })

    try:
        return get_download_url(link, session)
    except HTTPException:
        raise

    except requests.RequestException as e:
        raise HTTPException(
            status_code=502,
            detail=str(e)
        )

# EMAIL OTP

@app.get("/cast")
def get_cast(q: str = Query(..., min_length=1)):
    url = f"https://api.themoviedb.org/3/movie/{q}/credits?language=en-US"
    headers = {
        "accept": "application/json",
        "Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJiYTRkOTcyYWMxODkxNWI3YzAyYmQ1OTlmNDk1YTcxNyIsIm5iZiI6MTc5Njg5NzkyMC45Njg5OTk5LCJzdWIiOiI2YjFhN2M4MDNlNWY2MzU1ZTU1YjIxYWEiLCJzY29wZXMiOlsiYXBpX3JlYWQiXSwidmVyc2lvbiI6MX0.3yKmwK6W9VG2vtJFwhcLxdunwNEYkQmkos-DwQhU-Bc"
    }
    response = requests.get(url, headers=headers)
    return response.json()["cast"]

@app.get("/movie")
def get_poster(q: str = Query(..., min_length=1)):
    q = q[:18]
    url = f"https://api.themoviedb.org/3/search/movie?query={q}&include_adult=false&language=en-US&page=1"
    headers = {
        "accept": "application/json",
        "Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJiYTRkOTcyYWMxODkxNWI3YzAyYmQ1OTlmNDk1YTcxNyIsIm5iZiI6MTc5Njg5NzkyMC45Njg5OTk5LCJzdWIiOiI2YjFhN2M4MDNlNWY2MzU1ZTU1YjIxYWEiLCJzY29wZXMiOlsiYXBpX3JlYWQiXSwidmVyc2lvbiI6MX0.3yKmwK6W9VG2vtJFwhcLxdunwNEYkQmkos-DwQhU-Bc"
    }
    response = requests.get(url, headers=headers)
    return response.json()["results"][0]

@app.get("/actors")
def get_actors(q: str = Query(..., min_length=1)):
    q = q[:18]
    url = f"https://api.themoviedb.org/3/search/movie?query={q}&include_adult=false&language=en-US&page=1"
    headers = {
        "accept": "application/json",
        "Authorization": "Bearer eyJhbGciOiJIUzI1NiJ9.eyJhdWQiOiJiYTRkOTcyYWMxODkxNWI3YzAyYmQ1OTlmNDk1YTcxNyIsIm5iZiI6MTc5Njg5NzkyMC45Njg5OTk5LCJzdWIiOiI2YjFhN2M4MDNlNWY2MzU1ZTU1YjIxYWEiLCJzY29wZXMiOlsiYXBpX3JlYWQiXSwidmVyc2lvbiI6MX0.3yKmwK6W9VG2vtJFwhcLxdunwNEYkQmkos-DwQhU-Bc"
    }
    try:
        response = requests.get(url, headers=headers)
        movie_id = response.json()["results"][0]["id"]
        
        url_cast = f"https://api.themoviedb.org/3/movie/{movie_id}/credits?language=en-US"
        response = requests.get(url_cast, headers=headers)
        return response.json()["cast"][:7]
    except Exception as e: return {"message": "Internal server error"}


@app.get("/video")
async def video(request: Request):
    old_url = request.query_params.get("url")
    
    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    })

    url = get_download_url(old_url, session)["download_url"]

    headers = {}
    # if not url or not url.startswith("https://fsmc02.downloadwella.com/"):
    #     raise HTTPException(400, "Invalid video URL")

    if request.headers.get("range"):
        headers["Range"] = request.headers["range"]

    client = httpx.AsyncClient(
        follow_redirects=True,
        timeout=None
    )

    try:
        upstream = await client.send(
            client.build_request("GET", url, headers=headers),
            stream=True
        )

        if upstream.status_code not in (200, 206):
            await upstream.aclose()
            await client.aclose()
            raise HTTPException(502, "Unable to fetch video")

        response_headers = {
            "Content-Disposition": "inline",
            "Accept-Ranges": upstream.headers.get("accept-ranges", "bytes"),
        }

        for header in (
            "content-length",
            "content-range",
            "last-modified",
            "etag"
        ):
            if header in upstream.headers:
                response_headers[header] = upstream.headers[header]

        media_type = upstream.headers.get(
            "content-type",
            "video/x-matroska"
        )

        async def stream():
            try:
                async for chunk in upstream.aiter_bytes(1024 * 256):
                    yield chunk
            finally:
                await upstream.aclose()
                await client.aclose()

        return StreamingResponse(
            stream(),
            status_code=upstream.status_code,
            media_type=media_type,
            headers=response_headers
        )

    except Exception:
        await client.aclose()
        raise

@app.head("/health")
def health_head():
    return Response(status_code=200)

@app.get("/health")
def health():
    return {"status": "ok"}
