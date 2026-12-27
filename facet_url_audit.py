#!/usr/bin/env python3
"""
ecommerce-faceted-url-audit

Find crawl waste from faceted filters, sorting and tracking parameters on
Shopify and WooCommerce stores. Reads a list of URLs (for example a server
log export, a Search Console page export or a crawl export), groups URLs by
their parameter pattern, and reports which patterns waste crawl budget.

Zero dependencies. Python 3.8+. MIT License. Munavar Sahad.
"""

import argparse
import csv
import json
import re
import sys
from collections import Counter, defaultdict
from urllib.parse import urlsplit, parse_qsl, unquote

__version__ = "1.0.0"

# Parameter classification -------------------------------------------------

TRACKING_EXACT = {
    "gclid", "gbraid", "wbraid", "dclid", "fbclid", "msclkid", "ttclid",
    "srsltid", "mc_cid", "mc_eid", "_ga", "_gl", "yclid", "igshid",
    "twclid", "li_fat_id", "ref", "sca_ref",
}
TRACKING_PREFIX = ("utm_",)

SORT_EXACT = {"sort_by", "orderby", "order", "sort", "dir", "product_list_order",
              "product_list_dir", "product_list_limit", "product_list_mode", "limit"}

# Shopify storefront filtering (Search & Discovery app) uses filter.* keys.
SHOPIFY_FACET_PREFIX = ("filter.",)
SHOPIFY_FACET_EXACT = {"constraint"}  # legacy tag filtering: /collections/x/tag or ?constraint=

# WooCommerce layered navigation uses filter_<attribute>, query_type_<attribute>,
# min_price, max_price, rating_filter, and sometimes product_cat / pa_<attribute>.
WOO_FACET_PREFIX = ("filter_", "query_type_", "pa_")
WOO_FACET_EXACT = {"min_price", "max_price", "rating_filter"}

# Parameters that usually belong on a page and are not crawl waste by themselves.
BENIGN_EXACT = {"page", "paged", "variant", "q", "s", "currency", "country",
                "locale", "lang", "view", "section_id", "sections"}

SESSION_EXACT = {"phpsessid", "sid", "sessionid", "session_id"}

CATEGORY_ORDER = ["session", "tracking", "sort", "facet", "benign", "unknown"]


def classify_param(name):
    """Return one of: session, tracking, sort, facet, benign, unknown."""
    n = name.lower()
    if n in SESSION_EXACT:
        return "session"
    if n in TRACKING_EXACT or n.startswith(TRACKING_PREFIX):
        return "tracking"
    if n in SORT_EXACT:
        return "sort"
    if (n.startswith(SHOPIFY_FACET_PREFIX) or n in SHOPIFY_FACET_EXACT
            or n.startswith(WOO_FACET_PREFIX) or n in WOO_FACET_EXACT):
        return "facet"
    if n in BENIGN_EXACT:
        return "benign"
    return "unknown"


def platform_hint(names):
    lower = [n.lower() for n in names]
    shop = any(n.startswith(SHOPIFY_FACET_PREFIX) or n in SHOPIFY_FACET_EXACT or n == "sort_by"
               for n in lower)
    woo = any(n.startswith(WOO_FACET_PREFIX) or n in WOO_FACET_EXACT or n == "orderby"
              for n in lower)
    if shop and woo:
        return "mixed"
    if shop:
        return "shopify"
    if woo:
        return "woocommerce"
    return ""


# URL parsing --------------------------------------------------------------

URL_RE = re.compile(r"https?://[^\s\"'<>]+", re.I)
LOG_RE = re.compile(r'"(?:GET|HEAD)\s+(\S+)\s+HTTP/[0-9.]+"\s+(\d{3})', re.I)
LOG_UA_RE = re.compile(r'"([^"]*)"\s*$')


def read_urls(path, googlebot_only=False, base=None):
    """
    Read URLs from a text file (one URL per line), a CSV with a URL/page/address
    column, or a combined/common log format file. Returns a list of
    (url, hits) pairs.
    """
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        lines = fh.read().splitlines()
    if not lines:
        return []

    counts = Counter()

    # Log format detection
    if any(LOG_RE.search(l) for l in lines[:200]):
        for line in lines:
            m = LOG_RE.search(line)
            if not m:
                continue
            if googlebot_only and "googlebot" not in line.lower():
                continue
            target = m.group(1)
            if target.startswith("/") and base:
                target = base.rstrip("/") + target
            counts[target] += 1
        return list(counts.items())

    # CSV detection
    header = lines[0].lower()
    if "," in header and not header.startswith("http"):
        with open(path, newline="", encoding="utf-8", errors="replace") as fh:
            reader = csv.DictReader(fh)
            fields = [f for f in (reader.fieldnames or [])]
            url_field = None
            for cand in ("url", "page", "address", "landing page", "top pages", "urls"):
                for f in fields:
                    if f and f.strip().lower() == cand:
                        url_field = f
                        break
                if url_field:
                    break
            if url_field is None and fields:
                url_field = fields[0]
            hits_field = None
            for f in fields:
                if f and f.strip().lower() in ("clicks", "hits", "requests", "impressions", "count"):
                    hits_field = f
                    break
            for row in reader:
                u = (row.get(url_field) or "").strip()
                if not u:
                    continue
                hits = 1
                if hits_field:
                    try:
                        hits = max(1, int(float((row.get(hits_field) or "1").replace(",", ""))))
                    except ValueError:
                        hits = 1
                counts[u] += hits
        return list(counts.items())

    # Plain list
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        m = URL_RE.search(line)
        counts[m.group(0) if m else line] += 1
    return list(counts.items())


