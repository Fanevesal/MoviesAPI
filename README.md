# MoviesAPI

A FastAPI-based Python service for searching movies, scraping Nkiri search and download pages, extracting download links, and retrieving cast and poster data from The Movie Database (TMDB).

The application also includes a simple browser interface and a health endpoint for deployment monitoring.

## Features

- Search Nkiri across multiple result pages
- Remove duplicate movie results
- Find download links on movie or series pages
- Extract links through supported intermediary forms
- Retrieve TMDB cast information by movie ID
- Retrieve TMDB collection poster information
- Provide a browser-based search interface
- Enable CORS for cross-origin API access
- Provide health checks for deployment monitoring

## Technology

- Python
- FastAPI
- Uvicorn
- HTTPX
- Requests
- Beautiful Soup
- Pydantic
- email-validator

## Local Installation

1. Clone the repository:

   ```bash
   git clone https://github.com/Fanevesal/MoviesAPI.git
   cd MoviesAPI
   ```

2. Create and activate a virtual environment:

   ```bash
   python -m venv .venv
   ```

   Linux/macOS:

   ```bash
   source .venv/bin/activate
   ```

   Windows:

   ```powershell
   .venv\Scripts\activate
   ```

3. Install dependencies:

   ```bash
   pip install -r requirements.txt
   ```

4. Start the application:

   ```bash
   uvicorn app:app --reload
   ```

5. Open `http://127.0.0.1:8000/`.

## API Documentation

FastAPI provides interactive documentation at:

- Swagger UI: `http://127.0.0.1:8000/docs`
- ReDoc: `http://127.0.0.1:8000/redoc`

## Main Endpoints

### `GET /`

Returns the browser-based search interface.

### `GET /s?q=<query>&p=<pages>`

Searches Nkiri and returns matching movies.

Parameters:

- `q`: Search text (required)
- `p`: Number of pages to scrape, from 1 to 20 (default: 1)

### `GET /download?url=<nkiri-url>`

Finds download links on an allowed Nkiri movie or series page.

Parameters:

- `url`: A `thenkiri.com` or `www.thenkiri.com` URL (required)

### `GET /extract?link=<url>`

Submits a detected intermediary form and attempts to extract a download URL.

Parameters:

- `link`: Intermediary page URL (required)

### `GET /cast?id=<tmdb-movie-id>`

Returns cast and crew data for a TMDB movie ID.

### `GET /poster?q=<collection-name>`

Returns the first TMDB collection result for a collection name.

### `GET /health`

Returns:

```json
{"status":"ok"}
```

### `HEAD /health`

Returns an HTTP 200 response.

## Deployment

The included `Procfile` is intended for platforms that run Uvicorn web services. Verify that the module name matches the application file before deployment. For the current layout, the web process should use:

```text
uvicorn app:app --host 0.0.0.0 --port $PORT
```

Set required secrets and third-party credentials using environment variables rather than committing them to source control.

## Security

This service is a web scraper and depends on external websites whose HTML structure and availability may change. Move deployment credentials to environment variables and rotate credentials if they have been exposed. Avoid logging or returning API credentials to clients.

## License

No license has been specified in this repository.
