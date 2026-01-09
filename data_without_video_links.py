import argparse
import json
import re
import sys
import time
from getpass import getpass
from pathlib import Path
from typing import Any, Dict, List, Optional

import instaloader


SHORTCODE_RE = re.compile(r"instagram\.com/(?:p|reel|tv)/([^/?#]+)/?")


def extract_shortcode(url: str) -> Optional[str]:
    url = (url or "").strip()
    if not url:
        return None
    m = SHORTCODE_RE.search(url)
    if m:
        return m.group(1)
    return None


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, data: Any) -> None:
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.write("\n")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Extract caption + hashtags + username only (safe for large datasets)"
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="data.json",
        help="Input JSON with items having link / username / timestamp",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="results.json",
        help="Output JSON path",
    )
    parser.add_argument("--login", default=None, help="Instagram username (recommended)")
    parser.add_argument("--password", default=None, help="Instagram password")
    parser.add_argument("--sleep", type=float, default=6.0, help="Sleep between requests (seconds)")
    parser.add_argument("--limit", type=int, default=0, help="Process only first N items")
    parser.add_argument("--resume", action="store_true", help="Resume from existing output")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    data = load_json(input_path)
    items = data.get("items")
    if not isinstance(items, list):
        raise SystemExit("Input JSON must contain an 'items' list")

    # Init Instaloader (LIGHT MODE)
    L = instaloader.Instaloader(
        download_pictures=False,
        download_videos=False,
        download_video_thumbnails=False,
        save_metadata=False,
        compress_json=False,
        quiet=True,
    )

    if args.login:
        password = args.password or getpass(f"Instagram password for {args.login}: ")
        L.login(args.login, password)

    already_done = set()
    existing_items: List[Dict[str, Any]] = []

    if args.resume and output_path.exists():
        existing = load_json(output_path)
        for it in existing.get("items", []):
            if isinstance(it, dict) and "link" in it:
                already_done.add(it["link"])
                existing_items.append(it)

    enriched: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    to_process = items[: args.limit] if args.limit > 0 else items

    for idx, it in enumerate(to_process, start=1):
        link = it.get("link")
        timestamp = it.get("timestamp")

        if not isinstance(link, str) or link in already_done:
            continue

        shortcode = extract_shortcode(link)
        if not shortcode:
            errors.append({"link": link, "error": "Invalid shortcode"})
            continue

        try:
            post = instaloader.Post.from_shortcode(L.context, shortcode)

            enriched.append(
                {
                    "link": link,
                    "timestamp": timestamp,
                    "username": post.owner_username,
                    "caption": post.caption or "",
                    "hashtags": list(post.caption_hashtags),
                    "is_video": bool(post.is_video),
                }
            )

        except Exception as e:
            msg = str(e).lower()
            errors.append({"link": link, "error": str(e)})

            if "please wait" in msg or "401" in msg:
                print("⚠️ Rate limit hit — sleeping 15 minutes", file=sys.stderr)
                time.sleep(900)

        if idx % 25 == 0:
            print(f"Processed {idx}/{len(to_process)}", file=sys.stderr)

        time.sleep(args.sleep)

    out = {
        "source": str(input_path),
        "count": len(existing_items) + len(enriched),
        "items": existing_items + enriched,
        "error_count": len(errors),
        "errors": errors,
    }

    save_json(output_path, out)

    print(f"Wrote: {output_path}")
    print(f"Items: {out['count']}")
    print(f"Errors: {out['error_count']}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
