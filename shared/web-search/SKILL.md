---
name: web-search
description: >
  Search the web using the cluster SearXNG metasearch engine. Use when you need to find current information, research topics, or verify facts. Aggregates Google, Brave, DuckDuckGo, and more.
---

# Web Search (SearXNG)

Search the web via the self-hosted SearXNG metasearch engine. No API keys needed — it aggregates multiple search engines with no rate limits.

## Quick Reference

```bash
# Basic search (returns top 5)
bash scripts/search.sh "your query here"

# With result count
bash scripts/search.sh "your query here" 10

# With a category (third argument, sent as categories=)
bash scripts/search.sh "rust tokio select timeout" 5 it
```

Without the third argument the search is exactly as before: SearXNG's
default category (`general`).

## Categories

SearXNG groups its engines into categories. Picking one narrows the search
to engines that index that kind of source, which usually beats adding
`site:` filters to a general search.

| Category | Engines it covers (default SearXNG set) | Use it for |
|----------|------------------------------------------|------------|
| `general` | Web search engines (Google, Brave, DuckDuckGo, ...) | The default. Anything not covered below, product and vendor pages, manuals and datasheets. |
| `it` | GitHub, Stack Overflow / Stack Exchange, MDN, package indexes (PyPI, npm, crates.io, Docker Hub, ...) | Code, error messages, library and API questions, finding a project's repository or package. |
| `science` | arXiv, Semantic Scholar, Google Scholar, PubMed, ... | Papers, studies, citations, the primary source behind a claim. |
| `news` | News engines (Bing News, Yahoo News, ...) | Recent events, announcements, anything where the date matters. Results carry a publication date. |

Notes:

- The engines in each category are set by the instance's configuration;
  the table lists SearXNG's defaults. If a category returns nothing, retry
  with `general`.
- Several categories can be combined with a comma: `it,science`.
- The category is a filter, not a ranking hint: `it` will not return a
  vendor's product page, `news` will not return documentation.

## Direct API Usage

```bash
curl -s "http://searxng.selfhosted.svc.cluster.local:8080/search?q=QUERY&format=json" \
  | grep -o '"title":"[^"]*"\|"url":"[^"]*"\|"content":"[^"]*"'
```

Append `&categories=it` (or another category) to the URL to restrict the search.

## Tips

- Use specific, targeted queries — SearXNG ranks by relevance across engines
- Add `site:github.com` or `site:reddit.com` for source-specific results;
  for code questions the `it` category is usually better
- A snippet is not the page. A fact seen only in a snippet must be reported
  as such, not as if the page had been read
- Results include title, URL, and content snippet
- No jq available — use grep/sed/cut for JSON parsing

## Scripts

See [scripts/search.sh](scripts/search.sh) for implementation.
