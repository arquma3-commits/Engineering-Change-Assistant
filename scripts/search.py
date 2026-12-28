"""Try both search methods on a query and show the top matches side by side.

    python scripts/search.py "gasket leaking at pipe joint"
"""
import argparse

from eca.search import EmbeddingSearch, KeywordSearch, load_change_requests


def show(name, results, titles):
    print(f"\n{name}")
    if not results:
        print("  (no matches)")
    for cr_id, score in results:
        print(f"  {cr_id}  {score:6.3f}  {titles[cr_id]}")


def main():
    parser = argparse.ArgumentParser(description="Search past change requests.")
    parser.add_argument("query")
    parser.add_argument("-k", type=int, default=5, help="number of results (default 5)")
    args = parser.parse_args()

    crs = load_change_requests()
    titles = dict(zip(crs["cr_id"], crs["title"]))
    show("Keyword search (BM25)", KeywordSearch(crs).search(args.query, args.k), titles)
    show("Embedding search (MiniLM + FAISS)", EmbeddingSearch(crs).search(args.query, args.k), titles)


if __name__ == "__main__":
    main()