def normalise_path(path):
    path = unquote(path or "/")
    if len(path) > 1 and path.endswith("/"):
        path = path[:-1]
    return path


def analyse_url(url):
    parts = urlsplit(url)
    params = parse_qsl(parts.query, keep_blank_values=True)
    names = [k for k, _ in params]
    classes = {k: classify_param(k) for k in names}
    return {
        "url": url,
        "host": parts.netloc.lower(),
        "path": normalise_path(parts.path),
        "params": params,
        "names": names,
        "classes": classes,
    }


# Audit --------------------------------------------------------------------

def audit(url_hits, facet_threshold=2):
    records = []
    for url, hits in url_hits:
        rec = analyse_url(url)
        rec["hits"] = hits
        records.append(rec)

    total_hits = sum(r["hits"] for r in records)
    param_urls = [r for r in records if r["names"]]

    # Group by (path, sorted unique parameter names)
    groups = defaultdict(lambda: {"urls": set(), "hits": 0, "values": defaultdict(set)})
    for r in param_urls:
        key = (r["path"], tuple(sorted(set(n.lower() for n in r["names"]))))
        g = groups[key]
        g["urls"].add(r["url"])
        g["hits"] += r["hits"]
        for k, v in r["params"]:
            g["values"][k.lower()].add(v)

    patterns = []
    for (path, names), g in groups.items():
        classes = sorted(set(classify_param(n) for n in names), key=CATEGORY_ORDER.index)
        waste_classes = [c for c in classes if c in ("session", "tracking", "sort", "facet")]
        facet_count = sum(1 for n in names if classify_param(n) == "facet")
        issues = []
        if "session" in classes:
            issues.append("SESSION_ID_IN_URL")
        if "tracking" in classes:
            issues.append("TRACKING_PARAMS")
        if "sort" in classes:
            issues.append("SORT_OR_LIMIT_PARAM")
        if facet_count >= facet_threshold:
            issues.append("MULTI_FACET_COMBINATION")
        elif facet_count == 1:
            issues.append("SINGLE_FACET")
        if "unknown" in classes:
            issues.append("UNKNOWN_PARAM")
        # Same parameter repeated, e.g. filter.p.vendor=a&filter.p.vendor=b is normal,
        # but ?page=1&page=2 is not.
        patterns.append({
            "path": path,
            "params": list(names),
            "classes": classes,
            "platform": platform_hint(names),
            "unique_urls": len(g["urls"]),
            "hits": g["hits"],
            "facet_count": facet_count,
            "issues": issues,
            "waste": bool(waste_classes),
            "example_urls": sorted(g["urls"])[:3],
        })
    patterns.sort(key=lambda p: (-p["hits"], -p["unique_urls"], p["path"]))

    # Duplicate parameter orders: same path and same set of key=value pairs,
    # written in a different order.
    order_map = defaultdict(set)
    for r in param_urls:
        sig = (r["path"], tuple(sorted((k.lower(), v) for k, v in r["params"])))
        order_map[sig].add(r["url"])
    order_dupes = [
        {"path": sig[0], "urls": sorted(urls)}
        for sig, urls in order_map.items() if len(urls) > 1
    ]

    # Parameter name summary
    name_stats = defaultdict(lambda: {"urls": 0, "hits": 0})
    for r in param_urls:
        for n in set(x.lower() for x in r["names"]):
            name_stats[n]["urls"] += 1
            name_stats[n]["hits"] += r["hits"]
    param_summary = sorted(
        ({"param": n, "class": classify_param(n), **s} for n, s in name_stats.items()),
        key=lambda x: -x["hits"],
    )

    waste_hits = sum(p["hits"] for p in patterns if p["waste"])
    waste_urls = sum(p["unique_urls"] for p in patterns if p["waste"])

    # Per collection path summary
    path_stats = defaultdict(lambda: {"urls": 0, "hits": 0, "waste_urls": 0})
    for r in records:
        path_stats[r["path"]]["urls"] += 1
        path_stats[r["path"]]["hits"] += r["hits"]
    for p in patterns:
        if p["waste"]:
            path_stats[p["path"]]["waste_urls"] += p["unique_urls"]
    paths = sorted(
        ({"path": k, **v} for k, v in path_stats.items() if v["waste_urls"]),
        key=lambda x: -x["waste_urls"],
    )

    return {
        "tool": "ecommerce-faceted-url-audit",
        "version": __version__,
        "summary": {
            "input_urls": len(records),
            "input_hits": total_hits,
            "urls_with_parameters": len(param_urls),
            "parameter_patterns": len(patterns),
            "waste_urls": waste_urls,
            "waste_hits": waste_hits,
            "waste_hit_share_pct": round(100.0 * waste_hits / total_hits, 1) if total_hits else 0.0,
            "parameter_order_duplicates": len(order_dupes),
        },
        "parameters": param_summary,
        "patterns": patterns,
        "paths_with_waste": paths,
        "parameter_order_duplicates": order_dupes,
        "robots_suggestions": robots_suggestions(param_summary),
    }


