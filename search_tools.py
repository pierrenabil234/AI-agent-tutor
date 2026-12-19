"""Free search sources: Wikipedia, DuckDuckGo and arXiv, queried in parallel."""

from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError


def _search_wiki(query: str) -> list[dict]:
    import wikipedia

    out = []
    for title in wikipedia.search(query, results=2):
        try:
            summary = wikipedia.summary(title, sentences=4, auto_suggest=False)
        except Exception:
            continue  # disambiguation pages and missing pages are skipped
        out.append({
            "source": "Wikipedia",
            "title": title,
            "url": "https://en.wikipedia.org/wiki/" + title.replace(" ", "_"),
            "text": summary,
        })
    return out


def _search_ddg(query: str) -> list[dict]:
    try:
        from ddgs import DDGS
    except ImportError:
        from duckduckgo_search import DDGS

    with DDGS() as ddg:
        hits = ddg.text(query, max_results=3)
    return [
        {
            "source": "DuckDuckGo",
            "title": h.get("title", ""),
            "url": h.get("href", ""),
            "text": h.get("body", ""),
        }
        for h in hits
    ]


def _search_arxiv(query: str) -> list[dict]:
    import arxiv

    search = arxiv.Search(query=query, max_results=3)
    return [
        {
            "source": "arXiv",
            "title": r.title,
            "url": r.entry_id,
            "text": r.summary[:800],
        }
        for r in arxiv.Client().results(search)
    ]


def search_all(query: str, timeout: int = 30) -> tuple[list[dict], list[str]]:
    """Run all three sources at once. Returns (results, errors). One failing source never blocks the others."""
    jobs = {"Wikipedia": _search_wiki, "DuckDuckGo": _search_ddg, "arXiv": _search_arxiv}
    results, errors = [], []

    executor = ThreadPoolExecutor(max_workers=len(jobs))
    try:
        futures = {executor.submit(fn, query): name for name, fn in jobs.items()}
        try:
            for fut in as_completed(futures, timeout=timeout):
                name = futures[fut]
                try:
                    results.extend(fut.result())
                except Exception as e:
                    errors.append(f"{name}: {e}")
        except TimeoutError:
            errors.append("some sources timed out")
    finally:
        executor.shutdown(wait=False, cancel_futures=True)

    return results, errors
