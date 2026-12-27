# ecommerce-faceted-url-audit

A zero-dependency Python command-line tool that finds **crawl waste from faceted filters, sorting and tracking parameters** on Shopify and WooCommerce stores. It reads a list of URLs (a server log export, a Search Console page export, a crawl export or a plain list), groups the URLs by path and parameter pattern, and shows which patterns Googlebot is spending requests on without any chance of ranking.

Built by Munavar Sahad, [eCommerce SEO Dubai](https://www.munavarsahad.pro/p/ecommerce-seo-uae) specialist, after seeing bilingual UAE stores where the English and Arabic collection pages were each multiplied into hundreds of filter, sort and tracking URLs.

## Why faceted URLs matter

Store filters are useful for shoppers and expensive for crawlers. On Shopify, the Search & Discovery filters add parameters such as `filter.v.option.size`, `filter.p.vendor` and `filter.v.price.lte`. Sorting adds `sort_by`. On WooCommerce, layered navigation adds `filter_color`, `query_type_color`, `min_price`, `max_price` and `orderby`. Each combination is a separate URL that usually shows almost the same products as the clean collection page.

On a bilingual store the problem doubles, because `/collections/...` and `/ar/collections/...` each get their own filter URLs. The result is often a large set of "Duplicate, Google chose different canonical than user" or "Crawled - currently not indexed" URLs in Search Console, while important product and collection pages are crawled less often.

## What it reports

- **Every parameter seen**, classified as `facet`, `sort`, `tracking`, `session`, `benign` (for example `page` and `variant`) or `unknown`
- **Parameter patterns** per path, with the number of unique URLs and hits, so the worst patterns come first
- **Issue codes**:
  - `SINGLE_FACET`: one filter applied
  - `MULTI_FACET_COMBINATION`: two or more filters combined (the combinations that grow fastest)
  - `SORT_OR_LIMIT_PARAM`: sorting or products-per-page parameters
  - `TRACKING_PARAMS`: `utm_*`, `gclid`, `fbclid`, `srsltid` and similar
  - `SESSION_ID_IN_URL`: session IDs such as `PHPSESSID`
  - `UNKNOWN_PARAM`: a parameter the tool does not recognise, worth checking by hand
- **Parameter order duplicates**: the same filters written in a different order, for example `?filter.a=1&filter.b=2` and `?filter.b=2&filter.a=1`
- **Paths with the most crawl-waste URLs**, with English and Arabic paths (`/ar/...`) listed separately
- **robots.txt lines to consider**, generated only from the waste parameters actually found
- **JSON and CSV export** for sharing or for a spreadsheet

The tool reads URLs only. It does not fetch pages, so it is safe to run on large exports and it never touches the live store.

## Requirements

Python 3.8 or newer. No packages to install.

## Usage

```bash
git clone https://github.com/munavarsahad/ecommerce-faceted-url-audit.git
cd ecommerce-faceted-url-audit

# Plain list of URLs, one per line
python3 facet_url_audit.py fixtures/urls.txt

# Search Console "Pages" export (CSV with a "Top pages" column and Clicks)
python3 facet_url_audit.py fixtures/search-console-pages.csv

# Server access log, Googlebot requests only
python3 facet_url_audit.py fixtures/access.log --googlebot-only --base https://www.example.ae

# Export the report
python3 facet_url_audit.py fixtures/urls.txt --json report.json --csv report.csv
```

| Option | What it does |
|---|---|
| `--json FILE` | Writes the full report as JSON |
| `--csv FILE` | Writes the pattern table as CSV |
| `--googlebot-only` | For log files, counts only requests whose user agent contains "Googlebot" |
| `--base URL` | Adds the scheme and host to relative paths from log files |
| `--facet-threshold N` | Number of facet parameters that counts as a multi-facet combination (default 2) |
| `--quiet` | Skips the text report, useful when only exporting |

The script exits with code 0 when the audit finishes and code 2 when the input cannot be read or contains no URLs.

## Example output

```text
ecommerce-faceted-url-audit 1.0.0
------------------------------------------------------------
URLs read:               21  (hits: 21)
URLs with parameters:    19
Parameter patterns:      15
Crawl-waste URLs:        16  (hits: 16, 76.2% of hits)
Parameter order dupes:   1

Parameter patterns (by hits):
  [WASTE] /collections/oud-perfume?sort_by  urls=3 hits=3  SORT_OR_LIMIT_PARAM
  [WASTE] /collections/oud-perfume?filter.v.option.size  urls=2 hits=2  SINGLE_FACET
  [WASTE] /collections/oud-perfume?filter.v.option.size&filter.v.price.lte  urls=2 hits=2  MULTI_FACET_COMBINATION
  [ok   ] /collections/oud-perfume?page  urls=1 hits=1
```

## How to act on the report

1. **Check the canonical tags first.** Filter and sort URLs should normally carry a canonical pointing to the clean collection URL (or to a deliberately chosen, indexable filtered page). If the canonical is self-referencing on every filter URL, fix that before anything else.
2. **Keep internal links clean.** Filter links in the theme, menus and breadcrumbs should not be the only way crawlers reach products. Make sure product links on filtered pages still point to clean product URLs.
3. **Use robots.txt only with care.** Blocking a parameter stops Google from crawling those URLs, but Google then cannot see their canonical tag or `noindex`. Blocking is useful when a parameter creates huge numbers of URLs and the pages have no value, and it is the wrong tool when you need Google to consolidate signals to the canonical. Review every suggested line before adding it, and test it with the robots.txt tester.
4. **Do not block tracking parameters blindly** if they are how you measure campaigns. Tracking parameters are usually handled well by canonical tags.
5. **Check both languages.** Compare `/collections/...` and `/ar/collections/...`. A filter setup that is clean in English can still leak parameter URLs in Arabic, for example through translated filter names in the query string.
6. **Measure again.** Re-run the audit on a fresh log export a few weeks after the fix and compare the crawl-waste share.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

The test suite covers parameter classification, the three input formats, pattern grouping, parameter order duplicates, Arabic paths, robots.txt suggestions and the command-line exit codes.

## About the author

Munavar Sahad is a UAE-based eCommerce and Technical SEO specialist in Dubai. More about his work:

- [eCommerce SEO Dubai](https://www.munavarsahad.pro/p/ecommerce-seo-uae)
- [eCommerce consultant in the UAE](https://www.munavarsahad.pro/p/ecommerce-consultant-uae)
- [SEO specialist in Dubai](https://www.munavarsahad.pro/p/seo-specialist-dubai)
- [Arabic SEO in the UAE](https://www.munavarsahad.pro/p/arabic-seo-uae)
- [GA4 consultant in Dubai](https://www.munavarsahad.pro/expertise/analytics)

## License

MIT License. See [LICENSE](LICENSE).