def robots_suggestions(param_summary):
    """Suggest robots.txt lines for waste parameters that were actually seen."""
    lines = []
    seen = {p["param"] for p in param_summary if p["class"] in ("sort", "facet", "session")}
    collapsed = set()
    for p in seen:
        for prefix in ("filter.", "filter_", "query_type_", "pa_"):
            if p.startswith(prefix):
                collapsed.add("Disallow: /*?*" + prefix)
                break
        else:
            collapsed.add("Disallow: /*?*" + p + "=")
    return sorted(collapsed)


# Output -------------------------------------------------------------------

def write_csv(report, path):
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["path", "params", "classes", "platform", "unique_urls", "hits",
                    "facet_count", "waste", "issues", "example_url"])
        for p in report["patterns"]:
            w.writerow([
                p["path"], "&".join(p["params"]), "|".join(p["classes"]), p["platform"],
                p["unique_urls"], p["hits"], p["facet_count"], "yes" if p["waste"] else "no",
                "|".join(p["issues"]), p["example_urls"][0] if p["example_urls"] else "",
            ])


def print_text(report):
    s = report["summary"]
    print("ecommerce-faceted-url-audit " + __version__)
    print("-" * 60)
    print(f"URLs read:               {s['input_urls']}  (hits: {s['input_hits']})")
    print(f"URLs with parameters:    {s['urls_with_parameters']}")
    print(f"Parameter patterns:      {s['parameter_patterns']}")
    print(f"Crawl-waste URLs:        {s['waste_urls']}  (hits: {s['waste_hits']}, "
          f"{s['waste_hit_share_pct']}% of hits)")
    print(f"Parameter order dupes:   {s['parameter_order_duplicates']}")
    print()
    if report["parameters"]:
        print("Parameters seen (by hits):")
        for p in report["parameters"]:
            print(f"  {p['param']:<32} {p['class']:<9} urls={p['urls']:<5} hits={p['hits']}")
        print()
    if report["patterns"]:
        print("Parameter patterns (by hits):")
        for p in report["patterns"]:
            flag = "WASTE" if p["waste"] else "ok   "
            print(f"  [{flag}] {p['path']}?{'&'.join(p['params'])}  "
                  f"urls={p['unique_urls']} hits={p['hits']}  {','.join(p['issues'])}")
        print()
    if report["paths_with_waste"]:
        print("Paths with the most crawl-waste URLs:")
        for p in report["paths_with_waste"][:10]:
            print(f"  {p['path']:<45} waste_urls={p['waste_urls']}")
        print()
    if report["robots_suggestions"]:
        print("robots.txt lines to consider (review before use, see README):")
        for l in report["robots_suggestions"]:
            print("  " + l)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Audit faceted filter, sort and tracking parameter URLs on Shopify and WooCommerce stores.")
    ap.add_argument("input", help="URL list (.txt), CSV export (.csv) or server log file")
    ap.add_argument("--json", dest="json_out", help="Write the full report to this JSON file")
    ap.add_argument("--csv", dest="csv_out", help="Write the pattern table to this CSV file")
    ap.add_argument("--googlebot-only", action="store_true",
                    help="For server logs, only count requests whose user agent contains Googlebot")
    ap.add_argument("--base", help="Base URL (https://example.ae) to prepend to log paths")
    ap.add_argument("--facet-threshold", type=int, default=2,
                    help="Number of facet parameters at which a URL is a multi-facet combination (default 2)")
    ap.add_argument("--quiet", action="store_true", help="Do not print the text report")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)

    try:
        url_hits = read_urls(args.input, googlebot_only=args.googlebot_only, base=args.base)
    except OSError as e:
        print(f"error: cannot read {args.input}: {e}", file=sys.stderr)
        return 2
    if not url_hits:
        print("error: no URLs found in input", file=sys.stderr)
        return 2

    report = audit(url_hits, facet_threshold=args.facet_threshold)
    if not args.quiet:
        print_text(report)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(report, fh, indent=2, ensure_ascii=False)
    if args.csv_out:
        write_csv(report, args.csv_out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
